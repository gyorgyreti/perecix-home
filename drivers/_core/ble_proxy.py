"""Bluetooth through an ESPHome Bluetooth proxy: a small ESP32 near the device that the controller reaches over the
network (the way Home Assistant reaches far Bluetooth devices). Nothing to install: the ESPHome native API is spoken
here (plaintext, or encrypted with the device's API key: Noise_NNpsk0_25519_ChaChaPoly_SHA256 on the `cryptography`
package the controller already has).

- `NoiseHandshake`: the Noise pattern, both sides (the simulated proxy answers with the responder).
- `ProxyLink`: one lasting connection to one proxy (a reader thread): what it hears (advertisements), its free
  connection slots, and the GATT calls of an active connection through it (connect, services, write, notify).
- The routes: every connected proxy link is registered here; `route(address)` names the proxy that heard a
  Bluetooth address lately (the strongest), `heard()` lists what the proxies hear (for the shared discovery).
- `ProxyBleClient`: the part of bleak's BleakClient the Bluetooth drivers use (connect, services, write_gatt_char,
  start_notify, stop_notify, disconnect), through a proxy link, for an asyncio loop.

Protocol knowledge from ESPHome's api.proto and aioesphomeapi / bleak-esphome (read only, nothing copied):
messages are framed as 0x00 <varint size> <varint type> <protobuf> (plaintext) or 0x01 <u16 size> <encrypted
<u16 type> <u16 size> <protobuf>> (Noise). See drivers/esphome_proxy/NOTES.md.
"""

import asyncio
import base64
import binascii
import hashlib
import hmac
import socket
import threading
import time

from drivers._core import protobuf
from drivers._core.errors import DriverError

PORT = 6053
CLIENT_INFO = "Perecix Home"
API_VERSION = (1, 10)
NOISE_NAME = b"Noise_NNpsk0_25519_ChaChaPoly_SHA256"
NOISE_PROLOGUE = b"NoiseAPIInit\x00\x00"
CONNECT_SECONDS = 10       # the TCP connection, the handshake and the hello
REQUEST_SECONDS = 10       # an answer to one request
BLE_CONNECT_SECONDS = 20   # a Bluetooth connection through the proxy
PING_SECONDS = 20          # a ping when nothing came for this long (the proxy drops a silent client)
HEARD_SECONDS = 300        # an advertisement heard this long ago still routes its address through the proxy

# Message types (api.proto `option (id)`).
HELLO_REQUEST, HELLO_RESPONSE, AUTH_REQUEST, AUTH_RESPONSE = 1, 2, 3, 4
DISCONNECT_REQUEST, DISCONNECT_RESPONSE, PING_REQUEST, PING_RESPONSE = 5, 6, 7, 8
DEVICE_INFO_REQUEST, DEVICE_INFO_RESPONSE = 9, 10
SUBSCRIBE_ADVERTISEMENTS, ADVERTISEMENT, DEVICE_REQUEST, DEVICE_CONNECTION = 66, 67, 68, 69
GET_SERVICES, SERVICES, SERVICES_DONE, READ, READ_RESPONSE, WRITE = 70, 71, 72, 73, 74, 75
WRITE_DESCRIPTOR, NOTIFY, NOTIFY_DATA, SUBSCRIBE_FREE, FREE, GATT_ERROR = 77, 78, 79, 80, 81, 82
WRITE_RESPONSE, NOTIFY_RESPONSE, UNSUBSCRIBE_ADVERTISEMENTS, RAW_ADVERTISEMENTS = 83, 84, 87, 93
# BluetoothProxyFeature bits (DeviceInfoResponse.bluetooth_proxy_feature_flags).
FEATURE_PASSIVE_SCAN, FEATURE_ACTIVE_CONNECTIONS, FEATURE_REMOTE_CACHING = 1, 2, 4
FEATURE_RAW_ADVERTISEMENTS = 32
SUBSCRIBE_RAW = 1  # BluetoothProxySubscriptionFlag.RAW_ADVERTISEMENTS
# BluetoothDeviceRequestType.
REQUEST_DISCONNECT, REQUEST_CONNECT_V3_WITH_CACHE, REQUEST_CONNECT_V3_WITHOUT_CACHE = 1, 4, 5
# GATT characteristic properties (Bluetooth Core) -> bleak's names.
PROPERTIES = ((0x01, "broadcast"), (0x02, "read"), (0x04, "write-without-response"), (0x08, "write"),
              (0x10, "notify"), (0x20, "indicate"), (0x40, "authenticated-signed-writes"), (0x80, "extended-properties"))
