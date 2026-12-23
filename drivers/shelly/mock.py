"""A simulated Shelly Gen2+ device.

MockShellyDevice is the device in memory: it answers the real JSON-RPC calls (Shelly.GetDeviceInfo, GetStatus,
GetConfig, Switch.Set, Cover.*, Light/CCT/RGB/RGBW.Set, Shelly.Reboot, Shelly.Update) as the device's HTTP server
does (an HTTP status and the JSON-RPC body), from fixtures/devices.json (by app; "<app>-cover" is a 2PM in the cover
profile). MockShellyConnection has ShellyConnection's methods, so the driver runs on it unchanged (the editor, the
Check, the controllers' simulated devices). MockShelly is a local HTTP server around the same device, for the tests
of the real HTTP link (connection.py).
"""

import copy
import json
import time
from pathlib import Path

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice
from drivers.shelly import protocol

FOLDER = Path(__file__).parent / "fixtures"
FIXTURE = json.loads((FOLDER / "plus2pm.json").read_text(encoding="utf-8"))
DEVICES = json.loads((FOLDER / "devices.json").read_text(encoding="utf-8"))["devices"]


def _merge(target, update):
    """A SetConfig's partial config merged into the stored one (nested objects merged, the rest replaced)."""
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge(target[key], value)
        else:
            target[key] = value


