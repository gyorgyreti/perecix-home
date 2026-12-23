"""Gree air conditioners: the UDP link (one request, one answer; the unit keeps no session).

`ask(message)` encrypts one message with the unit's key, sends it to the unit's port 7000 and returns the decrypted
answer (the driver itself handles plain messages only, so it runs on its mock without any encryption). `scan` finds the units on the local network (a broadcast, the units answer one by one), `bind` gets a
unit's own key (no button press: any device on the network can bind, as the Gree app does).
"""

import json
import socket

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.gree import protocol

TIMEOUT = 3
RETRIES = 2


def split_address(ip):
    """"192.168.0.40" or "127.0.0.1:40123" (a simulated unit) -> (host, port)."""
    host, _, port = (ip or "").rpartition(":") if (ip or "").count(":") == 1 else (ip, "", "")
    return (host or ip), int(port) if port.isdigit() else protocol.PORT


def exchange(ip, envelope, timeout=None, retries=None):
    """One request to a unit -> its answer (dict). DriverError("unreachable") when it does not answer."""
    timeout = TIMEOUT if timeout is None else timeout
    retries = RETRIES if retries is None else retries
    host, port = split_address(ip)
    data = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        for _ in range(retries + 1):
            try:
                sock.sendto(data, (host, port))
                answer, _ = sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError as error:
                raise DriverError("unreachable", "the unit at %s did not answer (%s)" % (ip, error))
            try:
                return json.loads(answer.decode("utf-8"))
            except ValueError:
                raise DriverError("protocol_error", "the unit at %s answered something unexpected" % ip)
        raise DriverError("unreachable", "the unit at %s did not answer" % ip)
    finally:
        sock.close()


def scan(targets=("255.255.255.255",), seconds=3):
    """The units that answer a scan sent to `targets` (broadcast or unicast addresses) -> [{"ip", "mac", ...}]."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(seconds)
    found = {}
    try:
        for target in targets:
            host, port = split_address(target)
            sock.sendto(b'{"t":"scan"}', (host, port))
        while True:
            try:
                data, (host, port) = sock.recvfrom(65536)
            except socket.timeout:
                break
            try:
                unit = protocol.read_scan(json.loads(data.decode("utf-8")))
            except ValueError:
                continue
            address = host if port == protocol.PORT else "%s:%d" % (host, port)
            found[unit["mac"]] = dict(unit, ip=address)
    except OSError:
        pass
    finally:
        sock.close()
    return list(found.values())


def identify(ip):
    """Who answers at `ip` -> {"ip", "mac", "name", "model", "firmware", "gcm"}; DriverError when no Gree unit."""
    try:
        return dict(protocol.read_scan(exchange(ip, {"t": "scan"})), ip=ip)
    except ValueError:
        raise DriverError("unsupported", "no Gree unit answers at %s" % ip)


def bind(ip, mac, gcm):
    """The unit's own key (16 characters); DriverError when it does not bind."""
    try:
        return protocol.read_bind(exchange(ip, protocol.bind_request(mac, gcm)), gcm)
    except ValueError as error:
        raise DriverError("protocol_error", str(error))


class GreeConnection(Connection):
    """One paired unit: `ask(message)` encrypts it with the unit's key, sends it and returns the decrypted answer.
    Available while the unit answered the last request."""

    def __init__(self, ip, mac, key, gcm=False, timeout=None):
        super().__init__()
        self.ip, self.mac, self.key, self.gcm, self.timeout = ip, mac, key, gcm, timeout
        self._available = False

    def connect(self):
        pass  # nothing to open: every request is one datagram

    def close(self):
        self._available = False

    @property
    def available(self):
        return self._available

    def ask(self, message):
        try:
            answer = exchange(self.ip, protocol.wrap(self.mac, self.key, message, self.gcm), self.timeout)
        except DriverError:
            self._available = False
            raise
        try:
            reply = protocol.unwrap(self.key, answer)
        except ValueError as error:
            raise DriverError("protocol_error", "the unit's answer cannot be read with its key (%s)" % error)
        self._available = True
        return reply
