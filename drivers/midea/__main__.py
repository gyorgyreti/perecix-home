"""Trying a Midea unit from the command line (read-only unless you ask it to switch):

    python -m drivers.midea mock [dehumidifier]     the simulated unit's state, read by the driver (no unit needed)
    python -m drivers.midea find [broadcast]       the units on the network (discovery only: nothing is changed)
    python -m drivers.midea key <ip> <e-mail> <password>   a V3 unit's key from the maker's cloud (your own account)
    python -m drivers.midea state <ip> <key>       its state (the key as `key` printed it, or "2:ac:<id>:" for V2)
"""

import json
import socket
import sys

from drivers._core.errors import DriverError
from drivers.midea import protocol
from drivers.midea.driver import MideaDriver


def find(target="255.255.255.255", seconds=3):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(seconds)
    found = {}
    try:
        for port in protocol.DISCOVERY_PORTS:
            sock.sendto(protocol.DISCOVERY, (target, port))
        while True:
            try:
                data, (host, _) = sock.recvfrom(4096)
            except socket.timeout:
                break
            try:
                unit = protocol.read_discovery(data, ip=host)
            except ValueError:
                continue
            found[unit["id"]] = unit
    finally:
        sock.close()
    return list(found.values())


def main(args):
    try:
        if args[:1] == ["mock"]:
            from drivers.midea.mock import MockMideaConnection, MockMideaDevice
            kind = "a1" if args[1:2] == ["dehumidifier"] else "ac"
            unit = MockMideaDevice(kind=kind)
            driver = MideaDriver(connection_factory=lambda target: MockMideaConnection(target, unit))
            key = protocol.key_text(3, kind, unit.device_id, unit.token, unit.key)
            model = driver.read_state({"id": "d-mock", "address": "mock", "ip": "mock", "key": key})
            print(json.dumps(model.to_dict(), indent=2, ensure_ascii=False))
            return 0
        if args[:1] == ["find"]:
            units = find(*args[1:2])
            print(json.dumps(units, indent=2) if units else "no Midea unit answered")
            return 0
        if args[:1] == ["key"] and len(args) == 4:
            from drivers.midea.connection import MideaConnection
            link = MideaConnection(args[1], 0)
            unit = link.identify()
            if unit["version"] == 2:
                print(protocol.key_text(2, unit["kind"], unit["id"]))
                return 0
            token, key = link.fetch_token({"username": args[2], "password": args[3]}, unit["id"])
            print(protocol.key_text(3, unit["kind"], unit["id"], token, key))
            return 0
        if args[:1] == ["state"] and len(args) == 3:
            model = MideaDriver().read_state({"id": "d-cli", "address": args[1], "ip": args[1], "key": args[2]})
            print(json.dumps(model.to_dict(), indent=2, ensure_ascii=False))
            return 0 if model.online else 1
    except DriverError as error:
        print("error: %s (%s)" % (error.code, error.detail))
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
