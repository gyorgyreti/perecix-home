"""A home out of a Home Assistant's own backup (server/ha_import.py) and its devices onto a controller. With a real Home
Assistant making the backup: python -m tools.boot_env take."""

import gzip
import io
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from controller.real_common import DeviceError  # noqa: E402
from drivers.hue.mock import MockHueBridge  # noqa: E402
from drivers.shelly.mock import MockShelly  # noqa: E402
from server import ha_import  # noqa: E402
from tests.test_real_devices import controller  # noqa: E402

BRIDGE = "ecb5fafffe0a1b2c"


def entry(name, domain, data, **more):
    return {"entry_id": name, "domain": domain, "data": data, "title": name, "unique_id": None, "disabled_by": None, **more}


def device(name, entry_id, identifiers=(), area=None, **more):
    return {"name": name, "name_by_user": None, "primary_config_entry": entry_id, "config_entries": [entry_id], "area_id": area,
            "identifiers": [list(pair) for pair in identifiers], "via_device_id": None, "entry_type": None, "disabled_by": None, **more}


def registries():
    return {
        "core.config": {"location_name": "Sample\n home"},
        "core.area_registry": {"areas": [{"id": "kitchen", "name": "Kitchen"}, {"id": "living_room", "name": "Living room"}]},
        "core.config_entries": {"entries": [
            entry("s", "shelly", {"host": "192.0.2.10", "username": "admin", "password": "secret"}),
            entry("h", "hue", {"host": "192.0.2.11", "api_key": "hue-key"}, unique_id=BRIDGE),
            entry("c", "cast", {"known_hosts": ["192.0.2.12"]}),
            entry("z", "zha", {}), entry("t", "tuya", {}), entry("sun", "sun", {}), entry("x", "something_new", {}),
            entry("bad", "shelly", {"host": "http://bad address/"}), entry("off", "shelly", {"host": "192.0.2.13"}, disabled_by="user")]},
        "core.device_registry": {"devices": [
            device("shellyplus", "s", [("shelly", "A8032AB1C2F5")], "kitchen", name_by_user="Kitchen switch"),
            device("Hue Bridge", "h", [("hue", BRIDGE)]),
            device("Lamp", "h", [("hue", "3f1c")], "living_room", via_device_id="bridge"),
            device("Speaker", "c", [("cast", "aaaaaaaa-0000-4000-8000-000000000001")], "living_room", model="Google Nest Mini"),
            device("Sensor", "z", via_device_id="stick"), device("Plug", "t"), device("Sun", "sun", entry_type="service"),
            device("New thing", "x"), device("Bad", "bad"), device("Disabled", "off"), device("Orphan", "missing")]},
    }


def tar(files, mode="w"):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode=mode) as archive:
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


def backup(found=None, about=None, inner=None, rules=None):
    if inner is None:
        inner = tar([("data/home-assistant_v2.db", b"x" * 200_000)] + [
            ("data/.storage/" + name, json.dumps({"version": 1, "data": data}).encode()) for name, data in (found or registries()).items()] + [
            ("data/" + name, text.encode()) for name, text in (rules or {}).items()],
            "w:gz")
    return tar([("./backup.json", json.dumps(about or {"protected": False, "compressed": True}).encode()), ("homeassistant.tar.gz", inner)])


