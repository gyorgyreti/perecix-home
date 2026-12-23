"""Remote access smoke test: two relays, three nodes, an "internet" browser.

Runs a separate copy of the system (like failover_smoke.py: other ports, a copy of the database, no real
email or push). The "internet" is simulated: the client connects to a relay's address and sends the home's
public name in TLS (SNI), as a browser would after a DNS lookup; the hosts file is not touched.

    GEORGE_HOME_USER=<admin email> GEORGE_HOME_PASSWORD=<password> python tests/remote_smoke.py [--browser [--headed]]

Steps: turn remote access on -> both relays connected -> sign in and live state over HTTPS (cookie Secure),
forged tunnel header refused, too many wrong passwords refused -> relay A killed, B still serves ->
the central killed, the new central serves the same address, same session -> (browser) the page works and
comes back by itself after the takeover.
"""

import http.client
import json
import os
import re
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from websockets.sync.client import connect as ws_connect

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from failover_smoke import OFFSET, PASSWORD, ROOT, USER, Client, ping, prepare, step, wait  # noqa: E402

from tools import dev_factory  # noqa: E402


class Via(http.client.HTTPSConnection):
    """HTTPS to the public name, connecting to one given relay address (what DNS would give)."""

    def __init__(self, address, port, hostname, context):
        super().__init__(hostname, port, context=context, timeout=5)
        self.address = address

    def connect(self):
        self.sock = self._context.wrap_socket(socket.create_connection((self.address, self.port), self.timeout),
                                              server_hostname=self.host)


class Remote:
    def __init__(self, hostname, port, context):
        self.hostname, self.port, self.context, self.cookie = hostname, port, context, None

    def call(self, address, path, data=None, headers=None):
        connection = Via(address, self.port, self.hostname, self.context)
        body = None if data is None else json.dumps(data)
        sent = {"Content-Type": "application/json", **(headers or {})}
        if self.cookie:
            sent["Cookie"] = self.cookie
        connection.request("GET" if data is None else "POST", path, body=body, headers=sent)
        response = connection.getresponse()
        payload = response.read()
        cookie = response.getheader("Set-Cookie")
        connection.close()
        if cookie and cookie.startswith("session="):
            self.cookie, self.last_cookie = cookie.split(";")[0], cookie
        return response.status, json.loads(payload) if payload.startswith(b"{") else payload

    def live_state(self, address):
        raw = socket.create_connection((address, self.port), timeout=5)
        origin = "https://%s:%s" % (self.hostname, self.port)
        with ws_connect("wss://%s:%s/browser" % (self.hostname, self.port), sock=raw, ssl=self.context,
                        server_hostname=self.hostname, origin=origin, additional_headers={"Cookie": self.cookie},
                        open_timeout=5) as ws:
            return json.loads(ws.recv(timeout=5))


