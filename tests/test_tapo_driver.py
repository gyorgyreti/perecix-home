"""The TP-Link Tapo / Kasa driver: its protocol pieces, the real link (KLAP v2 and v1, the AES passthrough, the
legacy XOR) against the mock's local server, and the capability layer on every simulated model (reads, commands,
pairing with the TP-Link ID, an account whose password changed)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core import frames  # noqa: E402
from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.tapo import protocol  # noqa: E402
from drivers.tapo.connection import TapoConnection  # noqa: E402
from drivers.tapo.driver import TapoDriver  # noqa: E402
from drivers.tapo.mock import ACCOUNT, MODELS, MockTapoConnection, MockTapoServer, TapoMock  # noqa: E402

SECRET = "S3CR3T-tapo-password"


def on_mock(product):
    device = TapoMock(product)
    driver = TapoDriver(connection_factory=lambda target: MockTapoConnection(target, device))
    record = dict(device.record_fields(), id="d-000000000001", name="x", address="sim-1", ip="sim-1", product=product)
    return driver, device, record


def item(model, channel, kind, instance=1):
    for found in model.channels:
        if found.index == channel:
            for capability in found.capabilities:
                if capability.type == kind and capability.instance == instance:
                    return capability
    return None


class ProtocolTest(unittest.TestCase):
    def test_xor_round_trip_and_frame(self):
        text = '{"system":{"get_sysinfo":{}}}'
        self.assertEqual(protocol.xor_decrypt(protocol.xor_encrypt(text)), text)
        self.assertEqual(protocol.xor_encrypt("{")[0], ord("{") ^ 171)
        self.assertEqual(protocol.iot_unframe(protocol.iot_frame({"a": 1})), {"a": 1})
        with self.assertRaises(DriverError):
            protocol.iot_unframe(b"\x00\x00\x00\x09abc")

    def test_klap_hashes_and_proofs(self):
        auth2 = protocol.klap_hash("user@example.com", "pw", 2)
        auth1 = protocol.klap_hash("user@example.com", "pw", 1)
        self.assertEqual((len(auth2), len(auth1)), (32, 16))
        local, remote = bytes(range(16)), bytes(range(16, 32))
        self.assertNotEqual(protocol.klap_device_proof(local, remote, auth2, 2), protocol.klap_our_proof(local, remote, auth2, 2))
        self.assertEqual(protocol.klap_device_proof(local, remote, auth1, 1), protocol.klap_device_proof(local, b"x" * 16, auth1, 1),
                         "v1's device proof does not take the remote seed")

    def test_klap_cipher_both_sides(self):
        auth = protocol.klap_hash("a", "b", 2)
        ours, theirs = protocol.KlapCipher(b"l" * 16, b"r" * 16, auth), protocol.KlapCipher(b"l" * 16, b"r" * 16, auth)
        seq, body = ours.encrypt(b'{"method":"get_device_info"}')
        self.assertEqual(theirs.open_request(seq, body), b'{"method":"get_device_info"}')
        self.assertEqual(ours.decrypt(seq, theirs.seal_answer(seq, b'{"error_code":0}')), b'{"error_code":0}')
        with self.assertRaises(DriverError):
            ours.decrypt(seq + 1, theirs.seal_answer(seq, b"{}"))

    def test_discovery_query_and_answers(self):
        query = protocol.tapo_discovery_query()
        self.assertEqual(query[:4], b"\x02\x00\x00\x01")
        self.assertIn(b"rsa_key", query)
        import struct
        import zlib
        crc = struct.unpack(">I", query[12:16])[0]
        self.assertEqual(zlib.crc32(query[:12] + struct.pack(">I", protocol.TDP_CRC_SEED) + query[16:]) & 0xFFFFFFFF, crc)
        answer = b"\x02\x00\x00\x01" + b"\x00" * 12 + json.dumps({"error_code": 0, "result": {
            "device_type": "SMART.TAPOPLUG", "device_model": "P110(EU)", "mac": "5C-62-8B-11-22-33", "ip": "192.0.2.5",
            "mgt_encrypt_schm": {"encrypt_type": "KLAP", "http_port": 80, "lv": 2}}}).encode()
        found = protocol.parse_discovery(20002, answer)
        self.assertEqual((found["family"], found["mac"], found["model"], found["encrypt"]), ("smart", "5c628b112233", "P110(EU)", "klap"))
        legacy = protocol.xor_encrypt(json.dumps({"system": {"get_sysinfo": {"model": "HS110(EU)", "mac": "50:C7:BF:00:11:22", "alias": "Lamp"}}}))
        found = protocol.parse_discovery(9999, legacy)
        self.assertEqual((found["family"], found["mac"], found["alias"]), ("iot", "50c7bf001122", "Lamp"))
        self.assertIsNone(protocol.parse_discovery(9999, b"junk"))
        self.assertIsNone(protocol.parse_discovery(20002, b"short"))

    def test_colours(self):
        self.assertEqual(protocol.color_of(0, 100), "#ff0000")
        self.assertEqual(protocol.hue_of("#0000ff"), (240, 100))
        self.assertEqual(protocol.color_of(*protocol.hue_of("#00ff00")), "#00ff00")

    def test_the_account_key(self):
        key = protocol.account_key("me@example.com", "pw")
        self.assertEqual(protocol.account_from(key), ("me@example.com", "pw"))
        self.assertIsNone(protocol.account_from("not json"))
        with self.assertRaises(ValueError):
            protocol.account_key("x" * 150, "y" * 60)

    def test_manifest_scans_are_the_drivers_queries(self):
        driver = TapoDriver()
        ports = sorted(rule["udp_scan"]["port"] for rule in driver.manifest["discovery"])
        self.assertEqual(ports, [9999, 20002])
        self.assertEqual(driver.scan_query(20002), protocol.tapo_discovery_query())
        self.assertEqual(driver.scan_query(9999), protocol.kasa_discovery_query())


class RealLinkTest(unittest.TestCase):
    """TapoConnection against MockTapoServer: how it speaks is found out, the account is taken, a session that ran
    out is opened again."""

    def link_to(self, transport, account=ACCOUNT, product=None, given=ACCOUNT):
        server = MockTapoServer(TapoMock(product), transport=transport, account=account)
        self.addCleanup(server.close)
        return server, TapoConnection(server.address, given, timeout=2, kasa_port=server.kasa_port)

    def test_klap_v2(self):
        server, link = self.link_to("klap")
        self.assertEqual(link.smart("get_device_info")["model"], "P110(EU)")
        self.assertEqual((link.transport, link.family, link.used_account), ("klap", "smart", ACCOUNT))
        server.expire()  # the device restarted: the session is refused, opened again once
        self.assertTrue(link.smart("get_device_info")["device_on"] in (True, False))
        self.assertEqual(server.handshakes, 2)

    def test_klap_v1_with_a_kasa_device_speaking_iot(self):
        server, link = self.link_to("klap1", product="Kasa HS110/KP115 smart plug (energy monitoring)")
        answer = link.iot({"system": {"get_sysinfo": {}}})
        self.assertEqual(answer["system"]["get_sysinfo"]["model"], "KP115(EU)")
        self.assertEqual((link.transport, link.family), ("klap", "iot"))

    def test_the_aes_passthrough(self):
        server, link = self.link_to("aes")
        self.assertEqual(link.multi([("get_device_info", None)])["get_device_info"]["model"], "P110(EU)")
        self.assertEqual(link.transport, "aes")

    def test_the_legacy_xor(self):
        server, link = self.link_to("xor", account=None, product="Kasa HS100/HS103/HS105/KP105 smart plug", given=None)
        self.assertEqual(link.iot({"system": {"get_sysinfo": {}}})["system"]["get_sysinfo"]["model"], "HS103(EU)")
        self.assertEqual((link.transport, link.family), ("xor", "iot"))

    def test_a_wrong_account_and_a_default_one(self):
        for transport in ("klap", "aes"):
            with self.subTest(transport=transport):
                _, link = self.link_to(transport, given=("someone@example.com", SECRET))
                with self.assertRaises(DriverError) as caught:
                    link.smart("get_device_info")
                self.assertEqual(caught.exception.code, "auth_failed")
                self.assertTrue(link.available, "it answers: only the account does not fit")
        _, link = self.link_to("klap", account=("test@tp-link.net", "test"), given=None)
        self.assertEqual(link.smart("get_device_info")["type"], "SMART.TAPOPLUG")  # an unbound device: a default account

    def test_nothing_there(self):
        link = TapoConnection("127.0.0.1:1", None, timeout=1, kasa_port=1)
        with self.assertRaises(DriverError) as caught:
            link.smart("get_device_info")
        self.assertEqual(caught.exception.code, "unreachable")

    def test_the_driver_through_the_real_link(self):
        server = MockTapoServer(TapoMock("Tapo P304M power strip (energy monitoring)"), transport="klap")
        self.addCleanup(server.close)
        driver = TapoDriver()
        record = {"id": "d-1", "ip": server.address, "key": protocol.account_key(*ACCOUNT), "address": "x"}
        model = driver.read_state(record)
        self.assertTrue(model.online, model.problem)
        self.assertEqual(model.model, "Tapo P304M power strip (energy monitoring)")
        self.assertEqual([channel.index for channel in model.channels], [1, 2, 3, 4, protocol.DEVICE_CHANNEL])
        before = item(model, 3, "switch").state["on"]
        driver.execute(record, Address("d-1", 3, "switch"), {"set": {"on": not before}})
        self.assertEqual(item(driver.read_state(record), 3, "switch").state["on"], not before)


class EveryModelTest(unittest.TestCase):
    def test_every_simulated_model_reads_and_switches(self):
        for product in MODELS:
            with self.subTest(model=product):
                driver, device, record = on_mock(product)
                model = driver.read_state(record)
                self.assertTrue(model.online, model.problem)
                self.assertEqual(model.model, product, "models.json names what the device reports")
                main = model.channels[0].capabilities[0]
                if main.type == "vacuum":
                    driver.execute(record, Address("d-1", 1, "vacuum"), {"action": "start", "args": {}})
                    self.assertEqual(driver.read_state(record).channels[0].capabilities[0].state["activity"], "cleaning")
                    continue
                if main.type == "camera":
                    driver.execute(record, Address("d-1", 1, "camera"), {"set": {"privacy": True}})
                    self.assertTrue(driver.read_state(record).channels[0].capabilities[0].state["privacy"])
                    continue
                self.assertIn(main.type, ("switch", "light", "binary"))  # a hub's first channel: its siren
                key = "value" if main.type == "binary" else "on"
                before = main.state[key]
                driver.execute(record, Address("d-1", model.channels[0].index, main.type), {"set": {key: not before}})
                self.assertEqual(driver.read_state(record).channels[0].capabilities[0].state[key], not before)
                if device.family == "cam":  # no restart call known for the cam family (the H200)
                    continue
                restart = item(model, protocol.DEVICE_CHANNEL, "button")
                driver.execute(record, Address("d-1", protocol.DEVICE_CHANNEL, "button"), {"action": "press", "args": {}})
                self.assertIsNotNone(restart)

    def test_the_energy_meters(self):
        for product, voltage in (("Tapo P110/P115 smart plug (energy monitoring)", None),
                                 ("Tapo P110M/KP125M smart plug (overload protection)", 230.4),
                                 ("Kasa HS110/KP115 smart plug (energy monitoring)", 229.8)):
            with self.subTest(model=product):
                driver, device, record = on_mock(product)
                model = driver.read_state(record)
                meter = item(model, 1, "power_meter").state
                self.assertGreater(meter["power"], 0)
                self.assertEqual(meter["voltage"], voltage)
                self.assertGreater(item(model, 1, "number", 1).state["value"], 0, "energy today")
                self.assertGreater(item(model, 1, "number", 2).state["value"], 0, "energy this month")
        driver, device, record = on_mock("Kasa HS300 power strip (energy monitoring)")
        model = driver.read_state(record)
        self.assertEqual(len([channel for channel in model.channels if channel.index != protocol.DEVICE_CHANNEL]), 6)
        self.assertIsNotNone(item(model, 1, "power_meter").state["power"])

    def test_the_settings_of_a_smart_plug(self):
        driver, device, record = on_mock("Tapo P110M/KP125M smart plug (overload protection)")
        driver.read_state(record)
        driver.execute(record, Address("d-1", 1, "binary", 1), {"set": {"value": True}})
        driver.execute(record, Address("d-1", 1, "number", 3), {"set": {"value": 30}})
        self.assertEqual((device.outlets[0]["auto_off"], device.outlets[0]["delay"]), (True, 30))
        driver.execute(record, Address("d-1", 1, "number", 5), {"set": {"value": 1800}})
        driver.execute(record, Address("d-1", 1, "binary", 3), {"set": {"value": False}})
        self.assertEqual((device.outlets[0]["protection"], device.outlets[0]["limit"]), (False, 1800))
        driver.execute(record, Address("d-1", protocol.DEVICE_CHANNEL, "binary", 3), {"set": {"value": False}})
        self.assertFalse(device.led)
        driver.execute(record, Address("d-1", protocol.DEVICE_CHANNEL, "binary", 5), {"set": {"value": False}})
        self.assertFalse(device.auto_update)
        device.simulate("overload")
        model = driver.read_state(record)
        self.assertTrue(item(model, 1, "binary", 2).state["value"], "overloaded")
        self.assertFalse(item(model, 1, "switch").state["on"])
        driver, device, record = on_mock("Tapo P100/P105 smart plug")
        driver.read_state(record)
        driver.execute(record, Address("d-1", protocol.DEVICE_CHANNEL, "binary", 4), {"set": {"value": True}})
        self.assertTrue(device.child_lock)

    def test_the_lights(self):
        driver, device, record = on_mock("Tapo L530/L535 colour bulb")
        driver.read_state(record)
        light = Address("d-1", 1, "light")
        driver.execute(record, light, {"set": {"color": "#0000ff"}})
        state = item(driver.read_state(record), 1, "light").state
        self.assertEqual((state["color"], state["color_mode"]), ("#0000ff", "rgb"))
        driver.execute(record, light, {"set": {"color_temp": 4000}})
        state = item(driver.read_state(record), 1, "light").state
        self.assertEqual((state["color_temp"], state["color_mode"]), (4000, "color_temp"))
        driver.live_write(record, light, {"brightness": 35})
        self.assertEqual(device.light["brightness"], 35)
        driver.execute(record, Address("d-1", 1, "enum"), {"set": {"value": "2"}})
        self.assertEqual((device.light["brightness"], device.light["color_temp"]), (100, 4000))
        self.assertEqual(item(driver.read_state(record), 1, "enum").state["value"], "2")
        driver.execute(record, Address("d-1", 1, "number", 1), {"set": {"value": 5}})
        self.assertEqual(device.light["gradual_on"], 5)
        # A light strip's effects.
        driver, device, record = on_mock("Tapo L920/L930 light strip")
        driver.read_state(record)
        driver.execute(record, Address("d-1", 1, "light"), {"set": {"effect": "ocean", "effect_speed": 80}})
        state = item(driver.read_state(record), 1, "light").state
        self.assertEqual((state["effect"], state["effect_speed"]), ("ocean", 80))
        driver.execute(record, Address("d-1", 1, "light"), {"set": {"effect": None}})
        self.assertIsNone(item(driver.read_state(record), 1, "light").state["effect"])
        # One of the app's own effects (TAPO-H2): shown by its name, stopped from here ("steady").
        device.simulate("app_effect")
        model = driver.read_state(record)
        self.assertEqual((item(model, 1, "light").state["effect"], item(model, 1, "text").state["value"]), (None, "Aurora"))
        driver.execute(record, Address("d-1", 1, "light"), {"set": {"effect": None}})
        self.assertIsNone(item(driver.read_state(record), 1, "text").state["value"])
        # A legacy bulb: its transition goes with each change.
        driver, device, record = on_mock("Kasa KL125/KL130 colour bulb")
        driver.read_state(record)
        driver.execute(record, Address("d-1", 1, "number", 3), {"set": {"value": 1.5}})
        driver.execute(record, Address("d-1", 1, "light"), {"set": {"color": "#ff0000"}})
        self.assertEqual((device.light["hue"], device.light["saturation"]), (0, 100))
        self.assertEqual(item(driver.read_state(record), 1, "number", 3).state["value"], 1.5)
        # Dimmer switches.
        for product in ("Kasa HS220 dimmer switch", "Tapo S500D/S505D dimmer switch", "Tapo L510/L520 dimmable bulb"):
            with self.subTest(model=product):
                driver, device, record = on_mock(product)
                driver.read_state(record)
                driver.execute(record, Address("d-1", 1, "light"), {"set": {"brightness": 42}})
                self.assertEqual(item(driver.read_state(record), 1, "light").state["brightness"], 42)
        driver, device, record = on_mock("Kasa HS220 dimmer switch")
        driver.read_state(record)
        driver.execute(record, Address("d-1", 1, "number", 2), {"set": {"value": 3.5}})
        self.assertEqual(device.light["fade_off"], 3500)

    def test_a_strips_sockets_are_their_own_channels(self):
        for product in ("Tapo P300 power strip", "Kasa HS300 power strip (energy monitoring)"):
            with self.subTest(model=product):
                driver, device, record = on_mock(product)
                model = driver.read_state(record)
                others = [item(model, number, "switch").state["on"] for number in (1, 3)]
                before = item(model, 2, "switch").state["on"]
                driver.execute(record, Address("d-1", 2, "switch"), {"set": {"on": not before}})
                model = driver.read_state(record)
                self.assertEqual(item(model, 2, "switch").state["on"], not before)
                self.assertEqual([item(model, number, "switch").state["on"] for number in (1, 3)], others)
                self.assertEqual(model.channels[1].label, "Socket 2")
                self.assertEqual(model.channels[1].name, "Socket 2", "the socket's own name from the device")

    def test_simulated_button_tells_the_change(self):
        driver, device, record = on_mock("Tapo P100/P105 smart plug")
        heard = []
        driver.on_update = heard.append
        before = item(driver.read_state(record), 1, "switch").state["on"]
        device.simulate("button")
        self.assertEqual(heard, ["d-000000000001"])
        self.assertEqual(item(driver.read_state(record), 1, "switch").state["on"], not before)


class HubTest(unittest.TestCase):
    """TAPO-28..35: the H100 hub's siren and its sensors (T110, T100, T300, T310/T315, S200B, KE100) through control_child."""

    product = "Tapo H100 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100)"

    def setUp(self):
        self.driver, self.device, self.record = on_mock(self.product)

    def channel_of(self, model, label):
        return next(channel for channel in model.channels if channel.label == label)

    def value(self, label, kind, instance=1):
        model = self.driver.read_state(self.record)
        channel = self.channel_of(model, label)
        return next(item.state for item in channel.capabilities if item.type == kind and item.instance == instance)

    def test_the_hub_and_its_sensors(self):
        model = self.driver.read_state(self.record)
        self.assertEqual(model.model, self.product)
        labels = [channel.label for channel in model.channels]
        self.assertEqual(sorted(label for label in labels if label), ["button", "climate", "contact", "leak", "motion", "trv"])
        self.assertEqual({channel.name for channel in model.channels if channel.label}, {
            "Front door", "Hallway motion", "Bathroom leak", "Living room climate", "Smart button", "Living room radiator"})
        door = self.channel_of(model, "contact")
        self.assertEqual(door.index, protocol.sensor_channel(self.device.sensors[0]["device_id"]), "the same channel every time")
        for channel in model.channels:
            for capability in channel.capabilities:
                self.driver.catalog.check_instance(capability)
        self.assertEqual(self.value("climate", "sensor:temperature"), {"value": 22.4})
        self.device.simulate("door")
        self.assertEqual(self.value("contact", "sensor:contact"), {"value": True})
        self.device.simulate("motion")
        self.assertEqual(self.value("motion", "sensor:motion"), {"value": True})
        self.device.simulate("leak")  # the hub sounds for it
        self.assertEqual((self.value("leak", "sensor:leak"), self.value("leak", "enum")), ({"value": True}, {"value": "water_leak"}))
        siren = item(self.driver.read_state(self.record), 1, "binary")
        self.assertIs(siren.state["value"], True)
        self.device.simulate("low_battery")
        self.assertEqual(self.value("contact", "sensor:battery_low"), {"value": True})

    def test_a_new_sensor_paired_and_one_removed(self):
        """TAPO-58: "Pair new sensors" makes the hub look (python-kasa's calls on each family); a sensor in pairing mode
        is taken at the next read and becomes a channel; with none, "none_found" once PAIR_SECONDS pass; "Remove from
        the hub" takes one off."""
        model = self.driver.read_state(self.record)
        own = protocol.DEVICE_CHANNEL
        self.assertEqual(item(model, own, "button", 2).options["label"], "Pair new sensors")
        self.assertIsNone(item(model, own, "enum", 2).state["value"], "never paired from here")
        before = len(model.channels)
        self.device.simulate("new_sensor")
        self.driver.execute(self.record, Address(self.record["id"], own, "button", 2), {"action": "press", "args": {}})
        self.assertTrue(self.device.scanning)
        model = self.driver.read_state(self.record)
        self.assertEqual(item(model, own, "enum", 2).state["value"], "added")
        self.assertEqual(len(model.channels), before + 1)
        self.assertIn("Back door", {channel.name for channel in model.channels})
        for channel in model.channels:
            for capability in channel.capabilities:
                self.driver.catalog.check_instance(capability)
        # Nobody in pairing mode: searching until the time is up, then "none_found".
        self.driver.execute(self.record, Address(self.record["id"], own, "button", 2), {"action": "press", "args": {}})
        self.assertEqual(item(self.driver.read_state(self.record), own, "enum", 2).state["value"], "searching")
        self.driver._pairing[self.record["id"]]["until"] = 0
        self.assertEqual(item(self.driver.read_state(self.record), own, "enum", 2).state["value"], "none_found")
        # The motion sensor off the hub.
        motion = self.channel_of(model, "motion")
        remove = item(model, motion.index, "button", 9)
        self.assertEqual((remove.options["label"], remove.options["confirm"]), ("Remove from the hub", True))
        self.driver.execute(self.record, Address(self.record["id"], motion.index, "button", 9), {"action": "press", "args": {}})
        self.assertNotIn("motion", [channel.label for channel in self.driver.read_state(self.record).channels])

    def test_the_last_leak(self):
        """TAPO-60: the T300's last leak (trigger_timestamp) as a local time; a new leak moves it."""
        import time
        self.assertEqual(self.value("leak", "text"), {"value": time.strftime(
            "%Y-%m-%d %H:%M", time.localtime(self.device._sensor("water-leak-sensor")["trigger_timestamp"]))})
        self.device.simulate("leak")
        self.assertEqual(self.value("leak", "text"), {"value": time.strftime("%Y-%m-%d %H:%M")})

    def test_the_siren_its_sound_volume_and_duration(self):
        self.driver.read_state(self.record)
        siren = Address(self.record["id"], 1, "binary")
        self.driver.execute(self.record, siren, {"set": {"value": True}})
        self.assertEqual((self.device.alarm["on"], self.device.alarm["source"]), (True, "local"))
        self.driver.execute(self.record, siren, {"set": {"value": False}})
        self.assertIs(self.device.alarm["on"], False)
        self.driver.execute(self.record, Address(self.record["id"], 1, "enum", 1), {"set": {"value": "doorbell_ring_2"}})
        self.driver.execute(self.record, Address(self.record["id"], 1, "enum", 2), {"set": {"value": "high"}})
        self.driver.execute(self.record, Address(self.record["id"], 1, "number", 1), {"set": {"value": 120}})
        self.assertEqual((self.device.alarm["type"], self.device.alarm["volume"], self.device.alarm["duration"]),
                         ("Doorbell Ring 2", "high", 120))
        with self.assertRaises(DriverError):
            self.driver.execute(self.record, Address(self.record["id"], 1, "enum", 1), {"set": {"value": "not_a_sound"}})

    def test_the_thermometer_in_fahrenheit_is_still_shown_in_celsius(self):
        model = self.driver.read_state(self.record)
        climate = self.channel_of(model, "climate")
        self.driver.execute(self.record, Address(self.record["id"], climate.index, "enum", 1), {"set": {"value": "fahrenheit"}})
        self.assertEqual(self.device.sensors[3]["temp_unit"], "fahrenheit")
        self.assertEqual(self.value("climate", "sensor:temperature"), {"value": 22.4}, "its display only: our °C stays")
        self.assertEqual(self.value("climate", "enum"), {"value": "fahrenheit"})

    def test_the_radiator_valve(self):
        """TAPO-H4: the KE100 (as Home Assistant: heat / off, target within its limits, what it does now, the
        temperature correction, the child lock, its battery)."""
        model = self.driver.read_state(self.record)
        valve = self.channel_of(model, "trv")
        climate = next(item for item in valve.capabilities if item.type == "climate")
        self.assertEqual(climate.state, {"on": True, "mode": "heat", "target_temperature": 21.0, "current_temperature": 19.5})
        self.assertEqual((climate.options["min"], climate.options["max"]), (5, 30))
        self.assertEqual(self.value("trv", "enum"), {"value": "heating"})
        self.assertEqual(self.value("trv", "sensor:battery"), {"value": 86})
        address = Address(self.record["id"], valve.index, "climate")
        self.driver.execute(self.record, address, {"set": {"target_temperature": 19.0}})
        self.assertEqual(self.device.sensors[5]["target_temp"], 19.0)
        self.assertEqual(self.value("trv", "enum"), {"value": "idle"}, "the room is warm enough now")
        self.driver.execute(self.record, address, {"set": {"mode": "off"}})
        self.assertIs(self.device.sensors[5]["frost_protection_on"], True)
        self.assertEqual(self.value("trv", "enum"), {"value": "off"})
        self.driver.execute(self.record, address, {"set": {"on": True}})
        self.assertIs(self.device.sensors[5]["frost_protection_on"], False)
        self.driver.execute(self.record, Address(self.record["id"], valve.index, "number", 1), {"set": {"value": -2}})
        self.driver.execute(self.record, Address(self.record["id"], valve.index, "binary", 1), {"set": {"value": True}})
        self.assertEqual((self.device.sensors[5]["temp_offset"], self.device.sensors[5]["child_protection"]), (-2, True))
        with self.assertRaises(DriverError):
            self.driver.execute(self.record, Address(self.record["id"], valve.index, "number", 1), {"set": {"value": 11}})
        self.device.simulate("calibrate")
        self.assertEqual(self.value("trv", "enum"), {"value": "calibrating"})

    def test_the_buttons_presses_count_from_its_log(self):
        """The first look only notes where its log is; then each new press counts, the newest is the event."""
        self.device.simulate("press:single")  # before the controller looked: no news
        self.assertEqual(self.value("button", "event"), {"event": None, "count": 0, "at": None})
        self.device.simulate("press:double")
        state = self.value("button", "event")
        self.assertEqual((state["event"], state["count"]), ("double_push", 1))
        self.device.simulate("press:rotate")
        self.device.simulate("press:single")
        state = self.value("button", "event")
        self.assertEqual((state["event"], state["count"]), ("single_push", 3))
        self.assertEqual(protocol.button_event({"event": "rotation", "params": {"rotate_deg": -30}}), "rotate_left")


