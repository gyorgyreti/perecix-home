"""A simulated ESPHome Bluetooth proxy, with a Bluetooth LED strip near it.

MockProxy is the proxy: its API key (or none), what it is, its connection slots and the Bluetooth devices it hears
(a Triones-like LED strip by default: the bytes go to drivers/triones' simulated strip where that driver is there).
It answers two ways:
- `serve(sock)`: the real ESPHome native API on a socket (plaintext, or Noise with its key), for the tests of the
  real link (drivers/_core/ble_proxy.ProxyLink); `socket_pair()` gives the client's end;
- MockProxyConnection: the same calls as ProxyLink, in memory (no thread, no socket): the simulated device on a
  controller and in the Dev Tool. While connected it is registered for the Bluetooth drivers (ble_proxy.route).
"""

import hashlib
import socket
import threading
import time

from drivers._core import ble_proxy, protobuf
from drivers._core.ble_proxy import (
    CCCD,
    DEVICE_CONNECTION,
    DEVICE_INFO_REQUEST,
    DEVICE_INFO_RESPONSE,
    DEVICE_REQUEST,
    DISCONNECT_REQUEST,
    DISCONNECT_RESPONSE,
    FEATURE_ACTIVE_CONNECTIONS,
    FEATURE_PASSIVE_SCAN,
    FEATURE_RAW_ADVERTISEMENTS,
    FEATURE_REMOTE_CACHING,
    FREE,
    GET_SERVICES,
    HELLO_REQUEST,
    HELLO_RESPONSE,
    NOTIFY,
    NOTIFY_DATA,
    NOTIFY_RESPONSE,
    PING_REQUEST,
    PING_RESPONSE,
    RAW_ADVERTISEMENTS,
    REQUEST_DISCONNECT,
    SERVICES,
    SERVICES_DONE,
    SUBSCRIBE_ADVERTISEMENTS,
    SUBSCRIBE_FREE,
    WRITE,
    WRITE_DESCRIPTOR,
    WRITE_RESPONSE,
    encode,
    mac_number,
    mac_text,
    uuid_longs,
    zigzag,
)
from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice

FEATURES = FEATURE_PASSIVE_SCAN | FEATURE_ACTIVE_CONNECTIONS | FEATURE_REMOTE_CACHING | FEATURE_RAW_ADVERTISEMENTS
VERSION = "2026.11.0"
LABEL = lambda hu, en: {"hu": hu, "en": en}  # noqa: E731
_UUID = "0000%s-0000-1000-8000-00805f9b34fb"
# A Triones strip's GATT table (as the common ones have it): write ffd9 in ffd5, its state notified on ffd4 in ffd0.
STRIP_GATT = [{"uuid": _UUID % "ffd5", "handle": 10, "characteristics": [
                  {"uuid": _UUID % "ffd9", "handle": 12, "properties": 0x04 | 0x08, "descriptors": []}]},
              {"uuid": _UUID % "ffd0", "handle": 20, "characteristics": [
                  {"uuid": _UUID % "ffd4", "handle": 22, "properties": 0x10, "descriptors": [{"uuid": CCCD, "handle": 23}]}]}]


class StripNearby:
    """A Bluetooth LED strip near the proxy: its address, its advertised name, its GATT table and its bytes (to
    drivers/triones' simulated strip; without that driver it hears and keeps the last bytes only)."""

    def __init__(self, address):
        self.address = address
        self.name = "Triones-" + address.replace(":", "")[-4:]
        self.rssi = -64
        self.gatt = STRIP_GATT
        self.written = []
        try:
            from drivers.triones.mock import MockStrip
            self.strip = MockStrip()
        except ImportError:  # the Dev Tool loads one driver folder: the proxy alone
            self.strip = None

    def write(self, handle, data):
        """Bytes written to a characteristic -> [(handle, bytes notified)]."""
        self.written.append((handle, bytes(data)))
        if handle != 12 or self.strip is None:
            return []
        answer = self.strip.respond(bytes(data))
        return [(22, answer)] if answer else []


