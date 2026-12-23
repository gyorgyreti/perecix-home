"""The Huawei SUN2000 driver: the Modbus frames, the login digest, the register values and the battery's period texts
(protocol); the real link (Modbus TCP to the mock's local server: the wait after connecting, a silent inverter,
a closed port); and the driver on its mock for every model: the readings, export control, stopping and starting,
the battery's settings and schedules, forced charging, the login of a direct link and a changed password, three
lost reads before offline, pairing and diagnostics."""

import json
import socket
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers._core.mock import MockConnection  # noqa: E402
from drivers._core.schema import capability_from  # noqa: E402
from drivers.huawei import protocol  # noqa: E402
from drivers.huawei.connection import HuaweiConnection, split_address  # noqa: E402
from drivers.huawei.driver import HuaweiDriver  # noqa: E402
from drivers.huawei.mock import CHARGER, EMMA, GRID, HYBRID_1, HYBRID_3, SINGLE, MockHuawei, MockHuaweiServer  # noqa: E402

MODELS = [model["name"] for model in json.loads((Path(__file__).resolve().parents[1] / "drivers/huawei/models.json")
                                                .read_text(encoding="utf-8"))["models"]]
INVERTERS = [model for model in MODELS if model not in (EMMA, CHARGER)]


class ProtocolTest(unittest.TestCase):
    def test_frames(self):
        self.assertEqual(protocol.unframe(protocol.frame(7, 1, b"\x03\x00")), (7, 1, b"\x03\x00"))
        with self.assertRaises(ValueError):
            protocol.unframe(b"\x00\x01\x00\x01\x00\x09\x01\x03")
        self.assertEqual(protocol.read_pdu(32080, 2), b"\x03\x7d\x50\x00\x02")
        self.assertEqual(protocol.write_pdu(40200, [1])[0], 6)
        self.assertEqual(protocol.write_pdu(47416, [0, 2000])[0], 16)
        self.assertEqual(protocol.registers(b"\x03\x04\x00\x01\x00\x02", 2), [1, 2])
        with self.assertRaises(protocol.ModbusError) as caught:
            protocol.registers(b"\x83\x02")
        self.assertEqual(caught.exception.code, 2)
        with self.assertRaises(ValueError):
            protocol.registers(b"\x03\x04\x00\x01", 2)
        protocol.written(b"\x06\x9d\x08\x00\x01")
        with self.assertRaises(protocol.ModbusError):
            protocol.written(b"\x90\x80")

    def test_login_round_trip(self):
        seed, mine = bytes(range(16)), bytes(range(16, 32))
        request = protocol.login_pdu("installer", "00000a", seed, mine)
        self.assertTrue(protocol.login_ok(protocol.login_reply(request, "00000a", seed), "00000a", mine))
        self.assertFalse(protocol.login_ok(protocol.login_reply(request, "other1", seed), "00000a", mine))
        self.assertEqual(protocol.challenge(bytes([0x41, 0x24, 17]) + seed + b"\0"), seed)
        with self.assertRaises(protocol.ModbusError):
            protocol.challenge(b"\xc1\x01")

    def test_values(self):
        words = protocol.to_words(-1234, "i32") + protocol.to_words(23.5, "i16", 10)
        table = (("power", 0, "i32", 1, "Power"), ("temperature", 2, "i16", 10, "Temperature"))
        self.assertEqual(protocol.decode(table, words, 0), {"power": -1234, "temperature": 23.5})
        self.assertEqual(protocol.decode((("x", 0, "u16", 1, "X"),), [0xFFFF], 0), {}, "0xFFFF: not available")
        self.assertEqual(protocol.decode((("t", 0, "ts", 1, "T"),), protocol.to_words(protocol.parse_time(
            "2026-12-07 08:00:00"), "u32"), 0)["t"], "2026-12-07 08:00:00")
        self.assertEqual(protocol.decode((("s", 0, "str5", 1, "S"),), protocol.to_words("SUN2000", "str5"), 0)["s"],
                         "SUN2000")
        self.assertEqual(protocol.alarm_of({"alarm_1": 1 << 9}), ("grid_overvoltage", 1))
        self.assertEqual(protocol.alarm_of({}), ("no_alarm", 0))

    def test_periods(self):
        text = "01:00-05:00/12345/+; 17:00-21:00/1234567/-"
        self.assertEqual(protocol.tou_text(protocol.tou_words(protocol.parse_tou(text))), text)
        self.assertEqual(len(protocol.tou_words([])), protocol.TOU_SIZE)
        fixed = "01:00-05:00/3000W; 18:00-20:00/-2000W"
        self.assertEqual(protocol.fixed_text(protocol.fixed_words(protocol.parse_fixed(fixed))), fixed)
        peak = "17:00-21:00/67/5000W"
        self.assertEqual(protocol.peak_text(protocol.peak_words(protocol.parse_peak(peak))), peak)
        self.assertEqual(len(protocol.peak_words([])), protocol.PEAK_SIZE)
        self.assertEqual(protocol.parse_tou(""), [])
        for wrong in ("01:00-05:00/8/+", "05:00-01:00/1/+", "01:00-05:00/1/x", "1-2", "01:00-05:00/1/+;03:00-06:00/1/-",
                      "25:00-26:00/1/+"):
            with self.assertRaises(ValueError, msg=wrong):
                protocol.parse_tou(wrong)
        self.assertEqual(protocol.parse_tou("01:00-05:00/1/+; 03:00-06:00/2/-")[1][3], 1 << 2, "Tuesday: bit 2")
        with self.assertRaises(ValueError):
            protocol.parse_peak("17:00-21:00/1/-5W")


