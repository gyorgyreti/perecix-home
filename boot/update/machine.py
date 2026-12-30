"""An installed Perecix Home's releases, side by side, and the change from one to the other (docs/dev/updates.md).

    /opt/perecix-home/releases/<version>/app, venv     the program of one release and its Python packages
    /opt/perecix-home/current     -> releases/<version>   what the home runs from
    /opt/perecix-home/confirmed   -> releases/<version>   the last release that proved itself; the updater runs from this
    /opt/perecix-home/app, venv   -> current/app, current/venv
    /var/lib/perecix-home         the home's data (the home may write only this)
    /var/lib/perecix-update       the updater's own: state.json (the home reads it), snapshot/ (the data before the change)

Everything here belongs to root, so the home cannot change its own program. The change is a row of steps that are on the
disk before the next one begins; `recover` runs at every start before the home does and finishes or undoes what a power
cut left. Nothing depends on the clock.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from boot.update import package
from controller import release_signature
from controller.release_signature import Refused
from controller.updater import parse_version, read_version

TRIES = 3            # starts of the machine that a new release may use up before it proves itself
LIMIT_SECONDS = 600  # the longest a new release may take to answer (a slow card, a large database)
STEADY_SECONDS = 60  # and this long it has to stay up
RESTARTS = 5         # a new release that ends this many times does not get the whole limit
STORE = "controller-packages"
KEPT = ("plugins", STORE)  # keep large downloads in place across releases
NOT_COPIED = KEPT + ("update",)  # `update`: where the home leaves the downloaded file and its requests
SPARE = 300 * 2 ** 20
UNITS = {"perecix-home.service": "current", "perecix-wifi.service": "current", "perecix-recover.service": "confirmed",
         "perecix-update.service": "confirmed", "perecix-update.path": "confirmed"}
PORT = 80


def _plain_directory(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(mode):
        raise OSError(f"Expected a plain directory: {path}")
    return True


def sync_folder(path):
    folder = os.open(path, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def write_whole(path, text, mode=0o644):
    """Whole or not at all, and on the disk when this returns."""
    path = Path(path)
    temporary = path.with_name(path.name + ".new")
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary, path)
    sync_folder(path.parent)


def link(path, target):
    """A symbolic link that points to the old place or to the new one, never to nothing."""
    path = Path(path)
    temporary = path.with_name(path.name + ".new")
    temporary.unlink(missing_ok=True)
    os.symlink(target, temporary)
    os.replace(temporary, path)
    sync_folder(path.parent)


class System:
    """What the updater asks of the machine; the tests put their own here."""

    python = "%d.%d" % sys.version_info[:2]

    def run(self, *command, **kwargs):
        return subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", **kwargs)

    def check_controllers(self, running, candidate):
        from boot.update import offline

        offline.check_installed(running, candidate)

    def stop(self):
        self.run("systemctl", "stop", "perecix-home.service")

    def start(self):
        self.run("systemctl", "daemon-reload")  # its unit is the current release's
        self.run("systemctl", "reset-failed", "perecix-home.service")
        self.run("systemctl", "start", "--no-block", "perecix-home.service")

    def restarts(self):
        return int(self.run("systemctl", "show", "-P", "NRestarts", "perecix-home.service").stdout.strip() or 0)

    def alive(self):
        """The version that serves the web page and has its controller, or None."""
        try:
            address = "http://127.0.0.1:%d" % PORT
            with urllib.request.urlopen(address + "/api/alive", timeout=10) as answer:
                said = json.loads(answer.read(4096))
            with urllib.request.urlopen(address + "/", timeout=10) as page:
                page.read(1024)
            return said.get("version") if said.get("controller") is True else None
        except (OSError, ValueError, AttributeError):
            return None

    def build(self, folder):
        """A release's own Python packages, from the update's files only: no internet."""
        app, venv = folder / "app", folder / "venv"
        self.run("python3", "-m", "venv", str(venv))
        self.run(str(venv / "bin/python"), "-m", "pip", "install", "--quiet", "--no-cache-dir", "--disable-pip-version-check",
                 "--no-index", "--only-binary", ":all:", "--find-links", str(folder / "wheels"),
                 "-r", str(app / "requirements.txt"), "-r", str(app / "requirements-controller.txt"))
        # Compiled now: the home may not write here, and would compile it again at every start.
        subprocess.run([str(venv / "bin/python"), "-m", "compileall", "-q", str(app), str(venv)], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def try_out(self, folder):
        """The new release's program and packages start at all on this machine."""
        self.run(str(folder / "venv/bin/python"), "-m", "boot.update.service", "selfcheck", cwd=folder / "app")

    def sleep(self, seconds):
        time.sleep(seconds)

    def now(self):
        return time.monotonic()