CCCD = "00002902-0000-1000-8000-00805f9b34fb"
BASE_UUID = "-0000-1000-8000-00805f9b34fb"


# ---- protobuf as ESPHome uses it ---------------------------------------------------------------------------------

def _varint(value):
    value &= (1 << 64) - 1  # a negative int32 / int64 as protobuf writes it (ten bytes)
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def zigzag(value):
    return (value << 1) ^ (value >> 63)


def unzigzag(value):
    return (value >> 1) ^ -(value & 1)


def signed32(value):
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value & 0x80000000 else value


def encode(fields):
    """[(field number, int | bool | str | bytes)] -> protobuf bytes (in the order given; ints as varints)."""
    out = bytearray()
    for number, value in fields:
        if isinstance(value, (bool, int)):
            out += _varint(number << 3) + _varint(int(value))
        else:
            data = value.encode("utf-8") if isinstance(value, str) else bytes(value)
            out += _varint(number << 3 | 2) + _varint(len(data)) + data
    return bytes(out)


def numbers(values):
    """A repeated integer field's values: each one written alone, or packed into one byte string (proto3's default)."""
    found = []
    for value in values or []:
        if isinstance(value, int):
            found.append(value)
            continue
        offset = 0
        while offset < len(value):
            number = shift = 0
            while True:
                byte = value[offset]
                offset += 1
                number |= (byte & 0x7F) << shift
                shift += 7
                if not byte & 0x80:
                    break
            found.append(number)
    return found


def mac_text(address):
    """A 48-bit address (uint64) -> "AA:BB:CC:DD:EE:FF"."""
    return ":".join("%02X" % ((address >> shift) & 0xFF) for shift in range(40, -8, -8))


def mac_number(text):
    """"AA:BB:CC:DD:EE:FF" (or with dashes) -> the uint64 the proxy takes; ValueError for anything else."""
    parts = text.replace("-", ":").split(":")
    if len(parts) != 6:
        raise ValueError("not a Bluetooth address: %r" % (text,))
    return int("".join("%02x" % int(part, 16) for part in parts), 16)


def uuid_text(longs, short):
    """A GATT UUID as ESPHome sends it (two uint64s, or a 16/32-bit short one) -> its lower-case text."""
    if short:
        return ("%04x" % short if short <= 0xFFFF else "%08x" % short).rjust(8, "0") + BASE_UUID
    if len(longs) == 2:
        value = "%016x%016x" % (longs[0], longs[1])
        return "%s-%s-%s-%s-%s" % (value[:8], value[8:12], value[12:16], value[16:20], value[20:])
    return None


def uuid_longs(text):
    """The other way (the simulated proxy): a UUID's text -> its two uint64s."""
    value = text.replace("-", "")
    return [int(value[:16], 16), int(value[16:], 16)]


def local_name(data):
    """A raw advertisement's (or scan response's) AD structures -> its complete or shortened local name, or None."""
    name, offset = None, 0
    while offset + 1 < len(data):
        size = data[offset]
        if size == 0:
            break
        kind, value = data[offset + 1], data[offset + 2:offset + 1 + size]
        if kind == 0x09:
            return value.decode("utf-8", "replace")
        if kind == 0x08:
            name = value.decode("utf-8", "replace")
        offset += 1 + size
    return name


def advertisement_data(name):
    """The simulated proxy's side: flags and a complete local name as AD structures."""
    raw = name.encode("utf-8")[:29]
    return bytes([2, 0x01, 0x06, len(raw) + 1, 0x09]) + raw


def device_info(fields):
    """DeviceInfoResponse -> {"name", "mac", "esphome_version", "model", "manufacturer", "friendly_name",
    "features", "bluetooth_mac"}."""
    text = lambda number: protobuf.text(protobuf.first(fields, number, b"")) or None  # noqa: E731
    return {"name": text(2), "mac": text(3), "esphome_version": text(4), "model": text(6), "manufacturer": text(12),
            "friendly_name": text(13), "features": protobuf.first(fields, 15, 0) or 0, "bluetooth_mac": text(18)}


