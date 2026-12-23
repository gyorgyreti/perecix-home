"""The connection to one voice satellite: an ESPHome device with a microphone (and a speaker) somewhere in the home,
spoken to over ESPHome's native API, always encrypted with the satellite's own key.

The central connects to the satellite, never the other way: nothing on the central listens for satellites, so a device
nobody paired cannot send sound or hear anything. The key proves both sides to each other (Noise_NNpsk0, the same as the
Bluetooth proxies': drivers/_core/ble_proxy.py); a satellite without a key, or outside the home network, is refused.

Protocol knowledge from ESPHome's api.proto and voice_assistant component (read only, nothing copied). One question:
the satellite asks to start (VOICE_REQUEST; with USE_WAKE_WORD the central looks for the wake word in the sound, without
it the satellite heard its own), the central accepts (VOICE_RESPONSE), the satellite streams 16 kHz mono int16 sound
(VOICE_AUDIO), and the central tells it each stage (VOICE_EVENT) and the answer: sound over the same link to one with a
plain speaker, an address to fetch to one with a media player.
"""

import base64
import os
import socket
import threading
import time

from controller.shared import local_or_private_client
from drivers._core import protobuf
from drivers._core.ble_proxy import (
    API_VERSION,
    AUTH_REQUEST,
    CLIENT_INFO,
    CONNECT_SECONDS,
    DEVICE_INFO_REQUEST,
    DEVICE_INFO_RESPONSE,
    DISCONNECT_REQUEST,
    DISCONNECT_RESPONSE,
    HELLO_REQUEST,
    HELLO_RESPONSE,
    PING_REQUEST,
    PING_RESPONSE,
    PORT,
    NoiseHandshake,
    decode_key,
    encode,
    noise_frame,
    noise_message,
    open_noise_message,
    read_noise_frame,
)
from drivers._core.errors import DriverError

# Message types (api.proto `option (id)`).
VOICE_SUBSCRIBE, VOICE_REQUEST, VOICE_RESPONSE, VOICE_EVENT, VOICE_AUDIO = 89, 90, 91, 92, 106
SET_KEY_REQUEST, SET_KEY_RESPONSE = 124, 125
SUBSCRIBE_API_AUDIO = 1
REQUEST_USE_WAKE_WORD = 2
# voice_assistant_feature_flags (DeviceInfoResponse field 17).
FEATURE_VOICE, FEATURE_SPEAKER, FEATURE_API_AUDIO = 1, 2, 4
# VoiceAssistantEvent.
ERROR, RUN_START, RUN_END, STT_START, STT_END, INTENT_START, INTENT_END, TTS_START, TTS_END = range(9)
WAKE_WORD_START, WAKE_WORD_END, STT_VAD_START, STT_VAD_END = 9, 10, 11, 12
TTS_STREAM_START, TTS_STREAM_END = 98, 99
# A new ESPHome device without a key takes this well-known one, only to be given its own (nobody can listen in on it;
# who answers is not proved: that is why the pairing is the admin's, for an address they typed).
NO_KEY = base64.b64encode(bytes(32)).decode("ascii")
QUIET_PING, QUIET_DROP = 5, 15  # s: nothing came: asked if it is there; still nothing: the connection is lost


class LinkError(DriverError):
    """What only a satellite's connection can fail with: `not_local`, `pairing_refused`."""

    def __init__(self, code, detail=""):
        super().__init__("unsupported", detail)
        self.code = code


def new_key():
    return base64.b64encode(os.urandom(32)).decode("ascii")


def local_connection(host, port):
    """A TCP connection to a device of the home network only (looked up at every connection: a name may move)."""
    try:
        found = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise DriverError("unreachable", "%s: %s" % (host, error))
    address = found[0][4]
    if not local_or_private_client(address[0]):
        raise LinkError("not_local", "%s is not on the home network" % host)
    return socket.create_connection(address, timeout=CONNECT_SECONDS)


