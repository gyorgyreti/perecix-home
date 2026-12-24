"""PH -> HA: the home's scenes and automations as Home Assistant's own, for the plan of a move (to_ha.py).

One moves whole or it stays: a part left out, or something only near to it, would change what it does. What stays is told
with the reason (`left`: {"kind", "name", "reason", "what"}), and one that moves with a difference its user will notice is
told too (its `notes`). The entities have no names before the devices are set up in HA, so the configurations hold "@0",
"@1"… for the entities in `refs`; perecix_import finds them there and puts them in.
"""

from drivers.cast.protocol import load_request
from server.ha_features import (
    CLIMATE_CHOICES,
    CLIMATE_MODES,
    GREE_FAN,
    ON_OFF,
    STATES,
    WEEKDAYS,
    brightness_over,
    entity_of,
    rgb_to,
    unit_of,
)

UNITS = {"s": "seconds", "min": "minutes", "h": "hours"}
MARK = "perecix_"  # before our id, in HA: the same one is known again when it comes back
LAMPS = ("switch", "light")
MEDIA_ACTIONS = {"play": "media_play", "pause": "media_pause", "stop": "media_stop", "next": "media_next_track", "previous": "media_previous_track"}
TEMPLATE = ("{{", "{%", "{#")


class Stays(Exception):
    """Why a scene or an automation does not move: a reason's code, and what it is about."""

    def __init__(self, reason, what=None):
        super().__init__(reason)
        self.reason, self.what = reason, what


