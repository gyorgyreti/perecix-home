"""Unit tests of the central's accounts: registration, permissions, access requests and Web Push encryption."""
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import accounts as accounts_module  # noqa: E402
from server.accounts import (
    Accounts,
    ApiFailure,
    _hkdf,
    b64url,
    encrypt_push,
    hash_password,
    render_notification,
    unb64url,
    valid_push_endpoint,
    vapid_token,
)
from server.mailer import Mailer  # noqa: E402

CATALOG = [
    {"target": "edge-otthon", "name": "Otthon", "devices": [{"id": "lamp", "name": "Lámpa", "kind": "lamp"},
                                                             {"id": "tv", "name": "TV", "kind": "tv"}]},
    {"target": "edge-nyaralo", "name": "Nyaraló", "devices": [{"id": "lamp", "name": "Lámpa", "kind": "lamp"}]},
]


def state():
    return {"edges": [{"id": "edge-otthon", "name": "Otthon", "devices": [{"id": "lamp"}, {"id": "tv"}],
                       "system": {"version": "0.1.0-dev", "platform": "Linux aarch64", "started_at": 1,
                                  "cpu_temp_c": 48.2, "disk_free_percent": 71.0}},
                      {"id": "edge-nyaralo", "name": "Nyaraló", "devices": [{"id": "lamp"}]}],
            "commands": [{"edge_id": "edge-otthon", "device_id": "lamp"}, {"edge_id": "edge-nyaralo", "device_id": "lamp"}]}


