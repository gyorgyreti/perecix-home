"""The controller's own run log: when it started and until when it was running, kept on the controller (like the
devices' history). A controller cannot always see itself stopping (power cut, the machine switched off), so every
run stores its last sign of life; that is the end of a run that did not stop cleanly.

    log = ControllerLog(path, booted_at)  # opens the run
    log.alive()                           # now and then (the edge calls it with the heartbeat; written every 30 s)
    log.stopped()                         # on a clean exit
    log.runs(days=30)                     # newest first: {"started_at", "ended_at" (None: running), "booted_at", "clean"}
"""


import threading
import time
from pathlib import Path

from controller.storage import open_db

KEEP_DAYS = 90
WRITE_EVERY = 30


def log_path(config_path, config, edge_id):
    import hashlib
    folder = Path(config_path).resolve().parent / config.get("mock_state_dir", "mock-state")
    folder.mkdir(parents=True, exist_ok=True)
    return folder / ("controller-%s.sqlite3" % hashlib.sha256(edge_id.encode("utf-8")).hexdigest()[:16])


class ControllerLog:
    def __init__(self, path, booted_at=None, now=None):
        now = time.time() if now is None else now
        self.lock = threading.Lock()
        self.db = open_db(path)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at REAL NOT NULL, alive_at REAL NOT NULL, booted_at REAL, clean INTEGER NOT NULL DEFAULT 0)""")
            self.db.execute("DELETE FROM runs WHERE alive_at < ?", (now - KEEP_DAYS * 86400,))
            self.run_id = self.db.execute("INSERT INTO runs (started_at, alive_at, booted_at) VALUES (?, ?, ?)",
                                          (now, now, booted_at)).lastrowid
        self.written_at = now

    def alive(self, now=None, force=False):
        now = time.time() if now is None else now
        with self.lock:
            if not force and now - self.written_at < WRITE_EVERY:
                return
            with self.db:
                self.db.execute("UPDATE runs SET alive_at = ? WHERE id = ?", (now, self.run_id))
            self.written_at = now

    def stopped(self, now=None):
        now = time.time() if now is None else now
        with self.lock, self.db:
            self.db.execute("UPDATE runs SET alive_at = ?, clean = 1 WHERE id = ?", (now, self.run_id))

    def runs(self, days=30, now=None):
        now = time.time() if now is None else now
        with self.lock:
            rows = self.db.execute("""SELECT id, started_at, alive_at, booted_at, clean FROM runs
                                      WHERE alive_at >= ? ORDER BY started_at DESC LIMIT 500""",
                                   (now - days * 86400,)).fetchall()
        return [{"started_at": round(started), "ended_at": None if run_id == self.run_id else round(alive),
                 "booted_at": None if booted is None else round(booted), "clean": bool(clean)}
                for run_id, started, alive, booted, clean in rows]
