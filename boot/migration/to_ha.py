"""PH -> HA: what a Perecix Home holds, as the plan the one-time integration beside it (perecix_import/) carries out in a
new Home Assistant.

    python -m boot.migration.to_ha <folder of the home's config.json> <folder of the new HA's configuration>

Moves: the home's name, place, time zone and language, its rooms, each device that Home Assistant can set up without its
user, and the scenes and automations that mean the same there (rules.py). The others are named with the reason, so the
user knows what is left. Passwords of accounts do not move (docs/dev/boot.md). The plan holds the devices' keys: it is readable for its owner only, and the integration
deletes it at the end.
"""

import argparse
import json
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from boot.migration.rules import Rules
from controller.real_common import registry_path
from controller.shared import load_config
from server.automation_rules import DEFAULT_LOCATION

HERE = Path(__file__).resolve().parent
FORMAT = 1
CONFIGURATION = "default_config:\n\nautomation: !include automations.yaml\nscript: !include scripts.yaml\nscene: !include scenes.yaml\n\n"


def _account(key):
    """A device's account, kept as JSON ({"username", "password"}); nothing when it has none."""
    try:
        account = json.loads(key or "")
    except ValueError:
        return {}
    return {name: account[name] for name in ("username", "password") if isinstance(account.get(name), str)} \
        if isinstance(account, dict) else {}


# Each driver's way into HA: device row -> the entry (what HA's own pages ask, in its steps, or its ready data).
def _shelly(device):
    answers = {"user": {"device": "manual"}, "user_manual": {"host": device["ip"], "port": 80}}
    if device["key"]:
        answers["credentials"] = {"username": "admin", "password": device["key"]}
    return {"domain": "shelly", "answers": answers}


def _hue(device):
    # The bridge knows the key already: no button press. HA's pages cannot take one, so it goes in as ready data.
    return {"domain": "hue", "version": 1, "unique_id": device["address"].lower(), "title": device["name"],
            "data": {"host": device["ip"], "api_key": device["key"], "api_version": 2}}


def _tapo(device):
    account = _account(device["key"])
    return {"domain": "tplink", "answers": {"user": {"host": device["ip"]}, **({"user_auth_confirm": account} if account else {})}}


def _onvif(device):
    host, _, port = device["ip"].partition(":")
    return {"domain": "onvif", "answers": {
        "user": {"auto": False},
        "configure": {"host": host, "port": int(port) if port.isdigit() else 80, **_account(device["key"])}}}


WAYS = {
    "shelly": _shelly, "hue": _hue, "tapo": _tapo, "onvif": _onvif,
    "fronius": lambda device: {"domain": "fronius", "answers": {"user": {"host": device["ip"]}}},
    "goodwe": lambda device: {"domain": "goodwe", "answers": {"user": {"host": device["ip"]}}},
}
# One HA entry for all the devices of the driver: HA finds them on the network by itself.
TOGETHER = {
    "cast": lambda devices: {"domain": "cast", "answers": {"config": {"known_hosts": sorted({item["ip"] for item in devices if item["ip"]})}}},
    "gree": lambda devices: {"domain": "gree", "answers": {"confirm": {}}},
}
# HA has it, but only its user can set it up (a code on the TV's screen, the maker's account, the device's own page).
BY_USER = {"androidtv": "pair_again", "tuya": "maker_account", "ecowitt": "set_on_device", "esphome_proxy": "found_by_ha", "p1": "add_by_address"}


def _rows(path, sql, table=None):
    """The rows of a query; none when the home is older than its `table`."""
    with closing(sqlite3.connect("file:%s?mode=ro" % Path(path).as_posix(), uri=True)) as db:
        db.row_factory = sqlite3.Row
        if table and not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone():
            return []
        return [dict(row) for row in db.execute(sql)]


