"""A simulated voice satellite: ESPHome's native API on a local socket, as a real one speaks it (encrypted with its key,
the voice messages of its voice_assistant component), without a microphone or a speaker.

It "hears" text: `hear("Hé, Perec, kapcsold fel a lámpát", clear=0.5)` puts the sentence into its sound stream as marked
samples among a room's faint noise, and SimulatedEars (the central's side, for simulated satellites only) reads it back
in the place of the wake word model and Whisper. So everything between is the real thing: the encrypted link, the
streaming, who answers when two of them hear a sentence, the assistant and the answer. `speed`: faster than real time.
"""

import array
import base64
import hashlib
import socket
import threading
import time
import urllib.request

from drivers._core import protobuf
from drivers._core.ble_proxy import (
    AUTH_REQUEST,
    AUTH_RESPONSE,
    DEVICE_INFO_REQUEST,
    DEVICE_INFO_RESPONSE,
    DISCONNECT_REQUEST,
    DISCONNECT_RESPONSE,
    HELLO_REQUEST,
    HELLO_RESPONSE,
    PING_REQUEST,
    PING_RESPONSE,
    NoiseHandshake,
    decode_key,
    encode,
    noise_frame,
    noise_message,
    open_noise_message,
    read_noise_frame,
)
from drivers._core.errors import DriverError
from server import satellite_link as link
from server import voice

FRAME = 512                       # samples a message (32 ms), as ESPHome sends them
NOISE, SPEECH = 40, 12000         # sample levels: the room's noise, speech right beside the microphone
MARK = (31001, -31002, 31003, -31004)  # the start of a sentence written into the sound
SILENCE_AFTER = 1.2               # s of quiet after a sentence


def speech(text, clear=1.0, seconds=1.0):
    """The samples of a "spoken" sentence: a loud tone, and the marked text at its end (known only once it is said)."""
    data = text.encode("utf-8")
    loud = max(int(SPEECH * clear), 600)
    marked = [*MARK, len(data), *(byte + 1000 for byte in data)]
    tone = [loud if index % 2 else -loud for index in range(max(int(seconds * voice.RATE) - len(marked), 0))]
    return array.array("h", tone + marked)


def spoken(samples):
    """The sentences written into the sound."""
    found, index, size = [], 0, len(samples)
    while index + 5 <= size:
        if samples[index] == MARK[0] and tuple(samples[index:index + 4]) == MARK:
            length = samples[index + 4]
            part = samples[index + 5:index + 5 + length]
            if len(part) == length:
                found.append(bytes((value - 1000) & 0xFF for value in part).decode("utf-8", "replace"))
                index += 5 + length
                continue
        index += 1
    return found


class SimulatedEars:
    """The wake word model and Whisper for a simulated satellite: they read what it was told."""

    def __init__(self):
        self.before = array.array("h")

    def reset(self):
        self.before = array.array("h")

    def score(self, chunk):
        window = self.before + chunk
        woke = any(voice.CONFIRM.search(text) for text in spoken(window))
        self.before = array.array("h") if woke else chunk
        return 1.0 if woke else 0.0

    def text(self, samples):
        return " ".join(spoken(samples))