class MockProxy(MockDevice):
    def __init__(self, key="", name="bluetooth-proxy-sim", seed="sim"):
        super().__init__()
        digest = hashlib.sha256(seed.encode("utf-8")).digest()
        self.key, self.name = key, name
        self.friendly_name = "Bluetooth proxy (simulated)" if name == "bluetooth-proxy-sim" else name
        self.mac = mac_text(int.from_bytes(b"\x24\x6f" + digest[:4], "big"))  # an Espressif-like address
        self.limit = 3
        self.nearby = {}            # address -> StripNearby, in range
        self.away = {}              # out of range (Simulation)
        strip = StripNearby(mac_text(int.from_bytes(b"\xbe\x16" + digest[4:8], "big")))
        self.nearby[strip.address] = strip
        self.connected = {}         # address -> {"notify": set(handles), "cccd": {handle: bytes}}
        self.sessions = 0           # API clients connected now (the socket ones)
        self.lock = threading.RLock()

    @classmethod
    def for_record(cls, record):
        """A simulated proxy: encrypted with the key its record keeps (a new one the first time)."""
        key = (record or {}).get("key")
        seed = str((record or {}).get("address") or (record or {}).get("ip") or "sim")
        try:
            from drivers.esphome_proxy.driver import read_key
            key = read_key(key) if key else ""
        except DriverError:
            key = ""
        return cls(key=key or _seeded_key(seed), seed=seed)

    def record_fields(self):
        return {"key": self.key}

    def pairing_hints(self):
        return {"account_password": self.key} if self.key else {}

    def simulations(self):
        strip = next(iter(self.nearby.values()), None) or next(iter(self.away.values()), None)
        if strip is None:
            return []
        return [{"id": "strip_away", "label": LABEL("A LED-szalag kikerül a proxy hatótávjából / visszakerül",
                                                    "The LED strip goes out of the proxy's range / comes back")}]

    def simulate(self, action):
        if action != "strip_away":
            raise DriverError("unsupported", "no such simulated event: %r" % (action,))
        with self.lock:
            if self.nearby:
                address, strip = self.nearby.popitem()
                self.away[address] = strip
                self.connected.pop(address, None)
            elif self.away:
                address, strip = self.away.popitem()
                self.nearby[address] = strip
        self.report({"heard": sorted(self.nearby)})

    def respond(self, request):
        return None  # its calls are MockProxyConnection's (in memory) or serve()'s (on a socket)

    # ---- the Bluetooth side, shared by both ways ----

    def heard(self):
        with self.lock:
            return [{"address": strip.address, "local_name": strip.name, "rssi": strip.rssi, "address_type": 0,
                     "at": time.time()} for strip in self.nearby.values()]

    def free(self):
        with self.lock:
            return self.limit - len(self.connected)

    def ble_connect(self, address):
        with self.lock:
            if address not in self.nearby:
                return False, 133  # ESP_GATT_ERROR: nobody answers there
            if address not in self.connected and len(self.connected) >= self.limit:
                return False, 0x103
            self.connected.setdefault(address, {"notify": set(), "cccd": {}})
            return True, 0

    def ble_disconnect(self, address):
        with self.lock:
            self.connected.pop(address, None)

    def ble_write(self, address, handle, data):
        with self.lock:
            strip, state = self.nearby.get(address), self.connected.get(address)
            if strip is None or state is None:
                raise DriverError("unreachable", "not connected to %s" % address)
            notified = strip.write(handle, data)
            return [(handle, payload) for handle, payload in notified
                    if handle in state["notify"] and state["cccd"].get(handle + 1) in (b"\x01\x00", b"\x02\x00")]


def _seeded_key(seed):
    import base64
    return base64.b64encode(hashlib.sha256(("esphome-proxy-key:" + seed).encode("utf-8")).digest()).decode("ascii")


# ---- in memory: the simulated device's link ------------------------------------------------------------------

