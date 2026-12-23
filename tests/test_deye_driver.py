"""The Deye driver: the Solarman V5 and Modbus RTU frames, the register values, the time-of-use program line and the
logger's discovery answer (protocol); the real link (V5 over TCP to the mock's local logger: the serial asked by UDP,
the logger's own frames skipped, a wrong serial, a sleeping inverter, a closed port); and the driver on its mock for
every model: the readings, the export settings, the battery's settings and programs, grid charging, peak shaving,
switching off, a microinverter's limit, a high-voltage hybrid's coarser values, three lost reads before offline,
discovery, pairing and diagnostics."""

import json
import socket
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers._core.mock import MockConnection  # noqa: E402
from drivers._core.schema import capability_from  # noqa: E402
from drivers.deye import models_build, protocol  # noqa: E402
from drivers.deye import registers as maps  # noqa: E402
from drivers.deye.connection import DeyeConnection, split_address  # noqa: E402
from drivers.deye.driver import DeyeDriver  # noqa: E402
from drivers.deye.mock import HYBRID_1, HYBRID_3, MICRO, STRING, MockDeye, MockDeyeServer  # noqa: E402
from drivers.goodwe import protocol as goodwe_protocol  # noqa: E402
from drivers.goodwe.driver import GoodweDriver  # noqa: E402

MODELS = [model["name"] for model in json.loads((Path(__file__).resolve().parents[1] / "drivers/deye/models.json")
                                                .read_text(encoding="utf-8"))["models"]]
PROGRAMS = "00:00/3000/80/grid; 05:00/3000/30/-; 09:00/5000/20/-; 17:00/5000/30/-; 21:00/5000/40/-; 23:00/3000/80/grid"


