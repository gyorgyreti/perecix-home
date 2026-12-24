"""The Tuya driver on its mock: capabilities from models.json, DPs in and out, errors, discovery, pairing."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers import tuya  # noqa: E402
from drivers._core.address import Address  # noqa: E402
from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.tuya import diagnostics, protocol  # noqa: E402
from drivers.tuya.driver import TuyaDriver  # noqa: E402
from drivers.tuya.mock import PLAIN_PLUG, MockTuyaConnection, MockTuyaDevice  # noqa: E402

FOLDER = ROOT / "drivers" / "tuya"
DEVICE = {"id": "d-plug", "name": "Christmas tree", "address": "bf0123456789abcdefgh", "ip": "192.168.0.50",
          "key": "0123456789abcdef", "version": "3.3", "product": "keyjup78v54myhan"}
SWITCH = Address("d-plug", 1, "switch")


class TuyaDriverTest(unittest.TestCase):
    def setUp(self):
        self.devices = {}
        self.links = {}

        def factory(record):
            device = self.devices.setdefault(record["id"], MockTuyaDevice())
            self.links[record["id"]] = MockTuyaConnection(record, device)
            return self.links[record["id"]]

        self.driver = TuyaDriver(connection_factory=factory)

    def test_a_metered_plug_has_a_switch_and_a_meter(self):
        model = self.driver.read_state(DEVICE)
        self.assertEqual((model.model, model.online, model.problem), ("Tuya Wi-Fi smart plug (type A)", True, None))
        switch, meter = model.channels[0].capabilities[:2]
        self.assertEqual((switch.type, switch.device_class, switch.state), ("switch", "outlet", {"on": True}))
        self.assertEqual(meter.state, {"power": 12.3, "voltage": 231.0, "current": 0.054, "energy": 0.012})
        for item in model.channels[0].capabilities:
            default_catalog().check_instance(item)

    def test_a_plug_without_a_meter_leaves_the_meter_out(self):
        self.devices["d-plug"] = MockTuyaDevice(dps=PLAIN_PLUG)
        model = self.driver.read_state(dict(DEVICE, product="somethingnew0000"))
        self.assertEqual(model.model, "Tuya Wi-Fi smart plug (generic)")
        # It sends its switch and countdown only: no meter, no power-on state, LED or child lock.
        self.assertEqual([(item.type, item.options.get("label")) for item in model.channels[0].capabilities],
                         [("switch", None), ("number", "Countdown")])

    def test_switching_writes_the_dp_from_the_model_table(self):
        self.driver.read_state(DEVICE)
        self.assertEqual(self.driver.execute(DEVICE, SWITCH, {"set": {"on": False}}), {"on": False})
        self.assertIs(self.devices["d-plug"].dps["1"], False)
        self.assertEqual(self.links["d-plug"].requests[-1], ("set", "1", False))

    def test_wrong_commands_are_refused(self):
        for address, command in ((SWITCH, {"set": {"on": "yes"}}), (Address("d-plug", 1, "power_meter"),
                                                                     {"set": {"power": 5}}),
                                 (Address("d-plug", 2, "switch"), {"set": {"on": True}}),
                                 (Address("d-plug", 1, "light"), {"set": {"on": True}}),
                                 (SWITCH, {"action": "press", "args": {}})):
            with self.assertRaises(DriverError, msg=str(address)):
                self.driver.execute(DEVICE, address, command)
        self.assertIs(self.devices.get("d-plug", MockTuyaDevice()).dps["1"], True)  # nothing was switched

    def test_a_wrong_key_and_an_offline_plug_are_told_apart(self):
        self.devices["d-plug"] = MockTuyaDevice(wrong_key=True)
        model = self.driver.read_state(DEVICE)
        self.assertEqual((model.online, model.problem), (False, "wrong_key"))  # fixed by fetching the keys again
        self.assertEqual(model.channels[0].capabilities[0].state, {"on": None})
        driver = TuyaDriver(connection_factory=lambda record: MockTuyaConnection(record, offline=True))
        model = driver.read_state(DEVICE)
        self.assertEqual((model.online, model.problem), (False, "unreachable"))

    def test_discovery_reads_the_real_broadcast_format(self):
        plug = MockTuyaDevice(product="keyjup78v54myhan")
        heard = protocol.decode_broadcast(plug.announcement())
        found = self.driver.discover({"udp": heard})
        self.assertEqual((found["address"], found["version"], found["model"]),
                         (plug.device_id, "3.3", "Tuya Wi-Fi smart plug (type A)"))
        self.assertIsNone(self.driver.discover({"udp": {"gwId": "../x", "ip": "1.2.3.4"}}))
        self.assertIsNone(self.driver.discover({"ble": {}}))

    def test_pairing_asks_for_the_key_and_keeps_it_on_the_controller(self):
        first = self.driver.pair_step("confirm_device", {"address": DEVICE["address"]})
        self.assertEqual((first.kind, first.step), ("next", "credentials"))
        self.assertEqual(self.driver.pair_step("credentials", {"address": DEVICE["address"], "key": "short"}).code,
                         "invalid_value")
        done = self.driver.pair_step("credentials", {"address": DEVICE["address"], "key": DEVICE["key"]})
        self.assertEqual((done.kind, done.data["key"]), ("done", DEVICE["key"]))
        self.assertEqual(self.driver.pair_step("press_button", {"address": DEVICE["address"]}).code, "unsupported")

    def test_diagnostics_never_show_the_key(self):
        self.driver.read_state(DEVICE)
        report = self.driver.diagnostics(DEVICE)
        self.assertNotIn(DEVICE["key"], json.dumps(report))
        self.assertEqual((report["key_known"], report["dps"]["19"]), (True, 123))
        self.assertEqual(diagnostics.redact({"a": [{"key": DEVICE["key"]}]}), {"a": [{"key": "***"}]})

    def test_fixtures_turn_into_capability_state(self):
        fixtures = json.loads((FOLDER / "fixtures" / "status.json").read_text(encoding="utf-8"))
        models = json.loads((FOLDER / "models.json").read_text(encoding="utf-8"))
        raw = models["templates"]["smart_plug"][0]["capabilities"][1]["driver"]["dp"]
        # As a plug without the cloud's DP map has it: a rule naming only codes (its produced energy) is left out.
        meter = {name: rule for name, rule in ((name, protocol.resolve_rule(rule, None)) for name, rule in raw.items()) if rule}
        self.assertEqual(protocol.state_from_dps(fixtures["metered_off_idle"], meter),
                         {"power": 0.0, "voltage": 229.8, "current": 0.0, "energy": None})
        self.assertIsNone(protocol.state_from_dps(fixtures["plain_off"], meter))

    def test_a_plugs_settings_countdown_power_on_state_light_and_lock(self):
        """TUYA-06..10: energy, child lock, the state after an outage, the indicator light, the countdown."""
        model = self.driver.read_state(DEVICE)
        found = {(item.type, item.instance): item for item in model.channels[0].capabilities}
        self.assertEqual(found[("number", 1)].state, {"value": 0})
        self.assertEqual(found[("enum", 1)].state, {"value": "last"})  # the device says "memory" (the older words)
        self.assertEqual(found[("enum", 2)].state, {"value": "relay"})
        self.assertEqual(found[("binary", 1)].state, {"value": False})
        self.assertEqual(found[("enum", 1)].options["titles"]["last"], "As before the outage")
        device = self.devices["d-plug"]
        self.driver.execute(DEVICE, Address("d-plug", 1, "enum", 1), {"set": {"value": "power_off"}})
        self.assertEqual(device.dps["38"], "off", "written in the device's own words")
        device.dps["38"] = "2"
        self.driver.read_state(DEVICE)
        self.driver.execute(DEVICE, Address("d-plug", 1, "enum", 1), {"set": {"value": "power_on"}})
        self.assertEqual(device.dps["38"], "1")
        self.driver.execute(DEVICE, Address("d-plug", 1, "enum", 2), {"set": {"value": "none"}})
        self.driver.execute(DEVICE, Address("d-plug", 1, "binary", 1), {"set": {"value": True}})
        self.assertEqual((device.dps["40"], device.dps["41"]), ("none", True))
        with self.assertRaises(DriverError):
            self.driver.execute(DEVICE, Address("d-plug", 1, "number", 1), {"set": {"value": 90000}})
        # The countdown (in minutes; the device counts seconds) switches it over when it ends.
        self.driver.execute(DEVICE, Address("d-plug", 1, "number", 1), {"set": {"value": 1}})
        self.assertEqual((device.dps["9"], device.dps["1"]), (60, True))
        device._ends["9"] -= 30
        state = {(item.type, item.instance): item.state for item in self.driver.read_state(DEVICE).channels[0].capabilities}
        self.assertEqual(state[("number", 1)]["value"], 1, "a started minute counts")
        device._ends["9"] -= 31  # its minute has passed
        state = {(item.type, item.instance): item.state for item in self.driver.read_state(DEVICE).channels[0].capabilities}
        self.assertEqual((state[("switch", 1)]["on"], state[("number", 1)]["value"]), (False, 0))

    def test_a_power_strip_is_known_by_its_sockets(self):
        """TUYA-11: a strip's sockets and USB, each switched, their countdowns, one meter and its settings."""
        from drivers.tuya.mock import STRIP
        self.devices["d-plug"] = MockTuyaDevice(dps=dict(STRIP, **{"4": None, "12": None}))  # a 3-socket one
        self.devices["d-plug"].dps = {dp: value for dp, value in self.devices["d-plug"].dps.items() if value is not None}
        record = dict(DEVICE, product="anotherproduct00")
        model = self.driver.read_state(record)
        self.assertEqual(model.model, "Tuya Wi-Fi power strip (generic)")
        self.assertEqual([(channel.index, channel.label) for channel in model.channels],
                         [(1, "Socket 1"), (2, "Socket 2"), (3, "Socket 3"), (5, "USB"), (99, "Whole strip")])
        whole = {item.type: item for item in model.channels[-1].capabilities}
        self.assertEqual(whole["power_meter"].state["power"], 59.8)
        self.driver.execute(record, Address("d-plug", 2, "switch"), {"set": {"on": True}})
        self.driver.execute(record, Address("d-plug", 5, "switch"), {"set": {"on": False}})
        self.driver.execute(record, Address("d-plug", 3, "number", 1), {"set": {"value": 600}})
        self.assertEqual((self.devices["d-plug"].dps["2"], self.devices["d-plug"].dps["7"], self.devices["d-plug"].dps["11"]),
                         (True, False, 36000))
        with self.assertRaises(DriverError):
            self.driver.execute(record, Address("d-plug", 4, "switch"), {"set": {"on": True}})
        for channel in model.channels:
            for item in channel.capabilities:
                default_catalog().check_instance(item)

    def _kind(self, model, category=None):
        """A simulated device of a models.json kind, read through the driver as a record with its category."""
        self.devices["d-plug"] = MockTuyaDevice.for_record({"model": model})
        self.driver.removed("d-plug")  # a new device under the same id: its link is made again, nothing is kept
        record = dict(DEVICE, product="cloudproduct0000", **({"category": category} if category else {}))
        return record, self.driver.read_state(record)

    def test_a_light_v2_colour_white_shade_and_brightness(self):
        """TUYA-12: a bulb or LED controller (DP 20-26): its brightness is its colour's value in colour mode."""
        record, model = self._kind("Tuya Wi-Fi light / LED controller")  # known by its DP 20, without a category
        self.assertEqual(model.model, "Tuya Wi-Fi light / LED controller")
        light = model.channels[0].capabilities[0]
        self.assertEqual((light.options["color_modes"], light.state["color_mode"], light.state["brightness"],
                          light.state["color_temp"]), (["rgb", "color_temp"], "color_temp", 60, 4200))
        address, device = Address("d-plug", 1, "light"), self.devices["d-plug"]
        self.driver.execute(record, address, {"set": {"color": "#ff0000"}})
        self.assertEqual((device.dps["21"], device.dps["24"]), ("colour", "0000" + "03e8" + "0258"))  # red, 60 %
        self.driver.execute(record, address, {"set": {"brightness": 30}})
        self.assertEqual(device.dps["24"][8:], "012c")
        self.driver.execute(record, address, {"set": {"color_temp": 6500, "brightness": 100}})
        self.assertEqual((device.dps["21"], device.dps["23"], device.dps["22"]), ("white", 1000, 1000))
        self.driver.execute(record, address, {"set": {"on": False}})
        state = self.driver.read_state(record).channels[0].capabilities[0].state
        self.assertEqual((state["on"], state["color_mode"], state["color_temp"]), (False, "color_temp", 6500))
        default_catalog().check_instance(light)

    def test_an_older_light_v1_by_its_category(self):
        record, model = self._kind("Tuya Wi-Fi light (older)", "dj")
        light = model.channels[0].capabilities[0]
        self.assertEqual((model.model, light.state["color"], light.state["color_mode"]), ("Tuya Wi-Fi light (older)", "#ff8000", "rgb"))
        self.driver.execute(record, Address("d-plug", 1, "light"), {"set": {"color": "#00ff00", "brightness": 50}})
        self.assertEqual(self.devices["d-plug"].dps["5"], "0080000078ff80")  # green at half its brightness
        _, model = self._kind("Tuya Wi-Fi light (older)")  # without its category it is no light
        self.assertNotEqual(model.model, "Tuya Wi-Fi light (older)")

    def test_sensors_by_their_category(self):
        """TUYA-13: a thermometer, a door, a motion, a smoke and a leak sensor; each reading as the catalogue's."""
        cases = {"wsdcg": ("Tuya temperature and humidity sensor", "sensor:temperature", 21.5),
                 "mcs": ("Tuya door / window sensor", "sensor:contact", False),
                 "pir": ("Tuya motion sensor", "sensor:motion", False),
                 "ywbj": ("Tuya smoke detector", "sensor:smoke", False),
                 "sj": ("Tuya water leak sensor", "sensor:leak", False)}
        for category, (name, kind, value) in cases.items():
            _, model = self._kind(name, category)
            items = {item.type: item for item in model.channels[0].capabilities}
            self.assertEqual((model.model, items[kind].state["value"]), (name, value), category)
            self.assertIn("sensor:battery", items)
            for item in items.values():
                default_catalog().check_instance(item)
        record, _ = self._kind("Tuya door / window sensor", "mcs")
        self.devices["d-plug"].simulate("door")  # opened
        self.assertIs(self.driver.read_state(record).channels[0].capabilities[0].state["value"], True)

    def test_a_sleeping_sensor_is_read_when_it_wakes(self):
        """TUYA-17: a battery Wi-Fi sensor (a leak sensor, as the ZL-W-SJ-GW: DP1 "normal"/"alarm") answers only for a
        few seconds after it announces itself: read then, its last report shown while it sleeps (without asking it),
        read again at once when it wakes."""
        record, model = self._kind("Tuya water leak sensor", "sj")  # just set up: awake
        leak = lambda model: {item.type: item for item in model.channels[0].capabilities}["sensor:leak"].state["value"]  # noqa: E731
        self.assertEqual((model.online, leak(model)), (True, False))
        sensor = self.devices["d-plug"]
        sensor.awake_until = 0  # asleep
        asked = len(self.links["d-plug"].requests)
        model = self.driver.read_state(record)
        self.assertEqual((model.online, leak(model)), (True, False), "its last report while it sleeps")
        self.assertIsNotNone(model.reported_at)
        self.assertEqual(len(self.links["d-plug"].requests), asked, "a sleeping sensor is not asked")
        woken = []
        self.driver.on_update = woken.append
        sensor.simulate("leak")  # water under it: it wakes and tells it
        for _ in range(50):
            if woken:
                break
            import time
            time.sleep(0.01)
        self.assertEqual(woken, ["d-plug"], "read at once when it wakes")
        self.assertIs(leak(self.driver.read_state(record)), True)
        self.assertEqual(sensor.dps["1"], "alarm")
        self.assertIn("wake", [item["id"] for item in sensor.simulations()])

    def test_a_waking_sensor_telling_only_what_changed_keeps_the_rest(self):
        """The ZL-W-SJ-GW at a wake answers {"1": "alarm"} only: its battery stays what it told before."""
        record, _ = self._kind("Tuya water leak sensor", "sj")
        self.devices["d-plug"].dps = {"1": "alarm"}
        self.driver.woke("d-plug")
        items = {item.type: item.state["value"] for item in self.driver.read_state(record).channels[0].capabilities}
        self.assertEqual((items["sensor:leak"], items["sensor:battery"]), (True, 88))

    def test_a_sleeping_sensors_last_report_is_kept_over_a_restart(self):
        """After a restart (a controller update) a sleeping sensor shows its last report until it wakes, not offline."""
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            factory = self.driver._factory
            self.driver = TuyaDriver(connection_factory=factory, data_dir=folder)
            record, _ = self._kind("Tuya water leak sensor", "sj")
            self.devices["d-plug"].awake_until = 0  # it sleeps
            restarted = TuyaDriver(connection_factory=factory, data_dir=folder)
            restarted.forget("d-plug")  # the controller makes every link again when it starts
            model = restarted.read_state(record)
            items = {item.type: item.state["value"] for item in model.channels[0].capabilities}
            self.assertEqual((model.online, items["sensor:leak"], items["sensor:battery"]), (True, False, 88))
            self.assertIsNotNone(model.reported_at)

    def test_a_sleeping_sensor_after_a_restart_is_tried_now_and_then(self):
        """Never read yet and asleep (the controller just started): tried once, then not at every poll."""
        self.devices["d-plug"] = MockTuyaDevice.for_record({"model": "Tuya smoke detector"})
        self.devices["d-plug"].awake_until = 0
        record = dict(DEVICE, product="cloudproduct0000", category="ywbj")
        self.assertFalse(self.driver.read_state(record).online)
        asked = len(self.links["d-plug"].requests)
        self.assertFalse(self.driver.read_state(record).online)
        self.assertEqual(len(self.links["d-plug"].requests), asked)
        self.driver.woke("d-plug")  # it announced itself
        self.devices["d-plug"].awake_until = None
        self.assertTrue(self.driver.read_state(record).online)

    def _smoke(self):
        record, model = self._kind("Tuya smoke detector", "ywbj")
        items = lambda model: {(item.type, item.instance): item for item in model.channels[0].capabilities}  # noqa: E731
        return record, model, items

    def test_a_smoke_detector_as_home_assistant_offers_it(self):
        """TUYA-18: smoke, its density, tamper, muted, fault, self-test (and its result), battery and its state."""
        record, model, items = self._smoke()
        found = items(model)
        self.assertEqual(model.model, "Tuya smoke detector")
        self.assertEqual({key: item.state.get("value") for key, item in found.items() if item.type != "button"}, {
            ("sensor:smoke", 1): False, ("binary", 1): False, ("number", 1): 0, ("binary", 2): False,
            ("enum", 1): "none", ("enum", 2): "check_success", ("sensor:battery_low", 1): False,
            ("sensor:battery", 1): 95})
        self.assertEqual({found[("button", 1)].options["label"], found[("button", 2)].options["label"]},
                         {"Mute the alarm", "Self-test"})
        self.assertEqual(found[("button", 1)].category, "config", "as Home Assistant: a setting, not on the tile")
        self.devices["d-plug"].dps["11"] = 8  # its fault bits: 8 = power
        self.driver.woke("d-plug")
        self.assertEqual(items(self.driver.read_state(record))[("enum", 1)].state["value"], "power")

    def test_a_sleeping_smoke_detectors_mute_waits_for_its_wake(self):
        """Muted while it sleeps (off the network): the write waits, shown as waiting (and as muted), and is sent at
        its next wake, as the maker's cloud does; nothing is sent to a sleeping device meanwhile."""
        record, _, items = self._smoke()
        sensor = self.devices["d-plug"]
        sensor.simulate("smoke")  # it woke for the alarm
        self.driver.woke("d-plug", changed=True)
        self.assertIs(items(self.driver.read_state(record))[("sensor:smoke", 1)].state["value"], True)
        sensor.awake_until, self.driver._woke["d-plug"] = 0, 0  # asleep again
        asked = len(self.links["d-plug"].requests)
        self.driver.execute(record, Address("d-plug", 1, "button", 1), {"action": "press"})
        self.assertEqual(len(self.links["d-plug"].requests), asked, "nothing sent to a sleeping device")
        model = self.driver.read_state(record)
        self.assertEqual((model.queued, items(model)[("binary", 1)].state["value"]), (["1/button"], True))
        self.assertIs(sensor.dps["16"], False)
        sensor.simulate("wake")  # it wakes: the mute goes out
        self.driver.woke("d-plug")
        model = self.driver.read_state(record)
        self.assertIs(sensor.dps["16"], True)
        self.assertIsNone(model.queued)
        self.assertIs(items(model)[("binary", 1)].state["value"], True)

    def test_a_waiting_write_is_kept_over_a_restart(self):
        """A self-test asked while it sleeps survives a controller restart, and goes out at its wake."""
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            factory = self.driver._factory
            self.driver = TuyaDriver(connection_factory=factory, data_dir=folder)
            record, _, _ = self._smoke()
            sensor = self.devices["d-plug"]
            sensor.dps["9"] = "others"
            sensor.awake_until = 0
            self.driver.read_state(record)
            self.driver.execute(record, Address("d-plug", 1, "button", 2), {"action": "press"})
            restarted = TuyaDriver(connection_factory=factory, data_dir=folder)
            restarted.forget("d-plug")
            self.assertEqual(restarted.read_state(record).queued, ["1/button#2"])
            sensor.simulate("wake")
            restarted.woke("d-plug")
            model = restarted.read_state(record)
            self.assertIsNone(model.queued)
            self.assertEqual(sensor.dps["9"], "check_success", "the self-test ran at the wake")
            self.assertIsNone(TuyaDriver(connection_factory=factory, data_dir=folder).read_state(record).queued)

    def test_a_smoke_detector_without_mute_or_self_test(self):
        """The DY-YG400A (2026-12-06, through the cloud): DPs 1, 4 and 15 only. No mute or self-test button is shown
        for it, and a self-test asked before that was known is dropped, not kept waiting for ever."""
        record, _, items = self._smoke()
        sensor = self.devices["d-plug"]
        sensor.awake_until = 0
        self.driver.execute(record, Address("d-plug", 1, "button", 2), {"action": "press"})  # asked while it sleeps
        self.assertEqual(self.driver.read_state(record).queued, ["1/button#2"])
        sensor.dps = {"1": "normal", "4": False, "15": 100}
        self.driver.removed("d-plug")
        self.driver.execute(record, Address("d-plug", 1, "button", 2), {"action": "press"})
        sensor.simulate("wake")
        self.driver.woke("d-plug")
        model = self.driver.read_state(record)
        self.assertEqual(sorted(items(model)), [("binary", 2), ("sensor:battery", 1), ("sensor:smoke", 1)])
        self.assertIsNone(model.queued, "the self-test it does not have is not kept waiting")
        self.assertNotIn("8", sensor.dps, "nor sent")

    def test_a_cloud_read_is_every_dp_the_sensor_has(self):
        """0.84.0 kept a waiting self-test's DP 8 among what the DY-YG400A told: a cloud read (the cloud lists every DP
        of the device) replaces what was kept, so the button it does not have goes, and so does the waiting write."""
        record, _, items = self._smoke()
        sensor = self.devices["d-plug"]
        sensor.dps = {"1": "normal", "4": False, "15": 100}
        self.driver.removed("d-plug")
        self.driver.read_state(record)
        self.driver._raw["d-plug"]["8"] = True  # what 0.84.0 kept
        self.driver._queue(record, Address("d-plug", 1, "button", 2), "8", True)
        link = self.links["d-plug"]

        class Cloud:
            reported_at = staticmethod(lambda address: 1796541794.0)  # 08:48:14: its last report there

        link.cloud, link.through_cloud = Cloud(), True  # asleep: read through the kept cloud account
        model = self.driver.read_state(record)
        self.assertNotIn(("button", 2), items(model))
        self.assertIsNone(model.queued)
        self.assertEqual(model.reported_at, 1796541794.0, "when it reported to the cloud, not when it was asked")

    def test_a_cloud_reports_lines_hold_only_what_it_told(self):
        record, _, _ = self._smoke()
        sensor = self.devices["d-plug"]
        sensor.dps = {"1": "normal", "4": False, "15": 100}
        self.driver.read_state(record)
        link = self.links["d-plug"]

        class Cloud:  # 08:57:40: only its smoke state (DP1) was told, its tamper and battery earlier
            reported_at = staticmethod(lambda address: 1796542660.0)
            reported_dps = staticmethod(lambda address: ["1"])

        link.cloud, link.through_cloud = Cloud(), True
        model = self.driver.read_state(record)
        self.assertEqual(model.reported, ["1/sensor:smoke"], "the log line holds what that report told")
        Cloud.reported_dps = staticmethod(lambda address: ["1", "4"])  # 08:57:10: its tamper too
        self.assertEqual(self.driver.read_state(record).reported, ["1/sensor:smoke", "1/binary#2"])

    def test_a_cloud_read_sensors_log_is_the_clouds_record(self):
        """Its log as the app's "Record" lists it: each report the cloud logged, with what it told then."""
        record, _, _ = self._smoke()
        self.devices["d-plug"].dps = {"1": "normal", "4": False, "15": 100}
        self.driver.read_state(record)
        link = self.links["d-plug"]
        asked = []

        class Cloud:
            reported_at = staticmethod(lambda address: 1796542660.0)
            reported_dps = staticmethod(lambda address: ["1"])

            @staticmethod
            def reports(address, since):
                asked.append(since)
                return [(1796542630.0, {"4": "false", "1": "normal"}), (1796542660.0, {"1": "normal"})]

        link.cloud, link.through_cloud = Cloud(), True
        model = self.driver.read_state(record)
        told = [(at, part.reported, {item.type: item.state.get("value") for channel in part.channels
                                     for item in channel.capabilities if item.type in ("sensor:smoke", "binary")})
                for at, part in model.reports]
        self.assertEqual([(at, reported) for at, reported, _ in told],
                         [(1796542630.0, ["1/sensor:smoke", "1/binary#2"]), (1796542660.0, ["1/sensor:smoke"])])
        self.assertIs(told[0][2]["binary"], False, "the log's text values in the DP's own kind")
        self.assertEqual(self.driver.read_state(record).reports, [], "nothing new: the cloud is not asked again")
        self.assertEqual(len(asked), 1)

    def test_a_smoke_detectors_tamper_and_its_density(self):
        record, _, items = self._smoke()
        sensor = self.devices["d-plug"]
        sensor.simulate("tamper")
        sensor.simulate("smoke")
        self.driver.woke("d-plug", changed=True)
        found = items(self.driver.read_state(record))
        self.assertEqual((found[("binary", 2)].state["value"], found[("number", 1)].state["value"]), (True, 120))
        self.assertIn("tamper", [item["id"] for item in sensor.simulations()])

    def test_a_cover_a_thermostat_a_fan_and_a_humidifier(self):
        """TUYA-14: a curtain motor's position and buttons, a thermostat's target (x10) and mode, a fan's speed."""
        record, model = self._kind("Tuya curtain / blind motor", "cl")
        self.assertEqual(model.channels[0].capabilities[0].state, {"position": 0, "state": "closed"})
        self.driver.execute(record, Address("d-plug", 1, "cover"), {"set": {"position": 40}})
        self.assertEqual(self.devices["d-plug"].dps["2"], 40, "set where it should go, read where it is")
        self.driver.execute(record, Address("d-plug", 1, "cover"), {"action": "open", "args": {}})
        self.assertEqual(self.driver.read_state(record).channels[0].capabilities[0].state, {"position": 100, "state": "open"})
        record, model = self._kind("Tuya thermostat", "wk")
        climate = model.channels[0].capabilities[0]
        self.assertEqual((climate.state["target_temperature"], climate.state["current_temperature"], climate.state["mode"]),
                         (21.0, 19.5, "heat"))
        self.driver.execute(record, Address("d-plug", 1, "climate"), {"set": {"target_temperature": 22.5, "mode": "auto"}})
        self.assertEqual((self.devices["d-plug"].dps["2"], self.devices["d-plug"].dps["4"]), (225, "program"))
        record, model = self._kind("Tuya fan", "fs")
        self.driver.execute(record, Address("d-plug", 1, "enum", 1), {"set": {"value": "level_5"}})
        self.assertEqual(self.devices["d-plug"].dps["3"], "5")
        record, model = self._kind("Tuya humidifier", "jsq")
        self.driver.execute(record, Address("d-plug", 1, "number", 1), {"set": {"value": 60}})
        self.assertEqual(self.devices["d-plug"].dps["13"], 60)
        for _, model in [self._kind(name, category) for name, category in (("Tuya curtain / blind motor", "cl"),
                         ("Tuya thermostat", "wk"), ("Tuya fan", "fs"), ("Tuya humidifier", "jsq"))]:
            for item in model.channels[0].capabilities:
                default_catalog().check_instance(item)

    def test_an_air_conditioner_read_by_its_own_dp_map(self):
        """A1 (TUYA kt): an air conditioner numbering its DPs its own way is read and set by the codes of its DP map
        (the cloud's, with its key): its modes, fan speeds and timer words only as far as it knows them, its
        temperatures in tenths as its map's scale says, its swing switches written as switches, its fault bits named."""
        from drivers.tuya.mock import AC_MODEL, MODEL_SPEC
        self.devices["d-plug"] = MockTuyaDevice.for_record({"model": AC_MODEL})
        self.driver.removed("d-plug")
        record = dict(DEVICE, product="cloudproduct0000", category="kt", dp_spec=MODEL_SPEC[AC_MODEL])
        model = self.driver.read_state(record)
        self.assertEqual(model.model, AC_MODEL)
        items = {(item.type, item.instance): item for item in model.channels[0].capabilities}
        climate = items[("climate", 1)]
        self.assertEqual(climate.options["modes"], ["cool", "heat", "dry", "fan_only", "auto"])
        self.assertEqual(climate.options["fan_modes"], ["auto", "quiet", "low", "medium_low", "medium", "medium_high", "high", "turbo"])
        self.assertEqual((climate.options["min"], climate.options["max"], climate.options["step"]), (16.0, 31.0, 0.5))
        self.assertEqual({key: climate.state[key] for key in ("on", "target_temperature", "mode", "fan_mode", "swing_mode",
                                                               "display_light", "ionizer")},
                         {"on": False, "target_temperature": 24.0, "mode": "cool", "fan_mode": "auto", "swing_mode": "default",
                          "display_light": True, "ionizer": False})
        self.assertAlmostEqual(climate.state["current_temperature"], 26.5)
        self.assertEqual(items[("enum", 1)].options["values"], ["off", "1h", "2h", "4h", "8h"], "its own timer words only")
        self.assertEqual(items[("number", 1)].options["min"], 30, "its humidity range from its map")
        address = Address("d-plug", 1, "climate")
        self.driver.execute(record, address, {"set": {"on": True, "mode": "heat", "target_temperature": 22.5,
                                                      "fan_mode": "medium_high", "swing_mode": "full_swing"}})
        dps = self.devices["d-plug"].dps
        self.assertEqual((dps["1"], dps["4"], dps["2"], dps["5"], dps["106"]), (True, "hot", 225, "mid_high", True))
        self.assertIs(type(dps["106"]), bool, "a swing switch is written as a switch")
        state = self.driver.read_state(record)
        items = {(item.type, item.instance): item for item in state.channels[0].capabilities}
        self.assertEqual(items[("enum", 2)].state["value"], "heating", "what it does now")
        self.devices["d-plug"].simulate("ac_fault")
        items = {(item.type, item.instance): item for item in self.driver.read_state(record).channels[0].capabilities}
        self.assertEqual(items[("text", 1)].state["value"], "compressor_fault")
        for item in state.channels[0].capabilities:
            default_catalog().check_instance(item)

    def test_an_air_conditioner_without_its_dp_map_reads_only_what_is_sure(self):
        """A1: one found on the network only (no map from the cloud): its switch and its two temperatures, which every
        one numbers alike (1, 2, 3), the temperatures' tenths told by their size; nothing guessed."""
        from drivers.tuya.mock import AC_MODEL
        self.devices["d-plug"] = MockTuyaDevice.for_record({"model": AC_MODEL})
        self.driver.removed("d-plug")
        record = dict(DEVICE, product="cloudproduct0000", category="kt")
        state = self.driver.read_state(record)
        self.assertEqual([item.type for item in state.channels[0].capabilities], ["climate"])
        climate = state.channels[0].capabilities[0]
        self.assertEqual({key: climate.state.get(key) for key in ("on", "target_temperature", "current_temperature")},
                         {"on": False, "target_temperature": 24.0, "current_temperature": 26.5})
        self.assertNotIn("mode", climate.state)
        self.driver.execute(record, Address("d-plug", 1, "climate"), {"set": {"target_temperature": 21}})
        self.assertEqual(self.devices["d-plug"].dps["2"], 210, "written back in tenths, as it counts")
        default_catalog().check_instance(climate)
        self.devices["d-plug"].dps.update({"2": 24, "3": 26})  # a unit counting whole degrees
        climate = self.driver.read_state(record).channels[0].capabilities[0]
        self.assertEqual((climate.state["target_temperature"], climate.state["current_temperature"]), (24, 26))

    def _mapped(self, model_name, category):
        from drivers.tuya.mock import MODEL_SPEC
        self.devices["d-plug"] = MockTuyaDevice.for_record({"model": model_name})
        self.driver.removed("d-plug")
        record = dict(DEVICE, product="cloudproduct0000", category=category, dp_spec=MODEL_SPEC[model_name])
        items = lambda: {(item.type, item.instance): item  # noqa: E731
                         for item in self.driver.read_state(record).channels[0].capabilities}
        return record, items

    def test_a_heater_by_its_dp_map(self):
        """A2 (TUYA qn): a heater's power, target (whole degrees, its map's range), level and mode in its own words, what
        it does and draws; tipped over it says so and is off."""
        record, items = self._mapped("Tuya heater", "qn")
        found = items()
        climate = found[("climate", 1)]
        self.assertEqual((climate.options["min"], climate.options["max"], climate.options["step"]), (5, 35, 1))
        self.assertNotIn("modes", climate.options, "a heater heats: no mode of the climate")
        self.assertEqual(found[("enum", 1)].options["values"], ["level_1", "level_2", "level_3"])
        self.assertEqual(found[("enum", 2)].options["values"], ["smart", "auto"])
        self.driver.execute(record, Address("d-plug", 1, "climate"), {"set": {"on": True, "target_temperature": 24}})
        self.driver.execute(record, Address("d-plug", 1, "enum", 1), {"set": {"value": "level_3"}})
        self.assertEqual((self.devices["d-plug"].dps["2"], self.devices["d-plug"].dps["5"]), (24, "3"))
        found = items()
        self.assertEqual((found[("enum", 4)].state["value"], found[("power_meter", 1)].state["power"]), ("heating", 2000))
        self.devices["d-plug"].simulate("tip_over")
        found = items()
        self.assertEqual((found[("climate", 1)].state["on"], found[("text", 1)].state["value"]), (False, "tip_over"))
        for item in found.values():
            default_catalog().check_instance(item)

    def test_a_dehumidifier_by_its_dp_map(self):
        """A3 (TUYA cs): a dehumidifier's target humidity (its map's 35-80 in fives), the room's, its fan and mode in its
        own words; its full tank as a yes / no from its fault bits (and named)."""
        record, items = self._mapped("Tuya dehumidifier", "cs")
        found = items()
        self.assertEqual((found[("number", 1)].options["min"], found[("number", 1)].options["max"],
                          found[("number", 1)].options["step"]), (35, 80, 5))
        self.assertNotIn(("enum", 1), found, "its target is a number, not the enum kind")
        self.assertEqual(found[("enum", 3)].options["values"], ["low", "high"])
        self.assertEqual(found[("binary", 1)].state["value"], False)
        self.driver.execute(record, Address("d-plug", 1, "switch"), {"set": {"on": True}})
        self.driver.execute(record, Address("d-plug", 1, "enum", 3), {"set": {"value": "high"}})
        self.assertEqual(self.devices["d-plug"].dps["4"], "high")
        self.devices["d-plug"]._stepped = 0  # some time goes by
        self.assertLess(items()[("sensor:humidity", 1)].state["value"], 65, "it dries the room")
        self.devices["d-plug"].simulate("tank_full")
        found = items()
        self.assertEqual((found[("binary", 1)].state["value"], found[("text", 1)].state["value"]), (True, "tankfull"))
        for item in found.values():
            default_catalog().check_instance(item)

    def test_an_air_purifier_by_its_dp_map(self):
        """A4 (TUYA kj): a purifier's PM2.5, mode and speed in its own words, its TVOC in its map's unit and scale, its
        filter and the filter's reset; it cleans the air while on."""
        record, items = self._mapped("Tuya air purifier", "kj")
        found = items()
        self.assertEqual(found[("enum", 2)].options["values"], ["level_1", "level_2", "level_3", "level_4"])
        self.assertEqual(found[("enum", 1)].options["values"], ["auto", "sleep", "manual"])
        tvoc = found[("number", 1)]
        self.assertEqual((tvoc.state["value"], tvoc.options["unit"]), (0.12, "mg/m³"))
        self.assertEqual(found[("number", 2)].state["value"], 80)
        self.devices["d-plug"].simulate("smoke")
        self.assertEqual(items()[("enum", 3)].state["value"], "severe")
        self.driver.execute(record, Address("d-plug", 1, "switch"), {"set": {"on": True}})
        self.devices["d-plug"]._stepped = 0  # some time goes by
        self.assertLess(items()[("sensor:pm25", 1)].state["value"], 160, "it cleans the air")
        self.devices["d-plug"].dps["5"] = 3
        self.driver.execute(record, Address("d-plug", 1, "button", 1), {"action": "press", "args": {}})
        self.assertEqual(items()[("number", 2)].state["value"], 100, "a new filter")
        for item in items().values():
            default_catalog().check_instance(item)

    def test_the_extras_of_the_existing_kinds_by_their_dp_map(self):
        """A7 / B9 (TUYA-20…30): each simulated kind with its DP map shows HA's extras of it (only by their codes: a
        device without a map keeps what it had); every capability passes the catalogue."""
        from drivers.tuya.mock import MODEL_SPEC, VACUUM, VACUUM_SPEC
        expected = {
            "Tuya Wi-Fi smart plug (generic)": {("binary", 9), ("number", 2)},
            "Tuya Wi-Fi power strip (generic)": {("binary", 9), ("number", 2)},
            "Tuya Wi-Fi light (older)": {("binary", 1)},
            "Tuya solar light": {("binary", 2), ("sensor:battery", 1)},
            "Tuya temperature and humidity sensor": {("number", 1), ("sensor:illuminance", 1), ("binary", 1)},
            "Tuya door / window sensor": {("binary", 1)},
            "Tuya motion sensor": {("binary", 1)},
            "Tuya water leak sensor": {("binary", 1)},
            "Tuya curtain / blind motor": {("enum", 2), ("number", 1), ("binary", 2)},  # its direction: an enum (no switch)
            "Tuya thermostat": {("binary", 2), ("number", 1), ("binary", 3)},
            "Tuya radiator valve": {("climate", 1), ("binary", 2), ("binary", 3), ("number", 1), ("sensor:battery", 1)},
            "Tuya fan": {("binary", 1), ("binary", 7), ("binary", 8), ("enum", 4), ("sensor:temperature", 1)},
            "Tuya humidifier": {("enum", 1), ("enum", 2), ("enum", 3), ("binary", 1), ("binary", 2), ("enum", 4)},
        }
        categories = {"Tuya solar light": "tyndj", "Tuya radiator valve": "wkf", "Tuya Wi-Fi light (older)": "dj",
                      "Tuya temperature and humidity sensor": "wsdcg", "Tuya door / window sensor": "mcs",
                      "Tuya motion sensor": "pir", "Tuya water leak sensor": "sj", "Tuya curtain / blind motor": "cl",
                      "Tuya thermostat": "wk", "Tuya fan": "fs", "Tuya humidifier": "jsq"}
        for name, wanted in expected.items():
            with self.subTest(model=name):
                self.devices["d-plug"] = MockTuyaDevice.for_record({"model": name})
                self.driver.removed("d-plug")
                record = dict(DEVICE, product="cloudproduct0000", dp_spec=MODEL_SPEC[name],
                              **({"category": categories[name]} if name in categories else {}))
                state = self.driver.read_state(record)
                self.assertEqual(state.model, name)
                found = {(item.type, item.instance) for channel in state.channels for item in channel.capabilities}
                self.assertLessEqual(wanted, found)
                for channel in state.channels:
                    for item in channel.capabilities:
                        default_catalog().check_instance(item)
        # The six-socket strip and the eight-gang wall switch; the second curtain; the valve's window.
        for name, category, channels in (("Tuya Wi-Fi power strip (generic)", None, {1, 2, 3, 4, 5, 6, 7, 99}),
                                         ("Tuya Wi-Fi wall switch (multi-gang)", "kg", set(range(1, 9)) | {99})):
            self.devices["d-plug"] = MockTuyaDevice.for_record({"model": name})
            self.driver.removed("d-plug")
            record = dict(DEVICE, product="cloudproduct0000", dp_spec=MODEL_SPEC[name], **({"category": category} if category else {}))
            self.assertEqual({channel.index for channel in self.driver.read_state(record).channels}, channels, name)
        self.driver.execute(record, Address("d-plug", 8, "switch"), {"set": {"on": True}})
        self.assertIs(self.devices["d-plug"].dps["8"], True)
        self.devices["d-plug"] = MockTuyaDevice.for_record({"model": "Tuya curtain / blind motor"})
        self.driver.removed("d-plug")
        record = dict(DEVICE, product="cloudproduct0000", category="cl", dp_spec=MODEL_SPEC["Tuya curtain / blind motor"])
        self.driver.execute(record, Address("d-plug", 2, "cover"), {"set": {"position": 70}})
        self.driver.execute(record, Address("d-plug", 1, "cover"), {"action": "open", "args": {}})
        state = self.driver.read_state(record)
        self.assertEqual((state.channels[0].capabilities[0].state["position"], state.channels[1].capabilities[0].state["position"]),
                         (100, 70))
        self.devices["d-plug"] = MockTuyaDevice.for_record({"model": "Tuya radiator valve"})
        self.driver.removed("d-plug")
        record = dict(DEVICE, product="cloudproduct0000", category="wkf", dp_spec=MODEL_SPEC["Tuya radiator valve"])
        self.driver.execute(record, Address("d-plug", 1, "number", 1), {"set": {"value": -2}})
        self.driver.execute(record, Address("d-plug", 1, "climate"), {"set": {"target_temperature": 22.5}})
        self.devices["d-plug"].simulate("window")
        items = {(item.type, item.instance): item for item in self.driver.read_state(record).channels[0].capabilities}
        self.assertEqual((self.devices["d-plug"].dps["27"], self.devices["d-plug"].dps["2"], items[("binary", 3)].state["value"]),
                         (-2, 225, True))
        # The vacuum's map reset and voice switch by their codes.
        self.devices["d-plug"] = MockTuyaDevice.for_record({"product": "v0pgfrtfjohuyd4a"})
        self.driver.removed("d-plug")
        record = dict(DEVICE, product="v0pgfrtfjohuyd4a", dp_spec=VACUUM_SPEC)
        found = {(item.type, item.instance) for item in self.driver.read_state(record).channels[0].capabilities}
        self.assertLessEqual({("binary", 10), ("button", 10)}, found)
        self.driver.execute(record, Address("d-plug", 1, "button", 10), {"action": "press", "args": {}})
        self.assertIs(self.devices["d-plug"].dps["50"], False)
        self.assertIn("49", VACUUM)

    def test_a_device_without_a_map_keeps_what_it_had(self):
        """B9: the extras are read by their codes only: a plug, a thermostat, a fan without the cloud's map show what they
        showed before (their fixed DPs), nothing more."""
        for name, category, count in (("Tuya Wi-Fi smart plug (generic)", None, 6), ("Tuya thermostat", "wk", 2),
                                      ("Tuya fan", "fs", 4), ("Tuya curtain / blind motor", "cl", 2)):
            with self.subTest(model=name):
                self.devices["d-plug"] = MockTuyaDevice.for_record({"model": name})
                self.driver.removed("d-plug")
                record = dict(DEVICE, product="cloudproduct0000", **({"category": category} if category else {}))
                state = self.driver.read_state(record)
                self.assertEqual((len(state.channels), len(state.channels[0].capabilities)), (1, count))

    def test_the_cloud_link_reads_by_dp_number_and_writes_by_code(self):
        """TUYA-15: the cloud's shadow of a device has each DP's number and code; a device not answering on the home
        network (or without an address there) is read and set through it."""
        from drivers.tuya.connection import CloudLink, TuyaConnection, TuyaError
        calls = []

        class FakeApi:
            error, token = None, "token"

            def cloudrequest(self, url, action=None, post=None, query=None):
                calls.append((url, action, post))
                if url.endswith("/logs"):  # its reports, as the app's "Record" lists them (two DPs told together)
                    return {"success": True, "result": {"has_next": False, "logs": [  # newest first, as it comes
                        {"code": "doorcontact_state", "value": "false", "event_time": 1796542660000},
                        {"code": "doorcontact_status", "value": "true", "event_time": 1796542632000},  # its other name
                        {"event_time": 1796542631500, "event_id": 1},  # online: not a report
                        {"code": "battery_percentage", "value": "79", "event_time": 1796542631000},
                        {"code": "doorcontact_state", "value": "true", "event_time": 1796542630500}]}}
                if url.endswith("/shadow/properties"):
                    return {"success": True, "result": {"properties": [
                        {"code": "doorcontact_state", "dp_id": 1, "value": True}, {"code": "battery_percentage", "dp_id": 2, "value": 80}]}}
                if url.startswith("/v1.0/devices/"):
                    return {"success": True, "result": {"owner_id": "home1"}}
                if url == "/v1.0/homes/home1/scenes":
                    return {"success": True, "result": [{"scene_id": "s1", "name": "Mozi"}, {"name": "no id"}]}
                return {"success": True, "result": True}

        link = CloudLink({"access_id": "a" * 12, "secret": "s" * 20, "region": "eu"})
        link._api = FakeApi()
        self.assertEqual(link.dps("dev1"), {"1": True, "2": 80})
        # The same DP again a moment later (an alarm and its end) is a report of its own; a code the log names
        # otherwise than the shadow ("_status" for "_state", the DY-YG400A's) is its closest one.
        self.assertEqual(link.reports("dev1", 1796540000), [(1796542630.5, {"1": "true", "2": "79"}),
                                                            (1796542632.0, {"1": "true"}),
                                                            (1796542660.0, {"1": "false"})])
        link.set_dp("dev1", "1", False)
        self.assertEqual(calls[-1], ("/v2.0/cloud/thing/dev1/shadow/properties/issue", "POST",
                                     {"properties": json.dumps({"doorcontact_state": False})}))
        self.assertEqual(link.scenes(["dev1"]), [{"id": "s1", "name": "Mozi", "home": "home1"}])
        link.run_scene("home1", "s1")
        self.assertEqual(calls[-1][:2], ("/v1.0/homes/home1/scenes/s1/trigger", "POST"))
        # A device not answering here: the cloud; one with a wrong key: not hidden behind the cloud.
        record = dict(DEVICE, ip="192.168.0.99", cloud=link)
        connection = TuyaConnection(record)

        class Down:
            def dps(self, wanted=None):
                raise TuyaError("unreachable")
        connection.plug = Down()
        self.assertEqual((connection.dps(), connection.through_cloud), ({"1": True, "2": 80}, True))
        class WrongKey:
            def dps(self, wanted=None):
                raise TuyaError("bad_key")
        connection.plug = WrongKey()
        with self.assertRaises(TuyaError):
            connection.dps()
        alone = TuyaConnection(dict(DEVICE, ip=""))  # no address and no cloud kept
        with self.assertRaises(TuyaError):
            alone.dps()
        failing = CloudLink({"access_id": "a" * 12, "secret": "s" * 20, "region": "eu"})
        failing._api = type("Api", (), {"error": None, "token": "t", "cloudrequest": lambda self, *a, **k: {"success": False, "code": 1010}})()
        with self.assertRaises(TuyaError):
            failing.dps("dev1")
        self.assertIsNone(failing._api, "an expired token is fetched again next time")

    def test_the_apps_scenes_are_buttons_on_one_channel(self):
        """TUYA-16: each tap-to-run scene a button (the same number every time); pressed, it runs at once."""
        from drivers.tuya.driver import scene_instance
        record, model = self._kind("Tuya app scenes", "scenes")
        buttons = model.channels[0].capabilities
        self.assertEqual([item.options["label"] for item in buttons], ["All off", "Good morning", "Movie night"])
        self.assertTrue(all(item.options["confirm"] is False for item in buttons))
        movie = next(item for item in buttons if item.options["label"] == "Movie night")
        self.assertEqual(movie.instance, scene_instance("sim-scene-1"))
        self.driver.execute(record, Address("d-plug", 1, "button", movie.instance), {"action": "press", "args": {}})
        self.assertEqual(self.devices["d-plug"].ran, ["sim-scene-1"])
        with self.assertRaises(DriverError):
            self.driver.execute(record, Address("d-plug", 1, "button", 7), {"action": "press", "args": {}})
        for item in buttons:
            default_catalog().check_instance(item)

    def test_the_old_names_still_work(self):
        error = tuya.TuyaError("bad_key")
        self.assertEqual((error.reason, error.code), ("bad_key", "auth_failed"))
        self.assertEqual(tuya.TuyaError("cloud_timeout").code, "timeout")
        self.assertEqual(tuya.DRIVER, "tuya")
        self.assertTrue(tuya.valid_key(DEVICE["key"]))


