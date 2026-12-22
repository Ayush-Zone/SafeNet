"""Prepare contiguous, unlabeled sensor windows from a recorded session."""

import argparse
import csv
import json
import math
import statistics
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Sensor:
    columns: tuple[str, ...]
    period_ms: int
    tolerance_ms: int
    window_samples: int
    stride_samples: int
    consecutive_sequences: bool


SENSORS = {
    "imu": Sensor(("ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s"),
                  20, 10, 100, 50, True),
    "gsr": Sensor(("gsr_raw",), 1000, 250, 30, 1, False),
}
IDENTITY = ("device_id", "session_id", "sequence", "device_time_ms")
FLOAT32_MAX = float(np.finfo(np.float32).max)


def read_streams(path: Path, columns: tuple[str, ...]):
    streams = defaultdict(list)
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        missing = set(IDENTITY + columns) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path}: missing columns {', '.join(sorted(missing))}")
        for row in reader:
            try:
                device, session = (row[key] for key in IDENTITY[:2])
                sequence, time_ms = (int(row[key]) for key in IDENTITY[2:])
                values = tuple(float(row[key]) for key in columns)
                if not (device and device.strip() and session and session.strip()):
                    raise ValueError("device and session IDs are required")
                if sequence < 0 or not 0 <= time_ms <= 2**63 - 1:
                    raise ValueError("invalid sequence or device timestamp")
                if not all(math.isfinite(value) and abs(value) <= FLOAT32_MAX for value in values):
                    raise ValueError("sensor values must be finite float32 numbers")
                if columns == ("gsr_raw",) and not (values[0].is_integer() and 0 <= values[0] <= 4095):
                    raise ValueError("GSR must be an integer ADC count from 0 to 4095")
            except (TypeError, ValueError) as error:
                raise ValueError(f"{path}:{reader.line_num}: {error}") from error
            streams[device, session].append((sequence, time_ms, values))
    return streams


def prepare_sensor(path: Path, sensor: Sensor):
    windows = []
    window_info = []
    stream_reports = []
    for (device, session), samples in sorted(read_streams(path, sensor.columns).items()):
        samples.sort(key=lambda sample: sample[0])
        boundaries = [0]
        intervals = []
        sequence_gaps = 0
        for index, (previous, current) in enumerate(pairwise(samples), start=1):
            sequence_step = current[0] - previous[0]
            if sequence_step == 0:
                raise ValueError(f"{path}: duplicate sequence {current[0]} for {device}/{session}")
            interval_ms = current[1] - previous[1]
            intervals.append(interval_ms)
            sequence_break = sensor.consecutive_sequences and sequence_step != 1
            sequence_gaps += int(sequence_break)
            if sequence_break or abs(interval_ms - sensor.period_ms) > sensor.tolerance_ms:
                boundaries.append(index)
        boundaries.append(len(samples))

        first_window = len(windows)
        for start, stop in pairwise(boundaries):
            for index in range(start, stop - sensor.window_samples + 1, sensor.stride_samples):
                window = samples[index:index + sensor.window_samples]
                windows.append([sample[2] for sample in window])
                window_info.append((device, session, window[0][1], window[-1][1]))
        stream_reports.append({
            "device_id": device,
            "session_id": session,
            "rows": len(samples),
            "segments": len(boundaries) - 1,
            "sequence_gaps": sequence_gaps if sensor.consecutive_sequences else None,
            "median_interval_ms": statistics.median(intervals) if intervals else None,
            "min_interval_ms": min(intervals, default=None),
            "max_interval_ms": max(intervals, default=None),
            "windows": len(windows) - first_window,
        })

    data = {
        "": np.asarray(windows, dtype=np.float32).reshape(-1, sensor.window_samples, len(sensor.columns)),
    }
    for index, (name, dtype) in enumerate(
        (("device_id", str), ("session_id", str), ("start_ms", np.int64), ("end_ms", np.int64))
    ):
        data[f"_{name}"] = np.asarray([entry[index] for entry in window_info], dtype=dtype)
    report = {
        "channels": sensor.columns,
        "expected_interval_ms": sensor.period_ms,
        "interval_tolerance_ms": sensor.tolerance_ms,
        "window_samples": sensor.window_samples,
        "stride_samples": sensor.stride_samples,
        "windows": len(windows),
        "streams": stream_reports,
    }
    return data, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path, help="Recorded folder with imu.csv and gsr.csv")
    parser.add_argument("--output", type=Path, help="New output folder (default: session/prepared)")
    args = parser.parse_args()
    output = args.output or args.session / "prepared"
    try:
        if output.exists():
            raise FileExistsError(f"{output} already exists. Choose a fresh --output folder.")
        arrays = {}
        report = {"source_session": str(args.session), "schema_version": 1}
        for name, sensor in SENSORS.items():
            data, report[name] = prepare_sensor(args.session / f"{name}.csv", sensor)
            arrays.update({f"{name}{suffix}": array for suffix, array in data.items()})

        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as work:
            staging = Path(work) / "prepared"
            staging.mkdir()
            np.savez_compressed(staging / "windows.npz", **arrays)
            (staging / "quality.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            staging.rename(output)
    except (OSError, ValueError, csv.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"Prepared {report['imu']['windows']} IMU and {report['gsr']['windows']} GSR windows in {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