def services(fields_list):
    """BluetoothGATTGetServicesResponse messages -> [{"uuid", "handle", "characteristics": [{"uuid", "handle",
    "properties": [names], "descriptors": [{"uuid", "handle"}]}]}]."""
    found = []
    for fields in fields_list:
        for raw in fields.get(2, []):
            service = protobuf.decode(raw)
            item = {"uuid": uuid_text(numbers(service.get(1)), protobuf.first(service, 4, 0)),
                    "handle": protobuf.first(service, 2, 0), "characteristics": []}
            for raw_char in service.get(3, []):
                char = protobuf.decode(raw_char)
                bits = protobuf.first(char, 3, 0)
                item["characteristics"].append({
                    "uuid": uuid_text(numbers(char.get(1)), protobuf.first(char, 5, 0)),
                    "handle": protobuf.first(char, 2, 0),
                    "properties": [name for bit, name in PROPERTIES if bits & bit],
                    "descriptors": [{"uuid": uuid_text(numbers(desc.get(1)), protobuf.first(desc, 3, 0)),
                                     "handle": protobuf.first(desc, 2, 0)}
                                    for desc in map(protobuf.decode, char.get(4, []))]})
            found.append(item)
    return found


# ---- Noise_NNpsk0_25519_ChaChaPoly_SHA256 ------------------------------------------------------------------------

def decode_key(text):
    """The API encryption key as ESPHome shows it (base64 of 32 bytes) -> its bytes; ValueError when it is not one."""
    try:
        raw = binascii.a2b_base64((text or "").strip())
    except (binascii.Error, ValueError):
        raise ValueError("not a base64 key")
    if len(raw) != 32:
        raise ValueError("the key is not 32 bytes")
    return raw


def _hmac(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def _hkdf(chaining_key, material, count):
    temp = _hmac(chaining_key, material)
    out, last = [], b""
    for index in range(1, count + 1):
        last = _hmac(temp, last + bytes([index]))
        out.append(last)
    return out


def _nonce(number):
    return b"\x00\x00\x00\x00" + number.to_bytes(8, "little")


class CipherState:
    """One direction's ChaCha20-Poly1305 key and its counter."""

    def __init__(self, key):
        from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
        self.cipher, self.n = ChaCha20Poly1305(key), 0

    def encrypt(self, data, ad=b""):
        out = self.cipher.encrypt(_nonce(self.n), bytes(data), ad or None)
        self.n += 1
        return out

    def decrypt(self, data, ad=b""):
        from cryptography.exceptions import InvalidTag
        try:
            out = self.cipher.decrypt(_nonce(self.n), bytes(data), ad or None)
        except InvalidTag:
            raise DriverError("auth_failed", "the encrypted message does not open with this key")
        self.n += 1
        return out


class NoiseHandshake:
    """The NNpsk0 handshake (-> psk, e; <- e, ee), as the initiator (the controller) or the responder (the simulated
    proxy). `ephemeral`: a fixed private key (the test vectors), else a new one."""

    def __init__(self, psk, initiator=True, prologue=NOISE_PROLOGUE, ephemeral=None):
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        self.initiator, self.psk = initiator, psk
        self.h = NOISE_NAME.ljust(32, b"\x00") if len(NOISE_NAME) <= 32 else hashlib.sha256(NOISE_NAME).digest()
        self.ck, self.k, self.n = self.h, None, 0
        self.e = X25519PrivateKey.from_private_bytes(ephemeral) if ephemeral else X25519PrivateKey.generate()
        self.re = None
        self._mix_hash(prologue)

    def _public(self):
        from cryptography.hazmat.primitives import serialization
        return self.e.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)

    def _mix_hash(self, data):
        self.h = hashlib.sha256(self.h + bytes(data)).digest()

    def _mix_key(self, material):
        self.ck, key = _hkdf(self.ck, material, 2)
        self.k, self.n = key, 0

    def _mix_key_and_hash(self, material):
        self.ck, temp_h, key = _hkdf(self.ck, material, 3)
        self._mix_hash(temp_h)
        self.k, self.n = key, 0

    def _cipher(self):
        state = CipherState(self.k)
        state.n = self.n
        return state

    def _encrypt_and_hash(self, payload):
        if self.k is None:
            out = bytes(payload)
        else:
            state = self._cipher()
            out = state.encrypt(payload, self.h)
            self.n = state.n
        self._mix_hash(out)
        return out

    def _decrypt_and_hash(self, data):
        if self.k is None:
            out = bytes(data)
        else:
            state = self._cipher()
            out = state.decrypt(data, self.h)
            self.n = state.n
        self._mix_hash(data)
        return out

    def _ephemeral(self, public):
        self._mix_hash(public)
        self._mix_key(public)  # a PSK handshake mixes its ephemeral keys into the key too

    def _dh(self):
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
        return self.e.exchange(X25519PublicKey.from_public_bytes(self.re))

    def write_first(self, payload=b""):
        """The initiator's message: psk, e (and the payload, encrypted)."""
        self._mix_key_and_hash(self.psk)
        public = self._public()
        self._ephemeral(public)
        return public + self._encrypt_and_hash(payload)

    def read_first(self, message):
        """The responder reads the initiator's message -> its payload; DriverError("auth_failed") for another key."""
        if len(message) < 48:
            raise DriverError("protocol_error", "the handshake's first message is too short")
        self._mix_key_and_hash(self.psk)
        self.re = bytes(message[:32])
        self._ephemeral(self.re)
        return self._decrypt_and_hash(message[32:])

    def write_second(self, payload=b""):
        """The responder's message: e, ee (and the payload, encrypted)."""
        public = self._public()
        self._ephemeral(public)
        self._mix_key(self._dh())
        return public + self._encrypt_and_hash(payload)

    def read_second(self, message):
        """The initiator reads the responder's message -> its payload; DriverError("auth_failed") for another key."""
        if len(message) < 48:
            raise DriverError("protocol_error", "the handshake's second message is too short")
        self.re = bytes(message[:32])
        self._ephemeral(self.re)
        self._mix_key(self._dh())
        return self._decrypt_and_hash(message[32:])

    def split(self):
        """The two transport ciphers -> (sending, receiving) for this side."""
        first, second = _hkdf(self.ck, b"", 2)
        first, second = CipherState(first), CipherState(second)
        return (first, second) if self.initiator else (second, first)


