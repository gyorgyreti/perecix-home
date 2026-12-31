"""A simulated Xiaomi camera: its Xiaomi cloud (the login, a code by e-mail the first time, the device list, the
MIoT properties, the video session's keys), its miIO answers on the home network, and its video over a real CS2/MISS
server on this machine (H.265 of a drawn scene, at a few pictures a second) that takes the pan/tilt steps and the
sound for its speaker. The driver's own connection code (camera.py) reads it unchanged.

The cloud and miIO are answered at the message level (MockXiaomiConnection.request); the video server is made the
first time its address is asked (a thread: never in the browser's Python, where the video is not offered).
"""

import base64
import errno
import hashlib
import json
import math
import os
import socket
import struct
import sys
import threading
import time

from drivers._core import camera as shared
from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers._core.mock import MockDevice
from drivers.xiaomi import protocol, sound

ACCOUNT = ("camera.owner@example.com", "sim-password")
CODE = "246810"          # the code "Xiaomi" sends to the simulated account's e-mail
CAPTCHA = "GH42X"        # the text of the captcha "Xiaomi" shows (its picture: CAPTCHA_IMAGE)
CAPTCHA_IMAGE = "data:image/svg+xml;base64," + base64.b64encode((
    '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="40"><rect width="120" height="40" fill="#eee"/>'
    '<text x="60" y="27" font-family="monospace" font-size="22" text-anchor="middle" fill="#333">%s</text></svg>'
    % CAPTCHA).encode("ascii")).decode("ascii")
LABEL = lambda hu, en: {"hu": hu, "en": en}  # noqa: E731

C200, CW100, OTHER = "Xiaomi Smart Camera C200", "Xiaomi Outdoor Camera CW100 Dual", "Xiaomi camera (other model)"
C026 = "Xiaomi Mi 360° Camera (1080p)"
MIOT = {C200: "chuangmi.camera.046c04", CW100: "chuangmi.camera.075ae1", OTHER: "chuangmi.camera.069a01",
        C026: "chuangmi.camera.026c02"}
# A 32 GB card as a real camera tells it (KB): total, free, used.
CARD = (30294016, 25837568, 4456448)
# Motion detection: on, alert interval (minutes), sensitivity, the watched time of day.
MOTION = {(5, 1): True, (5, 2): 5, (5, 3): 0, (5, 4): "00:00:00", (5, 5): "23:59:00"}
# The properties each model starts with: {(siid, piid): value}.
PROPERTIES = {
    C200: {(2, 1): True, (2, 3): 2, (3, 1): True, (2, 2): 0, (2, 5): False, (2, 8): False, (2, 6): False,
           (2, 7): 1, (2, 9): True, (4, 1): 0, (4, 2): CARD[0], (4, 3): CARD[1], (4, 4): CARD[2], **MOTION},
    CW100: {(2, 1): True, (2, 3): 2, (4, 1): True, (2, 4): 0, (2, 6): False, (2, 5): True,
            (2, 7): False, (2, 11): 1, (2, 14): True, (2, 17): False, (2, 15): False, (2, 16): False,
            (16, 1): False, (16, 2): 60, (6, 1): 70, (6, 2): False, (20, 3): True, (20, 4): True, (20, 6): 1,
            (3, 1): 0, (3, 2): CARD[0], (3, 3): CARD[1], (3, 4): CARD[2], **MOTION, (5, 3): 1},
    OTHER: {},
    # As the real one answered (2026-12-09), with a card in it.
    C026: {(2, 1): True, (2, 2): 0, (2, 3): 0, (2, 5): False, (2, 6): True, (2, 7): 0, (2, 8): False, (2, 9): True,
           (3, 1): False, (4, 1): 0, (4, 2): CARD[0], (4, 3): CARD[1], (4, 4): CARD[2], **MOTION},
}
# MIoT actions each model has: {(siid, aiid): what it does}.
ACTIONS = {C200: {(4, 1): "format", (4, 2): "eject"}, C026: {(4, 1): "format", (4, 2): "eject"},
           CW100: {(3, 1): "format", (3, 2): "eject", (2, 2): "restart"}, OTHER: {}}
CARD_SERVICE = {C200: 4, C026: 4, CW100: 3}
FIRMWARE = "4.3.2_0436"
TCP_MODELS = (C200,)     # the real C200 answers over CS2 TCP (go2rtc's list of tried cameras); the others over UDP
FPS = 4
SLICE = 1000           # media bytes per CS2 data frame over UDP
TCP_SLICE = 32000      # and over TCP
UNANSWERED = 500       # data frames kept until the app acknowledges them (UDP), sent again at the next picture


