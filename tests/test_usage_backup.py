import json
import tempfile
import unittest
from pathlib import Path

from server import usage_backup


class UsageBackupTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.relay = root / "relay-data" / "relay-a"
        self.relay.mkdir(parents=True)
        self.target = root / "copies"

    def tearDown(self):
        self.temp.cleanup()

    def write(self, value):
        (self.relay / "usage.json").write_text(json.dumps(value), encoding="utf-8")

    def test_lost_folder_costs_one_copy_at_most(self):
        self.write({"GH-1": {"2026-11-01T10": [1000, 100, 2]}})
        usage_backup.backup([self.relay / "usage.json"], self.target, now=1000)
        self.write({"GH-1": {"2026-11-01T10": [1500, 150, 3]}})
        usage_backup.backup([self.relay / "usage.json"], self.target, now=2000)
        # The relay's folder is gone (a reinstall, a wrong delete).
        for path in self.relay.iterdir():
            path.unlink()
        self.assertIsNotNone(usage_backup.restore(self.relay, self.target))
        restored = json.loads((self.relay / "usage.json").read_text(encoding="utf-8"))
        self.assertEqual(restored, {"GH-1": {"2026-11-01T10": [1500, 150, 3]}}, "the newest copy")

    def test_restore_never_lowers_a_count(self):
        self.write({"GH-1": {"2026-11-01T10": [500, 50, 1]}, "GH-2": {"2026-11-01T11": [7, 7, 1]}})
        usage_backup.backup([self.relay / "usage.json"], self.target, now=1000)
        # Counted on since the copy, then something went wrong with one device's numbers only.
        self.write({"GH-1": {"2026-11-01T10": [900, 90, 2], "2026-11-01T12": [5, 5, 1]}})
        usage_backup.restore(self.relay, self.target)
        restored = json.loads((self.relay / "usage.json").read_text(encoding="utf-8"))
        self.assertEqual(restored, {"GH-1": {"2026-11-01T10": [900, 90, 2], "2026-11-01T12": [5, 5, 1]},
                                    "GH-2": {"2026-11-01T11": [7, 7, 1]}})

    def test_damaged_file_is_not_copied_and_old_copies_go(self):
        self.write({"GH-1": {"2026-11-01T10": [1, 1, 1]}})
        for moment in range(5):
            usage_backup.backup([self.relay / "usage.json"], self.target, keep=3, now=1000 + moment)
        folder = self.target / "relay-a"
        self.assertEqual(len(list(folder.glob("usage-*.json"))), 3, "only the newest --keep copies stay")
        (self.relay / "usage.json").write_bytes(b"")  # a power cut
        self.assertEqual(usage_backup.backup([self.relay / "usage.json"], self.target, keep=3, now=2000), [])
        self.assertEqual(len(list(folder.glob("usage-*.json"))), 3, "the good copies are not pushed out")


if __name__ == "__main__":
    unittest.main()
