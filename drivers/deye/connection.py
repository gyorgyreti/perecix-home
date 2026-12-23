"""Deye inverters: the link to one Solarman data logger (Solarman V5 over TCP 8899).

The address is the logger's IP address or host name: "192.168.1.50", "192.168.1.50:8899", and the logger's serial
number after a "#" ("192.168.1.50#2712345678") when it is known. Without it the link asks the logger itself (the UDP
question "WIFIKIT-214028-READ" to its port 48899), as the add-device list does.

request({"pdu": bytes}) -> the inverter's answer PDU (an exception answer too; protocol.registers tells it). Errors
are DriverError: "unreachable" (no connection), "timeout" (no answer, or the logger has nothing from the inverter),
"invalid_value" (a wrong address).
"""

import random
import threading
import time

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.deye import protocol

TIMEOUT = 5.0


def split_address(address: str) -> tuple[str, int, int | None]:
    """"host[:port][#serial]" -> (host, port, serial or None)."""
    address = (address or "").strip()
    address, _, serial = address.partition("#")
    if address.count(":") == 1:
        host, _, port = address.partition(":")
    else:
        host, port = address, ""
    host = host.strip()
    if not host:
        raise DriverError("invalid_value", "an address is needed")
    if port and not (port.isdigit() and 0 < int(port) < 65536):
        raise DriverError("invalid_value", "the port is a number (1-65535)")
    serial = serial.strip()
    if serial and not (serial.isdigit() and 0 < int(serial) < 2 ** 32):
        raise DriverError("invalid_value", "the logger's serial number is digits only")
    return host, int(port) if port else protocol.PORT, int(serial) if serial else None


def ask_serial(host: str, port: int = protocol.DISCOVERY_PORT, timeout: float = 2.0) -> int | None:
    """The logger's serial number, asked from the logger (UDP); None when it does not tell."""
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(timeout)
        for _ in range(2):
            try:
                sock.sendto(protocol.DISCOVERY_MESSAGE, (host, port))
                until = time.monotonic() + timeout
                while time.monotonic() < until:
                    data, _ = sock.recvfrom(1024)
                    found = protocol.parse_discovery(data)
                    if found:
                        return found["serial"]
            except (socket.timeout, OSError):
                continue
        return None
    finally:
        sock.close()


class DeyeConnection(Connection):
    def __init__(self, address: str, timeout: float = TIMEOUT, discovery_port: int = protocol.DISCOVERY_PORT):
        super().__init__()
        self.address = address
        self.host, self.port, self.serial = split_address(address)
        self.timeout = timeout
        self.discovery_port = discovery_port
        self._socket = None
        self._sequence = random.randrange(0x100)
        self._lock = threading.Lock()

    def connect(self) -> None:
        with self._lock:
            self._open()

    def close(self) -> None:
        with self._lock:
            self._drop()

    @property
    def available(self) -> bool:
        return self._socket is not None

    def _open(self):
        if self.serial is None:
            self.serial = ask_serial(self.host, self.discovery_port, min(self.timeout, 2.0))
            if self.serial is None:
                raise DriverError("unreachable", "the data logger at %s did not tell its serial number" % self.host)
        if self._socket is not None:
            return
        import socket
        try:
            self._socket = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except socket.timeout:
            raise DriverError("timeout", "no connection to %s:%s" % (self.host, self.port)) from None
        except OSError as error:
            raise DriverError("unreachable", "%s:%s: %s" % (self.host, self.port, error)) from None
        self._socket.settimeout(self.timeout)

    def _drop(self):
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None

    def request(self, message: dict) -> bytes:
        pdu = message.get("pdu") if isinstance(message, dict) else None
        if not isinstance(pdu, (bytes, bytearray)) or not pdu:
            raise DriverError("invalid_value", 'a request is {"pdu": bytes}')
        with self._lock:
            for attempt in (1, 2):  # a connection the logger closed meanwhile: once more on a new one
                self._open()
                try:
                    return self._exchange(bytes(pdu))
                except TimeoutError:
                    self._drop()
                    raise DriverError("timeout", "no answer from %s:%s" % (self.host, self.port)) from None
                except protocol.NoAnswer:
                    raise DriverError("timeout", "the data logger has no answer from the inverter") from None
                except (OSError, ValueError) as error:
                    self._drop()
                    if attempt == 2:
                        raise DriverError("unreachable", "%s:%s: %s" % (self.host, self.port, error)) from None
        raise DriverError("unreachable", self.address)  # not reached

    def _exchange(self, pdu: bytes) -> bytes:
        self._sequence = (self._sequence + 1) & 0xFF
        self._socket.sendall(protocol.v5_request(self.serial, self._sequence, protocol.rtu(protocol.UNIT, pdu)))
        until = time.monotonic() + self.timeout
        while time.monotonic() < until:
            head = self._read(3)
            data = head + self._read(protocol.v5_size(head) - 3)
            control, sequence, _, payload = protocol.v5_parse(data)
            if control != 0x1510 or sequence & 0xFF != self._sequence:
                continue  # the logger's own frames (heartbeats, reports) and late answers: skipped
            _, answer = protocol.unrtu(protocol.v5_answer(payload))
            return answer
        raise TimeoutError

    def _read(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            part = self._socket.recv(size - len(data))
            if not part:
                raise OSError("the data logger closed the connection")
            data += part
        return data
