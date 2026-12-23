"""The Ecowitt driver against a simulated GW2000 answering the real local HTTP API pages."""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core.address import Address  # noqa: E402
from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.ecowitt import protocol  # noqa: E402
from drivers.ecowitt.driver import EcowittDriver  # noqa: E402
from drivers.ecowitt.mock import FIXTURE, MockEcowitt  # noqa: E402


def values(model):
    return {(channel.index, item.type): item.state["value"] for channel in model.channels for item in channel.capabilities}


class EcowittProtocolTest(unittest.TestCase):
    def test_values_with_or_without_their_unit(self):
        metric = {"temperature": "0", "pressure": "0", "wind": "0", "rain": "0", "light": "1"}
        self.assertEqual(protocol.convert("temperature", "21.4", metric), 21.4)
        self.assertEqual(protocol.convert("temperature", "70.7", {"temperature": "1"}), 21.5)
        self.assertEqual(protocol.convert("wind", "2.5", metric), 9.0)  # m/s by the setting
        self.assertEqual(protocol.convert("wind", "10.0 mph", metric), 16.1)  # its own unit wins
        self.assertEqual(protocol.convert("wind", "4", {"wind": "5"}), 20.0)  # Beaufort 4
        self.assertEqual(protocol.convert("pressure", "29.92 inHg", metric), 1013.2)
        self.assertEqual(protocol.convert("pressure", "760", {"pressure": "2"}), 1013.2)
        self.assertEqual(protocol.convert("rain_rate", "0.10 in/Hr", metric), 2.5)
        self.assertEqual(protocol.convert("rain_rate", "0.2", {"rain": "1"}), 5.1)
        self.assertEqual(protocol.convert("solar", "18.1", {"light": "0"}), 142.9)  # Klux
        self.assertEqual(protocol.convert("humidity", "48%", metric), 48.0)
        for missing in ("--", "", "--.-", None, "n/a"):
            self.assertIsNone(protocol.convert("temperature", missing, metric))

    def test_ids_are_matched_without_case_and_numbers_too(self):
        live = {"common_list": [{"id": "0XA1", "val": "1"}, {"id": "3", "val": "12.0"}]}
        self.assertEqual(protocol.reading(live, {"list": "common_list", "id": "0xa1", "kind": "uv"}, {}), 1.0)
        self.assertEqual(protocol.reading(live, {"list": "common_list", "id": "3", "kind": "temperature"}, {}), 12.0)
        self.assertIsNone(protocol.reading(live, {"list": "rain", "id": "0x0E", "kind": "rain_rate"}, {}))

    def test_identity(self):
        self.assertTrue(protocol.valid_mac("34:94:54:1A:2B:3C"))
        self.assertFalse(protocol.valid_mac("34:94:54"))
        self.assertEqual(protocol.device_id("34:94:54:1A:2B:3C"), "3494541a2b3c")
        self.assertEqual(protocol.firmware({"version": "Version: GW2000A_V3.1.4"}), "GW2000A_V3.1.4")