class MockSatellite:
    def __init__(self, key="", name="Simulated satellite", speaker=True, own_wake_word=False, speed=1.0, features=None):
        """`speaker`: the answer comes as sound over the link, else as an address to fetch (a media player);
        `own_wake_word`: it hears its wake word itself, and only then streams (as a Voice PE does)."""
        self.key, self.name, self.speed, self.own_wake_word = key, name, speed, own_wake_word
        self.features = link.FEATURE_VOICE | link.FEATURE_API_AUDIO | (link.FEATURE_SPEAKER if speaker else 0) \
            if features is None else features
        digest = hashlib.sha256(name.encode("utf-8")).digest()
        self.mac = ":".join("%02X" % byte for byte in b"\x02" + digest[:5])
        self.lock = threading.RLock()
        self.events, self.answers, self.played, self.sent_audio = [], [], [], 0
        self.subscribed = self.streaming = self.go_on = False
        self.pending = array.array("h")  # what it hears next
        self.incoming = bytearray()
        self.session, self.closed = None, False
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True, name="satellite-sim").start()
        threading.Thread(target=self._microphone, daemon=True, name="satellite-sim-mic").start()

    # ---- what a test or the simulation does with it ----

    def hear(self, text, clear=1.0):
        """A sentence said near it (`clear`: 1 beside it, 0.1 from the next room). The wake word and what follows it are
        two pieces, as one says them."""
        found = voice.NAME.match(text) if voice.CONFIRM.search(text) else None
        parts = [text[:found.end()].strip(), text[found.end():].strip()] if found else [text]
        sound = array.array("h")
        for part in filter(None, parts):
            sound += speech(part, clear)
        sound += array.array("h", [0]) * int(SILENCE_AFTER * voice.RATE)
        with self.lock:
            self.pending += sound
            if self.own_wake_word and found and self.subscribed and not self.streaming:
                self.pending = sound[voice.RATE:]  # its own wake word is not part of what it sends
                self._start()

    def drop(self):
        """Its connection breaks (it may be connected to again)."""
        with self.lock:
            session = self.session
        if session:
            session.close()

    def close(self):
        self.closed = True
        self.server.close()
        self.drop()

    # ---- the device ----

    def _accept(self):
        while not self.closed:
            try:
                sock, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(_Session(sock),), daemon=True, name="satellite-sim-link").start()

    def _serve(self, session):
        try:
            session.handshake(decode_key(self.key or link.NO_KEY), self.name)
            while True:
                kind, payload = open_noise_message(session.receiver, read_noise_frame(session.sock))
                self._handle(session, kind, protobuf.decode(payload))
        except (OSError, ConnectionError, DriverError, ValueError):
            pass
        session.close()
        with self.lock:
            if self.session is session:
                self.session, self.subscribed, self.streaming = None, False, False

    def _handle(self, session, kind, fields):
        if kind == HELLO_REQUEST:
            session.send(HELLO_RESPONSE, encode([(1, 1), (2, 10), (3, "simulated"), (4, self.name)]))
        elif kind == AUTH_REQUEST:
            session.send(AUTH_RESPONSE)
        elif kind == PING_REQUEST:
            session.send(PING_RESPONSE)
        elif kind == DEVICE_INFO_REQUEST:
            session.send(DEVICE_INFO_RESPONSE, encode([(2, "satellite-sim"), (3, self.mac), (4, "2026.12.0"),
                                                       (6, "simulated"), (13, self.name), (17, self.features)]))
        elif kind == DISCONNECT_REQUEST:
            session.send(DISCONNECT_RESPONSE)
            session.close()
        elif kind == link.SET_KEY_REQUEST:
            self.key = protobuf.first(fields, 1, b"").decode("ascii")
            session.send(link.SET_KEY_RESPONSE, encode([(1, True)]))
            session.close()  # a session from before the key does not survive it
        elif kind == link.VOICE_SUBSCRIBE:
            with self.lock:
                self.subscribed = bool(protobuf.first(fields, 1, 0))
                self.session, self.streaming, self.go_on = session, False, False
                if self.subscribed and not self.own_wake_word:
                    self._start()
        elif kind == link.VOICE_RESPONSE:
            with self.lock:
                self.streaming = self.subscribed and not protobuf.first(fields, 2, 0)
        elif kind == link.VOICE_AUDIO:
            self.incoming += protobuf.first(fields, 1, b"")
        elif kind == link.VOICE_EVENT:
            data = {protobuf.text(protobuf.first(item, 1, b"")): protobuf.text(protobuf.first(item, 2, b""))
                    for item in map(protobuf.decode, fields.get(2, []))}
            self._event(protobuf.first(fields, 1, 0), data)

    def _start(self, follow_up=False):
        wake = 0 if follow_up or self.own_wake_word else link.REQUEST_USE_WAKE_WORD
        self.session.send(link.VOICE_REQUEST, encode([(1, True), (3, wake)]))

    def _event(self, kind, data):
        with self.lock:
            self.events.append((kind, data))
            del self.events[:-200]
            if kind in (link.STT_VAD_END, link.ERROR):
                self.streaming = False
            elif kind == link.INTENT_END:
                self.go_on = data.get("continue_conversation") == "1"
            elif kind == link.TTS_START:
                self.answers.append(data.get("text"))
            elif kind == link.TTS_STREAM_END:
                self.played.append(bytes(self.incoming))
                self.incoming.clear()
            elif kind == link.TTS_END and not self.features & link.FEATURE_SPEAKER:
                with urllib.request.urlopen(data["url"], timeout=5) as response:
                    self.played.append(response.read())
            elif kind == link.RUN_END:
                self.streaming = False
                follow_up, self.go_on = self.go_on, False
                if self.subscribed and (follow_up or not self.own_wake_word):
                    self._start(follow_up)

    def _microphone(self):
        beat, noise = FRAME / voice.RATE / self.speed, array.array("h", [NOISE, -NOISE] * (FRAME // 2))
        due = time.monotonic()
        while not self.closed:
            due = max(due + beat, time.monotonic() - 1)
            time.sleep(max(due - time.monotonic(), 0))
            with self.lock:
                if not self.streaming or self.session is None:
                    continue
                frame, self.pending = self.pending[:FRAME], self.pending[FRAME:]
                for index in range(len(frame)):
                    frame[index] = frame[index] or noise[index]
                frame += noise[len(frame):]
                self.sent_audio += 1
                session = self.session
            session.send(link.VOICE_AUDIO, encode([(1, frame.tobytes())]))


class _Session:
    """The satellite's end of one connection."""

    def __init__(self, sock):
        self.sock, self.sender, self.receiver, self.lock = sock, None, None, threading.Lock()

    def handshake(self, psk, name):
        self.sock.settimeout(10)
        read_noise_frame(self.sock)  # the client's hello
        self.sock.sendall(noise_frame(b"\x01" + name.encode("utf-8") + b"\x00"))
        noise = NoiseHandshake(psk, initiator=False)
        try:
            noise.read_first(read_noise_frame(self.sock)[1:])
        except DriverError:
            self.sock.sendall(noise_frame(b"\x01Handshake MAC failure"))
            raise
        self.sock.sendall(noise_frame(b"\x00" + noise.write_second()))
        self.sender, self.receiver = noise.split()
        self.sock.settimeout(None)

    def send(self, kind, payload=b""):
        try:
            with self.lock:
                self.sock.sendall(noise_message(self.sender, kind, payload))
        except OSError:
            pass

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


def simulated_key(satellite_id):
    return base64.b64encode(hashlib.sha256(("satellite:" + satellite_id).encode("utf-8")).digest()).decode("ascii")
