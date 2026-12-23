"""The P1 meter driver: the telegrams (CRC, framing, encryption, parsing, the variants), the real link (TCP to the
mock's P1 reader, a serial port through a pseudo-terminal), and the driver on its mock for every model."""

import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers._core.mock import MockConnection  # noqa: E402
from drivers.p1 import protocol  # noqa: E402
from drivers.p1.connection import P1Connection, is_network, serial_path  # noqa: E402
from drivers.p1.driver import P1Driver, read_record_key, record_key  # noqa: E402
from drivers.p1.mock import DEFAULT_KEY, MockP1, MockP1Server  # noqa: E402

MODELS = [model["name"] for model in json.loads((Path(__file__).resolve().parents[1] / "drivers/p1/models.json")
                                                .read_text(encoding="utf-8"))["models"]]
KEY = bytes.fromhex(DEFAULT_KEY)


def plain(meter):
    raw = meter.telegram()
    return protocol.decrypt(raw, meter.key) if raw[:1] == b"\xdb" else raw


class ProtocolTest(unittest.TestCase):
    def test_crc16_arc(self):
        self.assertEqual(protocol.crc16(b"123456789"), 0xBB3D)  # the CRC-16/ARC check value

    def test_gcm_matches_the_package_and_runs_without_it(self):
        """AES-128-GCM: the same as `cryptography`'s; and in plain Python (the browser's Python, no package), a
        mock's encrypted frame opens and a wrong key is told."""
        from unittest import mock as patching

        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        key, iv, aad = bytes(range(16)), bytes(range(12)), b"\x30" + protocol.AUTH_KEY
        for size in (0, 15, 16, 700):
            data = os.urandom(size)
            sealer = Cipher(algorithms.AES(key), modes.GCM(iv)).encryptor()
            sealer.authenticate_additional_data(aad)
            sealed = sealer.update(data) + sealer.finalize()
            self.assertEqual(protocol.gcm(key, iv, aad, data), (sealed, sealer.tag))
            self.assertEqual(protocol.gcm(key, iv, aad, sealed, decrypt=True), (data, sealer.tag))
        meter = MockP1("Sagemcom T210-D-R (encrypted)")
        frame = meter.telegram()
        with patching.patch.object(protocol, "_aes_block", lambda key: protocol._PlainAes(key).encrypt):
            self.assertTrue(protocol.decrypt(frame, meter.key).startswith(b"/"))
            with self.assertRaises(ValueError):
                protocol.decrypt(frame, bytes(16))

    def test_telegram_round_trip_and_crc(self):
        raw = protocol.telegram("XMX5\\TEST", ["1-0:1.7.0(01.193*kW)", "0-0:96.14.0(0002)"])
        self.assertTrue(protocol.checked(raw))
        header, objects = protocol.parse(raw)
        self.assertEqual(header, "XMX5\\TEST")
        self.assertEqual(objects["1-0:1.7.0"], ["01.193*kW"])
        broken = raw.replace(b"01.193", b"01.194")
        with self.assertRaises(ValueError):
            protocol.parse(broken)

    def test_split_drops_noise_and_keeps_the_rest(self):
        one = protocol.telegram("A", ["1-0:1.7.0(00.100*kW)"])
        two = protocol.telegram("B", ["1-0:1.7.0(00.200*kW)"])
        found, rest = protocol.split(b"!AB12\r\n0-0:96(junk)\r\n" + one + two + two[:20])
        self.assertEqual(found, [one, two])
        self.assertEqual(rest, two[:20])

    def test_encryption_round_trip_and_wrong_key(self):
        raw = protocol.telegram("Lux5\\X", ["1-0:1.7.0(00.100*kW)"])
        frame = protocol.encrypt(raw, KEY, b"ABCDEFGH", 7)
        found, rest = protocol.split_encrypted(b"\x00\x01" + frame + frame[:9])
        self.assertEqual(found, [frame])
        self.assertEqual(rest, frame[:9])
        self.assertEqual(protocol.decrypt(frame, KEY), raw)
        with self.assertRaises(ValueError):
            protocol.decrypt(frame, bytes(16))

    def test_every_variant_is_recognised(self):
        for name in MODELS:
            meter = MockP1(model=name)
            raw = plain(meter)
            header, objects = protocol.parse(raw)
            self.assertEqual(protocol.recognise(header, objects, protocol.has_checksum(raw), meter.version in protocol.ENCRYPTED),
                             meter.version, name)

    def test_readings_dsmr5(self):
        meter = MockP1(model="DSMR 5 smart meter")
        found = protocol.readings("5", *protocol.parse(plain(meter)))
        self.assertEqual(found["power_drawn"], 505.0)       # 230 + 180 + 95 W, sent as kW
        self.assertEqual(found["net_power"], 505.0)
        self.assertEqual(found["active_tariff"], "normal")   # 0002 is the normal tariff
        self.assertEqual(found["mbus1_kind"], "gas")
        self.assertEqual(found["mbus2_kind"], "water")
        self.assertEqual(found["mbus3_kind"], "heat")
        self.assertEqual(found["equipment"], "E0000000000000001")  # hex-encoded in the telegram
        self.assertEqual(found["l2_sags"], 1)
        self.assertTrue(found["timestamp"].endswith("+01:00"))

    def test_tariff_codes_are_swapped_in_belgium_and_at_eon(self):
        for name, version in (("Belgian smart meter (Fluvius, DSMR 5B)", "5B"), ("E.ON Hungary smart meter", "5EONHU")):
            meter = MockP1(model=name)
            self.assertEqual(protocol.readings(version, *protocol.parse(plain(meter)))["active_tariff"], "normal", name)
            meter.simulate("night")
            self.assertEqual(protocol.readings(version, *protocol.parse(plain(meter)))["active_tariff"], "low", name)

    def test_dsmr22_gas_on_its_second_line(self):
        found = protocol.readings("2.2", *protocol.parse(plain(MockP1(model="DSMR 2.2 / 3 smart meter"))))
        self.assertAlmostEqual(found["mbus1_reading"], 1834.527, places=3)
        self.assertEqual(found["mbus1_valve"], 1)

    def test_belgian_peaks(self):
        found = protocol.readings("5B", *protocol.parse(plain(MockP1(model="Belgian smart meter (Fluvius, DSMR 5B)"))))
        self.assertEqual(found["last_month_peak"], 3100.0)
        self.assertIn("month_peak", found)
        self.assertIn("average_demand", found)

    def test_eon_hungary(self):
        found = protocol.readings("5EONHU", *protocol.parse(plain(MockP1(model="E.ON Hungary smart meter"))))
        self.assertEqual(found["frequency"], 50.0)
        self.assertEqual(found["l1_fuse"], 32.0)
        self.assertIn("combined_total", found)
        self.assertIn("used_4", found)

    def test_text_message_and_keys(self):
        self.assertEqual(protocol.text_message("48656C6C6F"), "Hello")
        self.assertIsNone(protocol.text_message(""))
        self.assertEqual(protocol.read_key("00112233 44556677 8899AABB CCDDEEFF"), bytes.fromhex("00112233445566778899AABBCCDDEEFF"))
        self.assertIsNone(protocol.read_key("nope"))
        self.assertEqual(read_record_key(record_key("9600", KEY)), ("9600", KEY))
        self.assertEqual(read_record_key(json.dumps({"username": "", "password": DEFAULT_KEY})), (None, KEY))

    def test_addresses(self):
        self.assertTrue(is_network("192.0.2.10:8088"))
        self.assertFalse(is_network("ttyUSB0"))
        self.assertFalse(is_network("COM3"))
        if sys.platform != "win32":
            self.assertEqual(serial_path("ttyUSB0"), "/dev/ttyUSB0")


