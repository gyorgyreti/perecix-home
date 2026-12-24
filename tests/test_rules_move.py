"""Scenes and automations between Perecix Home and Home Assistant: boot/migration/rules.py one way, server/ha_rules.py the
other. Whatever moves means the same there, and whatever does not is told. With a real Home Assistant:
python -m tools.boot_env move, and take."""

import copy
import json
import random
import sqlite3
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from boot.migration import rules as to_ha  # noqa: E402
from boot.sample import rules as sample  # noqa: E402
from server import ha_features, ha_import, ha_rules  # noqa: E402
from server.automations import Automations  # noqa: E402
from tests.test_automations import ADMIN, FakeAccounts  # noqa: E402

NAMES = {"Kitchen switch": "shelly", "Hue bridge": "hue", "Living room speaker": "cast", "Air conditioner": "gree"}
EVERY, WORK = list(range(7)), [0, 1, 2, 3, 4]
AIR = {"type": "climate", "instance": 1, "options": {
    "modes": ["auto", "cool", "dry", "fan_only", "heat"], "fan_modes": ["auto", "low", "medium_low", "medium", "medium_high", "high"],
    "swing_modes": ["default", "full_swing"], "min": 16, "max": 30, "step": 1}, "state": {"on": False, "mode": "cool", "current_temperature": 24.0}}
CHANNELS = {}


def setUpModule():
    for name, driver in NAMES.items():
        CHANNELS[name] = [{"index": 1, "capabilities": [AIR]}] if driver == "gree" else sample.channels(driver)


def light(name, channel, prop, value, capability="light"):
    return {"type": "setting", "target": "edge", "device_id": name, "channel": channel, "capability": capability, "instance": 1, "property": prop, "value": value}


def reading(name, channel, capability, prop, operator, value, **more):
    return {"type": "reading", "target": "edge", "device_id": name, "channel": channel, "capability": capability, "instance": 1, "property": prop,
            "operator": operator, "value": value, "for_minutes": 0, "days": EVERY, "schedule": None, **more}


def device(name, **state):
    return {"type": "device", "target": "edge", "device_id": name, "state": state}