class MockShellyDevice(MockDevice):
    def __init__(self, device_info=None, status=None, password=False, config=None, kind="Plus2PM"):
        """password: True (the tests' "test-password") or the device's own password; it then signs every call."""
        super().__init__()
        fixture = DEVICES.get(kind) or DEVICES["Plus2PM"]
        self.gen1 = bool(fixture.get("gen1"))
        # A Gen1 device answers HTTP GETs (/shelly, /status, /settings…) instead of JSON-RPC.
        self.shelly = copy.deepcopy(fixture.get("shelly") or {})
        self.settings = copy.deepcopy(fixture.get("settings") or {})
        self.device_info = copy.deepcopy(device_info or fixture.get("device_info") or {
            "id": self.settings.get("device", {}).get("hostname", "shelly-gen1"), "gen": 1, "app": kind})
        self.status = copy.deepcopy(status or fixture["status"])
        self.config = copy.deepcopy(config if config is not None else fixture.get("config") or {})
        self.password = ("test-password" if password is True else password) or None
        if self.password:
            self.device_info["auth_en"] = True
            self.device_info["auth_domain"] = self.device_info["id"]
            self.shelly["auth"] = True
        # A battery device answers only while it is awake: for a while after it is made (as after its button is
        # pressed to add it) and when it wakes up (Szimuláció).
        self.awake_until = time.time() + 120
        self.clients = []      # a Range Extender's clients (WiFi.ListAPClients)
        self.outbound = None   # where it was told to connect when it wakes up (Ws.SetConfig)
        self.nonce = 1764000000
        self.calls = []  # (method, params), for tests
        self.reboots = self.updates = 0
        self.triggered = []  # virtual buttons pressed: (id, event)
        self.emitted = []  # infrared codes sent: raw timings or a saved code's id
        self.effects = copy.deepcopy(fixture.get("effects") or [])  # a LED strip's own lists
        self.palettes = copy.deepcopy(fixture.get("palettes") or [])

    @classmethod
    def for_record(cls, record):
        """The stored model's app (Plus1, Plus2PM, PlusDimmer, Pro3EM…): the device tells it as its own; a record
        with a key is a password-protected device (the key is its password)."""
        made = cls._for_app(record.get("app") or "Plus2PM")
        if record.get("key"):
            made.protect(record["key"])
        return made

    def protect(self, password):
        """The device's password is set (from now on every call but GetDeviceInfo is signed)."""
        self.password = password
        self.device_info["auth_en"] = True
        self.device_info["auth_domain"] = self.device_info["id"]

    @classmethod
    def _for_app(cls, app):
        if app in DEVICES:
            return cls(kind=app)
        # Another model: the family of its typical layout (models.json) answers for it (a dimmer as the Plus
        # Dimmer, an H&T as the Plus H&T…); a relay model has its own relays, each with a meter where it measures.
        models = json.loads((Path(__file__).parent / "models.json").read_text(encoding="utf-8"))
        model = next((item for item in models["models"] if item["match"].get("app") == app), None)
        family = {"cover": "Plus2PM-cover", "dimmer": "PlusDimmer", "rgbw": "PlusRGBWPM", "em3": "Pro3EM", "ht": "PlusHT",
                  "inputs4": "PlusI4"}.get((model or {}).get("uses"))
        if family:
            made = cls(kind=family)
            made.device_info["app"] = app
            return made
        info = copy.deepcopy(FIXTURE["device_info"])
        info["app"] = app
        status = {key: copy.deepcopy(FIXTURE["status"][key]) for key in ("sys", "wifi")}
        for channel in models["templates"].get((model or {}).get("uses"), []):
            for capability in channel["capabilities"]:
                mapping = capability.get("driver") or {}
                if capability["type"] == "switch":
                    status["switch:%d" % mapping.get("id", 0)] = {"id": mapping.get("id", 0), "output": False}
                elif capability["type"] == "power_meter" and mapping.get("component") == "switch":
                    status["switch:%d" % mapping.get("id", 0)].update(apower=0.0, voltage=230.0, current=0.0,
                                                                      aenergy={"total": 0.0}, temperature={"tC": 35.0})
        return cls(device_info=info, status=status, config={})

    def record_fields(self):
        return {"app": self.device_info.get("app"), "channel_names": {}}

    def _answer(self, result=None, error=None):
        return {"id": 1, "src": self.device_info.get("id"), **({"error": error} if error else {"result": result})}

    def challenge(self):
        return {"auth_type": "digest", "nonce": self.nonce, "nc": 1, "realm": self.device_info["id"], "algorithm": "SHA-256"}

    def press(self, input_id, event="single_push"):
        """Someone pressed a push button on the device: it tells it (NotifyEvent)."""
        self.report({"events": [("input:%d" % input_id, event, time.time())]})

    # ---- what a person does at the device (simulated devices' "Szimuláció") ----------------------------

    PRESSES = (("single_push", "rövid nyomás", "short press"), ("double_push", "dupla nyomás", "double press"),
               ("triple_push", "háromszoros nyomás", "triple press"), ("long_push", "hosszú nyomás", "long press"))

    def simulations(self):
        offered = []
        for key in sorted(self.status, key=lambda name: (name.split(":")[0], int(name.split(":")[1]) if ":" in name else 0)):
            kind, _, number = key.partition(":")
            if not number.isdigit():
                continue
            index = int(number)
            if kind == "input" and (self.config.get(key) or {}).get("type") == "button":
                offered += [{"id": "press:%d:%s" % (index, event),
                             "label": {"hu": "%d. bemenet: %s" % (index + 1, hu), "en": "Input %d: %s" % (index + 1, en)}}
                            for event, hu, en in self.PRESSES]
            elif kind == "input" and "state" in self.status[key]:
                offered.append({"id": "flip:%d" % index, "label": {"hu": "%d. bemenet: a kapcsoló átbillentése" % (index + 1),
                                                                   "en": "Input %d: flip the switch" % (index + 1)}})
            elif kind == "switch":
                offered.append({"id": "toggle:%d" % index, "label": {"hu": "%d. relé: kapcsolás a fali kapcsolóval" % (index + 1),
                                                                     "en": "Relay %d: switched at the wall" % (index + 1)}})
            elif kind == "cover":
                offered += [{"id": "cover:%d:%s" % (index, way), "label": {"hu": "Redőny: fali gomb, %s" % hu, "en": "Cover: wall button, %s" % en}}
                            for way, hu, en in (("open", "fel", "up"), ("close", "le", "down"))]
            elif kind == "cb":
                offered += [{"id": "lever:%d" % index, "label": {"hu": "Megszakító: a kar kézzel átbillentve", "en": "Breaker: lever flipped by hand"}},
                            {"id": "safety:%d" % index, "label": {"hu": "Megszakító: biztonsági zár be / ki", "en": "Breaker: safety lock on / off"}}]
            elif kind == "boolean" and index >= 200:
                name = (self.config.get(key) or {}).get("name") or key
                offered.append({"id": "script_flip:%d" % index, "label": {"hu": "Egy szkript átállítja: %s" % name, "en": "A script flips: %s" % name}})
            elif kind == "script":
                name = (self.config.get(key) or {}).get("name") or key
                offered.append({"id": "crash:%d" % index, "label": {"hu": "A szkript leáll: %s" % name, "en": "The script stops: %s" % name}})
            elif kind == "presencezone":
                name = (self.config.get(key) or {}).get("name")
                hu, en = name or "%d. zóna" % (index - 199), name or "Zone %d" % (index - 199)
                offered += [{"id": "enter:%d" % index, "label": {"hu": "%s: valaki belép" % hu, "en": "%s: someone comes in" % en}},
                            {"id": "leave:%d" % index, "label": {"hu": "%s: mindenki kimegy" % hu, "en": "%s: everyone leaves" % en}}]
            elif kind == "flood":
                offered += [{"id": "water:%d" % index, "label": {"hu": "Víz az érzékelőn / felszárad", "en": "Water on the sensor / dried"}},
                            {"id": "cable:%d" % index, "label": {"hu": "Az érzékelőkábel kihúzva / bedugva", "en": "Sensor cable unplugged / plugged in"}}]
            elif kind == "illuminance" and "illumination" in self.status[key]:
                offered.append({"id": "light_level:%d" % index, "label": {"hu": "Más fényszint (sötét, alkony, világos)",
                                                                          "en": "Another light level (dark, twilight, bright)"}})
        for key, hu, en in self._newer():
            offered.append({"id": key, "label": {"hu": hu, "en": en}})
        for key, own in sorted(self.config.items()):
            if key.startswith("input:") and own.get("type") == "count":
                index = int(key[6:])
                offered.append({"id": "pulses:%d" % index, "label": {"hu": "%d. bemenet: 10 impulzus" % (index + 1), "en": "Input %d: 10 pulses" % (index + 1)}})
        return offered + self._more_simulations()

    def _newer(self):
        """The fan's, the scent diffuser's, the charger's and the IR receiver's own changes: (id, Hungarian, English)."""
        found = []
        if "fan:0" in self.status:
            found.append(("damp:0", "Párásabb lesz a helyiség", "The room gets damper"))
        if "cury:0" in self.status:
            found.append(("vial:0", "A bal illat kivéve / betéve", "Left vial taken out / put in"))
        if any(protocol.role_of(own) == "work_state" for own in self.config.values()):
            found.append(("car:0", "Az autó bedugva / kihúzva", "Car plugged in / unplugged"))
        if "ir" in self.status:
            found.append(("remote:0", "Egy távirányító gombja a vevő előtt", "A remote control's button at the receiver"))
        return found

    def _simulate_newer(self, name):
        """One of _newer's changes; whether it was one."""
        if name not in [key.split(":")[0] for key, _, _ in self._newer()]:
            return False
        if name == "remote":
            if self.config["ir"].get("raw_receive"):  # told to nobody unless it listens
                self.report({"events": protocol.events_from({"events": [{"component": "ir", "event": protocol.IR_EVENT, "ts": time.time(),
                                                                         "timings": [9000, 4500, 560, 560, 560, 1690, 560]}]})})
            return True
        key = {"damp": "fan:0", "vial": "cury:0"}.get(name) or next(
            key for key, own in self.config.items() if protocol.role_of(own) == "work_state")
        part = self.status[key]
        if name == "damp":
            levels = protocol.HUMIDITY_LEVELS
            part["hum"]["level"] = levels[(levels.index(part["hum"]["level"]) + 1) % len(levels)]
        elif name == "vial":
            vial = part["slots"]["left"]["vial"]
            vial.update({"level": 80, "name": "Citrus"} if vial["level"] < 0 else {"level": -1, "name": ""})
        else:
            part["value"] = "charger_insert" if part["value"] == "charger_free" else "charger_free"
        self.report({"status": {key: copy.deepcopy(part)}})
        return True

    def _air(self, method, params):
        """Fan.* and Cury.*: what the device takes and what it refuses."""
        part = self.status.get("%s:%s" % (method.split(".")[0].lower(), params.get("id")))
        refused = self._answer(error={"code": -103, "message": "Invalid argument"})
        if part is None:
            return refused
        if method == "Fan.Set":
            if params.get("mode") not in protocol.FAN_MODES or (params["mode"] == "manual") != ("on" in params) \
                    or not 1 <= params.get("speed", 1) <= 100:
                return refused
            part.update({key: params[key] for key in ("mode", "on", "speed") if key in params}, boost=None)
        elif method == "Fan.Boost":
            if part["mode"] != "auto":
                return self._answer(error={"code": -106, "message": "Boost is available in auto mode only"})
            part.update(boost={"started_at": time.time(), "duration": 900}, on=True)
        elif method == "Fan.StopBoost":
            part["boost"] = None
        elif method == "Cury.SetAwayMode":
            part["away_mode"] = bool(params.get("on"))
        elif method == "Cury.SetMode":
            if params.get("mode") is not None and params["mode"] not in protocol.CURY_MODES[1:]:
                return refused
            part["mode"] = params.get("mode")
        else:
            slot = part["slots"].get(params.get("slot"))
            if slot is None or not 0 <= params.get("intensity", 0) <= 100:
                return refused
            if method == "Cury.Set":
                slot.update({key: params[key] for key in ("on", "intensity") if key in params})
            else:
                slot["boost"] = {"started_at": time.time(), "duration": 1800} if method == "Cury.Boost" else None
        return self._answer(None)

    def _infrared(self, method, params):
        """IR.EmitRaw, IRCode.Emit, IR.SetConfig: what was sent is kept for the tests."""
        if method == "IR.SetConfig":
            self.config["ir"].update(params.get("config") or {})
            return self._answer({"restart_required": False})
        if method == "IR.EmitRaw" and not protocol.valid_timings(params.get("timings")) \
                or method == "IRCode.Emit" and "ircode:%s" % params.get("id") not in self.status:
            return self._answer(error={"code": -103, "message": "Invalid argument"})
        self.emitted.append(params.get("timings") or params["id"])
        return self._answer(None)

    def _simulate_reading(self, name, number):
        """The sensors' own changes: a presence zone, a flood sensor, the light level, a pulse counter; whether it was one."""
        kind = {"enter": "presencezone", "leave": "presencezone", "water": "flood", "cable": "flood", "light_level": "illuminance",
                "pulses": "input"}.get(name)
        key = "%s:%s" % (kind, number)
        part = self.status.get(key)
        if part is None:
            return False
        if kind == "presencezone":
            count = part.get("num_objects", 0) + 1 if name == "enter" else 0
            part.update(num_objects=count, value=count > 0)
        elif name == "water":
            part["alarm"] = not part.get("alarm")
        elif name == "cable":
            part["errors"] = [] if part.get("errors") else ["cable_unplugged"]
        elif name == "light_level":
            levels = protocol.ILLUMINATION
            part["illumination"] = levels[(levels.index(part["illumination"]) + 1) % len(levels)]
        elif isinstance(part.get("counts"), dict):
            part["counts"]["total"] += 10
            if "xtotal" in part["counts"]:  # the fixture's formula: a litre a pulse, in m3
                part["counts"]["xtotal"] = part["counts"]["total"] / 1000
        else:
            return False
        if protocol.wakeup_period(self.status):
            self.wake()
        else:
            self.report({"status": {key: copy.deepcopy(part)}})
        return True

    def _more_simulations(self):
        """The newer families' events: Gen1 devices, BLU devices on a gateway, thermostats, smoke, a sleeping device's
        wake-up and a Range Extender's client."""
        label = lambda hu, en: {"hu": hu, "en": en}
        offered = []
        if self.gen1:
            for index, _ in enumerate(self.status.get("relays") or []):
                offered.append({"id": "g1toggle:%d" % index, "label": label("%d. relé: kapcsolás a fali kapcsolóval" % (index + 1),
                                                                           "Relay %d: switched at the wall" % (index + 1))})
            for index, _ in enumerate(self.status.get("rollers") or []):
                offered += [{"id": "g1roller:%d:%s" % (index, way), "label": label("Redőny: fali gomb, %s" % hu, "Cover: wall button, %s" % en)}
                            for way, hu, en in (("open", "fel", "up"), ("close", "le", "down"))]
            for index, _ in enumerate(self.status.get("lights") or []):
                offered.append({"id": "g1light:%d" % index, "label": label("%d. fény: kapcsolás a fali kapcsolóval" % (index + 1),
                                                                          "Light %d: switched at the wall" % (index + 1))})
            if self.settings.get("inputs"):
                for index, _ in enumerate(self.status.get("inputs") or []):
                    offered += [{"id": "g1press:%d:%s" % (index, code), "label": label("%d. bemenet: %s" % (index + 1, hu), "Input %d: %s" % (index + 1, en))}
                                for code, hu, en in (("S", "rövid nyomás", "short press"), ("SS", "dupla nyomás", "double press"),
                                                     ("L", "hosszú nyomás", "long press"))]
            if self.status.get("gas_sensor"):
                offered.append({"id": "gas_alarm", "label": label("Gázszivárgás / vége", "Gas leak / over")})
            if self.status.get("valves"):
                offered.append({"id": "valve_hand", "label": label("A szelep kézzel elzárva / kinyitva", "Valve closed / opened by hand")})
            if "state" in (self.status.get("sensor") or {}):
                offered.append({"id": "door", "label": label("Az ajtó kinyílik / becsukódik", "The door opens / closes")})
        for key in sorted(self.status):
            kind, _, number = key.partition(":")
            if kind == "smoke":
                offered.append({"id": "smoke_alarm:%s" % number, "label": label("Füst: riasztás be / ki", "Smoke: alarm on / off")})
            elif kind == "thermostat":
                offered.append({"id": "thermostat_up:%s" % number, "label": label("A kijelzőn +0,5 °C", "+0.5 °C on its screen")})
            elif kind == "bthomedevice":
                addr = (self.config.get(key) or {}).get("addr")
                sensors = [other for other, own in self.config.items() if other.startswith("bthomesensor:") and own.get("addr") == addr]
                name = (self.config.get(key) or {}).get("name") or key
                if not [other for other in sensors if (self.config[other] or {}).get("obj_id") != 1]:
                    offered += [{"id": "blu_press:%s:%s" % (number, event), "label": label("%s: %s" % (name, hu), "%s: %s" % (name, en))}
                                for event, hu, en in (("single_push", "rövid nyomás", "short press"), ("double_push", "dupla nyomás", "double press"))]
                for other in sensors:
                    if (self.config[other] or {}).get("obj_id") in (45, 26, 17):
                        offered.append({"id": "blu_flip:%s" % other.split(":")[1], "label": label("%s: nyílik / csukódik" % name, "%s: opens / closes" % name)})
        if protocol.wakeup_period(self.status) or self.shelly.get("sleep_mode"):
            offered.append({"id": "wake", "label": label("Felébred és jelent", "Wakes up and reports")})
        elif not self.gen1 and str(self.device_info.get("app", "")).startswith(("Plus", "Pro")) \
                and any(key.startswith("switch:") for key in self.status):
            offered.append({"id": "extender_join", "label": label("Range Extender: egy Shelly csatlakozik hozzá",
                                                                  "Range Extender: a Shelly joins it")})
        return offered

    def _gen1_simulate(self, parts):
        if parts[0] == "g1toggle" and len(parts) == 2 and int(parts[1]) < len(self.status.get("relays") or []):
            relay = self.status["relays"][int(parts[1])]
            relay.update(ison=not relay["ison"], source="input")
        elif parts[0] == "g1roller" and len(parts) == 3 and parts[2] in ("open", "close") and int(parts[1]) < len(self.status.get("rollers") or []):
            self.status["rollers"][int(parts[1])].update(current_pos=100 if parts[2] == "open" else 0, state="stop", last_direction=parts[2])
        elif parts[0] == "g1light" and len(parts) == 2 and int(parts[1]) < len(self.status.get("lights") or []):
            light = self.status["lights"][int(parts[1])]
            light["ison"] = not light["ison"]
        elif parts[0] == "g1press" and len(parts) == 3 and int(parts[1]) < len(self.status.get("inputs") or []):
            entry = self.status["inputs"][int(parts[1])]
            entry.update(event=parts[2], event_cnt=entry.get("event_cnt", 0) + 1)
        else:
            return False
        self.report({"coiot": True})
        return True

    def simulate(self, action):
        parts = action.split(":") if isinstance(action, str) else []
        if self.gen1 and len(parts) >= 2 and parts[1].isdigit() and self._gen1_simulate(parts):
            return None
        if len(parts) == 2 and parts[1].isdigit() and (self._simulate_newer(parts[0]) or self._simulate_reading(*parts)):
            return None
        if action == "wake":
            return self.wake()
        if action == "gas_alarm" and self.status.get("gas_sensor"):
            alarm = self.status["gas_sensor"]["alarm_state"] == "none"
            self.status["gas_sensor"]["alarm_state"] = "heavy" if alarm else "none"
            self.status["concentration"]["ppm"] = 2400 if alarm else 0
            return self.report({"coiot": True})
        if action == "valve_hand" and self.status.get("valves"):
            valve = self.status["valves"][0]
            valve["state"] = "closed" if valve["state"] == "opened" else "opened"
            return self.report({"coiot": True})
        if action == "door" and "state" in (self.status.get("sensor") or {}):
            sensor = self.status["sensor"]
            sensor["state"] = "open" if sensor["state"] == "close" else "close"
            return self.wake()  # a sleeping door sensor wakes up to tell it
        if action == "extender_join":
            self.clients = [{"mac": "a4:97:b1:d0:59:65", "ip": "192.168.33.2", "ip_static": False, "mport": 8001, "since": int(time.time())}]
            self.status.setdefault("wifi", {})["ap_client_count"] = 1
            return self.report({"status": {"wifi": dict(self.status["wifi"])}})
        if len(parts) >= 2 and parts[1].isdigit():
            key = {"smoke_alarm": "smoke", "thermostat_up": "thermostat", "blu_press": "bthomedevice",
                   "blu_flip": "bthomesensor"}.get(parts[0], "") + ":" + parts[1]
            part = self.status.get(key)
            if part is not None and parts[0] == "smoke_alarm":
                part.update(alarm=not part.get("alarm"), mute=False)
                return self.wake()
            if part is not None and parts[0] == "thermostat_up":
                part["target_C"] = min(35, part.get("target_C", 20) + 0.5)
                self.config.get(key, {})["target_C"] = part["target_C"]
                return self.report({"status": {key: dict(part)}})
            if part is not None and parts[0] == "blu_press" and len(parts) == 3:
                return self.report({"events": [(key, parts[2], time.time())]})
            if part is not None and parts[0] == "blu_flip":
                part["value"] = not part.get("value")
                return self.report({"status": {key: dict(part)}})
        parts = action.split(":") if isinstance(action, str) else []
        if len(parts) >= 2 and parts[1].isdigit():
            key = "%s:%s" % ({"press": "input", "flip": "input", "toggle": "switch", "cover": "cover", "lever": "cb", "safety": "cb",
                              "script_flip": "boolean", "crash": "script"}.get(parts[0], ""), parts[1])
            part = self.status.get(key)
            if part is not None and parts[0] == "press" and len(parts) == 3 and parts[2] in {item[0] for item in self.PRESSES}:
                return self.press(int(parts[1]), parts[2])
            if part is not None and parts[0] == "flip" and len(parts) == 2:
                part["state"] = not part.get("state")
                return self.report({"status": {key: dict(part)}})
            if part is not None and parts[0] == "toggle" and len(parts) == 2:
                part["output"] = not part.get("output")
                if not part["output"] and "apower" in part:
                    part.update(apower=0.0, current=0.0)
                return self.report({"status": {key: dict(part)}})
            if part is not None and parts[0] == "lever" and len(parts) == 2:
                part["output"] = not part.get("output")
                part["total_cycles"] = part.get("total_cycles", 0) + 1
                return self.report({"status": {key: dict(part)}})
            if part is not None and parts[0] == "safety" and len(parts) == 2:
                part["safety"] = not part.get("safety")
                return self.report({"status": {key: dict(part)}})
            if part is not None and parts[0] == "script_flip" and len(parts) == 2:
                part.update(value=not part.get("value"), source="script")
                return self.report({"status": {key: dict(part)}})
            if part is not None and parts[0] == "crash" and len(parts) == 2:
                part["running"] = False
                return self.report({"status": {key: dict(part)}})
            if part is not None and parts[0] == "cover" and len(parts) == 3 and parts[2] in ("open", "close"):
                part.update(current_pos=100 if parts[2] == "open" else 0, state="open" if parts[2] == "open" else "closed")
                return self.report({"status": {key: dict(part)}})
        return super().simulate(action)

    def pairing_hints(self):
        return {"password": self.password} if self.password else {}

    @property
    def sleeping(self):
        """A battery device that is asleep now (it does not answer)."""
        sleeps = protocol.wakeup_period(self.status) > 0 or bool(self.shelly.get("sleep_mode"))
        return sleeps and time.time() > self.awake_until

    def wake(self):
        """The device wakes up (its button, its period, a change it measured) and tells everything it has."""
        self.awake_until = time.time() + 30
        self.report({"full_status": copy.deepcopy(self.status)} if not self.gen1 else {"coiot": True})

    def _gen1(self, path, params, auth):
        """("http", path, params, password) of a Gen1 device -> (HTTP status, JSON)."""
        if self.password and path != "/shelly" and auth != self.password:
            return 401, {}
        if path == "/shelly":
            return 200, copy.deepcopy(self.shelly)
        if path == "/status":
            return 200, copy.deepcopy(self.status)
        if path == "/settings":
            return 200, copy.deepcopy(self.settings)
        if path == "/reboot":
            self.reboots += 1
            return 200, {"ok": True}
        if path == "/ota":
            self.updates += 1
            return 200, {"status": "updating"}
        parts = path.strip("/").split("/")
        if len(parts) != 2 or not parts[1].isdigit():
            return 404, {}
        kind, index = parts[0], int(parts[1])
        group = {"relay": "relays", "roller": "rollers", "light": "lights", "color": "lights", "white": "lights",
                 "valve": "valves"}.get(kind)
        items = self.status.get(group) if group else None
        if not isinstance(items, list) or index >= len(items):
            return 404, {}
        item = items[index]
        if kind in ("relay", "light", "color", "white") and params.get("turn") in ("on", "off", "toggle"):
            item["ison"] = not item["ison"] if params["turn"] == "toggle" else params["turn"] == "on"
        for key in ("brightness", "gain", "red", "green", "blue", "white", "temp"):
            if key in params and kind in ("light", "color", "white"):
                item[key] = int(params[key])
        if kind == "roller":
            go = params.get("go")
            if go in ("open", "close"):
                item.update(current_pos=100 if go == "open" else 0, state="stop", last_direction=go)
            elif go == "to_pos" and str(params.get("roller_pos", "")).isdigit():
                item.update(current_pos=max(0, min(100, int(params["roller_pos"]))), state="stop")
            elif go == "stop":
                item["state"] = "stop"
        if kind == "valve" and params.get("go") in ("open", "close"):
            item["state"] = "opened" if params["go"] == "open" else "closed"
        return 200, copy.deepcopy(item)

    def _ledstrip(self, method, params):
        """LedStrip.Set / NextEffect: the strip reports only what its running effect takes."""
        part = self.status.get("ledstrip:%s" % params.get("id"))
        keys = [effect["key"] for effect in self.effects]
        if part is None or params.get("effect", part["effect"]) not in keys \
                or params.get("palette", "") not in ["", *(palette["key"] for palette in self.palettes)]:
            return self._answer(error={"code": -103, "message": "Invalid argument"})
        settings = self.settings.setdefault("ledstrip", {"rgb": [255, 160, 64], "bg_rgb": [0, 0, 0], "speed": 50, "intensity": 50,
                                                         "palette": self.palettes[0]["key"], "reverse": False})
        settings.update({name: part[name] for name in settings if name in part})
        settings.update({name: params[name] for name in settings if name in params})
        effect = keys[(keys.index(part["effect"]) + 1) % len(keys)] if method == "LedStrip.NextEffect" else params.get("effect", part["effect"])
        takes = next(item["controls"] for item in self.effects if item["key"] == effect)
        for name in settings:
            part.pop(name, None)
        part.update({name: settings[name] for name in takes}, effect=effect, source="HTTP_in",
                    **{name: params[name] for name in ("on", "brightness") if name in params})
        return self._answer(None)

    def respond(self, request):
        """("rpc", method, params[, auth]) -> (HTTP status, JSON-RPC body), as the device's HTTP server answers.
        A password-protected device answers 401 with its digest challenge unless `auth` is right. A Gen1 device:
        ("http", path, params, password) -> (HTTP status, JSON). A sleeping device does not answer."""
        if self.sleeping:
            raise DriverError("unreachable", "the device is asleep")
        if request[0] == "http":
            if not self.gen1:
                return 404, {}
            self.calls.append((request[1], dict(request[2] or {})))
            return self._gen1(request[1], dict(request[2] or {}), request[3] if len(request) > 3 else None)
        if self.gen1:
            return 404, {"code": 404, "message": "Not Found"}  # no /rpc on a Gen1 device
        method, params = request[1], dict(request[2] or {})
        auth = request[3] if len(request) > 3 else None
        self.calls.append((method, params))
        if self.password and method != "Shelly.GetDeviceInfo" and not protocol.valid_auth(
                auth, self.password, self.nonce, self.device_info["id"]):
            return 401, {"id": 1, "error": {"code": 401, "message": json.dumps(self.challenge())}}
        if method == "Shelly.GetDeviceInfo":
            return 200, self._answer(copy.deepcopy(self.device_info))
        if method == "Shelly.GetStatus":
            return 200, self._answer(copy.deepcopy(self.status))
        if method == "Shelly.GetConfig":
            return 200, self._answer(copy.deepcopy(self.config))
        if method == "Shelly.Reboot":
            self.reboots += 1
            return 200, self._answer(None)
        if method == "Shelly.Update":
            self.updates += 1
            return 200, self._answer(None)
        if method in ("WiFi.ListAPClients", "Wifi.ListAPClients"):
            return 200, self._answer({"ts": time.time(), "ap_clients": copy.deepcopy(self.clients)})
        if method == "Ws.SetConfig":
            self.outbound = ((params.get("config") or {}).get("server"))
            return 200, self._answer({"restart_required": True})
        if method == "BluTRV.Call":
            trv = self.status.get("blutrv:%s" % params.get("id"))
            call = params.get("params") or {}
            if trv is not None and params.get("method") == "Trv.SetExternalTemperature" and type(call.get("t_C")) in (int, float):
                trv["current_C"] = call["t_C"]
                return 200, self._answer(None)
            if trv is not None and params.get("method") == "Trv.SetPosition" and 0 <= call.get("pos", -1) <= 100:
                trv["pos"] = call["pos"]
                return 200, self._answer(None)
            if trv is not None and params.get("method") == "Trv.Calibrate":
                trv["calibrated"] = trv.get("calibrated", 0) + 1
                return 200, self._answer(None)
            if trv is None or params.get("method") != "Trv.SetTarget" or type(call.get("target_C")) not in (int, float):
                return 200, self._answer(error={"code": -103, "message": "Invalid argument"})
            trv["target_C"] = call["target_C"]
            return 200, self._answer(None)
        if method == "Smoke.Mute":
            part = self.status.get("smoke:%s" % params.get("id", 0))
            if part is None:
                return 200, self._answer(error={"code": -105, "message": "Argument 'id' not found"})
            part["mute"] = True
            return 200, self._answer(None)
        if method == "LedStrip.ListAllEffects" and self.effects:  # in pages, as the device
            offset = params.get("offset", 0)
            return 200, self._answer({"effects": copy.deepcopy(self.effects[offset:offset + 4]), "offset": offset, "total": len(self.effects)})
        if method == "LedStrip.ListAllPalettes" and self.palettes:
            return 200, self._answer({"palettes": copy.deepcopy(self.palettes)})
        if method.startswith(("Fan.", "Cury.")):
            return 200, self._air(method, params)
        if method in ("IR.EmitRaw", "IR.SetConfig", "IRCode.Emit") and "ir" in self.status:
            return 200, self._infrared(method, params)
        if method == "AddOn.Update" and protocol.lora_part(self.status)[0] or method == "BluTrv.UpdateFirmware" \
                and "blutrv:%s" % params.get("id") in self.status:
            self.updates += 1
            return 200, self._answer(None)
        if method in ("LedStrip.Set", "LedStrip.NextEffect"):
            return 200, self._ledstrip(method, params)
        if method in ("PLUGS_UI.SetConfig", "POWERSTRIP_UI.SetConfig"):
            ui = self.config.get(method.split(".")[0].lower())
            if ui is None:
                return 404, {"code": 404, "message": "No handler for %s" % method}
            _merge(ui, params.get("config") or {})
            return 200, self._answer({"restart_required": False})
        kind = method.split(".")[0].lower()
        key = "%s:%s" % (kind, params.get("id", 0))
        if method.endswith(".SetConfig"):
            if key not in self.config:
                return 200, self._answer(error={"code": -105, "message": "Argument 'id', value %s not found!" % params.get("id")})
            _merge(self.config[key], params.get("config") or {})
            if kind == "thermostat" and key in self.status:  # the thermostat shows its settings in its status too
                self.status[key].update({name: value for name, value in (params.get("config") or {}).items()
                                         if name in ("enable", "target_C")})
            return 200, self._answer({"restart_required": False})
        if method == "Button.Trigger":
            if key not in self.config:
                return 200, self._answer(error={"code": -105, "message": "Argument 'id', value %s not found!" % params.get("id")})
            self.triggered.append((params.get("id"), params.get("event")))
            return 200, self._answer(None)
        part = self.status.get(key)
        if part is None:
            return 200, self._answer(error={"code": -105, "message": "Argument 'id', value %s not found!" % params.get("id")})
        before = dict(part)
        if method == "Switch.Set" and isinstance(params.get("on"), bool):
            part.update(output=params["on"], source="HTTP_in")
            if not part["output"] and "apower" in part:
                part.update(apower=0.0, current=0.0)
            return 200, self._answer({"was_on": before.get("output")})
        if method in ("Cover.Open", "Cover.Close", "Cover.Stop"):
            target = {"Cover.Open": 100, "Cover.Close": 0}.get(method)
            if target is not None:
                part["current_pos"] = target
            part["state"] = {"Cover.Open": "open", "Cover.Close": "closed", "Cover.Stop": "stopped"}[method]
            return 200, self._answer(None)
        if method == "Cover.GoToPosition":
            if "pos" in params:
                if not 0 <= int(params["pos"]) <= 100:
                    return 200, self._answer(error={"code": -103, "message": "Invalid argument 'pos'"})
                part["current_pos"] = int(params["pos"])
                part["state"] = "open" if part["current_pos"] == 100 else "closed" if part["current_pos"] == 0 else "stopped"
            if "slat_pos" in params:
                if "slat_pos" not in part:
                    return 200, self._answer(error={"code": -103, "message": "Slats are not enabled"})
                part["slat_pos"] = int(params["slat_pos"])
            return 200, self._answer(None)
        if method == "CB.Set" and isinstance(params.get("output"), bool):
            if part.get("safety"):
                return 200, self._answer(error={"code": -110, "message": "Remote control is disabled (safety lock)"})
            before_output = part.get("output")
            part["output"] = params["output"]
            if part["output"] != before_output:
                part["total_cycles"] = part.get("total_cycles", 0) + 1
            return 200, self._answer({"was_on": before_output})
        if method in ("Script.Start", "Script.Stop"):
            was = part.get("running")
            part["running"] = method == "Script.Start"
            return 200, self._answer({"was_running": was})
        if method in ("Boolean.Set", "Number.Set", "Text.Set", "Enum.Set") and "value" in params:
            own = self.config.get(key) or {}
            value = params["value"]
            if method == "Enum.Set" and value not in (own.get("options") or []):
                return 200, self._answer(error={"code": -103, "message": "Invalid argument 'value'"})
            if method == "Number.Set" and not (own.get("min", -1e15) <= value <= own.get("max", 1e15)):
                return 200, self._answer(error={"code": -103, "message": "Invalid argument 'value'"})
            part.update(value=value, source="rpc")
            return 200, self._answer(None)
        if method in ("Light.Set", "CCT.Set", "RGB.Set", "RGBW.Set", "RGBCCT.Set"):
            part["source"] = "HTTP_in"
            for key in ("on", "brightness", "ct", "rgb", "white", "mode"):
                if key in params:
                    part["output" if key == "on" else key] = params[key]
            return 200, self._answer(None)
        return 404, {"code": 404, "message": "No handler for %s" % method}


