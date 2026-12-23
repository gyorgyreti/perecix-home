"""Modbus links a driver can use besides its own: Modbus TCP (the device itself or a gateway), Modbus RTU over TCP (a
transparent RS485-to-Ethernet or Wi-Fi converter) and Modbus RTU on a serial port of the controller (a USB-RS485
adapter). Nothing to install: the serial port is opened through the system's own terminal settings (termios: Linux
and macOS); on Windows a converter is the way.

The address tells which one, with the device's Modbus unit (slave) id:

    modbus://192.168.1.60:502?unit=1          Modbus TCP (port 502 when left out)
    rtu://192.168.1.60:4196?unit=1            RTU frames over TCP (the converter's port is needed)
    serial:/dev/ttyUSB0?baud=9600&unit=1      RTU on a serial port (9600 baud, 8N1 when left out)

request({"pdu": bytes, "unit": n}) -> the answer's PDU (an exception answer too: the caller tells it); "unit" may be
left out (the address's). Errors are DriverError: "unreachable" (no connection, no such port), "timeout" (no answer),
"invalid_value" (a wrong address), "protocol_error" (a broken answer), "unsupported" (a serial port on Windows).
"""

import os
import struct
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit

from drivers._core.driver import Connection
from drivers._core.errors import DriverError

SCHEMES = ("modbus", "rtu", "serial")
TCP_PORT = 502
BAUDS = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)
TIMEOUT = 5.0
HUAWEI = 0x41   # Huawei's own function code: [0x41, sub-function, length, data…]


def is_modbus(address) -> bool:
    return isinstance(address, str) and address.strip().split(":", 1)[0].lower() in SCHEMES and ":" in address


def parse(address: str) -> dict:
    """The address -> {"scheme", "host", "port", "device", "baud", "unit"}. DriverError "invalid_value": not one."""
    address = (address or "").strip()
    scheme = address.split(":", 1)[0].lower()
    if scheme not in SCHEMES or ":" not in address:
        raise DriverError("invalid_value", "a Modbus address is modbus://host:port, rtu://host:port or serial:/dev/…")
    parts = urlsplit(address)
    query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
    unknown = set(query) - {"unit", "baud"}
    if unknown:
        raise DriverError("invalid_value", "unknown: %s" % ", ".join(sorted(unknown)))
    unit = query.get("unit", "1")
    if not (unit.isdigit() and 0 <= int(unit) <= 247):
        raise DriverError("invalid_value", "the unit id is 0-247")
    found = {"scheme": scheme, "host": None, "port": None, "device": None, "baud": None, "unit": int(unit)}
    if scheme == "serial":
        device = parts.path or parts.netloc
        baud = query.get("baud", "9600")
        if not device.startswith("/dev/") or ".." in device.split("/"):
            raise DriverError("invalid_value", "a serial port is a device path, e.g. serial:/dev/ttyUSB0")
        if not (baud.isdigit() and int(baud) in BAUDS):
            raise DriverError("invalid_value", "the baud rate is one of %s" % ", ".join(map(str, BAUDS)))
        found.update(device=device, baud=int(baud))
        return found
    if "baud" in query:
        raise DriverError("invalid_value", "a baud rate only for a serial port")
    try:
        host, port = parts.hostname, parts.port
    except ValueError:
        raise DriverError("invalid_value", "the port is a number (1-65535)") from None
    if not host or parts.path not in ("", "/"):
        raise DriverError("invalid_value", "an address is %s://host:port" % scheme)
    if port is None and scheme == "rtu":
        raise DriverError("invalid_value", "the converter's port is needed: rtu://host:port")
    found.update(host=host, port=port or TCP_PORT)
    return found


# ---- frames -------------------------------------------------------------------------------------------------------

def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def rtu(unit: int, pdu: bytes) -> bytes:
    frame = bytes([unit]) + pdu
    return frame + struct.pack("<H", crc16(frame))


def unrtu(frame: bytes) -> tuple[int, bytes]:
    """An RTU frame -> (unit, PDU). ValueError: too short or a wrong CRC."""
    if len(frame) < 4 or struct.unpack("<H", frame[-2:])[0] != crc16(frame[:-2]):
        raise ValueError("a broken RTU frame")
    return frame[0], frame[1:-2]


def rtu_size(head: bytes) -> int:
    """The whole RTU answer's length from its first three bytes (unit, function, byte count or a register's high byte)."""
    function = head[1]
    if function & 0x80:
        return 5
    if function in (1, 2, 3, 4):
        return 5 + head[2]
    if function in (5, 6, 15, 16):
        return 8
    raise ValueError("an answer to function %d" % function)


def mbap(transaction: int, unit: int, pdu: bytes) -> bytes:
    return struct.pack(">HHHB", transaction, 0, len(pdu) + 1, unit) + pdu


# ---- the link -----------------------------------------------------------------------------------------------------

