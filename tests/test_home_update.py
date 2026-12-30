"""An installed home's own update (boot/update): the signed file, the change to a new release, the way back with the data
from before it, a power cut at every single step of it, and the file on a USB stick. The machine is made up in a
temporary folder; every key is made for the test and thrown away."""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from boot.update import machine as machine_module
from boot.update import package, service, stick
from boot.update.machine import Machine
from controller import release_signature
from controller.release_signature import Refused
from server import home_update
from tests.test_release_signature import key, public, trusted
from tools import release_signing

OLD, NEW = "1.0.0", "1.1.0"


class PowerCut(BaseException):
    """Nothing catches it, as nothing catches a power cut."""


class FakeSystem:
    """A machine whose home changes its data's format when a new release starts, as a real one may."""

    python = "3.13"

    def __init__(self, folder, works=True):
        self.folder, self.works, self.running, self.time, self.count = Path(folder), works, None, 0.0, 0

    def home(self):
        return Path(os.readlink(self.folder / "opt/perecix-home/current")).name

    def run(self, *command, **kwargs):
        return machine_module.System.run(self, *command, **kwargs)

    def check_controllers(self, running, candidate):
        if running != self.home() or not (self.folder / "opt/perecix-home/releases" / candidate / ".ready").is_file():
            raise ValueError("Unexpected release pair")

    def stop(self):
        self.running = None

    def start(self):
        self.running = self.home()
        data = self.folder / "var/lib/perecix-home"
        data.mkdir(exist_ok=True)  # as systemd would make an empty one
        if self.running == NEW:
            (data / "home.sqlite3").write_text("changed by " + NEW)

    def restarts(self):
        self.count += 1 if self.works == "crashes" and self.running == NEW else 0
        return self.count

    def alive(self):
        return self.running if self.running != NEW or self.works is True else None

    def build(self, folder):
        (folder / "venv").mkdir()

    def try_out(self, folder):
        if self.works == "never starts":
            raise OSError("it does not even start")

    def sleep(self, seconds):
        self.time += seconds

    def now(self):
        return self.time


def make_update(folder, version, signer, keys, name=None, **changes):
    """A signed update file like the maker's; `keys`: the ones the new release trusts."""
    folder = Path(folder)
    source = folder / ("source-" + version)
    source.mkdir(exist_ok=True)
    (source / "VERSION").write_text(version)
    (source / "keys").write_text(json.dumps({"keys": [{"id": key(item), "public": public(item)} for item in keys]}))
    (source / "wheel").write_bytes(b"wheel")
    payload = folder / "payload"
    unpacked = package.pack(payload, [("app/VERSION", source / "VERSION"), ("app/controller/release_keys.json", source / "keys"),
                                      ("wheels/a.whl", source / "wheel")])
    text = json.dumps({**json.loads(package.statement(version, "3.13", payload, unpacked)), **changes})
    out = folder / (name or package.file_name(version))
    package.write(out, release_signing.signature_of(text, [signer], package.CONTEXT), payload)
    return out


