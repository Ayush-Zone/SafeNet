import os
import socket
import time
import json

from pathlib import Path
from collections import deque

os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"

import numpy as np
import matplotlib.pyplot as plt
import tensorflow as tf

from matplotlib.animation import FuncAnimation
from matplotlib.lines import Line2D


# ================= CONFIGURATION =================

UDP_IP = "0.0.0.0"
UDP_PORT = 5000

ADC_MAX = 4095

SAMPLING_RATE = 5

WINDOW_DURATION = 10
BASELINE_DURATION = 30
DISPLAY_DURATION = 60

OVERLAP_RATIO = 0.50

WINDOW_SIZE = SAMPLING_RATE * WINDOW_DURATION

OVERLAP_SIZE = int(
    WINDOW_SIZE * OVERLAP_RATIO
)

STRIDE_SIZE = WINDOW_SIZE - OVERLAP_SIZE

BASELINE_SIZE = (
    BASELINE_DURATION * SAMPLING_RATE
)

DISPLAY_SIZE = (
    DISPLAY_DURATION * SAMPLING_RATE
)

MEDIAN_FILTER_SIZE = 5
MIN_VALID_RANGE = 100

SIGNAL_TIMEOUT = 1.0

ROOT_DIR = Path(__file__).resolve().parent

MODEL_DIR = ROOT_DIR / "gsrModel"

MODEL_PATH = MODEL_DIR / "gsr_1dcnn.keras"

CONFIG_PATH = MODEL_DIR / "model_config.json"

CLASS_NAMES = [
    "Relax",
    "Normal",
    "Stress"
]

COLORS = {
    "Relax": "green",
    "Normal": "blue",
    "Stress": "red",
    "Uncertain": "orange"
}


# ================= LOAD MODEL =================

if not MODEL_PATH.is_file():

    raise FileNotFoundError(
        f"Trained model not found: {MODEL_PATH}"
    )

print("Loading trained GSR model...")

model = tf.keras.models.load_model(
    MODEL_PATH,
    compile=False
)

# Validate model configuration if available.

if CONFIG_PATH.is_file():

    with open(
        CONFIG_PATH,
        "r",
        encoding="utf-8"
    ) as file:

        config = json.load(file)

    expected_config = {
        "sampling_rate": SAMPLING_RATE,
        "window_size": WINDOW_SIZE,
        "features": ["normalizedGSR"],
        "class_names": CLASS_NAMES,
        "baseline_duration": BASELINE_DURATION,
        "median_filter_size": MEDIAN_FILTER_SIZE,
        "minimum_reference_range": MIN_VALID_RANGE
    }

    for key, expected in expected_config.items():

        if config.get(key) != expected:

            raise ValueError(
                f"Model configuration mismatch: {key}. "
                f"Expected {expected}, "
                f"found {config.get(key)}"
            )

# Validate input and output shapes.

if tuple(model.input_shape[1:]) != (
    WINDOW_SIZE, 1
):

    raise ValueError(
        f"Invalid model input shape: "
        f"{model.input_shape}"
    )

if model.output_shape[-1] != len(CLASS_NAMES):

    raise ValueError(
        f"Invalid model output shape: "
        f"{model.output_shape}"
    )

print("Model loaded successfully.")

model.summary()


# ================= UDP SOCKET =================

sock = socket.socket(
    socket.AF_INET,
    socket.SOCK_DGRAM
)

sock.bind((UDP_IP, UDP_PORT))
sock.setblocking(False)


# ================= DATA BUFFERS =================

median_buffer = deque(
    maxlen=MEDIAN_FILTER_SIZE
)

baseline_window = deque(
    maxlen=BASELINE_SIZE
)

moving_mean_window = deque(
    maxlen=WINDOW_SIZE
)

prediction_window = deque(
    maxlen=WINDOW_SIZE
)

raw_history = deque(
    maxlen=DISPLAY_SIZE
)

