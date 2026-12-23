"""The shared Modbus link (drivers/_core/modbus.py): its addresses (and that the controller takes them), and a Deye
inverter's mock reached straight over each of them, as DY-04 asks: Modbus TCP, RTU frames over TCP (an RS485
converter) and RTU on a serial port (a pseudo-terminal stands for the USB-RS485 adapter); a wrong CRC, silence and a
closed port."""

import os
import socket
import struct
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from drivers._core import modbus, registry  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.deye import protocol  # noqa: E402
from drivers.deye.driver import DeyeDriver  # noqa: E402
from drivers.deye.mock import HYBRID_3, MockDeye  # noqa: E402
from drivers.huawei.driver import HuaweiDriver  # noqa: E402
from drivers.huawei.mock import HYBRID_1 as HUAWEI_HYBRID_1  # noqa: E402
from drivers.huawei.mock import MockHuawei  # noqa: E402


class Server:
    """A MockDeye behind a Modbus TCP ("modbus") or RTU-over-TCP ("rtu") server on 127.0.0.1, unit 1."""

    def __init__(self, kind, device=None, unit=1):
        self.kind, self.device, self.unit = kind, device or MockDeye(HYBRID_3), unit
        self.broken = self.silent = False
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(2)
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def answer(self, unit, pdu):
        return None if self.silent or unit != self.unit else self.device.respond({"pdu": pdu, "unit": unit})

    def _serve(self, client):
        with client:
            while True:
                try:
                    if self.kind == "modbus":
                        head = client.recv(7)
                        if len(head) < 7:
                            return
                        transaction, _, length, unit = struct.unpack(">HHHB", head)
                        answer = self.answer(unit, client.recv(length - 1))
                        if answer is not None:
                            client.sendall(modbus.mbap(transaction, unit, answer))
                    else:
                        frame = client.recv(256)
                        if not frame:
                            return
                        unit, pdu = modbus.unrtu(frame)
                        answer = self.answer(unit, pdu)
                        if answer is not None:
                            reply = modbus.rtu(unit, answer)
                            client.sendall(reply[:-1] + bytes([reply[-1] ^ 1]) if self.broken else reply)
                except OSError:
                    return

    def close(self):
        self.server.close()


class AddressTest(unittest.TestCase):
    def test_addresses(self):
        self.assertEqual(modbus.parse("modbus://192.0.2.60"), {"scheme": "modbus", "host": "192.0.2.60", "port": 502,
                                                               "device": None, "baud": None, "unit": 1})
        found = modbus.parse(" rtu://converter.local:4196?unit=3 ")
        self.assertEqual((found["host"], found["port"], found["unit"]), ("converter.local", 4196, 3))
        found = modbus.parse("serial:/dev/ttyUSB0?baud=19200&unit=2")
        self.assertEqual((found["device"], found["baud"], found["unit"]), ("/dev/ttyUSB0", 19200, 2))
        for wrong in ("192.0.2.60", "rtu://192.0.2.60", "modbus://192.0.2.60:x", "modbus://h:502?unit=300",
                      "modbus://h:502?speed=1", "modbus://h:502?baud=9600", "serial:ttyUSB0", "serial:/dev/x?baud=123",
                      "serial:/dev/../etc/passwd", "modbus://h:502/path"):
            with self.subTest(wrong=wrong):
                with self.assertRaises(DriverError):
                    modbus.parse(wrong)
        self.assertTrue(modbus.is_modbus("serial:/dev/ttyUSB0") and not modbus.is_modbus("192.0.2.60:8899"))

    def test_the_controller_takes_them(self):
        for good in ("192.0.2.60", "inverter.local:8899", "modbus://192.0.2.60:502?unit=1", "rtu://192.0.2.60:4196",
                     "serial:/dev/ttyUSB0?baud=9600&unit=1", "serial:/dev/cu.usbserial-110"):
            self.assertTrue(registry.valid_address(good), good)
        for bad in ("serial:/dev/../etc/passwd", "modbus://h:502?unit=1&x=2", "file:///etc/passwd", "http://h/",
                    "serial:/etc/passwd", "modbus://h/../x", None):
            self.assertFalse(registry.valid_address(bad), bad)


