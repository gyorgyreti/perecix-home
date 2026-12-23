"""Try the P1 meter driver from the command line:
    python -m drivers.p1 mock [model]        a simulated meter's readings, read by the driver (no meter needed)
    python -m drivers.p1 telegram [model]    the telegram a simulated meter sends
    python -m drivers.p1 state <port> [key]  a real meter: its port ("ttyUSB0", "COM3") or a reader's "host:port"
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection
from drivers.p1 import protocol
from drivers.p1.driver import P1Driver
from drivers.p1.mock import MockP1, readable


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] in (["mock"], ["telegram"]) and len(args) <= 2:
        meter = MockP1(model=args[1] if len(args) == 2 else None)
        if args[0] == "telegram":
            raw = meter.telegram()
            print(readable(protocol.decrypt(raw, meter.key).decode() if raw[:1] == b"\xdb" else raw.decode()))
            return 0
        driver = P1Driver(connection_factory=lambda target: MockConnection(meter))
        device = {"id": "d-mock", "address": "mock", "product": meter.model,
                  "key": json.dumps({"key": meter.key.hex()})}
    elif args[:1] == ["state"] and len(args) in (2, 3):
        driver = P1Driver()
        step = driver.pair_step("confirm_device", {"address": args[1], "key": args[2] if len(args) == 3 else None})
        if step.kind != "done":
            print("error: %s" % step.code, file=sys.stderr)
            return 1
        device = {"id": "d-cli", "address": args[1], "product": step.data["model"], "key": step.data["key"]}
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
