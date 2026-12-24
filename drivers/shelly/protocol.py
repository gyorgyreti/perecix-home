"""Shelly Gen2/Gen3/Gen4 local JSON-RPC: the messages and their meaning only (no network; tested on its own).

    POST http://<ip>/rpc  {"id": 1, "method": "Shelly.GetStatus"}  -> {"id": 1, "result": {...}} or {"error": {...}}

A device is a set of components; `Shelly.GetStatus` has one key per component (`switch:0`, `cover:0`, `light:0`,
`rgbw:0`, `input:2`, `em:0`, `temperature:100`, `sys`, `wifi`…) and `Shelly.GetConfig` their settings (a name, an
input's type). The channel model is built from them, as Home Assistant does: any Gen2+ device works without a
model of its own (models.json gives the product names and the known faults).

    Switch.Set {id, on}                  Cover.Open/Close/Stop {id}, Cover.GoToPosition {id, pos | slat_pos}
    Light.Set {id, on, brightness}       CCT.Set {id, on, brightness, ct}
    RGB.Set {id, on, brightness, rgb}    RGBW.Set {id, on, brightness, rgb, white}
    RGBCCT.Set {id, on, brightness, mode, rgb | ct}
    LedStrip.Set {id, on, brightness, rgb, bg_rgb, effect, speed, intensity, palette, reverse}, LedStrip.NextEffect {id}
    Shelly.Reboot {}                     Shelly.Update {stage: "stable"}

The devices announce themselves over mDNS as "_shelly._tcp" (instance name = the device id, e.g.
"shellyplus2pm-a8032ab1c2d3"; TXT: gen, app, ver).
"""

import hashlib
import json
import re
from urllib.parse import quote, urlencode

SERVICE = "_shelly._tcp.local"
DEVICE_ID = re.compile(r"shelly[a-z0-9]+-[0-9a-f]{12}")
GEN1_ID = re.compile(r"shelly[a-z0-9]+-[0-9a-f]{6}")  # an older Gen1 hostname (shelly1-a1b2c3), lower case
GEN1_SERVICE = "_http._tcp.local"
COMPONENT = re.compile(r"([a-z0-9_]+):(\d+)")

# The order of the channels: what is controlled first, then meters, inputs, sensors; the device itself last.
LIGHTS = ("light", "cct", "rgb", "rgbw", "rgbcct", "ledstrip")
OUTPUTS = ("switch", "cover") + LIGHTS
METERS = ("em", "em1", "pm1")
# The flood sensor comes before its own thermometer: what its widget is about is the water.
SENSORS = {"flood": ("leak", "alarm"), "temperature": ("temperature", "tC"), "humidity": ("humidity", "rh"),
           "illuminance": ("illuminance", "lux"), "voltmeter": ("voltage", "voltage"), "smoke": ("smoke", "alarm")}
ZONES = ("presencezone", "occupancy")  # a presence sensor's zones (ids from 200), a plain occupancy sensor
ORDER = OUTPUTS + ("cb", "thermostat") + METERS + ("input",) + ZONES + tuple(SENSORS) + ("devicepower",)
# BLU devices through a gateway (BTHome, ids 200-299): their readings by BTHome object id (bthome.io/format).
BTHOME_DEVICE = re.compile(r"bthomedevice:(2\d\d)")
BTHOME_SENSOR = re.compile(r"bthomesensor:(2\d\d)")
BLUTRV = re.compile(r"blutrv:(2\d\d)")
BTHOME_OBJECTS = {1: "battery", 2: "temperature", 69: "temperature", 87: "temperature", 3: "humidity", 46: "humidity",
                  5: "illuminance", 33: "motion", 45: "contact", 26: "contact", 17: "contact", 41: "smoke", 28: "gas"}
CLIMATE_LIMITS = {"min": 5, "max": 35, "step": 0.5}
# Virtual components (ids 200-299, Gen3 and Pro): the device's own switches, numbers, texts, lists and buttons that
# its scripts and its web page use; and its scripts. Each is one capability on a channel of their own.
VIRTUAL = ("boolean", "number", "text", "enum", "button")
VIRTUAL_KEY = re.compile(r"(boolean|number|text|enum|button):(2\d\d)")
SCRIPT_KEY = re.compile(r"script:(\d+)")
ENUM_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
# Settings (category config), from Shelly.GetConfig: after a power cut, the inputs locked, a plug's LED ring.
INITIAL_STATES = {"switch": ["off", "on", "restore_last", "match_input"]}
LED_MODES = ["power", "switch", "off"]
LED_PANELS = ("plugs_ui", "powerstrip_ui")  # a plug's and a power strip's own LEDs and buttons
ILLUMINATION = ["dark", "twilight", "bright"]
CT_RANGE = (2700, 6500)  # a white light's colour temperatures unless its config tells its own (ct_range)
SOLID = "solid"          # the LED strip "effect" that is a plain colour
COVER_STATES = {"open": "open", "closed": "closed", "opening": "opening", "closing": "closing", "stopped": "stopped",
                "calibrating": "calibrating"}
PHASES = ("a", "b", "c")
DEVICE_CHANNEL = 99  # the device's own diagnostics (temperature, signal, uptime, updates, reboot)


def rpc_url(ip, method, params=None):
    """The GET form of a call (the command line, a browser): /rpc/<method>?<params>."""
    query = ("?" + urlencode({key: _param(value) for key, value in params.items()})) if params else ""
    return "http://%s/rpc/%s%s" % (ip, quote(method), query)


def _param(value):
    return ("true" if value else "false") if isinstance(value, bool) else value


def request(method, params=None, request_id=1):
    """The JSON-RPC body of one call (POST /rpc)."""
    body = {"id": request_id, "method": method}
    if params:
        body["params"] = params
    return body


def result_of(answer, method=""):
    """A JSON-RPC answer -> its result; DriverError for the device's own error (a wrong argument, a missing id)."""
    from drivers._core.errors import DriverError
    if not isinstance(answer, dict):
        raise DriverError("protocol_error", "not an answer to %s" % method)
    if "error" in answer:
        error = answer["error"] or {}
        code = error.get("code")
        if code == 401:
            raise DriverError("auth_failed", "the device asks for a password")
        if code == -110:  # remote control disabled (a circuit breaker's safety lock)
            raise DriverError("busy", "%s: remote control is disabled on the device" % method)
        raise DriverError("invalid_value" if code in (-103, -104, -105) else "protocol_error",
                          "%s: %s" % (method, error.get("message") or code))
    return answer.get("result", {}) if "result" in answer or "id" in answer else answer


# A push button's events (NotifyEvent "event"), as the input reports them.
BUTTON_EVENTS = ["single_push", "double_push", "triple_push", "long_push", "btn_down", "btn_up"]
IR_EVENT = "raw_receive"
USER = "admin"  # Gen2+ devices have one user


def challenge_from(header=None, body=None):
    """The digest challenge of a 401 -> {"realm", "nonce", "algorithm"}: from the WWW-Authenticate header (HTTP) or
    the JSON-RPC error's message (WebSocket, some HTTP answers); None when there is none."""
    found = {}
    if isinstance(header, str) and header.lower().startswith("digest"):
        found = dict(re.findall(r'(\w+)="?([^",]+)"?', header[6:]))
    elif isinstance(body, dict):
        message = (body.get("error") or {}).get("message") if "error" in body else body.get("message")
        try:
            found = json.loads(message) if isinstance(message, str) else {}
        except ValueError:
            found = {}
    if not found.get("realm") or found.get("nonce") is None:
        return None
    nonce = found["nonce"]
    if isinstance(nonce, str) and nonce.isdigit():
        nonce = int(nonce)  # the device's nonce is a number (as its JSON has it), the header a text
    return {"realm": str(found["realm"]), "nonce": nonce, "algorithm": found.get("algorithm", "SHA-256")}


def _sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def digest_auth(challenge, password, cnonce):
    """The JSON-RPC "auth" object answering a challenge (Shelly's digest: SHA-256, user admin, nc 1)."""
    ha1 = _sha256("%s:%s:%s" % (USER, challenge["realm"], password))
    ha2 = _sha256("dummy_method:dummy_uri")
    response = _sha256("%s:%s:%s:%s:auth:%s" % (ha1, challenge["nonce"], 1, cnonce, ha2))
    return {"realm": challenge["realm"], "username": USER, "nonce": challenge["nonce"], "cnonce": cnonce,
            "response": response, "algorithm": "SHA-256"}


def valid_auth(auth, password, nonce, realm):
    """Whether an "auth" object is right for this password and nonce (the mock device checks it so)."""
    if not isinstance(auth, dict) or auth.get("nonce") != nonce or auth.get("realm") != realm:
        return False
    return auth.get("response") == digest_auth({"realm": realm, "nonce": nonce}, password, auth.get("cnonce", ""))["response"]


def valid_device_id(value):
    return isinstance(value, str) and (DEVICE_ID.fullmatch(value) is not None or GEN1_ID.fullmatch(value) is not None)


def _number(value):
    return value if type(value) in (int, float) else None


def _kwh(value):
    return round(value / 1000, 3) if type(value) in (int, float) else None


def _presence_total(status):
    """The whole presence sensor's count (the "presence" component of a firmware that tells it), or None."""
    part = status.get("presence")
    return part if isinstance(part, dict) and _number(part.get("num_objects")) is not None else None


def components(status):
    """The device's components in channel order: [(kind, id)] (sys, wifi and the like are the device's own)."""
    found = []
    for key in status:
        match = COMPONENT.fullmatch(key)
        if match and match.group(1) in ORDER:
            found.append((match.group(1), int(match.group(2))))
    return sorted(found, key=lambda item: (ORDER.index(item[0]), item[1]))


def _meter(part, prefix="", energy=None, returned=None):
    """A power meter's state from a component (switch/cover/light/pm1/em1) or one phase of an em."""
    power = part.get(prefix + "act_power") if prefix else part.get("apower", part.get("act_power"))
    state = {"power": _number(power),
             "voltage": _number(part.get(prefix + "voltage")), "current": _number(part.get(prefix + "current")),
             "power_factor": _number(part.get(prefix + "pf")), "frequency": _number(part.get(prefix + "freq")),
             "apparent_power": _number(part.get(prefix + "aprt_power")),
             "energy": energy if energy is not None else _kwh((part.get("aenergy") or {}).get("total")),
             "returned_energy": returned if returned is not None else _kwh((part.get("ret_aenergy") or {}).get("total"))}
    return state if any(value is not None for value in state.values()) else None


