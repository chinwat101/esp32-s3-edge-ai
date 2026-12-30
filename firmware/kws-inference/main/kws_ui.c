#include "kws_ui.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "kws_lcd_text.h"

#define BACKGROUND      0x101418
#define GREY            0x8A949E
#define WHITE           0xFFFFFF

#define WORD_CENTER_Y   62
#define SCORE_Y         122

#define DB_MIN          (-60.0f)   // left end of the bar; 0 dBFS (the loudest possible) is the right end
#define DB_YELLOW       (-18.0f)
#define DB_RED          (-6.0f)
#define DB_FLOOR        (-90.0f)   // shown for complete silence
#define FALL_DB_PER_S   24.0f
#define PEAK_HOLD_MS    1000
#define NUMBER_MS       200

#define SEGMENTS        38
#define SEGMENT_W       8          // 6 lit + 2 gap
#define BAR_X           ((KWS_UI_W - SEGMENTS * SEGMENT_W) / 2)

typedef struct {
    uint16_t *px;
    int y0, rows;
} strip_t;

// ------------------------------------------------------------------ drawing
static uint16_t rgb565(uint32_t c)   // high byte first, the order the screen expects
{
    const uint16_t v = ((c >> 8) & 0xF800) | ((c >> 5) & 0x07E0) | ((c >> 3) & 0x001F);
    return (uint16_t)(v << 8 | v >> 8);
}

static uint32_t mix(uint32_t bg, uint32_t fg, int a)   // a = 0..15
{
    uint32_t out = 0;
    for (int shift = 0; shift <= 16; shift += 8) {
        const int b = (bg >> shift) & 0xFF, f = (fg >> shift) & 0xFF;
        out |= (uint32_t)((b * (15 - a) + f * a + 7) / 15) << shift;
    }
    return out;
}

static void fill(const strip_t *s, int x, int y, int w, int h, uint32_t color)
{
    const uint16_t c = rgb565(color);
    for (int row = y; row < y + h; row++) {
        if (row < s->y0 || row >= s->y0 + s->rows) continue;
        uint16_t *line = s->px + (row - s->y0) * KWS_UI_W;
        for (int i = x; i < x + w; i++) {
            if (i >= 0 && i < KWS_UI_W) line[i] = c;
        }
    }
}

static void picture(const strip_t *s, int x, int y, int w, int h, const uint8_t *px, uint32_t fg, uint32_t bg)
{
    if (y >= s->y0 + s->rows || y + h <= s->y0) return;
    uint16_t shade[16];
    for (int a = 0; a < 16; a++) shade[a] = rgb565(mix(bg, fg, a));
    const int stride = (w + 1) / 2;
    for (int row = 0; row < h; row++) {
        const int sy = y + row - s->y0;
        if (sy < 0 || sy >= s->rows) continue;
        const uint8_t *src = px + row * stride;
        for (int i = 0; i < w; i++) {
            const int a = (i & 1) ? src[i / 2] & 15 : src[i / 2] >> 4;
            if (a && x + i >= 0 && x + i < KWS_UI_W) s->px[sy * KWS_UI_W + x + i] = shade[a];
        }
    }
}

static const kws_glyph_t *glyph(const kws_font_t *f, char c)
{
    return &f->glyphs[(c < 32 || c > 126) ? '?' - 32 : c - 32];
}

static int text_width(const kws_font_t *f, const char *t)
{
    int w = 0;
    for (; *t; t++) w += glyph(f, *t)->advance;
    return w;
}

static void text(const strip_t *s, const kws_font_t *f, int x, int y, const char *t, uint32_t fg, uint32_t bg)
{
    for (; *t; t++) {
        const kws_glyph_t *g = glyph(f, *t);
        picture(s, x + g->x, y + g->y, g->w, g->h, f->px + g->offset, fg, bg);
        x += g->advance;
    }
}

// ------------------------------------------------------------------ parts of the screen
static void draw_word(const kws_ui_t *ui, const strip_t *s)
{
    if (!ui->label) {
        const kws_picture_t *p = &kKwsListening;
        picture(s, (KWS_UI_W - p->w) / 2, WORD_CENTER_Y - p->h / 2, p->w, p->h, p->px, GREY, BACKGROUND);
        return;
    }

    uint32_t bg = BACKGROUND, fg = ui->color;
    if (ui->flash) {
        const int r = ui->color >> 16 & 0xFF, g = ui->color >> 8 & 0xFF, b = ui->color & 0xFF;
        bg = ui->color;
        fg = (r * 299 + g * 587 + b * 114) / 1000 > 150 ? 0x000000 : WHITE;
        fill(s, 0, KWS_UI_WORD_Y0, KWS_UI_W, KWS_UI_WORD_Y1 - KWS_UI_WORD_Y0, bg);
    }

    const kws_picture_t *pic = NULL;
    for (int i = 0; i < kKwsWordCount; i++) {
        if (strcmp(kKwsWords[i].label, ui->label) == 0) pic = &kKwsWords[i].pic;
    }
    if (pic) {
        picture(s, (KWS_UI_W - pic->w) / 2, WORD_CENTER_Y - pic->h / 2, pic->w, pic->h, pic->px, fg, bg);
    } else {
        const kws_font_t *f = text_width(&kKwsFontBig, ui->label) <= KWS_UI_W ? &kKwsFontBig : &kKwsFontSmall;
        text(s, f, (KWS_UI_W - text_width(f, ui->label)) / 2, WORD_CENTER_Y - f->height / 2, ui->label, fg, bg);
    }

    if (ui->score >= 0) {
        char line[48];
        snprintf(line, sizeof(line), "%s  %d%%", ui->label, ui->score);
        if (text_width(&kKwsFontSmall, line) > KWS_UI_W) snprintf(line, sizeof(line), "%d%%", ui->score);
        text(s, &kKwsFontSmall, (KWS_UI_W - text_width(&kKwsFontSmall, line)) / 2, SCORE_Y, line,
             ui->flash ? fg : WHITE, bg);
    }
}