# ---- the frames --------------------------------------------------------------------------------------------------

def _recv_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("the proxy closed the connection")
        data += chunk
    return bytes(data)


def _recv_varint(sock):
    value = shift = 0
    while True:
        byte = _recv_exact(sock, 1)[0]
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value
        shift += 7
        if shift > 63:
            raise DriverError("protocol_error", "a varint too long")


def plain_frame(kind, payload):
    return b"\x00" + _varint(len(payload)) + _varint(kind) + payload


def read_plain(sock, first=None):
    """One plaintext message -> (type, payload); `first`: its preamble byte, already read."""
    preamble = first if first is not None else _recv_exact(sock, 1)[0]
    if preamble != 0x00:
        raise DriverError("auth_failed" if preamble == 0x01 else "protocol_error",
                          "the proxy speaks encrypted: its API key is needed" if preamble == 0x01 else "a frame marker %r" % preamble)
    size = _recv_varint(sock)
    kind = _recv_varint(sock)
    return kind, _recv_exact(sock, size)


def noise_frame(payload):
    if len(payload) > 0xFFFF:
        raise DriverError("protocol_error", "a frame too long")
    return bytes([0x01, len(payload) >> 8, len(payload) & 0xFF]) + payload


def read_noise_frame(sock):
    header = _recv_exact(sock, 3)
    if header[0] != 0x01:
        raise DriverError("auth_failed" if header[0] == 0x00 else "protocol_error",
                          "the proxy speaks plaintext: leave its API key empty" if header[0] == 0x00 else "a frame marker")
    return _recv_exact(sock, header[1] << 8 | header[2])


def noise_message(sender, kind, payload):
    return noise_frame(sender.encrypt(bytes([kind >> 8, kind & 0xFF, len(payload) >> 8, len(payload) & 0xFF]) + payload))


def open_noise_message(receiver, frame):
    data = receiver.decrypt(frame)
    if len(data) < 4:
        raise DriverError("protocol_error", "an encrypted message too short")
    return data[0] << 8 | data[1], data[4:4 + (data[2] << 8 | data[3])]


# ---- one proxy ---------------------------------------------------------------------------------------------------

