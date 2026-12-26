import socket
import time
import numpy as np
import matplotlib.pyplot as plt

from collections import deque
from datetime import datetime
from matplotlib.animation import FuncAnimation
from matplotlib.lines import Line2D


# ================= CONFIGURATION =================

UDP_IP = "0.0.0.0"
UDP_PORT = 5000

ADC_MAX = 4095
SAMPLING_RATE = 5

PREDICTION_DURATION = 10
BASELINE_DURATION = 60
DISPLAY_DURATION = 60

WINDOW_SIZE = PREDICTION_DURATION * SAMPLING_RATE
BASELINE_WINDOW_SIZE = BASELINE_DURATION * SAMPLING_RATE
DISPLAY_SIZE = DISPLAY_DURATION * SAMPLING_RATE

MEDIAN_FILTER_SIZE = 5
MIN_VALID_RANGE = 100

SIGNAL_TIMEOUT = 1.0

RELAX_THRESHOLD = -5.0
STRESS_THRESHOLD = 5.0

STRESS_INCREASES_ADC = True

LABELS = {
    "Relax": 1,
    "Normal": 2,
    "Stress": 3
}

COLORS = {
    "Relax": "green",
    "Normal": "blue",
    "Stress": "red",
    "Uncertain": "orange"
}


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
    maxlen=BASELINE_WINDOW_SIZE
)

# Sliding window for continuous graph visualization.

gsr_window = deque(
    maxlen=WINDOW_SIZE
)

# Non-overlapping prediction window.
# Each entry contains raw GSR, filtered GSR and baseline.

prediction_buffer = []

gsr_history = deque(maxlen=DISPLAY_SIZE)
mean_history = deque(maxlen=DISPLAY_SIZE)
time_history = deque(maxlen=DISPLAY_SIZE)


# ================= ADAPTIVE REFERENCES =================

min_ref = ADC_MAX
max_ref = 0

baseline = None

upper_threshold = None
lower_threshold = None


# ================= STATE VARIABLES =================

last_predicted_state = None
last_deviation = None
last_window_mean = None

start_time = time.monotonic()
last_sample_time = None

signal_lost = False


# ================= PREDICTION BUFFER =================

def reset_prediction_buffer():

    prediction_buffer.clear()


def reset_signal_buffers():

    global last_predicted_state
    global last_deviation
    global last_window_mean

    median_buffer.clear()
    baseline_window.clear()
    gsr_window.clear()

    reset_prediction_buffer()

    last_predicted_state = None
    last_deviation = None
    last_window_mean = None

    # Historical min-max references are preserved
    # during temporary signal interruptions.


# ================= ADAPTIVE BASELINE =================

def update_baseline():

    global min_ref
    global max_ref
    global baseline
    global upper_threshold
    global lower_threshold

    if len(baseline_window) < BASELINE_WINDOW_SIZE:

        return False

    # Current baseline sliding window extrema.

    window_min = min(baseline_window)
    window_max = max(baseline_window)

    # Continuous historical min-max update.

    min_ref = min(min_ref, window_min)
    max_ref = max(max_ref, window_max)

    # Adaptive baseline calculation.

    baseline = (min_ref + max_ref) / 2.0

    if baseline <= 0:

        return False

    # Dynamic ADC thresholds.

    if STRESS_INCREASES_ADC:

        upper_threshold = baseline * (
            1 + STRESS_THRESHOLD / 100
        )

        lower_threshold = baseline * (
            1 + RELAX_THRESHOLD / 100
        )

    else:

        upper_threshold = baseline * (
            1 - RELAX_THRESHOLD / 100
        )

        lower_threshold = baseline * (
            1 - STRESS_THRESHOLD / 100
        )

    update_reference_lines()

    # Require sufficient reference variation.

    if max_ref - min_ref < MIN_VALID_RANGE:

        return False

    return True


# ================= RULE-BASED PREDICTION =================

