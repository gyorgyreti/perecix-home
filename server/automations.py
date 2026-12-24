"""Scenes, automations and alerts on the central.

A scene is a named set of desired device states ("Movie": lamp at 20 %, TV on), run with one tap.
An automation is a trigger (a time of day, sunrise/sunset, a device value, a controller going offline,
a controller's own health such as its CPU temperature or free disk space)
plus actions: set devices, run a scene or send a notification. An alert is simply an automation whose
action is a notification. Everything runs on the central, without the internet.

Every scene and automation has an owner and works within the owner's access: a user can only use
devices they may control (watch the ones they may view) and can only notify themselves. Admins may do
anything and can share a scene with everyone (it then shows for each user who controls all its devices).
Access is checked again when an automation runs, so a revoked grant stops it touching that device.
"""

import datetime
import json
import threading
import time
import uuid

from server.automation_checks import Checks
from server.automation_features import (
    automation_support,
    climate_capability,
    climate_room,
    event_capability,
    key_finder_in_range,
    reading_of,
    scene_reason,
    scene_support,
    settable_features,
    swing_capability,
    watchable_features,
)
from server.automation_rules import (
    CLIMATE_CHOICES,
    CLIMATE_SWITCHES,
    DEFAULT_LOCATION,
    PROPERTIES,
    RANK,
    RUNAWAY_RUNS,
    RUNAWAY_SECONDS,
    SCHEDULE_GRACE,
    TAKEOVER_GRACE,
    clean_name,
    in_schedule,
    is_admin,
    sun_times,
)
from server.automation_runs import Runs
from server.errors import ApiFailure

# What the central, the drivers' table and the tests take from here (the parts are in automation_*.py).
__all__ = ["Automations", "CLIMATE_CHOICES", "CLIMATE_SWITCHES", "PROPERTIES", "automation_support", "climate_capability",
           "climate_room", "in_schedule", "key_finder_in_range", "scene_reason", "scene_support", "settable_features",
           "sun_times", "swing_capability", "watchable_features"]