class LinkTest(unittest.TestCase):
    def read_type(self, link):
        return protocol.registers(link.request({"pdu": protocol.read_pdu(0, 1)}), 1)[0]

    def test_modbus_tcp_and_rtu_over_tcp(self):
        for kind in ("modbus", "rtu"):
            with self.subTest(kind=kind):
                server = Server(kind)
                self.addCleanup(server.close)
                link = modbus.ModbusLink("%s://127.0.0.1:%d?unit=1" % (kind, server.port), timeout=0.3)
                self.addCleanup(link.close)
                self.assertEqual(self.read_type(link), 0x0500)
                self.assertTrue(link.available)
                server.silent = True
                with self.assertRaises(DriverError) as caught:
                    self.read_type(link)
                self.assertEqual(caught.exception.code, "timeout")
                server.silent = False
                self.assertEqual(self.read_type(link), 0x0500, "a new connection after the silence")
        server = Server("rtu")
        self.addCleanup(server.close)
        server.broken = True
        link = modbus.ModbusLink("rtu://127.0.0.1:%d" % server.port, timeout=1)
        self.addCleanup(link.close)
        with self.assertRaises(DriverError) as caught:
            self.read_type(link)
        self.assertEqual(caught.exception.code, "protocol_error", "a wrong CRC")
        spare = socket.socket()
        spare.bind(("127.0.0.1", 0))
        port = spare.getsockname()[1]
        spare.close()
        with self.assertRaises(DriverError) as caught:
            self.read_type(modbus.ModbusLink("modbus://127.0.0.1:%d" % port, timeout=0.5))
        self.assertEqual(caught.exception.code, "unreachable")

    @unittest.skipIf(sys.platform == "win32", "a serial port through termios")
    def test_a_serial_port(self):
        main, other = os.openpty()
        device = MockDeye(HYBRID_3)
        stop = threading.Event()

        def serve():   # the inverter at the other end of the RS485 line
            import select
            buffer = b""
            while not stop.is_set():
                if not select.select([main], [], [], 0.1)[0]:
                    continue
                buffer += os.read(main, 256)
                if len(buffer) >= 8:
                    unit, pdu = modbus.unrtu(buffer[:8])
                    buffer = buffer[8:]
                    os.write(main, modbus.rtu(unit, device.respond({"pdu": pdu})))

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        self.addCleanup(lambda: (stop.set(), thread.join(1), os.close(main), os.close(other)))
        link = modbus.ModbusLink("serial:%s?baud=9600" % os.ttyname(other), timeout=2)
        self.addCleanup(link.close)
        self.assertEqual(self.read_type(link), 0x0500)
        with self.assertRaises(DriverError) as caught:
            modbus.ModbusLink("serial:/dev/null", timeout=0.5).connect()
        self.assertEqual(caught.exception.code, "unreachable", "not a serial port")


class DeyeStraightTest(unittest.TestCase):
    """DY-04: a Deye hybrid added by a Modbus address, read and set without the Solarman logger."""

    def test_added_read_and_set_over_modbus_tcp(self):
        server = Server("rtu")
        self.addCleanup(server.close)
        driver = DeyeDriver()
        self.addCleanup(lambda: [link.close() for link in driver._links.values()])
        address = "rtu://127.0.0.1:%d?unit=1" % server.port
        step = driver.pair_step("confirm_device", {"address": address})
        self.assertEqual(step.kind, "done", step.code)
        self.assertEqual((step.data["model"], step.data["key"], step.data["address"]), (HYBRID_3, "", address))
        device = {"id": "d-straight", "address": address, "key": "", "product": HYBRID_3}
        self.assertTrue(driver.read_state(device).online)
        from tests.test_deye_driver import DriverTest
        where = DriverTest.where(None, driver, device, "Maximum sell power")
        driver.execute(device, where, {"set": {"value": 3500}})
        self.assertEqual(server.device.settings["max_sell_power"], 3500)
        self.assertEqual(driver.pair_step("confirm_device", {"address": "rtu://127.0.0.1"}).code, "invalid_value")



class HuaweiStraightTest(unittest.TestCase):
    """HW-02: a Huawei inverter on its RS485 port (through an RTU converter): added, read (its optimizers' files
    too), and a setting written after the installer's login (Huawei's own function 0x41 over RTU)."""

    def test_rs485_with_a_login(self):
        server = Server("rtu", MockHuawei(HUAWEI_HYBRID_1))
        self.addCleanup(server.close)
        driver = HuaweiDriver()
        self.addCleanup(lambda: [link.close() for link in driver._links.values()])
        address = "rtu://127.0.0.1:%d?unit=1" % server.port
        step = driver.pair_step("confirm_device", {"address": address})
        self.assertEqual(step.kind, "done", step.code)
        self.assertEqual(step.data["model"], HUAWEI_HYBRID_1)
        device = {"id": "d-rs485", "address": address, "key": "", "product": HUAWEI_HYBRID_1}
        state = driver.read_state(device)
        self.assertTrue(state.online)
        self.assertEqual([channel.index for channel in state.channels if channel.index > 100], [101, 102],
                         "HW-13: the optimizers' files over RTU too (after the login)")
        from tests.test_huawei_driver import DriverTest
        driver.execute(device, DriverTest.where(None, driver, device, "Adjustment deadband"), {"set": {"value": 70}})
        self.assertTrue(server.device.logged_in, "logged in over RTU first")
        self.assertEqual(server.device.settings["adjustment_deadband"], 70)


if __name__ == "__main__":
    unittest.main()