class MockShellyConnection(MockConnection):
    """Drop-in for ShellyConnection: the same calls, answered by a MockShellyDevice (the same errors too)."""

    def __init__(self, ip, device=None, **behaviour):
        super().__init__(device or MockShellyDevice(), **behaviour)
        self.ip = ip

    def connect(self):
        super().connect()
        if not self.device.gen1:
            self.rpc("Shelly.GetDeviceInfo")

    password = None

    def rpc(self, method, params=None):
        status, answer = self.request(("rpc", method, params or {}))
        if status == 401 and self.password:  # answered as the real link does: the challenge, signed once
            challenge = protocol.challenge_from(body=answer)
            auth = protocol.digest_auth(challenge, self.password, "mockcnonce") if challenge else None
            status, answer = self.request(("rpc", method, params or {}, auth))
        if status == 401:
            raise DriverError("auth_failed", "the device asks for a password" if not self.password else "wrong password")
        if status != 200:
            raise DriverError("protocol_error", "HTTP %s from %s" % (status, method))
        return protocol.result_of(answer, method)

    def device_info(self):
        return self.rpc("Shelly.GetDeviceInfo")

    def status(self):
        return self.rpc("Shelly.GetStatus")

    def config(self):
        return self.rpc("Shelly.GetConfig")

    def set_switch(self, switch_id, on):
        return self.rpc("Switch.Set", {"id": switch_id, "on": bool(on)})

    def ap_clients(self):
        clients = self.rpc("WiFi.ListAPClients").get("ap_clients")
        return clients if isinstance(clients, list) else []

    def set_outbound(self, server):
        return self.rpc("Ws.SetConfig", {"config": {"enable": True, "server": server, "ssl_ca": "*"}})

    def get(self, path, params=None):
        status, answer = self.request(("http", path, dict(params or {}), self.password))
        if status == 401:
            raise DriverError("auth_failed", "the device asks for a password" if not self.password else "wrong password")
        if status != 200:
            raise DriverError("protocol_error", "HTTP %s from %s" % (status, path))
        return answer

    def start_push(self, source):
        """Nothing to open: the simulated device tells its changes and presses itself (MockShellyDevice.report)."""


