"""Try a Triones controller from the command line:
    python -m drivers.triones scan
    python -m drivers.triones status  <address>
    python -m drivers.triones on      <address>
    python -m drivers.triones off     <address>
    python -m drivers.triones color   <address> ff8800      (or a name: red, green, blue, warm, ...)
    python -m drivers.triones white   <address> 200         (warm white channel 0-255, if the strip has one)
    python -m drivers.triones mode    <address> 37 [speed]  (built-in effect 37-56 = 0x25-0x38)
<address> is the Bluetooth address (on macOS a UUID, as `scan` prints it).
"""

import argparse
import asyncio
import sys

from drivers.triones.connection import Controller, TrionesError, scan
from drivers.triones.protocol import parse_color


def _describe(state):
    if state is None:
        return "no state answer (this variant may not report it)"
    red, green, blue = state["rgb"]
    return "%s · colour #%02x%02x%02x · white %d · mode 0x%02x speed %d" % (
        "ON" if state["on"] else "OFF", red, green, blue, state["white"], state["mode"], state["speed"])


async def _main(args):
    if args.command == "scan":
        found = await scan(args.seconds)
        if not found:
            print("No Triones controller heard in %d s (is Bluetooth on, and the HappyLighting app closed?)" % args.seconds)
        for item in found:
            print("%-40s %-20s %s dBm" % (item["address"], item["name"], item["rssi"]))
        return
    async with Controller(args.address) as led:
        print("connected (writes %s%s)" % (led.write_uuid[4:8].upper(),
                                            ", state on %s" % led.notify_uuid[4:8].upper() if led.notify_uuid else ""))
        if args.command == "on":
            await led.power(True)
        elif args.command == "off":
            await led.power(False)
        elif args.command == "color":
            await led.color(*parse_color(args.value))
        elif args.command == "white":
            await led.white(int(args.value))
        elif args.command == "mode":
            await led.mode(int(args.value), args.speed)
        await asyncio.sleep(0.3)
        print(_describe(await led.status()))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m drivers.triones", description="Try a Triones Bluetooth LED controller.")
    sub = parser.add_subparsers(dest="command", required=True)
    scan_parser = sub.add_parser("scan", help="list the controllers in range")
    scan_parser.add_argument("--seconds", type=int, default=8)
    for name in ("status", "on", "off"):
        sub.add_parser(name).add_argument("address")
    for name in ("color", "white"):
        command = sub.add_parser(name)
        command.add_argument("address")
        command.add_argument("value")
    mode_parser = sub.add_parser("mode")
    mode_parser.add_argument("address")
    mode_parser.add_argument("value")
    mode_parser.add_argument("speed", nargs="?", type=int, default=10)
    args = parser.parse_args(argv)
    try:
        asyncio.run(_main(args))
    except TrionesError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    except ValueError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
