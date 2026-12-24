"""HA -> PH: a Home Assistant's scenes and automations as ours, once its devices are here (server/ha_import.py).

One moves whole or it stays, and is told with the reason: a condition left out or a second trigger forgotten would make it
do something else than what its user is used to. What is read is somebody's file: nothing in it is run, a value it would
calculate (a template) is a reason to stay, and what is made of it goes through the same checks as what a user saves.
"""

import re

import yaml

from drivers.cast.protocol import load_request
from server.automation_rules import PLAY_URL
from server.errors import ApiFailure
from server.ha_features import (
    CLIMATE_CHOICES,
    CLIMATE_MODES,
    GREE_FAN,
    STATES,
    WEEKDAYS,
    brightness_over,
    entity_of,
    matches,
    percent,
    rgb_of,
    unit_of,
)

FILES = ("automations.yaml", "scenes.yaml", "scripts.yaml")
REGISTRIES = ("core.entity_registry", "core.label_registry", "core.restore_state")
MAX_FILE = 4 * 1024 * 1024
MAX_ITEMS, MAX_NODES = 500, 200000
MARK = "perecix_"  # boot/migration/rules.py
PROBES = ("on", "value", "event", "power", "voltage", "current", "energy")
KINDS = {"hue": "lamp", "shelly": "switch", "cast": "media_player", "gree": "climate"}
ON_WORDS = {"turned_on": True, "turned_off": False, "motion": True, "no_motion": False, "opened": True, "not_opened": False,
            "occupied": True, "not_occupied": False, "moist": True, "not_moist": False, "smoke": True, "no_smoke": False}
MEDIA_CALLS = {"media_play": "play", "media_pause": "pause", "media_stop": "stop", "media_next_track": "next", "media_previous_track": "previous"}
IGNORED = {"id", "alias", "enabled", "metadata", "continue_on_error"}  # of a step: they do not change what it does
FREE = {"supported_features", "supported_color_modes", "friendly_name", "icon", "entity_picture", "device_class", "assumed_state", "attribution",
        "min_color_temp_kelvin", "max_color_temp_kelvin", "min_mireds", "max_mireds", "effect_list", "color_temp", "xy_color", "hs_color", "rgb_color",
        "color_mode", "brightness", "color_temp_kelvin", "mode", "dynamics", "is_closed"}


class Stays(Exception):
    def __init__(self, reason, what=None):
        super().__init__(reason)
        self.reason, self.what = reason, what


# ---- what the files say ------------------------------------------------------------------------------------------------

class _Tagged:
    """A value the file takes from elsewhere (!secret, !include, !input)."""


class _Loader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: _Tagged())


def read_file(text):
    """A YAML file's content, or None when it cannot be read."""
    try:
        value = yaml.load(text, Loader=_Loader)  # noqa: S506 - a safe loader's own
        _counted(value, [MAX_NODES])
        return value
    except (yaml.YAMLError, ValueError, TypeError, RecursionError):
        return None


def _counted(value, left):
    """A small file can name one part in many places, so that walking through it never ends."""
    left[0] -= 1
    if left[0] < 0:
        raise ValueError("too long")
    for item in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        _counted(item, left)


def slim(name, data):
    """What is needed of a registry (they can be many megabytes, and are kept for an hour)."""
    items = lambda key: [item for item in data.get(key) or [] if isinstance(item, dict)] if isinstance(data, dict) else []
    if name == "core.entity_registry":
        kept = ("id", "entity_id", "unique_id", "platform", "config_entry_id", "device_id", "area_id", "labels", "disabled_by", "entity_category", "name",
                "original_name", "original_device_class", "unit_of_measurement")
        return {"entities": [{**{key: item.get(key) for key in kept}, "unit": _unit(item)} for item in items("entities")]}
    if name == "core.label_registry":
        return {"labels": [{key: item.get(key) for key in ("label_id", "name")} for item in items("labels")]}
    # One that was deleted is kept in it for a week: only the ones of its last writing are there.
    states = [item for item in data if isinstance(item, dict) and isinstance(item.get("state"), dict)] if isinstance(data, list) else []
    last = max((str(item.get("last_seen")) for item in states), default="")
    return {"states": {item["state"]["entity_id"]: item["state"].get("state") for item in states
                       if str(item.get("last_seen")) == last and str(item["state"].get("entity_id")).startswith("automation.")}}


def _unit(item):
    chosen = (item.get("options") or {}).get("sensor") if isinstance(item.get("options"), dict) else None
    return chosen.get("unit_of_measurement") or item.get("unit_of_measurement") if isinstance(chosen, dict) else item.get("unit_of_measurement")


def of_home(registries, places):
    """The rules' part of a home that was read. `places`: (entry id, device id or None for a whole entry) -> the index of
    the device in our list that has a way in."""
    if not isinstance(registries.get("core.entity_registry"), dict):
        return None  # from an older drive: nothing is known of them
    config = registries.get("core.config") or {}
    return {"entities": registries["core.entity_registry"].get("entities") or [], "labels": (registries.get("core.label_registry") or {}).get("labels") or [],
            "states": (registries.get("core.restore_state") or {}).get("states") or {},
            "files": {name: read_file(registries[name]) if isinstance(registries.get(name), str) else None for name in FILES},
            "place": {key: config.get(key) for key in ("latitude", "longitude")}, "celsius": config.get("unit_system_v2", config.get("unit_system")) != "us_customary",
            "places": places, "wide_labels": {label for name, key in (("core.device_registry", "devices"), ("core.area_registry", "areas"))
                                              for item in (registries.get(name) or {}).get(key) or [] if isinstance(item, dict)
                                              for label in item.get("labels") or [] if isinstance(label, str)}}