def _problem(part):
    """A component's error flags (overtemp, overpower, overvoltage, undervoltage…) as text, or None."""
    errors = part.get("errors")
    return ", ".join(str(item) for item in errors) if isinstance(errors, list) and errors else None


# What a component's "source" means, in plain words (the API names no full list: any other word is shown as it is).
SOURCES = {"init": "power_on", "button": "wall_switch", "input": "wall_switch", "timer": "timer", "schedule": "schedule",
           "shc": "shelly_cloud", "cloud": "shelly_cloud", "loopback": "script", "script": "script", "mqtt": "mqtt",
           **{word: "remote_command" for word in ("http", "http_in", "ws_in", "rpc", "rpc_set")}}


def _switched_by(part, mapping):
    """Who switched the component last: its "source" ("WS_in", "http", "RPC Set"…) as one lower case word."""
    source = part.get("source")
    word = re.sub(r"[^a-z0-9]+", "_", source.lower()).strip("_") if isinstance(source, str) else ""
    word = SOURCES.get(word, word)
    return ({"type": "text", "instance": 2, "category": "diagnostic", "label": "Last switched by", "access": ["read"]},
            {"value": word or None}, dict(mapping, field="source"))


def _reading(label, value, unit=None, instance=1, category="main"):
    """A read-only number the catalogue has no sensor class for (a pulse count, the user's own scaled value)."""
    return ({"type": "number", "instance": instance, "category": category, "label": label, "access": ["read"],
             **({"unit": unit[:16]} if isinstance(unit, str) and unit else {})}, {"value": _number(value)})


def _unit(own, field):
    """The unit the user gave a scaled value (xpercent, xvoltage, xcounts, xfreq), or None."""
    return own[field].get("unit") if isinstance(own.get(field), dict) else None


def _diagnostics(part, kind, number):
    """A component's own temperature and errors (diagnostic capabilities)."""
    items = []
    temperature = part.get("temperature")  # {"tC", "tF"}; a LED strip's is the number itself
    temperature = _number(temperature.get("tC") if isinstance(temperature, dict) else temperature)
    if temperature is not None:
        items.append(({"type": "sensor:temperature", "category": "diagnostic"}, {"value": temperature},
                      {"component": kind, "id": number, "field": "temperature"}))
    if "errors" in part or kind in OUTPUTS:
        items.append(({"type": "text", "category": "diagnostic", "label": "Fault", "access": ["read"]},
                      {"value": _problem(part)}, {"component": kind, "id": number, "field": "errors"}))
    return items


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, value))) for value in rgb) if isinstance(rgb, list) and len(rgb) == 3 else "#ffffff"


def native_of(item, mapping):
    """A main capability's component as the device calls it: "switch:0", a Gen1 device's "relay_0", an energy meter's
    phase "em:0 a"; None for what is only a field of one."""
    if item.category != "main" or "id" not in mapping or mapping.get("field") or mapping.get("setting"):
        return None
    if mapping.get("gen1"):
        return "%s_%s" % (mapping["component"], mapping["id"])
    phase = mapping.get("phase")
    return "%s:%s%s" % (mapping["component"], mapping["id"], " " + phase if phase and phase != "total" else "")


def channels_from(status, config=None, events=None):
    """Shelly.GetStatus (and GetConfig) -> [(channel number, label, name, [(capability spec, state, mapping)])].

    A capability spec is as in models.json (type, options); its state follows the catalogue; the mapping tells the
    driver which component a command goes to. The numbers are stable for a device (its components in order)."""
    config = config or {}
    if is_gen1(status):
        return gen1_channels(status, config, events)
    channels = []
    for kind, number in components(status):
        part = status["%s:%d" % (kind, number)]
        own = config.get("%s:%d" % (kind, number)) or {}
        mapping = {"component": kind, "id": number}
        items = []
        if kind == "switch":
            items.append(({"type": "switch", "device_class": "outlet"}, {"on": part.get("output")}, mapping))
        elif kind == "thermostat":
            # A thermostat (Wall Display): heats or cools to its target; off while not enabled.
            heating = own.get("type") != "cooling"
            mode_on = "heat" if heating else "cool"
            enabled = part.get("enable") if isinstance(part.get("enable"), bool) else own.get("enable")
            target = _number(part.get("target_C")) if _number(part.get("target_C")) is not None else _number(own.get("target_C"))
            items.append(({"type": "climate", "modes": ["off", mode_on], **CLIMATE_LIMITS},
                          {"on": bool(enabled), "mode": mode_on if enabled else "off", "target_temperature": target,
                           "current_temperature": _number(part.get("current_C"))}, mapping))
            items.append(({"type": "binary", "category": "diagnostic", "label": "Heating now" if heating else "Cooling now",
                           "access": ["read"]}, {"value": bool(part.get("output"))}, dict(mapping, field="output")))
        elif kind == "cb":
            # A circuit breaker (Pro CB): engaged or not; while its safety lock is on it cannot be switched remotely.
            items.append(({"type": "switch", "device_class": "generic"}, {"on": part.get("output")}, mapping))
            items.append(({"type": "binary", "category": "diagnostic", "label": "Safety lock (no remote switching)",
                           "access": ["read"]}, {"value": bool(part.get("safety"))}, dict(mapping, field="safety")))
            if _number(part.get("total_cycles")) is not None:
                items.append(({"type": "number", "category": "diagnostic", "label": "Switch cycles", "access": ["read"]},
                              {"value": part["total_cycles"]}, dict(mapping, field="total_cycles")))
            items.extend(_diagnostics(dict(part, errors=part.get("errors") or []), kind, number))
            if "source" in part:
                items.append(_switched_by(part, mapping))
        elif kind == "cover":
            options = {"type": "cover", "device_class": "shutter"}
            items.append((options, {"position": _number(part.get("current_pos")),
                                    "state": COVER_STATES.get(part.get("state"), "stopped"),
                                    "tilt": _number(part.get("slat_pos"))}, mapping))
        elif kind == "ledstrip":
            items.extend(ledstrip_items(part, config.get(LED_LISTS) or {}, mapping))
        elif kind == "rgbcct":
            white = part.get("mode") == "cct"
            items.append(({"type": "light", "color_modes": ["color_temp", "rgb"]},
                          {"on": part.get("output"), "brightness": max(1, int(part.get("brightness") or 1)),
                           "color_mode": "color_temp" if white else "rgb", "color_temp": _number(part.get("ct")) if white else None,
                           "color": None if white else _hex(part.get("rgb"))}, dict(mapping, ct_range=_ct_range(own))))
        elif kind in ("light", "cct", "rgb", "rgbw"):
            mode = {"light": "brightness", "cct": "color_temp", "rgb": "rgb", "rgbw": "rgbw"}[kind]
            state = {"on": part.get("output"), "brightness": max(1, int(part.get("brightness") or 1)), "color_mode": mode}
            if kind == "cct":
                state["color_temp"] = _number(part.get("ct")) or 4000
            if kind in ("rgb", "rgbw"):
                state["color"] = _hex(part.get("rgb"))
            if kind == "rgbw":
                state["white"] = round((_number(part.get("white")) or 0) * 100 / 255)
            items.append(({"type": "light", "color_modes": [mode]}, state, mapping))
        elif kind == "input":
            kind_of = own.get("type") or ("switch" if isinstance(part.get("state"), bool) else "analog" if "percent" in part
                                          else "count" if "counts" in part else "button")
            label = own.get("name") or "Input %d" % (number + 1)
            own = dict(own, name=label)  # the channel's name too
            if kind_of == "switch":
                items.append(({"type": "binary", "label": label, "access": ["read"]}, {"value": part.get("state")}, mapping))
            elif kind_of == "analog":
                items.append(({"type": "sensor:percent"}, {"value": _number(part.get("percent"))}, mapping))
                if "xpercent" in part:  # the user's own formula and unit on the device (a tank's litres, say)
                    items.append((*_reading("Scaled value", part["xpercent"], _unit(own, "xpercent")), dict(mapping, field="xpercent")))
            elif kind_of == "count":  # pulses (a water or gas meter's): counted by the device, scaled by the user's formula
                counts = part.get("counts") if isinstance(part.get("counts"), dict) else {}
                items.append((*_reading("Pulses", counts.get("total")), dict(mapping, field="counts")))
                items.append((*_reading("Pulse frequency", part.get("freq"), "Hz", 2), dict(mapping, field="freq")))
                if "xtotal" in counts:
                    items.append((*_reading("Scaled count", counts["xtotal"], _unit(own, "xcounts"), 3), dict(mapping, field="xtotal")))
                if "xfreq" in part:
                    items.append((*_reading("Scaled frequency", part["xfreq"], _unit(own, "xfreq"), 4), dict(mapping, field="xfreq")))
            else:  # a push button: its presses are events (pushed by the device; the driver fills the state in)
                items.append(({"type": "event", "events": BUTTON_EVENTS},
                              {"event": None, "count": 0, "at": None}, mapping))
        elif kind in METERS:
            if kind == "em":
                data = status.get("emdata:%d" % number) or {}
                for phase in PHASES:
                    state = _meter(part, phase + "_", _kwh(data.get(phase + "_total_act_energy")),
                                   _kwh(data.get(phase + "_total_act_ret_energy")))
                    if state:
                        channels.append((None, "em:%d %s" % (number, phase), "Phase %s" % phase.upper(),
                                         [({"type": "power_meter"}, state, dict(mapping, phase=phase))]))
                total = {"power": _number(part.get("total_act_power")), "current": _number(part.get("total_current")),
                         "apparent_power": _number(part.get("total_aprt_power")), "voltage": None,
                         "power_factor": None, "frequency": None, "energy": _kwh(data.get("total_act")),
                         "returned_energy": _kwh(data.get("total_act_ret"))}
                items.append(({"type": "power_meter"}, total, dict(mapping, phase="total")))
                if _number(part.get("n_current")) is not None:  # only where a clamp measures the neutral wire
                    items.append((*_reading("Neutral current", part["n_current"], "A", category="diagnostic"),
                                  dict(mapping, field="n_current")))
            else:
                data = status.get("%sdata:%d" % (kind, number)) or {}
                state = _meter(part, energy=_kwh(data.get("total_act_energy")) if kind == "em1" else None,
                               returned=_kwh(data.get("total_act_ret_energy")) if kind == "em1" else None)
                if state:
                    items.append(({"type": "power_meter"}, state, mapping))
        elif kind in SENSORS:
            sensor_class, field = SENSORS[kind]
            if kind != "illuminance" or "lux" in part:  # a presence sensor tells the level only
                items.append(({"type": "sensor:" + sensor_class}, {"value": part.get(field)}, mapping))
            if kind == "illuminance" and "illumination" in part:
                level = part["illumination"]
                items.append(({"type": "enum", "label": "Light level", "access": ["read"], "values": ILLUMINATION},
                              {"value": level if level in ILLUMINATION else None}, dict(mapping, field="illumination")))
            if kind == "voltmeter" and "xvoltage" in part:
                items.append((*_reading("Scaled value", part["xvoltage"], _unit(own, "xvoltage")), dict(mapping, field="xvoltage")))
            if kind == "flood":
                items.append(({"type": "binary", "category": "diagnostic", "label": "Sensor cable unplugged", "access": ["read"]},
                              {"value": "cable_unplugged" in (part.get("errors") or [])}, dict(mapping, field="cable")))
                if isinstance(part.get("mute"), bool):
                    items.append(({"type": "binary", "instance": 2, "category": "diagnostic", "label": "Alarm muted",
                                   "access": ["read"]}, {"value": part["mute"]}, dict(mapping, field="mute")))
            if kind == "smoke" and "mute" in part:
                items.append(({"type": "button", "label": "Mute the alarm"}, {}, dict(mapping, action="mute")))
        elif kind in ZONES:
            if own.get("enable") is False:
                continue  # a zone switched off on the device tells nothing
            value = part.get("value")
            items.append(({"type": "sensor:occupancy"}, {"value": value if isinstance(value, bool) else None}, mapping))
            if "num_objects" in part:
                items.append((*_reading("Detected (count)", part["num_objects"]), dict(mapping, field="num_objects")))
            if kind == "presencezone" and not own.get("name"):
                own = dict(own, name="Zone %d" % (number - 199))
        elif kind == "devicepower":
            battery = part.get("battery") or {}
            items.append(({"type": "sensor:battery"}, {"value": _number(battery.get("percent"))}, mapping))
            if isinstance((part.get("external") or {}).get("present"), bool):
                items.append(({"type": "binary", "category": "diagnostic", "label": "External power", "access": ["read"]},
                              {"value": part["external"]["present"]}, dict(mapping, field="external")))
            if _number(battery.get("V")) is not None:
                items.append(({"type": "sensor:voltage", "category": "diagnostic"}, {"value": battery["V"]},
                              dict(mapping, field="battery_voltage")))
        if kind in OUTPUTS:
            meter = _meter(part)
            if meter:
                items.append(({"type": "power_meter"}, meter, mapping))
            items.extend(_diagnostics(part, kind, number))
            counts = part.get("counts") if isinstance(part.get("counts"), dict) else {}
            if _number(counts.get("switch_on")) is not None:
                items.append(({"type": "number", "category": "diagnostic", "label": "Switch-ons", "access": ["read"],
                               "instance": 1}, {"value": counts["switch_on"]}, dict(mapping, field="switch_on")))
            for field, label, instance in (("on_time", "On time (total)", 2), ("on_above_thr", "Above the threshold (total)", 3)):
                if _number(counts.get(field)) is not None:  # seconds
                    items.append((*_reading(label, counts[field], "s", instance, "diagnostic"), dict(mapping, field=field)))
            if "source" in part:
                items.append(_switched_by(part, mapping))
            if kind == "switch" and own.get("initial_state") in INITIAL_STATES["switch"]:
                items.append(({"type": "enum", "category": "config", "label": "After a power cut", "access": ["read", "write"],
                               "values": INITIAL_STATES["switch"]}, {"value": own["initial_state"]},
                              dict(mapping, setting="initial_state")))
            if kind in ("switch", "cover") and isinstance(own.get("in_locked"), bool):
                items.append(({"type": "binary", "category": "config", "label": "Input locked (the wall switch does not switch)",
                               "access": ["read", "write"]}, {"value": own["in_locked"]}, dict(mapping, setting="in_locked")))
        if items:
            name = own.get("name") if isinstance(own.get("name"), str) and own.get("name") else None
            label = "%s:%d" % (kind, number)
            if kind == "em":
                channels.append((None, label, name or "Total", items))
            else:
                channels.append((None, label, name or ("Circuit breaker" if kind == "cb" else None), items))
    total = _presence_total(status)
    if total:
        mapping = {"component": "presence", "id": 0}
        channels.append((None, "presence", "Whole room", [
            ({"type": "sensor:occupancy"}, {"value": total["num_objects"] > 0}, mapping),
            (*_reading("Detected (count)", total["num_objects"]), dict(mapping, field="num_objects"))]))
    channels.extend(bthome_channels(status, config, events or {}))
    channels.extend(air_channels(status, config))
    infrared = infrared_items(status, config, events or {})
    if infrared:
        channels.append((None, "ir", "Infrared", infrared))
    used, own_channels = role_channels(status, config)
    channels.extend(own_channels)
    virtual = virtual_items(status, config, used)
    if virtual:
        channels.append((None, "virtual", "Virtual components", virtual))
    scripts = script_items(status, config)
    if scripts:
        channels.append((None, "scripts", "Scripts", scripts))
    channels.append((DEVICE_CHANNEL, "device", None, device_items(status, config)))
    numbered = []
    for index, (number, label, name, items) in enumerate(channels, 1):
        numbered.append((number or index, label, name, items))
    return numbered


