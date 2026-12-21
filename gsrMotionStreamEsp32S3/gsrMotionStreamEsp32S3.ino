
#include <Arduino.h>
#include <WiFi.h>
#include "imu.h"
#include "wifiComm.h"

#define SAMPLE_RATE_HZ 50
#define SAMPLE_INTERVAL_MS (1000 / SAMPLE_RATE_HZ)
#define SAMPLES_PER_FRAME 50
#define SAMPLES_PER_PACKET 10

// GPIO configuration
#define GSR_PIN 4
#define GREEN_LED_PIN 5
#define BLUE_LED_PIN 6

// Blue LED indication duration
#define BLUE_LED_DURATION_MS 100

unsigned long lastSampleTime = 0;
unsigned long frameNumber = 0;

unsigned long blueLedStartTime = 0;
bool blueLedActive = false;

String frameBuffer;
int sampleCount = 0;


// --------------------------------------------------
// LED control
// --------------------------------------------------

void setGreenLed(bool on) {
    digitalWrite(GREEN_LED_PIN, on ? HIGH : LOW);
}

void setBlueLed(bool on) {
    digitalWrite(BLUE_LED_PIN, on ? HIGH : LOW);
}

void updateStatusLeds() {

    // Green LED indicates Wi-Fi connection
    setGreenLed(WiFi.status() == WL_CONNECTED);

    // Non-blocking blue LED timeout
    if (blueLedActive &&
        millis() - blueLedStartTime >= BLUE_LED_DURATION_MS) {

        setBlueLed(false);
        blueLedActive = false;
    }
}


// --------------------------------------------------
// UDP frame transmission
// --------------------------------------------------

void sendFrame() {

    const int totalPackets =
        (sampleCount + SAMPLES_PER_PACKET - 1)
        / SAMPLES_PER_PACKET;

    int lineStart = 0;
    int packetIndex = 0;
    int samplesInPacket = 0;

    String packet;
    packet.reserve(1400);

    while (lineStart < frameBuffer.length()) {

        int lineEnd = frameBuffer.indexOf('\n', lineStart);

        if (lineEnd < 0) {
            lineEnd = frameBuffer.length();
        }

        String sample =
            frameBuffer.substring(lineStart, lineEnd);

        lineStart = lineEnd + 1;

        if (sample.length() == 0) {
            continue;
        }

        packet += sample;
        packet += '\n';

        samplesInPacket++;

        if (samplesInPacket >= SAMPLES_PER_PACKET ||
            lineStart >= frameBuffer.length()) {

            String datagram = "FRAME,";

            datagram += frameNumber;
            datagram += ",";
            datagram += sampleCount;
            datagram += ",";
            datagram += packetIndex;
            datagram += ",";
            datagram += totalPackets;
            datagram += "\n";
            datagram += packet;

            if (!sendUDP(datagram)) {

                Serial.printf(
                    "UDP send failed: frame %lu, packet %d\n",
                    frameNumber,
                    packetIndex
                );
            }
            else {

                // Indicate successful UDP send
                setBlueLed(true);

                blueLedStartTime = millis();
                blueLedActive = true;
            }

            packetIndex++;
            samplesInPacket = 0;
            packet = "";
        }
    }

    Serial.printf(
        "Frame %lu | Samples: %d | Packets: %d\n",
        frameNumber,
        sampleCount,
        totalPackets
    );
}


// --------------------------------------------------
// Setup
// --------------------------------------------------

void setup() {

    Serial.begin(115200);

    // Initialize external LEDs
    pinMode(GREEN_LED_PIN, OUTPUT);
    pinMode(BLUE_LED_PIN, OUTPUT);

    setGreenLed(false);
    setBlueLed(false);

    // Initialize GSR
    pinMode(GSR_PIN, INPUT);

    analogReadResolution(12);
    analogSetAttenuation(ADC_11db);

    delay(1500);

    Serial.println("\n================================");
    Serial.println("  GSR & Motion Tracker (S3)");
    Serial.println("================================");

    // Initialize IMU
    initIMU();

    // Initialize Wi-Fi and discover server
    initWiFi();

    // Green LED ON after initialization
    setGreenLed(true);

    frameBuffer.reserve(7000);

    lastSampleTime = millis();

    Serial.println("Sample rate: 50 Hz");
    Serial.println("Samples/frame: 50");
    Serial.println("Samples/UDP packet: 10");

    Serial.printf("GSR pin: GPIO %d\n", GSR_PIN);
    Serial.printf("Green LED: GPIO %d\n", GREEN_LED_PIN);
    Serial.printf("Blue LED: GPIO %d\n", BLUE_LED_PIN);

    Serial.println("Starting collection...\n");
}


// --------------------------------------------------
// Main loop
// --------------------------------------------------

void loop() {

    updateStatusLeds();

    unsigned long now = millis();

    if (now - lastSampleTime >= SAMPLE_INTERVAL_MS) {

        lastSampleTime += SAMPLE_INTERVAL_MS;

        // Read IMU
        String sample = readIMU();

        // Read GSR
        int gsrValue = analogRead(GSR_PIN);

        // Append GSR as ninth field
        sample += ",";
        sample += String(gsrValue);

        // Store sample
        frameBuffer += sample;
        frameBuffer += '\n';

        sampleCount++;

        // Send complete frame
        if (sampleCount >= SAMPLES_PER_FRAME) {

            frameNumber++;

            sendFrame();

            frameBuffer = "";
            sampleCount = 0;
        }
    }
}