class _LinkConnection:
    """A LocalLink as the driver's connection (dps / set_dp), for reading through the driver in a test."""

    def __init__(self, link):
        self.link = link

    def dps(self, wanted=None):
        return self.link.dps(wanted)

    def set_dp(self, dp, value):
        return self.link.set_dp(dp, value)


class LocalLinkTest(unittest.TestCase):
    """Our own protocol 3.3 link against a simulated device speaking the real frames and encryption."""

    def setUp(self):
        from drivers.tuya.mock import MockTuyaServer
        self.server = MockTuyaServer(MockTuyaDevice(dps={"1": True, "19": 50}), key=DEVICE["key"])

    def tearDown(self):
        self.server.close()

    def link(self, key=DEVICE["key"]):
        from drivers.tuya.connection import LocalLink
        return LocalLink(DEVICE["address"], "127.0.0.1", key, "3.3", timeout=2, port=self.server.port)

    def test_reading_and_switching(self):
        self.assertEqual(self.link().dps(), {"1": True, "19": 50})
        self.link().set_dp("1", False)
        self.assertIs(self.server.device.dps["1"], False)
        self.assertIs(self.link().dps()["1"], False)
        command, message = self.server.requests[1]
        self.assertEqual((command, message["dps"], message["devId"]), (protocol.CONTROL, {"1": False}, DEVICE["address"]))

    def test_a_device22_kind_is_asked_for_its_dps_by_name(self):
        """A device that refuses the plain status query ("json obj data unvalid", e.g. the AENO RC2S) is not
        "a wrong key": it is asked for its model's DPs by name, and its commands go as usual."""
        from drivers.tuya.mock import VACUUM, MockTuyaServer
        self.server.close()
        self.server = MockTuyaServer(MockTuyaDevice(dps=dict(VACUUM), product="v0pgfrtfjohuyd4a"), key=DEVICE["key"], device22=True)
        link = self.link()
        found = link.dps(["1", "5", "8"])
        self.assertEqual(found, {"1": False, "5": "charge_done", "8": 100})
        self.assertTrue(link.device22)
        self.assertEqual(self.server.requests[-1][0], protocol.CONTROL_NEW)
        link.set_dp("1", True)
        self.assertIs(self.server.device.dps["1"], True)
        driver = TuyaDriver(connection_factory=lambda record: _LinkConnection(self.link()))
        model = driver.read_state({"id": "d-vac", "product": "v0pgfrtfjohuyd4a", "address": DEVICE["address"]})
        self.assertEqual(model.channels[0].capabilities[1].state["value"], 100, "the battery, read by name")

    def test_a_wrong_key_and_no_device(self):
        with self.assertRaises(tuya.TuyaError) as raised:
            self.link(key="fedcba9876543210").dps()
        self.assertIn(raised.exception.reason, ("bad_key", "unreachable"))
        from drivers.tuya.connection import LocalLink
        with self.assertRaises(tuya.TuyaError) as raised:
            LocalLink(DEVICE["address"], "127.0.0.1", DEVICE["key"], timeout=1, port=1).dps()
        self.assertEqual(raised.exception.reason, "unreachable")

    def test_frames_and_encryption(self):
        payload = protocol.request_payload(DEVICE["key"], protocol.CONTROL, "dev", dps={"1": True}, now=1)
        self.assertTrue(payload.startswith(b"3.3" + bytes(12)))
        framed = protocol.frame(7, protocol.CONTROL, payload)
        seq, command, body, rest = protocol.read_frame(b"junk" + framed + b"more")
        self.assertEqual((seq, command, body, rest), (7, protocol.CONTROL, payload, b"more"))
        self.assertIsNone(protocol.read_frame(framed[:-3]))
        with self.assertRaises(ValueError):
            protocol.read_frame(framed[:-5] + bytes(1) + framed[-4:])  # a broken checksum
        self.assertEqual(protocol.reply_message(DEVICE["key"], bytes(4)), {})
        with self.assertRaises(ValueError):
            protocol.decrypt("fedcba9876543210", protocol.encrypt(DEVICE["key"], b"{}"))
        self.assertIsNotNone(tuya.Plug("dev", "1.2.3.4", DEVICE["key"], "3.3").own)
        self.assertIsNotNone(tuya.Plug("dev", "1.2.3.4", DEVICE["key"], "3.4").own, "3.4 goes over our own link too")
        moved = tuya.Plug("dev", "1.2.3.4", DEVICE["key"], "3.3")
        moved.ip = "1.2.3.9"  # the router gave it a new address
        self.assertEqual((moved.ip, moved.own.ip), ("1.2.3.9", "1.2.3.9"))


