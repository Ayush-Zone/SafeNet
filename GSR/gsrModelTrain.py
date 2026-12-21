
import os
import re
import json
import time
import random

from pathlib import Path
from collections import Counter

os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import tensorflow as tf

from tensorflow.keras import layers, models, callbacks

from tensorflow.python.framework.convert_to_constants import (
    convert_variables_to_constants_v2
)

from sklearn.model_selection import train_test_split
from sklearn.utils.class_weight import compute_class_weight
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    ConfusionMatrixDisplay
)


# ================= CONFIGURATION =================

ROOT_DIR = Path(__file__).resolve().parent

DATA_DIR = ROOT_DIR / "gsrData"
MODEL_DIR = ROOT_DIR / "gsrModel"
TINYML_DIR = MODEL_DIR / "tinyML"

MODEL_DIR.mkdir(parents=True, exist_ok=True)
TINYML_DIR.mkdir(parents=True, exist_ok=True)

MODEL_PATH = MODEL_DIR / "gsr_1dcnn.keras"

MODEL_CONFIG_PATH = MODEL_DIR / "model_config.json"
DATASET_SPLIT_PATH = MODEL_DIR / "dataset_split.json"

TFLITE_PATH = TINYML_DIR / "gsr_model.tflite"
HEADER_PATH = TINYML_DIR / "gsr_model.h"

TINYML_CONFIG_PATH = MODEL_DIR / "tinyml_config.json"
TINYML_REPORT_PATH = MODEL_DIR / "tinyml_evaluation.txt"


# ================= TRAINING MODE =================

# True:
# Reuse existing trained Keras model.
# Skip training and perform evaluation and TinyML export.
#
# False:
# Train a new model and export TinyML files.

REUSE_EXISTING_MODEL = True


# ================= GSR CONFIGURATION =================

ADC_MAX = 4095
ADC_BITS = 12

SAMPLING_RATE = 5

WINDOW_DURATION = 10
WINDOW_SIZE = SAMPLING_RATE * WINDOW_DURATION

OVERLAP_RATIO = 0.50

OVERLAP_SIZE = int(WINDOW_SIZE * OVERLAP_RATIO)
STRIDE_SIZE = WINDOW_SIZE - OVERLAP_SIZE

BASELINE_DURATION = 30
MEDIAN_FILTER_SIZE = 5
MIN_VALID_RANGE = 100

FEATURES = ["normalizedGSR"]

NUM_FEATURES = len(FEATURES)
NUM_CLASSES = 3

CLASS_NAMES = [
    "Relax",
    "Normal",
    "Stress"
]

LABEL_MAP = {
    1: 0,
    2: 1,
    3: 2
}

REVERSE_LABEL_MAP = {
    0: 1,
    1: 2,
    2: 3
}


# ================= TRAINING PARAMETERS =================

EPOCHS = 100
BATCH_SIZE = 32
LEARNING_RATE = 0.001

TRAIN_RATIO = 0.70
VAL_RATIO = 0.15
TEST_RATIO = 0.15

MIN_WINDOWS_PER_CLASS = 10

REPRESENTATIVE_SAMPLES = 500

RANDOM_SEED = 42

random.seed(RANDOM_SEED)
np.random.seed(RANDOM_SEED)
tf.keras.utils.set_random_seed(RANDOM_SEED)


# ================= FIND CSV FILES =================

def find_csv_files():

    if not DATA_DIR.is_dir():
        raise FileNotFoundError(
            f"Dataset directory not found: {DATA_DIR}"
        )

    files = []

    for path in DATA_DIR.glob("window*.csv"):

        match = re.fullmatch(
            r"window(\d+)\.csv",
            path.name
        )

        if match and path.is_file():

            files.append(
                (int(match.group(1)), path)
            )

    # Numerical sorting.

    files.sort(key=lambda item: item[0])

    return [path for _, path in files]


# ================= LOAD DATASET =================

def load_dataset():

    csv_files = find_csv_files()

    if not csv_files:
        raise RuntimeError(
            "No window CSV files found."
        )

    X = []
    y = []
    valid_files = []

    skipped = 0

    required_columns = [
        "gsrValue",
        "baseline",
        "normalizedGSR",
        "label"
    ]

    print("\n" + "=" * 70)
    print("LOADING GSR DATASET")
    print("=" * 70)

    print(f"Dataset directory: {DATA_DIR}")
    print(f"CSV files found: {len(csv_files)}\n")

    for index, file_path in enumerate(csv_files, 1):

        try:

            df = pd.read_csv(file_path)

            # Validate required columns.

            if not all(
                col in df.columns
                for col in required_columns
            ):
                raise ValueError(
                    "Missing required columns"
                )

            # Validate window size.

            if len(df) != WINDOW_SIZE:
                raise ValueError(
                    f"Expected {WINDOW_SIZE} samples, "
                    f"found {len(df)}"
                )

            # Convert columns to numeric values.

            df[required_columns] = df[
                required_columns
            ].apply(
                pd.to_numeric,
                errors="coerce"
            )

            # Reject NaN and infinite values.

            if not np.isfinite(
                df[required_columns].to_numpy()
            ).all():
                raise ValueError(
                    "Invalid numerical values"
                )

            # Validate ADC range.

            if (
                (df["gsrValue"] <= 0) |
                (df["gsrValue"] >= ADC_MAX)
            ).any():
                raise ValueError(
                    "Invalid ADC readings"
                )

            # Validate baseline.

            if (
                (df["baseline"] <= 0) |
                (df["baseline"] >= ADC_MAX)
            ).any():
                raise ValueError(
                    "Invalid baseline"
                )

            # Each CSV must contain one class.

            labels = df["label"].unique()

            if len(labels) != 1:
                raise ValueError(
                    "Multiple labels in one window"
                )

            raw_label = labels[0]

            if raw_label not in LABEL_MAP:
                raise ValueError(
                    f"Unknown label: {raw_label}"
                )

            original_label = int(raw_label)

            # Extract normalized GSR.

            window = df[FEATURES].to_numpy(
                dtype=np.float32
            )

            if not np.isfinite(window).all():
                raise ValueError(
                    "Invalid model input values"
                )

            encoded_label = LABEL_MAP[
                original_label
            ]

            X.append(window)
            y.append(encoded_label)
            valid_files.append(file_path.name)

            print(
                f"[{index}/{len(csv_files)}] "
                f"Loaded: {file_path.name} | "
                f"Samples: {len(df)} | "
                f"Class: {CLASS_NAMES[encoded_label]}"
            )

        except Exception as error:

            skipped += 1

            print(
                f"[SKIPPED] {file_path.name}: "
                f"{error}"
            )

    if not X:
        raise RuntimeError(
            "No valid training windows found."
        )

    X = np.asarray(X, dtype=np.float32)
    y = np.asarray(y, dtype=np.int32)

    valid_files = np.asarray(valid_files)

    print("\n" + "=" * 70)
    print("DATASET SUMMARY")
    print("=" * 70)

    print(f"Valid windows: {len(X)}")
    print(f"Skipped windows: {skipped}")
    print(f"Total samples: {len(X) * WINDOW_SIZE}")

    print(f"Input shape: {X.shape}")
    print(f"Label shape: {y.shape}")

    counts = Counter(y)

    for class_id, class_name in enumerate(CLASS_NAMES):

        print(
            f"{class_name}: "
            f"{counts[class_id]} windows"
        )

    return X, y, valid_files


