"""What an AI may do with each function of each device: allow, confirm (the user approves it in Perecix Home) or deny.

Where a level comes from, the last one wins:
1. the capability catalogue (`drivers/_core/catalog.json`, each capability's "ai"; per device class under "classes"),
2. the driver (a capability's "ai" option in its models.json: "moves a baby", "a gas valve"),
3. an admin (per device, channel and function; for a general output what is plugged into it).

A level is given for reading ("read"), for changing ("write") and, where it differs, for switching off, stopping or
closing ("off": a swing may be stopped, a gas valve closed, but not the other way). A protected device's functions
are never "allow" for an AI. The central checks every command coming with an AI token against this before it goes
to the controller (central.py, routes/devices.py); the AI's own good will is not relied on.
"""

import json
import time

from drivers._core import legacy
from drivers._core.catalog import default_catalog

LEVELS = ("allow", "confirm", "deny")
RANK = {"allow": 0, "confirm": 1, "deny": 2}
# What is plugged into a general output (a plug, a relay) -> the level it suggests for switching it.
PLUGGED = {"light": "allow", "decoration": "allow", "fan": "allow", "media": "allow", "charger": "allow",
           "heater": "confirm", "kettle": "deny", "iron": "deny", "pump": "confirm", "computer": "confirm",
           "medical": "deny", "other": "confirm"}
OFF_ACTIONS = {"stop", "pause", "close", "return_home", "sleep"}
PRIVATE_READS = ("camera",)  # a picture is read through its own path, not with the state


def strictest(*levels):
    return max((level for level in levels if level), key=lambda level: RANK[level], default="allow")


def _merge(*specs):
    merged = {}
    for spec in specs:
        if isinstance(spec, dict):
            merged.update({key: value for key, value in spec.items() if key != "classes"})
    return merged


def base(item, catalog=None):
    """The catalogue's and the driver's level for a capability instance: {"read", "write", "off"?, "reason"}."""
    catalog = catalog or default_catalog()
    kind = item.type.split(":", 1)[0] if item.type.startswith("sensor:") else item.type
    spec = (catalog.capabilities.get(kind) or {}).get("ai") or {}
    by_class = (spec.get("classes") or {}).get(item.device_class or "") if isinstance(spec.get("classes"), dict) else None
    driver = item.options.get("ai") if isinstance(item.options, dict) else None
    merged = _merge({"read": "allow", "write": "confirm", "reason": "setting"}, spec, by_class, driver)
    return merged


def writable(item, catalog=None):
    """Whether anything of the capability can be set or done (a reading cannot: it has only a read level)."""
    catalog = catalog or default_catalog()
    kind = item.type.split(":", 1)[0] if item.type.startswith("sensor:") else item.type
    spec = catalog.capabilities.get(kind) or {}
    if spec.get("generic"):
        return "write" in (item.options.get("access") or ["read"]) or kind == "button"
    return bool(spec.get("actions")) or any("write" in (prop.get("access") or [])
                                            for prop in (spec.get("properties") or {}).values())


def is_off(item, command):
    """Whether a capability command switches off, stops or closes (the safe direction)."""
    if "action" in command:
        return command["action"] in OFF_ACTIONS
    values = command.get("set") or {}
    if not values:
        return False
    if item.type in ("binary",):
        return values.get("value") is False
    return values.get("on") is False and set(values) == {"on"}


