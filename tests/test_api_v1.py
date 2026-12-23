import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core.address import Address  # noqa: E402
from server import api_v1  # noqa: E402

STATE = {
    "edges": [
        {"id": "edge-otthon", "devices": [
            {"id": "lamp", "name": "Lámpa", "kind": "lamp", "on": True, "brightness": 40, "online": True, "access": "control"},
            {"id": "switch", "name": "Kapcsoló", "kind": "switch", "on": False, "online": True, "access": "view"}]},
        {"id": "edge-nyaralo", "devices": [
            {"id": "lamp", "name": "Nyaraló lámpa", "kind": "lamp", "on": False, "brightness": 100, "online": False}]},
        {"id": "edge-dev", "devices": [
            {"id": "d-abc123def456", "name": "PC aljzat", "kind": "switch", "driver": "tuya", "real": True,
             "protected": True, "on": True, "online": True,
             "meter": {"power_w": 85.0, "voltage_v": 230.0, "current_ma": 370}},
            {"id": "d-led000000001", "name": "LED", "kind": "lamp", "driver": "triones", "real": True, "on": True,
             "online": True, "brightness": 60, "color": "#ff8800", "effect": None, "effect_speed": 50}]},
    ],
}


class Ctx:
    """The central's side of a request, as a test sees it: the state, the body and what the central was asked."""

    def __init__(self, state, body=None):
        self._state, self.body, self.asked = state, body, []

    def state(self):
        return self._state

    def command(self, request):
        self.asked.append(("command", request))
        return "sent"

    def live(self, request):
        self.asked.append(("live", request))
        return "sent"

    def apply_tag(self, request):
        self.asked.append(("tag", request))
        return [{"ok": True}]

    def camera_snapshot(self, target, device_id):
        self.asked.append(("snapshot", (target, device_id)))
        return "sent"

    def events(self):
        return "stream"

    def assist_suggestions(self, language):
        self.asked.append(("suggestions", language))
        return {"suggestions": [], "examples": []}

    def assist(self, text, language, conversation_id, choice):
        self.asked.append(("assist", (text, language, conversation_id, choice)))
        return {"conversation_id": "c-1", "text": "ok", "intent": None, "targets": [], "results": [], "choices": [],
                "links": []}


def get(path, state=STATE, scope=None):
    return api_v1.dispatch("GET", path, Ctx(state), scope)


def post(path, body, state=STATE, scope=None):
    """(kind, request) the central was asked for, or ("error", (status, body))."""
    ctx = Ctx(state, body)
    answer = api_v1.dispatch("POST", path, ctx, scope)
    if ctx.asked and (answer == "sent" or answer[0] < 400):
        return ctx.asked[-1]
    return ("error", answer) if answer[0] >= 400 else ("ok", answer)


class ApiV1Test(unittest.TestCase):
    def test_devices_come_as_channels_and_capabilities(self):
        status, body = get("/api/v1/devices")
        self.assertEqual((status, body["api_version"]), (200, 1))
        ids = [device["id"] for device in body["devices"]]
        self.assertEqual(ids, ["edge-otthon--lamp", "edge-otthon--switch", "edge-nyaralo--lamp", "d-abc123def456",
                               "d-led000000001"])
        plug = body["devices"][3]
        self.assertEqual((plug["controller"], plug["protected"], plug["driver"]), ("edge-dev", True, "tuya"))
        switch, meter = plug["channels"][0]["capabilities"]
        self.assertEqual((switch["type"], switch["state"]), ("switch", {"on": True}))
        self.assertEqual(meter["state"]["power"], 85.0)
        led = body["devices"][4]["channels"][0]["capabilities"][0]
        self.assertEqual((led["type"], led["options"]["color_modes"], led["state"]["color"]), ("light", ["rgb"], "#ff8800"))

    def test_every_id_makes_a_valid_address(self):
        _, body = get("/api/v1/devices")
        for device in body["devices"]:
            for channel in device["channels"]:
                for item in channel["capabilities"]:
                    Address(device["id"], channel["index"], item["type"])

    def test_one_device_and_unknown_paths(self):
        status, body = get("/api/v1/devices/edge-nyaralo--lamp")
        self.assertEqual((status, body["device"]["name"]), (200, "Nyaraló lámpa"))
        self.assertEqual(get("/api/v1/devices/nope", STATE)[0], 404)
        self.assertEqual(get("/api/v1/nothing-here", STATE)[0], 404)
        self.assertEqual(get("/api/v1/devices/edge-nyaralo--lamp/1/light", STATE)[0], 405, "only POST there")
        status, body = get("/api/v1")
        self.assertEqual(status, 200)
        self.assertIn("POST /api/v1/devices/{device_id}/{channel}/{capability}", body["endpoints"])

    def test_the_catalogue_is_served(self):
        status, body = get("/api/v1/capabilities")
        self.assertEqual(status, 200)
        self.assertIn("light", body["capabilities"])
        self.assertEqual(body["catalog_version"], 1)

    def test_only_what_the_state_holds_is_shown(self):
        """The state is already filtered per user by the central; v1 adds nothing to it."""
        _, body = get("/api/v1/devices", {"edges": []})
        self.assertEqual(body["devices"], [])