# ================= DATASET VALIDATION =================

def validate_dataset(y):

    counts = Counter(y)

    for class_id in range(NUM_CLASSES):

        count = counts[class_id]

        if count < MIN_WINDOWS_PER_CLASS:

            raise RuntimeError(
                f"Insufficient windows for "
                f"{CLASS_NAMES[class_id]}. "
                f"Found {count}, "
                f"minimum required: "
                f"{MIN_WINDOWS_PER_CLASS}."
            )

    if min(counts.values()) < 100:

        print(
            "\n[WARNING] Small dataset. "
            "The model may overfit."
        )


# ================= VALIDATE DATASET SPLIT =================

def validate_split(y_train, y_val, y_test):

    print("\n" + "=" * 70)
    print("DATASET SPLIT")
    print("=" * 70)

    for name, labels in [
        ("Training", y_train),
        ("Validation", y_val),
        ("Testing", y_test)
    ]:

        print(f"\n{name}: {len(labels)} windows")

        counts = Counter(labels)

        for class_id, class_name in enumerate(CLASS_NAMES):

            count = counts[class_id]

            print(f"  {class_name}: {count}")

            if count == 0:

                raise RuntimeError(
                    f"{class_name} missing from "
                    f"{name} split."
                )


# ================= CREATE DATASET SPLIT =================

def split_dataset(X, y, filenames):

    indices = np.arange(len(X))

    train_idx, temp_idx = train_test_split(
        indices,
        test_size=VAL_RATIO + TEST_RATIO,
        random_state=RANDOM_SEED,
        stratify=y
    )

    val_idx, test_idx = train_test_split(
        temp_idx,
        test_size=TEST_RATIO / (
            VAL_RATIO + TEST_RATIO
        ),
        random_state=RANDOM_SEED,
        stratify=y[temp_idx]
    )

    X_train = X[train_idx]
    y_train = y[train_idx]

    X_val = X[val_idx]
    y_val = y[val_idx]

    X_test = X[test_idx]
    y_test = y[test_idx]

    validate_split(
        y_train,
        y_val,
        y_test
    )

    split_info = {
        "train": filenames[train_idx].tolist(),
        "validation": filenames[val_idx].tolist(),
        "test": filenames[test_idx].tolist()
    }

    DATASET_SPLIT_PATH.write_text(
        json.dumps(split_info, indent=4),
        encoding="utf-8"
    )

    return (
        X_train,
        X_val,
        X_test,
        y_train,
        y_val,
        y_test
    )


# ================= LOAD EXISTING DATASET SPLIT =================

def load_existing_split(X, y, filenames):

    if not DATASET_SPLIT_PATH.is_file():

        raise FileNotFoundError(
            "Existing model found, but its original "
            "dataset_split.json is missing. "
            "Set REUSE_EXISTING_MODEL = False "
            "to train a new model."
        )

    print("\nLoading original dataset split...")

    split_info = json.loads(
        DATASET_SPLIT_PATH.read_text(
            encoding="utf-8"
        )
    )

    file_index = {
        name: index
        for index, name in enumerate(filenames)
    }

    required_keys = [
        "train",
        "validation",
        "test"
    ]

    for key in required_keys:

        if key not in split_info:
            raise RuntimeError(
                f"Invalid saved dataset split: {key}"
            )

    saved_files = (
        split_info["train"]
        + split_info["validation"]
        + split_info["test"]
    )

    if len(saved_files) != len(set(saved_files)):

        raise RuntimeError(
            "Duplicate files detected in saved split."
        )

    missing_files = [
        name
        for name in saved_files
        if name not in file_index
    ]

    if missing_files:

        raise RuntimeError(
            "Original dataset files are missing: "
            f"{missing_files[:10]}"
        )

    new_files = set(filenames) - set(saved_files)

    if new_files:

        print(
            f"[WARNING] {len(new_files)} new windows "
            "are not included in the original split."
        )

        print(
            "Set REUSE_EXISTING_MODEL = False "
            "to train using the updated dataset."
        )

    train_idx = np.asarray([
        file_index[name]
        for name in split_info["train"]
    ], dtype=np.int32)

    val_idx = np.asarray([
        file_index[name]
        for name in split_info["validation"]
    ], dtype=np.int32)

    test_idx = np.asarray([
        file_index[name]
        for name in split_info["test"]
    ], dtype=np.int32)

    X_train = X[train_idx]
    y_train = y[train_idx]

    X_val = X[val_idx]
    y_val = y[val_idx]

    X_test = X[test_idx]
    y_test = y[test_idx]

    validate_split(
        y_train,
        y_val,
        y_test
    )

    return (
        X_train,
        X_val,
        X_test,
        y_train,
        y_val,
        y_test
    )


# ================= CLASS BALANCING =================

def calculate_class_weights(y_train):

    classes = np.arange(NUM_CLASSES)

    weights = compute_class_weight(
        class_weight="balanced",
        classes=classes,
        y=y_train
    )

    class_weights = {
        int(class_id): float(weight)
        for class_id, weight in zip(
            classes,
            weights
        )
    }

    print("\nClass weights:")

    for class_id, weight in class_weights.items():

        print(
            f"{CLASS_NAMES[class_id]}: "
            f"{weight:.4f}"
        )

    return class_weights


# ================= BUILD 1D CNN =================

