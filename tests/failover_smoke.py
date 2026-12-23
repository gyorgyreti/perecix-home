"""Failover smoke test: the central is killed and a controller must take over within seconds.

Runs a separate copy of the whole system (the central's node and two controllers) on other ports,
in a temporary folder with a copy of the database: the running dev processes are not touched. Email sending is
turned off and the push subscriptions removed in the copy, so no real message goes out.

    GEORGE_HOME_USER=<admin email> GEORGE_HOME_PASSWORD=<password> python tests/failover_smoke.py [--browser [--headed]]

With --browser a Chrome page (Playwright) follows it like a user: the "connection lost" banner, the move to the
new central's address, the big alert of the unreachable controller, and the handover with the button.

Steps: start -> every controller online and the standbys have a data copy -> kill the central -> a standby takes
over (time measured), the same browser session still works and the old central is shown offline -> the old
central comes back as a controller -> planned handover back to it.
"""

import http.cookiejar
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OFFSET = 1000
USER = os.environ.get("GEORGE_HOME_USER", "dev@george-home.local")
PASSWORD = os.environ.get("GEORGE_HOME_PASSWORD")


def step(text):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), text), flush=True)


def prepare(folder):
    config = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
    for key in ("central_port", "websocket_port"):
        config[key] += OFFSET
    config["central_url"] = "http://127.0.0.1:%s" % config["central_port"]
    for item in config["cluster"]["nodes"]:
        for key in ("central_port", "websocket_port", "node_port"):
            item[key] += OFFSET
    (folder / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    for name in (config["secrets_file"], config.get("mail_key_file", "mail-secret.key")):
        if (ROOT / name).exists():
            shutil.copy2(ROOT / name, folder / name)
    source, db = sqlite3.connect(ROOT / config["database_file"]), sqlite3.connect(folder / config["database_file"])
    try:
        source.backup(db)
        with db:
            db.execute("UPDATE mail_settings SET data = ?, password = NULL", (json.dumps({"provider": "off"}),))
            db.execute("DELETE FROM push_subscriptions")
            db.execute("DROP TABLE IF EXISTS cluster_state")
    finally:
        source.close()
        db.close()
    if (ROOT / config["mock_state_dir"]).is_dir():
        shutil.copytree(ROOT / config["mock_state_dir"], folder / config["mock_state_dir"])
    return config


class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, port, path, data=None, timeout=3):
        body = None if data is None else json.dumps(data).encode()
        request = urllib.request.Request("http://127.0.0.1:%s%s" % (port, path), data=body,
                                         headers={"Content-Type": "application/json"})
        with self.opener.open(request, timeout=timeout) as response:
            return json.load(response)


def ping(client, port):
    try:
        return client.call(port, "/api/ping", timeout=1)
    except (OSError, ValueError):
        return None