class ApiV1WriteTest(unittest.TestCase):
    def test_capability_commands_become_todays_requests(self):
        kind, request = post("/api/v1/devices/d-led000000001/1/light", {"set": {"color": "#00FF00"}})
        self.assertEqual((kind, request), ("command", {"target": "edge-dev", "device_id": "d-led000000001",
                                                       "action": "color", "params": {"rgb": "#00ff00"}}))
        kind, request = post("/api/v1/devices/edge-otthon--lamp/1/light", {"set": {"on": False}})
        self.assertEqual((kind, request), ("command", {"target": "edge-otthon", "device_id": "lamp", "on": False}))
        kind, request = post("/api/v1/devices/d-abc123def456/1/switch", {"set": {"on": False}})
        self.assertEqual(request["device_id"], "d-abc123def456")  # protection is checked by the central after this

    def test_live_values(self):
        kind, request = post("/api/v1/devices/d-led000000001/1/light/live", {"brightness": 30})
        self.assertEqual((kind, request), ("live", {"target": "edge-dev", "device_id": "d-led000000001", "brightness": 30}))
        kind, request = post("/api/v1/devices/d-led000000001/1/light/live",
                                               {"effect": "rainbow_fade", "effect_speed": 70})
        self.assertEqual(request["speed"], 70)
        self.assertEqual(post("/api/v1/devices/d-led000000001/1/light/live", {"on": True})[1][0], 409)

    def test_bad_requests(self):
        cases = [("/api/v1/devices/nope/1/light", {"set": {"on": True}}, 404),
                 ("/api/v1/devices/d-led000000001/2/light", {"set": {"on": True}}, 400),
                 ("/api/v1/devices/d-led000000001/x/light", {"set": {"on": True}}, 404),
                 ("/api/v1/devices/d-led000000001/1/light", {"set": {"brightness": 0}}, 400),
                 ("/api/v1/devices/d-led000000001/1/light", {"set": {"on": True}, "x": 1}, 400),
                 ("/api/v1/devices/d-led000000001/1/light", [1], 400),
                 ("/api/v1/devices/d-led000000001/1/switch", {"set": {"on": True}}, 409),
                 ("/api/v1/devices/d-led000000001/1", {}, 404),
                 ("/api/v1/scenes/1", {}, 404)]
        for path, body, status in cases:
            kind, (code, _) = post(path, body)
            self.assertEqual((kind, code), ("error", status), path)

    def test_tags_list_their_devices_and_channels(self):
        state = {"edges": [{"id": "e", "devices": [
            {"id": "d-000000000001", "name": "Aljzat", "kind": "switch", "on": True, "tags": ["Karácsony"]},
            {"id": "d-000000000002", "name": "2PM", "kind": "switch", "on": True, "tags": ["karácsony"], "channels": [
                {"index": 1, "tags": [], "capabilities": [{"type": "switch", "state": {"on": True}}]},
                {"index": 2, "tags": ["karácsony"], "capabilities": [{"type": "switch", "state": {"on": False}}]}]}]}]}
        status, body = get("/api/v1/tags", state)
        self.assertEqual(status, 200)
        self.assertEqual(body["tags"], [{"tag": "Karácsony", "devices": [
            {"id": "d-000000000001", "name": "Aljzat", "channels": [1]}, {"id": "d-000000000002", "name": "2PM", "channels": [2]}]}])
        device = get("/api/v1/devices/d-000000000002", state)[1]["device"]
        self.assertEqual([channel["tags"] for channel in device["channels"]], [[], ["karácsony"]])
        self.assertEqual(post("/api/v1/tags/Kar%C3%A1csony", {"on": False}, state),
                         ("tag", {"tag": "Karácsony", "state": {"on": False}}))
        self.assertEqual(post("/api/v1/tags/x", {"on": "no"}, state)[0], "error")

    def test_a_read_token_may_not_command(self):
        kind, (status, body) = post("/api/v1/devices/d-led000000001/1/light", {"set": {"on": True}}, scope="read")
        self.assertEqual((kind, status, body["code"]), ("error", 403, "read_only_token"))
        self.assertEqual(post("/api/v1/tags/x", {"on": True}, scope="read")[1][0], 403)
        self.assertEqual(get("/api/v1/devices", STATE, scope="read")[0], 200)
        self.assertEqual(post("/api/v1/devices/d-led000000001/1/light", {"set": {"on": True}}, scope="control")[0], "command")

    def test_stream_and_camera_go_to_the_central(self):
        self.assertEqual(get("/api/v1/events", STATE), "stream")
        ctx = Ctx(STATE)
        self.assertEqual(api_v1.dispatch("GET", "/api/v1/devices/d-led000000001/1/camera/snapshot", ctx), "sent")
        self.assertEqual(ctx.asked, [("snapshot", ("edge-dev", "d-led000000001"))])
        self.assertEqual(get("/api/v1/devices/nope/1/camera/snapshot", STATE)[0], 404)

    def test_events_tell_what_changed(self):
        events, seen = api_v1.event_changes({}, STATE)
        self.assertEqual(len(events), 5)
        events, seen = api_v1.event_changes(seen, STATE)
        self.assertEqual(events, [])
        changed = {"edges": [{"id": "edge-otthon", "devices": [dict(STATE["edges"][0]["devices"][0], on=False)]}]}
        events, _ = api_v1.event_changes(seen, changed)
        self.assertEqual(events[0][0], "device")
        self.assertEqual(sorted(name for name, _ in events).count("removed"), 4)


