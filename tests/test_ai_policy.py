"""The AI levels (server/ai_policy.py), the gate's approvals, limits and stop (server/ai_guard.py), and AI tokens."""

import sqlite3
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers._core.model import CapabilityInstance  # noqa: E402
from server import ai_guard, ai_policy  # noqa: E402
from server.api_tokens import ApiTokens  # noqa: E402


def channel_device(device_id, capabilities, name="Device", **extra):
    return {"id": device_id, "name": name, "driver": "x", "online": True,
            "channels": [{"index": 1, "name": name, "capabilities": capabilities}], **extra}


LAMP = channel_device("d-lamp", [{"type": "light", "state": {"on": False}}], "Lamp")
PLUG = channel_device("d-plug", [{"type": "switch", "device_class": "outlet", "state": {"on": False}}], "Socket")
SWING = channel_device("d-swing", [{"type": "swing", "state": {"on": True}}], "Baby swing")
VALVE = channel_device("d-valve", [{"type": "binary", "options": {"label": "Valve open", "access": ["read", "write"],
                                                                   "ai": {"write": "deny", "off": "allow", "reason": "safety"}},
                                    "state": {"value": True}}], "Gas valve")
CAMERA = channel_device("d-cam", [{"type": "camera", "state": {"on": True}}], "Camera")
GATE = channel_device("d-gate", [{"type": "cover", "device_class": "gate", "state": {"position": 0}}], "Gate")


def command(capability, **body):
    return {"action": "capability", "params": {"channel": 1, "capability": capability, "instance": 1, **body}}


class VoiceTest(unittest.TestCase):
    """What a voice satellite never does (who speaks is not known), whatever the AI levels are set to."""

    def test_kept_from_voice(self):
        for device, wanted, kept in (
                (LAMP, command("light", set={"on": True}), False), (PLUG, command("switch", set={"on": True}), False),
                (GATE, command("cover", action="open", args={}), True), (GATE, command("cover", action="close", args={}), False),
                (SWING, command("swing", set={"on": True}), True), (SWING, command("swing", set={"on": False}), False),
                (VALVE, command("binary", set={"value": True}), True), (VALVE, command("binary", set={"value": False}), False),
                (LAMP, command("light", instance=9, set={"on": True}), True)):  # not there: not let through either
            with self.subTest(device=device["name"], command=wanted):
                self.assertIs(ai_policy.kept_from_voice(device, wanted), kept)

    def test_not_inside_a_scene_either(self):
        devices = {("e", device["id"]): device for device in (LAMP, GATE, VALVE)}
        lamp = {"type": "device", "target": "e", "device_id": "d-lamp", "state": {"on": True}}
        gate = {"type": "device", "target": "e", "device_id": "d-gate", "state": {"on": True}}
        valve = {"type": "setting", "target": "e", "device_id": "d-valve", "channel": 1, "capability": "binary", "instance": 1,
                 "property": "value", "value": True}
        scenes = {"s": {"id": "s", "actions": [lamp, gate]}, "loop": {"id": "loop", "actions": [{"type": "scene", "scene_id": "loop"}]}}
        for steps, kept in (([lamp], False), ([lamp, gate], True), ([valve], True), ([{"type": "scene", "scene_id": "s"}], True),
                            ([{**gate, "state": {"on": False}}], False), ([{"type": "scene", "scene_id": "loop"}], False)):
            with self.subTest(steps=steps):
                self.assertIs(ai_guard.steps_kept_from_voice(steps, devices, scenes), kept)


