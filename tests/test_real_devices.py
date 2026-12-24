"""Real devices on a controller and handing them over through the central, with a fake Tuya plug
(no network, no real device is ever touched)."""
import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import real_devices  # noqa: E402
from controller.analytics import AnalyticsStore  # noqa: E402
from drivers import tuya  # noqa: E402
from server.automations import Automations  # noqa: E402
from server.device_directory import DeviceDirectory  # noqa: E402

ADDRESS = "bf0000000000000000test"
KEY = "0123456789abcdef"
PLUGS = {}  # address -> {"key", "on", "reachable"}: the fake network


class FakePlug:
    def __init__(self, address, ip, key, version):
        self.address, self.ip, self.key, self.version = address, ip, key, version

    def _plug(self):
        plug = PLUGS.get(self.address)
        if plug is None or not plug["reachable"]:
            raise tuya.TuyaError("unreachable")
        if plug["key"] != self.key:
            raise tuya.TuyaError("bad_key")
        return plug

    def status(self):
        plug = self._plug()
        return {"on": plug["on"], "power_w": 12.5 if plug["on"] else 0.0, "voltage_v": 230.1, "current_ma": 54.0}

    def set_on(self, on):
        self._plug()["on"] = on

    def dps(self, wanted=None):  # how the Tuya driver reads (the DPs of a metered plug, or a robot vacuum's own)
        if "vacuum" in self._plug():
            return self._plug()["vacuum"].respond(("status",))["dps"]
        status = self.status()
        return {"1": status["on"], "18": status["current_ma"], "19": round(status["power_w"] * 10), "20": round(status["voltage_v"] * 10)}

    def set_dp(self, dp, value):  # how the Tuya driver switches (DP 1 of a smart plug)
        if "vacuum" in self._plug():
            return self._plug()["vacuum"].respond(("set", str(dp), value))
        if str(dp) == "1":
            self.set_on(value)


def controller(folder, name):
    analytics = AnalyticsStore(Path(folder) / ("%s-analytics.sqlite3" % name))
    devices = real_devices.RealDevices(Path(folder) / ("%s.sqlite3" % name), analytics, log=lambda text: None,
                                       discovery=False)
    devices._seen(ADDRESS, "192.168.0.50", "3.3", "product")
    return devices


def ok(reply):
    assert reply["ok"], reply
    return reply["data"]


