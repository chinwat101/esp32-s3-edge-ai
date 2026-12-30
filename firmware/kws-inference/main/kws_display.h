#pragma once
// ILI9341 screen of the ES3C28P: shows the detected command and the microphone level.
// All drawing happens in its own low-priority task, so it never delays capture or inference.
#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

// Start the screen and its task. If this fails, the functions below do nothing.
esp_err_t kws_display_start(void);

// Call with every captured block; feeds the VU meter. Never blocks.
void kws_display_audio(const int16_t *samples, int count);

// Show a command. label must stay valid (a constant string). score: 0..100 %, negative = hidden.
// color: 0xRRGGBB. Never blocks.
void kws_display_command(const char *label, int score, uint32_t color);

#ifdef __cplusplus
}
#endif
