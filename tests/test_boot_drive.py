"""The boot drive's parts that need no disk of their own (boot/drive). On virtual disks: python -m tools.boot_env drive."""

import base64
import json
import lzma
import os
import stat
import struct
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305  # noqa: E402
from cryptography.hazmat.primitives.hashes import SHA256  # noqa: E402
from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: E402

from boot.drive import backup, disk, server, switch, writing  # noqa: E402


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
        given, told = [], []
        backup.restore(self.file, self.code, target, len(self.data), "j" * 32, lambda done, whole: told.append(done / whole),
                       give=lambda first: given.append((first == self.data[:len(first)], disk.mark_on(target))))
        self.assertEqual((given, told[-1], told), ([(True, "j" * 32)], 1, sorted(told)))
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

    def emptied(self, raw):
        """With a header that says there is nothing in it, and nothing after."""
        at = len(backup.MAGIC)
        size = struct.unpack(">I", raw[at:at + 4])[0]
        header = json.dumps({**json.loads(raw[at + 4:at + 4 + size]), "extents": []}).encode()
        return raw[:at] + struct.pack(">I", len(header)) + header

    def long_piece(self, raw):
        at = len(backup.MAGIC)
        at += 4 + struct.unpack(">I", raw[at:at + 4])[0]
        return raw[:at] + b"\xff\xff\xff\xff" + raw[at + 4:]

    def test_a_damaged_backup_is_found_before_the_disk_is_touched(self):
        good, bad, target = self.file.read_bytes(), self.folder / "bad", self.folder / "untouched"
        middle = len(good) // 2
        for name, raw in (("changed", good[:middle] + bytes([good[middle] ^ 1]) + good[middle + 1:]), ("cut", good[:-10]),
                          ("longer", good + b"x"), ("without parts", self.emptied(good)), ("a length", self.long_piece(good)), ("header", good.replace(b'"system":"ph"', b'"system":"ha"')), ("empty", b"")):
            bad.write_bytes(raw)
            target.write_bytes(b"old" * 10)
            with self.subTest(name), self.assertRaises(backup.BadBackup):
                backup.restore(bad, self.code, target, len(self.data), "j" * 32)
            self.assertEqual(target.read_bytes(), b"old" * 10)

    def test_no_half_backup_is_left_and_a_smaller_disk_is_refused(self):
        with self.assertRaises(OSError):
            backup.make(self.disk, [(0, len(self.data) + 10)], self.folder / "half", self.code, {"disk_size": 1})
        self.assertEqual(list(self.folder.glob("half*")), [])
        with self.assertRaises(ValueError):
            backup.restore(self.file, self.code, self.disk, len(self.data) - 1, "j" * 32)


