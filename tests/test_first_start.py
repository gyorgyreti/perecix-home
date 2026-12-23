"""An installed home's first start (the Raspberry Pi image): its own configuration, then its first account in the
browser, by the real central."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from controller.shared import correct_clock, set_timezone  # noqa: E402
from tests.test_integration import central_up, port, wait_for  # noqa: E402
from tools import boot_env, home_machine  # noqa: E402

ACCOUNT = {"email": "elso@example.com", "password": "egy-hosszu-jelszo", "language": "hu", "timezone": "Europe/Budapest"}


def call(base, path, data=None):
    request = urllib.request.Request(base + path, data=None if data is None else json.dumps(data).encode(),
                                     headers={"Content-Type": "application/json", "Origin": base})
    try:
        with urllib.request.urlopen(request, timeout=5) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


class ConfigurationTest(unittest.TestCase):
    def test_every_machine_gets_its_own_keys_and_keeps_them(self):
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            path, edge_id = home_machine.prepare(one)
            secrets = (path.parent / "secrets.json").read_text(encoding="utf-8")
            self.assertNotIn("password", secrets)  # no factory password: the first account is made in the browser
            if os.name == "posix":
                self.assertEqual((path.parent / "secrets.json").stat().st_mode & 0o777, 0o600)
            self.assertEqual(home_machine.prepare(one), (path, edge_id))
            self.assertEqual((path.parent / "secrets.json").read_text(encoding="utf-8"), secrets)
            _, other = home_machine.prepare(two)
            self.assertNotEqual(edge_id, other)
            self.assertNotEqual((Path(two) / "secrets.json").read_text(encoding="utf-8"), secrets)

    @unittest.skipUnless(hasattr(time, "tzset"), "Windows keeps the machine's own time zone")
    def test_the_time_zone_is_only_a_known_one(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ):
            path = Path(folder) / "timezone"
            for wrong in (None, 5, "", "../../etc/passwd", "Mars/Base"):
                self.assertFalse(set_timezone(path, wrong))
            self.assertFalse(path.exists())
            self.assertTrue(set_timezone(path, "Asia/Tokyo"))
            self.assertEqual((time.timezone, path.read_text(encoding="utf-8")), (-9 * 3600, "Asia/Tokyo"))
        time.tzset()


class ClockTest(unittest.TestCase):
    def test_the_browser_sets_the_clock_only_of_a_home_that_does_not_know_the_time(self):
        with tempfile.TemporaryDirectory() as folder:
            mark, given = Path(folder) / "synchronized", []
            later = time.time() + 86400
            for wrong in (None, True, "2026", 0, 1e12, float("nan"), time.time() + 5):
                self.assertFalse(correct_clock(wrong, mark, given.append))
            self.assertTrue(correct_clock(later, mark, given.append))
            mark.touch()  # the internet has told it
            self.assertFalse(correct_clock(later, mark, given.append))
            self.assertEqual(given, [later])


class ImageTest(unittest.TestCase):
    @unittest.skipUnless((ROOT / "central" / "dist" / "index.html").exists() and (ROOT / ".git").exists(), "needs the built web UI")
    def test_the_image_holds_everything_the_home_imports(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in boot_env.app_files():
                target = Path(folder) / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            for program in ("central.py", "edge.py"):
                done = subprocess.run([sys.executable, program, "--help"], cwd=folder, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr[-500:])


class FirstAccountTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        number = port()
        path, _ = home_machine.prepare(self.temp.name, port=number)
        config = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(dict(config, websocket_port=port())), encoding="utf-8")
        self.base = "http://127.0.0.1:%d" % number
        process = subprocess.Popen([sys.executable, str(ROOT / "central.py"), "--config", str(path)], cwd=ROOT,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(process.terminate)
        wait_for(lambda: central_up(self.base))

    def test_the_first_account_is_the_admin_and_only_one_can_be_made(self):
        self.assertEqual(call(self.base, "/api/setup"), (200, {"needed": True, "installed": True}))
        # Registering is for later users: it must not make the first one, who would not be an admin.
        self.assertEqual(call(self.base, "/api/register", ACCOUNT)[1]["code"], "setup_needed")
        self.assertEqual(call(self.base, "/api/setup", dict(ACCOUNT, password="rovid"))[0], 400)
        status, answer = call(self.base, "/api/setup", ACCOUNT)
        self.assertEqual((status, answer["user"]["role"]), (201, "admin"))
        self.assertEqual((Path(self.temp.name) / "timezone").read_text(encoding="utf-8"), "Europe/Budapest")
        self.assertEqual(call(self.base, "/api/setup"), (200, {"needed": False, "installed": True}))
        status, answer = call(self.base, "/api/setup", dict(ACCOUNT, email="masodik@example.com"))
        self.assertEqual((status, answer["code"]), (409, "already_set_up"))


if __name__ == "__main__":
    unittest.main()