class ProxyLink:
    """One lasting connection to one ESPHome Bluetooth proxy (host, port, its API key or "" for a plaintext one).
    `connect()` opens it (again, after it dropped); the GATT calls connect it first. `socket_factory(host, port)` ->
    a connected socket (the simulated proxy's)."""

    def __init__(self, host, port=PORT, key="", log=None, socket_factory=None):
        self.host, self.port, self.key = host, int(port or PORT), key or ""
        self.log = log or (lambda *args: None)
        self._factory = socket_factory
        self._sock = None
        self._send_lock, self._connect_lock = threading.Lock(), threading.Lock()
        self._cond = threading.Condition()
        self._inbox = []             # (sequence, type, fields) of the answers not taken yet
        self._seq = 0
        self._sender = self._receiver = None
        self.connected = False
        self.error = None            # the last failure's code, None while connected
        self.info = {}               # device_info()
        self.free = self.limit = None
        self._heard = {}             # address -> {"address", "local_name", "rssi", "address_type", "at"}
        self._ble = {}               # address (int) -> {"connected", "mtu", "notify": {handle: callback}}
        self._last_in = 0.0
        self.on_heard = None         # on_heard([items]) when an address is heard the first time (or by a new name)
        self.on_state = None         # on_state() when it connected, dropped or its free slots changed

    @property
    def name(self):
        return self.info.get("friendly_name") or self.info.get("name") or self.host

    # ---- connecting ----

    def connect(self):
        with self._connect_lock:
            if self.connected:
                return
            self._close_socket()
            try:
                self._open()
            except DriverError as error:
                self.error = error.code
                self._close_socket()
                raise
            except (OSError, ConnectionError) as error:
                self.error = "unreachable"
                self._close_socket()
                raise DriverError("unreachable", "%s:%s: %s" % (self.host, self.port, error))
            self.error = None
            register(self)
        self._changed()

    def _open(self):
        sock = self._factory(self.host, self.port) if self._factory else socket.create_connection(
            (self.host, self.port), timeout=CONNECT_SECONDS)
        sock.settimeout(CONNECT_SECONDS)
        self._sock = sock
        if self.key:
            try:
                psk = decode_key(self.key)
            except ValueError as error:
                raise DriverError("auth_failed", "the API key: %s" % error)
            noise = NoiseHandshake(psk, initiator=True)
            first = noise.write_first()
            sock.sendall(b"\x01\x00\x00" + noise_frame(b"\x00" + first))  # the client hello, then the handshake
            hello = read_noise_frame(sock)
            if not hello or hello[0] != 0x01:
                raise DriverError("protocol_error", "the proxy chose no known protocol")
            answer = read_noise_frame(sock)
            if not answer or answer[0] != 0x00:
                reason = answer[1:].decode("utf-8", "replace") if answer else ""
                raise DriverError("auth_failed" if "MAC failure" in reason else "protocol_error",
                                  "handshake: %s" % (reason or "refused"))
            noise.read_second(answer[1:])
            self._sender, self._receiver = noise.split()
        else:
            self._sender = self._receiver = None
        self.connected = True  # the reader may start: requests go through it from now on
        self._last_in = time.time()
        threading.Thread(target=self._read_loop, args=(sock,), daemon=True, name="ble-proxy-%s" % self.host).start()
        try:
            kind, fields = self.request(HELLO_REQUEST, encode([(1, CLIENT_INFO), (2, API_VERSION[0]), (3, API_VERSION[1])]),
                                        (HELLO_RESPONSE,))
            if protobuf.first(fields, 1, 0) > 1:
                raise DriverError("unsupported", "the proxy speaks API version %s" % protobuf.first(fields, 1, 0))
            self._send(AUTH_REQUEST, b"")  # as Home Assistant: no password (older firmware wants it, newer ignores it)
            _, fields = self.request(DEVICE_INFO_REQUEST, b"", (DEVICE_INFO_RESPONSE,))
            self.info = device_info(fields)
            if not self.info["features"] & FEATURE_ACTIVE_CONNECTIONS:
                raise DriverError("unsupported", "this ESPHome device is no Bluetooth proxy with active connections")
            raw = self.info["features"] & FEATURE_RAW_ADVERTISEMENTS
            self._send(SUBSCRIBE_ADVERTISEMENTS, encode([(1, SUBSCRIBE_RAW)]) if raw else b"")
            self._send(SUBSCRIBE_FREE, b"")
        except DriverError:
            self.connected = False
            raise

    def close(self):
        """Leaves the proxy (its Bluetooth connections through it end with it)."""
        with self._connect_lock:
            if self.connected:
                try:
                    self._send(DISCONNECT_REQUEST, b"")
                except DriverError:
                    pass
            self.connected = False
            self._close_socket()
            unregister(self)
        self._changed()

    def _close_socket(self):
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        with self._cond:
            for state in self._ble.values():
                state["connected"] = False
            self._cond.notify_all()

    def _changed(self):
        if self.on_state:
            try:
                self.on_state()
            except Exception as error:  # the controller's trouble must not stop the reader
                self.log("ble proxy %s: %s" % (self.host, error))

    # ---- messages ----

    def _send(self, kind, payload):
        sock = self._sock
        if sock is None:
            raise DriverError("unreachable", "not connected to the proxy")
        frame = noise_message(self._sender, kind, payload) if self._sender else plain_frame(kind, payload)
        try:
            with self._send_lock:
                sock.sendall(frame)
        except OSError as error:
            self._dropped("send: %s" % error)
            raise DriverError("unreachable", "the proxy connection dropped")

    def request(self, kind, payload, answers, match=None, timeout=REQUEST_SECONDS):
        """Sends one message and waits for its answer: one of `answers` (types) that `match(fields)` takes ->
        (type, fields); a GATT error for the same address -> DriverError."""
        with self._cond:
            since = self._seq
        self._send(kind, payload)
        return self._wait(answers, match, timeout, since)

    def _wait(self, answers, match=None, timeout=REQUEST_SECONDS, since=0):
        """The first answer that came after `since` (a sequence number) of the given types that `match` takes."""
        deadline = time.time() + timeout
        with self._cond:
            while True:
                for index, (seq, kind, fields) in enumerate(self._inbox):
                    if seq <= since:
                        continue
                    if kind in answers and (match is None or match(fields)):
                        del self._inbox[index]
                        return kind, fields
                    if kind == GATT_ERROR and match is not None and match(fields):
                        del self._inbox[index]
                        raise DriverError("protocol_error", "GATT error %d" % signed32(protobuf.first(fields, 3, 0)))
                if not self.connected:
                    raise DriverError(self.error or "unreachable", "the proxy connection dropped")
                left = deadline - time.time()
                if left <= 0:
                    raise DriverError("timeout", "the proxy did not answer")
                self._cond.wait(min(left, 1.0))

    def _read_loop(self, sock):
        sock.settimeout(1.0)
        while self._sock is sock:
            try:
                if self._receiver:
                    kind, payload = open_noise_message(self._receiver, read_noise_frame(sock))
                else:
                    kind, payload = read_plain(sock)
            except socket.timeout:
                if time.time() - self._last_in > PING_SECONDS:
                    self._last_in = time.time()
                    try:
                        self._send(PING_REQUEST, b"")
                    except DriverError:
                        return
                continue
            except (OSError, ConnectionError, DriverError) as error:
                if self._sock is sock:
                    self._dropped(str(error), getattr(error, "code", None) or "unreachable")
                return
            self._last_in = time.time()
            self._handle(kind, payload)

    def _dropped(self, why, code="unreachable"):
        if not self.connected:
            return
        self.log("ble proxy %s: connection lost (%s)" % (self.host, why))
        self.connected, self.error = False, code
        self._close_socket()
        unregister(self)
        self._changed()

    def _handle(self, kind, payload):
        fields = protobuf.decode(payload)
        if kind == PING_REQUEST:
            try:
                self._send(PING_RESPONSE, b"")
            except DriverError:
                pass
        elif kind == DISCONNECT_REQUEST:
            try:
                self._send(DISCONNECT_RESPONSE, b"")
            except DriverError:
                pass
            self._dropped("the proxy said goodbye")
        elif kind == RAW_ADVERTISEMENTS:
            self._heard_items([(protobuf.first(item, 1, 0), unzigzag(protobuf.first(item, 2, 0)), protobuf.first(item, 3, 0),
                                local_name(protobuf.first(item, 4, b"")))
                               for item in map(protobuf.decode, fields.get(1, []))])
        elif kind == ADVERTISEMENT:  # the older, parsed form
            self._heard_items([(protobuf.first(fields, 1, 0), unzigzag(protobuf.first(fields, 3, 0)),
                                protobuf.first(fields, 7, 0), protobuf.text(protobuf.first(fields, 2, b"")) or None)])
        elif kind == NOTIFY_DATA:
            state = self._ble.get(protobuf.first(fields, 1, 0)) or {}
            callback = (state.get("notify") or {}).get(protobuf.first(fields, 2, 0))
            if callback:
                try:
                    callback(protobuf.first(fields, 2, 0), protobuf.first(fields, 3, b""))
                except Exception as error:  # a driver's callback must not stop the reader
                    self.log("ble proxy %s: notify callback failed (%s)" % (self.host, error))
        elif kind == FREE:
            self.free, self.limit = protobuf.first(fields, 1, 0), protobuf.first(fields, 2, 0)
            self._changed()
        else:
            if kind == DEVICE_CONNECTION and not protobuf.first(fields, 2, 0):
                state = self._ble.get(protobuf.first(fields, 1, 0))
                if state is not None:
                    state["connected"] = False
                    state["notify"] = {}
            with self._cond:
                self._seq += 1
                self._inbox.append((self._seq, kind, fields))
                del self._inbox[:-200]
                self._cond.notify_all()

    def _heard_items(self, items):
        new = []
        now = time.time()
        for address, rssi, address_type, name in items:
            if not address:
                continue
            text = mac_text(address)
            known = self._heard.get(text)
            entry = {"address": text, "local_name": name or (known or {}).get("local_name"), "rssi": rssi,
                     "address_type": address_type, "at": now}
            if known is None or (name and name != known.get("local_name")):
                new.append(entry)
            self._heard[text] = entry
        if new and self.on_heard:
            try:
                self.on_heard([dict(item, via=self.name) for item in new if item["local_name"]])
            except Exception as error:
                self.log("ble proxy %s: %s" % (self.host, error))
        announce([dict(item, via=self.name) for item in new if item["local_name"]])

    def heard(self, seconds=HEARD_SECONDS):
        """What it heard lately: [{"address", "local_name", "rssi", "address_type", "at"}]."""
        now = time.time()
        return [dict(item) for item in list(self._heard.values()) if now - item["at"] < seconds]

    def hears(self, address, seconds=HEARD_SECONDS):
        item = self._heard.get(address.upper())
        return item if item and time.time() - item["at"] < seconds else None

    # ---- a Bluetooth connection through it ----

    def ble_connect(self, address, timeout=BLE_CONNECT_SECONDS):
        """Connects the proxy to a Bluetooth device it heard -> its MTU; DriverError when it does not."""
        self.connect()
        heard = self.hears(address)
        number = mac_number(address)
        self._ble[number] = {"connected": False, "mtu": None, "notify": {}}
        cached = self.info["features"] & FEATURE_REMOTE_CACHING
        request = encode([(1, number), (2, REQUEST_CONNECT_V3_WITHOUT_CACHE if cached else 0), (3, True),
                          (4, (heard or {}).get("address_type") or 0)])
        _, fields = self.request(DEVICE_REQUEST, request, (DEVICE_CONNECTION,),
                                 lambda answer: protobuf.first(answer, 1) == number, timeout)
        if not protobuf.first(fields, 2, 0):
            raise DriverError("unreachable", "the proxy could not connect to %s (error %d)"
                              % (address, signed32(protobuf.first(fields, 4, 0))))
        self._ble[number].update(connected=True, mtu=protobuf.first(fields, 3, 0))
        return self._ble[number]["mtu"]

    def ble_connected(self, address):
        state = self._ble.get(mac_number(address))
        return bool(self.connected and state and state["connected"])

    def ble_services(self, address):
        number = mac_number(address)
        with self._cond:
            since = self._seq
        self._send(GET_SERVICES, encode([(1, number)]))
        parts = []
        same = lambda fields: protobuf.first(fields, 1) == number  # noqa: E731
        while True:
            kind, fields = self._wait((SERVICES, SERVICES_DONE), same, REQUEST_SECONDS, since)
            if kind == SERVICES_DONE:
                return services(parts)
            parts.append(fields)

    def ble_write(self, address, handle, data, response=False):
        number = mac_number(address)
        payload = encode([(1, number), (2, handle), (3, bool(response)), (4, bytes(data))])
        if response:
            self.request(WRITE, payload, (WRITE_RESPONSE,), lambda fields: protobuf.first(fields, 1) == number
                         and protobuf.first(fields, 2) == handle)
        else:
            self._send(WRITE, payload)

    def ble_notify(self, address, handle, callback, cccd=None, indicate=False):
        """Turns notifications on (`callback(handle, data)` on the reader thread) or off (callback None). With
        REMOTE_CACHING the client writes the descriptor itself (the proxy did not read the descriptors)."""
        number = mac_number(address)
        state = self._ble.setdefault(number, {"connected": True, "mtu": None, "notify": {}})
        if callback:
            state["notify"][handle] = callback
        else:
            state["notify"].pop(handle, None)
        self.request(NOTIFY, encode([(1, number), (2, handle), (3, bool(callback))]), (NOTIFY_RESPONSE,),
                     lambda fields: protobuf.first(fields, 1) == number and protobuf.first(fields, 2) == handle)
        if callback and cccd is not None and self.info["features"] & FEATURE_REMOTE_CACHING:
            self.request(WRITE_DESCRIPTOR, encode([(1, number), (2, cccd), (3, b"\x02\x00" if indicate else b"\x01\x00")]),
                         (WRITE_RESPONSE,), lambda fields: protobuf.first(fields, 1) == number
                         and protobuf.first(fields, 2) == cccd)

    def ble_disconnect(self, address):
        number = mac_number(address)
        state = self._ble.pop(number, None)
        if state is None or not self.connected:
            return
        try:
            self.request(DEVICE_REQUEST, encode([(1, number), (2, REQUEST_DISCONNECT)]), (DEVICE_CONNECTION,),
                         lambda fields: protobuf.first(fields, 1) == number, 5)
        except DriverError:
            pass

    def state(self):
        """For the proxy's own device view: connected, what it is, its free slots, how many it hears."""
        return {"connected": self.connected, "error": self.error, "info": dict(self.info), "free": self.free,
                "limit": self.limit, "heard": len(self.heard())}


