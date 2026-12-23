"""Try the ESPHome Bluetooth proxy driver from the command line:
    python -m drivers.esphome_proxy mock               a simulated proxy, read by the driver (no proxy needed)
    python -m drivers.esphome_proxy state <host[:port]> [key]
                                                       a real proxy: what it is, its free slots and what it hears
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers.esphome_proxy.driver import EspHomeProxyDriver
from drivers.esphome_proxy.mock import MockProxy, MockProxyConnection


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args == ["mock"]:
        proxy = MockProxy.for_record({"address": "sim-cli"})
        driver = EspHomeProxyDriver(connection_factory=lambda target: MockProxyConnection(target, proxy))
        device = {"id": "d-mock", "address": "sim-cli", "ip": "sim-cli", **proxy.record_fields()}
    elif args[:1] == ["state"] and len(args) in (2, 3):
        driver = EspHomeProxyDriver()
        device = {"id": "d-cli", "address": args[1], "ip": args[1], "key": args[2] if len(args) == 3 else ""}
    else:
        print(__doc__)
        return 2
    try:
        model = driver.read_state(device)
        heard = driver.diagnostics(device).get("heard")
    except DriverError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    finally:
        driver.forget(device["id"])
    print(json.dumps({"model": model.to_dict(), "heard": heard}, indent=2, ensure_ascii=False))
    return 0 if model.online else 1


if __name__ == "__main__":
    sys.exit(main())
