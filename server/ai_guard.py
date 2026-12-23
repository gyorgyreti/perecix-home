"""The central's gate for an AI: what an AI token may send now (server/ai_policy.py says what it may at all).

- **Approvals:** a command (or scene, automation) at "confirm" waits here until its user approves it in Perecix Home
  with their own sign-in (an AI token cannot approve), at most MAX_PENDING per AI token, for APPROVAL_SECONDS.
- **Limits:** at most COMMANDS_PER_MINUTE commands a minute per AI token, DEVICE_PER_MINUTE to one device.
- **Emergency stop:** a user stops all their AI connections; an admin stops every AI at once.
- A scene's or automation's level is its strictest step's.
"""

import collections
import json
import time
import uuid

from server.ai_policy import RANK, kept_from_voice, strictest

MAX_PENDING = 3
APPROVAL_SECONDS = 10 * 60
PROPOSAL_SECONDS = 24 * 3600  # a scene or automation an AI proposes waits a day (it is read, maybe edited, first)
COMMANDS_PER_MINUTE = 30
DEVICE_PER_MINUTE = 10
EVERYONE = "*"
MAIN = ("switch", "light", "media", "climate", "swing", "cover", "vacuum", "appliance")


class AiGuard:
    def __init__(self, db, lock, now=time.time):
        self.db, self.lock, self.now = db, lock, now
        self.sent = collections.defaultdict(collections.deque)  # token id or (token, device) -> times

    def initialize(self):
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS ai_approvals (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL, token_id TEXT, token_name TEXT, kind TEXT NOT NULL,
                target TEXT, device_id TEXT, request TEXT NOT NULL, summary TEXT NOT NULL, status TEXT NOT NULL,
                created_at REAL NOT NULL, expires_at REAL NOT NULL, decided_at REAL, result TEXT)""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS ai_stop (
                user_id TEXT PRIMARY KEY, stopped_at REAL NOT NULL, stopped_by TEXT)""")

    # ---- emergency stop -------------------------------------------------------------------------------------

    def stopped(self, user_id):
        """None, or "mine" / "everyone": why this user's AI connections are stopped."""
        with self.lock:
            rows = {row["user_id"] for row in self.db.execute("SELECT user_id FROM ai_stop WHERE user_id IN (?, ?)",
                                                               (user_id, EVERYONE))}
        return "everyone" if EVERYONE in rows else "mine" if user_id in rows else None

    def set_stop(self, user_id, on, everyone=False, by=None):
        key = EVERYONE if everyone else user_id
        with self.lock, self.db:
            if on:
                self.db.execute("INSERT OR REPLACE INTO ai_stop (user_id, stopped_at, stopped_by) VALUES (?, ?, ?)",
                                (key, self.now(), by))
                # What waits for approval from the stopped connections is dropped too.
                if everyone:
                    self.db.execute("UPDATE ai_approvals SET status = 'cancelled', decided_at = ? WHERE status = 'pending'",
                                    (self.now(),))
                else:
                    self.db.execute("""UPDATE ai_approvals SET status = 'cancelled', decided_at = ?
                        WHERE status = 'pending' AND user_id = ?""", (self.now(), user_id))
            else:
                self.db.execute("DELETE FROM ai_stop WHERE user_id = ?", (key,))

    # ---- limits ---------------------------------------------------------------------------------------------

    def within_limit(self, token_id, device_key):
        """Counts one command; False when the token went over its limit (then it is not counted)."""
        now = self.now()
        whole, device = self.sent[token_id], self.sent[(token_id, device_key)]
        for times in (whole, device):
            while times and now - times[0] > 60:
                times.popleft()
        if len(whole) >= COMMANDS_PER_MINUTE or len(device) >= DEVICE_PER_MINUTE:
            return False
        whole.append(now)
        device.append(now)
        return True

    # ---- approvals ------------------------------------------------------------------------------------------

    def _expire(self):
        with self.lock, self.db:
            self.db.execute("UPDATE ai_approvals SET status = 'expired' WHERE status = 'pending' AND expires_at <= ?",
                            (self.now(),))

    @staticmethod
    def _public(row):
        return {"id": row["id"], "kind": row["kind"], "token_id": row["token_id"], "token_name": row["token_name"],
                "target": row["target"],
                "device_id": row["device_id"], "summary": json.loads(row["summary"]), "status": row["status"],
                "created_at": row["created_at"], "expires_at": row["expires_at"], "decided_at": row["decided_at"],
                "result": json.loads(row["result"]) if row["result"] else None}

    def request(self, user_id, token, kind, target, device_id, request, summary, seconds=APPROVAL_SECONDS):
        """A new approval request -> its public record; raises OverflowError when the token has MAX_PENDING."""
        self._expire()
        now = self.now()
        with self.lock, self.db:
            waiting = self.db.execute("SELECT COUNT(*) FROM ai_approvals WHERE token_id = ? AND status = 'pending'",
                                      (token["id"],)).fetchone()[0]
            if waiting >= MAX_PENDING:
                raise OverflowError("too many requests wait for approval")
            row = {"id": "a-" + uuid.uuid4().hex[:12], "user_id": user_id, "token_id": token["id"],
                   "token_name": token.get("name"), "kind": kind, "target": target, "device_id": device_id,
                   "request": json.dumps(request, ensure_ascii=False), "summary": json.dumps(summary, ensure_ascii=False),
                   "status": "pending", "created_at": now, "expires_at": now + seconds, "decided_at": None,
                   "result": None}
            self.db.execute("""INSERT INTO ai_approvals (id, user_id, token_id, token_name, kind, target, device_id,
                request, summary, status, created_at, expires_at, decided_at, result) VALUES (:id, :user_id, :token_id,
                :token_name, :kind, :target, :device_id, :request, :summary, :status, :created_at, :expires_at,
                :decided_at, :result)""", row)
        return self._public(row)

    def pending(self, user_id):
        """The user's own requests waiting for approval (the one who asked approves: an AI acts as its user)."""
        self._expire()
        with self.lock:
            rows = self.db.execute("""SELECT * FROM ai_approvals WHERE user_id = ? AND status = 'pending'
                ORDER BY created_at""", (user_id,)).fetchall()
        return [self._public(row) for row in rows]

    def recent(self, user_id, limit=30):
        with self.lock:
            rows = self.db.execute("SELECT * FROM ai_approvals WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
                                   (user_id, limit)).fetchall()
        return [self._public(row) for row in rows]

    def take(self, user_id, approval_id, approve):
        """The user's decision -> (the request to carry out or None, its public record); LookupError when it is not
        the user's or no longer waits (decided, expired)."""
        self._expire()
        with self.lock, self.db:
            row = self.db.execute("SELECT * FROM ai_approvals WHERE id = ? AND user_id = ?", (approval_id, user_id)).fetchone()
            if row is None or row["status"] != "pending":
                raise LookupError("no such request waiting")
            status = "approved" if approve else "rejected"
            self.db.execute("UPDATE ai_approvals SET status = ?, decided_at = ? WHERE id = ?", (status, self.now(), approval_id))
            row = self.db.execute("SELECT * FROM ai_approvals WHERE id = ?", (approval_id,)).fetchone()
        return (json.loads(row["request"]) if approve else None), self._public(row)

    def done(self, approval_id, ok, result):
        with self.lock, self.db:
            self.db.execute("UPDATE ai_approvals SET status = ?, result = ? WHERE id = ?",
                            ("executed" if ok else "failed", json.dumps(result, ensure_ascii=False), approval_id))


