"""Checking a scene or an automation before it is saved: its devices, actions and trigger, against what the
devices can do and what the user may see and control.

A part of Automations (server/automations.py): its methods use the state that class sets up."""

import math
import time

from drivers._core.catalog import default_catalog
from drivers._core.errors import DriverError
from server.automation_features import (
    _channels,
    capability_instance,
    climate_capability,
    event_capability,
    settable_features,
    snapshot_channel,
    swing_capability,
    watchable_features,
)
from server.automation_rules import (
    CHOICE_ID,
    CLIMATE_CHOICES,
    CLIMATE_MODES,
    CLIMATE_SWITCHES,
    CONTROLLABLE,
    MAX_WAIT_SECONDS,
    PLAY_URL,
    PROPERTIES,
    RANK,
    SWING_LEVELS,
    SWING_SETTINGS,
    SYSTEM_PROPERTIES,
    TIME_PATTERN,
    WAIT_UNITS,
    WAIT_UNTIL_DAYS,
    clean_days,
    clean_minutes,
    clean_schedule,
    is_admin,
    wait_until_moment,
)
from server.errors import ApiFailure


class Checks:
    def _devices(self):
        """(target, device id) -> device, from the live state."""
        state = self.state()
        groups = [(edge["id"], edge) for edge in state["edges"]]
        return {(target, device["id"]): dict(device, controller_online=group["online"])
                for target, group in groups for device in group["devices"]}

    def _can_see_controller(self, user, target, devices):
        if is_admin(user) or RANK[self.accounts.level(user, target, "")] >= RANK["view"]:
            return True
        return any(RANK[self.accounts.level(user, target, device_id)] >= RANK["view"]
                   for controller, device_id in devices if controller == target)

    def _device_action(self, user, action, devices, field):
        target, device_id, wanted = action.get("target"), action.get("device_id"), action.get("state")
        device = devices.get((target, device_id)) if isinstance(target, str) and isinstance(device_id, str) else None
        if device is None or device.get("kind") not in CONTROLLABLE \
                or self.accounts.level(user, target, device_id, 1) != "control":
            raise ApiFailure(400, "invalid_device", "Unknown, read-only or not your device", {field: "invalid_device"})
        if not isinstance(wanted, dict) or type(wanted.get("on")) is not bool:
            raise ApiFailure(400, "invalid_state", "The desired state needs on: true/false", {field: "invalid_state"})
        clean = {"on": wanted["on"]}
        if "brightness" in wanted and wanted["brightness"] is not None:
            dimmable = device["kind"] == "lamp" or device["kind"] == "switch" and "brightness" in device
            if not dimmable or not wanted["on"] or type(wanted["brightness"]) is not int \
                    or not 1 <= wanted["brightness"] <= 100:
                raise ApiFailure(400, "invalid_state", "Brightness 1-100 only for a lamp that is on", {field: "invalid_state"})
            clean["brightness"] = wanted["brightness"]
        if device["kind"] == "climate":
            clean.update(self._climate_state(wanted, field, climate_capability(device)))
        elif any(key in wanted for key in ("mode", "target_temperature", *CLIMATE_CHOICES, *CLIMATE_SWITCHES)):
            raise ApiFailure(400, "invalid_state", "Only an air conditioner has a mode and a target", {field: "invalid_state"})
        if device["kind"] == "baby_swing":
            clean.update(self._swing_state(wanted, field, swing_capability(device)))
        elif any(key in wanted for key in ("moving", "pattern", "speed", "sound", "track")):
            raise ApiFailure(400, "invalid_state", "Only a baby swing has a motion", {field: "invalid_state"})
        if device["kind"] == "media_player":
            clean.update(self._play_state(wanted, field))
        elif "play" in wanted or ("volume" in wanted and device["kind"] != "baby_swing"):
            raise ApiFailure(400, "invalid_state", "Only a media player plays", {field: "invalid_state"})
        return {"type": "device", "target": target, "device_id": device_id, "state": clean}

    @staticmethod
    def _climate_state(wanted, field, capability=None):
        """An air conditioner's wanted state: on (optionally in a mode, to a target temperature, with its fan, louvres,
        preset and switches) or off. A choice must be in the unit's own list when it reported one."""
        clean = {}
        options = (capability or {}).get("options") or {}
        for name, listed in CLIMATE_CHOICES.items():
            value = wanted.get(name)
            if value is None:
                continue
            if not wanted["on"] or not isinstance(value, str) or not CHOICE_ID.fullmatch(value) \
                    or (listed in options and value not in options[listed]):
                raise ApiFailure(400, "invalid_state", "%s: one of the unit's own, only when it is on" % name, {field: "invalid_state"})
            clean[name] = value
        for name in CLIMATE_SWITCHES:
            if wanted.get(name) is None:
                continue
            if not wanted["on"] or type(wanted[name]) is not bool:
                raise ApiFailure(400, "invalid_state", "%s: true/false, only when it is on" % name, {field: "invalid_state"})
            clean[name] = wanted[name]
        if wanted.get("mode") is not None:
            if not wanted["on"] or wanted["mode"] not in CLIMATE_MODES:
                raise ApiFailure(400, "invalid_state", "A mode only when it is on", {field: "invalid_state"})
            clean["mode"] = wanted["mode"]
        if wanted.get("target_temperature") is not None:
            target = wanted["target_temperature"]
            if not wanted["on"] or type(target) not in (int, float) or not 5 <= target <= 35:
                raise ApiFailure(400, "invalid_state", "A target of 5-35 °C only when it is on", {field: "invalid_state"})
            clean["target_temperature"] = target
        return clean

    @staticmethod
    def _swing_state(wanted, field, capability=None):
        """A baby swing's wanted state: off, or, while it already runs, its pattern, speed, sound, track, volume (and
        its motion stopped). Switching it on or starting its motion is never an automation's: refused (safety)."""
        if wanted.get("moving") is True:
            raise ApiFailure(400, "swing_start_not_allowed", "For safety an automation may not start a baby swing's motion",
                             {field: "swing_start_not_allowed"})
        clean = {}
        options = (capability or {}).get("options") or {}
        for name, listed in SWING_SETTINGS.items():
            value = wanted.get(name)
            if value is None:
                continue
            if not wanted["on"] or not isinstance(value, str) or not CHOICE_ID.fullmatch(value) \
                    or (listed in options and value not in options[listed]):
                raise ApiFailure(400, "invalid_state", "%s: one of the swing's own, only while it runs" % name, {field: "invalid_state"})
            clean[name] = value
        for name in SWING_LEVELS:
            value = wanted.get(name)
            if value is None:
                continue
            if not wanted["on"] or type(value) is not int or not 1 <= value <= 5:
                raise ApiFailure(400, "invalid_state", "%s: 1-5, only while it runs" % name, {field: "invalid_state"})
            clean[name] = value
        for name in ("sound", "moving"):
            if wanted.get(name) is None:
                continue
            if not wanted["on"] or type(wanted[name]) is not bool:
                raise ApiFailure(400, "invalid_state", "%s: true/false, only while it runs" % name, {field: "invalid_state"})
            clean[name] = wanted[name]
        return clean

    @staticmethod
    def _play_state(wanted, field):
        """A media player's wanted state: on with what to play (and the volume), or off (nothing plays)."""
        play, volume, clean = wanted.get("play"), wanted.get("volume"), {}
        if wanted["on"]:
            if not isinstance(play, dict) or not isinstance(play.get("url"), str) or not PLAY_URL.fullmatch(play["url"].strip()) \
                    or not isinstance(play.get("title", ""), str) or len(play.get("title") or "") > 80:
                raise ApiFailure(400, "invalid_play", "Give an http(s) address or a sound to play", {field: "invalid_play"})
            clean["play"] = {"url": play["url"].strip(), "title": (play.get("title") or "").strip()}
        elif play is not None:
            raise ApiFailure(400, "invalid_play", "Nothing plays when it is off", {field: "invalid_play"})
        if volume is not None:
            if type(volume) is not int or not 0 <= volume <= 100:
                raise ApiFailure(400, "invalid_state", "Volume 0-100", {field: "invalid_state"})
            clean["volume"] = volume
        return clean

    def _setting_action(self, user, action, devices, field):
        """One feature of a device set to a value (a LED, a timer, a limit, a preset, an effect) or a button
        pressed: one of what it reported (settable_features), the value checked by the catalogue."""
        target, device_id = action.get("target"), action.get("device_id")
        device = devices.get((target, device_id)) if isinstance(target, str) and isinstance(device_id, str) else None
        channel = action.get("channel")
        if device is None or type(channel) is not int \
                or self.accounts.level(user, target, device_id, channel) != "control":
            raise ApiFailure(400, "invalid_device", "Unknown, read-only or not your device", {field: "invalid_device"})
        prop = action.get("property")
        verb = None if prop is not None else action.get("action") or "press"  # an action (a button's press: default)
        feature = next((item for item in settable_features(device) if item["channel"] == channel
                        and item["capability"] == action.get("capability") and item["instance"] == action.get("instance", 1)
                        and item["property"] == prop and item.get("action") == verb), None)
        if feature is None:
            raise ApiFailure(400, "invalid_setting", "The device has no such setting", {field: "invalid_setting"})
        clean = {"type": "setting", "target": target, "device_id": device_id, "channel": channel,
                 "capability": feature["capability"], "instance": feature["instance"], "property": prop}
        reported = next(item for item in next(item for item in _channels(device) if item["index"] == channel)["capabilities"]
                        if isinstance(item, dict) and item.get("type") == feature["capability"]
                        and item.get("instance", 1) == feature["instance"])
        if (reported.get("options") or {}).get("installer") is True and not is_admin(user):
            raise ApiFailure(400, "invalid_setting", "An installer's setting: admins only", {field: "invalid_setting"})
        if verb is not None and feature["kind"] == "press":
            return dict(clean, action=verb)
        if verb is not None:  # an action with its arguments, as the catalogue checks them on the controller
            args = action.get("args")
            try:
                args = default_catalog().check_action(capability_instance(reported), verb, args)
            except DriverError:
                raise ApiFailure(400, "invalid_value", "Not a value of this action", {field: "invalid_value"})
            texts = [value for name, value in args.items() if isinstance(value, str)]
            if any(len(value) > 200 for value in texts) or verb in ("text", "open", "press") and not all(value.strip() for value in texts)                     or verb == "play_media" and not PLAY_URL.fullmatch(args["url"]):
                raise ApiFailure(400, "invalid_value", "Not a value of this action", {field: "invalid_value"})
            return dict(clean, action=verb, args=args)
        try:  # the value as the catalogue checks it on the central and the controller (type, range, step, list)
            value = default_catalog().check_set(capability_instance(reported), {prop: action.get("value")})[prop]
        except DriverError:
            raise ApiFailure(400, "invalid_value", "Not a value of this setting", {field: "invalid_value"})
        return dict(clean, value=value)

    def _apply_setting(self, user, action):
        """Sets one feature (or presses a button) on a device, as the user may control it."""
        result = {"type": "setting", "target": action["target"], "device_id": action["device_id"]}
        device = self._devices().get((action["target"], action["device_id"]))
        if device is None:
            return dict(result, ok=False, error="device_missing")
        result["name"] = device.get("name")
        if self.accounts.level(user, action["target"], action["device_id"], action["channel"]) != "control":
            return dict(result, ok=False, error="forbidden")
        if not device.get("controller_online", True) or not device.get("online", True):
            return dict(result, ok=False, error="offline")
        params = {"channel": action["channel"], "capability": action["capability"], "instance": action["instance"]}
        if action["property"] is None:
            params.update(action=action.get("action") or "press", args=action.get("args") or {})
        else:
            params["set"] = {action["property"]: action["value"]}
        error = self._command(action["target"], action["device_id"], {"action": "capability", "params": params})
        return dict(result, ok=not error, **({"error": error} if error else {}))

    @staticmethod
    def _tag_action(action, field):
        """Every device (channel) with a tag, on or off: which ones is decided when it runs (a device tagged later
        is in it too), each by the runner's own access."""
        tag, wanted = action.get("tag"), action.get("state")
        if not isinstance(tag, str) or not 0 < len(tag.strip()) <= 40:
            raise ApiFailure(400, "invalid_tag", "Pick a tag", {field: "invalid_tag"})
        if not isinstance(wanted, dict) or type(wanted.get("on")) is not bool:
            raise ApiFailure(400, "invalid_state", "The desired state needs on: true/false", {field: "invalid_state"})
        return {"type": "tag", "tag": " ".join(tag.split()), "state": {"on": wanted["on"]}}

    def _scene_actions(self, user, actions, devices):
        if not isinstance(actions, list) or not 1 <= len(actions) <= 30:
            raise ApiFailure(400, "invalid_actions", "Add 1-30 devices", {"actions": "invalid_actions"})
        # Devices' main states, tags, and any setting or button (a LED, an effect, a TV's app): AUT-H4.
        clean = [self._tag_action(action, "actions.%d" % index) if isinstance(action, dict) and action.get("type") == "tag"
                 else self._setting_action(user, action, devices, "actions.%d" % index)
                 if isinstance(action, dict) and action.get("type") == "setting"
                 else self._device_action(user, action if isinstance(action, dict) else {}, devices, "actions.%d" % index)
                 for index, action in enumerate(actions)]
        tags = [action["tag"].casefold() for action in clean if action["type"] == "tag"]
        clean_devices = [action for action in clean if action["type"] == "device"]
        if len({(action["target"], action["device_id"]) for action in clean_devices}) != len(clean_devices) \
                or len(set(tags)) != len(tags):
            raise ApiFailure(400, "duplicate_device", "A device is in the scene twice", {"actions": "duplicate_device"})
        return clean

    def _trigger(self, user, trigger, devices):
        if not isinstance(trigger, dict):
            raise ApiFailure(400, "invalid_trigger", "Invalid trigger", {"trigger": "invalid_trigger"})
        kind = trigger.get("type")
        days = clean_days(trigger.get("days"), "trigger.days")
        # The conditions (not the time and sun triggers, those start at one moment) may have hours of the week;
        # their days then follow from it.
        schedule = clean_schedule(trigger.get("schedule")) if kind in ("device", "reading", "event", "controller", "system") else None
        if schedule:
            days = sorted(int(day) for day in schedule)
        if kind == "time":
            if not isinstance(trigger.get("at"), str) or not TIME_PATTERN.match(trigger["at"]):
                raise ApiFailure(400, "invalid_time", "Time must be HH:MM", {"trigger.at": "invalid_time"})
            return {"type": "time", "at": trigger["at"], "days": days}
        if kind == "sun":
            if trigger.get("event") not in ("sunrise", "sunset"):
                raise ApiFailure(400, "invalid_trigger", "Sunrise or sunset", {"trigger.event": "invalid_trigger"})
            offset = clean_minutes(trigger.get("offset_minutes", 0), -180, 180, "trigger.offset_minutes")
            return {"type": "sun", "event": trigger["event"], "offset_minutes": offset, "days": days}
        if kind == "device":
            target, device_id, prop = trigger.get("target"), trigger.get("device_id"), trigger.get("property")
            device = devices.get((target, device_id)) if isinstance(target, str) and isinstance(device_id, str) else None
            if device is None or RANK[self.accounts.level(user, target, device_id)] < RANK["view"]:
                raise ApiFailure(400, "invalid_device", "Unknown device", {"trigger.device": "invalid_device"})
            if prop not in PROPERTIES or (PROPERTIES[prop][1] and device.get("kind") not in PROPERTIES[prop][1]) \
                    or (prop == "power_w" and not device.get("meter")) \
                    or (prop == "brightness" and device.get("kind") == "switch" and "brightness" not in device):
                raise ApiFailure(400, "invalid_property", "The device has no such value", {"trigger.property": "invalid_property"})
            value_type = PROPERTIES[prop][0]
            operator, value = trigger.get("operator", "eq"), trigger.get("value")
            if value_type == "bool":
                if operator != "eq" or type(value) is not bool:
                    raise ApiFailure(400, "invalid_value", "Pick yes or no", {"trigger.value": "invalid_value"})
            elif operator not in ("gt", "lt") or type(value) not in (int, float) or not math.isfinite(value) \
                    or not -10000 <= value <= 10000:
                raise ApiFailure(400, "invalid_value", "Give a number and above/below", {"trigger.value": "invalid_value"})
            minutes = clean_minutes(trigger.get("for_minutes", 0), 0, 1440, "trigger.for_minutes")
            return {"type": "device", "target": target, "device_id": device_id, "property": prop,
                    "operator": operator, "value": value, "for_minutes": minutes, "days": days, "schedule": schedule}
        if kind == "reading":
            # Any reading or state of any channel (watchable_features): a socket of a strip, a sensor, a door…
            target, device_id = trigger.get("target"), trigger.get("device_id")
            device = devices.get((target, device_id)) if isinstance(target, str) and isinstance(device_id, str) else None
            if device is None or RANK[self.accounts.level(user, target, device_id)] < RANK["view"]:
                raise ApiFailure(400, "invalid_device", "Unknown device", {"trigger.device": "invalid_device"})
            feature = next((item for item in watchable_features(device) if item["channel"] == trigger.get("channel")
                            and item["capability"] == trigger.get("capability") and item["instance"] == trigger.get("instance", 1)
                            and item["property"] == trigger.get("property")), None)
            if feature is None:
                raise ApiFailure(400, "invalid_property", "The device has no such value", {"trigger.property": "invalid_property"})
            operator, value = trigger.get("operator", "eq"), trigger.get("value")
            if feature["kind"] == "bool":
                valid = operator == "eq" and type(value) is bool
            elif feature["kind"] == "enum":
                valid = operator in ("eq", "ne") and value in feature["values"]
            elif feature["kind"] == "text":
                valid = operator in ("eq", "ne") and isinstance(value, str) and 0 < len(value.strip()) <= 200
                value = value.strip() if valid else value
            else:
                valid = operator in ("gt", "lt") and type(value) in (int, float) and math.isfinite(value) \
                    and -1000000 <= value <= 1000000
            if not valid:
                raise ApiFailure(400, "invalid_value", "Give a value the reading can have", {"trigger.value": "invalid_value"})
            minutes = clean_minutes(trigger.get("for_minutes", 0), 0, 1440, "trigger.for_minutes")
            return {"type": "reading", "target": target, "device_id": device_id, "channel": feature["channel"],
                    "capability": feature["capability"], "instance": feature["instance"], "property": feature["property"],
                    "operator": operator, "value": value, "for_minutes": minutes, "days": days, "schedule": schedule}
        if kind == "event":
            # A button pressed (a Shelly input's single, double, triple or long press…): on its channel.
            target, device_id, channel, event = trigger.get("target"), trigger.get("device_id"), trigger.get("channel"), trigger.get("event")
            device = devices.get((target, device_id)) if isinstance(target, str) and isinstance(device_id, str) else None
            if device is None or RANK[self.accounts.level(user, target, device_id)] < RANK["view"]:
                raise ApiFailure(400, "invalid_device", "Unknown device", {"trigger.device": "invalid_device"})
            item = event_capability(device, channel) if type(channel) is int else None
            if item is None or event not in ((item.get("options") or {}).get("events") or []):
                raise ApiFailure(400, "invalid_event", "The device has no such button event", {"trigger.event": "invalid_event"})
            return {"type": "event", "target": target, "device_id": device_id, "channel": channel, "event": event,
                    "days": days, "schedule": schedule}
        if kind == "controller":
            target = trigger.get("target")
            state = self.state()
            known = target in {edge["id"] for edge in state["edges"]}
            if not isinstance(target, str) or not known or not self._can_see_controller(user, target, devices):
                raise ApiFailure(400, "invalid_controller", "Unknown controller", {"trigger.target": "invalid_controller"})
            minutes = clean_minutes(trigger.get("for_minutes", 5), 0, 1440, "trigger.for_minutes")
            return {"type": "controller", "target": target, "for_minutes": minutes, "days": days, "schedule": schedule}
        if kind == "system":
            # The controllers' own data is shown to admins only, so only they can watch it.
            if not is_admin(user):
                raise ApiFailure(400, "invalid_trigger", "Admin rights required", {"trigger.type": "invalid_trigger"})
            target, prop = trigger.get("target"), trigger.get("property")
            if not isinstance(target, str) or target not in {edge["id"] for edge in self.state()["edges"]}:
                raise ApiFailure(400, "invalid_controller", "Unknown controller", {"trigger.target": "invalid_controller"})
            if prop not in SYSTEM_PROPERTIES:
                raise ApiFailure(400, "invalid_property", "No such value", {"trigger.property": "invalid_property"})
            low, high = SYSTEM_PROPERTIES[prop]
            operator, value = trigger.get("operator"), trigger.get("value")
            if operator not in ("gt", "lt") or type(value) not in (int, float) or not math.isfinite(value)                     or not low <= value <= high:
                raise ApiFailure(400, "invalid_value", "Give a number in %s-%s and above/below" % (low, high),
                                 {"trigger.value": "invalid_value"})
            minutes = clean_minutes(trigger.get("for_minutes", 10), 0, 1440, "trigger.for_minutes")
            return {"type": "system", "target": target, "property": prop, "operator": operator, "value": value,
                    "for_minutes": minutes, "days": days, "schedule": schedule}
        raise ApiFailure(400, "invalid_trigger", "Unknown trigger type", {"trigger.type": "invalid_trigger"})

    def _automation_actions(self, user, actions, devices):
        if not isinstance(actions, list) or not 1 <= len(actions) <= 20:
            raise ApiFailure(400, "invalid_actions", "Add 1-20 actions", {"actions": "invalid_actions"})
        scenes = {scene["id"]: scene for scene in self._scenes()}
        user_ids = {item["id"] for item in self.accounts.users()} if is_admin(user) else set()
        clean = []
        for index, action in enumerate(actions):
            field = "actions.%d" % index
            action = action if isinstance(action, dict) else {}
            if action.get("type") == "device":
                clean.append(self._device_action(user, action, devices, field))
            elif action.get("type") == "tag":
                clean.append(self._tag_action(action, field))
            elif action.get("type") == "setting":
                clean.append(self._setting_action(user, action, devices, field))
            elif action.get("type") == "scene":
                scene = scenes.get(action.get("scene_id"))
                if scene is None or not self._can_run_scene(user, scene):
                    raise ApiFailure(400, "invalid_scene", "Unknown scene", {field: "invalid_scene"})
                clean.append({"type": "scene", "scene_id": scene["id"]})
            elif action.get("type") == "wait":
                amount, unit = action.get("amount"), action.get("unit")
                if type(amount) is not int or unit not in WAIT_UNITS or not 1 <= amount * WAIT_UNITS[unit] <= MAX_WAIT_SECONDS:
                    raise ApiFailure(400, "invalid_wait", "Wait 1 second to 7 days", {field: "invalid_wait"})
                clean.append({"type": "wait", "amount": amount, "unit": unit})
            elif action.get("type") == "wait_until":
                at = action.get("at")
                moment = wait_until_moment(at)
                if moment is None or moment > time.time() + WAIT_UNTIL_DAYS * 86400:
                    raise ApiFailure(400, "invalid_wait_until", "A date and time within a year", {field: "invalid_wait_until"})
                clean.append({"type": "wait_until", "at": at})
            elif action.get("type") == "notify":
                recipients, message = action.get("recipients"), action.get("message")
                # A user can only notify themselves; an admin also the admins or chosen users.
                allowed = recipients == "self" or (is_admin(user) and (recipients == "admins" or (
                    isinstance(recipients, list) and recipients and all(item in user_ids for item in recipients))))
                if not allowed:
                    raise ApiFailure(400, "invalid_recipients", "Pick who gets it", {field: "invalid_recipients"})
                if not isinstance(message, str) or not message.strip() or len(message.strip()) > 300:
                    raise ApiFailure(400, "invalid_message", "Message of 1-300 characters", {field: "invalid_message"})
                item = {"type": "notify", "recipients": sorted(set(recipients)) if isinstance(recipients, list) else recipients,
                        "message": message.strip()}
                camera = action.get("camera")
                if camera is not None:  # a camera's picture taken when it runs, in the notification
                    camera = camera if isinstance(camera, dict) else {}
                    device = devices.get((camera.get("target"), camera.get("device_id")))
                    if device is None or snapshot_channel(device) is None or                             self.accounts.level(user, camera["target"], camera["device_id"], snapshot_channel(device)) is None:
                        raise ApiFailure(400, "invalid_camera", "Pick a camera that takes pictures", {field: "invalid_camera"})
                    item["camera"] = {"target": camera["target"], "device_id": camera["device_id"]}
                clean.append(item)
            else:
                raise ApiFailure(400, "invalid_actions", "Unknown action", {field: "invalid_actions"})
        if all(action["type"] in ("wait", "wait_until") for action in clean):
            raise ApiFailure(400, "only_waits", "Add something to do besides waiting", {"actions": "only_waits"})
        return clean
