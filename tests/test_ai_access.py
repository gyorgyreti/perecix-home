"""A simulated AI client against a real central (M4): every denied and confirm-level way it could take is refused
or held for approval by the central itself — commands, scenes, the assistant, a camera's picture, a group by tag —
with an AI token; the user approves in Perecix Home with their own sign-in; the limits and the emergency stop hold;
no record field (address, key) leaves the central. No real AI, microphone or internet."""

import hashlib
import http.cookiejar
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.test_integration import central_up, port, wait_for, ws_base_of  # noqa: E402

LAMP = {"id": "lamp", "name": "Lamp", "kind": "lamp", "on": False, "brightness": 50, "online": True,
        "ip": "192.168.77.12", "key": "very-secret-local-key", "mac": "aa:bb:cc:dd:ee:ff"}
PLUG = {"id": "plug", "name": "Balcony socket", "kind": "switch", "on": False, "online": True, "channels": [
    {"index": 1, "name": "Balcony socket", "capabilities": [{"type": "switch", "device_class": "outlet", "state": {"on": False}}]}]}
SWING = {"id": "swing", "name": "Baby swing", "kind": "baby_swing", "on": True, "online": True, "channels": [
    {"index": 1, "name": "Baby swing", "capabilities": [{"type": "swing", "state": {"on": True, "stream": "rtsp://10.0.0.9/x"}}]}]}
CAMERA = {"id": "cam", "name": "Kamera", "kind": "camera", "online": True, "channels": [
    {"index": 1, "name": "Kamera", "capabilities": [{"type": "camera", "state": {"on": True}}]}]}