def build_model(X_train):

    # Adapt normalization using training data only.

    normalization = layers.Normalization(
        axis=-1,
        name="input_normalization"
    )

    normalization.adapt(X_train)

    model = models.Sequential([

        layers.Input(
            shape=(WINDOW_SIZE, NUM_FEATURES)
        ),

        normalization,

        # ---------- CNN BLOCK 1 ----------

        layers.Conv1D(
            filters=32,
            kernel_size=5,
            padding="same",
            use_bias=False
        ),

        layers.BatchNormalization(),

        layers.Activation("relu"),

        layers.MaxPooling1D(
            pool_size=2
        ),

        # ---------- CNN BLOCK 2 ----------

        layers.Conv1D(
            filters=64,
            kernel_size=3,
            padding="same",
            use_bias=False
        ),

        layers.BatchNormalization(),

        layers.Activation("relu"),

        layers.MaxPooling1D(
            pool_size=2
        ),

        # ---------- CNN BLOCK 3 ----------

        layers.Conv1D(
            filters=128,
            kernel_size=3,
            padding="same",
            activation="relu"
        ),

        # ---------- FEATURE AGGREGATION ----------

        layers.GlobalAveragePooling1D(),

        # ---------- CLASSIFICATION ----------

        layers.Dense(
            64,
            activation="relu",
            kernel_regularizer=(
                tf.keras.regularizers.l2(0.0001)
            )
        ),

        layers.Dropout(0.3),

        layers.Dense(
            NUM_CLASSES,
            activation="softmax"
        )

    ], name="GSR_1D_CNN")

    model.compile(
        optimizer=tf.keras.optimizers.Adam(
            learning_rate=LEARNING_RATE
        ),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"]
    )

    return model


# ================= TRAIN MODEL =================

def train_model(
    model,
    X_train,
    y_train,
    X_val,
    y_val,
    class_weights
):

    training_callbacks = [

        callbacks.EarlyStopping(
            monitor="val_loss",
            patience=15,
            restore_best_weights=True,
            verbose=1
        ),

        callbacks.ModelCheckpoint(
            filepath=str(MODEL_PATH),
            monitor="val_loss",
            save_best_only=True,
            verbose=1
        ),

        callbacks.ReduceLROnPlateau(
            monitor="val_loss",
            factor=0.5,
            patience=5,
            min_lr=0.000001,
            verbose=1
        ),

        callbacks.CSVLogger(
            str(MODEL_DIR / "training_log.csv")
        ),

        callbacks.TerminateOnNaN()

    ]

    print("\n" + "=" * 70)
    print("TRAINING 1D CNN MODEL")
    print("=" * 70)

    history = model.fit(
        X_train,
        y_train,
        validation_data=(
            X_val,
            y_val
        ),
        epochs=EPOCHS,
        batch_size=BATCH_SIZE,
        class_weight=class_weights,
        callbacks=training_callbacks,
        shuffle=True,
        verbose=1
    )

    return history


# ================= VALIDATE KERAS MODEL =================

def validate_keras_model(model):

    expected_input = (
        WINDOW_SIZE,
        NUM_FEATURES
    )

    actual_input = tuple(
        model.input_shape[1:]
    )

    if actual_input != expected_input:

        raise RuntimeError(
            f"Invalid Keras input shape: "
            f"{actual_input}. "
            f"Expected: {expected_input}"
        )

    if model.output_shape[-1] != NUM_CLASSES:

        raise RuntimeError(
            f"Invalid Keras output shape: "
            f"{model.output_shape}"
        )

    print("Keras model input/output shapes verified.")


# ================= TRAINING GRAPHS =================

def save_training_history(history):

    fig, axes = plt.subplots(
        1,
        2,
        figsize=(12, 5)
    )

    epochs = range(
        1,
        len(history.history["loss"]) + 1
    )

    # Accuracy graph.

    axes[0].plot(
        epochs,
        history.history["accuracy"],
        label="Training accuracy"
    )

    axes[0].plot(
        epochs,
        history.history["val_accuracy"],
        label="Validation accuracy"
    )

    axes[0].set_title("Model Accuracy")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Accuracy")
    axes[0].legend()
    axes[0].grid(alpha=0.3)

    # Loss graph.

    axes[1].plot(
        epochs,
        history.history["loss"],
        label="Training loss"
    )

    axes[1].plot(
        epochs,
        history.history["val_loss"],
        label="Validation loss"
    )

    axes[1].set_title("Model Loss")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Loss")
    axes[1].legend()
    axes[1].grid(alpha=0.3)

    plt.tight_layout()

    plt.savefig(
        MODEL_DIR / "training_history.png",
        dpi=300
    )

    plt.close(fig)


# ================= CONFUSION MATRIX =================

def save_confusion_matrix(
    y_true,
    y_pred,
    filename,
    title
):

    cm = confusion_matrix(
        y_true,
        y_pred,
        labels=list(range(NUM_CLASSES))
    )

    display = ConfusionMatrixDisplay(
        confusion_matrix=cm,
        display_labels=CLASS_NAMES
    )

    fig, ax = plt.subplots(
        figsize=(7, 6)
    )

    display.plot(
        ax=ax,
        cmap="Blues",
        values_format="d"
    )

    ax.set_title(title)

    plt.tight_layout()

    plt.savefig(
        MODEL_DIR / filename,
        dpi=300
    )

    plt.close(fig)

    return cm


# ================= KERAS MODEL EVALUATION =================

def evaluate_model(model, X_test, y_test):

    print("\n" + "=" * 70)
    print("KERAS MODEL EVALUATION")
    print("=" * 70)

    test_loss, test_accuracy = model.evaluate(
        X_test,
        y_test,
        verbose=0
    )

    probabilities = model.predict(
        X_test,
        verbose=0
    )

    if not np.isfinite(probabilities).all():

        raise RuntimeError(
            "Keras model returned invalid probabilities."
        )

    y_pred = np.argmax(
        probabilities,
        axis=1
    )

    report = classification_report(
        y_test,
        y_pred,
        labels=list(range(NUM_CLASSES)),
        target_names=CLASS_NAMES,
        digits=4,
        zero_division=0
    )

    cm = save_confusion_matrix(
        y_test,
        y_pred,
        "confusion_matrix.png",
        "GSR 1D CNN Confusion Matrix"
    )

    print(f"Test loss: {test_loss:.6f}")

    print(
        f"Test accuracy: "
        f"{test_accuracy * 100:.2f}%"
    )

    print("\nClassification report:\n")
    print(report)

    evaluation_text = (
        "GSR 1D CNN EVALUATION\n"
        + "=" * 60 + "\n\n"
        + f"Test windows: {len(X_test)}\n"
        + f"Test loss: {test_loss:.6f}\n"
        + f"Test accuracy: "
          f"{test_accuracy * 100:.2f}%\n\n"
        + report
        + "\nConfusion matrix:\n"
        + str(cm)
    )

    (MODEL_DIR / "evaluation_report.txt").write_text(
        evaluation_text,
        encoding="utf-8"
    )

    return (
        float(test_loss),
        float(test_accuracy),
        y_pred
    )