@unittest.skipIf(os.name == "nt", "a Raspberry Pi's updater: links and owners of files")
class HomeUpdateCase(unittest.TestCase):
    def setUp(self):
        for name in ("sync", "fsync"):  # the whole computer's disk, hundreds of times: what they do is not seen here
            waiting = unittest.mock.patch.object(os, name)
            waiting.start()
            self.addCleanup(waiting.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.first, self.spare = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()

    def machine(self, name="machine", works=True):
        """A machine with OLD installed and running."""
        root = self.temp / name
        app = root / "opt/perecix-home/releases" / OLD / "app"
        (app / "controller").mkdir(parents=True)
        (app / "VERSION").write_text(OLD)
        (app / "controller/release_keys.json").write_text(json.dumps({"keys": [
            {"id": key(item), "public": public(item)} for item in (self.first, self.spare)]}))
        (app.parent / ".ready").write_text(OLD)
        data = root / "var/lib/perecix-home"
        (data / "plugins/voice").mkdir(parents=True)
        (data / "plugins/voice/model").write_text("large")
        (data / "update").mkdir()
        (data / "home.sqlite3").write_text("the home of " + OLD)
        found = Machine(root, FakeSystem(root, works), log=lambda text: None)
        found.adopt(OLD)
        found.system.start()
        return found

    def update(self, version=NEW, signer=None, **more):
        return make_update(self.temp, version, signer or self.first, (self.first, self.spare), **more)

    def install(self, machine, path):
        with open(path, "rb") as file:
            machine.install(file)
        return machine.state().get("result")

    def assert_home(self, machine, version, data=None):
        """The machine runs `version` with the data that belongs to it, and nothing of the update is left."""
        self.assertEqual(machine.system.running, version)
        self.assertEqual((machine.linked("current"), machine.linked("confirmed")), (version, version))
        self.assertEqual((machine.data / "home.sqlite3").read_text(), data or ("changed by " + NEW if version == NEW else "the home of " + OLD))
        self.assertEqual((machine.data / "plugins/voice/model").read_text(), "large")
        self.assertTrue(machine.ready(version))
        self.assertIsNone(machine.state().get("phase"))
        for folder in (machine.snapshot, machine.aside, machine.spool):
            self.assertFalse(folder.exists(), folder)


class ChangeTest(HomeUpdateCase):
    def test_a_signed_update_is_installed_and_the_release_before_it_is_kept(self):
        machine = self.machine()
        self.assertEqual(self.install(machine, self.update()), {"state": "updated", "version": NEW, "previous": OLD})
        self.assert_home(machine, NEW)
        self.assertTrue(machine.ready(OLD))

    def test_a_release_that_does_not_answer_or_goes_on_crashing_gives_the_old_one_back_with_its_data(self):
        for works, code in ((False, "no_answer"), ("crashes", "crashed")):
            with self.subTest(works):
                machine = self.machine(str(works), works)
                self.assertEqual(self.install(machine, self.update()), {"state": "went_back", "version": NEW, "previous": OLD, "code": code})
                self.assert_home(machine, OLD)
                self.assertFalse(machine.release(NEW).exists())
                self.assertEqual(machine.state()["failed"], [NEW])
                self.assertLess(machine.system.time, 700)

    def test_a_release_that_does_not_start_at_all_never_gets_the_home(self):
        machine = self.machine(works="never starts")
        machine.system.stop = lambda: self.fail("the home was stopped")
        self.assertEqual(self.install(machine, self.update())["code"], "install_failed")
        self.assert_home(machine, OLD)

    def test_what_is_not_the_makers_is_refused_and_changes_nothing(self):
        good = self.update()
        data = good.read_bytes()
        stranger = Ed25519PrivateKey.generate()
        cases = {
            "unknown_key": self.update(signer=stranger, name="a"), "not_newer": self.update(OLD, name="b"),
            "wrong_system": self.update(python="3.14", name="c"), "wrong_release": self.update(machine="linux-x64", name="d"),
            "not_as_signed": self.temp / "e", "bad_signature": self.temp / "f", "not_an_update": self.temp / "g",
        }
        cases["not_as_signed"].write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        cases["bad_signature"].write_bytes(data.replace(b'\\"version\\": \\"1.1.0', b'\\"version\\": \\"1.9.0'))
        cases["not_an_update"].write_bytes(b"PK" + data)
        for code, path in cases.items():
            with self.subTest(code):
                machine = self.machine(code)
                before = {item: item.is_file() and item.read_bytes() for item in machine.opt.rglob("*")}
                self.assertEqual(self.install(machine, path)["code"], code)
                self.assert_home(machine, OLD)
                self.assertEqual({item: item.is_file() and item.read_bytes() for item in machine.opt.rglob("*")}, before)
        for longer in (data + b"x", data[:-10]):
            path = self.temp / "h"
            path.write_bytes(longer)
            self.assertEqual(self.install(self.machine("h%d" % len(longer)), path)["code"], "not_as_signed")

    def test_the_controllers_statement_is_not_an_update(self):
        text = json.dumps({"product": package.PRODUCT, "version": NEW, "machine": package.MACHINE})
        release = release_signing.signature_of(text, [self.first], release_signature.CONTEXT)
        with self.assertRaisesRegex(Refused, "bad_signature"):
            package.check(release, trusted(self.first), OLD)

    def test_without_keys_nothing_is_installed(self):
        machine = self.machine()
        (machine.release(OLD) / "app/controller/release_keys.json").write_text('{"keys": []}')
        self.assertEqual(self.install(machine, self.update())["code"], "invalid_keys")
        machine = self.machine("no key in the new one")
        path = make_update(self.temp, NEW, self.first, ())
        self.assertEqual(self.install(machine, path)["code"], "invalid_keys")
        self.assert_home(machine, OLD)

    def test_too_little_room_is_told_before_anything_is_written(self):
        machine = self.machine()
        with unittest.mock.patch.object(shutil, "disk_usage", return_value=unittest.mock.Mock(free=1000)):
            self.assertEqual(self.install(machine, self.update())["code"], "no_room")
        self.assert_home(machine, OLD)

    def test_a_payload_cannot_write_outside_its_folder(self):
        import tarfile
        for name, kind in (("../x", tarfile.REGTYPE), ("/x", tarfile.REGTYPE), ("app/../../x", tarfile.REGTYPE),
                           ("app/x", tarfile.SYMTYPE), ("app/x", tarfile.LNKTYPE), ("etc/x", tarfile.REGTYPE), ("x", tarfile.REGTYPE)):
            with self.subTest(name=name, kind=kind):
                payload, folder = self.temp / "bad", self.temp / "folder"
                with tarfile.open(payload, "w:gz") as archive:
                    info = tarfile.TarInfo(name)
                    info.type, info.linkname = kind, "/etc/passwd"
                    archive.addfile(info, io.BytesIO(b""))
                with self.assertRaises(Refused):
                    package.unpack(payload, folder, 0)


class PowerCutTest(HomeUpdateCase):
    """The power goes at every step that changes the disk, one after the other, on the way there and on the way back."""

    def cut_at(self, step, works, cuts=1):
        """Installs with a cut at the `step`-th change of the disk; gives the machine as it is then, or None when the
        update was over before."""
        machine = self.machine("cut-%s-%s" % (step, works), works)
        path = self.update()
        with self.power(step):
            try:
                self.install(machine, path)
                return None
            except PowerCut:
                return self.started_again(machine, works)

    @contextlib.contextmanager
    def power(self, steps):
        left = [steps]

        def guarded(function):
            def call(*arguments, **kwargs):
                left[0] -= 1
                if left[0] < 0:
                    raise PowerCut
                return function(*arguments, **kwargs)
            return call
        with contextlib.ExitStack() as stack:
            for owner, name in ((os, "replace"), (os, "rename"), (os, "unlink"), (os, "rmdir"), (os, "mkdir"), (os, "symlink"), (FakeSystem, "run")):
                stack.enter_context(unittest.mock.patch.object(owner, name, guarded(getattr(owner, name))))
            yield

    def started_again(self, machine, works):
        return Machine(self.temp / machine.system.folder.name, FakeSystem(machine.system.folder, works), log=lambda text: None)

    def start(self, machine):
        """The machine's own start: first the recovery, then the home, then the updater."""
        machine.recover()
        machine.system.start()
        if machine.system.running == OLD:
            self.assertEqual((machine.data / "home.sqlite3").read_text(), "the home of " + OLD)
        service.run(machine)

    def test_a_cut_anywhere_leaves_a_whole_home(self):
        for works in (True, False):
            ended, step = set(), 0
            while machine := self.cut_at(step, works):
                with self.subTest(works=works, step=step):
                    self.start(machine)
                    self.assertIn(machine.system.running, (OLD, NEW) if works else (OLD,))
                    self.assert_home(machine, machine.system.running)
                    ended.add(machine.system.running)
                shutil.rmtree(machine.system.folder)
                step += 1
            self.assertGreater(step, 40)
            self.assertEqual(ended, {OLD, NEW} if works else {OLD})

    def test_a_second_cut_during_the_recovery_does_no_harm_either(self):
        for works in (True, False):
            step = 0
            while machine := self.cut_at(step, works):
                for second in range(0, 60, 3):
                    folder = self.temp / "twice"
                    shutil.copytree(machine.system.folder, folder, symlinks=True)
                    twice = Machine(folder, FakeSystem(folder, works), log=lambda text: None)
                    cut = False
                    with self.power(second):
                        try:
                            self.start(twice)
                        except PowerCut:
                            cut = True
                    if cut:
                        twice = Machine(folder, FakeSystem(folder, works), log=lambda text: None)
                        with self.subTest(works=works, step=step, second=second):
                            self.start(twice)
                            self.assert_home(twice, twice.system.running)
                    shutil.rmtree(folder)
                    if not cut:
                        break
                shutil.rmtree(machine.system.folder)
                step += 4

    def test_a_release_that_takes_the_whole_machine_down_is_given_up_after_a_few_starts(self):
        machine = self.machine(works=False)
        with unittest.mock.patch.object(Machine, "watch", side_effect=PowerCut), self.assertRaises(PowerCut):
            self.install(machine, self.update())
        starts = 0
        while machine.system.running != OLD and starts < 10:
            starts += 1
            machine.recover()
            machine.system.start()
        self.assertEqual(starts, machine_module.TRIES + 1)
        self.assertEqual(machine.state()["result"], {"state": "went_back", "version": NEW, "previous": OLD, "code": "did_not_start"})
        self.assert_home(machine, OLD)

    def test_a_damaged_state_file_gives_the_last_good_release(self):
        machine = self.machine(works=False)
        with unittest.mock.patch.object(Machine, "watch", side_effect=PowerCut), self.assertRaises(PowerCut):
            self.install(machine, self.update())
        (machine.own / "state.json").write_text("")
        machine.recover()
        machine.system.start()
        self.assert_home(machine, OLD)


class RequestTest(HomeUpdateCase):
    def test_an_updater_that_ended_in_the_middle_is_finished_by_its_next_start(self):
        for phase in ("checking", "installing", "stopping", "back"):
            with self.subTest(phase):
                machine = self.machine(phase)
                machine.tell(phase=phase, version=NEW, previous=OLD)
                if phase == "back":
                    machine.point("current", OLD)
                machine.system.stop()
                service.run(machine)
                self.assertIsNone(machine.state().get("phase"))
                self.assertEqual(machine.state()["result"]["state"], "went_back" if phase == "back" else "interrupted")
                self.assertTrue(machine.system.running)
                self.assert_home(machine, OLD)

    def ask(self, machine, op):
        (machine.data / "update" / service.REQUEST).write_text(json.dumps({"op": op}))

    def test_the_home_asks_for_the_downloaded_file(self):
        machine = self.machine()
        shutil.copy(self.update(), machine.data / "update" / service.DOWNLOAD)
        self.ask(machine, "install_download")
        service.run(machine)
        self.assert_home(machine, NEW)
        self.assertEqual(list((machine.data / "update").iterdir()), [])

    def test_a_request_is_never_followed_through_a_link_and_nothing_else_is_taken(self):
        machine = self.machine()
        inbox = machine.data / "update"
        secret = self.temp / "secret"
        secret.write_text('{"op": "look"}')
        os.symlink(secret, inbox / service.REQUEST)
        self.assertIsNone(service.take_request(machine))
        self.assertTrue(secret.exists())
        os.mkfifo(inbox / service.REQUEST)
        self.assertIsNone(service.take_request(machine))
        for text in ('{"op": "rm"}', "[1]", "[" * 4000, "", '{"op": ["look"]}'):
            (inbox / service.REQUEST).write_text(text)
            self.assertIsNone(service.take_request(machine), text)
            self.assertFalse((inbox / service.REQUEST).exists())
        inbox.rmdir()
        os.symlink(self.temp, inbox)
        (self.temp / service.REQUEST).write_text('{"op": "look"}')
        self.assertIsNone(service.take_request(machine))

    def test_a_link_in_the_place_of_the_download_is_refused(self):
        machine = self.machine()
        os.symlink(self.update(), machine.data / "update" / service.DOWNLOAD)
        self.ask(machine, "install_download")
        service.run(machine)
        self.assertEqual(machine.state()["result"], {"state": "refused", "code": "no_file"})
        self.assert_home(machine, OLD)


class StickTest(HomeUpdateCase):
    def test_a_look_that_was_cut_short_is_not_shown_for_ever(self):
        machine = self.machine()
        machine.tell(stick={"state": "looking"})
        service.run(machine)
        self.assertNotIn("stick", machine.state())

    def test_only_sticks_that_nothing_is_mounted_from_are_looked_at(self):
        listed = {"blockdevices": [
            {"path": "/dev/sda", "tran": "usb", "children": [
                {"path": "/dev/sda1", "fstype": "vfat", "mountpoints": ["/boot/firmware"]}, {"path": "/dev/sda2", "fstype": "ext4", "mountpoints": ["/"]}]},
            {"path": "/dev/sdb", "tran": "usb", "mountpoints": [None], "children": [
                {"path": "/dev/sdb1", "fstype": "vfat", "mountpoints": [None]}, {"path": "/dev/sdb2", "fstype": "ext4", "mountpoints": [None]}]},
            {"path": "/dev/sdc", "tran": "usb", "fstype": "exfat", "mountpoints": [None]},
            {"path": "/dev/mmcblk0", "tran": None, "children": [{"path": "/dev/mmcblk0p1", "fstype": "vfat", "mountpoints": [None]}]}]}
        self.assertEqual(stick.partitions(listed), ["/dev/sdb1", "/dev/sdc"])
        self.assertEqual(stick.partitions({}), [])

    def look(self, machine, *folders):
        @contextlib.contextmanager
        def mount(part):
            if not isinstance(part, Path):
                raise OSError("not readable")
            yield part
        service.answer(machine, "look", lambda *arguments: stick.search(*arguments, parts=folders, mount=mount))
        return machine.state()["stick"]

    def test_the_newest_good_file_is_found_and_installed_after_the_stick_is_gone(self):
        machine, folder = self.machine(), self.temp / "stick"
        folder.mkdir()
        shutil.move(self.update(), folder)
        shutil.move(self.update(OLD), folder)
        (folder / "perecix-home-9.9.9-linux-arm64.update").write_bytes(b"not one")
        with unittest.mock.patch.object(stick, "import_controllers") as imported:
            self.assertEqual(self.look(machine, "/dev/broken", folder), {"state": "found", "version": NEW})
            imported.assert_called_once_with(folder, NEW)
        shutil.rmtree(folder)
        service.answer(machine, "install_stick")
        self.assert_home(machine, NEW)
        self.assertFalse((machine.own / "stick.update").exists())
        self.assertNotIn("stick", machine.state())

    def test_why_there_is_nothing_to_install_is_told(self):
        machine, folder = self.machine(), self.temp / "stick"
        folder.mkdir()
        self.assertEqual(self.look(machine)["code"], "no_stick")
        self.assertEqual(self.look(machine, "/dev/broken")["code"], "unreadable_stick")
        self.assertEqual(self.look(machine, folder)["code"], "no_file")
        shutil.move(self.update(OLD), folder)
        self.assertEqual(self.look(machine, folder)["code"], "not_newer")
        make_update(folder, NEW, Ed25519PrivateKey.generate(), ())
        self.assertEqual(self.look(machine, folder)["code"], "unknown_key")
        path = self.update()
        (folder / path.name).write_bytes(path.read_bytes()[:-5])  # pulled out while it was copied onto it
        self.assertEqual(self.look(machine, folder)["code"], "not_as_signed")
        self.assertFalse((machine.own / "stick.update").exists())


class SigningTest(HomeUpdateCase):
    def test_the_makers_tool_signs_only_what_is_committed_and_what_a_home_takes(self):
        from tests.test_release_signature import Maker, git
        maker = Maker(self.temp / "maker")
        maker.keep([self.first])
        maker.release(NEW)
        files, payload = ("VERSION", "controller/release_keys.json"), self.temp / "payload.tar.gz"

        def pack():
            unpacked = package.pack(payload, [*(("app/" + name, maker.root / name) for name in files), ("wheels/a.whl", maker.root / "VERSION")])
            (self.temp / "payload.json").write_text(json.dumps({"python": "3.13", "unpacked": unpacked}))
        pack()
        update, statement = release_signing.sign_home([self.first], payload, self.temp / "out", maker.root, files)
        self.assertEqual((update.name, statement.name), ("perecix-home-1.1.0-linux-arm64.update", "perecix-home-linux-arm64.json"))
        self.assertEqual(package.check(json.loads(statement.read_text()), trusted(self.first), OLD)["version"], NEW)
        self.assertEqual(self.install(self.machine(), update)["state"], "updated")
        with self.assertRaisesRegex(SystemExit, "does not have this key"):
            release_signing.sign_home([self.spare], payload, self.temp / "out", maker.root, files)
        (maker.root / "VERSION").write_text("1.2.0")
        with self.assertRaisesRegex(SystemExit, "commit these first"):
            release_signing.sign_home([self.first], payload, self.temp / "out", maker.root, files)
        git(maker.root, "commit", "-aqm", "1.2.0")
        with self.assertRaisesRegex(SystemExit, "not made of these files"):
            release_signing.sign_home([self.first], payload, self.temp / "out", maker.root, files)


class HomeSideTest(HomeUpdateCase):
    """server/home_update.py: what the home does itself, with an internet of the test's own."""

    def setUp(self):
        super().setUp()
        self.found = self.machine()
        self.files, self.announced, self.daily = {}, [], [True]

    def home(self, keys=None):
        def opener(address, timeout):
            if address not in self.files:
                raise OSError("no internet")
            return io.BytesIO(self.files[address])
        return home_update.HomeUpdate(self.found.data, OLD, "3.13", lambda: self.daily[0], lambda on: self.daily.__setitem__(0, on),
                                      self.announced.append, trusted(self.first) if keys is None else keys, self.found.own, opener,
                                      log=lambda text: None, ensure_controller=lambda data, version: None)

    def publish(self, path):
        with open(path, "rb") as file:
            release = package.read_head(file)
        self.files[home_update.NEWEST] = json.dumps(release).encode()
        self.files[home_update.FILE % (NEW, package.file_name(NEW))] = path.read_bytes()

    def fetched(self, home):
        home.install()
        for thread in threading.enumerate():
            if thread.name == "home-update":
                thread.join(10)

    def test_a_new_version_is_found_downloaded_and_installed_by_the_updater(self):
        home = self.home()
        self.assertEqual((home.look()["looked"], home.view()["available"]), ("no_internet", None))
        with self.assertRaisesRegex(home_update.NotNow, "nothing_new"):
            home.install()
        self.publish(self.update())
        self.assertEqual(home.look()["available"]["version"], NEW)
        self.fetched(home)
        self.assertEqual((self.announced, home.view()["phase"], home.view()["failure"]), ([NEW], "asked", None))
        with self.assertRaisesRegex(home_update.NotNow, "busy"):
            home.install()
        service.run(self.found)
        self.assertEqual(home.view()["result"]["state"], "updated")
        self.assert_home(self.found, NEW)

    def test_what_the_maker_did_not_sign_is_not_even_offered(self):
        home = self.home()
        self.publish(self.update(signer=Ed25519PrivateKey.generate()))
        self.assertEqual((home.look()["looked"], home.view()["available"]), ("unknown_key", None))
        self.publish(self.update(OLD))
        self.assertEqual((home.look()["looked"], home.view()["available"]), ("ok", None))
        self.assertEqual(self.home({}).look()["looked"], "invalid_keys")

    def test_an_endless_or_missing_file_is_given_up(self):
        home = self.home()
        self.publish(self.update())
        home.look()
        address = home_update.FILE % (NEW, package.file_name(NEW))
        self.files[address] += bytes(package.MAX_HEAD + 2 ** 20)
        self.fetched(home)
        self.assertEqual(home.view()["failure"], "not_as_signed")
        del self.files[address]
        self.fetched(home)
        self.assertEqual((home.view()["failure"], home.view()["phase"], self.announced), ("no_internet", None, []))
        self.assertEqual(list((self.found.data / "update").iterdir()), [])

    def test_the_stick_and_the_last_result_go_through_the_updater(self):
        home = self.home()
        with self.assertRaisesRegex(home_update.NotNow, "nothing_new"):
            home.install_from_stick()
        home.look_on_stick()
        self.assertEqual(service.take_request(self.found), "look")
        self.found.tell(stick={"state": "found", "version": NEW})
        shutil.copy(self.update(), self.found.own / "stick.update")
        home.install_from_stick()
        self.assertEqual(self.announced, [NEW])
        service.run(self.found)
        self.assert_home(self.found, NEW)
        home.forget()
        service.run(self.found)
        self.assertIsNone(home.view()["result"])


del HomeUpdateCase

if __name__ == "__main__":
    unittest.main()
