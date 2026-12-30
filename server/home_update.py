"""An installed home's own update as its web page sees it (docs/dev/updates.md): looks for a new version on the internet,
downloads it, and asks the machine's updater (boot/update, which runs as root) to install it. The home cannot write its
own program: whatever it hands over, the updater checks the maker's signature again.

Without internet nothing here fails: the same file can come on a USB stick, which the updater reads.
"""

import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

from boot.update import package
from controller import release_signature
from controller.release_signature import Refused

RELEASES = "https://github.com/gyorgyreti/perecix-home/releases"
NEWEST = RELEASES + "/latest/download/perecix-home-%s.json" % package.MACHINE
FILE = RELEASES + "/download/v%s/%s"
FIRST_LOOK_SECONDS, LOOK_SECONDS = 300, 24 * 3600
UPDATER = Path("/var/lib/perecix-update")
BUSY = ("checking", "installing", "stopping", "trying", "back")


class NotNow(Exception):
    """Why something cannot be done; its text is the code the UI explains."""


def write_whole(path, text):
    temporary = path.with_name(path.name + ".new")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


class HomeUpdate:
    def __init__(self, folder, version, python, load, save, announce=lambda version: None, keys=None, updater=UPDATER,
                 opener=urllib.request.urlopen, log=print, *, ensure_controller):
        """`load()`/`save(bool)`: whether it looks by itself every day; `announce(version)`: everybody's page shows that
        an update runs (None: it does not any more)."""
        self.inbox, self.version, self.python = Path(folder) / "update", version, python
        self.load, self.save, self.announce, self.updater, self.opener, self.log = load, save, announce, Path(updater), opener, log
        self.ensure_controller = ensure_controller
        self.keys = release_signature.load_keys() if keys is None else keys
        self.lock = threading.Lock()
        self.available = None    # (the signed statement's contents) of a newer version
        self.looked = None       # None: not yet; "ok"; or why it failed
        self.download = None     # {"version", "progress"} while it comes
        self.failure = None      # why the last download was not installed
        self.announced = False
        self.wake = threading.Event()

    # ---- what the page shows -------------------------------------------------------------------------------------

    def _state(self):
        try:
            value = json.loads((self.updater / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    def waiting(self):
        return (self.inbox / "request.json").exists()

    def trying(self):
        """The running version has not proved itself yet."""
        return self._state().get("phase") in ("trying", "back")

    def view(self):
        state, daily = self._state(), self.load()
        with self.lock:
            return {"version": self.version, "signed": bool(self.keys), "daily": daily,
                    "available": self.available and {"version": self.available["version"], "size": self.available["size"]},
                    "failed_before": bool(self.available and self.available["version"] in (state.get("failed") or [])),
                    "looked": self.looked, "download": self.download, "failure": self.failure,
                    "phase": state.get("phase") or ("asked" if self.waiting() else None), "to": state.get("version"),
                    "stick": state.get("stick"), "result": state.get("result")}

    # ---- the internet --------------------------------------------------------------------------------------------

    def look(self):
        """Asks for the newest version; only the maker's signed word counts. Gives the view."""
        found, said = None, "ok"
        try:
            with self.opener(NEWEST, timeout=20) as answer:
                release = json.loads(answer.read(package.MAX_HEAD))
            found = package.check(release, self.keys, self.version, self.python)
        except Refused as error:
            said = "ok" if str(error) == "not_newer" else str(error)
        except (OSError, ValueError, RecursionError):
            said = "no_internet"
        with self.lock:
            self.looked = said
            if said == "ok":
                self.available = found
        return self.view()

    def install(self):
        """Downloads the version that was found and hands it over, in the background."""
        with self.lock:
            if self.download or self._busy():
                raise NotNow("busy")
            if not self.available:
                raise NotNow("nothing_new")
            found = self.available
            self.download, self.failure = {"version": found["version"], "progress": 0}, None
        threading.Thread(target=self._fetch, args=(found,), daemon=True, name="home-update").start()

    def _fetch(self, found):
        part = self.inbox / "download.part"
        ready = self.inbox / "download.update"
        try:
            self.inbox.mkdir(exist_ok=True)
            ready.unlink(missing_ok=True)
            address = FILE % (found["version"], package.file_name(found["version"]))
            limit, done = found["size"] + package.MAX_HEAD + 64, 0
            with self.opener(address, timeout=60) as answer, open(part, "wb") as out:
                while piece := answer.read(package.PIECE):
                    done += len(piece)
                    if done > limit:
                        raise Refused("not_as_signed")
                    out.write(piece)
                    with self.lock:
                        self.download = {"version": found["version"], "progress": min(99, done * 100 // found["size"])}
            # Keep the download private until rollback and candidate are both usable.
            for version in (self.version, found["version"]):
                try:
                    self.ensure_controller(self.inbox.parent, version)
                except Exception as error:
                    # Redirect errors may contain temporary credentials.
                    if getattr(error, "errno", None) == 28:
                        raise Refused("no_room") from None
                    raise Refused("controller_download") from None
            os.replace(part, ready)
            self._ask("install_download", found["version"])
        except (Refused, OSError, ValueError) as error:
            self.log("the update to %s was not downloaded: %s" % (found["version"], error))
            with self.lock:
                self.failure = str(error) if isinstance(error, Refused) else "no_room" if getattr(error, "errno", None) == 28 else "no_internet"
            for path in (part, ready):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    self.log("could not remove " + path.name)
        finally:
            with self.lock:
                self.download = None

    # ---- the updater ---------------------------------------------------------------------------------------------

    def _busy(self):
        return self._state().get("phase") in BUSY or self.waiting()

    def _ask(self, op, version=None):
        self.inbox.mkdir(exist_ok=True)
        if version:  # on the disk before the updater copies the data: the next start knows that it is an update's result
            self.announced = True
            self.announce(version)
        write_whole(self.inbox / "request.json", json.dumps({"op": op}))

    def look_on_stick(self):
        self._free()
        self._ask("look")

    def install_from_stick(self):
        self._free()
        stick = self._state().get("stick") or {}
        if stick.get("state") != "found":
            raise NotNow("nothing_new")
        self._ask("install_stick", stick["version"])

    def forget(self):
        """The admin has read how the last one ended."""
        with self.lock:
            self.failure = None
        if not self._busy():
            self._ask("forget")

    def _free(self):
        if self.download or self._busy():
            raise NotNow("busy")

    def set_daily(self, on):
        self.save(bool(on))
        self.wake.set()

    def follow(self):
        """In the background: looks once a day, and takes the "updating" banner back when the updater did not do it."""
        left, idle = FIRST_LOOK_SECONDS, 0
        while True:
            self.wake.wait(5)
            self.wake.clear()
            left -= 5
            idle = 0 if self._busy() else idle + 1
            if self.announced and idle >= 2:  # not between a request that was taken and the first word about it
                self.announced, idle = False, 0
                self.announce(None)
            if left <= 0:
                left = LOOK_SECONDS
                if self.keys and self.load():
                    self.look()