# ================= SAVE MODEL CONFIG =================

def save_model_config():

    config = {

        "model_name": "GSR_1D_CNN",

        "model_file": MODEL_PATH.name,

        "sampling_rate": SAMPLING_RATE,

        "window_duration": WINDOW_DURATION,

        "window_size": WINDOW_SIZE,

        "adc_max": ADC_MAX,

        "adc_resolution": ADC_BITS,

        "features": FEATURES,

        "num_features": NUM_FEATURES,

        "num_classes": NUM_CLASSES,

        "input_shape": [
            WINDOW_SIZE,
            NUM_FEATURES
        ],

        "class_names": CLASS_NAMES,

        "label_map": LABEL_MAP,

        "reverse_label_map": REVERSE_LABEL_MAP,

        "normalization_formula": (
            "((gsrValue - baseline) / baseline) * 100"
        ),

        "internal_normalization": True,

        "baseline_duration": BASELINE_DURATION,

        "median_filter_size": MEDIAN_FILTER_SIZE,

        "minimum_reference_range": MIN_VALID_RANGE,

        "stress_increases_adc": True,

        "training_label_source": (
            "Adaptive rule-based classification"
        ),

        "relax_threshold_percent": -5.0,

        "stress_threshold_percent": 5.0,

        "training_overlap_percent": 0,

        "inference_overlap_percent": 50,

        "inference_stride_samples": STRIDE_SIZE,

        "prediction_interval_seconds": (
            STRIDE_SIZE / SAMPLING_RATE
        ),

        "random_seed": RANDOM_SEED

    }

    MODEL_CONFIG_PATH.write_text(
        json.dumps(config, indent=4),
        encoding="utf-8"
    )


# ================= REPRESENTATIVE DATASET =================

def select_representative_samples(
    X_train,
    y_train
):

    rng = np.random.default_rng(
        RANDOM_SEED
    )

    selected_indices = []

    target_count = min(
        REPRESENTATIVE_SAMPLES,
        len(X_train)
    )

    samples_per_class = max(
        1,
        target_count // NUM_CLASSES
    )

    # Include samples from every class.

    for class_id in range(NUM_CLASSES):

        class_indices = np.where(
            y_train == class_id
        )[0]

        count = min(
            samples_per_class,
            len(class_indices)
        )

        if count > 0:

            chosen = rng.choice(
                class_indices,
                size=count,
                replace=False
            )

            selected_indices.extend(
                chosen.tolist()
            )

    # Fill remaining capacity.

    remaining_count = (
        target_count - len(selected_indices)
    )

    if remaining_count > 0:

        unused_indices = np.setdiff1d(
            np.arange(len(X_train)),
            np.asarray(
                selected_indices,
                dtype=np.int32
            )
        )

        additional = rng.choice(
            unused_indices,
            size=min(
                remaining_count,
                len(unused_indices)
            ),
            replace=False
        )

        selected_indices.extend(
            additional.tolist()
        )

    selected_indices = np.asarray(
        selected_indices,
        dtype=np.int32
    )

    rng.shuffle(selected_indices)

    return selected_indices


# ================= FREEZE MODEL VARIABLES =================

def freeze_model(model, X_train):

    print("\nFreezing trained model variables...")

    # Fixed batch size of one for ESP32 inference.

    @tf.function(
        input_signature=[
            tf.TensorSpec(
                shape=[
                    1,
                    WINDOW_SIZE,
                    NUM_FEATURES
                ],
                dtype=tf.float32,
                name="gsr_input"
            )
        ]
    )
    def inference_function(inputs):

        return model(
            inputs,
            training=False
        )

    concrete_function = (
        inference_function.get_concrete_function()
    )

    # Convert resource variables to constants.
    # This fixes the READ_VARIABLE calibration error.

    frozen_function = (
        convert_variables_to_constants_v2(
            concrete_function
        )
    )

    frozen_graph = (
        frozen_function.graph.as_graph_def()
    )

    # Verify that no resource variable operations
    # remain in the frozen graph.

    forbidden_operations = {
        "ReadVariableOp",
        "VarHandleOp",
        "AssignVariableOp",
        "AssignAddVariableOp",
        "AssignSubVariableOp"
    }

    graph_nodes = list(frozen_graph.node)

    for function in frozen_graph.library.function:

        graph_nodes.extend(
            function.node_def
        )

    variable_operations = [
        node.name
        for node in graph_nodes
        if node.op in forbidden_operations
    ]

    if variable_operations:

        raise RuntimeError(
            "Unfrozen resource variables detected: "
            f"{variable_operations}"
        )

    print("Model variables frozen successfully.")

    print(
        f"Frozen graph nodes: "
        f"{len(graph_nodes)}"
    )

    # Verify frozen model against original model.

    verification_count = min(
        10,
        len(X_train)
    )

    max_difference = 0.0

    for index in range(verification_count):

        sample = tf.convert_to_tensor(
            X_train[index:index + 1],
            dtype=tf.float32
        )

        original_output = model(
            sample,
            training=False
        ).numpy()

        frozen_result = frozen_function(
            sample
        )

        if isinstance(
            frozen_result,
            (list, tuple)
        ):

            frozen_result = frozen_result[0]

        frozen_output = frozen_result.numpy()

        np.testing.assert_allclose(
            original_output,
            frozen_output,
            rtol=1e-4,
            atol=1e-5
        )

        difference = float(
            np.max(
                np.abs(
                    original_output - frozen_output
                )
            )
        )

        max_difference = max(
            max_difference,
            difference
        )

    print(
        f"Frozen model verified using "
        f"{verification_count} windows."
    )

    print(
        f"Maximum output difference: "
        f"{max_difference:.8f}"
    )

    return frozen_function


# ================= TINYML MODEL CONVERSION =================

