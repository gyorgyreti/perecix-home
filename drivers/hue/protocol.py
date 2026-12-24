"""Philips Hue Bridge, CLIP v2: the messages and their meaning only (no network; tested on its own).

    POST https://<ip>/api {"devicetype": "george_home#<name>", "generateclientkey": true}
        -> [{"error": {"type": 101, "description": "link button not pressed"}}]   (press the bridge's button first)
        -> [{"success": {"username": "<application key>", "clientkey": "..."}}]
    GET  https://<ip>/clip/v2/resource/light    (header hue-application-key)  -> {"errors": [], "data": [light, ...]}
    GET  https://<ip>/clip/v2/resource/device | bridge
    PUT  https://<ip>/clip/v2/resource/light/<id> {"on": {"on": true}, "dimming": {"brightness": 50.0},
                                                   "color": {"xy": {"x": .., "y": ..}}, "color_temperature": {"mirek": 370}}
    GET  https://<ip>/eventstream/clip/v2 (Accept: text/event-stream)
        -> "data: [{"type": "update", "data": [{"id": .., "type": "light", "on": {"on": false}}, ...]}]" lines
A light: {"id", "id_v1": "/lights/3", "owner": {"rid", "rtype": "device"}, "metadata": {"name", "archetype"},
          "on": {"on"}, "dimming": {"brightness": 0-100}, "color": {"xy", "gamut"}, "color_temperature": {"mirek",
          "mirek_valid", "mirek_schema": {"mirek_minimum", "mirek_maximum"}}}; a part it lacks, it cannot do.
The bridge announces "_hue._tcp" over mDNS; TXT: bridgeid (16 hex), modelid (BSB002 = the square v2 bridge).
"""

import json
import re

SERVICE = "_hue._tcp.local"
BRIDGE_ID = re.compile(r"[0-9a-f]{16}")
LINK_BUTTON_NOT_PRESSED = 101
DEVICE_TYPE = "george_home#controller"


# ---- finding and pairing ----------------------------------------------------------------------------------

def from_mdns(records):
    """The mDNS answers of one machine -> {"id", "ip", "model"} of the Hue Bridge on it, or None."""
    ip, txt, found = None, {}, False
    for host, name, kind, value in records:
        ip = ip or host
        if name == SERVICE or name.endswith("." + SERVICE):
            found = True
            if kind == "TXT" and isinstance(value, dict):
                txt.update(value)
    bridge_id = (txt.get("bridgeid") or "").lower()
    if not found or not BRIDGE_ID.fullmatch(bridge_id):
        return None
    return {"id": bridge_id, "ip": ip, "model": txt.get("modelid") or None}


def pairing_result(answer):
    """POST /api's answer -> ("ok", application key) | ("press_button", None) | ("error", description)."""
    item = answer[0] if isinstance(answer, list) and answer and isinstance(answer[0], dict) else {}
    success, error = item.get("success") or {}, item.get("error") or {}
    if isinstance(success.get("username"), str) and 10 <= len(success["username"]) <= 100:
        return "ok", success["username"]
    if error.get("type") == LINK_BUTTON_NOT_PRESSED:
        return "press_button", None
    return "error", str(error.get("description") or "unexpected answer")


# ---- colours ---------------------------------------------------------------------------------------------

def _gamma(value):
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _ungamma(value):
    return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def hex_to_xy(color):
    """"#ff8000" -> (x, y) in CIE 1931 (sRGB, D65), as the bridge takes a colour."""
    r, g, b = (_gamma(int(color[index:index + 2], 16) / 255) for index in (1, 3, 5))
    x = r * 0.4124 + g * 0.3576 + b * 0.1805
    y = r * 0.2126 + g * 0.7152 + b * 0.0722
    z = r * 0.0193 + g * 0.1192 + b * 0.9505
    total = x + y + z
    return (0.3127, 0.3290) if total == 0 else (round(x / total, 4), round(y / total, 4))


def xy_to_hex(x, y):
    """(x, y) -> "#rrggbb" at full brightness (the brightness is its own property)."""
    if y <= 0:
        return "#ffffff"
    big_x, big_z = x / y, (1 - x - y) / y
    r = big_x * 3.2406 - 1.5372 - big_z * 0.4986
    g = -big_x * 0.9689 + 1.8758 + big_z * 0.0415
    b = big_x * 0.0557 - 0.2040 + big_z * 1.0570
    r, g, b = (max(0.0, value) for value in (r, g, b))
    peak = max(r, g, b) or 1.0
    return "#" + "".join("%02x" % round(max(0.0, min(1.0, _ungamma(value / peak))) * 255) for value in (r, g, b))


