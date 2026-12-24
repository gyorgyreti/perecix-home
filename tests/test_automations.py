"""Unit tests of scenes, automations and alerts with a fake live state and fake device commands."""
import datetime
import json
import sqlite3
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.automations import Automations, in_schedule, sun_times  # noqa: E402
from server.errors import ApiFailure  # noqa: E402

ADMIN = {"id": "admin", "name": "Admin", "role": "admin"}
ANNA = {"id": "anna", "name": "Anna", "role": "user"}
BELA = {"id": "bela", "name": "Bela", "role": "user"}


class FakeAccounts:
    def __init__(self):
        self.levels = {}  # (user id, target, device id) -> level
        self.sent = []

    def level(self, user, target, device_id="", channel=None):
        return "control" if user["role"] == "admin" else self.levels.get((user["id"], target, device_id))

    def require(self, user, target, device_id, level, channel=None):
        if self.level(user, target, device_id) != "control":
            raise ApiFailure(403, "forbidden", "No access")

    def users(self):
        return [ADMIN, ANNA, BELA]

    def _admin_ids(self):
        return ["admin"]

    def notify(self, user_ids, kind, data):
        self.sent.append((user_ids, kind, data))


class AutomationsTest(unittest.TestCase):
    def setUp(self):
        self.devices = {
            "lamp": {"id": "lamp", "name": "Lamp", "kind": "lamp", "on": False, "brightness": 50, "online": True},
            "switch": {"id": "switch", "name": "Switch", "kind": "switch", "on": True, "online": True},
            "tv": {"id": "tv", "name": "TV", "kind": "tv", "on": False, "online": True},
            "weather": {"id": "weather", "name": "Weather", "kind": "weather_station", "online": True,
                        "readings": {"temperature_c": 22.0}},
        }
        self.edge_online = True
        self.system = {"version": "0.1.0-dev", "platform": "Linux", "started_at": 0, "cpu_temp_c": 50.0, "disk_free_percent": 60.0}
        self.commands = []
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT, role TEXT, created_at REAL)")
        for index, user in enumerate((ADMIN, ANNA, BELA)):
            self.db.execute("INSERT INTO users VALUES (?, ?, ?, ?)", (user["id"], user["name"], user["role"], index))
        self.accounts = FakeAccounts()
        self.auto = Automations(self.db, threading.Lock(), lambda: None, self.state, self.send, self.accounts)
        self.auto.initialize()

    def tearDown(self):
        self.db.close()

    def state(self):
        return {"edges": [{"id": "edge", "name": "Home", "online": self.edge_online, "system": self.system,
                           "devices": [dict(device) for device in self.devices.values()]}]}

    def send(self, target, device_id, operation):
        """Applies the command at once, like the cloud controller does (HTTP 200)."""
        self.commands.append((device_id, operation))
        device = self.devices[device_id]
        if "action" in operation:
            device["on"] = not device["on"]
        else:
            device.update(operation)
        return 200, {"ok": True}

    def grant(self, user, device_id, level="control"):
        self.accounts.levels[(user["id"], "edge", device_id)] = level

    def scene(self, *actions, name="Film night", user=ADMIN, shared=True):
        return self.auto.save_scene(user, {"name": name, "shared": shared, "actions": [
            {"target": "edge", "device_id": device_id, "state": state} for device_id, state in actions]})

    def notify_alert(self, user, recipients, **trigger):
        return self.auto.save_automation(user, {
            "name": "Alert", "trigger": {"type": "device", "target": "edge", "device_id": "weather",
                                            "property": "temperature_c", "operator": "gt", "value": 30, **trigger},
            "actions": [{"type": "notify", "recipients": recipients, "message": "Hot"}]})

    def switch_rule(self, name, when_on, set_on, user=ADMIN, **extra):
        """"If the switch is `when_on`, set it to `set_on`": two of these with opposite values start each other."""
        return self.auto.save_automation(user, {
            "name": name, "trigger": {"type": "device", "target": "edge", "device_id": "switch", "property": "on",
                                      "operator": "eq", "value": when_on},
            "actions": [{"type": "device", "target": "edge", "device_id": "switch", "state": {"on": set_on}}], **extra})

    def test_a_tag_switches_its_devices_and_channels_as_they_are_when_it_runs(self):
        """A scene "Christmas ki": the tagged plug and the tagged relay of a 2PM; a lamp tagged later joins in."""
        self.devices["switch"]["tags"] = ["Christmas"]
        self.devices["2pm"] = {"id": "2pm", "name": "2PM", "kind": "switch", "on": True, "online": True, "channels": [
            {"index": 1, "tags": [], "capabilities": [{"type": "switch", "state": {"on": True}}]},
            {"index": 2, "tags": ["christmas"], "capabilities": [{"type": "switch", "state": {"on": True}}]}]}
        scene = self.auto.save_scene(ADMIN, {"name": "Christmas ki", "shared": True, "actions": [
            {"type": "tag", "tag": "Christmas", "state": {"on": False}}]})
        self.devices["lamp"].update(tags=["CHRISTMAS"], on=True)
        run = self.auto.run_scene(ADMIN, scene)
        self.assertTrue(run["ok"], run)
        self.assertEqual(sorted((device_id, json.dumps(operation, sort_keys=True)) for device_id, operation in self.commands), sorted([
            ("2pm", json.dumps({"action": "capability", "params": {"channel": 2, "capability": "switch", "instance": 1,
                                                                    "set": {"on": False}}}, sort_keys=True)),
            ("lamp", json.dumps({"on": False}, sort_keys=True)), ("switch", json.dumps({"on": False}, sort_keys=True))]))
        # Anna may control only the plug: the rest is refused for her, one by one.
        self.commands.clear()
        self.devices["switch"]["on"] = True
        self.grant(ANNA, "switch")
        self.auto.run_scene(ADMIN, scene)
        own = self.auto._apply_all(ANNA, [{"type": "tag", "tag": "christmas", "state": {"on": False}}])
        self.assertEqual(sorted((item["device_id"], item["ok"]) for item in own), [("2pm", False), ("lamp", False), ("switch", True)])
        with self.assertRaises(ApiFailure):
            self.auto.save_scene(ADMIN, {"name": "x", "actions": [{"type": "tag", "tag": " ", "state": {"on": True}}]})

    def test_a_loop_is_found_when_saved_and_needs_a_limit(self):
        self.switch_rule("Loop #1.1", True, False)  # alone: no loop (it does not start itself)
        with self.assertRaises(ApiFailure) as caught:
            self.switch_rule("Loop #1.2", False, True)
        self.assertEqual(caught.exception.code, "loop_detected")
        self.assertEqual(caught.exception.errors["loop"], '["Loop #1.1"]')
        second = self.switch_rule("Loop #1.2", False, True, loop_limit=20)
        stored = next(item for item in self.auto.describe(ADMIN)["automations"] if item["id"] == second)
        self.assertEqual((stored["loop_limit"], stored["loop"]), (20, ["Loop #1.1"]))
        for bad in (0, 101, "5", 2.5):
            with self.subTest(bad=bad), self.assertRaises(ApiFailure):
                self.switch_rule("Loop #1.3", False, True, loop_limit=bad)
        # A disabled one is no loop: it is saved without a limit.
        self.switch_rule("Loop #1.4", False, True, enabled=False)

    def test_a_loop_through_a_scene_is_found_too(self):
        scene_id = self.scene(("switch", {"on": False}), name="Kikapcsol")
        self.auto.save_automation(ADMIN, {"name": "Ha be", "trigger": {"type": "device", "target": "edge", "device_id": "switch",
                                                                       "property": "on", "operator": "eq", "value": True},
                                          "actions": [{"type": "scene", "scene_id": scene_id}]})
        with self.assertRaises(ApiFailure) as caught:
            self.switch_rule("Ha ki", False, True)
        self.assertEqual(caught.exception.errors["loop"], '["Ha be"]')

    def test_no_loop_when_the_action_does_not_start_the_other(self):
        self.switch_rule("Be marad", True, True)
        self.switch_rule("Ki marad", False, False)  # each keeps its own condition, neither makes the other's true
        self.auto.save_automation(ADMIN, {"name": "Lamp", "trigger": {"type": "device", "target": "edge", "device_id": "lamp",
                                                                       "property": "brightness", "operator": "gt", "value": 80},
                                          "actions": [{"type": "device", "target": "edge", "device_id": "switch", "state": {"on": False}}]})

    def test_a_button_press_starts_an_automation(self):
        def buttons(count, event):
            self.devices["i4"] = {"id": "i4", "name": "Gombok", "kind": "switch", "on": False, "online": True, "channels": [
                {"index": 3, "name": "Bemenet 3", "capabilities": [{"type": "event", "options": {
                    "events": ["single_push", "double_push", "long_push"]}, "state": {"event": event, "count": count, "at": 1.0}}]},
                {"index": 4, "name": "Bemenet 4", "capabilities": [{"type": "event", "options": {
                    "events": ["single_push"]}, "state": {"event": None, "count": 0, "at": None}}]}]}
        buttons(0, None)
        trigger = {"type": "event", "target": "edge", "device_id": "i4", "channel": 3, "event": "double_push"}
        rule = self.auto.save_automation(ADMIN, {"name": "Double press", "trigger": trigger,
            "actions": [{"type": "device", "target": "edge", "device_id": "switch", "state": {"on": True}}]})
        for bad in (dict(trigger, event="btn_down"), dict(trigger, channel=9), dict(trigger, channel="3")):
            with self.subTest(trigger=bad), self.assertRaises(ApiFailure):
                self.auto.save_automation(ADMIN, {"name": "Bad", "trigger": bad, "actions": [
                    {"type": "device", "target": "edge", "device_id": "switch", "state": {"on": True}}]})
        self.auto.first_tick = False
        now = time.time()
        buttons(2, "double_push")
        self.assertEqual(self.auto.tick(now), [], "the first look only notes the count (a press before it is no news)")
        buttons(3, "double_push")
        self.assertEqual(self.auto.tick(now + 2), [rule], "pressed twice quickly: it starts")
        self.assertEqual(self.auto.tick(now + 4), [], "once per press")
        buttons(4, "single_push")
        self.assertEqual(self.auto.tick(now + 6), [], "another event of the same button does not")
        buttons(1, "double_push")
        self.assertEqual(self.auto.tick(now + 8), [], "the controller started counting again: noted, not fired")
        buttons(2, "double_push")
        self.assertEqual(self.auto.tick(now + 10), [rule])
        self.assertEqual(self.auto.device_usage("edge", "i4")["automations"], ["Double press"])

    def test_a_limited_loop_is_paced_not_stopped(self):
        first = self.switch_rule("Loop #1.1", True, False)
        second = self.switch_rule("Loop #1.2", False, True, loop_limit=20)  # at most every 3 s
        self.auto.first_tick = False
        now = time.time()
        runs = {first: [], second: []}
        for step in range(60):  # one minute in 1 s ticks; each run switches the device at once
            for automation_id in self.auto.tick(now + step):
                runs[automation_id].append(step)
                self.devices["switch"]["on"] = automation_id == second
        gaps = [b - a for a, b in zip(runs[second], runs[second][1:])]
        self.assertTrue(gaps and min(gaps) >= 3, runs[second])
        self.assertGreaterEqual(len(runs[second]), 12, "paced, not stopped")
        self.assertLessEqual(len(runs[second]), 20)
        # Without the limit it would have run about every other second.
        self.assertLessEqual(len(runs[first]), len(runs[second]) + 1)

    def test_an_automation_running_too_often_is_stopped_and_needs_a_limit(self):
        """A loop no one could see in advance (here the switch flips by itself): the 8th run in a minute stops it."""
        rule = self.auto.save_automation(ADMIN, {
            "name": "When on, lamp", "trigger": {"type": "device", "target": "edge", "device_id": "switch", "property": "on",
                                                 "operator": "eq", "value": True},
            "actions": [{"type": "device", "target": "edge", "device_id": "lamp", "state": {"on": True, "brightness": 80}}]})
        self.auto.first_tick = False
        now = time.time()
        fired = []
        for step in range(40):  # the switch flaps every second
            self.devices["switch"]["on"] = step % 2 == 0
            fired += self.auto.tick(now + step)
        self.assertEqual(len(fired), 7, "7 runs a minute are allowed")
        stored = next(item for item in self.auto.describe(ADMIN)["automations"] if item["id"] == rule)
        self.assertFalse(stored["enabled"])
        self.assertTrue(stored["blocked_at"])
        self.assertEqual([item["id"] for item in self.auto.blocked_for(ADMIN)], [rule])
        self.assertEqual(self.accounts.sent[-1], (["admin"], "automation_blocked", {"automation_id": rule, "name": "When on, lamp"}))
        # Turned on again only with a limit; then it is paced and no longer stopped.
        data = {key: stored[key] for key in ("id", "name", "trigger", "actions")}
        with self.assertRaises(ApiFailure) as caught:
            self.auto.save_automation(ADMIN, dict(data, enabled=True))
        self.assertEqual(caught.exception.code, "limit_required")
        self.auto.save_automation(ADMIN, dict(data, enabled=True, loop_limit=30))
        self.assertEqual(self.auto.blocked_for(ADMIN), [])
        fired = []
        for step in range(60):
            self.devices["switch"]["on"] = step % 2 == 0
            fired += self.auto.tick(now + 100 + step)
        self.assertTrue(fired)
        self.assertEqual(self.auto.blocked_for(ADMIN), [])

    def lamp_with_wait(self, wait, name="Lamp off later"):
        return self.auto.save_automation(ADMIN, {
            "name": name, "trigger": {"type": "time", "at": "07:00", "days": [0, 1, 2, 3, 4, 5, 6]},
            "actions": [{"type": "device", "target": "edge", "device_id": "lamp", "state": {"on": True}}, wait,
                        {"type": "device", "target": "edge", "device_id": "lamp", "state": {"on": False}}]})

    def test_actions_run_in_order_with_a_wait_between(self):
        rule = self.lamp_with_wait({"type": "wait", "amount": 1, "unit": "s"})
        started = time.time()
        run = self.auto.run_automation(rule, None)
        self.assertGreaterEqual(time.time() - started, 0.9)
        self.assertEqual([item["type"] for item in run["results"]], ["device", "wait", "device"])
        self.assertEqual([operation for _, operation in self.commands], [{"on": True}, {"on": False}])

    def test_turning_it_off_while_it_waits_stops_the_rest(self):
        rule = self.lamp_with_wait({"type": "wait", "amount": 1, "unit": "min"})
        outcome = {}
        worker = threading.Thread(target=lambda: outcome.update(run=self.auto.run_automation(rule, None)))
        worker.start()
        time.sleep(0.3)
        stored = next(item for item in self.auto.describe(ADMIN)["automations"] if item["id"] == rule)
        self.auto.save_automation(ADMIN, {key: stored[key] for key in ("id", "name", "trigger", "actions")} | {"enabled": False})
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(outcome["run"]["results"][-1], {"type": "wait", "ok": False, "error": "stopped"})
        self.assertEqual([operation for _, operation in self.commands], [{"on": True}], "the lamp was not switched off")

    def test_wait_validation(self):
        for bad in ({"type": "wait", "amount": 0, "unit": "s"}, {"type": "wait", "amount": 8, "unit": "h", "x": 1} | {"amount": 200},
                    {"type": "wait", "amount": 5, "unit": "day"}, {"type": "wait", "amount": "5", "unit": "min"},
                    {"type": "wait_until", "at": "2026-13-01T08:00"}, {"type": "wait_until", "at": "tomorrow"},
                    {"type": "wait_until", "at": "2999-01-01T08:00"}):
            with self.subTest(bad=bad), self.assertRaises(ApiFailure):
                self.lamp_with_wait(bad)
        with self.assertRaises(ApiFailure) as caught:
            self.auto.save_automation(ADMIN, {"name": "Only waits", "trigger": {"type": "time", "at": "07:00", "days": [0]},
                                              "actions": [{"type": "wait", "amount": 5, "unit": "min"}]})
        self.assertEqual(caught.exception.code, "only_waits")
        tomorrow = (datetime.datetime.now() + datetime.timedelta(days=1)).strftime("%Y-%m-%dT08:00")
        self.lamp_with_wait({"type": "wait_until", "at": tomorrow})
        self.assertTrue(self.auto.describe(ADMIN)["timezone"]["offset"].startswith("UTC"))

    # Mixed opening hours of a customer service (the hour 8 is 8:00-9:00).
    OPENING = {**{day: [8, 9, 10, 11, 13, 14, 15, 16, 17, 18] for day in ("0", "1", "3", "4")},
               "2": [8, 9, 10, 11, 12], "5": list(range(8, 19)), "6": [8, 9, 10, 15, 16]}

    def test_hours_of_the_week(self):
        at = lambda day, hour, minute=0: time.mktime((2026, 11, 23 + day, hour, minute, 0, 0, 0, -1))  # 23rd: a Monday
        self.assertTrue(in_schedule(at(0, 3), None))
        cases = [(0, 8, True), (0, 12, False), (0, 12, False), (0, 18, True), (0, 19, False), (2, 12, True), (2, 13, False),
                 (5, 18, True), (5, 7, False), (6, 10, True), (6, 11, False), (6, 16, True), (6, 17, False)]
        self.assertEqual([in_schedule(at(day, hour, 30), self.OPENING) for day, hour, _ in cases], [want for *_, want in cases])

    def test_a_condition_starts_it_only_in_its_hours(self):
        now = datetime.datetime.now()
        later = now + datetime.timedelta(hours=2)
        schedule = {str(later.weekday()): [later.hour]}
        rule = self.auto.save_automation(ADMIN, {
            "name": "Only later", "trigger": {"type": "device", "target": "edge", "device_id": "switch", "property": "on",
                                               "operator": "eq", "value": False, "days": [0, 1, 2, 3, 4, 5, 6],
                                               "schedule": schedule},
            "actions": [{"type": "notify", "recipients": "self", "message": "Disabled"}]})
        stored = next(item for item in self.auto.describe(ADMIN)["automations"] if item["id"] == rule)
        self.assertEqual(stored["trigger"]["schedule"], schedule)
        self.assertEqual(stored["trigger"]["days"], [later.weekday()], "its days follow from the schedule")
        self.auto.first_tick = False
        self.devices["switch"]["on"] = False
        self.assertEqual(self.auto.tick(time.time()), [], "outside its hours")
        self.devices["switch"]["on"] = True
        moment = later.replace(minute=10).timestamp()
        self.auto.tick(moment)
        self.devices["switch"]["on"] = False
        self.assertEqual(self.auto.tick(moment + 60), [rule], "in its hours")
        self.auto.save_automation(ADMIN, {"id": rule, "name": "Nyitva", "trigger": dict(stored["trigger"], schedule=self.OPENING),
                                          "actions": stored["actions"]})
        for bad in ({"7": [8]}, {"0": [24]}, {"0": ["8"]}, {"0": []}, [8, 9], "working hours"):
            with self.subTest(bad=bad), self.assertRaises(ApiFailure):
                self.auto.save_automation(ADMIN, {"name": "Bad", "trigger": dict(stored["trigger"], schedule=bad),
                                                  "actions": stored["actions"]})

    def test_a_measured_power_starts_it(self):
        """E.g. the washing machine is done: its plug's power falls below 5 W."""
        self.devices["switch"]["meter"] = {"power_w": 1800.0, "voltage_v": 230.0, "current_ma": 7800.0}
        rule = self.auto.save_automation(ADMIN, {
            "name": "The washing is done", "trigger": {"type": "device", "target": "edge", "device_id": "switch", "property": "power_w",
                                                "operator": "lt", "value": 5, "for_minutes": 0},
            "actions": [{"type": "notify", "recipients": "self", "message": "The washing is done"}]})
        self.auto.first_tick = False
        now = time.time()
        self.assertEqual(self.auto.tick(now), [])
        self.devices["switch"]["meter"]["power_w"] = 2.1
        self.assertEqual(self.auto.tick(now + 2), [rule])
        with self.assertRaises(ApiFailure):  # a lamp has no power reading here
            self.auto.save_automation(ADMIN, {"name": "Bad", "trigger": {"type": "device", "target": "edge", "device_id": "lamp",
                                              "property": "power_w", "operator": "lt", "value": 5},
                                              "actions": [{"type": "notify", "recipients": "self", "message": "x"}]})

    def test_any_channels_reading_or_state_starts_it(self):
        """AUT-H2: a power strip's second socket, a door sensor, a cover's state, a text, as conditions."""
        self.devices["strip"] = {"id": "strip", "name": "Power strip", "kind": "switch", "online": True, "channels": [
            {"index": 1, "name": "Socket 1", "capabilities": [{"type": "switch", "state": {"on": False}}]},
            {"index": 2, "name": "Socket 2", "capabilities": [
                {"type": "switch", "state": {"on": False}}, {"type": "power_meter", "state": {"power": 0.0}}]},
            {"index": 3, "name": "Door", "capabilities": [{"type": "sensor:contact", "state": {"value": False}}]},
            {"index": 4, "name": "Blind", "capabilities": [{"type": "cover", "state": {"state": "closed", "position": 0}}]},
            {"index": 5, "name": "Note", "capabilities": [{"type": "text", "options": {"access": ["read"]},
                                                           "state": {"value": "idle"}}]},
            {"index": 6, "name": "Button", "capabilities": [{"type": "event", "options": {"events": ["single_push"]},
                                                             "state": {"event": None, "count": 0}}]}]}
        from server.automations import watchable_features
        found = {(item["channel"], item["capability"], item["property"]): item for item in watchable_features(self.devices["strip"])}
        self.assertEqual(found[(2, "switch", "on")]["kind"], "bool")
        self.assertEqual(found[(2, "power_meter", "power")]["kind"], "number")
        self.assertEqual(found[(3, "sensor:contact", "value")]["kind"], "bool")
        self.assertIn("closing", found[(4, "cover", "state")]["values"])
        self.assertEqual(found[(5, "text", "value")]["kind"], "text")
        self.assertFalse([key for key in found if key[1] == "event"])  # a button press is its own trigger

        def rule(name, channel, capability, prop, operator, value):
            return self.auto.save_automation(ADMIN, {"name": name, "trigger": {
                "type": "reading", "target": "edge", "device_id": "strip", "channel": channel, "capability": capability,
                "property": prop, "operator": operator, "value": value},
                "actions": [{"type": "notify", "recipients": "self", "message": name}]})
        socket = rule("Socket", 2, "switch", "on", "eq", True)
        power = rule("Consumes", 2, "power_meter", "power", "gt", 100)
        door = rule("Door", 3, "sensor:contact", "value", "eq", True)
        blind = rule("Blind", 4, "cover", "state", "ne", "closed")
        note = rule("Text", 5, "text", "value", "eq", " busy ")
        triggers = {item["id"]: item["trigger"] for item in self.auto._automations()}
        self.assertEqual(triggers[note]["value"], "busy")
        self.auto.first_tick = False
        now = time.time()
        self.assertEqual(self.auto.tick(now), [])
        channels = self.devices["strip"]["channels"]
        channels[1]["capabilities"][0]["state"]["on"] = True
        channels[1]["capabilities"][1]["state"]["power"] = 250.5
        channels[2]["capabilities"][0]["state"]["value"] = True
        channels[3]["capabilities"][0]["state"]["state"] = "opening"
        channels[4]["capabilities"][0]["state"]["value"] = "busy"
        self.assertEqual(sorted(self.auto.tick(now + 2)), sorted([socket, power, door, blind, note]))
        # An unreachable device's last values are stale: nothing holds.
        self.devices["strip"]["online"] = False
        self.assertFalse(self.auto._condition(ADMIN, triggers[door],
                                              {("edge", "strip"): self.devices["strip"]}, {"edge": True}))
        self.assertEqual(self.auto.device_usage("edge", "strip")["automations"], sorted(["Socket", "Consumes", "Door", "Blind", "Text"], key=str))

        bad = [(2, "switch", "on", "gt", 1), (2, "power_meter", "power", "eq", True), (4, "cover", "state", "eq", "flying"),
               (9, "switch", "on", "eq", True), (6, "event", "event", "eq", "single_push"), (5, "text", "value", "eq", "")]
        for channel, capability, prop, operator, value in bad:
            with self.assertRaises(ApiFailure, msg=(channel, capability, prop)):
                rule("Bad", channel, capability, prop, operator, value)

    def test_an_action_with_arguments_presses_a_key_launches_an_app_types_a_text(self):
        """AUT-H3: a TV's key, app, text, channel, a position, an address: given in the automation, checked when saved."""
        self.devices["atv"] = {"id": "atv", "name": "Living room TV", "kind": "tv", "online": True, "channels": [
            {"index": 1, "capabilities": [{"type": "media", "options": {"keys": ["home", "vol_up"], "apps": ["youtube", "netflix"]},
                                           "state": {"on": True}}]}]}
        from server.automations import settable_features
        found = {item.get("action"): item for item in settable_features(self.devices["atv"]) if item["kind"] == "action"}
        self.assertEqual(found["launch"]["args"][0]["values"], ["youtube", "netflix"])
        self.assertEqual(found["channel"]["args"][0]["max"], 9999)
        self.assertTrue({"key", "launch", "text", "channel", "open", "press", "seek", "play_media"} <= set(found))

        def act(verb, args):
            return {"type": "setting", "target": "edge", "device_id": "atv", "channel": 1, "capability": "media",
                    "instance": 1, "property": None, "action": verb, "args": args}
        sent = []
        self.send = lambda target, device_id, operation: (sent.append(operation), (200, {"ok": True}))[1]
        self.auto.send_command = self.send
        rule = self.auto.save_automation(ADMIN, {
            "name": "Este", "trigger": {"type": "time", "at": "20:00"},
            "actions": [act("key", {"key": "home"}), act("launch", {"app": "netflix"}), act("text", {"text": "news"}),
                        act("channel", {"number": 5}), act("play_media", {"url": "chime:doorbell", "title": ""})]})
        result = self.auto.run_automation(rule, ADMIN)
        self.assertTrue(result["ok"], result)
        self.assertEqual([item["params"]["action"] for item in sent], ["key", "launch", "text", "channel", "play_media"])
        self.assertEqual(sent[1]["params"]["args"], {"app": "netflix"})
        # AUT-H4: the same in a scene, beside a device's main state.
        sent.clear()
        scene = self.auto.save_scene(ADMIN, {"name": "Mozi", "shared": True, "actions": [
            {"target": "edge", "device_id": "lamp", "state": {"on": False}}, act("launch", {"app": "youtube"}),
            act("key", {"key": "vol_up"})]})
        self.assertEqual([item["type"] for item in next(item for item in self.auto._scenes() if item["id"] == scene)["actions"]],
                         ["device", "setting", "setting"])
        ran = self.auto.run_scene(ADMIN, scene)
        self.assertTrue(ran["ok"], ran)
        self.assertEqual([item["params"]["args"] for item in sent if "params" in item], [{"app": "youtube"}, {"key": "vol_up"}])
        with self.assertRaises(ApiFailure):
            self.auto.save_scene(ADMIN, {"name": "Bad", "shared": True, "actions": [act("launch", {"app": "hbo"})]})
        bad = [act("launch", {"app": "hbo"}), act("key", {}), act("text", {"text": "  "}), act("channel", {"number": 0}),
               act("play_media", {"url": "file:///etc/passwd", "title": ""}), act("rewind", {"x": 1})]
        for item in bad:
            with self.assertRaises(ApiFailure, msg=item["action"]):
                self.auto.save_automation(ADMIN, {"name": "Bad", "trigger": {"type": "time", "at": "20:00"}, "actions": [item]})

    def test_sun_times_for_budapest(self):
        sunrise, sunset = sun_times(datetime.date(2026, 6, 21), 47.4979, 19.0402)
        utc = lambda ts: datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)  # noqa: E731
        # Published times: sunrise 04:46, sunset 20:45 CEST (UTC+2).
        self.assertLess(abs((utc(sunrise) - datetime.datetime(2026, 6, 21, 2, 46, tzinfo=datetime.timezone.utc)).total_seconds()), 180)
        self.assertLess(abs((utc(sunset) - datetime.datetime(2026, 6, 21, 18, 45, tzinfo=datetime.timezone.utc)).total_seconds()), 180)
        self.assertEqual(sun_times(datetime.date(2026, 6, 21), 80.0, 0.0), (None, None))  # midnight sun

    def test_scene_sends_only_what_is_needed(self):
        scene_id = self.scene(("lamp", {"on": True, "brightness": 20}), ("switch", {"on": True}), ("tv", {"on": True}))
        result = self.auto.run_scene(ADMIN, scene_id)
        self.assertTrue(result["ok"])
        self.assertEqual(self.commands, [("lamp", {"brightness": 20}), ("lamp", {"on": True}),
                                         ("tv", {"action": "key", "params": {"key": "power"}})])
        self.commands.clear()
        self.auto.run_scene(ADMIN, scene_id)
        self.assertEqual(self.commands, [], "already in the desired state: nothing is sent (the TV is not toggled off)")

    def test_a_scene_plays_on_a_media_player_and_stops_it(self):
        self.devices["speaker"] = {"id": "speaker", "name": "Speaker", "kind": "media_player", "on": False, "online": True,
                                   "channels": [{"index": 1, "capabilities": [{"type": "media", "state": {"on": False}}]}]}
        play = {"on": True, "volume": 30, "play": {"url": "http://radio.invalid/live", "title": "Radio"}}
        scene_id = self.scene(("speaker", play))
        self.assertTrue(self.auto.run_scene(ADMIN, scene_id)["ok"])
        capability = lambda body: ("speaker", {"action": "capability", "params": {
            "channel": 1, "capability": "media", "instance": 1, **body}})
        self.assertEqual(self.commands, [capability({"set": {"volume": 30}}), capability(
            {"action": "play_media", "args": {"url": "http://radio.invalid/live", "title": "Radio"}})])
        self.commands.clear()
        self.devices["speaker"]["on"] = True
        self.assertTrue(self.auto.run_scene(ADMIN, self.scene(("speaker", {"on": False}), name="Csend"))["ok"])
        self.assertEqual(self.commands, [capability({"set": {"on": False}})])
        for bad in ({"on": True}, {"on": True, "play": {"url": "file:///etc/passwd"}}, {"on": False, "play": {"url": "chime:doorbell"}},
                    {"on": True, "play": {"url": "chime:doorbell"}, "volume": 101}):
            with self.subTest(state=bad), self.assertRaises(ApiFailure):
                self.scene(("speaker", bad), name="Bad")
        with self.assertRaises(ApiFailure):
            self.scene(("lamp", {"on": True, "play": {"url": "chime:doorbell"}}), name="Lamp")
        self.assertTrue(self.scene(("speaker", {"on": True, "play": {"url": "chime:doorbell"}}), name="Doorbell"))
        # A spoken announcement (CAST-13): the text goes as "say:<text>"; the central makes the sound (central.py).
        self.commands.clear()
        self.devices["speaker"]["on"] = False
        self.assertTrue(self.auto.run_scene(ADMIN, self.scene(("speaker", {"on": True, "play": {"url": "say:Dinner is ready"}}),
                                                              name="Vacsora"))["ok"])
        self.assertEqual(self.commands, [capability({"action": "play_media", "args": {"url": "say:Dinner is ready", "title": ""}})])
        for bad in ("say:", "say:   ", "say:" + "a" * 191, "say:egy\nketto"):
            with self.subTest(play=bad), self.assertRaises(ApiFailure):
                self.scene(("speaker", {"on": True, "play": {"url": bad}}), name="Bad announcement")

    def test_a_baby_swing_is_changed_while_it_runs_but_never_started_by_an_automation(self):
        swing = lambda on, moving: {"id": "swing", "name": "Baby swing", "kind": "baby_swing", "on": on, "online": True,
                                    "channels": [{"index": 1, "capabilities": [{"type": "swing", "options": {
                                        "patterns": ["motion_1", "motion_5"], "tracks": ["track_1", "track_2"]},
                                        "state": {"on": on, "moving": moving}}]}]}
        capability = lambda values: ("swing", {"action": "capability", "params": {
            "channel": 1, "capability": "swing", "instance": 1, "set": values}})
        # Safety (MAMAROO-B1): starting its motion is refused when saved, with its own error code.
        with self.assertRaises(ApiFailure) as refused:
            self.devices["swing"] = swing(True, True)
            self.scene(("swing", {"on": True, "moving": True}), name="Start")
        self.assertEqual(refused.exception.code, "swing_start_not_allowed")
        # While it runs: the music and the motion pattern change, nothing switches it on or starts it.
        lullaby = {"on": True, "pattern": "motion_5", "speed": 2, "sound": True, "track": "track_2", "volume": 3}
        self.assertTrue(self.auto.run_scene(ADMIN, self.scene(("swing", lullaby), name="Lullaby"))["ok"])
        self.assertEqual(self.commands, [capability({"pattern": "motion_5", "speed": 2, "sound": True, "track": "track_2", "volume": 3})])
        # Standing by (off): an automation leaves it so, with a reason, and sends nothing.
        self.commands.clear()
        self.devices["swing"] = swing(False, False)
        result = self.auto.run_scene(ADMIN, self.scene(("swing", {"on": True, "track": "track_1"}), name="Zene"))
        self.assertEqual((result["ok"], result["results"][0]["error"], self.commands), (False, "swing_not_running", []))
        # Stopping and switching off are always allowed.
        self.devices["swing"] = swing(True, True)
        self.assertTrue(self.auto.run_scene(ADMIN, self.scene(("swing", {"on": True, "moving": False}), name="Stops"))["ok"])
        self.devices["swing"] = swing(True, False)
        self.assertTrue(self.auto.run_scene(ADMIN, self.scene(("swing", {"on": False}), name="Ki"))["ok"])
        self.assertEqual(self.commands, [capability({"moving": False}), capability({"on": False})])
        for bad in ({"on": True, "pattern": "jump"}, {"on": True, "speed": 9}, {"on": False, "track": "track_1"},
                    {"on": True, "sound": "yes"}):
            with self.subTest(state=bad), self.assertRaises(ApiFailure):
                self.scene(("swing", bad), name="Bad")
        with self.assertRaises(ApiFailure):
            self.scene(("lamp", {"on": True, "pattern": "motion_5"}), name="Lamp")

    def test_keys_left_behind_start_an_automation_that_beeps_a_key_finder(self):
        """A key finder (iTag): "in range" is a trigger value (on its channel 1); its beep (channel 2) an action."""
        tag = lambda in_range: {"id": "tag", "name": "Kulcs", "kind": "key_finder", "on": None, "online": True, "channels": [
            {"index": 1, "capabilities": [{"type": "binary", "state": {"value": in_range}}]},
            {"index": 2, "capabilities": [{"type": "binary", "state": {"value": False}}]}]}
        self.devices["tag"] = tag(True)
        rule = self.auto.save_automation(ADMIN, {
            "name": "Kint maradt a kulcs", "trigger": {"type": "device", "target": "edge", "device_id": "tag",
                                                      "property": "in_range", "operator": "eq", "value": False},
            "actions": [{"type": "device", "target": "edge", "device_id": "tag", "state": {"on": True}}]})
        self.auto.first_tick = False
        now = time.time()
        self.assertEqual(self.auto.tick(now), [], "in range")
        self.devices["tag"] = tag(False)
        self.assertEqual(self.auto.tick(now + 1), [rule], "carried out of range")
        self.auto.run_automation(rule, None)  # tick only tells what fired; the loop runs it (None: by its trigger)
        self.assertEqual(self.commands, [("tag", {"action": "capability", "params": {
            "channel": 2, "capability": "binary", "instance": 1, "set": {"value": True}}})])
        from server import automations
        self.assertIsNone(automations.key_finder_in_range({"channels": []}))
        with self.assertRaises(ApiFailure):  # "in range" only for a key finder
            self.auto.save_automation(ADMIN, {"name": "X", "trigger": {"type": "device", "target": "edge", "device_id": "lamp",
                                                                       "property": "in_range", "operator": "eq", "value": True},
                                              "actions": [{"type": "notify", "recipients": "self", "message": "x"}]})

    def test_an_automation_sets_a_devices_setting_or_presses_its_button(self):
        """AUT-H1: any setting a device reports writable (a LED, a timer, a limit, a preset, an effect) or a button."""
        self.devices["plug"] = {"id": "plug", "name": "Socket", "kind": "switch", "driver": "tapo", "on": True, "online": True,
                                "channels": [
            {"index": 1, "capabilities": [
                {"type": "switch", "state": {"on": True}},
                {"type": "number", "instance": 3, "options": {"label": "Auto-off after", "min": 1, "max": 1440, "step": 1,
                                                              "unit": "min", "access": ["read", "write"]}, "state": {"value": 120}},
                {"type": "light", "options": {"color_modes": ["rgb"], "effects": ["ocean", "party"]}, "state": {"on": True}}]},
            {"index": 99, "name": "Device", "capabilities": [
                {"type": "binary", "instance": 3, "options": {"label": "LED indicator", "access": ["read", "write"]},
                 "state": {"value": True}},
                {"type": "binary", "instance": 1, "options": {"label": "Cloud connection", "access": ["read"]}, "state": {"value": True}},
                {"type": "enum", "options": {"label": "Light preset", "values": ["1", "2"], "access": ["read", "write"]},
                 "state": {"value": None}},
                {"type": "button", "options": {"label": "Restart", "confirm": True}, "state": {}}]}]}
        from server import automations
        features = automations.settable_features(self.devices["plug"])
        found = {(item["channel"], item["capability"], item["instance"], item["property"] or item["action"], item["kind"])
                 for item in features}
        self.assertTrue({(1, "switch", 1, "on", "bool"), (1, "number", 3, "value", "number"), (1, "light", 1, "effect", "enum"),
                         (1, "light", 1, "color", "color"), (1, "light", 1, "brightness", "number"),
                         (99, "binary", 3, "value", "bool"), (99, "enum", 1, "value", "enum"), (99, "button", 1, "press", "press")} <= found)
        self.assertNotIn((99, "binary", 1, "value", "bool"), found, "read-only ones (the cloud) are not")
        self.assertEqual(automations.scene_support("switch", self.devices["plug"]["channels"]), "yes")
        self.assertEqual(automations.scene_support("switch", [{"index": 1, "capabilities": [
            {"type": "sensor:temperature", "state": {"value": 21}}]}]), "not applicable")
        self.assertEqual(automations.scene_reason([{"index": 1, "capabilities": [
            {"type": "event", "state": {}}, {"type": "sensor:temperature", "state": {"value": 21}}]}]),
            "nothing to switch on it, it only measures and sends button events")
        self.assertEqual(automations.scene_support("switch", [{"index": 1, "capabilities": [
            {"type": "cover", "state": {"position": 10}}]}]), "yes")  # its position by a "setting" row (AUT-H4)
        support, missing = automations.automation_support("tv", [{"index": 1, "capabilities": [
            {"type": "media", "options": {"apps": ["youtube"]}, "state": {"on": True}}]}])
        self.assertEqual((support, missing), ("yes", []))  # AUT-H3: an app's launch with its argument
        self.assertEqual(automations.automation_support("switch", [{"index": 1, "capabilities": [
            {"type": "switch", "state": {"on": True}}, {"type": "power_meter", "state": {"power": 1}}]}]), ("yes", []))
        setting = lambda **own: {"type": "setting", "target": "edge", "device_id": "plug", "channel": 99,
                                 "capability": "binary", "instance": 3, "property": "value", "value": False, **own}
        rule = self.auto.save_automation(ADMIN, {
            "name": "At night", "trigger": {"type": "time", "at": "22:00", "days": [0, 1, 2, 3, 4, 5, 6]},
            "actions": [setting(), setting(channel=1, capability="number", value=30),
                        setting(channel=1, capability="light", instance=1, property="effect", value=None),
                        setting(capability="button", instance=1, property=None)]})
        self.auto.run_automation(rule, None)
        self.assertEqual(self.commands, [
            ("plug", {"action": "capability", "params": {"channel": 99, "capability": "binary", "instance": 3, "set": {"value": False}}}),
            ("plug", {"action": "capability", "params": {"channel": 1, "capability": "number", "instance": 3, "set": {"value": 30}}}),
            ("plug", {"action": "capability", "params": {"channel": 1, "capability": "light", "instance": 1, "set": {"effect": None}}}),
            ("plug", {"action": "capability", "params": {"channel": 99, "capability": "button", "instance": 1, "action": "press", "args": {}}})])
        for bad in (setting(value="yes"), setting(channel=1, capability="number", value=5000), setting(instance=1),
                    setting(channel=99, capability="enum", instance=1, value="9"), setting(device_id="lamp")):
            with self.subTest(action=bad), self.assertRaises(ApiFailure):
                self.auto.save_automation(ADMIN, {"name": "X", "trigger": {"type": "time", "at": "22:00", "days": [0]},
                                                  "actions": [bad]})
        self.grant(ANNA, "plug", "view")
        with self.assertRaises(ApiFailure):  # only with control
            self.auto.save_automation(ANNA, {"name": "X", "trigger": {"type": "time", "at": "22:00", "days": [0]}, "actions": [setting()]})
        self.assertEqual(self.auto.device_usage("edge", "plug")["automations"], ["At night"])

    def test_an_installers_setting_is_set_by_an_admin_only(self):
        """DY-21: a grid protection limit (option "installer") in an automation or a scene: an admin's, never a user's,
        even with control of the device; the device's other settings stay theirs."""
        self.devices["inverter"] = {"id": "inverter", "name": "Inverter", "kind": "switch", "driver": "deye", "online": True,
                                    "channels": [{"index": 2, "capabilities": [
            {"type": "number", "instance": 20, "options": {"label": "Grid voltage protection high", "min": 230, "max": 300,
                                                           "step": 0.1, "unit": "V", "access": ["read", "write"],
                                                           "installer": True}, "state": {"value": 264.5}},
            {"type": "number", "instance": 9, "options": {"label": "Maximum sell power", "min": 0, "max": 12000, "step": 10,
                                                          "unit": "W", "access": ["read", "write"]}, "state": {"value": 5000}}]}]}
        limit = {"type": "setting", "target": "edge", "device_id": "inverter", "channel": 2, "capability": "number",
                 "instance": 20, "property": "value", "value": 260}
        sell = dict(limit, instance=9, value=4000)
        timed = lambda action: {"name": "X", "trigger": {"type": "time", "at": "22:00", "days": [0]}, "actions": [action]}
        self.grant(ANNA, "inverter")
        with self.assertRaises(ApiFailure) as refused:
            self.auto.save_automation(ANNA, timed(limit))
        self.assertEqual(refused.exception.code, "invalid_setting")
        with self.assertRaises(ApiFailure):
            self.auto.save_scene(ANNA, {"name": "Grid", "shared": False, "actions": [limit]})
        self.assertTrue(self.auto.save_automation(ANNA, timed(sell)), "her other settings stay hers")
        self.assertTrue(self.auto.save_automation(ADMIN, timed(limit)))
        from drivers._core import legacy
        command = lambda instance: {"action": "capability", "params": {"channel": 2, "capability": "number",
                                                                       "instance": instance, "set": {"value": 260}}}
        self.assertTrue(legacy.installer_setting(self.devices["inverter"], command(20)))
        self.assertFalse(legacy.installer_setting(self.devices["inverter"], command(9)))
        self.assertFalse(legacy.installer_setting(self.devices["inverter"], command(77)), "an unknown one is not")

    def test_a_scene_sets_an_air_conditioner_and_a_trigger_reads_its_room(self):
        self.devices["ac"] = {"id": "ac", "name": "AC", "kind": "climate", "on": False, "online": True,
                              "channels": [{"index": 1, "capabilities": [{"type": "climate", "options": {
                                  "fan_modes": ["auto", "low", "high"], "swing_modes": ["default", "full_swing"],
                                  "preset_modes": ["none", "eco", "sleep"]}, "state": {
                                  "on": False, "mode": "off", "target_temperature": 24, "current_temperature": 28}}]}]}
        capability = lambda values: ("ac", {"action": "capability", "params": {
            "channel": 1, "capability": "climate", "instance": 1, "set": values}})
        self.assertTrue(self.auto.run_scene(ADMIN, self.scene(("ac", {"on": True, "mode": "cool", "target_temperature": 23})))["ok"])
        self.assertEqual(self.commands, [capability({"on": True, "mode": "cool", "target_temperature": 23})])
        self.commands.clear()
        self.assertTrue(self.auto.run_scene(ADMIN, self.scene(("ac", {"on": True}), name="Be"))["ok"])
        self.assertEqual(self.commands, [capability({"on": True})], "on in the unit's own last mode")
        self.commands.clear()
        self.assertTrue(self.auto.run_scene(ADMIN, self.scene(("ac", {"on": False}), name="Ki"))["ok"])
        self.assertEqual(self.commands, [capability({"mode": "off"})])
        # Its fan, louvres, preset and switches too (as Home Assistant's climate services), from its own lists.
        self.commands.clear()
        night = {"on": True, "mode": "cool", "fan_mode": "low", "swing_mode": "full_swing", "preset_mode": "sleep",
                 "display_light": False, "quiet": True}
        self.assertTrue(self.auto.run_scene(ADMIN, self.scene(("ac", night), name="Night"))["ok"])
        self.assertEqual(self.commands, [capability(night)])
        for bad in ({"on": False, "mode": "cool"}, {"on": True, "mode": "turbo"}, {"on": True, "target_temperature": 60},
                    {"on": True, "fan_mode": "turbo"}, {"on": True, "preset_mode": "away"}, {"on": False, "quiet": True},
                    {"on": True, "xfan": "yes"}):
            with self.subTest(state=bad), self.assertRaises(ApiFailure):
                self.scene(("ac", bad), name="Bad")
        with self.assertRaises(ApiFailure):
            self.scene(("lamp", {"on": True, "mode": "cool"}), name="Lamp")
        from server import automations
        self.assertEqual(automations.climate_room(self.devices["ac"]), 28)
        self.assertIn("climate", automations.PROPERTIES["room_temperature_c"][1])

    def test_scene_validation(self):
        cases = [
            ({"name": "", "actions": []}, "invalid_name"),
            ({"name": "X", "actions": []}, "invalid_actions"),
            ({"name": "X", "actions": [{"target": "edge", "device_id": "weather", "state": {"on": True}}]}, "invalid_device"),
            ({"name": "X", "actions": [{"target": "edge", "device_id": "switch", "state": {"on": True, "brightness": 5}}]},
             "invalid_state"),
            ({"name": "X", "actions": [{"target": "edge", "device_id": "lamp", "state": {"on": True}},
                                       {"target": "edge", "device_id": "lamp", "state": {"on": False}}]}, "duplicate_device"),
        ]
        for data, code in cases:
            with self.subTest(code=code), self.assertRaises(ApiFailure) as failure:
                self.auto.save_scene(ADMIN, data)
            self.assertEqual(failure.exception.code, code)

    def test_shared_scenes_show_for_users_who_control_every_device(self):
        scene_id = self.scene(("lamp", {"on": True}), ("switch", {"on": False}))
        self.grant(ANNA, "lamp")
        self.assertEqual(self.auto.visible_scenes(ANNA), [], "Anna cannot control the switch")
        with self.assertRaises(ApiFailure):
            self.auto.run_scene(ANNA, scene_id)
        self.grant(ANNA, "switch")
        self.assertEqual([scene["name"] for scene in self.auto.visible_scenes(ANNA)], ["Film night"])
        self.assertTrue(self.auto.run_scene(ANNA, scene_id)["ok"])
        self.assertEqual([run["started_by"] for run in self.auto.describe(ANNA)["runs"]], ["Anna"], "she sees her own run")

    def test_users_make_their_own_scenes_within_their_access(self):
        self.grant(ANNA, "lamp")
        self.grant(ANNA, "switch", "view")
        with self.assertRaises(ApiFailure) as failure:
            self.scene(("switch", {"on": True}), user=ANNA)
        self.assertEqual(failure.exception.code, "invalid_device", "view access is not enough")
        own = self.scene(("lamp", {"on": True}), name="Anna esti", user=ANNA, shared=True)
        listed = self.auto.describe(ANNA)["scenes"]
        self.assertEqual([(scene["name"], scene["shared"], scene["mine"]) for scene in listed], [("Anna esti", False, True)],
                         "a user cannot share a scene")
        self.grant(BELA, "lamp")
        self.assertEqual(self.auto.visible_scenes(BELA), [], "Bela does not see Anna's private scene")
        with self.assertRaises(ApiFailure):
            self.auto.run_scene(BELA, own)
        for change in (lambda: self.auto.save_scene(BELA, {"id": own, "name": "Mine", "actions": [
                {"target": "edge", "device_id": "lamp", "state": {"on": False}}]}),
                lambda: self.auto.delete_scene(BELA, own)):
            with self.assertRaises(ApiFailure) as refused:
                change()
            self.assertEqual(refused.exception.code, "forbidden")
        self.assertEqual([scene["owner_name"] for scene in self.auto.describe(ADMIN)["scenes"]], ["Anna"],
                         "the admin sees everyone's scenes with their owner")

    def test_users_can_only_notify_themselves(self):
        self.grant(ANNA, "weather", "view")
        for recipients in ("admins", ["bela"], ["anna"]):
            with self.subTest(recipients=recipients), self.assertRaises(ApiFailure) as failure:
                self.notify_alert(ANNA, recipients)
            self.assertEqual(failure.exception.code, "invalid_recipients")
        alert_id = self.notify_alert(ANNA, "self")
        self.auto.run_automation(alert_id, ANNA)
        self.assertEqual(self.accounts.sent[-1][0], ["anna"])
        with self.assertRaises(ApiFailure) as other:
            self.notify_alert(BELA, "self")
        self.assertEqual(other.exception.code, "invalid_device", "Bela cannot watch a device he cannot see")
        with self.assertRaises(ApiFailure):
            self.auto.run_automation(alert_id, BELA)
        self.assertEqual(self.auto.describe(BELA)["automations"], [])
        admin_alert = self.notify_alert(ADMIN, ["anna", "bela"])
        self.auto.run_automation(admin_alert, ADMIN)
        self.assertEqual(self.accounts.sent[-1][0], ["anna", "bela"], "an admin may notify chosen users")

    def test_a_notification_carries_a_cameras_picture_taken_when_it_runs(self):
        """ONVIF-24: like Home Assistant's camera.snapshot then notify with the image: the camera takes a picture
        (kept on its controller with its event pictures), and the notification names it."""
        self.devices["cam"] = {"id": "cam", "name": "Kapu", "kind": "camera", "online": True, "channels": [
            {"index": 1, "capabilities": [{"type": "camera", "options": {"supported": ["snapshot", "stream"]},
                                           "state": {"on": True, "privacy": False}}]}]}
        kept = []
        sent = []

        def send(target, device_id, operation):
            sent.append((device_id, operation))
            if operation.get("params", {}).get("action") == "snapshot":
                kept.append({"id": "%d-snapshot" % int(time.time() * 1000), "at": time.time(), "event": "snapshot"})
            return 200, {"ok": True}
        self.auto.send_command = send
        self.auto.camera_pictures = lambda target, device_id: [{"id": "old", "at": 1.0, "event": "snapshot"}] + kept

        def alert(user, camera):
            return self.auto.save_automation(user, {
                "name": "Doorbell", "trigger": {"type": "time", "at": "07:00"},
                "actions": [{"type": "notify", "recipients": "self", "message": "Valaki van a kapuban", "camera": camera}]})
        rule = alert(ADMIN, {"target": "edge", "device_id": "cam"})
        self.assertTrue(self.auto.run_automation(rule, ADMIN)["ok"])
        self.assertEqual(sent[0], ("cam", {"action": "capability", "params": {
            "channel": 1, "capability": "camera", "instance": 1, "action": "snapshot", "args": {}}}))
        data = self.accounts.sent[-1][2]
        self.assertEqual((data["camera_target"], data["camera_device_id"], data["camera_picture"]), ("edge", "cam", kept[0]["id"]))
        # No picture (the camera refused: privacy mode, off): the notification still goes, without it.
        self.auto.send_command = lambda target, device_id, operation: (400, {"error": "privacy"})
        self.auto.run_automation(rule, ADMIN)
        self.assertNotIn("camera_picture", self.accounts.sent[-1][2])
        self.assertEqual(self.accounts.sent[-1][2]["text"], "Valaki van a kapuban")
        # Only a camera that takes pictures, and one the user can see.
        for camera in ({"target": "edge", "device_id": "lamp"}, {"target": "edge", "device_id": "nope"}, "cam"):
            with self.subTest(camera=camera), self.assertRaises(ApiFailure) as refused:
                alert(ADMIN, camera)
            self.assertEqual(refused.exception.code, "invalid_camera")
        with self.assertRaises(ApiFailure):
            alert(ANNA, {"target": "edge", "device_id": "cam"})
        self.grant(ANNA, "cam", "view")
        self.assertTrue(alert(ANNA, {"target": "edge", "device_id": "cam"}))

    def test_runs_with_the_owners_current_access(self):
        self.grant(ANNA, "lamp")
        automation_id = self.auto.save_automation(ANNA, {
            "name": "Reggel", "trigger": {"type": "time", "at": "07:00"},
            "actions": [{"type": "device", "target": "edge", "device_id": "lamp", "state": {"on": True}}]})
        del self.accounts.levels[("anna", "edge", "lamp")]  # the admin took the grant back
        result = self.auto.run_automation(automation_id, ADMIN)
        self.assertEqual((result["ok"], result["results"][0]["error"]), (False, "forbidden"))
        self.assertEqual(self.commands, [])
        self.auto.forget_user("anna")
        self.assertEqual(self.auto.describe(ADMIN)["automations"], [], "a deleted user's automations go too")

    def test_offline_device_is_reported_in_the_run(self):
        scene_id = self.scene(("lamp", {"on": True}))
        self.edge_online = False
        result = self.auto.run_scene(ADMIN, scene_id)
        self.assertEqual((result["ok"], result["results"][0]["error"]), (False, "offline"))
        runs = self.auto.describe(ADMIN)["runs"]
        self.assertEqual((runs[0]["name"], runs[0]["ok"], runs[0]["started_by"]), ("Film night", False, "Admin"))

    def test_time_trigger_runs_once_in_its_minute(self):
        scene_id = self.scene(("switch", {"on": False}))
        now = time.time()
        local = time.localtime(now - 30)
        at = "%02d:%02d" % (local.tm_hour, local.tm_min)
        data = {"name": "Este", "trigger": {"type": "time", "at": at}, "actions": [{"type": "scene", "scene_id": scene_id}]}
        automation_id = self.auto.save_automation(ADMIN, data)
        self.assertEqual(self.auto.tick(now), [automation_id])
        self.auto.run_automation(automation_id, None)
        self.assertFalse(self.devices["switch"]["on"])
        self.assertEqual(self.auto.tick(now + 10), [], "already ran for today")
        other_day = (datetime.date.fromtimestamp(now).weekday() + 1) % 7
        self.auto.save_automation(ADMIN, dict(data, id=automation_id, trigger={"type": "time", "at": at, "days": [other_day]}))
        with self.db:
            self.db.execute("UPDATE automations SET last_run_at = NULL")
        self.assertEqual(self.auto.tick(now), [], "not on this weekday")
        with self.assertRaises(ApiFailure) as in_use:
            self.auto.delete_scene(ADMIN, scene_id)
        self.assertEqual(in_use.exception.code, "scene_in_use")

    def test_alert_fires_after_the_value_holds_long_enough(self):
        alert_id = self.notify_alert(ADMIN, "admins", for_minutes=10)
        now = time.time()
        self.auto.first_tick = False
        self.assertEqual(self.auto.tick(now), [])
        self.devices["weather"]["readings"]["temperature_c"] = 31.5
        self.assertEqual(self.auto.tick(now + 1), [], "just became true")
        self.assertEqual(self.auto.tick(now + 300), [], "5 minutes are not 10")
        self.assertEqual(self.auto.tick(now + 602), [alert_id])
        self.assertEqual(self.auto.tick(now + 700), [], "fires once while it stays true")
        self.devices["weather"]["readings"]["temperature_c"] = 25
        self.auto.tick(now + 800)
        self.devices["weather"]["readings"]["temperature_c"] = 32
        self.auto.tick(now + 900)
        self.assertEqual(self.auto.tick(now + 1501), [alert_id], "fires again after it went back to normal")
        self.assertTrue(self.auto.run_automation(alert_id, None)["ok"])
        self.assertEqual(self.accounts.sent[-1], (["admin"], "automation",
                                                  {"automation_id": alert_id, "name": "Alert", "text": "Hot"}))

    def test_a_condition_already_true_at_startup_does_not_fire(self):
        self.auto.save_automation(ADMIN, {"name": "Offline", "trigger": {"type": "controller", "target": "edge", "for_minutes": 0},
                                          "actions": [{"type": "notify", "recipients": "self", "message": "It stopped"}]})
        self.edge_online = False
        self.assertEqual(self.auto.tick(), [], "it was already offline when the central started")
        self.edge_online = True
        self.auto.tick()
        self.edge_online = False
        self.assertEqual(len(self.auto.tick()), 1)

    def test_controller_health_alert(self):
        alert_id = self.auto.save_automation(ADMIN, {"name": "Meleg Pi", "trigger": {
            "type": "system", "target": "edge", "property": "cpu_temp_c", "operator": "gt", "value": 75, "for_minutes": 5},
            "actions": [{"type": "notify", "recipients": "admins", "message": "The controller is hot"}]})
        now = time.time()
        self.auto.first_tick = False
        self.assertEqual(self.auto.tick(now), [])
        self.system["cpu_temp_c"] = 80.0
        self.auto.tick(now + 1)
        self.assertEqual(self.auto.tick(now + 302), [alert_id])
        self.system["cpu_temp_c"] = 60.0
        self.auto.tick(now + 400)
        self.system["cpu_temp_c"] = None
        self.auto.tick(now + 401)
        self.assertEqual(self.auto.tick(now + 1000), [], "not measurable on that machine: no alert")
        self.system["cpu_temp_c"] = 90.0
        self.edge_online = False
        self.auto.tick(now + 1001)
        self.assertEqual(self.auto.tick(now + 1500), [], "an offline controller's last report is stale")

    def test_controller_health_is_for_admins(self):
        trigger = {"type": "system", "target": "edge", "property": "disk_free_percent", "operator": "lt", "value": 10}
        notify = [{"type": "notify", "recipients": "self", "message": "Fogy a hely"}]
        self.grant(ANNA, "lamp")
        with self.assertRaises(ApiFailure) as failure:
            self.auto.save_automation(ANNA, {"name": "X", "trigger": trigger, "actions": notify})
        self.assertEqual(failure.exception.code, "invalid_trigger")
        for bad, code in ((dict(trigger, target="cloud"), "invalid_controller"), (dict(trigger, property="ram"), "invalid_property"),
                          (dict(trigger, value=120), "invalid_value"), (dict(trigger, operator="eq"), "invalid_value")):
            with self.subTest(code=code), self.assertRaises(ApiFailure) as failure:
                self.auto.save_automation(ADMIN, {"name": "X", "trigger": bad, "actions": notify})
            self.assertEqual(failure.exception.code, code)

    def test_automation_validation(self):
        base = {"name": "X", "actions": [{"type": "notify", "recipients": "admins", "message": "Hey"}]}
        cases = [
            ({"type": "time", "at": "25:00"}, "invalid_time"),
            ({"type": "time", "at": "07:00", "days": []}, "invalid_days"),
            ({"type": "sun", "event": "noon"}, "invalid_trigger"),
            ({"type": "sun", "event": "sunset", "offset_minutes": 500}, "invalid_minutes"),
            ({"type": "device", "target": "edge", "device_id": "switch", "property": "temperature_c",
              "operator": "gt", "value": 1}, "invalid_property"),
            ({"type": "device", "target": "edge", "device_id": "lamp", "property": "on", "operator": "gt", "value": 1},
             "invalid_value"),
            ({"type": "controller", "target": "missing"}, "invalid_controller"),
        ]
        for trigger, code in cases:
            with self.subTest(code=code), self.assertRaises(ApiFailure) as failure:
                self.auto.save_automation(ADMIN, dict(base, trigger=trigger))
            self.assertEqual(failure.exception.code, code)
        for action, code in [({"type": "notify", "recipients": ["nobody"], "message": "Hey"}, "invalid_recipients"),
                             ({"type": "notify", "recipients": "admins", "message": " "}, "invalid_message"),
                             ({"type": "scene", "scene_id": "missing"}, "invalid_scene")]:
            with self.subTest(code=code), self.assertRaises(ApiFailure) as failure:
                self.auto.save_automation(ADMIN, dict(base, trigger={"type": "time", "at": "07:00"}, actions=[action]))
            self.assertEqual(failure.exception.code, code)
        self.auto.set_location(ADMIN, {"latitude": 46.25, "longitude": 20.15})
        self.assertEqual(self.auto.describe(ANNA)["location"], {"latitude": 46.25, "longitude": 20.15})
        self.assertFalse(self.auto.describe(ANNA)["can_edit_location"])
        for user, data in ((ADMIN, {"latitude": 95, "longitude": 0}), (ANNA, {"latitude": 46, "longitude": 20})):
            with self.assertRaises(ApiFailure):
                self.auto.set_location(user, data)


if __name__ == "__main__":
    unittest.main()