# ---- the routes: which proxy reaches which address -------------------------------------------------------------

_LOCK = threading.Lock()
_LINKS = []
_LISTENERS = []


def register(link):
    with _LOCK:
        if link not in _LINKS:
            _LINKS.append(link)


def unregister(link):
    with _LOCK:
        if link in _LINKS:
            _LINKS.remove(link)


def links():
    with _LOCK:
        return [link for link in _LINKS if link.connected]


def route(address):
    """The connected proxy that heard this Bluetooth address lately (the strongest signal), or None."""
    best = None
    for link in links():
        item = link.hears(address)
        if item and (best is None or (item.get("rssi") or -999) > (best[1].get("rssi") or -999)):
            best = (link, item)
    return best[0] if best else None


def heard():
    """What every connected proxy hears now, for the shared discovery: [{"address", "local_name", "rssi", "via"}]
    ("simulated": a simulated proxy's)."""
    found = {}
    for link in links():
        for item in link.heard():
            if item.get("local_name") and (item["address"] not in found or (item["rssi"] or -999) > (found[item["address"]]["rssi"] or -999)):
                found[item["address"]] = {"address": item["address"], "local_name": item["local_name"],
                                          "rssi": item["rssi"], "via": link.name,
                                          **({"simulated": True} if getattr(link, "simulated", False) else {})}
    return list(found.values())