class Both(unittest.TestCase):
    """A home whose devices are their drivers' own mocks, and a Home Assistant whose entities carry the ids those have there."""

    def setUp(self):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        db.execute("CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT, role TEXT, created_at REAL)")
        db.execute("INSERT INTO users VALUES (?, ?, ?, 0)", (ADMIN["id"], ADMIN["name"], ADMIN["role"]))
        kinds = {"shelly": "switch", "hue": "lamp", "cast": "media_player", "gree": "climate"}
        self.devices = {name: {"id": name, "name": name, "kind": kinds[driver], "on": False, "online": True, "driver": driver, "target": "edge",
                               "channels": copy.deepcopy(CHANNELS[name]), **({"brightness": 1} if driver == "hue" else {})}
                        for name, driver in NAMES.items()}
        state = lambda: {"edges": [{"id": "edge", "name": "Home", "online": True, "devices": list(self.devices.values())}]}
        self.auto = Automations(db, threading.Lock(), lambda: None, state, lambda *_: (200, {}), FakeAccounts())
        self.auto.initialize()
        self.items, self.files, self.states, self.labels = [], {name: [] for name in ha_rules.FILES}, {}, []

    # ---- to Home Assistant --------------------------------------------------------------------------------------------

    def plan(self, scenes=(), automations=(), given=None, **more):
        home = {"devices": [{**item, "simulated": 0} for item in self.devices.values()], "tags": {}, "origins": {}, "scenes": [
            {"id": "s%d" % index, "name": "Scene %d" % index, "actions": actions} for index, actions in enumerate(scenes)], "automations": [
            {"id": "a%d" % index, "name": "Automation %d" % index, "enabled": True, "loop_limit": None, "owner_is_admin": True, "trigger": trigger, "actions": actions}
            for index, (trigger, actions) in enumerate(automations)], **more}
        home.update(given or {})
        places = {("edge", name): (index, None) for index, name in enumerate(self.devices)}
        return to_ha.Rules(home, places).all()

    def entity(self, ref):
        """The ref's entity in this Home Assistant, made with the unique id a real one gives it."""
        name = ref["device"]
        unique = "%s-%s" % ("A8032AB1C2F5", ref["unique"]) if NAMES[name] == "shelly" else ref["unique"] or name
        found = next((item for item in self.items if (item["unique_id"], item["config_entry_id"]) == (unique, name)), None)
        if found is None:
            found = {"id": "id%d" % len(self.items), "entity_id": "%s.thing_%d" % (ref["domains"][0], len(self.items)), "unique_id": unique, "platform": NAMES[name],
                     "config_entry_id": name, "device_id": "of " + name, "labels": [], "unit": ref["unit"]}
            self.items.append(found)
        return found["entity_id"]

    def arrive(self, plan):
        """What perecix_import/rules.py does with the plan, without a Home Assistant."""
        names = [self.entity(ref) for ref in plan["refs"]]
        scenes = {}
        for tag, members in plan["labels"].items():
            self.labels.append({"label_id": tag.lower(), "name": tag})
            for ref in members:
                next(item for item in self.items if item["entity_id"] == names[int(ref[1:])])["labels"].append(tag.lower())

        def filled(value, key=None):
            if isinstance(value, dict):
                return {(names[int(name[1:])] if key == "entities" else name): filled(item, name) for name, item in value.items()}
            if isinstance(value, list):
                return [filled(item) for item in value]
            if key not in ("entity_id", "label_id", "action") or not value.startswith("@"):
                return value
            if value[1].isdigit():
                number, _, service = value[1:].partition("!")
                return names[int(number)].partition(".")[0] + "." + service if service else names[int(number)]
            return scenes[value[7:]] if value.startswith("@scene:") else value[7:].lower()
        for kind, file, platform in (("scene", "scenes.yaml", "homeassistant"), ("automation", "automations.yaml", "automation")):
            for item in plan[kind + "s"]:
                scenes[item["id"]] = "%s.%s" % (kind, item["id"])
                self.items.append({"id": item["id"], "entity_id": scenes[item["id"]], "unique_id": item["id"], "platform": platform, "name": None})
                self.files[file].append({"id": item["id"], **filled(item["config"])})
                self.states[scenes[item["id"]]] = "on" if item.get("enabled", True) else "off"

    # ---- and back ---------------------------------------------------------------------------------------------------

    def home(self, **config):
        registries = {"core.config": {"unit_system_v2": "metric", **config}, "core.entity_registry": {"entities": self.items},
                      "core.label_registry": {"labels": self.labels}, "core.restore_state": {"states": self.states},
                      **{name: yaml.safe_dump(value, sort_keys=False) if not isinstance(value, str) else value for name, value in self.files.items()}}
        return ha_rules.of_home(registries, {(name, None): index for index, name in enumerate(self.devices)})

    def bring(self, **config):
        def tag(target, device_id, channel, name):
            part = next(part for part in self.devices[device_id]["channels"] if part["index"] == channel)
            part["tags"] = sorted({*part.get("tags", []), name})
        here = ha_rules.Home(self.auto, ADMIN, dict(enumerate(self.devices.values())), tag)
        return ha_rules.bring(self.home(**config), here)

    def one(self, **config):
        """Home Assistant's own automation, as ours or the reason it stays."""
        self.files["automations.yaml"] = [{"id": "1", "alias": "Own", "triggers": [{"trigger": "time", "at": "07:30:00"}], "conditions": [],
                                           "actions": [{"action": "switch.turn_on", "target": {"entity_id": "switch.kitchen"}}], **config}]
        result = self.bring()
        return result["left"][0]["reason"] if result["left"] else next(item for item in self.auto._automations() if item["name"] == "Own")