LED_LISTS = "ledstrip_lists"  # the driver puts the strip's own lists here in its config: {"effects", "palettes"}


def led_lists(effects, palettes):
    """LedStrip.ListAllEffects' effects and ListAllPalettes' palettes -> {"effects": {key: [controls]}, "palettes": {key: name}}."""
    keyed = lambda items: [item for item in items or [] if isinstance(item, dict) and ENUM_ID.fullmatch(str(item.get("key") or ""))]
    return {"effects": {item["key"]: [str(control) for control in item.get("controls") or []] for item in keyed(effects)},
            "palettes": {item["key"]: str(item.get("name") or item["key"])[:80] for item in keyed(palettes)}}


def _ct_range(own):
    limits = own.get("ct_range")
    return list(limits) if isinstance(limits, list) and len(limits) == 2 and all(_number(item) for item in limits) else list(CT_RANGE)


def ledstrip_items(part, lists, mapping):
    """An addressable LED strip: a light with the strip's own effects ("solid" is its plain colour), and what the
    running effect takes: its background colour, intensity, palette and direction (empty while it takes none)."""
    effects, palettes = lists.get("effects") or {}, lists.get("palettes") or {}
    effect = part.get("effect") if isinstance(part.get("effect"), str) else None
    takes = lambda control: control in part and control in effects.get(effect, [control])
    mapping = dict(mapping, effect=effect, effects=effects)
    names = [key for key in effects if key != SOLID] or ([effect] if effect and effect != SOLID and ENUM_ID.fullmatch(effect) else [])
    speed = _number(part.get("speed")) if takes("speed") else None
    items = [({"type": "light", "color_modes": ["rgb"], "effects": names, "background": True},
              {"on": part.get("on"), "brightness": max(1, int(part.get("brightness") or 1)), "color_mode": "rgb",
               "color": _hex(part.get("rgb")) if takes("rgb") else None, "effect": effect if effect in names else None,
               "effect_speed": None if speed is None else max(1, round(speed)),
               "background_color": _hex(part.get("bg_rgb")) if takes("bg_rgb") else None}, mapping)]
    items.append(({"type": "number", "instance": 5, "label": "Animation intensity", "access": ["read", "write"], "min": 0, "max": 100,
                   "step": 1, "unit": "%"}, {"value": _number(part.get("intensity")) if takes("intensity") else None},
                  dict(mapping, control="intensity")))
    if palettes:
        items.append(({"type": "enum", "label": "Animation palette", "access": ["read", "write"], "values": list(palettes),
                       "titles": palettes}, {"value": part.get("palette") if takes("palette") and part["palette"] in palettes else None},
                      dict(mapping, control="palette")))
    items.append(({"type": "binary", "label": "Animation runs backwards", "access": ["read", "write"]},
                  {"value": bool(part.get("reverse")) if takes("reverse") else None}, dict(mapping, control="reverse")))
    items.append(({"type": "button", "label": "Next animation"}, {}, dict(mapping, action="next_effect")))
    return items


def ledstrip_command(mapping, values):
    """A LED strip's light or one of its animation settings -> (method, params). A colour stops an animation that
    takes none; a setting the running animation does not take is refused (None)."""
    params = {"id": mapping["id"]}
    effects = mapping.get("effects") or {}
    effect = mapping.get("effect")
    if mapping.get("control"):
        control = mapping["control"]
        if control not in effects.get(effect, [control]):
            return None
        return "LedStrip.Set", dict(params, **{control: values["value"]})
    if "effect" in values:
        effect = params["effect"] = values["effect"] or SOLID
    if "on" in values:
        params["on"] = bool(values["on"])
    if "brightness" in values:
        params["brightness"] = int(values["brightness"])
    if "color" in values:
        params["rgb"] = _rgb(values["color"])
        if "rgb" not in effects.get(effect, ["rgb"]):
            effect = params["effect"] = SOLID
    for name, control in (("effect_speed", "speed"), ("background_color", "bg_rgb")):
        if values.get(name) is not None:
            if control not in effects.get(effect, [control]):
                return None
            params[control] = int(values[name]) if control == "speed" else _rgb(values[name])
    return ("LedStrip.Set", params) if len(params) > 1 else None


def _rgb(color):
    return [int(color[index:index + 2], 16) for index in (1, 3, 5)]


def wakeup_period(status):
    """A battery (sleeping) Gen2+ device's wake-up period in seconds (sys.wakeup_period), 0 for one always awake."""
    period = (status.get("sys") or {}).get("wakeup_period") if isinstance(status, dict) else None
    return period if type(period) is int and period > 0 else 0


