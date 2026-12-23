"""Google Cast: the lasting TLS link to one device, in its own thread (see protocol.py for the messages).

The link CONNECTs to the receiver, asks its status, and, when an app that plays media runs, CONNECTs to that app
too and asks the media status; from then on the device sends every change by itself (a push). Both sides PING
every few seconds; a link that hears nothing for HEARD_SECONDS is dropped and opened again (backing off up to
30 s). A command waits for the answer with its requestId.
"""

import socket
import ssl
import threading
import time

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers._core.sockets import hang_up, read_shared
from drivers.cast import protocol

SOCKET_TIMEOUT = 5
PING_SECONDS = 5
HEARD_SECONDS = 20
ANSWER_SECONDS = 6
LAUNCH_SECONDS = 12


def split_address(ip, port=None):
    """"192.168.1.20" (+ the stored port) or "127.0.0.1:40123" (a simulated device) -> (host, port)."""
    host, _, own = (ip or "").rpartition(":") if (ip or "").count(":") == 1 else (ip, "", "")
    return (host or ip), int(own) if own.isdigit() else int(port or protocol.PORT)


def _context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # every Cast device's certificate is self-signed; a sender is never checked
    return context


def ask_status(ip, port=None, seconds=SOCKET_TIMEOUT):
    """One short link: the receiver's status (protocol.receiver_status), or raises DriverError("unreachable")."""
    host, port = split_address(ip, port)
    try:
        raw = socket.create_connection((host, port), timeout=seconds)
        sock = _context().wrap_socket(raw)
    except (OSError, ssl.SSLError):
        raise DriverError("unreachable", "no Cast device answers at %s:%d" % (host, port))
    try:
        sock.sendall(protocol.frame(protocol.NS["tp.connection"], {"type": "CONNECT"}) +
                     protocol.frame(protocol.NS["receiver"], {"type": "GET_STATUS", "requestId": 1}))
        buffer, end = b"", time.time() + seconds
        while time.time() < end:
            chunk = sock.recv(65536)
            if not chunk:
                break
            messages, buffer = protocol.read_frames(buffer + chunk)
            for _, _, namespace, payload in messages:
                if namespace == protocol.NS["receiver"] and payload.get("type") == "RECEIVER_STATUS":
                    return protocol.receiver_status(payload)
    except (OSError, ssl.SSLError, ValueError, IndexError):
        pass
    finally:
        try:
            sock.close()
        except OSError:
            pass
    raise DriverError("unreachable", "the Cast device did not tell its status")