def action_commands(action, devices):
    """(target, device id, command) a scene's or automation's step would send, for its AI level (not sent)."""
    if action.get("type") == "device":
        device = devices.get((action.get("target"), action.get("device_id")))
        if device is None:
            return []
        on = bool((action.get("state") or {}).get("on", True))
        if isinstance(device.get("channels"), list):
            channel = action.get("channel", 1)
            item = next((capability for each in device["channels"] if each.get("index") == channel
                         for capability in each.get("capabilities") or [] if capability.get("type") in MAIN), None)
            if item is None:
                return []
            return [(action["target"], action["device_id"], {"action": "capability", "params": {
                "channel": channel, "capability": item["type"], "instance": item.get("instance", 1),
                **({"action": "open" if on else "close", "args": {}} if item["type"] == "cover" else {"set": {"on": on}})}})]
        return [(action["target"], action["device_id"], {"on": on})]
    if action.get("type") == "tag":
        tag, on, found = str(action.get("tag", "")).casefold(), bool((action.get("state") or {}).get("on")), []
        for (target, device_id), device in devices.items():
            for channel in device.get("channels") or [{"index": 1, "tags": device.get("tags")}]:
                if any(str(item).casefold() == tag for item in channel.get("tags") or []):
                    found += action_commands({"type": "device", "target": target, "device_id": device_id,
                                              "channel": channel.get("index", 1), "state": {"on": on}}, devices)
        return found
    return []


def steps_kept_from_voice(actions, devices, scenes, seen=None):
    """Whether a scene's or automation's steps hold one a voice satellite may not start (ai_policy.kept_from_voice)."""
    seen = seen or set()
    for action in actions:
        scene = scenes.get(action.get("scene_id")) if action.get("type") == "scene" else None
        if scene and scene["id"] not in seen and steps_kept_from_voice(scene["actions"], devices, scenes, seen | {scene["id"]}):
            return True
        commands = action_commands(action, devices)
        if action.get("type") == "setting" and (action.get("target"), action.get("device_id")) in devices:
            params = {key: action.get(key, 1) for key in ("channel", "capability", "instance")}
            if action.get("property") is None:
                params.update(action=action.get("action") or "press", args=action.get("args") or {})
            else:
                params["set"] = {action["property"]: action.get("value")}
            commands = [(action["target"], action["device_id"], {"action": "capability", "params": params})]
        if any(kept_from_voice(devices[(target, device_id)], command) for target, device_id, command in commands):
            return True
    return False


def steps_level(policy, actions, devices, scenes=None, seen=None):
    """The strictest AI level of a list of steps (a scene's or automation's; a scene inside counts with its own)."""
    level, seen = "allow", seen or set()
    for action in actions:
        if action.get("type") == "setting":
            level = strictest(level, "confirm")  # a device's setting (an installer's limit among them)
        elif action.get("type") == "scene" and scenes is not None and action.get("scene_id") not in seen:
            scene = scenes.get(action.get("scene_id"))
            if scene:
                level = strictest(level, steps_level(policy, scene["actions"], devices, scenes, seen | {scene["id"]}))
        for target, device_id, command in action_commands(action, devices):
            level = strictest(level, policy.command_level(target, devices[(target, device_id)], command)[0])
        if RANK[level] == RANK["deny"]:
            break
    return level
