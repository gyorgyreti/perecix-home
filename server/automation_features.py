"""What a device can do in scenes and automations, from its channel model: the settable and the watchable
features, the readings a condition compares, and whether a model can be used in a scene or an automation at all
(the drivers' table shows it, devtool/python/status_table.py)."""


from drivers._core.catalog import default_catalog
from drivers._core.errors import DriverError
from drivers._core.model import CapabilityInstance


def climate_capability(device):
    """An air conditioner's climate capability as it reported it (with its options and state), or None."""
    for channel in device.get("channels") or []:
        for item in channel.get("capabilities") or []:
            if item.get("type") == "climate":
                return item
    return None


def swing_capability(device):
    """A baby swing's swing capability as it reported it (with its options and state), or None."""
    for channel in device.get("channels") or []:
        for item in channel.get("capabilities") or []:
            if item.get("type") == "swing":
                return item
    return None


def event_capability(device, channel):
    """A device channel's event capability (a button's presses: the last one, how many so far), or None."""
    for item in next((entry.get("capabilities") or [] for entry in device.get("channels") or []
                      if entry.get("index") == channel), []):
        if item.get("type") == "event":
            return item
    return None


def key_finder_in_range(device):
    """Whether a key finder is in the controller's range (its channel 1 state), or None when not known."""
    for channel in device.get("channels") or []:
        if channel.get("index") == 1:
            for item in channel.get("capabilities") or []:
                if item.get("type") == "binary":
                    return (item.get("state") or {}).get("value")
    return None


def snapshot_channel(device):
    """The channel of a device's camera that can take a kept picture (the "snapshot" action), or None."""
    for channel in _channels(device):
        for item in channel.get("capabilities") or []:
            if isinstance(item, dict) and item.get("type") == "camera" and item.get("instance", 1) == 1                     and "snapshot" in ((item.get("options") or {}).get("supported") or []):
                return channel["index"]
    return None


def climate_room(device):
    """The room temperature an air conditioner measures (its climate capability), or None."""
    for channel in device.get("channels") or []:
        for item in channel.get("capabilities") or []:
            if item.get("type") == "climate":
                return (item.get("state") or {}).get("current_temperature")
    return None


def capability_instance(item):
    """A capability as a device reported it (a dict of its channel model) -> CapabilityInstance, or None."""
    if not isinstance(item, dict) or not isinstance(item.get("type"), str):
        return None
    instance = item.get("instance", 1)
    return CapabilityInstance(item["type"], instance if type(instance) is int else 1, item.get("device_class"),
                              item.get("category", "main"), bool(item.get("assumed")), dict(item.get("options") or {}))


def _channels(device):
    return [channel for channel in device.get("channels") or [] if isinstance(channel, dict) and type(channel.get("index")) is int]


def applies(instance, name, prop=None, action=None):
    """Whether this instance really has a property or action of its capability (the catalogue lists all of them): a
    light's by its colour modes and effects, a player's or a vacuum's by its "supported" list, a choice by its own
    values, an action whose argument comes from a list (a key, an app) by that list."""
    options = instance.options
    if instance.type == "button" and name == "available":
        return False  # whether it can be pressed now (a memory card's format with no card): not a thing to follow
    if instance.type == "light" and action is None:
        modes = options.get("color_modes") or ["onoff"]
        if name == "brightness":
            return modes != ["onoff"]
        if name == "color":
            return any(mode in modes for mode in ("rgb", "rgbw", "rgbww"))
        if name == "color_temp":
            return any(mode in modes for mode in ("color_temp", "rgbww"))
        if name == "white":
            return any(mode in modes for mode in ("rgbw", "white"))
        if name in ("effect", "effect_speed"):
            return bool(options.get("effects"))
        if name == "background_color":
            return bool(options.get("background"))
    supported = options.get("supported")
    if isinstance(supported, list) and (action is not None or name in ("volume", "muted")):
        return name in supported or name == "muted" and "mute" in supported
    if prop is not None and prop.get("open") and not prop.get("values"):
        return False  # a choice whose list the device did not give
    if action is not None:
        return all(not raw.get("values_from") or options.get(raw["values_from"]) for raw in (action.get("args") or {}).values())
    return True


def _feature(prop, options):
    """A writable property (resolved from the catalogue) as an automation sets it, or None when it cannot be."""
    kind = prop["type"]
    if kind == "bool":
        return {"kind": "bool"}
    if kind == "number":  # a range when the device gave one (a virtual number may have none: the catalogue checks it)
        return {"kind": "number", "min": prop.get("min"), "max": prop.get("max"), "step": prop.get("step"), "unit": prop.get("unit")}
    if kind == "enum" and prop.get("values"):
        return {"kind": "enum", "values": list(prop["values"]), "titles": options.get("titles") or {},
                "steady": bool(prop.get("nullable"))}
    if kind == "color":
        return {"kind": "color"}
    if kind == "text":
        return {"kind": "text"}
    return None


