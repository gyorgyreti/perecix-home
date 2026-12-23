"""The boot drive's parts that need no disk of their own (boot/drive). On virtual disks: python -m tools.boot_env drive."""

import base64
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305  # noqa: E402
from cryptography.hazmat.primitives.hashes import SHA256  # noqa: E402
from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: E402

from boot.drive import backup, disk, server, switch  # noqa: E402


def sealed(message, theirs):
    """As boot/wifi/page/seal.ts does."""
    secret = X25519PrivateKey.generate()
    mine = secret.public_key().public_bytes_raw()
    key = HKDF(SHA256(), 32, theirs + mine, b"perecix wifi setup 1").derive(secret.exchange(X25519PublicKey.from_public_bytes(theirs)))
    data = ChaCha20Poly1305(key).encrypt(bytes(12), json.dumps(message).encode(), None)
    return {"key": base64.b64encode(mine).decode(), "data": base64.b64encode(data).decode()}


DUMPED = """dumpe2fs 1.47.2 (1-Jan-2025)
Filesystem features:      has_journal ext_attr resize_inode dir_index filetype extent 64bit flex_bg metadata_csum
Filesystem state:         clean
Block count:              100
Block size:               4096


Group 0: (Blocks 0-49)
  Free blocks: 10-19, 30
  Free inodes: 5-9
Group 1: (Blocks 50-99)
  Free blocks: 90-99
"""