class H200HubTest(HubTest):
    """The H200: the same hub and sensors, on the cam family (HTTPS, controlChild)."""
    product = "Tapo H200 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100)"

    def test_its_siren_volume_has_no_mute_and_it_has_no_restart(self):
        model = self.driver.read_state(self.record)
        volume = next(item for channel in model.channels for item in channel.capabilities
                      if item.type == "enum" and item.options.get("label") == "Siren volume")
        self.assertEqual(volume.options["values"], ["low", "normal", "high"])
        self.driver.execute(self.record, Address("d-1", 1, "enum", 2), {"set": {"value": "low"}})
        self.assertEqual(self.device.alarm["volume"], "low")
        buttons = [item.options.get("label") for channel in model.channels for item in channel.capabilities if item.type == "button"]
        self.assertNotIn("Restart", buttons)

    def test_over_https_with_the_two_step_login(self):
        server = MockTapoServer(TapoMock(self.product), transport="cam")
        self.addCleanup(server.close)
        driver = TapoDriver()
        record = {"id": "d-1", "ip": server.address, "key": protocol.account_key(*ACCOUNT), "address": "x"}
        model = driver.read_state(record)
        self.assertTrue(model.online, model.problem)
        self.assertEqual(model.model, self.product)
        self.assertIn("trv", [channel.label for channel in model.channels])
        driver.execute(record, Address("d-1", 1, "binary"), {"set": {"value": True}})
        self.assertTrue(server.device.alarm["on"])
        valve = next(channel.index for channel in model.channels if channel.label == "trv")
        driver.execute(record, Address("d-1", valve, "climate"), {"set": {"target_temperature": 22.5}})
        self.assertEqual(server.device._sensor("trv")["target_temp"], 22.5)
        server.expire()  # the device restarted: the link logs in again
        self.assertTrue(driver.read_state(record).online)

    def test_a_wrong_password_and_a_blocked_device(self):
        server = MockTapoServer(TapoMock(self.product), transport="cam")
        self.addCleanup(server.close)
        link = TapoConnection(server.address, ("someone@example.com", SECRET), timeout=3, kasa_port=1)
        with self.assertRaises(DriverError) as caught:
            link.cam_multi([("getDeviceInfo", {"device_info": {"name": ["basic_info"]}})])
        self.assertEqual(caught.exception.code, "auth_failed")
        server.blocked = True
        link = TapoConnection(server.address, ACCOUNT, timeout=3, kasa_port=1)
        with self.assertRaises(DriverError) as caught:
            link.cam_multi([("getDeviceInfo", {"device_info": {"name": ["basic_info"]}})])
        self.assertIn("blocks", str(caught.exception))


