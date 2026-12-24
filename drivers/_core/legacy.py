"""The bridge from today's device dicts and commands to the channel/capability model (and back).

Until every driver reports DeviceModel itself, `describe` builds the model from the device dicts the central
already has, and `to_command` turns a capability command into today's command form ({"on"}, {"brightness"},
{"action", "params"}). Every device here has exactly one channel.
"""

from drivers._core.address import Address
from drivers._core.catalog import default_catalog
from drivers._core.errors import DriverError
from drivers._core.model import CapabilityInstance, Channel, DeviceModel

WEATHER_SENSORS = (("temperature", "temperature_c"), ("humidity", "humidity_percent"), ("pressure", "pressure_hpa"),
                   ("wind_speed", "wind_speed_kmh"), ("wind_direction", "wind_direction_degrees"),
                   ("rainfall", "rainfall_mm_per_hour"))


def _light(device):
    if "color" in device:
        modes, mode = ["rgb"], "rgb"
    elif device.get("brightness") is not None:
        modes, mode = ["brightness"], "brightness"
    else:
        modes, mode = ["onoff"], "onoff"
    state = {"on": device.get("on"), "color_mode": mode}
    if mode != "onoff":
        state["brightness"] = device.get("brightness")
    if mode == "rgb":
        state.update(color=device.get("color"), effect=device.get("effect"), effect_speed=device.get("effect_speed"))
    return CapabilityInstance("light", options={"color_modes": modes}, state=state)


def _capabilities(device):
    kind = device.get("kind")
    if kind == "lamp":
        return [_light(device)]
    if kind == "switch":
        items = [CapabilityInstance("switch", device_class="outlet", state={"on": device.get("on")})]
        meter = device.get("meter")
        if meter:
            current = meter.get("current_ma")
            items.append(CapabilityInstance("power_meter", state={
                "power": meter.get("power_w"), "voltage": meter.get("voltage_v"),
                "current": None if current is None else round(current / 1000, 3)}))
        return items
    if kind == "tv":
        return [CapabilityInstance("media", device_class="tv", assumed=device.get("state_source") == "estimated",
                                   state={"on": device.get("on"), "volume": device.get("volume"),
                                          "muted": device.get("muted"), "app": device.get("app"),
                                          "source": device.get("input")})]
    if kind == "weather_station":
        readings = device.get("readings") or {}
        return [CapabilityInstance("sensor:" + name, state={"value": readings.get(key)}) for name, key in WEATHER_SENSORS]
    return []


def _from_channels(device):
    """A device that brings its own channel model (a driver reporting DeviceModel, e.g. a 2-relay Shelly)."""
    channels = []
    for channel in device["channels"]:
        items = [CapabilityInstance(item["type"], item.get("instance", 1), item.get("device_class"),
                                    item.get("category", "main"), bool(item.get("assumed")), dict(item.get("options") or {}),
                                    dict(item.get("state") or {}), item.get("native")) for item in channel.get("capabilities", [])]
        channels.append(Channel(channel["index"], items, name=channel.get("name"), room=channel.get("room"),
                                label=channel.get("label")))
    return DeviceModel(device["id"], device.get("driver") or "simulated", channels, online=device.get("online"))


def describe(device):
    """Today's device dict -> DeviceModel (its own channels when it brings them, else one channel)."""
    if isinstance(device.get("channels"), list):
        return _from_channels(device)
    return DeviceModel(device["id"], device.get("driver") or "simulated",
                       [Channel(1, _capabilities(device), name=device.get("name"))], online=device.get("online"))


