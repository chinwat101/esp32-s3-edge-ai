#pragma once
// Week 08 kws-inference settings. Values marked (!) affect what the model hears.
//
// The training clips came from the workshop prebuilt firmware (collect.py). That firmware
// sets the ES8311 from MicCmd.gain_pct and filters the audio (40 Hz high-pass, 6.5 kHz
// low-pass, soft limiter). This project uses its own simpler capture path, so match the
// LEVEL by ear and by numbers: the log prints the dBFS of every hop - say the same word at
// the same distance as during collection and adjust KWS_MIC_GAIN_DB until the level is
// close to what collect.py printed (within a few dB).

#define KWS_MIC_GAIN_DB        30.0f   // (!) ES8311 input gain via esp_codec_dev
#define KWS_MIC_SLOT           (-1)    // (!) -1 = louder slot per sample (like the workshop firmware), or 0 / 1

#define KWS_BLOCK_SAMPLES      320     // 20 ms per capture block
#define KWS_QUEUE_DEPTH        16      // 320 ms of buffering between capture and inference
#define KWS_HOP_BLOCKS         15      // run the model every 15 blocks = 300 ms (500 ms missed short words: too few hops see the word)
#define KWS_SMOOTH_WINDOW      3       // average the last 3 probability vectors
#define KWS_THRESHOLD          0.70f   // averaged score needed to accept a keyword
#define KWS_REFRACTORY_HOPS    3       // ignore new detections for 3 hops (0.9 s) after one

#define KWS_ARENA_BYTES        (64 * 1024)   // TFLM tensor arena; the log prints the real usage

#define KWS_LED_GPIO           42      // WS2812 (Week 02, Lesson 11)

#define KWS_CAPTURE_PRIO       6       // higher: must never miss audio
#define KWS_INFER_PRIO         4       // lower: may be late, must not block capture
#define KWS_CAPTURE_STACK      4096
#define KWS_INFER_STACK        (12 * 1024)

// Screen (ILI9341V, Week 02, Lesson 08)
#define KWS_LCD_SCLK           12
#define KWS_LCD_MOSI           11
#define KWS_LCD_MISO           13
#define KWS_LCD_CS             10
#define KWS_LCD_DC             46
#define KWS_LCD_BACKLIGHT      45
#define KWS_LCD_CLOCK_HZ       (40 * 1000 * 1000)
#define KWS_LCD_FLIP           false   // true = turn the picture upside down (180 degrees)

#define KWS_DISPLAY_PRIO       2       // lowest: drawing may be late, listening may not
#define KWS_DISPLAY_STACK      4096
