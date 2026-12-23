"""Outgoing email of the central.

The admin chooses the sending account on the admin page: off, a known provider
(Gmail, iCloud, Outlook.com, Yahoo, GMX: address + app password) or any SMTP
server. The password is stored encrypted; the key is in a separate file next to
the secrets. Messages go through a queue in the database: temporary failures are
retried later, permanent ones are marked failed with the reason. While sending
is off, messages only go to the DEV mock mailbox.
"""
import json
import os
import smtplib
import socket
import ssl
import threading
import time
import uuid
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

from server.errors import ApiFailure

# Known providers: the user gives only the address and an app password.
PRESETS = {
    "gmail": {"host": "smtp.gmail.com", "port": 587, "security": "starttls"},
    "icloud": {"host": "smtp.mail.me.com", "port": 587, "security": "starttls"},
    "outlook": {"host": "smtp-mail.outlook.com", "port": 587, "security": "starttls"},
    "yahoo": {"host": "smtp.mail.yahoo.com", "port": 465, "security": "ssl"},
    "gmx": {"host": "mail.gmx.net", "port": 587, "security": "starttls"},
}
PROVIDERS = ("off", *PRESETS, "custom")
SECURITY = ("starttls", "ssl", "none")
# Waits before the 2nd, 3rd … attempt; after the last one the message is marked failed.
RETRY_DELAYS = (60, 300, 1800, 7200)
TIMEOUT = 15


class MailError(Exception):
    def __init__(self, code, permanent, detail=""):
        super().__init__(detail or code)
        self.code, self.permanent = code, permanent


def classify(error):
    """(code, permanent) of a sending failure."""
    if isinstance(error, MailError):
        return error.code, error.permanent
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return "auth_failed", True
    if isinstance(error, ssl.SSLCertVerificationError):
        return "certificate", True
    if isinstance(error, ssl.SSLError):
        return "tls_error", True
    if isinstance(error, smtplib.SMTPSenderRefused):
        return "sender_refused", True
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return "recipient_refused", True
    if isinstance(error, smtplib.SMTPNotSupportedError):
        return "starttls_unsupported", True
    if isinstance(error, smtplib.SMTPResponseException):
        return ("rejected", True) if error.smtp_code >= 500 else ("temporary", False)
    if isinstance(error, (socket.timeout, TimeoutError)):
        return "timeout", False
    if isinstance(error, (OSError, smtplib.SMTPException)):
        return "unreachable", False
    return "failed", True


def clean_email(value, field):
    email = value.strip().lower() if isinstance(value, str) else ""
    if not 3 <= len(email) <= 254 or email.count("@") != 1 or " " in email or "." not in email.split("@")[1]:
        raise ApiFailure(400, "invalid_email", "Invalid email address", {field: "invalid_email"})
    return email


