"""Trying an iTag key finder from the command line (read-only unless you ask it to beep):

    python -m drivers.itag find                 the tags in range, with the services they advertise (nothing is sent)
    python -m drivers.itag status <address>     connects and reads it (battery, link-loss setting); listens 20 s for
                                                its button
    python -m drivers.itag beep <address>       beeps for 5 seconds (only when asked)

On macOS the terminal needs the Bluetooth permission (System Settings → Privacy & Security → Bluetooth).
"""

import asyncio
import json
import sys
import time

from drivers._core.address import Address
from drivers._core.errors import DriverError
from drivers.itag import connection
from drivers.itag.driver import ItagDriver


def main(args):
    if not args:
        print(__doc__)
        return 2
    try:
        if args[0] == "find":
            tags = asyncio.run(connection.scan(8))
            print(json.dumps([{key: item[key] for key in ("address", "name", "rssi", "services")} for item in tags], indent=2)
                  if tags else "no tag in range")
            return 0
        if args[0] in ("status", "beep") and len(args) == 2:
            driver = ItagDriver()
            driver.on_update = lambda device_id: print("button:", driver._events.get(device_id))
            device = {"id": "d-cli", "address": args[1], "name": "iTag"}
            print(json.dumps(driver.read_state(device).to_dict(), indent=2, ensure_ascii=False))
            if args[0] == "beep":
                driver.execute(device, Address("d-cli", 2, "binary"), {"set": {"value": True}})
                time.sleep(5)
                driver.execute(device, Address("d-cli", 2, "binary"), {"set": {"value": False}})
            else:
                print("listening for the button for 20 s…")
                time.sleep(20)
            return 0
    except DriverError as error:
        print("error: %s (%s)" % (error.code, error.detail))
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