class Machine:
    def __init__(self, root="/", system=None, log=print):
        root = Path(root)
        self.opt, self.data = root / "opt/perecix-home", root / "var/lib/perecix-home"
        self.own, self.units = root / "var/lib/perecix-update", root / "etc/systemd/system"
        self.snapshot, self.aside, self.spool = self.own / "snapshot", self.own / "undone", self.own / "spool"
        self.system, self.log = system or System(), log

    # ---- what is where -------------------------------------------------------------------------------------------

    def release(self, version):
        return self.opt / "releases" / version

    def linked(self, name):
        """The version that `current` or `confirmed` points to, or None."""
        try:
            return Path(os.readlink(self.opt / name)).name
        except OSError:
            return None

    def point(self, name, version):
        if self.linked(name) != version:
            link(self.opt / name, "releases/" + version)

    def ready(self, version):
        return parse_version(version) is not None and (self.release(version) / ".ready").is_file()

    def state(self):
        try:
            value = json.loads((self.own / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    def tell(self, **changes):
        """The next state, on the disk before anything is done about it."""
        self.own.mkdir(parents=True, exist_ok=True)
        state = {**self.state(), **changes}
        write_whole(self.own / "state.json", json.dumps({key: value for key, value in state.items() if value is not None}))
        return state

    def done(self, **result):
        """Nothing is going on any more; `result` is what the home tells its admin."""
        self.tell(phase=None, version=None, previous=None, tries=None, reason=None, result=result or None)

    def keys(self, version):
        return release_signature.load_keys(self.release(version) / "app/controller" / release_signature.KEYS_FILE)

    # ---- a release beside the others -----------------------------------------------------------------------------

    def place(self, payload, version, unpacked):
        """Unpacks a payload as a release of its own; nothing runs from it yet. Also how the image gets its first one."""
        folder = self.release(version)
        if version in (self.linked("current"), self.linked("confirmed")):
            raise ValueError("%s is in use" % version)
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        package.unpack(payload, folder, unpacked)
        if read_version(folder / "app") != version:
            raise Refused("not_as_signed")
        self.system.build(folder)
        shutil.rmtree(folder / "wheels", ignore_errors=True)
        self.system.try_out(folder)
        os.sync()
        write_whole(folder / ".ready", version)

    def adopt(self, version):
        """The machine's services are this release's: links, so they go back with it."""
        for name in ("app", "venv"):
            if not (self.opt / name).is_symlink():
                link(self.opt / name, "current/" + name)
        self.point("current", version)
        self.point("confirmed", version)
        wants = self.units / "multi-user.target.wants"
        wants.mkdir(parents=True, exist_ok=True)
        for unit, which in UNITS.items():
            for path, target in ((self.units / unit, "/opt/perecix-home/%s/app/boot/image/%s" % (which, unit)),
                                 (wants / unit, "/etc/systemd/system/" + unit)):
                if not path.is_symlink() or os.readlink(path) != target:
                    link(path, target)

    # ---- the change ----------------------------------------------------------------------------------------------

    def install(self, source):
        """An update file (open for reading) into use. The home runs until the new release is complete beside it."""
        running = self.linked("confirmed")
        self.tell(phase="checking", version=None, result=None)
        try:
            version = self._prepare(source, running)
        except Refused as error:
            return self._not_installed(str(error))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self.log("the update was not installed: %s %s" % (error, getattr(error, "output", None) or ""))
            return self._not_installed("install_failed")
        finally:
            shutil.rmtree(self.spool, ignore_errors=True)
        self.change(version, running)

    def _not_installed(self, code):
        self.log("the update is refused: %s" % code)
        self.done(state="refused", code=code, version=self.state().get("version"))
        self.clean()

    def _prepare(self, source, running):
        if not parse_version(running) or self.linked("current") != running:
            raise Refused("controller_download")
        keys = self.keys(running)
        found = package.check(package.read_head(source), keys, running, self.system.python)
        version = found["version"]
        self.tell(version=version)
        self._room(found)
        shutil.rmtree(self.spool, ignore_errors=True)
        self.spool.mkdir(parents=True, mode=0o700)
        payload = self.spool / "payload.tar.gz"
        package.take_payload(source, found, payload)
        self.tell(phase="installing")
        self.place(payload, version, found["unpacked"])
        if not self.keys(version):  # no update could ever follow it
            raise Refused("invalid_keys")
        return version

    def _room(self, found):
        """The payload, what it unpacks to and its packages installed, and the copy of the data."""
        data = sum(path.lstat().st_size for entry in self._copied() for path in ([entry] if entry.is_symlink() or not entry.is_dir() else entry.rglob("*")))
        self.own.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.own).free < found["size"] + 4 * found["unpacked"] + data + SPARE:
            raise Refused("no_room")

    def _copied(self):
        return [entry for entry in sorted(self.data.iterdir()) if entry.name not in NOT_COPIED] if self.data.is_dir() else []

    def change(self, version, running):
        """The home stops, its data is copied, and it starts again from the new release."""
        previous = self.linked("current")
        try:
            if previous != running or self.linked("confirmed") != running:
                raise ValueError("Release changed")
            self.system.check_controllers(running, version)
        except (OSError, ValueError, Refused, subprocess.SubprocessError):
            return self._not_installed("controller_download")
        self.tell(phase="stopping", version=version, previous=previous, tries=0)
        self.system.stop()
        try:
            self._copy_data()
        except (OSError, subprocess.SubprocessError) as error:
            self.log("the data could not be copied: %s %s" % (error, getattr(error, "output", None) or ""))
            self.done(state="refused", code="install_failed", version=version)
            self.system.start()
            self.clean()
            return
        self.tell(phase="trying")
        self.point("current", version)
        self.system.start()
        self.watch()

    def _drop_copy(self):
        (self.snapshot / "complete").unlink(missing_ok=True)  # first: half a copy must not look like a whole one
        shutil.rmtree(self.snapshot, ignore_errors=True)

    def _copy_data(self):
        self._drop_copy()
        copy = self.snapshot / "data"
        self.snapshot.mkdir(mode=0o700)
        copy.mkdir()
        for entry in self._copied():
            self.system.run("cp", "-a", str(entry), str(copy) + "/")
        about = self.data.stat()
        os.chown(copy, about.st_uid, about.st_gid)
        os.chmod(copy, about.st_mode & 0o7777)
        os.sync()
        write_whole(self.snapshot / "complete", "")

    def watch(self):
        """The new release proves itself: it answers with its own version, and goes on doing so without a restart."""
        state = self.state()
        version, started, steady = state["version"], self.system.now(), None
        before = seen = self.system.restarts()
        while True:
            restarts = self.system.restarts()
            if restarts != seen:
                seen, steady = restarts, None
            if self.system.alive() == version:
                steady = self.system.now() if steady is None else steady
                if self.system.now() - steady >= STEADY_SECONDS:
                    return self.confirm()
            else:
                steady = None
                if seen - before >= RESTARTS:
                    return self.go_back("crashed")
                if self.system.now() - started >= LIMIT_SECONDS:
                    return self.go_back("no_answer")
            if self.system.now() - started >= 2 * LIMIT_SECONDS:  # it comes and goes
                return self.go_back("no_answer")
            self.system.sleep(3)

    def confirm(self):
        state = self.state()
        version, previous = state["version"], state.get("previous")
        self.log("%s works: it stays" % version)
        self.adopt(version)
        failed = [item for item in state.get("failed") or [] if item != version]
        self.tell(failed=failed or None)
        self.done(state="updated", version=version, previous=previous)
        self.clean()

    def go_back(self, reason, start=True):
        """The release before it, with the data from before it. Every step may be done again after a power cut."""
        state = self.tell(phase="back", reason=reason)
        version, previous = state.get("version"), state.get("previous") or self.linked("confirmed")
        self.log("%s did not work (%s): back to %s" % (version, reason, previous))
        if start:
            self.system.stop()
        self._put_data_back()
        self.point("current", previous)
        self.tell(failed=sorted({*(state.get("failed") or []), *([version] if version else [])}) or None)
        self.done(state="went_back", version=version, previous=previous, code=reason)
        if start:
            self.system.start()
        self.clean()

    def _put_data_back(self):
        copy = self.snapshot / "data"
        if (self.snapshot / "complete").is_file() and copy.is_dir():
            if _plain_directory(self.data):
                self._clear_aside()
                os.rename(self.data, self.aside)
            sync_folder(self.own)
            sync_folder(self.data.parent)
            os.rename(copy, self.data)
        if (self.snapshot / "complete").is_file():
            sync_folder(self.data.parent)
            sync_folder(self.snapshot)
        # A restart may find either rename already complete. Never descend into the store.
        if _plain_directory(self.aside):
            if not _plain_directory(self.data):
                raise OSError("Missing restored data directory")
            source, target = self.aside / STORE, self.data / STORE
            exists = _plain_directory(target)
            if _plain_directory(source):
                if exists:
                    raise FileExistsError(f"Keeping {source}: target already exists at {target}")
                os.rename(source, target)
            sync_folder(self.data)
            sync_folder(self.aside)
        for name in KEPT:
            if name == STORE:
                continue
            if (self.aside / name).is_dir() and not (self.data / name).exists():
                os.rename(self.aside / name, self.data / name)
        if self.data.is_dir():
            sync_folder(self.data)

    def resume(self):
        """The updater itself was cut short while the machine went on: what it left is finished, and the home runs."""
        state = self.state()
        phase = state.get("phase")
        if phase == "trying":
            self.watch()
        elif phase == "back":
            self.go_back(state.get("reason") or "did_not_start")
        elif phase:
            self.recover()
            self.system.start()

    # ---- after a power cut ---------------------------------------------------------------------------------------

    def recover(self):
        """At every start of the machine, before the home."""
        state = self.state()
        phase, version = state.get("phase"), state.get("version")
        confirmed = self.linked("confirmed")
        if phase == "trying" and self.ready(version) and confirmed != version:
            if state.get("tries", 0) >= TRIES:
                self.go_back("did_not_start", start=False)
            else:
                self.tell(tries=state.get("tries", 0) + 1)
                self.point("current", version)
            return
        if phase == "trying" and confirmed == version:
            self.confirm()
        elif phase in ("back", "trying"):
            self.go_back(state.get("reason") or "did_not_start", start=False)
        elif phase:
            self.log("the power went out during an update: nothing changed")
            self.done(state="interrupted", version=version)
        elif self.linked("current") != confirmed and confirmed and self.ready(confirmed):
            self.go_back("did_not_start", start=False)  # the state was lost, the releases were not
        self.clean()

    def _clear_aside(self):
        if _plain_directory(self.aside):
            if _plain_directory(self.aside / STORE):
                raise OSError(f"Preserving unrestored {STORE} in {self.aside}")
            shutil.rmtree(self.aside, ignore_errors=True)

    def clean(self):
        """Only what is in use stays, and the release before it."""
        if self.state().get("phase"):
            return
        self._drop_copy()
        self._clear_aside()
        shutil.rmtree(self.spool, ignore_errors=True)
        kept = {self.linked("current"), self.linked("confirmed"), (self.state().get("result") or {}).get("previous")}
        releases = self.opt / "releases"
        for folder in releases.iterdir() if releases.is_dir() else []:
            if folder.name not in kept:
                shutil.rmtree(folder, ignore_errors=True)