def settable_features(device):
    """What an automation may set on a device (as Home Assistant's services on its entities), from the catalogue and
    what the device reported: every writable property of its capabilities (a switch's on, a light's brightness,
    colour and effect, a cover's position, a setting's value…) and every action without arguments (a button's press,
    a cover's open, a vacuum's start…). [{"channel", "capability", "instance", "property" (None: an action),
    "action", "kind": bool | number | enum | color | text | press, "label", "channel_name", options...}]."""
    catalog = default_catalog()
    found = []
    for channel in _channels(device):
        for item in channel.get("capabilities") or []:
            instance = capability_instance(item)
            if instance is None:
                continue
            try:
                spec = catalog.spec(instance.type)
            except DriverError:
                continue
            base = {"channel": channel["index"], "capability": instance.type, "instance": instance.instance,
                    "label": instance.options.get("label"), "channel_name": channel.get("name") or channel.get("label")}
            for name in spec["properties"]:
                try:
                    prop = catalog.property(instance, name)
                except DriverError:
                    continue
                feature = _feature(prop, instance.options) if "write" in prop["access"] and applies(instance, name, prop) else None
                if feature:
                    found.append(dict(base, property=name, **feature))
            for action, described in (spec.get("actions") or {}).items():
                if not applies(instance, action, action=described):
                    continue
                if not described.get("args"):
                    found.append(dict(base, property=None, action=action, kind="press",
                                      confirm=bool(instance.options.get("confirm"))))
                else:  # a TV's key or app, a text, a channel, a position, an address: with its arguments
                    found.append(dict(base, property=None, action=action, kind="action",
                                      args=[_argument(name, raw, instance.options) for name, raw in described["args"].items()]))
    return found


def _argument(name, raw, options):
    """An action's argument as an automation gives it: {"name", "type": enum | number | text, "values", "titles",
    "min", "max", "step", "optional" (it may be left empty)} (a list from the device's options: its keys, its apps)."""
    values = list(options.get(raw["values_from"]) or ()) if raw.get("values_from") else raw.get("values")
    return {"name": name, "type": raw["type"], "values": values, "titles": options.get("titles") or {},
            **{key: raw[key] for key in ("min", "max", "step", "optional") if key in raw}}


# What a condition does not watch through a reading: a button's presses (the "event" trigger), a button.
UNWATCHED = ("event", "button")


def watchable_features(device):
    """What a condition may watch on a device (as Home Assistant's state and numeric state triggers on its
    entities), from the catalogue and what the device reported: every readable on/off, number and choice of every
    capability of every channel (a socket of a power strip, a relay's power, a sensor's reading, a motion or a door
    sensor, a cover's state, a vacuum's activity…). [{"channel", "capability", "instance", "property", "kind": bool |
    number | enum | text, "label", "channel_name", "unit", "values", "titles"}]."""
    catalog = default_catalog()
    found = []
    for channel in _channels(device):
        for item in channel.get("capabilities") or []:
            instance = capability_instance(item)
            if instance is None or instance.type.split(":")[0] in UNWATCHED:
                continue
            try:
                spec = catalog.spec(instance.type)
            except DriverError:
                continue
            base = {"channel": channel["index"], "capability": instance.type, "instance": instance.instance,
                    "label": instance.options.get("label"), "channel_name": channel.get("name") or channel.get("label")}
            for name in spec["properties"]:
                try:
                    prop = catalog.property(instance, name)
                except DriverError:
                    continue
                if "read" not in prop["access"] or not applies(instance, name, prop):
                    continue
                if prop["type"] == "bool":
                    found.append(dict(base, property=name, kind="bool"))
                elif prop["type"] == "number":
                    found.append(dict(base, property=name, kind="number", unit=prop.get("unit")))
                elif prop["type"] == "enum" and prop.get("values"):
                    found.append(dict(base, property=name, kind="enum", values=list(prop["values"]),
                                      titles=instance.options.get("titles") or {}))
                elif prop["type"] == "text" and base_type(instance) in ("text", "appliance", "media", "vacuum") and name != "image":
                    found.append(dict(base, property=name, kind="text"))
    return found


def base_type(instance):
    return instance.type.split(":")[0]


