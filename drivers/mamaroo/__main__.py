"""Trying a mamaRoo from the command line (read-only unless you ask it to change something):

    python -m drivers.mamaroo find                       the swings in range (nothing is sent)
    python -m drivers.mamaroo status <address>           its state (nothing is sent)
    python -m drivers.mamaroo set <address> <property> <value>   e.g. set <address> volume 2 (only when asked;
                                                          only with no baby in the swing)

For a step-by-step trial of every command, see devtool/python/mamaroo_probe.py --try.
"""

import asyncio
import json
import sys

from drivers._core.address import Address
from drivers._core.errors import DriverError
from drivers.mamaroo import connection
from drivers.mamaroo.driver import MamarooDriver


def main(args):
    if not args:
        print(__doc__)
        return 2
    try:
        if args[0] == "find":
            swings = asyncio.run(connection.scan(8))
            print(json.dumps([{key: item[key] for key in ("address", "name", "rssi")} for item in swings], indent=2)
                  if swings else "no mamaRoo in range")
            return 0
        if args[0] in ("status", "set") and len(args) >= 2:
            driver = MamarooDriver()
            device = {"id": "d-cli", "address": args[1], "name": "mamaRoo"}
            if args[0] == "set" and len(args) == 4:
                value = {"true": True, "false": False}.get(args[3].lower(), args[3])
                value = int(value) if isinstance(value, str) and value.isdigit() else value
                driver.execute(device, Address("d-cli", 1, "swing"), {"set": {args[2]: value}})
            print(json.dumps(driver.read_state(device).to_dict(), indent=2, ensure_ascii=False))
            return 0
    except DriverError as error:
        print("error: %s (%s)" % (error.code, error.detail))
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