def mirek_to_kelvin(mirek):
    return int(round(1000000 / mirek / 50) * 50) if mirek else None


def kelvin_to_mirek(kelvin, schema=None):
    low, high = (schema or {}).get("mirek_minimum", 153), (schema or {}).get("mirek_maximum", 500)
    return max(low, min(high, round(1000000 / kelvin)))


# ---- lights ----------------------------------------------------------------------------------------------

def channel_of(light):
    """A light's channel: its old (v1) number on the bridge, which stays; None when the bridge tells none."""
    match = re.fullmatch(r"/lights/(\d+)", str(light.get("id_v1") or ""))
    return int(match.group(1)) if match else None


def color_modes(light):
    """What the light can do, as the catalogue's colour modes."""
    if light.get("color"):
        return ["rgb", "color_temp"] if light.get("color_temperature") else ["rgb"]
    if light.get("color_temperature"):
        return ["color_temp"]
    return ["brightness"] if light.get("dimming") else ["onoff"]


def light_state(light, last_mode=None):
    """A light -> the catalogue's light state. Which colour mode is on: the colour temperature when the bridge says
    its mirek is valid (it is not after a colour was set), else the colour."""
    modes = color_modes(light)
    temperature = light.get("color_temperature") or {}
    if "color_temp" in modes and temperature.get("mirek_valid") and (last_mode != "rgb" or "rgb" not in modes):
        mode = "color_temp"
    else:
        mode = modes[0]
    state = {"on": bool((light.get("on") or {}).get("on")), "color_mode": mode}
    if light.get("dimming"):
        state["brightness"] = max(1, round((light["dimming"].get("brightness") or 0)))
    if "rgb" in modes:
        xy = (light.get("color") or {}).get("xy") or {}
        state["color"] = xy_to_hex(xy.get("x", 0.3127), xy.get("y", 0.3290))
    if "color_temp" in modes:
        state["color_temp"] = mirek_to_kelvin(temperature.get("mirek")) if temperature.get("mirek_valid") else None
    return state


def light_update(light, values, transition=None):
    """Our checked values ({"on", "brightness", "color", "color_temp", "effect", "effect_speed"}) -> the PUT body for
    this light (or a room's grouped light). transition: seconds the change takes (None: the bridge's own)."""
    body = {}
    if "on" in values:
        body["on"] = {"on": values["on"]}
    if "brightness" in values:
        body["dimming"] = {"brightness": float(values["brightness"])}
        body.setdefault("on", {"on": True})  # a brightness means it should shine
    if "color" in values:
        x, y = hex_to_xy(values["color"])
        body["color"] = {"xy": {"x": x, "y": y}}
        body.setdefault("on", {"on": True})
    if "color_temp" in values:
        schema = (light.get("color_temperature") or {}).get("mirek_schema")
        body["color_temperature"] = {"mirek": kelvin_to_mirek(values["color_temp"], schema)}
        body.setdefault("on", {"on": True})
    if "effect" in values or "effect_speed" in values:
        body.update(effect_update(light, values))
        if values.get("effect"):
            body.setdefault("on", {"on": True})
    if transition and set(body) & {"on", "dimming", "color", "color_temperature"}:
        body["dynamics"] = {"duration": int(round(transition * 1000))}
    return body


# ---- effects, identifying ----------------------------------------------------------------------------------

TIMED_EFFECT_MS = 30 * 60 * 1000  # a sunrise or a sunset takes half an hour (the Hue app's default)


def effects_of(light):
    """The light's effects as the catalogue's ids: its own (effects_v2, or the older effects) and its timed ones
    (sunrise, sunset); "no_effect" is "steady" (no effect), not one of them."""
    own = ((light.get("effects_v2") or {}).get("action") or {}).get("effect_values")
    if own is None:
        own = (light.get("effects") or {}).get("effect_values") or []
    timed = (light.get("timed_effects") or {}).get("effect_values") or []
    found = []
    for effect in list(own) + list(timed):
        if isinstance(effect, str) and effect != "no_effect" and re.fullmatch(r"[a-z0-9_]{1,64}", effect) and effect not in found:
            found.append(effect)
    return found


