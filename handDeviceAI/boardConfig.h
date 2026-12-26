#pragma once
#include <Arduino.h>

#if !defined(CONFIG_IDF_TARGET_ESP32S3)
#error "Select ESP32S3 Dev Module or XIAO_ESP32S3 in Arduino IDE."
#endif

namespace BoardPins {
    // Both boards expose GPIO1 and GPIO2 on ADC1 (Wi-Fi friendly).
    // XIAO: GPIO1 = D0/A0, GPIO2 = D1/A1.
    constexpr uint8_t GSR_PIN = 1;
    constexpr uint8_t LM35_PIN = 2;

    // Arduino board variant supplies the correct I2C defaults:
    // ESP32S3 Dev Module: SDA=8, SCL=9.
    // XIAO ESP32S3:      SDA=5, SCL=6 (D4, D5).
    constexpr uint8_t SDA_PIN = SDA;
    constexpr uint8_t SCL_PIN = SCL;

    // External active-HIGH status LEDs (XIAO D3 and D8).
    constexpr uint8_t GREEN_LED_PIN = 4;
    constexpr uint8_t BLUE_LED_PIN = 7;

    constexpr uint8_t ADC_BITS = 12;
    constexpr uint16_t ADC_MAX = (1U << ADC_BITS) - 1U;
    static_assert(GSR_PIN != LM35_PIN && SDA_PIN != SCL_PIN &&
                  GSR_PIN != SDA_PIN && GSR_PIN != SCL_PIN &&
                  LM35_PIN != SDA_PIN && LM35_PIN != SCL_PIN &&
                  GREEN_LED_PIN != BLUE_LED_PIN &&
                  GREEN_LED_PIN != GSR_PIN && GREEN_LED_PIN != LM35_PIN &&
                  GREEN_LED_PIN != SDA_PIN && GREEN_LED_PIN != SCL_PIN &&
                  BLUE_LED_PIN != GSR_PIN && BLUE_LED_PIN != LM35_PIN &&
                  BLUE_LED_PIN != SDA_PIN && BLUE_LED_PIN != SCL_PIN,
                  "Sensor/LED pin assignment conflict");
}