def read_home(config_path):
    """The home's rooms, devices (each with its own name and room), scenes and automations as the user sees them."""
    config = load_config(config_path)
    folder = Path(config_path).resolve().parent / config.get("data_dir", ".")
    central = folder / config["database_file"]
    # A place is a tag here, on a device's channels. HA has one area for a device: its first tag, of its first channel
    # that has one. Which tag is a room and which is not (e.g. "Christmas") nobody has told, so the others are left.
    rooms, tags = {}, {}
    for row in _rows(central, "SELECT target, device_id, channel, tags FROM channel_settings ORDER BY channel"):
        tags[row["target"], row["device_id"], row["channel"]] = json.loads(row["tags"] or "[]")
        for tag in json.loads(row["tags"] or "[]")[:1]:
            rooms.setdefault((row["target"], row["device_id"]), tag)
    settings = {(row["target"], row["device_id"]): row for row in _rows(central, "SELECT * FROM device_settings")}
    names = {row["id"]: row["name"] for row in _rows(central, "SELECT id, name FROM controller_names")}
    languages = _rows(central, "SELECT value FROM user_preferences JOIN users ON users.id = user_id "
                               "WHERE key = 'language' AND role = 'admin' ORDER BY users.created_at LIMIT 1")
    zone = folder / "timezone"
    # What each device can do is in its controller's last report.
    reported = {(row["id"], device.get("id")): device.get("channels") for row in _rows(central, "SELECT id, devices FROM edges")
                for device in json.loads(row["devices"] or "[]")}
    devices = []
    for edge_id in config["edge_ids"]:
        path = registry_path(config_path, config, edge_id)
        for row in _rows(path, "SELECT * FROM devices ORDER BY added_at") if Path(path).exists() else []:
            given = settings.get((edge_id, row["id"]), {})
            devices.append({**row, "target": edge_id, "name": given.get("name") or row["name"], "room": rooms.get((edge_id, row["id"])),
                            "channels": reported.get((edge_id, row["id"])) or []})
    admins = {row["id"] for row in _rows(central, "SELECT id FROM users WHERE role = 'admin'")}
    scenes = [{"id": row["id"], "name": row["name"], "actions": json.loads(row["actions"])}
              for row in _rows(central, "SELECT * FROM scenes ORDER BY created_at, id", "scenes")]
    automations = [{"id": row["id"], "name": row["name"], "enabled": bool(row["enabled"]), "trigger": json.loads(row["trigger"]),
                    "actions": json.loads(row["actions"]), "loop_limit": row.get("loop_limit"), "owner_is_admin": row.get("owner_id") in admins}
                   for row in _rows(central, "SELECT * FROM automations ORDER BY created_at, id", "automations")]
    origins = _rows(central, "SELECT value FROM central_settings WHERE key = 'ha_origins'", "central_settings")
    place = _rows(central, "SELECT value FROM central_settings WHERE key = 'location'", "central_settings")
    # Without a place of its own the home counts the sun of the default one: its automations go on by that.
    sun = any(item["trigger"]["type"] == "sun" for item in automations)
    return {"scenes": scenes, "automations": automations, "tags": tags, "origins": json.loads(origins[0]["value"]) if origins else {},
            "location": json.loads(place[0]["value"]) if place else dict(DEFAULT_LOCATION) if sun else None,
            "location_name": names.get(config.get("central_edge_id")), "rooms": sorted({device["room"] for device in devices if device["room"]}), "devices": devices,
            "language": json.loads(languages[0]["value"]) if languages else "en",
            "time_zone": zone.read_text(encoding="utf-8").strip() if zone.exists() else None}


def plan(home):
    entries, left_out, together, places = [], [], {}, {}
    for device in home["devices"]:
        named = {"name": device["name"], "room": device["room"]}
        if device["simulated"]:
            left_out.append({**named, "reason": "simulated"})
        elif device["driver"] in TOGETHER:
            together.setdefault(device["driver"], []).append(device)
        elif device["driver"] in WAYS and device["ip"]:
            # A bridge's entry holds its lamps too, so the bridge itself is told by its id.
            own = {"identifier": device["address"]} if device["driver"] == "hue" else {}
            entries.append({**WAYS[device["driver"]](device), "devices": [{**named, **own}]})
            places[device["target"], device["id"]] = len(entries) - 1, None
        else:
            left_out.append({**named, "reason": BY_USER.get(device["driver"], "not_in_ha")})
    for driver, devices in together.items():
        entries.append({**TOGETHER[driver](devices), "devices": [
            {"name": device["name"], "room": device["room"], "identifier": device["address"]} for device in devices]})
        places.update({(device["target"], device["id"]): (len(entries) - 1, device["address"]) for device in devices})
    return {"format": FORMAT, **{key: home[key] for key in ("location_name", "location", "time_zone", "language", "rooms")},
            "entries": entries, "left_out": left_out, "rules": Rules(home, places).all()}


def write(import_plan, folder, returning=False):
    """Puts the plan and the integration into a new HA's configuration folder. One that is in use is refused, unless it is
    `returning` from its backup: then it keeps its own settings and devices, and gets what is new."""
    folder = Path(folder)
    if returning:
        import_plan = {**import_plan, "returning": True}
    elif (folder / ".storage").exists():
        raise ValueError("This Home Assistant is in use already: only a new one can take a home")
    (folder / "custom_components").mkdir(parents=True, exist_ok=True)
    shutil.copytree(HERE / "perecix_import", folder / "custom_components" / "perecix_import", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    for name, text in (("automations.yaml", "[]\n"), ("scenes.yaml", "[]\n"), ("scripts.yaml", "")):
        if not (folder / name).exists():
            (folder / name).write_text(text, encoding="utf-8")
    configuration = folder / "configuration.yaml"
    text = configuration.read_text(encoding="utf-8") if configuration.exists() else CONFIGURATION
    if "perecix_import:" not in text.splitlines():
        configuration.write_text(text.rstrip("\n") + "\n\nperecix_import:\n", encoding="utf-8")
    path = folder / "perecix_import.json"
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump(import_plan, file, ensure_ascii=False, indent=1)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("home")
    parser.add_argument("target")
    args = parser.parse_args()
    made = plan(read_home(Path(args.home) / "config.json"))
    write(made, args.target)
    print("%d rooms, %d devices to set up, %d left to the user, %d scenes and automations to make, %d left" % (
        len(made["rooms"]), sum(len(entry["devices"]) for entry in made["entries"]), len(made["left_out"]),
        len(made["rules"]["scenes"]) + len(made["rules"]["automations"]), len(made["rules"]["left"])))


if __name__ == "__main__":
    main()