def convert_to_tflite(
    model,
    X_train,
    y_train
):

    print("\n" + "=" * 70)
    print("TINYML MODEL CONVERSION")
    print("=" * 70)

    selected_indices = (
        select_representative_samples(
            X_train,
            y_train
        )
    )

    print(
        f"Representative windows: "
        f"{len(selected_indices)}"
    )

    def representative_dataset():

        for index in selected_indices:

            sample = X_train[
                index:index + 1
            ].astype(np.float32)

            yield [sample]

    # ---------- FREEZE VARIABLES ----------

    frozen_function = freeze_model(
        model,
        X_train
    )

    # ---------- TFLITE CONVERTER ----------

    # Do not pass the original Keras model
    # as the trackable object.
    #
    # Convert the frozen inference graph directly.

    converter = (
        tf.lite.TFLiteConverter
        .from_concrete_functions(
            [frozen_function]
        )
    )

    # ---------- FULL INT8 QUANTIZATION ----------

    converter.optimizations = [
        tf.lite.Optimize.DEFAULT
    ]

    converter.representative_dataset = (
        representative_dataset
    )

    converter.target_spec.supported_ops = [
        tf.lite.OpsSet.TFLITE_BUILTINS_INT8
    ]

    converter.allow_custom_ops = False

    converter.inference_input_type = tf.int8
    converter.inference_output_type = tf.int8

    print(
        "\nConverting frozen model "
        "to full INT8 TensorFlow Lite..."
    )

    tflite_model = converter.convert()

    print(
        "TensorFlow Lite conversion successful."
    )

    print(
        f"TFLite model size: "
        f"{len(tflite_model) / 1024:.2f} KB"
    )

    return tflite_model


# ================= INSPECT TFLITE OPERATORS =================

def inspect_tflite_operators(model_data):

    try:

        from tensorflow.lite.python import (
            schema_py_generated as schema
        )

        flatbuffer_model = (
            schema.Model.GetRootAsModel(
                model_data,
                0
            )
        )

        builtin_names = {
            value: name
            for name, value in vars(
                schema.BuiltinOperator
            ).items()
            if isinstance(value, int)
        }

        operators = []

        for index in range(
            flatbuffer_model.OperatorCodesLength()
        ):

            operator = (
                flatbuffer_model.OperatorCodes(index)
            )

            builtin_code = max(
                operator.BuiltinCode(),
                operator.DeprecatedBuiltinCode()
            )

            name = builtin_names.get(
                builtin_code,
                f"UNKNOWN_{builtin_code}"
            )

            if name == "CUSTOM":

                custom_code = operator.CustomCode()

                if custom_code:

                    name = custom_code.decode(
                        "utf-8"
                    )

            operators.append({
                "name": name,
                "version": int(
                    operator.Version()
                )
            })

        return operators

    except Exception as error:

        print(
            "[WARNING] Operator inspection failed: "
            f"{error}"
        )

        return []


# ================= VALIDATE TFLITE MODEL =================

def validate_tflite_model(model_data):

    interpreter = tf.lite.Interpreter(
        model_content=model_data,
        num_threads=1
    )

    interpreter.allocate_tensors()

    inputs = interpreter.get_input_details()
    outputs = interpreter.get_output_details()

    if len(inputs) != 1 or len(outputs) != 1:

        raise RuntimeError(
            "Expected one input and one output tensor."
        )

    input_details = inputs[0]
    output_details = outputs[0]

    # Validate input and output data types.

    if input_details["dtype"] != np.int8:

        raise RuntimeError(
            "TFLite input is not INT8."
        )

    if output_details["dtype"] != np.int8:

        raise RuntimeError(
            "TFLite output is not INT8."
        )

    # Validate input and output shapes.

    expected_input_shape = (
        1,
        WINDOW_SIZE,
        NUM_FEATURES
    )

    expected_output_shape = (
        1,
        NUM_CLASSES
    )

    if tuple(
        input_details["shape"]
    ) != expected_input_shape:

        raise RuntimeError(
            f"Invalid TFLite input shape: "
            f"{input_details['shape']}"
        )

    if tuple(
        output_details["shape"]
    ) != expected_output_shape:

        raise RuntimeError(
            f"Invalid TFLite output shape: "
            f"{output_details['shape']}"
        )

    # Validate quantization parameters.

    input_scale, input_zero_point = (
        input_details["quantization"]
    )

    output_scale, output_zero_point = (
        output_details["quantization"]
    )

    if (
        not np.isfinite(input_scale)
        or not np.isfinite(output_scale)
        or input_scale <= 0
        or output_scale <= 0
    ):

        raise RuntimeError(
            "Invalid quantization parameters."
        )

    print("\nTFLite tensor configuration:")

    print(
        f"Input shape: "
        f"{input_details['shape']}"
    )

    print(
        f"Output shape: "
        f"{output_details['shape']}"
    )

    print("Input type: INT8")
    print("Output type: INT8")

    print(f"Input scale: {input_scale}")
    print(f"Input zero point: {input_zero_point}")

    print(f"Output scale: {output_scale}")
    print(f"Output zero point: {output_zero_point}")

    return (
        interpreter,
        input_details,
        output_details
    )


# ================= EVALUATE TINYML MODEL =================

