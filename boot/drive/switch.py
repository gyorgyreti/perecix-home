"""The machine's system changed for the other one: a backup first, then the new system with what can be carried into it.

Nothing on the machine changes before the backup is made and read back. From then on the drive's journal says how far it
got, so after a power cut it goes on from there, or puts the old system back (docs/dev/boot.md).
"""

import json
import lzma
import os
import shutil
import tempfile
import time
from pathlib import Path

from boot.drive import backup, disk
from boot.migration import to_ha
from server import ha_import

NAMES = {"ph": "Perecix Home", "ha": "Home Assistant"}
CARRIED_HA = "ha-home.json"  # what a Perecix Home finds beside its own data (server/ha_import.py)
SPARE = 64 << 20
STEP = 4 << 20


class CannotSwitch(ValueError):
    """Why not, before anything has changed: no_system, same_system, no_space, too_small, no_backup or unfinished."""


# ---- what goes over ----------------------------------------------------------------------------------------------------

def carried(path, system):
    """What the system on this disk can give the other one: ("ha"'s registries or the plan of a move into HA)."""
    parts = disk.partitions(path)
    with disk.opened(path, disk.data_partition(parts, system)) as folder:
        if system == "ha":
            found = {}
            for name in ha_import.REGISTRIES:
                file = folder / disk.HA_FOLDER / ".storage" / name
                if file.is_file() and file.stat().st_size <= ha_import.MAX_REGISTRY:
                    found[name] = json.loads(file.read_text(encoding="utf-8")).get("data")
            return found if all(isinstance(found.get(name), dict) for name in ha_import.REGISTRIES[1:]) else None
        source = folder / disk.PH_FOLDER
        if not (source / "perecix-home.sqlite3").is_file():
            return None  # it has never started
        with tempfile.TemporaryDirectory() as copy:  # a database is opened with its journal, and this disk is only read
            for file in source.iterdir():
                if file.is_file() and (file.suffix in (".json", "") or ".sqlite3" in file.name):
                    shutil.copyfile(file, Path(copy) / file.name)
            for file in source.rglob("*.sqlite3*"):
                target = Path(copy) / file.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, target)
            return to_ha.plan(to_ha.read_home(Path(copy) / "config.json"))


def told(system, content):
    """The list for the user, without a key: {"rooms", "devices": [{"name", "room"}], "left": [{"name", "reason"}]}."""
    if content is None:
        return {"rooms": [], "devices": [], "left": []}
    if system == "ha":
        home = ha_import.home_of(content)
        return {"rooms": home["rooms"], "devices": [{"name": item["name"], "room": item["room"]} for item in home["devices"] if "way" in item],
                "left": [{"name": item["name"], "reason": item["reason"]} for item in home["devices"] if "reason" in item]}
    return {"rooms": content["rooms"], "left": [{"name": item["name"], "reason": item["reason"]} for item in content["left_out"]],
            "devices": [{"name": item["name"], "room": item["room"]} for entry in content["entries"] for item in entry["devices"]]}


def put(path, system, content, returning=False):
    """Gives a system just written, or put back, what the other one knew. It takes it in at its next start."""
    if content is None:
        return
    with disk.opened(path, disk.data_partition(disk.partitions(path), system), write=True) as folder:
        if system == "ha":
            to_ha.write(content, _folder(folder, disk.HA_FOLDER), returning=returning)
            return
        target = _folder(folder, disk.PH_FOLDER)
        owner = next(line.split(":") for line in (folder / "etc/passwd").read_text().splitlines() if line.startswith("perecix:"))
        file = target / CARRIED_HA
        file.unlink(missing_ok=True)
        with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
            json.dump(content, out)
        for item in (target, file):
            os.chown(item, int(owner[2]), int(owner[3]))


def _folder(root, name):
    """A folder inside a mounted disk; a link in it must not lead out to the drive's own files."""
    path = root / name
    path.mkdir(parents=True, exist_ok=True)
    if not path.resolve().is_relative_to(root.resolve()):
        raise OSError("a folder of the disk leads out of it")
    return path


# ---- writing a system --------------------------------------------------------------------------------------------------