class CastConnection(Connection):
    """state (what notify() gets): {"receiver": receiver_status, "media": media_status, "members": [...],
    "media_at": when the media status came (the position moves on from there)}."""

    def __init__(self, ip, port=None, group=False, log=print):
        super().__init__()
        self.ip, self.port, self.group, self.log = ip, port, group, log
        self.state = {"receiver": None, "media": None, "members": [], "media_at": None}
        self.error = None
        self._sock = None
        self._send_lock = threading.Lock()
        self._connected = threading.Event()
        self._stopped = False
        self._thread = None
        self._request = 100
        self._waiting = {}   # requestId -> [event, answer]
        self._app_link = None  # the transportId this link is CONNECTed to

    # ---- running ------------------------------------------------------------------------------------------

    def connect(self):
        if self._thread is None:
            self._stopped = False
            self._thread = threading.Thread(target=self._run, daemon=True, name="cast-%s" % self.ip)
            self._thread.start()

    def close(self):
        self._stopped = True
        self._gone()
        hang_up(self._sock)  # its own thread closes it (_drop)

    @property
    def available(self):
        return self._connected.is_set()

    def wait_connected(self, seconds):
        return self._connected.wait(seconds)

    def _gone(self):
        self._connected.clear()
        self._app_link = None
        for waiting in list(self._waiting.values()):
            waiting[0].set()

    def _drop(self):
        """Closes the link: only on its own thread, and never under one that is sending (see hang_up)."""
        hang_up(self._sock)
        with self._send_lock:
            sock, self._sock = self._sock, None
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        self._gone()

    def _run(self):
        delay = 2
        while not self._stopped:
            try:
                host, port = split_address(self.ip, self.port)
                raw = socket.create_connection((host, port), timeout=SOCKET_TIMEOUT)
                try:
                    self._sock = _context().wrap_socket(raw)
                except (OSError, ssl.SSLError):
                    raw.close()
                    raise
                self.error, delay = None, 2
                self._send(protocol.NS["tp.connection"], {"type": "CONNECT"})
                self._send(protocol.NS["receiver"], {"type": "GET_STATUS", "requestId": self._next()})
                if self.group:
                    self._send(protocol.NS["multizone"], {"type": "GET_STATUS", "requestId": self._next()})
                self._read_loop()
            except (OSError, ssl.SSLError, ValueError, IndexError, DriverError):
                self.error = "unreachable"
            was = self._connected.is_set()
            self._drop()
            if was:
                self.notify(dict(self.state))  # it went away: the driver reports it offline
            if self._stopped:
                return
            time.sleep(delay)
            delay = min(delay * 2, 30)

    def _read_loop(self):
        buffer, heard, pinged = b"", time.time(), time.time()
        while not self._stopped:
            try:
                chunk = read_shared(self._sock, self._send_lock, 65536, 1)
                if not chunk:
                    return
                heard = time.time()
                messages, buffer = protocol.read_frames(buffer + chunk)
                for source, _, namespace, payload in messages:
                    self._handle(source, namespace, payload)
            except socket.timeout:
                pass
            now = time.time()
            if now - heard > HEARD_SECONDS:
                return  # the device went silent
            if now - pinged >= PING_SECONDS:
                pinged = now
                self._send(protocol.NS["tp.heartbeat"], {"type": "PING"})

    def _handle(self, source, namespace, payload):
        kind = payload.get("type")
        if namespace == protocol.NS["tp.heartbeat"]:
            if kind == "PING":
                self._send(protocol.NS["tp.heartbeat"], {"type": "PONG"}, source or protocol.RECEIVER)
            return
        if namespace == protocol.NS["tp.connection"] and kind == "CLOSE":
            if source == self._app_link:
                self._app_link = None  # the app ended
            return
        changed = False
        if namespace == protocol.NS["receiver"] and kind == "RECEIVER_STATUS":
            receiver = protocol.receiver_status(payload)
            changed = receiver != self.state["receiver"]
            self.state["receiver"] = receiver
            self._connected.set()
            if receiver["transport_id"] and receiver["media"] and receiver["transport_id"] != self._app_link:
                self._app_link = receiver["transport_id"]
                self._send(protocol.NS["tp.connection"], {"type": "CONNECT"}, self._app_link)
                self._send(protocol.NS["media"], {"type": "GET_STATUS", "requestId": self._next()}, self._app_link)
            if not receiver["transport_id"] and self.state["media"] is not None:
                self.state["media"], changed = None, True  # no app: nothing plays
        elif namespace == protocol.NS["media"] and kind == "MEDIA_STATUS":
            media = protocol.media_status(payload)
            # An answer for the session we know (or a new one); an empty status of another session is ignored.
            known = (self.state["media"] or {}).get("media_session_id")
            if media["media_session_id"] is not None or known is None or not payload.get("requestId"):
                changed = media != self.state["media"]
                self.state["media"], self.state["media_at"] = media, time.time()
        elif namespace == protocol.NS["multizone"] and kind in ("MULTIZONE_STATUS", "DEVICE_UPDATED", "DEVICE_ADDED",
                                                                "DEVICE_REMOVED"):
            if kind == "MULTIZONE_STATUS":
                members = protocol.multizone_status(payload)
            else:
                members = [item for item in self.state["members"] if item["id"] != (payload.get("device") or {}).get(
                    "deviceId", payload.get("deviceId"))]
                if kind != "DEVICE_REMOVED":
                    members += protocol.multizone_status({"status": {"devices": [payload.get("device") or {}]}})
                members.sort(key=lambda item: item["id"] or "")
            changed = members != self.state["members"]
            self.state["members"] = members
        request = payload.get("requestId")
        if request in self._waiting:
            self._waiting[request][1] = payload
            self._waiting[request][0].set()
        if changed:
            self.notify(dict(self.state))

    # ---- sending ------------------------------------------------------------------------------------------

    def _next(self):
        with self._send_lock:
            self._request += 1
            return self._request

    def _send(self, namespace, payload, destination=protocol.RECEIVER):
        with self._send_lock:
            if self._sock is None:
                raise DriverError("unreachable", "the Cast link is down")
            try:
                self._sock.settimeout(SOCKET_TIMEOUT)  # read_shared left it without one
                self._sock.sendall(protocol.frame(namespace, payload, destination))
            except (OSError, ssl.SSLError):
                raise DriverError("unreachable", "the Cast link broke")

    def ask(self, namespace, payload, destination=protocol.RECEIVER, seconds=ANSWER_SECONDS):
        """Sends one request and waits for its answer (the device's status after it); raises DriverError."""
        if not self._connected.is_set() and not self._connected.wait(seconds):
            raise DriverError(self.error or "unreachable", "the Cast device is not connected")
        request = self._next()
        waiting = self._waiting[request] = [threading.Event(), None]
        try:
            self._send(namespace, dict(payload, requestId=request), destination)
            if not waiting[0].wait(seconds) or waiting[1] is None:
                raise DriverError("timeout", "the Cast device did not answer %s" % payload.get("type"))
            answer = waiting[1]
        finally:
            self._waiting.pop(request, None)
        if answer.get("type") in ("LAUNCH_ERROR", "INVALID_REQUEST", "LOAD_FAILED", "LOAD_CANCELLED", "INVALID_PLAYER_STATE"):
            raise DriverError("unsupported" if answer.get("type") != "LOAD_FAILED" else "protocol_error",
                              "the Cast device refused: %s" % (answer.get("reason") or answer.get("type")))
        return answer

    # ---- commands -----------------------------------------------------------------------------------------

    def set_volume(self, level=None, muted=None):
        volume = {}
        if level is not None:
            volume["level"] = round(max(0, min(100, level)) / 100, 3)
        if muted is not None:
            volume["muted"] = bool(muted)
        self.ask(protocol.NS["receiver"], {"type": "SET_VOLUME", "volume": volume})

    def send_volume(self, level):
        """A live volume value (a slider being dragged): sent at once, not waited for."""
        self._send(protocol.NS["receiver"], {"type": "SET_VOLUME", "requestId": self._next(),
                                             "volume": {"level": round(max(0, min(100, level)) / 100, 3)}})

    def stop_app(self):
        session = (self.state["receiver"] or {}).get("session_id")
        if session:
            self.ask(protocol.NS["receiver"], {"type": "STOP", "sessionId": session})

    def launch(self, app_id):
        """Starts an app (waking a TV from standby) and waits until its media link is open."""
        if (self.state["receiver"] or {}).get("app_id") != app_id:
            self.ask(protocol.NS["receiver"], {"type": "LAUNCH", "appId": app_id}, seconds=LAUNCH_SECONDS)
        end = time.time() + LAUNCH_SECONDS
        while time.time() < end:
            receiver = self.state["receiver"] or {}
            if receiver.get("app_id") == app_id and receiver.get("transport_id") and self._app_link == receiver["transport_id"]:
                return receiver["transport_id"]
            time.sleep(0.1)
        raise DriverError("timeout", "the Cast app did not start")

    def wake(self, app_id):
        """Starts an idle app (the Backdrop) to wake a TV from standby: done when the receiver answers (an idle
        app opens no media link, unlike launch)."""
        self.ask(protocol.NS["receiver"], {"type": "LAUNCH", "appId": app_id}, seconds=LAUNCH_SECONDS)

    def media(self, kind, **fields):
        """PLAY, PAUSE, STOP, SEEK, QUEUE_NEXT, QUEUE_PREV for the session that plays now. While the link is being
        opened again (it broke, the device still plays) it is waited for, not answered "nothing plays"."""
        end = time.time() + ANSWER_SECONDS
        while True:
            session, link = (self.state["media"] or {}).get("media_session_id"), self._app_link
            if link and session is not None:
                break
            if time.time() > end or not (self.state["receiver"] or {}).get("media"):
                raise DriverError("unsupported", "nothing plays on the Cast device")
            time.sleep(0.1)
        self.ask(protocol.NS["media"], dict(fields, type=kind, mediaSessionId=session), link)

    def load(self, url, title=None, image=None):
        """Plays a URL (a stream or a file) with the Default Media Receiver, with its title and picture."""
        transport = self.launch(protocol.DEFAULT_RECEIVER)
        self.ask(protocol.NS["media"], protocol.load_request(url, title, image=image), transport, seconds=LAUNCH_SECONDS)

    def set_member_volume(self, member_id, level=None, muted=None):
        volume = {}
        if level is not None:
            volume["level"] = round(max(0, min(100, level)) / 100, 3)
        if muted is not None:
            volume["muted"] = bool(muted)
        self.ask(protocol.NS["multizone"], {"type": "SET_DEVICE_VOLUME", "deviceId": member_id, "volume": volume})


def find(seconds=3):
    """The Cast devices on the network (not the Android TVs: their own driver has them)."""
    from drivers._core import mdns
    records = mdns.ask([protocol.SERVICE, protocol.SERVICE_TV_REMOTE], seconds)
    by_ip = {}
    for record in records:
        by_ip.setdefault(record[0], []).append(record)
    found = []
    for machine in by_ip.values():
        devices, tv = protocol.from_mdns(machine)
        found += [] if tv else devices
    return found