def bthome_channels(status, config, events):
    """The BLU devices a gateway hears (BTHomeDevice, BTHomeSensor) and its BLU TRVs: one channel each, named as on
    the gateway. A device's readings are its sensors' (matched by address); a BLU Button's presses are its events."""
    channels = []
    sensors = {}
    for key, own in config.items():
        if BTHOME_SENSOR.fullmatch(key) and isinstance(own, dict):
            sensors.setdefault(str(own.get("addr") or "").lower(), []).append((key, own))
    for key in sorted((key for key in set(status) | set(config) if BTHOME_DEVICE.fullmatch(key)), key=lambda key: int(key[13:])):
        part, own = status.get(key) or {}, config.get(key) or {}
        number = int(key[13:])
        mapping = {"component": "bthomedevice", "id": number}
        items, counts = [], {}
        for sensor_key, sensor in sorted(sensors.get(str(own.get("addr") or "").lower(), []), key=lambda item: item[0]):
            kind = BTHOME_OBJECTS.get(sensor.get("obj_id"))
            value = (status.get(sensor_key) or {}).get("value")
            if kind is None:
                continue
            counts[kind] = counts.get(kind, 0) + 1
            if counts[kind] > 1:
                continue  # one reading of a kind per device (a second button's battery, say)
            items.append(({"type": "sensor:" + kind}, {"value": bool(value) if kind in ("motion", "contact", "smoke", "gas")
                                                       else _number(value)}, {"component": "bthomesensor", "id": int(sensor_key[13:])}))
        if "battery" not in counts and _number(part.get("battery")) is not None:
            items.append(({"type": "sensor:battery"}, {"value": part["battery"]}, dict(mapping, field="battery")))
        if not [item for item in items if item[0]["type"] != "sensor:battery"] or key in events:
            # A device with nothing to measure is a button (BLU Button): its presses are events.
            items.insert(0, ({"type": "event", "events": BUTTON_EVENTS}, {"event": None, "count": 0, "at": None}, mapping))
        if _number(part.get("rssi")) is not None:
            items.append(({"type": "sensor:signal", "category": "diagnostic"}, {"value": part["rssi"]}, dict(mapping, field="rssi")))
        name = own.get("name") if isinstance(own.get("name"), str) and own.get("name") else "BLU device %d" % (number - 199)
        channels.append((None, key, name, items))
    for key in sorted((key for key in status if BLUTRV.fullmatch(key)), key=lambda key: int(key[7:])):
        part, own = status.get(key) or {}, config.get(key) or {}
        number = int(key[7:])
        mapping = {"component": "blutrv", "id": number}
        items = [({"type": "climate", "modes": ["heat"], **CLIMATE_LIMITS},
                  {"on": True, "mode": "heat", "target_temperature": _number(part.get("target_C")),
                   "current_temperature": _number(part.get("current_C"))}, mapping),
                 ({"type": "sensor:valve_position"}, {"value": _number(part.get("pos"))}, dict(mapping, field="pos"))]
        if _number(part.get("battery")) is not None:
            items.append(({"type": "sensor:battery"}, {"value": part["battery"]}, dict(mapping, field="battery")))
        items.extend(_diagnostics(dict(part, errors=part.get("errors") or []), "blutrv", number)[-1:])
        items.append(({"type": "button", "category": "config", "label": "Calibrate"}, {}, dict(mapping, action="calibrate")))
        if part.get("fw_ver"):
            items.append(({"type": "text", "instance": 2, "category": "diagnostic", "label": "Firmware", "access": ["read"]},
                          {"value": str(part["fw_ver"])[:80]}, dict(mapping, field="fw_ver")))
        items.append(({"type": "button", "instance": 2, "category": "config", "label": "Update the valve's firmware"}, {},
                      dict(mapping, action="update_trv")))
        # The temperature of the room as another sensor measures it: written only, the valve does not tell it back.
        items.append(({"type": "number", "category": "config", "label": "External temperature", "access": ["read", "write"],
                       "min": -50, "max": 50, "step": 0.1, "unit": "°C"}, {"value": None}, dict(mapping, field="external")))
        if own.get("enable") is False:  # its own regulation is off: the valve is set directly
            items.append(({"type": "number", "instance": 2, "label": "Valve opening", "access": ["read", "write"],
                           "min": 0, "max": 100, "step": 1, "unit": "%"}, {"value": _number(part.get("pos"))}, dict(mapping, field="set_pos")))
        name = own.get("name") if isinstance(own.get("name"), str) and own.get("name") else "BLU TRV %d" % (number - 199)
        channels.append((None, key, name, items))
    return channels


FAN_MODES = ["auto", "manual"]
HUMIDITY_LEVELS = ["low", "medium", "high", "very_high"]
CURY_MODES = ["none", "hall", "bedroom", "living_room", "lavatory_room", "reception", "workplace"]
CURY_ERRORS = (("orientation_tilt", "Tilted"), ("orientation_plug_rotated", "Plug turned the wrong way"))


def _level(label, value, values, mapping, instance=1):
    return ({"type": "enum", "instance": instance, "label": label, "access": ["read"], "values": values},
            {"value": value if value in values else None}, mapping)


def _choice(label, value, values, mapping):
    return ({"type": "enum", "label": label, "access": ["read", "write"], "values": values},
            {"value": value if value in values else None}, mapping)


def air_channels(status, config):
    """The ventilation fan (fan:N) and the scent diffuser (cury:N: its two slots are channels of their own)."""
    channels = []
    for key in sorted(key for key in status if re.fullmatch(r"(fan|cury):\d+", key)):
        kind, number = key.split(":")[0], int(key.split(":")[1])
        part, own = status.get(key) or {}, config.get(key) or {}
        name = own.get("name") if isinstance(own.get("name"), str) and own.get("name") else None
        mapping = {"component": kind, "id": number}
        if kind == "fan":
            items = [({"type": "switch"}, {"on": bool(part.get("on"))}, mapping),
                     ({"type": "number", "label": "Fan speed", "access": ["read", "write"], "min": 0, "max": 100, "step": 1, "unit": "%"},
                      {"value": _number(part.get("speed"))}, dict(mapping, field="speed")),
                     _choice("Fan mode", part.get("mode"), FAN_MODES, dict(mapping, field="mode")),
                     # The device takes a boost only in its automatic mode, and refuses it otherwise.
                     ({"type": "binary", "label": "Boost", "access": ["read", "write"]}, {"value": bool(part.get("boost"))},
                      dict(mapping, field="boost"))]
            for field, label, levels, instance in (("light", "Light level", ILLUMINATION, 2), ("hum", "Humidity level", HUMIDITY_LEVELS, 3)):
                if isinstance(part.get(field), dict):
                    items.append(_level(label, part[field].get("level"), levels, dict(mapping, field=field), instance))
            meter = _meter(part)
            if meter:
                items.append(({"type": "power_meter"}, meter, mapping))
            items.extend(_diagnostics(dict(part, errors=part.get("errors") or []), kind, number))
            channels.append((None, key, name or "Fan", items))
            continue
        slots = part.get("slots") if isinstance(part.get("slots"), dict) else {}
        for slot, label in (("left", "Left scent"), ("right", "Right scent")):
            state = slots.get(slot)
            if not isinstance(state, dict):
                continue
            vial = state.get("vial") if isinstance(state.get("vial"), dict) else {}
            level = _number(vial.get("level"))
            filled = level is not None and level >= 0  # -1: no vial in the slot
            place = dict(mapping, slot=slot)
            channels.append((None, "%s %s" % (key, slot), label, [
                ({"type": "switch"}, {"on": bool(state.get("on"))}, place),
                ({"type": "number", "label": "Scent intensity", "access": ["read", "write"], "min": 0, "max": 100, "step": 1, "unit": "%"},
                 {"value": _number(state.get("intensity")) if filled else None}, dict(place, field="intensity")),
                ({"type": "binary", "label": "Boost", "access": ["read", "write"]}, {"value": bool(state.get("boost"))},
                 dict(place, field="boost")),
                (*_reading("Left in the vial", level if filled else None, "%", 2), dict(place, field="level")),
                ({"type": "text", "label": "Scent", "access": ["read"]}, {"value": str(vial.get("name") or "")[:80] or None},
                 dict(place, field="vial"))]))
        errors = part.get("errors") or []
        channels.append((None, key, name or "Scent diffuser", [
            _choice("Room type", part.get("mode") or "none", CURY_MODES, dict(mapping, field="mode")),
            ({"type": "binary", "label": "Away mode", "access": ["read", "write"]}, {"value": bool(part.get("away_mode"))},
             dict(mapping, field="away_mode")),
            *[({"type": "binary", "instance": index, "category": "diagnostic", "label": label, "access": ["read"]},
               {"value": error in errors}, dict(mapping, field=error)) for index, (error, label) in enumerate(CURY_ERRORS, 2)]]))
    return channels


def infrared_items(status, config, events):
    """The IR transmitter and receiver: the codes saved on the device (ircode:N) as buttons, and what it heard last
    (when it is told to pass raw codes on), which can be sent again."""
    if "ir" not in status and "ir" not in config:
        return []
    mapping = {"component": "ir", "id": 0}
    items = []
    for key in sorted((key for key in set(status) | set(config) if re.fullmatch(r"ircode:\d+", key)), key=lambda key: int(key[7:])):
        own = config.get(key) or {}
        name = own.get("name") if isinstance(own.get("name"), str) and own.get("name") else "IR code %s" % key[7:]
        items.append(({"type": "button", "instance": len(items) + 2, "label": name[:80]}, {}, {"component": "ircode", "id": int(key[7:])}))
    timings = (events.get("ir:0") or {}).get("timings")
    items.append(({"type": "button", "instance": 1, "label": "Send the last heard code again"}, {"available": bool(timings)},
                  dict(mapping, action="repeat", timings=timings)))
    items.append(({"type": "event", "events": [IR_EVENT]}, {"event": None, "count": 0, "at": None}, mapping))
    listens = (config.get("ir") or {}).get("raw_receive")
    if isinstance(listens, bool):
        items.append(({"type": "binary", "category": "config", "label": "Listen to remote controls", "access": ["read", "write"]},
                      {"value": listens}, dict(mapping, setting="raw_receive")))
    return items


# The virtual components a maker's own service gives a meaning ("role"): what they are called here, and the unit when
# the device tells none.
ROLES = {"anti_freeze": ("Frost protection", None), "child_lock": ("Child lock", None), "enable": ("Thermostat on", None),
         "start_charging": ("Charging", None), "current_limit": ("Charging current limit", "A"),
         "target_temperature": ("Target temperature", "°C"), "target_humidity": ("Target humidity", "%"),
         "current_temperature": ("Temperature", "°C"), "current_humidity": ("Humidity", "%"),
         "average_temperature": ("Average temperature", "°C"), "last_precipitation": ("Rain in the last 24 hours", "mm"),
         "flow_rate": ("Water flow", "m³/min"), "water_pressure": ("Water pressure", "kPa"),
         "water_temperature": ("Water temperature", "°C"), "work_state": ("Charger state", None),
         "energy_charge": ("Energy of this charging", "kWh"), "time_charge": ("Time of this charging", "min"),
         "has_power": ("External power", None), "open": ("Open valve", None), "close": ("Close valve", None),
         "fan_speed": ("Fan speed", None), "working_mode": ("Working mode", None), "active_sequence": ("Watering sequence", None),
         "state": ("Valve open", None), "position": ("Valve opening", "%")}