class MockProxyConnection(MockConnection):
    """ProxyLink's calls on a MockProxy, in memory; a wrong key is refused as the real proxy does."""

    simulated = True  # what it hears goes onto a controller's simulated network

    def __init__(self, target, device=None, **behaviour):
        super().__init__(device or MockProxy(), **behaviour)
        self.key = ""
        if isinstance(target, dict):
            from drivers.esphome_proxy.driver import read_key
            try:
                self.key = read_key(target.get("key"))
            except DriverError:
                self.key = "?"  # no key at all: refused
        self.error = None
        self.on_state = None
        self.on_heard = None
        self._notify = {}  # (address, handle) -> callback
        self._told = set()

    @property
    def name(self):
        return self.device.friendly_name  # as ProxyLink names a proxy: its friendly name

    @property
    def connected(self):
        return self.available

    @property
    def info(self):
        return {"name": self.device.name, "friendly_name": self.device.friendly_name, "mac": self.device.mac,
                "esphome_version": VERSION, "model": "esp32dev", "manufacturer": "Espressif", "features": FEATURES,
                "bluetooth_mac": self.device.mac}

    def connect(self):
        if self.offline:
            self.error = "unreachable"
            ble_proxy.unregister(self)
            raise DriverError("unreachable", "the simulated proxy is off")
        if self.key != self.device.key:
            self.error = "auth_failed"
            raise DriverError("auth_failed", "the simulated proxy wants another API key")
        first = not self._connected
        super().connect()
        self.error = None
        ble_proxy.register(self)
        if first:
            self._announce()

    def close(self):
        super().close()
        ble_proxy.unregister(self)

    def notify(self, state):
        """The proxy told something (a strip came or went): new addresses to the discovery, its state to the
        driver."""
        super().notify(state)
        self._announce()
        if self.on_state:
            self.on_state()

    def _announce(self):
        # A simulated proxy's news: the controller puts what it hears onto its simulated network.
        items = [dict(item, via=self.name, simulated=True) for item in self.device.heard() if item["address"] not in self._told]
        self._told = {item["address"] for item in self.device.heard()}
        if items:
            ble_proxy.announce(items)

    def heard(self, seconds=ble_proxy.HEARD_SECONDS):
        return self.device.heard() if self.available else []

    def hears(self, address, seconds=ble_proxy.HEARD_SECONDS):
        return next((item for item in self.heard() if item["address"] == address.upper()), None)

    def state(self):
        return {"connected": self.available, "error": self.error, "info": self.info, "free": self.device.free(),
                "limit": self.device.limit, "heard": len(self.heard())}

    def ble_connect(self, address, timeout=None):
        self.connect()
        ok, error = self.device.ble_connect(address.upper())
        if not ok:
            raise DriverError("unreachable", "the proxy could not connect to %s (error %d)" % (address, error))
        return 247

    def ble_connected(self, address):
        return self.available and address.upper() in self.device.connected

    def ble_services(self, address):
        strip = self.device.nearby.get(address.upper())
        if strip is None:
            raise DriverError("unreachable", "%s is not in range" % address)
        return ble_proxy.services([{2: [_service_bytes(item) for item in strip.gatt]}])

    def ble_write(self, address, handle, data, response=False):
        for notified_handle, payload in self.device.ble_write(address.upper(), handle, data):
            callback = self._notify.get((address.upper(), notified_handle))
            if callback:
                callback(notified_handle, payload)

    def ble_notify(self, address, handle, callback, cccd=None, indicate=False):
        state = self.device.connected.get(address.upper())
        if state is None:
            raise DriverError("unreachable", "not connected to %s" % address)
        if callback:
            self._notify[(address.upper(), handle)] = callback
            state["notify"].add(handle)
            if cccd is not None:
                state["cccd"][cccd] = b"\x02\x00" if indicate else b"\x01\x00"
        else:
            self._notify.pop((address.upper(), handle), None)
            state["notify"].discard(handle)

    def ble_disconnect(self, address):
        self.device.ble_disconnect(address.upper())



def _service_bytes(service):
    """One GATT service as BluetoothGATTService bytes (the simulated proxy's answer)."""
    chars = []
    for char in service["characteristics"]:
        descriptors = [encode([(1, number) for number in uuid_longs(item["uuid"])] + [(2, item["handle"])])
                       for item in char["descriptors"]]
        chars.append(encode([(1, number) for number in uuid_longs(char["uuid"])] + [(2, char["handle"]), (3, char["properties"])]
                            + [(4, item) for item in descriptors]))
    return encode([(1, number) for number in uuid_longs(service["uuid"])] + [(2, service["handle"])] + [(3, item) for item in chars])


# ---- on a socket: the real API, for the tests of the real link ------------------------------------------------

