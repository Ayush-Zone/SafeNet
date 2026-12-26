#include "firebaseComm.h"
#include "firebaseRoots.h"
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/queue.h>
#include <time.h>
#include <math.h>
#include <string.h>

namespace {
const char* DEVICE_ID = "VG_001";
const char* FIREBASE_RTDB_URL =
    "https://jcsti-bit-default-rtdb.asia-southeast1.firebasedatabase.app";
// Optional Firebase ID token. Empty = unauthenticated request.
// Production firmware needs secure provisioning and token refresh.
const char* FIREBASE_AUTH = "";

struct Payload { char json[640]; };
QueueHandle_t latestQueue = nullptr;
constexpr time_t MIN_VALID_TIME = 1704067200; // 2024-01-01 UTC

void uploadTask(void*) {
    bool clockStarted = false;
    Payload item;
    String url = String(FIREBASE_RTDB_URL) + "/devices/" + DEVICE_ID + "/current.json";
    if (strlen(FIREBASE_AUTH) > 0) url += String("?auth=") + FIREBASE_AUTH;

    for (;;) {
        if (WiFi.status() != WL_CONNECTED) {
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }
        if (!clockStarted) {
            configTime(0, 0, "time.google.com", "pool.ntp.org");
            clockStarted = true;
        }
        // Certificate validation requires a real wall clock.
        if (time(nullptr) < MIN_VALID_TIME) {
            Serial.println("Firebase: waiting for NTP time sync");
            vTaskDelay(pdMS_TO_TICKS(5000));
            continue;
        }
        if (xQueueReceive(latestQueue, &item, pdMS_TO_TICKS(500)) != pdTRUE) continue;
        if (WiFi.status() != WL_CONNECTED) continue;

        WiFiClientSecure client;
        client.setCACert(FIREBASE_ROOT_CA);
        client.setHandshakeTimeout(10); // seconds
        HTTPClient http;
        http.setConnectTimeout(5000);
        http.setTimeout(5000);
        http.setReuse(false);
        if (!http.begin(client, url)) {
            Serial.println("Firebase: HTTPS initialization failed");
        } else {
            http.addHeader("Content-Type", "application/json");
            int code = http.PATCH(String(item.json));
            if (code >= 200 && code < 300) {
                Serial.printf("Firebase: data uploaded successfully (HTTP %d)\n", code);
            } else {
                // Avoid printing response bodies or token-bearing URLs.
                Serial.printf("Firebase: upload failed (%d)\n", code);
                if (code == 401 || code == 403) {
                    Serial.println("Firebase: check authentication and RTDB rules");
                } else if (code < 0) {
                    Serial.println("Firebase: check network, clock and TLS certificate chain");
                }
            }
            http.end();
        }
        // At most one latest reading is buffered; no replay of stale readings.
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}
} // namespace

bool firebaseBegin() {
    if (latestQueue) return true;
    latestQueue = xQueueCreate(1, sizeof(Payload));
    if (!latestQueue) return false;
    // ESP32-S3: separate from the default Arduino loop on Core 1.
    if (xTaskCreatePinnedToCore(uploadTask, "firebase", 16384, nullptr,
                               1, nullptr, 0) != pdPASS) {
        vQueueDelete(latestQueue);
        latestQueue = nullptr;
        return false;
    }
    return true;
}

void firebaseQueueSnapshot(uint16_t gsr, bool baselineReady,
                           float referenceMin, float referenceMax, float baseline,
                           int hr, int spo2, uint32_t lm35Mv,
                           const char* prediction, bool predictionValid,
                           float confidence) {
    if (!latestQueue) return;
    char hrText[16] = "null", spo2Text[16] = "null", confidenceText[24] = "null";
    if (hr >= 0) snprintf(hrText, sizeof(hrText), "%d", hr);
    if (spo2 >= 0) snprintf(spo2Text, sizeof(spo2Text), "%d", spo2);
    if (predictionValid && isfinite(confidence))
        snprintf(confidenceText, sizeof(confidenceText), "%.2f", (double)confidence);
    char minText[24] = "null", maxText[24] = "null", baselineText[24] = "null";
    if (baselineReady && isfinite(referenceMin) && isfinite(referenceMax) && isfinite(baseline)) {
        snprintf(minText, sizeof(minText), "%.2f", (double)referenceMin);
        snprintf(maxText, sizeof(maxText), "%.2f", (double)referenceMax);
        snprintf(baselineText, sizeof(baselineText), "%.2f", (double)baseline);
    }
    // prediction is supplied only by gsrGetPrediction(): fixed JSON-safe strings.
    Payload item = {};
    int len = snprintf(item.json, sizeof(item.json),
        "{\"device_id\":\"%s\",\"gsr\":%u,"
        "\"gsr_ref_min\":%s,\"gsr_ref_max\":%s,\"gsr_baseline\":%s,"
        "\"hr\":%s,\"spo2\":%s,"
        "\"lm35_mv\":%lu,\"temperature\":%.2f,\"prediction\":\"%s\","
        "\"confidence\":%s,\"wifi_connected\":true,"
        "\"timestamp\":{\".sv\":\"timestamp\"}}",
        DEVICE_ID, (unsigned)gsr, minText, maxText, baselineText,
        hrText, spo2Text, (unsigned long)lm35Mv,
        (double)lm35Mv / 10.0, prediction, confidenceText);
    if (len > 0 && (size_t)len < sizeof(item.json)) {
        xQueueOverwrite(latestQueue, &item);
    }
}
