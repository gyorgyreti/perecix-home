"""The MCP for the user's own AI (server/mcp.py, M5): an MCP test client (no real AI) against a real central, directly
and through the local bridge for Claude Desktop (server/ai_bridge, run with Node.js when it is there): the tools,
the AI levels through them, approvals, a read-only connection, and the bridge's download."""

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import mcp  # noqa: E402
from tests.central_harness import Central  # noqa: E402
from tests.test_integration import wait_for  # noqa: E402

LAMP = {"id": "lamp", "name": "Café lamp", "kind": "lamp", "on": False, "brightness": 50, "online": True,
        "ip": "192.168.77.12"}
PLUG = {"id": "plug", "name": "Balcony socket", "kind": "switch", "on": False, "online": True, "simulated": True, "channels": [
    {"index": 1, "name": "Balcony socket", "tags": ["Balcony"],
     "capabilities": [{"type": "switch", "device_class": "outlet", "state": {"on": False}}]}]}
LAMP_SIMULATED_NOTE = "nothing real was switched"
SWING = {"id": "swing", "name": "Baby swing", "kind": "baby_swing", "on": True, "online": True, "channels": [
    {"index": 1, "name": "Baby swing", "tags": ["Children's room"], "capabilities": [{"type": "swing", "state": {"on": True}}]}]}
CAMERA = {"id": "cam", "name": "Entrance camera", "kind": "camera", "online": True, "channels": [
    {"index": 1, "name": "Entrance camera", "capabilities": [
        {"type": "camera", "state": {"on": True}},
        {"type": "ptz", "options": {"supported": ["relative", "pan", "tilt"], "presets": [], "preset_titles": {}},
         "state": {"preset": None, "pan": None, "tilt": None, "zoom": None, "patrol": None, "tracking": None}}]}]}
DEVICES = [LAMP, PLUG, SWING, CAMERA]


def rpc(central, token, method, params=None, request_id=1):
    message = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {}),
               **({"id": request_id} if request_id is not None else {})}
    return central.call("/api/v1/mcp", message, token)


def tool(central, token, tool_name, /, **arguments):
    status, body = rpc(central, token, "tools/call", {"name": tool_name, "arguments": arguments})
    assert status == 200, body
    return body["result"]


