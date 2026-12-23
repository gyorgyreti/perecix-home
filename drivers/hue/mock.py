"""A simulated Philips Hue Bridge.

MockHueDevice is the bridge in memory: it answers the real CLIP v2 requests (pairing with the link button, every
resource of the fixture, PUT on a light, a room, a scene, a sensor...) with an HTTP status and the JSON body, and
sends every change (also one made by another app or at a device: `change`, `simulate`) as an event stream line, as
the bridge does it. MockHueConnection has HueConnection's fields and methods (resources, error, put, send_live), so the
driver runs on it unchanged, without a thread; MockHueBridge is a local HTTPS server around the same bridge (the
event stream too), for the tests of the real link (connection.py).
"""

import copy
import json
import threading
import time
import uuid
from pathlib import Path

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice
from drivers.hue import protocol

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "bridge.json").read_text(encoding="utf-8"))
EVENTS = "/eventstream/clip/v2"
UNAUTHORISED = (403, {"errors": [{"description": "unauthorized user"}], "data": []})


SIMULATIONS = [
    ("link_button", "A bridge gombjának megnyomása", "Press the bridge's button"),
    ("motion", "Mozgás az érzékelő előtt (be/ki)", "Motion at the sensor (on/off)"),
    ("warmer", "Melegebb lett (+1 °C)", "It got warmer (+1 °C)"),
    ("darker", "Besötétedett / kivilágosodott", "It got dark / light"),
    ("button:1:short_release", "Kapcsoló: 1. gomb rövid nyomása", "Switch: button 1 short press"),
    ("button:4:long_press", "Kapcsoló: 4. gomb hosszú nyomása", "Switch: button 4 long press"),
    ("rotate", "Tekerő elforgatása", "Dial turned"),
    ("door", "Ajtó kinyílik / becsukódik", "Door opens / closes"),
    ("tamper", "Szabotázs a nyitásérzékelőn (be/ki)", "Contact sensor tampered (on/off)"),
    ("battery", "A kapcsoló eleme lemerül / új elem", "The switch's battery runs low / a new one"),
    ("zigbee", "Egy lámpa áramtalanítva (Zigbee kiesik / visszajön)", "A lamp loses power (Zigbee drops / is back)"),
    ("app_scene", "A Hue appban egy jelenet indul (Olvasás)", "A scene is recalled in the Hue app (Reading)"),
    ("entertainment", "Entertainment terület indul / leáll", "Entertainment area starts / stops"),
    ("motion_aware", "MotionAware: mozgás a lámpák között (be/ki)", "MotionAware: motion among the lights (on/off)"),
]