mean_history = deque(
    maxlen=DISPLAY_SIZE
)

baseline_history = deque(
    maxlen=DISPLAY_SIZE
)

time_history = deque(
    maxlen=DISPLAY_SIZE
)


# ================= ADAPTIVE BASELINE =================

min_ref = ADC_MAX
max_ref = 0

baseline = None


# ================= STATE VARIABLES =================

start_time = time.monotonic()

last_sample_time = None

last_raw_value = None
last_filtered_value = None
last_moving_mean = None

last_predicted_state = "Uncertain"

last_confidence = None

last_probabilities = np.zeros(
    len(CLASS_NAMES),
    dtype=np.float32
)

samples_since_prediction = 0

prediction_count = 0

first_prediction_done = False

last_prediction_time = None

signal_lost = False

system_status = "Waiting for ESP32..."


# ================= RESET SIGNAL BUFFERS =================

def reset_signal_buffers():

    global baseline
    global last_predicted_state
    global last_confidence
    global last_probabilities
    global last_prediction_time
    global samples_since_prediction
    global first_prediction_done
    global last_filtered_value
    global last_moving_mean

    median_buffer.clear()
    baseline_window.clear()
    moving_mean_window.clear()
    prediction_window.clear()

    baseline = None

    samples_since_prediction = 0

    first_prediction_done = False

    last_predicted_state = "Uncertain"

    last_confidence = None

    last_prediction_time = None

    last_filtered_value = None
    last_moving_mean = None

    last_probabilities = np.zeros(
        len(CLASS_NAMES),
        dtype=np.float32
    )

    # Historical min-max references are preserved,
    # matching the data collection script.


# ================= UPDATE BASELINE =================

def update_baseline():

    global min_ref
    global max_ref
    global baseline

    if len(baseline_window) < BASELINE_SIZE:

        return False

    window_min = min(baseline_window)
    window_max = max(baseline_window)

    # Continuous historical min-max update.

    min_ref = min(
        min_ref,
        window_min
    )

    max_ref = max(
        max_ref,
        window_max
    )

    # Same adaptive baseline as training data.

    baseline = (
        min_ref + max_ref
    ) / 2.0

    if baseline <= 0:

        return False

    if max_ref - min_ref < MIN_VALID_RANGE:

        return False

    return True


# ================= CNN PREDICTION =================

def predict_state():

    global last_predicted_state
    global last_confidence
    global last_probabilities
    global prediction_count
    global last_prediction_time

    if len(prediction_window) != WINDOW_SIZE:

        return

    # Input contains normalized raw GSR.
    # Shape: (1, 50, 1)

    model_input = np.asarray(
        prediction_window,
        dtype=np.float32
    ).reshape(
        1,
        WINDOW_SIZE,
        1
    )

    # The saved model already contains
    # its trained normalization layer.

    probabilities = model(
        model_input,
        training=False
    ).numpy()[0]

    if not np.isfinite(probabilities).all():

        raise RuntimeError(
            "Model returned invalid probabilities."
        )

    class_index = int(
        np.argmax(probabilities)
    )

    confidence = float(
        probabilities[class_index]
    ) * 100.0

    last_predicted_state = CLASS_NAMES[
        class_index
    ]

    last_confidence = confidence

    last_probabilities = probabilities

    prediction_count += 1

    last_prediction_time = time.monotonic()

    print(
        f"[PREDICTION {prediction_count:05d}] "
        f"State: {last_predicted_state:6s} | "
        f"Label: {class_index + 1} | "
        f"Confidence: {confidence:.2f}% | "
        f"Relax: {probabilities[0] * 100:.2f}% | "
        f"Normal: {probabilities[1] * 100:.2f}% | "
        f"Stress: {probabilities[2] * 100:.2f}%"
    )


# ================= SLIDING WINDOW =================