def predict_state(values):

    if len(values) != WINDOW_SIZE:

        return None, None, None

    filtered_values = np.array(
        [sample[1] for sample in values],
        dtype=float
    )

    sample_baselines = np.array(
        [sample[2] for sample in values],
        dtype=float
    )

    # Mean filtered ADC value of this exact window.

    window_mean = float(
        np.mean(filtered_values)
    )

    # Calculate normalized deviation using the
    # corresponding adaptive baseline of each sample.

    normalized_values = (
        (filtered_values - sample_baselines)
        / sample_baselines
    ) * 100

    deviation = float(
        np.mean(normalized_values)
    )

    if not STRESS_INCREASES_ADC:

        deviation = -deviation

    if deviation > STRESS_THRESHOLD:

        state = "Stress"

    elif deviation < RELAX_THRESHOLD:

        state = "Relax"

    else:

        state = "Normal"

    return state, deviation, window_mean


# ================= WINDOW PREDICTION =================

def collect_prediction_sample(raw_value, filtered_value):

    global last_predicted_state
    global last_deviation
    global last_window_mean

    if baseline is None or baseline <= 0:

        reset_prediction_buffer()
        return

    # Add sample to the current non-overlapping window.

    prediction_buffer.append((
        raw_value,
        filtered_value,
        baseline
    ))

    # Wait until a complete prediction window is available.

    if len(prediction_buffer) < WINDOW_SIZE:

        return

    # Predict using the completed window.

    state, deviation, window_mean = predict_state(
        prediction_buffer
    )

    if state is None:

        reset_prediction_buffer()
        return

    last_predicted_state = state
    last_deviation = deviation
    last_window_mean = window_mean

    # Start the next window immediately.
    # No confirmation and no overlapping samples.

    reset_prediction_buffer()

    update_state_color(state)

    timestamp = datetime.now().strftime(
        "%H:%M:%S.%f"
    )[:-3]

    print(
        f"{timestamp} | "
        f"Window mean: {window_mean:.2f} | "
        f"Deviation: {deviation:+.2f}% | "
        f"Prediction: {state} | "
        f"Label: {LABELS[state]}"
    )


# ================= VISUALIZATION =================

fig, ax = plt.subplots(
    figsize=(13, 7)
)

fig.canvas.manager.set_window_title(
    f"GSR Real-Time Adaptive Monitoring - {SAMPLING_RATE} Hz"
)

UPPER_COLOR = (
    "red" if STRESS_INCREASES_ADC else "green"
)

LOWER_COLOR = (
    "green" if STRESS_INCREASES_ADC else "red"
)


# ---------- Raw GSR ----------

raw_line, = ax.plot(
    [],
    [],
    color="gray",
    alpha=0.65,
    linewidth=1.2,
    label="Raw GSR"
)


# ---------- Filtered moving mean ----------

mean_line, = ax.plot(
    [],
    [],
    color="blue",
    linewidth=2,
    label="10-second filtered moving mean"
)


# ---------- Adaptive baseline ----------

baseline_line = ax.axhline(
    0,
    color="black",
    linestyle="--",
    linewidth=1.8,
    visible=False
)


# ---------- Upper threshold ----------

upper_line = ax.axhline(
    0,
    color=UPPER_COLOR,
    linestyle=":",
    linewidth=1.8,
    visible=False
)


# ---------- Lower threshold ----------

lower_line = ax.axhline(
    0,
    color=LOWER_COLOR,
    linestyle=":",
    linewidth=1.8,
    visible=False
)


# ---------- Minimum reference ----------

min_ref_line = ax.axhline(
    0,
    color="darkgreen",
    linestyle="-.",
    linewidth=1.2,
    alpha=0.7,
    visible=False
)


# ---------- Maximum reference ----------

max_ref_line = ax.axhline(
    0,
    color="darkred",
    linestyle="-.",
    linewidth=1.2,
    alpha=0.7,
    visible=False
)


# ================= FIXED LEGEND =================