class ModbusLink(Connection):
    def __init__(self, address: str, timeout: float = TIMEOUT):
        super().__init__()
        self.address = address
        self.settings = parse(address)
        self.unit = self.settings["unit"]
        self.timeout = timeout
        self._socket = None
        self._port = None          # a serial port's file descriptor
        self._transaction = 0
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return self._socket is not None or self._port is not None

    def connect(self) -> None:
        with self._lock:
            self._open()

    def close(self) -> None:
        with self._lock:
            self._drop()

    def _where(self) -> str:
        settings = self.settings
        return settings["device"] if settings["scheme"] == "serial" else "%s:%s" % (settings["host"], settings["port"])

    def _open(self):
        if self.available:
            return
        if self.settings["scheme"] == "serial":
            self._port = open_serial(self.settings["device"], self.settings["baud"])
            return
        import socket
        try:
            self._socket = socket.create_connection((self.settings["host"], self.settings["port"]), timeout=self.timeout)
        except socket.timeout:
            raise DriverError("timeout", "no connection to %s" % self._where()) from None
        except OSError as error:
            raise DriverError("unreachable", "%s: %s" % (self._where(), error)) from None
        self._socket.settimeout(self.timeout)

    def _drop(self):
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None
        if self._port is not None:
            try:
                os.close(self._port)
            except OSError:
                pass
            self._port = None

    def request(self, message: dict) -> bytes:
        pdu = message.get("pdu") if isinstance(message, dict) else None
        if not isinstance(pdu, (bytes, bytearray)) or not pdu:
            raise DriverError("invalid_value", 'a request is {"pdu": bytes}')
        unit = message.get("unit", self.unit)
        with self._lock:
            for attempt in (1, 2):  # a connection the other end closed meanwhile: once more on a new one
                self._open()
                try:
                    return self._exchange(bytes(pdu), unit)
                except TimeoutError:
                    self._drop()
                    raise DriverError("timeout", "no answer from %s" % self._where()) from None
                except ValueError as error:
                    self._drop()
                    raise DriverError("protocol_error", "%s: %s" % (self._where(), error)) from None
                except OSError as error:
                    self._drop()
                    if attempt == 2:
                        raise DriverError("unreachable", "%s: %s" % (self._where(), error)) from None
        raise DriverError("unreachable", self.address)  # not reached

    def _exchange(self, pdu: bytes, unit: int) -> bytes:
        if self.settings["scheme"] == "modbus":
            self._transaction = (self._transaction + 1) & 0xFFFF
            self._socket.sendall(mbap(self._transaction, unit, pdu))
            until = time.monotonic() + self.timeout
            while True:
                transaction, _, length, _ = struct.unpack(">HHHB", self._read(7, until))
                answer = self._read(length - 1, until)
                if transaction == self._transaction:   # an earlier, late answer is skipped
                    return answer
        if self._port is not None:
            try:
                import termios
                termios.tcflush(self._port, termios.TCIFLUSH)   # what was left on the line
            except (ImportError, OSError):
                pass
        self._send(rtu(unit, pdu))
        until = time.monotonic() + self.timeout
        head = self._read(3, until)
        if head[1] == HUAWEI:   # Huawei's own function (its login, file transfer): sub-function, then a length
            head += self._read(1, until)
            size = 6 + head[3]
        else:
            size = rtu_size(head)
        _, answer = unrtu(head + self._read(size - len(head), until))
        return answer

    def _send(self, data: bytes) -> None:
        if self._socket is not None:
            self._socket.sendall(data)
        else:
            while data:
                data = data[os.write(self._port, data):]

    def _read(self, size: int, until: float) -> bytes:
        data = b""
        while len(data) < size:
            left = until - time.monotonic()
            if left <= 0:
                raise TimeoutError
            if self._socket is not None:
                import socket
                self._socket.settimeout(left)
                try:
                    part = self._socket.recv(size - len(data))
                except socket.timeout:
                    raise TimeoutError from None
                if not part:
                    raise OSError("the connection was closed")
            else:
                import select
                ready, _, _ = select.select([self._port], [], [], left)
                if not ready:
                    raise TimeoutError
                part = os.read(self._port, size - len(data))
                if not part:
                    raise OSError("the serial port was closed")
            data += part
        return data


def open_serial(device: str, baud: int) -> int:
    """A serial port opened raw at the baud rate, 8N1 -> its file descriptor."""
    if sys.platform == "win32":
        raise DriverError("unsupported", "a serial port on Windows: use an RS485-to-Ethernet converter (rtu:// or modbus://)")
    import termios
    try:
        port = os.open(device, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError as error:
        raise DriverError("unreachable", "%s: %s" % (device, error)) from None
    try:
        attributes = termios.tcgetattr(port)
        speed = getattr(termios, "B%d" % baud)
        attributes[0] = 0                                                            # iflag: raw
        attributes[1] = 0                                                            # oflag
        attributes[2] = termios.CS8 | termios.CREAD | termios.CLOCAL                 # cflag: 8N1
        attributes[3] = 0                                                            # lflag: no echo, no lines
        attributes[4] = attributes[5] = speed
        attributes[6][termios.VMIN], attributes[6][termios.VTIME] = 0, 0
        termios.tcsetattr(port, termios.TCSANOW, attributes)
    except (termios.error, OSError, AttributeError) as error:
        os.close(port)
        raise DriverError("unreachable", "%s: not a serial port (%s)" % (device, error)) from None
    return port
