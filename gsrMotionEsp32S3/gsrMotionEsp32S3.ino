
#include <Arduino.h>
#include <cstdio>
#include <cstring>

#include <Chirale_TensorFlowLite.h>
#include "tensorflow/lite/micro/all_ops_resolver.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/schema/schema_generated.h"

#include "imu.h"
#include "safenet_model.h"

// ==================================================
// CONFIGURATION
// ==================================================

// 0 = Standalone local AI inference
// 1 = Local AI inference + Wi-Fi UDP transmission
#define ENABLE_WIFI_UDP 0

#if ENABLE_WIFI_UDP
#include "wifiComm.h"
#endif

#define SAMPLE_RATE_HZ 50
#define SAMPLE_INTERVAL_MS (1000 / SAMPLE_RATE_HZ)

// GPIO configuration
#define GSR_PIN 4
#define GREEN_LED_PIN 5
#define BLUE_LED_PIN 6

// Blue LED blink duration
#define BLUE_LED_DURATION_MS 100


// ==================================================
// LED VARIABLES
// ==================================================

static unsigned long blueLedStartTime = 0;
static bool blueLedActive = false;


// ==================================================
// TENSORFLOW LITE CONFIGURATION
// ==================================================

// 64 KB internal SRAM tensor arena
constexpr int kTensorArenaSize = 64 * 1024;

alignas(16) static uint8_t tensor_arena[kTensorArenaSize];

static tflite::AllOpsResolver resolver;

static const tflite::Model* tfl_model = nullptr;

static tflite::MicroInterpreter* interpreter = nullptr;

static TfLiteTensor* input_tensor = nullptr;
static TfLiteTensor* output_tensor = nullptr;


// ==================================================
// SLIDING WINDOW VARIABLES
// ==================================================

// 100 samples x 6 IMU channels
// 2-second window at 50 Hz
static float window_buffer
    [MODEL_WINDOW_SIZE]
    [MODEL_NUM_CHANNELS];

static int buffered_samples = 0;

static unsigned long last_sample_time = 0;
static unsigned long prediction_count = 0;


// ==================================================
// LED CONTROL
// ==================================================

void setGreenLed(bool on) {
    digitalWrite(
        GREEN_LED_PIN,
        on ? HIGH : LOW
    );
}

void setBlueLed(bool on) {
    digitalWrite(
        BLUE_LED_PIN,
        on ? HIGH : LOW
    );
}

void blinkBlueLed() {

    setBlueLed(true);

    blueLedStartTime = millis();
    blueLedActive = true;
}

void updateStatusLeds() {

    // Non-blocking blue LED timer
    if (blueLedActive &&
        millis() - blueLedStartTime >= BLUE_LED_DURATION_MS) {

        setBlueLed(false);

        blueLedActive = false;
    }
}


// ==================================================
// INITIALIZE TENSORFLOW LITE
// ==================================================

void initTFLite() {

    Serial.println(
        "[2/3] Loading TFLite Micro model..."
    );

    tfl_model = tflite::GetModel(
        g_safenet_model_data
    );

    // Check model schema compatibility
    if (tfl_model->version() != TFLITE_SCHEMA_VERSION) {

        Serial.printf(
            "ERROR: TFLite schema mismatch "
            "(model=%lu vs runtime=%d)\n",
            (unsigned long)tfl_model->version(),
            TFLITE_SCHEMA_VERSION
        );

        while (true) {
            delay(100);
        }
    }

    // Create TensorFlow Lite Micro interpreter
    static tflite::MicroInterpreter static_interpreter(
        tfl_model,
        resolver,
        tensor_arena,
        kTensorArenaSize
    );

    interpreter = &static_interpreter;

    // Allocate model tensors
    if (interpreter->AllocateTensors() != kTfLiteOk) {

        Serial.println(
            "ERROR: AllocateTensors() failed!"
        );

        Serial.println(
            "Increase kTensorArenaSize."
        );

        while (true) {
            delay(100);
        }
    }

    // Get model input and output tensors
    input_tensor = interpreter->input(0);
    output_tensor = interpreter->output(0);

    Serial.printf(
        "      Model size:   %u bytes\n",
        g_safenet_model_data_len
    );

    Serial.printf(
        "      Tensor arena: %u / %d bytes used\n",
        (unsigned int)interpreter->arena_used_bytes(),
        kTensorArenaSize
    );

    Serial.printf(
        "      Input shape:  (%d, %d, %d)\n",
        input_tensor->dims->data[0],
        input_tensor->dims->data[1],
        input_tensor->dims->data[2]
    );

    Serial.printf(
        "      Output shape: (%d, %d)\n",
        output_tensor->dims->data[0],
        output_tensor->dims->data[1]
    );

    Serial.println(
        "      TFLite Micro ready."
    );
}


