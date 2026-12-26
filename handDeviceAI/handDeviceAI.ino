#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include "hr.h"
#include "gsrModel.h"
#include "wifiComm.h"
#include "boardConfig.h"
#include "firebaseComm.h"


constexpr unsigned long REPORT_INTERVAL = 1000UL;
bool hrReady = false;
unsigned long lastReport = 0;

constexpr unsigned long BLUE_FAST_INTERVAL = 100UL;
constexpr unsigned long BLUE_NORMAL_INTERVAL = 500UL;
bool blueOn = false;
bool previousPredictionValid = false;
unsigned long lastBlueToggle = 0;

void updateStatusLEDs() {
    digitalWrite(BoardPins::GREEN_LED_PIN,
                 WiFi.status() == WL_CONNECTED ? HIGH : LOW);

    const bool predictionValid = gsrPredictionValid();
    const unsigned long now = millis();
    const unsigned long interval = predictionValid
        ? BLUE_NORMAL_INTERVAL : BLUE_FAST_INTERVAL;

    // Restart the blink cycle immediately when prediction validity changes.
    if (predictionValid != previousPredictionValid) {
        previousPredictionValid = predictionValid;
        blueOn = true;
        lastBlueToggle = now;
        digitalWrite(BoardPins::BLUE_LED_PIN, HIGH);
    } else if (now - lastBlueToggle >= interval) {
        lastBlueToggle = now;
        blueOn = !blueOn;
        digitalWrite(BoardPins::BLUE_LED_PIN, blueOn ? HIGH : LOW);
    }
}

void printSensorData() {
    uint32_t mv = analogReadMilliVolts(BoardPins::LM35_PIN);
    float tempC = mv / 10.0f;
    // Capture the same readings for both Serial and Firebase on the sensor loop.
    const int hr = (hrReady && isHRValid() && isFingerDetected()) ? getHR() : -1;
    const int spo2 = (hrReady && isSpO2Valid() && isFingerDetected()) ? getSpO2() : -1;
    const uint16_t gsr = gsrGetRaw();
    const bool baselineReady = gsrBaselineReady();
    const float referenceMin = gsrGetReferenceMin();
    const float referenceMax = gsrGetReferenceMax();
    const float baseline = gsrGetBaseline();
    firebaseQueueSnapshot(gsr, baselineReady, referenceMin, referenceMax, baseline,
                          hr, spo2, mv, gsrGetPrediction(),
                          gsrPredictionValid(), gsrGetConfidence());
    Serial.print("GSR: "); Serial.print(gsr);
    Serial.print(" | Ref Min: ");
    if (baselineReady) Serial.print(referenceMin, 2); else Serial.print("N/A");
    Serial.print(" | Ref Max: ");
    if (baselineReady) Serial.print(referenceMax, 2); else Serial.print("N/A");
    Serial.print(" | Baseline: ");
    if (baselineReady) Serial.print(baseline, 2); else Serial.print("N/A");
    Serial.print(" | HR: ");
    if (hr >= 0) Serial.print(hr);
    else Serial.print("N/A");
    Serial.print(" bpm | SpO2: ");
    if (spo2 >= 0) Serial.print(spo2);
    else Serial.print("N/A");
    Serial.print(" % | LM35: "); Serial.print(mv);
    Serial.print(" mV | Temp: "); Serial.print(tempC, 2);
    Serial.print(" C | Prediction: "); Serial.print(gsrGetPrediction());
    Serial.print(" | Confidence: ");
    if (gsrPredictionValid()) { Serial.print(gsrGetConfidence(), 2); Serial.print("%"); }
    else Serial.print("N/A");
    Serial.print(" | WiFi: ");
    Serial.println(WiFi.status() == WL_CONNECTED ? "Connected" : "Offline");
}

void setup() {
    Serial.begin(115200);
    pinMode(BoardPins::GREEN_LED_PIN, OUTPUT);
    pinMode(BoardPins::BLUE_LED_PIN, OUTPUT);
    digitalWrite(BoardPins::GREEN_LED_PIN, LOW);
    digitalWrite(BoardPins::BLUE_LED_PIN, LOW);
    // Print the selected board's pin map for wiring verification.
    Serial.println("SafeNet ESP32-S3 hand device");
#ifdef ARDUINO_BOARD
    Serial.print("Board: "); Serial.println(ARDUINO_BOARD);
#endif
    Serial.printf("GSR GPIO%u | LM35 GPIO%u | SDA GPIO%u | SCL GPIO%u\n",
                  (unsigned)BoardPins::GSR_PIN, (unsigned)BoardPins::LM35_PIN,
                  (unsigned)BoardPins::SDA_PIN, (unsigned)BoardPins::SCL_PIN);
    Serial.printf("Green LED GPIO%u | Blue LED GPIO%u\n",
                  (unsigned)BoardPins::GREEN_LED_PIN,
                  (unsigned)BoardPins::BLUE_LED_PIN);
    initWiFi();
    digitalWrite(BoardPins::GREEN_LED_PIN,
                 WiFi.status() == WL_CONNECTED ? HIGH : LOW);
    Wire.begin(BoardPins::SDA_PIN, BoardPins::SCL_PIN);
    Wire.setClock(400000);
    hrReady = hrBegin();
    Serial.println(hrReady ? "MAX30102 initialized" : "MAX30102 unavailable");
    pinMode(BoardPins::LM35_PIN, INPUT);
    analogReadResolution(BoardPins::ADC_BITS);
    analogSetPinAttenuation(BoardPins::LM35_PIN, ADC_6db);
    gsrModelBegin();
    previousPredictionValid = gsrPredictionValid();
    blueOn = true;
    digitalWrite(BoardPins::BLUE_LED_PIN, HIGH);
    lastBlueToggle = millis();
    if (!firebaseBegin()) Serial.println("Firebase: could not start uploader; sensors continue offline");
    lastReport = millis();
}

void loop() {
    if (hrReady) hrUpdate();
    gsrModelUpdate();
    updateStatusLEDs();
    unsigned long now = millis();
    if (now - lastReport >= REPORT_INTERVAL) {
        lastReport = now;
        printSensorData();
    }
    delay(1);
}