class LinkTest(unittest.TestCase):
    def test_tcp_reader_in_pieces(self):
        server = MockP1Server(MockP1(model="DSMR 5 smart meter"))
        link = P1Connection(server.address, timeout=3)
        try:
            raw = link.request()
            self.assertTrue(raw.startswith(b"/Ene5"))
            self.assertTrue(link.available)
        finally:
            link.close()
            server.close()

    def test_tcp_encrypted_frames(self):
        meter = MockP1(model="Luxembourg Smarty meter (encrypted)")
        server = MockP1Server(meter)
        link = P1Connection(server.address, timeout=3)
        try:
            raw = link.request()
            self.assertEqual(raw[:1], b"\xdb")
            self.assertTrue(protocol.decrypt(raw, meter.key).startswith(b"/Lux5"))
        finally:
            link.close()
            server.close()

    def test_silent_reader_times_out_and_closed_port_is_unreachable(self):
        server = MockP1Server(MockP1())
        server.silent = True
        link = P1Connection(server.address, timeout=0.5)
        try:
            with self.assertRaises(DriverError) as caught:
                link.request()
            self.assertEqual(caught.exception.code, "timeout")
        finally:
            link.close()
            server.close()
        with self.assertRaises(DriverError) as caught:
            P1Connection("127.0.0.1:1", timeout=0.5).request()
        self.assertEqual(caught.exception.code, "unreachable")

    def test_watchdog_reopens_a_silent_link(self):
        server = MockP1Server(MockP1())
        link = P1Connection(server.address, timeout=2, watchdog=0.3)
        try:
            link.request()
            server.silent = True
            time.sleep(0.5)
            with self.assertRaises(DriverError):
                link.request()
            server.silent = False
            self.assertTrue(link.request().startswith(b"/"))
        finally:
            link.close()
            server.close()

    @unittest.skipIf(sys.platform == "win32", "a pseudo-terminal stands for the serial port")
    def test_serial_port_7e1_meter(self):
        """A DSMR 4 meter (7E1) on a serial port: read as 8N1, the parity bit masked off."""
        import pty
        controller_end, meter_end = pty.openpty()
        name = os.ttyname(meter_end)
        meter = MockP1(model="DSMR 4 smart meter")
        stop = threading.Event()

        def send():
            while not stop.is_set():
                raw = meter.telegram()
                # 7E1: even parity in the 8th bit
                os.write(controller_end, bytes(byte | (0x80 if bin(byte).count("1") % 2 else 0) for byte in raw))
                stop.wait(0.2)
        threading.Thread(target=send, daemon=True).start()
        link = P1Connection(name, timeout=3)
        try:
            self.assertEqual(link.detect(), "115200")
            self.assertTrue(protocol.checked(link.request()))
        finally:
            stop.set()
            link.close()
            os.close(controller_end)
            os.close(meter_end)