if __name__ == "__main__":
    unittest.main()


class ApiV1AssistTest(unittest.TestCase):
    def ask(self, body, scope=None):
        ctx = Ctx(STATE, body)
        return api_v1.dispatch("POST", "/api/v1/assist", ctx, scope), ctx.asked

    def test_a_sentence_goes_to_the_assistant(self):
        (status, body), asked = self.ask({"text": "kapcsold le a lámpát", "language": "hu"})
        self.assertEqual(status, 200)
        self.assertEqual(body["api_version"], 1)
        self.assertEqual(asked, [("assist", ("kapcsold le a lámpát", "hu", None, None))])
        (status, _), asked = self.ask({"choice": "yes", "conversation_id": "c-1"})
        self.assertEqual((status, asked[0][1][0], asked[0][1][3]), (200, "", "yes"))

    def test_a_read_token_may_ask(self):
        """A read-only token reaches the assistant (questions); the assistant itself sends no command for it."""
        (status, _), _ = self.ask({"text": "hány fok van?"}, scope="read")
        self.assertEqual(status, 200)

    def test_suggestions(self):
        ctx = Ctx(STATE)
        status, body = api_v1.dispatch("GET", "/api/v1/assist/suggestions/en", ctx)
        self.assertEqual((status, body["suggestions"]), (200, []))
        self.assertEqual(ctx.asked, [("suggestions", "en")])
        self.assertEqual(api_v1.dispatch("GET", "/api/v1/assist/suggestions/de", Ctx(STATE))[0], 404)

    def test_bad_requests(self):
        for body in (None, [], {}, {"text": ""}, {"text": "x" * 301}, {"text": "x", "language": "de"},
                     {"text": "x", "extra": 1}, {"text": 5}, {"text": "x", "conversation_id": 5}, {"choice": 5}):
            with self.subTest(body=body):
                (status, answer), asked = self.ask(body)
                self.assertEqual((status, answer["code"]), (400, "invalid_value"))
                self.assertEqual(asked, [])
