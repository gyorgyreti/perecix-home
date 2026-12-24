"""A simulated Google Cast device.

MockCastDevice is the device in memory: it takes the real CASTV2 messages (the connection, heartbeat, receiver,
media and multizone namespaces) and answers every sender connected to it, as a real device does it. It plays a
small playlist with the Default Media Receiver (or whatever URL it is given), and its position moves on while it
plays. MockCastConnection is the real CastConnection with the TLS socket taken out: the messages go to the device
in memory and its answers come back to the very same message handling (in the same thread), so the driver runs on
it unchanged. MockCast is a local TLS server around the same device (protobuf frames), for the tests of the real
link (connection.py).
"""

import threading
import time
import uuid
import weakref

from drivers._core.errors import DriverError
from drivers._core.mock import MockDevice
from drivers._core.sockets import hang_up, read_shared
from drivers.cast import protocol
from drivers.cast.connection import CastConnection

PLAYLIST = (
    {"title": "Evening jazz", "artist": "Demo radio", "album": "Tuning in", "duration": 214.0},
    {"title": "Morning coffee", "artist": "Demo band", "album": "Day starter", "duration": 187.0},
    {"title": "Long road", "artist": "Demo quartet", "album": "On the road", "duration": 256.0},
)
SUPPORTED_ALL = 1 | 2 | 4 | 8 | 64 | 128
GROUP_MEMBERS = (("Living room", 40), ("Kitchen", 25), ("Bedroom", 20))
# The simulated speakers on a controller by their Cast id: the first three take the ids of a simulated group's
# members (Living room, Kitchen, Bedroom), so a group playing is seen on them too (CAST-18).
SPEAKERS = weakref.WeakValueDictionary()
LOCK = threading.Lock()


