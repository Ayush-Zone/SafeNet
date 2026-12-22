import json
import socket
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from software.ingestion.telemetry import parse_packet, receive_packets, replay_packets


FIXTURE = Path(__file__).resolve().parents[1] / "data" / "synthetic" / "esp32-demo.jsonl"
PACKET = {
    "schema_version": 1,
    "device_id": "demo-wearable",
    "session_id": "demo-session",
    "sequence": 4,
    "device_time_ms": 80,
    "accel_m_s2": [0.1, 0.2, 9.8],
    "gyro_rad_s": [0.0, 0.1, 0.0],
    "gsr_raw": 2100,
}


class IngestionTests(unittest.TestCase):
    def test_parser_preserves_device_time_and_all_readings(self):
        self.assertEqual(parse_packet(json.dumps(PACKET).encode("utf-8")), PACKET)

    def test_parser_rejects_invalid_packets(self):
        invalid = [b"broken JSON", b"[]", b"\xff", b" " * 4097]
        for field, value in [
            ("schema_version", True),
            ("schema_version", 2),
            ("device_id", " "),
            ("session_id", ""),
            ("sequence", -1),
            ("device_time_ms", True),
            ("accel_m_s2", [1, 2]),
            ("accel_m_s2", [1, 2, 10**350]),
            ("gyro_rad_s", [0, float("nan"), 0]),
            ("gsr_raw", -1),
            ("received_at_utc", "caller-supplied timestamp"),
        ]:
            invalid.append(json.dumps(PACKET | {field: value}).encode("utf-8"))
        for raw in invalid:
            with self.subTest(raw=raw[:200]), self.assertRaises(ValueError):
                parse_packet(raw)

    def test_udp_receiver_skips_bad_packets_and_saves_timestamped_samples(self):
        with (
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener,
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender,
            tempfile.TemporaryDirectory() as temp_dir,
        ):
            listener.bind(("127.0.0.1", 0))
            listener.settimeout(2)
            destination = listener.getsockname()
            sender.sendto(b"invalid", destination)
            self.assertEqual(replay_packets(FIXTURE, destination), 4)

            capture = Path(temp_dir) / "capture.jsonl"
            with self.assertLogs("software.ingestion.telemetry", level="WARNING"):
                self.assertEqual(receive_packets(listener, capture, limit=4), 4)
            rows = [json.loads(line) for line in capture.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([row["packet"]["sequence"] for row in rows], [0, 1, 3, 2])
            self.assertEqual(rows[0]["packet"]["device_id"], "synthetic-esp32-01")
            self.assertEqual(datetime.fromisoformat(rows[0]["received_at_utc"]).tzinfo, timezone.utc)

            self.assertEqual(replay_packets(capture, destination), 4)
            self.assertEqual(parse_packet(listener.recv(65535)), rows[0]["packet"])

    def test_replay_reports_which_line_was_invalid(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            capture = Path(temp_dir) / "capture.jsonl"
            capture.write_text("\nmalformed\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"capture\.jsonl:2:"):
                replay_packets(capture, ("127.0.0.1", 5500))
