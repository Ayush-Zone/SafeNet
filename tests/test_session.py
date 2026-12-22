import base64
import csv
import json
import socket
import threading
import time
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from software.ingestion.session import export_samples, record_session, record_video, simulated_samples


class SessionTests(unittest.TestCase):
    def test_existing_session_is_protected(self):
        with tempfile.TemporaryDirectory() as temp, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            with self.assertRaises(FileExistsError):
                record_session(sock, Path(temp), 1)
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_video_round_trip_has_one_timestamp_per_encoded_frame(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("Video test uses the research environment")
        stop = threading.Event()
        frame = np.full((48, 64, 3), 128, dtype=np.uint8)
        def read_last_frame():
            stop.set()
            return True, frame
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            start = time.monotonic_ns()
            with patch.object(cv2, "VideoCapture") as capture:
                source = capture.return_value
                source.isOpened.return_value = True
                source.get.return_value = 25.0
                source.read.side_effect = read_last_frame
                self.assertEqual(record_video(0, folder, start, stop), 1)
            movie = cv2.VideoCapture(str(folder / "video.mp4"))
            try:
                ok, decoded = movie.read()
                self.assertTrue(ok)
                self.assertEqual(decoded.shape, frame.shape)
                self.assertFalse(movie.read()[0])
            finally:
                movie.release()
            with (folder / "video_frames.csv").open() as f:
                stamp, = list(csv.DictReader(f))
            self.assertEqual(stamp["frame_index"], "0")
            self.assertGreaterEqual(int(stamp["host_elapsed_ns"]), 0)

    def test_export_counts_fresh_gsr_and_retains_timing(self):
        samples = list(simulated_samples(2))
        self.assertEqual(len(samples), 100)
        order = [0, 0, 2, 1, *range(4, 100)]
        packets = [b"bad", *(json.dumps(samples[i]).encode() for i in order)]
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with (folder / "raw.jsonl").open("w", encoding="utf-8") as out:
                for i, raw in enumerate(packets):
                    row = {"payload_b64": base64.b64encode(raw).decode(),
                           "host_elapsed_ns": i * 1000000, "received_at_utc": "2026-12-12T00:00:00+00:00"}
                    out.write(json.dumps(row) + "\n")
            report = export_samples(folder)
            self.assertEqual(report["undecoded_datagrams"], 1)
            stream, = report["streams"]
            self.assertEqual((stream["imu_samples"], stream["gsr_samples"]), (99, 2))
            self.assertEqual((stream["duplicates"], stream["out_of_order"], stream["missing_within_range"]), (1, 1, 1))
            with (folder / "gsr.csv").open(newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([r["device_time_ms"] for r in rows], ["0", "1000"])
            self.assertEqual(rows[0]["host_elapsed_ns"], "1000000")