def collect_prediction_sample(raw_value):

    global samples_since_prediction
    global first_prediction_done

    if baseline is None or baseline <= 0:

        return

    # Use RAW GSR, not filtered GSR,
    # because training CSV normalizedGSR
    # was calculated from raw ADC values.

    normalized_gsr = (
        (raw_value - baseline)
        / baseline
    ) * 100.0

    prediction_window.append(
        normalized_gsr
    )

    samples_since_prediction += 1

    if len(prediction_window) < WINDOW_SIZE:

        return

    # First prediction after 50 samples.

    if not first_prediction_done:

        predict_state()

        first_prediction_done = True

        samples_since_prediction = 0

        return

    # Subsequent predictions after 25 new samples.

    if samples_since_prediction >= STRIDE_SIZE:

        predict_state()

        samples_since_prediction = 0

    # Do not clear prediction_window.
    # deque automatically removes oldest samples.


# ================= PROCESS GSR SAMPLE =================

def process_sample(value):

    global last_sample_time
    global last_raw_value
    global last_filtered_value
    global last_moving_mean
    global signal_lost
    global system_status

    now = time.monotonic()

    elapsed = now - start_time

    # ---------- SIGNAL INTERRUPTION ----------

    if last_sample_time is not None:

        if now - last_sample_time > SIGNAL_TIMEOUT:

            reset_signal_buffers()

    last_sample_time = now

    signal_lost = False

    last_raw_value = value

    # ---------- ADC VALIDATION ----------

    if not 0 < value < ADC_MAX:

        reset_signal_buffers()

        system_status = (
            "Invalid ADC reading. "
            "Check sensor contact."
        )

        return

    # ---------- MEDIAN FILTER ----------

    median_buffer.append(value)

    if len(median_buffer) < MEDIAN_FILTER_SIZE:

        system_status = (
            "Initializing median filter: "
            f"{len(median_buffer)}"
            f"/{MEDIAN_FILTER_SIZE}"
        )

        return

    filtered_value = float(
        np.median(median_buffer)
    )

    last_filtered_value = filtered_value

    # ---------- UPDATE CONTINUOUS WINDOWS ----------

    baseline_window.append(
        filtered_value
    )

    moving_mean_window.append(
        filtered_value
    )

    last_moving_mean = float(
        np.mean(moving_mean_window)
    )

    # ---------- ADAPTIVE BASELINE ----------

    baseline_ready = update_baseline()

    # ---------- GRAPH HISTORY ----------

    raw_history.append(value)

    mean_history.append(
        last_moving_mean
    )

    baseline_history.append(
        baseline
        if baseline is not None
        else np.nan
    )

    time_history.append(elapsed)

    # ---------- BASELINE INITIALIZATION ----------

    if len(baseline_window) < BASELINE_SIZE:

        system_status = (
            "Building baseline: "
            f"{len(baseline_window)}"
            f"/{BASELINE_SIZE} samples"
        )

        return

    # ---------- REFERENCE VALIDATION ----------

    if not baseline_ready:

        prediction_window.clear()

        system_status = (
            "Insufficient reference range: "
            f"{max_ref - min_ref:.1f}"
            f"/{MIN_VALID_RANGE}"
        )

        return

    # ---------- CNN PREDICTION ----------

    collect_prediction_sample(value)

    if not first_prediction_done:

        system_status = (
            "Building prediction window: "
            f"{len(prediction_window)}"
            f"/{WINDOW_SIZE}"
        )

    else:

        system_status = "Real-time prediction active"


# ================= MATPLOTLIB FIGURE =================

fig = plt.figure(
    figsize=(14, 9)
)

fig.canvas.manager.set_window_title(
    "GSR Real-Time 1D CNN Testing"
)

grid = fig.add_gridspec(
    3,
    2,
    height_ratios=[3.5, 1.4, 1.0]
)

ax_signal = fig.add_subplot(
    grid[0, :]
)

ax_probability = fig.add_subplot(
    grid[1, 0]
)

ax_status = fig.add_subplot(
    grid[1, 1]
)