class RoundTripTest(Both):
    def test_what_goes_to_home_assistant_comes_back_the_same(self):
        hue, plug, speaker, air = "Hue bridge", "Kitchen switch", "Living room speaker", "Air conditioner"
        scenes = [
            [device(hue, on=True, brightness=40), light(hue, 2, "on", True), light(hue, 2, "color", "#ff8800"), device(plug, on=False)],
            [device(air, on=True, mode="heat", target_temperature=22, fan_mode="medium_low"), device(speaker, on=False)],
            [device(air, on=False), light(hue, 3, "on", True), light(hue, 3, "color_temp", 2700)]]
        when = {"for_minutes": 0, "days": EVERY, "schedule": None}
        watch = lambda name, prop, operator, value, **more: {"type": "device", "target": "edge", "device_id": name, "property": prop, "operator": operator,
                                                             "value": value, **when, **more}
        notify = {"type": "notify", "recipients": "admins", "message": "Look: 50 % {ready}"}
        automations = [
            ({"type": "sun", "event": "sunset", "offset_minutes": -45, "days": WORK}, [{"type": "scene", "scene_id": "s0"}]),
            ({"type": "time", "at": "07:05", "days": [5, 6]}, [device(speaker, on=True, play={"url": "http://radio.example.com/a.mp3", "title": "Radio"}, volume=20)]),
            (reading(plug, 1, "power_meter", "power", "lt", 5, for_minutes=3, schedule={"0": [8, 9, 20], "3": [0]}, days=[0, 3]), [notify]),
            ({"type": "event", "target": "edge", "device_id": hue, "channel": sample.HUE_SWITCH, "event": "short_release", "days": EVERY, "schedule": None},
             [light(hue, 2, "on", True), {"type": "wait", "amount": 90, "unit": "s"}, light(hue, 2, "on", False)]),
            (reading(hue, sample.HUE_SENSOR, "sensor:motion", "value", "eq", True), [device(hue, on=True, brightness=7)]),
            (reading(hue, sample.HUE_SENSOR, "sensor:temperature", "value", "gt", 25.5), [device(air, on=True, mode="cool"), {"type": "wait", "amount": 2, "unit": "h"}, device(air, on=False)]),
            (watch(hue, "brightness", "gt", 33), [device(plug, on=True)]), (watch(hue, "brightness", "lt", 71), [device(plug, on=False)]),
            (watch(plug, "on", "eq", False, for_minutes=10), [notify]), (watch(air, "room_temperature_c", "gt", 26), [notify]),
            (watch(plug, "online", "eq", False, for_minutes=5), [notify]), (watch(air, "on", "eq", False), [notify])]
        plan = self.plan(scenes, automations)
        self.assertEqual(plan["left"], [])
        self.arrive(json.loads(json.dumps(plan)))
        result = self.bring()
        self.assertEqual(result["left"], [])
        kept = {item["name"]: item for item in self.auto._scenes() + self.auto._automations()}
        for index, actions in enumerate(scenes):
            self.assertEqual(kept["Scene %d" % index]["actions"], actions)
        first = kept["Scene 0"]["id"]
        for index, (trigger, actions) in enumerate(automations):
            with self.subTest(index):
                self.assertEqual(kept["Automation %d" % index]["trigger"], trigger)
                self.assertEqual(kept["Automation %d" % index]["actions"], [{**action, "scene_id": first} if action["type"] == "scene" else action for action in actions])
        # Once more: nothing is made twice.
        again = self.bring()
        self.assertEqual((again["left"], len(again["moved"])), ([], len(scenes) + len(automations)))
        self.assertEqual(len(self.auto._scenes()) + len(self.auto._automations()), len(kept))

    def test_a_tag_goes_as_a_label_and_comes_back_as_a_tag(self):
        action = {"type": "tag", "tag": "Evening", "state": {"on": False}}
        tags = {("edge", "Kitchen switch", 1): ["evening"], ("edge", "Hue bridge", 2): ["Room", "Evening"], ("edge", "Hue bridge", sample.HUE_SENSOR): ["Evening"]}
        plan = self.plan([], [({"type": "time", "at": "22:00", "days": EVERY}, [action])], tags=tags)
        self.assertEqual((plan["left"], len(plan["labels"]["Evening"])), ([], 2))  # a sensor cannot be switched
        self.arrive(plan)
        self.assertEqual(self.bring()["left"], [])
        self.assertEqual(self.auto._automations()[0]["actions"], [action])
        self.assertEqual([part.get("tags") for part in self.devices["Hue bridge"]["channels"][:2]], [None, ["Evening"]])
        # A tag that is on something else here too would switch that as well.
        self.auto.delete_automation(ADMIN, self.auto._automations()[0]["id"])
        self.devices["Hue bridge"]["channels"][2]["tags"] = ["Evening"]
        self.assertEqual([item["reason"] for item in self.bring()["left"]], ["label"])

    def test_one_that_was_changed_here_stays_and_goes_back_as_the_same_one(self):
        self.arrive(self.plan([[device("Kitchen switch", on=True)]], [({"type": "time", "at": "07:05", "days": EVERY}, [{"type": "scene", "scene_id": "s0"}])]))
        self.bring()
        scene, automation = self.auto._scenes()[0], self.auto._automations()[0]
        self.assertEqual({self.auto.origins()[item["id"]] for item in (scene, automation)}, {"perecix_s0", "perecix_a0"})
        self.auto.save_scene(ADMIN, {**scene, "actions": [device("Kitchen switch", on=False)]})
        result = self.bring()
        self.assertEqual(([item["reason"] for item in result["left"]], [item["kind"] for item in result["moved"]]), (["own_version"], ["automation"]))
        self.assertEqual(self.auto._scenes()[0]["actions"], [device("Kitchen switch", on=False)])
        back = self.plan(given={"scenes": self.auto._scenes(), "automations": [{**automation, "owner_is_admin": True}], "origins": self.auto.origins()})
        self.assertEqual([item["id"] for item in back["scenes"] + back["automations"]], ["perecix_s0", "perecix_a0"])


