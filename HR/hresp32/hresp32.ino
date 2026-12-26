#include <Wire.h>
#include "MAX30105.h"
#include "spo2_algorithm.h"

MAX30105 sensor;

#define SDA_PIN 21
#define SCL_PIN 22

#define FINGER_THRESHOLD 50000
#define WINDOW_SIZE 100
#define STEP_SIZE 25

#define HR_AVG_SIZE 5
#define SPO2_AVG_SIZE 3

#define PRINT_INTERVAL 1000

uint32_t irBuffer[WINDOW_SIZE];
uint32_t redBuffer[WINDOW_SIZE];

int sampleCount = 0;

int32_t rawHR;
int32_t rawSpO2;

int8_t validHR;
int8_t validSpO2;

int hrHistory[HR_AVG_SIZE] = {0};
int spo2History[SPO2_AVG_SIZE] = {0};

int hrIndex = 0;
int spo2Index = 0;

int hrCount = 0;
int spo2Count = 0;

int finalHR = 0;
int finalSpO2 = 0;

bool fingerDetected = false;
bool hrReady = false;
bool spo2Ready = false;

unsigned long lastPrint = 0;
unsigned long lastSample = 0;

// ==========================================
// Reset measurements
// ==========================================

void resetMeasurements()
{
    sampleCount = 0;

    hrIndex = 0;
    spo2Index = 0;

    hrCount = 0;
    spo2Count = 0;

    finalHR = 0;
    finalSpO2 = 0;

    hrReady = false;
    spo2Ready = false;

    memset(hrHistory, 0, sizeof(hrHistory));
    memset(spo2History, 0, sizeof(spo2History));
}

// ==========================================
// Moving average
// ==========================================

int getAverage(int data[], int count)
{
    if (count == 0)
        return 0;

    long sum = 0;

    for (int i = 0; i < count; i++)
    {
        sum += data[i];
    }

    return (sum + count / 2) / count;
}

// ==========================================
// Calculate HR and SpO2
// ==========================================

void calculateVitals()
{
    maxim_heart_rate_and_oxygen_saturation(
        irBuffer,
        WINDOW_SIZE,
        redBuffer,
        &rawSpO2,
        &validSpO2,
        &rawHR,
        &validHR
    );

    // Heart rate filtering
    if (validHR && rawHR >= 30 && rawHR <= 220)
    {
        hrHistory[hrIndex] = rawHR;

        hrIndex = (hrIndex + 1) % HR_AVG_SIZE;

        if (hrCount < HR_AVG_SIZE)
            hrCount++;

        finalHR = getAverage(hrHistory, hrCount);

        // Require 3 valid estimates
        hrReady = (hrCount >= 3);
    }
    else
    {
        hrReady = false;
        hrCount = 0;
        hrIndex = 0;
    }

    // SpO2 filtering
    if (validSpO2 && rawSpO2 > 0 && rawSpO2 <= 100)
    {
        spo2History[spo2Index] = rawSpO2;

        spo2Index = (spo2Index + 1) % SPO2_AVG_SIZE;

        if (spo2Count < SPO2_AVG_SIZE)
            spo2Count++;

        finalSpO2 = getAverage(spo2History, spo2Count);

        spo2Ready = true;
    }
    else
    {
        spo2Ready = false;
        spo2Count = 0;
        spo2Index = 0;
    }
}

// ==========================================
// Non-blocking sensor reading
// ==========================================

void readMAX30102()
{
    sensor.check();

    while (sensor.available())
    {
        uint32_t irValue = sensor.getFIFOIR();
        uint32_t redValue = sensor.getFIFORed();

        sensor.nextSample();

        lastSample = millis();

        // Finger detection
        if (irValue < FINGER_THRESHOLD)
        {
            if (fingerDetected)
            {
                resetMeasurements();
            }

            fingerDetected = false;
            continue;
        }

        fingerDetected = true;

        // Reject saturated sensor signals
        if (irValue >= 262140 || redValue >= 262140)
        {
            resetMeasurements();
            continue;
        }

        irBuffer[sampleCount] = irValue;
        redBuffer[sampleCount] = redValue;

        sampleCount++;

        // Process complete window
        if (sampleCount >= WINDOW_SIZE)
        {
            calculateVitals();

            // Retain previous 75 samples
            memmove(
                irBuffer,
                irBuffer + STEP_SIZE,
                (WINDOW_SIZE - STEP_SIZE) * sizeof(uint32_t)
            );

            memmove(
                redBuffer,
                redBuffer + STEP_SIZE,
                (WINDOW_SIZE - STEP_SIZE) * sizeof(uint32_t)
            );

            sampleCount = WINDOW_SIZE - STEP_SIZE;
        }
    }

    // Reset if sensor stops providing samples
    if (millis() - lastSample > 500 && fingerDetected)
    {
        fingerDetected = false;
        resetMeasurements();
    }
}

// ==========================================
// Serial Monitor output
// ==========================================

void printVitals()
{
    if (millis() - lastPrint < PRINT_INTERVAL)
        return;

    lastPrint = millis();

    Serial.print("hr = ");

    if (!fingerDetected)
        Serial.print("--");
    else if (!hrReady)
        Serial.print("calibrating");
    else
        Serial.print(finalHR);

    Serial.print("  spo2 = ");

    if (!fingerDetected)
        Serial.print("--");
    else if (!spo2Ready)
        Serial.print("calibrating");
    else
    {
        Serial.print(finalSpO2);
        Serial.print("%");
    }

    Serial.print("  finger = ");
    Serial.println(fingerDetected ? "yes" : "no");
}

// ==========================================
// Setup
// ==========================================

void setup()
{
    Serial.begin(115200);

    Wire.begin(SDA_PIN, SCL_PIN);

    if (!sensor.begin(Wire, I2C_SPEED_FAST))
    {
        Serial.println("MAX30102 not found!");

        while (true)
        {
            delay(1000);
        }
    }

    byte ledBrightness = 60;
    byte sampleAverage = 4;
    byte ledMode = 2;

    int sampleRate = 100;
    int pulseWidth = 411;
    int adcRange = 4096;

    sensor.setup(
        ledBrightness,
        sampleAverage,
        ledMode,
        sampleRate,
        pulseWidth,
        adcRange
    );

    sensor.clearFIFO();

    resetMeasurements();
}

// ==========================================
// Main loop
// ==========================================

void loop()
{
    readMAX30102();

    printVitals();

    delay(1);
}