def evaluate_tflite_model(
    interpreter,
    input_details,
    output_details,
    X_test,
    y_test,
    keras_predictions
):

    print("\n" + "=" * 70)
    print("TINYML MODEL EVALUATION")
    print("=" * 70)

    input_scale, input_zero_point = (
        input_details["quantization"]
    )

    output_scale, output_zero_point = (
        output_details["quantization"]
    )

    predictions = []
    confidence_values = []
    inference_times = []

    clipped_values = 0
    total_values = 0

    for index, sample in enumerate(X_test, 1):

        sample = sample.reshape(
            1,
            WINDOW_SIZE,
            NUM_FEATURES
        ).astype(np.float32)

        # ---------- INPUT QUANTIZATION ----------

        quantized = np.rint(
            sample / input_scale
            + input_zero_point
        )

        clipped_values += np.count_nonzero(
            (quantized < -128)
            | (quantized > 127)
        )

        total_values += quantized.size

        quantized_input = np.clip(
            quantized,
            -128,
            127
        ).astype(np.int8)

        interpreter.set_tensor(
            input_details["index"],
            quantized_input
        )

        # ---------- INFERENCE ----------

        start = time.perf_counter()

        interpreter.invoke()

        elapsed = (
            time.perf_counter() - start
        ) * 1000.0

        inference_times.append(elapsed)

        # ---------- OUTPUT DEQUANTIZATION ----------

        quantized_output = (
            interpreter.get_tensor(
                output_details["index"]
            )
        )

        probabilities = (
            quantized_output.astype(np.float32)
            - output_zero_point
        ) * output_scale

        probabilities = probabilities[0]

        if not np.isfinite(probabilities).all():

            raise RuntimeError(
                "Invalid TFLite output."
            )

        predicted_class = int(
            np.argmax(probabilities)
        )

        confidence = float(
            probabilities[predicted_class]
        )

        predictions.append(predicted_class)
        confidence_values.append(confidence)

        if (
            index % 100 == 0
            or index == len(X_test)
        ):

            print(
                f"Evaluated: "
                f"{index}/{len(X_test)} windows"
            )

    predictions = np.asarray(
        predictions,
        dtype=np.int32
    )

    tflite_accuracy = float(
        np.mean(predictions == y_test)
    )

    prediction_agreement = float(
        np.mean(
            predictions == keras_predictions
        )
    )

    clipping_percent = float(
        100.0 * clipped_values
        / max(total_values, 1)
    )

    average_confidence = float(
        np.mean(confidence_values)
    )

    average_inference_time = float(
        np.mean(inference_times)
    )

    report = classification_report(
        y_test,
        predictions,
        labels=list(range(NUM_CLASSES)),
        target_names=CLASS_NAMES,
        digits=4,
        zero_division=0
    )

    cm = save_confusion_matrix(
        y_test,
        predictions,
        "tinyml_confusion_matrix.png",
        "GSR TinyML INT8 Confusion Matrix"
    )

    print(
        f"\nTFLite accuracy: "
        f"{tflite_accuracy * 100:.2f}%"
    )

    print(
        f"Prediction agreement: "
        f"{prediction_agreement * 100:.2f}%"
    )

    print(
        f"Average confidence: "
        f"{average_confidence * 100:.2f}%"
    )

    print(
        f"Input clipping: "
        f"{clipping_percent:.4f}%"
    )

    print(
        f"Average desktop inference time: "
        f"{average_inference_time:.4f} ms"
    )

    print("\nClassification report:\n")
    print(report)

    return {
        "accuracy": tflite_accuracy,
        "prediction_agreement": prediction_agreement,
        "average_confidence": average_confidence,
        "input_clipping_percent": clipping_percent,
        "desktop_inference_time_ms": (
            average_inference_time
        ),
        "classification_report": report,
        "confusion_matrix": cm.tolist()
    }


# ================= GENERATE C++ HEADER =================

def generate_model_header(model_data):

    hex_lines = []

    for index in range(
        0,
        len(model_data),
        12
    ):

        chunk = model_data[
            index:index + 12
        ]

        line = ", ".join(
            f"0x{byte:02x}"
            for byte in chunk
        )

        hex_lines.append(
            "    " + line + ","
        )

    hex_data = "\n".join(hex_lines)

    header = f"""#ifndef GSR_MODEL_H
#define GSR_MODEL_H

#include <stdint.h>

// Automatically generated TinyML model.
// Architecture: GSR 1D CNN
// Quantization: Full INT8
// Target: ESP32
// Library: Chirale_TensorFlowLite.h
// Sampling rate: {SAMPLING_RATE} Hz
// Window duration: {WINDOW_DURATION} seconds
// Window size: {WINDOW_SIZE} samples
// Input shape: [1, {WINDOW_SIZE}, {NUM_FEATURES}]
// Output shape: [1, {NUM_CLASSES}]
// Classes: Relax, Normal, Stress

alignas(16) const unsigned char gsr_model[] = {{
{hex_data}
}};

const unsigned int gsr_model_len = {len(model_data)};

#endif // GSR_MODEL_H
"""

    HEADER_PATH.write_text(
        header,
        encoding="utf-8"
    )

    print(f"C++ header saved: {HEADER_PATH}")


# ================= SAVE TINYML CONFIG =================

def save_tinyml_config(
    input_details,
    output_details,
    evaluation,
    keras_accuracy,
    operators,
    model_size
):

    input_scale, input_zero_point = (
        input_details["quantization"]
    )

    output_scale, output_zero_point = (
        output_details["quantization"]
    )

    accuracy_difference = (
        keras_accuracy
        - evaluation["accuracy"]
    ) * 100.0

    config = {

        "model_name": "GSR_1D_CNN_INT8",

        "target_library": (
            "Chirale_TensorFlowLite.h"
        ),

        "model_file": "tinyML/gsr_model.tflite",

        "header_file": "tinyML/gsr_model.h",

        "model_array": "gsr_model",

        "model_length_variable": "gsr_model_len",

        "quantization": "full_int8",

        "resource_variables_frozen": True,

        "sampling_rate": SAMPLING_RATE,

        "adc_resolution": ADC_BITS,

        "adc_max": ADC_MAX,

        "window_duration": WINDOW_DURATION,

        "window_size": WINDOW_SIZE,

        "overlap_percent": OVERLAP_RATIO * 100,

        "overlap_samples": OVERLAP_SIZE,

        "stride_samples": STRIDE_SIZE,

        "prediction_interval_seconds": (
            STRIDE_SIZE / SAMPLING_RATE
        ),

        "baseline_duration": BASELINE_DURATION,

        "median_filter_size": MEDIAN_FILTER_SIZE,

        "minimum_reference_range": MIN_VALID_RANGE,

        "stress_increases_adc": True,

        "features": FEATURES,

        "internal_normalization": True,

        "normalization_formula": (
            "((gsrValue - baseline) / baseline) * 100"
        ),

        "input_shape": (
            input_details["shape"].tolist()
        ),

        "input_dtype": "int8",

        "input_scale": float(input_scale),

        "input_zero_point": int(input_zero_point),

        "input_min_representable": float(
            (-128 - input_zero_point)
            * input_scale
        ),

        "input_max_representable": float(
            (127 - input_zero_point)
            * input_scale
        ),

        "output_shape": (
            output_details["shape"].tolist()
        ),

        "output_dtype": "int8",

        "output_scale": float(output_scale),

        "output_zero_point": int(output_zero_point),

        "class_names": CLASS_NAMES,

        "label_map": LABEL_MAP,

        "reverse_label_map": REVERSE_LABEL_MAP,

        "keras_accuracy": float(keras_accuracy),

        "tflite_accuracy": evaluation["accuracy"],

        "accuracy_difference_percentage_points": (
            float(accuracy_difference)
        ),

        "prediction_agreement": (
            evaluation["prediction_agreement"]
        ),

        "average_confidence": (
            evaluation["average_confidence"]
        ),

        "input_clipping_percent": (
            evaluation["input_clipping_percent"]
        ),

        "desktop_inference_time_ms": (
            evaluation["desktop_inference_time_ms"]
        ),

        "model_size_bytes": int(model_size),

        "required_operators": operators,

        "tensorflow_version": tf.__version__,

        "esp32_hardware_verified": False

    }

    TINYML_CONFIG_PATH.write_text(
        json.dumps(config, indent=4),
        encoding="utf-8"
    )


