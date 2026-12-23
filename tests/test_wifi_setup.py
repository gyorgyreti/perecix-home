"""A new home's way onto the Wi-Fi without a cable (boot/wifi). The radio is a stand-in here; with virtual radios in the
emulated Raspberry Pi: python -m tools.boot_env wifi."""

import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from boot.wifi import radio, server, setup  # noqa: E402

BUILT = ROOT / "boot" / "wifi" / "page" / "dist"
HOME = {"ssid": "Otthon", "signal": 80, "secured": True, "supported": True, "sae": False}
CHOICE = {"ssid": "Otthon", "password": "jo-jelszo", "country": "HU", "hidden": False}


class Radio:
    """The machine's Wi-Fi, without one."""
    interface = "wlan0"

    def __init__(self, cable=(), configured=False, answers=()):
        self.cable, self.given, self.answers, self.did = list(cable), configured, list(answers), []

    def wired(self):
        return self.cable.pop(0) if self.cable else False

    def configured(self):
        return self.given

    def countries(self):
        return ["HU", "AT"]

    def switch_on(self):
        self.did.append("on")

    def scan(self, own_name=None):
        self.did.append("scan")
        return [HOME]

    def open(self, name):
        self.did.append("open")

    def close(self):
        self.did.append("close")

    def join(self, ssid, password, country, hidden):
        self.did.append("join " + ssid)
        return self.answers.pop(0)


class Page:
    """The user chooses at once."""
    seen = []

    def __init__(self, networks, countries, address, error, tried):
        self.seen.append((error, tried))
        self.choice, self.chosen = dict(CHOICE), threading.Event()
        self.chosen.set()

    def close(self):
        pass


class Nobody(Page):
    def __init__(self, *args):
        super().__init__(*args)
        self.chosen.clear()
        self.chosen.wait = lambda seconds: False


class RunTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder, self.time = Path(temp.name), 0
        Page.seen = []

    def run_setup(self, machine, page=Page, **more):
        def tick():
            self.time += 1
            return self.time
        return setup.run(self.folder, machine, page=page, seconds=30, now=tick, sleep=lambda seconds: None, log=lambda text: None, **more)

    def users(self, count):
        with sqlite3.connect(self.folder / "perecix-home.sqlite3") as db:
            db.execute("CREATE TABLE users (id TEXT)")
            db.executemany("INSERT INTO users VALUES (?)", [("u",)] * count)
        db.close()

    def test_a_wrong_password_opens_it_again_with_the_reason_and_the_right_one_ends_it(self):
        machine = Radio(answers=["wrong_password", None])
        self.assertEqual(self.run_setup(machine), "joined")
        self.assertEqual(machine.did, ["on"] + ["scan", "open", "close", "join Otthon"] * 2)
        self.assertEqual(Page.seen, [(None, None), ("wrong_password", "Otthon")])

    def test_it_never_opens_when_the_home_is_somebodys_or_has_a_network(self):
        self.users(1)
        machine = Radio()
        self.assertEqual((self.run_setup(machine), machine.did), ("account", []))
        (self.folder / "perecix-home.sqlite3").write_bytes(b"not a database" * 100)
        self.assertEqual(self.run_setup(Radio()), "account")
        (self.folder / "perecix-home.sqlite3").unlink()
        for ended, machine in (("cable", Radio(cable=[False, False, True])), ("configured", Radio(configured=True))):
            self.assertEqual((self.run_setup(machine), machine.did), (ended, []))

    def test_the_boot_drive_opens_it_again_in_another_home(self):
        machine = Radio(configured=True, answers=[None])
        machine.connected = lambda: True
        self.assertEqual((self.run_setup(machine, again=True), machine.did), ("configured", []))
        machine.connected = lambda: False
        self.assertEqual(self.run_setup(machine, again=True), "joined")

    def test_a_home_without_an_account_yet_may_be_set_up(self):
        self.users(0)
        self.assertEqual(self.run_setup(Radio(answers=[None])), "joined")

    def test_a_radio_that_cannot_do_it_does_not_hold_the_home_up(self):
        machine = Radio()
        machine.open = lambda name: (_ for _ in ()).throw(OSError("no"))
        self.assertEqual((self.run_setup(machine), machine.did[-1]), ("not_opened", "close"))

    def test_it_closes_when_the_time_is_over_or_a_cable_comes(self):
        machine = Radio()
        self.assertEqual((self.run_setup(machine, Nobody), machine.did), ("time", ["on", "scan", "open", "close"]))
        machine = Radio(cable=[False] * 12 + [True] * 9)
        self.assertEqual((self.run_setup(machine, Nobody), machine.did[-1]), ("cable", "close"))


