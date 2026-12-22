"""Capture raw UDP traffic and export samples using the project demo decoder."""

import base64
import csv
import json
import math
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from .telemetry import parse_packet


def simulated_samples(seconds):
    for sequence in range(seconds * 50):
        phase = math.tau * sequence / 50
        packet = {
            "schema_version": 1, "device_id": "synthetic-esp32-01",
            "session_id": "simulated-bench", "sequence": sequence,
            "device_time_ms": sequence * 20,
            "accel_m_s2": [round(math.sin(phase), 4), 0, 9.81],
            "gyro_rad_s": [0, round(0.1 * math.cos(phase), 4), 0],
        }
        if sequence % 50 == 0:
            packet["gsr_raw"] = 1800 + (sequence // 50) % 100
        yield packet


def simulate(destination, seconds):
    start = time.monotonic()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        for packet in simulated_samples(seconds):
            due = start + packet["device_time_ms"] / 1000
            time.sleep(max(0, due - time.monotonic()))
            sender.sendto(json.dumps(packet).encode(), destination)


def export_samples(folder: Path):
    common = ["device_id", "session_id", "sequence", "device_time_ms",
              "host_elapsed_ns", "received_at_utc"]
    streams = {}
    seen = {}
    undecoded = total = 0
    with ExitStack() as stack:
        def writer(name, fields):
            file = stack.enter_context((folder / name).open("w", newline="", encoding="utf-8"))
            result = csv.writer(file)
            result.writerow(common + fields)
            return result

        imu = writer("imu.csv", ["ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s"])
        gsr = writer("gsr.csv", ["gsr_raw"])
        recording = stack.enter_context((folder / "raw.jsonl").open(encoding="utf-8"))
        for line in recording:
            total += 1
            row = json.loads(line)
            try:
                sample = parse_packet(base64.b64decode(row["payload_b64"]))
            except (ValueError, RecursionError):
                undecoded += 1
                continue
            key = (sample["device_id"], sample["session_id"])
            seq = sample["sequence"]
            if key not in streams:
                seen[key] = set()
                streams[key] = dict(device_id=key[0], session_id=key[1], imu_samples=0,
                                    gsr_samples=0, duplicates=0, out_of_order=0,
                                    first_sequence=seq, highest_sequence=seq)
            stats = streams[key]
            if seq in seen[key]:
                stats["duplicates"] += 1
                continue
            seen[key].add(seq)
            stats["out_of_order"] += int(seq < stats["highest_sequence"])
            stats["first_sequence"] = min(seq, stats["first_sequence"])
            stats["highest_sequence"] = max(seq, stats["highest_sequence"])
            prefix = [*key, seq, sample["device_time_ms"], row["host_elapsed_ns"], row["received_at_utc"]]
            imu.writerow(prefix + sample["accel_m_s2"] + sample["gyro_rad_s"])
            stats["imu_samples"] += 1
            if "gsr_raw" in sample:
                gsr.writerow(prefix + [sample["gsr_raw"]])
                stats["gsr_samples"] += 1
    for stats in streams.values():
        span = stats["highest_sequence"] - stats["first_sequence"] + 1
        stats["missing_within_range"] = span - stats["imu_samples"]
    return {"datagrams": total, "undecoded_datagrams": undecoded, "streams": list(streams.values())}


def record_video(source, folder, start_ns, stop):
    import cv2

    camera = cv2.VideoCapture(source)
    movie = None
    frames = 0
    try:
        if not camera.isOpened():
            raise OSError("Cannot open the requested video source")
        fps = camera.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            fps = 30
        with (folder / "video_frames.csv").open("x", newline="", encoding="utf-8") as file:
            timeline = csv.writer(file)
            timeline.writerow(["frame_index", "host_elapsed_ns"])
            while not stop.is_set():
                ok, frame = camera.read()
                elapsed = time.monotonic_ns() - start_ns
                if not ok:
                    raise OSError("Video source stopped returning frames")
                if movie is None:
                    height, width = frame.shape[:2]
                    movie = cv2.VideoWriter(str(folder / "video.mp4"),
                                            cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
                    if not movie.isOpened():
                        raise OSError("Cannot open the MP4 writer")
                movie.write(frame)
                timeline.writerow([frames, elapsed])
                frames += 1
        if not frames:
            raise OSError("Camera returned no frames before recording stopped")
    finally:
        if movie is not None:
            movie.release()
        camera.release()
    return frames


def record_session(listener, folder, duration, camera=None):
    folder.mkdir(parents=True, exist_ok=False)
    start_ns = time.monotonic_ns()
    meta = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "decoder": "demo-v1",
            "camera_index": camera, "requested_seconds": duration, "status": "recording"}
    metadata = folder / "metadata.json"
    metadata.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    stop = threading.Event()
    listener.settimeout(0.1)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool, (folder / "raw.jsonl").open(
            "x", encoding="utf-8", buffering=1
        ) as raw_file:
            video = pool.submit(record_video, camera, folder, start_ns, stop) if camera is not None else None
            print(f"Recording on {listener.getsockname()} into {folder}", flush=True)
            try:
                while time.monotonic_ns() - start_ns < duration * 1_000_000_000:
                    if video is not None and video.done():
                        video.result()
                    try:
                        payload, _ = listener.recvfrom(65535)
                    except socket.timeout:
                        continue
                    row = {"host_elapsed_ns": time.monotonic_ns() - start_ns,
                           "received_at_utc": datetime.now(timezone.utc).isoformat(),
                           "payload_b64": base64.b64encode(payload).decode("ascii")}
                    raw_file.write(json.dumps(row) + "\n")
                meta["status"] = "completed"
            except KeyboardInterrupt:
                meta["status"] = "interrupted"
            finally:
                stop.set()
                if video is not None:
                    meta["video_frames"] = video.result()
    except Exception as error:
        meta.update(status="failed", error=str(error))
        raise
    finally:
        meta["ended_at_utc"] = datetime.now(timezone.utc).isoformat()
        if (folder / "raw.jsonl").exists():
            meta.update(export_samples(folder))
        metadata.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta
