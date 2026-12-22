import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Dataset preparation uses the research environment")
class PreparationTests(unittest.TestCase):
    def test_cli_keeps_window_samples_contiguous_and_orders_arrivals(self):
        with tempfile.TemporaryDirectory() as temp:
            session = Path(temp)
            with (session / "imu.csv").open("w", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["device_id", "session_id", "sequence", "device_time_ms",
                                 "ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s"])
                for sequence in reversed([*range(100), *range(101, 201)]):
                    writer.writerow(["board-a", "capture-a", sequence, sequence * 20,
                                     sequence, 2, 3, 4, 5, 6])
                for sequence in range(99):
                    writer.writerow(["board-b", "capture-a", sequence, sequence * 20,
                                     sequence, 2, 3, 4, 5, 6])
            with (session / "gsr.csv").open("w", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["device_id", "session_id", "sequence", "device_time_ms", "gsr_raw"])
                for index in [*range(30), *range(31, 61)]:
                    writer.writerow(["board-a", "capture-a", index * 50, index * 1000, 1200])

            command = [sys.executable, "-m", "software.analysis", str(session)]
            result = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            output = session / "prepared"
            with np.load(output / "windows.npz", allow_pickle=False) as windows:
                self.assertEqual(windows["imu"].shape, (2, 100, 6))
                self.assertEqual(windows["imu"][0, 0].tolist(), [0, 2, 3, 4, 5, 6])
                self.assertEqual(windows["imu_start_ms"].tolist(), [0, 2020])
                self.assertEqual(windows["imu_device_id"].tolist(), ["board-a", "board-a"])
                self.assertEqual(windows["gsr"].shape, (2, 30, 1))
                self.assertEqual(windows["gsr_start_ms"].tolist(), [0, 31000])
                self.assertTrue(np.all(windows["gsr"] == 1200))
            report = json.loads((output / "quality.json").read_text(encoding="utf-8"))
            self.assertEqual(report["imu"]["streams"][0]["segments"], 2)
            self.assertEqual(report["imu"]["streams"][1]["windows"], 0)
            self.assertEqual(report["gsr"]["streams"][0]["median_interval_ms"], 1000)

            result = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(json.loads((output / "quality.json").read_text(encoding="utf-8")), report)