class PolicyTest(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        self.policy = ai_policy.AiPolicy(db, threading.RLock())
        self.policy.initialize()

    def level(self, device, wanted):
        return self.policy.command_level("e", device, wanted)[0]

    def test_every_capability_has_a_level_in_the_catalogue(self):
        for name, spec in default_catalog().capabilities.items():
            with self.subTest(capability=name):
                self.assertIn("ai", spec)
                self.assertTrue({"read", "write"} <= set(spec["ai"]))

    def test_defaults_by_kind_class_and_driver(self):
        self.assertEqual(self.level(LAMP, command("light", set={"on": True})), "allow")
        self.assertEqual(self.level(PLUG, command("switch", set={"on": True})), "confirm")  # a general output
        self.assertEqual(self.level(SWING, command("swing", set={"on": True})), "deny")  # moves a baby
        self.assertEqual(self.level(SWING, command("swing", set={"on": False})), "allow")  # stopping it is fine
        self.assertEqual(self.level(VALVE, command("binary", set={"value": True})), "deny")  # opening a gas valve
        self.assertEqual(self.level(VALVE, command("binary", set={"value": False})), "allow")  # closing it
        self.assertEqual(self.level(GATE, command("cover", action="open", args={})), "confirm")
        self.assertEqual(self.level(GATE, command("cover", action="close", args={})), "allow")
        self.assertEqual(self.level(CAMERA, command("camera", set={"on": False})), "confirm")
        self.assertEqual(self.policy.pictures("e", CAMERA)[(1, "camera#1")], "deny")  # its picture: its own level
        self.assertEqual(self.policy.reading("e", CAMERA)[(1, "camera#1")], "allow")  # whether it is on
        self.assertEqual(self.policy.reading("e", GATE)[(1, "cover#1")], "allow")  # opened only with approval, seen
        self.policy.set("e", CAMERA, 1, "camera#1:picture", read="allow")
        self.assertEqual(self.policy.pictures("e", CAMERA)[(1, "camera#1")], "allow")
        with self.assertRaises(ValueError):
            self.policy.set("e", CAMERA, 1, "camera#1:picture", write="allow")
        with self.assertRaises(LookupError):
            self.policy.set("e", GATE, 1, "cover#1:picture", read="allow")
        self.assertEqual(self.level(LAMP, {"action": "nonsense"}), "deny")  # what it cannot read: denied

    def test_today_s_commands_too(self):
        lamp = {"id": "d-old", "name": "Old lamp", "kind": "lamp", "on": False, "brightness": 50, "online": True}
        self.assertEqual(self.level(lamp, {"on": True}), "allow")
        self.assertEqual(self.level(lamp, {"brightness": 30}), "allow")

    def test_what_is_plugged_in_and_the_admins_level(self):
        overview = self.policy.overview({"edges": [{"id": "e", "devices": [PLUG]}]})
        function = overview[0]["channels"][0]["functions"][0]
        self.assertTrue(function["unset"] and function["general"] and function["writable"])
        self.assertFalse(ai_policy.writable(CapabilityInstance("sensor:temperature")))  # a reading: read level only
        self.assertFalse(ai_policy.writable(CapabilityInstance("number", options={"access": ["read"]})))
        self.assertTrue(ai_policy.writable(CapabilityInstance("number", options={"access": ["read", "write"]})))
        self.policy.set("e", PLUG, 1, None, plugged="light")
        self.assertEqual(self.level(PLUG, command("switch", set={"on": True})), "allow")
        self.policy.set("e", PLUG, 1, None, plugged="kettle")
        self.assertEqual(self.level(PLUG, command("switch", set={"on": True})), "deny")
        self.policy.set("e", PLUG, 1, "switch#1", write="confirm")  # the admin's own word wins
        self.assertEqual(self.level(PLUG, command("switch", set={"on": True})), "confirm")
        self.policy.set("e", PLUG, 1, "switch#1", write="default")
        self.assertEqual(self.level(PLUG, command("switch", set={"on": True})), "deny")  # the plugged-in kettle again
        levels = self.policy.levels("e", PLUG, 1, CapabilityInstance("switch", device_class="outlet"))
        self.assertEqual((levels["source"], levels["plugged"], levels["unset"]), ("plugged", "kettle", False))

    def test_protected_and_safety(self):
        protected = dict(LAMP, protected=True)
        self.assertEqual(self.level(protected, command("light", set={"on": True})), "confirm")  # never allow
        with self.assertRaises(PermissionError):
            self.policy.set("e", protected, 1, "light#1", write="allow")
        with self.assertRaises(PermissionError):
            self.policy.set("e", VALVE, 1, "binary#1", write="allow")  # a safety function: not without a warning
        self.policy.set("e", VALVE, 1, "binary#1", write="allow", allow_safety=True)
        self.assertEqual(self.level(VALVE, command("binary", set={"value": True})), "allow")
        with self.assertRaises(ValueError):
            self.policy.set("e", LAMP, 1, "light#1", write="maybe")
        with self.assertRaises(LookupError):
            self.policy.set("e", LAMP, 1, "switch#1", write="deny")

    def test_a_driver_s_ai_option_is_checked(self):
        catalog = default_catalog()
        catalog.check_instance(CapabilityInstance("binary", options={"ai": {"write": "deny", "reason": "safety"}}))
        for bad in ({"write": "maybe"}, {"what": "allow"}, "deny", {"reason": "x" * 41}):
            with self.subTest(bad=bad), self.assertRaises(DriverError):
                catalog.check_instance(CapabilityInstance("binary", options={"ai": bad}))


class GuardTest(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        self.clock = [1000.0]
        self.guard = ai_guard.AiGuard(db, threading.RLock(), now=lambda: self.clock[0])
        self.guard.initialize()
        self.policy = ai_policy.AiPolicy(db, threading.RLock())
        self.policy.initialize()
        self.token = {"id": "t-1", "name": "Claude"}

    def test_limits(self):
        for _ in range(ai_guard.DEVICE_PER_MINUTE):
            self.assertTrue(self.guard.within_limit("t-1", "lamp"))
        self.assertFalse(self.guard.within_limit("t-1", "lamp"))  # one device: fewer
        self.assertTrue(self.guard.within_limit("t-1", "other"))
        self.clock[0] += 61
        self.assertTrue(self.guard.within_limit("t-1", "lamp"))
        for index in range(ai_guard.COMMANDS_PER_MINUTE - 1):
            self.guard.within_limit("t-1", "device-%d" % index)
        self.assertFalse(self.guard.within_limit("t-1", "yet-another"))  # the whole token

    def test_approvals(self):
        made = [self.guard.request("u-1", self.token, "command", "e", "d-plug", {"on": True}, {"device": "Socket"})
                for _ in range(ai_guard.MAX_PENDING)]
        with self.assertRaises(OverflowError):
            self.guard.request("u-1", self.token, "command", "e", "d-plug", {"on": True}, {})
        self.assertEqual(len(self.guard.pending("u-1")), ai_guard.MAX_PENDING)
        self.assertEqual(self.guard.pending("u-2"), [])  # only the one who asked
        with self.assertRaises(LookupError):
            self.guard.take("u-2", made[0]["id"], True)  # someone else cannot approve it
        request, record = self.guard.take("u-1", made[0]["id"], True)
        self.assertEqual((request, record["status"]), ({"on": True}, "approved"))
        with self.assertRaises(LookupError):
            self.guard.take("u-1", made[0]["id"], True)  # once
        self.assertEqual(self.guard.take("u-1", made[1]["id"], False)[0], None)
        self.clock[0] += ai_guard.APPROVAL_SECONDS + 1
        with self.assertRaises(LookupError):
            self.guard.take("u-1", made[2]["id"], True)  # expired
        self.assertEqual(self.guard.pending("u-1"), [])

    def test_emergency_stop(self):
        self.guard.request("u-1", self.token, "command", "e", "d", {}, {})
        self.guard.set_stop("u-1", True)
        self.assertEqual(self.guard.stopped("u-1"), "mine")
        self.assertIsNone(self.guard.stopped("u-2"))
        self.assertEqual(self.guard.pending("u-1"), [])  # what waited is dropped
        self.guard.set_stop("u-1", False)
        self.guard.set_stop("admin", True, everyone=True)
        self.assertEqual(self.guard.stopped("u-2"), "everyone")
        self.guard.set_stop("admin", False, everyone=True)
        self.assertIsNone(self.guard.stopped("u-1"))

    def test_a_scene_takes_its_strictest_step(self):
        devices = {("e", "d-lamp"): LAMP, ("e", "d-plug"): PLUG, ("e", "d-swing"): SWING}
        lamp_only = [{"type": "device", "target": "e", "device_id": "d-lamp", "state": {"on": True}}]
        self.assertEqual(ai_guard.steps_level(self.policy, lamp_only, devices), "allow")
        with_plug = lamp_only + [{"type": "device", "target": "e", "device_id": "d-plug", "state": {"on": True}}]
        self.assertEqual(ai_guard.steps_level(self.policy, with_plug, devices), "confirm")
        evening = with_plug + [{"type": "device", "target": "e", "device_id": "d-swing", "state": {"on": True}}]
        self.assertEqual(ai_guard.steps_level(self.policy, evening, devices), "deny")
        stop_swing = [{"type": "device", "target": "e", "device_id": "d-swing", "state": {"on": False}}]
        self.assertEqual(ai_guard.steps_level(self.policy, stop_swing, devices), "allow")
        scenes = {"s-evening": {"id": "s-evening", "name": "Evening routine", "actions": evening}}
        nested = [{"type": "scene", "scene_id": "s-evening"}]
        self.assertEqual(ai_guard.steps_level(self.policy, nested, devices, scenes), "deny")
        self.assertEqual(ai_guard.steps_level(self.policy, [{"type": "setting", "target": "e", "device_id": "d-lamp"}],
                                              devices), "confirm")
        tagged = {("e", "d-swing"): dict(SWING, channels=[dict(SWING["channels"][0], tags=["Children's room"])])}
        self.assertEqual(ai_guard.steps_level(self.policy, [{"type": "tag", "tag": "children's room", "state": {"on": True}}],
                                              tagged), "deny")


class AiTokenTest(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        self.clock = [1000.0]
        self.tokens = ApiTokens(db, threading.RLock(), now=lambda: self.clock[0])

    def test_an_ai_token_expires_and_is_renewed(self):
        record, token = self.tokens.create("u-1", "Claude", "ai", 2)
        self.assertEqual(record["expires_at"], 1000 + 2 * 86400)
        self.assertEqual(self.tokens.details(token)["scope"], "ai")
        self.clock[0] += 2 * 86400 + 1
        self.assertIsNone(self.tokens.details(token))
        self.assertIsNone(self.tokens.lookup(token))
        self.assertTrue(self.tokens.renew("u-1", record["id"], 30))
        self.assertEqual(self.tokens.details(token)["id"], record["id"])
        self.assertFalse(self.tokens.renew("u-2", record["id"], 30))
        with self.assertRaises(ValueError):
            self.tokens.create("u-1", "x", "ai", 400)
        with self.assertRaises(ValueError):
            self.tokens.create("u-1", "x", "control", 30)  # only an AI token expires
        plain, _ = self.tokens.create("u-1", "Script", "control")
        self.assertIsNone(plain["expires_at"])


class PictureMigrationTest(unittest.TestCase):
    def test_a_cameras_old_reading_becomes_its_picture(self):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE ai_policy (target TEXT NOT NULL, device_id TEXT NOT NULL, channel INTEGER NOT NULL,
            capability TEXT NOT NULL, write TEXT, read TEXT, plugged TEXT, updated_by TEXT, updated_at REAL NOT NULL,
            PRIMARY KEY (target, device_id, channel, capability))""")
        db.execute("INSERT INTO ai_policy VALUES ('e', 'd-cam', 1, 'camera#1', 'allow', 'allow', NULL, 'u', 1)")
        policy = ai_policy.AiPolicy(db, threading.RLock())
        policy.initialize()
        self.assertEqual(policy.pictures("e", dict(CAMERA, id="d-cam"))[(1, "camera#1")], "allow")
        self.assertEqual(policy.levels("e", dict(CAMERA, id="d-cam"), 1, CapabilityInstance("camera"))["write"], "allow")


if __name__ == "__main__":
    unittest.main()
