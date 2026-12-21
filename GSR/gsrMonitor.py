import socket
import time
import numpy as np
import matplotlib.pyplot as plt

from collections import deque
from matplotlib.animation import FuncAnimation


# ================= CONFIGURATION =================

UDP_IP = "0.0.0.0"
UDP_PORT = 5000

ADC_MAX = 4095
SAMPLING_RATE = 5

MEAN_DURATION = 10
DISPLAY_DURATION = 60

WINDOW_SIZE = MEAN_DURATION * SAMPLING_RATE
DISPLAY_SIZE = DISPLAY_DURATION * SAMPLING_RATE

MEDIAN_FILTER_SIZE = 5

SIGNAL_TIMEOUT = 1.0


# ================= UDP SOCKET =================

sock = socket.socket(
    socket.AF_INET,
    socket.SOCK_DGRAM
)

sock.bind((UDP_IP, UDP_PORT))
sock.setblocking(False)


# ================= DATA BUFFERS =================

median_buffer = deque(maxlen=MEDIAN_FILTER_SIZE)
mean_buffer = deque(maxlen=WINDOW_SIZE)

raw_history = deque(maxlen=DISPLAY_SIZE)
mean_history = deque(maxlen=DISPLAY_SIZE)
time_history = deque(maxlen=DISPLAY_SIZE)


# ================= STATE VARIABLES =================

start_time = time.monotonic()
last_sample_time = None

signal_lost = False


# ================= VISUALIZATION =================

fig, ax = plt.subplots(figsize=(13, 7))

fig.canvas.manager.set_window_title(
    "Real-Time GSR Monitor"
)

raw_line, = ax.plot(
    [],
    [],
    color="gray",
    alpha=0.7,
    linewidth=1.2,
    label="Raw GSR"
)

mean_line, = ax.plot(
    [],
    [],
    color="blue",
    linewidth=2.2,
    label=f"{MEAN_DURATION}-second filtered moving mean"
)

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

ax.set_title("Real-Time Raw GSR and Moving Mean")
ax.set_xlabel("Time (seconds)")
ax.set_ylabel("GSR ADC Value")

ax.set_xlim(0, DISPLAY_DURATION)
ax.set_ylim(0, ADC_MAX)

ax.legend(loc="upper right")
ax.grid(alpha=0.25)


# ================= RESET FILTERS =================

def reset_filters():

    median_buffer.clear()
    mean_buffer.clear()


# ================= PROCESS SAMPLE =================

def process_sample(value):

    global last_sample_time
    global signal_lost

    now = time.monotonic()
    elapsed = now - start_time

    # ---------- Signal interruption ----------

    if last_sample_time is not None:

        if now - last_sample_time > SIGNAL_TIMEOUT:
            reset_filters()

    last_sample_time = now
    signal_lost = False

    # ---------- ADC validation ----------

    if not 0 <= value <= ADC_MAX:
        return

    # ---------- Median filter ----------

    median_buffer.append(value)

    filtered = float(
        np.median(median_buffer)
    )

    # ---------- Moving mean ----------

    mean_buffer.append(filtered)

    moving_mean = float(
        np.mean(mean_buffer)
    )

    # ---------- Graph history ----------

    raw_history.append(value)
    mean_history.append(moving_mean)
    time_history.append(elapsed)

    # ---------- Window status ----------

    window_status = (
        "READY"
        if len(mean_buffer) == WINDOW_SIZE
        else "WARMING UP"
    )

    # ---------- Status display ----------

    status_text.set_color("black")

    status_text.set_text(

        f"Signal: CONNECTED\n"

        f"Sampling rate: {SAMPLING_RATE} Hz\n"

        f"Raw GSR: {value}\n"

        f"Filtered GSR: {filtered:.2f}\n"

        f"Moving mean: {moving_mean:.2f}\n"

        f"Window: {len(mean_buffer)}/{WINDOW_SIZE}\n"

        f"Window status: {window_status}"

    )


# ================= ANIMATION LOOP =================

def update(frame):

    global signal_lost

    # ---------- Receive UDP packets ----------

    while True:

        try:

            data, address = sock.recvfrom(1024)

        except BlockingIOError:

            break

        try:

            text = data.decode().strip()

        except UnicodeDecodeError:

            continue

        # ---------- ESP32 auto-discovery ----------

        if text in (
            "DISCOVER_GSR",
            "DISCOVER_SAFENET"
        ):

            sock.sendto(b"GSR_OK", address)

            print(
                f"[DISCOVERY] ESP32: "
                f"{address[0]}:{address[1]}"
            )

            continue

        # ---------- Raw GSR data ----------

        try:

            value = int(text)

        except ValueError:

            continue

        process_sample(value)

    # ---------- Update graph ----------

    if time_history:

        raw_line.set_data(
            list(time_history),
            list(raw_history)
        )

        mean_line.set_data(
            list(time_history),
            list(mean_history)
        )

        latest = time_history[-1]

        # ---------- Dynamic X-axis ----------

        ax.set_xlim(

            max(0, latest - DISPLAY_DURATION),

            max(DISPLAY_DURATION, latest)

        )

        # ---------- Dynamic Y-axis ----------

        values = (
            list(raw_history)
            + list(mean_history)
        )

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

    # ---------- Signal loss detection ----------

    if last_sample_time is not None:

        if (
            time.monotonic() - last_sample_time
            > SIGNAL_TIMEOUT
        ):

            if not signal_lost:

                reset_filters()
                signal_lost = True

            status_text.set_color("red")

            status_text.set_text(
                "SIGNAL LOST\n"
                "Waiting for ESP32..."
            )

    return raw_line, mean_line, status_text


# ================= MAIN =================

print("=" * 60)
print("REAL-TIME GSR MONITOR")
print("=" * 60)

print(f"UDP port: {UDP_PORT}")
print(f"Sampling rate: {SAMPLING_RATE} Hz")
print(f"ADC resolution: 12-bit")
print(f"Moving mean duration: {MEAN_DURATION} sec")
print(f"Moving mean window: {WINDOW_SIZE} samples")
print(f"Median filter: {MEDIAN_FILTER_SIZE} samples")
print(f"Display duration: {DISPLAY_DURATION} sec")
print("Waiting for ESP32...")

print("=" * 60)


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

    print("\nMonitoring stopped.")

finally:

    sock.close()