class WritingTest(unittest.TestCase):
    """A disk is a whole system or none, wherever the writing stops."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.disk = self.folder / "disk"
        self.disk.write_bytes(b"old " * (4 << 20))
        self.pieces = [(at, os.urandom(1 << 20)) for at in range(0, 12 << 20, 1 << 20)]

    def write(self, pieces, give=lambda first: None):
        writing.write(self.disk, pieces, 12 << 20, "a" * 32, give)

    def test_cut_anywhere_it_has_the_mark_and_no_beginning(self):
        def cut(after):
            yield from self.pieces[:after]
            raise KeyboardInterrupt

        def no_power(first):
            raise KeyboardInterrupt
        for name, pieces, give in (("at once", cut(0), None), ("at the first", cut(1), None), ("later", cut(9), None), ("at the end", self.pieces, no_power)):
            with self.subTest(name), self.assertRaises(KeyboardInterrupt):
                self.write(pieces, give or (lambda first: None))
            raw = self.disk.read_bytes()
            self.assertEqual((disk.mark_on(self.disk), set(raw[4096:1 << 20])), ("a" * 32, {0}))
            self.assertEqual(set(raw[-(1 << 20):]), {0})

    def test_whole_it_has_no_mark(self):
        self.write(self.pieces)
        self.assertEqual(self.disk.read_bytes()[:12 << 20], b"".join(data for _, data in self.pieces))
        self.assertIsNone(disk.mark_on(self.disk))

    def test_a_disk_that_keeps_something_else_is_found_out(self):
        for wrong in (0, 5 << 20):
            def read_back(path, written, progress, kept=writing._read_back, wrong=wrong):
                if any(at == wrong for at, _, _ in written):
                    with open(path, "r+b") as file:
                        file.seek(wrong)
                        file.write(b"other")
                kept(path, written, progress)
            with self.subTest(wrong), unittest.mock.patch.object(writing, "_read_back", read_back), self.assertRaises(OSError):
                self.write(self.pieces)
            self.assertEqual(disk.mark_on(self.disk), "a" * 32)


class JournalTest(unittest.TestCase):
    """The drive goes from machine to machine; its journal must not speak of one when it is in another."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.disk = self.folder / "disk"
        self.disk.write_bytes(bytes(5 << 20))
        self.drive = switch.Drive(self.folder / "drive", self.disk)

    def test_a_job_is_cut_only_on_the_disk_that_has_its_mark(self):
        self.drive.note("writing", job="a" * 32, to="ha", backup="x.backup")
        self.assertIsNone(self.drive.cut())
        self.disk.write_bytes(disk.mark("b" * 32))
        self.assertIsNone(self.drive.cut())
        self.disk.write_bytes(disk.mark("a" * 32))
        self.assertEqual(self.drive.cut()["to"], "ha")
        self.drive.note("done")
        self.assertIsNone(self.drive.cut())
        self.assertNotIn("backup", self.drive.state())  # nothing of the job before

    def test_what_a_power_cut_left_is_cleared(self):
        half = self.drive.backups / "ph-1.backup.part"
        for step, left in (("writing", True), ("done", False)):
            half.touch()
            self.drive._keep({"key": "secret"})
            self.drive.note(step)
            self.drive.tidy()
            self.assertEqual((half.exists(), self.drive.kept.exists()), (False, left))

    def test_an_earlier_backup_is_never_written_over(self):
        names = []
        for _ in range(3):
            path = self.drive._free_name("ph-20260101-000000")
            path.touch()
            names.append(path.name)
        self.assertEqual(names, ["ph-20260101-000000.backup", "ph-20260101-000000-2.backup", "ph-20260101-000000-3.backup"])

    def test_an_image_is_read_through_before_anything_is_written(self):
        image = self.folder / "ha.img.xz"
        packed = lzma.compress(os.urandom(6 << 20))
        for raw, wrong in ((packed, switch.CannotSwitch), (packed[:-100], EOFError), (packed[:1 << 20] + b"x" + packed[(1 << 20) + 1:], lzma.LZMAError)):
            image.write_bytes(raw)
            with self.subTest(wrong), unittest.mock.patch.object(disk, "system_on", lambda path: {"system": "empty"}), self.assertRaises(wrong):
                self.drive.change(image, "ha")
            self.assertEqual((set(self.disk.read_bytes()), self.drive.state()["step"]), ({0}, "none"))