def main():
    if not PASSWORD:
        raise SystemExit("Set GEORGE_HOME_PASSWORD (and GEORGE_HOME_USER) to the dev admin's login.")
    browser_check = "--browser" in sys.argv
    folder = Path(tempfile.mkdtemp(prefix="george-home-remote-"))
    processes, logs = {}, []
    failures = 0

    def start(label, *command):
        log = open(folder / ("%s.log" % label), "w", encoding="utf-8")
        logs.append(log)
        processes[label] = subprocess.Popen([sys.executable, "-u", *command, "--config", str(folder / "config.json")],
                                            cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
                                            env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def check(ok, text):
        nonlocal failures
        failures += 0 if ok else 1
        step(("   OK: " if ok else "   FAIL: ") + text)

    playwright = browser = None
    try:
        config = prepare(folder)
        remote = config["remote"]
        remote["public_port"] += OFFSET
        for relay in remote["relays"]:
            relay["tunnel_port"] += OFFSET
            relay["api_port"] += OFFSET
        (folder / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
        dev_factory.provision(folder / "config.json")  # the devices' labels, known to the relays
        # A home that has never registered (the copied database may hold the dev system's registration).
        with closing(sqlite3.connect(folder / config["database_file"])) as db, db:
            db.execute("DELETE FROM remote_access")
        relays = {relay["name"]: relay["host"] for relay in remote["relays"]}
        nodes = {item["id"]: item for item in config["cluster"]["nodes"]}
        central_id = config["central_edge_id"]
        first_port = nodes[central_id]["central_port"]
        step("Copy of the system in %s (ports +%d)" % (folder, OFFSET))
        for name in relays:
            start(name, "relay.py", "--name", name)
        start(central_id, "edge.py", "--id", central_id)
        time.sleep(1)
        for node_id in nodes:
            if node_id != central_id:
                start(node_id, "edge.py", "--id", node_id)

        local = Client()
        wait("the central answers", lambda: (ping(local, first_port) or {}).get("role") == "central", 20)
        local.call(first_port, "/api/login", {"email": USER, "password": PASSWORD})
        wait("the relays start", lambda: (folder / remote["relay_data_dir"] / "dev-ca.pem").exists(), 10)
        time.sleep(1)
        info = local.call(first_port, "/api/admin/remote", {"enabled": True}, timeout=15)
        hostname = urlsplit(info["url"]).hostname
        check(info["enabled"] and re.match(r"^[a-z2-9]{16}\.%s$" % re.escape(remote["domain"]), hostname),
              "remote access on, a random address from the relays: %s" % info["url"])
        wait("both relays connected", lambda: all(
            relay["connected"] and relay["idle"] > 0 for relay in local.call(first_port, "/api/admin/remote")["relays"]), 15)
        step("1. Both relays hold idle connections of the home")

        context = ssl.create_default_context(cafile=str(folder / remote["ca_file"]))
        internet = Remote(hostname, remote["public_port"], context)
        a, b = list(relays.values())
        status, _ = internet.call(a, "/api/state")
        check(status == 401, "via relay A without sign-in: 401")
        status, _ = internet.call(a, "/api/login", {"email": USER, "password": PASSWORD})
        check(status == 200 and "Secure" in internet.last_cookie, "signed in over HTTPS; the cookie is Secure")
        status, state = internet.call(b, "/api/state")
        check(status == 200 and state["cluster"]["central"] == central_id, "state via relay B, same session")
        live = internet.live_state(a)
        check("edges" in live, "live state (WebSocket) over the tunnel")
        status, _ = internet.call(a, "/api/state", headers={"X-George-Tunnel": "guess", "X-George-Remote-Addr": "10.0.0.1"})
        check(status == 200, "a browser's own X-George-* headers are replaced, not trusted")
        # The own AI on the phone (M6): an AI app finds the sign-in on the home's HTTPS name, through the relay.
        app = Remote(hostname, remote["public_port"], context)
        status, _ = app.call(a, "/api/v1/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        check(status == 401, "MCP via the relay without a token: 401 (the app is sent to sign in)")
        status, resource = app.call(b, "/.well-known/oauth-protected-resource/api/v1/mcp")
        check(status == 200 and resource["resource"] == info["url"] + "/api/v1/mcp"
              and resource["authorization_servers"] == [info["url"]],
              "the MCP's sign-in metadata names the home's HTTPS address (%s)" % resource.get("resource"))
        try:
            forged = Client()
            forged.opener.addheaders = [("X-George-Tunnel", "guess"), ("Host", hostname)]
            forged.call(first_port, "/api/catalog")
            check(False, "a forged tunnel header on the local port must be refused")
        except urllib.error.HTTPError as error:
            check(error.code == 403, "a forged tunnel header on the local port: 403")
        stranger = Remote(hostname, remote["public_port"], context)
        codes = [stranger.call(a, "/api/login", {"email": "nincs@example.invalid", "password": "rossz"})[0] for _ in range(6)]
        check(codes[:5] == [401] * 5 and codes[5] == 429, "the 6th wrong password in a row: 429 (%s)" % codes)
        usage = local.call(first_port, "/api/admin/remote/usage")
        shares = {item["name"]: item for item in usage["relays"]}
        check(usage["registered"] and all(item["ok"] and item["down"] > 0 and item["up"] > 0 for item in shares.values())
              and usage["month"]["down"] == sum(item["down"] for item in shares.values())
              and usage["today"]["connections"] >= 10 and usage["days"][-1]["down"] == usage["today"]["down"],
              "traffic counted by both relays: %s down, %s up, %d connections (%s)" % (
                  usage["month"]["down"], usage["month"]["up"], usage["month"]["connections"],
                  ", ".join("%s %d" % (name, item["down"] + item["up"]) for name, item in shares.items())))

        if browser_check:
            from playwright.sync_api import expect, sync_playwright
            playwright = sync_playwright().start()
            browser = playwright.chromium.launch(channel="chrome", headless="--headed" not in sys.argv,
                                                 args=["--host-resolver-rules=MAP %s %s" % (hostname, b)])
            page = browser.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 900}).new_page()
            page.goto(info["url"] + "/")
            page.get_by_role("textbox", name="Email", exact=True).fill(USER)
            page.get_by_role("textbox", name="Jelszó", exact=True).fill(PASSWORD)
            page.get_by_role("button", name="Bejelentkezés").click()
            expect(page.get_by_role("heading", name="Áttekintés", exact=True)).to_be_visible(timeout=15000)
            page.wait_for_timeout(2500)
            expect(page.get_by_text("Megszakadt a kapcsolat a központtal")).to_have_count(0)
            step("   browser: %s works (sign-in, overview, live connection)" % info["url"])
            page.goto(info["url"] + "/#/admin/tavoli-eleres")
            card = page.get_by_test_id("remote-usage")
            expect(card.get_by_text("Ebben a hónapban", exact=True)).to_be_visible(timeout=15000)
            expect(card.get_by_text("relay-a")).to_be_visible()
            page.screenshot(path=str(folder / "remote-usage.png"), full_page=True)
            step("   browser: the traffic card shows (%s)" % (folder / "remote-usage.png"))
            page.goto(info["url"] + "/")
            expect(page.get_by_role("heading", name="Áttekintés", exact=True)).to_be_visible(timeout=15000)

        step("2. Killing relay A ...")
        processes[list(relays)[0]].kill()
        time.sleep(1)
        try:
            internet.call(a, "/api/state")
            check(False, "relay A should be gone")
        except OSError:
            pass
        status, _ = internet.call(b, "/api/state")
        check(status == 200, "relay B still serves the home")

        step("3. Killing the central's node (%s) ..." % central_id)
        killed = time.monotonic()
        processes[central_id].kill()

        def served():
            status, state = internet.call(b, "/api/state")
            return state if status == 200 and state["cluster"]["central"] != central_id else None

        state = wait("the new central on the same address", served, 40)
        check(True, "%s serves %s after %.1f s, same session" % (state["cluster"]["central"], hostname,
                                                                time.monotonic() - killed))
        if browser_check:
            expect(page.get_by_role("alert").filter(has_text="Elérhetetlen vezérlő")).to_be_visible(timeout=30000)
            expect(page.get_by_text("Megszakadt a kapcsolat a központtal")).to_have_count(0, timeout=15000)
            page.screenshot(path=str(folder / "remote-after-takeover.png"))
            step("   browser: same address back by itself, the alert shows (%s)" % (folder / "remote-after-takeover.png"))

        port = nodes[state["cluster"]["central"]]["central_port"]
        after = local.call(port, "/api/admin/remote/usage", timeout=15)
        shares = {item["name"]: item for item in after["relays"]}
        dead, alive = list(relays)
        check(not shares[dead]["ok"] and shares[alive]["ok"] and after["month"]["down"] == shares[alive]["down"] > 0,
              "the new central reads the same counts; %s is reported missing" % dead)

        step("4. A new address (the old one must stop for good) ...")
        rotated = local.call(port, "/api/admin/remote/rotate", {}, timeout=15)
        new_hostname = urlsplit(rotated["url"]).hostname
        check(new_hostname != hostname, "new address: %s" % rotated["url"])
        fresh = Remote(new_hostname, remote["public_port"], context)
        fresh.cookie = internet.cookie
        status = wait("the new address served", lambda: fresh.call(b, "/api/state")[0] == 200, 20)
        check(status, "the new address works, same session")
        try:
            internet.call(b, "/api/state")
            check(False, "the old address must not answer any more")
        except OSError:
            check(True, "the old address does not answer any more")
    except (AssertionError, OSError, KeyError, ValueError) as error:
        failures += 1
        step("FAIL: %r" % error)
    finally:
        if browser:
            browser.close()
        if playwright:
            playwright.stop()
        for process in processes.values():
            if process.poll() is None:
                process.kill()
        time.sleep(1)
        for log in logs:
            log.close()
        step("Logs: %s" % folder)
    step("RESULT: %s" % ("OK" if failures == 0 else "%d failure(s)" % failures))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