UNITS = {"m3": "m³", "m3/min": "m³/min", "mm/m2": "mm"}  # as the makers' services write them -> as they are read
ROLE_MODES = {"cool": "cool", "dry": "dry", "heat": "heat", "floor_heating": "heat", "ventilation": "fan_only"}
CHARGER_ROLES = ("start_charging", "current_limit", "work_state", "energy_charge", "time_charge")


def role_of(own):
    return own["role"] if isinstance(own, dict) and isinstance(own.get("role"), str) else ""


def role_channels(status, config):
    """What a maker's service builds from virtual components, as one thing: a thermostat (target temperature and an
    "enable"), a car charger, a water meter -> (the virtual components' keys used up, the channels)."""
    keys = {role_of(own): key for key, own in sorted(config.items(), reverse=True) if role_of(own) and VIRTUAL_KEY.fullmatch(key)}
    value = lambda role: (status.get(keys.get(role)) or {}).get("value")
    used, channels = set(), []
    if "target_temperature" in keys and "enable" in keys:
        own = config[keys["target_temperature"]]
        working = [mode for mode in (config.get(keys.get("working_mode")) or {}).get("options") or [] if mode in ROLE_MODES]
        modes = {}
        for mode in working:
            modes.setdefault(ROLE_MODES[mode], mode)
        fans = [speed for speed in (config.get(keys.get("fan_speed")) or {}).get("options") or []
                if isinstance(speed, str) and ENUM_ID.fullmatch(speed)]
        limits = {"min": max(5, _number(own.get("min")) or 5), "max": min(35, _number(own.get("max")) or 35),
                  "step": _number(_ui(own).get("step")) or 0.5}
        on = bool(value("enable"))
        roles = {role: int(key.split(":")[1]) for role, key in keys.items()}
        state = {"on": on, "mode": (ROLE_MODES.get(value("working_mode")) if modes else "heat") if on else "off",
                 "target_temperature": _number(value("target_temperature")), "current_temperature": _number(value("current_temperature"))}
        if fans:
            state["fan_mode"] = value("fan_speed") if value("fan_speed") in fans else None
        taken = ["target_temperature", "enable", "current_temperature"] + (["working_mode"] if modes else []) + (["fan_speed"] if fans else [])
        used |= {keys[role] for role in taken if role in keys}
        items = [({"type": "climate", "modes": ["off"] + (list(modes) or ["heat"]), **limits, **({"fan_modes": fans} if fans else {})},
                  state, {"component": "role_thermostat", "id": 0, "roles": roles, "modes": modes})]
        if "current_humidity" in keys:
            used.add(keys["current_humidity"])
            items.append(({"type": "sensor:humidity"}, {"value": _number(value("current_humidity"))},
                          {"component": "number", "id": roles["current_humidity"]}))
        channels.append((None, "thermostat", "Thermostat", _with(items, used, status, config, keys, ("target_humidity", "anti_freeze", "child_lock"))))
    if "start_charging" in keys:
        channels.append((None, "charger", "Charger", _with([], used, status, config, keys, CHARGER_ROLES)))
    for key in sorted(key for key, own in config.items() if re.fullmatch(r"object:2\d\d", key) and role_of(own)):
        data = (status.get(key) or {}).get("value")
        data = data if isinstance(data, dict) else {}
        mapping = {"component": "object", "id": int(key[7:])}
        kilo = lambda number: None if _number(number) is None else round(number * 1000, 1)
        if role_of(config[key]) == "phase_info":  # powers in kW, energies in kWh
            for phase in PHASES:
                part = data.get("phase_" + phase)
                if isinstance(part, dict):
                    channels.append((None, "%s %s" % (key, phase), "Phase %s" % phase.upper(), [({"type": "power_meter"}, {
                        **NO_METER, "power": kilo(part.get("power")), "voltage": _number(part.get("voltage")),
                        "current": _number(part.get("current"))}, dict(mapping, phase=phase))]))
            energy = _number(data.get("total_act_energy"))
            channels.append((None, key, "Total", [({"type": "power_meter"}, {
                **NO_METER, "power": kilo(data.get("total_power")), "current": _number(data.get("total_current")),
                "energy": energy if energy is not None else _number((data.get("counter") or {}).get("total"))}, dict(mapping, phase="total"))]))
        elif role_of(config[key]) == "water_consumption":
            channels.append((None, key, "Water meter", [(*_reading("Water used", (data.get("counter") or {}).get("total"), "m³"),
                                                         dict(mapping, field="counter"))]))
    return used, channels


NO_METER = dict.fromkeys(("power", "voltage", "current", "power_factor", "frequency", "apparent_power", "energy", "returned_energy"))


def _with(items, used, status, config, keys, roles):
    """The items with the virtual components of these roles after them (used up), numbered by type."""
    own = {keys[role] for role in roles if role in keys}
    others = {key for key in list(status) + list(config) if key not in own}
    more = virtual_items(status, config, others)
    used |= own
    return items + more


def role_thermostat_calls(mapping, values):
    """A thermostat made of virtual components -> its calls, in order (the mode before it is switched on)."""
    roles, calls = mapping["roles"], []
    mode = values.get("mode")
    if mode not in (None, "off") and mapping["modes"]:
        calls.append(("Enum.Set", {"id": roles["working_mode"], "value": mapping["modes"][mode]}))
    if values.get("fan_mode") is not None:
        calls.append(("Enum.Set", {"id": roles["fan_speed"], "value": values["fan_mode"]}))
    if values.get("target_temperature") is not None:
        calls.append(("Number.Set", {"id": roles["target_temperature"], "value": values["target_temperature"]}))
    if mode is not None or "on" in values:
        calls.append(("Boolean.Set", {"id": roles["enable"], "value": mode != "off" if mode is not None else bool(values["on"])}))
    return calls or None


def air_command(mapping, values):
    """The fan's and the scent diffuser's settings -> (method, params)."""
    kind, field, params = mapping["component"], mapping.get("field"), {"id": mapping["id"]}
    if kind == "fan":
        if "on" in values:
            return "Fan.Set", dict(params, mode="manual", on=bool(values["on"]))
        if field == "speed":  # a speed of its own is the manual mode
            return "Fan.Set", dict(params, mode="manual", on=values["value"] > 0, **({"speed": int(values["value"])} if values["value"] else {}))
        if field == "mode":
            return "Fan.Set", dict(params, mode=values["value"], **({"on": True} if values["value"] == "manual" else {}))
        return ("Fan.Boost" if values["value"] else "Fan.StopBoost"), params
    if mapping.get("slot"):
        params["slot"] = mapping["slot"]
        if "on" in values:
            return "Cury.Set", dict(params, on=bool(values["on"]))
        if field == "intensity":
            return "Cury.Set", dict(params, intensity=int(values["value"]))
        return ("Cury.Boost" if values["value"] else "Cury.StopBoost"), params
    if field == "away_mode":
        return "Cury.SetAwayMode", dict(params, on=bool(values["value"]))
    return "Cury.SetMode", dict(params, mode=None if values["value"] == "none" else values["value"])


def _ui(own):
    meta = own.get("meta") if isinstance(own.get("meta"), dict) else {}
    return meta.get("ui") if isinstance(meta.get("ui"), dict) else {}


def enum_ids(options):
    """A virtual enum's options -> the ids its capability takes (an option that is not a plain id, e.g. one with
    accents or spaces, gets "option_N"; the command maps it back)."""
    return [option if isinstance(option, str) and ENUM_ID.fullmatch(option) else "option_%d" % (index + 1)
            for index, option in enumerate(options)]


def virtual_items(status, config, used=()):
    """The virtual components (boolean, number, text, enum, button; ids 200-299) as generic capabilities, in the
    order of their keys. A "label" view only shows (as the device's own page does); the others can be set. A maker's
    own component (its owner is a service) is called by its role; what is "used" is shown elsewhere."""
    keys = sorted({key for key in list(status) + list(config) if VIRTUAL_KEY.fullmatch(key) and key not in used},
                  key=lambda key: (VIRTUAL.index(key.split(":")[0]), int(key.split(":")[1])))
    items, counts = [], {}
    for key in keys:
        kind, number = key.split(":")[0], int(key.split(":")[1])
        part, own = status.get(key) or {}, config.get(key) or {}
        ui = _ui(own)
        role = role_of(own)
        # A water valve or an irrigation zone is a virtual component with a role (as the HA reads them).
        own_label = "Irrigation zone %d" % (int(role[4:]) + 1) if re.fullmatch(r"zone\d", role) else ROLES.get(role, (None,))[0]
        label = own.get("name") if isinstance(own.get("name"), str) and own.get("name") else own_label or "%s %d" % (kind, number)
        if own_label and str(own.get("owner") or "").startswith("service"):
            label = own_label
        access = ["read"] if ui.get("view") == "label" else ["read", "write"]
        mapping = {"component": kind, "id": number}
        spec = {"label": label[:80], "access": access}
        value = part.get("value")
        if kind == "boolean":
            spec["type"], state = "binary", {"value": bool(value)}
        elif kind == "number":
            spec["type"], state = "number", {"value": _number(value)}
            if ui.get("view") == "slider" and _number(own.get("min")) is not None and _number(own.get("max")) is not None:
                spec.update(min=own["min"], max=own["max"])
                if _number(ui.get("step")):
                    spec["step"] = ui["step"]
            if isinstance(ui.get("unit"), str) and 0 < len(ui["unit"]) <= 16:
                spec["unit"] = UNITS.get(ui["unit"], ui["unit"])
            elif ROLES.get(role, (None, None))[1]:
                spec["unit"] = ROLES[role][1]
                if role == "position":
                    spec.update(min=0, max=100, step=1)
        elif kind == "text":
            spec["type"], state = "text", {"value": value if isinstance(value, str) else None}
        elif kind == "enum":
            options = [option for option in own.get("options") or [] if isinstance(option, str)][:32]
            ids = enum_ids(options)
            spec.update(type="enum", values=ids)
            state = {"value": ids[options.index(value)] if value in options else None}
            titles = _ui(own).get("titles")
            if isinstance(titles, dict) and role != "work_state":  # the charger's states have words of our own
                titles = {ids[index]: titles[option][:80] for index, option in enumerate(options)
                          if isinstance(titles.get(option), str) and titles[option]}
                if titles:
                    spec["titles"] = titles
            mapping["options"] = options
            if not ids:
                continue
        else:  # a virtual button: pressed from here (its single push)
            spec = {"type": "button", "label": label[:80]}
            state = {}
        counts[spec["type"]] = counts.get(spec["type"], 0) + 1
        spec["instance"] = counts[spec["type"]]
        items.append((spec, state, mapping))
    return items