def write_image(image, path, progress=lambda done, whole: None):
    """An image (.img or .img.xz) onto the disk, then read back. What an earlier system left at the disk's ends goes."""
    whole = disk.size_of(path)

    def pieces():
        with (lzma.open(image) if str(image).endswith(".xz") else open(image, "rb")) as source:
            while piece := source.read(STEP):
                yield piece

    size = 0
    with open(path, "r+b") as target:
        target.write(bytes(STEP))  # until the end it is no system at all, never half of one
        target.seek(max(0, whole - disk.MIB))
        target.write(bytes(min(disk.MIB, whole)))  # the copy of an old GPT
        first = None
        for piece in pieces():
            if size + len(piece) > whole:
                raise CannotSwitch("too_small")
            if first is None:
                first = piece
            else:
                target.seek(size)
                target.write(piece)
            size += len(piece)
            progress(size, None)
        target.flush()
        os.fsync(target.fileno())
        target.seek(0)
        target.write(first)
        target.flush()
        os.fsync(target.fileno())
        if hasattr(os, "posix_fadvise"):
            os.posix_fadvise(target.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    done = 0
    with open(path, "rb") as written:
        for piece in pieces():
            if written.read(len(piece)) != piece:
                raise OSError("the disk does not hold what was written to it")
            done += len(piece)
            progress(size + done, size * 2)


# ---- the switch --------------------------------------------------------------------------------------------------------

class Drive:
    """The boot drive's own folder: the backups, the images and the journal."""

    def __init__(self, folder, machine_disk):
        self.folder, self.disk = Path(folder), str(machine_disk)
        self.backups, self.journal = self.folder / "backups", self.folder / "journal.json"
        self.backups.mkdir(parents=True, exist_ok=True)

    def state(self):
        try:
            return json.loads(self.journal.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"step": "none"}

    def note(self, step, **more):
        temporary = self.journal.with_name("journal.new")
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump({**self.state(), **more, "step": step, "at": int(time.time())}, file)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(self.journal)

    def list(self):
        found = []
        for path in sorted(self.backups.glob("*.backup")):
            try:
                header = backup.about(path)
            except (OSError, backup.BadBackup):
                continue
            found.append({"file": path.name, "system": header.get("system"), "version": header.get("version"), "made": header.get("made"),
                          "disk_size": header.get("disk_size")})
        return sorted(found, key=lambda item: item["made"] or 0, reverse=True)

    def look(self):
        """What the user sees first: the system on the machine, what would go over, and the ways from here."""
        here = disk.system_on(self.disk)
        size, state = disk.size_of(self.disk), self.state()
        content = carried(self.disk, here["system"]) if here["system"] in NAMES else None
        return {**here, "disk_size": size, "goes": told(here["system"], content), "backups": self.list(),
                "unfinished": state.get("backup") if state["step"] in ("writing", "restoring") else None}

    def save(self, code, progress=lambda done, whole: None):
        """The backup of the machine's system, read back from the drive. Returns its file's name."""
        here = disk.system_on(self.disk)
        if here["system"] not in NAMES:
            raise CannotSwitch("no_system")
        if self.state()["step"] in ("writing", "restoring"):
            raise CannotSwitch("unfinished")
        disk.settle(self.disk)
        parts = disk.extents(self.disk)
        whole = sum(end - start for start, end in parts)
        if shutil.disk_usage(self.backups).free < whole + SPARE:
            raise CannotSwitch("no_space")
        path = self.backups / ("%s-%s.backup" % (here["system"], time.strftime("%Y%m%d-%H%M%S")))
        seen = backup.make(self.disk, parts, path, code, {**here, "disk_size": disk.size_of(self.disk)}, lambda done, _: progress(done, whole * 2))
        try:
            backup.check(path, code, seen, lambda done, _: progress(whole + done, whole * 2))
        except backup.BadBackup:
            path.unlink()  # a backup that does not read back is worse than none
            raise
        self.note("saved", backup=path.name)
        return path.name

    def change(self, image, system, progress=lambda done, whole: None):
        """The other system onto the machine. Its backup has to be there; from an empty disk nothing is asked."""
        here, state = disk.system_on(self.disk), self.state()
        again = state["step"] == "writing" and state.get("to") == system
        content = None
        if again:
            carried_file = self.folder / "carried.json"
            content = json.loads(carried_file.read_text(encoding="utf-8")) if carried_file.exists() else None
        elif here["system"] in NAMES:
            if here["system"] == system:
                raise CannotSwitch("same_system")
            if state["step"] != "saved" or not (self.backups / state["backup"]).exists():
                raise CannotSwitch("no_backup")
            content = carried(self.disk, here["system"])
            self._keep(content)
        elif here["system"] == "other":
            raise CannotSwitch("no_system")
        self.note("writing", to=system)
        write_image(image, self.disk, progress)
        put(self.disk, system, content)
        self._done()

    def restore(self, name, code, bring=True, progress=lambda done, whole: None):
        """A backup's system back as it was left. `bring`: with what is new in the one that is on the machine now."""
        path = self.backups / Path(str(name)).name
        if not path.is_file():
            raise CannotSwitch("no_backup")
        header, here, state = backup.about(path), disk.system_on(self.disk), self.state()
        if disk.size_of(self.disk) < header["disk_size"]:
            raise CannotSwitch("too_small")
        content = None
        if state["step"] == "restoring":
            carried_file = self.folder / "carried.json"
            content = json.loads(carried_file.read_text(encoding="utf-8")) if bring and carried_file.exists() else None
        elif bring and here["system"] in NAMES and here["system"] != header["system"]:
            content = carried(self.disk, here["system"])


        def ready():  # the code is good and the backup is whole: only from here on does anything change
            if state["step"] != "restoring":
                self._keep(content)
            self.note("restoring", backup=path.name)

        backup.restore(path, code, self.disk, disk.size_of(self.disk), progress, ready)
        put(self.disk, header["system"], content, returning=True)
        self._done()

    def _keep(self, content):
        """What goes over, for a start after a power cut: the disk it was read from is being written."""
        path = self.folder / "carried.json"
        path.unlink(missing_ok=True)
        if content is not None:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
                json.dump(content, file)
                file.flush()
                os.fsync(file.fileno())

    def _done(self):
        self.note("done")
        (self.folder / "carried.json").unlink(missing_ok=True)  # it holds the devices' keys