def to_command(device, address, set_values=None, action=None, args=None, catalog=None):
    """
    A capability command for a device in today's form, checked against the catalogue.
    Raises DriverError("unsupported" | "invalid_value") when it does not fit.
    """
    catalog = catalog or default_catalog()
    if not isinstance(address, Address) or address.device != device["id"]             or address.channel != 1 and not isinstance(device.get("channels"), list):
        raise DriverError("invalid_value", "address does not belong to this device")
    item = describe(device).capability(address)
    if item is None:
        raise DriverError("unsupported", "%s has no %s" % (device["id"], address.capability))
    if (set_values is None) == (action is None):
        raise DriverError("invalid_value", "a command either sets values or runs an action")
    if isinstance(device.get("channels"), list):
        # A device with its own channel model takes capability commands as they are (any channel).
        checked = catalog.check_action(item, action, args or {}) if action is not None else catalog.check_set(item, set_values)
        params = {"channel": address.channel, "capability": address.capability, "instance": address.instance,
                  **({"action": action, "args": checked} if action is not None else {"set": checked})}
        return {"action": "capability", "params": params}
    if action is not None:
        clean = catalog.check_action(item, action, args or {})
        if item.type == "media":
            return {"action": action, "params": clean}
        raise DriverError("unsupported", "%s.%s" % (item.type, action))
    clean = catalog.check_set(item, set_values)
    if len(clean) != 1:
        # Today's commands carry one value; an effect with its speed is the one pair they take.
        if item.type == "light" and set(clean) == {"effect", "effect_speed"} and clean["effect"]:
            return {"action": "effect", "params": {"effect": clean["effect"], "speed": clean["effect_speed"]}}
        raise DriverError("unsupported", "one value at a time for now")
    (name, value), = clean.items()
    if name == "on":
        return {"on": value}
    if item.type == "light":
        if name == "brightness":
            return {"brightness": value}
        if name == "color":
            return {"action": "color", "params": {"rgb": value}}
        if name == "effect" and value:
            return {"action": "effect", "params": {"effect": value}}
        if name == "effect_speed" and item.state.get("effect"):
            return {"action": "effect", "params": {"effect": item.state["effect"], "speed": value}}
    if item.type == "media" and name == "volume":
        return {"action": "volume", "params": {"level": value}}
    raise DriverError("unsupported", "%s.%s cannot be set on this device yet" % (item.type, name))


def _first_light(device):
    """Whether a device's first channel's main capability is a light (its channel model, as the state has it)."""
    channels = sorted((channel for channel in device.get("channels") or [] if isinstance(channel, dict)),
                      key=lambda channel: channel.get("index", 0))
    first = next((item for item in (channels[0].get("capabilities") or []) if isinstance(item, dict)), None) if channels else None
    return bool(first and first.get("type") == "light")


def capability_command(device, command):
    """Today's command ({"on"}, {"brightness"}, {"action", "params"}) -> (capability, capability command).

    A colour, brightness or animation sent to a lamp that is off switches it on as well (as before); a
    brightness of 0 is "off" (the colour and the last brightness stay for the next "on").
    """
    kind, params = device.get("kind"), command.get("params") or {}
    if command.get("action") == "capability":
        inner = {key: params[key] for key in ("set", "action", "args") if key in params}
        if not isinstance(params.get("capability"), str) or ("set" in inner) == ("action" in inner):
            raise DriverError("invalid_value", "a capability command names its capability and sets or acts")
        return params["capability"], inner
    if kind == "lamp":
        if "on" in command:
            return "light", {"set": {"on": command["on"]}}
        if "brightness" in command:
            if command["brightness"] == 0:
                return "light", {"set": {"on": False}}
            values = {"brightness": command["brightness"]}
        elif command.get("action") == "color":
            values = {"color": params.get("rgb")}
        elif command.get("action") == "effect":
            values = {"effect": params.get("effect"), "effect_speed": params.get("speed", device.get("effect_speed") or 50)}
        else:
            raise DriverError("unsupported", "lamp action %r" % command.get("action"))
        if device.get("on") is not True:
            values["on"] = True
        return "light", {"set": values}
    if kind == "switch" and _first_light(device):
        # A switch-kind device whose first channel is a light (a dimmer, a bulb of a mixed driver): its light.
        if "on" in command:
            return "light", {"set": {"on": command["on"]}}
        if "brightness" in command:
            if command["brightness"] == 0:
                return "light", {"set": {"on": False}}
            values = {"brightness": command["brightness"]}
            if device.get("on") is not True:
                values["on"] = True
            return "light", {"set": values}
    if kind == "switch" and "on" in command:
        return "switch", {"set": {"on": command["on"]}}
    if kind == "tv":
        if "on" in command:
            return "media", {"set": {"on": command["on"]}}
        if command.get("action") == "volume":
            return "media", {"set": {"volume": params.get("level")}}
        if command.get("action") == "key" and params.get("key") == "power":
            # The power key by state: off when on, on (woken through Cast if need be) otherwise.
            return "media", {"set": {"on": device.get("on") is not True}}
        if command.get("action") in ("key", "launch"):
            return "media", {"action": command["action"], "args": dict(params)}
    raise DriverError("unsupported", "%s command %s" % (kind, sorted(command)))


