"""SafeNet Wi-Fi receiver with ephemeral GPS and a separate local research log."""
import argparse
import errno
import http.client
import base64
import hashlib
import ipaddress
import json
import math
import mimetypes
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

if __package__:
    from .monitor import Monitor
    from . import sheet_settings
else:
    from monitor import Monitor
    import sheet_settings

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
APK = ROOT / "android" / "SafeNet-GPS.apk"
SITE = "https://safenet-family-ranchi.stillvenus514.chatgpt.site"
NETWORKS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
PORT = 8765


def now_ms():
    return time.time_ns() // 1_000_000


def lan_ip(address):
    return any(ipaddress.ip_address(address) in net for net in NETWORKS)


def addresses():
    options = []
    try:
        # Select the primary interface using the routing table. No packet is sent.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(("192.0.2.1", 9))
            options.append(route.getsockname()[0])
    except OSError:
        pass
    try:
        options.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return list(dict.fromkeys(ip for ip in options if lan_ip(ip)))


def installer_qr(ip):
    """The optional scan shortcut contains no session credentials or GPS data."""
    try:
        import cv2
    except ImportError:
        return ""
    if not hasattr(cv2, "QRCodeEncoder_create"):
        return ""
    image = cv2.QRCodeEncoder_create().encode(f"http://{ip}:{PORT}/apk")
    image = cv2.copyMakeBorder(image, 3, 3, 3, 3, cv2.BORDER_CONSTANT, value=255)
    image = cv2.resize(image, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
    return base64.b64encode(cv2.imencode(".png", image)[1]).decode("ascii")


class Session:
    """One laptop tab owns one session. Server serializes access to this object."""
    def __init__(self, monitor=None):
        self.monitor = monitor
        self.clear()

    def clear(self):
        self.owner = self.aes = self.fix = None
        self.deadline = self.last_poll = 0
        self.allow_tests = False
        self.log_failed = False
        self.mode = self.sos = self.sample = None

    def begin(self, allow_tests=False):
        self.clear()
        self.allow_tests = allow_tests
        self.owner = secrets.token_urlsafe(24)
        code = "".join(secrets.choice("23456789ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(16))
        self.aes = AESGCM(hashlib.sha256(code.encode("ascii")).digest())
        self.last_poll = now_ms()
        self.deadline = self.last_poll + 300_000
        hosts = addresses()
        return {"owner": self.owner, "code": code, "hosts": hosts,
                "qr": {ip: installer_qr(ip) for ip in hosts} if APK.is_file() else {}}

    def expire(self):
        now = now_ms()
        if self.owner and (now >= self.deadline or now - self.last_poll >= 35_000):
            self.clear()

    def read(self, owner):
        self.expire()
        if not self.owner or not isinstance(owner, str) or not owner.isascii() or not secrets.compare_digest(self.owner, owner):
            raise PermissionError
        self.last_poll = now_ms()
        return self.fix

    def stop(self, owner):
        self.read(owner)
        self.clear()

    def acknowledge(self, owner, stamp):
        self.read(owner)
        if not self.sos or type(stamp) is not int or stamp != self.sos['timestamp']:
            raise ValueError
        if not self.sos['acknowledged']:
            self.record("SOS acknowledged", now_ms(), sos_id=stamp)
            self.sos['acknowledged'] = True

    def record(self, event, timestamp, distance_m=None, sos_id=None):
        if self.monitor:
            try:
                self.monitor.event(dict(source="android-test", event=event, timestamp=timestamp,
                                        distance_m=distance_m, sos_id=sos_id), now_ms())
            except (sqlite3.Error, ValueError):
                # A failed archive must not suppress the phone drill or its reply.
                self.log_failed = True

    def control(self, msg):
        # An older web client would silently miss drills. Require explicit support.
        if not self.allow_tests:
            raise PermissionError
        action = msg['action']
        stamp = msg.get('timestamp')
        metres = msg.get('metres')
        if set(msg) != {'action', 'timestamp', 'metres'} or type(stamp) is not int or type(metres) is not int:
            raise ValueError
        if action != 'distance' and metres != 0:
            raise ValueError
        now = now_ms()
        if action != 'check' and not now - 60_000 < stamp <= now + 5000:
            raise ValueError
        if action == 'practice':
            if self.mode == 'gps':
                raise ValueError
            self.mode = 'practice'
            return 0
        if not self.mode:
            raise ValueError
        if action == 'distance':
            if self.mode != 'practice' or metres not in (100, 150, 200, 500):
                raise ValueError
            if self.sample and stamp <= self.sample['timestamp']:
                if self.sample != {'timestamp': stamp, 'metres': metres}:
                    raise ValueError
            else:
                band = {100:"Red zone", 150:"Caution", 200:"Normal", 500:"Normal"}[metres]
                self.record(band, stamp, distance_m=metres)
                self.sample = {'timestamp': stamp, 'metres': metres}
            return 0
        # Retrying the same SOS is idempotent. A distance update never clears it.
        if action == 'sos' and (not self.sos or self.sos['timestamp'] != stamp):
            if self.sos and (not self.sos['acknowledged'] or stamp < self.sos['timestamp']):
                raise ValueError
            self.record("SOS", stamp, sos_id=stamp)
            self.sos = {'timestamp': stamp, 'acknowledged': False}
        if not self.sos or self.sos['timestamp'] != stamp:
            return 0
        return 2 if self.sos['acknowledged'] else 1

    def receive(self, body):
        self.expire()
        aes = self.aes
        if not aes or not 29 <= len(body) <= 1024:
            raise PermissionError
        try:
            msg = json.loads(aes.decrypt(body[:12], body[12:], b"SafeNet fix v1"))
        except InvalidTag:
            raise PermissionError from None
        if not isinstance(msg, dict):
            raise ValueError
        action = msg.get("action")
        receipt = hashlib.sha256(body).digest()
        if action in ('practice', 'distance', 'sos', 'check'):
            receipt += bytes([self.control(msg)])
        elif action == "stop":
            self.clear()
        elif self.mode == 'practice':
            raise ValueError
        elif action == "fix":
            stamp = msg.get("timestamp")
            now = now_ms()
            if type(stamp) is not int or not now-60_000 < stamp <= now+5000:
                raise ValueError
            if self.fix and stamp <= self.fix["timestamp"]:
                raise ValueError
            point = {"timestamp": stamp}
            for key, low, high in (("latitude", -85.05112878, 85.05112878),
                                   ("longitude", -180, 180), ("accuracy_m", 0, 100_000)):
                n = msg.get(key)
                if type(n) not in (int, float) or not low <= n <= high or not math.isfinite(n):
                    raise ValueError
                point[key] = n
            if not point["accuracy_m"]:
                raise ValueError
            self.mode = "gps"
            self.fix = point
            self.deadline = min(stamp, now) + 60_000
        elif action == "hello":
            self.mode = "gps"
        else:
            raise ValueError
        nonce = os.urandom(12)
        return nonce + aes.encrypt(nonce, receipt, b"SafeNet ack v1")


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"
    request_queue_size = 64

    def __init__(self, address, handler, monitor=None):
        self.monitor = monitor
        self.state = Session(monitor)
        self.lock = threading.Lock()
        super().__init__(address, handler)

    def service_actions(self):
        with self.lock:
            self.state.expire()


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def local(self):
        return self.client_address[0] == "127.0.0.1" and self.headers.get("Host") in {
            f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

    def owner_request(self):
        return self.local() and self.headers.get("Origin") in {
            SITE, "http://" + self.headers["Host"]}

    def respond(self, status, data=b"", mime="application/json", stream=None):
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if mime == "application/vnd.android.package-archive":
            self.send_header("Content-Disposition", 'attachment; filename="SafeNet-GPS.apk"')
        if mime.startswith("text/csv"):
            self.send_header("Content-Disposition", 'attachment; filename="SafeNet-history.csv"')
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data) if stream is None else stream.tell()))
        if self.owner_request():
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Vary", "Origin")
        try:
            self.end_headers()
            if stream is not None:
                stream.seek(0)
                shutil.copyfileobj(stream, self.wfile)
            elif data:
                self.wfile.write(data)
        except ConnectionError:
            # A closing tab or a cancelled transfer can drop the socket mid-response.
            self.close_connection = True

    def do_OPTIONS(self):
        self.respond(204 if self.owner_request() and self.path.startswith("/link/") else 403)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/apk" and (self.local() or lan_ip(self.client_address[0])) and APK.is_file():
            return self.respond(200, APK.read_bytes(), "application/vnd.android.package-archive")
        if not self.local():
            return self.respond(403)
        file = (DIST / (path[1:] if path != "/" else "index.html")).resolve()
        if not file.is_relative_to(DIST) or not file.is_file():
            return self.respond(404)
        mime = {".js":"text/javascript", ".webmanifest":"application/manifest+json",
                ".woff2":"font/woff2"}.get(file.suffix) or mimetypes.guess_type(file)[0]
        self.respond(200, file.read_bytes(), mime or "application/octet-stream")

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 1 <= size <= 1024 or self.headers.get("Transfer-Encoding"):
                return self.respond(400)
            body = self.rfile.read(size)
            state = self.server.state
            if self.path == "/phone":
                if not (self.local() or lan_ip(self.client_address[0])) or "Origin" in self.headers:
                    return self.respond(403)
                with self.server.lock:
                    ack = state.receive(body)
                return self.respond(200, ack, "application/octet-stream")
            if self.path.startswith("/monitor/"):
                return self.monitor_request(body)
            if not self.owner_request() or self.headers.get_content_type() != "application/json":
                return self.respond(403)
            msg = json.loads(body)
            if not isinstance(msg, dict):
                raise ValueError
            with self.server.lock:
                if self.path == "/link/begin":
                    result = state.begin(allow_tests=msg.get("drills") is True)
                elif self.path == "/link/read":
                    result = {"fix": state.read(msg.get("owner")), "mode": state.mode,
                              "sample": state.sample, "sos": state.sos, "logFailed": state.log_failed}
                elif self.path == "/link/ack":
                    state.acknowledge(msg.get("owner"), msg.get("timestamp"))
                    result = {"sos": state.sos}
                elif self.path == "/link/stop":
                    state.stop(msg.get("owner"))
                    result = {}
                else:
                    raise ValueError
            self.respond(200, json.dumps(result).encode())
        except PermissionError:
            self.respond(403)
        except (ValueError, RecursionError, OverflowError):
            self.respond(400)
        except sqlite3.Error:
            self.respond(503)

    def monitor_request(self, body):
        store = self.server.monitor
        if not self.local() or not store or self.headers.get_content_type() != "application/json":
            raise PermissionError
        if self.path == "/monitor/sample":
            if "Origin" in self.headers:
                raise PermissionError
            if self.headers.get("X-SafeNet-Fixture") and self.server.server_address[0] != "127.0.0.1":
                raise PermissionError
        elif self.headers.get("Origin") != "http://" + self.headers["Host"]:
            raise PermissionError
        msg = json.loads(body)
        if not isinstance(msg, dict):
            raise ValueError
        result = {}
        if self.path == "/monitor/sample":
            store.sample(msg, now_ms())
        elif self.path == "/monitor/event":
            if msg.get("source") == "android-test":
                raise PermissionError
            store.event(msg, now_ms())
        elif self.path == "/monitor/view":
            result = store.view(msg.get("source"), now_ms())
        elif self.path == "/monitor/csv":
            with tempfile.TemporaryFile("w+", encoding="utf-8-sig", newline="", dir=store.path.parent) as file:
                store.write_csv(file)
                file.flush()
                return self.respond(200, mime="text/csv; charset=utf-8", stream=file.buffer)
        else:
            raise ValueError
        self.respond(200, json.dumps(result).encode())


def running_receiver():
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=3)
    try:
        conn.request("POST", "/monitor/view", b'{"source":"device"}',
                     {"Origin": f"http://127.0.0.1:{PORT}", "Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status == 200:
            data = json.load(response)
            return isinstance(data, dict) and {"samples","sync","rows","events"} <= data.keys()
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--loopback", action="store_true", help="Synthetic tests only")
    args = parser.parse_args()
    url = f"http://127.0.0.1:{PORT}/#overview"
    host = "127.0.0.1" if args.loopback else "0.0.0.0"
    filename = "monitor-test.sqlite3" if args.loopback else "monitor.sqlite3"
    store = Monitor(ROOT.parents[1] / "data" / "local" / filename)
    stop = threading.Event()
    try:
        server = Server((host, PORT), Handler, store)
    except OSError as error:
        if error.errno != errno.EADDRINUSE and getattr(error, "winerror", None) != 10048:
            raise
        if not args.loopback and running_receiver():
            print("SafeNet already running. Restart the original receiver to apply new settings.")
            if not args.no_browser:
                webbrowser.open(url)
            return
        raise SystemExit(f"Port {PORT} is busy. Close the previous receiver before starting.") from None
    with server:
        if not args.loopback:
            try:
                store.start_sync(*sheet_settings.load(), stop)
            except (OSError, ValueError):
                store.sync_status = "Open Setup Google Sheets.cmd to repair saved settings"
            print(store.sync_status)
        print("SafeNet GPS test  |  Keep this window open. Press Ctrl+C to stop.")
        print(url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            with server.lock:
                server.state.clear()


if __name__ == "__main__":
    main()