class DriverTest(unittest.TestCase):
    def driver_for(self, meter):
        return P1Driver(connection_factory=lambda target: MockConnection(meter))

    def test_every_model_pairs_and_reads(self):
        for name in MODELS:
            meter = MockP1(model=name)
            driver = self.driver_for(meter)
            account = json.dumps({"username": "", "password": DEFAULT_KEY}) if meter.version in protocol.ENCRYPTED else None
            step = driver.pair_step("confirm_device", {"address": "ttyUSB0", "key": account})
            self.assertEqual(step.kind, "done", name)
            self.assertEqual(step.data["model"], name)
            device = {"id": "d-1", "address": "ttyUSB0", "product": name, "key": step.data["key"]}
            state = driver.read_state(device)
            self.assertTrue(state.online, name)
            meter_item = state.channels[0].capabilities[0]
            self.assertEqual(meter_item.type, "power_meter")
            self.assertIsNotNone(meter_item.state.get("power"), name)
            self.assertNotIn(DEFAULT_KEY, json.dumps(driver.diagnostics(device)), name)

    def test_encrypted_meter_needs_its_key(self):
        meter = MockP1(model="Sagemcom T210-D-R (encrypted)")
        driver = self.driver_for(meter)
        self.assertEqual(driver.pair_step("confirm_device", {"address": "COM3"}).code, "auth_failed")
        wrong = json.dumps({"username": "", "password": "00" * 16})
        self.assertEqual(driver.pair_step("confirm_device", {"address": "COM3", "key": wrong}).code, "auth_failed")
        state = driver.read_state({"id": "d-2", "address": "COM3", "product": meter.model, "key": record_key(None, bytes(16))})
        self.assertFalse(state.online)
        self.assertEqual(state.problem, "auth_failed")

    def test_unencrypted_meter_ignores_a_key_and_mbus_labels(self):
        meter = MockP1(model="DSMR 5 smart meter")
        driver = self.driver_for(meter)
        step = driver.pair_step("confirm_device", {"address": "192.0.2.10:8088",
                                                   "key": json.dumps({"username": "", "password": DEFAULT_KEY})})
        self.assertEqual(read_record_key(step.data["key"])[1], None)
        state = driver.read_state({"id": "d-3", "address": "192.0.2.10:8088", "product": meter.model, "key": step.data["key"]})
        labels = {channel.index: channel.label for channel in state.channels}
        self.assertEqual((labels[5], labels[6], labels[7]), ("Gas meter", "Water meter", "Heat meter"))

    def test_simulations_show(self):
        meter = MockP1(model="DSMR 5 smart meter")
        driver = self.driver_for(meter)
        device = {"id": "d-4", "address": "x", "product": meter.model, "key": ""}
        meter.simulate("sunny")
        total = driver.read_state(device).channels[0].capabilities[0].state
        self.assertLess(total["power"], 0)  # returning more than it draws
        meter.simulate("message")
        texts = [item.state["value"] for item in driver.read_state(device).channels[0].capabilities if item.type == "text"]
        self.assertIn("Planned maintenance tomorrow 9-11h", texts)

    def test_offline_keeps_the_last_readings(self):
        meter = MockP1()
        link = MockConnection(meter)
        driver = P1Driver(connection_factory=lambda target: link)
        device = {"id": "d-5", "address": "x", "product": meter.model, "key": ""}
        self.assertTrue(driver.read_state(device).online)
        link.offline = True
        state = driver.read_state(device)
        self.assertFalse(state.online)
        self.assertEqual(state.problem, "unreachable")
        self.assertTrue(state.channels)

    def test_nothing_can_be_set(self):
        meter = MockP1()
        driver = self.driver_for(meter)
        with self.assertRaises(DriverError) as caught:
            driver.execute({"id": "d-6", "address": "x"}, Address("d-6", 1, "number", 1), {"set": {"value": 1}})
        self.assertEqual(caught.exception.code, "unsupported")


if __name__ == "__main__":
    unittest.main()
