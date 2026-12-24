"""The boot drive's work on small virtual disks (boot/drive): files, with real partitions and file systems in them. It needs
Linux and root, so it runs in the workshop: python -m tools.boot_env disks. The real systems: python -m tools.boot_env drive."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from boot.drive import backup, disk, server, switch, writing  # noqa: E402

READY = sys.platform == "linux" and os.geteuid() == 0 and all(shutil.which(name) for name in ("losetup", "sfdisk", "mkfs.ext4", "blkid"))
VERSION = "opt/perecix-home/app/VERSION"
CONTENT = {"config_entries": {"entries": []}}


def shell(command):
    return subprocess.run(["sh", "-euc", command], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout


@unittest.skipUnless(READY, "needs Linux, root and the partition tools: python -m tools.boot_env disks")
class DisksTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        kept = os.getcwd()
        self.addCleanup(os.chdir, kept)
        os.chdir(temp.name)
        self.code = backup.new_code()

    def data(self, path, files):
        for name, text in files.items():
            (Path("tree") / name).parent.mkdir(parents=True, exist_ok=True)
            (Path("tree") / name).write_text(text)
        shell("rm -f part; mkfs.ext4 -q -d tree part 32M; dd if=part of=%s bs=1M seek=24 conv=notrunc status=none; rm -r tree" % path)

    def ph(self, path, size=80, **files):
        shell("rm -f %s; truncate -s %dM %s; printf '8M,16M,c\\n24M,32M,L\\n' | sfdisk -q %s" % (path, size, path, path))
        self.data(path, {VERSION: "9.9.9\n", "etc/passwd": "perecix:x:999:999::/:/x\n", **files})

    def ha(self, path, size=80):
        shell("rm -f %s; truncate -s %dM %s; printf 'label: gpt\\nstart=1MiB,size=16MiB,name=hassos-boot\\nstart=24MiB,size=32MiB,name=hassos-data\\n'"
              " | sfdisk -q %s" % (path, size, path, path))
        self.data(path, {"supervisor/x": ""})

    def desk(self, path):
        desk = server.Desk("stick", lambda: [{"path": path, "size": os.path.getsize(path), "model": ""}], model="", log=lambda text: None)
        (Path("stick") / "images").mkdir(parents=True, exist_ok=True)
        return desk

    def ended(self, desk, **message):
        desk.do(message)
        for _ in range(600):
            if not desk.job["running"]:
                return desk.job
            time.sleep(0.05)
        self.fail("the job did not end")

    def cut_in(self, drive, *arguments, **more):
        """A job that loses its power in the middle of the writing."""
        def no_power(path, written, progress):
            raise KeyboardInterrupt
        with unittest.mock.patch.object(writing, "_read_back", no_power), self.assertRaises(KeyboardInterrupt):
            getattr(drive, "restore" if len(arguments) == 2 and "backup" in arguments[0] else "change")(*arguments, **more)

    def test_only_a_disk_with_surely_nothing_on_it_is_empty(self):
        for name, make in (("zeros", ":"), ("erased flash", "tr '\\0' '\\377' < /dev/zero | head -c 80M > d"), ("a table alone", "echo 'label: gpt' | sfdisk -q d")):
            shell("rm -f d; truncate -s 80M d; " + make)
            self.assertEqual((name, disk.system_on("d")["system"]), (name, "empty"))
        for name, make in (("a file system", "mkfs.ext4 -q d"), ("swap", "mkswap d"), ("unknown", "head -c 1M /dev/urandom | dd of=d conv=notrunc status=none"),
                           ("a table whose list is broken", "printf 'label: gpt\\nsize=9MiB\\n' | sfdisk -q d; dd if=/dev/urandom of=d bs=512 seek=2 count=1 conv=notrunc status=none;"
                            " dd if=/dev/zero of=d bs=1M seek=79 count=1 conv=notrunc status=none")):
            shell("rm -f d; truncate -s 80M d; " + make)
            self.assertEqual((name, disk.system_on("d")["system"]), (name, "other"))

    def test_a_disk_in_use_is_not_written(self):
        shell("truncate -s 80M d; printf '8M,,L\\n' | sfdisk -q d")
        loop = shell("losetup -f --show -P d").strip()
        self.addCleanup(shell, "umount m; losetup -d " + loop)
        part = loop + "p1"
        if not os.path.exists(part):  # a container's /dev does not get it by itself
            shell("mknod %s b $(tr : ' ' < /sys/class/block/%s/dev)" % (part, os.path.basename(part)))
        shell("mkfs.ext4 -q %s; mkdir m; mount %s m" % (part, part))
        before = Path("d").read_bytes()
        with self.assertRaises(OSError):
            writing.write(loop, [(0, b"x" * 4096)], 4096, "a" * 32)
        self.assertEqual(Path("d").read_bytes(), before)

    def test_a_switch_on_a_block_device_gives_what_goes_over_and_the_backup_puts_it_back(self):
        self.ph("d")
        self.ha("ha.img", 70)
        before = Path("d").read_bytes()
        loop = shell("losetup -f --show d").strip()
        self.addCleanup(shell, "losetup -d " + loop)
        drive = switch.Drive("stick", loop)
        with unittest.mock.patch.object(switch, "carried", lambda path, system: {"rooms": ["Kitchen"], "entries": [], "left_out": []}):
            name = drive.save(self.code)
            drive.change("ha.img", "ha")
        self.assertIsNone(drive.not_given)
        with disk.opened(loop, disk.data_partition(disk.partitions(loop), "ha")) as folder:
            self.assertEqual(json.loads((folder / disk.HA_FOLDER / "perecix_import.json").read_text())["rooms"], ["Kitchen"])
        self.assertEqual((drive.state()["step"], drive.kept.exists(), drive.cut()), ("done", False, None))
        drive.restore(name, self.code, bring=False)
        after = Path("d").read_bytes()
        for start, end in backup.about(drive.backups / name)["extents"]:
            self.assertEqual(after[start:end], before[start:end])

    def test_a_job_cut_in_one_home_does_not_skip_the_backup_in_the_next(self):
        self.ph("first")
        self.ph("second")
        self.ha("ha.img", 70)
        drive = switch.Drive("stick", "first")
        drive.save(self.code)
        self.cut_in(drive, "ha.img", "ha")
        self.assertEqual((disk.system_on("first")["system"], drive.look()["unfinished"]["to"]), ("empty", "ha"))
        desk = self.desk("second")
        shutil.copy("ha.img", "stick/images/ha.img")
        self.assertIsNone(desk.state()["machine"]["unfinished"])
        self.assertIsNone(self.ended(desk, action="switch", system="ha", code=self.code, found="ph")["error"])
        self.assertEqual((disk.system_on("second")["system"], len(list(Path("stick/backups").glob("*.backup")))), ("ha", 2))

    def test_what_was_cut_goes_on_with_what_goes_over(self):
        self.ph("d")
        self.ha("ha.img", 70)
        drive = switch.Drive("stick", "d")
        with unittest.mock.patch.object(switch, "carried", lambda path, system: {"rooms": ["Kitchen"], "entries": [], "left_out": []}):
            drive.save(self.code)
            self.cut_in(drive, "ha.img", "ha")
        drive.change("ha.img", "ha")
        with disk.opened("d", disk.data_partition(disk.partitions("d"), "ha")) as folder:
            self.assertTrue((folder / disk.HA_FOLDER / "perecix_import.json").is_file())

        self.ph("e")
        back = switch.Drive("stick", "e")
        name = back.save(self.code)
        self.cut_in(back, name, self.code)
        self.assertEqual((disk.system_on("e")["system"], back.look()["unfinished"]["backup"]), ("empty", name))
        back.restore(name, self.code)
        self.assertEqual((disk.system_on("e")["system"], back.cut()), ("ph", None))

    def test_an_image_that_does_not_fit_changes_nothing(self):
        self.ph("d")
        self.ha("ha.img", 200)
        drive = switch.Drive("stick", "d")
        drive.save(self.code)
        before = Path("d").read_bytes()
        with self.assertRaisesRegex(switch.CannotSwitch, "too_small"):
            drive.change("ha.img", "ha")
        self.assertEqual(Path("d").read_bytes(), before)

    def test_a_damaged_system_can_still_be_backed_up_and_put_back(self):
        config = {"database_file": "perecix-home.sqlite3", "edge_ids": ["e"], "central_edge_id": "e"}
        self.ph("d", **{"var/lib/perecix-home/perecix-home.sqlite3": "junk" * 999, "var/lib/perecix-home/config.json": json.dumps(config)})
        desk = self.desk("d")
        self.assertEqual(desk.state()["machine"]["system"], "ph")
        self.assertIsNone(self.ended(desk, action="save", code=self.code, found="ph")["error"])
        name = desk.state()["machine"]["backups"][0]["file"]
        self.ha("d")
        shell("dd if=/dev/zero of=d bs=1M seek=24 count=1 conv=notrunc status=none")
        desk = self.desk("d")
        self.assertEqual(desk.state()["machine"]["system"], "ha")
        self.assertIsNone(self.ended(desk, action="restore", file=name, code=self.code, bring=False, found="ha")["error"])
        self.assertEqual(disk.system_on("d")["system"], "ph")

    def test_a_link_on_the_disk_does_not_lead_to_the_drives_own_files(self):
        Path("own").mkdir()
        self.ha("d")
        part = disk.data_partition(disk.partitions("d"), "ha")
        with disk.opened("d", part, write=True) as folder:
            (folder / disk.HA_FOLDER).mkdir(parents=True)
            (folder / disk.HA_FOLDER / "custom_components").symlink_to(Path("own").resolve())
        with self.assertRaises(OSError):
            switch.put("d", part, "ha", CONTENT, returning=True)
        self.assertEqual(list(Path("own").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
