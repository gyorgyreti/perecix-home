"""Android TV / Google TV over the network, the way the phone remote apps do it; no cloud, no app on the TV.

- Finding: mDNS. The TV announces "_androidtvremote2._tcp" (the remote service) and "_googlecast._tcp".
- Pairing (TCP 6467, TLS): once per controller certificate. The TV shows a 6-character code, the user types it
  in; from then on the TV trusts this certificate.
- Remote (TCP 6466, TLS with the paired certificate): a lasting connection. Keys go one way; the TV tells
  whether it is on, the volume and the app in front, as they change.
- Cast (TCP 8009, TLS, no pairing): what the TV shows (app name), standby, and the volume level. Waking it from
  standby also works this way (starting an app wakes the TV).

Nothing is sent to a TV that was not added; finding it only asks the network who offers these services.
The message formats are in protocol.py.
"""

import json
import os
import socket
import ssl
import struct
import tempfile
import threading
import time

from drivers._core import mdns
from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers._core.sockets import hang_up, read_shared
from drivers.androidtv.protocol import (
    CAST_PORT,
    CLIENT_NAME,
    DIRECTION_SHORT,
    ENCODING_HEX,
    FEATURES,
    P_CONFIG,
    P_CONFIG_ACK,
    P_OPTION,
    P_REQUEST,
    P_REQUEST_ACK,
    P_SECRET,
    P_SECRET_ACK,
    P_STATUS,
    P_VERSION,
    PAIRING_PORT,
    R_APP_LINK,
    R_CONFIGURE,
    R_ERROR,
    R_IME_EDIT,
    R_IME_KEY,
    R_IME_SHOW,
    R_KEY,
    R_PING,
    R_PONG,
    R_SET_ACTIVE,
    R_START,
    R_VOLUME,
    REMOTE_PORT,
    ROLE_INPUT,
    SERVICE_CAST,
    SERVICE_REMOTE,
    STATUS_BAD_SECRET,
    STATUS_OK,
    _cast_message,
    _first,
    _text,
    _tvs,
    _varint,
    app_link,
    decode,
    device_info,
    encode,
    pairing_secret,
)

DRIVER = "androidtv"
SOCKET_TIMEOUT = 5


# The driver's own reasons -> the common error codes.
REASONS = {"unreachable": "unreachable", "not_paired": "not_paired", "bad_code": "invalid_value",
           "pairing_failed": "protocol_error", "invalid": "invalid_value"}


class TvError(DriverError):
    """reason: "unreachable", "not_paired" (the TV no longer trusts the certificate), "bad_code",
    "pairing_failed", "invalid"; `code` is the common error code."""

    def __init__(self, reason, detail=""):
        super().__init__(REASONS.get(reason, "protocol_error"), detail)
        self.reason = reason


def _read_framed(read):
    """One varint-length-prefixed message; `read(count)` gives at most that many bytes."""
    length = shift = 0
    while True:
        byte = _recv_exact(read, 1)[0]
        length |= (byte & 0x7F) << shift
        if not byte & 0x80:
            break
        shift += 7
    return _recv_exact(read, length)


def _recv_exact(read, count):
    data = b""
    while len(data) < count:
        chunk = read(count - len(data))
        if not chunk:
            raise ConnectionError("closed")
        data += chunk
    return data


def _send_framed(sock, payload):
    sock.sendall(_varint(len(payload)) + payload)


def _client_context(credentials):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # the TV's certificate is self-signed; pairing ties the two together
    if credentials:
        # load_cert_chain reads files only: a private temporary file, removed at once.
        handle, path = tempfile.mkstemp(suffix=".pem")
        try:
            with os.fdopen(handle, "w") as file:
                file.write(credentials["cert"] + credentials["key"])
            context.load_cert_chain(path)
        finally:
            os.unlink(path)
    return context


def _connect(ip, port, credentials=None, timeout=SOCKET_TIMEOUT):
    try:
        raw = socket.create_connection((ip, port), timeout=timeout)
    except OSError:
        raise TvError("unreachable")
    try:
        return _client_context(credentials).wrap_socket(raw)
    except ssl.SSLError:
        raw.close()
        raise TvError("not_paired")
    except OSError:
        raw.close()
        raise TvError("unreachable")