ax_confidence = fig.add_subplot(
    grid[2, :]
)

fig.suptitle(
    "GSR Real-Time Stress Classification | "
    "1D CNN | 50% Window Overlap",
    fontsize=15,
    fontweight="bold"
)


# ================= SIGNAL GRAPH =================

raw_line, = ax_signal.plot(
    [],
    [],
    color="gray",
    alpha=0.65,
    linewidth=1.2,
    label="Raw GSR"
)

mean_line, = ax_signal.plot(
    [],
    [],
    color="orange",
    linewidth=2.2,
    label="10-second moving mean"
)

baseline_line, = ax_signal.plot(
    [],
    [],
    color="black",
    linestyle="--",
    linewidth=1.6,
    label="Adaptive baseline"
)

ax_signal.set_xlabel(
    "Time (seconds)"
)

ax_signal.set_ylabel(
    "GSR ADC Value"
)

ax_signal.set_xlim(
    0,
    DISPLAY_DURATION
)

ax_signal.set_ylim(
    0,
    ADC_MAX
)

ax_signal.grid(
    alpha=0.2
)

legend_handles = [

    Line2D(
        [0], [0],
        color="gray",
        label="Raw GSR"
    ),

    Line2D(
        [0], [0],
        color="orange",
        linewidth=2.2,
        label="Moving mean"
    ),

    Line2D(
        [0], [0],
        color="black",
        linestyle="--",
        label="Adaptive baseline"
    )

]

legend = ax_signal.legend(
    handles=legend_handles,
    loc="upper right"
)

if hasattr(legend, "legend_handles"):

    legend_lines = legend.legend_handles

else:

    legend_lines = legend.legendHandles


# ================= CLASS PROBABILITIES =================

probability_bars = ax_probability.barh(

    CLASS_NAMES,

    [0, 0, 0],

    color=[
        "green",
        "blue",
        "red"
    ],

    alpha=0.8
)

ax_probability.set_xlim(
    0,
    100
)

ax_probability.set_xlabel(
    "Probability (%)"
)

ax_probability.set_title(
    "Class Probabilities"
)

ax_probability.invert_yaxis()

ax_probability.grid(
    axis="x",
    alpha=0.2
)

probability_texts = []

for index in range(len(CLASS_NAMES)):

    text = ax_probability.text(

        1,
        index,

        "--",

        va="center",
        fontsize=10,
        fontweight="bold"
    )

    probability_texts.append(text)


# ================= PREDICTION STATUS =================

ax_status.axis("off")

prediction_text = ax_status.text(

    0.02,
    0.95,

    "WAITING",

    transform=ax_status.transAxes,

    fontsize=20,
    fontweight="bold",

    color="orange",

    verticalalignment="top"
)

status_text = ax_status.text(

    0.02,
    0.70,

    "Waiting for ESP32...",

    transform=ax_status.transAxes,

    fontsize=10,

    verticalalignment="top",

    family="monospace"
)


# ================= CONFIDENCE BAR =================

confidence_bar = ax_confidence.barh(

    [0],

    [0],

    height=0.5,

    color="orange"
)[0]

ax_confidence.set_xlim(
    0,
    100
)

ax_confidence.set_ylim(
    -0.6,
    0.6
)

ax_confidence.set_yticks([])

ax_confidence.set_xlabel(
    "Model Confidence (%)"
)

ax_confidence.set_title(
    "Prediction Confidence"
)

ax_confidence.grid(
    axis="x",
    alpha=0.2
)

confidence_text = ax_confidence.text(

    50,
    0,

    "Waiting for prediction",

    ha="center",
    va="center",

    fontsize=13,
    fontweight="bold"
)


# ================= UPDATE VISUALIZATION =================