class RealDevicesTest(unittest.TestCase):
    def setUp(self):
        self.original = tuya.Plug
        tuya.Plug = FakePlug
        PLUGS.clear()
        PLUGS[ADDRESS] = {"key": KEY, "on": False, "reachable": True}
        self.folder = tempfile.TemporaryDirectory()
        self.devices = controller(self.folder.name, "a")

    def tearDown(self):
        tuya.Plug = self.original
        self.devices.close()
        self.folder.cleanup()

    def add(self, **fields):
        return self.devices.request({"op": "add", "address": ADDRESS, "name": "Christmas tree", **fields})

    def test_discovery_lists_what_was_heard_and_keys_from_the_file(self):
        found = ok(self.devices.request({"op": "discover"}))["devices"]
        self.assertEqual([(item["address"], item["visible"], item["key_known"]) for item in found], [(ADDRESS, True, False)])
        imported = ok(self.devices.request({"op": "import_keys", "entries": [
            {"id": ADDRESS, "key": KEY, "name": "Christmas tree", "category": "cz"},
            {"id": "bf1111111111111111sens", "key": KEY, "name": "Door", "category": "mcs"},
            {"id": "bf1111111111111111lock", "key": KEY, "name": "Lock", "category": "ms"},
            {"id": "x", "key": "short"}]}))
        self.assertEqual(imported, {"imported": 3, "skipped": 1, "adopted": 0})
        found = {item["address"]: item for item in ok(self.devices.request({"op": "discover"}))["devices"]}
        self.assertTrue(found[ADDRESS]["key_known"])
        self.assertEqual(found[ADDRESS]["name"], "Christmas tree")
        self.assertTrue(found["bf1111111111111111sens"]["supported"])  # a door sensor (TUYA-13)
        self.assertFalse(found["bf1111111111111111lock"]["supported"])  # a lock: not yet
        self.assertIsNone(found["bf1111111111111111sens"]["last_seen"])  # known key, never heard

    def test_a_devices_dp_map_comes_with_its_key_and_goes_with_it(self):
        """A1: the DP map the cloud (or the tinytuya wizard's "mapping") gives with a key is kept, checked, with the key:
        the device added gets it (its codes read right), the home's key store gets it; one that is not a map is not."""
        mapping = {"1": {"code": "switch_1", "type": "Boolean", "values": "{}"},
                   "9": {"code": "countdown_1", "type": "Integer", "values": {"unit": "s", "min": 0, "max": 86400, "scale": 0, "step": 1}},
                   "x": {"code": "bad", "type": "Boolean"}, "38": {"code": "relay status", "type": "Enum"}}
        ok(self.devices.request({"op": "import_keys", "entries": [
            {"id": ADDRESS, "key": KEY, "name": "Christmas tree", "category": "cz", "mapping": mapping},
            {"id": "bf1111111111111111sens", "key": KEY, "category": "mcs", "mapping": "not a map"}]}))
        exported = {entry["id"]: entry for entry in ok(self.devices.request({"op": "export_keys"}))["entries"]}
        self.assertEqual(exported[ADDRESS]["mapping"], {
            "1": {"code": "switch_1", "type": "bool"},
            "9": {"code": "countdown_1", "type": "integer", "min": 0, "max": 86400, "scale": 0, "step": 1, "unit": "s"}},
            "checked: a DP that is not a number and a code that is not one are left out")
        self.assertNotIn("mapping", exported["bf1111111111111111sens"])
        added = ok(self.add(key=KEY))
        self.assertEqual(added["record"]["extra"]["dp_spec"]["9"]["code"], "countdown_1")
        self.assertEqual(added["record"]["kind"], "switch")
        from controller.real_common import tuya_kind
        self.assertEqual((tuya_kind("kt"), tuya_kind("cz"), tuya_kind(None)), ("climate", "switch", "switch"))

    def test_a_fresh_listen_counts_only_what_was_heard_meanwhile(self):
        other = "bf3333333333333333late"
        threading.Timer(0.3, lambda: self.devices._seen(other, "192.168.0.60", "3.3", None)).start()
        found = {item["address"]: item["visible"] for item in ok(self.devices.request({"op": "discover", "listen": 1}))["devices"]}
        self.assertEqual(found, {ADDRESS: False, other: True})  # ADDRESS was heard before the listen only
        self.assertEqual(self.devices.request({"op": "discover", "listen": 60})["error"], "invalid_request")

    def test_repeated_refreshes_share_one_listen(self):
        answers = []
        threads = [threading.Thread(target=lambda: answers.append(self.devices.request({"op": "discover", "listen": 1})))
                   for _ in range(5)]
        started = time.time()
        for thread in threads:
            thread.start()
            time.sleep(0.05)
        for thread in threads:
            thread.join()
        self.assertLess(time.time() - started, 1.6)  # five clicks, one listen of 1 s (not five in a row)
        self.assertTrue(all(answer["ok"] for answer in answers))

    def test_keys_from_the_tuya_cloud_without_storing_the_secret(self):
        secret = "S" * 32
        calls = []

        def fake_cloud(access_id, access_secret, region):
            calls.append((access_id, region))
            if access_secret != secret:
                raise tuya.TuyaError("cloud_auth")
            return [{"id": ADDRESS, "key": KEY, "name": "Christmas tree", "category": "cz", "product_name": "Smart Plug +",
                     "mac": "1c:90:ff:00:00:00", "icon": "https://example.com/x.png"}]

        original = tuya.cloud_keys
        tuya.cloud_keys = fake_cloud
        try:
            fields = {"op": "cloud_keys", "access_id": "abcdefghij1234567890", "region": "eu"}
            self.assertEqual(self.devices.request({**fields, "access_secret": "W" * 32})["error"], "cloud_auth")
            fetched = ok(self.devices.request({**fields, "access_secret": secret}))
            self.assertEqual((fetched["imported"], fetched["skipped"]), (1, 0))
            self.assertEqual([entry["id"] for entry in fetched["entries"]], [ADDRESS], "the keys go to the central's store too")
            self.assertEqual(self.devices.request({**fields, "access_secret": "short"})["error"], "invalid_credentials")
            self.assertEqual(self.devices.request({**fields, "access_secret": secret, "region": "mars"})["error"],
                             "invalid_credentials")
            tuya.cloud_keys = lambda *args: []
            self.assertEqual(self.devices.request({**fields, "access_secret": secret})["error"], "cloud_no_devices")
        finally:
            tuya.cloud_keys = original
        found = {item["address"]: item for item in ok(self.devices.request({"op": "discover"}))["devices"]}
        self.assertTrue(found[ADDRESS]["key_known"])
        self.assertEqual(found[ADDRESS]["name"], "Christmas tree")
        self.devices.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        stored = b"".join(path.read_bytes() for path in Path(self.folder.name).glob("a.sqlite3*"))
        self.assertNotIn(secret.encode(), stored)

    def test_cloud_errors_are_told_apart(self):
        self.assertEqual(tuya._cloud_error({"Error": "Error from Tuya Cloud: Code 28841002: 'No permissions. Your subscription "
                                                     "to cloud development plan has expired.'"}), "cloud_expired")
        self.assertEqual(tuya._cloud_error({"Error": "Cloud _gettoken() failed: 'clientId is invalid'"}), "cloud_auth")
        self.assertEqual(tuya._cloud_error({"Error": "Network Error: connection refused"}), "cloud_unreachable")

    def test_adding_needs_a_key_that_fits(self):
        self.assertEqual(self.add()["error"], "key_required")
        self.assertEqual(self.add(key="fedcba9876543210")["error"], "wrong_key")
        self.assertEqual(self.add(key="short")["error"], "invalid_key")
        added = ok(self.add(key=KEY))
        self.assertNotIn("key", added["device"])  # the key is never shown, only the central gets the record
        self.assertEqual(added["record"]["key"], KEY)
        again = ok(self.add(key=KEY))  # asked again: the same device, its record for the central
        self.assertEqual((again["device"]["id"], again["record"]["key"]), (added["device"]["id"], KEY))
        # The typed key is remembered, the device reports its live state.
        self.devices.poll(added["device"]["id"])
        device = self.devices.snapshot()[0]
        self.assertTrue(device["online"] and device["real"])
        self.assertEqual(device["meter"]["voltage_v"], 230.1)

    def test_a_real_tuya_robot_vacuum_is_found_added_and_controlled(self):
        from drivers.tuya.mock import MockTuyaDevice
        address = "bf5555555555555555vacu"
        vacuum = MockTuyaDevice.for_record({"product": "v0pgfrtfjohuyd4a", "address": address})
        PLUGS[address] = {"key": KEY, "on": False, "reachable": True, "vacuum": vacuum}
        self.devices._seen(address, "192.168.0.88", "3.3", "v0pgfrtfjohuyd4a")
        found = next(item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item["address"] == address)
        self.assertEqual((found["product"], found["kind"], found["supported"]), ("AENO RC2S robot vacuum", "vacuum", True))
        self.assertIn("Close the AENO app", found["setup"], "what to do when adding it (English), from its model line")
        self.assertEqual(found["model"], "AENO RC2S robot vacuum", "its Hungarian comes from strings.hu.json by this")
        # Its key from the Tuya cloud comes with its category ("sd": a robot vacuum): still supported, by its model.
        ok(self.devices.request({"op": "import_keys", "entries": [{"id": address, "key": KEY, "name": "Vacuum",
                                                                   "category": "sd", "product_name": "ABS-L200"}]}))
        found = next(item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item["address"] == address)
        self.assertEqual((found["supported"], found["key_known"], found["kind"]), (True, True, "vacuum"))
        added = ok(self.devices.request({"op": "add", "address": address, "name": "Vacuum"}))
        device_id = added["device"]["id"]
        self.assertEqual(added["record"]["product"], "v0pgfrtfjohuyd4a", "its product key: its data points come from it")
        self.assertIn(device_id, self.devices.tuya_models)
        self.devices._refresh_model(device_id)
        vacuum_state = lambda: next(item["capabilities"][0]["state"] for item in self.devices.state[device_id]["channels"])
        self.assertEqual(vacuum_state()["activity"], "docked")
        self.devices.execute({"id": "c1", "device_id": device_id, "expires_at": time.time() + 10, "action": "capability",
                              "params": {"channel": 1, "capability": "vacuum", "action": "start", "args": {}}})
        # The state and the command's result come a moment apart: both are waited for (generous for a loaded machine).
        deadline, results = time.time() + 15, []
        while time.time() < deadline and (vacuum_state()["activity"] != "cleaning" or not results):
            results += self.devices.take_results()
            time.sleep(0.05)
        self.assertEqual(vacuum_state()["activity"], "cleaning", results)
        self.assertTrue(results and results[0]["ok"], results)

    def test_an_older_read_finishing_late_does_not_overwrite_a_newer_one(self):
        """A slow read begun before a command must not put back the state from before it (seen under load)."""
        from drivers.tuya.mock import MockTuyaDevice
        address = "bf6666666666666666vacu"
        vacuum = MockTuyaDevice.for_record({"product": "v0pgfrtfjohuyd4a", "address": address})
        PLUGS[address] = {"key": KEY, "on": False, "reachable": True, "vacuum": vacuum}
        self.devices._seen(address, "192.168.0.89", "3.3", "v0pgfrtfjohuyd4a")
        device_id = ok(self.devices.request({"op": "add", "address": address, "name": "Vacuum", "key": KEY}))["device"]["id"]
        driver = self.devices.host.driver("tuya")
        real_read, old_model = driver.read_state, None
        self.devices._refresh_model(device_id)
        activity = lambda: next(item["capabilities"][0]["state"] for item in self.devices.state[device_id]["channels"])["activity"]
        self.assertEqual(activity(), "docked")
        started, release = threading.Event(), threading.Event()

        def slow_read(record):
            nonlocal old_model
            old_model = real_read(record)  # read before the command...
            started.set()
            release.wait(5)  # ...and kept back until a newer read is in
            return old_model

        driver.read_state = slow_read
        older = threading.Thread(target=self.devices._refresh_model, args=(device_id,))
        older.start()
        self.assertTrue(started.wait(5))
        driver.read_state = real_read
        # The command (its own read after it is the newer one); the older read is still held back meanwhile.
        self.devices._capability_command({"id": "c1", "device_id": device_id, "action": "capability",
                                          "params": {"channel": 1, "capability": "vacuum", "action": "start", "args": {}}})
        self.assertEqual(self.devices.take_results(), [{"id": "c1", "ok": True}])
        self.assertEqual(activity(), "cleaning")
        release.set()
        older.join(5)
        self.assertEqual(activity(), "cleaning", "the older read came last, but it is stale")

    def test_a_drivers_own_settings_are_kept_for_it(self):
        """A command's answer {"remember": {...}} (e.g. a Deye battery's nominal voltage, which the inverter does not
        know): kept in the device's record, given to the driver with every record after, never over the record's own
        fields; a wrong name, a too long text and more than REMEMBER_KEYS are not kept."""
        from drivers.tuya.mock import MockTuyaDevice
        address = "bf7777777777777777vacu"
        PLUGS[address] = {"key": KEY, "on": False, "reachable": True,
                          "vacuum": MockTuyaDevice.for_record({"product": "v0pgfrtfjohuyd4a", "address": address})}
        self.devices._seen(address, "192.168.0.90", "3.3", "v0pgfrtfjohuyd4a")
        device_id = ok(self.devices.request({"op": "add", "address": address, "name": "Vacuum", "key": KEY}))["device"]["id"]
        driver = self.devices.host.driver("tuya")
        answers, records = [], []
        real_execute = driver.execute
        driver.execute = lambda record, address, command: answers.pop(0) if answers else real_execute(record, address, command)
        real_read = driver.read_state
        driver.read_state = lambda record: records.append(dict(record)) or real_read(record)
        self.addCleanup(lambda: (setattr(driver, "execute", real_execute), setattr(driver, "read_state", real_read)))

        def command(answer):
            answers.append(answer)
            self.devices._capability_command({"id": "c", "device_id": device_id, "action": "capability",
                                              "params": {"channel": 1, "capability": "vacuum", "action": "start", "args": {}}})
            return self.devices.take_results()

        self.assertEqual(command({"ok": True, "remember": {"battery_nominal_voltage": 51.2, "name": "x", "Bad-Name": 1,
                                                            "long": "x" * 201, "listed": [1]}}), [{"id": "c", "ok": True}])
        # The record the driver got after the command (a background read may still bring one built before it).
        after = [record for record in records if "battery_nominal_voltage" in record]
        self.assertTrue(after, "the remembered value reaches the driver")
        self.assertEqual(after[-1]["battery_nominal_voltage"], 51.2)
        self.assertEqual(after[-1]["name"], "Vacuum", "never over the record's own fields")
        for name in ("Bad-Name", "long", "listed"):
            self.assertNotIn(name, after[-1])
        restarted = controller(self.folder.name, "a")
        self.addCleanup(restarted.close)
        row = dict(restarted.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone())
        self.assertEqual(restarted._driver_record(row)["battery_nominal_voltage"], 51.2, "kept over a restart")
        command({"ok": True, "remember": {"battery_nominal_voltage": 48}})
        self.assertTrue(any(record.get("battery_nominal_voltage") == 48 for record in records))
        records.clear()
        command({"ok": True, "remember": {"key%d" % n: n for n in range(real_devices.RealDevices.REMEMBER_KEYS)}})
        self.assertTrue(records)
        self.assertFalse([record for record in records if "key0" in record], "more than REMEMBER_KEYS: not kept")
        self.assertEqual(records[-1]["battery_nominal_voltage"], 48)

    def test_the_tuya_cloud_account_kept_reads_a_sleeping_sensor_and_runs_the_apps_scenes(self):
        """TUYA-15 / TUYA-16: kept when the keys are fetched (ticked), a door sensor not heard here is added and read
        through the cloud; the app's scenes are a device with a button each; forgotten, it is gone."""
        door = "bf2222222222222222door"
        cloud = {"dps": {door: {"1": False, "2": 90}}, "set": [], "ran": []}

        class FakeCloud:
            def __init__(self, account):
                cloud["account"] = account

            def dps(self, device_id):
                if device_id not in cloud["dps"]:
                    raise tuya.TuyaError("unreachable")
                return dict(cloud["dps"][device_id])

            def set_dp(self, device_id, dp, value):
                cloud["set"].append((device_id, dp, value))

            def scenes(self, device_ids):
                return [{"id": "s1", "name": "Film night", "home": "h1"}] if door in device_ids else []

            def run_scene(self, home, scene_id):
                cloud["ran"].append((home, scene_id))

        fetched = [{"id": door, "key": KEY, "name": "Door", "category": "mcs", "product_name": "Door sensor"}]
        originals = (tuya.CloudLink, tuya.cloud_keys)
        tuya.CloudLink, tuya.cloud_keys = FakeCloud, lambda access_id, secret, region: fetched
        try:
            credentials = {"access_id": "abcdefghij12", "access_secret": "0123456789abcdef0123", "region": "eu"}
            first = ok(self.devices.request({"op": "cloud_keys", **credentials}))
            self.assertNotIn("kept", first, "not kept unless ticked: the secret is used once")
            self.assertNotIn("cloud_kept", ok(self.devices.request({"op": "discover"})))
            self.assertEqual(self.devices.request({"op": "add", "address": door, "name": "Door"})["error"], "not_visible")
            kept = ok(self.devices.request({"op": "cloud_keys", **credentials, "keep": True}))
            self.assertTrue(kept["kept"])
            self.assertEqual(cloud["account"]["secret"], credentials["access_secret"])
            listed = ok(self.devices.request({"op": "discover"}))
            self.assertEqual(listed["cloud_kept"], {"access_id": "abcd…", "region": "eu", "simulated": False})
            self.assertNotIn(credentials["access_secret"], json.dumps(listed), "the secret never goes back")
            found = {item["address"]: item for item in listed["devices"]}
            self.assertTrue(found[door]["cloud"] and found[door]["supported"])
            self.assertTrue(found[real_devices.SCENES_ADDRESS]["scenes"])
            added = ok(self.devices.request({"op": "add", "address": door, "name": "Door"}))
            device_id = added["device"]["id"]
            self.devices._refresh_model(device_id)
            state = self.devices.state[device_id]
            contact = next(item for channel in state["channels"] for item in channel["capabilities"] if item["type"] == "sensor:contact")
            self.assertEqual((state["online"], contact["state"]["value"]), (True, False))
            cloud["dps"][door]["1"] = True  # opened: it told the cloud
            self.devices._refresh_model(device_id)
            contact = next(item for channel in self.devices.state[device_id]["channels"] for item in channel["capabilities"]
                           if item["type"] == "sensor:contact")
            self.assertIs(contact["state"]["value"], True)
            scenes = ok(self.devices.request({"op": "add", "address": real_devices.SCENES_ADDRESS, "name": "Jelenetek"}))
            scenes_id = scenes["device"]["id"]
            self.devices._refresh_model(scenes_id)
            button = self.devices.state[scenes_id]["channels"][0]["capabilities"][0]
            self.assertEqual((button["type"], button["options"]["label"]), ("button", "Film night"))
            self.devices.execute({"id": "c1", "device_id": scenes_id, "expires_at": time.time() + 10, "action": "capability",
                                  "params": {"channel": 1, "capability": "button", "instance": button["instance"],
                                             "action": "press", "args": {}}})
            self.wait(lambda: cloud["ran"] == [("h1", "s1")])
            ok(self.devices.request({"op": "cloud_forget"}))
            self.assertNotIn("cloud_kept", ok(self.devices.request({"op": "discover"})))
            self.devices._refresh_model(device_id)
            # No address here and no cloud: a sleeping sensor shows what it told last (TUYA-17), it is not asked.
            self.assertIs(self.devices.state[device_id]["online"], True)
            self.assertFalse(self.devices.host.driver(tuya.DRIVER)._links[device_id].through_cloud)
        finally:
            tuya.CloudLink, tuya.cloud_keys = originals

    def test_a_device_not_heard_on_the_network_cannot_be_added(self):
        reply = self.devices.request({"op": "add", "address": "bf2222222222222222none", "name": "x", "key": KEY})
        self.assertEqual(reply["error"], "not_visible")

    def test_a_waiting_device_is_connected_when_it_announces_itself(self):
        later = "bf4444444444444444wait"
        PLUGS[later] = {"key": KEY, "on": True, "reachable": True}
        added = ok(self.devices.request({"op": "add", "address": later, "name": "Telek", "key": KEY, "waiting": True}))
        device_id = added["device"]["id"]
        self.assertTrue(added["device"]["waiting"])
        self.devices.poll(device_id)  # nothing to ask yet: no address
        self.assertFalse(self.devices.snapshot()[0]["online"])
        self.devices._seen(later, "192.168.0.70", "3.3", None)
        self.wait(lambda: self.devices.snapshot()[0]["online"])
        device = self.devices.snapshot()[0]
        self.assertFalse(device["waiting"])
        self.assertTrue(device["on"])
        # It stays connected after a restart of the controller.
        again = real_devices.RealDevices(Path(self.folder.name) / "a.sqlite3", None, log=lambda text: None, discovery=False)
        self.assertFalse(again.snapshot()[0]["waiting"])
        again.close()

    def test_a_device_paired_again_takes_its_new_key_from_the_imported_keys(self):
        device_id = ok(self.add(key=KEY))["device"]["id"]
        new = "0011223344556677"
        PLUGS[ADDRESS]["key"] = new  # paired again from the maker's app: a new key
        self.devices.state[device_id]["problem"] = "wrong_key"
        imported = ok(self.devices.request({"op": "import_keys", "entries": [{"id": ADDRESS, "key": new, "name": "Fa"}]}))
        self.assertEqual(imported["adopted"], 1)
        self.assertEqual(self.devices.db.execute("SELECT key FROM devices WHERE id = ?", (device_id,)).fetchone()["key"], new)
        self.assertIsNone(self.devices.snapshot()[0]["problem"])
        self.assertEqual(ok(self.devices.request({"op": "import_keys", "entries": [{"id": ADDRESS, "key": new}]}))["adopted"], 0)
        record = ok(self.devices.request({"op": "export_record", "device_id": device_id}))["record"]
        self.assertEqual(record["key"], new, "the record the central keeps gets the new key")

    def test_a_read_begun_on_the_old_key_does_not_bring_back_wrong_key(self):
        device_id = ok(self.add(key=KEY))["device"]["id"]
        new = "0011223344556677"
        PLUGS[ADDRESS]["key"] = new  # paired again: a read on the old key now fails with a wrong key...
        driver = self.devices.host.driver(tuya.DRIVER)
        real_read, started, release, newer = driver.read_state, threading.Event(), threading.Event(), threading.Event()

        def slow_read(record):
            if started.is_set():
                newer.wait(5)  # the read on the new key: still under way while the old one answers
                return real_read(record)
            model = real_read(record)
            started.set()
            release.wait(5)  # ...and it answers only after the new key was taken
            return model

        driver.read_state = slow_read
        older = threading.Thread(target=self.devices._refresh_model, args=(device_id,))
        older.start()
        self.assertTrue(started.wait(5))
        ok(self.devices.request({"op": "import_keys", "entries": [{"id": ADDRESS, "key": new, "name": "Fa"}]}))
        release.set()
        older.join(5)
        try:
            self.assertIsNone(self.devices.snapshot()[0]["problem"], "the old key's answer came last, but it is stale")
        finally:
            newer.set()
            driver.read_state = real_read

    def test_a_waiting_device_with_a_wrong_key_says_so(self):
        later = "bf5555555555555555wait"
        PLUGS[later] = {"key": "fedcba9876543210", "on": False, "reachable": True}
        ok(self.devices.request({"op": "add", "address": later, "name": "Telek", "key": KEY, "waiting": True}))
        self.devices._seen(later, "192.168.0.71", "3.3", None)
        self.wait(lambda: self.devices.snapshot()[0]["problem"] == "wrong_key")
        self.assertTrue(self.devices.snapshot()[0]["waiting"])

    def wait(self, condition):
        deadline = time.time() + 15  # returns at once when met; generous for a loaded machine
        while time.time() < deadline:
            if condition():
                return
            time.sleep(0.02)
        self.fail("timed out")

    def test_switching_and_protection(self):
        device_id = ok(self.add(key=KEY))["device"]["id"]
        self.devices.poll(device_id)
        self.devices.execute({"id": "c1", "device_id": device_id, "on": True, "expires_at": time.time() + 10})
        result = self.wait_result()
        self.assertEqual(result, {"id": "c1", "ok": True})
        self.assertTrue(PLUGS[ADDRESS]["on"])
        ok(self.devices.request({"op": "protect", "device_id": device_id, "protected": True}))
        self.devices.execute({"id": "c2", "device_id": device_id, "on": False, "expires_at": time.time() + 10})
        self.assertEqual(self.wait_result(), {"id": "c2", "ok": False, "error": "protected"})
        self.assertTrue(PLUGS[ADDRESS]["on"])  # untouched
        self.assertTrue(self.devices.snapshot()[0]["protected"])
        # Protection is kept across a restart of the controller.
        again = real_devices.RealDevices(Path(self.folder.name) / "a.sqlite3", None, log=lambda text: None, discovery=False)
        self.assertTrue(again.snapshot()[0]["protected"])
        again.close()

    def test_an_unreachable_device_goes_offline_after_missed_polls(self):
        # Only the polls below count: not the background loop's, and the one after adding has to be over.
        self.devices.close()
        with mock.patch.object(real_devices.RealDevices, "_poll_loop"):
            self.devices = controller(self.folder.name, "quiet")
        before = set(threading.enumerate())
        device_id = ok(self.add(key=KEY))["device"]["id"]
        for thread in set(threading.enumerate()) - before:
            thread.join(10)
        self.devices.poll(device_id)
        PLUGS[ADDRESS]["reachable"] = False
        self.devices.poll(device_id)
        self.assertTrue(self.devices.snapshot()[0]["online"])  # one missed answer is not an outage
        self.assertIn(device_id, self.devices.tuya_models, "read by its channel model: the patience is there too")
        self.devices.poll(device_id)
        self.assertFalse(self.devices.snapshot()[0]["online"])

    def test_an_older_poll_answering_late_does_not_reset_the_missed_answers(self):
        """The background poll's answer from before the device went away, coming after a newer miss, is stale (a
        plug's own poll: on a controller whose Tuya driver cannot follow it by its channel model)."""
        device_id = ok(self.add(key=KEY))["device"]["id"]
        self.devices.tuya_models.discard(device_id)
        self.devices.poll(device_id)
        real_status, started, release = self.devices._plug_status, threading.Event(), threading.Event()

        def slow_status(device):
            answer = real_status(device)  # still reachable here...
            started.set()
            release.wait(5)  # ...but answering only after the newer polls
            return answer

        self.devices._plug_status = slow_status
        older = threading.Thread(target=self.devices.poll, args=(device_id,))
        older.start()
        self.assertTrue(started.wait(5))
        self.devices._plug_status = real_status
        PLUGS[ADDRESS]["reachable"] = False
        self.devices.poll(device_id)  # one miss
        release.set()
        older.join(5)
        self.devices.poll(device_id)  # the second miss: offline, the stale answer between did not count
        self.assertFalse(self.devices.snapshot()[0]["online"])

    def test_a_new_address_from_the_router_is_followed(self):
        device_id = ok(self.add(key=KEY))["device"]["id"]
        self.devices._seen(ADDRESS, "192.168.0.77", "3.3", None)
        self.assertEqual(self.devices.plugs[device_id].ip, "192.168.0.77")
        self.assertEqual(ok(self.devices.request({"op": "describe", "device_id": device_id}))["device"]["ip"], "192.168.0.77")

    def test_an_announcement_wakes_and_sets_the_protocol_version(self):
        """TUYA-17: a Tuya device announcing itself is told to its driver (a sleeping sensor is read then), and its
        announced protocol version is taken (one added through the cloud was stored as 3.3)."""
        device_id = ok(self.add(key=KEY))["device"]["id"]
        driver = self.devices.host.driver(tuya.DRIVER)
        woken = []
        driver.woke = woken.append
        self.devices._seen(ADDRESS, "192.168.0.50", "3.4", None)
        self.assertEqual(woken, [device_id])
        self.assertEqual(self.devices.plugs[device_id].version, "3.4")
        row = self.devices.db.execute("SELECT version FROM devices WHERE id = ?", (device_id,)).fetchone()
        self.assertEqual(row["version"], "3.4")

    def test_settings_page_shape_and_protect_action(self):
        device_id = ok(self.add(key=KEY))["device"]["id"]
        data = ok(self.devices.settings({"op": "get", "device_id": device_id}))
        self.assertEqual(data["connection"]["protocol"], "tuya_local")
        self.assertEqual(data["actions"], [{"id": "protect"}])
        data = ok(self.devices.settings({"op": "action", "action": "protect", "device_id": device_id}))
        self.assertEqual(data["actions"], [{"id": "unprotect"}])
        self.assertEqual(self.devices.settings({"op": "save", "device_id": device_id, "values": {}})["error"], "invalid_request")

    def test_devices_get_the_extra_and_simulated_columns(self):
        columns = {row[1] for row in self.devices.db.execute("PRAGMA table_info(devices)")}
        self.assertTrue({"extra", "simulated"} <= columns)
        device_id = ok(self.add(key=KEY))["device"]["id"]
        state = next(item for item in self.devices.snapshot() if item["id"] == device_id)
        self.assertIs(state["simulated"], False)

    def test_diagnostics_report_without_the_key(self):
        device_id = ok(self.add(key=KEY))["device"]["id"]
        report = ok(self.devices.request({"op": "diagnostics", "device_id": device_id}))
        self.assertEqual((report["driver"], report["kind"]), ("tuya", "switch"))
        self.assertIn("driver_report", report)
        self.assertIs(report["driver_report"]["key_known"], True, "its key is known, though never shown")
        self.assertIn("state", report)
        self.assertNotIn(KEY, json.dumps(report))
        self.assertEqual(self.devices.request({"op": "diagnostics", "device_id": "d-missing"})["error"], "unknown_device")

    def test_history_moves_in_pages(self):
        device_id = ok(self.add(key=KEY))["device"]["id"]
        for index in range(5):
            self.devices.analytics.record(device_id, "on", index % 2, ts=1000 + index)
        first = ok(self.devices.request({"op": "export_history", "device_id": device_id, "limit": 3}))
        self.assertEqual((len(first["events"]), first["more"]), (3, True))
        # Page on until nothing is left (the first read after adding records events too, whenever it runs).
        pages, page = [first], first
        while page["more"]:
            page = ok(self.devices.request({"op": "export_history", "device_id": device_id,
                                            "since": page["events"][-1][0], "limit": 3}))
            pages.append(page)
            self.assertLessEqual(len(page["events"]), 3)
        self.assertGreater(len(pages), 1)
        # The controller's own reads keep recording meanwhile: compare with what was there up to the last page.
        last = pages[-1]["events"][-1][0] if pages[-1]["events"] else pages[-2]["events"][-1][0]
        self.assertEqual(sum(len(item["events"]) for item in pages),
                         len([event for event in self.devices.analytics.events(device_id) if event[0] <= last]))

    def wait_result(self):
        deadline = time.time() + 15  # returns at once when met; generous for a loaded machine
        while time.time() < deadline:
            results = self.devices.take_results()
            if results:
                return results[0]
            time.sleep(0.02)
        self.fail("no result")


