"""The machine's system changed for the other one: a backup first, then the new system with what can be carried into it.

Nothing on the machine changes before the backup is made and read back, and the new system's image is read through. A power
cut leaves a disk with the job's mark on it (boot/drive/writing.py), from which nothing starts: the drive's journal says
what the job was, so it can be done again, or the old system put back (docs/dev/boot.md).
"""

import json
import lzma
import os
import secrets
import shutil
import tempfile
import time
from itertools import count
from pathlib import Path

from boot.drive import backup, disk, writing
from boot.migration import to_ha
from server import ha_import

NAMES = {"ph": "Perecix Home", "ha": "Home Assistant"}
CARRIED_HA = "ha-home.json"  # what a Perecix Home finds beside its own data (server/ha_import.py)
HA_WRITTEN = ("custom_components/perecix_import", "configuration.yaml", "automations.yaml", "scenes.yaml", "scripts.yaml")  # by to_ha.write
SPARE = 64 << 20
STEP = 4 << 20


class CannotSwitch(ValueError):
    """Why not, before anything has changed: no_system, same_system, no_space, too_small, no_backup or no_image."""


# ---- what goes over ----------------------------------------------------------------------------------------------------

def carried(path, system):
    """What the system on this disk can give the other one: ("ha"'s registries or the plan of a move into HA)."""
    parts = disk.partitions(path)
    with disk.opened(path, disk.data_partition(parts, system)) as folder:
        if system == "ha":
            found = {}
            for place in (".storage", ""):
                for name in ha_import.place_of(place):
                    file = folder / disk.HA_FOLDER / place / name
                    if _inside(folder, file) and file.is_file() and file.stat().st_size <= ha_import.MAX_REGISTRY:
                        found[name] = ha_import.kept(name, file.read_bytes())
            return found if all(isinstance(found.get(name), dict) for name in ha_import.REGISTRIES[1:]) else None
        source = folder / disk.PH_FOLDER
        if not (source / "perecix-home.sqlite3").is_file():
            return None  # it has never started
        with tempfile.TemporaryDirectory() as copy:  # a database is opened with its journal, and this disk is only read
            for file in source.iterdir():
                if file.is_file() and not file.is_symlink() and (file.suffix in (".json", "") or ".sqlite3" in file.name):
                    shutil.copyfile(file, Path(copy) / file.name)
            for file in (found for found in source.rglob("*.sqlite3*") if found.is_file() and not found.is_symlink()):
                target = Path(copy) / file.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, target)
            return to_ha.plan(to_ha.read_home(Path(copy) / "config.json"))


def told(system, content):
    """The list for the user, without a key: {"rooms", "devices": [{"name", "room"}], "left": [{"name", "reason"}], "rules": {"moves",
    "left"}}."""
    if content is None:
        return {"rooms": [], "devices": [], "left": [], "rules": {"moves": [], "left": []}}
    if system == "ha":
        home = ha_import.home_of(content)
        return {"rooms": home["rooms"], "rules": ha_import.outlook(home), "devices": [{"name": item["name"], "room": item["room"]} for item in home["devices"] if "way" in item],
                "left": [{"name": item["name"], "reason": item["reason"]} for item in home["devices"] if "reason" in item]}
    rules = content["rules"]
    return {"rooms": content["rooms"], "rules": {"left": rules["left"], "moves": [
        {"kind": kind, "name": item["name"]} for kind in ("scene", "automation") for item in rules[kind + "s"]]}, "left": [{"name": item["name"], "reason": item["reason"]} for item in content["left_out"]],
            "devices": [{"name": item["name"], "room": item["room"]} for entry in content["entries"] for item in entry["devices"]]}


def put(path, partition, system, content, returning=False):
    """Gives a system just written, or put back, what the other one knew. It takes it in at its next start."""
    with disk.opened(path, partition, write=True) as folder:
        if system == "ha":
            target = _folder(folder, disk.HA_FOLDER)
            if not all(_inside(folder, target / name) for name in HA_WRITTEN):
                raise OSError("a link in Home Assistant's configuration leads out of the disk")
            to_ha.write(content, target, returning=returning)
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
    if not _inside(root, path):
        raise OSError("a folder of the disk leads out of it")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _inside(root, path):
    return path.resolve().is_relative_to(root.resolve())


# ---- writing a system --------------------------------------------------------------------------------------------------

def _pieces(image):
    with (lzma.open(image) if str(image).endswith(".xz") else open(image, "rb")) as source:
        at = 0
        while piece := source.read(STEP):
            yield at, piece
            at += len(piece)


def image_size(image, progress=lambda done, whole: None):
    """How long the system in the image is. A packed one is read through for it, which finds a damaged one out too."""
    if not str(image).endswith(".xz"):
        return os.path.getsize(image)
    size = 0
    for _, piece in _pieces(image):
        size += len(piece)
        progress(size, None)
    return size


# ---- the switch --------------------------------------------------------------------------------------------------------

