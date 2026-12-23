"""Copies of the relays' traffic counts outside the relay, so a lost relay folder or machine costs one copy's
age (at most an hour when run hourly), not the whole month.

    python usage_backup.py --target D:/backup/usage            # one copy of every relay-data/*/usage.json
    python usage_backup.py --target D:/backup/usage --every 3600   # the same, hourly, until stopped
    python usage_backup.py --target D:/backup/usage --restore relay-a   # back into the relay's file (relay stopped!)

Separate from the relay on purpose: the relay keeps counting and saving as before, and nothing here can break it.
In production the copies belong on another machine. Best if that machine fetches them itself (scp from the
relay, then this script with --source there), so whoever breaks the relay cannot delete its copies too.

- A copy is made only of a readable file (a damaged one would push out the good copies).
- The newest --keep copies are kept per relay (24 by default: a day, hourly).
- A restore never lowers a count: per device and hour the larger of the relay's file and the newest good copy
  stays. The relay overwrites its file from memory every 10 s, so restore only while it is stopped.
"""

import argparse
import json
import sys
import time
from pathlib import Path

from relay import _write_private

STAMP = "%Y%m%dT%H%M%S"


def readable(path):
    """The counts in the file, or None when it is missing or damaged."""
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def backup(sources, target, keep=24, now=None):
    """One copy of each readable source into target/<relay>/; returns the copies written."""
    written = []
    stamp = time.strftime(STAMP, time.gmtime(now or time.time()))
    for source in sources:
        source = Path(source)
        if readable(source) is None:
            print("WARNING: %s is missing or unreadable, not copied" % source, file=sys.stderr, flush=True)
            continue
        folder = Path(target) / source.parent.name
        copy = folder / ("usage-%s.json" % stamp)
        _write_private(copy, source.read_bytes())
        written.append(copy)
        for old in sorted(folder.glob("usage-*.json"))[:-keep]:
            old.unlink()
    return written


def newest_good(folder):
    for copy in sorted(Path(folder).glob("usage-*.json"), reverse=True):
        value = readable(copy)
        if value is not None:
            return copy, value
    return None, None


def merge(first, second):
    """account -> {hour: [down, up, connections]}: the larger of the two, number by number."""
    merged = {account: dict(hours) for account, hours in first.items()}
    for account, hours in second.items():
        mine = merged.setdefault(account, {})
        for hour, value in hours.items():
            mine[hour] = [max(a, b) for a, b in zip(mine.get(hour, [0, 0, 0]), value)]
    return merged


def restore(relay_folder, target):
    """The newest good copy merged back into relay_folder/usage.json; returns the copy used (or None)."""
    relay_folder = Path(relay_folder)
    copy, saved = newest_good(Path(target) / relay_folder.name)
    if copy is None:
        return None
    path = relay_folder / "usage.json"
    current = readable(path) or readable(relay_folder / "usage.json.bak") or {}
    _write_private(path, json.dumps(merge(current, saved), separators=(",", ":")).encode("utf-8"),
                   keep=relay_folder / "usage.json.bak")
    return copy


def main():
    parser = argparse.ArgumentParser(description="Copies of the relays' traffic counts outside the relay.")
    parser.add_argument("--source", nargs="*", help="usage.json files (default: relay-data/*/usage.json)")
    parser.add_argument("--target", required=True, help="the folder of the copies (another machine in production)")
    parser.add_argument("--keep", type=int, default=24, help="copies kept per relay")
    parser.add_argument("--every", type=int, help="repeat every this many seconds")
    parser.add_argument("--restore", metavar="RELAY", help="merge the newest copy back (the relay must be stopped)")
    parser.add_argument("--data", default="relay-data", help="the relays' folder (for the default source and restore)")
    args = parser.parse_args()
    if args.restore:
        copy = restore(Path(args.data) / args.restore, args.target)
        print("restored from %s" % copy if copy else "no good copy for %s" % args.restore)
        return 0 if copy else 1
    while True:
        sources = args.source or sorted(Path(args.data).glob("*/usage.json"))
        for copy in backup(sources, args.target, args.keep):
            print("[%s] copied %s" % (time.strftime("%H:%M:%S"), copy), flush=True)
        if not args.every:
            return 0
        time.sleep(args.every)


if __name__ == "__main__":
    sys.exit(main())
