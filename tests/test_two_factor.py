"""Two-step sign-in (two_factor.py): the codes as the authenticator apps make them, used once, backup codes."""
import sqlite3
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.fernet import Fernet  # noqa: E402

from server import two_factor  # noqa: E402


class TwoFactorTest(unittest.TestCase):
    def test_the_rfc_6238_test_vector(self):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
        self.assertEqual(two_factor.code_at(secret, 59 // 30), "287082")
        self.assertEqual(two_factor.code_at(secret, 1111111109 // 30), "081804")
        self.assertTrue(two_factor.uri(secret, "anna@example.com").startswith("otpauth://totp/Perecix%20Home%3Aanna%40example.com?secret="))

    def test_on_used_once_backup_codes_and_off(self):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        clock = [1_800_000_000.0]
        fernet = Fernet(Fernet.generate_key())
        tf = two_factor.TwoFactor(db, threading.Lock(), lambda: fernet, now=lambda: clock[0])
        tf.initialize()
        user = {"id": "u-1", "email": "anna@example.com"}
        setup = tf.setup(user)
        self.assertNotIn(setup["secret"], str(list(db.execute("SELECT * FROM two_factor").fetchone())), "kept encrypted")
        step = int(clock[0] // 30)
        with self.assertRaises(Exception):  # noqa: B017 (refused, whatever the error type)
            tf.enable(user, "000000" if two_factor.code_at(setup["secret"], step) != "000000" else "111111")
        codes = tf.enable(user, two_factor.code_at(setup["secret"], step))["backup_codes"]
        self.assertEqual((len(codes), tf.status("u-1")), (10, {"enabled": True, "backup_codes_left": 10}))
        self.assertIsNone(tf.verify("u-1", two_factor.code_at(setup["secret"], step)), "the code used to turn it on is spent")
        self.assertEqual(tf.verify("u-1", two_factor.code_at(setup["secret"], step + 1)), "code")
        self.assertIsNone(tf.verify("u-1", two_factor.code_at(setup["secret"], step + 1)), "never the same step twice")
        clock[0] += 300
        self.assertIsNone(tf.verify("u-1", two_factor.code_at(setup["secret"], step + 2)), "an old code is refused")
        self.assertEqual(tf.verify("u-1", codes[0].upper()), "backup")
        self.assertIsNone(tf.verify("u-1", codes[0]), "a backup code works once")
        self.assertEqual(tf.status("u-1")["backup_codes_left"], 9)
        tf.disable("u-1")
        self.assertFalse(tf.enabled("u-1"))


if __name__ == "__main__":
    unittest.main()