class Pairing:
    """One pairing: `start()` makes the TV show its code, `finish(code)` checks it. Keeps its connection open
    in between (the TV forgets the code when it closes)."""

    def __init__(self, ip, credentials):
        self.ip, self.credentials = ip, credentials
        self.sock = None
        self.lock = threading.RLock()  # one exchange at a time; never closed under a thread in one (see hang_up)

    @staticmethod
    def _message(**fields):
        numbers = {"P_REQUEST": P_REQUEST, "P_OPTION": P_OPTION, "P_CONFIG": P_CONFIG, "P_SECRET": P_SECRET}
        return encode({P_VERSION: 2, P_STATUS: STATUS_OK, **{numbers[name]: value for name, value in fields.items()}})

    def _exchange(self, payload, expect):
        with self.lock:
            if self.sock is None:
                raise TvError("pairing_failed")
            _send_framed(self.sock, payload)
            reply = decode(_read_framed(self.sock.recv))
        status = _first(reply, P_STATUS, 0)
        if status == STATUS_BAD_SECRET:
            raise TvError("bad_code")
        if status != STATUS_OK or expect not in reply:
            raise TvError("pairing_failed")
        return reply

    def start(self):
        self.sock = _connect(self.ip, PAIRING_PORT, self.credentials)
        try:
            self._exchange(self._message(P_REQUEST={1: "atvremote", 2: CLIENT_NAME}), P_REQUEST_ACK)
            encoding = {1: ENCODING_HEX, 2: 6}
            self._exchange(self._message(P_OPTION={1: encoding, 3: ROLE_INPUT}), P_OPTION)
            self._exchange(self._message(P_CONFIG={1: encoding, 2: ROLE_INPUT}), P_CONFIG_ACK)
        except (OSError, ConnectionError, ValueError, IndexError):
            self.close()
            raise TvError("pairing_failed")
        except TvError:
            self.close()
            raise

    def finish(self, code):
        """The code the TV shows (6 hex characters). Raises TvError("bad_code") if it does not fit."""
        # A typo is caught here, without asking the TV: the connection stays open and the code can be retyped.
        code = (code or "").strip().upper()
        if self.sock is None:
            raise TvError("pairing_failed")
        if len(code) != 6 or any(char not in "0123456789ABCDEF" for char in code):
            raise TvError("bad_code")
        from cryptography import x509
        try:
            server = x509.load_der_x509_certificate(self.sock.getpeercert(binary_form=True))
            client = x509.load_pem_x509_certificate(self.credentials["cert"].encode("ascii"))
        except (ValueError, TypeError, AttributeError):
            self.close()
            raise TvError("pairing_failed")
        secret = pairing_secret(client, server, code)
        # The first byte of the hash is shown in the code too.
        if secret[0] != int(code[:2], 16):
            raise TvError("bad_code")
        try:
            self._exchange(self._message(P_SECRET={1: secret}), P_SECRET_ACK)
        except (OSError, ConnectionError, ValueError, IndexError, AttributeError):
            raise TvError("pairing_failed")
        finally:
            self.close()

    def close(self):
        hang_up(self.sock)
        with self.lock:
            sock, self.sock = self.sock, None
            if sock:
                try:
                    sock.close()
                except OSError:
                    pass


