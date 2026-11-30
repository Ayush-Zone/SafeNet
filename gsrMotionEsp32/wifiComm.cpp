#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <WiFiManager.h>

#include "wifiComm.h"

const uint16_t UDP_PORT = 5000;
IPAddress serverIP;
bool serverFound = false;

WiFiUDP udp;

void discoverServer() {
    Serial.println("Searching for SafeNet server...");
    char reply[32];

    while (!serverFound) {
        // Broadcast discovery ping
        udp.beginPacket(WiFi.broadcastIP(), UDP_PORT);
        udp.print("DISCOVER_SAFENET");
        udp.endPacket();

        // Wait up to 1 second for a reply
        unsigned long start = millis();
        while (millis() - start < 1000) {
            int packetSize = udp.parsePacket();
            if (packetSize > 0) {
                int len = udp.read(reply, sizeof(reply) - 1);
                reply[len] = '\0';
                if (String(reply) == "SAFENET_OK") {
                    serverIP = udp.remoteIP();
                    serverFound = true;
                    Serial.print("Server found at: ");
                    Serial.println(serverIP);
                    return;
                }
            }
            delay(10);
        }
        Serial.print(".");
    }
}

void initWiFi() {
    Serial.println("\nStarting WiFiManager...");
    WiFi.mode(WIFI_STA);

    WiFiManager wm;

    // Optional: uncomment the line below to wipe saved Wi-Fi credentials on boot
    // wm.resetSettings();

    // Tries saved Wi-Fi first; if unavailable, opens an AP named "SafeNet-Setup"
    bool connected = wm.autoConnect("SafeNet-Setup");

    if (!connected) {
        Serial.println("Failed to connect. Restarting ESP32...");
        delay(2000);
        ESP.restart();
    }

    Serial.println("\nWiFi connected!");
    Serial.print("ESP32 IP: ");
    Serial.println(WiFi.localIP());

    udp.begin(UDP_PORT);
    discoverServer();
    Serial.println("UDP ready.");
}

bool sendUDP(const String &data) {
    if (WiFi.status() != WL_CONNECTED || !serverFound) {
        return false;
    }

    udp.beginPacket(serverIP, UDP_PORT);
    udp.print(data);
    return udp.endPacket() == 1;
}