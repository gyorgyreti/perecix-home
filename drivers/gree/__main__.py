"""Trying a Gree unit from the command line (read-only unless you ask it to switch):

    python -m drivers.gree find [broadcast]       the units on the network (scan only: nothing is changed)
    python -m drivers.gree pair <ip>              asks the unit for its own key (bind; nothing is switched)
    python -m drivers.gree status <ip> <key> [gcm]   its state
    python -m drivers.gree set <ip> <key> <mode|temp|fan> <value> [gcm]   switches it (only when asked)
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers.gree import connection, protocol


def main(args):
    if not args:
        print(__doc__)
        return 2
    try:
        if args[0] == "find":
            units = connection.scan(tuple(args[1:]) or ("255.255.255.255",))
            print(json.dumps(units, indent=2, ensure_ascii=False) if units else "no Gree unit answered")
            return 0
        if args[0] == "pair" and len(args) == 2:
            unit = connection.identify(args[1])
            print(json.dumps(dict(unit, key=connection.bind(args[1], unit["mac"], unit["gcm"])), indent=2))
            return 0
        if args[0] in ("status", "set") and len(args) >= 3:
            ip, key = args[1], args[2]
            gcm = args[-1] == "gcm"
            unit = connection.identify(ip)
            link = connection.GreeConnection(ip, unit["mac"], key, gcm)
            if args[0] == "set":
                what, value = args[3], args[4]
                values = {"mode": {"mode": value}, "temp": {"target_temperature": float(value)},
                          "fan": {"fan_mode": value}}[what]
                print(json.dumps(protocol.read_command(link.ask(protocol.command_message(protocol.climate_command(values))))))
            columns = protocol.read_status(link.ask(protocol.status_message(unit["mac"])))
            print(json.dumps({"columns": columns, "climate": protocol.climate_state(columns)}, indent=2))
            return 0
    except DriverError as error:
        print("error: %s (%s)" % (error.code, error.detail))
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