# ================= SAVE TINYML REPORT =================

def save_tinyml_report(
    evaluation,
    keras_accuracy,
    operators
):

    keras_size = MODEL_PATH.stat().st_size
    tflite_size = TFLITE_PATH.stat().st_size
    header_size = HEADER_PATH.stat().st_size

    reduction_percent = (
        1.0 - tflite_size / keras_size
    ) * 100.0

    accuracy_difference = (
        keras_accuracy
        - evaluation["accuracy"]
    ) * 100.0

    operator_text = "\n".join(
        f"{operator['name']} | "
        f"Version: {operator['version']}"
        for operator in operators
    )

    if not operator_text:

        operator_text = (
            "Operator inspection unavailable."
        )

    report = (
        "GSR TINYML MODEL EVALUATION\n"
        + "=" * 60 + "\n\n"

        + "Quantization: Full INT8\n"

        + "Resource variables: Frozen\n"

        + "Target: ESP32\n"

        + "Library: Chirale_TensorFlowLite.h\n\n"

        + f"Keras accuracy: "
          f"{keras_accuracy * 100:.2f}%\n"

        + f"TFLite accuracy: "
          f"{evaluation['accuracy'] * 100:.2f}%\n"

        + f"Accuracy difference: "
          f"{accuracy_difference:.2f} pp\n"

        + f"Prediction agreement: "
          f"{evaluation['prediction_agreement'] * 100:.2f}%\n"

        + f"Average confidence: "
          f"{evaluation['average_confidence'] * 100:.2f}%\n"

        + f"Input clipping: "
          f"{evaluation['input_clipping_percent']:.4f}%\n"

        + f"Desktop inference time: "
          f"{evaluation['desktop_inference_time_ms']:.4f} ms\n\n"

        + f"Keras file size: "
          f"{keras_size / 1024:.2f} KB\n"

        + f"TFLite model size: "
          f"{tflite_size / 1024:.2f} KB\n"

        + f"Header text file size: "
          f"{header_size / 1024:.2f} KB\n"

        + f"File size reduction: "
          f"{reduction_percent:.2f}%\n\n"

        + "REQUIRED TFLITE OPERATORS\n"

        + "-" * 40 + "\n"

        + operator_text

        + "\n\nCLASSIFICATION REPORT\n"

        + "-" * 40 + "\n"

        + evaluation["classification_report"]

        + "\nCONFUSION MATRIX\n"

        + str(
            np.asarray(
                evaluation["confusion_matrix"]
            )
        )

        + "\n\nESP32 hardware compatibility "
          "has not been verified.\n"
    )

    TINYML_REPORT_PATH.write_text(
        report,
        encoding="utf-8"
    )

    print("\n" + "=" * 70)
    print("TINYML MODEL SUMMARY")
    print("=" * 70)

    print(
        f"Keras model size: "
        f"{keras_size / 1024:.2f} KB"
    )

    print(
        f"TFLite model size: "
        f"{tflite_size / 1024:.2f} KB"
    )

    print(
        f"Header text file size: "
        f"{header_size / 1024:.2f} KB"
    )

    print(
        f"File size reduction: "
        f"{reduction_percent:.2f}%"
    )

    print(
        f"Keras accuracy: "
        f"{keras_accuracy * 100:.2f}%"
    )

    print(
        f"TFLite accuracy: "
        f"{evaluation['accuracy'] * 100:.2f}%"
    )

    print(
        f"Accuracy difference: "
        f"{accuracy_difference:.2f} pp"
    )

    print(
        f"Prediction agreement: "
        f"{evaluation['prediction_agreement'] * 100:.2f}%"
    )

    print("\nRequired TFLite operators:")

    print(operator_text)

    if accuracy_difference > 2.0:

        print(
            "\n[WARNING] Quantization reduced "
            "accuracy by more than 2 percentage points."
        )

    if evaluation["input_clipping_percent"] > 0:

        print(
            "\n[WARNING] Some test inputs exceeded "
            "the calibrated INT8 input range."
        )

    print(f"\nTFLite model: {TFLITE_PATH}")
    print(f"C++ header: {HEADER_PATH}")
    print(f"Configuration: {TINYML_CONFIG_PATH}")
    print(f"Evaluation: {TINYML_REPORT_PATH}")


# ================= ORGANIZE TINYML DIRECTORY =================

def organize_tinyml_directory():

    # Relocate reports generated by older scripts.
    # Do not delete unrelated user files.

    for filename in [
        "tinyml_config.json",
        "tinyml_evaluation.txt"
    ]:

        old_path = TINYML_DIR / filename
        new_path = MODEL_DIR / filename

        if old_path.is_file():

            if not new_path.exists():

                old_path.replace(new_path)

            else:

                # A new report will replace this old report
                # after successful conversion.

                print(
                    f"[NOTICE] Old report exists: "
                    f"{old_path}"
                )


# ================= CHECK TINYML DIRECTORY =================

def check_tinyml_directory():

    expected_files = {
        "gsr_model.h",
        "gsr_model.tflite"
    }

    # Remove obsolete copies of generated reports
    # only after their replacements have been saved.

    for filename in [
        "tinyml_config.json",
        "tinyml_evaluation.txt"
    ]:

        old_path = TINYML_DIR / filename
        new_path = MODEL_DIR / filename

        if old_path.is_file() and new_path.is_file():

            old_path.unlink()

    unexpected_files = [
        path.name
        for path in TINYML_DIR.iterdir()
        if path.name not in expected_files
    ]

    if unexpected_files:

        print(
            "\n[WARNING] Extra files found "
            "inside tinyML:"
        )

        for name in unexpected_files:

            print(f"  {name}")

        print(
            "Unrelated files were not deleted."
        )

    else:

        print(
            "\nTinyML directory contains only "
            "the header and TFLite model."
        )


# ================= EXPORT TINYML MODEL =================