class UsedPartsTest(unittest.TestCase):
    def test_only_what_the_file_system_uses_is_taken(self):
        partition = {"start": 1 << 20, "size": 101 * 4096}
        free = disk.free_ranges(DUMPED)
        self.assertEqual(free, (4096, 100, [(10, 19), (30, 30), (90, 99)]))
        self.assertEqual([((start - (1 << 20)) // 4096, (end - (1 << 20)) // 4096) for start, end in disk.used_of(partition, free)],
                         [(0, 10), (20, 30), (31, 90), (100, 101)])

    def test_one_that_was_not_shut_down_is_taken_whole(self):
        for wrong in (DUMPED.replace("clean", "not clean"), DUMPED.replace("extent", "needs_recovery extent"), ""):
            self.assertIsNone(disk.free_ranges(wrong))

    def test_close_parts_are_one(self):
        self.assertEqual(disk.joined([(50, 60), (0, 10), (12, 20), (15, 18)], gap=5), [(0, 20), (50, 60)])


class BackupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name)
        cls.disk, cls.file, cls.code = cls.folder / "disk", cls.folder / "ph.backup", backup.new_code()
        cls.data = os.urandom(3 << 20) + bytes(6 << 20) + b"titkos adat " * 300_000
        cls.disk.write_bytes(cls.data)
        cls.extents = [(0, 5 << 20), (8 << 20, len(cls.data))]
        cls.told = []
        cls.hash = backup.make(cls.disk, cls.extents, cls.file, cls.code, {"system": "ph", "disk_size": len(cls.data)},
                               lambda done, whole: cls.told.append((done, whole)))

    def test_it_comes_back_bit_by_bit_and_leaves_the_rest_alone(self):
        target = self.folder / "target"
        target.write_bytes(b"\xff" * len(self.data))
        backup.restore(self.file, self.code, target, len(self.data))
        back = target.read_bytes()
        for start, end in self.extents:
            self.assertEqual(back[start:end], self.data[start:end])
        self.assertEqual(set(back[5 << 20:8 << 20]), {255})

    def test_it_is_sealed_and_only_its_owner_reads_the_file(self):
        self.assertNotIn(b"titkos adat", self.file.read_bytes())
        self.assertNotIn(self.code.encode(), self.file.read_bytes())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual((backup.about(self.file)["system"], backup.about(self.file)["extents"]), ("ph", self.extents))
        whole = sum(end - start for start, end in self.extents)
        self.assertEqual(self.told[-1], (whole, whole))

    def test_the_code_as_people_type_it(self):
        self.assertRegex(self.code, r"^([0-9A-Z]{4}-){4}[0-9A-Z]{4}$")
        typed = self.code.lower().replace("-", " ").replace("0", "o").replace("1", "l")
        self.assertEqual(backup.check(self.file, typed, self.hash), self.hash)
        with self.assertRaises(backup.BadBackup) as failure:
            backup.check(self.file, backup.new_code())
        self.assertEqual(str(failure.exception), "wrong_code")

    def test_a_damaged_backup_is_found_before_the_disk_is_touched(self):
        good, bad, target = self.file.read_bytes(), self.folder / "bad", self.folder / "untouched"
        middle = len(good) // 2
        for name, raw in (("changed", good[:middle] + bytes([good[middle] ^ 1]) + good[middle + 1:]), ("cut", good[:-10]),
                          ("longer", good + b"x"), ("header", good.replace(b'"system":"ph"', b'"system":"ha"')), ("empty", b"")):
            bad.write_bytes(raw)
            target.write_bytes(b"old" * 10)
            with self.subTest(name), self.assertRaises(backup.BadBackup):
                backup.restore(bad, self.code, target, len(self.data))
            self.assertEqual(target.read_bytes(), b"old" * 10)

    def test_no_half_backup_is_left_and_a_smaller_disk_is_refused(self):
        with self.assertRaises(OSError):
            backup.make(self.disk, [(0, len(self.data) + 10)], self.folder / "half", self.code, {"disk_size": 1})
        self.assertEqual(list(self.folder.glob("half*")), [])
        with self.assertRaises(ValueError):
            backup.restore(self.file, self.code, self.disk, len(self.data) - 1)


LISTED = json.dumps({"blockdevices": [
    {"path": "/dev/sda", "type": "disk", "size": 64 << 30, "model": "Stick", "ro": False},
    {"path": "/dev/sda2", "type": "part", "size": 60 << 30, "model": None, "ro": False},
    {"path": "/dev/mmcblk0", "type": "disk", "size": 32 << 30, "model": None, "ro": False},
    {"path": "/dev/mmcblk0boot0", "type": "disk", "size": 8 << 30, "model": None, "ro": False},
    {"path": "/dev/sr0", "type": "disk", "size": 0, "model": "Reader", "ro": False},
    {"path": "/dev/sdc", "type": "disk", "size": 32 << 30, "model": "Locked", "ro": True}]})


class MachineTest(unittest.TestCase):
    def test_the_drive_never_offers_itself(self):
        self.assertEqual([item["path"] for item in server.machine_disks(LISTED, "/dev/sda")], ["/dev/mmcblk0"])
        self.assertEqual([item["path"] for item in server.machine_disks(LISTED, "/dev/mmcblk0")], ["/dev/sda"])

    def test_each_machine_gets_its_own_image(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "images").mkdir()
            for name in ("ph.img.xz", "ha-rpi4.img.xz"):
                (Path(folder) / "images" / name).touch()
            self.assertEqual(server.image_for(folder, "ph", "Raspberry Pi 5 Model B").name, "ph.img.xz")
            self.assertEqual(server.image_for(folder, "ha", "Raspberry Pi 4 Model B Rev 1.5").name, "ha-rpi4.img.xz")
            self.assertIsNone(server.image_for(folder, "ha", "Raspberry Pi 5 Model B"))


class PageTest(unittest.TestCase):
    """The page's server with a drive and a disk that are only told about."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        self.page = folder / "page.html"
        self.page.write_text("<p>page</p>")
        self.found = [{"path": "/dev/x", "size": 1, "model": ""}]
        self.did, self.gate, self.system, outer = [], threading.Event(), "ph", self

        class Drive:
            def __init__(self, folder, path):
                self.disk, self.step = path, "none"

            def look(self):
                return {"system": outer.system, "version": "1", "disk_size": 1, "backups": [], "unfinished": None,
                        "goes": {"rooms": [], "devices": [], "left": []}}

            def state(self):
                return {"step": "none"}

            def save(self, code, progress):
                progress(1, 2)
                outer.gate.wait(5)
                outer.did.append(("save", code))

            def change(self, image, system, progress):
                outer.did.append(("change", image.name, system))

            def restore(self, name, code, bring, progress):
                raise backup.BadBackup("wrong_code")

        for target, name, stand_in in ((switch, "Drive", Drive), (disk, "system_on", lambda path: {"system": self.system, "version": "1"})):
            kept = getattr(target, name)
            setattr(target, name, stand_in)
            self.addCleanup(setattr, target, name, kept)
        (folder / "images").mkdir()
        (folder / "images" / "ha.img").touch()
        self.desk = server.Desk(folder, lambda: list(self.found), model="", log=lambda text: None)
        self.server = server.serve(self.desk, ("127.0.0.1", 0), self.page)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.number = 0

    def ask(self, path, data=None, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base + path, data, {"Content-Type": "application/json", **headers}), timeout=5) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read())

    def tell(self, action, token="t" * 40, **more):
        self.number += 1
        self.said = json.dumps(sealed({**more, "action": action, "token": token, "number": self.number},
                                      base64.b64decode(self.ask("/api/key")[1]["key"]))).encode()
        return self.ask("/api/do", self.said)

    def state(self):
        return self.ask("/api/state", **{"X-Perecix-Mark": self.desk.mark()})

    def ended(self):
        for _ in range(100):
            job = self.state()[1]["job"]
            if job and not job["running"]:
                return job
            time.sleep(0.02)
        self.fail("the job did not end")

    def test_the_first_phone_holds_it_and_nothing_can_be_sent_again(self):
        self.assertEqual(self.ask("/api/state")[0], 403)
        self.assertEqual(self.tell("hello")[0], 202)
        self.assertEqual(self.ask("/api/do", self.said), (400, {"error": "invalid"}))
        self.assertEqual(self.tell("hello", token="o" * 40), (403, {"error": "taken"}))
        self.assertEqual(self.ask("/api/state", **{"X-Perecix-Mark": "0" * 64})[0], 403)
        self.assertEqual(self.state()[1]["machine"]["system"], "ph")

    def test_a_card_put_in_later_is_seen_and_of_two_disks_the_user_chooses(self):
        self.found = []
        self.tell("hello")
        self.assertIsNone(self.state()[1]["machine"])
        self.found = [{"path": "/dev/x", "size": 1, "model": ""}]
        self.assertEqual(self.state()[1]["machine"]["disk"], "/dev/x")
        self.found.append({"path": "/dev/y", "size": 1, "model": ""})
        self.assertIsNone(self.state()[1]["machine"])
        self.assertEqual(self.tell("switch", system="ha", code=backup.new_code(), found="ph"), (400, {"error": "disk"}))
        self.assertEqual(self.tell("choose", disk="/dev/z"), (400, {"error": "disk"}))
        self.assertEqual(self.tell("choose", disk="/dev/y")[0], 202)
        self.assertEqual(self.state()[1]["machine"]["disk"], "/dev/y")

    def test_a_switch_is_a_backup_first_then_the_other_system(self):
        code = backup.new_code()
        self.assertEqual(self.tell("switch", system="ha", code=code, found="ph")[0], 202)
        self.assertEqual(self.tell("save", code=code, found="ph"), (400, {"error": "busy"}))
        self.assertTrue(self.state()[1]["job"]["running"])
        self.gate.set()
        self.assertIsNone(self.ended()["error"])
        self.assertEqual(self.did, [("save", code), ("change", "ha.img", "ha")])

    def test_no_switch_without_a_code_an_image_or_when_the_machine_is_another(self):
        self.gate.set()
        self.assertEqual(self.tell("switch", system="ha", found="ha"), (400, {"error": "changed"}))
        self.assertEqual(self.tell("switch", system="ha", code="short", found="ph"), (400, {"error": "invalid"}))
        for more, why in (({"system": "ha"}, "wrong_code"), ({"system": "ph"}, "no_image")):
            self.assertEqual(self.tell("switch", found="ph", **more)[0], 202)
            self.assertEqual((self.ended()["error"], self.did), (why, []))

    def test_why_a_restore_did_not_work(self):
        self.tell("restore", file="x", code=backup.new_code(), found="ph")
        job = self.ended()
        self.assertEqual((job["error"], job["touched"]), ("wrong_code", False))
        self.assertEqual(self.tell("forget")[0], 202)
        self.assertIsNone(self.state()[1]["job"])


if __name__ == "__main__":
    unittest.main()
