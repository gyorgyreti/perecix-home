"""Fronius: the link to one system on the local network – its Solar API over HTTP and its Modbus TCP.

The address is the inverter's (or the Datamanager's) IP address or host name, optionally with the Modbus TCP port
after a colon ("192.168.1.20" or "192.168.1.20:1502"; 502 by default). A Gen24 may redirect the Solar API to HTTPS
with a self-signed certificate: that is followed, the certificate is not checked (it is a local device).

request({"http": path}) -> the answer's bytes; request({"modbus": unit, "pdu": bytes}) -> the reply's PDU. Errors
are DriverError: "unreachable", "timeout", "unsupported" (HTTP 404: e.g. a Gen24 has no logger), "protocol_error".
"""

import threading

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.fronius import protocol

TIMEOUT = 10
MODBUS_PORT = 502


def split_address(address: str) -> tuple[str, int]:
    """"host" or "host:port" (the Modbus port) -> (host, Modbus port). An IPv6 address goes in brackets."""
    address = address.strip()
    if address.startswith("["):
        host, _, rest = address[1:].partition("]")
        port = rest[1:] if rest.startswith(":") else ""
    elif address.count(":") == 1:
        host, _, port = address.partition(":")
    else:
        host, port = address, ""
    if port and not (port.isdigit() and 0 < int(port) < 65536):
        raise DriverError("invalid_value", "the Modbus port is a number (1-65535)")
    return host, int(port) if port else MODBUS_PORT


class FroniusConnection(Connection):
    def __init__(self, address: str, timeout: float = TIMEOUT, http_port: int | None = None):
        """http_port: another port than 80 (the tests' local server)."""
        super().__init__()
        self.address = address
        self.host, self.modbus_port = split_address(address)
        self.http_port = http_port
        self.timeout = timeout
        self.secure = False       # the Solar API answered from HTTPS (a Gen24's redirect)
        self._available = False
        self._socket = None
        self._transaction = 0
        self._lock = threading.Lock()

    def connect(self) -> None:
        protocol.api_version(self.request(protocol.http(protocol.API_VERSION)))

    def close(self) -> None:
        with self._lock:
            self._drop()
        self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def request(self, message: dict):
        if "http" in message:
            return self._get(message["http"])
        if "modbus" in message:
            with self._lock:
                return self._modbus(message["modbus"], message["pdu"])
        raise DriverError("invalid_value", "a request is {\"http\": path} or {\"modbus\": unit, \"pdu\": bytes}")

    # ---- the Solar API -------------------------------------------------------------------------------------------

    def _get(self, path: str, redirects: int = 2) -> bytes:
        import http.client
        import socket
        try:
            if self.secure:
                import ssl
                context = ssl.create_default_context()
                context.check_hostname, context.verify_mode = False, ssl.CERT_NONE  # a local, self-signed device
                client = http.client.HTTPSConnection(self.host, self.http_port or 443, timeout=self.timeout, context=context)
            else:
                client = http.client.HTTPConnection(self.host, self.http_port or 80, timeout=self.timeout)
            try:
                client.request("GET", path, headers={"Accept": "application/json"})
                response = client.getresponse()
                body = response.read()
            finally:
                client.close()
        except socket.timeout:
            self._available = False
            raise DriverError("timeout", "no answer from %s" % self.host) from None
        except (OSError, http.client.HTTPException) as error:
            self._available = False
            raise DriverError("unreachable", "%s: %s" % (self.host, error)) from None
        if response.status in (301, 302, 307, 308) and redirects and not self.secure \
                and (response.getheader("Location") or "").startswith("https://"):
            self.secure = True
            return self._get(path, redirects - 1)
        if response.status == 404:
            raise DriverError("unsupported", "HTTP 404 %s" % path)
        if response.status != 200:
            raise DriverError("protocol_error", "HTTP %s %s" % (response.status, path))
        self._available = True
        return body

    # ---- Modbus TCP ---------------------------------------------------------------------------------------------

    def _drop(self):
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None

    def _modbus(self, unit: int, pdu: bytes, retry: bool = True) -> bytes:
        import socket
        try:
            if self._socket is None:
                self._socket = socket.create_connection((self.host, self.modbus_port), timeout=self.timeout)
            self._transaction = (self._transaction + 1) & 0xFFFF
            self._socket.sendall(protocol.frame(self._transaction, unit, pdu))
            head = self._read(6)
            data = head + self._read(int.from_bytes(head[4:6], "big"))
            transaction, _, reply = protocol.unframe(data)
            if transaction != self._transaction:
                raise ValueError("an answer to another request")
            return reply
        except socket.timeout:
            self._drop()
            raise DriverError("timeout", "no Modbus answer from %s" % self.host) from None
        except ConnectionRefusedError:
            self._drop()
            raise DriverError("unsupported", "Modbus TCP is off on %s:%s" % (self.host, self.modbus_port)) from None
        except (OSError, ValueError) as error:
            self._drop()
            if retry:  # a link the device closed meanwhile: once more on a new one
                return self._modbus(unit, pdu, retry=False)
            raise DriverError("unreachable", "Modbus %s:%s: %s" % (self.host, self.modbus_port, error)) from None

    def _read(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            part = self._socket.recv(size - len(data))
            if not part:
                raise OSError("the device closed the Modbus link")
            data += part
        return data