class MockCastDevice(MockDevice):
    """kind: "speaker", "tv", "display" or "group" (a group: members with their own volume, multizone).
    A sender is a callable `sender(namespace, payload, source, destination)` in `clients`."""

    def __init__(self, kind="speaker", playing=True, volume=35, members=None, answers=True):
        super().__init__()
        self.kind = kind
        self.lock = threading.RLock()
        self.volume, self.muted, self.standby = volume, False, kind == "tv" and not playing
        self.other_input = False  # a TV switched to another input (its HDMI-CEC tells the Chromecast is not shown)
        self.cast_id = uuid.uuid4().hex
        self.app = None          # {"appId", "sessionId", "transportId", "displayName"}
        self.media = None        # {"track" or "url", "title", ..., "state", "position", "since", "session"}
        self.track = 0
        self.answers = answers   # False: takes the messages but never answers (a device that hangs)
        self.members = [dict(member) for member in members or []] if kind == "group" else []
        self.requests = []       # (namespace, type), for tests
        self.clients = []
        self._media_session = 0
        if playing:
            self._start_app(protocol.DEFAULT_RECEIVER)
            self._play_track(0)

    @classmethod
    def for_record(cls, record):
        """The stored class: a speaker plays, a TV waits in standby, a group has three speakers."""
        kind = record.get("class") or "speaker"
        members = [{"id": "%032x" % (index + 1), "name": name, "volume": volume}
                   for index, (name, volume) in enumerate(GROUP_MEMBERS)]
        device = cls(kind=kind, playing=kind != "tv", members=members if kind == "group" else None)
        if kind == "speaker":
            with LOCK:
                device.cast_id = next((member["id"] for member in members if member["id"] not in SPEAKERS), device.cast_id)
                SPEAKERS[device.cast_id] = device
        return device

    def record_fields(self):
        # A simulated device's address is the simulated one: its own Cast id (a real one's address) travels apart.
        return {"class": self.kind, "cast_id": self.cast_id}

    def simulations(self):
        if self.kind != "tv":
            return []
        return [{"id": "other_input", "label": {"hu": "A TV másik bemenetre vált / vissza (HDMI-CEC)",
                                                "en": "The TV switches to another input / back (HDMI-CEC)"}}]

    def simulate(self, action):
        if action != "other_input" or self.kind != "tv":
            raise DriverError("unsupported", "no such simulated event: %r" % (action,))
        with self.lock:
            self.other_input = not self.other_input
            self._broadcast(protocol.NS["receiver"], self.receiver_status())

    def respond(self, request):
        """("message", sender, source, destination, namespace, payload): one message of a sender; the answers go
        to the senders (nothing is returned)."""
        _, sender, source, destination, namespace, payload = request
        if self.answers:
            self.handle(sender, source, destination, namespace, payload)

    def _send(self, sender, namespace, payload, source=protocol.RECEIVER, destination=protocol.SENDER):
        sender(namespace, payload, source, destination)

    def _broadcast(self, namespace, payload, source=protocol.RECEIVER, to=None, request=0):
        """A status to the one who asked (with its requestId) and to every other sender (requestId 0)."""
        for client in list(self.clients):
            self._send(client, namespace, dict(payload, requestId=request if client == to else 0), source, "*")

    # ---- the messages ---------------------------------------------------------------------------------------

    def handle(self, sender, source, destination, namespace, payload):
        kind, request = payload.get("type"), payload.get("requestId", 0)
        with self.lock:
            self.requests.append((namespace.rsplit(".", 1)[-1], kind))
            if namespace == protocol.NS["tp.heartbeat"]:
                if kind == "PING":
                    self._send(sender, namespace, {"type": "PONG"}, destination)
                return
            if namespace == protocol.NS["tp.connection"]:
                return
            if namespace == protocol.NS["receiver"]:
                return self._receiver(sender, kind, payload, request)
            if namespace == protocol.NS["media"]:
                return self._media(sender, kind, payload, request, destination)
            if namespace == protocol.NS["multizone"]:
                return self._multizone(sender, kind, payload, request)
            self._send(sender, namespace, {"type": "INVALID_REQUEST", "reason": "INVALID_COMMAND", "requestId": request})

    def _receiver(self, sender, kind, payload, request):
        if kind == "SET_VOLUME":
            volume = payload.get("volume") or {}
            if isinstance(volume.get("level"), (int, float)):
                level = round(max(0.0, min(1.0, volume["level"])) * 100)
                if self.kind == "group" and self.members:
                    # A group's volume moves its speakers in proportion, as a real group does (and tells it).
                    ratio = level / self.volume if self.volume else None
                    for member in self.members:
                        member["volume"] = max(0, min(100, round(member.get("volume", 30) * ratio))) if ratio is not None else level
                    self._broadcast(protocol.NS["multizone"], self.multizone_status())
                self.volume = level
            if isinstance(volume.get("muted"), bool):
                self.muted = volume["muted"]
        elif kind == "LAUNCH":
            if payload.get("appId") not in (protocol.DEFAULT_RECEIVER, "CC32E753", "233637DE", *protocol.IDLE_APPS):
                return self._send(sender, protocol.NS["receiver"], {"type": "LAUNCH_ERROR", "reason": "NOT_FOUND",
                                                                  "requestId": request})
            self._start_app(payload["appId"])
        elif kind == "STOP":
            if self.app:
                for client in list(self.clients):
                    self._send(client, protocol.NS["tp.connection"], {"type": "CLOSE"}, self.app["transportId"])
            self.app, self.media = None, None
            self.standby = self.kind == "tv"
        elif kind != "GET_STATUS":
            return self._send(sender, protocol.NS["receiver"], {"type": "INVALID_REQUEST", "reason": "INVALID_COMMAND",
                                                              "requestId": request})
        self._broadcast(protocol.NS["receiver"], self.receiver_status(), to=sender, request=request)

    def _media(self, sender, kind, payload, request, destination):
        if not self.app or destination != self.app["transportId"]:
            return
        if kind == "LOAD":
            if self.app["appId"] != protocol.DEFAULT_RECEIVER:
                return self._send(sender, protocol.NS["media"], {"type": "LOAD_FAILED", "requestId": request},
                                  self.app["transportId"])
            media = payload.get("media") or {}
            metadata = media.get("metadata") or {}
            self._media_session += 1
            images = metadata.get("images") or []
            self.media = {"url": media.get("contentId"), "title": metadata.get("title"), "artist": None, "album": None,
                          "image": images[0].get("url") if images and isinstance(images[0], dict) else None,
                          "duration": None if media.get("streamType") == "LIVE" else 30.0, "state": "PLAYING",
                          "position": 0.0, "since": time.time(), "session": self._media_session}
        elif self.media is None and kind != "GET_STATUS" or \
                kind not in ("GET_STATUS", "PLAY", "PAUSE", "STOP", "SEEK", "QUEUE_NEXT", "QUEUE_PREV"):
            return self._send(sender, protocol.NS["media"], {"type": "INVALID_REQUEST", "requestId": request},
                              self.app["transportId"])
        elif kind == "PLAY":
            self._moved()
            self.media["state"] = "PLAYING"
        elif kind == "PAUSE":
            self._moved()
            self.media["state"] = "PAUSED"
        elif kind == "STOP":
            self.media = None
        elif kind == "SEEK" and isinstance(payload.get("currentTime"), (int, float)):
            self._moved()
            self.media["position"] = max(0.0, min(float(payload["currentTime"]), self.media["duration"] or 0.0))
        elif kind in ("QUEUE_NEXT", "QUEUE_PREV") and "track" in self.media:
            self._play_track((self.track + (1 if kind == "QUEUE_NEXT" else -1)) % len(PLAYLIST))
        self._broadcast(protocol.NS["media"], self.media_status(), self.app["transportId"], to=sender, request=request)

    def _multizone(self, sender, kind, payload, request):
        if self.kind != "group":
            return
        if kind == "SET_DEVICE_VOLUME":
            member = next((item for item in self.members if item["id"] == payload.get("deviceId")), None)
            volume = payload.get("volume") or {}
            if member is None:
                return self._send(sender, protocol.NS["multizone"], {"type": "INVALID_REQUEST", "requestId": request})
            if isinstance(volume.get("level"), (int, float)):
                member["volume"] = round(max(0.0, min(1.0, volume["level"])) * 100)
            if isinstance(volume.get("muted"), bool):
                member["muted"] = volume["muted"]
        self._broadcast(protocol.NS["multizone"], self.multizone_status(), to=sender, request=request)

    def _start_app(self, app_id):
        self.standby = self.other_input = False  # a cast app takes the TV's input (HDMI-CEC "active source")
        self.app = {"appId": app_id, "sessionId": uuid.uuid4().hex, "transportId": "web-%d" % (int(time.time() * 1000) % 100000),
                    "displayName": protocol.APP_NAMES.get(app_id, "App")}
        self.media = None

    def _play_track(self, index):
        self.track = index
        self._media_session += 1
        self.media = dict(PLAYLIST[index], track=index, state="PLAYING", position=0.0, since=time.time(),
                          session=self._media_session)

    def _moved(self):
        """The position up to now (it moves while playing)."""
        if self.media and self.media["state"] == "PLAYING":
            self.media["position"] = self.position()
        if self.media:
            self.media["since"] = time.time()

    def position(self):
        media = self.media or {}
        position = media.get("position", 0.0)
        if media.get("state") == "PLAYING":
            position += time.time() - media["since"]
        duration = media.get("duration")
        if duration and position >= duration and "track" in media:
            # The track ended: the next one of the playlist starts.
            self._play_track((self.track + 1) % len(PLAYLIST))
            return 0.0
        return min(position, duration) if duration else position

    # ---- statuses -----------------------------------------------------------------------------------------

    def receiver_status(self):
        applications = []
        if self.app:
            applications.append(dict(self.app, statusText=(self.media or {}).get("title") or "",
                                     namespaces=[] if self.app["appId"] in protocol.IDLE_APPS else [{"name": protocol.NS["media"]}]))
        return {"type": "RECEIVER_STATUS", "status": {
            "volume": {"level": self.volume / 100, "muted": self.muted, "controlType": "attenuation", "stepInterval": 0.05},
            "applications": applications, "isStandBy": self.standby,
            "isActiveInput": not self.standby and not self.other_input}}

    def media_status(self):
        if not self.media:
            return {"type": "MEDIA_STATUS", "status": []}
        media = self.media
        metadata = {"metadataType": 3, "title": media.get("title")}
        if media.get("artist"):
            metadata["artist"] = media["artist"]
        if media.get("album"):
            metadata["albumName"] = media["album"]
        if media.get("image"):
            metadata["images"] = [{"url": media["image"]}]
        info = {"contentId": media.get("url") or "mock://track/%d" % media.get("track", 0), "metadata": metadata,
                "streamType": "BUFFERED" if media.get("duration") else "LIVE"}
        if media.get("duration"):
            info["duration"] = media["duration"]
        supported = SUPPORTED_ALL if "track" in media else 1 | 2 | 4 | 8
        return {"type": "MEDIA_STATUS", "status": [{
            "mediaSessionId": media["session"], "playerState": media["state"], "currentTime": round(self.position(), 1),
            "supportedMediaCommands": supported, "media": info, "volume": {"level": self.volume / 100, "muted": self.muted}}]}

    def multizone_status(self):
        return {"type": "MULTIZONE_STATUS", "status": {"devices": [
            {"deviceId": item["id"], "name": item["name"],
             "volume": {"level": item.get("volume", 30) / 100, "muted": bool(item.get("muted"))}}
            for item in self.members], "isMultichannel": False}}


