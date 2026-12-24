"""The event log: who did what and when – device commands, settings, accounts, the admin's changes,
automations started by their trigger, sign-ins (also the failed ones).

An event is recorded where the central handles a change (central.py: every successful write of the routes in
ROUTES, sign-ins, a controller paired) and where an automation runs by itself (automations.on_run). Only the fields
in FIELDS are taken from a request, so a password, a key or a token never reaches the log. The log lives in the
central's database: it goes to the standby controllers with the rest, and a central that takes over keeps it.
Kept for KEEP_DAYS days, at most MAX_ROWS events. Admins read it (`/api/admin/events`).
"""

import json
import time

KEEP_DAYS = 180
MAX_ROWS = 100000
PAGE = 100
KINDS = ("device", "automation", "account", "admin", "system", "ai")

# path -> (kind, action): the writes that are recorded when they succeed. Not here: one's own screen and widget
# layout, notifications read, push subscriptions, a dragged value (`/api/devices/live`): personal or too many.
ROUTES = {
    "/api/command": ("device", "command"),
    "/api/device-action": ("device", "command"),
    "/api/devices/settings": ("device", "settings"),
    "/api/device-settings": ("device", "settings"),
    "/api/devices/labels": ("device", "labels"),
    "/api/devices/apps": ("device", "apps"),
    "/api/devices/camera-layout": ("device", "camera_layout"),
    "/api/devices/add": ("device", "add"),
    "/api/home-import/device": ("device", "add"),
    "/api/devices/simulate": ("device", "add_simulated"),
    "/api/devices/pair-finish": ("device", "paired"),
    "/api/devices/delete": ("device", "delete"),
    "/api/devices/handover": ("device", "handover"),
    "/api/devices/keys": ("device", "keys"),
    "/api/devices/cloud-keys": ("device", "keys"),
    "/api/controllers/create": ("device", "controller_add"),
    "/api/controllers/delete": ("device", "controller_delete"),
    "/api/controllers/rename": ("device", "rename"),
    "/api/controllers/location": ("device", "controller_location"),
    "/api/controllers/pairing-code": ("device", "pairing_code"),
    "/api/home-import/rules": ("automation", "ha_import"),
    "/api/scenes": ("automation", "scene_save"),
    "/api/scenes/delete": ("automation", "scene_delete"),
    "/api/scenes/run": ("automation", "scene_run"),
    "/api/automations": ("automation", "automation_save"),
    "/api/automations/delete": ("automation", "automation_delete"),
    "/api/automations/run": ("automation", "automation_run"),
    "/api/automations/location": ("automation", "location"),
    "/api/register": ("account", "register"),
    "/api/setup": ("account", "register"),
    "/api/logout": ("account", "logout"),
    "/api/account/password": ("account", "password"),
    "/api/account/profile": ("account", "profile"),
    "/api/account/notifications": ("account", "notifications"),
    "/api/account/2fa/enable": ("account", "2fa_enable"),
    "/api/account/2fa/disable": ("account", "2fa_disable"),
    "/api/admin/users/2fa-reset": ("admin", "2fa_reset"),
    "/api/account/tokens/create": ("account", "token_create"),
    "/api/account/tokens/revoke": ("account", "token_revoke"),
    "/api/access-requests": ("account", "access_request"),
    "/api/access-requests/cancel": ("account", "access_request_cancel"),
    "/api/admin/users/role": ("admin", "role"),
    "/api/admin/users/access": ("admin", "access"),
    "/api/admin/users/delete": ("admin", "user_delete"),
    "/api/admin/requests/decide": ("admin", "request_decide"),
    "/api/admin/mail": ("admin", "mail_settings"),
    "/api/admin/mail/hold": ("admin", "mail_hold"),
    "/api/admin/mail/test": ("admin", "mail_test"),
    "/api/admin/update/install": ("admin", "home_update"),
    "/api/admin/update/stick/install": ("admin", "home_update"),
    "/api/admin/remote": ("admin", "remote"),
    "/api/admin/remote/rotate": ("admin", "remote_rotate"),
    "/api/admin/cluster/standby": ("admin", "standby"),
    "/api/admin/cluster/handover": ("admin", "handover"),
}
V1_COMMAND = ("device", "command")  # POST /api/v1/devices/... and /api/v1/tags/... (a personal API token)

# What may be kept of a request: names, ids and the values set; never a password, key, token or code.
FIELDS = frozenset({
    "target", "id", "device_id", "edge_id", "user_id", "name", "role", "decision", "enabled", "standby", "scope",
    "channel", "capability", "instance", "on", "brightness", "action", "set", "args", "state", "tag", "labels",
    "driver", "model", "address", "location", "protected", "level", "hidden", "minutes", "kind",
})
SECRET_WORDS = ("password", "secret", "token", "key", "code", "credential")