def reading_of(device, trigger):
    """The current value of the reading a "reading" trigger watches, or None (not reported)."""
    for channel in _channels(device):
        if channel["index"] != trigger["channel"]:
            continue
        for item in channel.get("capabilities") or []:
            if isinstance(item, dict) and item.get("type") == trigger["capability"] \
                    and (item.get("instance", 1) if type(item.get("instance", 1)) is int else 1) == trigger["instance"]:
                return (item.get("state") or {}).get(trigger["property"])
    return None




def _writable(channels, main_only=False):
    catalog = default_catalog()
    for channel in channels:
        for item in channel.get("capabilities") or []:
            instance = capability_instance(item)
            if instance is not None and main_only and instance.category != "main":
                continue  # a setting or a maintenance button (restart) is not what a scene is for
            try:
                spec = catalog.spec(instance.type) if instance else None
            except DriverError:
                continue
            if spec and (spec.get("actions") or any("write" in catalog.property(instance, name)["access"] for name in spec["properties"])):
                return True
    return False


def _main_kinds(channels):
    """What a device's main capabilities are, in words (why a scene has nothing to set on it)."""
    found = set()
    for channel in channels:
        for item in channel.get("capabilities") or []:
            if not isinstance(item, dict) or item.get("category", "main") != "main":
                continue
            kind = str(item.get("type") or "")
            found.add("measures" if kind.startswith("sensor") or kind == "power_meter"
                      else "sends button events" if kind == "event" else "reports a state" if kind in ("binary", "text", "number", "enum")
                      else None)
    return [word for word in ("measures", "reports a state", "sends button events") if word in found]


def scene_reason(channels):
    """Why a scene has nothing to set on a device ("not applicable"): what it does instead, in short."""
    words = _main_kinds(_channels({"channels": channels}))
    return "nothing to switch on it" + (", it only " + " and ".join(words) if words else "")


def scene_support(kind, channels):
    """Whether a device of this kind and channel model can be in a scene: "yes" (its main state, or any main setting
    or button through a "setting" row: a cover's position, a vacuum's start), "not applicable" (nothing to set: a
    sensor, a button; scene_reason tells why). ("no" is no longer given: every writable main capability can be
    set by a scene, AUT-H4.)"""
    channels = sorted(_channels({"channels": channels}), key=lambda channel: channel["index"])
    return "yes" if _writable(channels, main_only=True) else "not applicable"


def automation_support(kind, channels):
    """Whether everything of a device of this kind and channel model reaches automations (the done list's point
    4): every writable property and action as an action (a device action or a setting), every main reading and
    every channel's main state as a trigger, every event as a trigger -> ("yes" | "no" | "not applicable",
    [what is missing, e.g. "media.launch", "2: switch.on (condition)"])."""
    catalog = default_catalog()
    channels = sorted(_channels({"channels": channels}), key=lambda channel: channel["index"])
    if not channels:
        return "not applicable", []
    settable = {(item["channel"], item["capability"], item["instance"], item["property"] or item["action"])
                for item in settable_features({"channels": channels})}
    watchable = {(item["channel"], item["capability"], item["instance"])
                 for item in watchable_features({"channels": channels})}
    missing, anything = [], False
    for channel in channels:
        for item in channel.get("capabilities") or []:
            instance = capability_instance(item)
            try:
                spec = catalog.spec(instance.type) if instance else None
            except DriverError:
                continue
            if spec is None:
                continue
            where = "" if len(channels) == 1 else "%d: " % channel["index"]
            for name in spec["properties"]:
                prop = catalog.property(instance, name)
                if "write" in prop["access"] and applies(instance, name, prop):
                    anything = True
                    if (channel["index"], instance.type, instance.instance, name) not in settable:
                        missing.append("%s%s.%s" % (where, instance.type, name))
            for action, described in (spec.get("actions") or {}).items():
                if not applies(instance, action, action=described):
                    continue
                anything = True
                if (channel["index"], instance.type, instance.instance, action) not in settable:
                    missing.append("%s%s.%s" % (where, instance.type, action))
            # The readings and states a condition watches: every main capability's (a reading of any channel).
            if instance.category != "main":
                continue
            base = instance.type.split(":")[0]
            if instance.type == "event":
                anything = True  # every event starts automations ("Button press")
            elif base in UNWATCHED:
                continue
            else:
                anything = anything or base in ("sensor", "power_meter", "binary")
                if (channel["index"], instance.type, instance.instance) not in watchable:
                    missing.append("%s%s (condition)" % (where, instance.type))
    if not anything:
        return "not applicable", []
    return ("no" if missing else "yes"), missing
