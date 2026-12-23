"""Personal API tokens: how an outside app (a phone app, another controller, a script) uses the public API v1.

A user makes a token in their account settings and can revoke it any time. The token itself is shown once, at
creation; only its SHA-256 is stored. A token acts as its user, with that user's access to devices, and never
more: "read" lets it only read (/api/v1 GET), "control" also send commands (/api/v1 POST). It works on /api/v1
only, never on the web UI's own endpoints (no account or admin changes with a token).

An **AI token** ("ai") is for the user's own AI (the Claude app's connection, an AI chat): it expires, and every
command it sends is checked against the AI levels (server/ai_policy.py): denied, held for the user's approval, or let
through. An app signed in from the internet (OAuth, server/ai_oauth.py) gets an AI token as its connection too, but
uses only short-lived access tokens for it.

    Authorization: Bearer gh_...
"""

import hashlib
import json
import re
import secrets
import time
import uuid

PREFIX = "gh_"
SCOPES = ("read", "control", "ai")
AI_DAYS, MAX_AI_DAYS = 90, 365
MAX_TOKENS = 20
NAME = re.compile(r"[^\x00-\x1f\x7f]{1,60}")
USED_EVERY = 300  # last use is written at most this often (seconds)


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class ApiTokens:
    def __init__(self, db, lock, now=time.time):
        self.db, self.lock, self.now = db, lock, now
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS api_tokens (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
                hint TEXT NOT NULL, scope TEXT NOT NULL, created_at REAL NOT NULL, last_used_at REAL)""")
            # Added later: when the token stops working (AI tokens; None: never).
            columns = {row[1] for row in self.db.execute("PRAGMA table_info(api_tokens)")}
            if "expires_at" not in columns:
                self.db.execute("ALTER TABLE api_tokens ADD COLUMN expires_at REAL")
            # Added later: an AI token's own narrowing ({"read_only", "camera"}; JSON).
            if "options" not in columns:
                self.db.execute("ALTER TABLE api_tokens ADD COLUMN options TEXT")

    @staticmethod
    def _public(row):
        return {"id": row["id"], "name": row["name"], "hint": row["hint"], "scope": row["scope"],
                "created_at": row["created_at"], "last_used_at": row["last_used_at"],
                "expires_at": row["expires_at"] if "expires_at" in row.keys() else None,
                **({"options": json.loads(row["options"])} if "options" in row.keys() and row["options"] else {})}

    def create(self, user_id, name, scope, days=None, options=None, origin=None):
        """A new token for a user -> (its public record, the token itself, shown only now). An AI token expires
        after `days` (default AI_DAYS); the others never. `origin` (set by the central only): how an AI connection
        was made ({"via": "oauth", "app": "Claude"}: signed in from the app; none: a token for the local bridge)."""
        name = name.strip() if isinstance(name, str) else ""
        if not NAME.fullmatch(name) or scope not in SCOPES:
            raise ValueError("A token needs a name (1-60 characters) and a scope (read, control or ai)")
        if scope == "ai":
            days = AI_DAYS if days is None else days
            if type(days) is not int or not 1 <= days <= MAX_AI_DAYS:
                raise ValueError("An AI token lasts 1-%d days" % MAX_AI_DAYS)
        elif days is not None or options is not None:
            raise ValueError("Only an AI token expires or is narrowed")
        if options is not None and (not isinstance(options, dict) or set(options) - {"read_only", "camera"}
                                    or any(type(value) is not bool for value in options.values())):
            raise ValueError("An AI token's options are read_only and camera (true or false)")
        token = PREFIX + secrets.token_urlsafe(32)
        record = {"id": "t-" + uuid.uuid4().hex[:12], "user_id": user_id, "name": name, "token_hash": token_hash(token),
                  "hint": token[-4:], "scope": scope, "created_at": self.now(), "last_used_at": None,
                  "expires_at": self.now() + days * 86400 if scope == "ai" else None,
                  "options": json.dumps({**(options or {}), **(origin or {})}) if options or origin else None}
        with self.lock, self.db:
            count = self.db.execute("SELECT COUNT(*) FROM api_tokens WHERE user_id = ?", (user_id,)).fetchone()[0]
            if count >= MAX_TOKENS:
                raise ValueError("At most %d tokens per user" % MAX_TOKENS)
            self.db.execute("""INSERT INTO api_tokens (id, user_id, name, token_hash, hint, scope, created_at, last_used_at,
                expires_at, options) VALUES (:id, :user_id, :name, :token_hash, :hint, :scope, :created_at, :last_used_at,
                :expires_at, :options)""", record)
        return self._public(record), token

    def list(self, user_id):
        with self.lock:
            rows = self.db.execute("SELECT * FROM api_tokens WHERE user_id = ? ORDER BY created_at", (user_id,)).fetchall()
        return [self._public(row) for row in rows]

    def revoke(self, user_id, token_id):
        """True when the user's token was there (and is gone now)."""
        with self.lock, self.db:
            return self.db.execute("DELETE FROM api_tokens WHERE id = ? AND user_id = ?", (token_id, user_id)).rowcount > 0

    def revoke_all(self, user_id):
        with self.lock, self.db:
            self.db.execute("DELETE FROM api_tokens WHERE user_id = ?", (user_id,))

    def renew(self, user_id, token_id, days=AI_DAYS):
        """An AI token's expiry moved to `days` from now; False when the user has no such AI token."""
        if type(days) is not int or not 1 <= days <= MAX_AI_DAYS:
            raise ValueError("An AI token lasts 1-%d days" % MAX_AI_DAYS)
        with self.lock, self.db:
            return self.db.execute("UPDATE api_tokens SET expires_at = ? WHERE id = ? AND user_id = ? AND scope = 'ai'",
                                   (self.now() + days * 86400, token_id, user_id)).rowcount > 0

    def details(self, token):
        """{"user_id", "scope", "id", "name"} of a valid token (not expired), or None. Notes the last use."""
        found = self._find(token)
        return None if found is None else {"user_id": found["user_id"], "scope": found["scope"], "id": found["id"],
                                           "name": found["name"], "options": json.loads(found["options"] or "{}")}

    def set_options(self, user_id, token_id, options):
        """An AI token's narrowing and origin replaced (the chat's connection when its settings change)."""
        with self.lock, self.db:
            return self.db.execute("UPDATE api_tokens SET options = ? WHERE id = ? AND user_id = ? AND scope = 'ai'",
                                   (json.dumps(options), token_id, user_id)).rowcount > 0

    def details_by_id(self, token_id):
        """details() of a connection by its id (an OAuth access token's), or None when it is gone or expired."""
        with self.lock:
            row = self.db.execute("SELECT * FROM api_tokens WHERE id = ?", (token_id,)).fetchone()
            if row is None or row["expires_at"] is not None and row["expires_at"] <= self.now():
                return None
            if row["last_used_at"] is None or self.now() - row["last_used_at"] >= USED_EVERY:
                with self.db:
                    self.db.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (self.now(), row["id"]))
        return {"user_id": row["user_id"], "scope": row["scope"], "id": row["id"], "name": row["name"],
                "options": json.loads(row["options"] or "{}")}

    def owner(self, token_id):
        """The user of a valid (not expired) token by its id, or None."""
        with self.lock:
            row = self.db.execute("SELECT user_id, expires_at FROM api_tokens WHERE id = ?", (token_id,)).fetchone()
        return None if row is None or row["expires_at"] is not None and row["expires_at"] <= self.now() else row["user_id"]

    def lookup(self, token):
        """(user id, scope) of a valid token, or None. Notes the last use (now and then)."""
        found = self._find(token)
        return None if found is None else (found["user_id"], found["scope"])

    def _find(self, token):
        if not isinstance(token, str) or not token.startswith(PREFIX) or len(token) > 100:
            return None
        with self.lock:
            row = self.db.execute("SELECT * FROM api_tokens WHERE token_hash = ?", (token_hash(token),)).fetchone()
            if row is None or row["expires_at"] is not None and row["expires_at"] <= self.now():
                return None
            if row["last_used_at"] is None or self.now() - row["last_used_at"] >= USED_EVERY:
                with self.db:
                    self.db.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (self.now(), row["id"]))
        return row


def bearer(headers):
    """The token of an "Authorization: Bearer ..." header, or None."""
    value = headers.get("Authorization") or ""
    return value[7:].strip() if value[:7].lower() == "bearer " else None