class ProtocolTest(unittest.TestCase):
    def test_rtu_and_v5_frames(self):
        frame = protocol.rtu(1, protocol.read_pdu(0x0003, 5))
        self.assertEqual(frame.hex(), "010300030005" + "%04x" % int.from_bytes(frame[-2:], "big"))
        self.assertEqual(protocol.unrtu(frame), (1, protocol.read_pdu(3, 5)))
        self.assertEqual(protocol.crc16(bytes.fromhex("010300000001")), 0x0A84)   # known: 01 03 00 00 00 01 84 0A
        with self.assertRaises(ValueError):
            protocol.unrtu(frame[:-1] + b"\x00")
        request = protocol.v5_request(2712345678, 7, frame)
        self.assertEqual(request[0], 0xA5)
        self.assertEqual(request[3:5], b"\x10\x45")
        self.assertEqual(protocol.v5_size(request[:3]), len(request))
        control, sequence, serial, payload = protocol.v5_parse(request)
        self.assertEqual((control, sequence, serial), (0x4510, 7, 2712345678))
        self.assertEqual(protocol.v5_question(payload), frame)
        answer = protocol.v5_response(2712345678, 7, protocol.rtu(1, b"\x03\x02\x00\x2a"))
        self.assertEqual(protocol.unrtu(protocol.v5_answer(protocol.v5_parse(answer)[3]))[1], b"\x03\x02\x00\x2a")
        with self.assertRaises(protocol.NoAnswer):
            protocol.v5_answer(protocol.v5_parse(protocol.v5_response(1, 1, b""))[3])
        with self.assertRaises(ValueError):
            protocol.v5_parse(answer[:-2] + bytes([(answer[-2] + 1) & 0xFF, 0x15]))
        self.assertEqual(protocol.write_pdu(0x00F4, [2])[0], 16, "always function 16")

    def test_values(self):
        table = [maps.R("energy", (0, 2), "u32", 10, "E"), maps.R("power", 1, "i16", 1, "P"),
                 maps.R("temp", 3, "t10", 1, "T"), maps.R("micro", 4, "t100", 1, "M"),
                 maps.R("serial", (5, 6, 7, 8, 9), "text", 1, "S"), maps.R("state", 10, "enum", 1, "St", enum=maps.WORK_MODES),
                 maps.R("on", 11, "flag", 1, "On", on=1, off=2), maps.R("peak", 12, "bit", 1, "Peak", bit=4),
                 maps.R("coupling", 12, "bits", 1, "C", enum=maps.AC_COUPLING_1), maps.R("firmware", (13, 14), "version", 1, "F"),
                 maps.R("clock", (15, 16, 17), "clock", 1, "Clock"), maps.R("mppts", 18, "mppts", 1, "M"),
                 maps.R("phases", 18, "phases", 1, "P"), maps.R("serial2", (19, 20), "text_swapped", 1, "S2"),
                 maps.R("sell", 21, "u16", 1, "Sell", hv=0.1)]
        values = {"energy": 70000.5, "power": -1234, "temp": 24.5, "micro": 39.5, "serial": "2300000001",
                  "state": "zero_export_to_ct", "on": False, "peak": True, "coupling": "load", "firmware": "1.0.5.6-3.3.2.0",
                  "clock": "2026-06-21 12:34:56", "mppts": 2, "phases": 3, "serial2": "AB12", "sell": 2500}
        words = protocol.encode(table, values, high_voltage=True)
        self.assertEqual(words[0], 700005 & 0xFFFF, "the low word first")
        self.assertEqual((words[11], words[12], words[18], words[21]), (2, 1 << 4 | 1 << 7, 0x0203, 250))
        self.assertEqual(words[19], 0x4241, "a swapped text's bytes the other way round")
        self.assertEqual(protocol.decode(table, words, high_voltage=True), values)
        self.assertEqual(protocol.decode(table, {1: 5}), {"power": 5}, "a reading whose words are missing is left out")
        self.assertEqual(protocol.encode_field(table[7], False, [0xFFFF]), [0xFFEF], "a bit keeps the others")
        self.assertEqual(protocol.encode_field(table[8], "none", [0xFFFF]), [0xFF3F])
        self.assertEqual(protocol.decode(table[5:6], {10: 9}), {"state": "unknown"})
        for field, wrong in ((table[5], "sell_everything"), (table[8], "both"), (table[10], "2026-13-01 00:00")):
            with self.assertRaises(ValueError):
                protocol.encode_field(field, wrong)
        self.assertEqual(protocol.plan([0, 1, 2, 19, 200, 201]), [(0, 20), (200, 2)])
        self.assertTrue(all(count <= protocol.MAX_READ for _, count in protocol.plan(list(range(0, 300, 3)))))
        rated = protocol.decode([maps.R("rated_power", (0, 1), "u32", 10, "R")], {0: 120000 & 0xFFFF, 1: 120000 >> 16})
        self.assertEqual(repr(rated["rated_power"]), "12000", "whole watts, not 12000.0")
        self.assertEqual(protocol.faults_of({"fault_1": 1 << 12, "fault_4": 1}), "F13, F49")
        self.assertEqual(protocol.faults_of({}), "–")
        self.assertEqual(protocol.voltages_text(protocol.parse_voltages("49; 49.5; 50; 51; 52; 53")), "49; 49.5; 50; 51; 52; 53")
        with self.assertRaises(ValueError):
            protocol.parse_voltages("49; 49")

    def test_every_register_once_and_models_json_made_from_the_tables(self):
        """A register holds one value (bits of one word excepted); models.json is what the tables make of it, and
        no shipped capability is lost."""
        for family, fields in maps.FIELDS.items():
            with self.subTest(family=family):
                taken = {}
                for field in fields:
                    for word in maps.word_list(field):
                        other = taken.setdefault(word, field)
                        shared = {other.kind, field.kind} <= {"bit", "bits", "mppts", "phases", "enum"} and other.kind != field.kind \
                            or {other.kind, field.kind} <= {"bit"}
                        self.assertTrue(other is field or shared, "%s and %s on 0x%04X" % (other.id, field.id, word))
                ids = [field.id for field in fields]
                self.assertEqual(len(ids), len(set(ids)), "a field id once")
        shipped = json.loads(models_build.MODELS.read_text(encoding="utf-8"))
        self.assertEqual(models_build.build(shipped), shipped, "python -m drivers.deye models")
        self.assertEqual(models_build.missing(shipped, models_build.build(shipped)), [])

    def test_programs_and_days(self):
        rows = protocol.parse_programs(PROGRAMS)
        self.assertEqual(rows["time"], [0, 500, 900, 1700, 2100, 2300])
        self.assertEqual(rows["charge"], [1, 0, 0, 0, 0, 1])
        self.assertEqual(protocol.programs_text(rows), PROGRAMS)
        self.assertEqual(protocol.parse_programs(PROGRAMS, tenfold=True)["power"][0], 300)
        for wrong in ("", PROGRAMS.replace("05:00", "25:00"), PROGRAMS.replace("/grid;", "/sun;", 1),
                      PROGRAMS.replace("05:00", "23:30"), PROGRAMS + "; 23:59/0/0/-", PROGRAMS.replace("/80/", "/180/", 1)):
            with self.assertRaises(ValueError):
                protocol.parse_programs(wrong)
        self.assertEqual(protocol.days_word("12345", True), 0x3F, "Monday-Friday and on (Deye's 'weekdays')")
        self.assertEqual(protocol.days_text(0xFF), "1234567")
        with self.assertRaises(ValueError):
            protocol.days_word("8", True)

    def test_discovery_answers(self):
        self.assertEqual(protocol.parse_discovery(b"192.168.1.50,AABBCCDDEEFF,2712345678"),
                         {"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF", "serial": 2712345678})
        self.assertIsNone(protocol.parse_discovery(b"192.168.1.30,AABBCCDDEEFF,Solar-WiFi"))
        driver = DeyeDriver()
        found = driver.discover({"udp_scan": {"ip": "192.168.1.50", "port": 48899,
                                              "data": b"192.168.1.50,AABBCCDDEEFF,2712345678"}})
        self.assertEqual(found["address"], "192.168.1.50")
        self.assertIsNone(driver.discover({"udp_scan": {"data": b"192.168.1.30,AABBCCDDEEFF,Solar-WiFi"}}))
        # The GoodWe driver asks the same question: a Solarman logger's answer (its serial: digits) is not a GoodWe.
        goodwe = GoodweDriver()
        self.assertIsNone(goodwe.discover({"udp_scan": {"data": b"192.168.1.50,AABBCCDDEEFF,2712345678"}}))
        self.assertIsNotNone(goodwe.discover({"udp_scan": {"data": b"192.168.1.30,AABBCCDDEEFF,Solar-WiFi"}}))
        self.assertIsNone(goodwe_protocol.parse_discovery(b"192.168.1.50,AABBCCDDEEFF,2712345678"))

    def test_addresses(self):
        self.assertEqual(split_address("192.0.2.50"), ("192.0.2.50", 8899, None))
        self.assertEqual(split_address(" 192.0.2.50:8900#2712345678 "), ("192.0.2.50", 8900, 2712345678))
        for wrong in ("", ":8899", "host:x", "host#12ab"):
            with self.assertRaises(DriverError):
                split_address(wrong)