class Remote:
    """A lasting remote connection to one paired TV, in its own thread. `on_change(state)` gets
    {"on", "volume", "muted", "app_package"} whenever the TV tells something new."""

    def __init__(self, ip, credentials, on_change=None, log=print):
        self.ip, self.credentials, self.on_change, self.log = ip, credentials, on_change, log
        self.sock = None
        self.send_lock = threading.Lock()
        self.state = {"on": None, "volume": None, "muted": None, "app_package": None, "device_info": None}
        self.connected = threading.Event()
        self.error = None  # the reason of the last failed connection ("unreachable", "not_paired")
        self.stopped = False
        self.thread = None
        self.device_name = None
        # The counters the TV gives its text field: a text sent must carry them (see NOTES.md).
        self.ime_counter, self.field_counter = 0, 0

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True, name="androidtv-%s" % self.ip)
        self.thread.start()

    def stop(self):
        self.stopped = True
        self.connected.clear()
        hang_up(self.sock)  # its own thread closes it (_drop)

    def _drop(self):
        """Closes the link: only on its own thread, and never under one that is sending (see hang_up)."""
        self.connected.clear()
        hang_up(self.sock)
        with self.send_lock:
            sock, self.sock = self.sock, None
            if sock:
                try:
                    sock.close()
                except OSError:
                    pass

    def _run(self):
        delay = 2
        while not self.stopped:
            try:
                self.sock = _connect(self.ip, REMOTE_PORT, self.credentials)
                self.error = None
                delay = 2
                self._read_loop()
            except TvError as error:
                self.error = error.reason
            except (OSError, ConnectionError, ValueError, IndexError):
                self.error = "unreachable"
            self._drop()
            if self.stopped:
                return
            time.sleep(delay)
            delay = min(delay * 2, 30)

    def _read_loop(self):
        while not self.stopped:
            message = decode(_read_framed(lambda count: read_shared(self.sock, self.send_lock, count)))
            if R_CONFIGURE in message:
                told = device_info(message[R_CONFIGURE][0])
                self.device_name = (told or {}).get("model") or self.device_name
                if told:
                    self._update(device_info=told)
                self._send({R_CONFIGURE: {1: FEATURES, 2: {1: "George Home", 2: "George Home", 3: 1, 4: "1",
                                                          5: "atvremote", 6: "1.0.0"}}})
            elif R_SET_ACTIVE in message:
                self._send({R_SET_ACTIVE: {1: FEATURES}})
                self.connected.set()
            elif R_PING in message:
                ping = decode(message[R_PING][0])
                self._send({R_PONG: {1: _first(ping, 1, 0)}})
            elif R_START in message:
                self._update(on=bool(_first(decode(message[R_START][0]), 1, 0)))
            elif R_VOLUME in message:
                volume = decode(message[R_VOLUME][0])
                maximum, level, muted = _first(volume, 6, 0), _first(volume, 7, 0), _first(volume, 8, 0)
                self._update(volume=round(level * 100 / maximum) if maximum else None, muted=bool(muted))
            elif R_IME_KEY in message:
                inject = decode(message[R_IME_KEY][0])
                app = decode(_first(inject, 1, b""))
                field = decode(_first(inject, 2, b""))
                self.ime_counter = _first(app, 1, 0) or self.ime_counter
                self.field_counter = _first(field, 1, 0) or self.field_counter
                package = _text(_first(app, 12))
                if package:
                    self._update(app_package=package)
            elif R_IME_SHOW in message:
                field = decode(_first(decode(message[R_IME_SHOW][0]), 2, b""))
                self.field_counter = _first(field, 1, 0) or self.field_counter
            elif R_IME_EDIT in message:
                edit = decode(message[R_IME_EDIT][0])  # only when the others did not tell them
                self.ime_counter = self.ime_counter or _first(edit, 1, 0)
                self.field_counter = self.field_counter or _first(edit, 2, 0)
            elif R_ERROR in message:
                self.log("androidtv %s: the TV reported an error" % self.ip)

    def _update(self, **changes):
        if all(self.state.get(name) == value for name, value in changes.items()):
            return
        self.state.update(changes)
        if self.on_change:
            self.on_change(dict(self.state))

    def _send(self, message):
        with self.send_lock:
            if not self.sock:
                raise TvError("unreachable")
            try:
                self.sock.settimeout(SOCKET_TIMEOUT)  # read_shared left it without one
                _send_framed(self.sock, encode(message))
            except OSError:
                raise TvError("unreachable")

    def wait_connected(self, seconds):
        return self.connected.wait(seconds)

    def _ready(self):
        if not self.connected.is_set():
            raise TvError(self.error or "unreachable")

    def key(self, code, direction=DIRECTION_SHORT):
        """A key: tapped (3), pressed down (1) or released (2)."""
        self._ready()
        self._send({R_KEY: {1: code, 2: direction}})

    def open_link(self, link):
        self._ready()
        self._send({R_APP_LINK: {1: link}})

    def launch(self, app):
        """An app by its package name, or any link (https://, plex://, market://)."""
        self.open_link(app_link(app))

    def text(self, value):
        """Text into the field the TV has open (with the counters it gave it)."""
        self._ready()
        if not isinstance(value, str) or not value:
            raise TvError("invalid_value")
        self._send({R_IME_EDIT: {1: self.ime_counter, 2: self.field_counter,
                                  3: {1: 1, 2: {1: len(value), 2: len(value), 3: value}}}})

    def channel(self, number):
        """A channel by its number: the digits one by one, as a remote's buttons."""
        self._ready()
        for digit in str(number):
            self._send({R_KEY: {1: 7 + int(digit), 2: DIRECTION_SHORT}})
            time.sleep(0.1)


