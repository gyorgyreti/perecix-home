"""A Home Assistant's own backup -> the home in it: its rooms, and the devices we can add from it without asking anything.

The backup is a tar with backup.json and homeassistant.tar(.gz) in it, which can be tens of gigabytes (recordings, a
database). So it is read while it arrives and never stored: only a few of its registry files are kept, in memory, and what
is not known is left out. Nothing in it is run, unpacked to the disk or trusted: a wrong shape is an error.

A protected backup is encrypted. Home Assistant decrypts it when it is downloaded from its own page, so that is asked for.
"""

import json
import re
import secrets
import tarfile
import threading
import time
from pathlib import Path

from server import ha_rules

REGISTRIES = ("core.config", "core.config_entries", "core.area_registry", "core.device_registry")
MORE = (*ha_rules.REGISTRIES, *ha_rules.FILES)  # for its scenes and automations; a home without them is a home too
MAX_REGISTRY = 32 * 1024 * 1024
MAX_DEVICES, MAX_ROOMS = 1000, 200
LEFT_BY_DRIVE = "ha-home.json"  # boot/drive/switch.py
KEPT_SECONDS = 60 * 60  # the devices' keys are in what is kept
HOST = re.compile(r"[A-Za-z0-9.\-:]{1,120}")

# Another integration of HA -> why its devices need their user (the texts are the web UI's).
BY_USER = {"tuya": "maker_account", "localtuya": "maker_account", "tplink": "maker_account", "xiaomi_miio": "maker_account",
           "xiaomi_home": "maker_account", "midea_ac_lan": "maker_account", "androidtv_remote": "pair_again",
           "androidtv": "pair_again", "ecowitt": "set_on_device", "homewizard": "add_by_address", "dsmr": "add_by_address",
           "solarman": "add_by_address"}
RADIO = {"zha", "mqtt", "zwave_js", "matter", "thread", "otbr", "homekit_controller"}


class BadBackup(ValueError):
    """What is wrong with the file: not_a_backup, encrypted_backup or no_home_in_backup."""


class Body:
    """A request's body as a file to read from, to its end and no further."""

    def __init__(self, file, length):
        self.file, self.left = file, length

    def read(self, size=-1):
        wanted = self.left if size is None or size < 0 else min(size, self.left)
        data = self.file.read(wanted) if wanted else b""
        self.left = self.left - len(data) if data else 0
        return data

    def finish(self):
        """Whether the rest arrived too (thrown away)."""
        try:
            while self.left:
                self.read(1 << 20)
        except OSError:
            return False
        return True


def _members(archive):
    """The members of a tar read as a stream; one that is cut or broken is told as a wrong file."""
    while True:
        try:
            member = archive.next()
        except (tarfile.TarError, EOFError, OSError) as error:
            raise BadBackup("not_a_backup") from error
        if member is None:
            return
        yield member


def read_registries(stream):
    """The registry files of the backup in this stream: {name: its "data"}."""
    try:
        outer = tarfile.open(fileobj=stream, mode="r|")
    except (tarfile.TarError, EOFError) as error:
        raise BadBackup("not_a_backup") from error
    described = False
    for member in _members(outer):
        name = member.name.removeprefix("./")
        if name == "backup.json" and member.isfile() and member.size <= MAX_REGISTRY:
            about = _json(outer.extractfile(member).read())
            described = True
            if about.get("protected") is True:
                raise BadBackup("encrypted_backup")
        elif name in ("homeassistant.tar.gz", "homeassistant.tar") and member.isfile():
            return _inner(outer.extractfile(member), "r|gz" if name.endswith(".gz") else "r|")
    raise BadBackup("no_home_in_backup" if described else "not_a_backup")


class Begun:
    """A stream whose first bytes were looked at already."""

    def __init__(self, first, stream):
        self.first, self.stream = first, stream

    def read(self, size=-1):
        if size < 0:
            return self.first + self.stream.read()
        head, self.first = self.first[:size], self.first[size:]
        return head + (self.stream.read(size - len(head)) if size > len(head) else b"")


def _inner(stream, mode):
    found = {}
    try:
        first = stream.read(2)
    except (tarfile.TarError, EOFError, OSError) as error:
        raise BadBackup("not_a_backup") from error
    if mode == "r|gz" and first != b"\x1f\x8b":
        raise BadBackup("encrypted_backup" if first else "not_a_backup")  # an older protected one does not say so
    stream = Begun(first, stream)
    try:
        inner = tarfile.open(fileobj=stream, mode=mode)
    except (tarfile.TarError, EOFError, OSError) as error:
        raise BadBackup("not_a_backup" if mode == "r|gz" else "encrypted_backup") from error
    for member in _members(inner):
        folder, _, name = member.name.removeprefix("./").rpartition("/")
        if name in place_of(folder.removeprefix("data").removeprefix("/")) and folder.partition("/")[0] == "data" \
                and member.isfile() and member.size <= MAX_REGISTRY:
            found[name] = kept(name, inner.extractfile(member).read())
            if len(found) == len(REGISTRIES) + len(MORE):
                break
    if not all(isinstance(found.get(name), dict) for name in REGISTRIES[1:]):
        raise BadBackup("no_home_in_backup")
    return found