def script_items(status, config):
    """The device's scripts: each runs or stands (a switch: on starts it, off stops it), named as on the device."""
    items = []
    for index, key in enumerate(sorted((key for key in status if SCRIPT_KEY.fullmatch(key)), key=lambda key: int(key[7:])), 1):
        number = int(key[7:])
        own = config.get(key) or {}
        name = own.get("name") if isinstance(own.get("name"), str) and own.get("name") else "Script %d" % number
        items.append(({"type": "binary", "instance": index, "category": "config", "label": ("Running: " + name)[:80],
                       "access": ["read", "write"]}, {"value": bool((status.get(key) or {}).get("running"))},
                      {"component": "script", "id": number}))
    return items


def plug_items(config):
    """A plug's or a power strip's own settings (PLUGS_UI, POWERSTRIP_UI): its LEDs, the night mode, its buttons."""
    panel, ui = next(((name, config.get(key)) for name in LED_PANELS for key in (name, name + ":0")
                      if isinstance(config.get(key), dict)), (None, None))
    if ui is None:
        return []
    leds = ui.get("leds") if isinstance(ui.get("leds"), dict) else {}
    night = leds.get("night_mode") if isinstance(leds.get("night_mode"), dict) else {}
    controls = ui.get("controls") if isinstance(ui.get("controls"), dict) else {}
    mapping = {"component": panel, "id": 0}
    items = []
    if leds.get("mode") in LED_MODES:
        items.append(({"type": "enum", "category": "config", "label": "LED ring" if panel == "plugs_ui" else "LED indicators",
                       "access": ["read", "write"], "values": LED_MODES}, {"value": leds["mode"]}, dict(mapping, setting="leds.mode")))
    if isinstance(night.get("enable"), bool):
        items.append(({"type": "binary", "instance": 2, "category": "config", "label": "LED night mode",
                       "access": ["read", "write"]}, {"value": night["enable"]}, dict(mapping, setting="leds.night_mode.enable")))
    for number in range(8):
        button = controls.get("switch:%d" % number)
        if isinstance(button, dict) and button.get("in_mode") in ("momentary", "detached"):
            label = "Button locked (the plug's button does not switch)" if panel == "plugs_ui" else "Button %d locked" % (number + 1)
            items.append(({"type": "binary", "instance": 3 + number, "category": "config", "label": label,
                           "access": ["read", "write"]}, {"value": button["in_mode"] == "detached"},
                          dict(mapping, id=number, setting="controls.button_lock")))
    return items


def lora_part(status):
    """The LoRa add-on's (key, state), or (None, {})."""
    key = next((key for key in sorted(status) if re.fullmatch(r"lora(:\d+)?", key)), None)
    return key, status.get(key) or {}


def _new_version(updates, stage):
    return (((updates or {}).get(stage) or {}).get("version") or None) if isinstance(updates, dict) else None


def firmware_items(status):
    """The device's beta firmware, its access point, its cloud link, its free storage, and a LoRa add-on's firmware."""
    sys, wifi, cloud, storage = (status.get(key) or {} for key in ("sys", "wifi", "cloud", "storage"))
    device = {"component": "sys", "id": 0}
    diagnostic = {"category": "diagnostic", "access": ["read"]}
    items = [({"type": "text", "instance": 2, "label": "Available beta firmware", **diagnostic},
              {"value": _new_version(sys.get("available_updates"), "beta")}, dict(device, field="beta")),
             ({"type": "button", "instance": 3, "category": "config", "label": "Update to the beta firmware", "confirm": True},
              {"available": bool(_new_version(sys.get("available_updates"), "beta"))},
              dict(device, action="update_beta"))]
    if "bssid" in wifi:
        items.append(({"type": "text", "instance": 3, "label": "Wi-Fi access point", **diagnostic},
                      {"value": wifi["bssid"] if isinstance(wifi["bssid"], str) else None}, dict(device, field="bssid")))
    if isinstance(cloud.get("connected"), bool):
        items.append(({"type": "binary", "instance": 20, "label": "Connected to the Shelly cloud", **diagnostic},
                      {"value": cloud["connected"]}, dict(device, field="cloud")))
    free = _number(storage.get("fs_free")) if storage.get("present") else _number(sys.get("fs_free"))
    if free is not None:
        items.append((*_reading("Free storage", round(free / 1024), "kB", 1, "diagnostic"), dict(device, field="fs_free")))
    key, lora = lora_part(status)
    if key:
        version = lora.get("fw_version")
        items += [({"type": "text", "instance": 4, "label": "LoRa module firmware", **diagnostic},
                   {"value": str(version) if version else None}, dict(device, field="lora")),
                  ({"type": "text", "instance": 5, "label": "Available LoRa firmware", **diagnostic},
                   {"value": _new_version(lora.get("available_updates"), "stable")}, dict(device, field="lora_update")),
                  ({"type": "button", "instance": 4, "category": "config", "label": "Update the LoRa module"},
                   {"available": bool(_new_version(lora.get("available_updates"), "stable"))},
                   dict(device, action="update_lora"))]
    return items


def setting_call(mapping, value):
    """A setting (Shelly.GetConfig) changed from here -> (method, params)."""
    kind, number, setting = mapping["component"], mapping.get("id", 0), mapping["setting"]
    if kind in LED_PANELS:
        method = kind.upper() + ".SetConfig"
        if setting == "leds.mode":
            return method, {"config": {"leds": {"mode": value}}}
        if setting == "leds.night_mode.enable":
            return method, {"config": {"leds": {"night_mode": {"enable": bool(value)}}}}
        if setting == "controls.button_lock":
            return method, {"config": {"controls": {"switch:%d" % number: {"in_mode": "detached" if value else "momentary"}}}}
        return None
    if kind == "ir" and setting == "raw_receive":
        return "IR.SetConfig", {"config": {"raw_receive": bool(value)}}
    if kind in ("switch", "cover") and setting in ("initial_state", "in_locked"):
        return kind.capitalize() + ".SetConfig", {"id": number, "config": {setting: value}}
    return None


def device_items(status, config=None):
    """The device's own diagnostics and buttons: signal, uptime, a restart it waits for, a new firmware; a plug's
    own settings."""
    sys = status.get("sys") or {}
    wifi = status.get("wifi") or {}
    update = ((sys.get("available_updates") or {}).get("stable") or {}).get("version")
    device = {"component": "sys", "id": 0}
    return [
        ({"type": "sensor:signal", "category": "diagnostic"}, {"value": _number(wifi.get("rssi"))}, dict(device, field="rssi")),
        ({"type": "sensor:uptime", "category": "diagnostic"}, {"value": _number(sys.get("uptime"))}, dict(device, field="uptime")),
        ({"type": "binary", "category": "diagnostic", "label": "Waiting for a restart", "access": ["read"]},
         {"value": bool(sys.get("restart_required"))}, dict(device, field="restart_required")),
        ({"type": "text", "category": "diagnostic", "label": "Available firmware", "access": ["read"]},
         {"value": update}, dict(device, field="update")),
        ({"type": "button", "instance": 1, "category": "config", "label": "Restart"}, {}, dict(device, action="reboot")),
        ({"type": "button", "instance": 2, "category": "config", "label": "Update firmware"}, {}, dict(device, action="update")),
    ] + firmware_items(status) + plug_items(config or {})


