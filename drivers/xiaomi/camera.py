"""A Xiaomi camera's video session: MISS over CS2 on the home network, and its reader for the stream gateway.

One session carries a lens's video and sound, the pan/tilt steps (they must go on the session that shows the
video: a second session drops it) and the sound for the camera's speaker. A session needs the keys the Xiaomi cloud
gives for it (driver.py asks for them); everything here is local.

- `MissSession(host, port, keys, model)`: `open()` (CS2 handshake, the MISS login), `start(lens)`, media to the
  `on_media(item)` callbacks, `motor(direction)`, `speaker(codec, payload)`, `close()`.
- `MissReader`: what the stream gateway (drivers/_core/streams.py) reads instead of RTSP: `open()`, `codec`,
  `parameters`, `run()` (frames to on_frame(nals, timestamp at 90 kHz)), `stop()`.
"""

import json
import socket
import struct
import threading
import time

from drivers._core import video
from drivers._core.errors import DriverError
from drivers.xiaomi import protocol

HANDSHAKE = 5.0      # seconds the camera has to answer the LAN search and the punch
FIRST_PICTURE = 15.0  # seconds for the first picture with its parameter sets
SILENCE = 10.0       # no media for this long: the session is broken
COMMAND_TRIES = 5    # a command over UDP is sent again each second until the camera acknowledges it
REORDER = 250        # data frames from the future kept per channel (UDP)


