#include "kws_display.h"

#include <stdatomic.h>

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_lcd_ili9341.h"
#include "esp_lcd_io_spi.h"
#include "esp_lcd_panel_ops.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#include "kws_config.h"
#include "kws_ui.h"

#define STRIP_ROWS   24    // the screen is sent in strips: 320 x 24 x 2 = 15 KB instead of 150 KB
#define FRAME_MS     40    // 25 pictures per second
#define FLASH_MS     1200  // how long a new command fills the area with its colour

static const char *TAG = "display";

typedef struct {
    const char *label;
    int score;
    uint32_t color;
} command_t;

static esp_lcd_panel_handle_t s_panel;
static uint16_t *s_strip;
static SemaphoreHandle_t s_sent;             // given when the strip has left the buffer
static QueueHandle_t s_commands;             // holds only the newest command
static atomic_uint_least32_t s_loudest;      // mean square of the loudest block since the last picture

static bool IRAM_ATTR on_sent(esp_lcd_panel_io_handle_t io, esp_lcd_panel_io_event_data_t *data, void *ctx)
{
    BaseType_t woken = pdFALSE;
    xSemaphoreGiveFromISR(s_sent, &woken);
    return woken == pdTRUE;
}

// Draw rows y0 .. y1-1 and send them. Waits for the end, because the DMA reads s_strip directly.
static void send_rows(const kws_ui_t *ui, int y0, int y1)
{
    for (int y = y0; y < y1; y += STRIP_ROWS) {
        const int rows = y1 - y < STRIP_ROWS ? y1 - y : STRIP_ROWS;
        kws_ui_draw(ui, s_strip, y, rows);
        if (esp_lcd_panel_draw_bitmap(s_panel, 0, y, KWS_UI_W, y + rows, s_strip) == ESP_OK) {
            xSemaphoreTake(s_sent, portMAX_DELAY);
        }
    }
}

static void display_task(void *arg)
{
    kws_ui_t ui;
    kws_ui_init(&ui);
    send_rows(&ui, 0, KWS_UI_H);
    gpio_set_level(KWS_LCD_BACKLIGHT, 1);    // only now, so the random start-up picture is never seen

    int flash_ms = 0;
    TickType_t wake = xTaskGetTickCount();
    for (;;) {
        xTaskDelayUntil(&wake, pdMS_TO_TICKS(FRAME_MS));

        command_t cmd;
        if (xQueueReceive(s_commands, &cmd, 0) == pdTRUE) {
            ui.label = cmd.label;
            ui.score = cmd.score;
            ui.color = cmd.color;
            ui.flash = true;
            flash_ms = FLASH_MS;
            send_rows(&ui, KWS_UI_WORD_Y0, KWS_UI_WORD_Y1);
        } else if (ui.flash && (flash_ms -= FRAME_MS) <= 0) {
            ui.flash = false;
            send_rows(&ui, KWS_UI_WORD_Y0, KWS_UI_WORD_Y1);
        }

        const int old_number = ui.number_db;
        kws_ui_level(&ui, atomic_exchange(&s_loudest, 0), FRAME_MS);
        if (ui.number_db != old_number) {
            send_rows(&ui, KWS_UI_DB_Y0, KWS_UI_DB_Y1);
        }
        send_rows(&ui, KWS_UI_BAR_Y0, KWS_UI_BAR_Y1);
    }
}

static esp_err_t init_panel(void)
{
    const gpio_config_t backlight = {.pin_bit_mask = 1ULL << KWS_LCD_BACKLIGHT, .mode = GPIO_MODE_OUTPUT};
    ESP_RETURN_ON_ERROR(gpio_config(&backlight), TAG, "backlight pin");
    gpio_set_level(KWS_LCD_BACKLIGHT, 0);

    const size_t strip_bytes = KWS_UI_W * STRIP_ROWS * sizeof(uint16_t);
    const spi_bus_config_t bus = {
        .sclk_io_num = KWS_LCD_SCLK,
        .mosi_io_num = KWS_LCD_MOSI,
        .miso_io_num = KWS_LCD_MISO,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = strip_bytes,
    };
    ESP_RETURN_ON_ERROR(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO), TAG, "SPI bus");

    esp_lcd_panel_io_handle_t io = NULL;
    const esp_lcd_panel_io_spi_config_t io_cfg = {
        .cs_gpio_num = KWS_LCD_CS,
        .dc_gpio_num = KWS_LCD_DC,
        .spi_mode = 0,
        .pclk_hz = KWS_LCD_CLOCK_HZ,
        .trans_queue_depth = 4,
        .on_color_trans_done = on_sent,
        .lcd_cmd_bits = 8,
        .lcd_param_bits = 8,
    };
    ESP_RETURN_ON_ERROR(esp_lcd_new_panel_io_spi(SPI2_HOST, &io_cfg, &io), TAG, "panel IO");

    const esp_lcd_panel_dev_config_t panel_cfg = {
        .reset_gpio_num = -1,                // the screen resets together with the chip
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_BGR,
        .bits_per_pixel = 16,
    };
    ESP_RETURN_ON_ERROR(esp_lcd_new_panel_ili9341(io, &panel_cfg, &s_panel), TAG, "ILI9341");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_reset(s_panel), TAG, "reset");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_init(s_panel), TAG, "init");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_invert_color(s_panel, true), TAG, "invert");   // this IPS panel needs it
    ESP_RETURN_ON_ERROR(esp_lcd_panel_swap_xy(s_panel, true), TAG, "landscape");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_mirror(s_panel, KWS_LCD_FLIP, KWS_LCD_FLIP), TAG, "flip");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_disp_on_off(s_panel, true), TAG, "display on");

    s_strip = heap_caps_malloc(strip_bytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    ESP_RETURN_ON_FALSE(s_strip, ESP_ERR_NO_MEM, TAG, "no memory for the strip buffer");
    return ESP_OK;
}

esp_err_t kws_display_start(void)
{
    s_sent = xSemaphoreCreateBinary();
    ESP_RETURN_ON_FALSE(s_sent, ESP_ERR_NO_MEM, TAG, "no memory");
    ESP_RETURN_ON_ERROR(init_panel(), TAG, "screen not started");

    QueueHandle_t commands = xQueueCreate(1, sizeof(command_t));
    ESP_RETURN_ON_FALSE(commands, ESP_ERR_NO_MEM, TAG, "no memory");
    s_commands = commands;
    // Core 0, away from inference, and below capture, which shares the core.
    const BaseType_t ok = xTaskCreatePinnedToCore(display_task, "kws_display", KWS_DISPLAY_STACK, NULL,
                                                  KWS_DISPLAY_PRIO, NULL, 0);
    ESP_RETURN_ON_FALSE(ok == pdPASS, ESP_ERR_NO_MEM, TAG, "no memory for the task");
    return ESP_OK;
}

void kws_display_audio(const int16_t *samples, int count)
{
    int64_t sum = 0;
    for (int i = 0; i < count; i++) sum += (int32_t)samples[i] * samples[i];
    const uint_least32_t mean = (uint_least32_t)(sum / count);
    uint_least32_t old = atomic_load(&s_loudest);
    while (mean > old && !atomic_compare_exchange_weak(&s_loudest, &old, mean)) {
    }
}

void kws_display_command(const char *label, int score, uint32_t color)
{
    if (!s_commands) return;
    const command_t cmd = {label, score, color};
    xQueueOverwrite(s_commands, &cmd);
}
