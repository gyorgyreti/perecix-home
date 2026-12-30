"""Transport from stick.mounted to the confirmed central's unprivileged importer."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from controller import release_signature as sig
from server import controller_companion as companion
from server import controller_store as store

OPT = Path("/opt/perecix-home")
DATA = Path("/var/lib/perecix-home")
ENTRY = (
    "import os, sys; sys.path.insert(0, os.getcwd()); "
    "from boot.update.offline import receive; receive(*sys.argv[1:])"
)


def account():
    import grp
    import pwd

    uid = pwd.getpwnam("perecix").pw_uid
    gid = grp.getgrnam("perecix").gr_gid
    companion.require(uid > 0 and gid > 0)
    return uid, gid


def receive(stage, version):
    if (os.geteuid(), os.getegid()) != account():
        raise PermissionError
    companion.require_version(version)
    folder = Path(stage) / f"perecix-controller-{version}"
    companion.plain(folder, True)
    required = sum(companion.plain(folder / name).st_size for name in store.LIMITS)
    if shutil.disk_usage(DATA).free < required + companion.BLOCK:
        raise sig.Refused("no_room")
    store.import_offline(stage, version=version, data_dir=DATA)


def trusted(path, directory=False):
    for parent in (*reversed(path.parents), path):
        info = companion.plain(parent, parent != path or directory)
        companion.require(info.st_uid == 0 and not info.st_mode & 0o022)


def confirmed():
    trusted(OPT, True)
    link = OPT / "confirmed"
    target = os.readlink(link)
    version = Path(target).name
    companion.require_version(version)
    companion.require(link.lstat().st_uid == 0 and target == "releases/" + version)
    release = OPT / target
    trusted(release / ".ready")
    app = release / "app"
    trusted(app / "boot/update/offline.py")
    trusted(app / "controller" / sig.KEYS_FILE)
    python = release / "venv/bin/python"
    trusted(python.parent, True)
    # A standard venv links to the system Python. Invoke via the venv path.
    resolved = python.resolve(strict=True)
    companion.require(resolved == python or (
        resolved.parent == Path("/usr/bin") and re.fullmatch(r"python3(?:\.[0-9]+)?", resolved.name)
    ))
    trusted(resolved)
    companion.require(os.access(python, os.X_OK))
    return app, python


def stage_package(folder, stage, version, keys):
    name = f"perecix-controller-{version}"
    companion.plain(folder, True)
    source = folder / name
    # FAT may resolve a differently cased alias.
    with os.scandir(folder) as entries:
        companion.require(any(entry.name == name for entry in entries))
    companion.plain(source, True)
    missing = set(store.LIMITS)
    with os.scandir(source) as entries:
        for entry in entries:
            companion.require(entry.name in missing)
            missing.remove(entry.name)
    companion.require(not missing)
    target = stage / name
    target.mkdir(mode=0o700)
    manifest = sig.STATEMENT_FILE
    store.copy_checked(source / manifest, target / manifest, store.LIMITS[manifest])
    release = json.loads((target / manifest).read_text(encoding="utf-8"))
    statement = sig.verify(release, keys, version)
    companion.require(set(statement["runtimes"]) == set(companion.RUNTIMES))
    pins = companion.download_pins(statement)
    if shutil.disk_usage(stage).free < sum(pin["size"] for pin in pins.values()) + companion.BLOCK:
        raise sig.Refused("no_room")
    for filename in (companion.APP, *companion.RUNTIMES.values()):
        store.copy_checked(source / filename, target / filename, store.LIMITS[filename], pin=pins[filename])
    for filename in store.LIMITS:
        (target / filename).chmod(0o444)
    target.chmod(0o555)


CHECK = (
    "import os, sys; sys.path.insert(0, os.getcwd()); "
    "from boot.update.offline import verify_installed; verify_installed(*sys.argv[1:])"
)


def verify_installed(running, candidate):
    """Only this unprivileged process opens the controller store."""
    if (os.geteuid(), os.getegid()) != account():
        raise PermissionError
    for version in (running, candidate):
        companion.require_version(version)
        companion.require(version != "0.0.0")
    keys = sig.load_keys(OPT / "releases" / running / "app/controller" / sig.KEYS_FILE)
    proposed = sig.load_keys(OPT / "releases" / candidate / "app/controller" / sig.KEYS_FILE)
    companion.require(keys and proposed)
    store.lookup(DATA, keys, running)
    store.lookup(DATA, keys, candidate)
    if proposed != keys:
        store.lookup(DATA, proposed, candidate)


def check_installed(running, candidate):
    from controller.updater import newer, read_version

    if os.geteuid() != 0:
        raise PermissionError
    companion.require_version(running)
    companion.require_version(candidate)
    companion.require(running != "0.0.0" and newer(candidate, running))
    app, python = confirmed()
    companion.require(app == OPT / "releases" / running / "app")
    trusted(app / "VERSION")
    companion.require(read_version(app) == running)
    current = OPT / "current"
    companion.require(current.lstat().st_uid == 0 and os.readlink(current) == "releases/" + running)
    release = OPT / "releases" / candidate
    trusted(release / ".ready")
    trusted(release / "app/controller" / sig.KEYS_FILE)
    run_as_service(app, python, account(), CHECK, running, candidate)


def run_as_service(app, python, identity, entry, *args):
    uid, gid = identity
    subprocess.run(
        [str(python), "-I", "-B", "-c", entry, *args],
        cwd=app, env={}, user=uid, group=gid, extra_groups=(), umask=0o077,
        stdin=subprocess.DEVNULL, check=True, timeout=600, shell=False,
    )


def transfer(folder, version):
    """Call inside the updater's private, read-only mount context. Errors propagate."""
    if os.geteuid() != 0:
        raise PermissionError
    companion.require_version(version)
    companion.require(version != "0.0.0")
    app, python = confirmed()
    uid, gid = account()
    keys = sig.load_keys(app / "controller" / sig.KEYS_FILE)
    companion.require(keys)
    # The update unit's PrivateTmp isolates this directory from other services.
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="perecix-import-") as tmp:
        stage = Path(tmp)
        stage_package(folder, stage, version, keys)
        stage.chmod(0o711)
        try:
            run_as_service(app, python, (uid, gid), ENTRY, tmp, version)
        finally:
            stage.chmod(0o700)