class ConnectionTest(unittest.TestCase):
    def test_addresses(self):
        self.assertEqual(split_address("192.0.2.40"), ("192.0.2.40", 502))
        self.assertEqual(split_address(" 192.0.2.40:6607 "), ("192.0.2.40", 6607))
        self.assertEqual(split_address("[fe80::1]:502"), ("fe80::1", 502))
        for wrong in ("192.0.2.40:x", ":502", ""):
            with self.assertRaises(DriverError):
                split_address(wrong)

    def test_the_real_link_to_the_mock(self):
        server = MockHuaweiServer(MockHuawei(HYBRID_1))
        self.addCleanup(server.close)
        links = []
        self.addCleanup(lambda: [link.close() for link in links])

        def factory(address):
            links.append(HuaweiConnection(address, timeout=2, wait_after_connect=0.05))
            return links[-1]
        driver = HuaweiDriver(connection_factory=factory)
        address = "127.0.0.1:%d" % server.port
        step = driver.pair_step("confirm_device", {"address": address})
        self.assertEqual(step.data["model"], HYBRID_1)
        device = {"id": "h-real", "address": address, "product": HYBRID_1}
        state = driver.read_state(device)
        self.assertTrue(state.online)
        self.assertEqual([channel.index for channel in state.channels if channel.index > 100], [101, 102],
                         "the optimizers' files over Modbus TCP")
        where = DriverTest.where(None, driver, device, "Export limit (W)")
        driver.execute(device, where, {"set": {"value": 2500}})  # a direct link: logs in first
        self.assertEqual(server.device.settings["max_feed_grid_power"], 2500)
        links[-1].close()  # a new connection forgets the login: the driver logs in again
        driver.execute(device, where, {"set": {"value": 2600}})
        self.assertEqual(server.device.settings["max_feed_grid_power"], 2600)

    def test_silence_and_a_closed_port(self):
        server = MockHuaweiServer(MockHuawei(GRID))
        self.addCleanup(server.close)
        server.silent = True
        link = HuaweiConnection("127.0.0.1:%d" % server.port, timeout=0.3, wait_after_connect=0)
        self.addCleanup(link.close)
        with self.assertRaises(DriverError) as caught:
            link.request({"pdu": protocol.read_pdu(30000, 35)})
        self.assertEqual(caught.exception.code, "timeout")
        spare = socket.socket()
        spare.bind(("127.0.0.1", 0))
        port = spare.getsockname()[1]
        spare.close()
        closed = HuaweiConnection("127.0.0.1:%d" % port, timeout=0.5, wait_after_connect=0)
        with self.assertRaises(DriverError) as caught:
            closed.request({"pdu": protocol.read_pdu(30000, 35)})
        self.assertEqual(caught.exception.code, "unreachable")
        with self.assertRaises(DriverError):
            closed.request({"other": 1})


def record(model, device_id="h1"):
    return {"id": device_id, "address": "192.0.2.40", "product": model}