def _sign(device_public, app_public):
    """The "cloud's" signature of an app key (the simulated camera checks it the same way)."""
    return hashlib.sha256(b"sim-sign" + device_public + app_public).hexdigest()


class MockXiaomi(MockDevice):
    def __init__(self, model=None):
        super().__init__()
        self.model = model if model in MIOT else C200
        self.miot = MIOT[self.model]
        self.properties = dict(PROPERTIES[self.model])
        self.events = []  # Mi Home's event list of it, newest first
        self.restarts = 0
        self.account = ACCOUNT
        self.did = "1000%05d" % (abs(hash(self.model)) % 100000)
        self.token = hashlib.md5(self.did.encode("ascii")).hexdigest()
        self.ssecurity = base64.b64encode(hashlib.sha256(b"sim" + self.did.encode()).digest()[:16]).decode("ascii")
        self.ask_code = False     # its account's next login asks for the code Xiaomi "sends"
        self.ask_captcha = False  # and for a captcha's text first
        self.trusted = set()      # pass tokens it gave
        self.local = True         # it answers on miIO (else only through the cloud)
        self.powered = True       # plugged in: off, it answers nowhere, and its account lists it offline
        self.private, self.public = None, None
        self.server = None
        self.pan = self.tilt = 0.0
        self.steps = 0
        self.heard = 0            # bytes its speaker got
        self.keys_expired = False
        self.ip = "192.0.2.%d" % (40 + list(MIOT).index(self.model))  # where it is (its link's address, once known)

    @classmethod
    def for_record(cls, record):
        device = cls(record.get("product") if record.get("product") in MIOT else record.get("model"))
        try:
            own = json.loads(record.get("key") or "")
        except ValueError:
            own = None
        if isinstance(own, dict) and own.get("username") and own.get("password"):
            device.account = (own["username"], own["password"])  # an account of its own (on the simulated network)
            # Placed there, not added yet: its account's first login asks for the code, as Xiaomi's may.
            device.ask_code = not record.get("id")
        return device

    def record_fields(self):
        return {"key": json.dumps({"username": self.account[0], "password": self.account[1]}, separators=(",", ":"))}

    def pairing_hints(self):
        return {"account_email": self.account[0], "account_password": self.account[1], "verify_code": CODE}

    def simulations(self):
        return [{"id": "local_off", "label": LABEL("Nem válaszol a helyi hálózaton / Válaszol",
                                                   "Does not answer on the home network / Answers")},
                {"id": "unplugged", "label": LABEL("Kihúzzák a konnektorból / Visszadugják",
                                                   "Unplugged / Plugged in again")},
                {"id": "keys_expired", "label": LABEL("Új videókulcsot kér", "Wants new video keys")},
                {"id": "ask_code", "label": LABEL("A következő belépéshez kódot kér", "The next login asks for a code")},
                {"id": "ask_captcha", "label": LABEL("A következő belépéshez captchát kér",
                                                     "The next login asks for a captcha")},
                {"id": "night", "label": LABEL("Éjszaka / Nappal", "Night / Day")},
                {"id": "motion", "label": LABEL("Mozgás a kamera előtt", "Motion in front of the camera")},
                {"id": "person", "label": LABEL("Ember a kamera előtt", "A person in front of the camera")}] + (
                [{"id": "person_2", "label": LABEL("Ember a 2. lencse előtt", "A person in front of lens 2")}]
                if self.model == CW100 else [])

    def simulate(self, action):
        if action == "local_off":
            self.local = not self.local
        elif action == "unplugged":  # the cloud keeps telling its last values; its device list says offline
            self.powered = not self.powered
            self.local = self.powered
        elif action == "keys_expired":
            self.keys_expired = True
        elif action in ("ask_code", "ask_captcha"):
            setattr(self, action, True)
            # The login expires (the kept one is no longer taken): the next one is a new one, and asks.
            self.trusted.clear()
            self.ssecurity = base64.b64encode(os.urandom(16)).decode("ascii")
        elif action == "night":
            self.properties["night"] = not self.properties.get("night")
        elif action in ("motion", "person", "person_2"):
            # As Mi Home's event list has it: the camera's own words, the lens's channel, its start a few seconds ago.
            self.events.insert(0, {"createTime": str(int((time.time() - 3) * 1000)),
                                   "eventType": "ObjectMotion" if action == "motion" else "PeopleMotion",
                                   "channel": ("10" if action == "person_2" else "0") if self.model == CW100 else None,
                                   "duration": 9.1, "isAlarm": True, "isCloud": False})
            props = self.properties
            if props.get((2, 15)) and props.get((20, 3)):  # its alarm on motion with the light: the light comes on
                props[(16, 1)] = True
        else:
            raise DriverError("unsupported", "no such simulated event: %r" % (action,))

    # ---- the cloud and miIO -------------------------------------------------------------------------------------

    def respond(self, request):
        if "login" in request:
            return self._login(request["login"])
        if "token_login" in request:
            if request["token_login"].get("pass_token") not in self.trusted:
                raise DriverError("auth_failed", "the kept login is no longer accepted")
            return {"session": self._session()}
        if "cloud" in request:
            if request["session"].get("ssecurity") != self.ssecurity:
                raise DriverError("auth_failed", "the Xiaomi cloud wants a new login")
            return {"result": self._cloud(request["cloud"], request.get("params") or {}, request.get("region"))}
        if "hello" in request:
            if not self.local:
                raise DriverError("timeout", "nothing answered miIO's hello")
            return {"did": self.did}
        if "miio" in request:
            if not self.local:
                raise DriverError("timeout", "the camera did not answer on miIO")
            if request.get("token") != self.token:
                raise DriverError("protocol_error", "wrong checksum")
            if request["miio"] == "action":
                return {"result": self._action(request.get("params") or {})}
            if request["miio"] == "miIO.info":
                return {"result": {"model": self.miot, "fw_ver": FIRMWARE, "hw_ver": "Linux"}}
            return {"result": self._properties(request["miio"], request.get("params") or [])}
        return {"error": "unknown request"}

    def _session(self):
        kept = "sim-pass-%s" % os.urandom(4).hex()
        self.trusted.add(kept)
        return {"user_id": "1000001", "c_user_id": "c1", "pass_token": kept, "ssecurity": self.ssecurity,
                "service_token": "sim-service"}

    def _login(self, message):
        if (message.get("username"), message.get("password")) != self.account:
            raise DriverError("auth_failed", "the account was not accepted")
        if self.ask_captcha:
            if message.get("captcha", "").upper() != CAPTCHA:  # a wrong one: a new picture, as Xiaomi's
                return {"captcha": {"image": CAPTCHA_IMAGE, "pending": {"captcha_stage": "login", "ick": "sim"}}}
            self.ask_captcha = False
        if self.ask_code:
            if not message.get("code"):
                return {"verify": {"masked": "ca****@example.com", "pending": {"flag": 8, "identity_session": "sim"}}}
            if message["code"] != CODE:
                raise DriverError("verify_code", "the code was not accepted")
            self.ask_code = False
        return {"session": self._session()}

    def _cloud(self, path, params, region):
        if path == "/v2/home/device_list_page":
            return {"list": [{"did": self.did, "model": self.miot, "name": self.model.replace("Xiaomi ", ""),
                              "localip": self.ip, "token": self.token,
                              "isOnline": self.powered}] if region == "de" else []}
        if path == "/miotspec/prop/get":
            return self._properties("get_properties", params.get("params") or [])
        if path == "/miotspec/prop/set":
            return self._properties("set_properties", params.get("params") or [])
        if path == "/miotspec/action":
            return self._action(params.get("params") or {})
        if path == "/common/app/get/eventlist":  # the camera service's (a signed GET): its "data"
            since, until = params.get("beginTime", 0), params.get("endTime", 0)
            return {"thirdPartPlayUnits": [item for item in self.events if since <= int(item["createTime"]) <= until],
                    "nextTime": since, "isContinue": False}
        if path == "/v2/device/miss_get_vendor":
            if self.public is None:
                self.private, self.public = None, None
                public, private = protocol.new_keys()
                self.public, self.private = public, private
            app_public = bytes.fromhex(params["app_pubkey"])
            self.keys_expired = False
            return {"vendor": {"vendor": 4, "vendor_params": {"p2p_id": "SIM-000000-ABCDE"}},
                    "public_key": self.public.hex(), "sign": _sign(self.public, app_public)}
        raise DriverError("protocol_error", "unknown cloud call %s" % path)

    def _action(self, params):
        """A MIoT action: the card formatted (empty again) or ejected, the camera restarted."""
        key = (params.get("siid"), params.get("aiid"))
        what = ACTIONS[self.model].get(key)
        answer = {"did": params.get("did"), "siid": key[0], "aiid": key[1], "code": 0 if what else -4004}
        service = CARD_SERVICE.get(self.model)
        if what == "format":
            total = self.properties[(service, 2)]
            self.properties.update({(service, 1): 0, (service, 3): total, (service, 4): 0})
        elif what == "eject":
            self.properties[(service, 1)] = 5
        elif what == "restart":
            self.restarts += 1
        return answer

    def _properties(self, method, params):
        found = []
        for item in params:
            key = (item.get("siid"), item.get("piid"))
            if key not in self.properties:
                found.append({"did": item.get("did"), "siid": key[0], "piid": key[1], "code": -4004})
            elif method == "set_properties":
                self.properties[key] = item.get("value")
                found.append({"did": item.get("did"), "siid": key[0], "piid": key[1], "code": 0})
            else:
                found.append({"did": item.get("did"), "siid": key[0], "piid": key[1], "code": 0,
                              "value": self.properties[key]})
        return found

    # ---- the video ----------------------------------------------------------------------------------------------

    def camera_server(self):
        if self.server is None:
            if self.public is None:
                self.public, self.private = protocol.new_keys()
            self.server = CameraServer(self, tcp=self.model in TCP_MODELS)
        return self.server

    def picture(self, lens):
        """One H.265 picture of its scene (the second lens looks the other way)."""
        from drivers._core import hevc, video
        on = self.properties.get((2, 1), True)
        canvas = shared.scene_canvas(320, 180, pan=self.pan + (0.8 if lens == 2 else 0.0), tilt=self.tilt,
                                     night=bool(self.properties.get("night")), privacy=not on,
                                     name="%s · %d" % (self.model.replace("Xiaomi ", ""), lens))
        luma, cb, cr = video.planes_from_palette(320, 180, shared.PALETTE, canvas.pixels)
        return list(hevc.encoder_parameters(320, 180)) + [hevc.encode_idr(320, 180, luma, cb, cr)]

    def motor(self, operation):
        self.steps += 1
        if operation in (1, 2):
            self.pan = max(-1.0, min(1.0, self.pan + (0.2 if operation == 2 else -0.2)))
        elif operation in (3, 4):
            self.tilt = max(-1.0, min(1.0, self.tilt + (0.2 if operation == 3 else -0.2)))


