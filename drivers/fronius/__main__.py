"""Try the Fronius inverter driver from the command line:
    python -m drivers.fronius mock [model]      a simulated system's state, read by the driver (no device needed)
    python -m drivers.fronius pair <address>    which model a real system is (its Solar API is asked)
    python -m drivers.fronius state <address>   a real system's state (host, or host:modbus-port)
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection
from drivers.fronius.driver import FroniusDriver
from drivers.fronius.mock import MockFronius


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["mock"] and len(args) <= 2:
        mock = MockFronius(args[1] if len(args) == 2 else None)
        driver = FroniusDriver(connection_factory=lambda address: MockConnection(mock))
        device = {"id": "d-mock", "address": "mock", "product": mock.model}
    elif args[:1] == ["pair"] and len(args) == 2:
        step = FroniusDriver().pair_step("confirm_device", {"address": args[1]})
        print(json.dumps({"kind": step.kind, "code": step.code, "data": step.data}, indent=2))
        return 0 if step.kind == "done" else 1
    elif args[:1] == ["state"] and len(args) == 2:
        driver = FroniusDriver()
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
