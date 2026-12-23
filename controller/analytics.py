"""Device analytics stored on the local controller.

Each controller keeps the history of its own devices in a local SQLite file:
state changes (on/off, brightness, online, measured power) and weather samples. The central
does not store analytics; it asks the controller, which aggregates the data
into time buckets for the requested range and returns only the summary.
Everything is recorded live: a device's history starts when it was added.
"""

import hashlib
import json
import math
import threading
import time
from datetime import datetime
from pathlib import Path

from controller.storage import open_db

# range key -> (span, bucket size) in seconds
RANGES = {"24h": (86400, 3600), "7d": (7 * 86400, 6 * 3600), "30d": (30 * 86400, 86400)}
RETENTION_SECONDS = 35 * 86400
LOG_LIMIT = 200  # a device's reports in its log, newest first
WEATHER_SAMPLE_SECONDS = 60
# A plug's measured power is stored when it changes this much (and by this share), or this often if it changed:
# a few hundred rows a day, not one every poll.
POWER_STEP_W, POWER_STEP_SHARE, POWER_REFRESH_SECONDS = 0.5, 0.05, 300


def analytics_path(config_path, config, name):
    state_dir = Path(config_path).resolve().parent / config.get("mock_state_dir", "mock-state")
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / ("analytics-%s.sqlite3" % hashlib.sha256(name.encode("utf-8")).hexdigest()[:16])


def _local_offset(ts):
    return datetime.fromtimestamp(ts).astimezone().utcoffset().total_seconds()


def bucket_starts(range_key, now):
    """Bucket start times, aligned to local hours/days; the last bucket contains now."""
    span, size = RANGES[range_key]
    offset = _local_offset(now)
    end = math.floor((now + offset) / size) * size - offset + size
    count = span // size
    return [end - (count - i) * size for i in range(count)]


