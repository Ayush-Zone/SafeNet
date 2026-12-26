#include <Arduino.h>
#include <Wire.h>

#include "gsr.h"
#include "hr.h"
#include "wifiComm.h"

// ================= MAX30102 =================

#define SDA_PIN 21
#define SCL_PIN 22

bool hrReady = false;

// ================= LM35 =================

#define LM35_PIN 32
#define TEMP_INTERVAL 1000UL

unsigned long lastTempTime = 0;

uint32_t tempMilliVolts = 0;
float tempC = 0.0;

// ================= LM35 INITIALIZATION =================

void tempBegin()
{
    pinMode(LM35_PIN, INPUT);

    analogSetPinAttenuation(LM35_PIN, ADC_6db);

    // Take initial temperature reading
    tempMilliVolts = analogReadMilliVolts(LM35_PIN);
    tempC = tempMilliVolts / 10.0f;

    lastTempTime = millis();

    Serial.println("LM35 initialized");
}

// ================= LM35 UPDATE =================

void tempUpdate()
{
    unsigned long currentTime = millis();

    if (currentTime - lastTempTime >= TEMP_INTERVAL)
    {
        lastTempTime = currentTime;

        // Read calibrated voltage in millivolts
        tempMilliVolts = analogReadMilliVolts(LM35_PIN);

        // LM35 sensitivity: 10 mV per degree Celsius
        tempC = tempMilliVolts / 10.0f;
    }
}

// ================= UDP TRANSMISSION =================

void transmitSensorData()
{
    // Get latest GSR reading
    uint16_t gsr = getGSR();

    // Default invalid values
    int hr = -1;
    int spo2 = -1;

    // Get latest valid MAX30102 readings
    if (hrReady && isFingerDetected())
    {
        if (isHRValid())
        {
            hr = getHR();
        }

        if (isSpO2Valid())
        {
            spo2 = getSpO2();
        }
    }

    // ================= BUILD JSON FRAME =================

    String data;
    data.reserve(96);

    data = "{\"gsr\":";
    data += String(gsr);

    data += ",\"hr\":";
    data += String(hr);

    data += ",\"spo2\":";
    data += String(spo2);

    data += ",\"temp\":";
    data += String(tempC, 2);

    data += "}";

    // ================= SEND UDP =================

    bool sent = sendUDP(data);

    // ================= SERIAL MONITOR =================

    Serial.print(data);

    Serial.print(" | UDP: ");
    Serial.println(sent ? "Sent" : "Failed");
}

// ================= SETUP =================

void setup()
{
    Serial.begin(115200);

    Serial.println();
    Serial.println("==============================");
    Serial.println("SafeNet Hand Device");
    Serial.println("==============================");

    // Initialize GSR
    gsrBegin();

    // Initialize LM35
    tempBegin();

    // Initialize WiFi and UDP
    initWiFi();

    // Initialize I2C
    Wire.begin(SDA_PIN, SCL_PIN);
    Wire.setClock(400000);

    // Initialize MAX30102
    hrReady = hrBegin();

    if (hrReady)
    {
        Serial.println("MAX30102 initialized");
    }
    else
    {
        Serial.println("MAX30102 initialization failed");
    }

    Serial.println("SafeNet initialization complete");
}

// ================= MAIN LOOP =================

void loop()
{
    // Continuous MAX30102 processing
    if (hrReady)
    {
        hrUpdate();
    }

    // Non-blocking temperature sampling at 1 Hz
    tempUpdate();

    // Non-blocking GSR sampling at 5 Hz
    if (gsrUpdate())
    {
        // Transmit combined sensor frame at 5 Hz
        transmitSensorData();
    }
}