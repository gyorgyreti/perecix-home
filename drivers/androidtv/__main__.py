"""Try Android TVs from the command line (read only, nothing is switched):
    python -m drivers.androidtv find [seconds]      the TVs on this network (mDNS)
    python -m drivers.androidtv status <ip>         what Cast tells: standby, app in front, volume
"""

import argparse
import json
import sys

from drivers.androidtv.connection import cast_status, find


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m drivers.androidtv", description="Try Android TVs (read only).")
    sub = parser.add_subparsers(dest="command", required=True)
    find_parser = sub.add_parser("find")
    find_parser.add_argument("seconds", nargs="?", type=int, default=3)
    sub.add_parser("status").add_argument("ip")
    args = parser.parse_args(argv)
    if args.command == "find":
        tvs = find(args.seconds)
        if not tvs:
            print("no Android TV answered in %d s" % args.seconds)
        for tv in tvs:
            print("%-34s %-15s %-24s %s" % (tv["address"], tv["ip"], tv["name"], tv["model"] or ""))
        return 0
    status = cast_status(args.ip)
    print(json.dumps(status, indent=2, ensure_ascii=False) if status else "Cast did not answer")
    return 0 if status else 1


if __name__ == "__main__":
    sys.exit(main())