class MockShelly:
    """A MockShellyDevice on a local port (HTTP: POST /rpc, and GET /rpc/<method>?<params>), for the real link:
    `address` is what it takes as the "ip"."""

    def __init__(self, device=None, **options):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from urllib.parse import parse_qs, urlsplit

        self.device = device or MockShellyDevice(**options)
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def handle_one_request(self):
                try:
                    super().handle_one_request()
                except DriverError:  # asleep: no answer at all, as a sleeping device
                    self.close_connection = True

            def do_GET(self):
                url = urlsplit(self.path)
                if mock.device.gen1:  # a Gen1 device: the path itself, HTTP Basic (user admin)
                    import base64
                    header = self.headers.get("Authorization") or ""
                    password = base64.b64decode(header[6:]).decode().partition(":")[2] if header.startswith("Basic ") else None
                    params = {key: values[0] for key, values in parse_qs(url.query).items()}
                    return self._send(*mock.device.respond(("http", url.path, params, password)))
                params = {key: json.loads(values[0]) if values[0][:1] in "[{0123456789-" or values[0] in ("true", "false")
                          else values[0] for key, values in parse_qs(url.query).items()}
                self._send(*mock.device.respond(("rpc", url.path.rsplit("/", 1)[-1], params)))

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                code, answer = mock.device.respond(("rpc", body.get("method"), body.get("params") or {}, body.get("auth")))
                if isinstance(answer, dict) and "id" in answer:
                    answer["id"] = body.get("id")
                if code == 401:  # the real device's header too
                    data = json.dumps(answer).encode()
                    challenge = mock.device.challenge()
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", 'Digest qop="auth", realm="%s", nonce="%s", algorithm=SHA-256'
                                     % (challenge["realm"], challenge["nonce"]))
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self._send(code, answer)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        self.sockets = []
        self.ws = None

    def start_push(self):
        """The device's /rpc WebSocket (on a port of its own here): it answers the subscribing request, asks a
        password-protected device's challenge first, then sends what changes (`notify`, `press`)."""
        import threading

        from websockets.sync.server import serve
        mock = self

        def handler(socket):
            for raw in socket:
                request = json.loads(raw)
                code, answer = mock.device.respond(("rpc", request.get("method"), request.get("params") or {}, request.get("auth")))
                answer = dict(answer, id=request.get("id"))
                socket.send(json.dumps(answer))
                if code == 200:
                    mock.sockets.append(socket)

        self.ws = serve(handler, "127.0.0.1", 0)
        threading.Thread(target=self.ws.serve_forever, daemon=True).start()
        return "127.0.0.1:%d" % self.ws.socket.getsockname()[1]

    def notify(self, method, params):
        """The device tells its subscribers something (NotifyStatus, NotifyEvent…)."""
        for socket in list(self.sockets):
            try:
                socket.send(json.dumps({"src": self.device.device_info["id"], "dst": "georgehome", "method": method,
                                        "params": params}))
            except Exception:
                self.sockets.remove(socket)

    # The device's own state, as the tests look at it.
    device_info = property(lambda self: self.device.device_info)
    status = property(lambda self: self.device.status)
    calls = property(lambda self: self.device.calls)

    @property
    def address(self):
        """What the driver's HTTP link takes as the device's "ip"."""
        return "127.0.0.1:%d" % self.port

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        if self.ws is not None:
            self.ws.shutdown()