# ---- translating -------------------------------------------------------------------------------------------------------

class Rules:
    def __init__(self, home, devices):
        """`devices`: the index of a device in the home's list -> it here: {"target", "id", "kind", "name", "driver",
        "channels"}. Without "channels" (nothing is here yet) only what surely stays is told."""
        self.home, self.devices, self.notes = home, devices, []
        self.entities = {item["entity_id"]: item for item in home["entities"] if isinstance(item.get("entity_id"), str)}
        self.by_id = {item.get("id"): item for item in home["entities"]}
        self.scenes = {}  # a scene's entity there -> its id here, or a Stays

    # ---- the lists ------------------------------------------------------------------------------------------------------

    def listed(self):
        """[(kind, HA's id or None, name, its own configuration or a Stays)]: every scene, automation and script there."""
        found, known = [], {"automation": set(), "scene": set()}
        for kind, file, title in (("scene", "scenes.yaml", "name"), ("automation", "automations.yaml", "alias")):
            items = self.home["files"][file]
            for item in (items if isinstance(items, list) else [])[:MAX_ITEMS]:
                if not isinstance(item, dict):
                    continue
                key = str(item["id"]) if type(item.get("id")) in (str, int) else None
                known[kind].add(key)
                found.append((kind, key, _name(item.get(title)) or self._entity_name(kind, key) or key or "?", item))
        for item in self.home["entities"]:
            kind = str(item.get("entity_id")).partition(".")[0]
            ours = kind == "automation" and item.get("platform") == "automation" or kind == "scene" and item.get("platform") == "homeassistant"
            if ours and str(item.get("unique_id")) not in known[kind]:
                found.append((kind, None, _name(item.get("name")) or _name(item.get("original_name")) or item["entity_id"], Stays("elsewhere")))
        if None not in known["automation"]:  # one without an id has no place in the registry, only its state is known
            found += [("automation", None, entity_id, Stays("elsewhere")) for entity_id in self.home["states"] if entity_id not in self.entities]
        scripts = self.home["files"]["scripts.yaml"]
        found += [("script", None, _name(item.get("alias")) if isinstance(item, dict) and _name(item.get("alias")) else str(key)[:80], Stays("script"))
                  for key, item in list(scripts.items())[:MAX_ITEMS]] if isinstance(scripts, dict) else []
        return found

    def _entity_name(self, kind, key):
        item = self._own_entity(kind, key)
        return item and (_name(item.get("name")) or _name(item.get("original_name")))

    def _own_entity(self, kind, key):
        platform = "homeassistant" if kind == "scene" else "automation"
        return next((item for item in self.home["entities"] if item.get("platform") == platform and str(item.get("unique_id")) == key
                     and str(item.get("entity_id")).startswith(kind + ".")), None)

    def enabled(self, key, config):
        """Whether it is switched on there: its user's switch is not in its configuration."""
        if type(config.get("initial_state")) is bool:
            return config["initial_state"]
        item = self._own_entity("automation", key)
        if item is None:
            return True
        return not item.get("disabled_by") and self.home["states"].get(item["entity_id"]) != "off"

    # ---- a part of a device ---------------------------------------------------------------------------------------------

    def _known(self, entity_id):
        item = self.entities.get(entity_id) or self.by_id.get(entity_id) if isinstance(entity_id, str) else None
        if item is None:
            raise Stays("device", str(entity_id)[:80] if isinstance(entity_id, str) else None)
        return item

    def part(self, entity_id):
        """(the device here, its channel, the capability as it reports it, the property the entity stands for)"""
        item = self._known(entity_id)
        name = _name(item.get("name")) or _name(item.get("original_name")) or item["entity_id"]
        entry = item.get("config_entry_id")
        index = self.home["places"].get((entry, None), self.home["places"].get((entry, item.get("device_id"))))
        device = self.devices.get(index)
        if device is None:
            raise Stays("device", name)
        domain, unique = item["entity_id"].partition(".")[0], item.get("unique_id")
        if "channels" not in device:
            return {**device, "name": name}, 1, _guess(domain, item), "value"
        for channel in device["channels"]:
            for capability in channel.get("capabilities") or []:
                for prop in PROBES:
                    found = entity_of(device["driver"], capability, prop)
                    if found and domain in found[0] and (matches(unique, found[1]) if found[1] is not None else not item.get("entity_category")):
                        return {**device, "name": name}, channel["index"], capability, prop
        raise Stays("part", name)

    def _checked_unit(self, entity_id, device, capability, prop):
        wanted = unit_of(capability["type"], prop)
        if "channels" in device and wanted and self._known(entity_id).get("unit") != wanted:
            raise Stays("unit", device["name"])

    # ---- what is set ----------------------------------------------------------------------------------------------------

    def rows(self, wanted):
        """[(device, channel, capability, {property: value}, action or None, its arguments)] as our actions, those for the
        same part right after each other together."""
        joined = []
        for device, channel, capability, values, verb, args in wanted:
            last = joined[-1] if joined else None
            if last and last[4] is None and last[0]["id"] == device["id"] and last[1] == channel and last[2]["type"] == capability["type"] \
                    and not set(last[3]) & set(values) and (verb is None or verb == "play_media"):
                joined[-1] = (device, channel, capability, {**last[3], **values}, verb, args)
            else:
                joined.append((device, channel, capability, values, verb, args))
        return [row for item in joined for row in self._row(*item)]

    def _row(self, device, channel, capability, values, verb, args):
        base = {"target": device["target"], "device_id": device["id"]}
        kind, values, state = capability["type"], dict(values), None
        if channel == 1 and capability.get("instance", 1) == 1 and self._is_main(device, kind):
            if kind == "climate" and ("on" in values or "mode" in values):
                state = {"on": False} if values.get("mode") == "off" or values.get("on") is False else {"on": True, **{
                    key: values.pop(key) for key in ("mode", "target_temperature", *CLIMATE_CHOICES) if key in values}}
                values = {} if not state["on"] else {key: value for key, value in values.items() if key != "on"}
            elif kind == "media" and (verb == "play_media" or values.get("on") is False):
                state = {"on": verb == "play_media", **({"play": {"url": args["url"], "title": args.get("title") or ""}} if verb else {}),
                         **({"volume": values.pop("volume")} if "volume" in values else {})}
                values.pop("on", None)
                verb = None
            elif kind in ("light", "switch") and "on" in values:
                state = {"on": values.pop("on")}
                if state["on"] and "brightness" in values:
                    state["brightness"] = values.pop("brightness")
        part = {**base, "type": "setting", "channel": channel, "capability": kind, "instance": capability.get("instance", 1)}
        order = sorted(values, key=lambda key: ("on", "mode").index(key) if key in ("on", "mode") else 9)
        return ([{**base, "type": "device", "state": state}] if state else []) + [{**part, "property": key, "value": values[key]} for key in order] \
            + ([{**part, "property": None, "action": verb, **({"args": args} if args else {})}] if verb else [])

    @staticmethod
    def _is_main(device, kind):
        return kind in {"lamp": ("light", "switch"), "switch": ("light", "switch"), "media_player": ("media",), "climate": ("climate",)}.get(device["kind"], ())

    def _light(self, device, data, on):
        """What HA's words for a light set on it: {property: value}; its brightness is 0-255 or a percent."""
        values = {} if on is None else {"on": on}
        if on is False:
            return values
        if data.get("effect") not in (None, "off", "None", "no_effect"):
            raise Stays("setting", device["name"])
        if data.get("brightness") is not None:
            if type(data["brightness"]) not in (int, float) or not 1 <= data["brightness"] <= 255:
                raise Stays("setting", device["name"])
            values["brightness"] = percent(data["brightness"])
        if data.get("brightness_pct") is not None:
            if type(data["brightness_pct"]) not in (int, float) or not 1 <= data["brightness_pct"] <= 100:
                raise Stays("setting", device["name"])
            values["brightness"] = round(data["brightness_pct"])
        mode = data.get("color_mode")
        if mode in ("rgbw", "rgbww", "white"):
            raise Stays("setting", device["name"])
        if data.get("color_temp_kelvin") is not None and mode in (None, "color_temp"):
            if type(data["color_temp_kelvin"]) not in (int, float):
                raise Stays("setting", device["name"])
            values["color_temp"] = round(data["color_temp_kelvin"])
        elif mode in (None, "rgb", "hs", "xy") and any(data.get(key) is not None for key in ("rgb_color", "hs_color", "xy_color")):
            values["color"] = rgb_of(data)
            if values["color"] is None:
                raise Stays("setting", device["name"])
        return values

    def _climate(self, device, data):
        values = {}
        if data.get("temperature") is not None:
            if type(data["temperature"]) not in (int, float):
                raise Stays("setting", device["name"])
            if not self.home["celsius"]:
                raise Stays("unit", device["name"])
            values["target_temperature"] = data["temperature"]
        if data.get("target_temp_high") is not None or data.get("target_temp_low") is not None:
            raise Stays("setting", device["name"])
        ours = {theirs: name for name, theirs in GREE_FAN.items()}
        values.update({name: ours.get(data[name], data[name]) if name == "fan_mode" else data[name] for name in CLIMATE_CHOICES if data.get(name) is not None})
        return values

    # ---- scenes ---------------------------------------------------------------------------------------------------------

    def scene(self, config):
        self.notes = []
        entities = config.get("entities")
        if not isinstance(entities, dict) or not entities:
            raise Stays("empty")
        wanted = []
        for entity_id, said in entities.items():
            state, more = (said.get("state"), {key: value for key, value in said.items() if key != "state"}) if isinstance(said, dict) else (said, {})
            state = "on" if state is True else "off" if state is False else state  # HA reads an unquoted on and off so too
            _plain((state, more))
            if state in ("unavailable", "unknown"):
                continue  # HA sets nothing on it either
            wanted += self._scene_part(entity_id, state, more)
        if not wanted:
            raise Stays("empty")
        return {"name": _name(config.get("name")) or "?", "actions": self.rows(wanted)}

    def _scene_part(self, entity_id, state, more):
        device, channel, capability, _ = self.part(entity_id)
        kind, domain = capability["type"], self._known(entity_id)["entity_id"].partition(".")[0]
        row = lambda values, verb=None: [(device, channel, capability, values, verb, {})]
        if domain in ("switch", "light") and state in ("on", "off"):
            if kind == "light":
                return row(self._light(device, more, state == "on"))
            return row({"on": state == "on"})
        if kind == "cover" and state in ("open", "closed", "opening", "closing"):
            position, tilt = more.get("current_position"), more.get("current_tilt_position")
            if type(position) is int and 0 <= position <= 100:
                return row({"position": position, **({"tilt": tilt} if type(tilt) is int else {})})
            if type(tilt) is not int and state in ("open", "closed"):
                return row({}, "open" if state == "open" else "close")
        if kind == "climate" and state in (*CLIMATE_MODES, "off"):
            return row({"mode": "off"} if state == "off" else {"mode": state, **self._climate(device, more)})
        if kind == "media" and state == "off":
            return row({"on": False})
        raise Stays("scene_part", device["name"])

    # ---- automations ----------------------------------------------------------------------------------------------------

    def automation(self, config):
        self.notes = []
        if "use_blueprint" in config:
            raise Stays("blueprint")
        if config.get("variables") or config.get("trigger_variables"):
            raise Stays("template")
        triggers = [item for item in _list(config, "triggers", "trigger") if _on(item)]
        conditions = [item for item in _list(config, "conditions", "condition") if _on(item)]
        steps = [item for item in _list(config, "actions", "action") if _on(item)]
        _plain((triggers, conditions, steps))
        if len(triggers) != 1:
            raise Stays("several_triggers" if triggers else "empty")
        allowed = set(range(7 * 24 * 60))
        for item in conditions:
            allowed &= _minutes(item)
        trigger = self.trigger(triggers[0], allowed)
        wanted, actions = [], []
        for item in steps:
            made = self._step(item, _name(config.get("alias")))
            if isinstance(made, dict):
                actions += [*self.rows(wanted), made]
                wanted = []
            else:
                wanted += made
        actions += self.rows(wanted)
        if not actions:
            raise Stays("empty")
        if config.get("mode", "single") != "single" and any(action["type"] == "wait" for action in actions):
            raise Stays("mode")
        return {"name": _name(config.get("alias")) or "?", "trigger": trigger, "actions": actions}

    def _step(self, item, title):
        """One of ours that stands alone (a dict), or the rows of what it sets."""
        if not isinstance(item, dict):
            raise Stays("action")
        if set(item) - IGNORED == {"delay"}:
            return _wait(item["delay"])
        if set(item) - IGNORED == {"scene"}:
            return self._run_scene(item["scene"])
        if "device_id" in item and "type" in item and "action" not in item:  # a "device" action of its editor
            if set(item) - IGNORED - {"device_id", "type", "domain", "entity_id", "brightness_pct"} or item["type"] not in ("turn_on", "turn_off"):
                raise Stays("action")
            domain = str(item.get("domain"))
            return self._call(domain + "." + item["type"], [item.get("entity_id")], {key: item[key] for key in ("brightness_pct",) if key in item}, title)
        name = item.get("action", item.get("service"))
        if not isinstance(name, str) or "." not in name or set(item) - IGNORED - {"action", "service", "target", "data", "entity_id"}:
            raise Stays("action")
        data = dict(item["data"]) if isinstance(item.get("data"), dict) else {}
        target = item["target"] if isinstance(item.get("target"), dict) else {}
        if name in ("homeassistant.turn_on", "homeassistant.turn_off") and set(target) == {"label_id"} and not data and "entity_id" not in item:
            return self._labelled(target["label_id"], name.endswith("on"))
        if set(target) - {"entity_id"}:
            raise Stays("whole_area")
        entities = [entity for said in (target.get("entity_id"), item.get("entity_id"), data.pop("entity_id", None)) if said is not None
                    for entity in (said if isinstance(said, list) else str(said).split(","))]
        return self._call(name, [str(entity).strip() for entity in entities], data, title)

    def _run_scene(self, entity_id):
        known = self.scenes.get(entity_id) if isinstance(entity_id, str) else None
        if known is None or isinstance(known, Stays):
            raise Stays("scene", self._entity_title(entity_id))
        return {"type": "scene", "scene_id": known}

    def _entity_title(self, entity_id):
        item = self.entities.get(entity_id) if isinstance(entity_id, str) else None
        return (_name(item.get("name")) or _name(item.get("original_name")) if item else None) or (str(entity_id)[:80] if entity_id else None)

    def _call(self, name, entities, data, title):
        domain, service = name.split(".", 1)
        if name == "scene.turn_on" and len(entities) == 1:
            if data:
                raise Stays("transition")
            return self._run_scene(entities[0])
        if name == "persistent_notification.create" and not entities and not set(data) - {"title", "message", "notification_id"}:
            message, own = data.get("message"), data.get("title")
            if not isinstance(message, str) or own is not None and not isinstance(own, str):
                raise Stays("action")
            return {"type": "notify", "recipients": "admins", "message": (own + ": " if own and own != title else "") + message}
        if domain in ("notify", "script"):
            raise Stays("phone" if domain == "notify" else "script")
        if not entities:
            raise Stays("action", name[:80])
        return [row for entity_id in entities for row in self._set(domain, service, entity_id, data)]

    def _set(self, domain, service, entity_id, data):
        device, channel, capability, _ = self.part(entity_id)
        kind, own = capability["type"], self._known(entity_id)["entity_id"].partition(".")[0]
        row = lambda values, verb=None, args=None: [(device, channel, capability, values, verb, args or {})]
        if "transition" in data:
            raise Stays("transition")
        plain = not data
        if service in ("turn_on", "turn_off") and domain in (own, "homeassistant"):
            on = service == "turn_on"
            if kind == "light" and (plain or on and not set(data) - {"brightness", "brightness_pct", "rgb_color", "hs_color", "color_temp_kelvin"}):
                return row(self._light(device, data, on))
            if plain and (kind in ("switch", "climate") or kind == "media" and not on):
                return row({"mode": "off"} if kind == "climate" and not on else {"on": on})
        if domain == own == "cover":
            if plain and service in ("open_cover", "close_cover", "stop_cover"):
                return row({}, service.removesuffix("_cover"))
            if service == "set_cover_position" and set(data) == {"position"}:
                return row({"position": data["position"]})
            if service == "set_cover_tilt_position" and set(data) == {"tilt_position"}:
                return row({"tilt": data["tilt_position"]})
        if domain == own == "climate" and data:
            mode = {"mode": data["hvac_mode"]} if data.get("hvac_mode") in (*CLIMATE_MODES, "off") else {}
            if service == "set_hvac_mode" and mode and len(data) == 1:
                return row(mode)
            if service == "set_temperature" and "temperature" in data and set(data) <= {"temperature", "hvac_mode"} and ("hvac_mode" not in data or mode) \
                    and mode.get("mode") != "off":
                return row({**mode, **self._climate(device, data)})
            if service.removeprefix("set_") in CLIMATE_CHOICES and set(data) == {service.removeprefix("set_")}:
                return row(self._climate(device, data))
        if domain == own == "media_player":
            if plain and service in MEDIA_CALLS:
                return row({}, MEDIA_CALLS[service])
            if service == "volume_set" and set(data) == {"volume_level"} and type(data["volume_level"]) in (int, float):
                return row({"volume": round(data["volume_level"] * 100)})
            if service == "volume_mute" and set(data) == {"is_volume_muted"}:
                return row({"muted": data["is_volume_muted"]})
            if service == "play_media":
                return row({}, "play_media", self._played(device, data))
        raise Stays("setting", device["name"])

    @staticmethod
    def _played(device, data):
        media = data.get("media") if isinstance(data.get("media"), dict) else data
        extra = data.get("extra") if isinstance(data.get("extra"), dict) else {}
        url, kind, title = media.get("media_content_id"), media.get("media_content_type"), extra.get("title")
        if set(data) - {"media", "extra", "media_content_id", "media_content_type"} or set(extra) - {"title", "stream_type"} or not isinstance(url, str) \
                or not url.startswith("http") or not PLAY_URL.fullmatch(url) or title is not None and not isinstance(title, str) \
                or kind not in ("music", load_request(url)["media"]["contentType"]):
            raise Stays("setting", device["name"])
        return {"url": url, "title": title or ""}

    def _labelled(self, label_id, on):
        """A label's things on or off: our tag, when it is on the same ones."""
        label_id = label_id[0] if isinstance(label_id, list) and len(label_id) == 1 else label_id
        name = next((_name(item.get("name")) for item in self.home["labels"] if item.get("label_id") == label_id), None)
        if name is None or len(name) > 40:
            raise Stays("whole_area")
        members = []
        for item in self.home["entities"]:
            if label_id in (item.get("labels") or []):
                device, channel, capability, _ = self.part(item["entity_id"])
                if capability["type"] not in ("light", "switch") and (capability["type"] != "media" or on):
                    raise Stays("setting", device["name"])
                members.append((device["target"], device["id"], channel))
        if not members or label_id in self.home["wide_labels"]:
            raise Stays("whole_area")
        self.tags.setdefault(name, set()).update(members)
        return {"type": "tag", "tag": name, "state": {"on": on}}

    # ---- what starts it -------------------------------------------------------------------------------------------------

    def trigger(self, item, allowed):
        self.tags = {}
        if not isinstance(item, dict):
            raise Stays("trigger")
        kind = item.get("trigger", item.get("platform"))
        said = {key: value for key, value in item.items() if key not in (*IGNORED, "trigger", "platform")}
        if kind == "time" and not set(said) - {"at", "weekday"}:
            at = said.get("at")[0] if isinstance(said.get("at"), list) and len(said["at"]) == 1 else said.get("at")
            if isinstance(at, list):
                raise Stays("several_triggers")
            moment = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)(?::00)?", at) if isinstance(at, str) else None
            if moment is None:
                raise Stays("trigger")
            if "weekday" in said:
                allowed = allowed & _minutes({"condition": "time", "weekday": said["weekday"]})
            minute = int(moment[1]) * 60 + int(moment[2])
            return {"type": "time", "at": "%02d:%s" % (int(moment[1]), moment[2]), "days": _some([day for day in range(7) if day * 1440 + minute in allowed])}
        if kind == "sun" and said.get("event") in ("sunrise", "sunset") and not set(said) - {"event", "offset"}:
            offset = _seconds(said.get("offset", 0), signed=True)
            if offset is None or offset % 60 or abs(offset) > 180 * 60:
                raise Stays("trigger")
            days, schedule = _week(allowed)
            if schedule:
                raise Stays("condition")
            return {"type": "sun", "event": said["event"], "offset_minutes": offset // 60, "days": days}
        days, schedule = _week(allowed)
        when = {"days": days, "schedule": schedule}
        if kind == "event.received":
            if set(said) - {"target", "options"}:
                raise Stays("trigger")
            options, entities = said.get("options") or {}, _targets(said)
            events = options.get("event_type") if isinstance(options, dict) and set(options) == {"event_type"} else None
            events = [events] if isinstance(events, str) else events
            if not isinstance(events, list) or len(events) != 1 or len(entities) != 1:
                raise Stays("several_triggers" if events else "trigger")
            return {**self._event(entities[0], events[0]), **when}
        if kind == "device":
            return {**self._device_trigger(said), **when}
        made = self._state(kind, said)
        minutes = 0
        lasting = said.get("for", (said.get("options") or {}).get("for") if isinstance(said.get("options"), dict) else None)
        if lasting is not None:
            seconds = _seconds(lasting)
            if seconds is None or seconds % 60 or seconds > 1440 * 60:
                raise Stays("trigger", made[1])
            minutes = seconds // 60
        return {**made[0], "for_minutes": minutes, **when}

    def _event(self, entity_id, event):
        device, channel, capability, _ = self.part(entity_id)
        if capability["type"] != "event":
            raise Stays("trigger", device["name"])
        # Our button trigger is a channel's first button: another one of the same channel is not told apart.
        if capability.get("instance", 1) != 1 or "channels" in device and event not in ((capability.get("options") or {}).get("events") or []):
            raise Stays("trigger", device["name"])
        return {"type": "event", "target": device["target"], "device_id": device["id"], "channel": channel, "event": event}

    def _device_trigger(self, said):
        """A "device" trigger, which its editor makes: of an entity, or of a button by its number."""
        domain, kind = said.get("domain"), said.get("type")
        if domain in ("switch", "light", "binary_sensor") and kind in ON_WORDS and not set(said) - {"device_id", "domain", "type", "entity_id", "for"}:
            made, name = self._is(said.get("entity_id"), ON_WORDS[kind])
            seconds = _seconds(said.get("for", 0))
            if seconds is None or seconds % 60 or seconds > 1440 * 60:
                raise Stays("trigger", name)
            self.notes.append("returns")
            return {**made, "for_minutes": seconds // 60}
        items = [item for item in self.home["entities"] if item.get("platform") == domain and item.get("device_id") == said.get("device_id")
                 and str(item.get("entity_id")).startswith("event.")]
        if domain == "hue" and isinstance(said.get("unique_id"), str):
            items = [item for item in items if item.get("unique_id") == said["unique_id"]]
        elif domain == "shelly" and re.fullmatch(r"button[1-9]", str(said.get("subtype"))):
            entry = {item.get("config_entry_id") for item in self.home["entities"] if item.get("device_id") == said.get("device_id")}
            items = [item for item in self.home["entities"] if item.get("config_entry_id") in entry and str(item.get("entity_id")).startswith("event.")
                     and matches(item.get("unique_id"), "input:%d" % (int(said["subtype"][6:]) - 1))]
        else:
            items = []
        if len(items) != 1 or not isinstance(kind, str):
            raise Stays("trigger")
        return self._event(items[0]["entity_id"], kind)

    def _is(self, entity_id, on):
        """(the trigger, the thing's name) for something that is on or off."""
        device, channel, capability, prop = self.part(entity_id)
        base = {"target": device["target"], "device_id": device["id"]}
        kind = capability["type"]
        if kind in ("light", "switch") and channel == 1 and capability.get("instance", 1) == 1 and self._is_main(device, kind):
            return {**base, "type": "device", "property": "on", "operator": "eq", "value": on}, device["name"]
        if kind not in ("light", "switch", "binary") and not kind.startswith("sensor"):
            raise Stays("trigger", device["name"])
        return self._reading(device, channel, capability, "on" if kind in ("light", "switch") else prop, "eq", on), device["name"]

    @staticmethod
    def _reading(device, channel, capability, prop, operator, value):
        return {"type": "reading", "target": device["target"], "device_id": device["id"], "channel": channel, "capability": capability["type"],
                "instance": capability.get("instance", 1), "property": prop, "operator": operator, "value": value}

    def _state(self, kind, said):
        entities = _targets(said) if isinstance(kind, str) and "." in kind else said.get("entity_id")
        entities = [entities] if isinstance(entities, str) else entities
        if kind not in ("state", "numeric_state", "light.turned_on", "light.turned_off", "switch.turned_on", "switch.turned_off") \
                or not isinstance(entities, list) or not entities:
            raise Stays("trigger")
        if len(entities) != 1:
            raise Stays("several_triggers")
        device, channel, capability, prop = self.part(entities[0])
        name, own, domain = device["name"], capability["type"], self._known(entities[0])["entity_id"].partition(".")[0]
        base = {"type": "device", "target": device["target"], "device_id": device["id"]}
        if "." in kind:
            if set(said) - {"target", "options"} or set(said.get("options") or {}) - {"for", "behavior"} or not kind.startswith(domain):
                raise Stays("trigger", name)
            self.notes.append("returns")
            return self._is(entities[0], kind.endswith("on"))
        if kind == "state":
            to = said["to"][0] if isinstance(said.get("to"), list) and len(said["to"]) == 1 else said.get("to")
            if set(said) - {"entity_id", "to", "from", "for"} or not isinstance(to, str):
                raise Stays("trigger", name)
            if "from" in said:
                if (said["from"], to) not in (("off", "on"), ("on", "off")):
                    raise Stays("trigger", name)
                self.notes.append("returns")
            if to == "unavailable" and own in ("switch", "light", "cover", "climate", "media") and device["driver"] != "hue":
                return {**base, "property": "online", "operator": "eq", "value": False}, name
            if own == "climate" and to == "off":
                return {**base, "property": "on", "operator": "eq", "value": False}, name
            if domain in ("switch", "light", "binary_sensor") and to in ("on", "off"):
                return self._is(entities[0], to == "on")
            state = {"cover": "state", "media": "playback"}.get(own)
            if to in STATES.get((own, state), ()):
                return self._reading(device, channel, capability, state, "eq", to), name
            raise Stays("trigger", name)
        limits = [(operator, said[key]) for key, operator in (("above", "gt"), ("below", "lt")) if said.get(key) is not None]
        if set(said) - {"entity_id", "above", "below", "for", "attribute"} or len(limits) != 1:
            raise Stays("trigger", name)
        operator, limit = limits[0]
        try:
            limit = limit if type(limit) in (int, float) else float(limit)
        except (TypeError, ValueError):
            raise Stays("trigger", name) from None
        attribute = said.get("attribute")
        if own == "light" and attribute == "brightness":
            value = _nearest(operator, limit)
            if value is None:
                raise Stays("trigger", name)
            if limit != brightness_over(value if operator == "gt" else value - 1):
                self.notes.append("percent")
            if channel == 1 and self._is_main(device, own):
                return {**base, "property": "brightness", "operator": operator, "value": value}, name
            return self._reading(device, channel, capability, "brightness", operator, value), name
        if own == "climate" and attribute == "current_temperature":
            if not self.home["celsius"]:
                raise Stays("unit", name)
            return {**base, "property": "room_temperature_c", "operator": operator, "value": limit}, name
        if attribute is None and domain == "sensor":
            self._checked_unit(entities[0], device, capability, prop)
            return self._reading(device, channel, capability, prop, operator, limit), name
        raise Stays("trigger", name)


def _nearest(operator, limit):
    """Our percent whose threshold is where HA's (0-255) is, as near as a percent can be."""
    found = [value for value in range(1, 100) if abs(brightness_over(value if operator == "gt" else value - 1) - limit) <= 1.3]
    return min(found, key=lambda value: abs(brightness_over(value if operator == "gt" else value - 1) - limit)) if found else None


def _guess(domain, item):
    """What an entity is likely to be here, before its device is: only the form of a rule is looked at then."""
    kind = {"media_player": "media", "binary_sensor": "binary", "sensor": "sensor:temperature"}.get(domain, domain)
    if kind not in ("light", "switch", "cover", "climate", "media", "event", "binary", "sensor:temperature"):
        raise Stays("part", _name(item.get("name")) or _name(item.get("original_name")) or item["entity_id"])
    return {"type": kind}


# ---- its words ---------------------------------------------------------------------------------------------------------

def _name(value):
    text = "".join(char for char in value if ord(char) >= 32).strip()[:80].strip() if isinstance(value, str) else ""
    return text or None


def _list(config, *names):
    said = next((config[name] for name in names if config.get(name) is not None), [])
    return said if isinstance(said, list) else [said]


def _on(item):
    """A step that is switched off does nothing there either."""
    return not (isinstance(item, dict) and item.get("enabled") is False)


def _plain(value):
    """No template and nothing from another file in it."""
    if isinstance(value, _Tagged) or isinstance(value, str) and any(mark in value for mark in ("{{", "{%", "{#")):
        raise Stays("template")
    for item in value.values() if isinstance(value, dict) else value if isinstance(value, (list, tuple)) else ():
        _plain(item)


def _targets(said):
    target = said.get("target")
    if not isinstance(target, dict) or set(target) != {"entity_id"}:
        raise Stays("whole_area")
    return target["entity_id"] if isinstance(target["entity_id"], list) else [target["entity_id"]]


def _seconds(value, signed=False):
    """A length of time as HA takes it: seconds, "HH:MM:SS" or {"hours", "minutes", "seconds"}; None when it is not whole."""
    if isinstance(value, dict):
        sizes = {"days": 86400, "hours": 3600, "minutes": 60, "seconds": 1}
        if not value or set(value) - set(sizes) - {"milliseconds"} or value.get("milliseconds"):
            return None
        parts = [(sizes[key], item) for key, item in value.items() if key in sizes]
        if not all(type(item) in (int, float) for _, item in parts):
            return None
        total = sum(size * item for size, item in parts)
    elif isinstance(value, str):
        found = re.fullmatch(r"([+-]?)(\d{1,3}):([0-5]\d)(?::([0-5]\d))?", value.strip())
        if found is None:
            return None
        total = (int(found[2]) * 3600 + int(found[3]) * 60 + int(found[4] or 0)) * (-1 if found[1] == "-" else 1)
    elif type(value) in (int, float):
        total = value
    else:
        return None
    return int(total) if total == int(total) and (signed or total >= 0) else None


def _wait(value):
    seconds = _seconds(value)
    if not seconds:
        raise Stays("action")
    unit, size = next((unit, size) for unit, size in (("h", 3600), ("min", 60), ("s", 1)) if seconds % size == 0)
    return {"type": "wait", "amount": seconds // size, "unit": unit}


def _minutes(condition):
    """The minutes of the week in which a condition lets it start, when it is about the time only."""
    if not isinstance(condition, dict):
        raise Stays("condition")
    kind, inner = condition.get("condition"), condition.get("conditions")
    if kind is None and len(set(condition) - IGNORED) == 1 and next(iter(set(condition) - IGNORED)) in ("and", "or", "not"):  # the short form
        kind = next(iter(set(condition) - IGNORED))
        inner = condition[kind]
    if kind in ("and", "or", "not"):
        sets = [_minutes(item) for item in (inner if isinstance(inner, list) else [inner]) if _on(item)]
        if not sets:
            raise Stays("condition")
        whole = set(range(7 * 1440))
        return set.intersection(*sets) if kind == "and" else set.union(*sets) if kind == "or" else whole - set.union(*sets)
    if kind != "time" or set(condition) - IGNORED - {"condition", "after", "before", "weekday"}:
        raise Stays("condition")
    days = condition.get("weekday", list(WEEKDAYS))
    days = [days] if isinstance(days, str) else days
    if not isinstance(days, list) or not all(day in WEEKDAYS for day in days):
        raise Stays("condition")
    ends = []
    for key, nothing in (("after", 0), ("before", 1440)):
        said = condition.get(key)
        found = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)(?::00)?", said) if isinstance(said, str) else None
        if said is not None and found is None:
            raise Stays("condition")
        ends.append(nothing if said is None else int(found[1]) * 60 + int(found[2]))
    after, before = ends
    in_day = range(after, before) if after < before else [*range(before), *range(after, 1440)]
    return {WEEKDAYS.index(day) * 1440 + minute for day in days for minute in in_day}


def _some(days):
    if not days:
        raise Stays("condition")
    return days


def _week(allowed):
    """The minutes of the week as our days and hours: (days, {"0": [hours]} or None)."""
    schedule = {}
    for day in range(7):
        for hour in range(24):
            start = day * 1440 + hour * 60
            count = sum(minute in allowed for minute in range(start, start + 60))
            if count not in (0, 60):
                raise Stays("condition")
            if count:
                schedule.setdefault(str(day), []).append(hour)
    days = _some([int(day) for day in schedule])
    return days, None if all(len(hours) == 24 for hours in schedule.values()) else schedule


# ---- the whole home ----------------------------------------------------------------------------------------------------

def outlook(home, devices):
    """Before anything is here: {"moves": [{"kind", "name"}], "left": [{"kind", "name", "reason", "what"}]}, by what they
    are made of. `devices`: the index of each device that will come -> its driver."""
    if home is None:
        return {"moves": [], "left": []}
    rules = Rules(home, {index: {"target": "", "id": str(index), "driver": driver, "kind": KINDS.get(driver, "")} for index, driver in devices.items()})
    moves, left = [], []

    def keep(kind, key, name, config):
        rules.scene(config) if kind == "scene" else rules.automation(config)
        moves.append({"kind": kind, "name": name})
        return key
    _each(rules, keep, left)
    return {"moves": moves, "left": left}


def _each(rules, keep, left):
    """Every one of them in turn, the scenes first: an automation can run one."""
    for kind, key, name, config in rules.listed():
        entity = rules._own_entity(kind, key) if key is not None and kind == "scene" else None
        try:
            if isinstance(config, Stays):
                raise config
            made = keep(kind, key, name, config)
        # Somebody's file may hold anything in the place of anything: that rule stays, the others go on.
        except (Stays, ApiFailure, RecursionError, TypeError, ValueError, KeyError, AttributeError, IndexError, OverflowError) as error:
            why = error if isinstance(error, Stays) else Stays("loop" if getattr(error, "code", "") == "loop_detected" else "not_accepted")
            left.append({"kind": kind, "name": name, "reason": why.reason, "what": why.what})
            made = rules.scenes.get(entity["entity_id"], why) if entity else why  # one that is here in its own version can be run
        if entity:
            rules.scenes[entity["entity_id"]] = made


class Home:
    """What `bring` needs of this home: its automations, the devices of the import, and how a channel gets a tag."""

    def __init__(self, automations, user, devices, tag):
        self.automations, self.user, self.devices, self.tag = automations, user, devices, tag


def bring(home, here):
    """Saves what can be, as the admin's own. {"moved": [{"kind", "name", "notes", "enabled"}], "left": [...]}: one that is
    here already as it would be made counts as moved, one that was changed here stays as it is."""
    if home is None:
        return {"moved": [], "left": []}
    rules, moved, left = Rules(home, here.devices), [], []
    automations, user = here.automations, here.user
    origins = automations.origins()

    def keep(kind, key, name, config):
        rules.tags = {}
        made = rules.scene(config) if kind == "scene" else rules.automation(config)
        for tag, members in rules.tags.items():
            if _tagged(here, tag) - members:
                raise Stays("label", tag)
        # The check a user's own gets, before anything is kept: what it gives back is how it would be stored.
        enabled = kind == "scene" or rules.enabled(key, config)
        draft = {**made, "enabled": enabled}
        clean = automations.check_scene(user, draft) if kind == "scene" else automations.check_automation(user, draft)
        clean.pop("enabled", None)
        stored = automations._scenes() if kind == "scene" else automations._automations()
        own = next((item for item in stored if key is not None and (MARK + item["id"] == key or origins.get(item["id"]) == key)), None)
        same = next((item for item in [own] if item and _same(item, clean)), None) or next((item for item in stored if _same(item, clean)), None)
        if own and not same:
            if kind == "scene":
                rules.scenes[(rules._own_entity(kind, key) or {}).get("entity_id")] = own["id"]
            raise Stays("own_version")
        made_id = same["id"] if same else automations.save_scene(user, {**clean, "shared": True}) if kind == "scene" \
            else automations.save_automation(user, {**clean, "enabled": enabled})
        if key is not None and origins.get(made_id) != key and MARK + made_id != key:
            automations.came_from(made_id, key)
            origins[made_id] = key
        for tag, members in rules.tags.items():
            for member in sorted(members):
                here.tag(*member, tag)
        moved.append({"kind": kind, "name": name, "notes": sorted(set(rules.notes)), "enabled": enabled})
        return made_id
    _each(rules, keep, left)
    return {"moved": moved, "left": left}


def _same(stored, clean):
    return all(stored.get(key) == value for key, value in clean.items())


def _tagged(here, tag):
    """The switchable channels that have this tag now."""
    found = set()
    for (target, device_id), device in here.automations._devices().items():
        for channel in device.get("channels") or []:
            if tag.casefold() in [item.casefold() for item in channel.get("tags") or []] \
                    and any(item.get("type") in ("switch", "light", "media") for item in channel.get("capabilities") or []):
                found.add((target, device_id, channel["index"]))
    return found
