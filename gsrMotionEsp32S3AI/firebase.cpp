#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <WiFiManager.h>

#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/queue.h>

#include <cmath>
#include <cstdio>

#include "firebase.h"

// ==========================================
// FIREBASE CONFIGURATION
// ==========================================

static const char* DEVICE_ID = "ACT_001";

static const char* FIREBASE_RTDB_URL =
    "https://jcsti-bit-default-rtdb.asia-southeast1.firebasedatabase.app";

static const char* FIREBASE_AUTH = "";

// ==========================================
// DATA STRUCTURE
// ==========================================

struct ActivityData {
    char prediction[24];
    float confidence;
};

static QueueHandle_t firebaseQueue = nullptr;

// ==========================================
// UPLOAD DATA TO FIREBASE
// ==========================================

static void uploadToFirebase(const ActivityData& data) {

    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("Firebase: WiFi disconnected");
        return;
    }

    String url = String(FIREBASE_RTDB_URL) +
                 "/devices/" + DEVICE_ID + "/current.json";

    if (FIREBASE_AUTH[0] != '\0') {
        url += String("?auth=") + FIREBASE_AUTH;
    }

    // Create JSON payload
    char payload[128];

    snprintf(
        payload,
        sizeof(payload),
        "{\"prediction\":\"%s\",\"confidence\":%.2f}",
        data.prediction,
        data.confidence
    );

    WiFiClientSecure client;

    // Testing only
    client.setInsecure();

    HTTPClient http;

    http.setConnectTimeout(5000);
    http.setTimeout(5000);

    if (!http.begin(client, url)) {
        Serial.println("Firebase: HTTP initialization failed");
        return;
    }

    http.addHeader("Content-Type", "application/json");

    int code = http.PATCH(String(payload));

    if (code >= 200 && code < 300) {

        Serial.println("Firebase: data uploaded successfully");

    } else {

        Serial.printf(
            "Firebase: upload failed (%d)\n",
            code
        );
    }

    http.end();
}

// ==========================================
// FIREBASE BACKGROUND TASK
// ==========================================

static void firebaseTask(void* parameter) {

    ActivityData data;

    for (;;) {

        if (xQueueReceive(
                firebaseQueue,
                &data,
                portMAX_DELAY
            ) == pdTRUE) {

            uploadToFirebase(data);
        }
    }
}

// ==========================================
// INITIALIZE FIREBASE AND WIFI
// ==========================================

void initFirebase() {

    if (firebaseQueue != nullptr) return;

    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);

    if (WiFi.status() != WL_CONNECTED) {

        WiFiManager wm;

        wm.setConnectTimeout(15);
        wm.setConfigPortalTimeout(180);

        if (!wm.autoConnect("SafeNet-Activity-Setup")) {

            Serial.println(
                "Firebase: WiFi setup failed; local AI continues"
            );
        }
    }

    if (WiFi.status() == WL_CONNECTED) {

        Serial.print("WiFi connected: ");
        Serial.println(WiFi.localIP());
    }

    // Create queue for latest prediction
    firebaseQueue = xQueueCreate(
        1,
        sizeof(ActivityData)
    );

    if (firebaseQueue == nullptr) {

        Serial.println("Firebase: queue creation failed");
        return;
    }

    // Run Firebase task on Core 0
    if (xTaskCreatePinnedToCore(
            firebaseTask,
            "FirebaseTask",
            12288,
            nullptr,
            1,
            nullptr,
            0
        ) != pdPASS) {

        vQueueDelete(firebaseQueue);
        firebaseQueue = nullptr;

        Serial.println("Firebase: task creation failed");
    }
}

// ==========================================
// SEND MODEL OUTPUT
// ==========================================

void sendToFirebase(
    const char* prediction,
    float confidence
) {

    if (firebaseQueue == nullptr ||
        prediction == nullptr ||
        !std::isfinite(confidence)) {

        return;
    }

    ActivityData data = {};

    snprintf(
        data.prediction,
        sizeof(data.prediction),
        "%s",
        prediction
    );

    data.confidence = confidence;

    // Keep latest prediction without blocking AI
    xQueueOverwrite(firebaseQueue, &data);
}