class MockHueDevice(MockDevice):
    def __init__(self, fixture=None, link_pressed=True, username=None):
        super().__init__()
        data = copy.deepcopy(fixture or FIXTURE)
        self.resources = {item["id"]: item for item in
                          data["lights"] + data["devices"] + [data["bridge"]] + data.get("resources", [])}
        self.bridge, self.config = data["bridge"], data["config"]
        self.link_pressed = link_pressed      # the bridge's button was pressed in the last 30 s
        self.username = username or uuid.uuid4().hex + uuid.uuid4().hex[:8]  # the application key it gives
        self.lock = threading.RLock()
        self.streams = []                     # one callback per open event stream: stream(line)
        self.puts = []                        # (resource id, body) of every PUT, the light ones and all others

    lights = property(lambda self: self._of("light"))
    devices = property(lambda self: self._of("device"))

    def _of(self, kind):
        return {key: item for key, item in self.resources.items() if item.get("type") == kind}

    def _first(self, kind, **match):
        return next(item for item in self.resources.values() if item.get("type") == kind
                    and all(item.get(key) == value for key, value in match.items()))

    @classmethod
    def for_record(cls, record):
        """A stored bridge: it still knows the application key it gave (the record's key)."""
        return cls(username=record.get("key") or None)

    def record_fields(self):
        return {"key": self.username}  # what pairing stored: the application key the bridge gave

    def register(self):
        """What connection.register(ip) answers: ("ok", application key) after the button, else ("press_button", None)."""
        if not self.link_pressed:
            return "press_button", None
        return "ok", self.username

    # ---- the Szimuláció panel: what happens at the bridge's devices -----------------------------------------

    def simulations(self):
        return [{"id": key, "label": {"hu": hu, "en": en}} for key, hu, en in SIMULATIONS]

    def simulate(self, action):
        with self.lock:
            if action == "link_button":
                self.link_pressed = True
            elif action == "motion":
                motion = self._first("motion")
                now = not motion["motion"]["motion"]
                self.update(motion, {"motion": {"motion": now, "motion_valid": True, "motion_report": {"changed": _now(), "motion": now}}})
                room = self._first("grouped_motion")  # the room's motion follows its sensor's
                if room:
                    self.update(room, {"motion": {"motion": now, "motion_valid": True, "motion_report": {"changed": _now(), "motion": now}}})
            elif action == "motion_aware":
                for kind in ("convenience_area_motion", "security_area_motion"):
                    area = self._first(kind)
                    if area:
                        now = not area["motion"]["motion"]
                        self.update(area, {"motion": {"motion": now, "motion_valid": True,
                                                      "motion_report": {"changed": _now(), "motion": now}}})
            elif action == "warmer":
                sensor = self._first("temperature")
                value = round(sensor["temperature"]["temperature"] + 1, 1)
                self.update(sensor, {"temperature": {"temperature": value, "temperature_valid": True,
                                                     "temperature_report": {"changed": _now(), "temperature": value}}})
            elif action == "darker":
                sensor = self._first("light_level")
                level = 1 if sensor["light"]["light_level"] > 1 else 20793
                self.update(sensor, {"light": {"light_level": level, "light_level_valid": True}})
            elif action.startswith("button:"):
                _, number, event = action.split(":")
                button = next(item for item in self._of("button").values() if item["id_v1"] == "/sensors/8"
                              and item["metadata"]["control_id"] == int(number))
                self.update(button, {"button": {"button_report": {"updated": _now(), "event": event}, "last_event": event}})
            elif action == "rotate":
                dial = self._first("relative_rotary")
                self.update(dial, {"relative_rotary": {"rotary_report": {"updated": _now(), "action": "start", "rotation": {
                    "direction": "counter_clock_wise", "steps": 60, "duration": 400}}}})
            elif action == "door":
                contact = self._first("contact")
                state = "no_contact" if contact["contact_report"]["state"] == "contact" else "contact"
                self.update(contact, {"contact_report": {"changed": _now(), "state": state}})
            elif action == "tamper":
                tamper = self._first("tamper")
                state = "not_tampered" if tamper["tamper_reports"][0]["state"] == "tampered" else "tampered"
                self.update(tamper, {"tamper_reports": [{"changed": _now(), "source": "battery_door", "state": state}]})
            elif action == "battery":
                power = self.resources[next(service["rid"] for device in self._of("device").values()
                                            if device["product_data"]["model_id"] == "RWL022"
                                            for service in device["services"] if service["rtype"] == "device_power")]
                low = power["power_state"]["battery_state"] == "normal"
                self.update(power, {"power_state": {"battery_state": "low" if low else "normal", "battery_level": 8 if low else 100}})
            elif action == "zigbee":
                light = self.resources[FIXTURE["lights"][3]["id"]]
                link = next(item for item in self._of("zigbee_connectivity").values() if item["owner"]["rid"] == light["owner"]["rid"])
                self.update(link, {"status": "disconnected" if link["status"] == "connected" else "connected"})
            elif action == "app_scene":
                self.change(self._first("scene", id_v1="/scenes/aBcDeFgH1")["id"], {"recall": {"action": "active"}}, kind="scene")
            elif action == "entertainment":
                area = self._first("entertainment_configuration")
                self.update(area, {"status": "inactive" if area["status"] == "active" else "active"})
            else:
                return super().simulate(action)

    # ---- the CLIP v2 API ------------------------------------------------------------------------------------

    def respond(self, request):
        """("http", method, path, body, application key) -> (HTTP status, JSON body), as the bridge answers."""
        _, method, path, body, key = request
        parts = path.strip("/").split("/")
        if method == "POST":
            if path != "/api" or not isinstance(body, dict) or "devicetype" not in body:
                return 404, {}
            if not self.link_pressed:
                return 200, [{"error": {"type": protocol.LINK_BUTTON_NOT_PRESSED, "address": "",
                                        "description": "link button not pressed"}}]
            return 200, [{"success": {"username": self.username, "clientkey": "0" * 32}}]
        if path == EVENTS or parts[:3] == ["clip", "v2", "resource"]:
            if key != self.username:
                return UNAUTHORISED
        if method == "GET" and path == EVENTS:
            return 200, None
        if method == "GET" and parts[:3] == ["clip", "v2", "resource"] and len(parts) in (3, 4, 5):
            with self.lock:
                items = [item for item in self.resources.values() if len(parts) == 3 or item["type"] == parts[3]]
                if len(parts) == 5:
                    items = [item for item in items if item["id"] == parts[4]]
                items = copy.deepcopy(items)
            if not items and len(parts) == 5:
                return 404, {"errors": [{"description": "not found"}], "data": []}
            return 200, {"errors": [], "data": [{key: value for key, value in item.items() if not key.startswith("_")}
                                                 for item in items]}
        if method == "PUT" and parts[:3] == ["clip", "v2", "resource"] and len(parts) == 5:
            with self.lock:
                found = self.resources.get(parts[4])
            if found is None or found["type"] != parts[3]:
                return 404, {"errors": [{"description": "not found"}], "data": []}
            self.puts.append((parts[4], copy.deepcopy(body)))
            self.change(parts[4], body or {}, kind=parts[3])
            return 200, {"errors": [], "data": [{"rid": parts[4], "rtype": parts[3]}]}
        return 404, {}

    def change(self, resource_id, body, kind=None):
        """A PUT, or the same change made by another app (the Hue app, a switch): applied the way the bridge does it
        (a room's change goes to its lights, a scene's recall sets its lights), then sent on the event stream."""
        with self.lock:
            resource = self.resources[resource_id]
            kind = kind or resource["type"]
            if kind == "light":
                self._light(resource, body)
            elif kind == "grouped_light":
                group = next(item for item in self.resources.values() if item["id"] == resource["owner"]["rid"])
                for light in protocol.group_lights(self.resources, group):
                    self._light(light, {part: body[part] for part in ("on", "dimming", "color", "color_temperature")
                                        if part in body and part in light}, groups=False)
                self._groups()
            elif kind == "scene":
                self._recall(resource, (body.get("recall") or {}).get("action"))
            elif kind == "smart_scene":
                action = (body.get("recall") or {}).get("action")
                self.update(resource, {"state": "active" if action == "activate" else "inactive"})
                if action == "activate":
                    group = self.resources[resource["group"]["rid"]]
                    for light in protocol.group_lights(self.resources, group):
                        self._light(light, {"on": {"on": True}, "dimming": {"brightness": 100.0}}, groups=False)
                    self._groups()
            elif "enabled" in body:
                self.update(resource, {"enabled": bool(body["enabled"])})
            # identify and alert: the light blinks, nothing to tell

    def _light(self, light, body, groups=True):
        update = {}
        for part in ("on", "dimming", "color", "color_temperature"):
            if part in body and part in light:
                update[part] = copy.deepcopy(body[part])
        if "color" in update and "color_temperature" in light:
            update["color_temperature"] = {"mirek": None, "mirek_valid": False}
        if "color_temperature" in body and "color_temperature" in light:
            update.setdefault("color_temperature", {})["mirek_valid"] = True
        effect = ((body.get("effects_v2") or {}).get("action") or {})
        if effect and "effects_v2" in light:
            status = {"effect": effect.get("effect", "no_effect")}
            if "parameters" in effect:
                status["parameters"] = effect["parameters"]
            update["effects_v2"] = {"status": status}
        if "effects" in body and "effects" in light:
            update["effects"] = {"status": body["effects"].get("effect", "no_effect")}
        if "timed_effects" in body and "timed_effects" in light:
            update["timed_effects"] = {"effect": body["timed_effects"].get("effect", "no_effect")}
        if isinstance(body.get("gradient"), dict) and "gradient" in light:  # its points (and mode) as sent
            gradient = dict(light["gradient"])
            if isinstance(body["gradient"].get("points"), list):
                gradient["points"] = copy.deepcopy(body["gradient"]["points"][:gradient.get("points_capable", 5)])
            if body["gradient"].get("mode") in gradient.get("mode_values", []):
                gradient["mode"] = body["gradient"]["mode"]
            update["gradient"] = gradient
        if update:
            self.update(light, update)
        if groups:
            self._groups()

    def _groups(self):
        """The rooms' and zones' grouped lights follow their lights: on if any is, the average brightness."""
        for group in [item for item in self.resources.values() if item["type"] in ("room", "zone")]:
            grouped = self.resources.get(next((service["rid"] for service in group.get("services") or []
                                               if service["rtype"] == "grouped_light"), ""))
            members = protocol.group_lights(self.resources, group)
            if not grouped or not members:
                continue
            shining = [light for light in members if light["on"]["on"]]
            brightness = round(sum((light.get("dimming") or {}).get("brightness", 100) for light in shining) / len(shining), 1) if shining else 0.0
            if grouped["on"]["on"] != bool(shining) or grouped["dimming"]["brightness"] != brightness:
                self.update(grouped, {"on": {"on": bool(shining)}, "dimming": {"brightness": brightness}})

    def _recall(self, scene, action):
        for step in scene.get("actions") or []:
            light = self.resources.get(step["target"]["rid"])
            if light:
                self._light(light, step["action"], groups=False)
        self._groups()
        for other in self._of("scene").values():
            if other["group"]["rid"] == scene["group"]["rid"]:
                active = ("dynamic_palette" if action == "dynamic_palette" else "static") if other is scene else "inactive"
                if other["status"]["active"] != active:
                    self.update(other, {"status": {"active": active}})

    def update(self, resource, change):
        """A resource's parts changed: merged in and sent on the event stream."""
        with self.lock:
            protocol.merge(resource, copy.deepcopy(change))
            item = {"id": resource["id"], "type": resource["type"], **copy.deepcopy(change)}
            if resource.get("id_v1"):
                item["id_v1"] = resource["id_v1"]
            if resource.get("owner"):
                item["owner"] = resource["owner"]
            line = "data: " + json.dumps([{"creationtime": _now(), "id": str(uuid.uuid4()), "type": "update", "data": [item]}])
            streams = list(self.streams)
        for stream in streams:
            stream(line)


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class MockHueConnection(MockConnection):
    """Drop-in for HueConnection: reads every resource once, then follows the bridge's events (in the same thread)."""

    def __init__(self, record, device=None, **behaviour):
        super().__init__(device or MockHueDevice(), **behaviour)
        self.ip, self.key = record.get("ip"), record.get("key") or ""
        self.resources = {}
        self.error = None
        self._loaded = False
        self._listening = False

    lights = property(lambda self: {key: item for key, item in self.resources.items() if item.get("type") == "light"})
    devices = property(lambda self: {key: item for key, item in self.resources.items() if item.get("type") == "device"})

    def _http(self, method, path, body=None):
        return self.request(("http", method, path, copy.deepcopy(body), self.key))

    def _load(self):
        try:
            status, answer = self._http("GET", "/clip/v2/resource")
            if status == 403:
                raise DriverError("not_paired", "the bridge no longer knows this application key")
        except DriverError as error:
            self.error, self._loaded = error.code, False
            return
        self.resources = {item["id"]: item for item in answer.get("data") or []}
        self.error, self._loaded = None, True
        if not self._listening:
            self._listening = True
            self.device.streams.append(self._event)

    def connect(self):
        # Like the real link it never raises: a bridge it cannot read is reported by `error` and `available`.
        try:
            super().connect()
        except DriverError as error:
            self.error = error.code
            return
        if not self._loaded:
            self._load()

    def close(self):
        super().close()
        self._loaded = False
        if self._listening:
            self._listening = False
            if self._event in self.device.streams:
                self.device.streams.remove(self._event)

    @property
    def available(self):
        if self.offline:
            return False
        if not self._loaded:
            self.connect()  # back after a drop: read afresh, as the real link does
        return self._loaded

    def wait_ready(self, seconds):
        return self.available

    def _event(self, line):
        if protocol.apply(self.resources, protocol.events(line)):
            self.notify(self.snapshot())

    def snapshot(self):
        return {"resources": copy.deepcopy(self.resources)}

    def put(self, kind, resource_id, body):
        status, answer = self._http("PUT", "/clip/v2/resource/%s/%s" % (kind, resource_id), body)
        if status == 403:
            raise DriverError("not_paired", "the bridge no longer knows this application key")
        if status == 404:
            raise DriverError("unsupported", "the bridge has no %s %s (any more)" % (kind, resource_id))
        if status != 200:
            errors = (answer or {}).get("errors") if isinstance(answer, dict) else None
            raise DriverError("invalid_value" if status == 400 else "protocol_error", str(errors or status))

    def set_light(self, light_id, body):
        self.put("light", light_id, body)

    def send_live(self, resource_id, body, kind="light"):
        try:
            self.put(kind, resource_id, body)
        except DriverError:
            pass