class ToHomeAssistantTest(Both):
    def stays(self, trigger=None, *actions, **more):
        plan = self.plan([], [(trigger or {"type": "time", "at": "07:05", "days": EVERY}, list(actions) or [device("Kitchen switch", on=True)])], **more)
        self.assertEqual((plan["automations"], plan["refs"]), ([], []))
        return plan["left"][0]["reason"]

    def test_what_would_mean_something_else_stays_with_the_reason(self):
        notify = {"type": "notify", "recipients": "admins", "message": "Look"}
        gone = {**device("Kitchen switch", on=True), "device_id": "gone"}
        for reason, trigger, action in (
                ("controller", {"type": "controller", "target": "edge", "for_minutes": 5, "days": EVERY, "schedule": None}, notify),
                ("wait_until", None, {"type": "wait_until", "at": "2027-01-01T08:00"}), ("recipients", None, {**notify, "recipients": ["anna"]}),
                ("picture", None, {**notify, "camera": {"target": "edge", "device_id": "x"}}), ("template", None, {**notify, "message": "{{ states }}"}),
                ("device_gone", None, gone), ("light_unsaid", None, light("Kitchen switch", 7, "brightness", 40)),
                ("setting", None, device("Living room speaker", on=True, play={"url": "say:Good morning", "title": ""})),
                ("setting", None, light("Hue bridge", 2, "effect", "candle"))):
            with self.subTest(reason):
                if reason == "light_unsaid":  # a Shelly's dimmer stays off when only its brightness is given
                    self.devices["Kitchen switch"]["channels"].append({"index": 7, "capabilities": [{"type": "light", "instance": 1, "native": "light:0"}]})
                self.assertEqual(self.stays(trigger, action), reason)
        self.assertEqual(self.stays(None, notify, given={"automations": [{
            "id": "a", "name": "A", "enabled": True, "loop_limit": 5, "owner_is_admin": True, "trigger": {"type": "time", "at": "07:05", "days": EVERY}, "actions": [notify]}]}), "loop_limit")

    def test_a_scene_that_stays_keeps_its_automation_too(self):
        plan = self.plan([[{"type": "tag", "tag": "Evening", "state": {"on": False}}]], [({"type": "time", "at": "07:05", "days": EVERY}, [{"type": "scene", "scene_id": "s0"}])])
        self.assertEqual([(item["kind"], item["reason"], item["what"]) for item in plan["left"]], [("scene", "tag_in_scene", "Evening"), ("automation", "scene", "Scene 0")])

    def test_a_device_that_does_not_go_takes_its_rules_out(self):
        home = {"devices": list(self.devices.values()), "tags": {}, "origins": {}, "automations": [], "scenes": [{"id": "s", "name": "S", "actions": [device("Hue bridge", on=True)]}]}
        self.assertEqual(to_ha.Rules(home, {}).all()["left"], [{"kind": "scene", "name": "S", "reason": "device", "what": "Hue bridge"}])


