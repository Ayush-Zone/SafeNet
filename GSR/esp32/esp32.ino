#include <Arduino.h>
#include "wificomm.h"

#define GSR_PIN 34
#define ADC_BITS 12

#define SAMPLING_RATE 5
#define SAMPLE_INTERVAL (1000UL / SAMPLING_RATE)

unsigned long lastSampleTime = 0;

void setup() {
    Serial.begin(115200);

    pinMode(GSR_PIN, INPUT);

    analogReadResolution(ADC_BITS);
    analogSetPinAttenuation(GSR_PIN, ADC_11db);

    initWiFi();

    lastSampleTime = millis();
}

void loop() {
    unsigned long currentTime = millis();

    if (currentTime - lastSampleTime >= SAMPLE_INTERVAL) {

        lastSampleTime = currentTime;

        // Read raw 12-bit analog GSR value
        uint16_t gsrValue = 4095 - analogRead(GSR_PIN);

        // Convert ADC value to string
        String data = String(gsrValue);

        // Send GSR value to PC via UDP
        bool sent = sendUDP(data);

        // Serial monitoring
        Serial.print("GSR: ");
        Serial.print(gsrValue);
        Serial.print(" | UDP: ");
        Serial.println(sent ? "Sent" : "Failed");
    }
}