// ==================================================
// RUN AI INFERENCE
// ==================================================

void runInference(int latest_gsr) {

    // Copy normalized sliding window into model input
    std::memcpy(
        input_tensor->data.f,
        window_buffer,
        MODEL_WINDOW_SIZE
        * MODEL_NUM_CHANNELS
        * sizeof(float)
    );

    // Measure inference time
    uint32_t t0 = micros();

    // Execute AI model
    if (interpreter->Invoke() != kTfLiteOk) {

        Serial.println("Inference failed!");

        return;
    }

    uint32_t infer_us = micros() - t0;

    // Blink blue LED after successful inference
    blinkBlueLed();

    // Find class with highest probability
    int best_idx = 0;

    float best_prob = output_tensor->data.f[0];

    for (int i = 1; i < MODEL_NUM_CLASSES; i++) {

        if (output_tensor->data.f[i] > best_prob) {

            best_prob = output_tensor->data.f[i];

            best_idx = i;
        }
    }

    prediction_count++;

    // Get predicted activity label
    const char* label = ACTIVITY_LABELS[best_idx];

    // Convert probability to percentage
    float confidence = best_prob * 100.0f;

    // Print prediction to Serial Monitor
    Serial.printf(
        "#%lu | %s (%.1f%%) | GSR: %d | "
        "Inference: %lu us\n",
        prediction_count,
        label,
        confidence,
        latest_gsr,
        (unsigned long)infer_us
    );


// ==================================================
// OPTIONAL WIFI UDP TRANSMISSION
// ==================================================

#if ENABLE_WIFI_UDP

    char msg[96];

    std::snprintf(
        msg,
        sizeof(msg),
        "PRED,%lu,%s,%.2f,%d\n",
        prediction_count,
        label,
        confidence,
        latest_gsr
    );

    sendUDP(String(msg));

#endif

}


// ==================================================
// SETUP
// ==================================================