class MockCastConnection(CastConnection):
    """Drop-in for CastConnection: its own message handling and commands, the device in memory instead of TLS."""

    def __init__(self, record, device=None, log=print):
        device = device or MockCastDevice()
        super().__init__(record.get("ip"), group=(record.get("class") or device.kind) == "group", log=log)
        self.device = device
        self.offline = False   # True (or a flaky simulated device): the device does not answer
        self.requests = []     # (namespace, payload) sent, for the editor and the tests
        self._attached = False
        self._quiet = False

    def _sender(self, namespace, payload, source, destination):
        self._handle(source, namespace, payload)

    def notify(self, state):
        if not self._quiet:  # not while connect() runs: the driver holds its lock there
            super().notify(state)

    def connect(self):
        if self.offline:
            self.error = "unreachable"
            return
        if not self._attached:
            self._attached, self._stopped, self.error = True, False, None
            with self.device.lock:
                self.device.clients.append(self._sender)
            self._quiet = True
            try:
                self._send(protocol.NS["tp.connection"], {"type": "CONNECT"})
                self._send(protocol.NS["receiver"], {"type": "GET_STATUS", "requestId": self._next()})
                if self.group:
                    self._send(protocol.NS["multizone"], {"type": "GET_STATUS", "requestId": self._next()})
            finally:
                self._quiet = False

    def close(self):
        self._stopped = True
        if self._attached:
            self._attached = False
            with self.device.lock:
                if self._sender in self.device.clients:
                    self.device.clients.remove(self._sender)
        self._drop()

    @property
    def available(self):
        if not self.offline and not self._attached:
            self.connect()  # back after a drop
        return not self.offline and self._connected.is_set()

    def _send(self, namespace, payload, destination=protocol.RECEIVER):
        if self.offline or not self._attached:
            raise DriverError("unreachable", "the Cast device does not answer")
        self.requests.append((namespace, payload))
        self.device.respond(("message", self._sender, protocol.SENDER, destination, namespace, payload))

    def ask(self, namespace, payload, destination=protocol.RECEIVER, seconds=None):
        if not self.available:
            raise DriverError(self.error or "unreachable", "the Cast device is not connected")
        return super().ask(namespace, payload, destination, seconds=1 if seconds is None else min(seconds, 1))


