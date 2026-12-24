"""An invented Perecix Home for trying the move to HA: a real new home (its own central makes the databases and the first
account), with rooms, devices, scenes and automations put in as if they had been added.

    python boot/sample/home.py <folder> <the simulated devices' addresses: shelly hue cast>
"""

import json
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from boot.sample import rules  # noqa: E402
from controller.real_common import registry_path  # noqa: E402
from controller.real_devices import RealDevices  # noqa: E402
from tools import home_machine  # noqa: E402

ACCOUNT = {"email": "sample@example.com", "password": "only-a-sample-home", "language": "hu", "timezone": "Europe/Budapest"}


def devices(shelly, hue, cast):
    """(name in PH, room, kind, driver, address, ip, key, simulated)"""
    return [("Kitchen switch", "Kitchen", "switch", "shelly", "shellypro4pm-sample", shelly, "", 0),
            ("Hue bridge", "Living room", "lamp", "hue", "ecb5fafffe0a1b2c", hue, "sample-key", 0),
            ("Living room speaker", "Living room", "media_player", "cast", "aaaaaaaa000040008000000000000001", cast, "", 0),
            ("Relay off", "Bedroom", "switch", "shelly", "shelly1-sample", "10.77.0.99", "secret", 0),
            ("TV", "Living room", "tv", "androidtv", "sample-tv", "10.77.0.98", "{}", 0),
            ("Rocker", None, "baby_swing", "mamaroo", "AA:BB:CC:00:00:01", "", "", 0),
            ("Tried lamp", None, "lamp", "hue", "sim-1", "", "", 1)]


def first_account(path, port):
    """The home's own central runs until it has made its databases and the first account."""
    base = "http://127.0.0.1:%d" % port
    process = subprocess.Popen([sys.executable, str(ROOT / "central.py"), "--config", str(path)], cwd=ROOT,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/setup", timeout=4).close()
                break
            except (urllib.error.URLError, OSError):
                time.sleep(0.1)
        request = urllib.request.Request(base + "/api/setup", data=json.dumps(ACCOUNT).encode(),
                                         headers={"Content-Type": "application/json", "Origin": base})
        urllib.request.urlopen(request, timeout=5).close()
    finally:
        process.terminate()
        process.wait()


def make(folder, port, addresses=("10.77.0.11", "10.77.0.12", "10.77.0.13")):
    path, edge_id = home_machine.prepare(folder, port=port)
    config = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(dict(config, websocket_port=port + 1)), encoding="utf-8")
    first_account(path, port)
    registry = registry_path(path, config, edge_id)
    RealDevices(registry, None, log=lambda text: None, discovery=False).db.close()  # makes the controller's tables
    ids, reports = {}, []
    with closing(sqlite3.connect(registry)) as devices_db, closing(sqlite3.connect(path.parent / config["database_file"])) as home, devices_db, home:
        home.execute("INSERT INTO controller_names VALUES (?, 'Sample home')", (edge_id,))
        for number, (name, room, kind, driver, address, ip, key, simulated) in enumerate(devices(*addresses), 1):
            device_id = "d-%012d" % number
            devices_db.execute("""INSERT INTO devices (id, name, kind, driver, address, ip, version, key, added_at, simulated)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (device_id, "original name", kind, driver, address, ip, driver, key, number, simulated))
            home.execute("INSERT INTO device_settings (target, device_id, name) VALUES (?, ?, ?)", (edge_id, device_id, name))
            home.execute("INSERT INTO channel_settings (target, device_id, channel, tags) VALUES (?, ?, 1, ?)",
                         (edge_id, device_id, json.dumps([room, "Christmas"] if room else [], ensure_ascii=False)))
            ids[name] = device_id
            if name != "Relay off":  # it was never reached
                reports.append({"id": device_id, "name": name, "kind": kind, "on": False, "online": True, "channels": rules.channels(driver)})
        home.execute("INSERT OR REPLACE INTO edges (id, seen, devices) VALUES (?, 0, ?)", (edge_id, json.dumps(reports)))
        owner = home.execute("SELECT id FROM users").fetchone()[0]
        scenes, automations = rules.make(edge_id, ids)
        home.executemany("INSERT INTO scenes (id, name, actions, created_at, updated_at, owner_id, shared) VALUES (?, ?, ?, ?, 0, ?, 1)",
                         [(key, name, json.dumps(actions), number, owner) for number, (key, name, actions) in enumerate(scenes)])
        home.executemany("""INSERT INTO automations (id, name, enabled, trigger, actions, created_at, updated_at, owner_id)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)""", [(key, name, enabled, json.dumps(trigger), json.dumps(actions), number, owner)
                                              for number, (key, name, enabled, trigger, actions) in enumerate(automations)])
    return path


if __name__ == "__main__":
    print(make(sys.argv[1], 18190, sys.argv[2:5] or ("10.77.0.11", "10.77.0.12", "10.77.0.13")))