class Mailer:
    def __init__(self, db, lock, key_path, default_public_url):
        self.db, self.lock, self.key_path = db, lock, key_path
        self.default_public_url = default_public_url.rstrip("/")
        self.wake = threading.Event()
        self.fernet = None
        # Until this time (kept in memory only) new messages go to the mock mailbox even if sending is on.
        self.held_until = 0.0

    # --- setup -------------------------------------------------------------------------------------

    def initialize(self):
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS mail_outbox (
                id TEXT PRIMARY KEY, user_id TEXT, to_email TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL,
                created_at REAL NOT NULL, status TEXT NOT NULL, error TEXT)""")
            columns = {row["name"] for row in self.db.execute("PRAGMA table_info(mail_outbox)")}
            if "attempts" not in columns:
                self.db.execute("ALTER TABLE mail_outbox ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
            if "next_attempt_at" not in columns:
                self.db.execute("ALTER TABLE mail_outbox ADD COLUMN next_attempt_at REAL")
            if "sent_at" not in columns:
                self.db.execute("ALTER TABLE mail_outbox ADD COLUMN sent_at REAL")
            self.db.execute("""CREATE TABLE IF NOT EXISTS mail_settings (
                id INTEGER PRIMARY KEY CHECK(id = 1), data TEXT NOT NULL, password TEXT,
                updated_at REAL, last_ok_at REAL, last_error TEXT, last_error_at REAL)""")
            self.db.execute("INSERT OR IGNORE INTO mail_settings (id, data) VALUES (1, ?)", (json.dumps({"provider": "off"}),))
            # A message interrupted by a restart is sent again.
            self.db.execute("UPDATE mail_outbox SET status = 'queued' WHERE status = 'sending'")
        self.fernet = Fernet(self._key())

    def _key(self):
        try:
            return self.key_path.read_bytes().strip()
        except FileNotFoundError:
            key = Fernet.generate_key()
            descriptor = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as file:
                file.write(key)
            return key

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    # --- settings ----------------------------------------------------------------------------------

    def _row(self):
        with self.lock:
            return self.db.execute("SELECT * FROM mail_settings WHERE id = 1").fetchone()

    def settings(self):
        return json.loads(self._row()["data"])

    def _password(self, row=None):
        row = row or self._row()
        if not row["password"]:
            return ""
        try:
            return self.fernet.decrypt(row["password"].encode("ascii")).decode("utf-8")
        except InvalidToken:
            return ""

    def enabled(self):
        return self.settings().get("provider", "off") != "off"

    def hold(self, minutes):
        """Pauses real sending for new messages (e.g. while automated tests run); 0 resumes it."""
        try:
            minutes = float(minutes)
        except (TypeError, ValueError):
            raise ApiFailure(400, "invalid_minutes", "minutes must be a number", {"minutes": "invalid_minutes"})
        if not 0 <= minutes <= 120:
            raise ApiFailure(400, "invalid_minutes", "minutes must be between 0 and 120", {"minutes": "invalid_minutes"})
        self.held_until = time.time() + minutes * 60 if minutes else 0.0

    def held(self):
        return self.held_until > time.time()

    def public_url(self):
        return self.settings().get("public_url") or self.default_public_url

    def describe(self):
        """The settings for the admin page; the password itself is never sent back."""
        row = self._row()
        with self.lock:
            counts = {status: count for status, count in self.db.execute(
                "SELECT status, COUNT(*) FROM mail_outbox WHERE created_at > ? GROUP BY status", (time.time() - 7 * 86400,))}
        settings = json.loads(row["data"])
        return {
            "settings": {"provider": "off", "public_url": "", **settings},
            "has_password": bool(row["password"]),
            "presets": PRESETS,
            "default_public_url": self.default_public_url,
            "held_until": self.held_until if self.held() else None,
            "status": {"last_ok_at": row["last_ok_at"], "last_error": row["last_error"], "last_error_at": row["last_error_at"],
                       "queued": counts.get("queued", 0), "failed": counts.get("failed", 0), "sent": counts.get("sent", 0)},
        }

    def save(self, data):
        """Validates the sending account, checks it against the server (login, no mail sent) and stores it."""
        current = self.settings()
        row = self._row()
        provider = data.get("provider")
        if provider not in PROVIDERS:
            raise ApiFailure(400, "invalid_request", "Unknown provider", {"provider": "invalid"})
        public_url = data.get("public_url") or ""
        if public_url:
            try:
                parts = urlsplit(public_url)
                valid = parts.scheme in ("http", "https") and parts.hostname and not parts.username and len(public_url) <= 200
            except ValueError:
                valid = False
            if not valid:
                raise ApiFailure(400, "invalid_url", "Invalid address", {"public_url": "invalid_url"})
            public_url = public_url.rstrip("/")
        from_name = data.get("from_name") or ""
        if not isinstance(from_name, str) or len(from_name) > 80:
            raise ApiFailure(400, "invalid_name", "Invalid sender name", {"from_name": "invalid_name"})
        if provider == "off":
            settings = {**current, "provider": "off", "public_url": public_url}
            self._store(settings, row["password"])
            return self.describe()
        if provider in PRESETS:
            email = clean_email(data.get("email"), "email")
            settings = {"provider": provider, **PRESETS[provider], "username": email, "from_email": email}
        else:
            host = data.get("host")
            if not isinstance(host, str) or not 0 < len(host.strip()) <= 253 or " " in host.strip():
                raise ApiFailure(400, "invalid_host", "Invalid server", {"host": "invalid_host"})
            port = data.get("port")
            if type(port) is not int or not 0 < port < 65536:
                raise ApiFailure(400, "invalid_port", "Invalid port", {"port": "invalid_port"})
            security = data.get("security")
            if security not in SECURITY:
                raise ApiFailure(400, "invalid_request", "Invalid security", {"security": "invalid"})
            username = data.get("username") or ""
            if not isinstance(username, str) or len(username) > 254:
                raise ApiFailure(400, "invalid_request", "Invalid username", {"username": "invalid"})
            settings = {"provider": "custom", "host": host.strip().lower(), "port": port, "security": security,
                        "username": username.strip(), "from_email": clean_email(data.get("from_email"), "from_email")}
        settings.update(from_name=from_name.strip(), public_url=public_url)
        password = data.get("password") or ""
        if not isinstance(password, str) or len(password) > 1024:
            raise ApiFailure(400, "invalid_request", "Invalid password", {"password": "invalid"})
        if provider == "gmail":
            # Google shows the app password in groups of four letters; the spaces are not part of it.
            password = "".join(password.split())
        if not password and settings["username"]:
            # An unchanged account keeps its stored password.
            if row["password"] and current.get("host") == settings["host"] and current.get("username") == settings["username"]:
                password = self._password(row)
            else:
                raise ApiFailure(400, "password_required", "Password required", {"password": "password_required"})
        try:
            client = self._connect(settings, password)
            try:
                code, _ = client.mail(settings["from_email"])
                if code >= 400:
                    raise MailError("sender_refused", True)
                client.rset()
            finally:
                self._close(client)
        except Exception as error:  # Every failure is reported to the admin with its reason.
            code, _ = classify(error)
            field = {"auth_failed": "password", "sender_refused": "from_email", "unreachable": "host",
                     "timeout": "host", "certificate": "host", "tls_error": "security",
                     "starttls_unsupported": "security"}.get(code, "host")
            if provider in PRESETS and field in ("from_email", "host"):
                field = "email" if field == "from_email" else "provider"
            raise ApiFailure(400, "mail_" + code, "Mail server check failed: %s" % error, {field: "mail_" + code})
        encrypted = self.fernet.encrypt(password.encode("utf-8")).decode("ascii") if password else None
        self._store(settings, encrypted, ok=True)
        with self.lock, self.db:
            # Queued messages are tried at once with the new account.
            self.db.execute("UPDATE mail_outbox SET next_attempt_at = ? WHERE status = 'queued'", (time.time(),))
        self.wake.set()
        return self.describe()

    def _store(self, settings, encrypted_password, ok=False):
        now = time.time()
        with self.lock, self.db:
            self.db.execute("UPDATE mail_settings SET data = ?, password = ?, updated_at = ? WHERE id = 1",
                            (json.dumps(settings), encrypted_password, now))
            if ok:
                self.db.execute("UPDATE mail_settings SET last_ok_at = ?, last_error = NULL, last_error_at = NULL WHERE id = 1", (now,))

    # --- sending -----------------------------------------------------------------------------------

    @staticmethod
    def _connect(settings, password):
        context = ssl.create_default_context()
        if settings["security"] == "ssl":
            client = smtplib.SMTP_SSL(settings["host"], settings["port"], timeout=TIMEOUT, context=context)
        else:
            client = smtplib.SMTP(settings["host"], settings["port"], timeout=TIMEOUT)
            try:
                client.ehlo()
                if settings["security"] == "starttls":
                    if not client.has_extn("starttls"):
                        raise MailError("starttls_unsupported", True)
                    client.starttls(context=context)
                    client.ehlo()
            except Exception:
                Mailer._close(client)
                raise
        try:
            if settings.get("username"):
                client.login(settings["username"], password)
        except Exception:
            Mailer._close(client)
            raise
        return client

    @staticmethod
    def _close(client):
        try:
            client.quit()
        except (smtplib.SMTPException, OSError):
            client.close()

    @staticmethod
    def _message(settings, to_email, subject, body):
        message = EmailMessage()
        message["From"] = formataddr((settings.get("from_name") or "Perecix Home", settings["from_email"]))
        message["To"] = to_email
        message["Subject"] = subject
        message["Date"] = formatdate(localtime=True)
        message["Message-ID"] = make_msgid(domain=settings["from_email"].split("@")[1])
        message.set_content(body)
        return message

    def enqueue(self, user_id, to_email, subject, body):
        """Queues a message (or, while sending is off, keeps it only in the mock mailbox)."""
        status = "queued" if self.enabled() and not self.held() else "mock"
        now = time.time()
        with self.lock, self.db:
            self.db.execute("""INSERT INTO mail_outbox (id, user_id, to_email, subject, body, created_at, status, next_attempt_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (uuid.uuid4().hex, user_id, to_email, subject, body, now, status, now))
            self.db.execute("""DELETE FROM mail_outbox WHERE user_id = ? AND status != 'queued' AND id NOT IN (
                SELECT id FROM mail_outbox WHERE user_id = ? ORDER BY created_at DESC LIMIT 100)""", (user_id, user_id))
        self.wake.set()

    def send_test(self, to_email, subject, body):
        """Sends one message right away; a failure is returned to the admin at once."""
        if not self.enabled():
            raise ApiFailure(409, "mail_off", "Email sending is off")
        to_email = clean_email(to_email, "to")
        settings, password = self.settings(), self._password()
        try:
            client = self._connect(settings, password)
            try:
                client.send_message(self._message(settings, to_email, subject, body))
            finally:
                self._close(client)
        except Exception as error:  # Reported to the admin with its reason.
            code, _ = classify(error)
            self._record_error(code)
            raise ApiFailure(400, "mail_" + code, "Sending failed: %s" % error, {"to": "mail_" + code})
        with self.lock, self.db:
            self.db.execute("UPDATE mail_settings SET last_ok_at = ?, last_error = NULL, last_error_at = NULL WHERE id = 1",
                            (time.time(),))

    def _record_error(self, code):
        with self.lock, self.db:
            self.db.execute("UPDATE mail_settings SET last_error = ?, last_error_at = ? WHERE id = 1", (code, time.time()))

    def _loop(self):
        while True:
            self.wake.wait(timeout=5)
            self.wake.clear()
            try:
                self.process()
            except Exception as error:  # The queue must keep running.
                print("Mail queue error: %s" % error, flush=True)

    def process(self, now=None):
        """Sends the messages that are due, over one connection; returns how many were sent."""
        now = now or time.time()
        if not self.enabled():
            return 0
        with self.lock:
            due = self.db.execute("""SELECT * FROM mail_outbox WHERE status = 'queued' AND next_attempt_at <= ?
                ORDER BY created_at LIMIT 20""", (now,)).fetchall()
        if not due:
            return 0
        settings, password = self.settings(), self._password()
        sent = 0
        try:
            client = self._connect(settings, password)
        except Exception as error:  # Every message waits (or fails) with the connection's reason.
            # A wrong setting (e.g. password) is retried on schedule too: once fixed, the messages still go out.
            code, _ = classify(error)
            self._record_error(code)
            for row in due:
                self._failed_attempt(row, code, False, now)
            return 0
        try:
            for row in due:
                try:
                    client.send_message(self._message(settings, row["to_email"], row["subject"], row["body"]))
                except Exception as error:  # One bad message does not stop the others.
                    code, permanent = classify(error)
                    self._failed_attempt(row, code, permanent, now)
                    if isinstance(error, (OSError, smtplib.SMTPServerDisconnected)):
                        break
                    continue
                with self.lock, self.db:
                    self.db.execute("""UPDATE mail_outbox SET status = 'sent', sent_at = ?, error = NULL,
                        attempts = attempts + 1 WHERE id = ?""", (time.time(), row["id"]))
                sent += 1
        finally:
            self._close(client)
        if sent:
            with self.lock, self.db:
                self.db.execute("UPDATE mail_settings SET last_ok_at = ? WHERE id = 1", (time.time(),))
        return sent

    def _failed_attempt(self, row, code, permanent, now):
        attempts = row["attempts"] + 1
        final = permanent or attempts > len(RETRY_DELAYS)
        with self.lock, self.db:
            self.db.execute("UPDATE mail_outbox SET status = ?, error = ?, attempts = ?, next_attempt_at = ? WHERE id = ?",
                            ("failed" if final else "queued", code, attempts,
                             None if final else now + RETRY_DELAYS[attempts - 1], row["id"]))
        if final:
            print("Email %s failed: %s" % (row["id"], code), flush=True)
