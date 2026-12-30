"""The updater of an installed Perecix Home, as root (docs/dev/updates.md).

    python -m boot.update.service recover      at every start, before the home: finishes or undoes a cut update
    python -m boot.update.service run          watches a new release, then does what the home asked for
    python -m boot.update.service place <payload> <version> <unpacked bytes>    the image's first release
    python -m boot.update.service selfcheck    does this release start at all on this machine?

It runs from the last release that proved itself, never from the one being tried, and has no internet. The home asks
through one small file in its own folder; nothing in it is trusted but the choice between the few things below.
"""

import importlib
import json
import os
import stat
import subprocess
import sys
from contextlib import contextmanager

from boot.update import stick
from boot.update.machine import Machine
from controller import release_signature
from controller.release_signature import Refused

REQUEST, DOWNLOAD = "request.json", "download.update"
OPS = ("look", "install_stick", "install_download", "forget")
NEEDED = ("av", "cryptography", "hassil", "tinytuya", "unicode_rbnf", "websockets", "yaml", "sqlite3", "ssl")


@contextmanager
def _inbox(machine):
    """The home's folder for us. The home may put anything in the place of its files, so no link is ever followed."""
    folder = os.open(machine.data / "update", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield folder
    finally:
        os.close(folder)


def _open(folder, name):
    file = os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder), "rb")
    if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
        file.close()
        raise OSError("not a file")
    return file


def _remove(folder, name):
    try:
        os.unlink(name, dir_fd=folder)
    except FileNotFoundError:
        pass


def take_request(machine):
    """What the home asked for, once; None when nothing, or nothing that we do."""
    try:
        with _inbox(machine) as folder:
            try:
                with _open(folder, REQUEST) as file:
                    asked = json.loads(file.read(4096))
            finally:
                _remove(folder, REQUEST)
    except (OSError, ValueError, RecursionError):
        return None
    op = asked.get("op") if isinstance(asked, dict) else None
    return op if op in OPS else None


def answer(machine, op, search=stick.search):
    found = machine.own / "stick.update"
    if op == "forget":  # the admin has read the last result
        machine.tell(result=None, stick=None)
    elif op == "look":
        machine.tell(stick={"state": "looking"}, result=None)
        found.unlink(missing_ok=True)
        running = machine.linked("confirmed")
        try:
            if not running or running != machine.linked("current"):
                raise Refused("controller_import")
            version = search(found, machine.keys(running), running, machine.system.python)
            machine.tell(stick={"state": "found" if version else "controllers", "version": version or running})
        except (Refused, OSError, ValueError, subprocess.SubprocessError) as error:
            found.unlink(missing_ok=True)
            machine.tell(stick={"state": "none", "code": str(error) if isinstance(error, Refused) else "unreadable_stick"})
    elif op == "install_stick":
        if found.is_file():
            with open(found, "rb") as file:
                found.unlink()  # open still; gone by itself afterwards
                machine.tell(stick=None)
                machine.install(file)
    elif op == "install_download":
        try:
            with _inbox(machine) as folder:
                with _open(folder, DOWNLOAD) as file:
                    _remove(folder, DOWNLOAD)
                    machine.install(file)
        except OSError:
            machine.done(state="refused", code="no_file")


def run(machine):
    machine.resume()
    if (machine.state().get("stick") or {}).get("state") == "looking":  # it was cut short: the page may ask again
        machine.tell(stick=None)
    while op := take_request(machine):
        answer(machine, op)


def selfcheck():
    for name in (*NEEDED, "boot.update.machine", "boot.wifi.setup", "controller.node", "server.accounts", "tools.home_machine"):
        importlib.import_module(name)
    if release_signature.load_keys() is None:
        raise SystemExit("the list of keys is damaged")


def main(arguments):
    command, *rest = arguments or [""]
    machine = Machine()
    if command == "recover":
        machine.recover()
    elif command == "run":
        run(machine)
    elif command == "place" and len(rest) == 3:
        machine.place(rest[0], rest[1], int(rest[2]))
        machine.adopt(rest[1])
    elif command == "selfcheck":
        selfcheck()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
