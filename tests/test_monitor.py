"""Local synthetic checks for the single-sheet dashboard contract."""
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from software.family.monitor import Monitor, simulated


class MonitorTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Monitor(Path(folder.name)/"test.db")
        self.now = 1800000000000
        self.packet = simulated("demo-1", self.now)

    def rows(self):
        out = io.StringIO(newline="")
        self.store.write_csv(out)
        out.seek(0)
        return list(csv.DictReader(out))

    def test_boundary_and_restart(self):
        for offset, bpm in [(-10000, 120),(-9900,70),(0,80)]:
            packet = dict(self.packet, timestamp=self.now+offset, bpm=bpm, pulse_raw=None)
            self.store.sample(packet, packet["timestamp"])
        self.store = Monitor(self.store.path)
        self.store.sample(packet, self.now)
        self.store.view("demo-1", self.now)
        self.store.view("demo-1", self.now)
        rows = self.rows()
        self.assertEqual(len(rows),4)
        self.assertEqual(float(rows[2]["bpm_avg_10s"]),75)
        self.assertEqual(rows[2]["pulse_avg_10s"],"")
        self.assertEqual(rows[2]["samples_10s"],"2")
        self.assertEqual(rows[2]["time_ist"],"13:30:00.000")
        self.assertEqual(len(self.store.view("device", self.now)["samples"]),2)
        self.assertFalse(self.store.view("device", self.now+10000)["samples"])

    def test_invalid_input_and_replay(self):
        for change in [dict(stress="=1+1"),dict(activity=""),dict(gsr_raw=4096),
                       dict(bpm=True),dict(temp_c=float("nan")),dict(latitude=0),
                       dict(timestamp=self.now+1),dict(timestamp=self.now-10000)]:
            with self.assertRaises(ValueError):
                self.store.sample(dict(self.packet, **change), self.now)
        self.store.sample(self.packet, self.now)
        with self.assertRaises(ValueError):
            self.store.sample(dict(self.packet, timestamp=self.now-1), self.now)
        self.assertEqual(len(self.rows()),1)

    def test_alerts_and_retry(self):
        event = dict(source="android-test", timestamp=self.now, event="SOS",
                     distance_m=None, sos_id=self.now)
        self.store.event(event, self.now)
        self.store.event(event, self.now)
        self.store.event(dict(event,event="SOS acknowledged",timestamp=self.now+1000), self.now+1000)
        self.assertEqual([r["event"] for r in self.rows()], ["SOS","SOS acknowledged"])
        with self.assertRaises(ValueError):
            self.store.event(dict(event, longitude=0), self.now)
        url = "https://script.google.com/macros/s/test/exec"
        with patch("software.family.monitor.urlopen") as send:
            send.return_value.__enter__.return_value = io.BytesIO(b'{"last":"wrong"}')
            with self.assertRaises(ValueError):
                self.store.sync_batch(url, "test")
            packet = json.loads(send.call_args.args[0].data)
            self.assertEqual(packet["start"],2)
            self.assertEqual(len(packet["rows"]),2)
            reply = json.dumps(dict(last=packet["rows"][-1][0])).encode()
            send.return_value.__enter__.return_value = io.BytesIO(reply)
            self.assertTrue(self.store.sync_batch(url, "test"))
            self.assertEqual(json.loads(send.call_args.args[0].data),packet)
            self.assertFalse(self.store.sync_batch(url, "test"))