class Automations(Checks, Runs):
    def __init__(self, db, lock, changed, state, send_command, accounts, takeover=False):
        """`state()` gives every controller with live devices; `send_command(target, device_id, operation)`
        queues one device command and returns (status, body) like the /api/command endpoint.
        `takeover`: this central just took over from a failed one (see TAKEOVER_GRACE)."""
        self.db, self.lock, self.changed, self.state = db, lock, changed, state
        self.send_command, self.accounts = send_command, accounts
        self.on_run = None  # on_run(source, item, started_by, ok): a run finished (the central's event log)
        self.watch = {}  # automation id -> {"since": time the condition became true, "fired": bool}
        self.first_tick = True
        self.takeover = takeover
        self.running = set()  # automations being run now (a slow run is not started twice)
        # Loops with a limit: when each last fired, and those whose run waits for its turn.
        self.last_fired = {}
        self.deferred = set()
        self.fire_times = {}  # automation id -> when its trigger fired in the last minute (no loop limit)
        self.sleep = time.sleep  # waits between actions (replaced in tests)
        # camera_pictures(target, device_id) -> the camera's kept pictures [{"id", "at", "event"}] from its
        # controller (the central's device directory): a notification's picture is found there.
        self.camera_pictures = None

    # --- setup ---------------------------------------------------------------------------------------

    def initialize(self):
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS scenes (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, actions TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS automations (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, enabled INTEGER NOT NULL, trigger TEXT NOT NULL, actions TEXT NOT NULL,
                created_at REAL NOT NULL, updated_at REAL NOT NULL, last_run_at REAL, last_ok INTEGER)""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS automation_runs (
                id TEXT PRIMARY KEY, source TEXT NOT NULL, source_id TEXT NOT NULL, name TEXT NOT NULL,
                started_at REAL NOT NULL, started_by TEXT NOT NULL, ok INTEGER NOT NULL, results TEXT NOT NULL)""")
            self.db.execute("CREATE TABLE IF NOT EXISTS central_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            # Owners (added later): rows made before belong to the first admin, scenes shared with everyone.
            columns = {
                # ai_source: the AI connection that proposed it (approved by its owner), shown beside it.
                "scenes": [("owner_id", "TEXT"), ("shared", "INTEGER NOT NULL DEFAULT 0"), ("ai_source", "TEXT")],
                # loop_limit: at most this many runs a minute, set by its owner when it forms a loop.
                # blocked_at: stopped by the central because it ran too often (see RUNAWAY_RUNS).
                "automations": [("owner_id", "TEXT"), ("loop_limit", "INTEGER"), ("blocked_at", "REAL"), ("ai_source", "TEXT")],
                "automation_runs": [("owner_id", "TEXT"), ("started_by_id", "TEXT")],
            }
            for table, wanted in columns.items():
                existing = {row[1] for row in self.db.execute("PRAGMA table_info(%s)" % table)}
                for column, kind in wanted:
                    if column not in existing:
                        self.db.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, kind))
            tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            first_admin = self.db.execute(
                "SELECT id FROM users WHERE role = 'admin' ORDER BY created_at LIMIT 1").fetchone() if "users" in tables else None
            if first_admin:
                self.db.execute("UPDATE scenes SET owner_id = ?, shared = 1 WHERE owner_id IS NULL", (first_admin[0],))
                self.db.execute("UPDATE automations SET owner_id = ? WHERE owner_id IS NULL", (first_admin[0],))
                self.db.execute("UPDATE automation_runs SET owner_id = ? WHERE owner_id IS NULL", (first_admin[0],))

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def forget_user(self, user_id):
        """A deleted account's own scenes and automations go with it."""
        with self.lock, self.db:
            ids = [row["id"] for row in self.db.execute("SELECT id FROM automations WHERE owner_id = ?", (user_id,))]
            self.db.execute("DELETE FROM automations WHERE owner_id = ?", (user_id,))
            self.db.execute("DELETE FROM scenes WHERE owner_id = ?", (user_id,))
            for automation_id in ids:
                self.watch.pop(automation_id, None)
        self.changed()

    # --- reading -------------------------------------------------------------------------------------

    def _user(self, user_id):
        with self.lock:
            row = self.db.execute("SELECT id, name, role FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    def _user_names(self):
        with self.lock:
            return {row["id"]: row["name"] for row in self.db.execute("SELECT id, name FROM users")}

    def location(self):
        with self.lock:
            row = self.db.execute("SELECT value FROM central_settings WHERE key = 'location'").fetchone()
        return json.loads(row["value"]) if row else dict(DEFAULT_LOCATION)

    def _scenes(self):
        with self.lock:
            rows = self.db.execute("SELECT * FROM scenes ORDER BY name COLLATE NOCASE").fetchall()
        return [{"id": row["id"], "name": row["name"], "actions": json.loads(row["actions"]), "owner_id": row["owner_id"],
                 "shared": bool(row["shared"]), "created_at": row["created_at"], "updated_at": row["updated_at"],
                 "ai_source": row["ai_source"]} for row in rows]

    def _automations(self):
        with self.lock:
            rows = self.db.execute("SELECT * FROM automations ORDER BY name COLLATE NOCASE").fetchall()
        return [{"id": row["id"], "name": row["name"], "enabled": bool(row["enabled"]), "owner_id": row["owner_id"],
                 "trigger": json.loads(row["trigger"]), "actions": json.loads(row["actions"]),
                 "last_run_at": row["last_run_at"], "last_ok": None if row["last_ok"] is None else bool(row["last_ok"]),
                 "created_at": row["created_at"], "loop_limit": row["loop_limit"], "blocked_at": row["blocked_at"],
                 "ai_source": row["ai_source"]}
                for row in rows]

    def _can_control_all(self, user, scene):
        return is_admin(user) or all(action.get("type") == "tag" or self.accounts.level(
            user, action["target"], action["device_id"], action.get("channel", 1)) == "control"
                                     for action in scene["actions"])

    def _can_run_scene(self, user, scene):
        """Shared scenes and the user's own ones, when every device in it is under the user's control."""
        return (scene["shared"] or scene["owner_id"] == user["id"]) and self._can_control_all(user, scene)

    def visible_scenes(self, user):
        """The scene buttons on the user's overview."""
        return [{"id": scene["id"], "name": scene["name"], "devices": len(scene["actions"])}
                for scene in self._scenes() if self._can_run_scene(user, scene)]

    def describe(self, user):
        """The user's scenes, automations and runs (an admin sees everyone's), and today's sun times."""
        location = self.location()
        sunrise, sunset = sun_times(datetime.date.today(), location["latitude"], location["longitude"])
        names = self._user_names()
        admin = is_admin(user)
        mine = (lambda owner_id: True) if admin else (lambda owner_id: owner_id == user["id"])
        with self.lock:
            rows = self.db.execute("SELECT * FROM automation_runs ORDER BY started_at DESC LIMIT 400").fetchall()
        runs = [{"id": row["id"], "source": row["source"], "source_id": row["source_id"], "name": row["name"],
                 "started_at": row["started_at"], "started_by": row["started_by"], "ok": bool(row["ok"]),
                 "results": json.loads(row["results"])}
                for row in rows if admin or user["id"] in (row["owner_id"], row["started_by_id"])][:30]
        scenes = [dict(scene, owner_name=names.get(scene["owner_id"], ""), mine=scene["owner_id"] == user["id"],
                       runnable=self._can_run_scene(user, scene))
                  for scene in self._scenes() if mine(scene["owner_id"]) or self._can_run_scene(user, scene)]
        everything = self._automations()
        automations = [dict(item, owner_name=names.get(item["owner_id"], ""), mine=item["owner_id"] == user["id"],
                            loop=self.loop_partners(item, everything) if item["enabled"] else [])
                       for item in everything if mine(item["owner_id"])]
        offset = datetime.datetime.now().astimezone().strftime("%z")
        return {"scenes": scenes, "automations": automations, "runs": runs, "location": location,
                "sun": {"sunrise": sunrise, "sunset": sunset}, "can_edit_location": admin,
                "timezone": {"offset": "UTC%s:%s" % (offset[:3], offset[3:]),
                             "now": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M")}}

    # --- validation ----------------------------------------------------------------------------------

    def device_usage(self, target, device_id):
        """For handing a device to another controller: the scenes and automations that use it, and the
        automations about its controller itself (those stay with the controller). Names only."""
        uses = lambda items: any(item.get("type") in ("device", "reading", "event", "setting") and item.get("target") == target
                                 and item.get("device_id") == device_id for item in items)
        with self.lock:
            scenes = [row["name"] for row in self.db.execute("SELECT name, actions FROM scenes ORDER BY name")
                      if uses(json.loads(row["actions"]))]
            automations, controller_rules = [], []
            for row in self.db.execute("SELECT name, trigger, actions FROM automations ORDER BY name"):
                trigger = json.loads(row["trigger"])
                if uses([trigger] + json.loads(row["actions"])):
                    automations.append(row["name"])
                elif trigger.get("type") in ("controller", "system") and trigger.get("target") == target:
                    controller_rules.append(row["name"])
        return {"scenes": scenes, "automations": automations, "controller_rules": controller_rules}

    def move_device_rows(self, source, device_id, dest):
        """Points the scenes and automations using a device at its new controller. Call with the lock held,
        inside the caller's transaction (the device's other references move in the same one)."""
        def moved(items):
            changed = False
            for item in items:
                if item.get("type") in ("device", "reading", "event", "setting") and item.get("target") == source and item.get("device_id") == device_id:
                    item["target"] = dest
                    changed = True
            return changed
        for row in self.db.execute("SELECT id, actions FROM scenes").fetchall():
            actions = json.loads(row["actions"])
            if moved(actions):
                self.db.execute("UPDATE scenes SET actions = ? WHERE id = ?", (json.dumps(actions), row["id"]))
        for row in self.db.execute("SELECT id, trigger, actions FROM automations").fetchall():
            trigger, actions = json.loads(row["trigger"]), json.loads(row["actions"])
            if moved([trigger]) | moved(actions):
                self.db.execute("UPDATE automations SET trigger = ?, actions = ? WHERE id = ?",
                                (json.dumps(trigger), json.dumps(actions), row["id"]))

    # --- loops ----------------------------------------------------------------------------------------

    @staticmethod
    def _satisfies(state, trigger):
        """Whether setting a device to `state` makes a device trigger's condition true."""
        prop = trigger.get("property")
        if prop not in state:
            return False
        value, wanted, operator = state[prop], trigger.get("value"), trigger.get("operator")
        if type(value) is bool or type(wanted) is bool:
            return operator == "eq" and value == wanted
        if type(value) not in (int, float) or type(wanted) not in (int, float):
            return False
        return value == wanted if operator == "eq" else value > wanted if operator == "gt" else value < wanted

    @staticmethod
    def _device_actions(automation, scenes):
        actions = []
        for action in automation["actions"]:
            if action.get("type") == "device":
                actions.append(action)
            elif action.get("type") == "scene" and action.get("scene_id") in scenes:
                actions.extend(item for item in scenes[action["scene_id"]]["actions"] if item.get("type", "device") == "device")
        return actions

    def loop_partners(self, candidate, automations=None):
        """The names of the automations in a loop with `candidate` (see loop_members)."""
        automations = self._automations() if automations is None else automations
        names = {item["id"]: item["name"] for item in automations}
        return sorted((names[item] for item in self.loop_members(candidate, automations)), key=str.lower)

    def loop_members(self, candidate, automations=None):
        """The ids of the enabled automations that form a loop with `candidate` ({id?, trigger, actions}): its
        actions make their condition true, and theirs, in the end, make its own true again (scenes included).
        Not every loop can be seen in advance (e.g. through a power reading); these are the certain ones."""
        automations = self._automations() if automations is None else automations
        scenes = {scene["id"]: scene for scene in self._scenes()}
        key = candidate.get("id") or "(new)"
        nodes = {item["id"]: item for item in automations if item["enabled"] and item["id"] != key}
        nodes[key] = candidate
        acts = {node: self._device_actions(item, scenes) for node, item in nodes.items()}

        def starts(source, target):
            trigger = nodes[target]["trigger"]
            return trigger.get("type") == "device" and any(
                action.get("target") == trigger.get("target") and action.get("device_id") == trigger.get("device_id")
                and self._satisfies(action.get("state") or {}, trigger) for action in acts[source])

        # An automation does not start itself: its own action keeps its condition true, it does not make it new.
        edges = {source: [target for target in nodes if target != source and starts(source, target)] for source in nodes}
        backward = {node: [source for source in nodes if node in edges[source]] for node in nodes}

        def reach(graph):
            seen, stack = set(), [key]
            while stack:
                for item in graph[stack.pop()]:
                    if item not in seen:
                        seen.add(item)
                        stack.append(item)
            return seen

        return (reach(edges) & reach(backward)) - {key}

    def blocked_for(self, user):
        """The automations the central stopped for running too often, that this user should know about."""
        admin = is_admin(user)
        return [{"id": item["id"], "name": item["name"], "blocked_at": item["blocked_at"], "runs": RUNAWAY_RUNS}
                for item in self._automations()
                if item["blocked_at"] and not item["enabled"] and (admin or item["owner_id"] == user["id"])]

    def _runaway(self, automation, now):
        """True (and the automation is stopped) when it would run more than RUNAWAY_RUNS times a minute."""
        if automation.get("loop_limit"):
            return False  # its owner set how often it may run: it is paced instead
        times = [at for at in self.fire_times.get(automation["id"], []) if now - at < RUNAWAY_SECONDS]
        if len(times) < RUNAWAY_RUNS:
            self.fire_times[automation["id"]] = times + [now]
            return False
        self.fire_times.pop(automation["id"], None)
        with self.lock, self.db:
            self.db.execute("UPDATE automations SET enabled = 0, blocked_at = ? WHERE id = ?", (now, automation["id"]))
        self.watch.pop(automation["id"], None)
        print("Automation %s (%s) stopped: it ran more than %d times a minute" % (automation["id"], automation["name"],
                                                                                 RUNAWAY_RUNS), flush=True)
        admins = [item["id"] for item in self.accounts.users() if item.get("role") == "admin"]
        recipients = sorted(set(admins + [automation["owner_id"]]) - {None})
        self.accounts.notify(recipients, "automation_blocked", {"automation_id": automation["id"], "name": automation["name"]})
        self.changed()
        return True

    def _paced(self, automation, now):
        """A loop with a limit runs at most `loop_limit` times a minute, evenly (a run waits for its turn)."""
        limit = automation.get("loop_limit")
        if not limit:
            return True
        if now - self.last_fired.get(automation["id"], 0) < 60 / limit:
            return False
        self.last_fired[automation["id"]] = now
        return True

    def _editable(self, user, table, item_id):
        """The row's owner, after checking the user may change it (the owner or an admin)."""
        with self.lock:
            row = self.db.execute("SELECT owner_id FROM %s WHERE id = ?" % table, (item_id,)).fetchone() \
                if isinstance(item_id, str) else None
        if row is None:
            raise ApiFailure(404, "not_found", "Not found")
        if not is_admin(user) and row["owner_id"] != user["id"]:
            raise ApiFailure(403, "forbidden", "Only its owner or an admin can change it")
        return row["owner_id"]

    # --- changes -------------------------------------------------------------------------------------

    def save_scene(self, user, data):
        scene_id = data.get("id")
        owner_id = self._editable(user, "scenes", scene_id) if scene_id is not None else user["id"]
        # The devices must be under the control of the one who saves it, and of its owner.
        owner = self._user(owner_id) or user
        name = clean_name(data.get("name"))
        devices = self._devices()
        actions = self._scene_actions(user, data.get("actions"), devices)
        if owner["id"] != user["id"]:
            self._scene_actions(owner, actions, devices)
        shared = bool(data.get("shared", False)) and is_admin(user)
        now = time.time()
        with self.lock, self.db:
            if scene_id is not None:
                self.db.execute("UPDATE scenes SET name = ?, actions = ?, shared = ?, updated_at = ? WHERE id = ?",
                                (name, json.dumps(actions), int(shared), now, scene_id))
            else:
                scene_id = uuid.uuid4().hex
                self.db.execute("""INSERT INTO scenes (id, name, actions, created_at, updated_at, owner_id, shared)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""", (scene_id, name, json.dumps(actions), now, now, owner_id, int(shared)))
        self.changed()
        return scene_id

    def delete_scene(self, user, scene_id):
        self._editable(user, "scenes", scene_id)
        users = [item["name"] for item in self._automations()
                 if any(action.get("scene_id") == scene_id for action in item["actions"])]
        if users:
            raise ApiFailure(409, "scene_in_use", "Used by: %s" % ", ".join(users))
        with self.lock, self.db:
            self.db.execute("DELETE FROM scenes WHERE id = ?", (scene_id,))
        self.changed()

    def check_scene(self, user, data):
        """A scene's draft checked as saving would check it, without saving -> its clean form (an AI's proposal)."""
        scene_id = data.get("id")
        if scene_id is not None:
            self._editable(user, "scenes", scene_id)
        return {"name": clean_name(data.get("name")), "actions": self._scene_actions(user, data.get("actions"), self._devices())}

    def check_automation(self, user, data):
        """An automation's draft checked as saving would check it (a loop told too), without saving -> its clean form."""
        automation_id = data.get("id")
        if automation_id is not None:
            self._editable(user, "automations", automation_id)
        devices = self._devices()
        trigger = self._trigger(user, data.get("trigger"), devices)
        actions = self._automation_actions(user, data.get("actions"), devices)
        enabled = data.get("enabled", True)
        if type(enabled) is not bool:
            raise ApiFailure(400, "invalid_enabled", "enabled must be true or false")
        loop_limit = data.get("loop_limit")
        if loop_limit is not None and (type(loop_limit) is not int or not 1 <= loop_limit <= 100):
            raise ApiFailure(400, "invalid_loop_limit", "1-100 runs a minute", {"loop_limit": "invalid_loop_limit"})
        members = self.loop_members({"id": automation_id, "trigger": trigger, "actions": actions}) if enabled else set()
        partners = sorted((item["name"] for item in self._automations() if item["id"] in members), key=str.lower)
        if partners and loop_limit is None:
            raise ApiFailure(409, "loop_detected", "It forms a loop with: %s (give loop_limit, 1-100 runs a minute)"
                             % ", ".join(partners), {"loop": json.dumps(partners, ensure_ascii=False)})
        return {"name": clean_name(data.get("name")), "enabled": enabled, "trigger": trigger, "actions": actions,
                **({"loop_limit": loop_limit} if loop_limit is not None else {})}

    def mark_ai_source(self, table, item_id, source):
        """The AI connection that proposed a scene or automation its owner approved."""
        if table not in ("scenes", "automations"):
            raise ValueError(table)
        with self.lock, self.db:
            self.db.execute("UPDATE %s SET ai_source = ? WHERE id = ?" % table, (source, item_id))
        self.changed()

    def save_automation(self, user, data):
        automation_id = data.get("id")
        owner_id = self._editable(user, "automations", automation_id) if automation_id is not None else user["id"]
        # It runs with its owner's access: an admin editing a user's automation keeps within that user's.
        owner = self._user(owner_id) or user
        name = clean_name(data.get("name"))
        devices = self._devices()
        trigger = self._trigger(owner, data.get("trigger"), devices)
        actions = self._automation_actions(owner, data.get("actions"), devices)
        enabled = data.get("enabled", True)
        if type(enabled) is not bool:
            raise ApiFailure(400, "invalid_enabled", "enabled must be true or false")
        # A loop with other automations is saved only with a limit its owner chose (1-100 runs a minute).
        loop_limit = data.get("loop_limit")
        if loop_limit is not None and (type(loop_limit) is not int or not 1 <= loop_limit <= 100):
            raise ApiFailure(400, "invalid_loop_limit", "1-100 runs a minute", {"loop_limit": "invalid_loop_limit"})
        everything = self._automations()
        members = self.loop_members({"id": automation_id, "trigger": trigger, "actions": actions}, everything) if enabled else set()
        partners = sorted((item["name"] for item in everything if item["id"] in members), key=str.lower)
        if partners and loop_limit is None:
            raise ApiFailure(409, "loop_detected", "It forms a loop with: %s" % ", ".join(partners),
                             {"loop": json.dumps(partners, ensure_ascii=False)})
        # One the central stopped for running too often starts again only with a limit.
        if enabled and loop_limit is None and automation_id is not None:
            with self.lock:
                row = self.db.execute("SELECT blocked_at FROM automations WHERE id = ?", (automation_id,)).fetchone()
            if row is not None and row["blocked_at"]:
                raise ApiFailure(409, "limit_required", "It was stopped for running too often: set how often it may run",
                                 {"blocked": "1"})
        now = time.time()
        with self.lock, self.db:
            if automation_id is not None:
                self.db.execute("""UPDATE automations SET name = ?, enabled = ?, trigger = ?, actions = ?, updated_at = ?,
                    loop_limit = ?, blocked_at = CASE WHEN ? THEN NULL ELSE blocked_at END WHERE id = ?""",
                                (name, int(enabled), json.dumps(trigger), json.dumps(actions), now, loop_limit, int(enabled),
                                 automation_id))
                self.fire_times.pop(automation_id, None)
            else:
                automation_id = uuid.uuid4().hex
                self.db.execute("""INSERT INTO automations (id, name, enabled, trigger, actions, created_at, updated_at, owner_id,
                    loop_limit) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (automation_id, name, int(enabled), json.dumps(trigger), json.dumps(actions), now, now, owner_id,
                                 loop_limit))
            # The limit is the loop's: its other members without one get it too (else they would run too often).
            if partners and loop_limit is not None:
                self.db.executemany("UPDATE automations SET loop_limit = ? WHERE id = ? AND loop_limit IS NULL",
                                    [(loop_limit, member) for member in members])
            # A changed condition is watched afresh (a condition already true fires at once).
            self.watch.pop(automation_id, None)
        self.changed()
        return automation_id

    def delete_automation(self, user, automation_id):
        self._editable(user, "automations", automation_id)
        with self.lock, self.db:
            self.db.execute("DELETE FROM automations WHERE id = ?", (automation_id,))
            self.watch.pop(automation_id, None)
        self.changed()

    def origins(self):
        """The scenes and automations that came from a Home Assistant: their id here -> their id there. One that goes back
        is the same one there, not a second (server/ha_rules.py, boot/migration/rules.py)."""
        with self.lock:
            return self._origins()

    def _origins(self):
        row = self.db.execute("SELECT value FROM central_settings WHERE key = 'ha_origins'").fetchone()
        return json.loads(row["value"]) if row else {}

    def came_from(self, item_id, origin):
        with self.lock, self.db:
            kept = {row["id"] for table in ("scenes", "automations") for row in self.db.execute("SELECT id FROM %s" % table)}
            known = {key: value for key, value in self._origins().items() if key in kept and value != origin}
            self.db.execute("INSERT OR REPLACE INTO central_settings (key, value) VALUES ('ha_origins', ?)", (json.dumps({**known, item_id: origin}),))

    def has_location(self):
        with self.lock:
            return self.db.execute("SELECT 1 FROM central_settings WHERE key = 'location'").fetchone() is not None

    def set_location(self, user, data):
        if not is_admin(user):
            raise ApiFailure(403, "forbidden", "Admin rights required")
        latitude, longitude = data.get("latitude"), data.get("longitude")
        if type(latitude) not in (int, float) or not -90 <= latitude <= 90:
            raise ApiFailure(400, "invalid_latitude", "Latitude -90..90", {"latitude": "invalid_latitude"})
        if type(longitude) not in (int, float) or not -180 <= longitude <= 180:
            raise ApiFailure(400, "invalid_longitude", "Longitude -180..180", {"longitude": "invalid_longitude"})
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO central_settings (key, value) VALUES ('location', ?)",
                            (json.dumps({"latitude": round(latitude, 4), "longitude": round(longitude, 4)}),))
        self.changed()

    # --- running -------------------------------------------------------------------------------------

    def _loop(self):
        if self.takeover:
            time.sleep(TAKEOVER_GRACE)
        while True:
            try:
                for automation_id in self.tick():
                    threading.Thread(target=self._run_quietly, args=(automation_id,), daemon=True).start()
            except Exception as error:  # The rules must keep running.
                print("Automation error: %s" % error, flush=True)
            time.sleep(2)

    def _scheduled_at(self, trigger, day):
        """When a time or sun trigger fires on the given local date (unix seconds), or None."""
        if trigger["type"] == "time":
            hour, minute = map(int, trigger["at"].split(":"))
            return time.mktime((day.year, day.month, day.day, hour, minute, 0, 0, 0, -1))
        location = self.location()
        sunrise, sunset = sun_times(day, location["latitude"], location["longitude"])
        moment = sunrise if trigger["event"] == "sunrise" else sunset
        return None if moment is None else moment + trigger["offset_minutes"] * 60

    def _condition(self, owner, trigger, devices, controllers, systems=None):
        """Whether the trigger's condition holds now, as far as the owner may see."""
        if trigger["type"] == "controller":
            return controllers.get(trigger["target"]) is False and self._can_see_controller(owner, trigger["target"], devices)
        if trigger["type"] == "system":
            # Only fresh values count: an offline controller's last report is stale.
            system = (systems or {}).get(trigger["target"])
            if not is_admin(owner) or controllers.get(trigger["target"]) is not True or not system:
                return False
            value = system.get(trigger["property"])
            if value is None:
                return False  # not measurable on that machine
            return value > trigger["value"] if trigger["operator"] == "gt" else value < trigger["value"]
        device = devices.get((trigger["target"], trigger["device_id"]))
        if device is None or RANK[self.accounts.level(owner, trigger["target"], trigger["device_id"])] < RANK["view"]:
            return False
        online = device.get("controller_online", True) and device.get("online", True)
        if trigger["type"] == "reading":
            value = reading_of(device, trigger) if online else None  # an unreachable device's values are stale
            if value is None:
                return False
            if trigger["operator"] in ("eq", "ne"):
                return (value == trigger["value"]) == (trigger["operator"] == "eq")
            if type(value) not in (int, float) or type(value) is bool:
                return False
            return value > trigger["value"] if trigger["operator"] == "gt" else value < trigger["value"]
        if trigger["property"] == "online":
            value = online
        else:
            if not online:
                return False  # values of an unreachable device are stale
            source = (device.get("readings") or {}) if device.get("kind") == "weather_station" \
                else device.get("meter") or {} if trigger["property"] == "power_w" else device
            value = climate_room(device) if trigger["property"] == "room_temperature_c"                 else key_finder_in_range(device) if trigger["property"] == "in_range" else source.get(trigger["property"])
        if value is None:
            return False
        if trigger["operator"] == "eq":
            return value == trigger["value"]
        return value > trigger["value"] if trigger["operator"] == "gt" else value < trigger["value"]

    def _pressed(self, automation, owner, trigger, devices, now, today):
        """A button trigger: whether its event came since the last look (its count grew and the last one is it).
        The first look only notes the count: a press before the central started is not news."""
        device = devices.get((trigger["target"], trigger["device_id"]))
        item = event_capability(device, trigger["channel"]) if device else None
        count = ((item or {}).get("state") or {}).get("count")
        watch = self.watch.get(automation["id"])
        if type(count) is not int:
            return False
        if watch is None or "count" not in watch or count < watch["count"]:
            self.watch[automation["id"]] = {"count": count}  # first look, or the controller started counting again
            return False
        if count == watch["count"]:
            return False
        watch["count"] = count
        if owner is None or RANK[self.accounts.level(owner, trigger["target"], trigger["device_id"])] < RANK["view"]:
            return False
        if item["state"].get("event") != trigger["event"] or today.weekday() not in trigger["days"] \
                or not in_schedule(now, trigger.get("schedule")) or self._runaway(automation, now):
            return False
        return self._paced(automation, now)

    def tick(self, now=None):
        """Checks every enabled automation once; returns the ids of those whose trigger fired (to be run)."""
        now = now or time.time()
        today = datetime.date.fromtimestamp(now)
        state = self.state()
        controllers = {edge["id"]: edge["online"] for edge in state["edges"]}
        systems = {edge["id"]: edge.get("system") for edge in state["edges"]}
        devices = {(target, device["id"]): dict(device, controller_online=group["online"])
                   for target, group in [(edge["id"], edge) for edge in state["edges"]]
                   for device in group["devices"]}
        owners = {}
        due = []
        for automation in self._automations():
            trigger = automation["trigger"]
            if not automation["enabled"]:
                self.watch.pop(automation["id"], None)
                continue
            if trigger["type"] in ("time", "sun"):
                if today.weekday() not in trigger["days"]:
                    continue
                at = self._scheduled_at(trigger, today)
                if at is not None and at <= now < at + SCHEDULE_GRACE and (automation["last_run_at"] or 0) < at:
                    due.append(automation["id"])
                continue
            if automation["owner_id"] not in owners:
                owners[automation["owner_id"]] = self._user(automation["owner_id"])
            owner = owners[automation["owner_id"]]
            if trigger["type"] == "event":
                if self._pressed(automation, owner, trigger, devices, now, today):
                    due.append(automation["id"])
                continue
            holds = owner is not None and self._condition(owner, trigger, devices, controllers, systems)
            watch = self.watch.get(automation["id"])
            if watch is None:
                # After a restart a condition that is already true is not news: it does not fire.
                # After a takeover, though, a controller that is offline is news: it was online under the
                # previous central (or was the previous central), so its alert does fire.
                quiet = self.first_tick and not (self.takeover and trigger["type"] == "controller")
                watch = self.watch[automation["id"]] = {"since": now if holds else None, "fired": holds and quiet}
            if not holds:
                watch.update(since=None, fired=False)
                continue
            if watch["since"] is None:
                watch["since"] = now
            if not watch["fired"] and now - watch["since"] >= trigger["for_minutes"] * 60:
                watch["fired"] = True
                if today.weekday() in trigger["days"] and in_schedule(now, trigger.get("schedule")):
                    if self._runaway(automation, now):
                        continue
                    if self._paced(automation, now):
                        due.append(automation["id"])
                    else:
                        self.deferred.add(automation["id"])
        # Runs held back by a loop's limit: they go when their turn comes, if the condition still holds.
        by_id = {item["id"]: item for item in self._automations()}
        for automation_id in list(self.deferred):
            automation, watch = by_id.get(automation_id), self.watch.get(automation_id)
            if automation is None or not automation["enabled"] or not watch or watch["since"] is None:
                self.deferred.discard(automation_id)
            elif automation_id not in due and self._paced(automation, now):
                self.deferred.discard(automation_id)
                due.append(automation_id)
        self.first_tick = False
        return due

    def _run_quietly(self, automation_id):
        try:
            self.run_automation(automation_id, None)
        except ApiFailure:
            pass  # deleted meanwhile, its owner is gone, or still running from the previous trigger