class CameraServer:
    """The simulated camera's CS2 link on 127.0.0.1 (UDP; TCP when `tcp`): the LAN search, the punch, the MISS
    login with the signed key, then its video while a session wants it."""

    def __init__(self, camera, tcp=False):
        self.camera, self.tcp = camera, tcp
        self.listener = None
        for _ in range(20):  # TCP on the UDP port's number (as a camera): another one when that is taken
            self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp.bind(("127.0.0.1", 0))
            self.port = self.udp.getsockname()[1]
            if not tcp:
                break
            try:
                self.listener = socket.socket()
                self.listener.bind(("127.0.0.1", self.port))
                break
            except OSError:
                self.listener.close()
                self.udp.close()
                self.listener = None
        if tcp:
            self.listener.listen(4)
            threading.Thread(target=self._accept, daemon=True).start()
        self.peers = {}  # address -> Peer
        self.lock = threading.Lock()
        threading.Thread(target=self._serve, daemon=True, name="xiaomi-mock-cs2").start()

    @property
    def address(self):
        return "127.0.0.1", self.port

    def _serve(self):
        while True:
            try:
                data, sender = self.udp.recvfrom(4096)
            except OSError:
                return
            if len(data) < 4 or data[0] != protocol.MAGIC:
                continue
            if data[1] == protocol.LAN_SEARCH:
                self.udp.sendto(protocol.message(protocol.PUNCH, bytes(16)), sender)
            elif data[1] == protocol.PUNCH:
                self.udp.sendto(protocol.message(protocol.READY_TCP if self.tcp else protocol.READY_UDP, bytes(16)), sender)
            elif not self.tcp:
                with self.lock:
                    peer = self.peers.get(sender)
                    if peer is None:
                        peer = self.peers[sender] = Peer(self.camera, lambda frame, to=sender: self.udp.sendto(frame, to), udp=True)
                try:
                    peer.received(data)
                except OSError:  # the simulated camera was switched off meanwhile (its socket closed)
                    return

    def _accept(self):
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve_tcp, args=(client,), daemon=True).start()

    def _serve_tcp(self, client):
        peer = Peer(self.camera, lambda frame: client.sendall(protocol.tcp_frame(frame)), udp=False)
        buffer = b""
        with client:
            while peer.open:
                try:
                    chunk = client.recv(65536)
                except OSError:
                    break
                if not chunk:
                    break
                buffer += chunk
                while len(buffer) >= 8:
                    size = struct.unpack(">H", buffer[:2])[0]
                    if len(buffer) < 8 + size:
                        break
                    peer.received(buffer[8:8 + size])
                    buffer = buffer[8 + size:]
        peer.open = False

    def close(self):
        for item in (self.udp, self.listener):
            if item is not None:
                item.close()