def _clean(value, depth=0):
    """A request value as the log keeps it: short strings, few items, no secret-named keys."""
    if isinstance(value, str):
        return value[:80]
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    if depth >= 2:
        return "…"
    if isinstance(value, list):
        return [_clean(item, depth + 1) for item in value[:10]]
    if isinstance(value, dict):
        return {str(key)[:40]: _clean(item, depth + 1) for key, item in list(value.items())[:12]
                if not any(word in str(key).lower() for word in SECRET_WORDS)}
    return str(value)[:80]


def details_of(data):
    """The fields of a request kept in the log (FIELDS only)."""
    if not isinstance(data, dict):
        return {}
    return {key: _clean(data[key]) for key in sorted(FIELDS & set(data))}


class EventLog:
    def __init__(self, db, lock, now=time.time):
        self.db, self.lock, self.now = db, lock, now
        self._count = 0

    def initialize(self):
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, kind TEXT NOT NULL, action TEXT NOT NULL,
                ok INTEGER NOT NULL, actor_id TEXT, actor TEXT NOT NULL, source TEXT NOT NULL, ip TEXT,
                target TEXT, target_name TEXT, device_id TEXT, device_name TEXT, details TEXT NOT NULL)""")
            self.db.execute("CREATE INDEX IF NOT EXISTS events_at ON events(at)")

    def record(self, kind, action, actor=None, source="ui", ok=True, ip=None, target=None, target_name=None,
               device_id=None, device_name=None, details=None):
        """One event. `actor`: the user ({"id", "name"}), or a name ("Evening lights" automation), or None (system)."""
        if isinstance(actor, dict):
            actor_id, actor_name = actor.get("id"), actor.get("name") or actor.get("email") or actor.get("id")
        else:
            actor_id, actor_name = None, actor or "rendszer"
        row = (self.now(), kind, action, int(bool(ok)), actor_id, str(actor_name)[:80], source, (ip or None),
               target, target_name, device_id, device_name, json.dumps(details or {}, ensure_ascii=False))
        with self.lock, self.db:
            self.db.execute("""INSERT INTO events (at, kind, action, ok, actor_id, actor, source, ip, target, target_name,
                device_id, device_name, details) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", row)
            self._count += 1
            if self._count % 200 == 1:
                self._prune()

    def _prune(self):
        self.db.execute("DELETE FROM events WHERE at < ?", (self.now() - KEEP_DAYS * 86400,))
        self.db.execute("DELETE FROM events WHERE id <= (SELECT id FROM events ORDER BY id DESC LIMIT 1 OFFSET ?)",
                        (MAX_ROWS,))

    def query(self, kind=None, actor_id=None, device_id=None, since=None, until=None, failed=False, before=None,
              limit=PAGE):
        """Newest first -> {"events": [...], "next": id to pass as `before` for the older ones, or None}."""
        where, args = [], []
        for column, value in (("kind", kind), ("actor_id", actor_id), ("device_id", device_id)):
            if value:
                where.append("%s = ?" % column)
                args.append(value)
        if since is not None:
            where.append("at >= ?")
            args.append(float(since))
        if until is not None:
            where.append("at < ?")
            args.append(float(until))
        if failed:
            where.append("ok = 0")
        if before is not None:
            where.append("id < ?")
            args.append(int(before))
        limit = max(1, min(int(limit), PAGE))
        sql = "SELECT * FROM events%s ORDER BY id DESC LIMIT ?" % (" WHERE " + " AND ".join(where) if where else "")
        with self.lock:
            rows = self.db.execute(sql, args + [limit + 1]).fetchall()
        events = [{"id": row["id"], "at": row["at"], "kind": row["kind"], "action": row["action"], "ok": bool(row["ok"]),
                   "actor_id": row["actor_id"], "actor": row["actor"], "source": row["source"], "ip": row["ip"],
                   "target": row["target"], "target_name": row["target_name"], "device_id": row["device_id"],
                   "device_name": row["device_name"], "details": json.loads(row["details"] or "{}")}
                  for row in rows[:limit]]
        return {"events": events, "next": events[-1]["id"] if len(rows) > limit else None}

    def actors(self):
        """Who appears in the log (for the filter): [{"id", "name"}], users first."""
        with self.lock:
            rows = self.db.execute("""SELECT actor_id, actor, MAX(at) AS last FROM events
                GROUP BY COALESCE(actor_id, actor) ORDER BY actor_id IS NULL, actor COLLATE NOCASE""").fetchall()
        return [{"id": row["actor_id"], "name": row["actor"]} for row in rows]