def listen(callback):
    """callback([items]) when a proxy hears a new address (the discovery takes it at once, not at its next scan)."""
    with _LOCK:
        _LISTENERS.append(callback)


def announce(items):
    """New addresses a proxy hears ([{"address", "local_name", "rssi", "via"}]) to every listener."""
    if not items:
        return
    with _LOCK:
        listeners = list(_LISTENERS)
    for callback in listeners:
        try:
            callback(items)
        except Exception:  # a listener's trouble is its own
            pass


# ---- a bleak-like client through a proxy -----------------------------------------------------------------------

class _Characteristic:
    def __init__(self, item):
        self.uuid, self.handle, self.properties = item["uuid"], item["handle"], list(item["properties"])
        self.descriptors = [dict(descriptor) for descriptor in item["descriptors"]]

    def cccd(self):
        return next((item["handle"] for item in self.descriptors if item["uuid"] == CCCD), None)


class _Service:
    def __init__(self, item):
        self.uuid, self.handle = item["uuid"], item["handle"]
        self.characteristics = [_Characteristic(char) for char in item["characteristics"]]


class ProxyBleClient:
    """The calls of bleak's BleakClient the Bluetooth drivers use, through a proxy link (the blocking calls run in the
    loop's executor; notifications come back on the loop)."""

    def __init__(self, link, address):
        self.link, self.address = link, address
        self.services = []
        self._by_uuid = {}

    @property
    def is_connected(self):
        return self.link.ble_connected(self.address)

    async def _call(self, function, *args):
        return await asyncio.get_running_loop().run_in_executor(None, function, *args)

    async def connect(self):
        await self._call(self.link.ble_connect, self.address)
        self.services = [_Service(item) for item in await self._call(self.link.ble_services, self.address)]
        self._by_uuid = {char.uuid: char for service in self.services for char in service.characteristics}
        return True

    def _char(self, uuid):
        found = self._by_uuid.get(str(uuid).lower())
        if found is None:
            raise DriverError("unsupported", "no characteristic %s" % uuid)
        return found

    async def write_gatt_char(self, uuid, data, response=False):
        char = self._char(uuid)
        await self._call(self.link.ble_write, self.address, char.handle, bytes(data), bool(response))

    async def start_notify(self, uuid, callback):
        char = self._char(uuid)
        loop = asyncio.get_running_loop()

        def heard(_handle, data):
            loop.call_soon_threadsafe(callback, char, bytearray(data))
        await self._call(self.link.ble_notify, self.address, char.handle, heard, char.cccd(),
                         "notify" not in char.properties)

    async def stop_notify(self, uuid):
        char = self._char(uuid)
        await self._call(self.link.ble_notify, self.address, char.handle, None)

    async def disconnect(self):
        await self._call(self.link.ble_disconnect, self.address)
        return True


def new_key():
    """A new API key as ESPHome writes it (base64 of 32 random bytes), for a simulated proxy."""
    import os
    return base64.b64encode(os.urandom(32)).decode("ascii")
