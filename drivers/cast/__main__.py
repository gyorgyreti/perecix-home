"""Try Google Cast devices from the command line (read only, nothing is played):
    python -m drivers.cast find                 the Cast devices on the network (mDNS)
    python -m drivers.cast status <ip[:port]>   the receiver's status (volume, the app that runs)
    python -m drivers.cast watch  <ip[:port]>   the link's state as the device pushes it (Ctrl+C stops)
"""

import json
import sys
import time

from drivers._core.errors import DriverError
from drivers.cast import connection


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] not in ("find", "status", "watch") or (args[0] != "find") != (len(args) == 2):
        print(__doc__)
        return 2
    try:
        if args[0] == "find":
            answer = connection.find()
        elif args[0] == "status":
            answer = connection.ask_status(args[1])
        else:
            link = connection.CastConnection(args[1])
            link.on_change(lambda state: print(json.dumps(state, indent=2, ensure_ascii=False, default=str)))
            link.connect()
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                link.close()
                return 0
    except DriverError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