class VacuumTest(unittest.TestCase):
    """TAPO-42..: the robot vacuums (RV30 Max, RV20 Max Plus)."""
    product = "Tapo RV20 Max Plus robot vacuum (self-emptying, mop)"

    def setUp(self):
        self.driver, self.device, self.record = on_mock(self.product)

    def state(self, kind, instance=1):
        model = self.driver.read_state(self.record)
        return item(model, 1, kind, instance).state

    def do(self, kind, command, instance=1):
        self.driver.execute(self.record, Address("d-1", 1, kind, instance), command)

    def test_it_cleans_pauses_goes_home_and_is_found(self):
        self.assertEqual(self.state("vacuum")["activity"], "docked")
        self.do("vacuum", {"action": "start", "args": {}})
        self.assertEqual(self.state("vacuum")["activity"], "cleaning")
        self.do("vacuum", {"action": "pause", "args": {}})
        self.assertEqual(self.state("vacuum")["activity"], "paused")
        self.do("vacuum", {"action": "start", "args": {}})  # from paused: it goes on (not a new cleaning)
        self.assertEqual(self.state("vacuum")["activity"], "cleaning")
        self.do("vacuum", {"action": "return_home", "args": {}})
        self.assertEqual(self.state("vacuum")["activity"], "returning")
        self.do("vacuum", {"action": "pause", "args": {}})  # on its way home: it stops there
        self.assertEqual(self.state("vacuum")["activity"], "idle")
        self.do("vacuum", {"action": "locate", "args": {}})
        self.assertEqual(self.device.vacuum["located"], 1)
        self.do("vacuum", {"set": {"fan_speed": "turbo"}})
        self.assertEqual((self.state("vacuum")["fan_speed"], self.device.vacuum["suction"]), ("turbo", 3))

    def test_its_settings(self):
        self.do("enum", {"set": {"value": "high"}})
        self.assertEqual(self.device.vacuum["cistern"], 3)
        self.do("enum", {"set": {"value": "off"}}, 2)
        self.assertIs(self.device.vacuum["dust_auto"], False)
        self.do("enum", {"set": {"value": "max"}}, 2)
        self.assertEqual((self.device.vacuum["dust_auto"], self.device.vacuum["dust_mode"]), (True, 3))
        self.do("number", {"set": {"value": 2}})
        self.do("binary", {"set": {"value": False}}, 2)
        self.do("binary", {"set": {"value": True}}, 3)
        self.do("number", {"set": {"value": 35}}, 2)
        self.assertEqual((self.device.vacuum["passes"], self.device.vacuum["carpet"], self.device.vacuum["child_lock"],
                          self.device.vacuum["volume"]), (2, "normal", True, 35))
        self.do("button", {"action": "press", "args": {}})
        self.assertTrue(self.device.vacuum["emptying"])
        with self.assertRaises(DriverError):
            self.do("number", {"set": {"value": 5}})  # at most 3 passes

    def test_its_parts_records_and_errors(self):
        model = self.driver.read_state(self.record)
        labels = {spec.options.get("label"): spec for spec in model.channels[0].capabilities}
        self.assertEqual(labels["Main brush: hours left"].state["value"], 355)
        self.driver.execute(self.record, Address("d-1", 1, "button", labels["Reset: Main brush"].instance),
                            {"action": "press", "args": {}})
        self.assertEqual(self.device.vacuum["parts"]["roll_brush_time"], 0)
        self.assertEqual(labels["Cleanings"].state["value"], 85)
        self.device.simulate("vac_done")
        model = self.driver.read_state(self.record)
        labels = {spec.options.get("label"): spec for spec in model.channels[0].capabilities}
        self.assertEqual((labels["Cleanings"].state["value"], labels["Last cleaning: area"].state["value"]), (86, 42))
        self.device.simulate("vac_stuck")
        self.assertEqual(self.state("vacuum")["activity"], "error")
        self.assertEqual(self.state("vacuum")["error"], "side_brush_stuck")
        for channel in model.channels:
            for capability in channel.capabilities:
                self.driver.catalog.check_instance(capability)

    def test_over_https(self):
        for product, transport in (("Tapo RV30 Max robot vacuum (mop)", "klaps"), (self.product, "ssl")):
            with self.subTest(transport=transport):
                server = MockTapoServer(TapoMock(product), transport=transport)
                self.addCleanup(server.close)
                driver = TapoDriver()
                record = {"id": "d-1", "ip": server.address, "key": protocol.account_key(*ACCOUNT), "address": "x"}
                model = driver.read_state(record)
                self.assertTrue(model.online, model.problem)
                self.assertEqual(model.model, product)
                driver.execute(record, Address("d-1", 1, "vacuum"), {"action": "start", "args": {}})
                self.assertEqual(server.device.vacuum["status"], 1)
                server.expire()
                self.assertTrue(driver.read_state(record).online)
                wrong = TapoConnection(server.address, ("someone@example.com", SECRET), timeout=3, kasa_port=1)
                with self.assertRaises(DriverError) as caught:
                    wrong.smart("get_device_info")
                self.assertEqual(caught.exception.code, "auth_failed")


