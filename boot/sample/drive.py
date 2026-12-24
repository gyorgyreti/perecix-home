"""The boot drive's trial on a virtual disk (python -m tools.boot_env drive), in the workshop container. One stage a call:

    to-ha    an empty disk gets PH with an invented home in it; its backup; HA in its place
    peek     whether HA, running from that disk, has taken the home over
    to-ph    the backup of that HA; PH in its place
    returns  both backups put back: bit by bit, after a power cut in the middle, and with what is new
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/src")
from boot.drive import backup, disk, switch  # noqa: E402
from boot.sample.rules import MOVE, STAY  # noqa: E402

DISK, DRIVE = "drive/disk.raw", Path("drive/stick")
PH, HA = "perecix-home.img", "haos-generic.img"
CODE = Path("drive/code")  # the trial's own; the drive shows it to its user and keeps it nowhere
START = time.monotonic()


def say(*words):
    print("%4d s " % (time.monotonic() - START), *words, flush=True)


def expect(what, good):
    say("ok  " if good else "FAIL", what)
    if not good:
        sys.exit(1)


def grown():
    """What a Raspberry Pi does at the first start: the partition fills the disk."""
    disk.run("sh", "-c", "echo ', +' | sfdisk -q -N 2 " + DISK)
    part = disk.partitions(DISK)[1]
    loop = disk.run("losetup", "-f", "--show", "-o", str(part["start"]), "--sizelimit", str(part["size"]), DISK).strip()
    subprocess.run(["e2fsck", "-fp", loop], stdout=subprocess.DEVNULL, check=False)
    disk.run("resize2fs", loop)
    disk.run("losetup", "-d", loop)


def parts_hash(ranges):
    seen = hashlib.sha256()
    with open(DISK, "rb") as file:
        for start, end in ranges:
            file.seek(start)
            while start < end:
                data = file.read(min(1 << 22, end - start))
                seen.update(data)
                start += len(data)
    return seen.hexdigest()


def to_ha():
    shutil.rmtree("drive", ignore_errors=True)
    DRIVE.mkdir(parents=True)
    with open(DISK, "wb") as file:
        file.truncate(16 << 30)
    drive = switch.Drive(DRIVE, DISK)
    expect("an empty disk is told: " + str(drive.look()["system"]), drive.look()["system"] == "empty")
    drive.change(PH, "ph")
    grown()
    part = disk.partitions(DISK)[1]
    with disk.opened(DISK, part, write=True) as folder:
        shutil.copytree("/home-sample", folder / disk.PH_FOLDER)
        os.sync()
    seen = drive.look()
    say("on the machine:", seen["system"], seen["version"], json.dumps(seen["goes"], ensure_ascii=False))
    expect("its scenes and automations are told", sorted(item["name"] for item in seen["goes"]["rules"]["moves"]) == sorted(MOVE)
           and {item["name"]: item["reason"] for item in seen["goes"]["rules"]["left"]} == STAY)
    expect("it is PH with an invented home", seen["system"] == "ph" and len(seen["goes"]["devices"]) == 4 and "sample-key" not in json.dumps(seen))
    try:
        drive.change(HA, "ha")
        expect("no switch without a backup", False)
    except switch.CannotSwitch as reason:
        expect("no switch without a backup", str(reason) == "no_backup")
    code = backup.new_code()
    CODE.write_text(code)
    name = drive.save(code)
    size = (drive.backups / name).stat().st_size
    say("the backup: %.2f GB of a 16 GB disk" % (size / 1e9))
    with open(DRIVE / "first.hash", "w") as file:
        file.write(parts_hash(disk.extents(DISK)))
    drive.change(HA, "ha")
    seen = drive.look()
    expect("HA is on the machine, and takes the home at its start", seen["system"] == "ha" and drive.state()["step"] == "done")
    disk.run("truncate", "-s", "32G", DISK)


def result():
    with disk.opened(DISK, disk.data_partition(disk.partitions(DISK), "ha")) as folder:
        file = folder / disk.HA_FOLDER / "perecix_import_result.json"
        return json.loads(file.read_text()) if file.is_file() and file.stat().st_size else None


def peek():
    try:
        found = result()
    except (OSError, ValueError):  # it is being written now
        found = None
    if not found:
        sys.exit(3)
    rules = found["rules"]
    expect("HA has its scenes and automations", sorted(item["name"] for item in rules["ready"]) == sorted(MOVE)
           and {item["name"]: item["reason"] for item in rules["missing"]} == STAY)
    say("HA took over:", [(item["name"], item["room"], item["placed"]) for item in found["ready"]], "left:", [item["name"] for item in found["missing"]])


def to_ph():
    drive, code = switch.Drive(DRIVE, DISK), CODE.read_text()
    seen = drive.look()
    say("on the machine:", seen["system"], seen["version"], json.dumps(seen["goes"], ensure_ascii=False))
    expect("the three working devices would go to PH", {item["name"] for item in seen["goes"]["devices"]} >= {"Kitchen switch", "Hue bridge", "Living room speaker"})
    expect("and its scenes and automations", {item["name"] for item in seen["goes"]["rules"]["moves"]} >= set(MOVE) and not seen["goes"]["rules"]["left"])
    name = drive.save(code)
    say("the backup: %.2f GB" % ((drive.backups / name).stat().st_size / 1e9))
    with open(DRIVE / "ha.hash", "w") as file:
        file.write(parts_hash(disk.extents(DISK)))
    drive.change(PH, "ph")
    expect("PH is on the machine", drive.look()["system"] == "ph")


def returns():
    drive, code = switch.Drive(DRIVE, DISK), CODE.read_text()
    first = next(item["file"] for item in drive.list() if item["system"] == "ph")
    ha = next(item["file"] for item in drive.list() if item["system"] == "ha")
    before = parts_hash([(0, 64 << 20)])
    for wrong, why in (((first, backup.new_code()), "a wrong code"), (("nothing.backup", code), "a missing backup")):
        try:
            drive.restore(*wrong)
            expect(why + " is refused", False)
        except (switch.CannotSwitch, backup.BadBackup):
            expect(why + " is refused, nothing was written", parts_hash([(0, 64 << 20)]) == before)

    # The power goes in the middle of a restore: the drive knows it, and finishes the next time.
    child = subprocess.Popen([sys.executable, __file__, "restore", ha])
    while drive.state()["step"] != "restoring":
        time.sleep(0.2)
    time.sleep(3)
    child.kill()
    child.wait()
    seen = drive.look()
    expect("a restore cut in the middle is told: %s, %s" % (seen["system"], seen["unfinished"]), (seen["unfinished"] or {}).get("backup") == ha)
    drive.restore(ha, code, bring=False)
    expect("then HA is back bit by bit", parts_hash(backup.about(drive.backups / ha)["extents"]) == (DRIVE / "ha.hash").read_text())
    seen = drive.look()
    expect("and works as a disk", seen["system"] == "ha" and seen["unfinished"] is None)

    drive.restore(first, code, bring=False)
    expect("PH is back bit by bit", parts_hash(backup.about(drive.backups / first)["extents"]) == (DRIVE / "first.hash").read_text())
    drive.save(code)
    drive.restore(ha, code)  # HA returns, with what is in PH now
    with disk.opened(DISK, disk.data_partition(disk.partitions(DISK), "ha")) as folder:
        plan = json.loads((folder / disk.HA_FOLDER / "perecix_import.json").read_text())
    expect("HA returns with the home of PH beside its own", plan["returning"] is True and len(plan["entries"]) == 4)
    drive.save(code)
    drive.restore(first, code)
    with disk.opened(DISK, disk.data_partition(disk.partitions(DISK), "ph")) as folder:
        left = folder / disk.PH_FOLDER / switch.CARRIED_HA
        expect("PH returns with the home of HA beside its own", left.is_file() and left.stat().st_mode & 0o777 == 0o600)
    expect("the keys are not left on the drive", not (DRIVE / "carried.json").exists())


if __name__ == "__main__":
    if sys.argv[1] == "restore":
        switch.Drive(DRIVE, DISK).restore(sys.argv[2], CODE.read_text(), bring=False)
    else:
        {"to-ha": to_ha, "peek": peek, "to-ph": to_ph, "returns": returns}[sys.argv[1]]()
