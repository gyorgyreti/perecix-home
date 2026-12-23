"""The GoodWe driver: the frames (Modbus RTU in AA55, Modbus TCP, the ES family's AA55 protocol), the register
tables, the eco groups and discovery (protocol); the real link (UDP and TCP to the mock's local server, a silent
inverter); and the driver on its mock for every model: the readings, the export limit, the operation modes, the
depth of discharge, the clock, three lost reads before offline, the energies kept overnight, pairing and
diagnostics."""

import json
import struct
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from drivers._core.address import Address  # noqa: E402
from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers._core.mock import MockConnection  # noqa: E402
from drivers._core.schema import capability_from  # noqa: E402
from drivers.goodwe import protocol  # noqa: E402
from drivers.goodwe.connection import GoodweConnection, split_address  # noqa: E402
from drivers.goodwe.driver import GoodweDriver  # noqa: E402
from drivers.goodwe.mock import DT, ES, ET, MS, MockGoodwe, MockGoodweServer  # noqa: E402

MODELS = [model["name"] for model in json.loads((Path(__file__).resolve().parents[1] / "drivers/goodwe/models.json")
                                                .read_text(encoding="utf-8"))["models"]]


class ProtocolTest(unittest.TestCase):
    def test_crc_and_rtu_frames(self):
        self.assertEqual(protocol.crc16(b"\x01\x03\x00\x00\x00\x01"), 0x0A84)  # the textbook Modbus example
        request = protocol.rtu_read(protocol.ADDRESS_ET, 35100, 3)
        self.assertEqual(request[:6], bytes([0xF7, 3]) + struct.pack(">HH", 35100, 3))
        table = {35100: 1, 35101: 2, 35102: 0xFFFF}
        self.assertEqual(protocol.rtu_answer(protocol.rtu_reply(request, table), request), [1, 2, 0xFFFF])
        write = protocol.rtu_write(protocol.ADDRESS_ET, 35100, [9])
        self.assertEqual(write[1], 6, "one register: function 6")
        self.assertIsNone(protocol.rtu_answer(protocol.rtu_reply(write, table), write))
        self.assertEqual(table[35100], 9)
        several = protocol.rtu_write(protocol.ADDRESS_ET, 35100, [4, 5])
        self.assertEqual(several[1], 16)
        protocol.rtu_answer(protocol.rtu_reply(several, table), several)
        self.assertEqual((table[35100], table[35101]), (4, 5))

    def test_refused_and_broken_answers(self):
        request = protocol.rtu_read(protocol.ADDRESS_ET, 40000, 2)
        with self.assertRaises(protocol.Refused) as caught:
            protocol.rtu_answer(protocol.rtu_reply(request, {}), request)
        self.assertEqual(caught.exception.code, 2)
        write = protocol.rtu_write(protocol.ADDRESS_ET, 1, [1])
        with self.assertRaises(protocol.Refused):
            protocol.rtu_answer(protocol.rtu_reply(write, {1: 0}, writable=lambda register: False), write)
        good = protocol.rtu_reply(request, {40000: 1, 40001: 2})
        for broken in (b"\x00" + good[1:], good[:-1] + bytes([good[-1] ^ 1]), good[:6]):
            with self.assertRaises(ValueError):
                protocol.rtu_answer(broken, request)
        other = protocol.rtu_read(protocol.ADDRESS_ET, 40000, 3)
        with self.assertRaises(ValueError):
            protocol.rtu_answer(good, other)

    def test_modbus_tcp_round_trip(self):
        request = protocol.rtu_read(protocol.ADDRESS_DT, 30100, 2)
        frame = protocol.tcp_frame(7, request)
        self.assertEqual(frame[:2], b"\x00\x07")
        answer = protocol.rtu_reply(request, {30100: 10, 30101: 20})
        transaction, rtu = protocol.tcp_to_rtu(protocol.rtu_to_tcp(7, answer))
        self.assertEqual(transaction, 7)
        self.assertEqual(protocol.rtu_answer(rtu, request), [10, 20])

    def test_aa55_frames(self):
        frame = protocol.aa55(protocol.AA55_DEVICE_INFO[0])
        self.assertTrue(frame.startswith(b"\xaa\x55\xc0\x7f"))
        self.assertEqual(protocol.aa55_request(frame)[0], protocol.AA55_DEVICE_INFO[0])
        reply = protocol.aa55_reply(protocol.AA55_DEVICE_INFO[1], b"hello")
        self.assertEqual(protocol.aa55_answer(reply, protocol.AA55_DEVICE_INFO[1]), b"hello")
        with self.assertRaises(ValueError):
            protocol.aa55_answer(reply[:-1] + bytes([reply[-1] ^ 1]), protocol.AA55_DEVICE_INFO[1])
        with self.assertRaises(ValueError):
            protocol.aa55_answer(reply, "0186")
        register, values = protocol.es_written(protocol.aa55_request(protocol.es_write(0x560, [20]))[1])
        self.assertEqual((register, values), (0x560, [20]))

    def test_register_tables_round_trip(self):
        start, size = protocol.RUNTIME_ET
        values = {"vpv1": 380.5, "ipv1": 6.2, "ppv1": 2359, "temperature": 41.3}
        found = protocol.decode(protocol.REGISTERS_ET, protocol.encode(protocol.REGISTERS_ET, values, start, size), start)
        for key, value in values.items():
            self.assertAlmostEqual(found[key], value, places=1)
        self.assertEqual(protocol.decode_time(protocol.encode_time(datetime_at(2026, 12, 7, 8, 30, 5))),
                         "2026-12-07 08:30:05")
        self.assertEqual(protocol.text(protocol.text_words("9010KETU000W0001", 8)), "9010KETU000W0001")

    def test_eco_groups(self):
        self.assertEqual(protocol.eco_state(protocol.eco_group(-100)), "eco_charge")
        self.assertEqual(protocol.eco_state(protocol.eco_group(100)), "eco_discharge")
        self.assertIsNone(protocol.eco_state(protocol.eco_group(0, on=False)))
        self.assertEqual(len(protocol.eco_group(-100, v2=False)), 4)
        self.assertEqual(protocol.eco_state(protocol.eco_group(-100, v2=False)), "eco_charge")

    def test_errors_families_and_discovery(self):
        self.assertEqual(protocol.error_of(0), "no_error")
        self.assertIn(protocol.error_of(1 << 22), protocol.ERROR_TITLES)
        self.assertEqual(protocol.family_of("9010KETU000W0001"), "ET")
        self.assertEqual(protocol.family_of("95048ESU000W0001"), "ES")
        self.assertEqual(protocol.family_of("5010KDTU000W0001"), "DT")
        self.assertIsNone(protocol.family_of("nothing"))
        self.assertTrue(protocol.single_phase("5003KDSN000W0001"))
        self.assertFalse(protocol.single_phase("5010KDTU000W0001"))
        found = protocol.parse_discovery(b"192.0.2.30,0011223344AA,Solar-WiFi")
        self.assertEqual(found, {"ip": "192.0.2.30", "mac": "00:11:22:33:44:AA", "name": "Solar-WiFi"})
        for junk in (b"", b"\xff\xfe", b"hello", b"WIFIKIT-214028-READ"):
            self.assertIsNone(protocol.parse_discovery(junk))


