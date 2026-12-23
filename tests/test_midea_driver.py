"""Midea air conditioners and dehumidifiers: the protocol, the real link (V2 and V3) against a local server, the cloud
key against a local cloud, and the driver on its mock for both models, every feature."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.midea import protocol  # noqa: E402
from drivers.midea.connection import MideaConnection, ask_discovery  # noqa: E402
from drivers.midea.driver import MideaDriver  # noqa: E402
from drivers.midea.mock import ACCOUNT, MockMideaCloud, MockMideaConnection, MockMideaDevice, MockMideaServer  # noqa: E402

ACCOUNT_KEY = json.dumps(ACCOUNT)


def item(model, type_, instance=1):
    return next(entry for entry in model.channels[0].capabilities if entry.type == type_ and entry.instance == instance)


def labelled(model, label):
    return next(entry for entry in model.channels[0].capabilities if entry.options.get("label") == label)


class ProtocolTest(unittest.TestCase):
    def test_crc_and_frame(self):
        self.assertEqual(protocol.crc8(b"123456789"), 0xA1)  # CRC-8/MAXIM check value
        data = protocol.frame(protocol.AC, protocol.QUERY, b"\x41\x81\x00")
        self.assertEqual(data[0], 0xAA)
        self.assertEqual(protocol.read_frame(data), (protocol.AC, protocol.QUERY, b"\x41\x81\x00"))
        broken = bytearray(data)
        broken[-1] ^= 1
        with self.assertRaises(ValueError):
            protocol.read_frame(bytes(broken))

    def test_packets_and_the_v3_envelope(self):
        frame = protocol.ac_query()
        packet = protocol.packet(0x1234, frame)
        self.assertEqual(protocol.packet_length(packet[:6]), len(packet))
        self.assertEqual(protocol.read_packet(packet), frame)
        key = bytes(range(32))
        envelope = protocol.envelope(key, packet, request_id=7)
        self.assertEqual(protocol.packet_length(envelope[:6]), len(envelope))
        self.assertEqual(protocol.open_envelope(key, envelope), (protocol.ENCRYPTED_REQUEST, packet))
        with self.assertRaises(ValueError):
            protocol.open_envelope(bytes(32), envelope)

    def test_the_handshake_gives_both_sides_the_same_session_key(self):
        key, session = bytes(range(100, 132)), bytes(range(32))
        self.assertEqual(protocol.handshake_answer(key, protocol.make_handshake_answer(key, session)), session)
        with self.assertRaises(ValueError):
            protocol.handshake_answer(bytes(32), protocol.make_handshake_answer(key, session))

    def test_discovery(self):
        for version in (2, 3):
            found = protocol.read_discovery(protocol.discovery_answer(0xA1B2C3D4E5, "192.0.2.40", protocol.A1, version))
            self.assertEqual((found["id"], found["ip"], found["kind"], found["version"]), (0xA1B2C3D4E5, "192.0.2.40", "a1", version))
        with self.assertRaises(ValueError):
            protocol.read_discovery(b"hello")

    def test_the_stored_key_fits_a_record(self):
        text = protocol.key_text(3, "ac", 0xFFFFFFFFFFFF, bytes(range(64)), bytes(range(32)))
        self.assertLessEqual(len(text), 200)
        self.assertEqual(protocol.read_key(text), (3, "ac", 0xFFFFFFFFFFFF, bytes(range(64)), bytes(range(32))))
        self.assertEqual(protocol.read_key(protocol.key_text(2, "a1", 42)), (2, "a1", 42, b"", b""))
        for wrong in (ACCOUNT_KEY, "3:ac:1:", "9:ac:1:", "3:zz:1:AA==", None):
            self.assertIsNone(protocol.read_key(wrong))

    def test_an_ac_set_says_what_was_asked(self):
        for target in (16.0, 17.0, 20.5, 30.0, 31.0):
            state = {"power": True, "mode": "heat", "target_temperature": target, "fan_speed": 60, "swing_vertical": True,
                     "eco": True, "aux_mode": "aux_only", "comfort": True, "freeze_protection": True, "target_humidity": 45}
            asked = protocol.read_ac_set(protocol.read_frame(protocol.ac_set(state))[2])
            for key in state:
                self.assertEqual(asked[key], state[key], (target, key))
            read = protocol.parse_ac(protocol.ac_state_answer(state))
            self.assertEqual(read["target_temperature"], target)
            self.assertEqual((read["mode"], read["fan_speed"], read["aux_mode"], read["eco"]), ("heat", 60, "aux_only", True))

    def test_the_state_answer(self):
        state = {"power": True, "mode": "cool", "target_temperature": 22.5, "fan_speed": 102, "indoor_temperature": 25.5,
                 "outdoor_temperature": -3.5, "display": False, "filter_alert": True, "error_code": 7}
        read = protocol.parse_ac(protocol.ac_state_answer(state))
        self.assertEqual((read["indoor_temperature"], read["outdoor_temperature"]), (25.5, -3.5))
        self.assertEqual((read["display"], read["filter_alert"], read["error_code"]), (False, True, 7))

    def test_capabilities_and_properties(self):
        caps = {"heat": True, "swing_horizontal": True, "fan_custom": True, "eco": True, "angle_vertical": True,
                "rate_select": 5, "min_temperature": 17, "max_temperature": 30, "half_degrees": True, "out_silent": True}
        read = protocol.parse_ac(protocol.capabilities_answer(caps))["capabilities"]
        for key, value in caps.items():
            self.assertEqual(read[key], value, key)
        self.assertTrue(read["fan_silent"] and read["fan_auto"])
        values = {"angle_vertical": 50, "breeze": 3, "out_silent": True, "fresh_air": 60, "cascade": 2, "self_clean": True}
        self.assertEqual(protocol.parse_ac(protocol.properties_answer(values)), values)

    def test_energy_in_bcd_and_in_binary(self):
        self.assertEqual(protocol.energy(bytes([0x00, 0x01, 0x52, 0x37])), 152.37)
        self.assertEqual(protocol.power(bytes([0x00, 0x85, 0x00])), 850.0)
        self.assertEqual(protocol.energy(bytes([0x00, 0x00, 0x05, 0xFA])), 153.0)  # not BCD: binary, 0.1 kWh
        groups = protocol.parse_ac(protocol.group_answer(4, {"total_energy": 12.5, "current_energy": 0.3, "realtime_power": 640.5}))
        self.assertEqual(groups, {"total_energy": 12.5, "current_energy": 0.3, "realtime_power": 640.5})

    def test_a_dehumidifier_set_and_answer(self):
        state = {"power": True, "mode": "continuous", "fan_speed": "high", "target_humidity": 45, "child_lock": True,
                 "anion": True, "pump": True, "swing": True, "water_level_set": 75}
        asked = protocol.read_a1_set(protocol.read_frame(protocol.a1_set(state))[2])
        for key in state:
            self.assertEqual(asked[key], state[key], key)
        read = protocol.parse_a1(protocol.a1_state_answer(dict(state, tank=40, current_humidity=60, current_temperature=22.5)))
        for key in state:
            self.assertEqual(read[key], state[key], key)
        self.assertEqual((read["tank"], read["current_humidity"], read["current_temperature"]), (40, 60, 22.5))


class LinkTest(unittest.TestCase):
    def serve(self, **options):
        server = MockMideaServer(**options)
        self.addCleanup(server.close)
        return server

    def test_v3_handshake_and_requests(self):
        server = self.serve()
        unit = server.device
        found = ask_discovery(server.address)
        self.assertEqual((found["id"], found["kind"], found["version"]), (unit.device_id, "ac", 3))
        link = MideaConnection(server.address, unit.device_id, 3, unit.token, unit.key, timeout=2)
        self.addCleanup(link.close)
        _, _, body = protocol.read_frame(link.request(protocol.ac_query())[0])
        self.assertEqual(protocol.parse_ac(body)["target_temperature"], 24.0)
        link.request(protocol.ac_set(dict(unit.state, power=True)))
        self.assertTrue(unit.state["power"])
        self.assertEqual(server.handshakes, 1, "one session for many requests")

    def test_a_wrong_key_is_refused(self):
        server = self.serve()
        link = MideaConnection(server.address, server.device.device_id, 3, bytes(64), bytes(32), timeout=2)
        with self.assertRaises(DriverError) as caught:
            link.request(protocol.ac_query())
        self.assertEqual(caught.exception.code, "auth_failed")

    def test_v2_needs_no_key_and_a_dehumidifier_answers(self):
        server = self.serve(kind="a1", version=2)
        self.assertEqual(ask_discovery(server.address)["version"], 2)
        link = MideaConnection(server.address, server.device.device_id, 2, timeout=2)
        self.addCleanup(link.close)
        _, _, body = protocol.read_frame(link.request(protocol.a1_query())[0])
        self.assertEqual(protocol.parse_a1(body)["target_humidity"], 50)

    def test_nothing_listening_is_unreachable(self):
        with self.assertRaises(DriverError) as caught:
            MideaConnection("127.0.0.1:1", 1, 2, timeout=1).request(protocol.ac_query())
        self.assertEqual(caught.exception.code, "unreachable")

    def test_the_cloud_gives_the_units_key_to_its_own_account_only(self):
        unit = MockMideaDevice()
        cloud = MockMideaCloud([unit])
        self.addCleanup(cloud.close)
        link = MideaConnection("127.0.0.1:1", 0, cloud_url=cloud.url)
        self.assertEqual(link.fetch_token(ACCOUNT, unit.device_id), (unit.token, unit.key))
        for account, device_id in ((dict(ACCOUNT, password="wrong"), unit.device_id), (ACCOUNT, 99)):
            with self.assertRaises(DriverError) as caught:
                link.fetch_token(account, device_id)
            self.assertEqual(caught.exception.code, "auth_failed")
        self.assertTrue(all(headers.get("sign") for _, _, headers in cloud.requests), "every request is signed")


class DriverTest(unittest.TestCase):
    def setUp(self):
        self.ac = MockMideaDevice()
        self.a1 = MockMideaDevice(kind="a1", device_id=0x0000A1A1A1A1)
        units = {"ac": self.ac, "a1": self.a1}
        self.driver = MideaDriver(connection_factory=lambda target: MockMideaConnection(
            target, units["a1" if "dehumidifier" in str(target.get("product") or target.get("address")) else "ac"]))
        self.ac_record = {"id": "d-ac", "address": str(self.ac.device_id), "ip": "192.0.2.40", "product": "Midea air conditioner",
                          "key": protocol.key_text(3, "ac", self.ac.device_id, self.ac.token, self.ac.key)}
        self.a1_record = {"id": "d-a1", "address": "dehumidifier", "ip": "192.0.2.41", "product": "Midea dehumidifier",
                          "key": protocol.key_text(3, "a1", self.a1.device_id, self.a1.token, self.a1.key)}

    def set(self, record, type_, values, instance=1):
        return self.driver.execute(record, Address(record["id"], 1, type_, instance), {"set": values})

    def test_an_air_conditioner_has_every_feature_its_capabilities_tell(self):
        model = self.driver.read_state(self.ac_record)
        self.assertTrue(model.online)
        climate = item(model, "climate")
        self.assertEqual(climate.options["step"], 0.5)
        self.assertIn("fixed_lower", climate.options["swing_modes"])
        self.assertIn("ieco", climate.options["preset_modes"])
        self.assertEqual(climate.state["current_temperature"], 27.0)
        labels = {entry.options.get("label") for entry in model.channels[0].capabilities}
        for label in ("Outdoor temperature", "Breeze", "Power limit", "Fresh air", "Compressor frequency", "Defrosting",
                      "Vertical louvre angle", "Target humidity (dry mode)", "Fan speed"):
            self.assertIn(label, labels)
        self.assertEqual(item(model, "power_meter").state["energy"], 152.37)
        self.assertEqual(item(model, "sensor:humidity").state["value"], 48)

    def test_a_basic_unit_shows_only_what_it_has(self):
        self.ac.caps = {"cool": True, "heat": True}
        model = self.driver.read_state(self.ac_record)
        labels = {entry.options.get("label") for entry in model.channels[0].capabilities}
        self.assertNotIn("Breeze", labels)
        self.assertNotIn("Power limit", labels)
        climate = item(model, "climate")
        self.assertEqual(climate.options["swing_horizontal_modes"], [])
        self.assertEqual(climate.options["preset_modes"], ["none", "sleep", "comfort"])
        self.assertEqual(climate.options["modes"], ["off", "cool", "heat", "fan_only"])

    def test_the_climate_commands(self):
        self.driver.read_state(self.ac_record)
        self.set(self.ac_record, "climate", {"mode": "heat", "target_temperature": 22.5, "fan_mode": "medium"})
        self.assertEqual((self.ac.state["power"], self.ac.state["mode"], self.ac.state["target_temperature"],
                          self.ac.state["fan_speed"]), (True, "heat", 22.5, 60))
        self.set(self.ac_record, "climate", {"swing_mode": "fixed_lower", "swing_horizontal_mode": "full_swing"})
        self.assertEqual((self.ac.properties["angle_vertical"], self.ac.state["swing_vertical"],
                          self.ac.state["swing_horizontal"]), (100, False, True))
        self.set(self.ac_record, "climate", {"preset_mode": "boost"})
        self.assertTrue(self.ac.state["turbo"])
        self.set(self.ac_record, "climate", {"preset_mode": "ieco"})
        self.assertFalse(self.ac.state["turbo"])
        self.assertTrue(self.ac.properties["ieco"])
        self.set(self.ac_record, "climate", {"display_light": False, "ionizer": True})
        self.assertEqual((self.ac.state["display"], self.ac.state["purifier"]), (False, True))
        climate = item(self.driver.read_state(self.ac_record), "climate")
        self.assertEqual((climate.state["swing_mode"], climate.state["swing_horizontal_mode"], climate.state["preset_mode"],
                          climate.state["display_light"]), ("fixed_lower", "full_swing", "ieco", False))
        self.set(self.ac_record, "climate", {"mode": "off"})
        self.assertFalse(self.ac.state["power"])

    def test_the_settings(self):
        model = self.driver.read_state(self.ac_record)

        def set_label(label, value):
            entry = labelled(model, label)
            self.set(self.ac_record, entry.type, {"value": value}, entry.instance)

        set_label("Breeze", "breezeless")
        set_label("Power limit", "level_3")
        set_label("Fresh air", "high")
        set_label("Cascade airflow", "down")
        set_label("Outdoor unit silent", True)
        set_label("Target humidity (dry mode)", 42)
        set_label("Fan speed", 37)
        set_label("Auxiliary heating", "aux_heat")
        set_label("Follow-me room temperature", 21.5)
        set_label("Prompt tone", False)
        self.assertEqual((self.ac.properties["breeze"], self.ac.properties["rate_select"], self.ac.properties["fresh_air"],
                          self.ac.properties["cascade"], self.ac.properties["out_silent"]), (4, 40, 80, 2, True))
        self.assertEqual((self.ac.state["target_humidity"], self.ac.state["fan_speed"], self.ac.state["aux_mode"],
                          self.ac.state["follow_me_temperature"]), (42, 37, "aux_heat", 21.5))
        model = self.driver.read_state(self.ac_record)
        self.assertEqual(labelled(model, "Breeze").state["value"], "breezeless")
        self.assertEqual(labelled(model, "Power limit").state["value"], "level_3")
        self.assertFalse(labelled(model, "Prompt tone").state["value"])
        self.assertEqual(item(model, "climate").state["fan_mode"], "medium_low", "a custom speed: the nearest step")

    def test_the_filter_reminder_is_reset_with_the_button(self):
        self.ac.simulate("filter_dirty")
        model = self.driver.read_state(self.ac_record)
        self.assertTrue(labelled(model, "Filter needs cleaning").state["value"])
        self.driver.execute(self.ac_record, Address("d-ac", 1, "button", 1), {"action": "press", "args": {}})
        self.assertFalse(self.ac.state["filter_alert"])

    def test_a_dehumidifier(self):
        model = self.driver.read_state(self.a1_record)
        self.assertEqual(labelled(model, "Target humidity").state["value"], 50)
        self.assertEqual(labelled(model, "Water level setting").state["value"], "75")
        self.assertIn("Pump", {entry.options.get("label") for entry in model.channels[0].capabilities})
        self.set(self.a1_record, "switch", {"on": True})
        for label, value in (("Target humidity", 45), ("Mode", "clothes_dry"), ("Fan speed", "high"), ("Child lock", True),
                             ("Ioniser", True), ("Swing", True), ("Pump", True), ("Water level setting", "100")):
            entry = labelled(model, label)
            self.set(self.a1_record, entry.type, {"value": value}, entry.instance)
        self.assertEqual((self.a1.state["power"], self.a1.state["target_humidity"], self.a1.state["mode"],
                          self.a1.state["fan_speed"], self.a1.state["child_lock"], self.a1.state["water_level_set"]),
                         (True, 45, "clothes_dry", "high", True, 100))
        self.a1.simulate("tank_full")
        model = self.driver.read_state(self.a1_record)
        self.assertTrue(labelled(model, "Water tank full").state["value"])

    def test_an_unreachable_unit(self):
        self.driver = MideaDriver(connection_factory=lambda target: MockMideaConnection(target, self.ac, offline=True))
        model = self.driver.read_state(self.ac_record)
        self.assertFalse(model.online)
        self.assertEqual(model.problem, "unreachable")

    def test_adding_a_v3_unit_needs_its_account_once(self):
        data = {"address": "x", "ip": "192.0.2.40"}
        self.assertEqual(self.driver.pair_step("confirm_device", data).code, "auth_failed")
        wrong = self.driver.pair_step("confirm_device", dict(data, key=json.dumps(dict(ACCOUNT, password="no"))))
        self.assertEqual(wrong.code, "auth_failed")
        done = self.driver.pair_step("confirm_device", dict(data, key=ACCOUNT_KEY))
        self.assertEqual(done.kind, "done")
        self.assertEqual(done.data["model"], "Midea air conditioner")
        self.assertEqual(protocol.read_key(done.data["key"])[2:], (self.ac.device_id, self.ac.token, self.ac.key))
        self.assertEqual(self.driver.pair_step("confirm_device", data).kind, "done", "the account is remembered for the next")

    def test_adding_a_v2_unit_needs_nothing(self):
        self.ac.version = 2
        done = self.driver.pair_step("confirm_device", {"address": "x", "ip": "192.0.2.40"})
        self.assertEqual((done.kind, done.data["key"]), ("done", "2:ac:%d:" % self.ac.device_id))

    def test_adding_through_the_real_link_and_cloud(self):
        server = MockMideaServer()
        cloud = MockMideaCloud([server.device])
        self.addCleanup(server.close)
        self.addCleanup(cloud.close)

        def real(target):
            parsed = protocol.read_key(target.get("key"))
            if parsed:
                return MideaConnection(target["ip"], parsed[2], parsed[0], parsed[3], parsed[4], timeout=2, cloud_url=cloud.url)
            return MideaConnection(target["ip"], 0, timeout=2, cloud_url=cloud.url)

        driver = MideaDriver(connection_factory=real)
        done = driver.pair_step("confirm_device", {"address": "x", "ip": server.address, "key": ACCOUNT_KEY})
        self.assertEqual(done.kind, "done", done)
        record = {"id": "d-real", "address": "x", "ip": server.address, "product": done.data["model"], "key": done.data["key"]}
        self.assertTrue(driver.read_state(record).online)
        driver.forget("d-real")

    def test_found_on_the_network(self):
        answer = protocol.discovery_answer(0x123456, "192.0.2.50", protocol.AC)
        found = self.driver.discover({"udp_scan": {"ip": "192.0.2.50", "port": 6445, "data": list(answer)}})
        self.assertEqual((found["address"], found["product"]), (str(0x123456), "Midea air conditioner"))
        self.assertIsNone(self.driver.discover({"udp_scan": {"ip": "192.0.2.50", "port": 6445, "data": [1, 2, 3]}}))
        self.assertEqual(MideaDriver.scan_query(6445), protocol.DISCOVERY)

    def test_diagnostics_hold_no_secret(self):
        self.driver.read_state(self.ac_record)
        report = json.dumps(self.driver.diagnostics(self.ac_record))
        self.assertNotIn(self.ac_record["key"], report)
        self.assertNotIn(self.ac.token.hex(), report)
        self.assertNotIn(protocol.key_text(3, "ac", self.ac.device_id, self.ac.token, self.ac.key).split(":")[3], report)


if __name__ == "__main__":
    unittest.main()