def wait(what, check, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            value = check()
        except (OSError, ValueError, urllib.error.URLError):
            value = None
        if value:
            return value
        time.sleep(0.3)
    raise AssertionError("Timed out: %s" % what)


def main():
    browser_check = "--browser" in sys.argv
    if not PASSWORD:
        raise SystemExit("Set GEORGE_HOME_PASSWORD (and GEORGE_HOME_USER) to the dev admin's login.")
    folder = Path(tempfile.mkdtemp(prefix="george-home-failover-"))
    processes = {}
    logs = []

    def start(label, *command):
        log = open(folder / ("%s.log" % label), "w", encoding="utf-8")
        logs.append(log)
        processes[label] = subprocess.Popen([sys.executable, "-u", *command, "--config", str(folder / "config.json")],
                                            cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
                                            env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    failures = 0
    playwright = browser = page = None
    try:
        config = prepare(folder)
        nodes = {item["id"]: item for item in config["cluster"]["nodes"]}
        central_id = config["central_edge_id"]
        others = [node_id for node_id in nodes if node_id != central_id]
        client = Client()
        step("Copy of the system in %s (ports +%d)" % (folder, OFFSET))
        start(central_id, "edge.py", "--id", central_id)
        time.sleep(1)
        for node_id in others:
            start(node_id, "edge.py", "--id", node_id)

        first_port = nodes[central_id]["central_port"]
        wait("the central answers", lambda: (ping(client, first_port) or {}).get("role") == "central", 20)
        client.call(first_port, "/api/login", {"email": USER, "password": PASSWORD})
        state = wait("every controller online", lambda: (lambda s: s if all(e["online"] for e in s["edges"]
                                                                              if e["id"] in nodes) else None)(
            client.call(first_port, "/api/state")), 20)
        step("1. Central on %s (epoch %s); controllers online: %s" % (
            state["cluster"]["central"], state["cluster"]["epoch"], ", ".join(e["id"] for e in state["edges"] if e["online"])))
        wait("data copies on the standbys", lambda: all(
            item.get("replica_at") for item in client.call(first_port, "/api/state")["cluster"]["nodes"]
            if item["id"] in others), 20)
        step("2. Both standby controllers have a copy of the central's data")
        if browser_check:
            from playwright.sync_api import expect, sync_playwright
            playwright = sync_playwright().start()
            browser = playwright.chromium.launch(channel="chrome", headless="--headed" not in sys.argv)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto("http://127.0.0.1:%s/" % first_port)
            page.get_by_role("textbox", name="Email", exact=True).fill(USER)
            page.get_by_role("textbox", name="Jelszó", exact=True).fill(PASSWORD)
            page.get_by_role("button", name="Bejelentkezés").click()
            expect(page.get_by_role("heading", name="Áttekintés", exact=True)).to_be_visible(timeout=15000)
            expect(page.get_by_text("Elérhetetlen vezérlő")).to_have_count(0)
            step("   browser: signed in on port %s, no alert" % first_port)
            time.sleep(2)  # changes reach the standbys within about a second; a sign-in just before a crash may not

        step("3. Killing the central's node (%s) ..." % central_id)
        killed_at = time.monotonic()
        processes[central_id].kill()
        wait("the old central is gone", lambda: ping(client, first_port) is None, 10)

        def new_central():
            for node_id in others:
                answer = ping(client, nodes[node_id]["central_port"])
                if answer and answer["role"] == "central":
                    return node_id
            return None

        if page:
            expect(page.get_by_text("Megszakadt a kapcsolat a központtal")).to_be_visible(timeout=5000)
            step("   browser: 'connection lost' banner shown")
        taker = wait("a standby takes over", new_central, 30)
        took = time.monotonic() - killed_at
        port = nodes[taker]["central_port"]
        step("4. %s took over the central role in %.1f s" % (taker, took))
        if page:
            page.wait_for_url("http://127.0.0.1:%s/**" % port, timeout=20000)
            alert = page.get_by_role("alert").filter(has_text="Elérhetetlen vezérlő: Otthon 2")
            expect(alert).to_be_visible(timeout=15000)
            expect(page.get_by_text("Központváltás:")).to_be_visible(timeout=5000)
            expect(page.get_by_text("Megszakadt a kapcsolat a központtal")).to_have_count(0)
            page.screenshot(path=str(folder / "failover-alert.png"))
            step("   browser: moved to port %s after %.1f s, still signed in; big alert and takeover note shown (%s)" % (
                port, time.monotonic() - killed_at, folder / "failover-alert.png"))

        def settled():
            current = client.call(port, "/api/state")
            online = {edge["id"]: edge["online"] for edge in current["edges"]}
            return current if all(online[node_id] for node_id in others) else None

        state = wait("the other controllers reconnect", settled, 20)
        ready = time.monotonic() - killed_at
        online = {edge["id"]: edge["online"] for edge in state["edges"]}
        step("5. Same session works on the new central; controllers back after %.1f s: %s" % (
            ready, ", ".join(node_id for node_id, up in online.items() if up)))
        if online.get(central_id):
            failures += 1
            step("   FAIL: the killed central's controller is shown online")
        else:
            step("   OK: %s is shown unreachable (offline)" % central_id)
        cluster = state["cluster"]
        if cluster["central"] != taker or cluster["reason"] != "failover" or cluster["previous"] != central_id:
            failures += 1
            step("   FAIL: cluster info %s" % cluster)
        else:
            step("   OK: cluster info says %s took over from %s (epoch %s)" % (taker, central_id, cluster["epoch"]))
        if took > 15:
            failures += 1
            step("   FAIL: the takeover took longer than 15 s")

        step("6. The old central comes back ...")
        start(central_id + "-again", "edge.py", "--id", central_id)
        state = wait("it rejoins as a controller", lambda: (lambda s: s if {e["id"]: e["online"] for e in s["edges"]}
                                                           .get(central_id) else None)(client.call(port, "/api/state")), 25)
        if (ping(client, first_port) or {}).get("role") == "central":
            failures += 1
            step("   FAIL: two centrals run at once")
        else:
            step("   OK: it runs as a controller; %s stays the central" % taker)
        wait("its data copy", lambda: next(item for item in client.call(port, "/api/state")["cluster"]["nodes"]
                                           if item["id"] == central_id).get("replica_at"), 20)

        step("7. Planned handover back to %s ..." % central_id)
        started = time.monotonic()
        if page:
            page.goto("http://127.0.0.1:%s/#/vezerlo/%s" % (port, central_id))
            make_central = page.get_by_role("button", name="Legyen ez a központ")
            expect(make_central).to_be_enabled(timeout=15000)
            make_central.click()
            page.get_by_role("dialog").get_by_role("button", name="Átadás").click()
            page.wait_for_url("http://127.0.0.1:%s/**" % first_port, timeout=25000)
            step("   browser: 'Legyen ez a központ' used on its page; page moved to port %s" % first_port)
        else:
            client.call(port, "/api/admin/cluster/handover", {"id": central_id}, timeout=20)
        wait("the handover", lambda: (ping(client, first_port) or {}).get("role") == "central", 20)
        state = wait("controllers on the original central", lambda: (lambda s: s if all(
            e["online"] for e in s["edges"] if e["id"] in nodes) else None)(client.call(first_port, "/api/state")), 20)
        step("   OK: %s is the central again after %.1f s (epoch %s, %s); all controllers online" % (
            state["cluster"]["central"], time.monotonic() - started, state["cluster"]["epoch"], state["cluster"]["reason"]))
        if ping(client, port) is not None:
            failures += 1
            step("   FAIL: the previous central still answers")
        if page:
            page.goto("http://127.0.0.1:%s/" % first_port)
            expect(page.get_by_role("heading", name="Áttekintés", exact=True)).to_be_visible(timeout=15000)
            expect(page.get_by_text("Elérhetetlen vezérlő")).to_have_count(0, timeout=15000)
            expect(page.get_by_text("Központváltás:")).to_have_count(0)
            step("   browser: overview without an alert or takeover note (a handover is not news)")
    except AssertionError as error:
        failures += 1
        step("FAIL: %s" % error)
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
