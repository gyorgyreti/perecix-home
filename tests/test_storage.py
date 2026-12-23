"""The databases in WAL mode, and the central's copies of its database (made from a WAL database)."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import cluster  # noqa: E402
from controller.storage import drop_log_files, open_db, rollback_image  # noqa: E402


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "central.sqlite3"
        self.db = open_db(self.path)
        with self.db:
            self.db.execute("CREATE TABLE t (v)")
            self.db.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(300)])

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def test_opened_in_wal_mode_without_waiting_for_the_disk(self):
        self.assertEqual(self.db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(self.db.execute("PRAGMA synchronous").fetchone()[0], 1)  # NORMAL
        self.assertTrue(Path(str(self.path) + "-wal").exists())

    def test_the_copy_has_the_latest_changes_and_loads_anywhere(self):
        image = rollback_image(self.db)
        self.assertEqual(image[18:20], b"\x01\x01")
        memory = sqlite3.connect(":memory:")
        memory.deserialize(image)  # a WAL image would fail here
        self.assertEqual(memory.execute("SELECT COUNT(*) FROM t").fetchone()[0], 300)
        memory.close()

    def test_a_stored_copy_replaces_an_old_log_file(self):
        """A standby that was the central before may still have that run's log file: it must not be
        applied to the new copy."""
        paths = {"db": Path(self.folder.name) / "standby" / "george-home.sqlite3",
                 "mail_key": Path(self.folder.name) / "standby" / "mail.key",
                 "tokens": Path(self.folder.name) / "standby" / "tokens.json",
                 "state": Path(self.folder.name) / "standby" / "state.json"}
        paths["db"].parent.mkdir(parents=True)
        old = open_db(paths["db"])
        with old:
            old.execute("CREATE TABLE t (v)")
            old.execute("INSERT INTO t VALUES ('old')")
        # Left behind as after a crash: copy the log aside, close (which removes it), put it back.
        log = Path(str(paths["db"]) + "-wal").read_bytes()
        old.close()
        Path(str(paths["db"]) + "-wal").write_bytes(log)
        bundle = cluster.make_bundle(rollback_image(self.db), None, {"a": "token"}, 1, 1, "a", 0)
        cluster.store_bundle(paths, bundle)
        copy = open_db(paths["db"])
        self.assertEqual(copy.execute("SELECT COUNT(*) FROM t").fetchone()[0], 300)
        copy.close()

    def test_drop_log_files_without_any(self):
        drop_log_files(Path(self.folder.name) / "none.sqlite3")


if __name__ == "__main__":
    unittest.main()
