"""A new Perecix Home's way onto the home Wi-Fi without a cable (perecix-wifi.service, before the home itself starts).

    python -m boot.wifi.setup /var/lib/perecix-home

It opens the machine's own Wi-Fi only while the home has no account, no cable is in and no Wi-Fi was given, for 15 minutes
at most. Only the home's Wi-Fi can be set on it: the home itself, and so its first account, is not there yet. When it ends,
whatever came of it, the home starts. To open it again: the power out and in.

The boot drive uses it too, with --again: it goes from home to home, so a Wi-Fi it was given may be another home's.
"""

import argparse
import json
import secrets
import socket
import sqlite3
import time
from pathlib import Path

from boot.wifi.radio import Radio
from boot.wifi.server import SetupPage

OPEN_SECONDS = 15 * 60
KNOWN_SECONDS = 60  # a Wi-Fi given earlier is joined within this
CABLE_SECONDS = 10  # a cable's link takes a few seconds after the start


def has_account(folder):
    """Whether somebody has set the home up; an unreadable database is somebody's too."""
    path = Path(folder) / "perecix-home.sqlite3"
    if not path.exists():
        return False
    try:
        db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        try:
            return db.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0
        finally:
            db.close()
    except sqlite3.OperationalError as error:
        return "no such table" not in str(error)
    except sqlite3.DatabaseError:
        return True


def address_of(folder):
    try:
        config = json.loads((Path(folder) / "config.json").read_text(encoding="utf-8"))
        return "http://%s.local" % config["home_machine"]["hostname"]
    except (OSError, ValueError, KeyError, TypeError):
        return "http://%s.local" % socket.gethostname()


def run(folder, radio, page=SetupPage, seconds=OPEN_SECONDS, now=time.monotonic, sleep=time.sleep, log=print, again=False):
    """Why it ended: account, cable, configured, no_wifi, joined or time."""
    if has_account(folder):
        return "account"
    for _ in range(CABLE_SECONDS):
        if radio.wired():
            return "cable"
        sleep(1)
    if radio.interface is None:
        return "no_wifi"
    if radio.configured():
        for _ in range(KNOWN_SECONDS if again else 0):
            if radio.connected():
                return "configured"
            sleep(1)
        if not again:
            return "configured"
    radio.switch_on()
    name = "Perecix-" + secrets.token_hex(2).upper()
    until, error, tried = now() + seconds, None, None
    while now() < until:
        networks = radio.scan(name)  # one radio cannot look around while its own network is open
        shown = None
        try:
            radio.open(name)
        except OSError as problem:
            log(str(problem))
            radio.close()
            return "not_opened"  # the home starts, and a cable still works
        try:
            shown = page(networks, radio.countries(), address_of(folder), error, tried)
            log("the setup Wi-Fi is open: " + name)
            while not shown.chosen.is_set() and now() < until and not radio.wired():
                shown.chosen.wait(1)
            if shown.chosen.is_set():
                sleep(2)  # its answer gets to the phone before the network goes
        finally:
            if shown:
                shown.close()
            radio.close()
        if not shown.chosen.is_set():
            return "cable" if radio.wired() else "time"
        tried, error = shown.choice["ssid"], radio.join(**shown.choice)
        if error is None:
            return "joined"
        log("the home Wi-Fi was not joined: " + error)
    return "time"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("--interface")
    parser.add_argument("--seconds", type=int, default=OPEN_SECONDS)
    parser.add_argument("--again", action="store_true", help="open also when a Wi-Fi given earlier is not here")
    args = parser.parse_args()
    print("Wi-Fi setup: " + run(args.folder, Radio(args.interface), seconds=args.seconds, again=args.again), flush=True)


if __name__ == "__main__":
    main()