class AiPolicy:
    """The admins' AI levels (stored) and the effective level of a command, a reading or a scene."""

    def __init__(self, db, lock, now=time.time):
        self.db, self.lock, self.now = db, lock, now

    def initialize(self):
        with self.lock, self.db:
            # An admin's level for one function (capability "<type>#<instance>") of a channel; capability "" holds
            # what is plugged into a general output (the whole channel).
            self.db.execute("""CREATE TABLE IF NOT EXISTS ai_policy (
                target TEXT NOT NULL, device_id TEXT NOT NULL, channel INTEGER NOT NULL, capability TEXT NOT NULL,
                write TEXT, read TEXT, plugged TEXT, updated_by TEXT, updated_at REAL NOT NULL,
                PRIMARY KEY (target, device_id, channel, capability))""")
            # The admins' switches for every AI (e.g. whether an AI may propose scenes and automations).
            self.db.execute("""CREATE TABLE IF NOT EXISTS ai_options (key TEXT PRIMARY KEY, value TEXT NOT NULL,
                updated_by TEXT, updated_at REAL NOT NULL)""")
            # Before 0.103: a camera's "read" was its picture; now the picture has its own row ("camera#1:picture").
            for row in self.db.execute("""SELECT * FROM ai_policy WHERE capability LIKE 'camera#%'
                    AND capability NOT LIKE '%:picture' AND read IS NOT NULL""").fetchall():
                self.db.execute("""INSERT OR IGNORE INTO ai_policy (target, device_id, channel, capability, read, updated_by,
                    updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)""", (row["target"], row["device_id"], row["channel"],
                                                                   row["capability"] + ":picture", row["read"], row["updated_by"], row["updated_at"]))
                self.db.execute("""UPDATE ai_policy SET read = NULL WHERE target = ? AND device_id = ? AND channel = ?
                    AND capability = ?""", (row["target"], row["device_id"], row["channel"], row["capability"]))

    OPTIONS = {"propose": True}  # an AI may propose scenes and automations (each one approved by its user)

    def options(self):
        with self.lock:
            stored = {row["key"]: json.loads(row["value"]) for row in self.db.execute("SELECT key, value FROM ai_options")}
        return {key: stored.get(key, default) for key, default in self.OPTIONS.items()}

    def set_option(self, key, value, user_id=None):
        if key not in self.OPTIONS or type(value) is not type(self.OPTIONS[key]):
            raise ValueError("unknown option or wrong value")
        with self.lock, self.db:
            self.db.execute("""INSERT INTO ai_options (key, value, updated_by, updated_at) VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_by = excluded.updated_by,
                updated_at = excluded.updated_at""", (key, json.dumps(value), user_id, self.now()))

    def _rows(self, target, device_id):
        with self.lock:
            rows = self.db.execute("SELECT * FROM ai_policy WHERE target = ? AND device_id = ?", (target, device_id)).fetchall()
        return {(row["channel"], row["capability"]): dict(row) for row in rows}

    def levels(self, target, device, channel, item, rows=None):
        """{"read", "write", "off", "reason", "source", "plugged", "unset"} of one capability instance."""
        rows = self._rows(target, device["id"]) if rows is None else rows
        found = base(item)
        source = "driver" if isinstance(item.options.get("ai"), dict) else "default"
        general = item.type == "switch" and (item.device_class or "generic") in ("outlet", "generic")
        whole = rows.get((channel, "")) or {}
        plugged = whole.get("plugged")
        write, read, off = found.get("write", "confirm"), found.get("read", "allow"), found.get("off")
        if general and plugged in PLUGGED:
            write, off, source = PLUGGED[plugged], None, "plugged"
        default_write, default_read = write, read  # what it would be without the admin's own word
        own = rows.get((channel, "%s#%d" % (item.type, item.instance))) or {}
        # A camera's picture: its own level (seeing the picture is not reading the camera's on/off state).
        default_picture = found.get("picture") if item.type == "camera" else None
        own_picture = (rows.get((channel, "%s#%d:picture" % (item.type, item.instance))) or {}).get("read")
        picture = own_picture if own_picture in LEVELS else default_picture
        if own.get("write") in LEVELS:
            write, off, source = own["write"], None, "admin"
        if own.get("read") in LEVELS:
            read, source = own["read"], "admin"
        if device.get("protected"):  # a protected device: never without the user
            write = strictest(write, "confirm")
            off = strictest(off, "confirm") if off else None
        if device.get("protected"):
            default_write = strictest(default_write, "confirm")
        return {"read": read, "write": write, "off": off if off != write else None, "reason": found.get("reason"),
                "default_write": default_write, "default_read": default_read,
                **({"picture": picture, "default_picture": default_picture, "own_picture": own_picture in LEVELS}
                   if default_picture else {}),
                "own_write": own.get("write") in LEVELS, "own_read": own.get("read") in LEVELS,
                "source": source, "plugged": plugged if general else None, "unset": general and plugged is None
                and source == "default", "general": general,
                "safety": found.get("reason") == "safety"}

    def command_level(self, target, device, command):
        """(level, the capability's levels, its address) of one of today's commands for a device."""
        address = command_address(device, command)
        if address is None:  # a command the model cannot read is not let through for an AI
            return "deny", {"reason": "unknown"}, None
        channel, kind, instance, capability_command = address
        item = next((item for each in legacy.describe(device).channels if each.index == channel
                     for item in each.capabilities if item.type == kind and item.instance == instance), None)
        if item is None:
            return "deny", {"reason": "unknown"}, None
        levels = self.levels(target, device, channel, item)
        level = levels["off"] if levels["off"] and is_off(item, capability_command) else levels["write"]
        return level, levels, (channel, kind, instance)

    def device_levels(self, target, device, rows=None):
        """{(channel, "<type>#<instance>"): {"read", "write", "off", "reason"}} of a device's capabilities (what an
        AI is told with the device, so that it does not even try what it may not)."""
        rows = self._rows(target, device["id"]) if rows is None else rows
        result = {}
        for channel in legacy.describe(device).channels:
            for item in channel.capabilities:
                levels = self.levels(target, device, channel.index, item, rows)
                result[(channel.index, "%s#%d" % (item.type, item.instance))] = {
                    key: levels[key] for key in ("read", "write", "off", "picture", "reason") if levels.get(key)}
        return result

    def pictures(self, target, device, rows=None):
        """{(channel, "camera#<instance>"): picture level} of a device's cameras."""
        return {key: value["picture"] for key, value in self.device_levels(target, device, rows).items() if "picture" in value}

    def reading(self, target, device, rows=None):
        """{(channel, "<type>#<instance>"): read level} of a device's capabilities."""
        return {key: value["read"] for key, value in self.device_levels(target, device, rows).items()}

    def set(self, target, device, channel, capability, write=None, read=None, plugged=None, user_id=None,
            allow_safety=False):
        """An admin's level for a function (`capability` "<type>#<instance>"), or what is plugged into a general
        output (`capability` None). Refuses "allow" on a protected device, and on a safety function unless the
        admin confirmed it (`allow_safety`)."""
        for value in (write, read):
            if value is not None and value not in LEVELS + ("default",):
                raise ValueError("A level is allow, confirm, deny or default")
        if plugged is not None and plugged not in PLUGGED and plugged != "default":
            raise ValueError("Unknown plugged-in kind")
        model = legacy.describe(device)
        picture = capability is not None and capability.endswith(":picture")  # a camera's picture: read only
        if picture:
            if write is not None or plugged is not None:
                raise ValueError("A camera's picture has a reading level only")
            capability = capability[:-len(":picture")]
        if capability is not None:
            kind, _, instance = capability.partition("#")
            if picture and kind != "camera":
                raise LookupError("No such function")
            item = next((item for each in model.channels if each.index == channel for item in each.capabilities
                         if item.type == kind and item.instance == int(instance or 1)), None)
            if item is None:
                raise LookupError("No such function")
            if write == "allow" and device.get("protected"):
                raise PermissionError("protected")
            if write == "allow" and base(item).get("reason") == "safety" and not allow_safety:
                raise PermissionError("safety")
        elif not any(each.index == channel for each in model.channels):
            raise LookupError("No such channel")
        key = (capability or "") + (":picture" if picture else "")
        clean = lambda value: None if value in (None, "default") else value  # noqa: E731
        with self.lock, self.db:
            row = self.db.execute("""SELECT * FROM ai_policy WHERE target = ? AND device_id = ? AND channel = ?
                AND capability = ?""", (target, device["id"], channel, key)).fetchone()
            current = dict(row) if row else {}
            values = {"write": clean(write) if write is not None else current.get("write"),
                      "read": clean(read) if read is not None else current.get("read"),
                      "plugged": clean(plugged) if plugged is not None else current.get("plugged")}
            if not any(values.values()):
                self.db.execute("DELETE FROM ai_policy WHERE target = ? AND device_id = ? AND channel = ? AND capability = ?",
                                (target, device["id"], channel, key))
                return
            self.db.execute("""INSERT INTO ai_policy (target, device_id, channel, capability, write, read, plugged,
                updated_by, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(target, device_id, channel, capability) DO UPDATE SET write = excluded.write,
                read = excluded.read, plugged = excluded.plugged, updated_by = excluded.updated_by,
                updated_at = excluded.updated_at""",
                            (target, device["id"], channel, key, values["write"], values["read"], values["plugged"],
                             user_id, self.now()))

    def overview(self, state):
        """Every device's functions with their levels, for the admins' page."""
        devices = []
        for edge in state.get("edges") or []:
            for device in edge.get("devices") or []:
                rows = self._rows(edge["id"], device["id"])
                try:
                    model = legacy.describe(device)
                except Exception:
                    continue
                channels = []
                for channel in model.channels:
                    functions = []
                    for item in channel.capabilities:
                        if item.category == "diagnostic":
                            continue
                        levels = self.levels(edge["id"], device, channel.index, item, rows)
                        functions.append({"capability": "%s#%d" % (item.type, item.instance), "type": item.type,
                                          "writable": writable(item),
                                          "label": item.options.get("label"), "category": item.category,
                                          "device_class": item.device_class, **levels})
                    if functions:
                        channels.append({"index": channel.index, "name": channel.name, "functions": functions})
                if channels:
                    devices.append({"controller": edge["id"], "controller_name": edge.get("name") or edge["id"],
                                    "device_id": device["id"], "name": device.get("name"),
                                    "driver": device.get("driver"), "driver_name": driver_names(device.get("driver")),
                                    "protected": bool(device.get("protected")), "channels": channels})
        return devices


