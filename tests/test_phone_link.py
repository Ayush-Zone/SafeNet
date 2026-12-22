"""Synthetic fixes only. No phone, internet access, or persisted locations."""
import hashlib
import http.client
import base64
import json
import os
import threading
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from software.family import phone_link as link


class PhoneTest(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000000
        self.clock = patch.object(link, "now_ms", side_effect=lambda: self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.state = link.Session()
        self.pair = self.state.begin()
        self.owner = self.pair["owner"]
        self.aes = AESGCM(hashlib.sha256(self.pair["code"].encode()).digest())

    def packet(self, **changes):
        data = dict(action="fix", latitude=23.3441, longitude=85.3096,
                    accuracy_m=9, timestamp=self.now)
        data.update(changes)
        nonce = os.urandom(12)
        return nonce + self.aes.encrypt(nonce, json.dumps(data).encode(), b"SafeNet fix v1")

    def test_newest_only_and_stop(self):
        data = self.packet()
        reply = self.state.receive(data)
        self.assertEqual(self.aes.decrypt(reply[:12], reply[12:], b"SafeNet ack v1"),
                         hashlib.sha256(data).digest())
        self.assertEqual(self.state.read(self.owner)["latitude"], 23.3441)
        self.assertRaises(ValueError, self.state.receive, data)
        self.now += 1000
        self.state.receive(self.packet(latitude=23.35))
        self.assertEqual(self.state.read(self.owner)["latitude"], 23.35)
        self.state.receive(self.packet(action="stop"))
        self.assertRaises(PermissionError, self.state.read, self.owner)
        self.assertRaises(PermissionError, self.state.receive, data)

    def enable_tests(self):
        self.pair = self.state.begin(allow_tests=True)
        self.owner = self.pair['owner']
        self.aes = AESGCM(hashlib.sha256(self.pair['code'].encode()).digest())

    def control(self, action, stamp=None, metres=0):
        event = dict(action=action, timestamp=self.now if stamp is None else stamp, metres=metres)
        nonce = os.urandom(12)
        body = nonce + self.aes.encrypt(nonce, json.dumps(event).encode(), b'SafeNet fix v1')
        reply = self.state.receive(body)
        receipt = self.aes.decrypt(reply[:12], reply[12:], b'SafeNet ack v1')
        self.assertEqual(receipt[:-1], hashlib.sha256(body).digest())
        return receipt[-1]

    def test_sos_is_separate_from_distance_and_transport_receipt(self):
        self.assertRaises(PermissionError, self.control, 'practice')
        self.enable_tests()
        self.control('practice')
        self.control('distance', metres=100)
        stamp = self.now
        self.assertEqual(self.control('sos'), 1)
        self.now += 1000
        self.control('distance', metres=500)
        self.assertIsNone(self.state.read(self.owner))
        self.assertEqual(self.state.sample['metres'], 500)
        self.assertEqual(self.control('check', stamp), 1)
        self.assertRaises(PermissionError, self.state.acknowledge, 'another tab', stamp)
        self.assertRaises(ValueError, self.state.acknowledge, self.owner, stamp + 1)
        self.assertRaises(ValueError, self.control, 'sos')
        self.state.acknowledge(self.owner, stamp)
        self.assertEqual(self.control('check', stamp), 2)
        self.assertEqual(self.control('sos', stamp), 2)
        self.assertEqual(self.control('sos'), 1)
        self.assertRaises(ValueError, self.state.acknowledge, self.owner, stamp)
        self.state.stop(self.owner)
        self.assertIsNone(self.state.sos)
        self.assertIsNone(self.state.sample)

    def test_practice_session_rejects_invalid_inputs_and_expires(self):
        self.enable_tests()
        self.control('practice')
        self.assertRaises(ValueError, self.control, 'distance', metres=101)
        self.assertRaises(ValueError, self.control, 'sos', self.now - 60000)
        self.assertRaises(ValueError, self.control, 'sos', self.now + 5001)
        self.assertRaises(ValueError, self.state.receive, self.packet())
        self.control('distance', metres=150)
        self.assertRaises(ValueError, self.control, 'distance', self.now - 1, 100)
        self.control('sos')
        self.now += 36000
        self.assertRaises(PermissionError, self.control, 'check')
        self.assertIsNone(self.state.sos)
        self.assertIsNone(self.state.sample)

    def test_sos_before_first_fix_and_gps_expiry(self):
        self.enable_tests()
        self.state.receive(self.packet(action='hello'))
        self.control('sos')
        self.assertRaises(ValueError, self.control, 'distance', metres=200)
        self.state.receive(self.packet(timestamp=self.now-50000))
        self.now += 10000
        self.assertRaises(PermissionError, self.state.read, self.owner)
        self.assertIsNone(self.state.sos)

    def test_rejects_wrong_key_tampering_stale_future_and_bad_positions(self):
        bad = self.packet()[:-1] + b"XX"
        self.assertRaises(PermissionError, self.state.receive, bad)
        for fields in [dict(latitude=True), dict(latitude=90), dict(accuracy_m=-1),
                       dict(longitude=float("nan")), dict(action="unknown"),
                       dict(timestamp=self.now-60000), dict(timestamp=self.now+5001)]:
            with self.assertRaises(ValueError):
                self.state.receive(self.packet(**fields))
        self.assertIsNone(self.state.read(self.owner))
        self.assertRaises(PermissionError, self.state.read, "stranger")
        self.assertRaises(PermissionError, self.state.stop, "stranger")

    def test_expiry_and_tab_disconnect(self):
        self.state.receive(self.packet(timestamp=self.now-40000))
        self.now += 20000
        self.state.expire()
        self.assertIsNone(self.state.fix)
        self.assertRaises(PermissionError, self.state.read, self.owner)
        pair = self.state.begin()
        self.now += 36000
        self.state.expire()
        self.assertRaises(PermissionError, self.state.read, pair["owner"])

    def test_pairing_rotates_keys_and_times_out(self):
        packet = self.packet()
        pair = self.state.begin()
        self.assertRaises(PermissionError, self.state.read, self.owner)
        self.assertRaises(PermissionError, self.state.receive, packet)
        for _ in range(9):
            self.now += 30000
            self.assertIsNone(self.state.read(pair["owner"]))
        self.now += 30000
        self.state.expire()
        self.assertRaises(PermissionError, self.state.read, pair["owner"])

    def test_qr_contains_installer_address_only(self):
        import cv2
        import numpy as np
        raw = base64.b64decode(link.installer_qr("192.168.1.20"))
        image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        text, _, _ = cv2.QRCodeDetector().detectAndDecode(image)
        self.assertEqual(text, "http://192.168.1.20:8765/apk")

    def test_http_access_boundaries(self):
        server = link.Server(("127.0.0.1", 0), link.Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        addr = "127.0.0.1:" + str(server.server_port)

        def request(route, host=addr, origin="http://"+addr, body=b"{}"):
            conn = http.client.HTTPConnection(addr, timeout=3)
            conn.request("POST", route, body, {"Origin": origin, "Host": host,
                                               "Content-Type": "application/json"})
            resp = conn.getresponse()
            content = resp.read()
            conn.close()
            return resp, content

        self.assertEqual(request("/link/begin", origin="https://untrusted.invalid")[0].status, 403)
        self.assertEqual(request("/link/begin", host="untrusted.invalid")[0].status, 403)
        self.assertEqual(request("/link/begin", origin="null")[0].status, 403)
        resp, data = request("/link/begin", origin=link.SITE)
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.getheader("Access-Control-Allow-Origin"), link.SITE)
        self.assertEqual(resp.getheader("Cache-Control"), "no-store")
        owner = json.loads(data)["owner"]
        self.assertEqual(request("/link/read", body=b'{"owner":"bad"}')[0].status, 403)
        self.assertEqual(request("/link/stop", body=json.dumps({"owner":owner}).encode())[0].status, 200)
        self.assertEqual(request("/link/read", body=json.dumps({"owner":owner}).encode())[0].status, 403)
