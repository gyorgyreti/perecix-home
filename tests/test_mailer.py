"""Unit tests of the central's email sending against a small local fake SMTP server."""
import base64
import socket
import socketserver
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.errors import ApiFailure  # noqa: E402
from server.mailer import RETRY_DELAYS, Mailer  # noqa: E402


class FakeSmtp(socketserver.StreamRequestHandler):
    """Just enough SMTP: EHLO, AUTH PLAIN, MAIL, RCPT, DATA, RSET, QUIT. No TLS (security "none")."""

    def reply(self, line):
        self.wfile.write((line + "\r\n").encode())

    def handle(self):
        server = self.server
        self.reply("220 fake ready")
        mail_from, recipients = None, []
        while True:
            line = self.rfile.readline().decode().rstrip("\r\n")
            if not line:
                return
            command = line.split(" ", 1)[0].upper()
            if command in ("EHLO", "HELO"):
                self.reply("250-fake")
                self.reply("250 AUTH PLAIN")
            elif command == "AUTH":
                _, user, password = base64.b64decode(line.split()[2]).decode().split("\0")
                self.reply("235 ok" if (user, password) == server.credentials else "535 bad credentials")
            elif command == "MAIL":
                mail_from = line[10:].strip("<>")
                self.reply("550 sender not allowed" if mail_from in server.refused_senders else "250 ok")
            elif command == "RCPT":
                recipient = line[8:].strip("<>")
                if recipient.startswith("bad@"):
                    self.reply("550 no such user")
                else:
                    recipients.append(recipient)
                    self.reply("250 ok")
            elif command == "DATA":
                self.reply("354 go on")
                data = []
                while (row := self.rfile.readline().decode()) != ".\r\n":
                    data.append(row)
                server.messages.append((mail_from, recipients, "".join(data)))
                recipients = []
                self.reply("250 queued")
            elif command == "RSET":
                self.reply("250 ok")
            elif command == "QUIT":
                self.reply("221 bye")
                return
            else:
                self.reply("502 unknown")