class AnalyticsStore:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.db = open_db(path)
        self.kinds = {}  # device id -> kind, for the devices this controller manages (see `track`)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS state_events (
                ts REAL NOT NULL, device_id TEXT NOT NULL, field TEXT NOT NULL, value REAL NOT NULL)""")
            self.db.execute("CREATE INDEX IF NOT EXISTS state_events_lookup ON state_events (device_id, field, ts)")
            self.db.execute("""CREATE TABLE IF NOT EXISTS weather_samples (
                ts REAL NOT NULL, device_id TEXT NOT NULL, temperature REAL, humidity REAL, pressure REAL,
                wind REAL, direction REAL, rain REAL)""")
            self.db.execute("CREATE INDEX IF NOT EXISTS weather_samples_lookup ON weather_samples (device_id, ts)")
            self.db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            # A sensor's reports (the device's log, as the maker's app shows it): its states when it told them.
            self.db.execute("""CREATE TABLE IF NOT EXISTS reports (
                ts REAL NOT NULL, device_id TEXT NOT NULL, items TEXT NOT NULL)""")
            self.db.execute("CREATE INDEX IF NOT EXISTS reports_lookup ON reports (device_id, ts)")
        self.last_weather = {}
        self.last_power = {}  # device id -> (watts, time) last stored
        self.last_prune = 0

    # ---- recording -------------------------------------------------------

    def close(self):
        """Closed under its lock: never in the middle of another thread's query."""
        with self.lock:
            self.db.close()

    def _last_value(self, device_id, field, before=None):
        query = "SELECT value FROM state_events WHERE device_id = ? AND field = ?"
        params = [device_id, field]
        if before is not None:
            query += " AND ts < ?"
            params.append(before)
        row = self.db.execute(query + " ORDER BY ts DESC LIMIT 1", params).fetchone()
        return None if row is None else row[0]

    def record(self, device_id, field, value, ts=None):
        """Stores a state value if it differs from the last stored one."""
        if value is None:
            return
        value = float(value)
        with self.lock, self.db:
            if self._last_value(device_id, field) != value:
                self.db.execute("INSERT INTO state_events VALUES (?, ?, ?, ?)",
                                (ts or time.time(), device_id, field, value))

    def record_weather(self, device_id, readings):
        ts = readings["measured_at"]
        if ts - self.last_weather.get(device_id, 0) < WEATHER_SAMPLE_SECONDS:
            return
        self.last_weather[device_id] = ts
        with self.lock, self.db:
            self.db.execute("INSERT INTO weather_samples VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                ts, device_id, readings["temperature_c"], readings["humidity_percent"], readings["pressure_hpa"],
                readings["wind_speed_kmh"], readings["wind_direction_degrees"], readings["rainfall_mm_per_hour"]))

    def record_report(self, device_id, ts, items, replace=False):
        """One report of a device: [[channel, type, instance, value]] (what it told then, e.g. smoke and tamper).
        replace: it is the device's own word on that report (the maker's cloud log): a line kept for it before (within
        a second) gives way."""
        if not items:
            return
        with self.lock, self.db:
            if replace:
                self.db.execute("DELETE FROM reports WHERE device_id = ? AND ts BETWEEN ? AND ?",
                                (device_id, float(ts) - 1, float(ts) + 1))
            # The same report again (read after a restart, or again through the cloud) is kept once.
            self.db.execute("""INSERT INTO reports SELECT ?, ?, ? WHERE NOT EXISTS (
                SELECT 1 FROM reports WHERE device_id = ? AND ts = ?)""",
                            (float(ts), device_id, json.dumps(items), device_id, float(ts)))

    def prune(self, now=None):
        """Drops data older than the retention period, at most once an hour."""
        now = now or time.time()
        if now - self.last_prune < 3600:
            return
        self.last_prune = now
        cutoff = now - RETENTION_SECONDS
        with self.lock, self.db:
            self.db.execute("DELETE FROM state_events WHERE ts < ?", (cutoff,))
            self.db.execute("DELETE FROM weather_samples WHERE ts < ?", (cutoff,))
            self.db.execute("DELETE FROM reports WHERE ts < ?", (cutoff,))

    # ---- devices -----------------------------------------------------------

    def track(self, device_id, kind):
        """A device this controller manages: its history can be asked for."""
        self.kinds[device_id] = kind

    def record_power(self, device_id, watts, ts=None):
        """A measured power value (W); stored only when it changed enough, or at least every few minutes."""
        if watts is None:
            return
        ts = ts or time.time()
        last = self.last_power.get(device_id)
        if last is not None:
            change = abs(watts - last[0])
            big = change >= POWER_STEP_W and change >= POWER_STEP_SHARE * max(last[0], watts)
            if not big and not (change > 0 and ts - last[1] >= POWER_REFRESH_SECONDS):
                return
        self.last_power[device_id] = (watts, ts)
        with self.lock, self.db:
            self.db.execute("INSERT INTO state_events VALUES (?, ?, 'power', ?)", (ts, device_id, float(watts)))

    def tracks(self, device_id):
        return device_id in self.kinds

    def events(self, device_id, since=None, limit=1000):
        """A device's recorded changes after `since` (oldest first), to move with it to another controller."""
        with self.lock:
            return [list(row) for row in self.db.execute(
                "SELECT ts, field, value FROM state_events WHERE device_id = ? AND ts > ? ORDER BY ts LIMIT ?",
                (device_id, -1.0 if since is None else since, limit))]

    def import_events(self, device_id, events):
        rows = []
        for item in events[:200000]:
            if isinstance(item, list) and len(item) == 3 and type(item[0]) in (int, float) and item[1] in ("on", "online", "brightness", "power") \
                    and type(item[2]) in (int, float) and math.isfinite(item[0]) and math.isfinite(item[2]):
                rows.append((float(item[0]), device_id, item[1], float(item[2])))
        with self.lock, self.db:
            # Merged with what was recorded here since the move.
            self.db.executemany("""INSERT INTO state_events SELECT ?, ?, ?, ? WHERE NOT EXISTS (
                SELECT 1 FROM state_events WHERE ts = ? AND device_id = ? AND field = ?)""",
                                [row + (row[0], row[1], row[2]) for row in rows])
        return len(rows)

    def forget(self, device_id):
        self.kinds.pop(device_id, None)
        with self.lock, self.db:
            self.db.execute("DELETE FROM state_events WHERE device_id = ?", (device_id,))
            self.db.execute("DELETE FROM reports WHERE device_id = ?", (device_id,))

    # ---- queries ---------------------------------------------------------

    def _timeline(self, device_id, fields, start, end, defaults):
        """Piecewise-constant values of several fields between start and end: [(t0, t1, values)]."""
        values = {field: self._last_value(device_id, field, before=start) for field in fields}
        values = {field: defaults[field] if value is None else value for field, value in values.items()}
        changes = self.db.execute(
            "SELECT ts, field, value FROM state_events WHERE device_id = ? AND ts >= ? AND ts < ? AND field IN (%s) ORDER BY ts"
            % ",".join("?" * len(fields)), [device_id, start, end, *fields]).fetchall()
        segments, cursor = [], start
        for ts, field, value in changes:
            if ts > cursor:
                segments.append((cursor, ts, dict(values)))
                cursor = ts
            values[field] = value
        if end > cursor:
            segments.append((cursor, end, dict(values)))
        return segments, changes

    def query(self, device_id, range_key, now=None):
        if range_key not in RANGES:
            raise ValueError("Unknown range")
        kind = self.kinds.get(device_id)
        if kind is None:
            raise KeyError(device_id)
        now = now or time.time()
        starts = bucket_starts(range_key, now)
        size = RANGES[range_key][1]
        with self.lock:
            if kind == "weather_station":
                series, stats = self._weather(device_id, starts, size, now)
            else:
                series, stats = self._power(device_id, kind, starts, size, now)
            log = [{"ts": ts, "items": json.loads(items)} for ts, items in self.db.execute(
                "SELECT ts, items FROM reports WHERE device_id = ? AND ts >= ? ORDER BY ts DESC LIMIT ?",
                (device_id, starts[0], LOG_LIMIT))]
        return {
            "device_id": device_id, "kind": kind, "range": range_key, "bucket_seconds": size,
            "buckets": starts, "series": series, "stats": stats, "generated_at": now, "log": log,
        }

    def _power(self, device_id, kind, starts, size, now):
        start, end = starts[0], min(starts[-1] + size, now)
        # A plug that measures its power: the energy is the measured power over time, not an estimate.
        metered = kind == "switch" and self.db.execute(
            "SELECT 1 FROM state_events WHERE device_id = ? AND field = 'power' LIMIT 1", (device_id,)).fetchone() is not None
        fields = ["on", "online"] + (["brightness"] if kind == "lamp" else []) + (["power"] if metered else [])
        segments, changes = self._timeline(device_id, fields, start, end,
                                           {"on": 0, "online": 1, "brightness": 100, "power": 0})
        n = len(starts)
        on_seconds, online_seconds, elapsed = [0.0] * n, [0.0] * n, [0.0] * n
        brightness_weighted, energy_wh = [0.0] * n, [0.0] * n
        power_weighted, power_max = [0.0] * n, [None] * n
        for t0, t1, values in segments:
            index = max(0, int((t0 - start) // size))
            while t0 < t1 and index < n:
                piece_end = min(t1, starts[index] + size)
                seconds = piece_end - t0
                elapsed[index] += seconds
                if values["online"]:
                    online_seconds[index] += seconds
                    if metered:
                        power_weighted[index] += seconds * values["power"]
                        energy_wh[index] += seconds / 3600 * values["power"]
                        power_max[index] = max(power_max[index] or 0.0, values["power"])
                if values["on"]:
                    on_seconds[index] += seconds
                    if kind == "lamp":
                        brightness_weighted[index] += seconds * values["brightness"]
                t0, index = piece_end, index + 1
        availability = [round(100 * o / e, 1) if e else None for o, e in zip(online_seconds, elapsed)]
        series = {
            "on_seconds": [round(s) if e else None for s, e in zip(on_seconds, elapsed)],
            "availability_pct": availability,
        }
        switch_ons = sum(1 for _, field, value in changes if field == "on" and value == 1)
        total_elapsed = sum(elapsed)
        stats = {
            "on_seconds_total": round(sum(on_seconds)),
            "switch_ons": switch_ons,
            "availability_pct": round(100 * sum(online_seconds) / total_elapsed, 1) if total_elapsed else None,
            "outages": sum(1 for _, field, value in changes if field == "online" and value == 0),
        }
        if metered:
            series["energy_wh"] = [round(w, 1) if e else None for w, e in zip(energy_wh, elapsed)]
            series["power_avg_w"] = [round(p / o, 1) if o else None for p, o in zip(power_weighted, online_seconds)]
            stats["energy_wh_total"] = round(sum(energy_wh), 1)
            peaks = [value for value in power_max if value is not None]
            stats["power_max_w"] = round(max(peaks), 1) if peaks else None
        if kind == "lamp":
            series["brightness_avg"] = [round(b / s) if s else None for b, s in zip(brightness_weighted, on_seconds)]
            stats["brightness_avg"] = round(sum(brightness_weighted) / sum(on_seconds)) if sum(on_seconds) else None
        return series, stats

    def _weather(self, device_id, starts, size, now):
        start, n = starts[0], len(starts)
        rows = self.db.execute("""
            SELECT CAST((ts - ?) / ? AS INTEGER) AS bucket, AVG(temperature), MIN(temperature), MAX(temperature),
                   AVG(humidity), AVG(pressure), AVG(wind), MAX(wind), AVG(rain), MIN(ts), MAX(ts)
            FROM weather_samples WHERE device_id = ? AND ts >= ? AND ts < ? GROUP BY bucket""",
                               (start, size, device_id, start, starts[-1] + size)).fetchall()
        keys = ["temperature_avg", "temperature_min", "temperature_max", "humidity_avg", "pressure_avg",
                "wind_avg", "wind_max", "rain_mm"]
        series = {key: [None] * n for key in keys}
        for bucket, t_avg, t_min, t_max, h_avg, p_avg, w_avg, w_max, rain, _first, _last in rows:
            if not 0 <= bucket < n:
                continue
            covered_hours = (min(starts[bucket] + size, now) - starts[bucket]) / 3600
            for key, value, digits in (("temperature_avg", t_avg, 1), ("temperature_min", t_min, 1),
                                       ("temperature_max", t_max, 1), ("humidity_avg", h_avg, 0),
                                       ("pressure_avg", p_avg, 1), ("wind_avg", w_avg, 1), ("wind_max", w_max, 1),
                                       ("rain_mm", rain * covered_hours, 1)):
                series[key][bucket] = round(value, digits)

        def present(key):
            return [value for value in series[key] if value is not None]
        stats = {
            "temperature_min": min(present("temperature_min"), default=None),
            "temperature_max": max(present("temperature_max"), default=None),
            "temperature_avg": round(sum(present("temperature_avg")) / len(present("temperature_avg")), 1)
            if present("temperature_avg") else None,
            "humidity_avg": round(sum(present("humidity_avg")) / len(present("humidity_avg")))
            if present("humidity_avg") else None,
            "wind_max": max(present("wind_max"), default=None),
            "rain_total_mm": round(sum(present("rain_mm")), 1),
        }
        return series, stats