void setup() {

    Serial.begin(115200);

    // Initialize external LEDs
    pinMode(GREEN_LED_PIN, OUTPUT);
    pinMode(BLUE_LED_PIN, OUTPUT);

    // Both LEDs OFF during initialization
    setGreenLed(false);
    setBlueLed(false);

    // Initialize GSR analog input
    pinMode(GSR_PIN, INPUT);

    // 12-bit ADC: 0-4095
    analogReadResolution(12);

    // ADC attenuation
    analogSetAttenuation(ADC_11db);

    // Wait for native USB CDC serial connection
    unsigned long serialStart = millis();

    while (!Serial &&
           millis() - serialStart < 3000) {

        delay(10);
    }

    delay(300);

    Serial.println(
        "\n========================================="
    );

    Serial.println(
        "  GSR & Motion Tracker + On-Device AI"
    );

    Serial.println(
        "========================================="
    );

    // Display ESP32 hardware information
    Serial.printf(
        "Chip:  %s (Rev %d)\n",
        ESP.getChipModel(),
        ESP.getChipRevision()
    );

    Serial.printf(
        "Flash: %.2f MB\n",
        ESP.getFlashChipSize() /
        (1024.0f * 1024.0f)
    );

    if (psramFound()) {

        Serial.printf(
            "PSRAM: %.2f MB detected\n",
            ESP.getPsramSize() /
            (1024.0f * 1024.0f)
        );

    } else {

        Serial.println(
            "PSRAM: Not detected"
        );
    }

    Serial.println(
        "-----------------------------------------"
    );

    // Initialize and calibrate IMU
    Serial.println(
        "[1/3] Initializing MPU6050 IMU..."
    );

    initIMU();

    // Initialize TensorFlow Lite
    initTFLite();

    // Display StandardScaler parameters
    Serial.println(
        "[3/3] Verifying StandardScaler parameters..."
    );

    Serial.printf(
        "      Mean:  "
        "[%.3f, %.3f, %.3f, %.3f, %.3f, %.3f]\n",
        SCALER_MEAN[0],
        SCALER_MEAN[1],
        SCALER_MEAN[2],
        SCALER_MEAN[3],
        SCALER_MEAN[4],
        SCALER_MEAN[5]
    );

    Serial.printf(
        "      Scale: "
        "[%.3f, %.3f, %.3f, %.3f, %.3f, %.3f]\n",
        SCALER_SCALE[0],
        SCALER_SCALE[1],
        SCALER_SCALE[2],
        SCALER_SCALE[3],
        SCALER_SCALE[4],
        SCALER_SCALE[5]
    );

    // Initialize optional Wi-Fi
#if ENABLE_WIFI_UDP

    initWiFi();

#endif

    Serial.println(
        "-----------------------------------------"
    );

    Serial.printf(
        "Sample rate: %d Hz\n",
        SAMPLE_RATE_HZ
    );

    Serial.printf(
        "Window size: %d samples (2.0s)\n",
        MODEL_WINDOW_SIZE
    );

    Serial.printf(
        "Step size:   %d samples (1.0s)\n",
        MODEL_STEP_SIZE
    );

    Serial.printf(
        "GSR pin:     GPIO %d "
        "(initial reading: %d)\n",
        GSR_PIN,
        analogRead(GSR_PIN)
    );

    Serial.printf(
        "Green LED:   GPIO %d\n",
        GREEN_LED_PIN
    );

    Serial.printf(
        "Blue LED:    GPIO %d\n",
        BLUE_LED_PIN
    );

    Serial.println(
        "Starting collection "
        "(buffering initial 2s window)...\n"
    );

    // Device successfully initialized
    setGreenLed(true);

    // Start sampling timer
    last_sample_time = millis();
}


// ==================================================
// MAIN LOOP
// ==================================================

void loop() {

    // Update LED without blocking sensor sampling
    updateStatusLeds();

    unsigned long now = millis();

    // Sample IMU and GSR at 50 Hz
    if (now - last_sample_time >= SAMPLE_INTERVAL_MS) {

        last_sample_time += SAMPLE_INTERVAL_MS;

        // Read calibrated IMU CSV
        // Format: millis,ax,ay,az,gx,gy,gz,temp
        String sample = readIMU();

        float raw[MODEL_NUM_CHANNELS];

        // Extract six IMU channels
        int parsed = std::sscanf(
            sample.c_str(),
            "%*lu,%f,%f,%f,%f,%f,%f",
            &raw[0],
            &raw[1],
            &raw[2],
            &raw[3],
            &raw[4],
            &raw[5]
        );

        // Ignore invalid samples
        if (parsed != MODEL_NUM_CHANNELS) {

            return;
        }

        // Read GSR analog value (0-4095)
        int gsr_value = analogRead(GSR_PIN);

        // Apply StandardScaler normalization
        for (int c = 0; c < MODEL_NUM_CHANNELS; c++) {

            window_buffer[buffered_samples][c] =
                (raw[c] - SCALER_MEAN[c]) /
                SCALER_SCALE[c];
        }

        buffered_samples++;

        // Run inference after collecting 100 samples
        if (buffered_samples >= MODEL_WINDOW_SIZE) {

            runInference(gsr_value);

            // Shift sliding window by 50 samples
            // Maintain 50% overlap
            std::memmove(
                window_buffer[0],
                window_buffer[MODEL_STEP_SIZE],
                (MODEL_WINDOW_SIZE - MODEL_STEP_SIZE)
                * MODEL_NUM_CHANNELS
                * sizeof(float)
            );

            buffered_samples =
                MODEL_WINDOW_SIZE - MODEL_STEP_SIZE;
        }
    }
}
