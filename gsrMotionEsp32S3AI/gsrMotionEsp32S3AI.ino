#include <Arduino.h>
#include <cstdio>
#include <cstring>

#include <Chirale_TensorFlowLite.h>
#include "tensorflow/lite/micro/all_ops_resolver.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/schema/schema_generated.h"

#include "imu.h"
#include "safenet_model.h"
#include "firebase.h"

// ==================================================
// CONFIGURATION
// ==================================================

#define SAMPLE_RATE_HZ 50
#define SAMPLE_INTERVAL_MS (1000 / SAMPLE_RATE_HZ)

// GPIO configuration
#define GREEN_LED_PIN 5
#define BLUE_LED_PIN 6

#define BLUE_LED_DURATION_MS 100

// ==================================================
// LED VARIABLES
// ==================================================

static unsigned long blueLedStartTime = 0;
static bool blueLedActive = false;

// ==================================================
// TENSORFLOW LITE CONFIGURATION
// ==================================================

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

// ==================================================
// LED CONTROL
// ==================================================

void setGreenLed(bool on) {
    digitalWrite(GREEN_LED_PIN, on ? HIGH : LOW);
}

void setBlueLed(bool on) {
    digitalWrite(BLUE_LED_PIN, on ? HIGH : LOW);
}

void blinkBlueLed() {

    setBlueLed(true);

    blueLedStartTime = millis();
    blueLedActive = true;
}

void updateStatusLeds() {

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

    Serial.println("Loading TFLite Micro model...");

    tfl_model = tflite::GetModel(
        g_safenet_model_data
    );

    // Check model schema compatibility
    if (tfl_model->version() != TFLITE_SCHEMA_VERSION) {

        Serial.println("ERROR: TFLite schema mismatch!");

        while (true) {
            delay(100);
        }
    }

    static tflite::MicroInterpreter static_interpreter(
        tfl_model,
        resolver,
        tensor_arena,
        kTensorArenaSize
    );

    interpreter = &static_interpreter;

    // Allocate model tensors
    if (interpreter->AllocateTensors() != kTfLiteOk) {

        Serial.println("ERROR: AllocateTensors() failed!");
        Serial.println("Increase kTensorArenaSize.");

        while (true) {
            delay(100);
        }
    }

    input_tensor = interpreter->input(0);
    output_tensor = interpreter->output(0);

    Serial.printf(
        "Model size: %u bytes\n",
        g_safenet_model_data_len
    );

    Serial.printf(
        "Tensor arena: %u / %d bytes used\n",
        (unsigned int)interpreter->arena_used_bytes(),
        kTensorArenaSize
    );

    Serial.println("TFLite Micro ready.");
}

// ==================================================
// RUN AI INFERENCE
// ==================================================

void runInference() {

    // Copy normalized sliding window into model
    std::memcpy(
        input_tensor->data.f,
        window_buffer,
        MODEL_WINDOW_SIZE *
        MODEL_NUM_CHANNELS *
        sizeof(float)
    );

    // Execute AI model
    if (interpreter->Invoke() != kTfLiteOk) {

        Serial.println("Inference failed!");
        return;
    }

    // Blink blue LED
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

    // Get predicted activity
    const char* label = ACTIVITY_LABELS[best_idx];

    // Convert probability to percentage
    float confidence = best_prob * 100.0f;

    // Print prediction and confidence
    Serial.printf(
        "Prediction: %s | Confidence: %.2f%%\n",
        label,
        confidence
    );

    // ==============================================
    // SEND OUTPUT TO FIREBASE
    // ==============================================

    sendToFirebase(label, confidence);
}

// ==================================================
// SETUP
// ==================================================

void setup() {

    Serial.begin(115200);

    // Initialize LEDs
    pinMode(GREEN_LED_PIN, OUTPUT);
    pinMode(BLUE_LED_PIN, OUTPUT);

    setGreenLed(false);
    setBlueLed(false);

    // Wait for USB serial connection
    unsigned long serialStart = millis();

    while (!Serial &&
           millis() - serialStart < 3000) {

        delay(10);
    }

    delay(300);

    Serial.println();
    Serial.println("=================================");
    Serial.println(" SafeNet Activity Recognition");
    Serial.println(" On-Device AI + Firebase");
    Serial.println("=================================");

    // Initialize and calibrate MPU6050
    Serial.println("Initializing MPU6050...");
    initIMU();

    // Initialize TensorFlow Lite
    initTFLite();

    // ==============================================
    // INITIALIZE WIFI AND FIREBASE
    // ==============================================

    Serial.println("Initializing Firebase...");

    initFirebase();

    Serial.println("---------------------------------");

    Serial.printf(
        "Sample rate: %d Hz\n",
        SAMPLE_RATE_HZ
    );

    Serial.printf(
        "Window size: %d samples\n",
        MODEL_WINDOW_SIZE
    );

    Serial.printf(
        "Step size: %d samples\n",
        MODEL_STEP_SIZE
    );

    Serial.println("Starting activity recognition...");
    Serial.println("---------------------------------");

    // Device ready
    setGreenLed(true);

    last_sample_time = millis();
}

// ==================================================
// MAIN LOOP
// ==================================================

void loop() {

    // Non-blocking LED update
    updateStatusLeds();

    unsigned long now = millis();

    // Sample IMU at 50 Hz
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

        // Apply StandardScaler normalization
        for (int c = 0; c < MODEL_NUM_CHANNELS; c++) {

            window_buffer[buffered_samples][c] =
                (raw[c] - SCALER_MEAN[c]) /
                SCALER_SCALE[c];
        }

        buffered_samples++;

        // Run inference when window is full
        if (buffered_samples >= MODEL_WINDOW_SIZE) {

            runInference();

            // Shift sliding window
            // Maintain 50% overlap
            std::memmove(
                window_buffer[0],
                window_buffer[MODEL_STEP_SIZE],
                (MODEL_WINDOW_SIZE - MODEL_STEP_SIZE) *
                MODEL_NUM_CHANNELS *
                sizeof(float)
            );

            buffered_samples =
                MODEL_WINDOW_SIZE - MODEL_STEP_SIZE;
        }
    }
}