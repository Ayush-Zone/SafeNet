#include <Arduino.h>
#include <WiFi.h>
#include <WiFiManager.h>
#include "wifiComm.h"

void initWiFi() {
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFiManager wm;
    wm.setConnectTimeout(15);
    wm.setConfigPortalTimeout(180);
    if (wm.autoConnect("SafeNet-Setup")) {
        Serial.print("WiFi connected: ");
        Serial.println(WiFi.localIP());
    } else {
        Serial.println("WiFi unavailable; continuing offline.");
    }
}
