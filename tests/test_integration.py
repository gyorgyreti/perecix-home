import hashlib
import http.cookiejar
import json
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent.parent
cookies = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def http(url, data=None, headers=None):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers=headers or {"Content-Type": "application/json"})
    with opener.open(req, timeout=4) as response:
        return json.load(response)


def ws_base_of(ws_port):
    return "ws://127.0.0.1:%s" % ws_port


def live_state(message, previous):
    """What the browser does with a message of the live stream: the first is the whole state, the later
    ones only what changed (replaced top-level parts, replaced controllers by id, removed parts)."""
    if "$patch" not in message:
        return message
    state = {**previous, **message["$patch"]}
    changed = {edge["id"]: edge for edge in message.get("$edges", [])}
    state["edges"] = [changed.get(edge["id"], edge) for edge in state["edges"]]
    for key in message.get("$removed", []):
        state.pop(key, None)
    return state


def wait_for(predicate, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(0.1)
    raise AssertionError("Timed out waiting for expected state")


def central_up(base):
    """The central answers at `base`: its web UI (200), or 503 where the UI is not built (the unit-test CI job builds
    none): either way it runs."""
    try:
        return urllib.request.urlopen(base + "/", timeout=4).status == 200
    except urllib.error.HTTPError as error:
        return error.code == 503


class IntegrationTest(unittest.TestCase):
    def test_triones_colour_command_is_not_treated_as_a_tv_action(self):
        processes = []
        with tempfile.TemporaryDirectory() as temp:
            ports = set()
            while len(ports) < 3:
                ports.add(port())
            central_port, cloud_port, ws_port = ports
            base = "http://127.0.0.1:%s" % central_port
            ws_base = "ws://127.0.0.1:%s" % ws_port
            config = {
                "central_port": central_port, "central_url": base,
                "cloud_port": cloud_port, "cloud_url": "http://127.0.0.1:%s" % cloud_port,
                "websocket_port": ws_port, "edge_ids": ["one"], "cloud_delay_seconds": 0.01,
                "cloud_fail_commands": False, "username": "dev", "secrets_file": "secrets.json",
                "database_file": "state.sqlite3",
            }
            salt = bytes.fromhex("0123456789abcdef0123456789abcdef")
            credentials = {
                "password_salt": salt.hex(),
                "password_hash": hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 600000).hex(),
                "edge_tokens": {"one": "token-one"},
            }
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            (Path(temp) / "secrets.json").write_text(json.dumps(credentials), encoding="utf-8")
            central = subprocess.Popen([sys.executable, str(ROOT / "central.py"), "--config", str(config_path)],
                                       cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            processes.append(central)
            try:
                wait_for(lambda: central_up(base))
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                led = {"id": "led", "name": "LED-szalag", "kind": "lamp", "driver": "triones",
                       "on": False, "color": "#ffffff", "online": True, "real": True, "protected": False,
                       "waiting": False, "problem": None, "meter": None}
                with connect(ws_base + "/edge?id=one", additional_headers={"Authorization": "Bearer token-one"},
                             proxy=None) as controller:
                    controller.send(json.dumps({"type": "heartbeat", "devices": [led], "results": [], "epoch": 0}))
                    self.assertEqual(json.loads(controller.recv(timeout=5))["type"], "ack")
                    visible = lambda: next((device for edge in http(base + "/api/state")["edges"]
                                            for device in edge["devices"] if device["id"] == "led"), None)
                    wait_for(visible)
                    command = http(base + "/api/command", {
                        "target": "one", "device_id": "led", "action": "color", "params": {"rgb": "#ff8800"},
                    })
                    self.assertEqual(command["status"], "queued")
                    self.assertEqual(command["action"], "color")
            finally:
                if central.poll() is None:
                    central.terminate()
                central.wait(timeout=5)

    def test_personal_api_tokens_on_the_public_api(self):
        """A token made by a signed-in user reads (and, with "control", commands) /api/v1, nothing else."""
        processes = []
        with tempfile.TemporaryDirectory() as temp:
            ports = set()
            while len(ports) < 3:
                ports.add(port())
            central_port, cloud_port, ws_port = ports
            base = "http://127.0.0.1:%s" % central_port
            config = {
                "central_port": central_port, "central_url": base,
                "cloud_port": cloud_port, "cloud_url": "http://127.0.0.1:%s" % cloud_port,
                "websocket_port": ws_port, "edge_ids": ["one"], "cloud_delay_seconds": 0.01,
                "cloud_fail_commands": False, "username": "dev", "secrets_file": "secrets.json",
                "database_file": "state.sqlite3",
            }
            salt = bytes.fromhex("0123456789abcdef0123456789abcdef")
            credentials = {
                "password_salt": salt.hex(),
                "password_hash": hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 600000).hex(),
                "edge_tokens": {"one": "token-one"},
            }
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            (Path(temp) / "secrets.json").write_text(json.dumps(credentials), encoding="utf-8")
            central = subprocess.Popen([sys.executable, str(ROOT / "central.py"), "--config", str(config_path)],
                                       cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            processes.append(central)

            def bare(path, token, data=None):
                """A request with the token only (no session cookie), as an outside app sends it."""
                body = None if data is None else json.dumps(data).encode()
                req = urllib.request.Request(base + path, data=body, headers={
                    "Authorization": "Bearer " + token, "Content-Type": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=4) as response:
                        return response.status, json.load(response)
                except urllib.error.HTTPError as error:
                    return error.code, json.loads(error.read() or b"{}")

            try:
                wait_for(lambda: central_up(base))
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                lamp = {"id": "lamp", "name": "Lamp", "kind": "lamp", "on": False, "brightness": 50, "online": True}
                with connect(ws_base_of(ws_port) + "/edge?id=one", additional_headers={"Authorization": "Bearer token-one"},
                             proxy=None) as controller:
                    kitchen = {"id": "lamp2", "name": "Kitchen lamp", "kind": "lamp", "on": False, "brightness": 50,
                               "online": True}
                    controller.send(json.dumps({"type": "heartbeat", "devices": [lamp, kitchen], "results": [], "epoch": 0}))
                    self.assertEqual(json.loads(controller.recv(timeout=5))["type"], "ack")
                    reader = http(base + "/api/account/tokens/create", {"name": "Telefon", "scope": "read"})
                    writer = http(base + "/api/account/tokens/create", {"name": "Script", "scope": "control"})
                    self.assertTrue(reader["token"].startswith("gh_"))
                    listed = http(base + "/api/account/tokens")["tokens"]
                    self.assertEqual([item["name"] for item in listed], ["Telefon", "Script"])
                    self.assertNotIn(reader["token"], json.dumps(listed))  # shown only once, at creation
                    wait_for(lambda: bare("/api/v1/devices", reader["token"])[1].get("devices"))
                    status, body = bare("/api/v1/devices", reader["token"])
                    self.assertEqual((status, body["devices"][0]["id"]), (200, "one--lamp"))
                    command = {"set": {"brightness": 70}}
                    self.assertEqual(bare("/api/v1/devices/one--lamp/1/light", reader["token"], command)[0], 403)
                    self.assertIn(bare("/api/v1/devices/one--lamp/1/light", writer["token"], command)[0], (200, 202))
                    # The assistant: a read token may ask, not switch; a control token switches like a command.
                    ask = {"text": "turn on the kitchen lamp", "language": "en"}
                    status, answer = bare("/api/v1/assist", reader["token"], ask)
                    self.assertEqual((status, answer["intent"], answer["results"]), (200, "TurnOn", []))
                    status, answer = bare("/api/v1/assist", writer["token"], ask)
                    self.assertEqual((status, answer["intent"]), (200, "TurnOn"))
                    self.assertEqual([(item["device_id"], item["ok"]) for item in answer["results"]], [("lamp2", True)])
                    self.assertEqual(bare("/api/v1/assist", writer["token"], {"text": ""})[0], 400)
                    self.assertEqual(bare("/api/state", writer["token"])[0], 401)  # the web UI's own API: no
                    self.assertEqual(bare("/api/account/tokens/create", writer["token"], {"name": "x", "scope": "read"})[0], 401)
                    self.assertEqual(bare("/api/v1/devices", "gh_not-a-token")[0], 401)
                    http(base + "/api/account/tokens/revoke", {"id": reader["record"]["id"]})
                    self.assertEqual(bare("/api/v1/devices", reader["token"])[0], 401)
            finally:
                if central.poll() is None:
                    central.terminate()
                central.wait(timeout=5)

    def test_screens_over_http(self):
        """A user's Screens through the central's API: tiles of their devices, a background picture of their own."""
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
            credentials = {"password_salt": salt.hex(), "edge_tokens": {"one": "token-one"},
                           "password_hash": hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 600000).hex()}
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            (Path(temp) / "secrets.json").write_text(json.dumps(credentials), encoding="utf-8")
            central = subprocess.Popen([sys.executable, str(ROOT / "central.py"), "--config", str(config_path)],
                                       cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            def call(path, data=None, content_type="application/json", session=True):
                body = data if isinstance(data, bytes) else None if data is None else json.dumps(data).encode()
                req = urllib.request.Request(base + path, data=body, headers={"Content-Type": content_type})
                try:
                    with (opener if session else urllib.request.build_opener()).open(req, timeout=4) as response:
                        raw = response.read()
                        return response.status, raw if not response.headers.get_content_type().endswith("json") else json.loads(raw)
                except urllib.error.HTTPError as error:
                    return error.code, json.loads(error.read() or b"{}")

            try:
                wait_for(lambda: central_up(base))
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                lamp = {"id": "lamp", "name": "Lamp", "kind": "lamp", "on": False, "brightness": 50, "online": True}
                with connect(ws_base_of(ws_port) + "/edge?id=one", additional_headers={"Authorization": "Bearer token-one"},
                             proxy=None) as controller:
                    controller.send(json.dumps({"type": "heartbeat", "devices": [lamp], "results": [], "epoch": 0}))
                    self.assertEqual(json.loads(controller.recv(timeout=5))["type"], "ack")
                    status, created = call("/api/screens", {"name": "Kitchen", "type": "tablet_landscape"})
                    self.assertEqual(status, 200)
                    screen = created["id"]
                    tile = {"target": "one", "device_id": "lamp", "col": 0, "row": 0, "size": "large"}
                    self.assertEqual(call("/api/screens/tiles", {"id": screen, "tiles": [tile]})[0], 200)
                    self.assertEqual(call("/api/screens/tiles", {"id": screen, "tiles": [dict(tile, device_id="nope")]})[0], 403)
                    status, listed = call("/api/screens")
                    self.assertEqual(listed["screens"][0]["tiles"][0]["allowed"], True)
                    self.assertEqual(listed["types"]["tablet_landscape"]["cols"], 6)
                    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200
                    status, uploaded = call("/api/screens/background?id=" + screen, png, "image/png")
                    self.assertEqual(status, 200)
                    image = uploaded["background"].split(":", 1)[1]
                    self.assertEqual(call("/api/screens/update", {"id": screen, "background": uploaded["background"]})[0], 200)
                    self.assertEqual(call("/api/screens/image/" + image), (200, png))
                    self.assertEqual(call("/api/screens/image/" + image, session=False)[0], 401, "only with its owner's session")
                    self.assertEqual(call("/api/screens/background?id=" + screen, b"<svg/>", "image/svg+xml")[0], 415)
                    self.assertEqual(call("/api/screens/background?id=s-000000000000", png, "image/png")[0], 404)
                    self.assertEqual(call("/api/screens/delete", {"id": screen})[0], 200)
                    self.assertEqual(call("/api/screens")[1]["screens"], [])
                    self.assertEqual(call("/api/screens/image/" + image)[0], 404, "the picture went with its screen")
            finally:
                if central.poll() is None:
                    central.terminate()
                central.wait(timeout=5)

    def test_a_home_assistants_scenes_and_automations_over_http(self):
        """Its backup is read, then its rules are asked for, twice: the running central keeps each once, and answers after."""
        from test_ha_import import backup, registries
        with tempfile.TemporaryDirectory() as temp:
            ports = set()
            while len(ports) < 3:
                ports.add(port())
            central_port, cloud_port, ws_port = ports
            base = "http://127.0.0.1:%s" % central_port
            config = {"central_port": central_port, "central_url": base, "cloud_port": cloud_port,
                      "cloud_url": "http://127.0.0.1:%s" % cloud_port, "websocket_port": ws_port, "edge_ids": ["one"],
                      "username": "dev", "secrets_file": "secrets.json", "database_file": "state.sqlite3"}
            salt = bytes.fromhex("0123456789abcdef0123456789abcdef")
            credentials = {"password_salt": salt.hex(), "edge_tokens": {"one": "token-one"},
                           "password_hash": hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 600000).hex()}
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            (Path(temp) / "secrets.json").write_text(json.dumps(credentials), encoding="utf-8")
            central = subprocess.Popen([sys.executable, str(ROOT / "central.py"), "--config", str(config_path)],
                                       cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            note = {"action": "persistent_notification.create", "data": {"message": "Look"}}
            rules = [{"id": "1", "alias": "Morning", "triggers": [{"trigger": "time", "at": "07:30:00"}], "actions": [note]},
                     {"id": "2", "alias": "Lamp", "triggers": [{"trigger": "time", "at": "07:30:00"}],
                      "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.x"}}]}]
            try:
                wait_for(lambda: central_up(base))
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                sent = urllib.request.Request(base + "/api/home-import", data=backup({**registries(), "core.entity_registry": {"entities": []}}, rules={"automations.yaml": json.dumps(rules)}),
                                              headers={"Content-Type": "application/x-tar"})
                with opener.open(sent, timeout=4) as response:
                    home = json.load(response)
                self.assertEqual([item["name"] for item in home["rules"]["moves"]], ["Morning"])
                told = [http(base + "/api/home-import/rules", {"id": home["id"]}) for _ in range(2)]
                self.assertEqual(([item["name"] for item in told[0]["moved"]], [item["reason"] for item in told[0]["left"]]), (["Morning"], ["device"]))
                self.assertEqual(told[0], told[1])
                self.assertEqual([item["name"] for item in http(base + "/api/automations")["automations"]], ["Morning"])
            finally:
                if central.poll() is None:
                    central.terminate()
                central.wait(timeout=5)

    def test_setup_creates_separate_tokens_without_overwriting(self):
        with tempfile.TemporaryDirectory() as temp:
            config = {"username": "dev", "secrets_file": "secrets.json", "edge_ids": ["one", "two"]}
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            script = ("import getpass, runpy, sys; "
                      "getpass.getpass = lambda prompt: 'test-password'; "
                      "sys.argv = ['setup_dev', '--config', sys.argv[1]]; "
                      "runpy.run_module('tools.setup_dev', run_name='__main__')")
            args = [sys.executable, "-c", script, str(config_path)]
            created = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(created.returncode, 0, created.stderr)
            secrets_path = Path(temp) / "secrets.json"
            credentials = json.loads(secrets_path.read_text(encoding="utf-8"))
            self.assertNotEqual(credentials["edge_tokens"]["one"], credentials["edge_tokens"]["two"])
            self.assertNotIn("test-password", secrets_path.read_text(encoding="utf-8"))
            salt = bytes.fromhex(credentials["password_salt"])
            self.assertEqual(credentials["password_hash"], hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 600000).hex())
            repeated = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(repeated.returncode, 0)
            self.assertEqual(json.loads(secrets_path.read_text(encoding="utf-8")), credentials)

    def test_builtin_display_names_preserve_ids_and_saved_data(self):
        with tempfile.TemporaryDirectory() as temp:
            ports = set()
            while len(ports) < 2:
                ports.add(port())
            central_port, ws_port = ports
            base = "http://127.0.0.1:%s" % central_port
            config = {
                "central_port": central_port, "central_url": base, "websocket_port": ws_port,
                "edge_ids": ["edge-home", "edge-holiday-home"], "username": "dev",
                "secrets_file": "secrets.json", "database_file": "state.sqlite3",
            }
            salt = bytes.fromhex("0123456789abcdef0123456789abcdef")
            credentials = {
                "password_salt": salt.hex(),
                "password_hash": hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 600000).hex(),
                "edge_tokens": {"edge-home": "token-home", "edge-holiday-home": "token-holiday-home"},
            }
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            (Path(temp) / "secrets.json").write_text(json.dumps(credentials), encoding="utf-8")
            db_path = Path(temp) / "state.sqlite3"
            database = sqlite3.connect(db_path)
            with database:
                database.execute("CREATE TABLE edges (id TEXT PRIMARY KEY, seen REAL NOT NULL, devices TEXT NOT NULL)")
                database.execute("INSERT INTO edges VALUES (?, 0, '[]')", ("edge-home",))
                database.execute("INSERT INTO edges VALUES (?, 0, '[]')", ("sim-custom",))
                # What a central of 0.35 kept of the mock cloud: gone at the next start.
                database.execute("INSERT INTO edges VALUES ('cloud', 0, '[{\"id\": \"cloud-lamp\"}]')")
                database.execute("CREATE TABLE controller_names (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
                database.executemany("INSERT INTO controller_names VALUES (?, ?)",
                                     [("edge-home", "Earlier home"), ("edge-holiday-home", "Earlier cottage"),
                                      ("sim-custom", "Own controller")])
                database.execute("CREATE TABLE simulated_controllers (id TEXT PRIMARY KEY, token TEXT NOT NULL)")
                database.execute("INSERT INTO simulated_controllers VALUES ('sim-custom', 'custom-token')")
            database.close()
            processes = []
            def start(script, *args):
                process = subprocess.Popen([sys.executable, str(ROOT / script), "--config", str(config_path), *args],
                                           cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                processes.append(process)
                return process
            try:
                start("central.py")
                wait_for(lambda: central_up(base))
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                state = http(base + "/api/state")
                groups = {item["id"]: item for item in state["edges"]}
                self.assertEqual(groups["edge-home"]["name"], "Home (mock)")
                self.assertEqual(groups["edge-holiday-home"]["name"], "Holiday home (mock)")
                self.assertEqual(groups["sim-custom"]["name"], "Own controller")
                self.assertNotIn("cloud", state)
                self.assertNotIn("cloud", groups)
                with self.assertRaises(urllib.error.HTTPError) as forbidden:
                    http(base + "/api/controllers/rename", {"id": "edge-home", "name": "Another name"})
                self.assertEqual(forbidden.exception.code, 403)
                database = sqlite3.connect(db_path)
                try:
                    self.assertEqual(database.execute("SELECT name FROM controller_names WHERE id = 'edge-home'").fetchone()[0],
                                     "Earlier home")
                    self.assertIsNone(database.execute("SELECT 1 FROM edges WHERE id = 'cloud'").fetchone())
                finally:
                    database.close()
                # A simulated controller starts with devices from the drivers' own mocks (once).
                start("edge.py", "--id", "edge-home")
                def otthon():
                    return next(e for e in http(base + "/api/state")["edges"] if e["id"] == "edge-home")
                wait_for(lambda: otthon()["online"] and len(otthon()["devices"]) == 9
                         and all("channels" in device for device in otthon()["devices"]))
                devices = {device["name"]: device for device in otthon()["devices"]}
                self.assertEqual(set(devices), {"Lamp", "Switch", "Living room TV", "Weather station", "Living room speaker", "Hue Bridge", "Living room AC", "Baby swing", "Entrance buttons"})
                self.assertEqual({name: device["driver"] for name, device in devices.items()},
                                 {"Lamp": "triones", "Switch": "tuya", "Living room TV": "androidtv",
                                  "Weather station": "ecowitt", "Living room speaker": "cast", "Hue Bridge": "hue", "Living room AC": "gree", "Baby swing": "mamaroo", "Entrance buttons": "shelly"})
                self.assertIsNotNone(devices["Weather station"].get("readings"))
                self.assertTrue(all(device["simulated"] for device in devices.values()))
                result = http(base + "/api/command", {"target": "edge-home", "device_id": devices["Lamp"]["id"], "on": True})
                wait_for(lambda: next((c for c in http(base + "/api/state")["commands"]
                                      if c["id"] == result["id"] and c["status"] == "completed"), None))
                wait_for(lambda: next(d for d in otthon()["devices"] if d["name"] == "Lamp")["on"] is True)
            finally:
                for process in processes:
                    if process.poll() is None:
                        process.terminate()
                for process in processes:
                    process.wait(timeout=5)

    def test_end_to_end_and_offline(self):
        processes = []
        with tempfile.TemporaryDirectory() as temp:
            central_port, ws_port = port(), port()
            while ws_port == central_port:
                ws_port = port()
            base = "http://127.0.0.1:%s" % central_port
            ws_base = "ws://127.0.0.1:%s" % ws_port
            config = {
                "central_port": central_port, "central_url": base, "websocket_port": ws_port,
                "edge_ids": ["one", "two"],
                "username": "dev", "secrets_file": "secrets.json", "database_file": "state.sqlite3",
            }
            salt = bytes.fromhex("0123456789abcdef0123456789abcdef")
            credentials = {"password_salt": salt.hex(),
                           "password_hash": hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 600000).hex(),
                           "edge_tokens": {"one": "token-one", "two": "token-two"}}
            (Path(temp) / "secrets.json").write_text(json.dumps(credentials), encoding="utf-8")
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            database = sqlite3.connect(Path(temp) / "state.sqlite3")
            with database:
                database.execute("CREATE TABLE rooms (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
                database.execute("""CREATE TABLE device_settings (
                    target TEXT NOT NULL, device_id TEXT NOT NULL, name TEXT NOT NULL, room_id TEXT,
                    PRIMARY KEY (target, device_id), FOREIGN KEY (room_id) REFERENCES rooms(id))""")
                database.execute("INSERT INTO rooms VALUES ('legacy-room', 'Old room')")
                database.execute("INSERT INTO device_settings VALUES ('cloud', 'cloud-switch', 'Cloud', NULL)")
                database.execute("CREATE TABLE controller_names (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
                database.execute("INSERT INTO controller_names VALUES ('one', 'Cottage')")
            database.close()
            log_path = Path(temp) / "edge.log"
            edge_log = log_path.open("w", encoding="utf-8")
            central_log_path = Path(temp) / "central.log"
            central_log = central_log_path.open("w", encoding="utf-8")
            def start(script, *args, stdout=subprocess.DEVNULL):
                proc = subprocess.Popen([sys.executable, str(ROOT / script), "--config", str(config_path), *args],
                                        cwd=ROOT, stdout=stdout, stderr=subprocess.DEVNULL)
                processes.append(proc)
                return proc
            try:
                central = start("central.py", stdout=central_log)
                state = lambda: http(base + "/api/state")
                edge = lambda target: next(e for e in state()["edges"] if e["id"] == target)
                device = lambda target, name: next((d for d in edge(target)["devices"] if d["name"] == name), None)
                wait_for(lambda: central_up(base))
                with self.assertRaises(urllib.error.HTTPError) as unauthenticated:
                    state()
                self.assertEqual(unauthenticated.exception.code, 401)
                with self.assertRaises(urllib.error.HTTPError) as unauthorized_command:
                    http(base + "/api/command", {"target": "one", "device_id": "lamp", "on": True})
                self.assertEqual(unauthorized_command.exception.code, 401)
                with self.assertRaises(urllib.error.HTTPError) as unauthorized_controller:
                    http(base + "/api/controllers/rename", {"id": "one", "name": "House"})
                self.assertEqual(unauthorized_controller.exception.code, 401)
                with self.assertRaises(urllib.error.HTTPError) as unauthorized_create:
                    http(base + "/api/controllers/create", {"name": "New"})
                self.assertEqual(unauthorized_create.exception.code, 401)
                with self.assertRaises(urllib.error.HTTPError) as unauthorized_delete:
                    http(base + "/api/controllers/delete", {"id": "one"})
                self.assertEqual(unauthorized_delete.exception.code, 401)
                with self.assertRaises(urllib.error.HTTPError) as wrong_password:
                    http(base + "/api/login", {"email": "dev@george-home.local", "password": "wrong"})
                self.assertEqual(wrong_password.exception.code, 401)
                with self.assertRaises(InvalidStatus) as wrong_edge:
                    connect(ws_base + "/edge?id=one", additional_headers={"Authorization": "Bearer token-two"}, proxy=None)
                self.assertEqual(wrong_edge.exception.response.status_code, 401)
                with self.assertRaises(InvalidStatus):
                    connect(ws_base + "/browser", origin=base, proxy=None)
                with self.assertRaises(urllib.error.HTTPError) as invalid_type:
                    http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"}, {"Content-Type": "text/plain"})
                self.assertEqual(invalid_type.exception.code, 400)
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                initial = state()
                self.assertNotIn("cloud", initial)
                for group in initial["edges"]:
                    self.assertTrue(group["fixed"])
                    self.assertFalse(group["online"])
                    self.assertEqual(group["devices"], [])  # nothing until a controller reports its devices
                database = sqlite3.connect(Path(temp) / "state.sqlite3")
                try:  # the mock cloud's leftovers are gone
                    self.assertEqual(database.execute("SELECT COUNT(*) FROM device_settings WHERE target = 'cloud'").fetchone()[0], 0)
                finally:
                    database.close()
                edge_one = start("edge.py", "--id", "one", stdout=edge_log)
                start("edge.py", "--id", "two")
                wait_for(lambda: all(e["online"] and len(e["devices"]) == 2 for e in state()["edges"]))
                wait_for(lambda: all("channels" in d for e in state()["edges"] for d in e["devices"]))
                lamp_id = device("one", "Lamp")["id"]
                switch_id = device("two", "Switch")["id"]
                self.assertRegex(lamp_id, r"^d-[0-9a-f]{12}$")
                with self.assertRaises(urllib.error.HTTPError) as invalid_controller:
                    http(base + "/api/controllers/rename", {"id": "one", "name": "  "})
                self.assertEqual(invalid_controller.exception.code, 400)
                with self.assertRaises(urllib.error.HTTPError) as too_long:
                    http(base + "/api/controllers/rename", {"id": "one", "name": "x" * 81})
                self.assertEqual(too_long.exception.code, 400)
                with self.assertRaises(urllib.error.HTTPError) as unknown_controller:
                    http(base + "/api/controllers/rename", {"id": "unknown", "name": "House"})
                self.assertEqual(unknown_controller.exception.code, 404)
                for path, body in [("/api/controllers/rename", {"id": "one", "name": "House"}),
                                   ("/api/controllers/delete", {"id": "one"})]:
                    with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError) as protected:
                        http(base + path, body)
                    self.assertEqual(protected.exception.code, 403)
                    self.assertIn("fixed mock", json.load(protected.exception)["error"])
                # The devices of a fixed controller are ordinary devices: they can be renamed.
                http(base + "/api/devices/settings", {"target": "one", "device_id": lamp_id, "name": "Pult"})
                self.assertEqual(device("one", "Pult")["id"], lamp_id)
                with self.assertRaises(urllib.error.HTTPError) as missing_device:
                    http(base + "/api/devices/settings", {"target": "one", "device_id": "unknown", "name": "Pult"})
                self.assertEqual(missing_device.exception.code, 404)
                self.assertEqual(edge("one")["name"], "Cottage")
                self.assertEqual(edge("two")["name"], "two")
                try:  # the built React app, or (the UI not built, as in the unit-test CI job) a 503 that says so
                    with urllib.request.urlopen(base + "/", timeout=4) as page:
                        self.assertIn("<title>Perecix Home", page.read().decode("utf-8"))
                except urllib.error.HTTPError as not_built:
                    self.assertEqual(not_built.code, 503)
                    self.assertIn("web UI is not built", not_built.read().decode("utf-8"))
                cookie = next(c for c in cookies if c.name == "session")
                with self.assertRaises(InvalidStatus):
                    connect(ws_base + "/browser", origin="http://evil.example",
                            additional_headers={"Cookie": "session=" + cookie.value}, proxy=None)
                with connect(ws_base + "/browser", origin=base,
                             additional_headers={"Cookie": "session=" + cookie.value}, proxy=None) as browser:
                    initial = json.loads(browser.recv(timeout=8))
                    self.assertTrue(all(e["online"] for e in initial["edges"]))
                    central_before = central_log_path.read_text(encoding="utf-8")
                    time.sleep(7)
                    central_after = central_log_path.read_text(encoding="utf-8")
                    self.assertEqual(central_before.count("GET /api/state"), central_after.count("GET /api/state"))
                    self.assertNotIn("POST /api/heartbeat", central_after)
                    live = initial
                    response = http(base + "/api/command", {"target": "one", "device_id": lamp_id, "on": True})
                    command_id = response["id"]
                    deadline = time.monotonic() + 10
                    result = None
                    while time.monotonic() < deadline and result is None:
                        message = json.loads(browser.recv(timeout=5))
                        self.assertIn("$patch", message, "after the first message only changes are sent")
                        self.assertNotIn("notifications", message["$patch"], "unchanged parts are not sent again")
                        live = live_state(message, live)
                        result = next((c for c in live["commands"] if c["id"] == command_id and c["status"] == "completed"), None)
                    self.assertIsNotNone(result, "No completed command was pushed over WebSocket")
                self.assertEqual(result["status"], "completed")
                self.assertRegex(log_path.read_text(encoding="utf-8"),
                                 r"\[\d{2}:\d{2}:\d{2}\] " + lamp_id + r" -> light \(" + command_id + r"\) executed")
                wait_for(lambda: device("one", "Pult")["on"] is True)
                # Brightness 0 is "off" for a light; the brightness it had stays for the next "on".
                brightness_command = http(base + "/api/command", {"target": "one", "device_id": lamp_id, "brightness": 0})
                wait_for(lambda: next((c for c in state()["commands"]
                                       if c["id"] == brightness_command["id"] and c["status"] == "completed"), None))
                wait_for(lambda: device("one", "Pult")["on"] is False)
                response_two = http(base + "/api/command", {"target": "two", "device_id": switch_id, "on": False})
                wait_for(lambda: next((c for c in state()["commands"] if c["id"] == response_two["id"] and c["status"] == "completed"), None))
                wait_for(lambda: device("two", "Switch")["on"] is False)
                # The event log: the failed and the good sign-in, the commands with the device's name, no password.
                logged = http(base + "/api/admin/events")
                logins = [item for item in logged["events"] if item["action"] == "login"]
                self.assertEqual([item["ok"] for item in logins][-2:], [True, False], "newest first: the good one, then the wrong one")
                self.assertEqual(logins[-1]["details"]["reason"], "invalid_credentials")
                switched = next(item for item in logged["events"] if item["action"] == "command" and item["device_id"] == switch_id)
                self.assertEqual((switched["device_name"], switched["details"]["on"], switched["kind"]), ("Switch", False, "device"))
                renamed = next(item for item in logged["events"] if item["action"] == "settings")
                self.assertEqual((renamed["device_id"], renamed["details"]["name"], renamed["target_name"]), (lamp_id, "Pult", "Cottage"))
                self.assertNotIn("test-password", json.dumps(logged))
                # A TV's own app list: saved by an admin, in the state for every browser, checked.
                saved = http(base + "/api/devices/apps", {"target": "one", "device_id": lamp_id,
                                                          "apps": [{"app": "com.disney.disneyplus", "name": "Disney+",
                                                                    "icon": "https://example.com/d.png"}, {"app": "https://youtu.be/x", "name": "Y"}]})
                own = [{"app": "com.disney.disneyplus", "name": "Disney+", "icon": "https://example.com/d.png"},
                       {"app": "https://youtu.be/x", "name": "Y"}]
                self.assertEqual(saved["apps"], own)
                self.assertEqual(device("one", "Pult")["custom_apps"], own)
                with self.assertRaises(urllib.error.HTTPError) as bad_icon:
                    http(base + "/api/devices/apps", {"target": "one", "device_id": lamp_id,
                                                      "apps": [{"app": "com.a.b", "name": "X", "icon": "javascript:alert(1)"}]})
                self.assertEqual(bad_icon.exception.code, 400)
                with self.assertRaises(urllib.error.HTTPError) as bad_apps:
                    http(base + "/api/devices/apps", {"target": "one", "device_id": lamp_id, "apps": [{"app": "not an app", "name": "X"}]})
                self.assertEqual(bad_apps.exception.code, 400)
                # A lamp has no lenses to arrange.
                with self.assertRaises(urllib.error.HTTPError) as no_lenses:
                    http(base + "/api/devices/camera-layout", {"target": "one", "device_id": lamp_id, "layout": {
                        "columns": 2, "lenses": [{"channel": 1, "x": 0, "y": 0, "w": 1}]}})
                self.assertEqual(no_lenses.exception.code, 400)
                with self.assertRaises(urllib.error.HTTPError) as bad_scope:
                    http(base + "/api/devices/camera-layout", {"target": "one", "device_id": lamp_id, "scope": "all", "layout": None})
                self.assertEqual(bad_scope.exception.code, 400)
                self.assertEqual(http(base + "/api/admin/events?kind=account")["events"][0]["kind"], "account")
                with self.assertRaises(urllib.error.HTTPError) as forbidden:
                    http(base + "/api/state", headers={"Host": "evil.example"})
                self.assertEqual(forbidden.exception.code, 403)
                with self.assertRaises(urllib.error.HTTPError) as forbidden_origin:
                    http(base + "/api/command", {"target": "one", "device_id": lamp_id, "on": False}, {"Origin": "http://evil.example"})
                self.assertEqual(forbidden_origin.exception.code, 403)
                edge_one.terminate()
                edge_one.wait(timeout=5)
                wait_for(lambda: not edge("one")["online"])
                with connect(ws_base + "/edge?id=one", additional_headers={"Authorization": "Bearer token-one"},
                             proxy=None, ping_interval=5, ping_timeout=5) as silent_edge:
                    with self.assertRaises(ConnectionClosed):
                        silent_edge.recv(timeout=9)
                self.assertEqual(device("one", "Pult")["id"], lamp_id)  # the last known devices stay listed
                with self.assertRaises(urllib.error.HTTPError) as offline:
                    http(base + "/api/command", {"target": "one", "device_id": lamp_id, "on": False})
                self.assertEqual(offline.exception.code, 409)
                edge_one = start("edge.py", "--id", "one")
                wait_for(lambda: edge("one")["online"])
                self.assertEqual([d["id"] for d in edge("one")["devices"] if d["name"] == "Pult"], [lamp_id],
                                 "the starting devices are added once, not again at every start")
                response = http(base + "/api/command", {"target": "one", "device_id": lamp_id, "on": True})
                wait_for(lambda: next((c for c in state()["commands"] if c["id"] == response["id"] and c["status"] == "completed"), None))
                edge_one.terminate()
                edge_one.wait(timeout=5)
                wait_for(lambda: not edge("one")["online"])
                pending = {"id": str(uuid.uuid4())}
                database = sqlite3.connect(Path(temp) / "state.sqlite3")
                with database:
                    database.execute("""INSERT INTO commands
                        (id, edge_id, device_id, on_value, status, expires_at, created_at)
                        VALUES (?, 'one', ?, 0, 'queued', ?, ?)""",
                                     (pending["id"], lamp_id, time.time() + 60, time.time()))
                database.close()
                duplicate = subprocess.run([sys.executable, str(ROOT / "central.py"), "--config", str(config_path)],
                                           cwd=ROOT, capture_output=True, timeout=5)
                self.assertNotEqual(duplicate.returncode, 0)
                self.assertEqual(next(c for c in state()["commands"] if c["id"] == pending["id"])["status"], "queued")
                central.terminate()
                central.wait(timeout=5)
                central = start("central.py")
                wait_for(lambda: central_up(base))
                # Sessions are stored in the database (they move with the central role), so a restart keeps them.
                self.assertIn("edges", state())
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                wait_for(lambda: edge("two")["online"])
                persisted = state()
                one = next(e for e in persisted["edges"] if e["id"] == "one")
                self.assertFalse(one["online"])
                self.assertEqual(one["name"], "Cottage")
                self.assertEqual(next(d for d in one["devices"] if d["id"] == lamp_id)["name"], "Pult")
                database = sqlite3.connect(Path(temp) / "state.sqlite3")
                try:
                    self.assertEqual(database.execute("SELECT id, name FROM rooms").fetchall(), [("legacy-room", "Old room")])
                finally:
                    database.close()
                self.assertEqual(next(c for c in persisted["commands"] if c["id"] == pending["id"])["status"], "failed")
                self.assertTrue(any(c["id"] == command_id and c["status"] == "completed" for c in persisted["commands"]))
                with self.assertRaises(urllib.error.HTTPError) as invalid_create:
                    http(base + "/api/controllers/create", {"name": " "})
                self.assertEqual(invalid_create.exception.code, 400)
                created = http(base + "/api/controllers/create", {"name": "Trial controller"})
                new_id = created["id"]
                self.assertRegex(new_id, r"^sim-[a-f0-9]{32}$")
                self.assertEqual(set(created), {"id", "name"})
                new_edge = edge(new_id)
                self.assertEqual(new_edge["name"], "Trial controller")
                self.assertTrue(new_edge["created_in_ui"])
                self.assertFalse(new_edge["fixed"])
                self.assertFalse(new_edge["online"])
                self.assertEqual(new_edge["devices"], [])
                database = sqlite3.connect(Path(temp) / "state.sqlite3")
                try:
                    new_token = database.execute("SELECT token FROM simulated_controllers WHERE id = ?", (new_id,)).fetchone()[0]
                finally:
                    database.close()
                self.assertNotIn(new_token, json.dumps(created))
                self.assertNotIn(new_token, json.dumps(state()))
                self.assertNotIn(new_token, credentials["edge_tokens"].values())
                with self.assertRaises(InvalidStatus):
                    connect(ws_base + "/edge?id=" + new_id,
                            additional_headers={"Authorization": "Bearer token-one"}, proxy=None)
                with self.assertRaises(InvalidStatus):
                    connect(ws_base + "/edge?id=one",
                            additional_headers={"Authorization": "Bearer " + new_token}, proxy=None)
                new_process = start("edge.py", "--id", new_id)
                wait_for(lambda: edge(new_id)["online"] and len(edge(new_id)["devices"]) == 2)
                http(base + "/api/controllers/rename", {"id": new_id, "name": "Renamed controller"})
                new_lamp = device(new_id, "Lamp")["id"]
                http(base + "/api/devices/settings", {"target": new_id, "device_id": new_lamp, "name": "Own lamp"})
                with self.assertRaises(urllib.error.HTTPError) as fixed_delete:
                    http(base + "/api/controllers/delete", {"id": "one"})
                self.assertEqual(fixed_delete.exception.code, 403)
                # A device of a simulated controller can be removed like any other.
                new_switch = device(new_id, "Switch")["id"]
                http(base + "/api/devices/delete", {"target": new_id, "device_id": new_switch})
                wait_for(lambda: device(new_id, "Switch") is None)
                new_command = http(base + "/api/command", {"target": new_id, "device_id": new_lamp, "on": True})
                wait_for(lambda: next((c for c in state()["commands"] if c["id"] == new_command["id"] and c["status"] == "completed"), None))
                central.terminate()
                central.wait(timeout=5)
                central = start("central.py")
                wait_for(lambda: central_up(base))
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                wait_for(lambda: edge(new_id)["online"])
                after_restart = edge(new_id)
                self.assertEqual(after_restart["name"], "Renamed controller")
                self.assertEqual([d["name"] for d in after_restart["devices"]], ["Own lamp"])
                new_process.terminate()
                new_process.wait(timeout=5)
                wait_for(lambda: not edge(new_id)["online"])
                http(base + "/api/devices/settings", {"target": new_id, "device_id": new_lamp, "name": "Offline lamp"})
                self.assertEqual(device(new_id, "Offline lamp")["id"], new_lamp)
                new_process = start("edge.py", "--id", new_id)
                wait_for(lambda: edge(new_id)["online"])
                self.assertEqual([d["name"] for d in edge(new_id)["devices"]], ["Offline lamp"],
                                 "a removed starting device does not come back")
                cookie = next(c for c in cookies if c.name == "session")
                with connect(ws_base + "/browser", origin=base,
                             additional_headers={"Cookie": "session=" + cookie.value}, proxy=None) as browser:
                    browser.recv(timeout=8)
                    http(base + "/api/logout", {})
                    with self.assertRaises(ConnectionClosed):
                        while True:
                            browser.recv(timeout=5)
                with self.assertRaises(urllib.error.HTTPError) as logged_out:
                    state()
                self.assertEqual(logged_out.exception.code, 401)
                # A forgotten password: the same answer for an unknown address; the one-time link in the email
                # sets the new password once, signs every browser of the account out, and goes to the event log.
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                self.assertEqual(http(base + "/api/password/forgot", {"email": "nobody@example.com"}), {"ok": True})
                self.assertEqual(http(base + "/api/password/forgot", {"email": "dev@george-home.local"}), {"ok": True})
                database = sqlite3.connect(Path(temp) / "state.sqlite3")
                try:
                    body = database.execute("SELECT body FROM mail_outbox WHERE to_email = 'dev@george-home.local' "
                                            "ORDER BY created_at DESC").fetchone()[0]
                    self.assertEqual(database.execute("SELECT COUNT(*) FROM mail_outbox WHERE to_email = 'nobody@example.com'").fetchone()[0], 0)
                finally:
                    database.close()
                token = re.search(r"#/new-password/([A-Za-z0-9_-]+)", body).group(1)
                with self.assertRaises(urllib.error.HTTPError) as weak:
                    http(base + "/api/password/reset", {"token": token, "password": "short"})
                self.assertEqual(weak.exception.code, 400)
                self.assertEqual(http(base + "/api/password/reset", {"token": token, "password": "new-password-1"}), {"ok": True})
                with self.assertRaises(urllib.error.HTTPError) as signed_out:
                    state()
                self.assertEqual(signed_out.exception.code, 401, "the old session ends with the new password")
                with self.assertRaises(urllib.error.HTTPError) as used:
                    http(base + "/api/password/reset", {"token": token, "password": "new-password-2"})
                self.assertEqual(json.loads(used.exception.read())["code"], "invalid_reset_link", "a link works once")
                with self.assertRaises(urllib.error.HTTPError):
                    http(base + "/api/login", {"email": "dev@george-home.local", "password": "test-password"})
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "new-password-1"})
                resets = [item for item in http(base + "/api/admin/events?kind=account")["events"] if item["action"].startswith("password_reset")]
                self.assertEqual([(item["action"], item["ok"]) for item in resets][:4],
                                 [("password_reset", False), ("password_reset", True), ("password_reset", False),
                                  ("password_reset_request", True)])
                self.assertEqual(resets[0]["details"], {"reason": "invalid_reset_link"})
                self.assertNotIn(token, json.dumps(resets))
                # Two-step sign-in: on with the current password and a first code, then the code (or a backup
                # code, once) after the password; an admin turns it off for a user who lost their phone.
                from server import two_factor
                with self.assertRaises(urllib.error.HTTPError) as no_password:
                    http(base + "/api/account/2fa/setup", {"current_password": "wrong"})
                self.assertEqual(no_password.exception.code, 403)
                secret = http(base + "/api/account/2fa/setup", {"current_password": "new-password-1"})["secret"]
                step = int(time.time() // 30)
                backup = http(base + "/api/account/2fa/enable", {"code": two_factor.code_at(secret, step)})["backup_codes"]
                self.assertEqual(http(base + "/api/account")["two_factor"], {"enabled": True, "backup_codes_left": 10})
                http(base + "/api/logout", {})
                with self.assertRaises(urllib.error.HTTPError) as needs_code:
                    http(base + "/api/login", {"email": "dev@george-home.local", "password": "new-password-1"})
                self.assertEqual(json.loads(needs_code.exception.read())["code"], "code_required")
                with self.assertRaises(urllib.error.HTTPError) as wrong_code:
                    http(base + "/api/login", {"email": "dev@george-home.local", "password": "new-password-1", "code": "000000"
                                               if two_factor.code_at(secret, step + 1) != "000000" else "111111"})
                self.assertEqual(json.loads(wrong_code.exception.read())["code"], "invalid_code")
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "new-password-1",
                                           "code": two_factor.code_at(secret, step + 1)})
                http(base + "/api/logout", {})
                http(base + "/api/login", {"email": "dev@george-home.local", "password": "new-password-1", "code": backup[0]})
                self.assertEqual(http(base + "/api/account")["two_factor"]["backup_codes_left"], 9)
                admin_id = http(base + "/api/account")["user"]["id"]
                http(base + "/api/admin/users/2fa-reset", {"user_id": admin_id})
                self.assertFalse(http(base + "/api/account")["two_factor"]["enabled"])
                logins = [item for item in http(base + "/api/admin/events?kind=account")["events"] if item["action"] == "login"][:4]
                self.assertEqual([(item["ok"], item["details"].get("reason")) for item in logins],
                                 [(True, "backup_code"), (True, None), (False, "invalid_code"), (False, "code_required")])
                self.assertNotIn(secret, json.dumps(http(base + "/api/admin/events")))
            finally:
                for proc in processes:
                    if proc.poll() is None:
                        proc.terminate()
                for proc in processes:
                    proc.wait(timeout=5)
                edge_log.close()
                central_log.close()

if __name__ == "__main__":
    unittest.main()
