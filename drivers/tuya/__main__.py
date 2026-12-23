"""Try Tuya devices from the command line:
    python -m drivers.tuya listen [seconds]                 the devices announcing themselves on this network
    python -m drivers.tuya status <id> <ip> [version]       its data points (asks for the local key, not echoed)
    python -m drivers.tuya watch <id> <ip> [version]        its data points every second, each change on a line:
                                                            use the device's own app meanwhile to see which DP is what
Nothing is switched from here.
"""

import argparse
import getpass
import json
import sys
import time

from drivers.tuya.connection import Discovery, Plug, TuyaError


def listen(seconds):
    heard = {}
    discovery = Discovery(lambda address, ip, version, product: heard.setdefault(address, (ip, version, product)))
    if not discovery.start():
        print("cannot listen on UDP 6666/6667 (another program, or the firewall)")
        return 1
    time.sleep(seconds)
    if not heard:
        print("no Tuya device heard in %d s" % seconds)
    for address, (ip, version, product) in sorted(heard.items()):
        print("%-24s %-15s v%-4s product %s" % (address, ip, version or "?", product or "?"))
    return 0


def status(address, ip, version):
    key = getpass.getpass("local key (not shown): ")
    try:
        print(json.dumps(Plug(address, ip, key, version).dps(), indent=2))
    except TuyaError as error:
        print("error: %s" % error.reason, file=sys.stderr)
        return 1
    return 0


def watch(address, ip, version):
    key = getpass.getpass("local key (not shown): ")
    plug, last = Plug(address, ip, key, version), None
    print("watching (Ctrl+C stops); now use the device's own app, one function at a time")
    try:
        while True:
            try:
                dps = plug.dps()
            except TuyaError as error:
                print(time.strftime("%H:%M:%S"), "error:", error.reason)
                time.sleep(2)
                continue
            if last is None:
                print(time.strftime("%H:%M:%S"), "all:", json.dumps(dps, ensure_ascii=False))
            else:
                changed = {dp: value for dp, value in dps.items() if last.get(dp) != value}
                if changed:
                    print(time.strftime("%H:%M:%S"), "changed:", json.dumps(changed, ensure_ascii=False))
            last = dps
            time.sleep(1)
    except KeyboardInterrupt:
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m drivers.tuya", description="Try Tuya devices (read only).")
    sub = parser.add_subparsers(dest="command", required=True)
    listen_parser = sub.add_parser("listen")
    listen_parser.add_argument("seconds", nargs="?", type=int, default=12)
    status_parser = sub.add_parser("status")
    status_parser.add_argument("address")
    status_parser.add_argument("ip")
    status_parser.add_argument("version", nargs="?", default="3.3")
    watch_parser = sub.add_parser("watch")
    watch_parser.add_argument("address")
    watch_parser.add_argument("ip")
    watch_parser.add_argument("version", nargs="?", default="3.3")
    args = parser.parse_args(argv)
    if args.command == "listen":
        return listen(args.seconds)
    if args.command == "watch":
        return watch(args.address, args.ip, args.version)
    return status(args.address, args.ip, args.version)


if __name__ == "__main__":
    sys.exit(main())