class Drive:
    """The boot drive's own folder (the backups, the images and the journal), and the machine's disk."""

    def __init__(self, folder, machine_disk):
        self.folder, self.disk = Path(folder), str(machine_disk)
        self.backups, self.journal, self.kept = self.folder / "backups", self.folder / "journal.json", self.folder / "carried.json"
        self.backups.mkdir(parents=True, exist_ok=True)
        self.not_given = None  # why what goes over did not get into the new system

    def state(self):
        try:
            return json.loads(self.journal.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"step": "none"}

    def cut(self):
        """The job that was cut short on this very disk, or None. The journal may be about another machine's."""
        state = self.state()
        return state if state["step"] in ("writing", "restoring") and state.get("job") and disk.mark_on(self.disk) == state["job"] else None

    def note(self, step, **more):
        temporary = self.journal.with_name("journal.new")
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump({**more, "step": step, "at": int(time.time())}, file)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(self.journal)
        disk.sync_folder(self.folder)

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
        here, cut = disk.system_on(self.disk), self.cut()
        return {**here, "disk_size": disk.size_of(self.disk), "goes": told(here["system"], self._carried(here["system"])), "backups": self.list(),
                "unfinished": {"to": cut.get("to"), "backup": cut.get("backup")} if cut else None}

    def _carried(self, system):
        """Nothing goes over from a system whose data cannot be read; it can still be backed up and changed."""
        try:
            return carried(self.disk, system) if system in NAMES else None
        except Exception as problem:  # whatever is wrong with its files
            print("what is on the machine could not be read: %s: %s" % (type(problem).__name__, problem), flush=True)
            return None

    def tidy(self):
        """What a power cut left on the drive: half a backup, and the devices' keys when no job needs them."""
        for path in self.backups.glob("*.part"):
            path.unlink()
        if self.state()["step"] not in ("writing", "restoring"):
            self._keep(None)

    def save(self, code, progress=lambda done, whole: None):
        """The backup of the machine's system, read back from the drive. Returns its file's name."""
        here = disk.system_on(self.disk)
        if here["system"] not in NAMES:
            raise CannotSwitch("no_system")
        self.tidy()
        disk.settle(self.disk)
        parts = disk.extents(self.disk)
        whole = sum(end - start for start, end in parts)
        if shutil.disk_usage(self.backups).free < whole + SPARE:
            raise CannotSwitch("no_space")
        path = self._free_name("%s-%s" % (here["system"], time.strftime("%Y%m%d-%H%M%S")))
        seen = backup.make(self.disk, parts, path, code, {**here, "disk_size": disk.size_of(self.disk)}, lambda done, _: progress(done, whole * 2))
        try:
            backup.check(path, code, seen, lambda done, _: progress(whole + done, whole * 2))
        except backup.BadBackup:
            path.unlink()  # a backup that does not read back is worse than none
            raise
        self.note("saved", backup=path.name)
        self._keep(None)
        return path.name

    def _free_name(self, name):
        """A Raspberry Pi has no clock of its own, so the same time may come again: an earlier backup is never written over."""
        names = (name if number == 1 else "%s-%d" % (name, number) for number in count(1))
        return next(path for path in (self.backups / (name + ".backup") for name in names) if not path.exists())

    def change(self, image, system, progress=lambda done, whole: None):
        """The other system onto the machine. Its backup has to be there; from an empty disk nothing is asked."""
        here, state, cut = disk.system_on(self.disk), self.state(), self.cut()
        content, saved = None, cut.get("backup") if cut else None
        if here["system"] in NAMES:
            if here["system"] == system:
                raise CannotSwitch("same_system")
            if state["step"] != "saved" or not (self.backups / state["backup"]).exists():
                raise CannotSwitch("no_backup")
            content, saved = self._carried(here["system"]), state["backup"]
        elif here["system"] == "other":
            raise CannotSwitch("no_system")
        elif cut and cut.get("to") == system:
            content = self._kept()
        total = image_size(image, progress)
        if total > disk.size_of(self.disk):
            raise CannotSwitch("too_small")
        job = self._begin("writing", content, to=system, backup=saved)
        writing.write(self.disk, _pieces(image), total, job, self._giver(system, content), progress)
        self._done()

    def restore(self, name, code, bring=True, progress=lambda done, whole: None):
        """A backup's system back as it was left. `bring`: with what is new in the one that is on the machine now. One that
        was cut short goes on as it was begun."""
        path = self.backups / Path(str(name)).name
        if not path.is_file():
            raise CannotSwitch("no_backup")
        header, here, cut = backup.about(path), disk.system_on(self.disk), self.cut()
        if disk.size_of(self.disk) < header["disk_size"]:
            raise CannotSwitch("too_small")
        content = None
        if cut and cut["step"] == "restoring" and cut.get("backup") == path.name:
            content = self._kept()
        elif bring and here["system"] in NAMES and here["system"] != header["system"]:
            content = self._carried(here["system"])
        job = secrets.token_hex(16)
        # The code is good and the backup is whole when `ready` is called: only from there on does anything change.
        backup.restore(path, code, self.disk, disk.size_of(self.disk), job, progress,
                       lambda: self._begin("restoring", content, job, backup=path.name), self._giver(header["system"], content, returning=True))
        self._done()

    def _begin(self, step, content, job=None, **more):
        job = job or secrets.token_hex(16)
        self._keep(content)
        self.note(step, job=job, **more)
        return job

    def _giver(self, system, content, returning=False):
        def give(first):
            if content is None:
                return
            try:
                partition = disk.data_partition(disk.partitions_in(first, disk.size_of(self.disk)), system)
                if partition["start"] < len(first):
                    raise OSError("the data is in the system's beginning")
                put(self.disk, partition, system, content, returning)
            except Exception as problem:  # a machine with a system and without the devices is better than one with none
                self.not_given = "%s: %s" % (type(problem).__name__, problem)
        return give

    def _keep(self, content):
        """What goes over, for a start after a power cut: the disk it was read from is being written."""
        self.kept.unlink(missing_ok=True)
        if content is not None:
            with os.fdopen(os.open(self.kept, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
                json.dump(content, file)
                file.flush()
                os.fsync(file.fileno())
        disk.sync_folder(self.folder)

    def _kept(self):
        try:
            return json.loads(self.kept.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _done(self):
        self.note("done")
        self._keep(None)  # it holds the devices' keys