class OutdoorPlugTest(unittest.TestCase):
    def test_the_p410m_outdoor_plug_with_its_meter(self):
        driver, device, record = on_mock("Tapo P410M outdoor plug (energy monitoring)")
        model = driver.read_state(record)
        self.assertEqual(model.model, "Tapo P410M outdoor plug (energy monitoring)")
        self.assertEqual(item(model, 1, "power_meter").state["power"], 120.5)
        driver.execute(record, Address(record["id"], 1, "switch"), {"set": {"on": False}})
        self.assertIs(device.outlets[0]["on"], False)

    def test_the_p400m_two_sockets_each_with_its_meter(self):
        driver, device, record = on_mock("Tapo P400M outdoor plug, two sockets (energy monitoring)")
        model = driver.read_state(record)
        self.assertEqual(model.model, "Tapo P400M outdoor plug, two sockets (energy monitoring)")
        self.assertIsNotNone(item(model, 2, "power_meter"))
        driver.execute(record, Address(record["id"], 2, "switch"), {"set": {"on": False}})
        self.assertIs(device.outlets[1]["on"], False)
        self.assertIsNot(device.outlets[0]["on"], False)


class PairingTest(unittest.TestCase):
    def test_the_account_is_asked_then_taken_and_remembered(self):
        device = TapoMock("Tapo P110/P115 smart plug (energy monitoring)")
        driver = TapoDriver(connection_factory=lambda target: MockTapoConnection(target, device))
        step = driver.pair_step("confirm_device", {"address": "sim-1", "ip": "sim-1"})
        self.assertEqual((step.kind, step.code), ("error", "auth_failed"))
        step = driver.pair_step("confirm_device", {"ip": "sim-1", "key": protocol.account_key("x@example.com", SECRET)})
        self.assertEqual(step.code, "auth_failed")
        key = protocol.account_key(*ACCOUNT)
        step = driver.pair_step("confirm_device", {"ip": "sim-1", "key": key})
        self.assertEqual(step.kind, "done")
        self.assertEqual((step.data["key"], step.data["model"], step.data["address"]),
                         (key, "Tapo P110/P115 smart plug (energy monitoring)", device.mac.replace("-", "").lower()))
        other = TapoMock("Tapo L530/L535 colour bulb")
        driver._factory = lambda target: MockTapoConnection(target, other)
        step = driver.pair_step("confirm_device", {"ip": "sim-2"})
        self.assertEqual((step.kind, step.data.get("key")), ("done", key), "the account that worked is tried first")

    def test_a_legacy_kasa_needs_no_account(self):
        device = TapoMock("Kasa HS100/HS103/HS105/KP105 smart plug")
        driver = TapoDriver(connection_factory=lambda target: MockTapoConnection(target, device))
        step = driver.pair_step("confirm_device", {"ip": "sim-1"})
        self.assertEqual((step.kind, step.data["key"]), ("done", ""))
        self.assertEqual(driver.pair_step("confirm_device", {"ip": "sim-1", "key": "not json"}).code, "invalid_value")

    def test_a_changed_password(self):
        """The account's password changed: the device says auth_failed; given anew when adding another device, the
        first one takes it too."""
        first, second = TapoMock("Tapo P100/P105 smart plug"), TapoMock("Tapo L530/L535 colour bulb")
        devices = {"sim-1": first, "sim-2": second}
        driver = TapoDriver(connection_factory=lambda target: MockTapoConnection(target, devices[target["ip"]]))
        record = {"id": "d-1", "ip": "sim-1", "address": "sim-1", "key": protocol.account_key(*ACCOUNT)}
        self.assertTrue(driver.read_state(record).online)
        first.simulate("password_changed")
        second.simulate("password_changed")
        model = driver.read_state(record)
        self.assertEqual((model.online, model.problem), (False, "auth_failed"))
        new = protocol.account_key(*first.account)
        self.assertEqual(driver.pair_step("confirm_device", {"ip": "sim-2", "key": new}).kind, "done")
        self.assertTrue(driver.read_state(record).online, "the new password reached the first device too")

    def test_discovery_candidates(self):
        driver = TapoDriver()
        answer = b"\x02" + b"\x00" * 15 + json.dumps({"error_code": 0, "result": {
            "device_type": "SMART.TAPOBULB", "device_model": "L530E(EU)", "mac": "5C-62-8B-11-22-33",
            "mgt_encrypt_schm": {"encrypt_type": "KLAP"}}}).encode()
        candidate = driver.discover({"udp_scan": {"ip": "192.0.2.7", "port": 20002, "data": answer}})
        self.assertEqual(candidate, {"driver": "tapo", "address": "5c628b112233", "ip": "192.0.2.7",
                                     "product": "Tapo L530/L535 colour bulb", "model": "Tapo L530/L535 colour bulb",
                                     "name": "Tapo L530/L535 colour bulb"})
        self.assertIsNone(driver.discover({"udp_scan": {"ip": "192.0.2.7", "port": 9999, "data": b"x"}}))

    def test_diagnostics_hold_no_account(self):
        driver, device, record = on_mock("Tapo P110/P115 smart plug (energy monitoring)")
        driver.read_state(dict(record, key=protocol.account_key("me@example.com", SECRET)))
        report = json.dumps(driver.diagnostics(dict(record, key=protocol.account_key("me@example.com", SECRET))))
        self.assertNotIn(SECRET, report)
        self.assertNotIn("me@example.com", report)