class HostTest(unittest.TestCase):
    def test_only_an_address_or_a_name_of_the_home_network(self):
        for host in ("192.168.1.20", "192.168.1.20:80", "[fe80::1]:80", "perecix-boot.local", "Perecix-Boot.local:80", "perecix-boot", "perecix-boot.lan"):
            self.assertTrue(server.at_home(host), host)
        for host in (None, "", "evil.example", "perecix-boot.local.evil.example", "192.168.1.20.evil.example:80", ".local.com"):
            self.assertFalse(server.at_home(host), host)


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
                self.disk, self.not_given = path, None

            def look(self):
                return {"system": outer.system, "version": "1", "disk_size": 1, "backups": [], "unfinished": None,
                        "goes": {"rooms": [], "devices": [], "left": [], "rules": {"moves": [], "left": []}}}

            def cut(self):
                return None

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
        self.assertEqual(self.ask("/api/key")[1]["new"], True)
        self.assertEqual(self.hello(new=True)[0], 202)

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

    def hello(self, token="t" * 40, code="ABCD-2345", **more):
        return self.tell("hello", token, drive_code=code, **more)

    def state(self):
        return self.ask("/api/state", **{"X-Perecix-Mark": self.desk.mark()})

    def ended(self):
        for _ in range(100):
            job = self.state()[1]["job"]
            if job and not job["running"]:
                return job
            time.sleep(0.02)
        self.fail("the job did not end")

    def test_only_who_has_the_drives_code_holds_it_and_nothing_can_be_sent_again(self):
        self.assertEqual((self.ask("/api/state")[0], self.ask("/api/key")[1]["new"]), (403, False))
        self.assertEqual(self.ask("/api/do", self.said), (400, {"error": "invalid"}))
        other = "o" * 40
        self.assertEqual(self.tell("off", token=other), (403, {"error": "code"}))
        for code, more in ((None, {}), ("ABCD", {}), ("ABCD-2346", {"new": True})):  # a second first code is no first one
            self.assertEqual(self.hello(other, code, **more), (400, {"error": "drive_code"}))
        self.assertEqual(self.hello(other), (400, {"error": "slow"}))  # right after a wrong one nothing is tried
        self.assertEqual(self.desk.holder, "t" * 40)
        self.desk.wait_until = 0
        self.assertEqual(self.hello(other, "abcd 2345")[0], 202)
        self.assertEqual(self.tell("forget"), (403, {"error": "code"}))
        self.assertEqual(self.hello()[0], 202)
        self.assertEqual(self.ask("/api/state", **{"X-Perecix-Mark": "0" * 64})[0], 403)
        self.assertEqual(self.state()[1]["machine"]["system"], "ph")

    def test_the_code_stays_after_a_start_and_a_computer_can_ask_for_a_new_one(self):
        folder, firmware = self.desk.folder, self.desk.folder / "firmware"
        kept = self.desk.code_file.read_text()
        self.assertNotIn("ABCD", kept.upper().replace("-", ""))
        again = server.Desk(folder, lambda: [], model="")
        self.assertTrue(again.code_file.exists() and again.holder is None)
        server.forget_code(folder, firmware)  # no such partition, no such wish
        firmware.mkdir()
        (firmware / "config.txt").touch()
        server.forget_code(folder, firmware)
        self.assertEqual(again.code_file.read_text(), kept)
        for wish in ("Perecix-New-Code", "perecix-new-code.txt"):
            again.code_file.write_text(kept)
            (firmware / wish).mkdir() if "." not in wish else (firmware / wish).touch()
            server.forget_code(folder, firmware)
            self.assertEqual(([path.name for path in firmware.iterdir()], again.code_file.exists()), (["config.txt"], False))

    def test_a_card_put_in_later_is_seen_and_of_two_disks_the_user_chooses(self):
        self.found = []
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
        self.assertEqual(self.tell("switch", system="ha", code="short", found="ph"), (400, {"error": "wrong_code"}))
        for more, why in (({"system": "ha"}, "wrong_code"), ({"system": "ph"}, "no_image")):
            self.assertEqual(self.tell("switch", found="ph", **more)[0], 202)
            self.assertEqual((self.ended()["error"], self.did), (why, []))

    def test_a_card_changed_for_another_of_the_same_kind_is_not_written(self):
        self.state()
        self.found = [{"path": "/dev/x", "size": 1, "model": "", "serial": "another"}]
        self.assertEqual(self.tell("switch", system="ha", code=backup.new_code(), found="ph"), (400, {"error": "changed"}))

    def test_a_page_of_the_internet_is_not_let_in_by_its_name(self):
        for path, data in (("/", None), ("/api/key", None), ("/api/do", b"{}")):
            self.assertEqual(self.ask(path, data, Host="evil.example"), (403, {"error": "host"}))

    def test_why_a_restore_did_not_work(self):
        self.tell("restore", file="x", code=backup.new_code(), found="ph")
        job = self.ended()
        self.assertEqual((job["error"], job["touched"]), ("wrong_code", False))
        self.assertEqual(self.tell("forget")[0], 202)
        self.assertIsNone(self.state()[1]["job"])


if __name__ == "__main__":
    unittest.main()
