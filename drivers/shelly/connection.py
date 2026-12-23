"""Shelly: the links. Gen2/Gen3/Gen4 HTTP: one JSON-RPC call per request (POST /rpc), signed with the device's
password when it has one (digest, SHA-256: the challenge of a 401 is answered once, then its nonce is reused while
the device takes it). Push: a WebSocket to /rpc that the device sends its changes and button presses on
(NotifyStatus, NotifyFullStatus, NotifyEvent); it reconnects by itself, and the HTTP reads stay the fallback.
Gen1: HTTP GET (/shelly, /status, /settings, /relay/N…), HTTP Basic with the password.

The controller's own listeners: CoiotListener hears the Gen1 devices' CoIoT multicast (a device that changed or woke
up), OutboundServer takes the WebSocket a battery (sleeping) Gen2+ device opens to it when it wakes up.
"""

import base64
import json
import secrets
import socket
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.shelly import protocol

TIMEOUT = 4
SLOW_CALLS = {"AddOn.Update": 25, "BluTrv.UpdateFirmware": 25}  # answered only once the update has started
PUSH_RETRY = (5, 15, 60)  # seconds before reconnecting the push link (the last one repeats)


class ShellyConnection(Connection):
    def __init__(self, ip, timeout=TIMEOUT, port=None, password=None):
        super().__init__()
        self.ip = ip if port is None else "%s:%d" % (ip, port)
        self.timeout = timeout
        self.password = password or None
        self._available = False
        self._id = 0
        self._challenge = None
        self._push = None          # the push thread, once started
        self._closed = False
        self.pushing = False       # the WebSocket is up now
        self.push_address = None   # where the WebSocket is when not on the HTTP port (a test's mock)

    def connect(self):
        self.rpc("Shelly.GetDeviceInfo")

    def close(self):
        self._available = False
        self._closed = True

    @property
    def available(self):
        return self._available

    # ---- HTTP ---------------------------------------------------------------------------------------------

    def _post(self, body):
        request = urllib.request.Request("http://%s/rpc" % self.ip, data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=SLOW_CALLS.get(body.get("method"), self.timeout)) as response:
                return 200, json.load(response), None
        except urllib.error.HTTPError as error:
            try:
                answer = json.loads(error.read() or b"{}")
            except ValueError:
                answer = {}
            return error.code, answer, error.headers.get("WWW-Authenticate")

    def rpc(self, method, params=None):
        """One call -> its result. DriverError: unreachable / auth_failed / protocol_error / invalid_value."""
        for attempt in range(2):
            self._id += 1
            body = protocol.request(method, params, self._id)
            if self.password and self._challenge:
                body["auth"] = protocol.digest_auth(self._challenge, self.password, secrets.token_hex(8))
            try:
                code, answer, header = self._post(body)
            except (urllib.error.URLError, OSError) as error:
                self._available = False
                raise DriverError("unreachable", str(error))
            except ValueError as error:
                raise DriverError("protocol_error", "not JSON: %s" % error)
            unauthorized = code == 401 or (isinstance(answer, dict) and (answer.get("error") or {}).get("code") == 401)
            if unauthorized:
                challenge = protocol.challenge_from(header, answer)
                if self.password and challenge and attempt == 0:
                    self._challenge = challenge  # a new nonce: answered once more
                    continue
                self._available = True  # it answers: only the password is missing or wrong
                raise DriverError("auth_failed", "the device asks for a password" if not self.password else "wrong password")
            if code != 200:
                raise DriverError("protocol_error", "HTTP %s from %s" % (code, method))
            self._available = True
            return protocol.result_of(answer, method)
        raise DriverError("auth_failed", "wrong password")

    def device_info(self):
        return self.rpc("Shelly.GetDeviceInfo")

    def status(self):
        return self.rpc("Shelly.GetStatus")

    def config(self):
        return self.rpc("Shelly.GetConfig")

    def set_switch(self, switch_id, on):
        return self.rpc("Switch.Set", {"id": switch_id, "on": bool(on)})

    def ap_clients(self):
        """A Range Extender's clients: [{"mac", "ip", "mport", …}] (a client is reached at this device's ip:mport)."""
        clients = self.rpc("WiFi.ListAPClients").get("ap_clients")
        return clients if isinstance(clients, list) else []

    def set_outbound(self, server):
        """A battery device is told to open a WebSocket to `server` whenever it wakes up (Ws.SetConfig)."""
        return self.rpc("Ws.SetConfig", {"config": {"enable": True, "server": server, "ssl_ca": "*"}})

    # ---- Gen1 (HTTP GET) ----------------------------------------------------------------------------------

    def get(self, path, params=None):
        """A Gen1 HTTP GET -> its JSON. DriverError: unreachable / auth_failed / protocol_error."""
        url = "http://%s%s" % (self.ip, path) + ("?" + urllib.parse.urlencode(params) if params else "")
        request = urllib.request.Request(url)
        if self.password:
            token = base64.b64encode(("admin:%s" % self.password).encode("utf-8")).decode("ascii")
            request.add_header("Authorization", "Basic " + token)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                self._available = True
                return json.load(response)
        except urllib.error.HTTPError as error:
            self._available = True
            if error.code == 401:
                raise DriverError("auth_failed", "the device asks for a password" if not self.password else "wrong password")
            raise DriverError("protocol_error", "HTTP %s from %s" % (error.code, path))
        except (urllib.error.URLError, OSError) as error:
            self._available = False
            raise DriverError("unreachable", str(error))
        except ValueError as error:
            raise DriverError("protocol_error", "not JSON: %s" % error)

    # ---- push (WebSocket) ---------------------------------------------------------------------------------

    def start_push(self, source):
        """Listens to the device's changes on a thread of its own: each one is told to the listeners as
        {"status": {...}} (what changed) or {"events": [(component, event, ts)]}. `source`: our name to the device."""
        if self._push is None:
            self._push = threading.Thread(target=self._push_loop, args=(source,), daemon=True, name="shelly-push")
            self._push.start()

    def _push_loop(self, source):
        tries = 0
        while not self._closed:
            try:
                self._listen(source)
                tries = 0
            except Exception:  # the device went away, a network error, a refused password: try again later
                pass
            self.pushing = False
            if self._closed:
                return
            time.sleep(PUSH_RETRY[min(tries, len(PUSH_RETRY) - 1)])
            tries += 1

    def _listen(self, source):
        from websockets.sync.client import connect
        with connect("ws://%s/rpc" % (self.push_address or self.ip), open_timeout=self.timeout, close_timeout=1) as socket:
            # A request with our `src` subscribes this socket to the device's notifications (a protected device
            # only after a signed one: GetStatus needs the password, so it proves it).
            hello = {"id": 1, "src": source, "method": "Shelly.GetStatus"}
            socket.send(json.dumps(hello))
            while not self._closed:
                message = json.loads(socket.recv())
                if message.get("id") == 1 and "error" in message:
                    challenge = protocol.challenge_from(body=message)
                    if not (self.password and challenge):
                        raise DriverError("auth_failed", "the push link needs the password")
                    socket.send(json.dumps(dict(hello, id=2, auth=protocol.digest_auth(challenge, self.password,
                                                                                       secrets.token_hex(8)))))
                    continue
                if message.get("id") == 2 and "error" in message:
                    raise DriverError("auth_failed", "wrong password")
                if message.get("id") in (1, 2):
                    self.pushing = True
                    continue
                method, params = message.get("method"), message.get("params") or {}
                if method in ("NotifyStatus", "NotifyFullStatus"):
                    self.notify({"status": params})
                elif method == "NotifyEvent":
                    events = protocol.events_from(params)
                    if events:
                        self.notify({"events": events})