def effect_state(light):
    """(the effect running or None, its speed 1-100 or None)."""
    timed = (light.get("timed_effects") or {}).get("effect")
    if timed and timed != "no_effect":
        return timed, None
    status = (light.get("effects_v2") or {}).get("status")
    if isinstance(status, dict):
        effect, speed = status.get("effect"), (status.get("parameters") or {}).get("speed")
    else:
        effect, speed = (light.get("effects") or {}).get("status"), None
    effect = None if effect in (None, "no_effect") else effect
    return effect, (max(1, min(100, round(speed * 100))) if effect and isinstance(speed, (int, float)) else None)


def effect_update(light, values):
    """{"effect": id or None, "effect_speed": 1-100} -> the PUT body's effect parts."""
    current, _ = effect_state(light)
    effect = values.get("effect", current)
    timed = (light.get("timed_effects") or {}).get("effect_values") or []
    body = {}
    if effect and effect in timed:
        return {"timed_effects": {"effect": effect, "duration": TIMED_EFFECT_MS}}
    if light.get("timed_effects") and (light["timed_effects"].get("effect") or "no_effect") != "no_effect":
        body["timed_effects"] = {"effect": "no_effect"}
    if "effects_v2" in light:
        action = {"effect": effect or "no_effect"}
        if "effect_speed" in values and effect:
            action["parameters"] = {"speed": round(values["effect_speed"] / 100, 2)}
        body["effects_v2"] = {"action": action}
    else:
        body["effects"] = {"effect": effect or "no_effect"}
    return body


IDENTIFY = {"identify": {"action": "identify"}}  # a light (or a device) blinks once or twice: which one is it
BREATHE = {"alert": {"action": "breathe"}}       # a longer, slow breathing (the Hue app's "flash" of a room)


def merge(resource, change):
    """An event's partial resource merged into the full one (nested parts updated, not replaced)."""
    for key, value in change.items():
        if isinstance(value, dict) and isinstance(resource.get(key), dict):
            merge(resource[key], value)
        else:
            resource[key] = value
    return resource


def apply(resources, changed, now=None):
    """The event stream's changed resources (events()) applied to the resources known (by id) -> whether any of
    them changed. A button's or a dial's report is counted on it ("_count", "_at"): two presses between two reads
    are two events."""
    import time
    touched = False
    for item in changed:
        item = dict(item)
        event = item.pop("_event", "update")
        if event == "delete":
            touched |= resources.pop(item["id"], None) is not None
        elif item["id"] in resources:
            resource = resources[item["id"]]
            if item.get("type") in ("button", "relative_rotary") and (
                    (item.get("button") or {}).get("button_report") or (item.get("relative_rotary") or {}).get("rotary_report")
                    or (item.get("button") or {}).get("last_event") or (item.get("relative_rotary") or {}).get("last_event")):
                resource["_count"] = resource.get("_count", 0) + 1
                resource["_at"] = now if now is not None else time.time()
            merge(resource, item)
            touched = True
        elif event == "add":
            resources[item["id"]] = item
            touched = True
    return touched


def applied(resource, body):
    """What a PUT surely changed, applied to the resource known at once (the event stream confirms it later): its
    on, brightness, colour, colour temperature, enabled; not a recall, an identify or an effect (those the bridge
    tells)."""
    if not isinstance(resource, dict):
        return
    for part in ("on", "dimming", "color", "color_temperature"):
        if part in body and part in resource:
            merge(resource[part], json.loads(json.dumps(body[part])))
    if "enabled" in body and "enabled" in resource:
        resource["enabled"] = body["enabled"]
    if "color" in body and "color_temperature" in resource:
        resource["color_temperature"]["mirek_valid"] = False
    if "color_temperature" in body and "color_temperature" in resource:
        resource["color_temperature"]["mirek_valid"] = True


def events(line):
    """One "data: [...]" line of the event stream -> its changed resources [{"id", "type", ...}]."""
    if not line.startswith("data:"):
        return []
    try:
        items = json.loads(line[5:].strip())
    except ValueError:
        return []
    changed = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get("type") in ("update", "add", "delete"):
            for resource in item.get("data") or []:
                if isinstance(resource, dict) and isinstance(resource.get("id"), str):
                    changed.append(dict(resource, _event=item["type"]))
    return changed


# ---- the bridge's channels ---------------------------------------------------------------------------------
# A light: its old (v1) number. A room or a zone: GROUP_BASE + its group number. A sensor or a switch: SENSOR_BASE +
# its smallest sensor number (one without such a number, e.g. a Secure contact sensor: one in UNNUMBERED, from its
# id). The bridge itself: BRIDGE_CHANNEL. Every one of them stays as long as the thing is on the bridge.