def place_of(folder):
    """The files we read of a folder of Home Assistant's configuration ("" is its own)."""
    return (*REGISTRIES, *ha_rules.REGISTRIES) if folder == ".storage" else ha_rules.FILES if folder == "" else ()


def kept(name, raw):
    """What we keep of such a file: only what is needed of the big ones; a rules' file that is not one is nothing."""
    if name in ha_rules.FILES:
        return raw.decode("utf-8", "replace") if len(raw) <= ha_rules.MAX_FILE else None
    if name in REGISTRIES:
        return _json(raw).get("data")
    try:
        return ha_rules.slim(name, _json(raw).get("data"))
    except (BadBackup, TypeError, AttributeError, KeyError):
        return None


def _json(raw):
    try:
        value = json.loads(raw)
    except ValueError as error:
        raise BadBackup("not_a_backup") from error
    if not isinstance(value, dict):
        raise BadBackup("not_a_backup")
    return value


def _items(registry, key):
    value = registry.get(key) if isinstance(registry, dict) else None
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _text(value, limit=80):
    """A name as our own names may be; None when nothing is left of it."""
    return "".join(char for char in value if ord(char) >= 32).strip()[:limit].strip() or None if isinstance(value, str) else None


def _way(domain, entry, device):
    """What our controller needs to add this device, or None."""
    data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
    host = data.get("host") if isinstance(data.get("host"), str) and HOST.fullmatch(data["host"]) else None
    ids = [str(pair[1]) for pair in device.get("identifiers") or [] if isinstance(pair, list) and len(pair) == 2 and pair[0] == domain]
    plain = [value.replace("-", "").replace(":", "").lower() for value in ids]
    if domain == "hue" and host and isinstance(data.get("api_key"), str):
        bridge = str(entry.get("unique_id") or "").lower()
        bridge = bridge[:6] + "fffe" + bridge[6:] if re.fullmatch(r"[0-9a-f]{12}", bridge) else bridge
        return {"driver": "hue", "host": host, "address": bridge, "key": data["api_key"]} \
            if re.fullmatch(r"[0-9a-f]{16}", bridge) else None
    if domain == "shelly" and host:
        password = data.get("password")
        return {"driver": "shelly", "host": host, **({"key": password} if isinstance(password, str) and password else {})}
    if domain == "cast":
        address = next((value for value in plain if re.fullmatch(r"[0-9a-f]{32}", value)), None)
        hosts = [item for item in data.get("known_hosts") or [] if isinstance(item, str) and HOST.fullmatch(item)]
        # Its address is told only when there is no doubt whose it is; otherwise it has to be heard on the network.
        alone = len(hosts) == 1 and device.get("alone")
        return {"driver": "cast", "address": address, **({"host": hosts[0]} if alone else {}),
                **({"model": device["model"]} if isinstance(device.get("model"), str) else {})} if address else None
    if domain == "gree":
        address = next((value for value in plain if re.fullmatch(r"[0-9a-f]{12}", value)), None)
        return {"driver": "gree", "address": address} if address else None
    if domain == "onvif" and host:
        port = data.get("port")
        account = {name: data[name] for name in ("username", "password") if isinstance(data.get(name), str) and data[name]}
        return {"driver": "onvif", "host": "%s:%d" % (host, port) if type(port) is int and port != 80 else host,
                **({"key": json.dumps(account)} if len(account) == 2 else {})}
    if domain in ("fronius", "goodwe") and host:
        return {"driver": domain, "host": host}
    return None


