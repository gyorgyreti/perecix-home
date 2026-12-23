"""Try the Xiaomi cameras driver from the command line:
    python -m drivers.xiaomi mock                    the simulated camera's state, read by the driver
    python -m drivers.xiaomi state <ip> <e-mail>     a real camera's state (asks for the password; and for the code
                                                     Xiaomi sends, the first time)
"""

import getpass
import json
import sys

from drivers._core.errors import DriverError
from drivers.xiaomi.driver import XiaomiDriver
from drivers.xiaomi.mock import MockXiaomi, MockXiaomiConnection


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["mock"] and len(args) == 1:
        mock = MockXiaomi()
        driver = XiaomiDriver(connection_factory=lambda address: MockXiaomiConnection(address, mock))
        device = {"id": "d-mock", "address": "mock", "product": mock.model, **mock.record_fields()}
    elif args[:1] == ["state"] and len(args) == 3:
        driver = XiaomiDriver()
        account = {"username": args[2], "password": getpass.getpass("Xiaomi password: ")}
        device = {"id": "d-cli", "address": args[1], "ip": args[1], "key": json.dumps(account)}
        step = driver.pair_step("confirm_device", {"address": args[1], "ip": args[1], "key": device["key"]})
        if step.code == "verify_code":
            account["code"] = input("The code Xiaomi sent: ").strip()
            step = driver.pair_step("confirm_device", {"address": args[1], "ip": args[1], "key": json.dumps(account)})
        if step.kind != "done":
            print("error: %s" % step.code, file=sys.stderr)
            return 1
        device["product"] = step.data["model"]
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