GROUP_BASE, SENSOR_BASE, BRIDGE_CHANNEL = 1000, 2000, 3000
GRADIENT_BASE = 5000     # a gradient light's points: 5000 + its channel * 10 + the point's number (HUE-21)
AREA_BASE = 4001         # MotionAware areas (motion from the lights; HUE-23): from here, by their id
ZIGBEE_STATES = ["connected", "disconnected", "connectivity_issue", "unidirectional_incoming"]
UNNUMBERED = range(3001, 4001)  # the sensors without a sensor number: a stable channel from their id
LISTED = range(100, 1024)  # the binary instances of the bridge's Hue automations and entertainment areas
DYNAMIC = ":dynamic"       # a scene's value when it is recalled with its colours moving (its palette)
BUTTON_EVENTS = ["initial_press", "repeat", "short_release", "long_release", "long_press", "double_short_release"]
ROTARY_EVENTS = ["clock_wise", "counter_clock_wise"]
FIRMWARE_UPDATE = ["no_update", "update_pending", "ready_to_install", "installing"]
SENSOR_KINDS = ("motion", "camera_motion", "temperature", "light_level", "contact", "tamper", "button", "relative_rotary")
ZIGBEE, TAMPER = 9, 8  # the binary instances of a channel's Zigbee link and tamper alarm
ENABLED = {"motion": (1, "Motion detection on"), "camera_motion": (2, "Camera motion detection on"),
           "temperature": (3, "Temperature sensor on"), "light_level": (4, "Light sensor on"),
           "contact": (5, "Contact sensor on")}
NONE = {"kind": "none"}


def instance_of(resource_id):
    """A number from a resource's id (its last hex digits), the same every time."""
    digits = re.sub(r"[^0-9a-f]", "", str(resource_id).lower())[-7:]
    return int(digits or "0", 16) + 1


def instances(items, numbers=LISTED):
    """Several things of a kind (Hue automations on the bridge's channel; sensors without a number): each a stable
    number in `numbers`, from its id (the next free one when two meet)."""
    taken, found = set(), {}
    for item in sorted(items, key=lambda entry: entry["id"])[:len(numbers)]:
        number = numbers.start + instance_of(item["id"]) % len(numbers)
        while number in taken:
            number = numbers.start if number + 1 >= numbers.stop else number + 1
        taken.add(number)
        found[item["id"]] = number
    return found


def scene_choice(scenes, smart):
    """A room's scenes as one list: {"values", "titles", "value"}: a scene's id (recalled as it was saved), its id
    + ":dynamic" (with its colours moving, when it has a palette), a smart scene's id; the value: the one running
    (None: none of them, e.g. after a light was changed by hand)."""
    values, titles, value = [], {}, None
    for scene in sorted(scenes, key=_name):
        values.append(scene["id"])
        titles[scene["id"]] = _name(scene)
        palette = scene.get("palette") or {}
        if any(palette.get(part) for part in ("color", "color_temperature", "dimming", "effects")):
            values.append(scene["id"] + DYNAMIC)
            titles[scene["id"] + DYNAMIC] = "%s (dynamic)" % _name(scene)
        active = (scene.get("status") or {}).get("active")
        if active == "dynamic_palette":
            value = scene["id"] + DYNAMIC
        elif active not in (None, "inactive"):
            value = scene["id"]
    for item in sorted(smart, key=_name):
        values.append(item["id"])
        titles[item["id"]] = "%s (smart scene)" % _name(item)
        if item.get("state") == "active":
            value = item["id"]
    return {"values": values, "titles": titles, "value": value}


def _number(resource, kind):
    match = re.fullmatch(r"/%s/(\d+)" % kind, str(resource.get("id_v1") or ""))
    return int(match.group(1)) if match else None


def _name(resource):
    return str((resource.get("metadata") or {}).get("name") or resource.get("name") or "?")[:60]


def _of(resources, kind):
    return [item for item in resources.values() if isinstance(item, dict) and item.get("type") == kind]


def light_spec(light):
    spec = {"type": "light", "color_modes": color_modes(light)}
    if effects_of(light):
        spec["effects"] = effects_of(light)
    return spec


def light_full_state(light, last_mode=None):
    """light_state() and its effect (and the effect's speed) when it has effects."""
    state = light_state(light, last_mode)
    if effects_of(light):
        state["effect"], speed = effect_state(light)
        if speed is not None:
            state["effect_speed"] = speed
    return state