class EcowittDriverTest(unittest.TestCase):
    def setUp(self):
        self.gateway = MockEcowitt(drift=False)
        self.driver = EcowittDriver()
        self.device = {"id": "d-station", "ip": self.gateway.address}

    def tearDown(self):
        self.gateway.close()

    def test_outdoor_and_indoor_channels_in_catalogue_units(self):
        model = self.driver.read_state(self.device)
        self.assertEqual(([channel.label for channel in model.channels][:2], model.online), (["outdoor", "indoor"], True))
        found = values(model)
        self.assertEqual(found[(1, "sensor:temperature")], 11.6)
        self.assertEqual(found[(1, "sensor:wind_speed")], 9.4)
        self.assertEqual(found[(1, "sensor:pressure")], 1013.2)
        self.assertEqual(found[(1, "sensor:precipitation")], 1.2)
        self.assertEqual(found[(2, "sensor:temperature")], 22.8)
        for channel in model.channels:
            for item in channel.capabilities:
                default_catalog().check_instance(item)

    def test_home_assistants_other_readings(self):
        """B1 (ECO-05…26): dew point, feels-like and apparent temperature, VPD, the day's strongest gust, illuminance,
        every rain total, the absolute pressure; the piezo gauge (raining now, its totals); leaf wetness; the PM2.5 and
        CO2 sensors' 24-hour averages, AQI, PM1, PM4; the last lightning's time."""
        model = self.driver.read_state(self.device)
        by = {(channel.index, item.type, item.instance): item.state["value"] for channel in model.channels
              for item in channel.capabilities}
        self.assertEqual([by[(1, "number", n)] for n in range(1, 13)],
                         [5.5, 11.6, 10.9, 0.45, 25.2, 0.0, 1.6, 4.8, 31.0, 402.6, 1210.4, 1002.5])
        self.assertEqual(by[(1, "sensor:illuminance", 1)], round(143.2 * 126.7))
        self.assertEqual((by[(3, "enum", 1)], by[(3, "sensor:precipitation", 1)], by[(3, "number", 6)]), ("dry", 1.0, 1104.8))
        self.assertEqual(by[(71, "sensor:leaf_wetness", 1)], 12)
        self.assertEqual((by[(41, "number", 1)], by[(41, "number", 2)]), (9.5, 33))
        self.assertEqual([by[(61, "number", n)] for n in (3, 4, 5, 1, 6)], [4.0, 7.0, 580, 6.5, 10.0])
        self.assertRegex(by[(62, "text", 1)], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
        for channel in model.channels:
            for item in channel.capabilities:
                default_catalog().check_instance(item)

    def test_a_sensor_the_gateway_does_not_send_is_left_out(self):
        fixture = copy.deepcopy(FIXTURE)
        fixture["livedata"]["common_list"] = [item for item in fixture["livedata"]["common_list"] if item["id"] != "0x17"]
        fixture["livedata"]["rain"] = []
        bare = MockEcowitt(fixture=fixture, drift=False)
        try:
            found = values(self.driver.read_state({"id": "d-bare", "ip": bare.address}))
        finally:
            bare.close()
        self.assertNotIn((1, "sensor:uv_index"), found)
        self.assertNotIn((1, "sensor:rainfall"), found)
        self.assertIn((1, "sensor:temperature"), found)

    def test_imperial_settings_come_out_metric(self):
        fixture = copy.deepcopy(FIXTURE)
        fixture["units"] = {"temperature": "1", "pressure": "1", "wind": "4", "rain": "1", "light": "1"}
        fixture["livedata"]["common_list"][0]["val"] = "52.9"
        fixture["livedata"]["common_list"][4]["val"] = "5.8"  # 0x0B, mph by the setting
        fixture["livedata"]["wh25"][0]["rel"] = "29.92"
        imperial = MockEcowitt(fixture=fixture, drift=False)
        try:
            found = values(self.driver.read_state({"id": "d-imperial", "ip": imperial.address}))
        finally:
            imperial.close()
        self.assertEqual((found[(1, "sensor:temperature")], found[(1, "sensor:wind_speed")],
                          found[(1, "sensor:pressure")]), (11.6, 9.3, 1013.2))

    def test_channel_sensors_are_channels_of_their_own(self):
        model = self.driver.read_state(self.device)
        by_label = {channel.label: channel for channel in model.channels}
        self.assertTrue({"th:1", "th:2", "soil:1", "pm25:1", "leak:1", "co2", "lightning"} <= set(by_label))
        self.assertEqual(by_label["th:1"].name, "Hálószoba")
        self.assertIsNone(by_label["th:2"].name, "no name of its own: the UI names it by its label")
        found = values(model)
        self.assertEqual((found[(11, "sensor:temperature")], found[(11, "sensor:humidity")]), (20.4, 52.0))
        self.assertEqual(found[(31, "sensor:soil_moisture")], 34.0)
        self.assertIs(found[(51, "sensor:leak")], False)
        self.assertEqual((found[(61, "sensor:co2")], found[(62, "sensor:lightning_distance")]), (612.0, 14.0))
        for channel in model.channels:
            for item in channel.capabilities:
                default_catalog().check_instance(item)

    def test_batteries_and_signals_go_to_their_sensors(self):
        model = self.driver.read_state(self.device)
        diagnostic = {(channel.label, item.type): item.state["value"] for channel in model.channels
                      for item in channel.capabilities if item.category == "diagnostic"}
        self.assertEqual(diagnostic[("outdoor", "sensor:battery")], 100.0)
        self.assertEqual(diagnostic[("outdoor", "sensor:signal")], -62.0)
        self.assertIs(diagnostic[("indoor", "sensor:battery_low")], False)
        self.assertIs(diagnostic[("th:2", "sensor:battery_low")], True, "a WN31 tells only ok / low")
        self.assertEqual(diagnostic[("soil:1", "sensor:battery")], 80.0)
        self.assertNotIn(("co2", "sensor:battery"), diagnostic, "6 = on mains power: no battery")
        self.assertEqual(diagnostic[("co2", "sensor:signal")], -55.0)
        self.assertEqual(diagnostic[("lightning", "sensor:battery")], 60.0, "page 2 of get_sensors_info is read too")
        self.assertFalse(any(label == "th:3" for label, _ in diagnostic), "an unpaired slot (FFFFFFFF) is left out")

    def test_pairing_by_address(self):
        step = self.driver.pair_step("address", {"ip": self.gateway.address})
        self.assertEqual((step.kind, step.data["address"], step.data["firmware"]), ("done", "3494541a2b3c", "GW2000A_V3.1.4"))
        self.assertEqual(self.driver.pair_step("address", {"ip": "127.0.0.1:1"}).code, "unreachable")
        self.assertEqual(self.driver.pair_step("address", {}).code, "invalid_value")
        self.assertEqual(self.driver.pair_step("code", {"ip": self.gateway.address}).code, "invalid_value")

    def test_offline_gateway_and_no_commands(self):
        self.gateway.close()
        model = self.driver.read_state(self.device)
        self.assertEqual((model.online, model.problem), (False, "unreachable"))
        with self.assertRaises(DriverError):
            self.driver.execute(self.device, Address("d-station", 1, "sensor:temperature"), {"set": {"value": 1}})

    def test_diagnostics_tell_what_the_gateway_sends(self):
        self.driver.read_state(self.device)
        report = self.driver.diagnostics(self.device)
        self.assertEqual(report["lists"], ["ch_aisle", "ch_leaf", "ch_leak", "ch_pm25", "ch_soil", "co2", "common_list",
                                           "lightning", "piezoRain", "rain", "wh25"])
        self.assertIn("0x0B", report["common_ids"])
        self.assertEqual(report["units"]["wind"], "1")


if __name__ == "__main__":
    unittest.main()