class AiAccessTest(unittest.TestCase):
    def test_a_simulated_ai_client(self):
        cookies = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
        with tempfile.TemporaryDirectory() as temp:
            ports = set()
            while len(ports) < 3:
                ports.add(port())
            central_port, cloud_port, ws_port = ports
            base = "http://127.0.0.1:%s" % central_port
            config = {"central_port": central_port, "central_url": base, "cloud_port": cloud_port,
                      "cloud_url": "http://127.0.0.1:%s" % cloud_port, "websocket_port": ws_port, "edge_ids": ["one"],
                      "cloud_delay_seconds": 0.01, "cloud_fail_commands": False, "username": "dev",
                      "secrets_file": "secrets.json", "database_file": "state.sqlite3"}
            salt = bytes.fromhex("0123456789abcdef0123456789abcdef")
            (Path(temp) / "secrets.json").write_text(json.dumps({
                "password_salt": salt.hex(), "edge_tokens": {"one": "token-one"},
                "password_hash": hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 600000).hex()}), encoding="utf-8")
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            central = subprocess.Popen([sys.executable, str(ROOT / "central.py"), "--config", str(config_path)],
                                       cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            def call(path, data=None, token=None):
                """(status, body); with a token only (as an AI), else with the user's session."""
                body = None if data is None else json.dumps(data).encode()
                headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})}
                request = urllib.request.Request(base + path, data=body, headers=headers)
                try:
                    with (urllib.request.urlopen if token else opener.open)(request, timeout=6) as response:
                        return response.status, json.load(response)
                except urllib.error.HTTPError as error:
                    raw = error.read() or b"{}"
                    try:
                        return error.code, json.loads(raw)
                    except ValueError:
                        return error.code, {"raw": raw.decode("utf-8", "replace")}

            try:
                wait_for(lambda: central_up(base))
                self.assertEqual(call("/api/login", {"email": "dev@george-home.local", "password": "test-password"})[0], 200)
                with connect(ws_base_of(ws_port) + "/edge?id=one", additional_headers={"Authorization": "Bearer token-one"},
                             proxy=None) as controller:
                    controller.send(json.dumps({"type": "heartbeat", "devices": [LAMP, PLUG, SWING, CAMERA], "results": [],
                                                "epoch": 0}))
                    self.assertEqual(json.loads(controller.recv(timeout=5))["type"], "ack")
                    stop = threading.Event()

                    def answer_commands():
                        """The controller's side: each command done (as a real one confirms it)."""
                        while not stop.is_set():
                            try:
                                message = json.loads(controller.recv(timeout=0.5))
                            except TimeoutError:
                                continue
                            except Exception:
                                return
                            if message.get("type") == "command":
                                controller.send(json.dumps({"type": "heartbeat", "devices": [LAMP, PLUG, SWING, CAMERA],
                                                            "results": [{"id": message["command"]["id"], "ok": True}],
                                                            "epoch": 0}))
                    worker = threading.Thread(target=answer_commands, daemon=True)
                    worker.start()
                    try:
                        self.run_checks(call)
                    finally:
                        stop.set()
                        worker.join(timeout=2)
            finally:
                if central.poll() is None:
                    central.terminate()
                central.wait(timeout=5)

    def run_checks(self, call):
        # An AI token: no extra check beyond the sign-in (the wizard warns instead); it expires.
        status, made = call("/api/account/tokens/create", {"name": "Claude", "scope": "ai", "days": 30})
        self.assertEqual(status, 200)
        ai = made["token"]
        self.assertGreater(made["record"]["expires_at"], time.time() + 29 * 86400)
        control = call("/api/account/tokens/create", {"name": "Script", "scope": "control"})[1]["token"]

        # What it sees: each function's level; no address, key or stream; no camera, swing state beyond the catalogue.
        self.assertTrue(wait_for(lambda: len(call("/api/v1/devices", token=ai)[1].get("devices") or []) == 4))
        status, listed = call("/api/v1/devices", token=ai)
        text = json.dumps(listed)
        for secret_value in ("192.168.77.12", "very-secret-local-key", "aa:bb:cc", "rtsp://"):
            self.assertNotIn(secret_value, text)
        by_id = {device["id"]: device for device in listed["devices"]}
        swing = by_id["one--swing"]["channels"][0]["capabilities"][0]
        self.assertEqual((swing["ai"]["write"], swing["ai"]["off"], swing["state"]), ("deny", "allow", {"on": True}))
        camera = by_id["one--cam"]["channels"][0]["capabilities"][0]
        self.assertEqual((camera["ai"]["read"], camera["ai"]["picture"], camera["state"]), ("allow", "deny", {"on": True}))
        self.assertIn("on", call("/api/v1/devices", token=control)[1]["devices"][3]["channels"][0]["capabilities"][0]["state"])

        on = {"set": {"on": True}}
        # Allowed: a lamp.
        self.assertIn(call("/api/v1/devices/one--lamp/1/light", on, ai)[0], (200, 202))
        # Denied: rocking the baby, with the rule and the device's page; stopping it is allowed.
        status, body = call("/api/v1/devices/one--swing/1/swing", on, ai)
        self.assertEqual((status, body["code"], body["rule"]["reason"], body["link"]),
                         (403, "ai_denied", "baby", {"controller": "one", "device_id": "swing"}))
        self.assertIn(call("/api/v1/devices/one--swing/1/swing", {"set": {"on": False}}, ai)[0], (200, 202))
        # The same with a plain control token: no AI rule (an outside script, as before).
        self.assertIn(call("/api/v1/devices/one--swing/1/swing", on, control)[0], (200, 202, 409))
        # Confirm: a general output waits for the user's approval; the AI cannot approve it.
        status, body = call("/api/v1/devices/one--plug/1/switch", on, ai)
        self.assertEqual((status, body["code"]), (202, "ai_pending"))
        approval = body["approval"]
        self.assertEqual(approval["summary"]["device"], "Balcony socket")
        self.assertEqual(call("/api/ai/approvals/decide", {"id": approval["id"], "approve": True}, ai)[0], 401)
        status, waiting = call("/api/ai/approvals")
        self.assertEqual([item["id"] for item in waiting["pending"]], [approval["id"]])
        self.assertEqual(call("/api/state")[1]["ai"]["approvals"][0]["id"], approval["id"])  # on the approval card
        status, decided = call("/api/ai/approvals/decide", {"id": approval["id"], "approve": True})
        self.assertEqual((status, decided["approval"]["status"]), (200, "executed"))
        self.assertEqual(call("/api/ai/approvals/decide", {"id": approval["id"], "approve": True})[0], 404)  # once
        # At most a few waiting at once (approval fatigue).
        held = [call("/api/v1/devices/one--plug/1/switch", {"set": {"on": index % 2 == 0}}, ai) for index in range(4)]
        self.assertEqual([status for status, _ in held], [202, 202, 202, 429])
        self.assertEqual(held[-1][1]["code"], "ai_too_many_pending")
        for item in call("/api/ai/approvals")[1]["pending"]:
            call("/api/ai/approvals/decide", {"id": item["id"], "approve": False})
        self.assertEqual(call("/api/ai/approvals")[1]["pending"], [])

        # The admin's word: the plug has a lamp on it (allowed); the lamp denied; a protected one never allowed.
        self.assertEqual(call("/api/ai/policy", {"target": "one", "device_id": "plug", "channel": 1, "capability": None,
                                                 "plugged": "light"})[0], 200)
        self.assertIn(call("/api/v1/devices/one--plug/1/switch", on, ai)[0], (200, 202, 409))
        call("/api/ai/policy", {"target": "one", "device_id": "lamp", "channel": 1, "capability": "light#1", "write": "deny"})
        self.assertEqual(call("/api/v1/devices/one--lamp/1/light", on, ai)[1]["code"], "ai_denied")
        overview = call("/api/ai/policy")[1]["devices"]
        plug = next(item for item in overview if item["device_id"] == "plug")["channels"][0]["functions"][0]
        self.assertEqual((plug["write"], plug["source"], plug["plugged"]), ("allow", "plugged", "light"))
        self.assertEqual(call("/api/ai/policy", {"target": "one", "device_id": "swing", "channel": 1, "capability": "swing#1",
                                                 "write": "maybe"})[0], 400)
        call("/api/ai/policy", {"target": "one", "device_id": "lamp", "channel": 1, "capability": "light#1", "write": "default"})

        # A camera's picture: not for an AI by default.
        self.assertEqual(call("/api/v1/devices/one--cam/1/camera/snapshot", token=ai)[1]["code"], "ai_denied")
        # A group by tag: an AI switches device by device (each checked), not with one tag command.
        status, body = call("/api/v1/tags/Nappali", {"on": False}, ai)
        self.assertEqual(body["results"][0]["error"], "ai_use_devices")

        # Scenes: the strictest step decides.
        def scene(name, actions):
            return call("/api/scenes", {"name": name, "actions": actions})[1]["id"]
        evening = scene("Evening routine", [{"type": "device", "target": "one", "device_id": "lamp", "state": {"on": True}},
                                       {"type": "device", "target": "one", "device_id": "swing", "state": {"on": True}}])
        lights = scene("Light", [{"type": "device", "target": "one", "device_id": "lamp", "state": {"on": True}}])
        self.assertEqual(call("/api/v1/scenes/%s/run" % evening, {}, ai)[1]["code"], "ai_denied")
        self.assertEqual(call("/api/v1/scenes/%s/run" % lights, {}, ai)[0], 200)
        self.assertEqual(call("/api/v1/scenes", token=ai)[0], 200)

        # The assistant with an AI token: the same levels, in words.
        answer = call("/api/v1/assist", {"text": "turn on the baby swing", "language": "en"}, ai)[1]
        self.assertIn("an AI may not do this", answer["text"])

        # The web UI's own endpoints never take a token: an AI cannot change its levels or stop.
        for path in ("/api/ai/policy", "/api/ai/stop", "/api/account/tokens/create"):
            self.assertEqual(call(path, {"on": False}, ai)[0], 401)

        # The emergency stop: every AI command refused at once; then on again.
        self.assertEqual(call("/api/ai/stop", {"on": True})[1]["stopped"], "mine")
        self.assertEqual(call("/api/v1/devices/one--lamp/1/light", on, ai)[1]["code"], "ai_stopped")
        call("/api/ai/stop", {"on": False})
        self.assertNotEqual(call("/api/v1/devices/one--lamp/1/light", on, ai)[1].get("code"), "ai_stopped")

        # The limit: too many commands to one device in a minute.
        codes = [call("/api/v1/devices/one--swing/1/swing", {"set": {"on": False}}, ai)[1].get("code") for _ in range(12)]
        self.assertIn("ai_rate_limited", codes)

        # Everything an AI did is in the event log (kind "ai").
        logged = call("/api/admin/events?kind=ai")[1]["events"]
        actions = {item["action"] for item in logged}
        self.assertTrue({"denied", "pending", "approved", "rejected", "sent", "policy", "stop", "rate_limited"} <= actions, actions)


if __name__ == "__main__":
    unittest.main()