class PowerHistoryTest(unittest.TestCase):
    """The measured power of a real plug: stored sparingly, its energy computed from it."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.store = AnalyticsStore(Path(self.folder.name) / "analytics.sqlite3")
        self.store.track("plug", "switch")

    def tearDown(self):
        self.store.close()
        self.folder.cleanup()

    def power_rows(self):
        return [row[2] for row in self.store.events("plug") if row[1] == "power"]

    def test_power_is_stored_only_when_it_changes_enough(self):
        now = time.time() - 3600
        for step, watts in enumerate((100.0, 100.3, 101.0, 140.0, 140.2, 140.2)):
            self.store.record_power("plug", watts, now + step * 5)
        self.assertEqual(self.power_rows(), [100.0, 140.0], "small changes are not stored")
        self.store.record_power("plug", 140.3, now + 400)
        self.assertEqual(self.power_rows()[-1], 140.3, "a changed value is refreshed after a few minutes")

    def test_energy_from_the_measured_power(self):
        now = time.time()
        start = now - 3 * 3600
        self.store.record("plug", "online", 1, ts=start)
        self.store.record("plug", "on", 1, ts=start)
        self.store.record_power("plug", 100.0, ts=start)
        self.store.record_power("plug", 0.0, ts=start + 2 * 3600)
        data = self.store.query("plug", "24h", now=now)
        self.assertAlmostEqual(data["stats"]["energy_wh_total"], 200.0, delta=1)
        self.assertEqual(data["stats"]["power_max_w"], 100.0)
        self.assertIn("energy_wh", data["series"])

    def test_a_plug_without_measurements_has_no_energy(self):
        self.store.track("switch", "switch")
        self.store.record("switch", "online", 1)
        data = self.store.query("switch", "24h")
        self.assertNotIn("energy_wh_total", data["stats"])
        self.assertNotIn("energy_wh", data["series"])


class HandoverTest(unittest.TestCase):
    """Two controllers (a, b) and the central's directory; a device goes from a to b."""

    def setUp(self):
        self.original = tuya.Plug
        tuya.Plug = FakePlug
        PLUGS.clear()
        PLUGS[ADDRESS] = {"key": KEY, "on": False, "reachable": True}
        self.folder = tempfile.TemporaryDirectory()
        self.controllers = {"a": controller(self.folder.name, "a"), "b": controller(self.folder.name, "b")}
        self.online = {"a": True, "b": True}
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.db.executescript("""
            CREATE TABLE edges (id TEXT PRIMARY KEY, seen REAL, devices TEXT NOT NULL);
            CREATE TABLE device_settings (target TEXT, device_id TEXT, name TEXT, room_id TEXT, PRIMARY KEY (target, device_id));
            CREATE TABLE widget_layout (target TEXT, device_id TEXT, size TEXT, PRIMARY KEY (target, device_id));
            CREATE TABLE user_widget_layout (user_id TEXT, target TEXT, device_id TEXT, size TEXT, PRIMARY KEY (user_id, target, device_id));
            CREATE TABLE camera_layout (target TEXT, device_id TEXT, layout TEXT, PRIMARY KEY (target, device_id));
            CREATE TABLE user_camera_layout (user_id TEXT, target TEXT, device_id TEXT, layout TEXT, PRIMARY KEY (user_id, target, device_id));
            CREATE TABLE grants (user_id TEXT, target TEXT, device_id TEXT DEFAULT '', level TEXT, granted_by TEXT, granted_at REAL,
                PRIMARY KEY (user_id, target, device_id));
            CREATE TABLE access_requests (id TEXT, user_id TEXT, target TEXT, device_id TEXT, status TEXT);
            CREATE TABLE commands (id TEXT, edge_id TEXT, device_id TEXT, status TEXT);
            CREATE TABLE scenes (id TEXT, name TEXT, actions TEXT);
            CREATE TABLE automations (id TEXT, name TEXT, trigger TEXT, actions TEXT);
            INSERT INTO edges VALUES ('a', 0, '[]'), ('b', 0, '[]');
        """)
        automations = Automations.__new__(Automations)
        automations.db, automations.lock = self.db, self.lock
        users = type("Users", (), {"users": staticmethod(lambda: [{"id": "u1", "name": "Anna"}, {"id": "u2", "name": "Bela"}])})
        key = Fernet(Fernet.generate_key())
        self.directory = DeviceDirectory(self.db, self.lock, self.ask, automations, users, lambda: None, lambda: key,
                                         lambda: {name: {"name": name.upper(), "online": up} for name, up in self.online.items()},
                                         log=lambda text: None)
        self.directory.initialize()

    def tearDown(self):
        tuya.Plug = self.original
        for devices in self.controllers.values():
            devices.close()
        self.db.close()
        self.folder.cleanup()

    def ask(self, target, message, timeout=6):
        if not self.online[target]:
            return None, (503, {"error": "offline", "code": "controller_offline"})
        return self.controllers[target].request(message), None

    def add_on_a(self):
        added = self.directory.add("a", {"address": ADDRESS, "name": "Christmas tree", "key": KEY})
        device_id = added["device"]["id"]
        with self.db:
            self.db.execute("INSERT INTO device_settings VALUES ('a', ?, 'Fa', NULL)", (device_id,))
            self.db.execute("INSERT INTO user_widget_layout VALUES ('u1', 'a', ?, 'medium')", (device_id,))
            self.db.execute("INSERT INTO camera_layout VALUES ('a', ?, '{}')", (device_id,))
            self.db.execute("INSERT INTO user_camera_layout VALUES ('u1', 'a', ?, '{}')", (device_id,))
            self.db.execute("INSERT INTO grants VALUES ('u1', 'a', ?, 'control', 'admin', 0)", (device_id,))
            self.db.execute("INSERT INTO grants VALUES ('u2', 'a', '', 'view', 'admin', 0)")
            self.db.execute("INSERT INTO scenes VALUES ('s1', 'Este', ?)",
                            ('[{"type": "device", "target": "a", "device_id": "%s", "state": {"on": true}}]' % device_id,))
            self.db.execute("INSERT INTO automations VALUES ('r1', 'Fa este', ?, '[]')",
                            ('{"type": "device", "target": "a", "device_id": "%s", "property": "on"}' % device_id,))
            self.db.execute("INSERT INTO automations VALUES ('r2', 'A offline', '{\"type\": \"controller\", \"target\": \"a\"}', '[]')")
            self.db.execute("INSERT INTO commands VALUES ('c1', 'a', ?, 'queued')", (device_id,))
            self.db.execute("UPDATE edges SET devices = ? WHERE id = 'a'", ('[{"id": "%s", "real": true}]' % device_id,))
        self.controllers["a"].analytics.record(device_id, "on", 1, ts=time.time() - 3600)
        return device_id

    def references(self, device_id):
        rows = {}
        for table in ("device_settings", "user_widget_layout", "camera_layout", "user_camera_layout", "grants"):
            rows[table] = sorted(row[0] for row in self.db.execute("SELECT target FROM %s WHERE device_id = ?" % table, (device_id,)))
        rows["commands"] = [row[0] for row in self.db.execute("SELECT edge_id FROM commands WHERE device_id = ?", (device_id,))]
        rows["scenes"] = '"target": "b"' in self.db.execute("SELECT actions FROM scenes").fetchone()[0]
        rows["automations"] = '"target": "b"' in self.db.execute("SELECT trigger FROM automations WHERE id = 'r1'").fetchone()[0]
        return rows

    def test_preview_tells_what_moves_and_whose_access_changes(self):
        device_id = self.add_on_a()
        preview = self.directory.preview("a", device_id)
        self.assertEqual([(item["target"], item["eligible"]) for item in preview["candidates"]], [("b", True)])
        self.assertEqual((preview["scenes"], preview["automations"], preview["controller_rules"]), (["Este"], ["Fa este"], ["A offline"]))
        self.assertEqual((preview["device_access"], preview["controller_access"]), (["Anna"], ["Bela"]))
        self.online["b"] = False
        self.assertEqual(self.directory.preview("a", device_id)["candidates"][0]["reason"], "offline")

    def test_hand_over_moves_every_reference_and_the_old_controller_lets_go(self):
        device_id = self.add_on_a()
        self.directory.hand_over("a", device_id, "b", keep_access=True)
        self.assertEqual(self.directory.owner(device_id), "b")
        self.assertTrue(self.controllers["b"].owns(device_id))
        self.assertEqual(self.references(device_id), {
            "device_settings": ["b"], "user_widget_layout": ["b"], "camera_layout": ["b"], "user_camera_layout": ["b"], "grants": ["b", "b"],  # Bela's kept as device access
            "commands": ["b"], "scenes": True, "automations": True})
        # The old controller still reports it until it is told: the central ignores it and finishes the move.
        kept = self.directory.reconcile("a", self.controllers["a"].snapshot())
        self.assertEqual(kept, [])
        self.wait(lambda: not self.controllers["a"].owns(device_id))
        self.assertEqual([event[1:] for event in self.controllers["b"].analytics.events(device_id)][:1], [["on", 1.0]])

    def test_without_keeping_access_only_device_grants_move(self):
        device_id = self.add_on_a()
        self.directory.hand_over("a", device_id, "b", keep_access=False)
        self.assertEqual(self.references(device_id)["grants"], ["b"])

    def test_hand_over_while_the_old_controller_is_offline(self):
        device_id = self.add_on_a()
        self.online["a"] = False
        self.directory.hand_over("a", device_id, "b")  # the central's encrypted copy has the key
        self.assertTrue(self.controllers["b"].owns(device_id))
        self.online["a"] = True  # back: its next report finishes the move, history included
        self.directory.reconcile("a", self.controllers["a"].snapshot())
        self.wait(lambda: not self.controllers["a"].owns(device_id))
        self.assertTrue(self.controllers["b"].analytics.events(device_id))

    def test_a_failed_take_changes_nothing(self):
        device_id = self.add_on_a()
        PLUGS[ADDRESS]["reachable"] = False
        with self.assertRaises(Exception) as caught:
            self.directory.hand_over("a", device_id, "b")
        self.assertEqual(caught.exception.code, "unreachable")
        self.assertEqual(self.directory.owner(device_id), "a")
        self.assertEqual(self.references(device_id)["commands"], ["a"])
        self.assertFalse(self.directory.holding)

    def test_the_central_asks_a_controller_to_listen_only_once_at_a_time(self):
        asked = []
        original = self.ask

        def counting(target, message, timeout=6):
            if message.get("listen"):
                asked.append(target)
            return original(target, message, timeout)

        self.directory.ask_edge = counting
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.directory.discover("a", listen=1))) for _ in range(4)]
        for thread in threads:
            thread.start()
            time.sleep(0.05)
        for thread in threads:
            thread.join()
        self.assertEqual(asked, ["a"])
        self.assertEqual(len(results), 4)

    def test_the_homes_key_store_lets_another_controller_connect_it(self):
        # Controller a got the key (e.g. from the cloud); b has never seen it.
        self.directory.import_keys("a", [{"id": ADDRESS, "key": KEY, "name": "Christmas tree", "category": "cz"}])
        seen_by_b = {item["address"]: item for item in self.directory.discover("b")["devices"]}[ADDRESS]
        self.assertTrue(seen_by_b["key_known"])
        self.assertEqual(seen_by_b["name"], "Christmas tree")
        self.assertNotIn("managed_by", seen_by_b)
        # a connects it: b now sees who manages it, to hand it over rather than connect it again.
        device_id = self.directory.add("a", {"address": ADDRESS, "name": "Christmas tree"})["device"]["id"]
        seen_by_b = {item["address"]: item for item in self.directory.discover("b")["devices"]}[ADDRESS]
        self.assertEqual(seen_by_b["managed_by"], {"target": "a", "name": "A", "device_id": device_id})
        # The browser never gets a key.
        self.assertNotIn(KEY, json.dumps(self.directory.discover("b")))

    def test_a_robot_vacuums_cloud_key_with_an_unknown_category_still_lets_it_be_added(self):
        from drivers.tuya.mock import MockTuyaDevice
        address = "bf6666666666666666vacu"
        PLUGS[address] = {"key": KEY, "on": False, "reachable": True,
                          "vacuum": MockTuyaDevice.for_record({"product": "v0pgfrtfjohuyd4a", "address": address})}
        self.controllers["b"]._seen(address, "192.168.0.88", "3.3", "v0pgfrtfjohuyd4a")
        self.directory.import_keys("a", [{"id": address, "key": KEY, "name": "Vacuum", "category": "sd"}])
        seen_by_b = {item["address"]: item for item in self.directory.discover("b")["devices"]}[address]
        self.assertEqual((seen_by_b["key_known"], seen_by_b["supported"], seen_by_b["kind"]), (True, True, "vacuum"))
        added = self.directory.add("b", {"address": address, "name": "Vacuum"})
        self.assertTrue(self.controllers["b"].owns(added["device"]["id"]))

    def test_keys_fetched_on_one_controller_reach_the_device_paired_again_on_another(self):
        device_id = self.directory.add("a", {"address": ADDRESS, "name": "Fa", "key": KEY})["device"]["id"]
        new = "0011223344556677"
        PLUGS[ADDRESS]["key"] = new
        result = self.directory.import_keys("b", [{"id": ADDRESS, "key": new, "name": "Fa"}])
        self.assertEqual(result["adopted"], 1, "controller a took the new key b got")
        record = self.controllers["a"].request({"op": "export_record", "device_id": device_id})["data"]["record"]
        self.assertEqual(record["key"], new)
        self.assertEqual(self.directory._record(device_id)["key"], new, "the central's copy too (for a handover)")

    def test_a_controllers_export_keeps_what_the_store_knew(self):
        self.directory.import_keys("a", [{"id": ADDRESS, "key": KEY, "name": "Fa", "category": "sd", "product_name": "ABS"}])
        self.directory.remember_keys([{"id": ADDRESS, "key": "fedcba9876543210", "name": "Fa"}])  # no category
        entry = self.directory.home_keys()[ADDRESS]
        self.assertEqual((entry["key"], entry["category"], entry["product_name"]), ("fedcba9876543210", "sd", "ABS"))

    def test_the_store_gathers_the_keys_the_controllers_had(self):
        self.controllers["a"].request({"op": "import_keys", "entries": [{"id": ADDRESS, "key": KEY, "name": "Fa"}]})
        self.directory.discover("b")
        self.assertIn(ADDRESS, self.directory.home_keys())
        added = self.directory.add("b", {"address": ADDRESS, "name": "Fa a b-n"})  # no key given: from the store
        self.assertTrue(self.controllers["b"].owns(added["device"]["id"]))

    def test_removing_drops_the_references(self):
        device_id = self.add_on_a()
        self.directory.remove("a", device_id)
        self.assertIsNone(self.directory.owner(device_id))
        self.assertFalse(self.controllers["a"].owns(device_id))
        self.assertEqual(self.references(device_id)["grants"], [])

    def wait(self, condition):
        deadline = time.time() + 15  # returns at once when met; generous for a loaded machine
        while time.time() < deadline:
            if condition():
                return
            time.sleep(0.02)
        self.fail("timed out")