def home_of(registries):
    """{"name", "rooms": [name], "devices": [{"name", "room", "integration", "way" or "reason"}]}: each device once, the
    ones HA made for its own services and those behind a bridge (they come with it) left out."""
    areas = {area.get("id"): _text(area.get("name"), 40) for area in _items(registries["core.area_registry"], "areas")[:MAX_ROOMS]}
    entries = {entry.get("entry_id"): entry for entry in _items(registries["core.config_entries"], "entries")}
    listed = []
    for device in _items(registries["core.device_registry"], "devices"):
        entry_id = device.get("primary_config_entry") or device.get("config_entry_id") or next(iter(device.get("config_entries") or []), None)
        entry = entries.get(entry_id)
        if entry is None or entry.get("disabled_by") or device.get("disabled_by") or device.get("entry_type") == "service":
            continue
        if device.get("via_device_id") and entry.get("domain") not in RADIO:
            continue
        if entry.get("domain") == "hue" and not _is_bridge(entry, device):
            continue
        listed.append((entry, device))
    casts = sum(entry.get("domain") == "cast" for entry, _ in listed)
    devices, seen, places = [], set(), {}
    for entry, device in listed[:MAX_DEVICES]:
        domain = str(entry.get("domain"))
        name = _text(device.get("name_by_user")) or _text(device.get("name")) or _text(entry.get("title")) or domain
        way = _way(domain, entry, {**device, "alone": casts == 1})
        mark = json.dumps(way, sort_keys=True) if way else None
        if mark and mark in seen:
            continue
        seen.add(mark)
        if way:  # a bridge's lamps and a relay's parts are its entry's; a player or an air conditioner is one of many in its entry
            places[entry.get("entry_id"), device.get("id") if domain in ("cast", "gree") else None] = len(devices)
        reason = None if way else "radio" if domain in RADIO else BY_USER.get(domain, "not_in_ph")
        devices.append({"name": name, "room": areas.get(device.get("area_id")), "integration": domain[:60],
                        **({"way": way} if way else {"reason": reason})})
    config = registries.get("core.config") or {}
    return {"name": _text(config.get("location_name"), 60), "devices": devices,
            "rooms": sorted({name for name in areas.values() if name}), "rules": ha_rules.of_home(registries, places)}


def outlook(home):
    """What will surely stay of its scenes and automations, and what will be tried."""
    return ha_rules.outlook(home["rules"], {index: device["way"]["driver"] for index, device in enumerate(home["devices"]) if "way" in device})


def _is_bridge(entry, device):
    unique = str(entry.get("unique_id") or "").lower()
    short = {str(pair[1]).lower().replace("fffe", "", 1) for pair in device.get("identifiers") or []
             if isinstance(pair, list) and len(pair) == 2}
    return unique.replace("fffe", "", 1) in short


class Imports:
    """The homes read from backups, kept for an hour for the admin who sent them; their keys never go to the browser."""

    def __init__(self, now=time.monotonic):
        self.now, self.lock, self.kept = now, threading.Lock(), {}

    def read(self, user_id, stream):
        return self._keep(user_id, home_of(read_registries(stream)))

    def _keep(self, user_id, home, path=None):
        with self.lock:
            self._forget_old()
            self.kept = {key: item for key, item in self.kept.items() if item["user"] != user_id}  # one each
            key = secrets.token_urlsafe(16)
            self.kept[key] = {"user": user_id, "until": self.now() + KEPT_SECONDS, "home": home, "path": path, "added": {}}
        return {"id": key, "name": home["name"], "rooms": home["rooms"], "rules": outlook(home), "devices": [
            {"name": device["name"], "room": device["room"], "integration": device["integration"],
             **({"reason": device["reason"]} if "reason" in device else {})} for device in home["devices"]]}

    def waiting(self, user_id, folder):
        """The home that the boot drive left beside this one's data when it changed Home Assistant for it, or None."""
        path = Path(folder) / LEFT_BY_DRIVE
        try:
            registries = _json(path.read_bytes()) if path.stat().st_size <= MAX_REGISTRY else {}
            home = home_of({name: registries[name] for name in REGISTRIES[1:]} | {name: registries.get(name) for name in ("core.config", *MORE)})
        except (OSError, KeyError, TypeError, BadBackup):
            return None
        return self._keep(user_id, home, path)

    def device(self, user_id, key, index):
        """The device with its way in, or None: unknown, too old, somebody else's, or one that needs its user."""
        with self.lock:
            self._forget_old()
            item = self.kept.get(key) if isinstance(key, str) else None
            devices = item["home"]["devices"] if item and item["user"] == user_id else []
            return devices[index] if type(index) is int and 0 <= index < len(devices) and "way" in devices[index] else None

    def added(self, user_id, key, index, target, device_id):
        """Where a device of the home got to: its scenes and automations need it."""
        with self.lock:
            if key in self.kept and self.kept[key]["user"] == user_id:
                self.kept[key]["added"][index] = (target, device_id)

    def rules(self, user_id, key):
        """(the home, its devices added so far: {index: (target, device id)}), or None as in device()."""
        with self.lock:
            self._forget_old()
            item = self.kept.get(key) if isinstance(key, str) else None
            return (item["home"], dict(item["added"])) if item and item["user"] == user_id else None

    def end(self, user_id, key):
        with self.lock:
            if isinstance(key, str) and self.kept.get(key, {}).get("user") == user_id:
                path = self.kept.pop(key)["path"]
                if path:
                    path.unlink(missing_ok=True)  # taken over: the devices' keys have no more business there

    def _forget_old(self):
        self.kept = {key: item for key, item in self.kept.items() if item["until"] > self.now()}