class MissSession:
    def __init__(self, host, port, keys, model, log=None):
        self.host, self.port, self.keys, self.model = host, port, keys, model
        self.log = log or (lambda *args: None)
        self.key = protocol.shared_key(keys["device_public"], keys["app_private"])
        self.udp = self.tcp = None
        self.remote = None
        self.transport = None           # "udp" or "tcp"
        self.running = False
        self.error = None
        self.lock = threading.Lock()
        self.sequence = {protocol.CH_COMMAND: 0, protocol.CH_SPEAKER: 0}
        self.waiting = {}               # channel -> next sequence expected (UDP)
        self.future = {}                # channel -> {sequence: payload}
        self.items = {protocol.CH_COMMAND: protocol.Items(), protocol.CH_MEDIA: protocol.Items(),
                      protocol.CH_SPEAKER: protocol.Items()}
        self.acked = threading.Event()  # the command channel's frame was acknowledged (UDP)
        self.command_lock = threading.Lock()  # one command at a time: its acknowledgement is its own
        self.write_lock = threading.Lock()
        self.commands = []              # the camera's decrypted answers: (code, data)
        self.answered = threading.Condition()
        self.listeners = []
        self.audio_codec = None         # the sound the camera sends (its speaker takes the same)
        self.audio_flags = 0            # its flags (its sample rate: protocol.sample_rate)
        self.media_at = time.monotonic()
        self.ping_at = 0.0
        self.dropped = 0                # messages it could not read (dropped, as go2rtc does: the session goes on)
        self.thread = None

    # ---- opening ------------------------------------------------------------------------------------------------

    def open(self):
        self._handshake()
        self.running = True
        self.thread = threading.Thread(target=self._read, daemon=True, name="xiaomi-cs2")
        self.thread.start()
        self._send_command(protocol.AUTH_REQ, protocol.auth_request(self.keys["app_public"], self.keys["sign"]))
        # The camera's answer (go2rtc takes the next one; its code is little-endian, as parse_command reads it).
        code, data = self._answer(lambda code, data: code == protocol.AUTH_RES or b'"result"' in bytes(data or b""), 5)
        if not protocol.authorized(data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")):
            self.close()
            raise DriverError("auth_failed", "the camera refused the session's keys")
        return self

    def _handshake(self):
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.bind(("", 0))
        try:
            address = socket.gethostbyname(self.host)
        except OSError as error:
            udp.close()
            raise DriverError("unreachable", str(error))
        remote = (address, self.port)
        deadline = time.monotonic() + HANDSHAKE
        sent_at, request, wanted = 0.0, protocol.lan_search(), (protocol.PUNCH,)
        ready = None
        try:
            while time.monotonic() < deadline:
                if time.monotonic() - sent_at >= 1.0:
                    udp.sendto(request, remote)
                    sent_at = time.monotonic()
                udp.settimeout(max(0.05, min(1.0, deadline - time.monotonic())))
                try:
                    data, sender = udp.recvfrom(2048)
                except socket.timeout:
                    continue
                if sender[0] != address or len(data) < 4 or data[0] != protocol.MAGIC or data[1] not in wanted:
                    continue
                remote = sender
                if data[1] == protocol.PUNCH:   # the camera's punch: sent back until it says ready
                    request, wanted, sent_at = data, (protocol.READY_UDP, protocol.READY_TCP), 0.0
                    continue
                ready = data[1]
                break
        except OSError as error:
            udp.close()
            raise DriverError("unreachable", str(error))
        if ready is None:
            udp.close()
            raise DriverError("timeout", "the camera did not answer the CS2 search on %s:%d" % (address, self.port))
        self.remote = remote
        if ready == protocol.READY_TCP:
            udp.close()
            try:
                self.tcp = socket.create_connection(remote, timeout=3)
            except OSError as error:
                raise DriverError("unreachable", "the camera's CS2 TCP port: %s" % error)
            self.tcp.settimeout(1.0)
            self.transport = "tcp"
        else:
            udp.settimeout(1.0)
            self.udp = udp
            self.transport = "udp"

    # ---- sending ------------------------------------------------------------------------------------------------

    def _write(self, data):
        with self.write_lock:  # whole frames: the reader's ping, a command and the speaker's sound write at once
            if self.tcp is not None:
                self.tcp.sendall(protocol.tcp_frame(data))
            else:
                self.udp.sendto(data, self.remote)

    def _frame(self, channel, payload):
        with self.lock:
            sequence = self.sequence[channel]
            self.sequence[channel] = (sequence + 1) & 0xFFFF
        return protocol.drw(channel, sequence, payload)

    def _send_command(self, code, data=b""):
        with self.command_lock:
            frame = self._frame(protocol.CH_COMMAND, protocol.command(code, data))
            if self.tcp is not None:
                self._write(frame)
                return
            self.acked.clear()
            for _ in range(COMMAND_TRIES):
                self._write(frame)
                if self.acked.wait(1.0):
                    return
        raise DriverError("timeout", "the camera did not take command %#x" % code)

    def send(self, inner):
        """An encrypted command (its 4-byte code first)."""
        try:
            self._send_command(protocol.ENCODED, protocol.seal(self.key, inner))
        except OSError as error:
            raise DriverError("unreachable", str(error))

    def start(self, lens=1, wanted="hd", audio=True):
        self.send(protocol.video_start(self.model, lens, wanted, audio))

    def motor(self, direction):
        """One pan or tilt step."""
        self.send(protocol.motor(direction))

    def speaker_start(self):
        """Opens the speaker; the camera takes sound a second later (go2rtc waits that second too, its answer or
        not: what comes sooner may be lost)."""
        opened = time.monotonic()
        self.send(protocol.speaker_start())
        try:
            answer = self._answer(lambda code, data: protocol.same_code(code, protocol.SPEAKER_STARTED), 1.0)
        except DriverError:
            answer = None
        time.sleep(max(0.0, 1.0 - (time.monotonic() - opened)))
        return answer

    def speaker_stop(self):
        self.send(protocol.speaker_stop())

    def speaker(self, codec, payload, flags=0):
        """Sound for the camera's speaker: one media item on channel 3 (`flags`: its sample rate, as the camera's
        own sound says it)."""
        sealed = protocol.seal(self.key, payload)
        header = protocol.media_header(codec, 0, flags, int(time.time() * 1000), len(sealed))
        try:
            self._write(self._frame(protocol.CH_SPEAKER, protocol.item(header + sealed)))
        except OSError as error:
            raise DriverError("unreachable", str(error))

    def on_media(self, callback):
        with self.lock:
            self.listeners.append(callback)

    def off_media(self, callback):
        with self.lock:
            if callback in self.listeners:
                self.listeners.remove(callback)

    def _answer(self, wanted, seconds):
        """The first command answer `wanted(code, data)` takes, waited for -> (code, data)."""
        deadline = time.monotonic() + seconds
        with self.answered:
            while True:
                for index, (code, data) in enumerate(self.commands):
                    if wanted(code, data):
                        del self.commands[index]
                        return code, data
                left = deadline - time.monotonic()
                if left <= 0 or not self.running:
                    raise DriverError("timeout", "the camera did not answer")
                self.answered.wait(left)

    def close(self):
        """Ends the session (the camera frees its slot at once; else it waits about 20 s)."""
        running, self.running = self.running, False
        try:
            if running and self.key is not None and self.remote is not None:
                # The video stopped first (as go2rtc does): no waiting for its acknowledgement.
                self._write(self._frame(protocol.CH_COMMAND, protocol.command(
                    protocol.ENCODED, protocol.seal(self.key, protocol.video_stop()))))
            if self.remote is not None:
                self._write(protocol.message(protocol.CLOSE))
        except OSError:
            pass
        for item in (self.udp, self.tcp):
            if item is not None:
                try:
                    item.close()
                except OSError:
                    pass
        with self.answered:
            self.answered.notify_all()

    @property
    def alive(self):
        return self.running and time.monotonic() - self.media_at < SILENCE * 3

    # ---- reading ------------------------------------------------------------------------------------------------

    def _read(self):
        buffer = b""
        try:
            while self.running:
                try:
                    if self.tcp is not None:
                        chunk = self.tcp.recv(65536)
                        if not chunk:
                            raise OSError("the camera closed the link")
                        buffer += chunk
                        while len(buffer) >= 8:
                            size = struct.unpack(">H", buffer[:2])[0]
                            if len(buffer) < 8 + size:
                                break
                            self._take(buffer[8:8 + size])
                            buffer = buffer[8 + size:]
                    else:
                        data, sender = self.udp.recvfrom(2048)
                        if sender[0] == self.remote[0]:
                            self._take(data)
                except socket.timeout:
                    pass
                now = time.monotonic()
                if now - self.ping_at >= 1.0:
                    self.ping_at = now
                    self._write(protocol.message(protocol.PING))
        except (OSError, ValueError) as error:
            if self.running:
                self.error = str(error)
                self.log("xiaomi: camera session ended (%s)" % error)
        finally:
            self.running = False
            with self.answered:
                self.answered.notify_all()

    def _take(self, data):
        """One message from the camera; one it cannot read is dropped (a stray datagram, a damaged item), not the
        session."""
        try:
            self._message(data)
        except (ValueError, struct.error) as error:
            self.dropped += 1
            if self.dropped in (1, 10, 100) or self.dropped % 1000 == 0:
                self.log("xiaomi: dropped %d unreadable message(s) from the camera (%s)" % (self.dropped, error))

    def _message(self, data):
        kind, body = protocol.parse_message(data)
        if kind == protocol.DRW:
            channel, sequence, payload = protocol.parse_drw(body)
            if channel not in self.items:  # a channel it does not use: acknowledged (UDP), so it is not sent again
                if self.udp is not None:
                    self._write(protocol.drw_ack(channel, sequence))
                return
            if self.udp is not None:
                parts = self._in_order(channel, sequence, payload)
                if parts is not None:  # not kept (too far ahead): unacknowledged, the camera sends it again
                    self._write(protocol.drw_ack(channel, sequence))
                for part in parts or []:
                    self._channel(channel, part)
            else:
                self._channel(channel, payload)
        elif kind == protocol.DRW_ACK:
            if protocol.parse_ack(body)[0] == protocol.CH_COMMAND:  # not the speaker's
                self.acked.set()
        elif kind == protocol.PING:
            self._write(protocol.message(protocol.PONG))
        elif kind in (protocol.CLOSE, protocol.CLOSE_ACK):
            raise OSError("the camera closed the session")

    def _in_order(self, channel, sequence, payload):
        """UDP: the frames of a channel in their order (a late one waits for those before it)."""
        expected = self.waiting.get(channel, 0)
        ahead = (sequence - expected) & 0xFFFF
        if ahead >= 0x8000:
            return []                       # one seen already (sent again)
        future = self.future.setdefault(channel, {})
        if ahead > 0:
            if sequence not in future:
                if len(future) >= REORDER:
                    return None
                future[sequence] = payload
            return []
        found = [payload]
        expected = (expected + 1) & 0xFFFF
        while expected in future:
            found.append(future.pop(expected))
            expected = (expected + 1) & 0xFFFF
        self.waiting[channel] = expected
        return found

    def _channel(self, channel, payload):
        items = self.items.get(channel)
        if items is None:
            return
        for item in items.push(payload):
            if channel == protocol.CH_COMMAND:
                code, data = protocol.parse_command(item)
                if protocol.same_code(code, protocol.ENCODED):  # the CW100 writes this one big-endian
                    code, data = protocol.parse_inner(protocol.unseal(self.key, data))
                with self.answered:
                    self.commands = (self.commands + [(code, data)])[-20:]
                    self.answered.notify_all()
            elif channel == protocol.CH_MEDIA:
                media = protocol.parse_media(item)
                media["payload"] = protocol.unseal(self.key, media["payload"])
                self.media_at = time.monotonic()
                if media["codec"] in protocol.AUDIO_CODECS:
                    self.audio_codec, self.audio_flags = media["codec"], media["flags"]
                with self.lock:
                    listeners = list(self.listeners)
                for callback in listeners:
                    callback(media)


class MissReader:
    """A lens's video for the stream gateway (the same shape as rtsp.StreamReader)."""

    def __init__(self, session_for, lens, on_frame, release=None):
        """session_for(): an open MissSession whose video is started for this lens; release(session): when done."""
        self.session_for, self.lens, self.release = session_for, lens, release
        self.on_frame = on_frame or (lambda nals, timestamp: None)
        self.codec = None
        self.parameters = []
        self.session = None
        self.stopped = threading.Event()
        self.first = threading.Event()
        self.frames = []
        self.lock = threading.Lock()
        # The camera's sound (one microphone: with the first lens's video only), to on_audio(codec, payload, rate)
        # of the stream gateway, which sets it.
        self.sound = lens == 1
        self.on_audio = None
        self.sounds = []

    def _media(self, media):
        if media["codec"] in protocol.AUDIO_CODECS:
            if self.sound and self.codec is not None:
                with self.lock:
                    self.sounds.append((protocol.AUDIO_CODECS[media["codec"]], media["payload"],
                                        protocol.sample_rate(media["flags"])))
                    del self.sounds[:-100]
                    self.have.set()
            return
        name = protocol.VIDEO_CODECS.get(media["codec"])
        if name is None:
            return
        nals = video.split_annexb(media["payload"])
        if not nals:
            return
        if self.codec is None:
            from drivers._core import hevc
            form = hevc.H265 if name == "H265" else video.H264
            found = [nal for nal in nals if form.nal_type(nal) in form.parameter_types]
            if not found:
                return
            self.codec, self.parameters = name, found
            self.first.set()
        with self.lock:
            self.frames.append((nals, (protocol.media_ms(getattr(self.session, "model", None), media) * 90) & 0xFFFFFFFF))
            del self.frames[:-60]
            self.have.set()

    def open(self):
        self.have = threading.Event()
        self.session = self.session_for()
        session = self.session
        session.on_media(self._media)
        deadline = time.monotonic() + FIRST_PICTURE
        while not self.first.wait(0.2):
            # The camera took the session but closed it before any picture: it takes no more connections now (the
            # Xiaomi Home app or another viewer has them). Told apart from a camera that just sends nothing.
            if not session.running:
                self.stop()
                raise DriverError("busy", "the camera closed the session before any picture")
            if time.monotonic() > deadline:
                self.stop()
                raise DriverError("timeout", "the camera sent no picture")

    def run(self):
        while not self.stopped.is_set():
            if not self.have.wait(1.0):
                session = self.session
                if self.stopped.is_set():
                    return  # let go (stop()): not a failure
                if session is None or not session.running or time.monotonic() - session.media_at > SILENCE:
                    raise DriverError("timeout", "the camera stopped sending its video")
                continue
            with self.lock:
                frames, self.frames = self.frames, []
                sounds, self.sounds = self.sounds, []
                self.have.clear()
            for nals, timestamp in frames:
                self.on_frame(nals, timestamp)
            if self.on_audio is not None:
                for codec, payload, rate in sounds:
                    self.on_audio(codec, payload, rate)

    def stop(self):
        self.stopped.set()
        session, self.session = self.session, None
        if session is not None:
            session.off_media(self._media)
            if self.release is not None:
                self.release(session)
