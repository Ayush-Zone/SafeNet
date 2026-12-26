#include "hr.h"

#include <Wire.h>
#include "MAX30105.h"
#include "spo2_algorithm.h"

static MAX30105 sensor;

// ==========================================
// Configuration
// ==========================================

#define FINGER_THRESHOLD 50000

#define WINDOW_SIZE 100
#define STEP_SIZE 25

#define HR_AVG_SIZE 5
#define SPO2_AVG_SIZE 3

#define PRINT_INTERVAL 1000
#define SENSOR_TIMEOUT 500

// ==========================================
// Sensor buffers
// ==========================================

static uint32_t irBuffer[WINDOW_SIZE];
static uint32_t redBuffer[WINDOW_SIZE];

static int sampleCount = 0;

// ==========================================
// Raw measurements
// ==========================================

static int32_t rawHR;
static int32_t rawSpO2;

static int8_t validHR;
static int8_t validSpO2;

// ==========================================
// Moving average buffers
// ==========================================

static int hrHistory[HR_AVG_SIZE] = {0};
static int spo2History[SPO2_AVG_SIZE] = {0};

static int hrIndex = 0;
static int spo2Index = 0;

static int hrCount = 0;
static int spo2Count = 0;

// ==========================================
// Final measurements
// ==========================================

static int finalHR = 0;
static int finalSpO2 = 0;

static bool sensorReady = false;
static bool fingerDetected = false;
static bool hrReady = false;
static bool spo2Ready = false;

static unsigned long lastPrint = 0;
static unsigned long lastSample = 0;

// ==========================================
// Reset measurements
// ==========================================

static void resetMeasurements()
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

static int getAverage(const int data[], int count)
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

static void calculateVitals()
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

    // Heart rate processing

    if (validHR && rawHR >= 30 && rawHR <= 220)
    {
        hrHistory[hrIndex] = rawHR;

        hrIndex = (hrIndex + 1) % HR_AVG_SIZE;

        if (hrCount < HR_AVG_SIZE)
            hrCount++;

        finalHR = getAverage(hrHistory, hrCount);

        hrReady = (hrCount >= 3);
    }
    else
    {
        hrReady = false;
        hrCount = 0;
        hrIndex = 0;
        finalHR = 0;
    }

    // SpO2 processing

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
        finalSpO2 = 0;
    }
}

// ==========================================
// Initialize MAX30102
// ==========================================

bool hrBegin()
{
    sensorReady = false;
    fingerDetected = false;

    resetMeasurements();

    if (!sensor.begin(Wire, I2C_SPEED_FAST))
    {
        return false;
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

    lastSample = millis();

    sensorReady = true;

    return true;
}

// ==========================================
// Non-blocking sensor update
// ==========================================

void hrUpdate()
{
    if (!sensorReady)
        return;

    // Reset stale readings
    if (millis() - lastSample > SENSOR_TIMEOUT)
    {
        if (fingerDetected)
        {
            fingerDetected = false;
            resetMeasurements();
        }
    }

    // Read available FIFO samples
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

        // Reject saturated readings
        if (irValue >= 262140 || redValue >= 262140)
        {
            resetMeasurements();
            continue;
        }

        // Store samples
        irBuffer[sampleCount] = irValue;
        redBuffer[sampleCount] = redValue;

        sampleCount++;

        // Sliding window processing
        if (sampleCount >= WINDOW_SIZE)
        {
            calculateVitals();

            memmove(
                irBuffer,
                irBuffer + STEP_SIZE,
                (WINDOW_SIZE - STEP_SIZE)
                    * sizeof(uint32_t)
            );

            memmove(
                redBuffer,
                redBuffer + STEP_SIZE,
                (WINDOW_SIZE - STEP_SIZE)
                    * sizeof(uint32_t)
            );

            sampleCount = WINDOW_SIZE - STEP_SIZE;
        }
    }
}

// ==========================================
// Non-blocking Serial output
// ==========================================

void hrPrint()
{
    if (millis() - lastPrint < PRINT_INTERVAL)
        return;

    lastPrint = millis();

    if (!sensorReady)
    {
        Serial.println("MAX30102 not initialized");
        return;
    }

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
// Getter functions
// ==========================================

int getHR()
{
    return (fingerDetected && hrReady)
           ? finalHR : -1;
}

int getSpO2()
{
    return (fingerDetected && spo2Ready)
           ? finalSpO2 : -1;
}

bool isFingerDetected()
{
    return fingerDetected;
}

bool isHRValid()
{
    return fingerDetected && hrReady;
}

bool isSpO2Valid()
{
    return fingerDetected && spo2Ready;
}