def live_values(device, message):
    """A live message ({"color"} | {"brightness"} | {"effect", "speed"}) -> the capability's live values."""
    if "color" in message:
        return {"color": message["color"]}
    if "brightness" in message:
        return {"brightness": message["brightness"]}
    if "effect" in message:
        return {"effect": message["effect"], "effect_speed": message.get("speed", device.get("effect_speed") or 50)}
    raise DriverError("invalid_value", "nothing to set live")


def driver_options(driver, capability):
    """The options a driver's models give a capability type (e.g. a TV's apps and keys, a strip's animations),
    read from drivers/<driver>/models.json; {} when there is no such driver or capability."""
    import json
    import os
    if not isinstance(driver, str) or not driver.replace("_", "").isalnum():
        return {}
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), driver, "models.json")
    try:
        with open(path, encoding="utf-8") as source:
            models = json.load(source)
    except (OSError, ValueError):
        return {}
    first = (models.get("models") or [{}])[0]
    layout = models.get("templates", {}).get(first.get("uses"), []) if "uses" in first else first.get("channels", [])
    for channel in layout:
        for item in channel.get("capabilities", []):
            if item.get("type") == capability:
                return {key: value for key, value in item.items()
                        if key not in ("type", "instance", "device_class", "category", "assumed", "driver")}
    return {}


def command_item(device, operation, capability=None):
    """The capability instance a command is for (its channel and instance from a capability command's params).
    Raises DriverError when the device has none."""
    capability = capability or capability_command(device, operation)[0]
    params = operation.get("params") if operation.get("action") == "capability" else {}
    channel_index, instance = params.get("channel", 1), params.get("instance", 1)
    item = next((item for channel in describe(device).channels if channel.index == channel_index
                 for item in channel.capabilities if item.type == capability and item.instance == instance), None)
    if item is None:
        raise DriverError("unsupported", "%s has no %s" % (device.get("id"), capability))
    return item


def installer_setting(device, operation) -> bool:
    """Whether a command writes one of the installer's settings (option "installer": a grid protection limit, a
    battery's voltages): only an admin may (the UI asks first, too)."""
    try:
        return command_item(device, operation).options.get("installer") is True
    except DriverError:
        return False


def check_command(device, operation, extra_options=None, catalog=None):
    """Today's command for a device, checked against the catalogue by the device's capability (with its driver's
    options, or `extra_options` for a device without a driver). Raises DriverError when it does not fit."""
    catalog = catalog or default_catalog()
    if not isinstance(operation, dict) or sum(key in operation for key in ("on", "brightness", "action")) != 1:
        raise DriverError("invalid_value", "a command has exactly one of on, brightness, action")
    if "action" in operation and not isinstance(operation.get("params"), dict):
        raise DriverError("invalid_value", "an action needs its params")
    capability, command = capability_command(device, operation)
    item = command_item(device, operation, capability)
    item.options = {**(extra_options or {}), **driver_options(device.get("driver"), capability), **item.options}
    if "action" in command:
        catalog.check_action(item, command["action"], command["args"])
    else:
        catalog.check_set(item, command["set"])
    return capability, command
