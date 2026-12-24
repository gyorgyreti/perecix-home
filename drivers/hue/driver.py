"""Philips Hue: the capability layer. A bridge is one device; its channels (protocol.channels): each light (its number
on the bridge, which stays) with the modes and effects it has, each room and zone (its lights together, its scenes and
smart scenes), each sensor and switch (motion, temperature, light level, contact, buttons, the dial, battery), and
the bridge itself (firmware, Hue automations, entertainment areas). The bridge pushes every change:
`on_update(device_id)` (set by the controller) is called then."""

import os
import threading

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.hue import diagnostics, protocol


class HueDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, register=None, catalog=None, log=print):
        """connection_factory(record) -> a connection like HueConnection; register(ip) -> like connection.register."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory, self._register, self._log = connection_factory, register, log
        self._links = {}
        self._modes = {}  # (device id, light id) -> the colour mode last set from here ("rgb" | "color_temp")
        self._transitions = {}  # (device id, light or grouped light id) -> seconds a change takes (0: the bridge's own)
        self._lock = threading.Lock()
        self.on_update = None

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            if link is not None and (getattr(link, "ip", device["ip"]) != device["ip"] or getattr(link, "key", None) != device.get("key")):
                link.close()
                link = None
            if link is None:
                if self._factory:
                    link = self._factory(device)
                else:
                    from drivers.hue.connection import HueConnection
                    link = HueConnection(device["ip"], device.get("key") or "", log=self._log)
                link.on_change(lambda state, device_id=device["id"]: self._changed(device_id))
                self._links[device["id"]] = link
                link.connect()
            return link

    def _changed(self, device_id):
        if self.on_update:
            try:
                self.on_update(device_id)
            except Exception as error:  # the controller's problem must not stop the link's thread
                self._log("hue %s: update failed (%s)" % (device_id, error))

    def _layout(self, device, link):
        """The bridge's channels now (protocol.channels), with what was set from here (colour modes, transitions)."""
        resources = getattr(link, "resources", None) or {}
        own = lambda table: {key[1]: value for key, value in table.items() if key[0] == device["id"]}  # noqa: E731
        return protocol.channels(resources, own(self._modes), own(self._transitions))

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device):
        link = self.setup(device)
        names = device.get("channel_names") or {}
        channels = []
        for index, label, own_name, items in self._layout(device, link):
            built = []
            for spec, state, mapping in items:
                item = capability_from(spec, "hue")
                item.state = state
                if item.category == "main" and mapping["kind"] in ("light", "group", "none"):
                    item.native = mapping.get("rid")
                built.append(item)
            channels.append(Channel(index, built, name=names.get(str(index)) or own_name or None, label=label))
        model = self.models["models"][0]
        return DeviceModel(device["id"], self.id, channels, model=model["name"], online=bool(link.available),
                           problem=None if link.available else getattr(link, "error", None) or "unreachable")

    # ---- commands -------------------------------------------------------------------------------------------

    def _target(self, device, address):
        link = self.setup(device)
        for index, _, _, items in self._layout(device, link):
            if index != address.channel:
                continue
            for spec, _, mapping in items:
                item = capability_from(spec, "hue")
                if item.type == address.capability and item.instance == address.instance and mapping["kind"] != "none":
                    return link, item, mapping
        raise DriverError("unsupported", "nothing to set at %s on this bridge" % address)

    def _light_values(self, link, item, mapping, values):
        """A light's (or a room's) checked values: only what it can do."""
        target = link.resources.get(mapping["rid"]) or {}
        modes = item.options["color_modes"]
        effects = item.options.get("effects") or []
        if ("color" in values and "rgb" not in modes) or ("color_temp" in values and "color_temp" not in modes) \
                or ("brightness" in values and modes == ["onoff"]) \
                or ("effect" in values and values["effect"] is not None and values["effect"] not in effects) \
                or ("effect_speed" in values and "effects_v2" not in target) \
                or ({"effect", "effect_speed"} & set(values) and mapping["kind"] != "light"):
            raise DriverError("unsupported", "this light cannot set %s" % sorted(values))
        return target

    def execute(self, device, address, command):
        link, item, mapping = self._target(device, address)
        kind, key = mapping["kind"], (device["id"], mapping.get("rid") or mapping.get("key"))
        if kind == "scene" and "set" in command and command["set"].get("value") not in (item.options["values"] + [None]):
            raise DriverError("invalid_value", "no such scene in this room")
        if kind == "put":
            if command.get("action") != "press":
                raise DriverError("unsupported", "a button is pressed")
            self.catalog.check_action(item, "press", command.get("args") or {})
            link.put(mapping["rtype"], mapping["rid"], mapping["body"])
            return {}
        if "set" not in command:
            raise DriverError("unsupported", "this takes values, no actions")
        values = self.catalog.check_set(item, command["set"])
        if kind in ("light", "group"):
            target = self._light_values(link, item, mapping, values)
            self._remember(device, mapping["rid"], values)
            link.put("light" if kind == "light" else "grouped_light", mapping["rid"],
                     protocol.light_update(target, values, self._transitions.get(key)))
        elif kind == "transition":
            self._transitions[key] = values["value"]
            self._changed(device["id"])
        elif kind == "gradient":  # one point's colour (the whole light's on / brightness)
            light = link.resources.get(mapping["rid"]) or {}
            if "color" in values:
                link.put("light", mapping["rid"], protocol.gradient_update(light, mapping["point"], values["color"]))
            rest = {name: value for name, value in values.items() if name != "color"}
            if rest:
                link.put("light", mapping["rid"], protocol.light_update(light, rest, self._transitions.get(key)))
        elif kind == "gradient_mode":
            light = link.resources.get(mapping["rid"]) or {}
            gradient = light.get("gradient") or {}
            link.put("light", mapping["rid"], {"gradient": {"points": gradient.get("points") or [], "mode": values["value"]}})
        elif kind == "enable":
            link.put(mapping["rtype"], mapping["rid"], {"enabled": values["value"]})
        elif kind == "scene":
            chosen = values["value"]
            if chosen is None:
                raise DriverError("invalid_value", "a scene is chosen")
            scene_id = chosen[:-len(protocol.DYNAMIC)] if chosen.endswith(protocol.DYNAMIC) else chosen
            if (link.resources.get(scene_id) or {}).get("type") == "smart_scene":
                link.put("smart_scene", scene_id, {"recall": {"action": "activate"}})
            else:
                recall = {"action": "dynamic_palette" if chosen.endswith(protocol.DYNAMIC) else "active"}
                seconds = self._transitions.get((device["id"], mapping["group"]))
                if seconds:
                    recall["duration"] = int(seconds * 1000)
                brightness = self._transitions.get((device["id"], "bri:" + mapping["group"]))  # HUE-24
                if brightness:
                    recall["dimming"] = {"brightness": float(brightness)}
                speed = self._transitions.get((device["id"], "speed:" + mapping["group"]))
                if speed and chosen.endswith(protocol.DYNAMIC):
                    link.put("scene", scene_id, {"speed": round(speed / 100, 2)})
                link.put("scene", scene_id, {"recall": recall})
        else:
            raise DriverError("unsupported", "%s is read only" % address)
        return dict(values)

    def live_write(self, device, address, value):
        link, item, mapping = self._target(device, address)
        if mapping["kind"] not in ("light", "group"):
            raise DriverError("unsupported", "no live value at %s" % address)
        values = self.catalog.check_set(item, value, live=True)
        target = self._light_values(link, item, mapping, values)
        self._remember(device, mapping["rid"], values)
        link.send_live(mapping["rid"], protocol.light_update(target, values), "light" if mapping["kind"] == "light" else "grouped_light")

    def _remember(self, device, resource_id, values):
        if "color" in values:
            self._modes[(device["id"], resource_id)] = "rgb"
        elif "color_temp" in values:
            self._modes[(device["id"], resource_id)] = "color_temp"

    # ---- finding and adding ---------------------------------------------------------------------------------

    def discover(self, match):
        found = match.get("mdns") if isinstance(match, dict) else None
        if not isinstance(found, dict) or not isinstance(found.get("records"), list):
            return None
        bridge = protocol.from_mdns(found["records"])
        if bridge is None:
            return None
        return {"driver": self.id, "address": bridge["id"], "ip": bridge["ip"], "name": "Hue Bridge",
                "model": bridge["model"], "product": "Philips Hue Bridge"}

    def pair_step(self, step, data):
        """press_button: the user pressed the bridge's button; the bridge is asked for an application key (kept by
        the controller, never shown). Without the button pressed: an error to try again."""
        if step != "press_button" or not isinstance(data, dict) or not isinstance(data.get("ip"), str) \
                or not protocol.BRIDGE_ID.fullmatch(str(data.get("address") or "")):
            return PairStep("error", code="invalid_value")
        try:
            if self._register:
                result, key = self._register(data["ip"])
            else:
                from drivers.hue.connection import register
                result, key = register(data["ip"])
        except DriverError as error:
            return PairStep("error", code=error.code)
        if result == "press_button":
            return PairStep("error", code="not_paired", data={"reason": "press_button", "retry": True})
        if result != "ok":
            return PairStep("error", code="protocol_error")
        return PairStep("done", data={"driver": self.id, "address": data["address"], "ip": data["ip"], "key": key})

    def diagnostics(self, device):
        return diagnostics.collect(self.id, device, self._links.get(device["id"]))
