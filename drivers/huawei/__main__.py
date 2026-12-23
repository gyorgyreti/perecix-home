"""Try the Huawei SUN2000 inverter driver from the command line:
    python -m drivers.huawei mock              the simulated device's state, read by the driver (no device needed)
    python -m drivers.huawei state <address>   the real device's state (once connection.py is written)
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection
from drivers.huawei.driver import HuaweiDriver
from drivers.huawei.mock import MockHuawei


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["mock"] and len(args) == 1:
        mock = MockHuawei()
        driver = HuaweiDriver(connection_factory=lambda address: MockConnection(mock))
        device = {"id": "d-mock", "address": "mock"}
    elif args[:1] == ["state"] and len(args) == 2:
        driver = HuaweiDriver()
        device = {"id": "d-cli", "address": args[1]}
    else:
        print(__doc__)
        return 2
    try:
        model = driver.read_state(device)
    except DriverError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    print(json.dumps(model.to_dict(), indent=2, ensure_ascii=False))
    return 0 if model.online else 1


if __name__ == "__main__":
    sys.exit(main())