legend_handles = [

    Line2D(
        [0], [0],
        color="gray",
        linewidth=1.2,
        label="Raw GSR"
    ),

    Line2D(
        [0], [0],
        color="blue",
        linewidth=2,
        label="10-second filtered moving mean"
    ),

    Line2D(
        [0], [0],
        color="black",
        linestyle="--",
        linewidth=1.8,
        label="Adaptive baseline"
    ),

    Line2D(
        [0], [0],
        color=UPPER_COLOR,
        linestyle=":",
        linewidth=1.8,
        label="Upper threshold"
    ),

    Line2D(
        [0], [0],
        color=LOWER_COLOR,
        linestyle=":",
        linewidth=1.8,
        label="Lower threshold"
    ),

    Line2D(
        [0], [0],
        color="darkgreen",
        linestyle="-.",
        linewidth=1.2,
        label="Minimum reference"
    ),

    Line2D(
        [0], [0],
        color="darkred",
        linestyle="-.",
        linewidth=1.2,
        label="Maximum reference"
    )

]

legend = ax.legend(
    handles=legend_handles,
    loc="upper right"
)

# Support different Matplotlib versions.

if hasattr(legend, "legend_handles"):

    legend_lines = legend.legend_handles

else:

    legend_lines = legend.legendHandles


# ================= STATUS BOXES =================

status_text = ax.text(
    0.02,
    0.97,
    "Waiting for ESP32...",
    transform=ax.transAxes,
    verticalalignment="top",
    fontsize=10,
    bbox=dict(
        facecolor="white",
        alpha=0.9,
        edgecolor="gray"
    )
)

prediction_text = ax.text(
    0.02,
    0.03,
    "",
    transform=ax.transAxes,
    verticalalignment="bottom",
    fontsize=10,
    bbox=dict(
        facecolor="white",
        alpha=0.9,
        edgecolor="gray"
    )
)


# ================= GRAPH CONFIGURATION =================

ax.set_xlabel("Time (seconds)")
ax.set_ylabel("GSR ADC Value")

ax.set_title(
    "Real-Time GSR Monitoring and Prediction"
)

ax.set_ylim(0, ADC_MAX)
ax.set_xlim(0, DISPLAY_DURATION)

ax.grid(alpha=0.2)


# ================= UPDATE GRAPH REFERENCES =================

def update_reference_lines():

    baseline_line.set_ydata([
        baseline,
        baseline
    ])

    upper_line.set_ydata([
        upper_threshold,
        upper_threshold
    ])

    lower_line.set_ydata([
        lower_threshold,
        lower_threshold
    ])

    min_ref_line.set_ydata([
        min_ref,
        min_ref
    ])

    max_ref_line.set_ydata([
        max_ref,
        max_ref
    ])

    for line in (
        baseline_line,
        upper_line,
        lower_line,
        min_ref_line,
        max_ref_line
    ):

        line.set_visible(True)


def update_state_color(state):

    color = COLORS.get(
        state,
        "orange"
    )

    status_text.set_color(color)
    mean_line.set_color(color)

    # Synchronize moving mean legend color.

    legend_lines[1].set_color(color)


# ================= PREDICTION STATUS =================

def update_prediction_status():

    collected_seconds = len(prediction_buffer) / SAMPLING_RATE

    prediction_text.set_text(
        f"Sampling rate: {SAMPLING_RATE} Hz\n"
        f"Prediction window: {len(prediction_buffer)}/{WINDOW_SIZE} samples\n"
        f"Window duration: {collected_seconds:.2f}/{PREDICTION_DURATION} sec"
    )


# ================= PROCESS SAMPLE =================