class DriverTest(unittest.TestCase):
    def make(self, model):
        device = MockHuawei(model)
        driver = HuaweiDriver(connection_factory=lambda address: MockConnection(device))
        return device, driver, record(model)

    def where(self, driver, device, label, channel=None):
        for spec in driver.model_for(device)["channels"]:
            for raw in spec["capabilities"]:
                if raw.get("label") == label and channel in (None, spec["channel"]):
                    item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                    return Address(device["id"], spec["channel"], item.type, item.instance)
        raise AssertionError("no %r" % label)

    def value(self, driver, device, label):
        item = driver.read_state(device).capability(self.where(driver, device, label))
        return None if item is None else item.state.get("value", item.state)

    def set(self, driver, device, label, value):
        return driver.execute(device, self.where(driver, device, label), {"set": {"value": value}})

    def press(self, driver, device, label):
        return driver.execute(device, self.where(driver, device, label), {"action": "press", "args": {}})

    def test_every_model_reads_its_parts(self):
        # a three-phase hybrid: two units (unit 1 with two packs, unit 2 with one) and its Smart Dongle; the
        # single-phase ones are reached directly (no dongle)
        # (the hybrids have optimizers on a few panels: channel 100 + each one's address)
        channels = {HYBRID_3: [1, 2, 3, 4, 5, 6, 8, 11, 101, 102, 103, 104], HYBRID_1: [1, 2, 3, 5, 6, 101, 102],
                    GRID: [1, 2, 11], SINGLE: [1, 2]}
        self.assertEqual(sorted(INVERTERS), sorted(channels))
        for model in INVERTERS:
            with self.subTest(model=model):
                mock, driver, device = self.make(model)
                state = driver.read_state(device)
                self.assertTrue(state.online)
                self.assertEqual([channel.index for channel in state.channels], channels[model])
                self.assertEqual(self.value(driver, device, "Device status"), "on_grid")
                self.assertEqual(self.value(driver, device, "Alarm"), "no_alarm")
                self.assertGreater(self.value(driver, device, "PV1 power"), 0)
                self.assertEqual(self.value(driver, device, "House consumption"), 1500)
                labels = {raw.get("label") for spec in driver.model_for(device)["channels"] for raw in spec["capabilities"]}
                self.assertEqual("L2 voltage" in labels, model not in (HYBRID_1, SINGLE), "a single-phase inverter has one phase")

    def test_export_control_caps_the_grid(self):
        mock, driver, device = self.make(GRID)
        self.set(driver, device, "Export limit (W)", 2000)
        self.set(driver, device, "Export control", "limited_watt")
        self.assertEqual(self.value(driver, device, "Export control"), "limited_watt")
        self.assertLessEqual(mock.flow["grid"], 2000)
        self.set(driver, device, "Export control", "zero_export")
        driver.read_state(device)
        self.assertLessEqual(mock.flow["grid"], 0)
        self.set(driver, device, "Export limit (%)", 30)
        self.set(driver, device, "Export control", "limited_percent")
        self.assertEqual(self.value(driver, device, "Export limit (%)"), 30)
        self.set(driver, device, "Active power derating (%)", 50)
        driver.read_state(device)
        self.assertLessEqual(mock.flow["pv"], 5000)
        with self.assertRaises(DriverError):
            self.set(driver, device, "Export control", "nonsense")

    def test_stop_and_start(self):
        mock, driver, device = self.make(GRID)
        self.set(driver, device, "Inverter running", False)
        self.assertFalse(self.value(driver, device, "Inverter running"))
        self.assertEqual(self.value(driver, device, "Device status"), "shutdown_command")
        self.set(driver, device, "Inverter running", True)
        self.assertTrue(self.value(driver, device, "Inverter running"))

    def test_battery_settings_and_schedules(self):
        mock, driver, device = self.make(HYBRID_3)
        self.set(driver, device, "Battery working mode", "time_of_use_luna2000")
        self.assertEqual(self.value(driver, device, "Battery working mode"), "time_of_use_luna2000")
        self.set(driver, device, "Charge from the grid", True)
        self.assertTrue(self.value(driver, device, "Charge from the grid"))
        self.set(driver, device, "End-of-discharge SoC", 10)
        self.assertEqual(self.value(driver, device, "End-of-discharge SoC"), 10)
        self.set(driver, device, "Time-of-use periods", "01:00-05:00/12345/+")
        self.assertEqual(self.value(driver, device, "Time-of-use periods"), "01:00-05:00/12345/+")
        self.set(driver, device, "Peak shaving periods", "17:00-21:00/12345/5000W")
        self.assertEqual(self.value(driver, device, "Peak shaving periods"), "17:00-21:00/12345/5000W")
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Time-of-use periods", "05:00-01:00/1/+")
        self.assertEqual(caught.exception.code, "invalid_value")
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Maximum charging power", 9000)  # more than the battery takes (5000 W)
        self.assertEqual(caught.exception.code, "invalid_value")

    def test_forced_charge_and_discharge(self):
        mock, driver, device = self.make(HYBRID_3)
        with self.assertRaises(DriverError) as caught:
            self.press(driver, device, "Charge for the duration")
        self.assertEqual(caught.exception.code, "invalid_value", "no power set yet")
        self.set(driver, device, "Forced charge power", 3000)
        self.set(driver, device, "Forced duration", 60)
        self.press(driver, device, "Charge for the duration")
        self.assertEqual(self.value(driver, device, "Forced charge / discharge"), "charging")
        self.assertEqual(mock.flow["battery"], 3000)
        self.set(driver, device, "Forced discharge power", 2000)
        self.set(driver, device, "Forced target SoC", 30)
        self.press(driver, device, "Discharge to the target SoC")
        self.assertEqual(self.value(driver, device, "Forced charge / discharge"), "discharging")
        self.assertEqual(mock.flow["battery"], -2000)
        self.press(driver, device, "Stop forced charge / discharge")
        self.assertEqual(self.value(driver, device, "Forced charge / discharge"), "stopped")

    def test_a_direct_link_logs_in(self):
        mock, driver, device = self.make(HYBRID_1)
        self.set(driver, device, "Export limit (W)", 3000)  # the factory account
        self.assertEqual(mock.settings["max_feed_grid_power"], 3000)
        mock.simulate("password_changed")
        driver._systems[device["id"]].login = None
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Export limit (W)", 3100)
        self.assertEqual(caught.exception.code, "auth_failed")
        state = driver.read_state(device)
        self.assertTrue(state.online, "it still reads")
        self.assertEqual(state.problem, "auth_failed")
        device["key"] = json.dumps({"username": "installer", "password": "changed1"})
        self.set(driver, device, "Export limit (W)", 3100)
        self.assertEqual(mock.settings["max_feed_grid_power"], 3100)
        self.assertIsNone(driver.read_state(device).problem)

    def test_offline_after_three_lost_reads_counters_kept(self):
        mock, driver, device = self.make(GRID)
        total = self.value(driver, device, "Today's yield")
        link = driver._links[device["id"]]
        link.offline = True
        for _ in range(2):
            self.assertTrue(driver.read_state(device).online)
        state = driver.read_state(device)
        self.assertFalse(state.online)
        self.assertEqual(driver._systems[device["id"]].readings["daily_yield"], total)
        driver.today = lambda: date.today() + timedelta(days=1)
        driver.read_state(device)
        self.assertEqual(driver._systems[device["id"]].readings["daily_yield"], 0)
        link.offline = False
        self.assertTrue(driver.read_state(device).online)

    def test_simulations(self):
        mock, driver, device = self.make(HYBRID_3)
        mock.simulate("alarm")
        self.assertEqual(self.value(driver, device, "Alarm"), "grid_overvoltage")
        mock.simulate("alarm_cleared")
        mock.simulate("night")
        self.assertEqual(self.value(driver, device, "Device status"), "standby_no_irradiation")
        mock.simulate("day")
        mock.simulate("outage")
        self.assertEqual(self.value(driver, device, "Grid connection"), "off_grid")
        mock.simulate("grid_back")
        mock.simulate("meter_lost")
        state = driver.read_state(device)
        self.assertNotIn(2, [channel.index for channel in state.channels if any(
            item.type == "power_meter" for item in channel.capabilities)], "no meter: its power is not shown")
        with self.assertRaises(DriverError):
            mock.simulate("nonsense")

    def test_readings_cannot_be_set(self):
        _, driver, device = self.make(GRID)
        with self.assertRaises(DriverError):
            self.set(driver, device, "House consumption", 1)

    def test_pairing(self):
        for model in MODELS:
            with self.subTest(model=model):
                driver = HuaweiDriver(connection_factory=lambda address, model=model: MockConnection(MockHuawei(model)))
                step = driver.pair_step("confirm_device", {"address": " 192.0.2.40 "})
                self.assertEqual(step.kind, "done")
                self.assertEqual(step.data["model"], model)
        mock = MockHuawei(HYBRID_1)
        driver = HuaweiDriver(connection_factory=lambda address: MockConnection(mock))
        wrong = json.dumps({"username": "installer", "password": "nope"})
        self.assertEqual(driver.pair_step("confirm_device", {"address": "192.0.2.40", "key": wrong}).code, "auth_failed")
        right = json.dumps({"username": "installer", "password": "00000a"})
        self.assertEqual(driver.pair_step("confirm_device", {"address": "192.0.2.40", "key": right}).data["key"], right)
        offline = HuaweiDriver(connection_factory=lambda address: MockConnection(MockHuawei(GRID), offline=True))
        self.assertEqual(offline.pair_step("confirm_device", {"address": "192.0.2.40"}).code, "unreachable")
        self.assertEqual(offline.pair_step("confirm_device", {"address": ""}).code, "invalid_value")
        self.assertEqual(offline.pair_step("other", {}).code, "unsupported")
        self.assertTrue(HuaweiDriver.single_phase("SUN2000-5KTL-L1"))
        self.assertFalse(HuaweiDriver.single_phase("SUN2000-10KTL-M1"))

    def value_on(self, driver, device, label, channel):
        item = driver.read_state(device).capability(self.where(driver, device, label, channel))
        return None if item is None else item.state.get("value", item.state)

    def test_second_unit_packs_and_the_dongle(self):
        """HW-12: the second LUNA2000 unit and each unit's packs on their own channels (only those that are
        there); the Smart Dongle's plant sums; the MPPTs' energies only up to the inverter's trackers."""
        mock, driver, device = self.make(HYBRID_3)
        state = driver.read_state(device)
        labels = {channel.index: channel.label for channel in state.channels}
        self.assertEqual((labels[4], labels[5], labels[8]), ("Battery unit 2", "Unit 1, pack 1", "Unit 2, pack 1"))
        self.assertNotIn(7, labels, "unit 1 has two packs")
        self.assertEqual(self.value_on(driver, device, "Serial number", 6), "PK120000000001")
        self.assertEqual(self.value_on(driver, device, "State of charge", 8), round(mock.soc, 1))
        self.assertEqual(self.value_on(driver, device, "Highest temperature", 5), 25.5)
        self.assertEqual(self.value_on(driver, device, "SoH calibration", 5), "idle")
        self.assertEqual(self.value_on(driver, device, "Status", 4), "running")
        self.assertEqual(self.value(driver, device, "Unit 1 charged in total"), round(mock.energy["battery_total_charge"] / 2, 2))
        self.assertEqual(self.value(driver, device, "Plant grid power (+ export, − import)"), mock.flow["grid"])
        self.assertEqual(self.value(driver, device, "MPPT1 DC energy in total"), round(mock.energy["accumulated_yield"] * 1.02, 2))
        self.assertIsNone(self.value(driver, device, "MPPT2 DC energy in total"), "one tracker")
        _, single, single_device = self.make(HYBRID_1)
        self.assertNotIn(11, [channel.index for channel in single.read_state(single_device).channels],
                         "a direct link has no dongle behind it")

    def test_the_battery_settings_home_assistant_adds(self):
        mock, driver, device = self.make(HYBRID_3)
        self.set(driver, device, "Adjustment deadband", 80)
        self.set(driver, device, "Maximum grid power while discharging", 300)
        self.set(driver, device, "Plant: maximum grid charge power", 4000)
        self.assertEqual((mock.settings["adjustment_deadband"], mock.settings["grid_power_during_discharge"],
                          mock.settings["plant_grid_charge_power"]), (80, 300, 4000))
        mock.settings["grid_charge_power_max"] = 2000
        driver.read_state(device)
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Grid charge power", 3000)
        self.assertEqual(caught.exception.code, "invalid_value", "above the inverter's own maximum")
        with self.assertRaises(DriverError):
            self.set(driver, device, "Maximum grid charge power", 1000)

    def test_an_lg_resus_prices(self):
        """HW-21: an LG RESU's time-of-use prices (only with an LG RESU)."""
        mock, driver, device = self.make(HYBRID_3)
        label = "LG RESU time-of-use prices (HH:MM-HH:MM/price; …)"
        self.assertIsNone(self.value(driver, device, label), "a LUNA2000 has none")
        mock.simulate("lg_resu")
        driver._systems[device["id"]].read_at.clear()
        self.assertEqual(self.value(driver, device, label), "")
        self.set(driver, device, label, "00:00-06:00/0.12; 06:00-22:00/0,345")
        self.assertEqual(self.value(driver, device, label), "00:00-06:00/0.12; 06:00-22:00/0.345")
        for wrong in ("06:00-05:00/1", "00:00-06:00/x", "00:00-06:00/1; 05:00-07:00/2"):
            with self.assertRaises(DriverError):
                self.set(driver, device, label, wrong)

    def optimizer(self, driver, device, channel):
        found = {}
        state = driver.read_state(device)
        for spec in driver.model_for(device)["channels"]:
            if spec["channel"] > 100:
                for raw in spec["capabilities"]:
                    item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                    got = state.capability(Address(device["id"], channel, item.type, item.instance))
                    found[raw["label"]] = None if got is None else got.state.get("value")
        return found

    def test_the_optimizers_own_data(self):
        """HW-13: each optimizer on its own channel (100 + its address) from the inverter's files: who it is (file
        0x45, hourly) and its values (file 0x44, every 5 minutes); a direct link logs in first."""
        for model, count in ((HYBRID_3, 4), (HYBRID_1, 2)):
            with self.subTest(model=model):
                mock, driver, device = self.make(model)
                driver.intervals.update(optimizers=300, optimizer_info=3600)   # the real pace (the mock's: always)
                driver.clock = lambda: 0
                state = driver.read_state(device)
                self.assertEqual([channel.index for channel in state.channels if channel.index > 100],
                                 [101 + n for n in range(count)])
                self.assertEqual(next(channel.label for channel in state.channels if channel.index == 102), "Optimizer 2")
                found = self.optimizer(driver, device, 102)
                self.assertEqual((found["Serial number"], found["Model"], found["Connection"], found["Running status"]),
                                 ("OPT0000000000002", "SUN2000-450W-P2", "online", "running"))
                self.assertEqual((found["String"], found["Position in the string"]), (1, 2) if count == 4 else (2, 1))
                self.assertEqual(found["Output power"], min(mock.flow["pv"] / 20, 430.0))
                self.assertEqual((found["Alarm"], found["Active alarms"], found["Temperature"]), ("no_alarm", 0, 41.5))
                self.assertGreater(found["Energy in total"], 0)
                self.assertEqual(mock.logged_in, mock.direct, "the files need the login on a direct link")
                mock.simulate("optimizer_fault")
                self.assertEqual(self.optimizer(driver, device, 102)["Running status"], "running", "5 minutes' pace")
                driver.clock = lambda: 1e9
                found = self.optimizer(driver, device, 102)
                self.assertEqual((found["Running status"], found["Alarm"], found["Output power"]),
                                 ("faulty", "overtemperature", 0))
                self.assertEqual(self.optimizer(driver, device, 101)["Running status"], "running")

    def test_optimizers_a_refused_login_and_none(self):
        mock, driver, device = self.make(HYBRID_1)
        mock.simulate("password_changed")
        state = driver.read_state(device)
        self.assertTrue(state.online)
        self.assertIsNone(state.problem, "the optimizers' login is no problem of the inverter's")
        self.assertFalse([channel for channel in state.channels if channel.index > 100])
        tries = []
        login = driver._login
        driver._login = lambda *args: (tries.append(1), login(*args))[1]
        driver.clock = lambda: 1e9
        driver.read_state(device)
        self.assertEqual(tries, [], "the refused account is not tried again (the installer's would be locked)")
        device["key"] = json.dumps({"username": "installer", "password": "changed1"})
        driver.clock = lambda: 2e9
        self.assertEqual(len([channel for channel in driver.read_state(device).channels if channel.index > 100]), 2)
        mock, driver, device = self.make(GRID)
        self.assertFalse([channel for channel in driver.read_state(device).channels if channel.index > 100])

    def test_the_optimizer_files(self):
        info = {3: {"online": "disconnected", "string": 2, "position": None, "serial": "S3", "software": "V1",
                    "alias": "Roof 3", "model": "MERC-1300"}}
        self.assertEqual(protocol.parse_optimizer_info(protocol.optimizer_info_file(info)), info)
        import struct
        v100 = struct.pack(">4sHH?3xH", b"V100", 0, 56, False, 1) + struct.pack(">HHxbH20s30s", 7, 1, 1, 0xFFFF,
                                                                               b"S7", b"V2")
        self.assertEqual(protocol.parse_optimizer_info(v100)[7], {
            "online": "online", "string": 1, "position": None, "serial": "S7", "software": "V2", "alias": "",
            "model": ""})
        with self.assertRaises(ValueError):
            protocol.parse_optimizer_info(v100[:-4])
        values = {"output_power": 312.5, "voltage_to_ground": -12.0, "output_voltage": 40.1, "output_current": 7.79,
                  "input_voltage": 38.2, "input_current": 8.18, "temperature": 47.3, "running": "running",
                  "energy": 1234.567, "alarms": ["input_overvoltage", "backfeed"]}
        older = protocol.optimizer_data_file(1000, {1: dict(values, output_power=1.0)})
        newer = protocol.optimizer_data_file(1300, {1: values})
        both = older + newer[struct.calcsize("<4s8x"):]
        self.assertEqual(protocol.parse_optimizer_data(both), {1: values}, "the newest 5-minute unit")
        self.assertEqual(protocol.parse_optimizer_data(b""), {})
        alarm = struct.pack("<3hI6hI", 1, 0, 0, 1 | 1 << 15 | 1 << 16, 0, 0, 0, 0, 0, 3, 0)
        data = struct.pack("<4s8x", b"V100") + struct.pack("<i4xhh", 5, len(alarm), 1) + alarm
        self.assertEqual(protocol.parse_optimizer_data(data)[1]["alarms"], ["input_overvoltage", "overtemperature"],
                         "a repeated alarm once")
        self.assertEqual(protocol.parse_optimizer_data(data)[1]["running"], "faulty")
        start = protocol.file_start_pdu(0x44, protocol.optimizer_query(1, 2))
        self.assertEqual(start[:4], bytes([0x41, 5, 15, 0x44]))
        self.assertEqual(protocol.parse_optimizer_query(start[4:]), (1, 2))
        self.assertEqual(protocol.file_started(protocol.file_start_reply(0x44, 500, 240), 0x44), (500, 240))
        self.assertEqual(protocol.file_frame(protocol.file_frame_reply(0x44, 2, b"abc"), 0x44, 2), b"abc")
        self.assertEqual(protocol.file_crc(protocol.file_complete_reply(0x45, 0xBEEF), 0x45), 0xBEEF)
        for wrong in (lambda: protocol.file_frame(protocol.file_frame_reply(0x44, 2, b"abc"), 0x44, 3),
                      lambda: protocol.file_crc(protocol.file_complete_reply(0x45, 1), 0x44),
                      lambda: protocol.file_started(protocol.file_start_reply(0x44, 1, 0), 0x44)):
            with self.assertRaises(ValueError):
                wrong()
        with self.assertRaises(protocol.ModbusError):
            protocol.file_started(bytes([0xC1, 1]), 0x44)

    def test_a_broken_file_is_not_taken(self):
        mock, driver, device = self.make(HYBRID_3)
        respond = mock.respond

        def broken(request):
            answer = respond(request)
            if answer[:2] == bytes([0x41, 0x0C]):
                return answer[:-1] + bytes([answer[-1] ^ 1])   # a wrong CRC
            return answer
        mock.respond = broken
        state = driver.read_state(device)
        self.assertTrue(state.online)
        self.assertFalse([channel for channel in state.channels if channel.index > 100])

    def test_diagnostics_hide_the_serial(self):
        _, driver, device = self.make(HYBRID_3)
        driver.read_state(device)
        found = driver.diagnostics(device)
        self.assertNotIn("serial_number", found["readings"])
        self.assertFalse([key for key in found["readings"] if "serial" in key], "nor the packs'")
        self.assertEqual(len(found["optimizers"]), 4)
        self.assertFalse([item for item in found["optimizers"].values() if "serial" in item or "alias" in item])
        self.assertEqual(found["login"], "not needed", "a Smart Dongle refused the login (for the optimizers' files)")
        self.assertFalse(found["account_given"])