class AccountsTest(unittest.TestCase):
    def setUp(self):
        # Fewer rounds keep the tests fast; the format stays the same.
        self.rounds = accounts_module.PBKDF2_ROUNDS
        accounts_module.PBKDF2_ROUNDS = 1000
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("CREATE TABLE ui_preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            self.db.execute("INSERT INTO ui_preferences VALUES ('language', '\"en\"')")
        salt, digest = hash_password("dev-password", bytes(16))
        self.changes = 0
        lock = threading.Lock()
        self.temp = tempfile.TemporaryDirectory()
        self.mailer = Mailer(self.db, lock, Path(self.temp.name) / "mail.key", "http://127.0.0.1:8765")
        self.mailer.initialize()
        self.accounts = Accounts(self.db, lock, {"username": "dev"},
                                 {"password_salt": salt, "password_hash": digest}, self.count_change, lambda: CATALOG,
                                 self.mailer)
        self.accounts.initialize()
        self.admin = self.accounts.authenticate("dev@george-home.local", "dev-password")

    def tearDown(self):
        accounts_module.PBKDF2_ROUNDS = self.rounds
        self.db.close()
        self.temp.cleanup()

    def count_change(self):
        self.changes += 1

    def notifications(self, user):
        return self.accounts.account_state(user)["notifications"]

    def test_first_admin_comes_from_the_dev_credentials(self):
        self.assertIsNotNone(self.admin)
        self.assertEqual(self.admin["role"], "admin")
        self.assertEqual(self.accounts.language(self.admin["id"]), "en")
        self.assertIsNone(self.accounts.authenticate("dev@george-home.local", "wrong"))
        self.assertIsNone(self.accounts.authenticate("nobody@example.com", "dev-password"))

    def test_registration_requires_email_and_password(self):
        for data, code in [({"password": "long-enough"}, "invalid_email"),
                           ({"email": "a@b", "password": "long-enough"}, "invalid_email"),
                           ({"email": "anna@example.com"}, "invalid_request"),
                           ({"email": "anna@example.com", "password": "short"}, "weak_password")]:
            with self.assertRaises(ApiFailure) as failure:
                self.accounts.register(data)
            self.assertEqual(failure.exception.code, code)
        user = self.accounts.register({"email": " Anna@Example.com ", "password": "long-enough"})
        self.assertEqual((user["email"], user["name"], user["role"]), ("anna@example.com", "anna", "user"))
        with self.assertRaises(ApiFailure) as taken:
            self.accounts.register({"email": "anna@example.com", "password": "long-enough"})
        self.assertEqual(taken.exception.code, "email_taken")
        self.assertEqual(self.notifications(self.admin)["items"][0]["kind"], "user_registered")

    def test_access_by_channel_and_by_tag(self):
        """A 2-relay device: control of relay 2 only; a tag gives view of a plug and every channel tagged later."""
        user = self.accounts.register({"email": "anna@example.com", "password": "long-enough"})
        shelly = {"id": "d-2pm", "channels": [
            {"index": 1, "tags": [], "capabilities": [{"type": "switch", "state": {"on": True}}]},
            {"index": 2, "tags": ["Konyha"], "capabilities": [{"type": "switch", "state": {"on": False}}]}]}
        plug = {"id": "d-plug", "kind": "switch", "tags": ["karácsony"]}
        live = {"edges": [{"id": "edge-otthon", "name": "Otthon", "devices": [shelly, plug]}], "commands": []}
        CATALOG[0]["devices"].extend([{"id": "d-2pm", "name": "2PM", "kind": "switch"},
                                      {"id": "d-plug", "name": "Aljzat", "kind": "switch"}])
        try:
            self.accounts.set_access(self.admin, {"user_id": user["id"], "grants": [
                {"target": "edge-otthon", "device_id": "d-2pm#2", "level": "control"},
                {"target": "#tag", "device_id": "Karácsony", "level": "view"}]})
            seen = self.accounts.filter_state(json.loads(json.dumps(live)), user)
            devices = {device["id"]: device for device in seen["edges"][0]["devices"]}
            self.assertEqual([channel["index"] for channel in devices["d-2pm"]["channels"]], [2], "relay 1 stays hidden")
            self.assertEqual(devices["d-2pm"]["tags"], ["Konyha"])
            self.assertEqual((devices["d-2pm"]["access"], devices["d-plug"]["access"]), ("control", "view"))
            self.accounts.labels = lambda target, device_id: {2: ["Konyha"]} if device_id == "d-2pm" else {1: ["Karácsony"]}
            self.assertEqual(self.accounts.level(user, "edge-otthon", "d-2pm", 2), "control")
            self.assertIsNone(self.accounts.level(user, "edge-otthon", "d-2pm", 1))
            self.assertEqual(self.accounts.level(user, "edge-otthon", "d-2pm"), "control", "a device: its best channel")
            self.assertEqual(self.accounts.level(user, "edge-otthon", "d-plug"), "view")
            with self.assertRaises(ApiFailure):
                self.accounts.require(user, "edge-otthon", "d-2pm", "control", 1)
            with self.assertRaises(ApiFailure):
                self.accounts.set_access(self.admin, {"user_id": user["id"], "grants": [
                    {"target": "edge-otthon", "device_id": "d-2pm#x", "level": "view"}]})
        finally:
            del CATALOG[0]["devices"][2:]

    def test_user_sees_only_granted_controllers_and_devices(self):
        user = self.accounts.register({"email": "anna@example.com", "password": "long-enough"})
        empty = self.accounts.filter_state(state(), user)
        self.assertEqual(empty["edges"], [])
        self.assertEqual(empty["commands"], [])
        self.accounts.set_access(self.admin, {"user_id": user["id"], "grants": [
            {"target": "edge-otthon", "device_id": "tv", "level": "control"},
            {"target": "edge-otthon", "device_id": None, "level": "view"}]})
        visible = self.accounts.filter_state(state(), user)
        self.assertEqual([edge["id"] for edge in visible["edges"]], ["edge-otthon"])
        self.assertEqual({device["id"]: device["access"] for device in visible["edges"][0]["devices"]},
                         {"lamp": "view", "tv": "control"})
        self.assertEqual(visible["commands"], [{"edge_id": "edge-otthon", "device_id": "lamp"}])
        with self.assertRaises(ApiFailure):
            self.accounts.require(user, "edge-otthon", "lamp", "control")
        self.accounts.require(user, "edge-otthon", "tv", "control")
        # The controller's own system data (version, temperature, disk) is for admins only.
        self.assertNotIn("system", visible["edges"][0])
        everything = self.accounts.filter_state(state(), self.admin)
        self.assertEqual(len(everything["edges"]), 2)
        self.assertEqual(everything["edges"][0]["system"]["version"], "0.1.0-dev")
        self.assertEqual(self.notifications(user)["items"][0]["kind"], "access_changed")

    def test_request_approve_and_reject(self):
        user = self.accounts.register({"email": "anna@example.com", "password": "long-enough"})
        created = self.accounts.create_requests(user, {"items": [{"target": "edge-otthon"},
                                                                 {"target": "edge-nyaralo", "device_id": "lamp"}],
                                                       "level": "control", "message": "Kérem"})
        self.assertEqual([item["device_name"] for item in created], [None, "Lámpa"])
        with self.assertRaises(ApiFailure) as duplicate:
            self.accounts.create_requests(user, {"items": [{"target": "edge-otthon"}], "level": "view"})
        self.assertEqual(duplicate.exception.code, "already_requested")
        with self.assertRaises(ApiFailure) as unknown:
            self.accounts.create_requests(user, {"items": [{"target": "edge-otthon", "device_id": "nope"}], "level": "view"})
        self.assertEqual(unknown.exception.code, "unknown_device")
        self.assertEqual(self.accounts.account_state(self.admin)["requests_pending"], 2)
        self.accounts.decide(self.admin, {"id": created[0]["id"], "approve": True, "level": "view"})
        self.accounts.decide(self.admin, {"id": created[1]["id"], "approve": False})
        with self.assertRaises(ApiFailure):
            self.accounts.decide(self.admin, {"id": created[1]["id"], "approve": True})
        self.assertEqual(self.accounts.level(user, "edge-otthon", "lamp"), "view")
        self.assertIsNone(self.accounts.level(user, "edge-nyaralo", "lamp"))
        kinds = [item["kind"] for item in self.notifications(user)["items"]]
        self.assertEqual(sorted(kinds[:2]), ["access_approved", "access_rejected"])
        statuses = {item["id"]: item["status"] for item in self.accounts.own_requests(user)}
        self.assertEqual(statuses, {created[0]["id"]: "approved", created[1]["id"]: "rejected"})
        with self.assertRaises(ApiFailure) as granted:
            self.accounts.create_requests(user, {"items": [{"target": "edge-otthon", "device_id": "lamp"}], "level": "view"})
        self.assertEqual(granted.exception.code, "already_granted")

    def test_direct_grant_closes_covered_requests(self):
        user = self.accounts.register({"email": "anna@example.com", "password": "long-enough"})
        [request] = self.accounts.create_requests(user, {"items": [{"target": "edge-otthon", "device_id": "lamp"}],
                                                         "level": "view"})
        self.accounts.set_access(self.admin, {"user_id": user["id"], "grants": [
            {"target": "edge-otthon", "level": "control"}]})
        self.assertEqual(self.accounts.own_requests(user)[0]["status"], "approved")
        self.assertEqual(self.accounts.own_requests(user)[0]["id"], request["id"])

    def test_roles(self):
        user = self.accounts.register({"email": "anna@example.com", "password": "long-enough"})
        with self.assertRaises(ApiFailure) as own:
            self.accounts.set_role(self.admin, {"user_id": self.admin["id"], "role": "user"})
        self.assertEqual(own.exception.code, "own_role")
        self.accounts.set_role(self.admin, {"user_id": user["id"], "role": "admin"})
        promoted = self.accounts.user(user["id"])
        self.assertEqual(self.accounts.level(promoted, "edge-nyaralo", "lamp"), "control")
        # The new admin may take the first one's admin rights, but not leave the system without an admin.
        self.accounts.set_role(promoted, {"user_id": self.admin["id"], "role": "user"})
        with self.assertRaises(ApiFailure):
            self.accounts.set_role(promoted, {"user_id": promoted["id"], "role": "user"})
        self.assertEqual(self.notifications(promoted)["items"][0]["data"], {"role": "admin"})

    def test_delete_user(self):
        user = self.accounts.register({"email": "anna@example.com", "password": "long-enough"})
        self.accounts.create_requests(user, {"items": [{"target": "edge-otthon"}], "level": "view"})
        with self.assertRaises(ApiFailure) as own:
            self.accounts.delete_user(self.admin, {"user_id": self.admin["id"]})
        self.assertEqual(own.exception.code, "own_account")
        self.accounts.delete_user(self.admin, {"user_id": user["id"]})
        self.assertIsNone(self.accounts.user(user["id"]))
        self.assertEqual(self.accounts.all_requests(), [])
        self.assertIsNone(self.accounts.authenticate("anna@example.com", "long-enough"))

    def test_profile_and_password(self):
        user = self.accounts.register({"email": "anna@example.com", "password": "long-enough"})
        with self.assertRaises(ApiFailure) as wrong:
            self.accounts.update_profile(user, {"email": "new@example.com", "current_password": "nope"})
        self.assertEqual(wrong.exception.code, "wrong_password")
        self.accounts.update_profile(user, {"name": "Anna", "email": "new@example.com", "current_password": "long-enough"})
        self.accounts.change_password(self.accounts.user(user["id"]),
                                      {"current_password": "long-enough", "new_password": "even-longer"})
        self.assertIsNotNone(self.accounts.authenticate("new@example.com", "even-longer"))

    def test_mail_goes_to_the_mock_mailbox_in_the_users_language(self):
        self.accounts.notify([self.admin["id"]], "test", {})
        self.accounts._deliver(self.notifications(self.admin)["items"][0]["id"])
        [mail] = self.accounts.mailbox(self.admin)
        self.assertEqual((mail["subject"], mail["status"], mail["to_email"]),
                         ("Test notification", "mock", "dev@george-home.local"))
        self.assertIn("http://127.0.0.1:8765/#/beallitasok", mail["body"])
        title, body, _ = render_notification("access_requested", {
            "user_name": "Anna", "target": "edge-otthon", "target_name": "Otthon", "device_name": "TV",
            "level": "control", "message": "Kérem"}, "hu")
        self.assertEqual(title, "Hozzáférési kérés: TV (Otthon)")
        self.assertEqual(body, "Anna vezérlési jogot kér ehhez: TV (Otthon). Üzenet: „Kérem”")


class WebPushTest(unittest.TestCase):
    def test_encrypted_message_decrypts_like_a_browser(self):
        browser = ec.generate_private_key(ec.SECP256R1())
        browser_public = browser.public_key().public_bytes(serialization.Encoding.X962,
                                                           serialization.PublicFormat.UncompressedPoint)
        auth = bytes(range(16))
        message = json.dumps({"title": "Árvíztűrő", "body": "tükörfúrógép"}).encode()
        encrypted = encrypt_push(message, b64url(browser_public), b64url(auth))
        # RFC 8188 header: salt (16), record size (4), key length (1), sender key (65).
        salt, record_size, key_length = encrypted[:16], int.from_bytes(encrypted[16:20], "big"), encrypted[20]
        sender_public = encrypted[21:21 + key_length]
        self.assertEqual((record_size, key_length), (4096, 65))
        sender = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender_public)
        shared = browser.exchange(ec.ECDH(), sender)
        key_material = _hkdf(auth, shared, b"WebPush: info\x00" + browser_public + sender_public, 32)
        content_key = _hkdf(salt, key_material, b"Content-Encoding: aes128gcm\x00", 16)
        nonce = _hkdf(salt, key_material, b"Content-Encoding: nonce\x00", 12)
        plain = AESGCM(content_key).decrypt(nonce, encrypted[21 + key_length:], None)
        self.assertEqual(plain, message + b"\x02")

    def test_vapid_token_is_signed_by_the_server_key(self):
        key = ec.generate_private_key(ec.SECP256R1())
        token = vapid_token(key, "https://fcm.googleapis.com", "mailto:dev@george-home.local", now=1000)
        header, claims, signature = token.split(".")
        self.assertEqual(json.loads(unb64url(claims)), {"aud": "https://fcm.googleapis.com", "exp": 1000 + 12 * 3600,
                                                        "sub": "mailto:dev@george-home.local"})
        raw = unb64url(signature)
        der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        key.public_key().verify(der, ("%s.%s" % (header, claims)).encode(), ec.ECDSA(hashes.SHA256()))
        with self.assertRaises(InvalidSignature):
            key.public_key().verify(der, b"tampered", ec.ECDSA(hashes.SHA256()))

    def test_only_browser_push_services_are_accepted(self):
        self.assertTrue(valid_push_endpoint("https://fcm.googleapis.com/fcm/send/abc"))
        self.assertTrue(valid_push_endpoint("https://wns2-par02p.notify.windows.com/w/?token=x"))
        self.assertTrue(valid_push_endpoint("https://updates.push.services.mozilla.com/wpush/v2/x"))
        for url in ("http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://evil.example/fcm.googleapis.com",
                    "https://fcm.googleapis.com.evil.example/x", "https://user@fcm.googleapis.com/x",
                    "https://fcm.googleapis.com:8443/x", None):
            self.assertFalse(valid_push_endpoint(url), url)


if __name__ == "__main__":
    unittest.main()
