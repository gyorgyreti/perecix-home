"""Midea family air conditioners (0xAC) and dehumidifiers (0xA1): the capability layer.

A unit is one channel. Its state is read when asked (a query; an air conditioner also its properties, and once a
minute its energy and diagnostic groups); a set is always the whole state, so the driver keeps the last state read
and changes only what is asked. Which features an air conditioner has comes from its capability answer (asked once
per connection): models.json lists them all, each with `driver.needs` (the capability it needs).

The record's key is the unit's own: "<version>:<kind>:<unit id>:<token and key>" (protocol.key_text). While adding a
V3 unit, the user's maker app account (MSmartHome) fetches it from the cloud once; the account is not kept (only in
memory, for the next unit added).
"""

import json
import os
import threading
import time

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.midea import diagnostics, protocol

SLOW_SECONDS = 60          # energy and the diagnostic groups: this often
GROUPS = (1, 2, 5, 7, 11)  # the diagnostic groups tried once each; one the unit does not answer is not asked again
PRESETS = {"eco": "eco", "boost": "turbo", "sleep": "sleep", "away": "freeze_protection", "comfort": "comfort"}


def account_from(key):
    """The add-device dialog's account JSON ({"username", "password"}) -> dict, or None."""
    try:
        value = json.loads(key) if isinstance(key, str) and key.startswith("{") else None
    except ValueError:
        return None
    if isinstance(value, dict) and isinstance(value.get("username"), str) and isinstance(value.get("password"), str):
        return value
    return None


class MideaDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, catalog=None):
        """connection_factory(target) -> a link like MideaConnection (`target`: the device record, or while adding
        {"ip", "address"}); the simulator and the tests pass the mock link through it."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._lock = threading.Lock()
        self._links = {}
        self._state = {}     # device id -> the last state read (protocol's attribute names)
        self._caps = {}      # device id -> its capabilities (an air conditioner's B5 answer)
        self._slow = {}      # device id -> when energy and the groups were read
        self._groups = {}    # device id -> the diagnostic groups it does not answer
        self._beep = {}      # device id -> the prompt tone (the unit does not report it)
        self._follow = {}    # device id -> the last follow-me room temperature sent
        self._accounts = []  # accounts that fetched a key, newest first (memory only)

    # ---- the record --------------------------------------------------------------------------------------------

    def model_for(self, device):
        name = device.get("product") or device.get("model") if isinstance(device, dict) else None
        found = next((model for model in self.models["models"] if model["name"] == name), None)
        if found is None:
            parsed = protocol.read_key(device.get("key")) if isinstance(device, dict) else None
            kind = parsed[1] if parsed else "ac"
            found = next(model for model in self.models["models"] if model["match"]["type"] == kind)
        return found

    def _kind(self, device):
        return self.model_for(device)["match"]["type"]

    def _link(self, target):
        if self._factory:
            return self._factory(target)
        from drivers.midea.connection import MideaConnection
        parsed = protocol.read_key(target.get("key")) if isinstance(target, dict) else None
        if parsed:
            version, _, device_id, token, key = parsed
            return MideaConnection(target["ip"], device_id, version, token, key)
        return MideaConnection(target["ip"], 0)

    def setup(self, device):
        if protocol.read_key(device.get("key")) is None and not self._factory:
            raise DriverError("not_paired", "the unit's key is missing: add it again")
        with self._lock:
            link = self._links.get(device["id"])
            if link is not None and (getattr(link, "ip", device.get("ip")) != device.get("ip")):
                link.close()
                link = None
            if link is None:
                link = self._links[device["id"]] = self._link(device)
            return link

    def forget(self, device_id):
        super().forget(device_id)
        for kept in (self._state, self._caps, self._slow, self._groups, self._follow):
            kept.pop(device_id, None)

    # ---- talking -----------------------------------------------------------------------------------------------

    def _ask(self, device, frame):
        """One frame -> the attributes of every answer frame (merged); DriverError on failure."""
        answers = self.setup(device).request(frame)
        found = {}
        parse = protocol.parse_ac if self._kind(device) == "ac" else protocol.parse_a1
        for data in answers or []:
            try:
                _, _, body = protocol.read_frame(data)
            except ValueError as error:
                raise DriverError("protocol_error", str(error))
            found.update(parse(body))
        return found

    def _capabilities(self, device):
        caps = self._caps.get(device["id"])
        if caps is None:
            try:
                answer = self._ask(device, protocol.ac_capabilities_query())
            except DriverError as error:
                if error.code in ("unreachable", "auth_failed"):
                    raise
                answer = {}
            caps = dict(answer.get("capabilities") or {})
            if answer.get("more_capabilities"):
                try:
                    caps.update(self._ask(device, protocol.ac_capabilities_query(True)).get("capabilities") or {})
                except DriverError:
                    pass
            self._caps[device["id"]] = caps
        return caps

    def _properties(self, caps):
        names = [name for name in ("angle_vertical", "angle_horizontal", "breezeless", "breeze_away", "breeze",
                                   "breeze_away_direction", "cascade", "flash", "fresh_air", "out_silent", "self_clean",
                                   "sound", "ieco") if caps.get(name)]
        if caps.get("rate_select"):
            names.append("rate_select")
        return names

    def _read(self, device):
        """Reads the unit -> its whole state (also kept)."""
        kind = self._kind(device)
        state = dict(self._state.get(device["id"]) or {})
        if kind == "a1":
            state.update(self._ask(device, protocol.a1_query()))
            self._state[device["id"]] = state
            return state
        caps = self._capabilities(device)
        state.update(self._ask(device, protocol.ac_query()))
        wanted = self._properties(caps)
        if wanted:
            try:
                state.update(self._ask(device, protocol.ac_properties_query(wanted)))
            except DriverError as error:
                if error.code == "unreachable":
                    raise
        if time.time() - self._slow.get(device["id"], 0) >= SLOW_SECONDS:
            self._slow[device["id"]] = time.time()
            missing = self._groups.setdefault(device["id"], set())
            for group in ((4,) if caps.get("energy") else ()) + ((5,) if caps.get("humidity") else ()) + GROUPS:
                if group in missing:
                    continue
                try:
                    found = self._ask(device, protocol.ac_group_query(group))
                except DriverError as error:
                    if error.code == "unreachable":
                        raise
                    found = {}
                if found:
                    state.update(found)
                elif group in GROUPS:
                    missing.add(group)
        self._state[device["id"]] = state
        return state

    # ---- what the unit has ---------------------------------------------------------------------------------------

    def _has(self, need, caps, state):
        if need is None:
            return True
        if need in ("group1", "group2", "group5", "group7", "group11", "has_pump"):
            return bool(state.get(need))
        if need == "humidity":
            return bool(caps.get("humidity")) or state.get("indoor_humidity") is not None
        if need == "aux_heat":
            return bool(caps.get("aux") or caps.get("aux_heat"))
        if need == "breeze_any":
            return bool(caps.get("breeze") or caps.get("breeze_away") or caps.get("breezeless"))
        return bool(caps.get(need))

    def _climate_options(self, spec, caps):
        """The climate's choices narrowed to what this unit has (all of them when it told nothing)."""
        options = dict(spec)
        if not caps:
            return options
        options["modes"] = ["off"] + [mode for mode in ("auto", "cool", "dry", "heat") if caps.get(mode)] + ["fan_only"]
        fans = [name for flag, name in (("fan_silent", "low"), ("fan_low", "medium_low"), ("fan_medium", "medium"),
                                        ("fan_high", "medium_high"), ("fan_custom", "high")) if caps.get(flag)]
        options["fan_modes"] = (["auto"] if caps.get("fan_auto") or not fans else []) + (fans or ["medium_low", "medium", "medium_high"])
        if caps.get("min_temperature"):
            options["min"], options["max"] = caps["min_temperature"], caps["max_temperature"]
        options["step"] = 0.5 if caps.get("half_degrees") else 1
        vertical = caps.get("swing_vertical", True)
        options["swing_modes"] = (["default", "full_swing"] if vertical else ["default"]) + \
            (protocol.VERTICAL if caps.get("angle_vertical") else [])
        options["swing_horizontal_modes"] = (["default", "full_swing"] + (protocol.HORIZONTAL if caps.get("angle_horizontal") else [])) \
            if caps.get("swing_horizontal") else []
        options["preset_modes"] = ["none"] + [preset for preset, ok in (
            ("eco", caps.get("eco")), ("boost", caps.get("turbo_cool") or caps.get("turbo_heat")), ("sleep", True),
            ("away", caps.get("freeze_protection")), ("comfort", True), ("ieco", caps.get("ieco"))) if ok]
        return options

    @staticmethod
    def _fan_mode(fan, offered):
        """The unit's fan byte -> one of the offered names (a custom speed: the nearest step)."""
        if not isinstance(fan, int):
            return None
        if fan in protocol.FANS and protocol.FANS[fan] in offered:
            return protocol.FANS[fan]
        steps = [code for code, name in protocol.FANS.items() if code != 102 and name in offered]
        return protocol.FANS[min(steps, key=lambda code: abs(code - fan))] if steps else None

    @staticmethod
    def _swing(on, angle, positions, has_angles):
        if on:
            return "full_swing"
        if has_angles and angle in protocol.ANGLES:
            return positions[protocol.ANGLES[angle]]
        return "default"

    def _climate_state(self, device, state, caps, options):
        powered = bool(state.get("power"))
        preset = next((name for name, attr in PRESETS.items() if state.get(attr)), None)
        if state.get("ieco"):
            preset = "ieco"
        fan = state.get("fan_speed")
        horizontal = bool(options.get("swing_horizontal_modes"))
        return {"on": powered, "mode": (state.get("mode") or "auto") if powered else "off",
                "target_temperature": state.get("target_temperature"),
                "current_temperature": state.get("indoor_temperature"),
                "fan_mode": self._fan_mode(fan, options.get("fan_modes") or []),
                "swing_mode": self._swing(state.get("swing_vertical"), state.get("angle_vertical"), protocol.VERTICAL,
                                          caps.get("angle_vertical")),
                "swing_horizontal_mode": self._swing(state.get("swing_horizontal"), state.get("angle_horizontal"),
                                                     protocol.HORIZONTAL, caps.get("angle_horizontal")) if horizontal else None,
                "preset_mode": preset or "none",
                "display_light": bool(state.get("display")) if caps.get("display_control", not caps) else None,
                "ionizer": bool(state.get("purifier")), "quiet": None, "fresh_air": None, "xfan": None}

    def _value(self, device, attr, state, caps):
        """A generic item's value from the state."""
        if attr == "beep":
            return self._beep.get(device["id"], True)
        if attr == "follow_me_temperature":
            # The unit does not tell it: the last one sent, else the room's (a starting point for the slider).
            sent, room = self._follow.get(device["id"]), state.get("indoor_temperature")
            return sent if sent is not None else round(room * 2) / 2 if isinstance(room, (int, float)) else None
        if attr == "fan_custom":
            fan = state.get("fan_speed")
            return fan if isinstance(fan, int) and fan <= 100 else None
        if attr == "breeze":
            if "breeze" in state:
                return protocol.BREEZE.get(state["breeze"], "off")
            return "breeze_away" if state.get("breeze_away") else "breezeless" if state.get("breezeless") else "off"
        if attr == "breeze_away_direction":
            return protocol.DIRECTIONS.get(state.get(attr), "off")
        if attr == "cascade":
            return protocol.CASCADE.get(state.get(attr), "off")
        if attr == "fresh_air":
            return protocol.FRESH_AIR.get(state.get(attr), "off")
        if attr == "rate_select":
            return protocol.RATES.get(state.get(attr), "no_limit")
        if attr == "water_level_set":
            level = state.get(attr)
            return str(level) if str(level) in protocol.WATER_LEVELS else None
        if attr == "tank_full":
            tank, level = state.get("tank"), state.get("water_level_set")
            return bool(tank) and isinstance(level, int) and tank >= level if tank is not None else None
        if attr == "error_code":
            code = state.get(attr)
            return None if code is None else str(code)  # 0: no error
        if attr == "reset_filter":
            return None
        return state.get(attr)

    def _channel(self, device, state, online=True, problem=None):
        model = self.model_for(device)
        caps = self._caps.get(device["id"]) or {} if self._kind(device) == "ac" else {}
        items = []
        for spec in model["channels"][0]["capabilities"]:
            need = (spec.get("driver") or {}).get("needs")
            if online and state and not self._has(need, caps, state):
                continue
            if not (online and state) and need is not None:
                continue
            if spec["type"] == "climate":
                spec = self._climate_options(spec, caps)
            item = capability_from(spec, "models.json")
            attr = (spec.get("driver") or {}).get("attr")
            if not (online and state):
                item.state = {name: None for name in self.catalog.spec(item.type)["properties"]}
            elif item.type == "climate":
                item.state = self._climate_state(device, state, caps, spec)
            elif item.type == "power_meter":
                item.state = {"power": state.get("realtime_power"), "energy": state.get("total_energy"), "voltage": None,
                              "current": None, "power_factor": None, "frequency": None, "returned_energy": None,
                              "apparent_power": None}
            elif item.type == "switch":
                item.state = {"on": bool(state.get("power"))}
            elif item.type == "button":
                item.state = {}
            else:
                item.state = {"value": self._value(device, attr, state, caps)}
            items.append(item)
        return DeviceModel(device["id"], self.id, [Channel(1, items, name=device.get("name"))], model=model["name"],
                           online=online, problem=problem)

    # ---- state -------------------------------------------------------------------------------------------------

    def read_state(self, device):
        try:
            state = self._read(device)
        except DriverError as error:
            return self._channel(device, {}, online=False, problem=error.code)
        return self._channel(device, state)

    # ---- commands ----------------------------------------------------------------------------------------------

    def _spec(self, device, address):
        for spec in self.model_for(device)["channels"][0]["capabilities"]:
            if spec["type"] == address.capability and spec.get("instance", 1) == (address.instance or 1):
                return spec
        raise DriverError("unsupported", "no %s here" % address.capability)

    def _current(self, device):
        state = self._state.get(device["id"])
        return dict(state) if state else self._read(device)

    def _send_ac(self, device, state, properties=None, reset_filter=False):
        beep = self._beep.get(device["id"], True)
        answer = self._ask(device, protocol.ac_set(state, beep=beep, reset_filter=reset_filter))
        if properties:
            sound = self._caps.get(device["id"], {}).get("sound")
            answer.update(self._ask(device, protocol.ac_properties_set(dict(properties, **({"buzzer": beep} if sound else {})))))
        kept = dict(self._state.get(device["id"]) or state)
        kept.update(state)
        kept.update(properties or {})
        kept.update(answer)
        self._state[device["id"]] = kept

    def _climate(self, device, values):
        state = self._current(device)
        caps = self._caps.get(device["id"]) or {}
        properties = {}
        if values.get("mode") == "off" or values.get("on") is False:
            state["power"] = False
        elif values.get("on") is True or "mode" in values:
            state["power"] = True
        if values.get("mode") not in (None, "off"):
            state["mode"] = values["mode"]
        if "target_temperature" in values:
            state["target_temperature"] = float(values["target_temperature"])
        if "fan_mode" in values:
            state["fan_speed"] = protocol.FAN_CODES[values["fan_mode"]]
        for key, flag, positions, prop in (("swing_mode", "swing_vertical", protocol.VERTICAL, "angle_vertical"),
                                           ("swing_horizontal_mode", "swing_horizontal", protocol.HORIZONTAL, "angle_horizontal")):
            if values.get(key) is None:
                continue
            state[flag] = values[key] == "full_swing"
            if values[key] in positions:
                properties[prop] = protocol.ANGLE_VALUES[positions.index(values[key])]
            elif caps.get(prop) and values[key] == "default":
                properties[prop] = 0
        if values.get("preset_mode") is not None:
            for attr in PRESETS.values():
                state[attr] = False
            preset = values["preset_mode"]
            if preset in PRESETS:
                state[PRESETS[preset]] = True
            if caps.get("ieco") and (preset == "ieco" or state.get("ieco")):
                properties["ieco"] = preset == "ieco"
        if values.get("ionizer") is not None:
            state["purifier"] = bool(values["ionizer"])
        self._send_ac(device, state, properties)
        if values.get("display_light") is not None and bool(values["display_light"]) != bool(self._state[device["id"]].get("display")):
            self._ask(device, protocol.ac_toggle_display(self._beep.get(device["id"], True)))
            self._state[device["id"]]["display"] = bool(values["display_light"])

    def _ac_item(self, device, attr, value):
        state = self._current(device)
        caps = self._caps.get(device["id"]) or {}
        if attr == "follow_me_temperature":
            self._follow[device["id"]] = value
            self._state[device["id"]].update(self._ask(device, protocol.ac_follow_me_temperature(value, self._beep.get(device["id"], True))))
            return
        if attr in ("target_humidity", "aux_mode", "follow_me", "fahrenheit", "smart_eye"):
            state[attr] = value
            self._send_ac(device, state)
            return
        if attr == "fan_custom":
            state["fan_speed"] = int(value)
            self._send_ac(device, state)
            return
        properties = {}
        if attr == "breeze":
            if caps.get("breeze"):
                properties["breeze"] = {name: code for code, name in protocol.BREEZE.items()}[value]
            else:
                if caps.get("breeze_away"):
                    properties["breeze_away"] = value == "breeze_away"
                if caps.get("breezeless"):
                    properties["breezeless"] = value == "breezeless"
        elif attr == "breeze_away_direction":
            properties["breeze_away_direction"] = {name: code for code, name in protocol.DIRECTIONS.items()}[value]
            # Taken only together with a breeze command (msmart): the breeze as it is now goes with it.
            if caps.get("breeze"):
                properties["breeze"] = state.get("breeze") or 1
            elif caps.get("breeze_away"):
                properties["breeze_away"] = bool(state.get("breeze_away"))
        elif attr == "cascade":
            properties[attr] = {name: code for code, name in protocol.CASCADE.items()}[value]
        elif attr == "fresh_air":
            properties[attr] = {name: code for code, name in protocol.FRESH_AIR.items()}[value]
        elif attr == "rate_select":
            properties[attr] = protocol.RATE_CODES[value]
        elif attr in ("out_silent", "self_clean", "flash"):
            properties[attr] = bool(value)
        else:
            raise DriverError("unsupported", "cannot set %s" % attr)
        sound = caps.get("sound")
        answer = self._ask(device, protocol.ac_properties_set(dict(properties, **({"buzzer": self._beep.get(device["id"], True)} if sound else {}))))
        state.update(properties)
        state.update(answer)
        self._state[device["id"]] = state

    def _a1_item(self, device, attr, value, reset_filter=False):
        state = self._current(device)
        if attr == "water_level_set":
            value = int(value)
        if attr is not None:
            state[attr] = value
        answer = self._ask(device, protocol.a1_set(state, beep=self._beep.get(device["id"], True), reset_filter=reset_filter))
        state.update(answer)
        self._state[device["id"]] = state

    def execute(self, device, address, command):
        if address.channel != 1:
            raise DriverError("unsupported", "a Midea unit has one channel")
        spec = self._spec(device, address)
        item = capability_from(self._climate_options(spec, self._caps.get(device["id"]) or {}) if spec["type"] == "climate" else spec,
                               "models.json")
        attr = (spec.get("driver") or {}).get("attr")
        kind = self._kind(device)
        if "action" in command:
            self.catalog.check_action(item, command["action"], command.get("args") or {})
            if attr != "reset_filter":
                raise DriverError("unsupported", "no such action")
            if kind == "ac":
                self._send_ac(device, self._current(device), reset_filter=True)
            else:
                self._a1_item(device, None, None, reset_filter=True)
            return {}
        values = self.catalog.check_set(item, command.get("set"))
        if spec["type"] == "climate":
            self._climate(device, values)
            return dict(values)
        value = values.get("on", values.get("value"))
        if attr == "beep":
            self._beep[device["id"]] = bool(value)
            return dict(values)
        if kind == "ac":
            self._ac_item(device, attr, value)
        else:
            self._a1_item(device, attr, value)
        return dict(values)

    def live_write(self, device, address, values):
        """A dragged target temperature or humidity: sent at once."""
        return self.execute(device, address, {"set": values})

    # ---- finding and adding --------------------------------------------------------------------------------------

    @staticmethod
    def scan_query(port):
        return protocol.DISCOVERY

    def discover(self, match):
        hit = match.get("udp_scan") if isinstance(match, dict) else None
        if not hit:
            return None
        try:
            unit = protocol.read_discovery(bytes(hit["data"]), ip=hit["ip"])
        except (ValueError, TypeError, KeyError):
            return None
        model = next((entry["name"] for entry in self.models["models"] if entry["match"]["type"] == unit["kind"]), None)
        if model is None:
            return None
        return {"driver": self.id, "address": str(unit["id"]), "ip": hit["ip"], "name": None, "model": model,
                "product": model}

    def pair_step(self, step, data):
        """confirm_device: the unit says who it is (discovery); a V3 unit's key is fetched with the account given
        (else one that worked before): done with its key, or auth_failed (the dialog asks for the account)."""
        if step != "confirm_device":
            return PairStep("error", code="unsupported")
        if not isinstance(data, dict) or not isinstance(data.get("ip"), str) or not 0 < len(data["ip"]) <= 64:
            return PairStep("error", code="invalid_value")
        given = data.get("key") if isinstance(data.get("key"), str) and data["key"] else None
        account = account_from(given) if given else None
        if given and account is None:
            return PairStep("error", code="invalid_value")
        target = {"ip": data["ip"], "address": data.get("address")}
        link = self._link(target)
        try:
            unit = link.identify()
        except DriverError as error:
            return PairStep("error", code=error.code)
        finally:
            link.close()
        model = next((entry for entry in self.models["models"] if entry["match"]["type"] == unit.get("kind")), None)
        if model is None:
            return PairStep("error", code="unsupported")
        if unit["version"] == 2:
            key = protocol.key_text(2, unit["kind"], unit["id"])
        else:
            key, refused = None, None
            for tried in ([account] if account else list(self._accounts)):
                link = self._link(target)
                try:
                    token, secret = link.fetch_token(tried, unit["id"])
                except DriverError as error:
                    if error.code != "auth_failed":
                        return PairStep("error", code=error.code)
                    refused = error
                    continue
                finally:
                    link.close()
                key = protocol.key_text(3, unit["kind"], unit["id"], token, secret)
                self._accounts = [tried] + [kept for kept in self._accounts if kept != tried][:4]
                break
            if key is None:
                return PairStep("error", code=refused.code if refused else "auth_failed")
        # The first read with the key, as a real unit is tried before it is kept.
        record = dict(target, key=key, product=model["name"], id="pairing")
        link = self._link(record)
        try:
            answers = link.request(protocol.ac_query() if unit["kind"] == "ac" else protocol.a1_query())
            if not answers:
                return PairStep("error", code="protocol_error")
        except DriverError as error:
            return PairStep("error", code=error.code)
        finally:
            link.close()
        return PairStep("done", data={"driver": self.id, "address": data.get("address") or str(unit["id"]),
                                      "ip": data["ip"], "model": model["name"], "key": key})

    def diagnostics(self, device):
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._state.get(device["id"]),
                                   self._caps.get(device["id"]))