class FoundContributedDeviceTest(unittest.TestCase):
    """A contributed driver's device the discovery found keeps the model its pairing names (an inverter's family is
    read from the inverter, not from its broadcast answer), and the discovery's product when the pairing names none
    of its models."""

    def add_found(self, named):
        from drivers._core.driver import PairStep
        from drivers._core.mock import MockConnection
        from drivers.deye.driver import DeyeDriver
        from drivers.deye.mock import STRING, MockDeye
        folder = tempfile.mkdtemp()
        devices = controller(folder, "found")
        driver = DeyeDriver(connection_factory=lambda address: MockConnection(MockDeye(STRING)))
        if named is not None:
            real_step = driver.pair_step
            driver.pair_step = lambda step, data: PairStep("done", data={**real_step(step, data).data, "model": named})
        devices.host.add(driver)
        devices._seen("192.0.2.50", "192.0.2.50", None, driver.manifest["name"], driver="deye")
        return devices.add({"address": "192.0.2.50", "name": "Inverter"})["record"]

    def test_the_paired_model_wins(self):
        record = self.add_found(None)
        self.assertEqual(record["product"], "Deye string inverter")
        self.assertEqual(record["key"], "")  # a mock link has no logger serial to keep

    def test_an_unknown_model_name_keeps_the_discoverys(self):
        self.assertEqual(self.add_found("Something else")["product"], "Deye inverter")


if __name__ == "__main__":
    unittest.main()
