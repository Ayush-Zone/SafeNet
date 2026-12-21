import os
import joblib
import numpy as np
import tensorflow as tf

DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(DIR, "vitalguard_cnn.keras")
SCALER_PATH = os.path.join(DIR, "sensor_scaler.pkl")
TFLITE_PATH = os.path.join(DIR, "vitalguard_cnn.tflite")
HEADER_PATH = os.path.join(DIR, "safenet_model.h")

LABELS = ["Falling", "Sitting", "Sleeping", "Standing", "Still", "Walking"]


def main():
    # 1. Load Keras model and StandardScaler
    model = tf.keras.models.load_model(MODEL_PATH)
    scaler = joblib.load(SCALER_PATH)

    # 2. Convert to Float32 TFLite (automatically folds BatchNorm into Conv1D)
    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    tflite_model = converter.convert()

    with open(TFLITE_PATH, "wb") as f:
        f.write(tflite_model)

    # 3. Verify TFLite output matches Keras output
    interpreter = tf.lite.Interpreter(model_content=tflite_model)
    interpreter.allocate_tensors()
    in_details = interpreter.get_input_details()[0]
    out_details = interpreter.get_output_details()[0]

    rng = np.random.default_rng(42)
    test_x = rng.standard_normal((1, 100, 6)).astype(np.float32)

    keras_out = model.predict(test_x, verbose=0)
    interpreter.set_tensor(in_details["index"], test_x)
    interpreter.invoke()
    tflite_out = interpreter.get_tensor(out_details["index"])

    max_diff = float(np.max(np.abs(keras_out - tflite_out)))
    print(f"TFLite size: {len(tflite_model) / 1024:.2f} KB | Max diff vs Keras: {max_diff:.2e}")

    # 4. Write C++ header with StandardScaler stats + TFLite FlatBuffer
    means = ", ".join(f"{float(v):.8f}f" for v in scaler.mean_)
    scales = ", ".join(f"{float(v):.8f}f" for v in scaler.scale_)
    labels_c = ", ".join(f'"{lbl}"' for lbl in LABELS)

    hex_lines = []
    for i in range(0, len(tflite_model), 16):
        chunk = ", ".join(f"0x{b:02x}" for b in tflite_model[i : i + 16])
        hex_lines.append("    " + chunk)
    hex_body = ",\n".join(hex_lines)

    header_code = f"""#pragma once
#include <cstdint>

constexpr int MODEL_WINDOW_SIZE = 100;
constexpr int MODEL_STEP_SIZE = 50;
constexpr int MODEL_NUM_CHANNELS = 6;
constexpr int MODEL_NUM_CLASSES = 6;

// StandardScaler parameters extracted from sensor_scaler.pkl
constexpr float SCALER_MEAN[MODEL_NUM_CHANNELS] = {{{means}}};
constexpr float SCALER_SCALE[MODEL_NUM_CHANNELS] = {{{scales}}};

// Output indices 0..5 -> CSV labels 1..6
constexpr const char* ACTIVITY_LABELS[MODEL_NUM_CLASSES] = {{{labels_c}}};

// Quantization-free Float32 TFLite FlatBuffer ({len(tflite_model)} bytes)
alignas(16) const unsigned char g_safenet_model_data[] = {{
{hex_body}
}};

const unsigned int g_safenet_model_data_len = {len(tflite_model)};
"""

    with open(HEADER_PATH, "w", encoding="utf-8") as f:
        f.write(header_code)

    print(f"Generated {HEADER_PATH} successfully.")


if __name__ == "__main__":
    main()