# What a voice satellite never does (nobody knows who speaks: a child, a guest, someone at an open window): opening a
# gate, a safety function, starting what moves a baby. Closing and stopping them is allowed where an AI may do it too.
KEPT_FROM_VOICE = ("entrance", "safety", "baby")


def kept_from_voice(device, command):
    """Whether one of today's commands is refused when it was said to a voice satellite."""
    address = command_address(device, command)
    if address is None:
        return True
    channel, kind, instance, capability_command = address
    item = next((item for each in legacy.describe(device).channels if each.index == channel
                 for item in each.capabilities if item.type == kind and item.instance == instance), None)
    if item is None:
        return True
    found = base(item)
    return found.get("reason") in KEPT_FROM_VOICE and not (found.get("off") == "allow" and is_off(item, capability_command))


def command_address(device, command):
    """(channel, capability type, instance, capability command) of one of today's commands, or None."""
    try:
        kind, capability_command = legacy.capability_command(device, command)
    except Exception:
        return None
    params = command.get("params") or {}
    if command.get("action") == "capability":
        channel = params.get("channel") if type(params.get("channel")) is int else 1
        instance = params.get("instance") if type(params.get("instance")) is int else 1
    else:
        channel, instance = 1, 1
    return channel, kind, instance, capability_command


def driver_names(driver_id):
    """{"en", "hu"} names of a device's driver (its manifest's, its strings.hu.json's), or None."""
    if not isinstance(driver_id, str) or not driver_id or driver_id == "simulated":
        return None
    from pathlib import Path

    from drivers._core import registry
    try:
        english = registry.manifest(driver_id).get("name")
    except Exception:
        return None
    hungarian = english
    strings = Path(__file__).resolve().parent.parent / "drivers" / driver_id / "strings.hu.json"
    try:
        hungarian = json.loads(strings.read_text(encoding="utf-8")).get("name") or english
    except (OSError, ValueError):
        pass
    return {"en": english, "hu": hungarian}


def describe_command(device, command):
    """The central's own record of what an AI asks (the approval card words it; not the AI's text)."""
    address = command_address(device, command)
    if address is None:
        return {"device": device.get("name"), "capability": None}
    channel, kind, instance, capability_command = address
    channel_name = next((each.name for each in legacy.describe(device).channels if each.index == channel), None)
    return {"device": device.get("name"), "channel": channel, "channel_name": channel_name, "capability": kind,
            "instance": instance, **{key: capability_command[key] for key in ("set", "action", "args") if key in capability_command}}


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