def group_lights(resources, group):
    """A room's lights (those of its devices) or a zone's (its lights)."""
    found = []
    for child in group.get("children") or []:
        item = resources.get(child.get("rid")) if isinstance(child, dict) else None
        if not item:
            continue
        if child.get("rtype") == "light":
            found.append(item)
        elif child.get("rtype") == "device":
            found += [light for light in _of(resources, "light") if (light.get("owner") or {}).get("rid") == item["id"]]
    return found


def group_modes(members):
    """What a room or zone can do: the most its lights can."""
    modes = [mode for member in members for mode in color_modes(member)]
    if "rgb" in modes:
        return ["rgb", "color_temp"] if "color_temp" in modes else ["rgb"]
    for mode in ("color_temp", "brightness"):
        if mode in modes:
            return [mode]
    return ["onoff"]


def group_state(grouped, members, modes, last_mode=None):
    """A room's light: on and brightness as the bridge tells them for the room, the colour of its first light that
    shines with one."""
    shining = [member for member in members if (member.get("on") or {}).get("on")] or members
    state = {"on": bool((grouped.get("on") or {}).get("on")), "color_mode": modes[0]}
    if modes != ["onoff"]:
        state["brightness"] = max(1, round((grouped.get("dimming") or {}).get("brightness") or 0))
    source = next((member for member in shining if set(modes) <= set(color_modes(member))), None) \
        or next((member for member in shining if modes[0] in color_modes(member)), None)
    known = light_state(source, last_mode) if source else {}
    if known.get("color_mode") in modes:
        state["color_mode"] = known["color_mode"]
    if "rgb" in modes:
        state["color"] = known.get("color") or "#ffffff"
    if "color_temp" in modes:
        state["color_temp"] = known.get("color_temp")
    return state


def _transition(key, transitions):
    return ({"type": "number", "category": "config", "label": "Transition", "access": ["read", "write"],
             "min": 0, "max": 60, "step": 0.5, "unit": "s"}, {"value": transitions.get(key, 0)},
            {"kind": "transition", "key": key})


def _scene_settings(key, transitions):
    """A room's scene recall: its brightness (0: as the scene was saved) and the speed of a dynamic one (HUE-24),
    kept by the driver as the transition is."""
    return [({"type": "number", "instance": 2, "category": "config", "label": "Scene brightness", "access": ["read", "write"],
              "min": 0, "max": 100, "step": 1, "unit": "%"}, {"value": transitions.get("bri:" + key, 0)},
             {"kind": "transition", "key": "bri:" + key}),
            ({"type": "number", "instance": 3, "category": "config", "label": "Dynamic scene speed", "access": ["read", "write"],
              "min": 0, "max": 100, "step": 1, "unit": "%"}, {"value": transitions.get("speed:" + key, 0)},
             {"kind": "transition", "key": "speed:" + key})]


def gradient_points(light):
    """A gradient light's points as colours ("#rrggbb"), or [] (not a gradient light)."""
    points = (light.get("gradient") or {}).get("points") or []
    colours = []
    for point in points:
        xy = ((point or {}).get("color") or {}).get("xy") or {}
        colours.append(xy_to_hex(xy.get("x", 0.3127), xy.get("y", 0.329)) if xy else None)
    return colours


def gradient_update(light, point, colour):
    """A gradient light's points with one changed (all are sent, its mode kept)."""
    gradient = light.get("gradient") or {}
    points = [dict(item) for item in gradient.get("points") or []]
    x, y = hex_to_xy(colour)
    points[point - 1] = {"color": {"xy": {"x": x, "y": y}}}
    body = {"points": points}
    if gradient.get("mode"):
        body["mode"] = gradient["mode"]
    return {"gradient": body}


def _enabled(resource):
    instance, label = ENABLED[resource["type"]]
    return ({"type": "binary", "instance": instance, "category": "config", "label": label, "access": ["read", "write"]},
            {"value": bool(resource.get("enabled", True))}, {"kind": "enable", "rtype": resource["type"], "rid": resource["id"]})