class SessionProtocolTest(unittest.TestCase):
    """Protocol 3.4 and 3.5 (a session key per connection) with our own link, against the mock device on TCP."""

    def test_reading_and_switching_on_3_4_and_3_5(self):
        from drivers.tuya.connection import LocalLink, TuyaError
        from drivers.tuya.mock import METERED_PLUG, MockTuyaDevice, MockTuyaServer
        for version in ("3.4", "3.5"):
            with self.subTest(version=version):
                server = MockTuyaServer(MockTuyaDevice(dps=dict(METERED_PLUG)), version=version)
                try:
                    link = LocalLink("bf0123456789abcdefgh", "127.0.0.1", server.key, version=version, port=server.port, timeout=3)
                    self.assertEqual(link.dps(), METERED_PLUG)
                    link.set_dp("1", False)
                    self.assertIs(server.device.dps["1"], False)
                    self.assertIs(link.dps()["1"], False, "a new connection, a new session key")
                    stranger = LocalLink("bf0123456789abcdefgh", "127.0.0.1", "fedcba9876543210", version=version, port=server.port, timeout=2)
                    with self.assertRaises(TuyaError) as refused:
                        stranger.dps()
                    self.assertIn(refused.exception.reason, ("bad_key", "unreachable"))
                finally:
                    server.close()

    def test_the_mock_speaks_what_tinytuya_reads(self):
        """The mock device's 3.4 / 3.5 frames as a real device's (a 3.4 reply's return code in clear before the
        encrypted part: our link read it wrong on a real ZL-W-SJ-GW, while the mock put it inside): an independent
        implementation (tinytuya, where installed) reads the mock."""
        try:
            import tinytuya
        except ImportError:
            self.skipTest("tinytuya is not installed")
        from drivers.tuya.mock import METERED_PLUG, MockTuyaDevice, MockTuyaServer
        for version in ("3.4", "3.5"):
            with self.subTest(version=version):
                server = MockTuyaServer(MockTuyaDevice(dps=dict(METERED_PLUG)), version=version)
                try:
                    device = tinytuya.Device("bf0123456789abcdefgh", "127.0.0.1", server.key, version=float(version),
                                             port=server.port)
                    device.set_socketTimeout(3)
                    device.set_socketRetryLimit(1)
                    self.assertEqual(device.status().get("dps"), METERED_PLUG)
                finally:
                    server.close()

    def test_a_real_3_4_reply_with_its_return_code_in_clear(self):
        from drivers.tuya import protocol
        frame = protocol.frame_session("3.4", "0123456789abcdef", 7, protocol.DP_QUERY_NEW, b'{"dps":{"1":"normal"}}',
                                       retcode=0)
        self.assertEqual(protocol.read_frame_session("3.4", "0123456789abcdef", frame)[2], b'{"dps":{"1":"normal"}}')

    def test_a_changed_frame_is_refused(self):
        from drivers.tuya import protocol
        for version in ("3.4", "3.5"):
            data = bytearray(protocol.frame_session(version, "0123456789abcdef", 1, protocol.DP_QUERY_NEW, b"{}"))
            self.assertEqual(protocol.read_frame_session(version, "0123456789abcdef", bytes(data))[2], b"{}")
            data[-10] ^= 1
            with self.assertRaises(ValueError):
                protocol.read_frame_session(version, "0123456789abcdef", bytes(data))

    def test_an_unreadable_3_4_reply_falls_back_to_tinytuya(self):
        from unittest import mock as patching

        from drivers.tuya import connection
        plug = connection.Plug("bf0123456789abcdefgh", "127.0.0.1", "0123456789abcdef", "3.4")

        def unreadable(wanted=None):
            raise connection.TuyaError("bad_key")
        plug.own.dps = unreadable
        with patching.patch.object(connection, "tinytuya_available", return_value=False):
            with self.assertRaises(connection.TuyaError):
                plug.dps()
        fake = patching.Mock()
        fake.status.return_value = {"dps": {"1": True}}
        with patching.patch.object(connection, "tinytuya_available", return_value=True), \
                patching.patch.object(connection.Plug, "_device", return_value=fake):
            self.assertEqual(plug.dps(), {"1": True})
        self.assertIsNone(plug.own, "the own link is not tried again for this plug")