def update_visualization():

    state_color = COLORS.get(
        last_predicted_state,
        "orange"
    )

    # ---------- UPDATE SIGNAL GRAPH ----------

    if time_history:

        times = list(time_history)

        raw_line.set_data(
            times,
            list(raw_history)
        )

        mean_line.set_data(
            times,
            list(mean_history)
        )

        baseline_line.set_data(
            times,
            list(baseline_history)
        )

        latest = times[-1]

        ax_signal.set_xlim(

            max(
                0,
                latest - DISPLAY_DURATION
            ),

            max(
                DISPLAY_DURATION,
                latest
            )
        )

        # Dynamic Y-axis scaling.

        values = list(raw_history)

        values.extend(mean_history)

        values.extend(
            value
            for value in baseline_history
            if np.isfinite(value)
        )

        low = min(values)
        high = max(values)

        padding = max(
            20,
            (high - low) * 0.2
        )

        ax_signal.set_ylim(

            max(
                0,
                low - padding
            ),

            min(
                ADC_MAX,
                high + padding
            )
        )

    mean_line.set_color(
        state_color
    )

    legend_lines[1].set_color(
        state_color
    )

    # ---------- UPDATE CLASS PROBABILITIES ----------

    for index, bar in enumerate(
        probability_bars
    ):

        probability = float(
            last_probabilities[index]
        ) * 100.0

        bar.set_width(probability)

        probability_texts[index].set_x(
            min(
                probability + 1,
                88
            )
        )

        probability_texts[index].set_text(

            f"{probability:.1f}%"

            if last_confidence is not None

            else "--"
        )

    # ---------- UPDATE CONFIDENCE ----------

    confidence = (
        last_confidence
        if last_confidence is not None
        else 0.0
    )

    confidence_bar.set_width(
        confidence
    )

    confidence_bar.set_color(
        state_color
    )

    confidence_text.set_text(

        f"{confidence:.2f}%"

        if last_confidence is not None

        else "Waiting for prediction"
    )

    confidence_text.set_color(

        "white"

        if confidence >= 65

        else plt.rcParams["text.color"]
    )

    # ---------- NEXT PREDICTION PROGRESS ----------

    if not first_prediction_done:

        remaining_samples = (
            WINDOW_SIZE
            - len(prediction_window)
        )

    else:

        remaining_samples = (
            STRIDE_SIZE
            - samples_since_prediction
        )

    remaining_seconds = (
        remaining_samples / SAMPLING_RATE
    )

    # ---------- FORMAT STATUS VALUES ----------

    raw_text = (

        str(last_raw_value)

        if last_raw_value is not None

        else "--"
    )

    filtered_text = (

        f"{last_filtered_value:.2f}"

        if last_filtered_value is not None

        else "--"
    )

    mean_text = (

        f"{last_moving_mean:.2f}"

        if last_moving_mean is not None

        else "--"
    )

    baseline_text = (

        f"{baseline:.2f}"

        if baseline is not None

        else "--"
    )

    range_text = (

        f"{max_ref - min_ref:.2f}"

        if max_ref >= min_ref

        else "--"
    )

    label_text = (

        str(
            CLASS_NAMES.index(
                last_predicted_state
            ) + 1
        )

        if last_predicted_state in CLASS_NAMES

        else "--"
    )

    # ---------- UPDATE PREDICTION STATUS ----------

    prediction_text.set_text(
        last_predicted_state.upper()
    )

    prediction_text.set_color(
        state_color
    )

    if (
        len(baseline_window) < BASELINE_SIZE
        or baseline is None
        or max_ref - min_ref < MIN_VALID_RANGE
        or signal_lost
    ):

        next_prediction_text = "--"

    else:

        next_prediction_text = (
            f"{remaining_seconds:.1f} sec"
        )

    status_text.set_text(

        f"Status: {system_status}\n"

        f"Raw ADC: {raw_text} | "
        f"Filtered: {filtered_text}\n"

        f"Moving mean: {mean_text}\n"

        f"Baseline: {baseline_text} | "
        f"Range: {range_text}\n"

        f"Label: {label_text} | "
        f"Predictions: {prediction_count}\n"

        f"Window: {len(prediction_window)}"
        f"/{WINDOW_SIZE} samples\n"

        f"Next prediction: {next_prediction_text}"
    )


