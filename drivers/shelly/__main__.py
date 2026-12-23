"""Try a Shelly Gen2/Gen3 from the command line (read only, nothing is switched):
    python -m drivers.shelly info   <ip>       who it is (Shelly.GetDeviceInfo)
    python -m drivers.shelly status <ip>       its components (Shelly.GetStatus)
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers.shelly.connection import ShellyConnection


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] not in ("info", "status"):
        print(__doc__)
        return 2
    link = ShellyConnection(args[1])
    try:
        answer = link.device_info() if args[0] == "info" else link.status()
    except DriverError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