class MockHueBridge:
    """A MockHueDevice on a local port (HTTPS, a self-signed certificate, the event stream), for the real link."""

    def __init__(self, device=None, **options):
        import queue
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        from drivers._core.tlsmock import server_context

        self.device = device or MockHueDevice(**options)
        self.closed = False
        mock = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _answer(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _ask(self, method):
                length = int(self.headers.get("Content-Length", "0"))
                try:
                    body = json.loads(self.rfile.read(length) or b"null") if length else None
                except ValueError:
                    body = None
                return mock.device.respond(("http", method, self.path, body, self.headers.get("hue-application-key")))

            def do_POST(self):
                self._answer(*self._ask("POST"))

            def do_PUT(self):
                self._answer(*self._ask("PUT"))

            def do_GET(self):
                code, body = self._ask("GET")
                if self.path == EVENTS and code == 200:
                    return self._stream()
                self._answer(code, body)

            def _stream(self):
                feed = queue.Queue()
                listener = lambda line: feed.put((line + "\n\n").encode())  # noqa: E731
                with mock.device.lock:
                    mock.device.streams.append(listener)  # before the answer: a change after it is not missed
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    self.wfile.write(b": hi\n\n")
                    self.wfile.flush()
                    while not mock.closed:
                        try:
                            data = feed.get(timeout=1)
                        except queue.Empty:
                            continue
                        self.wfile.write(data)
                        self.wfile.flush()
                except OSError:
                    pass
                finally:
                    with mock.device.lock:
                        if listener in mock.device.streams:
                            mock.device.streams.remove(listener)
                    self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.socket = server_context().wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    username = property(lambda self: self.device.username)
    lights = property(lambda self: self.device.lights)
    puts = property(lambda self: self.device.puts)
    link_pressed = property(lambda self: self.device.link_pressed,
                            lambda self, value: setattr(self.device, "link_pressed", value))

    @property
    def address(self):
        """What the driver's link takes as the bridge's "ip"."""
        return "127.0.0.1:%d" % self.port

    def change(self, resource_id, body):
        self.device.change(resource_id, body)

    def close(self):
        self.closed = True
        self.server.shutdown()
        self.server.server_close()