class EmmaChargerTest(unittest.TestCase):
    """HW-25: the EMMA energy manager and the SCharger EV charger, each a device of its own."""

    make, where, value, value_on, set = DriverTest.make, DriverTest.where, DriverTest.value, DriverTest.value_on, DriverTest.set

    def test_pairing_tells_them_apart(self):
        for model in (EMMA, CHARGER, HYBRID_3):
            with self.subTest(model=model):
                mock, driver, _ = self.make(model)
                step = driver.pair_step("confirm_device", {"address": "192.0.2.50"})
                self.assertEqual((step.kind, step.data["model"]), ("done", model))
        mock, driver, _ = self.make(CHARGER)
        step = driver.pair_step("confirm_device", {"address": "modbus://192.0.2.50:502?unit=1"})
        self.assertEqual(step.data["model"], CHARGER, "a charger behind an EMMA: its unit id in the address")
        step = driver.pair_step("confirm_device", {"address": "modbus://192.0.2.50:502?unit=7"})
        self.assertEqual(step.kind, "error", "nothing on that unit")

    def test_the_emma(self):
        mock, driver, device = self.make(EMMA)
        state = driver.read_state(device)
        self.assertEqual([channel.index for channel in state.channels], [1, 2, 3, 4])
        self.assertEqual(self.value(driver, device, "PV power"), 6200)
        self.assertEqual(self.value(driver, device, "Grid power (+ export, − import)"), 1700)
        self.assertEqual(self.value(driver, device, "Battery state of charge"), 62.0)
        self.assertEqual(self.value(driver, device, "PV yield in total"), 13260.7, "a 64-bit counter")
        self.assertEqual(self.value(driver, device, "Devices it found (unit: model)"),
                         "1: SUN2000-10KTL-M1; 3: FusionCharge AC22KT", "the units to add the others by")
        self.assertEqual(self.value_on(driver, device, "Active power (+ export)", 4), -900, "the external meter")
        self.assertEqual(self.value(driver, device, "Time-of-use periods"), "00:00-06:00/1234567/+")
        self.set(driver, device, "Battery working mode", "fully_fed_to_grid")
        self.assertEqual(self.value(driver, device, "Battery working mode"), "fully_fed_to_grid")
        self.assertEqual(self.value_on(driver, device, "Battery power (+ charge, − discharge)", 2), 0)
        self.set(driver, device, "Export control", "limited_w")
        self.set(driver, device, "Export limit (W)", 2000)
        self.assertEqual(self.value(driver, device, "Grid power (+ export, − import)"), 2000)
        self.set(driver, device, "Time-of-use periods", "01:00-05:00/12345/+")
        self.assertEqual(self.value(driver, device, "Time-of-use periods"), "01:00-05:00/12345/+")
        self.set(driver, device, "Peak shaving", "active_power")
        self.set(driver, device, "Peak shaving periods", "00:00-24:00/1234567/5000W")
        self.assertEqual(self.value(driver, device, "Peak shaving periods"), "00:00-24:00/1234567/5000W")
        self.set(driver, device, "Three-phase imbalance control", True)
        self.assertIs(self.value(driver, device, "Three-phase imbalance control"), True)
        with self.assertRaises(DriverError):
            self.set(driver, device, "Time-of-use periods", "05:00-01:00/1/+")
        mock.simulate("night")
        self.assertEqual(self.value(driver, device, "PV power"), 0)

    def test_the_charger(self):
        mock, driver, device = self.make(CHARGER)
        self.assertEqual(self.value(driver, device, "Status"), "standby")
        mock.simulate("plug_in")
        self.assertEqual(self.value(driver, device, "Status"), "charging")
        self.assertEqual(self.value(driver, device, "Charging power"), 11.0, "16 A on three phases, 11 kW from the grid")
        self.assertEqual(self.value(driver, device, "Planned departure"), "2026-12-08 07:00:00")
        self.set(driver, device, "Highest power from the grid", 22)
        self.assertEqual(self.value(driver, device, "Current L1"), 16.0)
        self.set(driver, device, "Highest charging current", 10)
        self.assertEqual(self.value(driver, device, "Charging power"), 6.9)
        self.set(driver, device, "Three-phase charging", False)
        self.assertEqual(self.value(driver, device, "Charging power"), 2.3)
        self.set(driver, device, "Charging mode", "green")
        self.assertEqual(self.value(driver, device, "Charging mode"), "green")
        self.set(driver, device, "Cable lock mode", "always")
        self.set(driver, device, "Random delay before charging", True)
        self.assertIs(self.value(driver, device, "Random delay before charging"), True)
        self.set(driver, device, "Dynamic power limit", 7.4)
        self.assertEqual(self.value(driver, device, "Dynamic power limit"), 7.4)
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Highest charging current", 32.5)
        self.assertEqual(caught.exception.code, "invalid_value")
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Orderly charging power", 0.5)
        self.assertEqual(caught.exception.code, "invalid_value", "below the charger's lowest power")
        mock.simulate("unplug")
        self.assertEqual(self.value(driver, device, "Status"), "standby")
        self.assertIsNone(self.value(driver, device, "Planned departure"))

    def test_behind_an_emma_on_its_unit(self):
        mock = MockHuawei(CHARGER)
        mock.part.unit = 3
        driver = HuaweiDriver(connection_factory=lambda address: MockConnection(mock))
        device = {"id": "c3", "address": "modbus://192.0.2.50:502?unit=3", "product": CHARGER}
        mock.simulate("plug_in")
        self.assertEqual(self.value(driver, device, "Status"), "charging", "the connector on unit 4")
        self.set(driver, device, "Highest charging current", 8)
        self.assertEqual(self.value(driver, device, "Current L1"), 8.0)


if __name__ == "__main__":
    unittest.main()
