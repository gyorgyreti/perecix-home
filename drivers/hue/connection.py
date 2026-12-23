"""Philips Hue Bridge: the HTTPS link (see protocol.py for the messages).

The bridge's certificate is its own (signed by Signify for its bridge id), not a public one: it is not checked
against a CA, the application key is what the bridge trusts. The link reads every resource once (lights, devices,
rooms, scenes, sensors...: GET /clip/v2/resource), then keeps
the event stream open: the bridge pushes each change (also one made with the Hue app or a switch), so nothing is
polled. A dropped stream is opened again, the lights read afresh then (backing off up to 30 s).
"""

import http.client
import json
import socket
import ssl
import threading
import time

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers._core.sockets import hang_up
from drivers.hue import protocol

TIMEOUT = 6
STREAM_SILENCE = 90  # the bridge sends a comment now and then; nothing for this long = a dead stream


def split_address(ip):
    """"192.168.1.10" or "127.0.0.1:40123" (a simulated bridge) -> (host, port)."""
    host, _, port = (ip or "").rpartition(":") if (ip or "").count(":") == 1 else (ip, "", "")
    return (host or ip), int(port) if port.isdigit() else 443


def _context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def request(ip, method, path, body=None, key=None, timeout=TIMEOUT):
    """One HTTPS request -> (status, JSON answer). Raises DriverError("unreachable") when the bridge does not answer."""
    host, port = split_address(ip)
    link = http.client.HTTPSConnection(host, port, timeout=timeout, context=_context())
    headers = {"Content-Type": "application/json"}
    if key:
        headers["hue-application-key"] = key
    try:
        link.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        answer = link.getresponse()
        data = answer.read()
        return answer.status, json.loads(data or b"null")
    except (OSError, ssl.SSLError, http.client.HTTPException) as error:
        raise DriverError("unreachable", "the Hue Bridge at %s did not answer (%s)" % (ip, error))
    except ValueError:
        raise DriverError("protocol_error", "the Hue Bridge answered something unexpected")
    finally:
        link.close()


def register(ip):
    """Asks the bridge for an application key -> ("ok", key) | ("press_button", None) | ("error", reason)."""
    status, answer = request(ip, "POST", "/api", {"devicetype": protocol.DEVICE_TYPE, "generateclientkey": True})
    return protocol.pairing_result(answer) if status == 200 else ("error", "HTTP %d" % status)


class HueConnection(Connection):
    """state (what notify() gets): {"resources": {id: resource}}; `lights` and `devices` are views of them."""

    def __init__(self, ip, key, log=print):
        super().__init__()
        self.ip, self.key, self.log = ip, key, log
        self.resources = {}
        self.error = None
        self._ready = threading.Event()
        self._stopped = False
        self._thread = None
        self._stream = None
        self._data_lock = threading.Lock()

    # ---- running ------------------------------------------------------------------------------------------

    def connect(self):
        if self._thread is None:
            self._stopped = False
            self._thread = threading.Thread(target=self._run, daemon=True, name="hue-%s" % self.ip)
            self._thread.start()

    def close(self):
        self._stopped = True
        self._ready.clear()
        hang_up(self._stream)  # its own thread closes it (_listen)

    @property
    def available(self):
        return self._ready.is_set()

    def wait_ready(self, seconds):
        return self._ready.wait(seconds)

    lights = property(lambda self: {key: item for key, item in self.resources.items() if item.get("type") == "light"})
    devices = property(lambda self: {key: item for key, item in self.resources.items() if item.get("type") == "device"})

    def _load(self):
        status, answer = request(self.ip, "GET", "/clip/v2/resource", key=self.key)
        if status == 403:
            raise DriverError("not_paired", "the bridge no longer knows this application key")
        if status != 200 or not isinstance(answer, dict):
            raise DriverError("protocol_error", "HTTP %d for the resources" % status)
        loaded = {item["id"]: item for item in answer.get("data") or [] if isinstance(item, dict) and "id" in item}
        with self._data_lock:
            self.resources = loaded

    def _run(self):
        delay = 2
        while not self._stopped:
            try:
                self._listen(opened=self._loaded)
            except DriverError as error:
                self.error = error.code
            except (OSError, ssl.SSLError, http.client.HTTPException):
                self.error = "unreachable"
            was = self._ready.is_set()
            self._ready.clear()
            if was:
                delay = 2  # it was there: tried again soon
                self.notify(self.snapshot())  # it went away: the driver reports it offline
            if self._stopped:
                return
            time.sleep(delay)
            delay = min(delay * 2, 30)

    def _loaded(self):
        self._load()
        self.error = None
        self._ready.set()
        self.notify(self.snapshot())

    def _listen(self, opened):
        """The event stream, line by line, until it ends or goes silent; `opened()` once it is open."""
        host, port = split_address(self.ip)
        raw = socket.create_connection((host, port), timeout=STREAM_SILENCE)
        stream = _context().wrap_socket(raw)
        self._stream = stream
        try:
            stream.sendall(("GET /eventstream/clip/v2 HTTP/1.1\r\nHost: %s\r\nAccept: text/event-stream\r\n"
                            "hue-application-key: %s\r\nConnection: keep-alive\r\n\r\n" % (host, self.key)).encode())
            reader = stream.makefile("rb")
            status = reader.readline().decode("latin-1")
            if " 200 " not in status:
                raise DriverError("not_paired" if " 403 " in status else "protocol_error", status.strip())
            while reader.readline() not in (b"\r\n", b"\n", b""):
                pass  # the headers
            opened()  # read only now: a change while it was read waits in the stream, none is lost in between
            while not self._stopped:
                line = reader.readline()
                if not line:
                    return
                changed = protocol.events(line.decode("utf-8", "replace").strip())
                if changed and self._apply(changed):
                    self.notify(self.snapshot())
        finally:
            try:
                stream.close()
            except OSError:
                pass
            self._stream = None

    def _apply(self, changed):
        with self._data_lock:
            return protocol.apply(self.resources, changed)

    def snapshot(self):
        with self._data_lock:
            return {"resources": json.loads(json.dumps(self.resources))}

    # ---- commands -----------------------------------------------------------------------------------------

    def put(self, kind, resource_id, body):
        """PUT on one resource (a light, a grouped light, a scene's recall, a sensor's enabled...); the change comes
        back on the event stream (a light's or a sensor's is applied here at once too)."""
        status, answer = request(self.ip, "PUT", "/clip/v2/resource/%s/%s" % (kind, resource_id), body, key=self.key)
        if status == 403:
            raise DriverError("not_paired", "the bridge no longer knows this application key")
        if status == 404:
            raise DriverError("unsupported", "the bridge has no %s %s (any more)" % (kind, resource_id))
        if status != 200:
            errors = (answer or {}).get("errors") if isinstance(answer, dict) else None
            raise DriverError("invalid_value" if status == 400 else "protocol_error", str(errors or status))
        with self._data_lock:
            protocol.applied(self.resources.get(resource_id), body)
        self.notify(self.snapshot())

    def set_light(self, light_id, body):
        self.put("light", light_id, body)

    def send_live(self, resource_id, body, kind="light"):
        """A dragged colour or brightness: sent in the background, not waited for (the newest wins)."""
        threading.Thread(target=lambda: self._quiet(kind, resource_id, body), daemon=True).start()

    def _quiet(self, kind, resource_id, body):
        try:
            self.put(kind, resource_id, body)
        except DriverError:
            pass
