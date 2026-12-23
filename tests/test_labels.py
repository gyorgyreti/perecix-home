"""Tags and channel names on the devices' state."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.labels import apply_labels, clean_aliases, clean_tags  # noqa: E402


class LabelsTest(unittest.TestCase):
    def test_tags_are_free_words_once_whatever_their_case(self):
        self.assertEqual(clean_tags([" Nappali ", "nappali", "Karácsony", "Üres   ház"]), ["Nappali", "Karácsony", "Üres ház"])
        self.assertEqual(clean_tags([]), [])
        for bad in (["x" * 41], [""], ["  "], ["a\tb"], [1], "Nappali", ["t%d" % n for n in range(21)]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                clean_tags(bad)

    def test_channel_names_and_tags_go_onto_the_state(self):
        shelly = {"id": "d-1", "channels": [{"index": 1, "name": None, "capabilities": []},
                                            {"index": 2, "name": "relay", "capabilities": []}]}
        apply_labels(shelly, {1: ("Konyhai lámpa", ["Konyha", "Üres ház"]), 2: (None, ["konyha"])})
        self.assertEqual([(c["name"], c["tags"]) for c in shelly["channels"]],
                         [("Konyhai lámpa", ["Konyha", "Üres ház"]), ("relay", ["konyha"])])
        self.assertEqual(shelly["tags"], ["Konyha", "Üres ház"])
        plug = {"id": "d-2", "kind": "switch"}
        apply_labels(plug, {1: (None, ["Karácsony"])})
        self.assertEqual(plug["tags"], ["Karácsony"])
        bare = {"id": "d-3"}
        apply_labels(bare, {})
        self.assertEqual(bare["tags"], [])


    def test_aliases(self):
        """Nicknames the assistant knows a channel by: on the channel (a single-channel device without a channel
        model has them on the device); the same rules as tags, at most 10."""
        self.assertEqual(clean_aliases([" tévé ", "TV", "tévé"]), ["tévé", "TV"])
        for bad in ("tévé", [5], ["x" * 41], ["a"] * 11):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                clean_aliases(bad)
        plug = {"id": "d-1", "channels": [{"index": 1, "name": None, "capabilities": []}]}
        apply_labels(plug, {1: (None, [], ["dugó"])})
        self.assertEqual(plug["channels"][0]["aliases"], ["dugó"])
        legacy = {"id": "d-2", "kind": "lamp"}
        apply_labels(legacy, {1: (None, ["Nappali"], ["csillár"])})
        self.assertEqual((legacy["aliases"], legacy["tags"]), (["csillár"], ["Nappali"]))


class LabelsRouteTest(unittest.TestCase):
    """POST /api/devices/labels: the aliases are stored; a request without them leaves them as they were."""

    def setUp(self):
        import sqlite3
        import threading
        import types

        from server.device_directory import DeviceDirectory
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        lock = threading.RLock()
        # The table as an older central made it (no aliases column): the migration adds it.
        self.db.execute("""CREATE TABLE channel_settings (target TEXT NOT NULL, device_id TEXT NOT NULL,
            channel INTEGER NOT NULL, name TEXT, tags TEXT NOT NULL DEFAULT '[]', PRIMARY KEY (target, device_id, channel))""")
        DeviceDirectory(self.db, lock, None, None, None, None, None, None).initialize()
        device = {"id": "d-1", "name": "Aljzat", "channels": [{"index": 1, "capabilities": []}]}
        self.app = types.SimpleNamespace(
            db=self.db, lock=lock, changed=lambda: None, MAX_DEVICE_CHANNELS=512, valid_id=lambda value: isinstance(value, str),
            valid_name=lambda value: value, controllers_state=lambda: {"edges": [{"id": "e", "devices": [device]}]})

    def post(self, channels):
        from server.routes.devices import device_labels

        class Req:
            data = {"target": "e", "device_id": "d-1", "channels": channels}

            def send(self, status, body):
                return status, body
        return device_labels(Req(), self.app)

    def aliases(self):
        return json.loads(self.db.execute("SELECT aliases FROM channel_settings").fetchone()["aliases"])

    def test_aliases_are_kept_unless_given(self):
        self.assertEqual(self.post([{"channel": 1, "tags": ["Nappali"], "aliases": ["dugó", "konnektor"]}])[0], 200)
        self.assertEqual(self.aliases(), ["dugó", "konnektor"])
        self.post([{"channel": 1, "tags": ["Konyha"]}])  # an older client: tags only
        self.assertEqual(self.aliases(), ["dugó", "konnektor"])
        self.post([{"channel": 1, "tags": [], "aliases": []}])
        self.assertEqual(self.aliases(), [])
        with self.assertRaises(ValueError):
            self.post([{"channel": 1, "tags": [], "aliases": ["x" * 41]}])


if __name__ == "__main__":
    unittest.main()