def process_sample(value):

    global last_sample_time
    global signal_lost

    now = time.monotonic()
    elapsed = now - start_time

    # ---------- SIGNAL INTERRUPTION ----------

    if last_sample_time is not None:

        if now - last_sample_time > SIGNAL_TIMEOUT:

            reset_signal_buffers()

    last_sample_time = now
    signal_lost = False

    # ---------- ADC VALIDATION ----------

    if not 0 < value < ADC_MAX:

        reset_signal_buffers()

        status_text.set_text(
            "INVALID ADC READING\n"
            "Check sensor and electrode contact."
        )

        update_state_color("Uncertain")

        return

    # ---------- MEDIAN FILTER ----------

    median_buffer.append(value)

    if len(median_buffer) < MEDIAN_FILTER_SIZE:

        status_text.set_text(

            "INITIALIZING MEDIAN FILTER\n"

            f"Samples: {len(median_buffer)}"
            f"/{MEDIAN_FILTER_SIZE}"

        )

        update_state_color("Uncertain")

        return

    filtered = float(
        np.median(median_buffer)
    )

    # ---------- CONTINUOUS SLIDING WINDOWS ----------

    baseline_window.append(filtered)

    gsr_window.append(filtered)

    moving_mean = float(
        np.mean(gsr_window)
    )

    # ---------- GRAPH HISTORY ----------

    gsr_history.append(value)

    mean_history.append(moving_mean)

    time_history.append(elapsed)

    # ---------- BASELINE WINDOW WARM-UP ----------

    if len(baseline_window) < BASELINE_WINDOW_SIZE:

        collected_seconds = (
            len(baseline_window) / SAMPLING_RATE
        )

        status_text.set_text(

            "BUILDING REFERENCE WINDOW\n"

            f"Raw GSR: {value}\n"

            f"Filtered GSR: {filtered:.2f}\n"

            f"Samples: {len(baseline_window)}"
            f"/{BASELINE_WINDOW_SIZE}\n"

            f"Duration: {collected_seconds:.1f}"
            f"/{BASELINE_DURATION} sec"

        )

        update_state_color("Uncertain")

        return

    # ---------- CONTINUOUS BASELINE UPDATE ----------

    baseline_ready = update_baseline()

    if not baseline_ready:

        reset_prediction_buffer()

        status_text.set_text(

            "UNCERTAIN: Insufficient reference range\n"

            f"Raw GSR: {value}\n"

            f"Minimum reference: {min_ref:.2f}\n"

            f"Maximum reference: {max_ref:.2f}\n"

            f"Baseline: {baseline:.2f}\n"

            f"Current range: {max_ref - min_ref:.2f}\n"

            f"Required range: {MIN_VALID_RANGE}"

        )

        update_state_color("Uncertain")

        return

    # ---------- COLLECT PREDICTION WINDOW ----------

    # Every valid sample is collected after
    # baseline calibration is ready.
    #
    # When the prediction window is full:
    # 1. Predict and display state.
    # 2. Clear the prediction buffer.

    collect_prediction_sample(
        value,
        filtered
    )

    # ---------- DISPLAY LAST WINDOW PREDICTION ----------

    display_state = (
        last_predicted_state or "Waiting"
    )

    label = LABELS.get(
        last_predicted_state,
        "-"
    )

    deviation_text = (

        f"{last_deviation:+.2f}%"

        if last_deviation is not None

        else "-"

    )

    window_mean_text = (

        f"{last_window_mean:.2f}"

        if last_window_mean is not None

        else "-"

    )

    # ---------- UPDATE STATUS BOX ----------

    status_text.set_text(

        f"Last prediction: {display_state.upper()}\n"

        f"Label: {label}\n"

        f"Raw GSR: {value}\n"

        f"Filtered GSR: {filtered:.2f}\n"

        f"Moving mean: {moving_mean:.2f}\n"

        f"Last window mean: {window_mean_text}\n"

        f"Baseline: {baseline:.2f}\n"

        f"Minimum reference: {min_ref:.2f}\n"

        f"Maximum reference: {max_ref:.2f}\n"

        f"Reference range: {max_ref - min_ref:.2f}\n"

        f"Upper threshold: {upper_threshold:.2f}\n"

        f"Lower threshold: {lower_threshold:.2f}\n"

        f"Last window deviation: {deviation_text}\n"

        f"Prediction window: {len(prediction_buffer)}"
        f"/{WINDOW_SIZE}"

    )

    update_state_color(
        last_predicted_state
    )


