"""What is on the machine's disk: its partitions, which system it is, and the parts of it that hold data. Only `settle` writes."""

import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

MIB = 1 << 20
HEAD = 4 * MIB  # where the partition table is, and what no system starts without
TABLE = 64 << 10  # a partition table without partitions is within this
MARK = b"Perecix boot drive job "
PH_FOLDER, HA_FOLDER = "var/lib/perecix-home", "supervisor/homeassistant"


def run(*command, check=True, fine=(0,)):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
                          env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"})
    if check and done.returncode not in fine:
        raise OSError("%s: %s" % (command[0], done.stderr.strip()[-300:]))
    return done.stdout


def size_of(path):
    with open(path, "rb") as disk:
        return disk.seek(0, os.SEEK_END)


def writable(path):
    """The disk, for writing the whole of it. The kernel refuses one that is in use, so never the drive's own."""
    return os.fdopen(os.open(path, os.O_RDWR | os.O_EXCL | getattr(os, "O_BINARY", 0)), "r+b")


def sync_folder(path):
    """A file's new name or its removal is on the disk only after this."""
    if os.name == "posix":
        folder = os.open(path, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def mark(job):
    """The first sector of a disk that is being written (boot/drive/writing.py)."""
    return (MARK + job.encode("ascii")).ljust(4096, b"\0")


def mark_on(path):
    """The job whose mark is on this disk, or None: it holds a whole system, or none of ours."""
    with open(path, "rb") as disk:
        head = disk.read(4096)
    return head[len(MARK):].rstrip(b"\0").decode("ascii", "replace") if head.startswith(MARK) else None


def _table(path):
    try:
        return json.loads(run("sfdisk", "-J", str(path)))["partitiontable"]
    except (OSError, ValueError):
        return None


def partitions_in(first, size):
    """The partitions of a disk of this size that will begin with this."""
    with tempfile.NamedTemporaryFile() as file:
        file.write(first)
        file.truncate(size)
        file.flush()
        return partitions(file.name)


def partitions(path):
    """[{"number", "start", "size", "label"}] in bytes; [] for a disk without a partition table."""
    table = _table(path)
    if table is None:
        return []
    unit = table.get("sectorsize", 512)
    found = [{"number": int(re.search(r"(\d+)$", item["node"])[1]), "start": item["start"] * unit, "size": item["size"] * unit,
              "label": item.get("name"), "extended": item.get("type") in ("5", "f", "85")} for item in table.get("partitions", [])]
    return sorted((item for item in found if not item.pop("extended")), key=lambda item: item["start"])


@contextmanager
def opened(path, partition, write=False):
    """A partition of a disk (or of an image file) mounted in a folder of its own; read-only without even its journal."""
    folder = Path(run("mktemp", "-d").strip())
    loop = run("losetup", "-f", "--show", *(() if write else ("-r",)), "-o", str(partition["start"]), "--sizelimit",
               str(partition["size"]), str(path)).strip()
    try:
        kind = run("blkid", "-p", "-s", "TYPE", "-o", "value", loop, check=False).strip()
        run("mount", "-o", "rw" if write else "ro,noload" if kind == "ext4" else "ro", "-o", "nodev,nosuid,noexec", loop, str(folder))
        try:
            yield folder
        finally:
            run("umount", str(folder))
    finally:
        run("losetup", "-d", loop)
        folder.rmdir()


def data_partition(parts, system):
    if system == "ha":
        return next(part for part in parts if part["label"] == "hassos-data")
    return parts[1]


def blank(path):
    """Whether there is surely nothing on a disk that could be lost. No partition table is not enough: a file system, an
    encrypted volume or a part of a RAID may take the whole disk without one."""
    if mark_on(path) is not None:
        return True
    table = _table(path)
    if table and table.get("partitions"):
        return False
    known = run("blkid", "-p", "-o", "export", str(path), fine=(0, 2))  # 2: it found nothing
    if re.search(r"^(TYPE|USAGE)=", known, re.M) or ("PTTYPE=" in known and table is None):
        return False
    with open(path, "rb") as disk:
        head = disk.read(HEAD)
    rest = head[TABLE:] if table else head
    return rest in (bytes(len(rest)), b"\xff" * len(rest))


def system_on(path):
    """{"system": "ph", "ha", "other" or "empty", "version"}: told by what is there, never by a name alone."""
    parts = partitions(path)
    if not parts:
        try:
            return {"system": "empty" if blank(path) else "other", "version": None}
        except OSError:
            return {"system": "other", "version": None}
    if any(part["label"] == "hassos-data" for part in parts):
        try:
            with opened(path, data_partition(parts, "ha")) as folder:
                version = (folder / HA_FOLDER / ".HA_VERSION").read_text().strip()[:40]
        except OSError:
            version = None  # it has not started yet, or its data is damaged: it can be backed up, and a backup put back
        return {"system": "ha", "version": version}
    if len(parts) == 2 and not parts[1]["label"]:
        try:
            with opened(path, parts[1]) as folder:
                return {"system": "ph", "version": (folder / "opt/perecix-home/app/VERSION").read_text().strip()[:40]}
        except OSError:
            pass
    return {"system": "other", "version": None}


def free_ranges(described):
    """`dumpe2fs` text -> (block size, blocks, [(first, last)] free blocks), or None when they cannot be trusted."""
    size, count = re.search(r"^Block size:\s+(\d+)", described, re.M), re.search(r"^Block count:\s+(\d+)", described, re.M)
    state, features = re.search(r"^Filesystem state:\s+(.+)", described, re.M), re.search(r"^Filesystem features:\s+(.+)", described, re.M)
    if not (size and count and state and features) or state[1].strip() != "clean" or "needs_recovery" in features[1]:
        return None  # it was not shut down properly: what its map calls free may not be
    free = []
    for line in re.findall(r"^  Free blocks: (.*)$", described, re.M):
        for first, last in re.findall(r"(\d+)(?:-(\d+))?", line):
            free.append((int(first), int(last or first)))
    return int(size[1]), int(count[1]), sorted(free)


def settle(path):
    """Finishes what a machine that lost its power left in the file systems' journals, as its own next start would. Without
    it their maps of the free space cannot be trusted, and the whole disk would have to be backed up."""
    for part in partitions(path):
        loop = run("losetup", "-f", "--show", "-o", str(part["start"]), "--sizelimit", str(part["size"]), str(path)).strip()
        try:
            if "needs_recovery" in run("dumpe2fs", "-h", loop, check=False):
                run("e2fsck", "-p", loop, check=False)  # only what is safe; one it leaves as it is gets backed up whole
        finally:
            run("losetup", "-d", loop)


def used_of(partition, free):
    """The parts of a partition that are not free: [(start, end)] in bytes on the disk."""
    block, count, ranges = free
    start, at, used = partition["start"], 0, []
    for first, last in ranges:
        if first > at:
            used.append((start + at * block, start + first * block))
        at = last + 1
    if at < count:
        used.append((start + at * block, start + count * block))
    end = start + count * block
    if end < partition["start"] + partition["size"]:  # what the file system does not reach
        used.append((end, partition["start"] + partition["size"]))
    return used


def joined(ranges, gap=MIB):
    """The ranges in order; those closer than `gap` are one (a list of a million small ones helps nobody)."""
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1] + gap:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [tuple(item) for item in merged]


def extents(path):
    """Every part of the disk that matters: the partition table, all between the partitions, and what the file systems use.
    What a file system calls free is left out; one that cannot tell is taken whole."""
    whole, parts = size_of(path), partitions(path)
    if not parts:
        return [(0, whole)]
    ranges, at = [], 0
    for part in parts:
        if part["start"] > at:
            ranges.append((at, part["start"]))
        described = ""
        loop = run("losetup", "-f", "--show", "-r", "-o", str(part["start"]), "--sizelimit", str(part["size"]), str(path)).strip()
        try:
            if run("blkid", "-p", "-s", "TYPE", "-o", "value", loop, check=False).strip() == "ext4":
                described = run("dumpe2fs", loop, check=False)
        finally:
            run("losetup", "-d", loop)
        free = free_ranges(described)
        ranges += used_of(part, free) if free else [(part["start"], part["start"] + part["size"])]
        at = max(at, part["start"] + part["size"])
    # After the last partition is nothing but the copy of a GPT, in the last megabyte.
    if at < whole:
        ranges.append((max(at, whole - MIB), whole))
    return joined(ranges)
