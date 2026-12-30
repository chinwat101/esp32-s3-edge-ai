# esp-tflite-micro, led_strip and esp_lcd_ili9341 come from main/idf_component.yml and are added
# to this component's requirements automatically by the component manager.
idf_component_register(SRCS "kws_main.cc" "kws_features.c" "model_data.cc"
                            "kws_display.c" "kws_ui.c" "kws_lcd_text.c"
                       PRIV_REQUIRES es3c28p_audio esp_timer esp_lcd esp_driver_spi esp_driver_gpio
                       INCLUDE_DIRS ".")

# TFLite Micro headers trigger a few warnings that ESP-IDF treats as errors.
target_compile_options(${COMPONENT_LIB} PRIVATE
    -Wno-maybe-uninitialized
    -Wno-missing-field-initializers
    -Wno-error=sign-compare
    -Wno-error=double-promotion
    -Wno-type-limits)