class ReadBackupTest(unittest.TestCase):
    def setUp(self):
        self.home = ha_import.home_of(ha_import.read_registries(io.BytesIO(backup())))
        self.devices = {item["name"]: item for item in self.home["devices"]}

    def test_rooms_and_devices_with_what_is_needed_to_add_them(self):
        self.assertEqual((self.home["name"], self.home["rooms"]), ("Sample home", ["Kitchen", "Living room"]))
        self.assertEqual({name: item["way"] for name, item in self.devices.items() if "way" in item}, {
            "Kitchen switch": {"driver": "shelly", "host": "192.0.2.10", "key": "secret"},
            "Hue Bridge": {"driver": "hue", "host": "192.0.2.11", "address": BRIDGE, "key": "hue-key"},
            "Speaker": {"driver": "cast", "address": "aaaaaaaa000040008000000000000001", "host": "192.0.2.12",
                          "model": "Google Nest Mini"}})
        self.assertEqual(self.devices["Kitchen switch"]["room"], "Kitchen")

    def test_the_others_say_why_and_what_is_no_device_is_left_out(self):
        self.assertEqual({name: item["reason"] for name, item in self.devices.items() if "reason" in item}, {
            "Sensor": "radio", "Plug": "maker_account", "New thing": "not_in_ph", "Bad": "not_in_ph"})

    def test_the_browser_gets_no_key_and_nobody_else_gets_the_home(self):
        now = [0]
        imports = ha_import.Imports(now=lambda: now[0])
        told = imports.read("anna", io.BytesIO(backup()))
        self.assertNotIn("secret", json.dumps(told))
        self.assertNotIn("hue-key", json.dumps(told))
        index = [item["name"] for item in told["devices"]].index("Kitchen switch")
        needs_user = [item["name"] for item in told["devices"]].index("Plug")
        self.assertEqual(imports.device("anna", told["id"], index)["way"]["key"], "secret")
        for wrong in (("bela", told["id"], index), ("anna", "mas", index), ("anna", None, index), ("anna", told["id"], -1),
                      ("anna", told["id"], True), ("anna", told["id"], 99), ("anna", told["id"], needs_user)):
            self.assertIsNone(imports.device(*wrong), wrong)
        now[0] = ha_import.KEPT_SECONDS + 1
        self.assertIsNone(imports.device("anna", told["id"], index))

    def test_a_home_that_the_boot_drive_left_waits_until_it_is_taken_over(self):
        imports = ha_import.Imports()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ha_import.LEFT_BY_DRIVE
            self.assertIsNone(imports.waiting("anna", folder))
            path.write_text("[1]", "utf-8")
            self.assertIsNone(imports.waiting("anna", folder))
            path.write_text(json.dumps(registries()), "utf-8")
            told = imports.waiting("anna", folder)
            self.assertEqual(told["rooms"], ["Kitchen", "Living room"])
            self.assertNotIn("secret", json.dumps(told))
            imports.end("bela", told["id"])
            self.assertTrue(path.exists())
            imports.end("anna", told["id"])
            self.assertFalse(path.exists())

    def test_a_file_that_is_no_open_backup_says_what_is_wrong(self):
        good = backup()
        for code, raw in (("not_a_backup", b""), ("not_a_backup", b"something" * 1000), ("not_a_backup", tar([("a.txt", b"a")])),
                          ("not_a_backup", good[:2000]), ("encrypted_backup", backup(about={"protected": True})),
                          ("encrypted_backup", backup(inner=b"SecureTar" + bytes(range(256)) * 40)),
                          ("no_home_in_backup", tar([("backup.json", b"{}")])),
                          ("no_home_in_backup", backup(inner=gzip.compress(tar([("data/x", b"x")]))))):
            with self.subTest(code=code, size=len(raw)):
                with self.assertRaises(ha_import.BadBackup) as failure:
                    ha_import.home_of(ha_import.read_registries(io.BytesIO(raw)))
                self.assertEqual(str(failure.exception), code)

    def test_a_body_ends_where_the_request_does(self):
        body = ha_import.Body(io.BytesIO(b"abcdefNEXT"), 6)
        self.assertEqual(body.read(4) + body.read(100), b"abcdef")
        self.assertEqual(body.read(1), b"")
        self.assertTrue(body.finish())


class AdoptTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.devices = controller(folder.name, "a")
        self.addCleanup(self.devices.close)

    def adopt(self, **message):
        return self.devices.adopt({"op": "adopt", **message})

    def test_a_shelly_is_added_by_its_address_and_password(self):
        shelly = MockShelly(password=True)
        self.addCleanup(shelly.close)
        with self.assertRaises(DeviceError) as failure:
            self.adopt(driver="shelly", host=shelly.address, name="Kitchen", key="rossz")
        self.assertEqual(failure.exception.code, "auth_failed")
        record = self.adopt(driver="shelly", host=shelly.address, name="Kitchen", key="test-password")["record"]
        self.assertEqual((record["driver"], record["name"], record["key"]), ("shelly", "Kitchen", "test-password"))
        again = self.adopt(driver="shelly", host=shelly.address, name="Kitchen", key="test-password")["record"]
        self.assertEqual(again["id"], record["id"])

    def test_a_hue_bridge_is_added_with_the_key_it_knows(self):
        bridge = MockHueBridge()
        self.addCleanup(bridge.close)
        with self.assertRaises(DeviceError) as failure:
            self.adopt(driver="hue", host=bridge.address, address=BRIDGE, name="Hue", key="rossz")
        self.assertEqual(failure.exception.code, "auth_failed")
        record = self.adopt(driver="hue", host=bridge.address, address=BRIDGE, name="Hue", key=bridge.username)["record"]
        self.assertEqual((record["address"], record["key"]), (BRIDGE, bridge.username))
        self.assertEqual(self.adopt(driver="hue", host=bridge.address, address=BRIDGE, name="Hue", key=bridge.username)["record"]["id"], record["id"])

    def test_what_cannot_be_adopted_is_refused(self):
        for message, code in (({"driver": "tuya", "host": "192.0.2.1"}, "invalid_request"),
                              ({"driver": "shelly", "host": "a b"}, "invalid_request"),
                              ({"driver": "gree", "address": "aabbccddeeff"}, "not_visible")):
            with self.assertRaises(DeviceError) as failure:
                self.adopt(name="X", **message)
            self.assertEqual(failure.exception.code, code)


if __name__ == "__main__":
    unittest.main()