def datetime_at(*parts):
    from datetime import datetime
    return datetime(*parts)


class ConnectionTest(unittest.TestCase):
    def test_addresses(self):
        self.assertEqual(split_address("192.0.2.30"), ("192.0.2.30", 8899))
        self.assertEqual(split_address(" 192.0.2.30:502 "), ("192.0.2.30", 502))
        with self.assertRaises(DriverError):
            split_address("192.0.2.30:x")

    def test_udp_and_tcp_to_the_mock(self):
        for model in (ET, DT):
            with self.subTest(model=model):
                server = MockGoodweServer(MockGoodwe(model))
                self.addCleanup(server.close)
                start, size = protocol.INFO_ET if model == ET else protocol.INFO_DT
                address = protocol.ADDRESS_ET if model == ET else protocol.ADDRESS_DT
                request = protocol.rtu_read(address, start, size)
                for port in (server.udp_port, server.tcp_port):
                    link = GoodweConnection("127.0.0.1:%d" % port, timeout=1)
                    link.tcp = port == server.tcp_port
                    self.addCleanup(link.close)
                    words = protocol.rtu_answer(link.request({"rtu": request}), request)
                    self.assertEqual(protocol.text(words[3:11]), server.device.serial)
                    self.assertTrue(link.available)

    def test_the_whole_driver_over_udp(self):
        server = MockGoodweServer(MockGoodwe(ES))
        self.addCleanup(server.close)
        links = []
        self.addCleanup(lambda: [link.close() for link in links])
        driver = GoodweDriver(connection_factory=lambda address: links.append(_udp(address, server.udp_port)) or links[-1])
        step = driver.pair_step("confirm_device", {"address": "127.0.0.1"})
        self.assertEqual(step.data["model"], ES)
        state = driver.read_state({"id": "g-real", "address": "127.0.0.1", "product": ES})
        self.assertTrue(state.online)
        driver.forget("g-real")

    def test_silence_is_a_timeout(self):
        server = MockGoodweServer(MockGoodwe(ET))
        self.addCleanup(server.close)
        server.silent = True
        link = _udp("127.0.0.1", server.udp_port, timeout=0.2)
        self.addCleanup(link.close)
        request = protocol.rtu_read(protocol.ADDRESS_ET, *protocol.INFO_ET)
        with self.assertRaises(DriverError) as caught:
            link.request({"rtu": request})
        self.assertEqual(caught.exception.code, "timeout")
        self.assertFalse(link.available)
        with self.assertRaises(DriverError):
            link.request({"other": b""})


