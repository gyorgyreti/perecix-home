"""Two-step sign-in (TOTP, RFC 6238): a 6-digit code from an authenticator app after the password.

Turning it on: `setup` (with the current password) gives a new secret and its otpauth:// address for the app's QR
code; `enable` with the first code turns it on and gives 10 one-time backup codes (shown once; only their hashes are
kept). Signing in then needs a code: `verify` takes the app's code (the current 30 s step or the one next to it, never
a step used before) or a backup code (used up). An admin can turn it off for a user who lost their phone.

The secret is kept encrypted with the key that never goes into the database (the mail key: `fernet()`), so neither the
replica on the standby controllers nor a downloaded backup gives it away by itself.
"""

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from urllib.parse import quote

from server.errors import ApiFailure

STEP = 30
DIGITS = 6
BACKUP_CODES = 10
ISSUER = "Perecix Home"


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def code_at(secret, step):
    """The code of a 30-second step (RFC 6238 with HMAC-SHA1, as every authenticator app does it)."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** DIGITS).zfill(DIGITS)


def uri(secret, email):
    label = quote("%s:%s" % (ISSUER, email))
    return "otpauth://totp/%s?secret=%s&issuer=%s&digits=%d&period=%d" % (label, secret, quote(ISSUER), DIGITS, STEP)


def _hash(code):
    return hashlib.sha256(code.replace("-", "").strip().lower().encode()).hexdigest()


def _clean_code(code):
    return code.replace(" ", "").replace("-", "").strip().lower() if isinstance(code, str) and len(code) <= 32 else ""


class TwoFactor:
    def __init__(self, db, lock, fernet, now=time.time):
        """`fernet()` gives the encryption of the secrets (the mail key's Fernet)."""
        self.db, self.lock, self.fernet, self.now = db, lock, fernet, now

    def initialize(self):
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS two_factor (
                user_id TEXT PRIMARY KEY, secret TEXT, pending TEXT, enabled_at REAL, backup TEXT NOT NULL DEFAULT '[]',
                last_step INTEGER NOT NULL DEFAULT 0)""")

    def _row(self, user_id):
        with self.lock:
            return self.db.execute("SELECT * FROM two_factor WHERE user_id = ?", (user_id,)).fetchone()

    def _secret(self, value):
        return self.fernet().decrypt(value.encode("ascii")).decode("ascii")

    def status(self, user_id):
        row = self._row(user_id)
        on = bool(row and row["secret"])
        return {"enabled": on, "backup_codes_left": len(json.loads(row["backup"])) if on else 0}

    def enabled(self, user_id):
        return self.status(user_id)["enabled"]

    def setup(self, user):
        """A new secret, waiting for its first code -> {"secret", "uri"} (for the app's QR code)."""
        secret = new_secret()
        sealed = self.fernet().encrypt(secret.encode("ascii")).decode("ascii")
        with self.lock, self.db:
            self.db.execute("""INSERT INTO two_factor (user_id, pending) VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET pending = excluded.pending""", (user["id"], sealed))
        return {"secret": secret, "uri": uri(secret, user["email"])}

    def enable(self, user, code):
        """Turns it on with the first code of the new secret -> {"backup_codes": [...]} (shown this once)."""
        row = self._row(user["id"])
        if row is None or not row["pending"]:
            raise ApiFailure(409, "setup_required", "Start the setup first")
        secret = self._secret(row["pending"])
        step = self._matching_step(secret, _clean_code(code), 0)
        if step is None:
            raise ApiFailure(400, "invalid_code", "The code is not right", {"code": "invalid_code"})
        codes = ["%s-%s" % (secrets.token_hex(2), secrets.token_hex(2)) for _ in range(BACKUP_CODES)]
        with self.lock, self.db:
            self.db.execute("""UPDATE two_factor SET secret = pending, pending = NULL, enabled_at = ?, backup = ?,
                last_step = ? WHERE user_id = ?""", (self.now(), json.dumps([_hash(item) for item in codes]), step, user["id"]))
        return {"backup_codes": codes}

    def disable(self, user_id):
        with self.lock, self.db:
            self.db.execute("DELETE FROM two_factor WHERE user_id = ?", (user_id,))

    def _matching_step(self, secret, code, last_step):
        if len(code) != DIGITS or not code.isdigit():
            return None
        now = int(self.now() // STEP)
        for step in (now - 1, now, now + 1):
            if step > last_step and hmac.compare_digest(code_at(secret, step), code):
                return step
        return None

    def verify(self, user_id, code):
        """A sign-in's second step: the app's code or a backup code -> "code" | "backup" | None (wrong)."""
        row = self._row(user_id)
        if row is None or not row["secret"]:
            return None
        code = _clean_code(code)
        step = self._matching_step(self._secret(row["secret"]), code, row["last_step"])
        if step is not None:
            with self.lock, self.db:
                self.db.execute("UPDATE two_factor SET last_step = ? WHERE user_id = ? AND last_step < ?", (step, user_id, step))
            return "code"
        backup = json.loads(row["backup"])
        if code and _hash(code) in backup:
            backup.remove(_hash(code))
            with self.lock, self.db:
                self.db.execute("UPDATE two_factor SET backup = ? WHERE user_id = ?", (json.dumps(backup), user_id))
            return "backup"
        return None
