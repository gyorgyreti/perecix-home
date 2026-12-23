"""A Perecix Home as the plan of a move into a new Home Assistant (boot/migration/to_ha.py). The move itself, into a real
Home Assistant with simulated devices: python -m tools.boot_env move."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from boot.migration import to_ha  # noqa: E402
from boot.sample import home as sample  # noqa: E402
from tests.test_integration import port  # noqa: E402


class ToHomeAssistantTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.plan = to_ha.plan(to_ha.read_home(sample.make(Path(cls.temp.name) / "home", port())))

    def entry(self, name):
        return next(entry for entry in self.plan["entries"] if any(device["name"] == name for device in entry["devices"]))

    def test_the_home_and_every_device_is_in_the_plan_once(self):
        self.assertEqual([self.plan[key] for key in ("location_name", "time_zone", "language", "rooms")],
                         ["Minta otthon", "Europe/Budapest", "hu", ["Hálószoba", "Konyha", "Nappali"]])
        moved = [device["name"] for entry in self.plan["entries"] for device in entry["devices"]]
        self.assertEqual(sorted(moved + [device["name"] for device in self.plan["left_out"]]),
                         sorted(device[0] for device in sample.devices("", "", "")))

    def test_devices_go_with_their_room_and_key(self):
        hue = self.entry("Hue híd")
        self.assertEqual((hue["data"]["api_key"], hue["devices"][0]["room"]), ("minta-kulcs", "Nappali"))
        self.assertEqual(self.entry("Kikapcsolt relé")["answers"]["credentials"], {"username": "admin", "password": "titkos"})
        self.assertNotIn("credentials", self.entry("Konyhai kapcsoló")["answers"])

    def test_what_is_left_has_its_reason_and_no_account_is_in_the_plan(self):
        self.assertEqual({device["name"]: device["reason"] for device in self.plan["left_out"]},
                         {"Tévé": "pair_again", "Pihenőszék": "not_in_ha", "Kipróbált lámpa": "simulated"})
        self.assertNotIn(sample.ACCOUNT["email"], json.dumps(self.plan))

    def test_only_a_new_home_assistant_takes_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path = to_ha.write(self.plan, folder)
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)  # the devices' keys are in it
            to_ha.write(self.plan, folder)
            self.assertEqual((Path(folder) / "configuration.yaml").read_text(encoding="utf-8").count("perecix_import:"), 1)
            (Path(folder) / ".storage").mkdir()
            with self.assertRaises(ValueError):
                to_ha.write(self.plan, folder)


if __name__ == "__main__":
    unittest.main()
