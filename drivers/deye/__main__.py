"""Try the Deye inverter driver from the command line:
    python -m drivers.deye mock [model]          the simulated inverter's state, read by the driver (no device needed)
    python -m drivers.deye state <address>       a real inverter's state: its logger's IP, "#" and the logger's
                                                 serial number when the logger does not answer the UDP question
    python -m drivers.deye models                writes models.json from the register tables (registers.py)
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection
from drivers.deye.driver import DeyeDriver
from drivers.deye.mock import MockDeye


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["models"]:
        from drivers.deye import models_build
        problems = models_build.write()
        print("\n".join(problems) or "written: drivers/deye/models.json")
        return 1 if problems else 0
    if args[:1] == ["mock"] and len(args) <= 2:
        mock = MockDeye(args[1] if len(args) == 2 else None)
        driver = DeyeDriver(connection_factory=lambda address: MockConnection(mock))
        device = {"id": "d-mock", "address": "mock", "product": mock.model}
    elif args[:1] == ["state"] and len(args) == 2:
        driver = DeyeDriver()
        step = driver.pair_step("confirm_device", {"address": args[1]})
        if step.kind != "done":
            print("error: %s" % step.code, file=sys.stderr)
            return 1
        device = {"id": "d-cli", "address": args[1], "key": step.data["key"], "product": step.data["model"]}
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