class TuyaVacuumTest(unittest.TestCase):
    """A robot vacuum (AENO RC2S, Tuya "sd"): its status named as the catalogue's activities, its actions as DP
    writes from models.json, its battery as a sensor."""

    def setUp(self):
        self.record = {"id": "d-vac", "product": "v0pgfrtfjohuyd4a", "address": "bf0123456789abcdvac1"}
        self.vacuum = MockTuyaDevice.for_record(self.record)
        self.driver = TuyaDriver(connection_factory=lambda record: MockTuyaConnection(record, self.vacuum))

    def state(self):
        model = self.driver.read_state(self.record)
        for channel in model.channels:
            for item in channel.capabilities:
                default_catalog().check_instance(item)
        return {item.type: item.state for item in model.channels[0].capabilities}, model.model

    def act(self, action):
        self.driver.execute(self.record, Address(self.record["id"], 1, "vacuum"), {"action": action})
        return self.state()[0]["vacuum"]["activity"]

    def test_the_model_and_its_state(self):
        found, model = self.state()
        self.assertEqual(model, "AENO RC2S robot vacuum")
        self.assertEqual((found["vacuum"]["activity"], found["sensor:battery"]["value"]), ("docked", 100))
        self.assertTrue(self.driver.has_channels("v0pgfrtfjohuyd4a"))
        self.assertFalse(self.driver.has_channels("keyjup78v54myhan"))

    def test_start_pause_stop_spot_and_home(self):
        self.assertEqual(self.act("start"), "cleaning")
        self.assertEqual(self.vacuum.dps["1"], True)
        self.assertEqual(self.act("pause"), "paused")
        self.assertEqual(self.act("start"), "cleaning")
        self.assertEqual(self.act("stop"), "idle")
        with self.assertRaises(DriverError):  # the RC2S has no spot mode (its modes: smart, zone, pose, rooms)
            self.act("clean_spot")
        self.assertEqual(self.act("start"), "cleaning")
        self.assertEqual(self.vacuum.dps["4"], "smart")
        self.assertEqual(self.act("return_home"), "returning")
        self.vacuum._returning -= 60  # a minute later: it is on its dock
        self.assertEqual(self.state()[0]["vacuum"]["activity"], "docked")

    def test_suction_and_a_fault(self):
        self.driver.execute(self.record, Address(self.record["id"], 1, "vacuum"), {"set": {"fan_speed": "max"}})
        self.assertEqual(self.vacuum.dps["9"], "max")
        with self.assertRaises(DriverError):
            self.driver.execute(self.record, Address(self.record["id"], 1, "vacuum"), {"set": {"fan_speed": "turbo"}})
        self.vacuum.simulate("vacuum_stuck")
        vacuum = self.state()[0]["vacuum"]
        self.assertEqual((vacuum["activity"], vacuum["error"]), ("error", "middle_sweep"), "the fault bitmap's own names")


if __name__ == "__main__":
    unittest.main()
