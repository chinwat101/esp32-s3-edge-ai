#pragma once
// What the screen looks like: the last command on top, the microphone level (VU meter) below.
// Only plain C here (no ESP-IDF), so the picture can also be made and checked on a PC.
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define KWS_UI_W        320
#define KWS_UI_H        240

// Rows that change on their own, so only these are sent to the screen.
#define KWS_UI_WORD_Y0  0       // command word and score
#define KWS_UI_WORD_Y1  152
#define KWS_UI_DB_Y0    158     // "MIC" and the level as a number
#define KWS_UI_DB_Y1    182
#define KWS_UI_BAR_Y0   186     // VU bar
#define KWS_UI_BAR_Y1   214

typedef struct {
    const char *label;     // last command, NULL = nothing heard yet
    int score;             // 0..100 %, negative = do not show
    uint32_t color;        // 0xRRGGBB of the command
    bool flash;            // just detected: fill the area with the colour

    float level_db;        // bar: rises at once, falls slowly
    float peak_db;         // marker: stays for a moment, then falls
    int peak_hold_ms;
    int number_db;         // the number changes slower than the bar, to stay readable
    float number_max_db;
    int number_ms;
} kws_ui_t;

void kws_ui_init(kws_ui_t *ui);

// Move the meter forward by dt_ms. mean_square is the loudest 20 ms block since the last call.
void kws_ui_level(kws_ui_t *ui, uint32_t mean_square, int dt_ms);

// Draw screen rows y0 .. y0+rows-1 into px (KWS_UI_W * rows pixels, RGB565, high byte first).
void kws_ui_draw(const kws_ui_t *ui, uint16_t *px, int y0, int rows);

#ifdef __cplusplus
}
#endif