def _udp(address, port, timeout=1.0):
    """A UDP link to the mock's port (its UDP port is not 8899)."""
    link = GoodweConnection(address, timeout=timeout, retries=2)
    link.port, link.tcp = port, False
    return link


def record(model, device_id="g1"):
    return {"id": device_id, "address": "192.0.2.30", "product": model}


class DriverTest(unittest.TestCase):
    def make(self, model):
        device = MockGoodwe(model)
        driver = GoodweDriver(connection_factory=lambda address: MockConnection(device))
        return device, driver, record(model)

    def test_the_second_battery_more_strings_mppts_meter_2_and_leakage(self):
        """GW-21…24: where the inverter has them (its blocks answer): the second battery (channel 6), PV5-16 and the
        MPPTs, the reactive power by phase, a second meter; a grid inverter's leakage current."""
        mock, driver, device = self.make(ET)
        self.assertEqual(self.value(driver, device, "Battery 2 state of health", 6), 98)
        self.assertIsInstance(self.value(driver, device, "Battery 2 power (+ discharge, − charge)", 6), (int, float))
        self.assertEqual(self.value(driver, device, "PV5 voltage"), 385.0)
        self.assertIsInstance(self.value(driver, device, "MPPT3 power"), (int, float))
        self.assertEqual(self.value(driver, device, "Reactive power L1"), 12)
        self.assertEqual(self.value(driver, device, "Meter 2 communication"), "normal")
        self.assertIsNone(self.value(driver, device, "PV9 voltage"), "a string it does not have: left out")
        mock, driver, device = self.make(DT)
        self.assertEqual(self.value(driver, device, "Leakage current"), 14)
        for item in [item for channel in driver.read_state(device).channels for item in channel.capabilities]:
            default_catalog().check_instance(item)

    def where(self, driver, device, label, channel=None):
        for spec in driver.model_for(device)["channels"]:
            for raw in spec["capabilities"]:
                if raw.get("label") == label and channel in (None, spec["channel"]):
                    item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                    return Address(device["id"], spec["channel"], item.type, item.instance)
        raise AssertionError("no %r" % label)

    def value(self, driver, device, label, channel=None):
        item = driver.read_state(device).capability(self.where(driver, device, label, channel))
        return None if item is None else item.state.get("value", item.state)

    def set(self, driver, device, label, value):
        return driver.execute(device, self.where(driver, device, label), {"set": {"value": value}})

    def test_every_model_reads_its_parts(self):
        channels = {ET: [1, 2, 3, 4, 5, 6], ES: [1, 2, 3, 4, 5], DT: [1, 2, 5], MS: [1, 2, 5]}  # the ET: two batteries
        for model in MODELS:
            with self.subTest(model=model):
                mock, driver, device = self.make(model)
                state = driver.read_state(device)
                self.assertTrue(state.online)
                self.assertEqual(state.model, model)
                self.assertEqual([channel.index for channel in state.channels], channels[model])
                meter = next(item for item in state.channels[0].capabilities if item.type == "power_meter")
                self.assertGreater(meter.state["power"], 0, "the PV power")
                self.assertEqual(self.value(driver, device, "Error"), "no_error")

    def test_the_export_limit_caps_the_grid(self):
        for model in MODELS:
            with self.subTest(model=model):
                mock, driver, device = self.make(model)
                if model != ES:
                    self.set(driver, device, "Export limiting", True)
                    self.assertTrue(self.value(driver, device, "Export limiting"))
                limit = 50 if model == DT else 2000
                self.set(driver, device, "Export limit", limit)
                self.assertEqual(self.value(driver, device, "Export limit"), limit)
                driver.read_state(device)
                cap = mock.rated * limit / 100 if model == DT else limit
                self.assertLessEqual(mock.flow["grid"], cap)

    def test_operation_modes_of_a_hybrid(self):
        for model in (ET, ES):
            with self.subTest(model=model):
                mock, driver, device = self.make(model)
                for mode in ("backup", "eco_charge", "eco_discharge", "general", "off_grid"):
                    self.set(driver, device, "Operation mode", mode)
                    self.assertEqual(self.value(driver, device, "Operation mode"), mode)
                self.set(driver, device, "Operation mode", "eco_charge")
                driver.read_state(device)
                self.assertLess(mock.flow["battery"], 0, "eco charge: the battery charges")
                with self.assertRaises(DriverError):
                    self.set(driver, device, "Operation mode", "nonsense")

    def test_depth_of_discharge_and_charge_current(self):
        mock, driver, device = self.make(ET)
        self.set(driver, device, "Depth of discharge (on the grid)", 80)
        self.assertEqual(mock.settings["min_soc"], 20)
        self.assertEqual(self.value(driver, device, "Depth of discharge (on the grid)"), 80)
        self.set(driver, device, "Battery charge current", 12.5)
        self.assertEqual(self.value(driver, device, "Battery charge current"), 12.5)
        with self.assertRaises(DriverError):
            self.set(driver, device, "Depth of discharge (on the grid)", 150)
        mock, driver, device = self.make(ES)
        self.set(driver, device, "Depth of discharge (on the grid)", 70)
        self.assertEqual(self.value(driver, device, "Depth of discharge (on the grid)"), 70)

    def test_the_clock_is_synchronised(self):
        for model in (ET, DT):
            with self.subTest(model=model):
                mock, driver, device = self.make(model)
                driver.now = lambda: datetime_at(2026, 12, 24, 18, 0, 0)
                driver.execute(device, self.where(driver, device, "Synchronise the clock"), {"action": "press", "args": {}})
                self.assertEqual(self.value(driver, device, "Inverter time"), "2026-12-24 18:00:00")

    def test_a_grid_inverter_sleeps_at_night(self):
        mock, driver, device = self.make(DT)
        total = self.value(driver, device, "Total PV generation")
        mock.simulate("night")
        for _ in range(2):
            self.assertTrue(driver.read_state(device).online, "a lost packet or two: the last data stays")
        state = driver.read_state(device)
        self.assertFalse(state.online)
        self.assertEqual(state.problem, "timeout")
        self.assertEqual(driver._inverters[device["id"]].readings["e_total"], total, "the counters stay overnight")
        tomorrow = date.today() + timedelta(days=1)
        driver.today = lambda: tomorrow
        driver.read_state(device)
        self.assertEqual(driver._inverters[device["id"]].readings.get("e_day", 0), 0, "today's start again")
        mock.simulate("day")
        self.assertTrue(driver.read_state(device).online)

    def test_faults_outage_and_a_lost_meter(self):
        mock, driver, device = self.make(ET)
        mock.simulate("fault")
        self.assertNotEqual(self.value(driver, device, "Error"), "no_error")
        mock.simulate("fault_cleared")
        self.assertEqual(self.value(driver, device, "Error"), "no_error")
        mock.simulate("outage")
        self.assertEqual(self.value(driver, device, "Grid mode"), "disconnected")
        mock.simulate("grid_back")
        mock.simulate("meter_lost")
        self.assertTrue(driver.read_state(device).online)

    def test_readings_cannot_be_set(self):
        _, driver, device = self.make(ET)
        with self.assertRaises(DriverError):
            self.set(driver, device, "House consumption", 1)

    def test_an_unreachable_inverter(self):
        driver = GoodweDriver(connection_factory=lambda address: MockConnection(MockGoodwe(ET), offline=True))
        state = driver.read_state(record(ET, "g2"))
        self.assertFalse(state.online)
        self.assertEqual(state.problem, "unreachable")

    def test_pairing_tells_the_family(self):
        for model in MODELS:
            with self.subTest(model=model):
                driver = GoodweDriver(connection_factory=lambda address, model=model: MockConnection(MockGoodwe(model)))
                step = driver.pair_step("confirm_device", {"address": " 192.0.2.30 "})
                self.assertEqual(step.kind, "done")
                self.assertEqual(step.data["model"], model)
                self.assertEqual(step.data["address"], "192.0.2.30")
        driver = GoodweDriver(connection_factory=lambda address: MockConnection(MockGoodwe(ET), offline=True))
        self.assertEqual(driver.pair_step("confirm_device", {"address": "192.0.2.30"}).code, "unreachable")
        self.assertEqual(driver.pair_step("confirm_device", {"address": ""}).code, "invalid_value")
        self.assertEqual(driver.pair_step("other", {}).code, "unsupported")

    def test_discovered_by_the_broadcast(self):
        driver = GoodweDriver()
        found = driver.discover({"udp_scan": {"ip": "192.0.2.30", "port": 48899, "data": "192.0.2.30,0011223344AA,Solar-WiFi"}})
        self.assertEqual(found["address"], "192.0.2.30")
        self.assertIsNone(driver.discover({"udp_scan": {"data": "junk"}}))
        self.assertIsNone(driver.discover({"dhcp": {}}))

    def test_diagnostics(self):
        _, driver, device = self.make(ET)
        driver.read_state(device)
        found = driver.diagnostics(device)
        self.assertIn("readings", found)
        self.assertEqual(found["failures_in_a_row"], 0)


if __name__ == "__main__":
    unittest.main()