class FromHomeAssistantTest(Both):
    def setUp(self):
        super().setUp()
        hue = lambda channel, instance=1: next(item["native"] for part in CHANNELS["Hue bridge"] if part["index"] == channel for item in part["capabilities"]
                                               if item.get("native") and item.get("instance", 1) == instance)
        for entity_id, name, unique, unit in (
                ("switch.kitchen", "Kitchen switch", "A8032AB1C2F5-switch:0", None), ("sensor.power", "Kitchen switch", "A8032AB1C2F5-switch:0-power", "W"),
                ("sensor.kilo", "Kitchen switch", "A8032AB1C2F5-switch:0-energy", "MWh"), ("sensor.odd", "Kitchen switch", "A8032AB1C2F5-wifi-rssi", "dBm"),
                ("light.first", "Hue bridge", hue(1), None), ("light.second", "Hue bridge", hue(2), None), ("event.button", "Hue bridge", hue(sample.HUE_SWITCH), None),
                ("event.button_2", "Hue bridge", hue(sample.HUE_SWITCH, 2), None), ("binary_sensor.hall", "Hue bridge", hue(sample.HUE_SENSOR), None),
                ("climate.air", "Air conditioner", "c", None), ("media_player.speaker", "Living room speaker", "m", None), ("light.zigbee", "Somewhere else", "z", None)):
            self.items.append({"id": "id of " + entity_id, "entity_id": entity_id, "unique_id": unique, "platform": NAMES.get(name, "zha"), "config_entry_id": name,
                               "device_id": "of " + name, "labels": [], "unit": unit, "name": None, "original_name": entity_id})

    def test_what_its_editor_writes_is_understood(self):
        on = {"type": "device", "target": "edge", "device_id": "Kitchen switch", "state": {"on": True}}
        self.assertEqual(self.one()["actions"], [on])
        for trigger, wanted in (
                ({"trigger": "state", "entity_id": ["binary_sensor.hall"], "to": "on", "for": "00:02:00"}, {"property": "value", "value": True, "for_minutes": 2}),
                ({"platform": "state", "entity_id": "switch.kitchen", "from": "off", "to": "on"}, {"type": "device", "property": "on", "value": True}),
                ({"trigger": "light.turned_on", "target": {"entity_id": "light.second"}}, {"channel": 2, "property": "on", "value": True}),
                ({"trigger": "device", "device_id": "x", "domain": "binary_sensor", "type": "no_motion", "entity_id": "id of binary_sensor.hall", "for": {"hours": 0, "minutes": 5, "seconds": 0}},
                 {"property": "value", "value": False, "for_minutes": 5}),
                ({"trigger": "numeric_state", "entity_id": "sensor.power", "above": "10"}, {"property": "power", "operator": "gt", "value": 10}),
                ({"trigger": "event.received", "target": {"entity_id": "event.button"}, "options": {"event_type": ["long_press"]}}, {"type": "event", "event": "long_press"}),
                ({"trigger": "sun", "event": "sunrise", "offset": "00:15:00"}, {"offset_minutes": 15}),
                ({"trigger": "time", "at": "21:10", "weekday": ["mon", "sun"]}, {"at": "21:10", "days": [0, 6]})):
            with self.subTest(trigger):
                self.setUpAgain()
                made = self.one(triggers=[trigger])
                self.assertIsInstance(made, dict, made)
                self.assertEqual({key: made["trigger"].get(key) for key in wanted}, wanted)

    def setUpAgain(self):
        for item in self.auto._automations():
            self.auto.delete_automation(ADMIN, item["id"])

    def test_every_form_of_an_action(self):
        light_of = lambda **data: {"action": "light.turn_on", "target": {"entity_id": "light.first"}, "data": data}
        for step, wanted in (
                (light_of(brightness=128), [device("Hue bridge", on=True, brightness=50)]),
                (light_of(brightness_pct=30, color_temp_kelvin=2700), [device("Hue bridge", on=True, brightness=30), light("Hue bridge", 1, "color_temp", 2700)]),
                ({"service": "homeassistant.turn_off", "entity_id": "switch.kitchen, light.first"}, [device("Kitchen switch", on=False), device("Hue bridge", on=False)]),
                ({"type": "turn_off", "device_id": "x", "domain": "switch", "entity_id": "id of switch.kitchen"}, [device("Kitchen switch", on=False)]),
                ({"action": "climate.set_temperature", "target": {"entity_id": "climate.air"}, "data": {"temperature": 21, "hvac_mode": "heat"}},
                 [device("Air conditioner", on=True, mode="heat", target_temperature=21)]),
                ({"action": "climate.set_fan_mode", "target": {"entity_id": "climate.air"}, "data": {"fan_mode": "medium high"}},
                 [light("Air conditioner", 1, "fan_mode", "medium_high", "climate")]),
                ({"action": "media_player.volume_set", "target": {"entity_id": "media_player.speaker"}, "data": {"volume_level": 0.35}},
                 [light("Living room speaker", 1, "volume", 35, "media")]),
                ({"action": "persistent_notification.create", "data": {"title": "Note", "message": "Look"}}, [{"type": "notify", "recipients": "admins", "message": "Note: Look"}])):
            with self.subTest(step):
                self.setUpAgain()
                made = self.one(actions=[step, {"enabled": False, "action": "script.unknown"}])
                self.assertIsInstance(made, dict, made)
                self.assertEqual(made["actions"], wanted)

    def test_conditions_of_time_become_days_and_hours(self):
        motion = {"trigger": "state", "entity_id": "binary_sensor.hall", "to": "on"}
        night = {"condition": "time", "after": "22:00:00", "before": "06:00:00"}
        made = self.one(triggers=[motion], conditions=[night, {"condition": "time", "weekday": ["sat"]}])["trigger"]
        self.assertEqual((made["days"], made["schedule"]), ([5], {"5": [0, 1, 2, 3, 4, 5, 22, 23]}))
        self.setUpAgain()
        self.assertEqual(self.one(conditions=[{"not": [{"condition": "time", "weekday": ["sat", "sun"]}]}])["trigger"]["days"], WORK)
        self.assertEqual(self.one(conditions=[night]), "condition")  # 7:30 is never at night
        self.assertEqual(self.one(triggers=[motion], conditions=[{"condition": "time", "after": "22:30:00"}]), "condition")
        self.assertEqual(self.one(conditions=[{"condition": "state", "entity_id": "switch.kitchen", "state": "on"}]), "condition")

    def test_what_we_would_do_otherwise_stays_with_the_reason(self):
        turn_on = lambda **more: {"action": "light.turn_on", "target": {"entity_id": "light.first"}, **more}
        state = lambda **more: [{"trigger": "state", "entity_id": "switch.kitchen", "to": "on", **more}]
        for reason, config in (
                ("blueprint", {"use_blueprint": {"path": "x.yaml"}}), ("template", {"variables": {"x": 1}}), ("empty", {"actions": []}),
                ("template", {"actions": [turn_on(data={"brightness_pct": "{{ 3 }}"})]}), ("transition", {"actions": [turn_on(data={"transition": 3})]}),
                ("setting", {"actions": [turn_on(data={"effect": "candle"})]}), ("setting", {"actions": [{"action": "light.toggle", "target": {"entity_id": "light.first"}}]}),
                ("whole_area", {"actions": [{"action": "light.turn_on", "target": {"area_id": "kitchen"}}]}), ("phone", {"actions": [{"action": "notify.mobile_app_x", "data": {"message": "x"}}]}),
                ("script", {"actions": [{"action": "script.x"}]}), ("action", {"actions": [{"choose": []}]}), ("action", {"actions": [{"condition": "time", "after": "08:00:00"}, turn_on()]}),
                ("device", {"actions": [{"action": "light.turn_on", "target": {"entity_id": "light.zigbee"}}]}), ("device", {"actions": [{"action": "light.turn_on", "target": {"entity_id": "all"}}]}),
                ("scene", {"actions": [{"action": "scene.turn_on", "target": {"entity_id": "scene.unknown"}}]}),
                ("several_triggers", {"triggers": [*state(), *state(to="off")]}), ("several_triggers", {"triggers": state(entity_id=["switch.kitchen", "light.first"])}),
                ("trigger", {"triggers": state(to=None)}), ("trigger", {"triggers": state(attribute="x")}), ("trigger", {"triggers": state(**{"for": 90})}),
                ("trigger", {"triggers": [{"trigger": "mqtt", "topic": "x"}]}), ("trigger", {"triggers": [{"trigger": "time", "at": "input_datetime.x"}]}),
                ("trigger", {"triggers": [{"trigger": "event.received", "target": {"entity_id": "event.button_2"}, "options": {"event_type": ["long_press"]}}]}),
                ("trigger", {"triggers": [{"trigger": "numeric_state", "entity_id": "sensor.power", "above": 1, "below": 5}]}),
                ("unit", {"triggers": [{"trigger": "numeric_state", "entity_id": "sensor.kilo", "above": 1}]}), ("part", {"triggers": [{"trigger": "numeric_state", "entity_id": "sensor.odd", "above": 1}]}),
                ("mode", {"mode": "restart", "actions": [turn_on(), {"delay": "00:05:00"}, turn_on()]}), ("not_accepted", {"actions": [turn_on(data={"color_temp_kelvin": 90000})]})):
            with self.subTest(config):
                self.assertEqual(self.one(**config), reason)
        self.assertEqual(self.auto._automations(), [])

    def test_a_scene_of_its_editor_holds_every_attribute(self):
        self.files["scenes.yaml"] = [{"id": "7", "name": "Film", "entities": {
            "light.first": {"state": "on", "brightness": 77, "color_mode": "xy", "hs_color": [30.0, 100.0], "rgb_color": [255, 128, 0], "xy_color": [0.6, 0.38], "effect": "off",
                            "min_mireds": 153, "friendly_name": "First", "supported_features": 44},
            "switch.kitchen": "off", "light.second": {"state": "unavailable"}, "climate.air": {"state": "off", "temperature": 21, "fan_mode": "auto"}}, "metadata": {}, "icon": "mdi:movie"}]
        self.items.append({"id": "film", "entity_id": "scene.film", "unique_id": "7", "platform": "homeassistant", "name": None})
        made = self.one(actions=[{"scene": "scene.film"}])
        scene = self.auto._scenes()[0]
        self.assertEqual(scene["actions"], [device("Hue bridge", on=True, brightness=30), light("Hue bridge", 1, "color", "#ff8000"), device("Kitchen switch", on=False),
                                            device("Air conditioner", on=False)])
        self.assertEqual((made["actions"], scene["shared"]), ([{"type": "scene", "scene_id": scene["id"]}], True))

    def test_whether_it_is_on_comes_from_its_switch(self):
        self.items.append({"id": "own", "entity_id": "automation.own", "unique_id": "1", "platform": "automation", "name": None})
        self.states["automation.own"] = "off"
        self.assertFalse(self.one()["enabled"])

    def test_what_its_files_do_not_hold_is_told_too(self):
        self.items.append({"id": "p", "entity_id": "automation.package", "unique_id": "9", "platform": "automation", "name": "In a package"})
        self.states["automation.without_id"] = "on"
        self.files.update({"automations.yaml": "!include_dir_list x", "scripts.yaml": {"bell": {"alias": "Bell", "sequence": []}, "other": None}})
        self.assertEqual({(item["kind"], item["name"], item["reason"]) for item in self.bring()["left"]}, {
            ("automation", "In a package", "elsewhere"), ("automation", "automation.without_id", "elsewhere"), ("script", "Bell", "script"), ("script", "other", "script")})

    def test_anything_in_the_place_of_anything_stops_only_that_rule(self):
        dice = random.Random(7)
        odd = [None, True, -1, 5, float("inf"), float("nan"), "", "on", "x" * 500, [], [[]], {}, {"a": {"b": [1]}}, ["light.first", 3], {1: 2}, 10 ** 400]
        good = [{"alias": "A", "triggers": [{"trigger": "state", "entity_id": "binary_sensor.hall", "to": "on", "for": {"minutes": 2}}],
                 "conditions": [{"condition": "time", "after": "18:00:00", "weekday": ["mon"]}],
                 "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.first"}, "data": {"brightness_pct": 40, "rgb_color": [1, 2, 3]}}, {"delay": "00:01:00"},
                             {"action": "media_player.play_media", "target": {"entity_id": "media_player.speaker"}, "data": {"media": {"media_content_id": "http://a.example.com/x.mp3", "media_content_type": "music"}}}]},
                {"alias": "B", "triggers": [{"trigger": "event.received", "target": {"entity_id": "event.button"}, "options": {"event_type": ["long_press"]}}],
                 "actions": [{"action": "climate.set_temperature", "target": {"entity_id": "climate.air"}, "data": {"temperature": 21, "hvac_mode": "heat"}}, {"scene": "scene.film"}]},
                {"alias": "C", "triggers": [{"trigger": "numeric_state", "entity_id": "sensor.power", "above": 10}], "actions": [{"action": "persistent_notification.create", "data": {"message": "x"}}]},
                {"name": "S", "entities": {"light.first": {"state": "on", "brightness": 77, "color_mode": "hs", "hs_color": [30, 100]}, "climate.air": {"state": "heat", "temperature": 21}}}]

        def places(value):
            for key, item in list(value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()):
                yield value, key
                yield from places(item)
        for _ in range(1500):
            rule = copy.deepcopy(dice.choice(good))
            inside, key = dice.choice(list(places(rule)))
            inside[key] = dice.choice(odd)
            home = ha_rules.of_home({"core.entity_registry": {"entities": self.items}, "core.config": {}}, {(name, None): index for index, name in enumerate(self.devices)})
            home["files"]["scenes.yaml" if "entities" in rule or "name" in rule else "automations.yaml"] = [rule]
            ha_rules.outlook(home, dict(enumerate(NAMES.values())))
            here = ha_rules.Home(self.auto, ADMIN, dict(enumerate(self.devices.values())), lambda *_: None)
            result = ha_rules.bring(home, here)
            self.assertEqual(len(result["moved"]) + len(result["left"]), 1)
            json.dumps(self.auto.describe(ADMIN), allow_nan=False)  # and what was kept can be shown
            for item in self.auto._automations():
                self.auto.delete_automation(ADMIN, item["id"])
            for item in self.auto._scenes():
                self.auto.delete_scene(ADMIN, item["id"])

    def test_a_fahrenheit_home_and_a_broken_file_change_nothing(self):
        self.files["automations.yaml"] = [{"id": "1", "alias": "Warm", "triggers": [{"trigger": "time", "at": "07:30:00"}], "actions": [
            {"action": "climate.set_temperature", "target": {"entity_id": "climate.air"}, "data": {"temperature": 70}}]}]
        self.assertEqual(self.bring(unit_system_v2="us_customary")["left"][0]["reason"], "unit")
        chain = "a: &a [x, x]\n" + "\n".join("%s: &%s [*%s, *%s]" % (new, new, old, old) for old, new in zip("abcdefghijklmnopqrstuvw", "bcdefghijklmnopqrstuvwx"))
        for text in ("- [", "- !secret x", chain, "just text", "- 5\n- null"):
            self.files["automations.yaml"] = text
            self.assertEqual(self.bring(), {"moved": [], "left": []}, text[:20])


