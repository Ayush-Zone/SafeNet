#include "gsr.h"

// ================= CONFIGURATION =================

#define GSR_PIN 34
#define ADC_BITS 12
#define ADC_MAX 4095

#define GSR_SAMPLING_RATE 5
#define GSR_SAMPLE_INTERVAL (1000UL / GSR_SAMPLING_RATE)

// ================= INTERNAL VARIABLES =================

static unsigned long lastSampleTime = 0;
static uint16_t gsrValue = 0;

// ================= INITIALIZATION =================

void gsrBegin()
{
    pinMode(GSR_PIN, INPUT);

    analogReadResolution(ADC_BITS);
    analogSetPinAttenuation(GSR_PIN, ADC_11db);

    lastSampleTime = millis();

    Serial.println("GSR initialized");
}

// ================= NON-BLOCKING UPDATE =================

bool gsrUpdate()
{
    unsigned long currentTime = millis();

    if (currentTime - lastSampleTime < GSR_SAMPLE_INTERVAL)
    {
        return false;
    }

    lastSampleTime = currentTime;

    // Read raw 12-bit ADC value
    uint16_t rawValue = analogRead(GSR_PIN);

    // Invert ADC value
    gsrValue = ADC_MAX - rawValue;

    return true;
}

// ================= GETTER =================

uint16_t getGSR()
{
    return gsrValue;
}