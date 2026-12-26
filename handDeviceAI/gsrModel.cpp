
#include <Arduino.h>
#include "gsrModel.h"
#include "boardConfig.h"
#include <Chirale_TensorFlowLite.h>

#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/micro/all_ops_resolver.h"
#include "tensorflow/lite/schema/schema_generated.h"

#include <math.h>
#include <string.h>

#include "gsr_model.h"


namespace {
uint16_t latestGSR = 0;
// ================= GSR CONFIGURATION =================


#define SAMPLING_RATE 5
#define SAMPLE_INTERVAL (1000UL / SAMPLING_RATE)

#define WINDOW_DURATION 10
#define WINDOW_SIZE (WINDOW_DURATION * SAMPLING_RATE)

#define OVERLAP_PERCENT 50
#define OVERLAP_SIZE (WINDOW_SIZE * OVERLAP_PERCENT / 100)
#define STRIDE_SIZE (WINDOW_SIZE - OVERLAP_SIZE)

#define BASELINE_DURATION 30
#define BASELINE_SIZE (BASELINE_DURATION * SAMPLING_RATE)

#define MEDIAN_FILTER_SIZE 5
#define MIN_VALID_RANGE 100

#define NUM_CLASSES 3

#define SIGNAL_TIMEOUT 1000UL

#define STRESS_INCREASES_ADC true


// ================= TINYML CONFIGURATION =================

// Initial tensor arena allocation.
// Adjust according to available ESP32 RAM.

constexpr size_t TENSOR_ARENA_SIZE = 80 * 1024;

alignas(16) static uint8_t tensorArena[TENSOR_ARENA_SIZE];

const tflite::Model* model = nullptr;

tflite::MicroInterpreter* interpreter = nullptr;

TfLiteTensor* inputTensor = nullptr;
TfLiteTensor* outputTensor = nullptr;

float inputScale = 0.0f;
int inputZeroPoint = 0;

float outputScale = 0.0f;
int outputZeroPoint = 0;


// ================= CLASS CONFIGURATION =================

const char* CLASS_NAMES[NUM_CLASSES] = {
    "Relax",
    "Normal",
    "Stress"
};

const int CLASS_LABELS[NUM_CLASSES] = {
    1,
    2,
    3
};


// ================= SIGNAL BUFFERS =================

// Median filter buffer.

uint16_t medianBuffer[MEDIAN_FILTER_SIZE];

int medianCount = 0;
int medianIndex = 0;


// Baseline calibration buffer.

float baselineBuffer[BASELINE_SIZE];

int baselineCount = 0;

float baseline = 0.0f;

bool baselineReady = false;


// Adaptive reference values.

float referenceMin = 0.0f;
float referenceMax = 0.0f;


// Prediction window.

float normalizedWindow[WINDOW_SIZE];

float rawWindow[WINDOW_SIZE];

int windowCount = 0;


// ================= PREDICTION STATE =================

int predictedClass = -1;

float confidence = 0.0f;

float probabilities[NUM_CLASSES] = {
    0.0f,
    0.0f,
    0.0f
};

float movingMean = 0.0f;

unsigned long predictionCount = 0;


// ================= TIMING =================

unsigned long lastSampleTime = 0;
unsigned long lastValidSignalTime = 0;

bool signalActive = false;


// ================= ERROR HANDLER =================

void fatalError(const char* message) {

    Serial.println();
    Serial.println("================================");
    Serial.println("FATAL ERROR");
    Serial.println(message);
    Serial.println("================================");

    while (true) {
        delay(1000);
    }
}


// ================= INITIALIZE TINYML =================

void initTinyML() {

    Serial.println();
    Serial.println("Initializing TinyML model...");

    model = tflite::GetModel(gsr_model);

    if (model == nullptr) {
        fatalError("Unable to load TFLite model.");
    }

    // Validate model schema.

    if (model->version() != TFLITE_SCHEMA_VERSION) {

        Serial.print("Model schema: ");
        Serial.println(model->version());

        Serial.print("Supported schema: ");
        Serial.println(TFLITE_SCHEMA_VERSION);

        fatalError("TFLite schema mismatch.");
    }

    // Register all available operators.
    // Useful for initial model compatibility testing.

    static tflite::AllOpsResolver resolver;

    static tflite::MicroInterpreter staticInterpreter(
        model,
        resolver,
        tensorArena,
        TENSOR_ARENA_SIZE
    );

    interpreter = &staticInterpreter;

    // Allocate model tensors.

    TfLiteStatus allocateStatus =
        interpreter->AllocateTensors();

    if (allocateStatus != kTfLiteOk) {

        fatalError(
            "AllocateTensors failed. Check arena size "
            "and operator compatibility."
        );
    }

    inputTensor = interpreter->input(0);
    outputTensor = interpreter->output(0);

    if (
        inputTensor == nullptr ||
        outputTensor == nullptr
    ) {
        fatalError("Invalid model tensors.");
    }

    // ---------- VALIDATE DATA TYPES ----------

    if (inputTensor->type != kTfLiteInt8) {
        fatalError("Expected INT8 input tensor.");
    }

    if (outputTensor->type != kTfLiteInt8) {
        fatalError("Expected INT8 output tensor.");
    }

    // ---------- VALIDATE INPUT SHAPE ----------

    if (
        inputTensor->dims->size != 3 ||
        inputTensor->dims->data[0] != 1 ||
        inputTensor->dims->data[1] != WINDOW_SIZE ||
        inputTensor->dims->data[2] != 1
    ) {
        fatalError("Expected input shape [1, 50, 1].");
    }

    // ---------- VALIDATE OUTPUT SHAPE ----------

    if (
        outputTensor->dims->size != 2 ||
        outputTensor->dims->data[0] != 1 ||
        outputTensor->dims->data[1] != NUM_CLASSES
    ) {
        fatalError("Expected output shape [1, 3].");
    }

    // ---------- QUANTIZATION PARAMETERS ----------

    inputScale = inputTensor->params.scale;
    inputZeroPoint = inputTensor->params.zero_point;

    outputScale = outputTensor->params.scale;
    outputZeroPoint = outputTensor->params.zero_point;

    if (
        !isfinite(inputScale) ||
        !isfinite(outputScale) ||
        inputScale <= 0.0f ||
        outputScale <= 0.0f
    ) {
        fatalError("Invalid quantization parameters.");
    }

    // ---------- MODEL INFORMATION ----------

    Serial.println();
    Serial.println("TinyML initialized successfully.");

    Serial.print("Model size: ");
    Serial.print(gsr_model_len / 1024.0f, 2);
    Serial.println(" KB");

    Serial.print("Tensor arena: ");
    Serial.print(TENSOR_ARENA_SIZE / 1024);
    Serial.println(" KB");

    Serial.print("Input scale: ");
    Serial.println(inputScale, 8);

    Serial.print("Input zero point: ");
    Serial.println(inputZeroPoint);

    Serial.print("Output scale: ");
    Serial.println(outputScale, 8);

    Serial.print("Output zero point: ");
    Serial.println(outputZeroPoint);

    Serial.print("Free heap: ");
    Serial.print(ESP.getFreeHeap());
    Serial.println(" bytes");

    Serial.println("Model input: [1, 50, 1]");
    Serial.println("Model output: [1, 3]");
    Serial.println("Quantization: INT8");
}


// ================= RESET SIGNAL STATE =================

void resetSignalState() {

    medianCount = 0;
    medianIndex = 0;

    baselineCount = 0;
    baseline = 0.0f;

    baselineReady = false;

    referenceMin = 0.0f;
    referenceMax = 0.0f;

    windowCount = 0;

    predictedClass = -1;
    confidence = 0.0f;
    movingMean = 0.0f;

    memset(
        medianBuffer,
        0,
        sizeof(medianBuffer)
    );

    memset(
        baselineBuffer,
        0,
        sizeof(baselineBuffer)
    );

    memset(
        normalizedWindow,
        0,
        sizeof(normalizedWindow)
    );

    memset(
        rawWindow,
        0,
        sizeof(rawWindow)
    );

    memset(
        probabilities,
        0,
        sizeof(probabilities)
    );

    Serial.println("Signal state reset.");
    Serial.println("Waiting for baseline calibration.");
}


// ================= VALIDATE GSR =================

bool isValidGSR(uint16_t value) {

    // Reject ADC saturation values.

    return value > 0 && value < BoardPins::ADC_MAX;
}


// ================= MEDIAN FILTER =================

float medianFilter(uint16_t value) {

    medianBuffer[medianIndex] = value;

    medianIndex =
        (medianIndex + 1) % MEDIAN_FILTER_SIZE;

    if (medianCount < MEDIAN_FILTER_SIZE) {
        medianCount++;
    }

    uint16_t sorted[MEDIAN_FILTER_SIZE];

    for (int i = 0; i < medianCount; i++) {
        sorted[i] = medianBuffer[i];
    }

    // Insertion sort.

    for (int i = 1; i < medianCount; i++) {

        uint16_t key = sorted[i];

        int j = i - 1;

        while (j >= 0 && sorted[j] > key) {

            sorted[j + 1] = sorted[j];

            j--;
        }

        sorted[j + 1] = key;
    }

    // Odd number of samples.

    if (medianCount % 2 != 0) {

        return sorted[medianCount / 2];
    }

    // Even number of samples during startup.

    return (
        sorted[medianCount / 2 - 1] +
        sorted[medianCount / 2]
    ) / 2.0f;
}


// ================= INITIAL BASELINE =================

bool calibrateBaseline(float filteredGSR) {

    baselineBuffer[baselineCount] = filteredGSR;

    baselineCount++;

    Serial.print("Calibrating baseline: ");

    Serial.print(baselineCount);
    Serial.print("/");
    Serial.println(BASELINE_SIZE);

    if (baselineCount < BASELINE_SIZE) {

        return false;
    }

    // Calculate initial reference minimum and maximum.

    referenceMin = baselineBuffer[0];
    referenceMax = baselineBuffer[0];

    for (int i = 1; i < BASELINE_SIZE; i++) {

        float value = baselineBuffer[i];

        if (value < referenceMin) {
            referenceMin = value;
        }

        if (value > referenceMax) {
            referenceMax = value;
        }
    }

    // Adaptive baseline midpoint.

    baseline = (
        referenceMin + referenceMax
    ) / 2.0f;

    if (
        !isfinite(baseline) ||
        baseline <= 0.0f
    ) {

        baselineCount = 0;

        Serial.println("Invalid baseline. Recalibrating.");

        return false;
    }

    baselineReady = true;

    Serial.println();
    Serial.println("================================");
    Serial.println("BASELINE CALIBRATION COMPLETED");
    Serial.println("================================");

    Serial.print("Reference minimum: ");
    Serial.println(referenceMin, 2);

    Serial.print("Reference maximum: ");
    Serial.println(referenceMax, 2);

    Serial.print("Baseline: ");
    Serial.println(baseline, 2);

    Serial.print("Reference range: ");
    Serial.println(referenceMax - referenceMin, 2);

    Serial.println("Collecting prediction window.");
    Serial.println();

    return true;
}


// ================= ADAPTIVE BASELINE =================

void updateAdaptiveBaseline(float filteredGSR) {

    if (filteredGSR < referenceMin) {

        referenceMin = filteredGSR;
    }

    if (filteredGSR > referenceMax) {

        referenceMax = filteredGSR;
    }

    baseline = (
        referenceMin + referenceMax
    ) / 2.0f;
}


// ================= NORMALIZE GSR =================

float normalizeGSR(uint16_t rawGSR) {

    if (baseline <= 0.0f) {
        return NAN;
    }

    // Same external normalization formula
    // used by the training dataset.

    float normalizedGSR = (
        (static_cast<float>(rawGSR) - baseline)
        / baseline
    ) * 100.0f;

    return normalizedGSR;
}


// ================= INPUT QUANTIZATION =================

int8_t quantizeInput(
    float value,
    int& clippedSamples
) {

    float quantized = roundf(
        value / inputScale
    ) + inputZeroPoint;

    if (quantized < -128.0f) {

        quantized = -128.0f;

        clippedSamples++;
    }

    if (quantized > 127.0f) {

        quantized = 127.0f;

        clippedSamples++;
    }

    return static_cast<int8_t>(quantized);
}


// ================= OUTPUT DEQUANTIZATION =================

float dequantizeOutput(int8_t value) {

    float result = (
        static_cast<int>(value) - outputZeroPoint
    ) * outputScale;

    return result;
}


// ================= MOVING MEAN =================

float calculateMovingMean() {

    if (windowCount == 0) {
        return 0.0f;
    }

    float sum = 0.0f;

    for (int i = 0; i < windowCount; i++) {

        sum += rawWindow[i];
    }

    return sum / windowCount;
}


// ================= RUN MODEL INFERENCE =================

bool runInference() {

    if (windowCount != WINDOW_SIZE) {

        return false;
    }

    int clippedSamples = 0;

    // ---------- QUANTIZE MODEL INPUT ----------

    for (int i = 0; i < WINDOW_SIZE; i++) {

        inputTensor->data.int8[i] =
            quantizeInput(
                normalizedWindow[i],
                clippedSamples
            );
    }

    // ---------- RUN TFLITE MODEL ----------

    unsigned long inferenceStart = micros();

    TfLiteStatus invokeStatus =
        interpreter->Invoke();

    unsigned long inferenceTime =
        micros() - inferenceStart;

    if (invokeStatus != kTfLiteOk) {

        Serial.println("TinyML inference failed.");

        predictedClass = -1;
        confidence = 0.0f;

        memset(
            probabilities,
            0,
            sizeof(probabilities)
        );

        return false;
    }

    // ---------- DEQUANTIZE MODEL OUTPUT ----------

    for (int i = 0; i < NUM_CLASSES; i++) {

        probabilities[i] = dequantizeOutput(
            outputTensor->data.int8[i]
        );
    }

    // ---------- FIND PREDICTED CLASS ----------

    predictedClass = 0;

    for (int i = 1; i < NUM_CLASSES; i++) {

        if (
            probabilities[i] >
            probabilities[predictedClass]
        ) {

            predictedClass = i;
        }
    }

    confidence = (
        probabilities[predictedClass] * 100.0f
    );

    confidence = constrain(
        confidence,
        0.0f,
        100.0f
    );

    predictionCount++;

    // ---------- NORMALIZED WINDOW MEAN ----------

    float normalizedMean = 0.0f;

    for (int i = 0; i < WINDOW_SIZE; i++) {

        normalizedMean += normalizedWindow[i];
    }

    normalizedMean /= WINDOW_SIZE;

    // ---------- PRINT PREDICTION ----------

    Serial.println();
    Serial.println("================================");
    Serial.print("PREDICTION #");
    Serial.println(predictionCount);
    Serial.println("================================");

    Serial.print("State: ");
    Serial.println(CLASS_NAMES[predictedClass]);

    Serial.print("Label: ");
    Serial.println(CLASS_LABELS[predictedClass]);

    Serial.print("Confidence: ");
    Serial.print(confidence, 2);
    Serial.println("%");

    Serial.print("Raw moving mean: ");
    Serial.println(movingMean, 2);

    Serial.print("Normalized mean: ");
    Serial.print(normalizedMean, 2);
    Serial.println("%");

    Serial.print("Baseline: ");
    Serial.println(baseline, 2);

    Serial.println();
    Serial.println("Class probabilities:");

    for (int i = 0; i < NUM_CLASSES; i++) {

        Serial.print(CLASS_NAMES[i]);

        Serial.print(": ");

        Serial.print(
            probabilities[i] * 100.0f,
            2
        );

        Serial.println("%");
    }

    Serial.print("Inference time: ");

    Serial.print(
        inferenceTime / 1000.0f,
        3
    );

    Serial.println(" ms");

    Serial.print("Clipped input samples: ");
    Serial.print(clippedSamples);
    Serial.print("/");
    Serial.println(WINDOW_SIZE);

    if (clippedSamples > 0) {

        Serial.println(
            "WARNING: Input exceeded "
            "quantization range."
        );
    }

    Serial.println("================================");
    Serial.println();

    return true;
}


// ================= SLIDE PREDICTION WINDOW =================

void slideWindow() {

    // Retain the latest 25 samples.
    // Remove the oldest 25 samples.

    memmove(
        normalizedWindow,
        normalizedWindow + STRIDE_SIZE,
        OVERLAP_SIZE * sizeof(float)
    );

    memmove(
        rawWindow,
        rawWindow + STRIDE_SIZE,
        OVERLAP_SIZE * sizeof(float)
    );

    windowCount = OVERLAP_SIZE;
}


// ================= ADD SAMPLE =================

void addSample(
    uint16_t rawGSR,
    float normalizedGSR
) {

    if (!isfinite(normalizedGSR)) {

        windowCount = 0;

        return;
    }

    normalizedWindow[windowCount] =
        normalizedGSR;

    rawWindow[windowCount] =
        static_cast<float>(rawGSR);

    windowCount++;

    movingMean = calculateMovingMean();

    // Run inference immediately when
    // the 50-sample window is complete.

    if (windowCount >= WINDOW_SIZE) {

        runInference();

        // Maintain 50% overlap.

        slideWindow();
    }
}


// ================= SERIAL MONITOR =================

void printSample(
    uint16_t rawGSR,
    float filteredGSR,
    float normalizedGSR
) {

    Serial.print("Raw: ");
    Serial.print(rawGSR);

    Serial.print(" | Median: ");
    Serial.print(filteredGSR, 2);

    Serial.print(" | Mean: ");
    Serial.print(movingMean, 2);

    Serial.print(" | Baseline: ");
    Serial.print(baseline, 2);

    Serial.print(" | Normalized: ");
    Serial.print(normalizedGSR, 2);
    Serial.print("%");

    Serial.print(" | Window: ");
    Serial.print(windowCount);
    Serial.print("/");
    Serial.print(WINDOW_SIZE);

    Serial.print(" | State: ");

    if (predictedClass >= 0) {

        Serial.print(
            CLASS_NAMES[predictedClass]
        );

        Serial.print(" | Confidence: ");

        Serial.print(confidence, 2);
        Serial.println("%");

    } else {

        Serial.println("Waiting");
    }
}


// ================= PROCESS GSR SAMPLE =================

void processGSR(uint16_t rawGSR) {

    // ---------- VALIDATE SIGNAL ----------

    if (!isValidGSR(rawGSR)) {

        Serial.println("Invalid GSR signal.");

        // Do not combine samples across
        // an invalid signal interruption.

        windowCount = 0;

        predictedClass = -1;
        confidence = 0.0f;

        if (!baselineReady) {
            baselineCount = 0;
        }

        medianCount = 0;
        medianIndex = 0;

        return;
    }

    lastValidSignalTime = millis();

    signalActive = true;

    // ---------- MEDIAN FILTER ----------

    float filteredGSR = medianFilter(rawGSR);

    // ---------- BASELINE CALIBRATION ----------

    if (!baselineReady) {

        calibrateBaseline(filteredGSR);

        return;
    }

    // ---------- UPDATE ADAPTIVE BASELINE ----------

    updateAdaptiveBaseline(filteredGSR);

    // ---------- VALIDATE REFERENCE RANGE ----------

    float referenceRange = (
        referenceMax - referenceMin
    );

    if (referenceRange < MIN_VALID_RANGE) {

        windowCount = 0;

        predictedClass = -1;
        confidence = 0.0f;

        Serial.print("Insufficient reference range: ");

        Serial.print(referenceRange, 2);

        Serial.print("/");
        Serial.println(MIN_VALID_RANGE);

        return;
    }

    // ---------- NORMALIZE RAW GSR ----------

    float normalizedGSR = normalizeGSR(rawGSR);

    // ---------- UPDATE PREDICTION WINDOW ----------

    addSample(
        rawGSR,
        normalizedGSR
    );

    // ---------- SERIAL MONITOR ----------


}


// ================= SETUP =================

} // namespace