class Rules:
    def __init__(self, home, places):
        """`places`: (target, device id) -> (its entry's index in the plan, its identifier there or None)."""
        self.home, self.places = home, places
        self.devices = {(device["target"], device["id"]): device for device in home["devices"]}
        self.refs, self.labels, self.left, self.scenes, self.automations, self.notes = [], {}, [], [], [], []

    def _id(self, item):
        """Its id in HA: the one it had there when it came from there, so it is not there twice."""
        return self.home["origins"].get(item["id"]) or MARK + item["id"]

    def all(self):
        moved = {}
        for scene in self.home["scenes"]:
            config = self._try("scene", scene["name"], lambda scene=scene: self.scene(scene))
            if config:
                moved[scene["id"]] = self._id(scene)
                self.scenes.append({"id": self._id(scene), "name": scene["name"], "notes": self.notes, "config": config})
        names = {scene["id"]: scene["name"] for scene in self.home["scenes"]}
        for item in self.home["automations"]:
            config = self._try("automation", item["name"], lambda item=item: self.automation(item, moved, names))
            if config:
                self.automations.append({"id": self._id(item), "name": item["name"], "enabled": item["enabled"], "notes": self.notes,
                                         "config": config})
        return {"refs": self.refs, "labels": self.labels, "scenes": self.scenes, "automations": self.automations, "left": self.left}

    def _try(self, kind, name, make):
        refs, labels, self.notes = len(self.refs), dict(self.labels), []
        try:
            return make()
        except Stays as why:
            del self.refs[refs:]
            self.labels = labels
            self.left.append({"kind": kind, "name": name, "reason": why.reason, "what": why.what})
            return None

    # ---- a device's part ------------------------------------------------------------------------------------

    def _device(self, item):
        device = self.devices.get((item["target"], item["device_id"]))
        if device is None:
            raise Stays("device_gone")
        if (item["target"], item["device_id"]) not in self.places:
            raise Stays("device", device["name"])
        return device

    def _ref(self, device, capability, prop):
        found = entity_of(device["driver"], capability, prop) if capability else None
        if found is None:
            raise Stays("part", device["name"])
        entry, identifier = self.places[device["target"], device["id"]]
        ref = {"device": device["name"], "entry": entry, "identifier": identifier, "domains": list(found[0]), "unique": found[1],
               "unit": unit_of(capability["type"], prop) or ("°C" if capability["type"] == "climate" else None)}
        if ref not in self.refs:
            self.refs.append(ref)
        return "@%d" % self.refs.index(ref)

    @staticmethod
    def _capability(device, channel, kind, instance=1):
        return next((item for part in device["channels"] if part.get("index") == channel for item in part.get("capabilities") or []
                     if item.get("type") == kind and item.get("instance", 1) == instance), None)

    def _main(self, device, kinds):
        """The capability of the first channel that a device's plain on/off means."""
        found = next((item for part in device["channels"] if part.get("index") == 1 for item in part.get("capabilities") or []
                      if item.get("type") in kinds), None)
        if found is None:
            raise Stays("part", device["name"])
        return found

    # ---- what is set: one form for a scene and for an automation ----------------------------------------------

    def _wanted(self, action):
        """A device's action or setting as (device, capability, {property: value}, action or None, its arguments)."""
        device = self._device(action)
        if action.get("type", "device") == "setting":
            capability = self._capability(device, action["channel"], action["capability"], action.get("instance", 1))
            if capability is None:
                raise Stays("part", device["name"])
            values = {} if action.get("property") is None else {action["property"]: action["value"]}
            return device, capability, values, None if values else action.get("action") or "press", action.get("args") or {}
        state = {key: value for key, value in action["state"].items() if value is not None}
        kind = {"climate": ("climate",), "media_player": ("media",)}.get(device["kind"], LAMPS if device["kind"] in ("lamp", "switch") else ())
        capability = self._main(device, kind)
        if "play" in state:
            return device, capability, {key: value for key, value in state.items() if key == "volume"}, "play_media", state["play"]
        return device, capability, state, None, {}

    # ---- scenes ---------------------------------------------------------------------------------------------

    def scene(self, scene):
        entities = {}
        for action in scene["actions"]:
            if action.get("type") == "tag":
                raise Stays("tag_in_scene", action["tag"])
            device, capability, values, verb, _ = self._wanted(action)
            ref = self._ref(device, capability, "on")
            state = entities.setdefault(ref, {})
            state.update(self._scene_state(device, capability["type"], values, verb))
        for ref, state in entities.items():
            if "state" not in state:  # a brightness alone: HA's scene has to say whether the lamp shines
                raise Stays("scene_part", self.refs[int(ref[1:])]["device"])
            if state["state"] in ("off", "closed"):
                entities[ref] = {"state": state["state"]}
        return {"name": scene["name"], "entities": entities}

    def _scene_state(self, device, kind, values, verb):
        name = device["name"]
        if kind == "cover":
            if verb in ("open", "close"):
                return {"state": "open", "current_position": 100} if verb == "open" else {"state": "closed", "current_position": 0}
            if set(values) == {"position"}:
                return {"state": "open" if values["position"] else "closed", "current_position": values["position"]}
            raise Stays("scene_part", name)
        if verb is not None:
            raise Stays("scene_part", name)
        if kind == "switch" and set(values) == {"on"}:
            return {"state": ON_OFF[values["on"]]}
        if kind == "light":
            return self._light(device, values, scene=True)
        if kind == "climate":
            if values.get("on") is False or values.get("mode") == "off":
                return {"state": "off"}
            if values.get("mode") in CLIMATE_MODES and not set(values) - {"on", "mode", "target_temperature", *CLIMATE_CHOICES}:
                return {"state": values["mode"], **({"temperature": values["target_temperature"]} if "target_temperature" in values else {}),
                        **{name: self._choice(device, name, values[name]) for name in CLIMATE_CHOICES if name in values}}
        if kind == "media" and values == {"on": False}:
            return {"state": "off"}
        raise Stays("scene_part", name)

    def _light(self, device, values, scene=False):
        """What a light is set to, in a scene's words or in those of light.turn_on."""
        done = {}
        for prop, value in values.items():
            if prop == "on":
                done["state"] = ON_OFF[value]
            elif prop == "brightness":
                done.update({"brightness": round(value * 2.55)} if scene else {"brightness_pct": value})
            elif prop == "color":
                done.update(rgb_color=rgb_to(value), **({"color_mode": "rgb"} if scene else {}))
            elif prop == "color_temp":
                done.update(color_temp_kelvin=value, **({"color_mode": "color_temp"} if scene else {}))
            else:
                raise Stays("setting", device["name"])
        if device["driver"] == "hue" and done and "state" not in done:
            done["state"] = "on"  # a Hue light that is given a brightness or a colour here shines
        return done

    def _choice(self, device, name, value):
        if device["driver"] != "gree":
            raise Stays("setting", device["name"])
        return GREE_FAN.get(value, value) if name == "fan_mode" else value

    # ---- automations ----------------------------------------------------------------------------------------

    def automation(self, item, moved, names):
        if item["loop_limit"]:
            raise Stays("loop_limit")
        trigger, conditions = self.trigger(item["trigger"])
        steps, light = [], None
        for action in item["actions"]:
            kind = action["type"]
            if kind == "scene":
                if action["scene_id"] not in moved:
                    raise Stays("scene", names.get(action["scene_id"]))
                made = [{"action": "scene.turn_on", "target": {"entity_id": "@scene:" + moved[action["scene_id"]]}}]
            elif kind == "wait":
                made = [{"delay": {UNITS[action["unit"]]: action["amount"]}}]
            elif kind == "notify":
                made = [self._notify(item, action)]
            elif kind == "tag":
                made = [self._tag(action)]
            elif kind in ("device", "setting"):
                made = self._steps(*self._wanted(action))
            else:
                raise Stays("wait_until")
            # A lamp's settings right after each other are one call: a brightness alone would light a lamp that is off.
            if light and len(made) == 1 and made[0].get("target") == light["target"] and made[0]["action"] == "@light.turn_on" \
                    and light["data"].get("state") in (None, made[0]["data"].get("state"), "on") and made[0]["data"].get("state") != "off":
                light["data"].update(made[0]["data"])
                continue
            steps += made
            light = made[0] if len(made) == 1 and made[0].get("action") == "@light.turn_on" else None
        for step in steps:
            self._whole(step)
        return {"alias": item["name"], "description": "", "triggers": [trigger], "conditions": conditions, "actions": steps, "mode": "single"}

    def _whole(self, step):
        """The marks this module needed only for itself, out of a finished step."""
        if step.get("action") != "@light.turn_on":
            return
        state = step["data"].pop("state", None)
        ref = step["target"]["entity_id"]
        if state is None:
            raise Stays("light_unsaid", self.refs[int(ref[1:])]["device"])
        step["action"] = "%s!%s" % (ref, "turn_on" if state == "on" else "turn_off")
        if state == "off":
            step["data"] = {}
        if not step["data"]:
            del step["data"]

    def _steps(self, device, capability, values, verb, args):
        kind, name = capability["type"], device["name"]
        ref = self._ref(device, capability, "on")
        call = lambda service, **data: {"action": "%s!%s" % (ref, service), "target": {"entity_id": ref}, **({"data": data} if data else {})}
        if kind == "light" and verb is None:
            return [{"action": "@light.turn_on", "target": {"entity_id": ref}, "data": self._light(device, values)}]
        if kind == "switch" and set(values) == {"on"}:
            return [call("turn_on" if values["on"] else "turn_off")]
        if kind == "cover" and verb in ("open", "close", "stop"):
            return [call(verb + "_cover")]
        if kind == "cover" and set(values) == {"position"}:
            return [call("set_cover_position", position=values["position"])]
        if kind == "climate" and verb is None and not set(values) - {"on", "mode", "target_temperature", *CLIMATE_CHOICES}:
            if values.get("on") is False or values.get("mode") == "off":
                return [call("set_hvac_mode", hvac_mode="off")]
            made = [call("set_hvac_mode", hvac_mode=values["mode"])] if "mode" in values else [call("turn_on")] if "on" in values else []
            made += [call("set_temperature", temperature=values["target_temperature"])] if "target_temperature" in values else []
            return made + [call("set_" + name, **{name: self._choice(device, name, values[name])}) for name in CLIMATE_CHOICES if name in values]
        if kind == "media" and not set(values) - {"on", "volume", "muted"} and values.get("on") is not True:
            made = [call("volume_set", volume_level=values["volume"] / 100)] if "volume" in values else []
            made += [call("volume_mute", is_volume_muted=values["muted"])] if "muted" in values else []
            made += [call("turn_off")] if "on" in values else []
            if verb is None:
                return made
            if verb in MEDIA_ACTIONS:
                return [call(MEDIA_ACTIONS[verb])]
            if verb == "play_media" and args["url"].startswith("http") and not args.get("image"):
                if any(mark in args["url"] + (args.get("title") or "") for mark in TEMPLATE):
                    raise Stays("template")
                media = load_request(args["url"])["media"]
                more = {**({"title": args["title"]} if args.get("title") else {}), **({"stream_type": "LIVE"} if media["streamType"] == "LIVE" else {})}
                return [*made, call("play_media", media={"media_content_id": args["url"], "media_content_type": media["contentType"]},
                                    **({"extra": more} if more else {}))]
        raise Stays("setting", name)

    def _tag(self, action):
        """Everything with a tag: a label in HA, whose members are looked for when it runs, as here."""
        tag, on, refs = action["tag"], action["state"]["on"], []
        for (target, device_id, channel), tags in self.home["tags"].items():
            device = self.devices.get((target, device_id))
            if device is None or tag.casefold() not in [item.casefold() for item in tags]:
                continue
            part = next((part for part in device["channels"] if part.get("index") == channel), None)
            capability = next((item for item in (part or {}).get("capabilities") or [] if item.get("type") in ("switch", "light", "media")), None)
            if part is not None and capability is None:
                continue  # nothing to switch on it
            if (target, device_id) not in self.places:
                raise Stays("device", device["name"])
            if capability is None or capability["type"] == "media" and on:
                raise Stays("setting", device["name"])
            refs.append(self._ref(device, capability, "on"))
        self.labels[tag] = sorted(set(refs))
        return {"action": "homeassistant.turn_on" if on else "homeassistant.turn_off", "target": {"label_id": "@label:" + tag}}

    def _notify(self, item, action):
        """A message on HA's own page, which every account of it sees: only what was for the admins may go there."""
        for_admins = action["recipients"] == "admins" or action["recipients"] == "self" and item["owner_is_admin"]
        if not for_admins:
            raise Stays("recipients")
        if action.get("camera"):
            raise Stays("picture")
        if any(mark in action["message"] + item["name"] for mark in TEMPLATE):
            raise Stays("template")
        self.notes = ["notice_page"]
        return {"action": "persistent_notification.create", "data": {"title": item["name"], "message": action["message"]}}

    # ---- what starts it -------------------------------------------------------------------------------------

    def trigger(self, trigger):
        kind = trigger["type"]
        minutes = {"for": {"minutes": trigger["for_minutes"]}} if trigger.get("for_minutes") else {}
        if kind == "time":
            made = {"trigger": "time", "at": trigger["at"] + ":00"}
        elif kind == "sun":
            offset = trigger["offset_minutes"]
            made = {"trigger": "sun", "event": trigger["event"],
                    "offset": "%s%02d:%02d:00" % ("-" if offset < 0 else "", *divmod(abs(offset), 60))}
        elif kind == "event":
            device = self._device(trigger)
            part = next((part for part in device["channels"] if part.get("index") == trigger["channel"]), {})
            ref = self._ref(device, next((item for item in part.get("capabilities") or [] if item.get("type") == "event"), None), "event")
            made = {"trigger": "event.received", "target": {"entity_id": ref}, "options": {"event_type": [trigger["event"]]}}
        elif kind in ("device", "reading"):
            made = {**self._watched(trigger), **minutes}
        else:
            raise Stays("controller")  # a controller of ours, or its machine: HA has none
        return made, conditions(trigger["days"], trigger.get("schedule"))

    def _watched(self, trigger):
        device = self._device(trigger)
        value, operator, prop = trigger["value"], trigger["operator"], trigger["property"]
        if trigger["type"] == "reading":
            capability = self._capability(device, trigger["channel"], trigger["capability"], trigger["instance"])
        elif prop == "online":
            if value is not False or device["driver"] == "hue":  # a Hue lamp without power is not a bridge out of reach
                raise Stays("trigger", device["name"])
            capability = self._main(device, ("switch", "light", "cover", "climate", "media"))
            return {"trigger": "state", "entity_id": self._ref(device, capability, "on"), "to": "unavailable"}
        elif prop == "power_w":
            capability, prop = self._main(device, ("power_meter",)), "power"
        elif prop == "room_temperature_c":
            capability, prop = self._main(device, ("climate",)), "current_temperature"
        else:
            capability = self._main(device, {"climate": ("climate",), "media_player": ("media",)}.get(device["kind"], LAMPS))
        if capability is None:
            raise Stays("part", device["name"])
        ref, kind = self._ref(device, capability, prop), capability["type"]
        if type(value) is bool and (prop in ("on", "value")) and kind not in ("climate", "media"):
            return {"trigger": "state", "entity_id": ref, "to": ON_OFF[value]}
        if kind == "climate" and prop == "on" and value is False:
            return {"trigger": "state", "entity_id": ref, "to": "off"}
        if operator in ("gt", "lt"):
            if kind == "light" and prop == "brightness":
                limit = brightness_over(value) if operator == "gt" else brightness_over(value - 1)
                return {"trigger": "numeric_state", "entity_id": ref, "attribute": "brightness", "above" if operator == "gt" else "below": limit}
            made = {"trigger": "numeric_state", "entity_id": ref, "above" if operator == "gt" else "below": value}
            if kind == "climate" and prop == "current_temperature":
                return {**made, "attribute": "current_temperature"}
            if kind.startswith("sensor") or kind == "power_meter":
                return made
        elif operator == "eq" and value in STATES.get((kind, prop), ()):
            return {"trigger": "state", "entity_id": ref, "to": value}
        raise Stays("trigger", device["name"])


def conditions(days, schedule):
    """The days and the hours of the week it may start in, as HA's time conditions."""
    if not schedule:
        return [] if len(days) == 7 else [{"condition": "time", "weekday": [WEEKDAYS[day] for day in days]}]
    groups = {}
    for day, hours in sorted(schedule.items()):
        for start, end in _ranges(hours):
            groups.setdefault((start, end), []).append(WEEKDAYS[int(day)])
    made = []
    for (start, end), week in sorted(groups.items()):
        made.append({"condition": "time", **({"after": "%02d:00:00" % start} if start else {}), **({"before": "%02d:00:00" % end} if end < 24 else {}),
                     **({"weekday": week} if len(week) < 7 else {})})
    return made if len(made) == 1 else [{"condition": "or", "conditions": made}]


def _ranges(hours):
    found = []
    for hour in sorted(hours):
        if found and found[-1][1] == hour:
            found[-1][1] = hour + 1
        else:
            found.append([hour, hour + 1])
    return found
