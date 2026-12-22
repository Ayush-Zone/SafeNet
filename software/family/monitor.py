"""Local, append-only research log. GPS and pairing data are never accepted here."""
import csv
import json
import math
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

IST = timezone(timedelta(hours=5, minutes=30))
ACTIVITIES = ("Walking", "Standing", "Sitting", "Still", "Sleeping", "Falling")
STATES = ("Relax", "Normal", "Stress")
EVENTS = ("request", "ok", "help", "ack", "SOS", "SOS acknowledged", "Red zone", "Caution", "Normal")
FIELDS = ("timestamp", "bpm", "pulse_raw", "gsr_raw", "temp_c", "activity", "stress")
COLUMNS = ("row_id", "date_ist", "time_ist", "source", *FIELDS, "bpm_avg_10s",
           "pulse_avg_10s", "gsr_avg_10s", "samples_10s", "event", "distance_m", "sos_id")


def validate(packet, now):
    if set(packet) != set(FIELDS) or type(packet["timestamp"]) is not int:
        raise ValueError
    if not now - 10000 < packet["timestamp"] <= now:
        raise ValueError
    if packet["activity"] not in ACTIVITIES or packet["stress"] not in STATES:
        raise ValueError
    for key, low, high in (("bpm", 1, 300), ("gsr_raw", 0, 4095),
                           ("pulse_raw", 0, 2**32-1), ("temp_c", -50, 100)):
        value = packet[key]
        if value is None and key in ("pulse_raw", "temp_c"):
            continue
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError


def simulated(source, now):
    second = now // 1000
    first = source == "demo-1"
    phase = second + (0 if first else 13)
    state = STATES[(phase // 20) % 3]
    return dict(timestamp=second * 1000, activity="Walking" if first else "Sitting",
                stress=state, bpm=round((82 if first else 74) + 5 * math.sin(phase * .85)),
                gsr_raw=round(1400 + STATES.index(state)*150 + 65*math.sin(phase*.72)),
                pulse_raw=round(2300 + 170*math.cos(phase*1.4) + 90*math.sin(phase*2)),
                temp_c=round((36.6 if first else 36.4) + .15*math.sin(phase*.5), 1))


class Monitor:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.sync_status = "Local only"
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS records (
                seq INTEGER PRIMARY KEY, row_id TEXT UNIQUE, date_ist TEXT, time_ist TEXT,
                source TEXT, timestamp INTEGER, bpm REAL, pulse_raw REAL, gsr_raw REAL,
                temp_c REAL, activity TEXT, stress TEXT, bpm_avg_10s REAL, pulse_avg_10s REAL,
                gsr_avg_10s REAL, samples_10s INTEGER, event TEXT, distance_m INTEGER,
                sos_id INTEGER, synced INTEGER DEFAULT 0)""")
            db.execute("CREATE INDEX IF NOT EXISTS series ON records(source,timestamp)")
            db.execute("CREATE INDEX IF NOT EXISTS history ON records(seq) WHERE event IS NOT NULL")
            db.execute("CREATE INDEX IF NOT EXISTS pending ON records(seq) WHERE synced=0")

    @staticmethod
    def append(db, data):
        dt = datetime.fromtimestamp(data["timestamp"]/1000, IST)
        data.update(date_ist=dt.date().isoformat(), time_ist=dt.strftime("%H:%M:%S.%f")[:-3])
        db.execute(f"INSERT INTO records ({','.join(COLUMNS)}) VALUES ({','.join('?' for _ in COLUMNS)})",
                   [data.get(key) for key in COLUMNS])

    def sample(self, packet, now, source="device"):
        validate(packet, now)
        stamp = packet["timestamp"]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            last = db.execute("SELECT * FROM records WHERE source=? AND bpm IS NOT NULL "
                              "ORDER BY timestamp DESC LIMIT 1", (source,)).fetchone()
            if last and last["timestamp"] >= stamp:
                if all(last[k] == packet[k] for k in FIELDS):
                    return
                raise ValueError
            prev = db.execute("SELECT bpm,pulse_raw,gsr_raw FROM records WHERE source=? "
                              "AND bpm IS NOT NULL AND timestamp>?", (source, stamp-10000)).fetchall()
            window = [*prev, packet]
            row = dict(packet, row_id=uuid.uuid4().hex, source=source, samples_10s=len(window))
            for key, avg in (("bpm","bpm_avg_10s"), ("pulse_raw","pulse_avg_10s"), ("gsr_raw","gsr_avg_10s")):
                values = [r[key] for r in window if r[key] is not None]
                row[avg] = round(sum(values)/len(values), 2) if values else None
            if packet["activity"] == "Falling" and (not last or last["activity"] != "Falling" or
                                                     stamp-last["timestamp"] >= 10000):
                row["event"] = "Possible fall"
            self.append(db, row)

    def event(self, msg, now):
        if set(msg) != {"source","timestamp","event","distance_m","sos_id"}:
            raise ValueError
        source, name, stamp = msg["source"], msg["event"], msg["timestamp"]
        if source not in ("demo-1", "demo-2", "browser-test", "android-test") or name not in EVENTS:
            raise ValueError
        if type(stamp) is not int or not now-300000 <= stamp <= now+5000:
            raise ValueError
        metres, sos = msg["distance_m"], msg["sos_id"]
        if name in ("Red zone","Caution","Normal"):
            if type(metres) is not int or {100:"Red zone",150:"Caution",200:"Normal",500:"Normal"}.get(metres) != name:
                raise ValueError
        elif metres is not None:
            raise ValueError
        if name in ("SOS","SOS acknowledged"):
            if type(sos) is not int or not 0 < sos <= now+5000:
                raise ValueError
        elif sos is not None:
            raise ValueError
        row_id = f"{source}-{name}-{sos or stamp}"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM records WHERE row_id=?", (row_id,)).fetchone():
                self.append(db, dict(msg, row_id=row_id))

    def view(self, source, now):
        if source not in ("demo-1","demo-2","device"):
            raise ValueError
        if source != "device":
            self.sample(simulated(source, now), now, source)
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            rows = db.execute("SELECT * FROM records WHERE source=? AND bpm IS NOT NULL AND "
                              "timestamp>? AND timestamp<=? ORDER BY timestamp", (source, now-10000, now))
            samples = [{key:r[key] for key in FIELDS} for r in rows]
            count = db.execute("SELECT coalesce(max(seq),0) FROM records").fetchone()[0]
            events = db.execute("SELECT source,event,timestamp,distance_m FROM records WHERE "
                                "event IS NOT NULL AND source IN (?, 'android-test','browser-test') "
                                "ORDER BY seq DESC LIMIT 4", (source,))
            return dict(samples=samples, events=[dict(r) for r in events], rows=count,
                        sync=self.sync_status, now=now)

    def write_csv(self, out):
        writer = csv.writer(out)
        writer.writerow(COLUMNS)
        with closing(sqlite3.connect(self.path)) as db:
            writer.writerows(db.execute(f"SELECT {','.join(COLUMNS)} FROM records ORDER BY seq"))

    def sync_batch(self, url, secret):
        with closing(sqlite3.connect(self.path)) as db:
            batch = db.execute(f"SELECT seq,{','.join(COLUMNS)} FROM records WHERE synced=0 "
                               "ORDER BY seq LIMIT 200").fetchall()
        if not batch:
            return False
        body = dict(secret=secret, header=COLUMNS, start=batch[0][0]+1, rows=[r[1:] for r in batch])
        req = Request(url, data=json.dumps(body).encode(), headers={"Content-Type":"application/json"})
        with urlopen(req, timeout=12) as resp:
            if json.load(resp) != {"last":batch[-1][1]}:
                raise ValueError
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE records SET synced=1 WHERE seq<=? AND synced=0", (batch[-1][0],))
        return True

    def start_sync(self, url, secret, stop):
        if not url and not secret:
            return
        if not re.fullmatch(r"https://script\.google\.com/macros/s/[\w-]+/exec", url) or len(secret)<32:
            self.sync_status = "Sheets setup incomplete"
            return
        self.sync_status = "Sheets pending"

        def worker():
            while not stop.is_set():
                try:
                    more = self.sync_batch(url, secret)
                    self.sync_status = "Sheets syncing" if more else "Sheets connected"
                    stop.wait(2 if more else 30)
                except (OSError, ValueError, sqlite3.Error):
                    self.sync_status = "Sheets retry pending"
                    stop.wait(60)
        threading.Thread(target=worker, daemon=True).start()