class SatelliteLink:
    """`on_start(wake_word_wanted)`, `on_audio(bytes)`, `on_stop()` and `on_lost()` are called on the reader's thread."""

    def __init__(self, host, port=PORT, key="", connect=local_connection):
        self.host, self.port, self.key, self._connect = host, int(port or PORT), key, connect
        self.on_start = self.on_audio = self.on_stop = self.on_lost = lambda *args: None
        self.sock = self.sender = self.receiver = None
        self.send_lock, self.cond = threading.Lock(), threading.Condition()
        self.answers = {}
        self.connected, self.info, self.last_in = False, {}, 0.0

    @property
    def has_speaker(self):
        """A plain speaker: the answer's sound goes over this link; else it is fetched from an address."""
        return bool(self.info.get("features", 0) & FEATURE_SPEAKER)

    def open(self):
        """Connects, proves the key and reads what the device is; DriverError (auth_failed, unreachable, not_local,
        unsupported, protocol_error)."""
        try:
            psk = decode_key(self.key)
        except ValueError as error:
            raise DriverError("auth_failed", "the satellite's key: %s" % error)
        try:
            sock = self.sock = self._connect(self.host, self.port)
            sock.settimeout(CONNECT_SECONDS)
            noise = NoiseHandshake(psk, initiator=True)
            sock.sendall(b"\x01\x00\x00" + noise_frame(b"\x00" + noise.write_first()))
            hello = read_noise_frame(sock)
            if not hello or hello[0] != 0x01:
                raise DriverError("protocol_error", "the satellite chose no known protocol")
            answer = read_noise_frame(sock)
            if not answer or answer[0] != 0x00:
                reason = answer[1:].decode("utf-8", "replace") if answer else ""
                raise DriverError("auth_failed" if "MAC failure" in reason else "protocol_error", "handshake: %s" % reason[:80])
            noise.read_second(answer[1:])
            self.sender, self.receiver = noise.split()
            self.connected, self.last_in = True, time.monotonic()
            threading.Thread(target=self._read, args=(sock,), daemon=True, name="satellite-read").start()
            self.request(HELLO_REQUEST, encode([(1, CLIENT_INFO), (2, API_VERSION[0]), (3, API_VERSION[1])]), HELLO_RESPONSE)
            self.send(AUTH_REQUEST)
            fields = self.request(DEVICE_INFO_REQUEST, b"", DEVICE_INFO_RESPONSE)
            text = lambda number: protobuf.text(protobuf.first(fields, number, b"")) or None  # noqa: E731
            self.info = {"name": text(13) or text(2), "mac": text(3), "version": text(4), "model": text(8) or text(6),
                         "features": protobuf.first(fields, 17, 0) or 0}
            if not self.info["features"] & FEATURE_VOICE or not self.info["features"] & FEATURE_API_AUDIO:
                raise DriverError("unsupported", "no voice satellite, or its firmware is too old")
        except (OSError, ConnectionError) as error:
            self.close()
            raise DriverError("unreachable", "%s:%s: %s" % (self.host, self.port, error))
        except BaseException:
            self.close()
            raise
        return self

    def close(self):
        with self.cond:
            sock, self.sock, was, self.connected = self.sock, None, self.connected, False
            self.cond.notify_all()
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
        if was:
            self.on_lost()

    # ---- messages ----

    def send(self, kind, payload=b""):
        """False when the connection is gone (and it is closed then)."""
        with self.send_lock:
            sock = self.sock
            if sock is None or not self.connected:
                return False
            try:
                sock.sendall(noise_message(self.sender, kind, payload))
                return True
            except OSError:
                pass
        self.close()
        return False

    def request(self, kind, payload, answer, timeout=CONNECT_SECONDS):
        with self.cond:
            self.answers.pop(answer, None)
        if not self.send(kind, payload):
            raise DriverError("unreachable", "the connection dropped")
        with self.cond:
            if not self.cond.wait_for(lambda: answer in self.answers or not self.connected, timeout):
                raise DriverError("timeout", "the satellite did not answer")
            if answer not in self.answers:
                raise DriverError("unreachable", "the connection dropped")
            return self.answers.pop(answer)

    def subscribe(self, on):
        """Asks for the satellite's voice, or no more (it closes its microphone then)."""
        return self.send(VOICE_SUBSCRIBE, encode([(1, bool(on)), (2, SUBSCRIBE_API_AUDIO)] if on else [(1, False)]))

    def accept(self, ok):
        return self.send(VOICE_RESPONSE, encode([(1, 0), (2, not ok)]))

    def event(self, kind, **data):
        return self.send(VOICE_EVENT, encode([(1, kind)] + [(2, encode([(1, name), (2, str(value))])) for name, value in data.items()]))

    def audio(self, data):
        return self.send(VOICE_AUDIO, encode([(1, data)]))

    def set_key(self, key):
        """Gives the device its own key ("" takes it away: the device is new again); it closes the connection then."""
        fields = self.request(SET_KEY_REQUEST, encode([(1, key)]), SET_KEY_RESPONSE)
        return bool(protobuf.first(fields, 1, 0))

    def _read(self, sock):
        # Whole frames only: a read cut by the timeout inside a frame would lose the place in the stream, so the
        # socket is peeked for data first.
        sock.settimeout(CONNECT_SECONDS)
        asked = False
        try:
            while self.sock is sock:
                sock.settimeout(1.0)
                try:
                    if not sock.recv(1, socket.MSG_PEEK):
                        break
                except socket.timeout:
                    quiet = time.monotonic() - self.last_in
                    if quiet > QUIET_DROP:
                        break
                    if quiet > QUIET_PING and not asked:
                        asked = True
                        self.send(PING_REQUEST)
                    continue
                sock.settimeout(CONNECT_SECONDS)
                kind, payload = open_noise_message(self.receiver, read_noise_frame(sock))
                self.last_in, asked = time.monotonic(), False
                self._handle(kind, protobuf.decode(payload))
        except (OSError, ConnectionError, DriverError, ValueError, IndexError):
            pass
        if self.sock is sock:
            self.close()

    def _handle(self, kind, fields):
        if kind == PING_REQUEST:
            self.send(PING_RESPONSE)
        elif kind == DISCONNECT_REQUEST:
            self.send(DISCONNECT_RESPONSE)
            self.close()
        elif kind == VOICE_AUDIO:
            self.on_audio(protobuf.first(fields, 1, b""))
        elif kind == VOICE_REQUEST:
            if protobuf.first(fields, 1, 0):
                self.on_start(bool(protobuf.first(fields, 3, 0) & REQUEST_USE_WAKE_WORD))
            else:
                self.on_stop()
        elif kind in (HELLO_RESPONSE, DEVICE_INFO_RESPONSE, SET_KEY_RESPONSE):
            with self.cond:
                self.answers[kind] = fields
                self.cond.notify_all()


def pair(host, port=PORT, connect=local_connection):
    """Gives a new satellite (one without a key) its own key -> (key, its info); DriverError("auth_failed") where it
    has one already."""
    link = SatelliteLink(host, port, NO_KEY, connect).open()
    try:
        key = new_key()
        if not link.set_key(key):
            raise LinkError("pairing_refused", "the satellite did not take the key")
        return key, link.info
    finally:
        link.close()


def forget(link):
    """Takes a paired satellite's key away before it is removed, so it can be paired again (best effort)."""
    try:
        return link.connected and link.set_key("")
    except DriverError:
        return False