void gsrModelBegin() {



    Serial.println();
    Serial.println("================================");
    Serial.println("SAFENET GSR TINYML");
    Serial.println("ESP32 REAL-TIME INFERENCE");
    Serial.println("================================");

    // ---------- ADC CONFIGURATION ----------

    pinMode(BoardPins::GSR_PIN, INPUT);

    analogReadResolution(BoardPins::ADC_BITS);

    analogSetPinAttenuation(
        BoardPins::GSR_PIN,
        ADC_11db
    );

    // ---------- INITIALIZE MODEL ----------

    initTinyML();

    // ---------- INITIALIZE SIGNAL ----------

    resetSignalState();

    Serial.println();
    Serial.println("GSR configuration:");

    Serial.print("Sampling rate: ");
    Serial.print(SAMPLING_RATE);
    Serial.println(" Hz");

    Serial.print("Window duration: ");
    Serial.print(WINDOW_DURATION);
    Serial.println(" seconds");

    Serial.print("Window size: ");
    Serial.println(WINDOW_SIZE);

    Serial.print("Overlap: ");
    Serial.print(OVERLAP_PERCENT);
    Serial.println("%");

    Serial.print("Stride: ");
    Serial.println(STRIDE_SIZE);

    Serial.print("Prediction interval: ");
    Serial.print(
        STRIDE_SIZE / (float)SAMPLING_RATE
    );
    Serial.println(" seconds");

    Serial.print("Baseline duration: ");
    Serial.print(BASELINE_DURATION);
    Serial.println(" seconds");

    Serial.println();
    Serial.println("Place fingers on GSR electrodes.");
    Serial.println("Starting baseline calibration.");

    lastSampleTime = millis();
    lastValidSignalTime = millis();
}


