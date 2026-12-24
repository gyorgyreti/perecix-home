"""A throwaway Perecix Home for the e2e: its own folder, free ports, a fresh database with a test admin, and three
simulated controllers (edge-dev the central, edge-home and edge-holiday-home, the same ids and starting devices as the
dev stack), started and stopped by the test itself. No real device is touched: no controller is a real one here
(real_edge_ids is empty), so the owner's protected devices are out of reach, and nothing of the dev stack (its
database, its password, its logs) is used.

    with OwnStack() as stack:      # stack.url, stack.user, stack.password, stack.logs (a folder of <id>.log)
        ...
"""

import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CENTRAL = "edge-dev"
CONTROLLERS = ("edge-dev", "edge-home", "edge-holiday-home")
USER = "e2e"
EMAIL = "e2e@george-home.local"  # the admin the central makes from the secrets file (config admin_email)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class OwnStack:
    def __init__(self, keep=False, log=print):
        self.keep, self.log = keep, log
        self.folder = Path(tempfile.mkdtemp(prefix="george-home-e2e-"))
        self.logs = self.folder / "logs"
        self.processes = {}
        self.password = secrets.token_urlsafe(16)

    # ---- the folder ---------------------------------------------------------------------------------------------

    def prepare(self):
        base = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
        ports = set()
        while len(ports) < 3 * len(CONTROLLERS):
            ports.add(free_port())
        ports = sorted(ports)
        nodes = [{"id": node_id, "central_port": ports[3 * i], "websocket_port": ports[3 * i + 1], "node_port": ports[3 * i + 2]}
                 for i, node_id in enumerate(CONTROLLERS)]
        central = next(node for node in nodes if node["id"] == CENTRAL)
        config = {
            "central_port": central["central_port"], "central_url": "http://127.0.0.1:%d" % central["central_port"],
            "websocket_port": central["websocket_port"], "edge_ids": list(CONTROLLERS), "central_edge_id": CENTRAL,
            "username": USER, "admin_email": EMAIL, "secrets_file": "e2e-secrets.json", "database_file": "george-home.sqlite3",
            "mock_state_dir": "mock-state", "real_edge_ids": [],
            "cluster": {"nodes": nodes, "failover_seconds": base.get("cluster", {}).get("failover_seconds", 6), "automatic": True},
        }
        (self.folder / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
        salt = secrets.token_bytes(16)
        (self.folder / config["secrets_file"]).write_text(json.dumps({
            "password_salt": salt.hex(),
            "password_hash": hashlib.pbkdf2_hmac("sha256", self.password.encode("utf-8"), salt, 600000).hex(),
            "edge_tokens": {edge_id: secrets.token_urlsafe(32) for edge_id in CONTROLLERS},
        }, indent=2), encoding="utf-8")
        self.logs.mkdir()
        self.url = "http://127.0.0.1:%d/" % central["central_port"]
        return config

    # ---- the processes ------------------------------------------------------------------------------------------

    def start(self):
        self.prepare()
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
        for edge_id in CONTROLLERS:  # the central first: the others find it
            log = open(self.logs / ("%s.log" % edge_id), "w", encoding="utf-8")
            self.processes[edge_id] = (subprocess.Popen(
                [sys.executable, "-u", str(ROOT / "edge.py"), "--id", edge_id, "--config", str(self.folder / "config.json")],
                cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT, env=env), log)
            if edge_id == CENTRAL:
                self.wait(lambda: self.answers(), 30, "the central answers")
        self.log("own environment: %s (%s)" % (self.url, self.folder))
        return self

    def answers(self):
        try:
            with urllib.request.urlopen(self.url, timeout=1) as response:
                return response.status == 200
        except OSError:
            return False

    @staticmethod
    def wait(check, seconds, what):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(0.3)
        raise RuntimeError("the own stack did not start: %s" % what)

    def stop(self):
        for _edge_id, (process, log) in reversed(list(self.processes.items())):
            if process.poll() is None:
                if os.name == "nt":  # a node runs the central as its child: the whole tree
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
                else:
                    process.terminate()
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    process.kill()
            log.close()
        if not self.keep:
            shutil.rmtree(self.folder, ignore_errors=True)

    @property
    def user(self):
        return EMAIL

    def __enter__(self):
        try:
            return self.start()
        except Exception:
            self.stop()
            raise

    def __exit__(self, *exc):
        self.stop()


if __name__ == "__main__":  # a manual try: starts it, prints where, stops on Enter
    with OwnStack(keep="--keep" in sys.argv) as stack:
        print("URL:", stack.url, "user:", stack.user, "password:", stack.password, "logs:", stack.logs)
        input("Enter: stop")
