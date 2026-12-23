"""Try an ONVIF camera from the command line:
    python -m drivers.onvif find                               the cameras that answer a WS-Discovery probe
    python -m drivers.onvif state    <ip[:port]> <user> <pass> what the driver makes of it (channels, capabilities)
    python -m drivers.onvif snapshot <ip[:port]> <user> <pass> <file>   its picture now, saved to a file
"""

import json
import socket
import sys
import time

from drivers._core.errors import DriverError
from drivers.onvif import protocol


def find(seconds=3):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(0.3)
    sock.sendto(protocol.probe().encode(), (protocol.DISCOVERY_ADDRESS, protocol.DISCOVERY_PORT))
    until, found = time.monotonic() + seconds, []
    while time.monotonic() < until:
        try:
            data, (ip, _) = sock.recvfrom(65536)
        except socket.timeout:
            continue
        match = protocol.probe_match(data)
        if match:
            found.append({"ip": ip, **match})
    return found


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["find"]:
        print(json.dumps(find(), indent=2))
        return 0
    if len(args) < 4 or args[0] not in ("state", "snapshot") or (args[0] == "snapshot" and len(args) != 5):
        print(__doc__)
        return 2
    from drivers.onvif.driver import OnvifDriver
    record = {"id": "try", "ip": args[1], "key": json.dumps({"username": args[2], "password": args[3]})}
    driver = OnvifDriver()
    try:
        if args[0] == "state":
            print(json.dumps(driver.read_state(record).to_dict(), indent=2, ensure_ascii=False))
        else:
            data, kind = driver.snapshot(record)
            with open(args[4], "wb") as target:
                target.write(data)
            print("%s, %d bytes" % (kind, len(data)))
    except DriverError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