def export_tinyml(
    model,
    X_train,
    y_train,
    X_test,
    y_test,
    keras_accuracy,
    keras_predictions
):

    # Convert frozen Keras model to INT8.

    tflite_model = convert_to_tflite(
        model,
        X_train,
        y_train
    )

    # Validate the generated model.

    (
        interpreter,
        input_details,
        output_details
    ) = validate_tflite_model(
        tflite_model
    )

    # Inspect required operators.

    operators = inspect_tflite_operators(
        tflite_model
    )

    forbidden_operators = {
        "VAR_HANDLE",
        "READ_VARIABLE",
        "ASSIGN_VARIABLE",
        "CALL_ONCE"
    }

    detected_variables = [
        operator["name"]
        for operator in operators
        if operator["name"] in forbidden_operators
    ]

    if detected_variables:

        raise RuntimeError(
            "Unexpected resource-variable operators "
            f"in TFLite model: {detected_variables}"
        )

    # Evaluate before saving deployment files.

    evaluation = evaluate_tflite_model(
        interpreter,
        input_details,
        output_details,
        X_test,
        y_test,
        keras_predictions
    )

    # Save deployment files.

    TFLITE_PATH.write_bytes(
        tflite_model
    )

    print(
        f"\nTFLite model saved: "
        f"{TFLITE_PATH}"
    )

    generate_model_header(
        tflite_model
    )

    # Save reports outside tinyML.

    save_tinyml_config(
        input_details,
        output_details,
        evaluation,
        keras_accuracy,
        operators,
        len(tflite_model)
    )

    save_tinyml_report(
        evaluation,
        keras_accuracy,
        operators
    )

    check_tinyml_directory()

    return evaluation


# ================= MAIN =================

def main():

    print("=" * 70)
    print("GSR 1D CNN TRAINING AND TINYML EXPORT")
    print("=" * 70)

    print(f"TensorFlow: {tf.__version__}")

    print(f"Sampling rate: {SAMPLING_RATE} Hz")

    print(f"Window duration: {WINDOW_DURATION} sec")

    print(f"Window size: {WINDOW_SIZE}")

    print(
        f"Prediction overlap: "
        f"{OVERLAP_RATIO * 100:.0f}%"
    )

    print(
        f"Prediction stride: "
        f"{STRIDE_SIZE} samples"
    )

    print(f"Input features: {FEATURES}")

    print(f"Classes: {CLASS_NAMES}")

    print(f"Dataset directory: {DATA_DIR}")

    print(f"Model directory: {MODEL_DIR}")

    print(f"TinyML directory: {TINYML_DIR}")

    print(
        f"Reuse existing model: "
        f"{REUSE_EXISTING_MODEL}"
    )

    organize_tinyml_directory()

    # ---------- LOAD DATASET ----------

    X, y, filenames = load_dataset()

    validate_dataset(y)

    reuse_model = (
        REUSE_EXISTING_MODEL
        and MODEL_PATH.is_file()
    )

    history = None

    # ---------- LOAD OR CREATE SPLIT ----------

    if reuse_model:

        (
            X_train,
            X_val,
            X_test,
            y_train,
            y_val,
            y_test
        ) = load_existing_split(
            X,
            y,
            filenames
        )

    else:

        (
            X_train,
            X_val,
            X_test,
            y_train,
            y_val,
            y_test
        ) = split_dataset(
            X,
            y,
            filenames
        )

    # ---------- TRAIN OR REUSE MODEL ----------

    if reuse_model:

        print("\n" + "=" * 70)
        print("REUSING EXISTING TRAINED MODEL")
        print("=" * 70)

        print(f"Model: {MODEL_PATH}")

        print("Training skipped.")

    else:

        class_weights = calculate_class_weights(
            y_train
        )

        model = build_model(
            X_train
        )

        model.summary()

        history = train_model(
            model,
            X_train,
            y_train,
            X_val,
            y_val,
            class_weights
        )

    # ---------- LOAD BEST MODEL ----------

    if not MODEL_PATH.is_file():

        raise RuntimeError(
            "No saved Keras model checkpoint found."
        )

    best_model = tf.keras.models.load_model(
        MODEL_PATH,
        compile=False
    )

    best_model.compile(
        optimizer=tf.keras.optimizers.Adam(
            learning_rate=LEARNING_RATE
        ),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"]
    )

    validate_keras_model(
        best_model
    )

    best_model.summary()

    # ---------- SAVE TRAINING GRAPHS ----------

    if history is not None:

        save_training_history(
            history
        )

    # ---------- EVALUATE KERAS MODEL ----------

    (
        test_loss,
        test_accuracy,
        keras_predictions
    ) = evaluate_model(
        best_model,
        X_test,
        y_test
    )

    # ---------- SAVE MODEL CONFIG ----------

    save_model_config()

    # ---------- EXPORT TINYML ----------

    tinyml_evaluation = export_tinyml(
        model=best_model,
        X_train=X_train,
        y_train=y_train,
        X_test=X_test,
        y_test=y_test,
        keras_accuracy=test_accuracy,
        keras_predictions=keras_predictions
    )

    # ---------- FINAL SUMMARY ----------

    print("\n" + "=" * 70)
    print("TRAINING AND TINYML EXPORT COMPLETED")
    print("=" * 70)

    print(f"Total valid windows: {len(X)}")

    print(
        f"Total GSR samples: "
        f"{len(X) * WINDOW_SIZE}"
    )

    print(
        f"Training windows: "
        f"{len(X_train)}"
    )

    print(
        f"Validation windows: "
        f"{len(X_val)}"
    )

    print(
        f"Testing windows: "
        f"{len(X_test)}"
    )

    if history is not None:

        print(
            f"Epochs completed: "
            f"{len(history.history['loss'])}"
        )

    else:

        print("Training: Existing model reused")

    print(
        f"Keras test loss: "
        f"{test_loss:.6f}"
    )

    print(
        f"Keras test accuracy: "
        f"{test_accuracy * 100:.2f}%"
    )

    print(
        f"TinyML test accuracy: "
        f"{tinyml_evaluation['accuracy'] * 100:.2f}%"
    )

    print(
        f"Prediction agreement: "
        f"{tinyml_evaluation['prediction_agreement'] * 100:.2f}%"
    )

    print(
        f"TinyML model size: "
        f"{TFLITE_PATH.stat().st_size / 1024:.2f} KB"
    )

    print("\nGENERATED MODEL FILES")

    print(f"Keras:  {MODEL_PATH}")
    print(f"TFLite: {TFLITE_PATH}")
    print(f"Header: {HEADER_PATH}")

    print("\nTinyML deployment directory:")

    print(TINYML_DIR)

    print("\nTarget library:")

    print("Chirale_TensorFlowLite.h")

    print(
        "\nDesktop TFLite inference verified "
        "during evaluation."
    )

    print(
        "ESP32 operator compatibility and "
        "tensor arena allocation require "
        "hardware testing."
    )

    print("=" * 70)


if __name__ == "__main__":

    main()
