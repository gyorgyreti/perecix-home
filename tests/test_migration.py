import hashlib
import json
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from test_integration import central_up, http, wait_for

from tools import migrate_controllers

ROOT = Path(__file__).resolve().parent.parent
OLD = ("edge-nappali", "edge-halo")
NEW = ("edge-otthon", "edge-nyaralo")


def unused_ports():
    sockets = [socket.socket() for _ in range(3)]
    try:
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in sockets]
    finally:
        for sock in sockets:
            sock.close()


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        central, cloud, websocket = unused_ports()
        self.base = "http://127.0.0.1:%s" % central
        self.config = {
            "central_port": central, "central_url": self.base, "cloud_port": cloud,
            "cloud_url": "http://127.0.0.1:%s" % cloud, "websocket_port": websocket,
            "edge_ids": list(OLD), "username": "dev", "secrets_file": "secrets.json",
            "database_file": "state.sqlite3", "mock_state_dir": "mock-state",
        }
        salt = b"0123456789abcdef"
        self.credentials = {
            "password_salt": salt.hex(),
            "password_hash": hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 600000).hex(),
            "edge_tokens": {OLD[0]: "secret-a", OLD[1]: "secret-b"},
        }
        self.config_path = self.path / "config.json"
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")
        (self.path / "secrets.json").write_text(json.dumps(self.credentials), encoding="utf-8")
        self.db_path = self.path / "state.sqlite3"
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("CREATE TABLE edges (id TEXT PRIMARY KEY, seen REAL NOT NULL, devices TEXT NOT NULL)")
            db.execute("CREATE TABLE controller_names (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
            db.execute("CREATE TABLE device_settings (target TEXT, device_id TEXT, name TEXT, room_id TEXT, PRIMARY KEY (target, device_id))")
            db.execute("CREATE TABLE commands (id TEXT PRIMARY KEY, edge_id TEXT, device_id TEXT, on_value INTEGER, status TEXT, expires_at REAL, created_at REAL)")
            db.execute("CREATE TABLE simulated_controllers (id TEXT PRIMARY KEY, token TEXT NOT NULL)")
            db.execute("INSERT INTO simulated_controllers VALUES ('sim-unrelated', 'other-token')")
            for old in OLD:
                db.execute("INSERT INTO edges VALUES (?, 0, ?)", (old, json.dumps([{"id":"lamp", "name":"Lámpa", "kind":"lamp", "on":True}])))
                db.execute("INSERT INTO controller_names VALUES (?, ?)", (old, "Régi név"))
                db.execute("INSERT INTO device_settings VALUES (?, 'lamp', 'Mentett lámpa', 'room')", (old,))
                db.execute("INSERT INTO commands VALUES (?, ?, 'lamp', 1, 'completed', 10, 1)", ("cmd-" + old, old))
        self.state_dir = self.path / "mock-state"
        self.state_dir.mkdir()
        for old in OLD:
            with closing(sqlite3.connect(migrate_controllers.state_path(self.state_dir, old))) as db, db:
                db.execute("CREATE TABLE devices (id TEXT PRIMARY KEY, on_value INTEGER NOT NULL)")
                db.execute("INSERT INTO devices VALUES ('lamp', 1)")
                db.execute("INSERT INTO devices VALUES ('switch', 0)")

    def run_migration(self):
        return subprocess.run([sys.executable, "-m", "tools.migrate_controllers", "--config", str(self.config_path)],
                              cwd=ROOT, capture_output=True, text=True, timeout=20)

    def test_migration_preserves_data_and_runtime(self):
        result = self.run_migration()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("secret-a", result.stdout + result.stderr)
        self.assertEqual(json.loads(self.config_path.read_text())["edge_ids"], list(NEW))
        credentials = json.loads((self.path / "secrets.json").read_text())
        self.assertEqual(credentials["edge_tokens"], {NEW[0]: "secret-a", NEW[1]: "secret-b"})
        with closing(sqlite3.connect(self.db_path)) as db:
            for table, column in [("edges", "id"), ("controller_names", "id"),
                                  ("device_settings", "target"), ("commands", "edge_id")]:
                self.assertEqual({row[0] for row in db.execute("SELECT %s FROM %s" % (column, table))}, set(NEW))
            self.assertEqual(db.execute("SELECT target, name, room_id FROM device_settings WHERE target = ?", (NEW[0],)).fetchone(),
                             (NEW[0], "Mentett lámpa", "room"))
            self.assertEqual(db.execute("SELECT id FROM simulated_controllers").fetchone()[0], "sim-unrelated")
        for old, new in zip(OLD, NEW):
            self.assertFalse(migrate_controllers.state_path(self.state_dir, old).exists())
            with closing(sqlite3.connect(migrate_controllers.state_path(self.state_dir, new))) as db:
                self.assertEqual(db.execute("SELECT on_value FROM devices WHERE id = 'lamp'").fetchone()[0], 1)
        backups = list(self.path.glob("migration-backup-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(json.loads((backups[0] / "config.json").read_text())["edge_ids"], list(OLD))
        self.assertEqual(self.run_migration().returncode, 0)
        processes = []
        try:
            for command in [("central.py",), ("edge.py", "--id", NEW[0])]:
                processes.append(subprocess.Popen([sys.executable, str(ROOT / command[0]), "--config", str(self.config_path),
                                                   *command[1:]], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            wait_for(lambda: central_up(self.base))
            http(self.base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
            def online():
                return next((e for e in http(self.base + "/api/state")["edges"] if e["id"] == NEW[0] and e["online"]
                             and any(d["name"] == "Lámpa" and "channels" in d for d in e["devices"])), None)
            edge = wait_for(online)
            self.assertEqual(edge["name"], "Otthon (mock)")
            lamp = next(d for d in edge["devices"] if d["name"] == "Lámpa")
            response = http(self.base + "/api/command", {"target": NEW[0], "device_id": lamp["id"], "on": True})
            wait_for(lambda: next((c for c in http(self.base + "/api/state")["commands"]
                                  if c["id"] == response["id"] and c["status"] == "completed"), None))
        finally:
            for process in processes:
                if process.poll() is None:
                    process.terminate()
            for process in processes:
                process.wait(timeout=5)

    def test_running_port_and_conflict_do_not_change_files(self):
        before = self.config_path.read_bytes()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", self.config["central_port"]))
            listener.listen()
            result = self.run_migration()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.config_path.read_bytes(), before)
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("INSERT INTO controller_names VALUES (?, ?)", (NEW[0], "Ütközés"))
        result = self.run_migration()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.config_path.read_bytes(), before)
        self.assertTrue(migrate_controllers.state_path(self.state_dir, OLD[0]).exists())
        self.assertFalse(migrate_controllers.state_path(self.state_dir, NEW[0]).exists())

    def test_error_rolls_back_changes(self):
        original = migrate_controllers.write_existing
        before_config = self.config_path.read_bytes()
        before_secrets = (self.path / "secrets.json").read_bytes()
        calls = 0
        def fail_once(path, content):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("test failure")
            return original(path, content)
        with patch.object(migrate_controllers, "write_existing", fail_once):
            with self.assertRaises(OSError):
                migrate_controllers.migrate(self.config_path)
        self.assertEqual(self.config_path.read_bytes(), before_config)
        self.assertEqual((self.path / "secrets.json").read_bytes(), before_secrets)
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual({row[0] for row in db.execute("SELECT id FROM edges")}, set(OLD))
        for old, new in zip(OLD, NEW):
            self.assertTrue(migrate_controllers.state_path(self.state_dir, old).exists())
            self.assertFalse(migrate_controllers.state_path(self.state_dir, new).exists())

    def test_interrupted_migration_is_not_reported_complete(self):
        script = (
            "import os, sys, pathlib; from tools import migrate_controllers as m; "
            "original = m.write_existing; "
            "defn = 'def stop_after_config(path, content):\\n original(path, content)\\n"
            " if path.name == \"config.json\": os._exit(73)'; "
            "exec(defn); m.write_existing = stop_after_config; m.migrate(pathlib.Path(sys.argv[1]))"
        )
        interrupted = subprocess.run([sys.executable, "-c", script, str(self.config_path)],
                                     cwd=ROOT, capture_output=True, timeout=20)
        self.assertEqual(interrupted.returncode, 73)
        repeated = self.run_migration()
        self.assertNotEqual(repeated.returncode, 0)
        self.assertTrue(list(self.path.glob("migration-backup-*")))


if __name__ == "__main__":
    unittest.main()