if __name__ == "__main__":
    unittest.main()


class CameraTest(unittest.TestCase):
    """The Tapo cameras (the cam family): privacy (the lens mask), detections, events with pictures, pan/tilt and
    presets, the camera account and the picture cut from its video (PyAV, where it is installed)."""

    def camera(self, product="Tapo C210 pan/tilt camera"):
        from drivers.tapo.mock import CAMERA_ACCOUNT
        driver, device, record = on_mock(product)
        return driver, device, record, CAMERA_ACCOUNT

    def test_without_the_camera_account_no_picture_is_offered(self):
        driver, device, record, _ = self.camera()
        camera = driver.read_state(record).channels[0].capabilities[0]
        self.assertNotIn("snapshot", camera.options["supported"])
        self.assertIn("Camera account", camera.options["note"])
        self.assertEqual(driver.camera_account_status(record), {"given": False, "problem": False})
        with self.assertRaises(DriverError):
            driver.snapshot(record)

    def test_privacy_motion_and_the_detections(self):
        driver, device, record, _ = self.camera()
        driver.execute(record, Address("d-1", 1, "camera"), {"set": {"privacy": True, "motion_detection": False}})
        self.assertTrue(device.cam["privacy"])
        self.assertFalse(device.cam["motion"])
        driver.execute(record, Address("d-1", 1, "binary", 2), {"set": {"value": True}})  # pets
        self.assertTrue(device.cam["detections"]["PetDetection"])
        camera = driver.read_state(record).channels[0].capabilities[0]
        self.assertEqual((camera.state["privacy"], camera.state["motion_detection"]), (True, False))
        device.simulate("cam_privacy")  # switched back in its app
        self.assertFalse(driver.read_state(record).channels[0].capabilities[0].state["privacy"])

    def test_pan_tilt_and_presets(self):
        driver, device, record, _ = self.camera()
        driver.execute(record, Address("d-1", 1, "ptz"), {"action": "move", "args": {"mode": "relative", "pan": 0.1,
                                                                                      "tilt": -0.1, "zoom": 0, "speed": 0.5}})
        self.assertEqual((round(device.cam["pan"], 2), round(device.cam["tilt"], 2)), (0.1, -0.1))
        driver.execute(record, Address("d-1", 1, "ptz"), {"action": "save_preset", "args": {"name": "Door"}})
        ptz = item(driver.read_state(record), 1, "ptz")
        self.assertIn("Door", ptz.options["preset_titles"].values())
        driver.execute(record, Address("d-1", 1, "ptz"), {"action": "goto_preset", "args": {"preset": "2"}})
        self.assertEqual(device.cam["pan"], 0.5)
        driver.execute(record, Address("d-1", 1, "ptz"), {"action": "delete_preset", "args": {"preset": "1"}})
        self.assertNotIn("1", item(driver.read_state(record), 1, "ptz").options["presets"])

    def test_the_pan_and_tilt_step(self):
        """TAPO-59: the step of one arrow (as Home Assistant's pan_step / tilt_step, 30° and 10° by default) is kept by
        the controller and told to the UI as the ptz's "steps"; one arrow then turns the camera that far."""
        driver, device, record, _ = self.camera()
        model = driver.read_state(record)
        ptz = item(model, 1, "ptz")
        self.assertEqual(ptz.options["steps"], {"pan": round(30 / protocol.CAMERA_STEP, 4), "tilt": round(10 / protocol.CAMERA_STEP, 4)})
        self.assertEqual((item(model, 1, "number", 20).state["value"], item(model, 1, "number", 21).state["value"]), (30, 10))
        driver.catalog.check_instance(ptz)
        driver.execute(record, Address("d-1", 1, "number", 20), {"set": {"value": 45}})
        ptz = item(driver.read_state(record), 1, "ptz")
        self.assertEqual(ptz.options["steps"]["pan"], 0.25)
        moves = []
        device_do = device._camera_do
        device._camera_do = lambda payload: moves.append(payload["motor"]["move"]) or device_do(payload)
        driver.execute(record, Address("d-1", 1, "ptz"), {"action": "move", "args": {
            "mode": "relative", "pan": ptz.options["steps"]["pan"], "tilt": 0, "zoom": 0, "speed": 0.5}})
        self.assertEqual(moves[-1], {"x_coord": "45", "y_coord": "0"}, "one arrow: 45°")
        with self.assertRaises(DriverError):
            driver.execute(record, Address("d-1", 1, "number", 21), {"set": {"value": 91}})

    def test_the_siren_and_the_battery(self):
        driver, device, record, _ = self.camera("Tapo C425 battery camera (siren)")
        model = driver.read_state(record)
        self.assertEqual(item(model, 1, "sensor:battery").state["value"], 87)
        self.assertIsNone(item(model, 1, "ptz"))
        driver.execute(record, Address("d-1", 2, "binary"), {"set": {"value": True}})
        self.assertTrue(device.alarm["on"])

    @unittest.skipUnless(frames.available(), "PyAV is not installed here")
    def test_the_picture_events_and_the_account(self):
        driver, device, record, account = self.camera()
        with self.assertRaises(DriverError) as refused:
            driver.set_camera_account(record, account[0], "wrong")
        self.assertEqual(refused.exception.code, "auth_failed")
        driver.set_camera_account(record, *account)
        self.assertIn("snapshot", driver.read_state(record).channels[0].capabilities[0].options["supported"])
        data, kind = driver.snapshot(record, width=160)
        self.assertEqual((data[:2].hex(), kind), ("ffd8", "image/jpeg"))
        device.simulate("cam_motion")
        event = item(driver.read_state(record), 1, "event").state
        self.assertEqual((event["event"], event["count"]), ("motion", 1))
        self.assertEqual([picture["event"] for picture in driver.event_pictures(record)], ["motion"])
        self.assertEqual(driver.stream_source(record)["username"], account[0])
        device.simulate("camera_password_changed")
        with self.assertRaises(DriverError):
            driver.snapshot(record)
        self.assertTrue(driver.camera_account_status(record)["problem"])