def command_for(mapping, values=None, action=None):
    """A capability command on a component -> (method, params); None when the component cannot do it."""
    kind, number = mapping.get("component"), mapping.get("id", 0)
    if mapping.get("gen1"):  # first: a Gen1 device restarts and updates over its own HTTP API (/reboot, /ota)
        return gen1_command(mapping, values, action)
    if mapping.get("action") == "reboot" and action == "press":
        return "Shelly.Reboot", {}
    if mapping.get("action") == "update" and action == "press":
        return "Shelly.Update", {"stage": "stable"}
    if mapping.get("action") == "update_beta" and action == "press":
        return "Shelly.Update", {"stage": "beta"}
    if mapping.get("action") == "update_lora" and action == "press":
        return "AddOn.Update", {"timeout": 600}
    if kind == "ircode" and action == "press":
        return "IRCode.Emit", {"id": number, "repeats": 1, "after": 0}
    if mapping.get("action") == "repeat" and action == "press":
        return ("IR.EmitRaw", {"timings": mapping["timings"], "freq": 38000, "repeats": 0}) if mapping.get("timings") else None
    if kind == "role_thermostat" and values:
        return role_thermostat_calls(mapping, values)
    if kind in ("fan", "cury") and values:
        return air_command(mapping, values)
    if mapping.get("setting"):
        if not values or len(values) != 1 or "value" not in values:
            return None
        return setting_call(mapping, values["value"])
    if kind == "button" and action == "press":
        return "Button.Trigger", {"id": number, "event": "single_push"}
    if kind == "ledstrip" and mapping.get("action") == "next_effect":
        return ("LedStrip.NextEffect", {"id": number}) if action == "press" else None
    if kind == "smoke" and mapping.get("action") == "mute" and action == "press":
        return "Smoke.Mute", {"id": number}
    if kind == "thermostat" and values:
        config = {}
        if "mode" in values:
            config["enable"] = values["mode"] != "off"
        if "on" in values:
            config["enable"] = bool(values["on"])
        if values.get("target_temperature") is not None:
            config["target_C"] = values["target_temperature"]
        return ("Thermostat.SetConfig", {"id": number, "config": config}) if config else None
    if kind == "blutrv" and mapping.get("action") == "calibrate" and action == "press":
        return "BluTRV.Call", {"id": number, "method": "Trv.Calibrate", "params": {"id": 0}}
    if kind == "blutrv" and mapping.get("action") == "update_trv" and action == "press":
        return "BluTrv.UpdateFirmware", {"id": number}
    if kind == "blutrv" and mapping.get("field") == "external" and values:
        return "BluTRV.Call", {"id": number, "method": "Trv.SetExternalTemperature", "params": {"id": 0, "t_C": values["value"]}}
    if kind == "blutrv" and mapping.get("field") == "set_pos" and values:
        return "BluTRV.Call", {"id": number, "method": "Trv.SetPosition", "params": {"id": 0, "pos": int(values["value"])}}
    if kind == "blutrv" and values and values.get("target_temperature") is not None:
        return "BluTRV.Call", {"id": number, "method": "Trv.SetTarget", "params": {"id": 0, "target_C": values["target_temperature"]}}
    if kind == "cover":
        if action in ("open", "close", "stop"):
            return "Cover." + action.capitalize(), {"id": number}
        params = {"id": number}
        if values and values.get("position") is not None:
            params["pos"] = int(values["position"])
        if values and values.get("tilt") is not None:
            params["slat_pos"] = int(values["tilt"])
        return ("Cover.GoToPosition", params) if len(params) > 1 else None
    if action is not None or not values:
        return None
    if kind == "switch" and "on" in values:
        return "Switch.Set", {"id": number, "on": bool(values["on"])}
    if kind == "cb" and "on" in values:
        return "CB.Set", {"id": number, "output": bool(values["on"])}
    if kind == "script" and "value" in values:
        return ("Script.Start" if values["value"] else "Script.Stop"), {"id": number}
    if kind in ("boolean", "number", "text") and "value" in values:
        return kind.capitalize() + ".Set", {"id": number, "value": values["value"]}
    if kind == "enum" and "value" in values:
        options = mapping.get("options") or []
        ids = enum_ids(options)
        if values["value"] not in ids:
            return None
        return "Enum.Set", {"id": number, "value": options[ids.index(values["value"])]}
    if kind == "ledstrip":
        return ledstrip_command(mapping, values)
    if kind in ("light", "cct", "rgb", "rgbw", "rgbcct"):
        params = {"id": number}
        if "on" in values:
            params["on"] = bool(values["on"])
        if "brightness" in values:
            params["brightness"] = int(values["brightness"])
        if kind == "cct" and "color_temp" in values:
            params["ct"] = int(values["color_temp"])
        if kind == "rgbcct" and "color_temp" in values:
            low, high = mapping.get("ct_range") or CT_RANGE
            params.update(mode="cct", ct=max(low, min(high, int(values["color_temp"]))))
        if kind in ("rgb", "rgbw", "rgbcct") and "color" in values:
            params["rgb"] = _rgb(values["color"])
            if kind == "rgbcct":  # a colour and a white together: the colour wins
                params["mode"] = "rgb"
                params.pop("ct", None)
        if kind == "rgbw" and "white" in values:
            params["white"] = round(values["white"] * 255 / 100)
        method = {"light": "Light.Set", "cct": "CCT.Set", "rgb": "RGB.Set", "rgbw": "RGBW.Set", "rgbcct": "RGBCCT.Set"}[kind]
        return (method, params) if len(params) > 1 else None
    return None


def component_state(status, capability, mapping):
    """One capability's state by a models.json mapping ({"component", "id"}) – kept for the editor's checks."""
    for _, _, _, items in channels_from(status):
        for spec, state, own in items:
            if spec["type"] == capability and own.get("component") == mapping.get("component", "switch") \
                    and own.get("id") == mapping.get("id", 0) and "phase" not in own and "field" not in own:
                return state
    return None


def merge_status(status, update):
    """A NotifyStatus (only what changed, by component) laid over the last full status."""
    merged = dict(status or {})
    for key, value in (update or {}).items():
        if key == "ts":
            continue
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            part = dict(merged[key])
            for field, item in value.items():
                part[field] = dict(part[field], **item) if isinstance(item, dict) and isinstance(part.get(field), dict) else item
            merged[key] = part
        else:
            merged[key] = value
    return merged


def events_from(params):
    """A NotifyEvent's params -> [(component key, event, ts)] of the button events (the others are left alone)."""
    found = []
    for item in (params or {}).get("events") or []:
        if isinstance(item, dict) and item.get("event") in BUTTON_EVENTS and isinstance(item.get("component"), str):
            found.append((item["component"], item["event"], _number(item.get("ts"))))
        elif isinstance(item, dict) and item.get("event") == IR_EVENT and item.get("component") == "ir" and valid_timings(item.get("timings")):
            found.append(("ir:0", IR_EVENT, _number(item.get("ts")), list(item["timings"])))
    return found


def valid_timings(timings):
    """A raw IR code: its marks and spaces in microseconds."""
    return isinstance(timings, list) and 0 < len(timings) <= 2000 and all(type(item) is int and abs(item) < 1000000 for item in timings)


def from_mdns(records):
    """The mDNS answers of one machine -> {"id", "ip", "app", "gen", "ver"} of a Shelly, or None."""
    found = {"txt": {}}
    for ip, name, kind, value in records:
        if kind == "PTR" and name == SERVICE:
            found["id"] = value.split(".")[0]
            found["ip"] = ip
        elif kind == "TXT" and name.endswith("." + SERVICE) and isinstance(value, dict):
            found["txt"].update(value)
            found.setdefault("id", name.split(".")[0])
            found.setdefault("ip", ip)
    if not valid_device_id(found.get("id")):
        return None
    txt = found["txt"]
    return {"id": found["id"], "ip": found["ip"], "app": txt.get("app"), "gen": txt.get("gen"), "ver": txt.get("ver")}


# ---- Gen1 (HTTP /shelly, /status, /settings, /relay, /roller, /light, /color, /white, /valve; CoIoT push) ------

GEN1_INPUT_EVENTS = {"S": "single_push", "SS": "double_push", "SSS": "triple_push", "L": "long_push",
                     "SL": "long_push", "LS": "long_push"}
GEN1_ROLLER_STATES = {"open": "opening", "close": "closing"}
GEN1_ALARMS = ("mild", "heavy")
COIOT_GROUP, COIOT_PORT, COIOT_DEVICE_OPTION = "224.0.1.187", 5683, 3332


def is_gen1(status):
    """A Gen1 /status (relays[], meters[], lights[]…, no component keys) rather than a Gen2+ Shelly.GetStatus."""
    return isinstance(status, dict) and ("wifi_sta" in status or "relays" in status or "lights" in status) \
        and not any(COMPONENT.fullmatch(key) for key in status)


def _gen1_meter(meter):
    if not isinstance(meter, dict):
        return None
    total = meter.get("total")
    return {"power": _number(meter.get("power")), "voltage": None, "current": None, "power_factor": None,
            "frequency": None, "apparent_power": None,
            # A meter's total is in watt-minutes (relays) – an emeter's in watt-hours.
            "energy": round(total / 60000, 3) if type(total) in (int, float) else None, "returned_energy": None}


def _gen1_name(settings, group, index, fallback=None):
    entries = settings.get(group) if isinstance(settings.get(group), list) else []
    name = (entries[index] or {}).get("name") if index < len(entries) and isinstance(entries[index], dict) else None
    return name if isinstance(name, str) and name else fallback


