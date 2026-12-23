"""Try a Hue Bridge from the command line:
    python -m drivers.hue find                   the Hue Bridges on the network (mDNS)
    python -m drivers.hue pair  <ip>             asks for an application key (press the bridge's button first)
    python -m drivers.hue lights <ip> <key>      its lights, as the driver sees them (read only)
    python -m drivers.hue channels <ip> <key>    every channel the driver makes of it: lights, rooms, scenes,
                                                 sensors, switches, the bridge (read only)
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers.hue import connection, protocol


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    wanted = {"find": 1, "pair": 2, "lights": 3, "channels": 3}
    if not args or args[0] not in wanted or len(args) != wanted[args[0]]:
        print(__doc__)
        return 2
    try:
        if args[0] == "find":
            from drivers._core import mdns
            records = mdns.ask([protocol.SERVICE], 3)
            by_ip = {}
            for record in records:
                by_ip.setdefault(record[0], []).append(record)
            answer = [found for found in (protocol.from_mdns(items) for items in by_ip.values()) if found]
        elif args[0] == "pair":
            result, key = connection.register(args[1])
            answer = {"result": result, "key": key}
        elif args[0] == "channels":
            status, data = connection.request(args[1], "GET", "/clip/v2/resource", key=args[2])
            resources = {item["id"]: item for item in (data or {}).get("data") or []} if status == 200 else {}
            answer = [{"channel": index, "label": label, "name": name,
                       "capabilities": [dict(spec, state=state) for spec, state, _ in items]}
                      for index, label, name, items in protocol.channels(resources)] if status == 200 else {"status": status}
        else:
            status, data = connection.request(args[1], "GET", "/clip/v2/resource/light", key=args[2])
            answer = [{"channel": protocol.channel_of(light), "name": (light.get("metadata") or {}).get("name"),
                       "modes": protocol.color_modes(light), "state": protocol.light_state(light)}
                      for light in (data or {}).get("data") or []] if status == 200 else {"status": status}
    except DriverError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
