"""Accounts of the central: users, roles, access grants, access requests and notifications.

Users live only in the central's database; email and password are required.
Admins see and manage everything. A user sees only the controllers and
devices granted to them, at the level "view" (state and analytics) or
"control" (also commands). A grant on a controller covers all its devices,
including ones added later; a device grant covers that device only.

Notifications are stored for the in-app list and, by the user's choice, also
sent by email (through the account the admin set up in `mailer.py`; while it is
off, only to the DEV mock mailbox) and as Web Push to the subscribed browsers.
"""
import base64
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
import uuid
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from server.errors import ApiFailure

PBKDF2_ROUNDS = 600000
PASSWORD_MIN_LENGTH = 8
RESET_MINUTES = 30  # how long a password reset link works (once)
RESET_ROUTE = "/#/uj-jelszo/"
LEVELS = ("view", "control")
RANK = {None: 0, "view": 1, "control": 2}
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")
DEFAULT_ADMIN_EMAIL = "dev@george-home.local"
# Web Push is only sent to the browsers' own push services (never to an arbitrary URL).
PUSH_HOSTS = frozenset(("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"))
PUSH_HOST_SUFFIXES = (".notify.windows.com", ".push.apple.com")
MAX_PUSH_SUBSCRIPTIONS = 10
# A fixed salt for comparing against when the email is unknown, so both cases take as long.
_DUMMY_SALT = bytes(16)


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    return salt.hex(), hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS).hex()


def password_matches(password, salt_hex, hash_hex):
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), PBKDF2_ROUNDS).hex()
    return hmac.compare_digest(candidate, hash_hex)


def clean_email(value):
    if not isinstance(value, str):
        raise ApiFailure(400, "invalid_email", "Invalid email address", {"email": "invalid_email"})
    email = value.strip().lower()
    if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
        raise ApiFailure(400, "invalid_email", "Invalid email address", {"email": "invalid_email"})
    return email


def clean_password(value, field="password"):
    if not isinstance(value, str) or len(value) > 1024:
        raise ApiFailure(400, "invalid_request", "Invalid password", {field: "invalid"})
    if len(value) < PASSWORD_MIN_LENGTH:
        raise ApiFailure(400, "weak_password", "The password must be at least 8 characters long", {field: "weak_password"})
    return value


def clean_name(value, fallback):
    if value is None or (isinstance(value, str) and not value.strip()):
        return fallback
    if not isinstance(value, str) or len(value.strip()) > 80:
        raise ApiFailure(400, "invalid_name", "The name must be 1–80 characters long", {"name": "invalid_name"})
    return value.strip()


def higher(a, b):
    return a if RANK[a] >= RANK[b] else b


# Grants beyond a controller ("" device) and a device: a channel ("<device id>#<channel>") and a tag (target TAG,
# device the tag's casefolded form; it covers every channel with that tag, also ones tagged later).
TAG = "#tag"


def channel_key(device_id, channel):
    return "%s#%d" % (device_id, channel)


def tag_key(tag):
    return " ".join(tag.split()).casefold()


# --- Web Push (RFC 8291 message encryption, RFC 8188 aes128gcm, RFC 8292 VAPID) -------------------

def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64url(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hkdf(salt, key_material, info, length):
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(key_material)


def encrypt_push(payload, p256dh, auth, server_key=None, salt=None):
    """Encrypts a push message for one browser subscription (one aes128gcm record)."""
    receiver_public = unb64url(p256dh)
    auth_secret = unb64url(auth)
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), receiver_public)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    server_public = server_key.public_key().public_bytes(serialization.Encoding.X962,
                                                         serialization.PublicFormat.UncompressedPoint)
    shared_secret = server_key.exchange(ec.ECDH(), receiver)
    key_material = _hkdf(auth_secret, shared_secret, b"WebPush: info\x00" + receiver_public + server_public, 32)
    salt = salt or os.urandom(16)
    content_key = _hkdf(salt, key_material, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, key_material, b"Content-Encoding: nonce\x00", 12)
    ciphertext = AESGCM(content_key).encrypt(nonce, payload + b"\x02", None)
    header = salt + (4096).to_bytes(4, "big") + bytes([len(server_public)]) + server_public
    return header + ciphertext