def gen1_channels(status, settings=None, events=None):
    """A Gen1 /status (and /settings) -> the same channels as channels_from: relays or rollers, lights, meters,
    inputs, sensors, a gas detector with its valve; the device's own channel last."""
    settings = settings or {}
    events = events or {}
    channels = []
    meters = status.get("meters") if isinstance(status.get("meters"), list) else []
    for index, relay in enumerate(status.get("relays") or []):
        if not isinstance(relay, dict):
            continue
        mapping = {"gen1": "relay", "component": "relay", "id": index}
        items = [({"type": "switch", "device_class": "outlet"}, {"on": relay.get("ison")}, mapping)]
        meter = _gen1_meter(meters[index]) if index < len(meters) else None
        if meter:
            items.append(({"type": "power_meter"}, meter, mapping))
        items.append(({"type": "text", "category": "diagnostic", "label": "Fault", "access": ["read"]},
                      {"value": "overpower" if relay.get("overpower") else None}, dict(mapping, field="errors")))
        channels.append((None, "relay:%d" % index, _gen1_name(settings, "relays", index), items))
    for index, roller in enumerate(status.get("rollers") or []):
        if not isinstance(roller, dict):
            continue
        mapping = {"gen1": "roller", "component": "roller", "id": index}
        position = roller.get("current_pos")
        position = position if type(position) is int and 0 <= position <= 100 else None
        state = GEN1_ROLLER_STATES.get(roller.get("state")) or (
            "open" if position == 100 else "closed" if position == 0 else "stopped")
        items = [({"type": "cover", "device_class": "shutter"}, {"position": position, "state": state, "tilt": None}, mapping)]
        meter = _gen1_meter(meters[index]) if index < len(meters) else {"power": _number(roller.get("power"))}
        if meter and meter.get("power") is not None:
            items.append(({"type": "power_meter"}, dict({key: None for key in ("voltage", "current", "power_factor", "frequency",
                                                                                  "apparent_power", "energy", "returned_energy")}, **meter), mapping))
        channels.append((None, "roller:%d" % index, _gen1_name(settings, "rollers", index), items))
    color = settings.get("mode") == "color" or any(isinstance(light, dict) and "red" in light for light in status.get("lights") or [])
    for index, light in enumerate(status.get("lights") or []):
        if not isinstance(light, dict):
            continue
        if color:
            mode, kind = "rgbw", "color"
            state = {"on": light.get("ison"), "brightness": max(1, int(light.get("gain") or 1)), "color_mode": "rgbw",
                     "color": _hex([light.get("red"), light.get("green"), light.get("blue")]),
                     "white": round((_number(light.get("white")) or 0) * 100 / 255)}
        elif "temp" in light:
            mode, kind = "color_temp", "white"
            state = {"on": light.get("ison"), "brightness": max(1, int(light.get("brightness") or 1)), "color_mode": mode,
                     "color_temp": _number(light.get("temp")) or 4000}
        else:
            mode, kind = "brightness", "light"
            state = {"on": light.get("ison"), "brightness": max(1, int(light.get("brightness") or 1)), "color_mode": mode}
        mapping = {"gen1": kind, "component": "light", "id": index}
        items = [({"type": "light", "color_modes": [mode]}, state, mapping)]
        meter = _gen1_meter(meters[index]) if index < len(meters) else None
        if meter:
            items.append(({"type": "power_meter"}, meter, mapping))
        channels.append((None, "light:%d" % index, _gen1_name(settings, "lights", index), items))
    for index, emeter in enumerate(status.get("emeters") or []):
        if not isinstance(emeter, dict):
            continue
        state = {"power": _number(emeter.get("power")), "voltage": _number(emeter.get("voltage")),
                 "current": _number(emeter.get("current")), "power_factor": _number(emeter.get("pf")), "frequency": None,
                 "apparent_power": None, "energy": _kwh(emeter.get("total")), "returned_energy": _kwh(emeter.get("total_returned"))}
        channels.append((None, "emeter:%d" % index, _gen1_name(settings, "emeters", index, "Phase %d" % (index + 1)),
                         [({"type": "power_meter"}, state, {"gen1": "emeter", "component": "emeter", "id": index})]))
    for index, entry in enumerate(status.get("inputs") or []):
        if not isinstance(entry, dict) or not settings.get("inputs"):
            continue  # a relay's or a light's own switch input is not a channel of its own (an i3's inputs are)
        mapping = {"gen1": "input", "component": "input", "id": index}
        known = events.get("input:%d" % index) or {"event": None, "count": 0, "at": None}
        channels.append((None, "input:%d" % index, _gen1_name(settings, "inputs", index, "Input %d" % (index + 1)),
                         [({"type": "event", "events": BUTTON_EVENTS}, dict(known), mapping),
                          ({"type": "binary", "label": "Input state", "access": ["read"]}, {"value": bool(entry.get("input"))},
                           dict(mapping, field="input"))]))
    sensors = []
    sensor = status.get("sensor") if isinstance(status.get("sensor"), dict) else {}
    if "state" in sensor:
        sensors.append(({"type": "sensor:contact"}, {"value": sensor["state"] == "open"}, {"gen1": "sensor", "field": "state"}))
    if "motion" in sensor:
        sensors.append(({"type": "sensor:motion"}, {"value": bool(sensor["motion"])}, {"gen1": "sensor", "field": "motion"}))
    tmp = status.get("tmp") if isinstance(status.get("tmp"), dict) else None
    if tmp and (tmp.get("is_valid", True)) and not status.get("relays") and not status.get("lights"):
        sensors.append(({"type": "sensor:temperature"}, {"value": _number(tmp.get("tC", tmp.get("value")))}, {"gen1": "tmp"}))
    if isinstance(status.get("hum"), dict):
        sensors.append(({"type": "sensor:humidity"}, {"value": _number(status["hum"].get("value"))}, {"gen1": "hum"}))
    if isinstance(status.get("lux"), dict):
        sensors.append(({"type": "sensor:illuminance"}, {"value": _number(status["lux"].get("value"))}, {"gen1": "lux"}))
    if isinstance(status.get("flood"), bool):
        sensors.append(({"type": "sensor:leak"}, {"value": status["flood"]}, {"gen1": "flood"}))
    if isinstance(status.get("smoke"), bool):
        sensors.append(({"type": "sensor:smoke"}, {"value": status["smoke"]}, {"gen1": "smoke"}))
    gas = status.get("gas_sensor") if isinstance(status.get("gas_sensor"), dict) else None
    if gas:
        sensors.append(({"type": "sensor:gas"}, {"value": gas.get("alarm_state") in GEN1_ALARMS}, {"gen1": "gas"}))
        concentration = status.get("concentration") if isinstance(status.get("concentration"), dict) else {}
        sensors.append(({"type": "sensor:gas_concentration"}, {"value": _number(concentration.get("ppm"))
                                                                 if concentration.get("is_valid", True) else None}, {"gen1": "gas"}))
        sensors.append(({"type": "text", "category": "diagnostic", "label": "Sensor state", "access": ["read"]},
                        {"value": gas.get("sensor_state")}, {"gen1": "gas", "field": "sensor_state"}))
    if isinstance(status.get("bat"), dict):
        sensors.append(({"type": "sensor:battery"}, {"value": _number(status["bat"].get("value"))}, {"gen1": "bat"}))
    if sensors:
        channels.append((None, "sensors", None, sensors))
    for index, valve in enumerate(status.get("valves") or []):
        if isinstance(valve, dict) and valve.get("state") not in (None, "not_connected"):
            mapping = {"gen1": "valve", "component": "valve", "id": index}
            channels.append((None, "valve:%d" % index, "Gas valve", [
                ({"type": "binary", "label": "Valve open", "access": ["read", "write"]},
                 {"value": valve.get("state") in ("opened", "opening")}, mapping),
                ({"type": "text", "category": "diagnostic", "label": "Valve state", "access": ["read"]},
                 {"value": valve.get("state")}, dict(mapping, field="state"))]))
    channels.append((DEVICE_CHANNEL, "device", None, gen1_device_items(status)))
    numbered = []
    for index, (number, label, name, items) in enumerate(channels, 1):
        numbered.append((number or index, label, name, items))
    return numbered


def gen1_device_items(status):
    device = {"gen1": "device"}
    update = status.get("update") if isinstance(status.get("update"), dict) else {}
    items = [
        ({"type": "sensor:signal", "category": "diagnostic"}, {"value": _number((status.get("wifi_sta") or {}).get("rssi"))},
         dict(device, field="rssi")),
        ({"type": "sensor:uptime", "category": "diagnostic"}, {"value": _number(status.get("uptime"))}, dict(device, field="uptime")),
        ({"type": "text", "category": "diagnostic", "label": "Available firmware", "access": ["read"]},
         {"value": update.get("new_version") if update.get("has_update") else None}, dict(device, field="update")),
        ({"type": "button", "instance": 1, "category": "config", "label": "Restart"}, {}, dict(device, action="reboot")),
        ({"type": "button", "instance": 2, "category": "config", "label": "Update firmware"}, {}, dict(device, action="update")),
    ]
    if _number(status.get("temperature")) is not None:
        items.insert(0, ({"type": "sensor:temperature", "category": "diagnostic"}, {"value": status["temperature"]},
                         dict(device, field="temperature")))
    return items


def gen1_command(mapping, values=None, action=None):
    """A capability command on a Gen1 device -> (path, params) of its HTTP GET; None when it cannot do it."""
    kind, number = mapping.get("gen1"), mapping.get("id", 0)
    if kind == "device" and action == "press":
        return {"reboot": ("/reboot", {}), "update": ("/ota", {"update": "true"})}.get(mapping.get("action"))
    if kind == "roller":
        if action in ("open", "close", "stop"):
            return "/roller/%d" % number, {"go": action}
        if values and values.get("position") is not None:
            return "/roller/%d" % number, {"go": "to_pos", "roller_pos": int(values["position"])}
        return None
    if action is not None or not values:
        return None
    if kind == "relay" and "on" in values:
        return "/relay/%d" % number, {"turn": "on" if values["on"] else "off"}
    if kind == "valve" and "value" in values:
        return "/valve/%d" % number, {"go": "open" if values["value"] else "close"}
    if kind in ("light", "color", "white"):
        params = {}
        if "on" in values:
            params["turn"] = "on" if values["on"] else "off"
        if "brightness" in values:
            params["gain" if kind == "color" else "brightness"] = int(values["brightness"])
        if kind == "white" and "color_temp" in values:
            params["temp"] = int(values["color_temp"])
        if kind == "color" and "color" in values:
            color = values["color"].lstrip("#")
            params.update(red=int(color[0:2], 16), green=int(color[2:4], 16), blue=int(color[4:6], 16))
        if kind == "color" and "white" in values:
            params["white"] = round(values["white"] * 255 / 100)
        return ("/%s/%d" % (kind, number), params) if params else None
    return None


def gen1_events(known, status):
    """New input presses of a Gen1 device (its inputs' event counters went up since the last read):
    {"input:N": {"event", "count", "at"}} updated in `known`; returns whether any came."""
    import time as _time
    came = False
    for index, entry in enumerate(status.get("inputs") or []):
        if not isinstance(entry, dict) or type(entry.get("event_cnt")) is not int:
            continue
        key = "input:%d" % index
        seen = known.setdefault(key, {"event": None, "count": 0, "at": None, "cnt": entry["event_cnt"]})
        if entry["event_cnt"] != seen.get("cnt"):
            seen.update(event=GEN1_INPUT_EVENTS.get(entry.get("event"), "single_push"), count=seen["count"] + 1,
                        at=_time.time(), cnt=entry["event_cnt"])
            came = True
    return came


def coiot_device(packet):
    """A CoIoT (CoAP) packet a Gen1 device multicasts -> the last 6 hex digits of its MAC (lower case), or None.
    The device's id is option 3332 ("SHSW-1#A1B2C3D4E5F6#2"); codes 30 (periodic status) and 69 (an answer)."""
    if not isinstance(packet, (bytes, bytearray)) or len(packet) < 4 or packet[0] >> 6 != 1 or packet[1] not in (30, 69):
        return None
    position, option = 4 + (packet[0] & 0x0F), 0
    while position < len(packet) and packet[position] != 0xFF:
        delta, length = packet[position] >> 4, packet[position] & 0x0F
        position += 1
        if delta == 15 or length == 15:
            return None
        values = []
        for nibble in (delta, length):
            if nibble == 13:
                values.append(packet[position] + 13)
                position += 1
            elif nibble == 14:
                values.append(int.from_bytes(packet[position:position + 2], "big") + 269)
                position += 2
            else:
                values.append(nibble)
        option += values[0]
        value = bytes(packet[position:position + values[1]])
        position += values[1]
        if option == COIOT_DEVICE_OPTION:
            parts = value.decode("utf-8", "replace").split("#")
            return parts[1][-6:].lower() if len(parts) > 1 and len(parts[1]) >= 6 else None
    return None


def coiot_packet(device_type, mac, payload=b"{}"):
    """A CoIoT status packet as a Gen1 device sends it (for the tests and the simulated devices)."""
    value = ("%s#%s#2" % (device_type, mac)).encode()
    first = COIOT_DEVICE_OPTION
    header = bytes([0x50, 30, 0, 1])
    option = bytes([0xE0 | (13 if len(value) < 269 else 14)]) + (first - 269).to_bytes(2, "big") + bytes([len(value) - 13]) + value
    return header + option + b"\xff" + payload


def gen1_from_mdns(records):
    """A Gen1 device's mDNS answers (an HTTP service named shelly<model>-<id>) -> {"id", "ip", "gen": 1}, or None."""
    for ip, name, kind, value in records:
        if kind == "PTR" and name == GEN1_SERVICE and isinstance(value, str):
            host = value.split(".")[0].lower()
            if DEVICE_ID.fullmatch(host) or GEN1_ID.fullmatch(host):
                return {"id": host, "ip": ip, "app": None, "gen": 1, "ver": None}
    return None