def _device_parts(device, owned):
    """A device's Zigbee link and firmware, as diagnostics."""
    items = []
    link = next((item for item in owned if item.get("type") == "zigbee_connectivity"), None)
    if link:
        items.append(({"type": "binary", "instance": ZIGBEE, "category": "diagnostic", "label": "Connected (Zigbee)",
                       "access": ["read"]}, {"value": link.get("status") == "connected"}, NONE))
        # Its link's state in the bridge's words (HUE-25): a link that works one way only says so.
        items.append(({"type": "enum", "instance": ZIGBEE, "category": "diagnostic", "label": "Zigbee link",
                       "access": ["read"], "values": ZIGBEE_STATES,
                       "titles": {"connected": "Connected", "disconnected": "Disconnected",
                                  "connectivity_issue": "Connection problem", "unidirectional_incoming": "One way only"}},
                      {"value": link.get("status") if link.get("status") in ZIGBEE_STATES else None}, NONE))
    version = ((device or {}).get("product_data") or {}).get("software_version")
    if version:
        items.append(({"type": "text", "category": "diagnostic", "label": "Firmware", "access": ["read"]},
                      {"value": str(version)[:200]}, NONE))
    return items


def _event_state(resource, last):
    return {"event": last, "count": resource.get("_count", 0), "at": resource.get("_at")}


def _sensor_items(services):
    items = []
    order = {kind: index for index, kind in enumerate(SENSOR_KINDS + ("device_power",))}
    for service in sorted(services, key=lambda item: (order.get(item.get("type"), 99),
                                                      ((item.get("metadata") or {}).get("control_id") or 0))):
        kind, on = service.get("type"), service.get("enabled", True)
        told = {"kind": "none", "rid": service.get("id")}  # only told, nothing to set on it
        if kind in ("motion", "camera_motion"):
            motion = service.get("motion") or {}
            value = bool(motion.get("motion")) if on and motion.get("motion_valid", True) else None
            items.append(({"type": "sensor:motion", "instance": 1 if kind == "motion" else 2}, {"value": value}, told))
            items.append(_enabled(service))
        elif kind == "temperature":
            reading = service.get("temperature") or {}
            value = reading.get("temperature") if on and reading.get("temperature_valid", True) else None
            items.append(({"type": "sensor:temperature"}, {"value": round(value, 1) if isinstance(value, (int, float)) else None}, told))
            items.append(_enabled(service))
        elif kind == "light_level":
            reading = service.get("light") or {}
            level = reading.get("light_level") if on and reading.get("light_level_valid", True) else None
            lux = round(10 ** ((level - 1) / 10000), 1) if isinstance(level, (int, float)) and level > 0 else (0 if level == 0 else None)
            items.append(({"type": "sensor:illuminance"}, {"value": lux}, told))
            items.append(_enabled(service))
        elif kind == "contact":
            state = (service.get("contact_report") or {}).get("state")
            items.append(({"type": "sensor:contact"}, {"value": None if not on or state is None else state == "no_contact"}, told))
            items.append(_enabled(service))
        elif kind == "tamper":
            tampered = any((report or {}).get("state") == "tampered" for report in service.get("tamper_reports") or [])
            items.append(({"type": "binary", "instance": TAMPER, "category": "diagnostic", "label": "Tampered",
                           "access": ["read"]}, {"value": tampered}, NONE))
        elif kind == "button":
            button = service.get("button") or {}
            number = (service.get("metadata") or {}).get("control_id") or 1
            events = [event for event in button.get("event_values") or BUTTON_EVENTS if event in BUTTON_EVENTS] or BUTTON_EVENTS
            last = (button.get("button_report") or {}).get("event") or button.get("last_event")
            items.append(({"type": "event", "instance": number, "events": events, "label": "Button %d" % number},
                          _event_state(service, last if last in events else None), told))
        elif kind == "relative_rotary":
            rotary = service.get("relative_rotary") or {}
            report = rotary.get("rotary_report") or rotary.get("last_event") or {}
            direction = (report.get("rotation") or {}).get("direction")
            items.append(({"type": "event", "instance": 10, "events": ROTARY_EVENTS, "label": "Rotary dial"},
                          _event_state(service, direction if direction in ROTARY_EVENTS else None), told))
        elif kind == "device_power":
            power = service.get("power_state") or {}
            if isinstance(power.get("battery_level"), (int, float)):
                items.append(({"type": "sensor:battery", "category": "diagnostic"}, {"value": power["battery_level"]}, NONE))
            if power.get("battery_state"):
                items.append(({"type": "sensor:battery_low", "category": "diagnostic"},
                              {"value": power["battery_state"] in ("low", "critical")}, NONE))
    return items


def _sensor_label(kinds):
    if "motion" in kinds or "camera_motion" in kinds:
        return "Motion sensor"
    if "contact" in kinds:
        return "Contact sensor"
    if "relative_rotary" in kinds:
        return "Dial switch"
    if "button" in kinds:
        return "Switch"
    return "Sensor"