class MailerTest(unittest.TestCase):
    def setUp(self):
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), FakeSmtp)
        self.server.daemon_threads = True
        self.server.credentials = ("pi@example.com", "app-password")
        self.server.refused_senders = set()
        self.server.messages = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.mailer = Mailer(self.db, threading.Lock(), Path(self.temp.name) / "mail.key", "http://127.0.0.1:8765")
        self.mailer.initialize()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.db.close()
        self.temp.cleanup()

    def custom(self, **overrides):
        return {"provider": "custom", "host": "127.0.0.1", "port": self.port, "security": "none",
                "username": "pi@example.com", "password": "app-password", "from_email": "pi@example.com",
                "from_name": "Otthon", "public_url": "https://otthon.example.com/", **overrides}

    def outbox(self):
        return [dict(row) for row in self.db.execute("SELECT * FROM mail_outbox ORDER BY created_at")]

    def test_off_keeps_mail_in_the_mock_mailbox(self):
        self.mailer.enqueue("user", "anna@example.com", "Tárgy", "Szöveg")
        self.assertEqual(self.outbox()[0]["status"], "mock")
        self.assertEqual(self.mailer.process(), 0)
        self.assertEqual(self.mailer.public_url(), "http://127.0.0.1:8765")

    def test_save_checks_the_account_and_encrypts_the_password(self):
        described = self.mailer.save(self.custom())
        self.assertTrue(described["has_password"])
        self.assertNotIn("password", described["settings"])
        stored = self.db.execute("SELECT password FROM mail_settings").fetchone()[0]
        self.assertNotIn("app-password", stored)
        self.assertEqual(self.mailer.public_url(), "https://otthon.example.com")
        self.assertIsNotNone(described["status"]["last_ok_at"])
        # Saving again without a password keeps the stored one.
        self.mailer.save(self.custom(password="", from_name="Nyaraló"))
        self.assertEqual(self.mailer.settings()["from_name"], "Nyaraló")
        self.assertEqual(self.server.messages, [], "checking the account sends no mail")

    def test_save_reports_why_the_account_does_not_work(self):
        cases = [
            (self.custom(password="wrong"), "mail_auth_failed", "password"),
            (self.custom(port=self._closed_port()), "mail_unreachable", "host"),
            (self.custom(security="starttls"), "mail_starttls_unsupported", "security"),
            (self.custom(from_email="other@example.com"), "mail_sender_refused", "from_email"),
            (self.custom(host="bad host"), "invalid_host", "host"),
            (self.custom(port=0), "invalid_port", "port"),
            (self.custom(from_email="nem-email"), "invalid_email", "from_email"),
            (self.custom(public_url="ftp://x"), "invalid_url", "public_url"),
        ]
        self.server.refused_senders = {"other@example.com"}
        for data, code, field in cases:
            with self.subTest(code=code):
                with self.assertRaises(ApiFailure) as failure:
                    self.mailer.save(data)
                self.assertEqual(failure.exception.code, code)
                self.assertIn(field, failure.exception.errors)
        self.assertEqual(self.mailer.settings()["provider"], "off")

    def test_presets_need_only_the_address_and_password(self):
        with self.assertRaises(ApiFailure) as missing:
            self.mailer.save({"provider": "icloud", "email": "anna@icloud.com"})
        self.assertEqual(missing.exception.code, "password_required")

    def test_gmail_app_password_spaces_are_ignored(self):
        seen = []

        class Client:
            def mail(self, sender):
                return 250, b"ok"

            def rset(self):
                pass

        original, close = Mailer.__dict__["_connect"], Mailer.__dict__["_close"]
        Mailer._connect = staticmethod(lambda settings, password: seen.append((settings["host"], password)) or Client())
        Mailer._close = staticmethod(lambda client: None)
        try:
            self.mailer.save({"provider": "gmail", "email": "Anna@Gmail.com", "password": "abcd efgh ijkl mnop"})
        finally:
            Mailer._connect, Mailer._close = original, close
        self.assertEqual(seen, [("smtp.gmail.com", "abcdefghijklmnop")])
        self.assertEqual(self.mailer.settings()["from_email"], "anna@gmail.com")

    def test_queue_sends_and_retries(self):
        self.mailer.save(self.custom())
        self.mailer.enqueue("user", "anna@example.com", "Jóváhagyva", "Megkaptad a jogot.")
        self.mailer.enqueue("user", "bad@example.com", "Hiba", "Nem létező címzett.")
        self.assertEqual(self.mailer.process(), 1)
        sent, refused = self.outbox()
        self.assertEqual((sent["status"], refused["status"], refused["error"]), ("sent", "failed", "recipient_refused"))
        mail_from, recipients, data = self.server.messages[0]
        self.assertEqual((mail_from, recipients), ("pi@example.com", ["anna@example.com"]))
        self.assertIn("From: Otthon <pi@example.com>", data)
        self.assertIn("Subject: =?utf-8?", data)
        # The server goes away: the message waits and is retried on schedule, then fails.
        self.server.credentials = ("pi@example.com", "changed")
        self.mailer.enqueue("user", "anna@example.com", "Később", "Újra.")
        now = self.outbox()[2]["created_at"]
        self.mailer.process(now)
        waiting = self.outbox()[2]
        self.assertEqual((waiting["status"], waiting["error"], waiting["attempts"]), ("queued", "auth_failed", 1))
        self.assertAlmostEqual(waiting["next_attempt_at"], now + RETRY_DELAYS[0], places=3)
        for delay in RETRY_DELAYS:
            now += delay + 1
            self.mailer.process(now)
        self.assertEqual(self.outbox()[2]["status"], "failed")
        self.assertEqual(self.mailer.describe()["status"]["last_error"], "auth_failed")

    def test_hold_keeps_new_mail_in_the_mock_mailbox(self):
        self.mailer.save(self.custom())
        self.mailer.hold(20)
        self.assertIsNotNone(self.mailer.describe()["held_until"])
        self.mailer.enqueue("user", "anna@example.com", "Teszt közben", "Nem megy ki.")
        self.assertEqual(self.mailer.process(), 0)
        self.assertEqual(self.outbox()[0]["status"], "mock")
        self.mailer.hold(0)
        self.assertIsNone(self.mailer.describe()["held_until"])
        self.mailer.enqueue("user", "anna@example.com", "Utána", "Kimegy.")
        self.assertEqual(self.mailer.process(), 1)
        self.assertEqual(len(self.server.messages), 1)
        for bad in ("x", -1, 500):
            with self.subTest(minutes=bad), self.assertRaises(ApiFailure):
                self.mailer.hold(bad)

    def test_send_test_reports_at_once(self):
        with self.assertRaises(ApiFailure) as off:
            self.mailer.send_test("anna@example.com", "Teszt", "Szöveg")
        self.assertEqual(off.exception.code, "mail_off")
        self.mailer.save(self.custom())
        self.mailer.send_test("anna@example.com", "Teszt", "Szöveg")
        self.assertEqual(self.server.messages[-1][1], ["anna@example.com"])
        with self.assertRaises(ApiFailure) as refused:
            self.mailer.send_test("bad@example.com", "Teszt", "Szöveg")
        self.assertEqual(refused.exception.code, "mail_recipient_refused")

    @staticmethod
    def _closed_port():
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            return probe.getsockname()[1]


if __name__ == "__main__":
    unittest.main()