def vapid_token(private_key, audience, subject, now=None):
    """Signed JWT (ES256) that identifies this server to the push service."""
    header = b64url(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = b64url(json.dumps({"aud": audience, "exp": int((now or time.time()) + 12 * 3600), "sub": subject},
                               separators=(",", ":")).encode())
    signing_input = ("%s.%s" % (header, claims)).encode("ascii")
    r, s = decode_dss_signature(private_key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    return "%s.%s" % (signing_input.decode("ascii"), b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big")))


def valid_push_endpoint(url):
    if not isinstance(url, str) or len(url) > 1024:
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and not parts.username and not parts.password and port in (None, 443) \
        and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES))


def valid_push_keys(p256dh, auth):
    try:
        public = unb64url(p256dh)
        secret = unb64url(auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
    except (TypeError, ValueError):
        return False
    return len(public) == 65 and len(secret) == 16


# --- Notification texts for email and push (the in-app list is translated by the UI) --------------

TEXTS = {
    "hu": {
        "user_registered": ("Új felhasználó: {name}",
                            "{name} ({email}) regisztrált a Perecix Home-ba. Hozzáférést az admin felületen adhatsz neki.",
                            "/#/admin/felhasznalok"),
        "access_requested": ("Hozzáférési kérés: {item}", "{user} {level} jogot kér ehhez: {item}.{message}", "/#/admin"),
        "access_approved": ("Jóváhagyva: {item}", "Megkaptad a(z) {level} jogot ehhez: {item}.", "/"),
        "access_rejected": ("Elutasítva: {item}", "Az admin elutasította a(z) {level} jogra vonatkozó kérésedet ehhez: {item}.",
                            "/#/beallitasok"),
        "access_changed": ("Megváltoztak a hozzáféréseid",
                           "Egy admin módosította, mely vezérlőkhöz és eszközökhöz férsz hozzá.", "/"),
        "role_admin": ("Admin jogot kaptál", "Mostantól te is kezelheted a felhasználókat és a jogosultságokat.", "/#/admin"),
        "role_user": ("Megszűnt az admin jogod", "Mostantól csak a neked adott vezérlőket és eszközöket éred el.", "/"),
        "test": ("Teszt értesítés", "Ha ezt látod, az értesítések működnek.", "/#/beallitasok"),
        "automation": ("{name}", "{text}{picture}", "/"),
        "automation_blocked": ("Leállítva: {name}",
                               "Az automatizmus 1 percen belül 7-nél többször futott volna, ezért leállítottuk: valószínűleg egy "
                               "másik automatizmussal vagy eszközzel körbe indítják egymást. Újraindításkor megadhatod, "
                               "percenként legfeljebb hányszor fusson.", "/#/automatizmusok"),
        "failover": ("Központváltás: {name} vette át a központ szerepét",
                     "Elérhetetlen vezérlő: {item}. A régi központ kiesett – nézd meg azonnal, mi történt vele.", "/"),
        "levels": {"view": "megtekintési", "control": "vezérlési"},
        "message": " Üzenet: „{message}”",
        "picture": "\n\nA kamera képe az alkalmazásban, az értesítések között látszik.",
        "footer": "Megnyitás: {url}\n\nEzt a levelet a Perecix Home küldte. Az értesítéseket a fiókbeállításokban kapcsolhatod ki.",
        "reset": ("Új jelszó a Perecix Home-hoz",
                  "Valaki (remélhetőleg te) új jelszót kért ehhez a fiókhoz: {email}.\n\nAz új jelszót itt adhatod meg, "
                  "{minutes} percen belül, egyszer:\n{url}\n\nHa nem te kérted, hagyd figyelmen kívül ezt a levelet: a "
                  "jelszavad nem változik."),
    },
    "en": {
        "user_registered": ("New user: {name}",
                            "{name} ({email}) registered in Perecix Home. You can give them access on the admin page.",
                            "/#/admin/felhasznalok"),
        "access_requested": ("Access request: {item}", "{user} asks for {level} access to {item}.{message}", "/#/admin"),
        "access_approved": ("Approved: {item}", "You now have {level} access to {item}.", "/"),
        "access_rejected": ("Declined: {item}", "An admin declined your request for {level} access to {item}.",
                            "/#/beallitasok"),
        "access_changed": ("Your access has changed", "An admin changed which controllers and devices you can access.", "/"),
        "role_admin": ("You are now an admin", "You can now manage users and permissions too.", "/#/admin"),
        "role_user": ("Your admin rights were removed", "From now on you reach only the controllers and devices given to you.", "/"),
        "test": ("Test notification", "If you can see this, notifications work.", "/#/beallitasok"),
        "automation": ("{name}", "{text}{picture}", "/"),
        "automation_blocked": ("Stopped: {name}",
                               "The automation would have run more than 7 times within a minute, so it was stopped: another "
                               "automation or a device probably keeps starting it. When you turn it on again you can set how "
                               "many times a minute it may run.", "/#/automatizmusok"),
        "failover": ("Central moved: {name} took over the central role",
                     "Unreachable controller: {item}. The previous central failed – check it right away.", "/"),
        "levels": {"view": "view", "control": "control"},
        "message": " Message: “{message}”",
        "picture": "\n\nThe camera’s picture is shown in the app, among the notifications.",
        "footer": "Open: {url}\n\nThis email was sent by Perecix Home. You can turn notifications off in your account settings.",
        "reset": ("A new password for Perecix Home",
                  "Someone (hopefully you) asked for a new password for this account: {email}.\n\nSet the new password "
                  "here, within {minutes} minutes, once:\n{url}\n\nIf it was not you, ignore this email: your "
                  "password stays as it is."),
    },
}


def render_notification(kind, data, language):
    texts = TEXTS.get(language, TEXTS["hu"])
    key = ("role_admin" if data.get("role") == "admin" else "role_user") if kind == "role_changed" else kind
    title, body, path = texts[key]
    target_name = data.get("target_name", "")
    item = "%s (%s)" % (data["device_name"], target_name) if data.get("device_name") else target_name
    values = {
        "name": data.get("name", ""), "email": data.get("email", ""), "user": data.get("user_name", ""),
        "item": item, "level": texts["levels"].get(data.get("level"), ""),
        "message": texts["message"].format(message=data["message"]) if data.get("message") else "",
        "text": data.get("text", ""),
        "picture": texts["picture"] if data.get("camera_picture") else "",
    }
    return title.format(**values), body.format(**values), path


class Accounts:
    def __init__(self, db, lock, config, credentials, changed, catalog, mailer):
        """`catalog()` lists every controller and device: [{target, name, devices: [{id, name, kind}]}]."""
        self.db, self.lock, self.config, self.credentials = db, lock, config, credentials
        self.changed, self.catalog, self.mailer = changed, catalog, mailer
        self.deliveries = queue.Queue()
        self.vapid_key = None
        # (target, device id) -> {channel: [tags]} of the stored labels (set by the central; none in tests).
        self.labels = lambda target, device_id: {}

    # --- setup -------------------------------------------------------------------------------------

    def initialize(self):
        """Creates the tables; on first start the DEV user from the secrets file becomes the first admin."""
        db = self.db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
                password_salt TEXT NOT NULL, password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'user')),
                notify_email INTEGER NOT NULL DEFAULT 1, notify_push INTEGER NOT NULL DEFAULT 1,
                created_at REAL NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS user_preferences (
                user_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (user_id, key))""")
            db.execute("""CREATE TABLE IF NOT EXISTS user_widget_layout (
                user_id TEXT NOT NULL, target TEXT NOT NULL, device_id TEXT NOT NULL,
                size TEXT NOT NULL CHECK(size IN ('small', 'medium', 'large')),
                PRIMARY KEY (user_id, target, device_id))""")
            # A user's own arrangement of a camera's lenses' pictures (else the admin's: camera_layout).
            db.execute("""CREATE TABLE IF NOT EXISTS user_camera_layout (
                user_id TEXT NOT NULL, target TEXT NOT NULL, device_id TEXT NOT NULL, layout TEXT NOT NULL,
                PRIMARY KEY (user_id, target, device_id))""")
            # device_id '' = the whole controller (all its devices, also later ones).
            db.execute("""CREATE TABLE IF NOT EXISTS grants (
                user_id TEXT NOT NULL, target TEXT NOT NULL, device_id TEXT NOT NULL DEFAULT '',
                level TEXT NOT NULL CHECK(level IN ('view', 'control')),
                granted_by TEXT, granted_at REAL NOT NULL, PRIMARY KEY (user_id, target, device_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS access_requests (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL, target TEXT NOT NULL, device_id TEXT NOT NULL DEFAULT '',
                target_name TEXT NOT NULL, device_name TEXT,
                level TEXT NOT NULL CHECK(level IN ('view', 'control')), message TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected', 'cancelled')),
                granted_level TEXT, created_at REAL NOT NULL, decided_by TEXT, decided_at REAL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS notifications (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL,
                created_at REAL NOT NULL, read_at REAL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS push_subscriptions (
                endpoint TEXT PRIMARY KEY, user_id TEXT NOT NULL, p256dh TEXT NOT NULL, auth TEXT NOT NULL,
                created_at REAL NOT NULL, last_error TEXT)""")
            db.execute("CREATE TABLE IF NOT EXISTS server_keys (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS password_resets (
                token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL)""")
            # Without a password in the secrets file (an installed home) the first admin is made in the browser (set_up).
            if self.credentials.get("password_hash") and db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
                self._bootstrap_admin()
            row = db.execute("SELECT value FROM server_keys WHERE name = 'vapid_private'").fetchone()
            if row is None:
                key = ec.generate_private_key(ec.SECP256R1())
                pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()).decode("ascii")
                db.execute("INSERT INTO server_keys (name, value) VALUES ('vapid_private', ?)", (pem,))
            else:
                key = serialization.load_pem_private_key(row["value"].encode("ascii"), password=None)
        self.vapid_key = key

    def _bootstrap_admin(self):
        db = self.db
        admin_id = uuid.uuid4().hex
        db.execute("""INSERT INTO users (id, email, name, password_salt, password_hash, role, created_at)
            VALUES (?, ?, ?, ?, ?, 'admin', ?)""",
                   (admin_id, clean_email(self.config.get("admin_email", DEFAULT_ADMIN_EMAIL)),
                    self.config.get("username", "dev"), self.credentials["password_salt"],
                    self.credentials["password_hash"], time.time()))
        # The former single account's preferences and widget sizes become the admin's.
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "ui_preferences" in tables:
            db.execute("INSERT INTO user_preferences (user_id, key, value) SELECT ?, key, value FROM ui_preferences", (admin_id,))
        if "widget_layout" in tables:
            db.execute("""INSERT INTO user_widget_layout (user_id, target, device_id, size)
                SELECT ?, target, device_id, size FROM widget_layout""", (admin_id,))

    def start(self):
        threading.Thread(target=self._delivery_loop, daemon=True).start()

    @property
    def vapid_public_key(self):
        return b64url(self.vapid_key.public_key().public_bytes(serialization.Encoding.X962,
                                                               serialization.PublicFormat.UncompressedPoint))

    # --- users and sign-in -------------------------------------------------------------------------

    def user(self, user_id):
        with self.lock:
            row = self.db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def public(user):
        return {"id": user["id"], "email": user["email"], "name": user["name"], "role": user["role"],
                "created_at": user["created_at"]}

    def authenticate(self, email, password):
        email = email.strip().lower() if isinstance(email, str) else ""
        with self.lock:
            row = self.db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is None:
            password_matches(password, _DUMMY_SALT.hex(), "0" * 64)
            return None
        return dict(row) if password_matches(password, row["password_salt"], row["password_hash"]) else None

    def setup_needed(self):
        """A new home: nobody has an account yet, so the first one made becomes its admin."""
        with self.lock:
            return self.db.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None

    def set_up(self, data):
        """The first account of a new home, an admin. Only once: of two at the same time the second is refused."""
        return self._create(data, first=True)

    def register(self, data):
        user = self._create(data, first=False)
        self.notify(self._admin_ids(), "user_registered", {"user_id": user["id"], "name": user["name"], "email": user["email"]})
        return user

    def _create(self, data, first):
        email = clean_email(data.get("email"))
        password = clean_password(data.get("password"))
        name = clean_name(data.get("name"), email.split("@")[0][:80])
        salt, digest = hash_password(password)
        user_id = uuid.uuid4().hex
        with self.lock, self.db:
            empty = self.db.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None
            if first and not empty:
                raise ApiFailure(409, "already_set_up", "This home already has its first account")
            if not first and empty:
                raise ApiFailure(409, "setup_needed", "This home has no first account yet")
            if self.db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                raise ApiFailure(409, "email_taken", "This email address is already registered", {"email": "email_taken"})
            self.db.execute("""INSERT INTO users (id, email, name, password_salt, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)""", (user_id, email, name, salt, digest, "admin" if first else "user", time.time()))
            if isinstance(data.get("language"), str) and data["language"] in TEXTS:
                self.db.execute("INSERT INTO user_preferences (user_id, key, value) VALUES (?, 'language', ?)",
                                (user_id, json.dumps(data["language"])))
        return self.user(user_id)

    def _admin_ids(self):
        with self.lock:
            return [row["id"] for row in self.db.execute("SELECT id FROM users WHERE role = 'admin'")]

    def update_profile(self, user, data):
        name = clean_name(data.get("name", user["name"]), user["name"])
        email = clean_email(data.get("email", user["email"]))
        if email != user["email"]:
            password = data.get("current_password")
            if not isinstance(password, str) or not password_matches(password, user["password_salt"], user["password_hash"]):
                raise ApiFailure(403, "wrong_password", "The current password is wrong", {"current_password": "wrong_password"})
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM users WHERE email = ? AND id != ?", (email, user["id"])).fetchone():
                raise ApiFailure(409, "email_taken", "This email address is already registered", {"email": "email_taken"})
            self.db.execute("UPDATE users SET name = ?, email = ? WHERE id = ?", (name, email, user["id"]))
        self.changed()
        return self.public(self.user(user["id"]))

    def change_password(self, user, data):
        current = data.get("current_password")
        if not isinstance(current, str) or not password_matches(current, user["password_salt"], user["password_hash"]):
            raise ApiFailure(403, "wrong_password", "The current password is wrong", {"current_password": "wrong_password"})
        salt, digest = hash_password(clean_password(data.get("new_password"), "new_password"))
        with self.lock, self.db:
            self.db.execute("UPDATE users SET password_salt = ?, password_hash = ? WHERE id = ?", (salt, digest, user["id"]))

    def request_password_reset(self, email, language=None):
        """A forgotten password: a one-time link (RESET_MINUTES) goes to the account's email. -> the user, or None
        when there is no such account (the caller answers the same either way, so accounts cannot be probed)."""
        email = email.strip().lower() if isinstance(email, str) else ""
        with self.lock:
            row = self.db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is None:
            return None
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self.lock, self.db:
            self.db.execute("DELETE FROM password_resets WHERE user_id = ? OR expires_at < ?", (row["id"], now))
            self.db.execute("INSERT INTO password_resets (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                            (hashlib.sha256(token.encode()).hexdigest(), row["id"], now, now + RESET_MINUTES * 60))
        texts = TEXTS[self.language(row["id"]) if language not in TEXTS else language]
        subject, body = texts["reset"]
        url = self.mailer.public_url() + RESET_ROUTE + token
        self.mailer.enqueue(row["id"], row["email"], subject, body.format(email=row["email"], minutes=RESET_MINUTES, url=url))
        return dict(row)

    def reset_password(self, token, password):
        """Sets the new password with a reset link's token (once, while it works) -> the user."""
        token_hash = hashlib.sha256(token.encode()).hexdigest() if isinstance(token, str) and len(token) < 200 else ""
        with self.lock:
            row = self.db.execute("SELECT * FROM password_resets WHERE token_hash = ? AND expires_at > ?",
                                  (token_hash, time.time())).fetchone()
        if row is None:
            raise ApiFailure(400, "invalid_reset_link", "The link is not valid any more", {"token": "invalid_reset_link"})
        salt, digest = hash_password(clean_password(password))
        with self.lock, self.db:
            self.db.execute("UPDATE users SET password_salt = ?, password_hash = ? WHERE id = ?", (salt, digest, row["user_id"]))
            self.db.execute("DELETE FROM password_resets WHERE user_id = ?", (row["user_id"],))
        return self.user(row["user_id"])

    def account(self, user):
        with self.lock:
            subscriptions = self.db.execute("SELECT COUNT(*) FROM push_subscriptions WHERE user_id = ?",
                                            (user["id"],)).fetchone()[0]
        return {"user": self.public(user), "notify_email": bool(user["notify_email"]),
                "notify_push": bool(user["notify_push"]), "push_subscriptions": subscriptions,
                "push_public_key": self.vapid_public_key, "mail_enabled": self.mailer.enabled()}

    def set_notification_channels(self, user, data):
        updates = {}
        for key, column in (("email", "notify_email"), ("push", "notify_push")):
            if key in data:
                if type(data[key]) is not bool:
                    raise ApiFailure(400, "invalid_request", "Invalid notification setting")
                updates[column] = int(data[key])
        if not updates:
            raise ApiFailure(400, "invalid_request", "Nothing to change")
        with self.lock, self.db:
            for column, value in updates.items():
                self.db.execute("UPDATE users SET %s = ? WHERE id = ?" % column, (value, user["id"]))
        return self.account(self.user(user["id"]))

    def language(self, user_id):
        with self.lock:
            row = self.db.execute("SELECT value FROM user_preferences WHERE user_id = ? AND key = 'language'",
                                  (user_id,)).fetchone()
        language = json.loads(row["value"]) if row else "hu"
        return language if language in TEXTS else "hu"

    # --- permissions -------------------------------------------------------------------------------

    def grants(self, user_id):
        with self.lock:
            rows = self.db.execute("SELECT target, device_id, level FROM grants WHERE user_id = ?", (user_id,)).fetchall()
        return {(row["target"], row["device_id"]): row["level"] for row in rows}

    @staticmethod
    def level_in(user, grants, target, device_id="", channel=None, labels=None):
        """The user's effective level for a controller (no device), a device's channel, or a device (the best of
        its channels). A channel's level: the controller's, the device's, the channel's own and its tags' grants."""
        if user["role"] == "admin":
            return "control"
        level = grants.get((target, ""))
        if not device_id:
            return level
        level = higher(level, grants.get((target, device_id)))
        labels = labels or {}

        def of_channel(index):
            found = higher(level, grants.get((target, channel_key(device_id, index))))
            for tag in labels.get(index) or []:
                found = higher(found, grants.get((TAG, tag_key(tag))))
            return found
        if channel is not None:
            return of_channel(channel)
        prefix = device_id + "#"
        channels = {1} | set(labels) | {int(key[1][len(prefix):]) for key in grants
                                       if key[0] == target and key[1].startswith(prefix) and key[1][len(prefix):].isdigit()}
        best = None
        for index in channels:
            best = higher(best, of_channel(index))
        return best

    def level(self, user, target, device_id="", channel=None):
        if user["role"] == "admin":
            return "control"
        return self.level_in(user, self.grants(user["id"]), target, device_id, channel,
                             self.labels(target, device_id) if device_id else None)

    def require(self, user, target, device_id, level, channel=None):
        if RANK[self.level(user, target, device_id, channel)] < RANK[level]:
            raise ApiFailure(403, "forbidden", "You have no %s access to this device" % level)

    @staticmethod
    def require_admin(user):
        if user["role"] != "admin":
            raise ApiFailure(403, "forbidden", "Admin rights required")

    def filter_state(self, state, user):
        """Keeps only what the user may see and marks every device with the user's level."""
        grants = {} if user["role"] == "admin" else self.grants(user["id"])
        visible = set()

        def keep(target, devices):
            kept = []
            for device in devices:
                if isinstance(device.get("channels"), list):
                    # Only the channels the user may see, each with its level; the device's is the best of them.
                    channels = []
                    for channel in device["channels"]:
                        level = self.level_in(user, grants, target, device["id"], channel.get("index"),
                                              {channel.get("index"): channel.get("tags") or []})
                        if level:
                            channels.append(dict(channel, access=level))
                    level = None
                    for channel in channels:
                        level = higher(level, channel["access"])
                    # Its tags: only those of the channels the user sees.
                    tags, seen = [], set()
                    for channel in channels:
                        for tag in channel.get("tags") or []:
                            if tag.casefold() not in seen:
                                seen.add(tag.casefold())
                                tags.append(tag)
                    shown = dict(device, channels=channels, access=level, tags=tags)
                else:
                    level = self.level_in(user, grants, target, device["id"], 1, {1: device.get("tags") or []})
                    shown = dict(device, access=level)
                if level:
                    kept.append(shown)
                    visible.add((target, device["id"]))
            return kept

        edges = []
        for edge in state["edges"]:
            devices = keep(edge["id"], edge["devices"])
            controller_level = self.level_in(user, grants, edge["id"])
            if devices or controller_level:
                kept = dict(edge, devices=devices, access=controller_level)
                if user["role"] != "admin":
                    # Version, temperature and disk of the controller are for admins only.
                    kept.pop("system", None)
                    kept.pop("location", None)
                edges.append(kept)
        state["edges"] = edges
        state["commands"] = [command for command in state["commands"]
                             if (command["edge_id"], command["device_id"]) in visible]
        return state

    def account_state(self, user):
        """The account part of the live state: who is signed in, notifications and open requests."""
        with self.lock:
            unread = self.db.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read_at IS NULL",
                                     (user["id"],)).fetchone()[0]
            items = self.db.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 30",
                                    (user["id"],)).fetchall()
            if user["role"] == "admin":
                pending = self.db.execute("SELECT COUNT(*) FROM access_requests WHERE status = 'pending'").fetchone()[0]
            else:
                pending = self.db.execute("SELECT COUNT(*) FROM access_requests WHERE status = 'pending' AND user_id = ?",
                                          (user["id"],)).fetchone()[0]
        return {"account": self.public(user),
                "notifications": {"unread": unread, "items": [self._notification(row) for row in items]},
                "requests_pending": pending}

    # --- access requests ---------------------------------------------------------------------------

    def _resolve(self, target, device_id):
        """Names of a controller and device from the catalog, or a 404."""
        entry = next((item for item in self.catalog() if item["target"] == target), None)
        if entry is None:
            raise ApiFailure(404, "unknown_controller", "Controller not found")
        if not device_id:
            return entry["name"], None
        device = next((item for item in entry["devices"] if item["id"] == device_id), None)
        if device is None:
            raise ApiFailure(404, "unknown_device", "Device not found")
        return entry["name"], device["name"]

    def create_requests(self, user, data):
        if user["role"] == "admin":
            raise ApiFailure(400, "admin_has_access", "Admins already have access to everything")
        items, level, message = data.get("items"), data.get("level"), data.get("message") or ""
        if not isinstance(items, list) or not 0 < len(items) <= 50 or level not in LEVELS \
                or not isinstance(message, str) or len(message) > 500:
            raise ApiFailure(400, "invalid_request", "Invalid access request")
        grants = self.grants(user["id"])
        resolved = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("target"), str) \
                    or not isinstance(item.get("device_id") or "", str):
                raise ApiFailure(400, "invalid_request", "Invalid access request")
            target, device_id = item["target"], item.get("device_id") or ""
            target_name, device_name = self._resolve(target, device_id)
            if RANK[self.level_in(user, grants, target, device_id)] >= RANK[level]:
                raise ApiFailure(409, "already_granted", "You already have this access")
            if (target, device_id) in {(entry[0], entry[1]) for entry in resolved}:
                continue
            resolved.append((target, device_id, target_name, device_name))
        created = []
        now = time.time()
        with self.lock, self.db:
            pending = {(row["target"], row["device_id"]) for row in self.db.execute(
                "SELECT target, device_id FROM access_requests WHERE user_id = ? AND status = 'pending'", (user["id"],))}
            if any((target, device_id) in pending for target, device_id, _, _ in resolved):
                raise ApiFailure(409, "already_requested", "There is already an open request for this")
            for target, device_id, target_name, device_name in resolved:
                request_id = uuid.uuid4().hex
                self.db.execute("""INSERT INTO access_requests
                    (id, user_id, target, device_id, target_name, device_name, level, message, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
                                (request_id, user["id"], target, device_id, target_name, device_name, level,
                                 message.strip(), now))
                created.append(request_id)
        admins = self._admin_ids()
        for request_id, (target, device_id, target_name, device_name) in zip(created, resolved):
            self.notify(admins, "access_requested", {
                "request_id": request_id, "user_id": user["id"], "user_name": user["name"], "user_email": user["email"],
                "target": target, "device_id": device_id, "target_name": target_name, "device_name": device_name,
                "level": level, "message": message.strip()})
        rows = {row["id"]: row for row in self._requests("WHERE r.id IN (%s)" % ",".join("?" * len(created)), created)}
        return [self._request(rows[request_id]) for request_id in created]

    def _requests(self, where, params=(), limit=200):
        with self.lock:
            return self.db.execute("""SELECT r.*, u.name AS user_name, u.email AS user_email, d.name AS decided_by_name
                FROM access_requests r JOIN users u ON u.id = r.user_id LEFT JOIN users d ON d.id = r.decided_by
                %s ORDER BY r.status = 'pending' DESC, r.created_at DESC LIMIT %d""" % (where, limit), params).fetchall()

    @staticmethod
    def _request(row):
        return {key: row[key] for key in ("id", "user_id", "user_name", "user_email", "target", "target_name",
                                          "level", "message", "status", "granted_level", "created_at",
                                          "decided_at", "decided_by_name")} | {
            "device_id": row["device_id"] or None, "device_name": row["device_name"]}

    def own_requests(self, user):
        return [self._request(row) for row in self._requests("WHERE r.user_id = ?", (user["id"],), 50)]

    def cancel_request(self, user, data):
        with self.lock, self.db:
            updated = self.db.execute("""UPDATE access_requests SET status = 'cancelled', decided_at = ?
                WHERE id = ? AND user_id = ? AND status = 'pending'""", (time.time(), data.get("id"), user["id"]))
        if updated.rowcount == 0:
            raise ApiFailure(409, "not_pending", "The request is no longer open")
        self.changed()

    def all_requests(self):
        return [self._request(row) for row in self._requests("")]

    def decide(self, admin, data):
        request_id, approve, level = data.get("id"), data.get("approve"), data.get("level")
        if not isinstance(request_id, str) or type(approve) is not bool or level not in (None, *LEVELS):
            raise ApiFailure(400, "invalid_request", "Invalid decision")
        now = time.time()
        with self.lock, self.db:
            row = self.db.execute("SELECT * FROM access_requests WHERE id = ?", (request_id,)).fetchone()
            if row is None:
                raise ApiFailure(404, "unknown_request", "Request not found")
            if row["status"] != "pending":
                raise ApiFailure(409, "not_pending", "The request was already decided")
            granted = (level or row["level"]) if approve else None
            if granted:
                self._raise_grant(row["user_id"], row["target"], row["device_id"], granted, admin["id"], now)
            self.db.execute("""UPDATE access_requests SET status = ?, granted_level = ?, decided_by = ?, decided_at = ?
                WHERE id = ?""", ("approved" if approve else "rejected", granted, admin["id"], now, request_id))
        self.notify([row["user_id"]], "access_approved" if approve else "access_rejected", {
            "request_id": request_id, "target": row["target"], "device_id": row["device_id"],
            "target_name": row["target_name"], "device_name": row["device_name"], "level": granted or row["level"]})

    def _raise_grant(self, user_id, target, device_id, level, admin_id, now):
        """Grants at least `level` (an existing higher grant stays). Runs inside the caller's transaction."""
        existing = self.db.execute("SELECT level FROM grants WHERE user_id = ? AND target = ? AND device_id = ?",
                                   (user_id, target, device_id)).fetchone()
        if existing and RANK[existing["level"]] >= RANK[level]:
            return
        self.db.execute("""INSERT INTO grants (user_id, target, device_id, level, granted_by, granted_at)
            VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(user_id, target, device_id)
            DO UPDATE SET level = excluded.level, granted_by = excluded.granted_by, granted_at = excluded.granted_at""",
                        (user_id, target, device_id, level, admin_id, now))

    # --- admin: users, roles and grants ------------------------------------------------------------

    def users(self):
        with self.lock:
            users = self.db.execute("SELECT * FROM users ORDER BY role = 'admin' DESC, name COLLATE NOCASE").fetchall()
            grants = self.db.execute("SELECT * FROM grants").fetchall()
            pending = {row["user_id"]: row["count"] for row in self.db.execute(
                "SELECT user_id, COUNT(*) AS count FROM access_requests WHERE status = 'pending' GROUP BY user_id")}
        by_user = {}
        for row in grants:
            by_user.setdefault(row["user_id"], []).append(
                {"target": row["target"], "device_id": row["device_id"] or None, "level": row["level"]})
        return [dict(self.public(row), grants=by_user.get(row["id"], []), pending_requests=pending.get(row["id"], 0))
                for row in users]

    def _admin_user(self, user_id):
        user = next((item for item in self.users() if item["id"] == user_id), None)
        if user is None:
            raise ApiFailure(404, "unknown_user", "User not found")
        return user

    def set_access(self, admin, data):
        """Replaces all grants of a user; open requests that are now covered count as approved."""
        user_id, grants = data.get("user_id"), data.get("grants")
        if not isinstance(user_id, str) or not isinstance(grants, list) or len(grants) > 1000:
            raise ApiFailure(400, "invalid_request", "Invalid access list")
        catalog = {entry["target"]: {device["id"] for device in entry["devices"]} for entry in self.catalog()}
        wanted = {}
        for grant in grants:
            if not isinstance(grant, dict) or grant.get("level") not in LEVELS or not isinstance(grant.get("target"), str) \
                    or not isinstance(grant.get("device_id") or "", str):
                raise ApiFailure(400, "invalid_request", "Invalid access list")
            target, device_id = grant["target"], grant.get("device_id") or ""
            if target == TAG:
                # A tag: any word (it covers the channels tagged with it now and later).
                if not 0 < len(device_id.strip()) <= 40:
                    raise ApiFailure(400, "invalid_request", "Invalid tag")
                device_id = tag_key(device_id)
            else:
                device, _, channel = device_id.partition("#")
                if target not in catalog or (device and device not in catalog[target]) \
                        or (channel and (not channel.isdigit() or not 1 <= int(channel) <= 16)):
                    raise ApiFailure(404, "unknown_device", "Unknown controller or device")
            wanted[(target, device_id)] = grant["level"]
        now = time.time()
        with self.lock, self.db:
            target_user = self.db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if target_user is None:
                raise ApiFailure(404, "unknown_user", "User not found")
            before = {(row["target"], row["device_id"]): row["level"]
                      for row in self.db.execute("SELECT * FROM grants WHERE user_id = ?", (user_id,))}
            if before != wanted:
                self.db.execute("DELETE FROM grants WHERE user_id = ?", (user_id,))
                for (target, device_id), level in wanted.items():
                    self.db.execute("""INSERT INTO grants (user_id, target, device_id, level, granted_by, granted_at)
                        VALUES (?, ?, ?, ?, ?, ?)""", (user_id, target, device_id, level, admin["id"], now))
            covered = dict(target_user, role=target_user["role"])
            for row in self.db.execute("SELECT * FROM access_requests WHERE user_id = ? AND status = 'pending'", (user_id,)).fetchall():
                level = self.level_in(covered, wanted, row["target"], row["device_id"])
                if RANK[level] >= RANK[row["level"]]:
                    self.db.execute("""UPDATE access_requests SET status = 'approved', granted_level = ?, decided_by = ?,
                        decided_at = ? WHERE id = ?""", (level, admin["id"], now, row["id"]))
        if before != wanted:
            self.notify([user_id], "access_changed", {})
        else:
            self.changed()
        return self._admin_user(user_id)

    def set_role(self, admin, data):
        user_id, role = data.get("user_id"), data.get("role")
        if not isinstance(user_id, str) or role not in ("admin", "user"):
            raise ApiFailure(400, "invalid_request", "Invalid role")
        if user_id == admin["id"]:
            raise ApiFailure(400, "own_role", "You cannot change your own role")
        with self.lock, self.db:
            row = self.db.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise ApiFailure(404, "unknown_user", "User not found")
            unchanged = row["role"] == role
            if unchanged:
                pass
            elif role == "user" and self.db.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0] <= 1:
                raise ApiFailure(409, "last_admin", "There must be at least one admin")
            if not unchanged:
                self.db.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
            if not unchanged and role == "admin":
                # An admin reaches everything, so their open requests are no longer needed.
                self.db.execute("""UPDATE access_requests SET status = 'cancelled', decided_by = ?, decided_at = ?
                    WHERE user_id = ? AND status = 'pending'""", (admin["id"], time.time(), user_id))
        if not unchanged:
            self.notify([user_id], "role_changed", {"role": role})
        return self._admin_user(user_id)

    def delete_user(self, admin, data):
        """Deletes an account with its grants, requests, notifications, push subscriptions and mails."""
        user_id = data.get("user_id")
        if not isinstance(user_id, str):
            raise ApiFailure(400, "invalid_request", "Invalid user")
        if user_id == admin["id"]:
            raise ApiFailure(400, "own_account", "You cannot delete your own account")
        with self.lock, self.db:
            row = self.db.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise ApiFailure(404, "unknown_user", "User not found")
            if row["role"] == "admin" and self.db.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0] <= 1:
                raise ApiFailure(409, "last_admin", "There must be at least one admin")
            for table in ("grants", "access_requests", "notifications", "push_subscriptions", "mail_outbox",
                          "user_preferences", "user_widget_layout", "user_camera_layout"):
                self.db.execute("DELETE FROM %s WHERE user_id = ?" % table, (user_id,))
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'screens'").fetchone():
                from server import screens
                screens.forget_user(self.db, user_id)  # their screens, tiles and pictures
            self.db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        self.changed()

    # --- notifications -----------------------------------------------------------------------------

    @staticmethod
    def _notification(row):
        return {"id": row["id"], "kind": row["kind"], "data": json.loads(row["data"]),
                "created_at": row["created_at"], "read": row["read_at"] is not None}

    def notify(self, user_ids, kind, data):
        """Stores a notification for each user (the in-app list) and queues its email and push delivery."""
        ids = []
        now = time.time()
        with self.lock, self.db:
            for user_id in user_ids:
                notification_id = uuid.uuid4().hex
                self.db.execute("INSERT INTO notifications (id, user_id, kind, data, created_at) VALUES (?, ?, ?, ?, ?)",
                                (notification_id, user_id, kind, json.dumps(data, ensure_ascii=False), now))
                ids.append(notification_id)
        for notification_id in ids:
            self.deliveries.put(notification_id)
        self.changed()
        return ids

    def mark_read(self, user, data):
        now = time.time()
        with self.lock, self.db:
            if data.get("all") is True:
                self.db.execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL", (now, user["id"]))
            else:
                ids = data.get("ids")
                if not isinstance(ids, list) or not 0 < len(ids) <= 100 or not all(isinstance(item, str) for item in ids):
                    raise ApiFailure(400, "invalid_request", "Invalid notification list")
                self.db.executemany("UPDATE notifications SET read_at = ? WHERE id = ? AND user_id = ? AND read_at IS NULL",
                                    [(now, item, user["id"]) for item in ids])
        self.changed()

    def mailbox(self, user):
        with self.lock:
            rows = self.db.execute("""SELECT id, to_email, subject, body, created_at, status, error, attempts FROM mail_outbox
                WHERE user_id = ? ORDER BY created_at DESC LIMIT 30""", (user["id"],)).fetchall()
        return [dict(row) for row in rows]

    def subscribe_push(self, user, data):
        endpoint, keys = data.get("endpoint"), data.get("keys")
        if not valid_push_endpoint(endpoint):
            raise ApiFailure(400, "invalid_push_endpoint", "Unsupported push service")
        if not isinstance(keys, dict) or not isinstance(keys.get("p256dh"), str) or not isinstance(keys.get("auth"), str) \
                or not valid_push_keys(keys["p256dh"], keys["auth"]):
            raise ApiFailure(400, "invalid_push_keys", "Invalid push subscription keys")
        with self.lock, self.db:
            self.db.execute("""INSERT INTO push_subscriptions (endpoint, user_id, p256dh, auth, created_at)
                VALUES (?, ?, ?, ?, ?) ON CONFLICT(endpoint) DO UPDATE SET user_id = excluded.user_id,
                p256dh = excluded.p256dh, auth = excluded.auth, last_error = NULL""",
                            (endpoint, user["id"], keys["p256dh"], keys["auth"], time.time()))
            # Only the newest browsers of a user are kept.
            self.db.execute("""DELETE FROM push_subscriptions WHERE user_id = ? AND endpoint NOT IN (
                SELECT endpoint FROM push_subscriptions WHERE user_id = ? ORDER BY created_at DESC LIMIT ?)""",
                            (user["id"], user["id"], MAX_PUSH_SUBSCRIPTIONS))
        return self.account(self.user(user["id"]))

    def unsubscribe_push(self, user, data):
        with self.lock, self.db:
            self.db.execute("DELETE FROM push_subscriptions WHERE endpoint = ? AND user_id = ?",
                            (data.get("endpoint"), user["id"]))
        return self.account(self.user(user["id"]))

    def _delivery_loop(self):
        while True:
            notification_id = self.deliveries.get()
            try:
                self._deliver(notification_id)
            except Exception as error:  # A failed delivery must not stop the following ones.
                print("Notification delivery failed: %s" % error, flush=True)

    def _deliver(self, notification_id):
        with self.lock:
            row = self.db.execute("""SELECT n.*, u.email, u.notify_email, u.notify_push FROM notifications n
                JOIN users u ON u.id = n.user_id WHERE n.id = ?""", (notification_id,)).fetchone()
            subscriptions = self.db.execute("SELECT * FROM push_subscriptions WHERE user_id = ?",
                                            (row["user_id"],)).fetchall() if row and row["notify_push"] else []
        if row is None:
            return
        title, body, path = render_notification(row["kind"], json.loads(row["data"]), self.language(row["user_id"]))
        url = self.mailer.public_url() + path
        if row["notify_email"]:
            footer = TEXTS[self.language(row["user_id"])]["footer"].format(url=url)
            self.mailer.enqueue(row["user_id"], row["email"], title, "%s\n\n%s" % (body, footer))
        for subscription in subscriptions:
            self.send_push(subscription, {"title": title, "body": body, "url": path, "tag": notification_id})

    def send_push(self, subscription, message):
        endpoint = subscription["endpoint"]
        parts = urlsplit(endpoint)
        token = vapid_token(self.vapid_key, "%s://%s" % (parts.scheme, parts.netloc),
                            self.config.get("vapid_subject", "mailto:" + DEFAULT_ADMIN_EMAIL))
        body = encrypt_push(json.dumps(message, ensure_ascii=False).encode("utf-8"), subscription["p256dh"], subscription["auth"])
        request = urllib.request.Request(endpoint, data=body, method="POST", headers={
            "TTL": "86400", "Urgency": "normal", "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "Authorization": "vapid t=%s, k=%s" % (token, self.vapid_public_key)})
        error = None
        try:
            with urllib.request.urlopen(request, timeout=10):
                pass
        except urllib.error.HTTPError as reason:
            if reason.code in (404, 410):
                # The browser dropped this subscription.
                with self.lock, self.db:
                    self.db.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
                return
            error = "HTTP %s" % reason.code
        except OSError as reason:
            error = str(reason)[:200]
        with self.lock, self.db:
            self.db.execute("UPDATE push_subscriptions SET last_error = ? WHERE endpoint = ?", (error, endpoint))
        if error:
            print("Push to %s failed: %s" % (parts.netloc, error), flush=True)