def channels(resources, modes=None, transitions=None):
    """Every channel of the bridge -> [(index, label, name, [(spec, state, mapping)])], by index. modes: the colour
    mode last set from here, by light (or grouped light) id; transitions: the seconds a change takes, by the same."""
    modes, transitions = modes or {}, transitions or {}
    owned = {}
    for item in resources.values():
        owner = item.get("owner") or {} if isinstance(item, dict) else {}
        if owner.get("rtype") == "device":
            owned.setdefault(owner.get("rid"), []).append(item)
    layout = []
    for light in _of(resources, "light"):
        index = channel_of(light)
        if index is None or index >= GROUP_BASE:
            continue
        device = resources.get((light.get("owner") or {}).get("rid"))
        items = [(light_spec(light), light_full_state(light, modes.get(light["id"])), {"kind": "light", "rid": light["id"]}),
                 _transition(light["id"], transitions),
                 ({"type": "button", "category": "config", "label": "Identify (blink)"}, {},
                  {"kind": "put", "rtype": "light", "rid": light["id"], "body": IDENTIFY})]
        if "breathe" in ((light.get("alert") or {}).get("action_values") or []):
            items.append(({"type": "button", "instance": 2, "category": "config", "label": "Breathe"}, {},
                          {"kind": "put", "rtype": "light", "rid": light["id"], "body": BREATHE}))
        gradient = light.get("gradient") or {}
        if gradient.get("mode_values"):  # a gradient light's mode (HUE-21)
            items.append(({"type": "enum", "instance": 2, "category": "config", "label": "Gradient mode", "access": ["read", "write"],
                           "values": list(gradient["mode_values"]),
                           "titles": {"interpolated_palette": "Smooth", "interpolated_palette_mirrored": "Smooth, mirrored",
                                      "random_pixelated": "Random pixels", "segmented_palette": "Segments"}},
                          {"value": gradient.get("mode")},
                          {"kind": "gradient_mode", "rid": light["id"]}))
        items += _device_parts(device, owned.get((device or {}).get("id"), []))
        layout.append((index, None, _name(light), items))
        on = bool((light.get("on") or {}).get("on"))
        for point, colour in enumerate(gradient_points(light), 1):  # each point of the gradient (HUE-21)
            layout.append((GRADIENT_BASE + index * 10 + point, "Gradient point", "%s %d" % (_name(light), point),
                           [({"type": "light", "color_modes": ["rgb"]}, {"on": on, "color": colour},
                             {"kind": "gradient", "rid": light["id"], "point": point})]))
    scenes, smart = _of(resources, "scene"), _of(resources, "smart_scene")
    for group in _of(resources, "room") + _of(resources, "zone"):
        number = _number(group, "groups")
        grouped = next((resources[service["rid"]] for service in group.get("services") or []
                        if service.get("rtype") == "grouped_light" and service.get("rid") in resources), None)
        if number is None or number >= SENSOR_BASE - GROUP_BASE or grouped is None:
            continue
        members = group_lights(resources, group)
        group_mode_list = group_modes(members)
        items = [({"type": "light", "color_modes": group_mode_list},
                  group_state(grouped, members, group_mode_list, modes.get(grouped["id"])),
                  {"kind": "group", "rid": grouped["id"]}),
                 _transition(grouped["id"], transitions)]
        choice = scene_choice([scene for scene in scenes if (scene.get("group") or {}).get("rid") == group["id"]],
                              [item for item in smart if (item.get("group") or {}).get("rid") == group["id"]])
        if choice["values"]:
            items.append(({"type": "enum", "label": "Scene", "access": ["read", "write"], "values": choice["values"],
                           "titles": choice["titles"]}, {"value": choice["value"]},
                          {"kind": "scene", "group": grouped["id"]}))
        if choice["values"]:
            items += _scene_settings(grouped["id"], transitions)
        if "breathe" in ((grouped.get("alert") or {}).get("action_values") or []):
            items.append(({"type": "button", "category": "config", "label": "Breathe"}, {},
                          {"kind": "put", "rtype": "grouped_light", "rid": grouped["id"], "body": BREATHE}))
        # The room's motion and light level from its sensors together (HUE-22).
        for service in group.get("services") or []:
            found = resources.get(service.get("rid")) or {}
            on = found.get("enabled", True)
            if found.get("type") == "grouped_motion":
                motion = found.get("motion") or {}
                report = motion.get("motion_report") or {}
                value = report.get("motion", motion.get("motion")) if on and motion.get("motion_valid", True) else None
                items.append(({"type": "sensor:motion"}, {"value": None if value is None else bool(value)}, {"kind": "none", "rid": found.get("id")}))
            elif found.get("type") == "grouped_light_level":
                light = found.get("light") or {}
                level = (light.get("light_level_report") or {}).get("light_level", light.get("light_level")) if on else None
                lux = round(10 ** ((level - 1) / 10000), 1) if isinstance(level, (int, float)) and level > 0 else (0 if level == 0 else None)
                items.append(({"type": "sensor:illuminance"}, {"value": lux}, {"kind": "none", "rid": found.get("id")}))
        layout.append((GROUP_BASE + number, "Room" if group["type"] == "room" else "Zone", _name(group), items))
    sensors, unnumbered = [], []
    for device in _of(resources, "device"):
        services = owned.get(device["id"], [])
        kinds = {item.get("type") for item in services} | {service.get("rtype") for service in device.get("services") or []}
        if kinds & {"light", "bridge"} or not kinds & set(SENSOR_KINDS):
            continue
        numbers = [number for number in (_number(item, "sensors") for item in services) if number is not None]
        if numbers and min(numbers) < BRIDGE_CHANNEL - SENSOR_BASE:
            sensors.append((SENSOR_BASE + min(numbers), device, services, kinds))
        else:
            unnumbered.append((device, services, kinds))
    free = instances([device for device, _, _ in unnumbered], UNNUMBERED)
    sensors += [(free[device["id"]], device, services, kinds) for device, services, kinds in unnumbered if device["id"] in free]
    for index, device, services, kinds in sensors:
        layout.append((index, _sensor_label(kinds), _name(device), _sensor_items(services) + _device_parts(device, services)))
    # MotionAware (HUE-23): motion sensed by the lights, an area each (its everyday and its security motion).
    areas = _of(resources, "motion_area_configuration")
    numbered = instances(areas, range(AREA_BASE, AREA_BASE + 100))
    for area in areas:
        items = []
        for kind, instance in (("convenience_area_motion", 1), ("security_area_motion", 2)):
            found = next((resources[service["rid"]] for service in area.get("services") or []
                          if service.get("rtype") == kind and service.get("rid") in resources), None)
            if found is None:
                continue
            motion = found.get("motion") or {}
            value = (motion.get("motion_report") or {}).get("motion", motion.get("motion"))
            running = area.get("enabled", True) and (area.get("health") or "healthy") != "not_running"
            items.append(({"type": "sensor:motion", "instance": instance}, {"value": bool(value) if running and value is not None else None},
                          NONE))
        if items and area["id"] in numbered:
            layout.append((numbered[area["id"]], "MotionAware", _name(area), items))
    bridge = next(iter(_of(resources, "bridge")), None)
    bridge_device = resources.get(((bridge or {}).get("owner") or {}).get("rid")) or next(
        (device for device in _of(resources, "device") if any(service.get("rtype") == "bridge"
                                                               for service in device.get("services") or [])), None)
    items = _device_parts(bridge_device, [])
    update = next((item for item in owned.get((bridge_device or {}).get("id"), []) if item.get("type") == "device_software_update"), None)
    if update and update.get("state") in FIRMWARE_UPDATE:
        items.append(({"type": "enum", "category": "diagnostic", "label": "Firmware update", "values": FIRMWARE_UPDATE,
                       "access": ["read"]}, {"value": update["state"]}, NONE))
    listed = instances(_of(resources, "behavior_instance") + _of(resources, "entertainment_configuration"))
    for item in sorted(_of(resources, "behavior_instance"), key=_name):
        items.append(({"type": "binary", "instance": listed[item["id"]], "category": "config",
                       "label": "Hue automation: " + _name(item), "access": ["read", "write"]},
                      {"value": bool(item.get("enabled"))}, {"kind": "enable", "rtype": "behavior_instance", "rid": item["id"]}))
    for item in sorted(_of(resources, "entertainment_configuration"), key=_name):
        items.append(({"type": "binary", "instance": listed[item["id"]], "category": "diagnostic",
                       "label": "Entertainment area active: " + _name(item), "access": ["read"]},
                      {"value": item.get("status") == "active"}, NONE))
    if items:
        layout.append((BRIDGE_CHANNEL, "Bridge", "Hue Bridge", items))
    return sorted(layout, key=lambda entry: entry[0])
