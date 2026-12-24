"""The API's OpenAPI description is made from the code and matches what the API answers."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drivers._core.catalog import default_catalog  # noqa: E402
from server import api_v1, openapi

STATE = {"edges": [{"id": "e", "devices": [
    {"id": "d-000000000001", "name": "Socket", "kind": "switch", "on": True, "tags": ["Living room"]}]}]}


class Ctx:
    def __init__(self, state, body=None):
        self._state, self.body, self.asked = state, body, []

    def state(self):
        return self._state

    def __getattr__(self, name):  # command, live, apply_tag, camera_snapshot, events, assist: noted, answered by the central
        return lambda *args: self.asked.append(name) or ({"text": "ok"} if name.startswith("assist") else [{"ok": True}])


def concrete(path):
    return path.replace("{device_id}", "d-000000000001").replace("{channel}", "1").replace("{capability}", "switch") \
        .replace("{tag}", "Living room").replace("{language}", "hu")


class OpenApiTest(unittest.TestCase):
    def test_every_route_is_described_and_answers(self):
        """The document is made from the router, so each route is in it; and each answers through its handler."""
        document = openapi.document()
        for route in api_v1.ROUTER.routes:
            with self.subTest(route=route.path):
                operation = document["paths"][route.path][route.method.lower()]
                self.assertEqual(operation["summary"], route.summary)
                body = {"on": True} if route.path.endswith(("/live", "{tag}")) else \
                    {"text": "how warm is it?"} if route.path == "/api/v1/assist" else {"set": {"on": True}}
                ctx = Ctx(STATE, body)
                answer = api_v1.dispatch(route.method, concrete(route.path), ctx)
                # The MCP answers an AI token only (tests/test_mcp.py): to anyone else 403.
                self.assertTrue(ctx.asked or answer[0] == 200 or route.path.endswith("/live")
                                or route.path == "/api/v1/mcp" and answer[1]["code"] == "ai_token_required", (route.path, answer))
        self.assertEqual(sum(len(methods) for methods in document["paths"].values()), len(api_v1.ROUTER.routes))

    def test_no_v1_path_is_routed_by_hand(self):
        """Every /api/v1 request goes through the router: no other /api/v1 path in the central or api_v1 than the
        routes' own and the prefix check."""
        routed = {route.path for route in api_v1.ROUTER.routes}
        source = (ROOT / "server" / "api_v1.py").read_text(encoding="utf-8") + (ROOT / "central.py").read_text(encoding="utf-8")
        for literal in set(re.findall(r'"(/api/v1[^"]*)"', source)):
            with self.subTest(literal=literal):
                self.assertTrue(literal in ("/api/v1", "/api/v1/") or literal in routed, literal)

    def test_control_routes_say_so(self):
        document = openapi.document()
        for route in api_v1.ROUTER.routes:
            operation = document["paths"][route.path][route.method.lower()]
            self.assertEqual("control" in operation.get("description", ""), route.scope == "control", route.path)
        # Every POST needs a control token but the assistant's (a read-only token may ask it; it then sends no
        # command: tests/test_assist.py RightsTest) and the MCP's (an AI token only: tests/test_mcp.py).
        self.assertEqual({(route.path, route.scope) for route in api_v1.ROUTER.routes if route.method == "POST"
                          and route.scope != "control"}, {("/api/v1/assist", "read"), ("/api/v1/mcp", "read")})

    def test_the_document_is_openapi_and_follows_the_catalogue(self):
        document = openapi.document()
        json.dumps(document)
        self.assertEqual(document["openapi"], "3.1.0")
        schemas = document["components"]["schemas"]
        for name in default_catalog().capabilities:
            self.assertIn("Command_" + name, schemas)
        light = schemas["Command_light"]["properties"]["set"]["properties"]
        self.assertEqual((light["brightness"]["minimum"], light["brightness"]["maximum"]), (1, 100))
        self.assertNotIn("color_mode", light, "read-only properties are not settable")
        self.assertEqual(schemas["Command_media"]["properties"]["action"]["enum"], ["channel", "key", "launch", "next", "open", "pause", "play", "play_media", "press", "previous", "repeat", "seek", "stop", "text"])
        for path, methods in document["paths"].items():
            for operation in methods.values():
                for parameter in operation.get("parameters", []):
                    self.assertIn("{%s}" % parameter["name"], path)
        status, served = api_v1.dispatch("GET", "/api/v1/openapi.json", Ctx(STATE))
        self.assertEqual((status, served["paths"].keys()), (200, document["paths"].keys()))


class DeviceDocumentTest(unittest.TestCase):
    """Every simulated model's own description: each example in it is taken by the command path as it is."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "devtool" / "python"))
        import status_table
        cls.models = status_table.channel_models()

    def test_every_models_examples_are_taken(self):
        self.assertGreater(len(self.models), 50)
        for (driver, name), (_kind, channels) in sorted(self.models.items()):
            device = {"id": "d-0000000000aa", "name": name, "driver": driver, "channels": channels, "online": True}
            state = {"edges": [{"id": "edge-x", "devices": [device]}]}
            with self.subTest(model="%s / %s" % (driver, name)):
                status, document = api_v1.dispatch("GET", "/api/v1/devices/d-0000000000aa/openapi.json", Ctx(state))
                self.assertEqual(status, 200)
                json.dumps(document)
                self.assertIn("/api/v1/devices/d-0000000000aa", document["paths"])
                for path, methods in document["paths"].items():
                    if "post" not in methods:
                        continue
                    content = methods["post"]["requestBody"]["content"]["application/json"]
                    self.assertTrue(content.get("examples"), path)
                    for example in content["examples"].values():
                        ctx = Ctx(state, example["value"])
                        answer = api_v1.dispatch("POST", path, ctx)
                        self.assertTrue(ctx.asked, (path, example["value"], answer))
                        if "set" in example["value"]:
                            self.assertLessEqual(set(example["value"]["set"]),
                                                 set(content["schema"]["properties"]["set"]["properties"]))

    def test_a_simple_device_and_unknown_ones(self):
        state = {"edges": [{"id": "edge-dev", "devices": [
            {"id": "d-abc123def456", "name": "PC aljzat", "kind": "switch", "driver": "tuya", "real": True,
             "protected": True, "on": True, "online": True}]}]}
        status, document = api_v1.dispatch("GET", "/api/v1/devices/d-abc123def456/openapi.json", Ctx(state))
        self.assertEqual(status, 200)
        command = document["paths"]["/api/v1/devices/d-abc123def456/1/switch"]["post"]
        body = command["requestBody"]["content"]["application/json"]
        self.assertEqual(body["examples"]["set_on"]["value"], {"set": {"on": True}}, "the current value: trying changes nothing")
        self.assertEqual(body["schema"]["properties"]["set"]["maxProperties"], 1)
        self.assertIn("Protected", document["info"]["description"])
        self.assertIn("real device", document["info"]["description"])
        self.assertNotIn("Command_light", document["components"]["schemas"])
        self.assertEqual(api_v1.dispatch("GET", "/api/v1/devices/nope/openapi.json", Ctx(state))[0], 404)


if __name__ == "__main__":
    unittest.main()