def serve(proxy, sock, plaintext_only=False):
    """Answers one API client on `sock` as an ESPHome proxy does, until it leaves (a thread's body)."""
    sender = receiver = None

    def send(kind, payload=b""):
        frame = ble_proxy.noise_message(sender, kind, payload) if sender else ble_proxy.plain_frame(kind, payload)
        sock.sendall(frame)

    try:
        first = ble_proxy._recv_exact(sock, 1)[0]
        if proxy.key and not plaintext_only:
            if first != 0x01:  # a plaintext client: an encrypted proxy says so (a 0x01 frame) and leaves
                sock.sendall(ble_proxy.noise_frame(b"\x01Bad indicator byte"))
                return
            rest = ble_proxy._recv_exact(sock, 2)
            ble_proxy._recv_exact(sock, rest[0] << 8 | rest[1])  # the client's hello (empty)
            message = ble_proxy.read_noise_frame(sock)
            noise = ble_proxy.NoiseHandshake(ble_proxy.decode_key(proxy.key), initiator=False)
            sock.sendall(ble_proxy.noise_frame(b"\x01" + proxy.name.encode() + b"\x00" + proxy.mac.encode() + b"\x00"))
            try:
                noise.read_first(message[1:])
            except DriverError:
                sock.sendall(ble_proxy.noise_frame(b"\x01Handshake MAC failure"))
                return
            sock.sendall(ble_proxy.noise_frame(b"\x00" + noise.write_second()))
            sender, receiver = noise.split()
        elif first != 0x00:  # an encrypted client at a plaintext proxy: it answers plaintext and leaves
            send(DISCONNECT_REQUEST)
            return
        with proxy.lock:
            proxy.sessions += 1
        while True:
            if receiver:
                kind, payload = ble_proxy.open_noise_message(receiver, ble_proxy.read_noise_frame(sock))
            else:
                kind, payload = ble_proxy.read_plain(sock, first if first == 0x00 and sender is None else None)
                first = None
            fields = protobuf.decode(payload)
            number = protobuf.first(fields, 1, 0)
            if kind == HELLO_REQUEST:
                send(HELLO_RESPONSE, encode([(1, 1), (2, 10), (3, "esphome v%s" % VERSION), (4, proxy.name)]))
            elif kind == DEVICE_INFO_REQUEST:
                send(DEVICE_INFO_RESPONSE, encode([(2, proxy.name), (3, proxy.mac), (4, VERSION), (6, "esp32dev"),
                                                   (12, "Espressif"), (13, proxy.friendly_name), (15, FEATURES),
                                                   (18, proxy.mac)]))
            elif kind == SUBSCRIBE_ADVERTISEMENTS:
                send(RAW_ADVERTISEMENTS, encode([(1, encode([(1, mac_number(item["address"])), (2, zigzag(item["rssi"])),
                                                             (3, 0), (4, ble_proxy.advertisement_data(item["local_name"]))]))
                                                 for item in proxy.heard()]))
            elif kind == SUBSCRIBE_FREE:
                send(FREE, encode([(1, proxy.free()), (2, proxy.limit)]))
            elif kind == DEVICE_REQUEST:
                address = mac_text(number)
                if protobuf.first(fields, 2, 0) == REQUEST_DISCONNECT:
                    proxy.ble_disconnect(address)
                    send(DEVICE_CONNECTION, encode([(1, number), (2, False)]))
                else:
                    ok, error = proxy.ble_connect(address)
                    send(DEVICE_CONNECTION, encode([(1, number), (2, ok), (3, 247 if ok else 0), (4, error)]))
                send(FREE, encode([(1, proxy.free()), (2, proxy.limit)]))
            elif kind == GET_SERVICES:
                strip = proxy.nearby.get(mac_text(number))
                if strip is not None:
                    send(SERVICES, encode([(1, number)] + [(2, _service_bytes(item)) for item in strip.gatt]))
                send(SERVICES_DONE, encode([(1, number)]))
            elif kind == WRITE:
                handle = protobuf.first(fields, 2, 0)
                notified = proxy.ble_write(mac_text(number), handle, protobuf.first(fields, 4, b""))
                if protobuf.first(fields, 3, 0):
                    send(WRITE_RESPONSE, encode([(1, number), (2, handle)]))
                for notified_handle, data in notified:
                    send(NOTIFY_DATA, encode([(1, number), (2, notified_handle), (3, data)]))
            elif kind == NOTIFY:
                handle = protobuf.first(fields, 2, 0)
                state = proxy.connected.get(mac_text(number))
                if state is not None:
                    (state["notify"].add if protobuf.first(fields, 3, 0) else state["notify"].discard)(handle)
                send(NOTIFY_RESPONSE, encode([(1, number), (2, handle)]))
            elif kind == WRITE_DESCRIPTOR:
                handle = protobuf.first(fields, 2, 0)
                state = proxy.connected.get(mac_text(number))
                if state is not None:
                    state["cccd"][handle] = protobuf.first(fields, 3, b"")
                send(WRITE_RESPONSE, encode([(1, number), (2, handle)]))
            elif kind == PING_REQUEST:
                send(PING_RESPONSE)
            elif kind == DISCONNECT_REQUEST:
                send(DISCONNECT_RESPONSE)
                return
    except (OSError, ConnectionError, DriverError):
        return
    finally:
        with proxy.lock:
            proxy.sessions = max(0, proxy.sessions - 1)
        try:
            sock.close()
        except OSError:
            pass


def socket_pair(proxy, plaintext_only=False):
    """A connected socket to the simulated proxy (its other end served on a thread of its own)."""
    ours, theirs = socket.socketpair()
    threading.Thread(target=serve, args=(proxy, theirs, plaintext_only), daemon=True, name="mock-ble-proxy").start()
    return ours