static float segment_db(int i)   // level at which segment i lights up
{
    return DB_MIN - DB_MIN * (i + 0.5f) / SEGMENTS;
}

static void draw_meter(const kws_ui_t *ui, const strip_t *s)
{
    char line[16];
    text(s, &kKwsFontSmall, BAR_X, KWS_UI_DB_Y0, "MIC", GREY, BACKGROUND);
    snprintf(line, sizeof(line), "%d dBFS", ui->number_db);
    text(s, &kKwsFontSmall, KWS_UI_W - BAR_X - text_width(&kKwsFontSmall, line), KWS_UI_DB_Y0, line, WHITE, BACKGROUND);

    int peak = -1;
    for (int i = 0; i < SEGMENTS; i++) {
        if (ui->peak_db >= segment_db(i)) peak = i;
    }
    for (int i = 0; i < SEGMENTS; i++) {
        const float db = segment_db(i);
        const uint32_t color = db >= DB_RED ? 0xFF3B30 : db >= DB_YELLOW ? 0xFFC800 : 0x00C85A;
        const bool lit = ui->level_db >= db || i == peak;
        fill(s, BAR_X + i * SEGMENT_W, KWS_UI_BAR_Y0, SEGMENT_W - 2, KWS_UI_BAR_Y1 - KWS_UI_BAR_Y0,
             lit ? color : mix(BACKGROUND, color, 3));
    }

    for (int db = -60; db <= 0; db += 20) {
        snprintf(line, sizeof(line), "%d", db);
        const int w = text_width(&kKwsFontSmall, line);
        int x = BAR_X + (int)((db - DB_MIN) / -DB_MIN * SEGMENTS * SEGMENT_W) - w / 2;
        if (x < BAR_X) x = BAR_X;
        if (x > KWS_UI_W - BAR_X - w) x = KWS_UI_W - BAR_X - w;
        text(s, &kKwsFontSmall, x, KWS_UI_H - kKwsFontSmall.height - 1, line, GREY, BACKGROUND);
    }
}

void kws_ui_draw(const kws_ui_t *ui, uint16_t *px, int y0, int rows)
{
    const strip_t s = {px, y0, rows};
    fill(&s, 0, y0, KWS_UI_W, rows, BACKGROUND);
    if (y0 < KWS_UI_WORD_Y1) draw_word(ui, &s);
    if (y0 + rows > KWS_UI_DB_Y0) draw_meter(ui, &s);
}

// ------------------------------------------------------------------ meter movement
void kws_ui_init(kws_ui_t *ui)
{
    memset(ui, 0, sizeof(*ui));
    ui->score = -1;
    ui->level_db = ui->peak_db = ui->number_max_db = DB_FLOOR;
    ui->number_db = (int)DB_FLOOR;
}

void kws_ui_level(kws_ui_t *ui, uint32_t mean_square, int dt_ms)
{
    // Same unit as the dBFS value in the serial log: 0 = full scale (32768).
    float db = mean_square ? 10.0f * log10f((float)mean_square / (32768.0f * 32768.0f)) : DB_FLOOR;
    if (db < DB_FLOOR) db = DB_FLOOR;
    const float fall = FALL_DB_PER_S * dt_ms / 1000.0f;

    ui->level_db = fmaxf(db, ui->level_db - fall);
    if (ui->level_db >= ui->peak_db) {
        ui->peak_db = ui->level_db;
        ui->peak_hold_ms = PEAK_HOLD_MS;
    } else if (ui->peak_hold_ms > 0) {
        ui->peak_hold_ms -= dt_ms;
    } else {
        ui->peak_db = fmaxf(ui->level_db, ui->peak_db - fall);
    }

    ui->number_max_db = fmaxf(ui->number_max_db, db);
    ui->number_ms += dt_ms;
    if (ui->number_ms >= NUMBER_MS) {
        ui->number_db = (int)lroundf(ui->number_max_db);
        ui->number_max_db = DB_FLOOR;
        ui->number_ms = 0;
    }
}