# ================= ANIMATION LOOP =================

def update(frame):

    global signal_lost
    global system_status

    # ---------- RECEIVE UDP DATA ----------

    while True:

        try:

            data, address = sock.recvfrom(
                1024
            )

        except BlockingIOError:

            break

        try:

            text = data.decode().strip()

        except UnicodeDecodeError:

            continue

        # ---------- ESP32 AUTO-DISCOVERY ----------

        if text in (
            "DISCOVER_GSR",
            "DISCOVER_SAFENET"
        ):

            sock.sendto(
                b"GSR_OK",
                address
            )

            print(
                f"[DISCOVERY] ESP32 connected: "
                f"{address[0]}:{address[1]}"
            )

            continue

        # ---------- PARSE RAW ADC ----------

        try:

            value = int(text)

        except ValueError:

            continue

        process_sample(value)

    # ---------- SIGNAL TIMEOUT ----------

    if last_sample_time is not None:

        if (
            time.monotonic()
            - last_sample_time
            > SIGNAL_TIMEOUT
        ):

            if not signal_lost:

                reset_signal_buffers()

                signal_lost = True

                print(
                    "[WARNING] GSR signal lost."
                )

            system_status = (
                "Signal lost. Waiting for ESP32..."
            )

    update_visualization()

    return (

        raw_line,

        mean_line,

        baseline_line,

        prediction_text,

        status_text,

        confidence_bar,

        confidence_text,

        *probability_bars,

        *probability_texts
    )


# ================= MAIN =================

print("\n" + "=" * 70)

print("GSR REAL-TIME 1D CNN TESTING")

print("=" * 70)

print(f"Model: {MODEL_PATH}")

print(f"UDP port: {UDP_PORT}")

print(f"Sampling rate: {SAMPLING_RATE} Hz")

print(f"ADC resolution: 12-bit")

print(
    f"Baseline duration: "
    f"{BASELINE_DURATION} sec"
)

print(
    f"Prediction window: "
    f"{WINDOW_DURATION} sec"
)

print(f"Window samples: {WINDOW_SIZE}")

print(
    f"Window overlap: "
    f"{OVERLAP_RATIO * 100:.0f}%"
)

print(
    f"Overlapping samples: "
    f"{OVERLAP_SIZE}"
)

print(f"Window stride: {STRIDE_SIZE}")

print(
    f"Prediction interval: "
    f"{STRIDE_SIZE / SAMPLING_RATE:.1f} sec"
)

print(
    f"Median filter: "
    f"{MEDIAN_FILTER_SIZE} samples"
)

print(
    f"Minimum reference range: "
    f"{MIN_VALID_RANGE}"
)

print("State confirmation: DISABLED")

print("CSV recording: DISABLED")

print("Adaptive baseline: ENABLED")

print("Waiting for ESP32 data...")

print("=" * 70)


animation = FuncAnimation(

    fig,

    update,

    interval=50,

    blit=False,

    cache_frame_data=False
)


try:

    plt.tight_layout(
        rect=[0, 0, 1, 0.96]
    )

    plt.show()

except KeyboardInterrupt:

    print("\nTesting stopped.")

finally:

    sock.close()

    print("\n" + "=" * 70)

    print("TESTING SUMMARY")

    print("=" * 70)

    print(
        f"Total predictions: "
        f"{prediction_count}"
    )

    print(
        f"Last predicted state: "
        f"{last_predicted_state}"
    )

    if last_confidence is not None:

        print(
            f"Last confidence: "
            f"{last_confidence:.2f}%"
        )

    if baseline is not None:

        print(
            f"Final baseline: "
            f"{baseline:.2f}"
        )

    print("UDP socket closed.")

    print("=" * 70)