def _cast(ip, payloads, want, seconds=4):
    """Sends receiver messages over Cast and returns the first reply whose type is in `want` (or None)."""
    try:
        sock = _connect(ip, CAST_PORT, timeout=3)
    except TvError:
        return None
    try:
        sock.sendall(_cast_message("urn:x-cast:com.google.cast.tp.connection", {"type": "CONNECT"}))
        for payload in payloads:
            sock.sendall(_cast_message("urn:x-cast:com.google.cast.receiver", payload))
        sock.settimeout(0.5)
        buffer, end = b"", time.time() + seconds
        while time.time() < end:
            try:
                chunk = sock.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                break
            buffer += chunk
            while len(buffer) >= 4 and len(buffer) >= 4 + struct.unpack(">I", buffer[:4])[0]:
                length = struct.unpack(">I", buffer[:4])[0]
                fields, buffer = decode(buffer[4:4 + length]), buffer[4 + length:]
                try:
                    reply = json.loads(_text(_first(fields, 6, b"")) or "{}")
                except ValueError:
                    continue
                if reply.get("type") in want:
                    return reply
        return None
    except OSError:
        return None
    finally:
        try:
            sock.close()
        except OSError:
            pass


def cast_status(ip):
    """{"standby", "app", "volume", "muted"} from the TV's Cast receiver, or None if it does not answer."""
    reply = _cast(ip, [{"type": "GET_STATUS", "requestId": 1}], ("RECEIVER_STATUS",))
    if not reply:
        return None
    status = reply.get("status") or {}
    apps = [app for app in status.get("applications") or [] if not app.get("isIdleScreen")]
    volume = status.get("volume") or {}
    level = volume.get("level")
    return {"standby": status.get("isStandBy"), "app": (apps[0].get("displayName") or None) if apps else None,
            "volume": round(level * 100) if isinstance(level, (int, float)) else None, "muted": volume.get("muted")}


def cast_wake(ip):
    """Wakes the TV from standby: starting the Cast receiver app turns it on; the remote's Home key then
    leaves the app. True if the TV accepted."""
    reply = _cast(ip, [{"type": "LAUNCH", "appId": "CC1AD845", "requestId": 2}], ("LAUNCH_STATUS", "RECEIVER_STATUS", "LAUNCH_ERROR"))
    return bool(reply) and reply.get("type") != "LAUNCH_ERROR"


def cast_set_volume(ip, level=None, muted=None):
    volume = {}
    if level is not None:
        volume["level"] = max(0, min(100, int(level))) / 100
    if muted is not None:
        volume["muted"] = bool(muted)
    return _cast(ip, [{"type": "SET_VOLUME", "volume": volume, "requestId": 3}], ("RECEIVER_STATUS",)) is not None


# ---- finding TVs (mDNS) --------------------------------------------------------------------------------



def find(seconds=3):
    """The Android TVs on the network: [{"address", "ip", "name", "model", "port"}]. `address` is the TV's
    Cast id (stable across addresses and renames); TVs without Cast use their remote service name."""
    return _tvs(mdns.ask([SERVICE_REMOTE, SERVICE_CAST], seconds))


class TvConnection(Connection):
    """The standard Connection for one TV: the lasting remote link (keys, state as it changes) plus Cast for
    standby, waking and the volume level."""

    def __init__(self, record, log=print):
        super().__init__()
        self.ip = record["ip"]
        self.remote = Remote(record["ip"], record["key"], on_change=self.notify, log=log)
        self._own = True

    @classmethod
    def around(cls, remote):
        """A Connection over a remote link someone else already runs (and starts and stops)."""
        link = cls.__new__(cls)
        Connection.__init__(link)
        link.ip, link.remote, link._own = remote.ip, remote, False
        return link

    def connect(self):
        if self._own:
            self.remote.start()

    def close(self):
        if self._own:
            self.remote.stop()

    @property
    def available(self):
        return self.remote.connected.is_set()

    @property
    def error(self):
        """The reason of the last failed connection ("unreachable", "not_paired") or None."""
        return self.remote.error

    def key(self, code, direction=DIRECTION_SHORT):
        self.remote.key(code, direction)

    def open_link(self, link):
        self.remote.open_link(link)

    def launch(self, app):
        self.remote.launch(app)

    def text(self, value):
        self.remote.text(value)

    def channel(self, number):
        self.remote.channel(number)

    def standby(self):
        """True / False from Cast, or None when Cast does not answer."""
        status = cast_status(self.ip)
        return None if status is None else status["standby"]

    def wake(self):
        return cast_wake(self.ip)

    def set_volume(self, level):
        return cast_set_volume(self.ip, level=level)
