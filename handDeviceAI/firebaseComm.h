#pragma once
#include <Arduino.h>

// Starts a background HTTPS uploader; false if resources are unavailable.
bool firebaseBegin();
// Copies the latest readings to a one-element queue without waiting.
void firebaseQueueSnapshot(uint16_t gsr, bool baselineReady,
                           float referenceMin, float referenceMax, float baseline,
                           int hr, int spo2, uint32_t lm35Mv,
                           const char* prediction, bool predictionValid,
                           float confidence);