class CoiotListener:
    """The Gen1 devices' CoIoT multicast (224.0.1.187:5683): on_packet(sender ip, packet bytes) for each one, on a
    thread of its own. A device sends one when something changed and every few seconds (a sleeping one when it wakes)."""

    def __init__(self, on_packet, log=print):
        self.on_packet, self.log = on_packet, log
        self._socket = None

    def start(self):
        from drivers.shelly import protocol
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            sock.bind(("", protocol.COIOT_PORT))
            group = struct.pack("4sl", socket.inet_aton(protocol.COIOT_GROUP), socket.INADDR_ANY)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, group)
        except OSError as error:
            self.log("shelly: CoIoT not heard (%s): Gen1 devices are read every few seconds instead" % error)
            return False
        self._socket = sock
        threading.Thread(target=self._loop, daemon=True, name="shelly-coiot").start()
        return True

    def _loop(self):
        while self._socket is not None:
            try:
                packet, (ip, _) = self._socket.recvfrom(4096)
            except OSError:
                return
            try:
                self.on_packet(ip, packet)
            except Exception as error:  # one bad packet never stops the listener
                self.log("shelly: CoIoT packet from %s not understood (%s)" % (ip, error))

    def close(self):
        sock, self._socket = self._socket, None
        if sock is not None:
            sock.close()


class OutboundServer:
    """The WebSocket a battery (sleeping) Gen2+ device opens to the controller when it wakes up (Ws.SetConfig server
    ws://<controller>:<port>/shelly): on_message(src, method, params) for each notification it sends."""

    PATH = "/shelly"

    def __init__(self, port, on_message, log=print):
        self.port, self.on_message, self.log = port, on_message, log
        self._server = None

    def start(self):
        try:
            from websockets.sync.server import serve
            self._server = serve(self._handle, "0.0.0.0", self.port)
        except Exception as error:  # the port is taken, websockets is missing
            self.log("shelly: the battery devices' link cannot be opened on port %s (%s)" % (self.port, error))
            return False
        threading.Thread(target=self._server.serve_forever, daemon=True, name="shelly-outbound").start()
        return True

    def _handle(self, socket_):
        try:
            for raw in socket_:
                message = json.loads(raw)
                if isinstance(message, dict) and isinstance(message.get("src"), str) and isinstance(message.get("method"), str):
                    self.on_message(message["src"], message["method"], message.get("params") or {})
        except Exception:  # the device went back to sleep, or sent something else
            return

    def close(self):
        if self._server is not None:
            self._server.shutdown()
            self._server = None


def local_address(peer):
    """This machine's address as seen from `peer` (the interface a packet to it would leave on)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((peer.split(":")[0], 80))
        return probe.getsockname()[0]