class MockCast:
    """A MockCastDevice on a local port (TLS, the real protobuf frames), for the real link: `address` is what it
    takes as the "ip". The device's fields (volume, app, media, members, ...) are read through it."""

    def __init__(self, device=None, **options):
        import socket

        self.device = device or MockCastDevice(**options)
        self.send_lock = threading.Lock()
        self.sockets = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.closed = False
        self.accepting = threading.Thread(target=self._accept, daemon=True, name="mock-cast-%d" % self.port)
        self.accepting.start()

    def __getattr__(self, name):
        if name == "device":
            raise AttributeError(name)
        return getattr(self.device, name)

    @property
    def address(self):
        """What the driver's link takes as the device's "ip"."""
        return "127.0.0.1:%d" % self.port

    def close(self):
        import socket

        self.closed = True
        try:  # wakes the thread waiting for a new link: it closes the listening socket itself
            socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
        except OSError:
            pass  # closed already
        self.accepting.join(2)
        for sock in list(self.sockets):
            hang_up(sock)  # its serving thread closes it

    def _accept(self):
        while True:
            try:
                raw, _ = self.sock.accept()
            except OSError:
                break
            if self.closed:
                raw.close()
                break
            threading.Thread(target=self._serve, args=(raw,), daemon=True).start()
        self.sock.close()

    def _serve(self, raw):
        import ssl

        from drivers._core.tlsmock import server_context
        try:
            sock = server_context().wrap_socket(raw, server_side=True)
        except (OSError, ssl.SSLError):
            raw.close()
            return
        self.sockets.append(sock)

        def sender(namespace, payload, source, destination):
            # Every serving thread sends to every sender: one TLS socket must not be written by two at once.
            with self.send_lock:
                try:
                    sock.settimeout(5)  # read_shared left it without one
                    sock.sendall(protocol.frame(namespace, payload, destination, source))
                except (OSError, ssl.SSLError):
                    pass

        with self.device.lock:
            self.device.clients.append(sender)
        buffer = b""
        try:
            while not self.closed:
                chunk = read_shared(sock, self.send_lock, 65536)
                if not chunk:
                    break
                messages, buffer = protocol.read_frames(buffer + chunk)
                for source, destination, namespace, payload in messages:
                    self.device.respond(("message", sender, source, destination, namespace, payload))
        except (OSError, ssl.SSLError, ValueError):
            pass
        finally:
            with self.device.lock:
                if sender in self.device.clients:
                    self.device.clients.remove(sender)
            if sock in self.sockets:
                self.sockets.remove(sock)
            hang_up(sock)
            with self.send_lock:  # not under a thread sending to it
                sock.close()
