"""Which entity of Home Assistant (HA) is which part of our device: one table for both directions of a move.

A device moves by its own id, and its parts by what the device itself calls them (`native` in the channel model, e.g. a
Shelly's "switch:0" or a Hue light's id): HA makes its entities' unique ids of the same. So a scene or an automation finds
the same lamp in the other system, whatever its name is there. A part that is not in this table is not guessed: what uses
it stays, and is told (server/ha_rules.py, boot/migration/rules.py).
"""

import colorsys

ON_OFF = {True: "on", False: "off"}
# Our automations' day and HA's weekday.
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
CLIMATE_MODES = ("auto", "cool", "dry", "fan_only", "heat")
CLIMATE_CHOICES = ("fan_mode", "swing_mode", "swing_horizontal_mode", "preset_mode")
# HA's words for a Gree unit's fan where they are not ours; its louvres and presets have the same names in both.
GREE_FAN = {"medium_low": "medium low", "medium_high": "medium high"}
# A state that both sides mean the same. A cover's "open" is not: HA says it of one that is only partly open.
STATES = {("media", "playback"): ("playing", "paused", "buffering"), ("cover", "state"): ("closed", "opening", "closing")}

# Shelly: (kind of component, our capability, property) -> (HA's domains, the end of the unique id after the component's name).
_POWER = {"power": "power", "voltage": "voltage", "current": "current", "energy": "energy"}
SHELLY_SENSORS = {
    ("input", "binary", "value"): ("binary_sensor", "input"), ("flood", "sensor:leak", "value"): ("binary_sensor", "flood"),
    ("smoke", "sensor:smoke", "value"): ("binary_sensor", "smoke"), ("occupancy", "sensor:occupancy", "value"): ("binary_sensor", "occupancy"),
    ("presencezone", "sensor:occupancy", "value"): ("binary_sensor", "presencezone_state"),
    ("temperature", "sensor:temperature", "value"): ("sensor", "temperature_tc"), ("humidity", "sensor:humidity", "value"): ("sensor", "humidity_rh"),
    ("illuminance", "sensor:illuminance", "value"): ("sensor", "illuminance"), ("voltmeter", "sensor:voltage", "value"): ("sensor", "voltmeter"),
    ("em1", "power_meter", "power"): ("sensor", "power_em1"), ("em", "power_meter", "power"): ("sensor", "total_act_power"),
    ("em", "power_meter", "current"): ("sensor", "total_current"), ("pm1", "power_meter", "power"): ("sensor", "power"),
    **{(kind, "power_meter", ours): ("sensor", theirs) for kind in ("switch", "cover", "light", "cct", "rgb", "rgbw", "rgbcct", "relay", "roller")
       for ours, theirs in _POWER.items()}}
HUE_SENSORS = {"sensor:motion": "binary_sensor", "sensor:contact": "binary_sensor", "sensor:temperature": "sensor", "sensor:illuminance": "sensor"}
# What our readings are in; HA's user may have set another unit there, and a threshold means something else in it.
UNITS = {"power": "W", "voltage": "V", "current": "A", "energy": "kWh", "sensor:temperature": "°C", "sensor:humidity": "%",
         "sensor:illuminance": "lx", "sensor:voltage": "V", "current_temperature": "°C", "target_temperature": "°C"}


def unit_of(kind, prop):
    """The unit of a number our device reports or takes, or None (it has none, or it is HA's own percent and 0-255)."""
    return UNITS.get(kind if kind.startswith("sensor") else prop)


def _shelly(kind, native, prop):
    component, _, phase = native.partition(" ")
    name = component.replace("_", ":").split(":")[0]
    if phase:
        return (("sensor",), "%s-%s_%s" % (component, phase, {"power": "act_power", "voltage": "voltage", "current": "current"}[prop])) \
            if kind == "power_meter" and prop in ("power", "voltage", "current") else None
    if kind == "switch" and prop == "on":
        return ("switch", "light"), component  # one that is set to switch a lamp on the device is a light there
    if kind in ("light", "cover", "climate"):
        return (kind,), component
    if kind == "event" and ":" in component:
        return ("event",), component
    found = SHELLY_SENSORS.get((name, kind, prop))
    return ((found[0],), "%s-%s" % (component, found[1])) if found else None


def _hue(kind, native, prop):
    if kind in ("light", "event"):
        return (kind,), native
    return ((HUE_SENSORS[kind],), native) if kind in HUE_SENSORS and prop == "value" else None


def entity_of(driver, capability, prop):
    """The entity in HA for a property of a capability as our device reports it: (its possible domains, the end of its
    unique id or None when the device has only one such entity); None: not known, so nothing that uses it may move."""
    kind, native = capability.get("type"), capability.get("native")
    if driver in ("shelly", "hue"):
        return (_shelly if driver == "shelly" else _hue)(kind, native, prop) if isinstance(native, str) else None
    if capability.get("instance", 1) != 1:
        return None
    if driver == "cast" and kind == "media" or driver == "gree" and kind == "climate":
        return ("media_player" if kind == "media" else "climate",), None
    if driver == "tapo" and kind in ("switch", "light") and capability.get("category", "main") == "main":
        return (kind,), None
    return None


def matches(unique_id, end):
    """Whether HA's unique id is this one: the whole of it, or what stands after the device's own id ("A8032AB1C2F5-")."""
    return isinstance(unique_id, str) and (unique_id == end or unique_id.partition("-")[2] == end and end != "")


def percent(brightness):
    """HA's 0-255 as our 1-100 %."""
    return max(1, min(100, round(brightness / 2.55)))


def brightness_over(percents):
    """HA's threshold between our `percents` and the next one: a lamp above it here is above it there."""
    return round((percents + 0.5) * 2.55, 2)


def rgb_of(attributes):
    """A light's colour in HA's words as our "#rrggbb"; None when it tells none."""
    value = attributes.get("rgb_color")
    if value is None and _numbers(attributes.get("hs_color"), 2):
        hue, saturation = attributes["hs_color"]
        value = [round(part * 255) for part in colorsys.hsv_to_rgb((hue % 360) / 360, min(100, max(0, saturation)) / 100, 1)]
    if not _numbers(value, 3) or not all(0 <= part <= 255 for part in value):
        return None
    return "#%02x%02x%02x" % tuple(int(part) for part in value)


def rgb_to(color):
    return [int(color[at:at + 2], 16) for at in (1, 3, 5)]


def _numbers(value, count):
    return isinstance(value, (list, tuple)) and len(value) == count and all(type(part) in (int, float) for part in value)