class LinkTest(unittest.TestCase):
    def test_the_real_link_to_the_mock_logger(self):
        server = MockDeyeServer(MockDeye(HYBRID_1))
        self.addCleanup(server.close)
        server.chatty = True   # the logger's own heartbeat before each answer: skipped
        links = []
        self.addCleanup(lambda: [link.close() for link in links])

        def factory(address):
            links.append(DeyeConnection(address, timeout=2, discovery_port=server.udp_port))
            return links[-1]
        driver = DeyeDriver(connection_factory=factory)
        address = "127.0.0.1:%d" % server.port
        step = driver.pair_step("confirm_device", {"address": address})
        self.assertEqual(step.kind, "done", step.code)
        self.assertEqual((step.data["model"], step.data["key"]), (HYBRID_1, str(server.serial)),
                         "the logger's serial, asked by UDP, is kept as the key")
        self.assertEqual(step.data["id"], "2300000001")
        device = {"id": "d-real", "address": address, "key": step.data["key"], "product": HYBRID_1}
        self.assertTrue(driver.read_state(device).online)
        where = DriverTest.where(None, driver, device, "Maximum sell power")
        driver.execute(device, where, {"set": {"value": 3500}})
        self.assertEqual(server.device.settings["max_sell_power"], 3500)

    def test_a_logger_that_does_not_tell_its_serial_is_added_with_the_one_given(self):
        """The add-device form's optional field (manifest account, "key" login): the serial off the logger's label."""
        server = MockDeyeServer(MockDeye(STRING))
        self.addCleanup(server.close)
        driver = DeyeDriver()  # the real link; the UDP question goes to the default port, where nobody answers
        self.addCleanup(lambda: [link.close() for link in driver._links.values()])
        address = "127.0.0.1:%d" % server.port
        given = json.dumps({"username": "", "password": " %d " % server.serial})
        step = driver.pair_step("confirm_device", {"address": address, "key": given})
        self.assertEqual(step.kind, "done", step.code)
        self.assertEqual((step.data["model"], step.data["key"]), (STRING, str(server.serial)), "kept as its digits")
        device = {"id": "d-given", "address": address, "key": given, "product": STRING}  # as the settings give it anew
        self.assertTrue(driver.read_state(device).online)
        for wrong in ("SN-12", json.dumps({"username": "", "password": "12ab"}), "{not json", str(2 ** 32)):
            with self.subTest(wrong=wrong):
                self.assertEqual(driver.pair_step("confirm_device", {"address": address, "key": wrong}).code, "invalid_value")
        self.assertEqual((DeyeDriver.serial_of(""), DeyeDriver.serial_of(None), DeyeDriver.serial_of("2712345678")),
                         (None, None, "2712345678"))

    def test_wrong_serial_silence_sleep_and_a_closed_port(self):
        server = MockDeyeServer(MockDeye(STRING))
        self.addCleanup(server.close)
        wrong = DeyeConnection("127.0.0.1:%d#1234" % server.port, timeout=0.3)
        self.addCleanup(wrong.close)
        with self.assertRaises(DriverError) as caught:
            wrong.request({"pdu": protocol.read_pdu(0, 1)})
        self.assertEqual(caught.exception.code, "timeout", "a logger ignores a frame with another serial")
        right = DeyeConnection("127.0.0.1:%d#%d" % (server.port, server.serial), timeout=1)
        self.addCleanup(right.close)
        self.assertEqual(protocol.registers(right.request({"pdu": protocol.read_pdu(0, 1)}), 1), [0x0200])
        server.device.simulate("night")
        with self.assertRaises(DriverError) as caught:
            right.request({"pdu": protocol.read_pdu(0, 1)})
        self.assertEqual(caught.exception.code, "timeout", "the logger answers without the sleeping inverter")
        spare = socket.socket()
        spare.bind(("127.0.0.1", 0))
        port = spare.getsockname()[1]
        spare.close()
        closed = DeyeConnection("127.0.0.1:%d#1" % port, timeout=0.5)
        with self.assertRaises(DriverError) as caught:
            closed.request({"pdu": protocol.read_pdu(0, 1)})
        self.assertEqual(caught.exception.code, "unreachable")
        nobody = DeyeConnection("127.0.0.1:%d" % port, timeout=0.3, discovery_port=port)
        with self.assertRaises(DriverError) as caught:
            nobody.request({"pdu": protocol.read_pdu(0, 1)})
        self.assertEqual(caught.exception.code, "unreachable", "no serial: the logger did not tell it")
        with self.assertRaises(DriverError):
            right.request({"other": 1})