// ================= MAIN LOOP =================

void gsrModelUpdate() {

    unsigned long currentTime = millis();

    // ---------- SIGNAL TIMEOUT ----------

    if (
        signalActive &&
        currentTime - lastValidSignalTime
            >= SIGNAL_TIMEOUT
    ) {

        signalActive = false;

        Serial.println();
        Serial.println("GSR signal lost.");

        resetSignalState();
    }

    // ---------- FIXED 5 HZ SAMPLING ----------

    unsigned long elapsed =
        currentTime - lastSampleTime;

    if (elapsed >= SAMPLE_INTERVAL) {

        // Discard incomplete windows if sampling
        // was delayed by at least one full interval.

        if (elapsed >= 2 * SAMPLE_INTERVAL) {

            windowCount = 0;

            predictedClass = -1;
            confidence = 0.0f;

            if (!baselineReady) {
                baselineCount = 0;
            }

            medianCount = 0;
            medianIndex = 0;

            lastSampleTime = currentTime;

            Serial.println("Sampling gap detected.");

        } else {

            lastSampleTime += SAMPLE_INTERVAL;
        }

        // Restore the inverted 12-bit GSR signal for all processing.
        uint16_t gsrValue = BoardPins::ADC_MAX - analogRead(BoardPins::GSR_PIN);
        latestGSR = gsrValue;

        processGSR(gsrValue);
    }


}

uint16_t gsrGetRaw() { return latestGSR; }
bool gsrPredictionValid() { return predictedClass >= 0; }
const char* gsrGetPrediction() { return predictedClass >= 0 ? CLASS_NAMES[predictedClass] : (baselineReady ? "Waiting for prediction" : "Calibrating"); }
float gsrGetConfidence() { return confidence; }
bool gsrBaselineReady() { return baselineReady; }
float gsrGetReferenceMin() { return referenceMin; }
float gsrGetReferenceMax() { return referenceMax; }
float gsrGetBaseline() { return baseline; }
