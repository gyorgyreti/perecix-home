"""The Fronius driver: the Solar API answers and SunSpec registers (protocol), the real link (HTTP and Modbus TCP to
the mock's local server), and the driver on its mock for every model: the readings, the limits written over Modbus,
the battery's conflict check, the auto revert, a sleeping inverter, a firmware update's 0, Modbus switched off,
pairing and diagnostics."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers._core.mock import MockConnection  # noqa: E402
from drivers._core.schema import capability_from  # noqa: E402
from drivers.fronius import protocol  # noqa: E402
from drivers.fronius.connection import FroniusConnection, split_address  # noqa: E402
from drivers.fronius.driver import FroniusDriver  # noqa: E402
from drivers.fronius.mock import DATAMANAGER, GEN24, GEN24_PLUS, MockFronius, MockFroniusServer  # noqa: E402

MODELS = [model["name"] for model in json.loads((Path(__file__).resolve().parents[1] / "drivers/fronius/models.json")
                                                .read_text(encoding="utf-8"))["models"]]


class ProtocolTest(unittest.TestCase):
    def test_answers_and_status_codes(self):
        self.assertEqual(protocol.answer(protocol.encode({"Data": {"a": 1}})), {"a": 1})
        self.assertEqual(protocol.answer(protocol.encode({"LoggerInfo": {"b": 2}})), {"LoggerInfo": {"b": 2}})
        with self.assertRaises(protocol.ApiError) as caught:
            protocol.answer(protocol.encode({"Data": {}}, 12, "device not available"))
        self.assertEqual(caught.exception.code, 12)
        for junk in (b"<html>", b"[]", b'{"Head": {}}', b"\xff"):
            with self.assertRaises(ValueError):
                protocol.answer(junk)
        self.assertEqual(protocol.api_version(b'{"APIVersion": 1, "BaseURL": "/solar_api/v1/"}'), 1)
        with self.assertRaises(ValueError):
            protocol.api_version(b'{"APIVersion": 0}')

    def test_power_flow_signs(self):
        """P_Grid > 0 is import, P_Akku > 0 discharge, P_Load < 0 consumption (the spec's signs)."""
        found = protocol.readings_power_flow({"Site": {"P_PV": 4000, "P_Grid": -1500, "P_Load": -2000, "P_Akku": -500,
                                                       "Mode": "bidirectional", "E_Day": 1000, "rel_Autonomy": 100},
                                              "Inverters": {"1": {"SOC": 55.5, "Battery_Mode": "normal"}}})
        self.assertEqual((found["grid_import"], found["grid_export"]), (0, 1500))
        self.assertEqual(found["load_consumed"], 2000)
        self.assertEqual((found["battery_charge"], found["battery_discharge"]), (500, 0))
        self.assertEqual(found["meter_mode"], "bidirectional")
        self.assertEqual(found["soc"], 55.5)

    def test_inverter_errors_and_a_zero_total(self):
        found = protocol.readings_inverter({"PAC": {"Value": 100, "Unit": "W"}, "TOTAL_ENERGY": {"Value": 0},
                                            "DeviceStatus": {"StatusCode": 7, "ErrorCode": 102}})
        self.assertNotIn("energy_total", found, "a Gen24 reads 0 while it updates: left out")
        self.assertEqual(found["status"], "running")
        self.assertEqual(found["error"], "ac_voltage_too_high")
        self.assertEqual(protocol.ERROR_TITLES[found["error"]], "AC voltage too high")
        self.assertEqual(protocol.readings_inverter({"DeviceStatus": {"ErrorCode": 99999}})["error"], "unknown_error")
        self.assertEqual(protocol.meter_location(300), "subload")

    def test_sunspec_round_trip(self):
        values = {"WMaxLimPct": 5000, "WMaxLimPct_SF": -2, "WMaxLim_Ena": 1, "WMaxLimPct_RvrtTms": 3600}
        decoded = protocol.decode_model(123, protocol.encode_model(123, values))
        self.assertEqual({key: decoded[key] for key in values}, values)
        self.assertIsNone(decoded["OutPFSet"], "a field not given is 'not implemented'")
        modules = [{"ID": 1, "IDStr": "String 1", "DCA": 433, "DCV": 6100, "DCW": 2600, "DCWH": 11505607},
                   {"ID": 2, "IDStr": "String 2", "DCA": 433, "DCV": 6200, "DCW": 2600, "DCWH": 1}]
        mppt = protocol.decode_model(160, protocol.encode_model(160, {"DCA_SF": -2, "DCV_SF": -1, "DCW_SF": 0, "DCWH_SF": 0},
                                                                modules))
        self.assertEqual([module["DCW"] for module in mppt["modules"]], [2600, 2600])
        found = protocol.readings_modbus({160: mppt})
        self.assertEqual((found["mppt_1_voltage"], found["mppt_1_current"]), (610.0, 4.33))
        self.assertEqual(protocol.scaled(-2000, -2), -20.0)
        self.assertEqual(protocol.unscaled(-20, -2), -2000)

    def test_modbus_frames_and_exceptions(self):
        table = {40000 + n: n for n in range(10)}
        reply = protocol.answer_pdu(protocol.read_pdu(40002, 3), table)
        self.assertEqual(protocol.registers(reply), [2, 3, 4])
        protocol.written(protocol.answer_pdu(protocol.write_pdu(40001, [7]), table))
        self.assertEqual(table[40001], 7)
        with self.assertRaises(protocol.ModbusError):
            protocol.registers(protocol.answer_pdu(protocol.read_pdu(50000, 1), table))
        with self.assertRaises(protocol.ModbusError):
            protocol.written(protocol.answer_pdu(protocol.write_pdu(40001, [1]), table, writable=lambda address: False))
        self.assertEqual(protocol.unframe(protocol.frame(9, 1, b"\x03\x00")), (9, 1, b"\x03\x00"))
        with self.assertRaises(ValueError):
            protocol.unframe(b"\x00\x01\x00\x01\x00\x09\x01\x03")


class ConnectionTest(unittest.TestCase):
    def test_addresses(self):
        self.assertEqual(split_address("192.0.2.20"), ("192.0.2.20", 502))
        self.assertEqual(split_address(" inverter.local:1502 "), ("inverter.local", 1502))
        self.assertEqual(split_address("[fe80::1]:503"), ("fe80::1", 503))
        with self.assertRaises(DriverError):
            split_address("192.0.2.20:x")

    def test_the_real_link_to_the_mock(self):
        server = MockFroniusServer(MockFronius(GEN24_PLUS))
        self.addCleanup(server.close)
        link = FroniusConnection("127.0.0.1:%d" % server.modbus_port, timeout=3, http_port=server.http_port)
        self.addCleanup(link.close)
        link.connect()
        self.assertTrue(link.available)
        flow = protocol.answer(link.request(protocol.http(protocol.POWER_FLOW)))
        self.assertEqual(flow["Site"]["P_PV"], 5200)
        with self.assertRaises(DriverError) as caught:  # a Gen24 has no logger: HTTP 404
            link.request(protocol.http(protocol.LOGGER_INFO))
        self.assertEqual(caught.exception.code, "unsupported")
        mark = protocol.registers(link.request({"modbus": 1, "pdu": protocol.read_pdu(protocol.SUNSPEC_START, 2)}))
        self.assertEqual(tuple(mark), protocol.SUNSPEC_MARK)
        server.device.simulate("modbus_off")
        with self.assertRaises(protocol.ModbusError):
            protocol.registers(link.request({"modbus": 1, "pdu": protocol.read_pdu(protocol.SUNSPEC_START, 2)}))

        # The whole driver on the real link.
        driver = FroniusDriver(connection_factory=lambda address: FroniusConnection(
            address, timeout=3, http_port=server.http_port))
        server.device.simulate("modbus_on")
        state = driver.read_state({"id": "f-real", "address": "127.0.0.1:%d" % server.modbus_port, "product": GEN24_PLUS})
        self.assertTrue(state.online)
        self.assertEqual(sorted(channel.index for channel in state.channels), [1, 2, 3, 5])
        driver.forget("f-real")

    def test_closed_ports_and_silence(self):
        import socket
        spare = socket.socket()
        spare.bind(("127.0.0.1", 0))
        port = spare.getsockname()[1]
        spare.close()
        link = FroniusConnection("127.0.0.1:%d" % port, timeout=1, http_port=port)
        with self.assertRaises(DriverError) as caught:
            link.connect()
        self.assertEqual(caught.exception.code, "unreachable")
        with self.assertRaises(DriverError) as caught:
            link.request({"modbus": 1, "pdu": protocol.read_pdu(40000, 2)})
        self.assertEqual(caught.exception.code, "unsupported", "a refused Modbus port: Modbus TCP is off")
        silent = socket.socket()
        silent.bind(("127.0.0.1", 0))
        silent.listen(1)
        self.addCleanup(silent.close)
        link = FroniusConnection("127.0.0.1", timeout=0.5, http_port=silent.getsockname()[1])
        with self.assertRaises(DriverError) as caught:
            link.connect()
        self.assertEqual(caught.exception.code, "timeout")


def record(model, device_id="f1"):
    return {"id": device_id, "address": "192.0.2.20", "product": model}


class DriverTest(unittest.TestCase):
    def make(self, model):
        device = MockFronius(model)
        driver = FroniusDriver(connection_factory=lambda address: MockConnection(device))
        return device, driver, record(model)

    def where(self, driver, device, label, channel=None):
        """The address of the capability with this label (on this channel; the first one otherwise)."""
        for spec in driver._layout(driver.model_for(device), driver._systems.get(device["id"])):
            for raw in spec["capabilities"]:
                if raw.get("label") == label and channel in (None, spec["channel"]):
                    item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                    return Address(device["id"], spec["channel"], item.type, item.instance)
        raise AssertionError("no %r" % label)

    def value(self, driver, device, label, channel=None):
        item = driver.read_state(device).capability(self.where(driver, device, label, channel))
        return None if item is None else item.state.get("value", item.state)

    def set(self, driver, device, label, value, channel=None):
        return driver.execute(device, self.where(driver, device, label, channel), {"set": {"value": value}})

    def test_every_model_reads_its_parts(self):
        channels = {GEN24: [1, 2, 5], GEN24_PLUS: [1, 2, 3, 5], DATAMANAGER: [1, 2, 4, 5, 6]}
        for model in MODELS:
            with self.subTest(model=model):
                _, driver, device = self.make(model)
                state = driver.read_state(device)
                self.assertTrue(state.online)
                self.assertEqual(state.model, model)
                self.assertEqual([channel.index for channel in state.channels], channels[model])
                self.assertEqual(self.value(driver, device, "House consumption"), 1300)
                self.assertEqual(self.value(driver, device, "Status", 5), "running")
                self.assertEqual(self.value(driver, device, "Meter model"), "Smart Meter TS 65A-3")

    def test_a_datamanager_has_two_inverters_and_an_ohmpilot(self):
        mock, driver, device = self.make(DATAMANAGER)
        state = driver.read_state(device)
        labels = {channel.index: (channel.name, channel.label) for channel in state.channels}
        self.assertEqual(labels[6], ("Inverter 2", "Inverter {n}".replace("{n}", "2")))
        self.assertIsNone(labels[1][0], "the system's channel has no heading of its own")
        self.assertEqual(state.firmware, "3.28.1-3")
        self.assertEqual(self.value(driver, device, "Currency"), "EUR")
        self.assertEqual(self.value(driver, device, "Ohmpilot state"), "up_and_running")
        mock.simulate("night")
        self.assertEqual(self.value(driver, device, "Status", 6), "sleeping", "asleep behind a Datamanager: status 12")
        self.assertTrue(driver.read_state(device).online)

    def test_the_ac_limit_caps_the_inverter(self):
        mock, driver, device = self.make(GEN24)
        self.assertEqual(self.value(driver, device, "Power limit reference (100%)"), 8000)
        self.set(driver, device, "AC power limit", 50)
        self.assertEqual(mock.controls["WMaxLim_Ena"], 0, "a value alone does not switch the limit on")
        self.set(driver, device, "AC power limiting", True)
        self.assertEqual(self.value(driver, device, "AC power limit"), 50.0)
        self.assertTrue(self.value(driver, device, "AC power limiting"))
        driver.read_state(device)
        self.assertEqual(mock.flow["pv"], 4000)
        self.set(driver, device, "AC power limit", 25)  # the limit is on: the new value is enabled again
        self.assertEqual(mock.controls["WMaxLim_Ena"], 1)
        self.assertEqual(mock.flow["pv"], 2000)
        self.set(driver, device, "AC power limiting", False)
        driver.read_state(device)
        self.assertEqual(mock.flow["pv"], 5200)

    def test_battery_limits_reserve_and_grid_charging(self):
        mock, driver, device = self.make(GEN24_PLUS)
        self.set(driver, device, "Charge power limit", 20)
        self.set(driver, device, "Charge power limiting", True)
        self.assertEqual(mock.storage["StorCtl_Mod"], protocol.STORAGE_CHARGE_LIMIT)
        self.assertEqual(self.value(driver, device, "Charging"), 1024)
        self.set(driver, device, "Discharge power limit", -30)
        with self.assertRaises(DriverError) as caught:  # −30% + 20% < 0 with both limits on: refused
            self.set(driver, device, "Discharge power limiting", True)
        self.assertEqual(caught.exception.code, "invalid_value")
        self.set(driver, device, "Discharge power limit", 0)
        self.set(driver, device, "Discharge power limiting", True)
        self.assertEqual(mock.storage["StorCtl_Mod"], 3)
        self.set(driver, device, "Minimum reserve", 30)
        self.assertEqual(mock.storage["MinRsvPct"], 3000)
        self.set(driver, device, "Charging from the grid", True)
        self.assertEqual(mock.storage["ChaGriSet"], 1)
        self.assertTrue(self.value(driver, device, "Charging from the grid"))
        with self.assertRaises(DriverError):
            self.set(driver, device, "Minimum reserve", 150)

    def test_auto_revert_and_the_heartbeat(self):
        mock, driver, device = self.make(GEN24_PLUS)
        now = [1000.0]
        driver.clock = lambda: now[0]
        self.set(driver, device, "Revert the limits if Perecix Home stops", True)
        self.assertEqual((mock.controls["WMaxLimPct_RvrtTms"], mock.storage["InOutWRte_RvrtTms"]), (3600, 3600))
        self.set(driver, device, "AC power limiting", True)
        self.assertEqual(mock.controls["WMaxLimPct_RvrtTms"], 3600, "a write keeps the revert time")
        mock.controls["WMaxLim_Ena"] = 0  # as if the hour had passed on the inverter
        now[0] += protocol.HEARTBEAT_SECONDS - 1
        driver.read_state(device)
        self.assertEqual(mock.controls["WMaxLim_Ena"], 0, "not yet")
        mock.controls["WMaxLim_Ena"] = 1
        driver.read_state(device)
        mock.controls["WMaxLim_Ena"] = 0
        now[0] += 2
        driver.read_state(device)
        self.assertEqual(mock.controls["WMaxLim_Ena"], 0, "the heartbeat writes what it read: off stays off")
        self.set(driver, device, "Revert the limits if Perecix Home stops", False)
        self.assertEqual(mock.controls["WMaxLimPct_RvrtTms"], 0)

    def test_the_heartbeat_rewrites_active_limits(self):
        mock, driver, device = self.make(GEN24)
        now = [0.0]
        driver.clock = lambda: now[0]
        self.set(driver, device, "Revert the limits if Perecix Home stops", True)
        self.set(driver, device, "AC power limiting", True)
        written = []
        link = driver._links[device["id"]]
        original = link.request
        link.request = lambda message: (written.append(message) if message.get("pdu", b"\0")[:1] == b"\x10" else None) or original(message)
        now[0] += protocol.HEARTBEAT_SECONDS + 1
        driver.read_state(device)
        self.assertTrue(written, "the active limit is written again after 15 minutes")

    def test_a_firmware_update_keeps_the_totals(self):
        mock, driver, device = self.make(GEN24)
        driver.read_state(device)
        total = driver._systems[device["id"]].inverters[1]["energy_total"]
        mock.simulate("update")
        driver.read_state(device)
        self.assertEqual(driver._systems[device["id"]].inverters[1]["energy_total"], total)

    def test_fault_and_modbus_off(self):
        mock, driver, device = self.make(GEN24)
        mock.simulate("fault")
        self.assertEqual(self.value(driver, device, "Error code", 5), 102)
        mock.simulate("fault_cleared")
        self.assertEqual(self.value(driver, device, "Error code", 5), 0)
        mock.simulate("modbus_off")
        self.assertIsNone(self.value(driver, device, "AC power limit"), "no Modbus: the limits are not offered")
        self.assertTrue(driver.read_state(device).online, "the Solar API still reads")
        with self.assertRaises(DriverError) as caught:
            driver.execute(device, Address("f1", 5, "number", 1), {"set": {"value": 50}})
        self.assertEqual(caught.exception.code, "unsupported")
        mock.simulate("modbus_on")
        self.assertEqual(self.value(driver, device, "AC power limit"), 100.0)

    def test_outage_and_an_unreachable_system(self):
        mock, driver, device = self.make(GEN24_PLUS)
        mock.simulate("outage")
        self.assertTrue(self.value(driver, device, "Backup mode"))
        offline = FroniusDriver(connection_factory=lambda address: MockConnection(MockFronius(GEN24), offline=True))
        state = offline.read_state(record(GEN24, "f2"))
        self.assertFalse(state.online)
        self.assertEqual(state.problem, "unreachable")

    def test_only_the_limits_can_be_set(self):
        _, driver, device = self.make(GEN24)
        driver.read_state(device)
        with self.assertRaises(DriverError):
            driver.execute(device, self.where(driver, device, "House consumption"), {"set": {"value": 1}})

    def test_pairing_tells_the_system(self):
        for model in MODELS:
            with self.subTest(model=model):
                driver = FroniusDriver(connection_factory=lambda address, model=model: MockConnection(MockFronius(model)))
                step = driver.pair_step("confirm_device", {"address": " 192.0.2.20 "})
                self.assertEqual(step.kind, "done")
                self.assertEqual(step.data["model"], model)
                self.assertEqual(step.data["address"], "192.0.2.20")
                self.assertEqual(step.data["inverters"], 2 if model == DATAMANAGER else 1)
        driver = FroniusDriver(connection_factory=lambda address: MockConnection(MockFronius(GEN24), offline=True))
        self.assertEqual(driver.pair_step("confirm_device", {"address": "192.0.2.20"}).code, "unreachable")
        self.assertEqual(driver.pair_step("confirm_device", {"address": ""}).code, "invalid_value")
        self.assertEqual(driver.pair_step("other", {}).code, "unsupported")

    def test_discovered_by_its_network_card(self):
        driver = FroniusDriver()
        found = driver.discover({"dhcp": {"ip": "192.0.2.20", "mac": "00:03:AC:01:02:03"}})
        self.assertEqual(found["address"], "192.0.2.20")
        self.assertIsNone(driver.discover({"dhcp": {}}))

    def test_diagnostics(self):
        _, driver, device = self.make(DATAMANAGER)
        driver.read_state(device)
        found = driver.diagnostics(device)
        self.assertEqual(set(found["inverters"]), {"1", "2"})
        self.assertIn("1", found["sunspec_models"])
        self.assertNotIn("UniqueID", json.dumps(found["inverter_info"]))
        self.assertTrue(all("unique_id" not in info for info in found["inverter_info"]))


if __name__ == "__main__":
    unittest.main()