# ================= ANIMATION LOOP =================

def update(frame):

    global signal_lost

    # ---------- RECEIVE UDP PACKETS ----------

    while True:

        try:
            data, address = sock.recvfrom(1024)

        except BlockingIOError:
            break

        try:
            text = data.decode().strip()

        except UnicodeDecodeError:
            continue

        # ---------- ESP32 AUTO-DISCOVERY ----------

        if text == "DISCOVER_GSR":

            sock.sendto(b"GSR_OK", address)

            print(
                f"[DISCOVERY] ESP32 connected: "
                f"{address[0]}:{address[1]}"
            )

            continue

        # ---------- GSR DATA ----------

        try:
            value = int(text)

        except ValueError:
            continue

        process_sample(value)


    # ---------- UPDATE GRAPH ----------

    if time_history:

        raw_line.set_data(
            list(time_history),
            list(gsr_history)
        )

        mean_line.set_data(
            list(time_history),
            list(mean_history)
        )

        latest = time_history[-1]

        ax.set_xlim(

            max(
                0,
                latest - DISPLAY_DURATION
            ),

            max(
                DISPLAY_DURATION,
                latest
            )

        )

        # ---------- DYNAMIC Y-AXIS ----------

        values = list(gsr_history)

        values.extend(mean_history)

        if baseline is not None:

            values.extend([

                baseline,

                min_ref,

                max_ref,

                upper_threshold,

                lower_threshold

            ])

        low = min(values)
        high = max(values)

        padding = max(
            20,
            (high - low) * 0.2
        )

        ax.set_ylim(

            max(0, low - padding),

            min(ADC_MAX, high + padding)

        )

    # ---------- SIGNAL LOSS DETECTION ----------

    if last_sample_time is not None:

        if (
            time.monotonic() - last_sample_time
            > SIGNAL_TIMEOUT
        ):

            if not signal_lost:

                reset_signal_buffers()

                signal_lost = True

            status_text.set_text(
                "SIGNAL LOST\n"
                "Waiting for ESP32..."
            )

            update_state_color("Uncertain")

    update_prediction_status()

    return (

        raw_line,

        mean_line,

        baseline_line,

        upper_line,

        lower_line,

        min_ref_line,

        max_ref_line,

        status_text,

        prediction_text

    )


# ================= MAIN =================

print("=" * 70)
print("GSR REAL-TIME ADAPTIVE MONITORING")
print("=" * 70)

print(f"UDP port: {UDP_PORT}")

print("ADC resolution: 12-bit")

print(f"Sampling rate: {SAMPLING_RATE} Hz")

print(
    f"Sampling interval: "
    f"{1000 / SAMPLING_RATE:.0f} ms"
)

print(
    f"Baseline window: "
    f"{BASELINE_DURATION} sec "
    f"({BASELINE_WINDOW_SIZE} samples)"
)

print(
    f"Prediction window: "
    f"{PREDICTION_DURATION} sec "
    f"({WINDOW_SIZE} samples)"
)

print(
    f"Median filter: "
    f"{MEDIAN_FILTER_SIZE} samples"
)

print(
    f"Minimum reference range: "
    f"{MIN_VALID_RANGE}"
)

print(f"Relax threshold: {RELAX_THRESHOLD}%")

print(f"Stress threshold: +{STRESS_THRESHOLD}%")

print("State confirmation: DISABLED")

print("Prediction window overlap: DISABLED")

print("Continuous min-max calibration: ENABLED")

print("=" * 70)


animation = FuncAnimation(

    fig,

    update,

    interval=50,

    blit=False,

    cache_frame_data=False

)


try:

    plt.tight_layout()

    plt.show()

except KeyboardInterrupt:

    print("\nReceiver stopped.")

finally:

    sock.close()