class ReadingTest(unittest.TestCase):
    def test_its_registries_are_kept_small(self):
        state = lambda entity_id, value, seen: {"state": {"entity_id": entity_id, "state": value, "attributes": {"x": "y"}}, "last_seen": seen}
        raw = json.dumps({"data": [state("automation.a", "off", "2"), state("automation.deleted", "on", "1"), state("light.x", "on", "2")]}).encode()
        self.assertEqual(ha_import.kept("core.restore_state", raw), {"states": {"automation.a": "off"}})
        raw = json.dumps({"data": {"entities": [{"entity_id": "sensor.x", "unit_of_measurement": "W", "options": {"sensor": {"unit_of_measurement": "kW"}}, "secret": "s"}]}}).encode()
        kept = ha_import.kept("core.entity_registry", raw)["entities"][0]
        self.assertEqual((kept["unit"], "secret" in kept), ("kW", False))
        self.assertIsNone(ha_import.kept("core.entity_registry", b"nothing"))
        self.assertEqual(ha_import.place_of("../x"), ())

    def test_a_brightness_limit_means_the_same_lamps_both_ways(self):
        for value in range(1, 100):
            limit = ha_features.brightness_over(value)
            self.assertEqual([ha_features.percent(level) > value for level in range(1, 256)], [level > limit for level in range(1, 256)], value)


if __name__ == "__main__":
    unittest.main()
