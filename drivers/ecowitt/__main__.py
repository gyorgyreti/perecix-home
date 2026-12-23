"""Try an Ecowitt gateway from the command line (read only):
    python -m drivers.ecowitt live    <ip>     its readings, raw (get_livedata_info)
    python -m drivers.ecowitt state   <ip>     the readings in the catalogue's units, by channel
    python -m drivers.ecowitt info    <ip>     units, network and version
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers.ecowitt.connection import EcowittConnection


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] not in ("live", "state", "info"):
        print(__doc__)
        return 2
    link = EcowittConnection(args[1])
    try:
        if args[0] == "live":
            answer = link.get("live")
        elif args[0] == "info":
            answer = {what: link.get(what) for what in ("units", "network", "version")}
        else:
            from drivers.ecowitt.driver import EcowittDriver
            answer = EcowittDriver(connection_factory=lambda ip: link).read_state(
                {"id": "try", "ip": args[1]}).to_dict()
    except DriverError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
