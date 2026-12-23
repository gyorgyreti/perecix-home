"""GoodWe: the link to one inverter on the local network.

The address is the inverter's (its dongle's) IP address or host name: UDP port 8899 by default; "host:502" uses
Modbus TCP (a newer LAN dongle). UDP may lose a packet: each request is sent up to three times (as Home Assistant
does), and only three failed reads in a row make the inverter offline (the driver counts them).

request({"rtu": frame}) -> the AA55-wrapped RTU answer (over TCP, the Modbus TCP answer is turned into that form);
request({"aa55": frame}) -> the raw AA55 answer (the ES family). Errors are DriverError: "unreachable", "timeout".
"""

import threading

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.goodwe import protocol

TIMEOUT = 1.0
RETRIES = 3


def split_address(address: str) -> tuple[str, int]:
    """"host" (UDP 8899) or "host:port" -> (host, port)."""
    address = address.strip()
    host, _, port = address.rpartition(":") if address.count(":") == 1 else (address, "", "")
    if port and not (port.isdigit() and 0 < int(port) < 65536):
        raise DriverError("invalid_value", "the port is a number (1-65535)")
    return host, int(port) if port else protocol.UDP_PORT


class GoodweConnection(Connection):
    def __init__(self, address: str, timeout: float = TIMEOUT, retries: int = RETRIES):
        super().__init__()
        self.address = address
        self.host, self.port = split_address(address)
        self.tcp = self.port != protocol.UDP_PORT
        self.timeout, self.retries = timeout, retries
        self._socket = None
        self._transaction = 0
        self._available = False
        self._lock = threading.Lock()

    def connect(self) -> None:
        """Nothing to open for UDP; the first request tells whether it answers."""

    def close(self) -> None:
        with self._lock:
            self._drop()
        self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def _drop(self):
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None

    def request(self, message: dict) -> bytes:
        with self._lock:
            if "rtu" in message:
                answer = self._tcp(message["rtu"]) if self.tcp else self._udp(message["rtu"], b"\xaa\x55")
            elif "aa55" in message:
                if self.tcp:
                    raise DriverError("unsupported", "the ES family answers on UDP only")
                answer = self._udp(message["aa55"], b"\xaa\x55\x7f\xc0")
            else:
                raise DriverError("invalid_value", 'a request is {"rtu": frame} or {"aa55": frame}')
        self._available = True
        return answer

    def _udp(self, frame: bytes, start: bytes) -> bytes:
        import socket
        if self._socket is None:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._socket.settimeout(self.timeout)
        for _ in range(self.retries):
            try:
                self._socket.sendto(frame, (self.host, self.port))
                while True:
                    data, _ = self._socket.recvfrom(2048)
                    if data.startswith(start):
                        return data
            except socket.timeout:
                continue
            except OSError as error:
                self._drop()
                self._available = False
                raise DriverError("unreachable", "%s: %s" % (self.host, error)) from None
        self._available = False
        raise DriverError("timeout", "no answer from %s:%s" % (self.host, self.port))

    def _tcp(self, rtu: bytes, retry: bool = True) -> bytes:
        import socket
        try:
            if self._socket is None:
                self._socket = socket.create_connection((self.host, self.port), timeout=max(self.timeout, 3))
            self._transaction = (self._transaction + 1) & 0xFFFF
            self._socket.sendall(protocol.tcp_frame(self._transaction, rtu))
            head = self._read(6)
            transaction, answer = protocol.tcp_to_rtu(head + self._read(int.from_bytes(head[4:6], "big")))
            if transaction != self._transaction:
                raise ValueError("an answer to another request")
            return answer
        except socket.timeout:
            self._drop()
            self._available = False
            raise DriverError("timeout", "no Modbus TCP answer from %s" % self.host) from None
        except ConnectionRefusedError:
            self._drop()
            self._available = False
            raise DriverError("unreachable", "%s:%s refused" % (self.host, self.port)) from None
        except (OSError, ValueError) as error:
            self._drop()
            if retry:
                return self._tcp(rtu, retry=False)
            self._available = False
            raise DriverError("unreachable", "%s:%s: %s" % (self.host, self.port, error)) from None

    def _read(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            part = self._socket.recv(size - len(data))
            if not part:
                raise OSError("the inverter closed the link")
            data += part
        return data


def search(timeout: float = 1.0) -> list[dict]:
    """The GoodWe inverters on the local network: the broadcast "WIFIKIT-214028-READ" to UDP 48899; each answers
    "<ip>,<mac>,<name>"."""
    import socket
    found = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(timeout)
        try:
            sock.sendto(protocol.DISCOVERY_MESSAGE, ("255.255.255.255", protocol.DISCOVERY_PORT))
            while True:
                data, _ = sock.recvfrom(1024)
                item = protocol.parse_discovery(data)
                if item and item["ip"] not in {entry["ip"] for entry in found}:
                    found.append(item)
        except (socket.timeout, OSError):
            pass
    return found
