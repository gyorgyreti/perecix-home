"""A real central for a test: its own folder and ports, the dev user signed in, a fake controller ("one") that
reports the devices given and confirms each command (as a real one would), and AI tokens when asked."""

import hashlib
import http.cookiejar
import json
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.test_integration import central_up, port, wait_for, ws_base_of  # noqa: E402

PASSWORD = "test-password"
# A 1x1 PNG: what the fake controller's cameras see.
PICTURE = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


class Central:
    def __init__(self, devices, config=None):
        self.devices, self.extra = devices, config or {}
        self.clips, self.commands = [], []
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def __enter__(self):
        self.temp = tempfile.TemporaryDirectory()
        ports = set()
        while len(ports) < 3:
            ports.add(port())
        central_port, cloud_port, ws_port = ports
        self.base = "http://127.0.0.1:%s" % central_port
        folder = Path(self.temp.name)
        config = {"central_port": central_port, "central_url": self.base, "cloud_port": cloud_port,
                  "cloud_url": "http://127.0.0.1:%s" % cloud_port, "websocket_port": ws_port, "edge_ids": ["one"],
                  "cloud_delay_seconds": 0.01, "cloud_fail_commands": False, "username": "dev",
                  "secrets_file": "secrets.json", "database_file": "state.sqlite3", **self.extra}
        salt = bytes.fromhex("0123456789abcdef0123456789abcdef")
        (folder / "secrets.json").write_text(json.dumps({
            "password_salt": salt.hex(), "edge_tokens": {"one": "token-one"},
            "password_hash": hashlib.pbkdf2_hmac("sha256", PASSWORD.encode(), salt, 600000).hex()}), encoding="utf-8")
        (folder / "config.json").write_text(json.dumps(config), encoding="utf-8")
        self.process = subprocess.Popen([sys.executable, str(ROOT / "central.py"), "--config", str(folder / "config.json")],
                                        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wait_for(lambda: central_up(self.base))
            assert self.call("/api/login", {"email": "dev@george-home.local", "password": PASSWORD})[0] == 200
            self.controller = connect(ws_base_of(ws_port) + "/edge?id=one",
                                      additional_headers={"Authorization": "Bearer token-one"}, proxy=None)
            self.controller.send(json.dumps({"type": "heartbeat", "devices": self.devices, "results": [], "epoch": 0}))
            assert json.loads(self.controller.recv(timeout=5))["type"] == "ack"
            self.stop = threading.Event()
            self.worker = threading.Thread(target=self._answer_commands, daemon=True)
            self.worker.start()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def _answer_commands(self):
        """The controller's side: each command done."""
        while not self.stop.is_set():
            try:
                message = json.loads(self.controller.recv(timeout=0.5))
            except TimeoutError:
                continue
            except Exception:
                return
            if message.get("type") == "devices_request" and message.get("op") == "camera":  # a camera's picture
                self.controller.send(json.dumps({"type": "devices_response", "id": message["id"], "ok": True,
                                                 "data": {"type": "image/png", "data": PICTURE}}))
            if message.get("type") == "media_clip":  # a spoken announcement (CAST-13), kept for the test to look at
                self.clips.append(message)
                self.controller.send(json.dumps({"type": "media_clip_response", "id": message["id"], "ok": True}))
            if message.get("type") == "command":
                self.commands.append(message["command"])

                self.controller.send(json.dumps({"type": "heartbeat", "devices": self.devices, "epoch": 0,
                                                 "results": [{"id": message["command"]["id"], "ok": True}]}))

    def __exit__(self, *_):
        if getattr(self, "stop", None):
            self.stop.set()
            self.worker.join(timeout=2)
        if getattr(self, "controller", None):
            self.controller.close()
        if self.process.poll() is None:
            self.process.terminate()
        self.process.wait(timeout=5)
        self.temp.cleanup()

    def call(self, path, data=None, token=None, raw=False, method=None):
        """(status, body); with a token only (as an outside app), else with the user's session. `raw`: bytes."""
        body = None if data is None else json.dumps(data).encode()
        headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})}
        request = urllib.request.Request(self.base + path, data=body, headers=headers, method=method)
        try:
            with (urllib.request.urlopen if token else self.opener.open)(request, timeout=8) as response:
                content = response.read()
                return response.status, content if raw else (json.loads(content) if content else None)
        except urllib.error.HTTPError as error:
            content = error.read() or b"{}"
            try:
                return error.code, json.loads(content)
            except ValueError:
                return error.code, {"raw": content.decode("utf-8", "replace")}

    def ai_token(self, name="Claude", **options):
        status, made = self.call("/api/account/tokens/create", {"name": name, "scope": "ai",
                                                                **({"options": options} if options else {})})
        assert status == 200, made
        return made["token"]