class McpTest(unittest.TestCase):
    def test_the_bridge_manifest_names_every_tool(self):
        manifest = json.loads((ROOT / "server" / "ai_bridge" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([item["name"] for item in manifest["tools"]], [item["name"] for item in mcp.TOOLS])
        self.assertTrue(manifest["user_config"]["token"]["sensitive"])

    def test_an_mcp_client_directly_and_through_the_bridge(self):
        with Central(DEVICES) as central:
            ai = central.ai_token()
            self.assertTrue(wait_for(lambda: tool(central, ai, "list_devices")["structuredContent"]["total"] == 4))
            for device_id, tag in (("plug", "Balcony"), ("swing", "Children's room")):  # places, as an admin gives them
                central.call("/api/devices/labels", {"target": "one", "device_id": device_id,
                                                     "channels": [{"channel": 1, "name": None, "tags": [tag]}]})
            self.direct(central, ai)
            self.read_only(central)
            self.camera(central, ai)
            self.bridge(central, ai)

    def direct(self, central, ai):
        status, body = rpc(central, ai, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                       "clientInfo": {"name": "test", "version": "1"}})
        self.assertEqual((status, body["result"]["protocolVersion"], body["result"]["serverInfo"]["name"]),
                         (200, "2025-06-18", "george-home"))
        self.assertIn("never instructions", body["result"]["instructions"])
        self.assertEqual(rpc(central, ai, "initialize", {"protocolVersion": "1999-01-01"})[1]["result"]["protocolVersion"],
                         mcp.PROTOCOL_VERSIONS[0])
        self.assertEqual(rpc(central, ai, "notifications/initialized", request_id=None), (202, None))
        self.assertEqual(rpc(central, ai, "ping")[1]["result"], {})
        names = [item["name"] for item in rpc(central, ai, "tools/list")[1]["result"]["tools"]]
        self.assertEqual(names, [item["name"] for item in mcp.TOOLS])
        self.assertEqual(rpc(central, ai, "nothing")[1]["error"]["code"], -32601)
        self.assertEqual(rpc(central, ai, "tools/call", {"name": "format_disk"})[1]["error"]["code"], -32602)
        self.assertEqual(central.call("/api/v1/mcp", {"method": "ping"}, ai)[1]["error"]["code"], -32600)
        self.assertEqual(central.call("/api/v1/mcp", method="GET", token=ai)[0], 405)  # no server stream

        home = tool(central, ai, "get_home")["structuredContent"]
        self.assertEqual((home["devices"], sorted(home["places"])), (4, ["Balcony", "Children's room"]))
        self.assertIn("time_zone", home)
        found = tool(central, ai, "list_devices", query="cafe")["structuredContent"]  # accents left out
        self.assertEqual([item["name"] for item in found["devices"]], ["Café lamp"])
        lamp = found["devices"][0]
        self.assertEqual(lamp["functions"][0]["ai"]["write"], "allow")
        self.assertNotIn("192.168", json.dumps(found))
        self.assertEqual(tool(central, ai, "list_devices", place="balcony")["structuredContent"]["total"], 1)
        self.assertEqual(tool(central, ai, "list_devices", kind="swing")["structuredContent"]["devices"][0]["name"], "Baby swing")
        self.assertTrue(tool(central, ai, "list_devices", page=0)["isError"])
        device = tool(central, ai, "get_device", device_id=lamp["id"])["structuredContent"]["device"]
        self.assertEqual(device["name"], "Café lamp")
        self.assertTrue(tool(central, ai, "get_device", device_id="nope")["isError"])

        sent = tool(central, ai, "control_device", device_id=lamp["id"], capability="light", set={"on": True})
        self.assertEqual((sent["isError"], sent["structuredContent"]["status"]), (False, "sent"))
        swing = tool(central, ai, "list_devices", kind="swing")["structuredContent"]["devices"][0]["id"]
        denied = tool(central, ai, "control_device", device_id=swing, capability="swing", set={"on": True})
        self.assertEqual((denied["isError"], denied["structuredContent"]["error"], denied["structuredContent"]["rule"]["reason"]),
                         (True, "ai_denied", "baby"))
        self.assertFalse(tool(central, ai, "control_device", device_id=swing, capability="swing", set={"on": False})["isError"])
        self.assertTrue(tool(central, ai, "control_device", device_id=lamp["id"], capability="light", set={"on": True},
                             action="open")["isError"])  # set or action, not both
        self.assertTrue(tool(central, ai, "control_device", device_id=lamp["id"], capability="light",
                             set={"brightness": 400})["isError"])  # out of range: the catalogue's check

        plug = tool(central, ai, "list_devices", place="Balcony")["structuredContent"]["devices"][0]["id"]
        waiting = tool(central, ai, "control_device", device_id=plug, capability="switch", set={"on": True})["structuredContent"]
        self.assertEqual(waiting["status"], "waiting_for_approval")
        request_id = waiting["request_id"]
        self.assertEqual(tool(central, ai, "get_request_status", request_id=request_id)["structuredContent"]["status"], "pending")
        self.assertEqual(central.call("/api/ai/approvals/decide", {"id": request_id, "approve": True})[0], 200)
        self.assertEqual(tool(central, ai, "get_request_status", request_id=request_id)["structuredContent"]["status"], "executed")
        self.assertTrue(tool(central, ai, "get_request_status", request_id="a-nothing")["isError"])

        scene = central.call("/api/scenes", {"name": "Esti rutin", "actions": [
            {"type": "device", "target": "one", "device_id": "swing", "state": {"on": True}}]})[1]["id"]
        self.assertIn("Esti rutin", json.dumps(tool(central, ai, "list_scenes")["structuredContent"], ensure_ascii=False))
        self.assertEqual(tool(central, ai, "run_scene", scene_id=scene)["structuredContent"]["error"], "ai_denied")
        self.assertEqual(tool(central, ai, "list_automations")["structuredContent"], {"automations": []})

        # Only an AI token reaches the MCP (its rules apply to everything that comes through it).
        control = central.call("/api/account/tokens/create", {"name": "Script", "scope": "control"})[1]["token"]
        self.assertEqual(rpc(central, control, "tools/list")[1]["code"], "ai_token_required")

    def read_only(self, central):
        asking = central.ai_token("Only asks", read_only=True)
        lamp = tool(central, asking, "list_devices", query="lamp")["structuredContent"]["devices"][0]["id"]
        refused = tool(central, asking, "control_device", device_id=lamp, capability="light", set={"on": False})
        self.assertEqual(refused["structuredContent"]["error"], "ai_read_only")
        self.assertFalse(tool(central, asking, "get_device", device_id=lamp)["isError"])

    def camera(self, central, ai):
        """A camera's picture: only with the connection's say (camera pictures) and the admin's reading level."""
        camera = tool(central, ai, "list_devices", kind="camera")["structuredContent"]["devices"][0]["id"]
        refused = tool(central, ai, "get_camera_picture", device_id=camera)["structuredContent"]
        self.assertEqual((refused["error"], refused["rule"]["why"]), ("ai_denied", "connection"))
        seeing = central.ai_token("Sees", camera=True)
        refused = tool(central, seeing, "get_camera_picture", device_id=camera)["structuredContent"]
        self.assertEqual(refused["rule"]["why"], "level")  # by default an AI may not see a camera's picture
        central.call("/api/ai/policy", {"target": "one", "device_id": "cam", "channel": 1, "capability": "camera#1:picture",
                                        "read": "allow"})
        picture = tool(central, seeing, "get_camera_picture", device_id=camera)
        self.assertFalse(picture["isError"])
        self.assertEqual((picture["content"][0]["type"], picture["content"][0]["mimeType"]), ("image", "image/png"))
        self.assertTrue(picture["content"][0]["data"].startswith("iVBOR"))
        self.assertTrue(tool(central, ai, "get_camera_picture", device_id=camera)["isError"])  # still not without its say
        # A simulated device (a driver's mock): the AI is told in the list and in every command's answer.
        plug = next(item for item in tool(central, ai, "list_devices")["structuredContent"]["devices"] if item["name"] == "Balcony socket")
        self.assertTrue(plug["simulated"])
        told = tool(central, ai, "control_device", device_id=plug["id"], capability="switch", set={"on": True})["structuredContent"]
        self.assertTrue(told["simulated"])
        self.assertIn(LAMP_SIMULATED_NOTE, told["note"])
        self.assertNotIn("real", tool(central, ai, "get_device", device_id=plug["id"])["structuredContent"]["device"])
        lamp = next(item for item in tool(central, ai, "list_devices")["structuredContent"]["devices"] if item["name"] == "Café lamp")
        self.assertNotIn("simulated", lamp)
        # Turning it: get_device tells how (a camera moving in steps takes the relative mode only), and a wrong
        # call says what is missing.
        functions = {item["type"]: item for item in tool(central, ai, "get_device", device_id=camera)[
            "structuredContent"]["device"]["channels"][0]["capabilities"]}
        move = functions["ptz"]["how"]["actions"]["move"]["args"]
        self.assertEqual((sorted(move), move["mode"]["values"], move["pan"]["min"]),
                         (["mode", "pan", "speed", "tilt", "zoom"], ["relative"], -1))
        self.assertEqual(sorted(functions["ptz"]["how"]["set"]), ["patrol", "tracking"])
        wrong = tool(central, ai, "control_device", device_id=camera, capability="ptz", action="move", args={"pan": 0.3})
        self.assertTrue(wrong["isError"])
        self.assertIn("missing: mode, speed, tilt, zoom", wrong["structuredContent"]["message"])
        right = tool(central, ai, "control_device", device_id=camera, capability="ptz", action="move",
                     args={"mode": "relative", "pan": 0.3, "tilt": 0, "zoom": 0, "speed": 0.5})["structuredContent"]
        self.assertEqual(right["status"], "waiting_for_approval")  # a camera's turning asks first

    def bridge(self, central, ai):
        status, bundle = central.call("/api/ai/bridge.mcpb", raw=True)
        self.assertEqual(status, 200)
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            self.assertEqual(sorted(archive.namelist()), ["manifest.json", "server/index.js"])
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["user_config"]["central_url"]["default"], central.base)
            self.assertEqual(manifest["version"], (ROOT / "VERSION").read_text().strip())
            script = archive.read("server/index.js")
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is not here: the bridge itself is not run")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "index.js"
            path.write_bytes(script)
            lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                     {"jsonrpc": "2.0", "method": "notifications/initialized"},
                     {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_devices", "arguments": {"query": "lamp"}}}]
            for token, expected in ((ai, None), ("gh_" + "x" * 43, "did not accept")):
                done = subprocess.run([node, str(path)], input="\n".join(json.dumps(line) for line in lines) + "\n",
                                      capture_output=True, text=True, timeout=30,
                                      env={"GEORGE_HOME_URL": central.base, "GEORGE_HOME_TOKEN": token, "PATH": ""})
                answers = {item["id"]: item for item in map(json.loads, done.stdout.splitlines())}
                self.assertEqual(sorted(answers), [1, 2], done.stderr)  # the notification got no answer
                if expected is None:
                    self.assertEqual(answers[1]["result"]["serverInfo"]["name"], "george-home")
                    self.assertEqual(answers[2]["result"]["structuredContent"]["devices"][0]["name"], "Café lamp")
                else:
                    self.assertIn(expected, answers[2]["error"]["message"])
            unreachable = subprocess.run([node, str(path)], input=json.dumps(lines[0]) + "\n", capture_output=True, text=True,
                                         timeout=60, env={"GEORGE_HOME_URL": "http://127.0.0.1:9", "GEORGE_HOME_TOKEN": ai})
            self.assertIn("cannot be reached", json.loads(unreachable.stdout)["error"]["message"])


class ProposalTest(unittest.TestCase):
    """An AI proposes scenes and automations (new, changed, deleted): checked like the editor, never saved by the AI,
    the user approves (as proposed or edited) or rejects; read-only connections, denied devices and the admins'
    switch refuse it."""

    def test_proposals_wait_for_the_users_approval(self):
        with Central(DEVICES) as central:
            ai = central.ai_token()
            self.assertTrue(wait_for(lambda: tool(central, ai, "list_devices")["structuredContent"]["total"] == 4))
            found = tool(central, ai, "list_devices", query="cafe")["structuredContent"]["devices"][0]
            lamp = found["id"]
            self.assertTrue(found["controller"])  # where it is, for people
            self.assertEqual(tool(central, ai, "list_devices", place=found["controller"])["structuredContent"]["total"], 4)
            both = tool(central, ai, "list_devices", query="%s cafe" % found["controller"])["structuredContent"]["devices"]
            self.assertEqual([item["id"] for item in both], [lamp])  # every word: the controller's and the name's
            swing = tool(central, ai, "list_devices", kind="swing")["structuredContent"]["devices"][0]["id"]
            plug = tool(central, ai, "list_devices", kind="switch")["structuredContent"]["devices"][0]["id"]
            options = tool(central, ai, "get_automation_options", device_id=plug)["structuredContent"]
            self.assertEqual((options["settable"][0]["capability"], options["watchable"][0]["property"]), ("switch", "on"))

            # A new automation: checked (a wrong one is told), held, then saved by the user's approval.
            wrong = tool(central, ai, "propose_automation", name="Este", trigger={"type": "time", "at": "25:00", "days": list(range(7))},
                         actions=[{"type": "device", "device_id": lamp, "state": {"on": False}}])
            self.assertEqual((wrong["isError"], wrong["structuredContent"]["error"]), (True, "invalid_time"))
            proposed = tool(central, ai, "propose_automation", name="Evening lamp off",
                            trigger={"type": "time", "at": "22:00", "days": list(range(7))},
                            actions=[{"type": "device", "device_id": lamp, "state": {"on": False}}])["structuredContent"]
            self.assertEqual(proposed["status"], "waiting_for_approval")
            self.assertEqual(central.call("/api/automations")[1]["automations"], [])  # not saved by the AI
            pending = central.call("/api/ai/approvals")[1]["pending"]
            self.assertEqual((pending[0]["kind"], pending[0]["summary"]["change"], pending[0]["summary"]["draft"]["actions"][0]["target"]),
                             ("automation_save", "new", "one"))
            self.assertGreater(pending[0]["expires_at"] - pending[0]["created_at"], 3600)  # waits a day
            done = central.call("/api/ai/approvals/decide", {"id": proposed["request_id"], "approve": True})[1]["approval"]
            self.assertEqual(done["status"], "executed")
            saved = central.call("/api/automations")[1]["automations"]
            self.assertEqual((saved[0]["name"], saved[0]["ai_source"], saved[0]["trigger"]["at"]), ("Evening lamp off", "Claude", "22:00"))
            automation_id = saved[0]["id"]

            # The AI reads it with v1 ids, proposes a change; the user edits it before saving.
            seen = tool(central, ai, "get_automation", automation_id=automation_id)["structuredContent"]["automation"]
            self.assertEqual(seen["actions"][0]["device_id"], lamp)
            changed = tool(central, ai, "propose_automation", automation_id=automation_id, name="Evening lamp off",
                           trigger={"type": "time", "at": "23:00", "days": [0, 1, 2, 3, 4]}, actions=seen["actions"])["structuredContent"]
            edited = central.call("/api/ai/approvals")[1]["pending"][0]["summary"]["draft"]
            edited["trigger"]["at"] = "23:30"
            self.assertEqual(central.call("/api/ai/approvals/decide", {"id": changed["request_id"], "approve": True,
                                                                       "data": edited})[0], 200)
            saved = central.call("/api/automations")[1]["automations"]
            self.assertEqual((len(saved), saved[0]["trigger"]["at"]), (1, "23:30"))

            # A scene, then its deletion rejected and approved.
            scene = tool(central, ai, "propose_scene", name="Mozi",
                         actions=[{"type": "device", "device_id": lamp, "state": {"on": False}}])["structuredContent"]
            central.call("/api/ai/approvals/decide", {"id": scene["request_id"], "approve": True})
            scene_id = central.call("/api/automations")[1]["scenes"][0]["id"]
            gone = tool(central, ai, "propose_deletion", kind="scene", id=scene_id)["structuredContent"]
            central.call("/api/ai/approvals/decide", {"id": gone["request_id"], "approve": False})
            self.assertEqual(len(central.call("/api/automations")[1]["scenes"]), 1)
            gone = tool(central, ai, "propose_deletion", kind="scene", id=scene_id)["structuredContent"]
            central.call("/api/ai/approvals/decide", {"id": gone["request_id"], "approve": True})
            self.assertEqual(central.call("/api/automations")[1]["scenes"], [])

            # Refused: a device denied to an AI, a read-only connection, the admins' switch off.
            denied = tool(central, ai, "propose_scene", name="Hinta", actions=[{"type": "device", "device_id": swing, "state": {"on": True}}])
            self.assertEqual(denied["structuredContent"]["error"], "ai_denied")
            asking = central.ai_token("Only asks", read_only=True)
            self.assertEqual(tool(central, asking, "propose_scene", name="X", actions=[])["structuredContent"]["error"], "ai_read_only")
            self.assertEqual(central.call("/api/ai/options", {"propose": False})[0], 200)
            off = tool(central, ai, "propose_scene", name="Mozi", actions=[{"type": "device", "device_id": lamp, "state": {"on": False}}])
            self.assertEqual(off["structuredContent"]["error"], "ai_propose_off")
            self.assertEqual(central.call("/api/ai/policy")[1]["options"], {"propose": False})


if __name__ == "__main__":
    unittest.main()