def register(model, name):
    family = {HYBRID_1: "hybrid1", HYBRID_3: "hybrid3", STRING: "string", MICRO: "micro"}[model]
    return maps.word_list(next(field for field in maps.FIELDS[family] if field.id == name))[0]


def record(model, device_id="d1"):
    return {"id": device_id, "address": "192.0.2.50", "key": "2700000001", "product": model}


class DriverTest(unittest.TestCase):
    def make(self, model, **options):
        device = MockDeye(model, **options)
        driver = DeyeDriver(connection_factory=lambda address: MockConnection(device))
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

    def test_every_model_reads_its_parts(self):
        channels = {HYBRID_1: [1, 2, 3, 4], HYBRID_3: [1, 2, 3, 4, 11, 12], STRING: [1], MICRO: [1]}
        for model in MODELS:
            with self.subTest(model=model):
                mock, driver, device = self.make(model)
                state = driver.read_state(device)
                self.assertTrue(state.online)
                self.assertEqual([channel.index for channel in state.channels], channels[model])
                self.assertEqual(self.value(driver, device, "Inverter state"), "normal")
                self.assertEqual(self.value(driver, device, "Faults"), "–")
                self.assertGreater(self.value(driver, device, "PV1 power"), 0)
                self.assertGreater(self.value(driver, device, "PV power"), 0)
                self.assertTrue(self.value(driver, device, "Inverter running"))
        _, driver, device = self.make(HYBRID_1)
        self.assertEqual(self.value(driver, device, "House consumption"), 1400)
        self.assertEqual(self.value(driver, device, "Battery voltage"), 52.4)
        self.assertEqual(self.value(driver, device, "Time-of-use programs (HH:MM/W/SoC %/charge; …)"), PROGRAMS)

    def test_export_settings(self):
        mock, driver, device = self.make(HYBRID_3)
        self.assertEqual(self.value(driver, device, "Grid power (+ import, − export)"), -3760)
        self.set(driver, device, "Maximum sell power", 2000)
        self.assertEqual(self.value(driver, device, "Grid power (+ import, − export)"), -2000)
        self.set(driver, device, "Solar sell", False)
        self.assertEqual(self.value(driver, device, "Grid power (+ import, − export)"), 20, "zero export keeps 20 W")
        self.assertFalse(self.value(driver, device, "Solar sell"))
        self.set(driver, device, "Work mode", "selling_first")
        self.assertEqual(mock.settings["work_mode"], "selling_first")
        self.assertEqual(self.value(driver, device, "Work mode"), "selling_first")
        with self.assertRaises(DriverError):
            self.set(driver, device, "Work mode", "sell_everything")

    def test_battery_settings_programs_and_grid_charging(self):
        mock, driver, device = self.make(HYBRID_1)
        self.set(driver, device, "Maximum charge current", 20)
        self.assertEqual(self.value(driver, device, "Battery power (+ discharge, − charge)"), -1048, "20 A × 52.4 V")
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Battery low level", 5)
        self.assertEqual(caught.exception.code, "invalid_value", "shutdown ≤ low ≤ restart")
        self.set(driver, device, "Battery low level", 18)
        self.assertEqual(mock.settings["battery_low_soc"], 18)
        self.set(driver, device, "Energy pattern", "battery_first")
        self.assertEqual(mock.settings["energy_pattern"], "battery_first")
        programs = "00:00/3000/90/grid; 06:00/3000/30/-; 11:00/2000/90/grid; 14:00/5000/30/-; 20:00/5000/40/-; 23:00/3000/80/both"
        self.set(driver, device, "Time-of-use programs (HH:MM/W/SoC %/charge; …)", programs)
        self.assertEqual(self.value(driver, device, "Time-of-use programs (HH:MM/W/SoC %/charge; …)"), programs)
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Time-of-use programs (HH:MM/W/SoC %/charge; …)", "00:00/1/2/-")
        self.assertEqual(caught.exception.code, "invalid_value")
        self.set(driver, device, "Time-of-use days (1 = Monday … 7 = Sunday)", "1234567")
        self.set(driver, device, "Time of use", True)
        self.assertEqual(mock.words[maps.HYBRID1_TOU], 0xFF)
        self.set(driver, device, "Charge from the grid", True)
        self.assertEqual(self.value(driver, device, "Battery power (+ discharge, − charge)"), -1048,
                         "the noon program charges from the grid (20 A)")
        self.set(driver, device, "Time-of-use days (1 = Monday … 7 = Sunday)", "67")
        self.assertEqual(mock.words[maps.HYBRID1_TOU], 0xC1, "the days change, time of use stays on")

    def test_peak_shaving_and_switching_off(self):
        mock, driver, device = self.make(HYBRID_3)
        mock.simulate("evening")
        self.assertEqual(self.value(driver, device, "Grid power (+ import, − export)"), 9500 - 5240,
                         "load first: the battery gives what it can (100 A)")
        self.set(driver, device, "Maximum discharge current", 20)
        self.set(driver, device, "Grid peak shaving power", 7000)
        self.set(driver, device, "Grid peak shaving", True)
        self.assertEqual(mock.words[register(HYBRID_3, "grid_peak_shaving")], 1 << 4, "a three-phase hybrid's grid peak shaving is bit 4 (not 8)")
        self.assertEqual(self.value(driver, device, "Grid peak shaving"), True)
        self.assertEqual(self.value(driver, device, "Grid power (+ import, − export)"), 9500 - 1048,
                         "peak shaving: the battery is still capped by its discharge current")
        self.set(driver, device, "Inverter running", False)
        self.assertEqual(mock.words[register(HYBRID_3, "inverter_on")], 2, "off is 2")
        self.assertFalse(self.value(driver, device, "Inverter running"))
        self.assertEqual(self.value(driver, device, "PV power"), 0)

    def test_a_microinverters_limit(self):
        mock, driver, device = self.make(MICRO)
        self.set(driver, device, "Output power limit", 50)
        self.assertEqual(mock.settings["active_power_limit"], 50)
        self.assertEqual(self.value(driver, device, "Output power"), 400)
        self.assertEqual(self.value(driver, device, "Output power limit"), 50)
        with self.assertRaises(DriverError):
            self.set(driver, device, "Output power limit", 150)

    def test_a_high_voltage_hybrid_counts_coarser(self):
        mock, driver, device = self.make(HYBRID_3, high_voltage=True)
        self.assertEqual(self.value(driver, device, "Battery voltage"), 419.2)
        self.assertEqual(self.value(driver, device, "Battery power (+ discharge, − charge)"), -5240)
        self.assertEqual(self.value(driver, device, "PV1 power"), 5200)
        self.set(driver, device, "Maximum sell power", 2500)
        self.assertEqual(mock.words[register(HYBRID_3, "max_sell_power")], 250, "written in 10 W")
        self.assertEqual(self.value(driver, device, "Maximum sell power"), 2500)
        self.assertIn("/3000/", self.value(driver, device, "Time-of-use programs (HH:MM/W/SoC %/charge; …)"))

    def test_a_string_inverter_sleeps_at_night_counters_kept(self):
        mock, driver, device = self.make(STRING)
        total = self.value(driver, device, "Total yield")
        mock.simulate("night")
        for _ in range(2):
            self.assertTrue(driver.read_state(device).online)
        state = driver.read_state(device)
        self.assertFalse(state.online)
        self.assertEqual(state.problem, "timeout")
        self.assertEqual(driver._systems[device["id"]].readings["total_yield"], total)
        driver.today = lambda: date.today() + timedelta(days=1)
        driver.read_state(device)
        self.assertEqual(driver._systems[device["id"]].readings["daily_yield"], 0)
        mock.simulate("day")
        self.assertTrue(driver.read_state(device).online)

    def test_single_phase_string_inverter_hides_l2_l3(self):
        mock, driver, device = self.make(STRING)
        mock.phases = 1
        state = driver.read_state(device)
        labels = {item.options.get("label") for channel in state.channels for item in channel.capabilities}
        self.assertIn("Grid L1 voltage", labels)
        self.assertNotIn("Grid L2 voltage", labels)

    def test_simulations(self):
        mock, driver, device = self.make(HYBRID_1)
        mock.simulate("fault")
        self.assertEqual(self.value(driver, device, "Faults"), "F13")
        self.assertEqual(self.value(driver, device, "Inverter state"), "fault")
        mock.simulate("fault_cleared")
        mock.simulate("outage")
        self.assertEqual(self.value(driver, device, "Grid power (+ import, − export)"), 0)
        mock.simulate("grid_back")
        mock.simulate("clouds")
        self.assertEqual(self.value(driver, device, "PV power"), 1560)
        with self.assertRaises(DriverError):
            mock.simulate("nonsense")
        self.assertNotIn("outage", [item["id"] for item in MockDeye(MICRO).simulations()])

    def test_readings_cannot_be_set(self):
        _, driver, device = self.make(HYBRID_1)
        with self.assertRaises(DriverError):
            self.set(driver, device, "House consumption", 1)

    def test_pairing(self):
        for model in MODELS:
            with self.subTest(model=model):
                driver = DeyeDriver(connection_factory=lambda address, model=model: MockConnection(MockDeye(model)))
                step = driver.pair_step("confirm_device", {"address": " 192.0.2.50 ", "key": "2700000001"})
                self.assertEqual(step.kind, "done")
                self.assertEqual(step.data["model"], model)
                self.assertEqual(step.data["key"], "2700000001")
        unknown = MockDeye(HYBRID_1)
        unknown.device_type = 0x0103   # an off-grid inverter: not known
        driver = DeyeDriver(connection_factory=lambda address: MockConnection(unknown))
        self.assertEqual(driver.pair_step("confirm_device", {"address": "192.0.2.50"}).code, "unsupported")
        offline = DeyeDriver(connection_factory=lambda address: MockConnection(MockDeye(), offline=True))
        self.assertEqual(offline.pair_step("confirm_device", {"address": "192.0.2.50"}).code, "unreachable")
        self.assertEqual(offline.pair_step("confirm_device", {"address": ""}).code, "invalid_value")
        self.assertEqual(offline.pair_step("other", {}).code, "unsupported")

    def test_the_generator_port(self):
        mock, driver, device = self.make(HYBRID_1)
        mock.simulate("evening")
        before = self.value(driver, device, "Grid power (+ import, − export)")
        mock.simulate("generator_on")
        self.assertTrue(self.value(driver, device, "Generator running"))
        self.assertEqual(driver.read_state(device).capability(Address("d1", 4, "power_meter", 1)).state["power"], 3000)
        self.assertEqual(self.value(driver, device, "Grid power (+ import, − export)"), before - 3000)
        self.assertEqual(self.value(driver, device, "GEN port use"), "generator")
        self.set(driver, device, "AC coupling", "load")
        self.set(driver, device, "Generator input", False)
        word = mock.words[register(HYBRID_1, "meter")]
        self.assertEqual(word, 1 | 1 << 7, "the meter's bit stays, load-side coupling (bit 7), no generator input (13)")
        self.assertEqual(self.value(driver, device, "AC coupling"), "load")
        self.set(driver, device, "Grid peak shaving", True)
        self.assertEqual(mock.words[register(HYBRID_1, "grid_peak_shaving")] >> 8 & 1, 1, "bit 8 on a single-phase one")

    def test_battery_packs_of_a_three_phase_hybrid(self):
        mock, driver, device = self.make(HYBRID_3)
        state = driver.read_state(device)
        packs = [channel for channel in state.channels if channel.index > 10]
        self.assertEqual([(channel.index, channel.label) for channel in packs],
                         [(11, "Battery pack 1"), (12, "Battery pack 2")], "as many as the BMS reports")
        self.assertEqual(state.capability(self.where(driver, device, "Charge cycles", 11)).state["value"], 113)
        self.assertEqual(state.capability(self.where(driver, device, "State of charge", 12)).state["value"], 58)

    def test_worked_out_values(self):
        mock, driver, device = self.make(HYBRID_1)
        self.assertEqual(self.value(driver, device, "Battery state"), "charging")
        self.assertEqual(self.value(driver, device, "PV power"), 5200)
        self.assertEqual(self.value(driver, device, "Losses today"), 0.8, "2.3 + 18.7 + 3.1 − 7.9 − 11.2 − 4.2")
        full = 200 * 48 / 1000
        self.assertEqual(self.value(driver, device, "Charge cycles in total"), round(2876.5 / full, 2))
        self.assertEqual(self.value(driver, device, "State of health (estimated)"),
                         round(100 - 2876.5 / full / (6000 * 0.05), 2))
        self.assertIsNone(self.value(driver, device, "Usable capacity (estimated)"), "not learnt yet")
        mock.simulate("evening")
        self.assertEqual(self.value(driver, device, "Battery state"), "discharging")
        for soc, counter in ((48, 2651.2), (38, 2652.2), (36, 2652.4)):   # 1 kWh for each 10 %: 10 kWh
            mock.soc, mock.energy["battery_total_discharge"] = soc, counter
            driver.read_state(device)
        self.assertEqual(self.value(driver, device, "Usable capacity (estimated)"), 10.0)

    def test_settings_the_controller_keeps(self):
        mock, driver, device = self.make(HYBRID_1)
        answer = self.set(driver, device, "Battery nominal voltage", 51.2)
        self.assertEqual(answer["remember"], {"battery_nominal_voltage": 51.2}, "nothing goes to the inverter")
        device["battery_nominal_voltage"] = 51.2   # the controller gives it back in the record
        self.assertEqual(self.value(driver, device, "Battery nominal voltage"), 51.2)
        self.assertEqual(self.value(driver, device, "Charge cycles in total"), round(2876.5 / (200 * 51.2 / 1000), 2))
        with self.assertRaises(DriverError):
            self.set(driver, device, "Battery rated cycles", 50)

    def test_installers_settings_and_buttons(self):
        models = json.loads(models_build.MODELS.read_text(encoding="utf-8"))["models"]
        installer = {model["name"]: {raw["label"] for channel in model["channels"] for raw in channel["capabilities"]
                                     if raw.get("installer")} for model in models}
        for model in MODELS:
            self.assertIn("Grid voltage protection: high" if model != STRING else "Self-check time", installer[model])
        self.assertNotIn("Maximum sell power", installer[HYBRID_1])
        mock, driver, device = self.make(MICRO)
        self.set(driver, device, "Grid voltage protection: high", 260)
        self.assertEqual(mock.settings["grid_voltage_high"], 260)
        driver.execute(device, self.where(driver, device, "Initialize the communication board's EEPROM"), {"action": "press"})
        self.assertEqual(mock.eeprom, 2)
        _, hybrid, hybrid_device = self.make(HYBRID_1)
        with self.assertRaises(DriverError):
            hybrid.execute(hybrid_device, Address("d1", 1, "button", 2), {"action": "press"})

    def test_the_clock(self):
        mock, driver, device = self.make(HYBRID_3)
        self.assertEqual(self.value(driver, device, "Inverter clock (YYYY-MM-DD HH:MM:SS)"), "2026-06-21 12:00:00")
        driver.now = lambda: datetime(2026, 12, 8, 9, 30, 5)
        driver.execute(device, self.where(driver, device, "Set the clock to now"), {"action": "press"})
        self.assertEqual(mock.clock, "2026-12-08 09:30:05")
        self.set(driver, device, "Inverter clock (YYYY-MM-DD HH:MM:SS)", "2026-12-08 10:00")
        self.assertEqual(mock.clock, "2026-12-08 10:00:00")
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Inverter clock (YYYY-MM-DD HH:MM:SS)", "tomorrow")
        self.assertEqual(caught.exception.code, "invalid_value")

    def test_unused_strings_and_phases_are_left_out(self):
        mock, driver, device = self.make(HYBRID_1)
        labels = {item.options.get("label") for channel in driver.read_state(device).channels
                  for item in channel.capabilities}
        self.assertIn("PV2 voltage", labels)
        self.assertNotIn("PV3 voltage", labels, "two MPPTs")
        self.assertNotIn("Grid L2 voltage", labels, "one phase")

    def test_battery_voltages_and_time_of_use_voltages(self):
        mock, driver, device = self.make(HYBRID_3, high_voltage=True)
        self.assertEqual(self.value(driver, device, "Battery low voltage"), 380)
        with self.assertRaises(DriverError) as caught:
            self.set(driver, device, "Battery low voltage", 450)
        self.assertEqual(caught.exception.code, "invalid_value", "shutdown ≤ low ≤ restart")
        self.set(driver, device, "Time-of-use battery voltages (V; …)", "400; 400; 395; 390; 390; 400")
        self.assertEqual(self.value(driver, device, "Time-of-use battery voltages (V; …)"), "400; 400; 395; 390; 390; 400")
        self.assertEqual(mock.programs["voltage"][0], 4000, "0.1 V on a high-voltage one")

    def test_diagnostics_hide_the_serial(self):
        _, driver, device = self.make(HYBRID_3)
        driver.read_state(device)
        found = driver.diagnostics(device)
        self.assertNotIn("serial_number", found["readings"])
        self.assertEqual(found["device_type"], "0x0500")
        self.assertTrue(found["logger_serial_known"])
        self.assertNotIn("2700000001", json.dumps(found))


if __name__ == "__main__":
    unittest.main()
