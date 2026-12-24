"""Gree air conditioners (drivers/gree): the protocol, pairing and control over the real UDP link with the mock unit
(both encryptions), and the capability layer."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.gree import connection, protocol  # noqa: E402
from drivers.gree.driver import GreeDriver  # noqa: E402
from drivers.gree.mock import KEY, MAC, MockGreeServer  # noqa: E402


class GreeProtocolTest(unittest.TestCase):
    def test_both_encryptions_and_a_wrong_key(self):
        for gcm in (False, True):
            envelope = protocol.wrap(MAC, KEY, {"t": "status", "cols": ["Pow"]}, gcm)
            self.assertEqual("tag" in envelope, gcm)
            self.assertEqual(protocol.unwrap(KEY, envelope)["cols"], ["Pow"])
            with self.assertRaises(ValueError):
                protocol.unwrap("0000000000000000", envelope)

    def test_state_and_commands(self):
        self.assertEqual(protocol.climate_state({"Pow": 0, "Mod": 4, "SetTem": 22, "WdSpd": 2, "TemSen": 61})["mode"], "off")
        self.assertEqual(protocol.climate_state({"Pow": 1, "Mod": 2, "SetTem": 22, "WdSpd": 0, "TemSen": 23}),
                         {"on": True, "mode": "dry", "target_temperature": 22, "current_temperature": 23, "fan_mode": "auto",
                          "swing_mode": None, "swing_horizontal_mode": None, "preset_mode": None, "display_light": None,
                          "quiet": None, "fresh_air": None, "xfan": None, "ionizer": None},
                         "no louvre, preset or switch columns: the unit has none")
        # The presets: one at a time, read in Home Assistant's order; the switches (Quiet is 2 when on).
        self.assertEqual(protocol.climate_state({"Tur": 1, "SvSt": 0, "StHt": 0})["preset_mode"], "boost")
        self.assertEqual(protocol.climate_state({"Tur": 1, "StHt": 1})["preset_mode"], "away")
        self.assertEqual(protocol.climate_state({"Tur": 0, "SwhSlp": 0})["preset_mode"], "none")
        self.assertEqual(protocol.climate_command({"preset_mode": "sleep"}),
                         {"SvSt": 0, "StHt": 0, "Tur": 0, "SwhSlp": 1, "SlpMod": 1})
        self.assertEqual(protocol.climate_command({"preset_mode": "none"}),
                         {"SvSt": 0, "StHt": 0, "Tur": 0, "SwhSlp": 0, "SlpMod": 0})
        self.assertEqual(protocol.climate_command({"quiet": True, "display_light": False, "xfan": True}),
                         {"Quiet": 2, "Lig": 0, "Blo": 1})
        switches = protocol.climate_state({"Quiet": 1, "Lig": 1, "Air": 0, "Blo": 0, "Health": 1})
        self.assertEqual([switches[name] for name in ("quiet", "display_light", "fresh_air", "xfan", "ionizer")],
                         [True, True, False, False, True])
        louvres = protocol.climate_state({"Pow": 1, "Mod": 1, "SwUpDn": 9, "SwingLfRig": 4})
        self.assertEqual((louvres["swing_mode"], louvres["swing_horizontal_mode"]), ("swing_middle", "center"))
        self.assertEqual(protocol.climate_state({"SwUpDn": 40})["swing_mode"], "default", "another firmware's position")
        self.assertEqual(protocol.climate_command({"swing_mode": "full_swing", "swing_horizontal_mode": "right"}),
                         {"SwUpDn": 1, "SwingLfRig": 6})
        self.assertEqual(protocol.climate_state({"SwUpDn": 7})["swing_mode"], "swing_upper", "7-11: swinging top..bottom")
        self.assertEqual(len(protocol.VERTICAL_SWING), 12)
        self.assertEqual(len(protocol.HORIZONTAL_SWING), 7)
        self.assertEqual(protocol.climate_command({"mode": "off"}), {"Pow": 0})
        self.assertEqual(protocol.climate_command({"on": True}), {"Pow": 1}, "on again in the unit's own last mode")
        # Always in °C; the unit's display unit (TemUn) is left as it is (GREE-18).
        self.assertEqual(protocol.climate_command({"target_temperature": 35}), {"SetTem": 30})
        self.assertEqual(protocol.climate_command({"fan_mode": "medium_high"}), {"WdSpd": 4})


class GreeOverUdpTest(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        for name, value in (("TIMEOUT", 0.4), ("RETRIES", 1)):
            patch = mock.patch.object(connection, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_unit(self, gcm):
        server = MockGreeServer(gcm=gcm, on=False, room=27.0)
        self.addCleanup(server.close)
        driver = GreeDriver()
        step = driver.pair_step("address", {"ip": server.address})
        self.assertEqual((step.kind, step.data["address"], step.data["key"], step.data["gcm"]), ("done", MAC, KEY, gcm))
        device = {"id": "d-gree", "name": "Living room AC", "address": step.data["address"], "ip": server.address,
                  "key": step.data["key"], "gcm": step.data["gcm"]}
        return server, driver, device

    def test_paired_read_and_switched_on_both_firmwares(self):
        for gcm in (False, True):
            with self.subTest(gcm=gcm):
                server, driver, device = self.run_unit(gcm)
                model = driver.read_state(device)
                state = model.channels[0].capabilities[0].state
                self.assertTrue(model.online)
                self.assertEqual((state["mode"], state["current_temperature"]), ("off", 27))
                address = Address("d-gree", 1, "climate")
                driver.execute(device, address, {"set": {"mode": "cool", "target_temperature": 22, "fan_mode": "medium"}})
                self.assertEqual({key: server.device.columns[key] for key in ("Pow", "Mod", "SetTem", "WdSpd")},
                                 {"Pow": 1, "Mod": 1, "SetTem": 22, "WdSpd": 3})
                state = driver.read_state(device).channels[0].capabilities[0].state
                self.assertEqual((state["mode"], state["target_temperature"], state["fan_mode"]), ("cool", 22, "medium"))
                driver.execute(device, address, {"set": {"mode": "off"}})
                self.assertEqual(server.device.columns["Pow"], 0)
                with self.assertRaises(DriverError):
                    driver.execute(device, address, {"set": {"target_temperature": 40}})  # out of 16-30
                with self.assertRaises(DriverError):
                    driver.execute(device, address, {"set": {"mode": "turbo"}})

    def test_a_new_key_unreachable_and_diagnostics(self):
        server, driver, device = self.run_unit(False)
        stale = driver.read_state(dict(device, id="d-stale", key="0000000000000000"))
        self.assertEqual((stale.online, stale.problem), (False, "unreachable"), "the unit does not answer a wrong key")
        gone = driver.read_state(dict(device, id="d-gone", ip="127.0.0.1:1"))
        self.assertEqual((gone.online, gone.problem), (False, "unreachable"))
        unpaired = driver.read_state(dict(device, id="d-new", key=""))
        self.assertEqual(unpaired.problem, "not_paired")
        driver.read_state(device)
        report = json.dumps(driver.diagnostics(device))
        self.assertNotIn(KEY, report)
        self.assertIn('"Pow"', report)
        self.assertEqual(driver.pair_step("address", {"ip": "127.0.0.1:1"}).code, "unreachable")

    def test_find_on_the_network(self):
        server = MockGreeServer(gcm=True)
        self.addCleanup(server.close)
        found = connection.scan((server.address,), seconds=1)
        self.assertEqual([(unit["mac"], unit["ip"], unit["gcm"], unit["name"]) for unit in found],
                         [(MAC, server.address, True, "Living room AC")])

    def test_found_by_the_shared_discovery(self):
        from drivers._core.discovery import DiscoveryService
        server = MockGreeServer(gcm=False)
        self.addCleanup(server.close)
        driver = GreeDriver()
        self.assertEqual(driver.manifest["discovery"], [{"udp_scan": {"port": 7000, "message": '{"t":"scan"}'}}])
        found = []
        DiscoveryService([driver], found.append).scan_udp(seconds=0.5, target=server.address)
        self.assertEqual(found, [{"driver": "gree", "address": MAC, "ip": server.address, "name": "Living room AC",
                                  "model": "Pular", "product": "Gree air conditioner (Pular)"}])
        self.assertIsNone(driver.discover({"udp_scan": {"ip": "10.0.0.9", "port": 7000, "data": b"not json"}}))
        self.assertIsNone(driver.discover({"mdns": {}}))
        on_port = driver.discover({"udp_scan": {"ip": "10.0.0.9", "port": 7000, "data": json.dumps(
            protocol.wrap("", protocol.generic_key(False), {"t": "dev", "mac": MAC}, False)).encode()}})
        self.assertEqual(on_port["ip"], "10.0.0.9", "the usual port is left out of the address")
        factory = driver.discover({"udp_scan": {"ip": "10.0.0.9", "port": 7000, "data": json.dumps(protocol.wrap(
            "", protocol.generic_key(False), {"t": "dev", "mac": MAC, "name": "a1b2c3d4", "model": "gree"}, False)).encode()}})
        self.assertEqual((factory["name"], factory["model"], factory["product"]), (None, None, "Gree air conditioner"),
                         "a real unit's factory name and model (as two units answered) say nothing")

    def test_the_louvres_through_the_driver(self):
        server, driver, device = self.run_unit(True)
        address = Address("d-gree", 1, "climate")
        driver.execute(device, address, {"set": {"swing_mode": "fixed_lower", "swing_horizontal_mode": "full_swing"}})
        self.assertEqual((server.device.columns["SwUpDn"], server.device.columns["SwingLfRig"]), (6, 1))
        state = driver.read_state(device).channels[0].capabilities[0].state
        self.assertEqual((state["swing_mode"], state["swing_horizontal_mode"]), ("fixed_lower", "full_swing"))
        # The presets and the switches, over the real envelopes.
        driver.execute(device, address, {"set": {"preset_mode": "away", "quiet": True, "display_light": False,
                                                 "fresh_air": True, "xfan": True, "ionizer": True}})
        columns = server.device.columns
        self.assertEqual([columns[name] for name in ("StHt", "SvSt", "Tur", "SwhSlp", "Quiet", "Lig", "Air", "Blo", "Health")],
                         [1, 0, 0, 0, 2, 0, 1, 1, 1])
        state = driver.read_state(device).channels[0].capabilities[0].state
        self.assertEqual((state["preset_mode"], state["quiet"], state["display_light"], state["ionizer"]), ("away", True, False, True))
        driver.execute(device, address, {"set": {"preset_mode": "boost"}})
        self.assertEqual((columns["StHt"], columns["Tur"]), (0, 1), "one preset at a time")
        with self.assertRaises(DriverError):
            driver.execute(device, address, {"set": {"preset_mode": "party"}})
        with self.assertRaises(DriverError):
            driver.execute(device, address, {"set": {"swing_mode": "sideways"}})

    def test_the_display_unit_is_its_own_and_kept(self):
        """GREE-18: the unit's display in °C or °F is a setting of its own; a target (always °C in the protocol) leaves
        it as it is."""
        server, driver, device = self.run_unit(False)
        unit = Address("d-gree", 1, "enum", 1)
        items = lambda: {item.type: item for item in driver.read_state(device).channels[0].capabilities}  # noqa: E731
        self.assertEqual(items()["enum"].state["value"], "celsius")
        driver.execute(device, unit, {"set": {"value": "fahrenheit"}})
        self.assertEqual(server.device.columns["TemUn"], 1)
        driver.execute(device, Address("d-gree", 1, "climate"), {"set": {"target_temperature": 23}})
        self.assertEqual((server.device.columns["SetTem"], server.device.columns["TemUn"]), (23, 1), "its display stays °F")
        self.assertEqual(items()["enum"].state["value"], "fahrenheit")
        with self.assertRaises(DriverError):
            driver.execute(device, unit, {"set": {"value": "kelvin"}})


if __name__ == "__main__":
    unittest.main()