class NetworkManagerTest(unittest.TestCase):
    def test_the_list_of_networks(self):
        found = radio.networks_in("Otthon:60:WPA2\nOtthon:82:WPA2 WPA3\nA\\:B \\\\ c:40:WPA3\n:90:WPA2\nCég:70:WPA2 802.1X\n"
                                  "Vendég:30:\nPerecix-1A2B:99:\nRégi:20:WEP\n", "Perecix-1A2B")
        self.assertEqual([(item["ssid"], item["signal"], item["secured"], item["supported"], item["sae"]) for item in found], [
            ("Otthon", 82, True, True, False), ("Cég", 70, True, False, False), ("A:B \\ c", 40, True, True, True),
            ("Vendég", 30, False, True, False), ("Régi", 20, True, False, False)])

    def test_an_open_network_never_takes_the_place_of_a_protected_one(self):
        for listing in ("Otthon:40:WPA2\nOtthon:99:\n", "Otthon:99:\nOtthon:40:WPA2\n"):
            self.assertEqual([(item["secured"], item["signal"]) for item in radio.networks_in(listing)], [(True, 40)])

    def test_why_it_was_not_joined(self):
        for said, reason in (("Error: Connection activation failed: (7) Secrets were required, but not provided.", "wrong_password"),
                             ("Error: Connection activation failed: (53) The Wi-Fi network could not be found", "not_found"),
                             ("Error: Connection activation failed: (5) IP configuration could not be reserved", "no_address"),
                             ("Error: something else", "failed")):
            self.assertEqual(radio.why(said), reason)


class PageTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "index.html"
        path.write_text("<p>page</p>", encoding="utf-8")
        self.page = server.SetupPage([HOME], ["HU"], "http://perecix.local", bind=("127.0.0.1", 0), page=path)
        self.addCleanup(self.page.close)
        self.base = "http://127.0.0.1:%d" % self.page.port

    def post(self, body, kind="application/json"):
        request = urllib.request.Request(self.base + "/api/join", json.dumps(body).encode(), {"Content-Type": kind})
        try:
            with urllib.request.urlopen(request, timeout=5) as answer:
                return answer.status
        except urllib.error.HTTPError as error:
            return error.code

    def test_a_phone_is_led_to_the_page_wherever_it_asks(self):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(self.base + "/generate_204", timeout=5) as answer:
            self.assertIn("127.0.0.1", answer.url)

    def test_what_is_not_sealed_for_it_changes_nothing(self):
        for body in ({}, [], CHOICE, {"key": "AAAA", "data": "AAAA"}, {"key": "A" * 43 + "=", "data": "A" * 64}):
            self.assertEqual(self.post(body), 400)
        self.assertFalse(self.page.chosen.is_set())

    def test_a_choice_is_checked(self):
        good = partial(dict, CHOICE)
        self.assertEqual(server.clean_choice(good(extra=1), ["HU"]), CHOICE)
        self.assertEqual(server.clean_choice(good(password=""), ["HU"])["password"], "")
        for wrong in (good(ssid=""), good(ssid="á" * 17), good(ssid="a\nb"), good(ssid=1), good(password="rovid"), good(password="x" * 64),
                      good(password="ékezetes1"), good(country="XX"), good(country=None)):
            with self.assertRaises(ValueError):
                server.clean_choice(wrong, ["HU"])

    @unittest.skipUnless(shutil.which("node") and (BUILT / "seal.mjs").exists(), "needs Node and the built page")
    def test_what_the_page_seals_only_this_machine_opens(self):
        script = "import {seal} from %s; console.log(JSON.stringify(seal(%s, process.argv[1])))" % (
            json.dumps((BUILT / "seal.mjs").as_uri()), json.dumps(CHOICE))
        with urllib.request.urlopen(self.base + "/api/state", timeout=5) as answer:
            state = json.load(answer)
        said = subprocess.run(["node", "--input-type=module", "-e", script, state["key"]], capture_output=True, text=True, check=True).stdout
        self.assertNotIn("jo-jelszo", said)
        with self.assertRaises(ValueError):
            server.Sealing().open(json.loads(said))
        self.assertEqual(self.post(json.loads(said)), 202)
        self.assertTrue(self.page.chosen.wait(5))
        self.assertEqual(self.page.choice, CHOICE)
        self.assertEqual(self.post(json.loads(said)), 202)
        time.sleep(0.1)
        self.assertEqual(self.page.choice, CHOICE)


if __name__ == "__main__":
    unittest.main()
