"""An update file on a USB stick, for a home without internet: found, checked and copied; the stick is only read.

Only FAT and exFAT sticks are looked at (what a computer writes by itself), mounted read-only where nobody else sees them,
with updates and matching controller folders at the top level.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from boot.update import package
from controller.release_signature import Refused
from controller.updater import newer

FILE = re.compile(r"perecix-home-.{1,80}\.update", re.IGNORECASE)
SYSTEMS = ("vfat", "exfat")
MOST = 20  # files looked into on one stick


def partitions(listed):
    """The partitions of the USB sticks, out of `lsblk -J`: never of a disk that anything is mounted from (the machine's
    own SSD is on USB too)."""
    found = []
    for disk in listed.get("blockdevices") or []:
        parts = [disk, *(disk.get("children") or [])]
        if disk.get("tran") == "usb" and not any(point for part in parts for point in part.get("mountpoints") or []):
            found += [part["path"] for part in parts if part.get("fstype") in SYSTEMS]
    return found


def listed():
    # NAME is asked for the tree: without it lsblk lists every partition by itself, and does not say which disk it is on.
    done = subprocess.run(["lsblk", "-J", "-o", "NAME,PATH,TRAN,FSTYPE,MOUNTPOINTS"], check=True, stdout=subprocess.PIPE, text=True, timeout=30)
    return json.loads(done.stdout)


@contextmanager
def mounted(path):
    with tempfile.TemporaryDirectory(prefix="perecix-stick-") as folder:
        subprocess.run(["mount", "-o", "ro,nosuid,nodev,noexec", path, folder], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        try:
            yield Path(folder)
        finally:
            subprocess.run(["umount", folder], check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)


def import_controllers(folder, version):
    """Import from an already mounted stick, before leaving mounted()."""
    from boot.update import offline

    offline.transfer(folder, version)


def look(folder, out, keys, installed, python):
    """The newest update on one stick that this home may take, copied to `out`; gives its version. Refused with the most
    telling reason when there is none."""
    reasons, best = [], None
    for path in sorted(item for item in folder.iterdir() if FILE.fullmatch(item.name))[:MOST]:
        try:
            with open(path, "rb") as file:
                found = package.check(package.read_head(file), keys, installed, python)
        except Refused as error:
            reasons.append(str(error))
            continue
        if best is None or newer(found["version"], best[1]["version"]):
            best = path, found
    if best is None:
        raise Refused(next((reason for reason in reasons if reason != "not_newer"), "not_newer") if reasons else "no_file")
    path, found = best
    if shutil.disk_usage(out.parent).free < path.stat().st_size + package.PIECE:
        raise Refused("no_room")
    with open(path, "rb") as source, open(out, "wb") as target:
        shutil.copyfileobj(source, target, package.PIECE)
        target.flush()
        os.fsync(target.fileno())
    with open(out, "rb") as file:  # the copy, whole: the stick may go now
        if package.check(package.read_head(file), keys, installed, python) != found:
            raise Refused("not_as_signed")
        package.take_payload(file, found, os.devnull)
    return found["version"]


def search(out, keys, installed, python, parts=None, mount=None):
    """Return the update version, or None for a controller-only import."""
    mount = mount or mounted
    out.unlink(missing_ok=True)
    pending = out.with_suffix(".partial")
    parts = partitions(listed()) if parts is None else parts
    reasons = [] if parts else ["no_stick"]
    for part in parts:
        try:
            with mount(part) as folder:
                try:
                    version = look(folder, pending, keys, installed, python)
                except Refused as error:
                    if str(error) not in ("no_file", "not_newer") or not (folder / f"perecix-controller-{installed}").exists():
                        raise
                    version = None
                try:
                    import_controllers(folder, version or installed)
                except (Refused, ValueError, OSError, subprocess.SubprocessError, RecursionError, KeyError) as error:
                    if isinstance(error, Refused) and str(error) == "no_room":
                        raise
                    raise Refused("controller_import") from error
            if version:
                pending.replace(out)
            return version
        except Refused as error:
            reasons.append(str(error))
        except (OSError, subprocess.SubprocessError):
            reasons.append("unreadable_stick")
        finally:
            pending.unlink(missing_ok=True)
    raise Refused(next((reason for reason in reasons if reason != "no_file"), "no_file"))