class Peer:
    """One app's session with the simulated camera."""

    def __init__(self, camera, send, udp):
        self.camera, self.send_raw, self.udp = camera, send, udp
        self.key = None
        self.open = True
        self.lens = None
        self.sequence = {protocol.CH_COMMAND: 0, protocol.CH_MEDIA: 0}
        self.items = {protocol.CH_COMMAND: protocol.Items(), protocol.CH_SPEAKER: protocol.Items()}
        self.seen = {}
        self.unanswered = {}  # (channel, sequence) -> its frame, over UDP
        self.lock = threading.Lock()
        self.thread = None

    def _send(self, channel, payload):
        with self.lock:
            sequence = self.sequence[channel]
            self.sequence[channel] = (sequence + 1) & 0xFFFF
            frame = protocol.drw(channel, sequence, payload)
            if self.udp:
                self.unanswered[channel, sequence] = frame
                while len(self.unanswered) > UNANSWERED:  # the app is gone
                    del self.unanswered[next(iter(self.unanswered))]
            self._put(frame)

    def _put(self, frame):
        try:
            self.send_raw(frame)
        except OSError as error:
            # Over UDP a datagram that could not go now (a full buffer on a busy machine) is lost, as a real
            # camera's, and sent again later. Its socket closed, or a TCP link broken: the session is over.
            if not self.udp or error.errno == errno.EBADF:
                self.open = False

    def _send_again(self):
        """What the app has not acknowledged: a datagram may be lost on the way too, and the app waits for it before
        it takes the ones after it."""
        with self.lock:
            for frame in list(self.unanswered.values()):
                self._put(frame)

    def received(self, data):
        kind, body = protocol.parse_message(data)
        if kind == protocol.CLOSE:
            self.open = False
            return
        if kind == protocol.PING:
            self.send_raw(protocol.message(protocol.PONG))
            return
        if kind == protocol.DRW_ACK:
            channel, sequences = protocol.parse_ack(body)
            with self.lock:
                for sequence in sequences:
                    self.unanswered.pop((channel, sequence), None)
            return
        if kind != protocol.DRW:
            return
        channel, sequence, payload = protocol.parse_drw(body)
        if self.udp:
            self.send_raw(protocol.drw_ack(channel, sequence))
            if self.seen.get(channel) is not None and ((sequence - self.seen[channel]) & 0xFFFF) >= 0x8000 \
                    or self.seen.get(channel) == sequence:
                return   # sent again
            self.seen[channel] = sequence
        for item in self.items.get(channel, protocol.Items()).push(payload):
            if channel == protocol.CH_COMMAND:
                self._command(*protocol.parse_request(item))
            elif channel == protocol.CH_SPEAKER and self.key is not None:
                media = protocol.parse_media(item)
                self.camera.heard += len(protocol.unseal(self.key, media["payload"]))

    def _command(self, code, data):
        camera = self.camera
        if code == protocol.AUTH_REQ:
            login = json.loads(data.decode("utf-8"))
            app_public = bytes.fromhex(login["public_key"])
            good = not camera.keys_expired and login.get("sign") == _sign(camera.public, app_public)
            if good:
                self.key = protocol.shared_key(app_public, camera.private)
            answer = {"result": "success"} if good else {"result": "failure", "error": -1}
            self._send(protocol.CH_COMMAND, protocol.answer(protocol.AUTH_RES, json.dumps(answer).encode("utf-8")))
            return
        if code != protocol.ENCODED or self.key is None:
            return
        inner, body = protocol.parse_inner(protocol.unseal(self.key, data))
        if inner == protocol.VIDEO_START:
            self.lens = 2 if isinstance(body, dict) and body.get("videoquality") == -1 else 1
            if self.thread is None:
                self.thread = threading.Thread(target=self._video, daemon=True, name="xiaomi-mock-video")
                self.thread.start()
        elif inner == protocol.VIDEO_STOP:
            self.lens = None
        elif inner == protocol.MOTOR and isinstance(body, dict):
            camera.motor(body.get("operation"))
            reply = struct.pack(">I", protocol.MOTOR_RES) + b'{"ret":0}'
            self._send(protocol.CH_COMMAND, protocol.answer(protocol.ENCODED, protocol.seal(self.key, reply)))
        elif inner == protocol.SPEAKER_START:
            reply = struct.pack(">I", protocol.SPEAKER_STARTED) + b'{"result":"success"}'
            self._send(protocol.CH_COMMAND, protocol.answer(protocol.ENCODED, protocol.seal(self.key, reply)))

    def _sound(self, index):
        """The simulated camera's sound, 40 ms from sample `index` (16 kHz) on: a soft beep every two seconds, as
        the camera sends it (the 026c02: A-law at 16 kHz, 640 bytes, flags 0b10011000, as the real one; the others
        Opus at 16 kHz, 40 ms a packet, as a real CW100), or None (no Opus here: the browser's Python)."""
        alaw = self.camera.model == C026
        rate = 16000 if alaw else 8000  # the Opus encoder takes 8 kHz (sound.OpusEncoder doubles it)
        start = index * rate // 16000
        pcm = [int(2500 * math.sin(2 * math.pi * 440 * (start + n) / rate)) if (start + n) % (2 * rate) < rate // 5 else 0
               for n in range(rate * 40 // 1000)]
        if alaw:
            return bytes(sound._alaw_byte(sample) for sample in pcm)
        if self.opus is None:
            try:
                self.opus = sound.OpusEncoder()
            except ImportError:
                self.opus = False
        if self.opus is False:
            return bytes(40)  # still tells the camera's codec (its speaker's)
        packets = self.opus.encode(struct.pack("<%dh" % len(pcm), *pcm))
        return packets[0] if packets else None

    def _video(self):
        sequence = 0
        started = time.monotonic()
        heard = 0  # 16 kHz samples of sound sent
        self.opus = None
        while self.open:
            self._send_again()
            if self.lens is not None:
                payload = b"".join(b"\x00\x00\x00\x01" + nal for nal in self.camera.picture(self.lens))
                sealed = protocol.seal(self.key, payload)
                ms = int((time.monotonic() - started) * 1000) + 1000
                item = protocol.item(protocol.media_header(protocol.CODEC_H265, sequence, 0, ms, len(sealed)) + sealed)
                # Its sound, as long as the time went (40 ms pieces; the camera's codec told by them too).
                alaw = self.camera.model == C026
                while heard <= (time.monotonic() - started) * 16000:
                    piece = self._sound(heard)
                    heard += 640
                    if piece is None:
                        continue
                    piece = protocol.seal(self.key, piece)
                    item += protocol.item(protocol.media_header(protocol.CODEC_PCMA if alaw else protocol.CODEC_OPUS, sequence,
                                                                0b10011000, ms, len(piece)) + piece)
                sequence += 1
                # In pieces (a CS2 frame's length is 2 bytes): small ones over UDP, as a camera sends them.
                piece = SLICE if self.udp else TCP_SLICE
                for start in range(0, len(item), piece):
                    self._send(protocol.CH_MEDIA, item[start:start + piece])
            time.sleep(1.0 / FPS)


class MockXiaomiConnection(Connection):
    """The driver's link to the simulated camera: the cloud and miIO answered in memory, its video at its own CS2
    server (made when asked)."""

    def __init__(self, target, device):
        super().__init__()
        self.target, self.device = target, device
        device.connection = self
        # Pyodide has no native video session. Apply the same motor operations in memory.
        if sys.platform == "emscripten":
            self.motor_step = device.motor
        if isinstance(target, str) and target:
            device.ip = target.partition(":")[0]  # the account lists it where the driver looks for it
        self._connected = False

    def connect(self):
        self._connected = True

    def close(self):
        self._connected = False

    @property
    def available(self):
        return self._connected

    def request(self, message):
        self._connected = True
        return self.device.respond(message)

    def camera_address(self):
        return self.device.camera_server().address
