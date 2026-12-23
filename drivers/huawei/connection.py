"""Huawei SUN2000: the Modbus TCP link to one inverter (its Smart Dongle, or the inverter itself).

The address is the dongle's (inverter's) IP address or host name, port 502 by default; "host:6607" for an older
inverter's own Wi-Fi. The inverter takes one Modbus connection at a time and drops a request sent right after
connecting: the link waits a second after it connects, keeps the connection open and sends one request at a time.

request({"pdu": bytes, "unit": n}) -> the answer's PDU (an exception answer too; protocol.registers tells it).
Errors are DriverError: "unreachable" (no connection), "timeout" (no answer).
"""

import threading
import time

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.huawei import protocol

TIMEOUT = 5.0


def split_address(address: str) -> tuple[str, int]:
    """"host" (port 502) or "host:port" -> (host, port)."""
    address = address.strip()
    if address.startswith("["):
        host, _, rest = address[1:].partition("]")
        port = rest[1:] if rest.startswith(":") else ""
    elif address.count(":") == 1:
        host, _, port = address.partition(":")
    else:
        host, port = address, ""
    if not host:
        raise DriverError("invalid_value", "an address is needed")
    if port and not (port.isdigit() and 0 < int(port) < 65536):
        raise DriverError("invalid_value", "the port is a number (1-65535)")
    return host, int(port) if port else protocol.PORT


class HuaweiConnection(Connection):
    def __init__(self, address: str, timeout: float = TIMEOUT, wait_after_connect: float = protocol.WAIT_AFTER_CONNECT):
        super().__init__()
        self.address = address
        self.host, self.port = split_address(address)
        self.timeout = timeout
        self.wait_after_connect = wait_after_connect
        self._socket = None
        self._transaction = 0
        self._lock = threading.Lock()
        self.connected_at = None   # a new connection forgets a login (the driver logs in again)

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
        self.connected_at = time.monotonic()
        if self.wait_after_connect:
            time.sleep(self.wait_after_connect)

    def _drop(self):
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None
            self.connected_at = None

    def request(self, message: dict) -> bytes:
        pdu, unit = message.get("pdu"), message.get("unit", protocol.UNIT)
        if not isinstance(pdu, (bytes, bytearray)) or not pdu:
            raise DriverError("invalid_value", 'a request is {"pdu": bytes}')
        with self._lock:
            for attempt in (1, 2):  # a connection the inverter closed meanwhile: once more on a new one
                self._open()
                try:
                    return self._exchange(bytes(pdu), unit)
                except TimeoutError:
                    self._drop()
                    raise DriverError("timeout", "no answer from %s:%s" % (self.host, self.port)) from None
                except (OSError, ValueError) as error:
                    self._drop()
                    if attempt == 2:
                        raise DriverError("unreachable", "%s:%s: %s" % (self.host, self.port, error)) from None
        raise DriverError("unreachable", self.address)  # not reached

    def _exchange(self, pdu: bytes, unit: int) -> bytes:
        self._transaction = (self._transaction + 1) & 0xFFFF
        self._socket.sendall(protocol.frame(self._transaction, unit, pdu))
        while True:
            head = self._read(6)
            body = self._read(int.from_bytes(head[4:6], "big"))
            transaction, _, answer = protocol.unframe(head + body)
            if transaction == self._transaction:
                return answer
            # an answer to an earlier request that timed out: skip it

    def _read(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            part = self._socket.recv(size - len(data))
            if not part:
                raise OSError("the inverter closed the connection")
            data += part
        return data
