"""Try a TP-Link Tapo or Kasa device from the command line (read only, nothing is switched):
    python -m drivers.tapo discover                          who answers on the network (UDP 20002 and 9999, 3 s)
    python -m drivers.tapo info <ip> [<e-mail> <password>]   how it speaks, and what it reports (its one view)
"""

import json
import socket
import sys
import time

from drivers._core.errors import DriverError
from drivers.tapo import protocol
from drivers.tapo.connection import TapoConnection
from drivers.tapo.driver import TapoDriver


def discover(seconds=3):
    found = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.3)
    sock.sendto(protocol.tapo_discovery_query(), ("255.255.255.255", protocol.TAPO_DISCOVERY_PORT))
    sock.sendto(protocol.kasa_discovery_query(), ("255.255.255.255", protocol.KASA_PORT))
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        try:
            data, (ip, port) = sock.recvfrom(65536)
        except socket.timeout:
            continue
        item = protocol.parse_discovery(port, data)
        if item:
            found[item["mac"]] = dict(item, ip=ip)
    sock.close()
    return list(found.values())


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["discover"] and len(args) == 1:
        print(json.dumps(discover(), indent=2, ensure_ascii=False))
        return 0
    if args[:1] != ["info"] or len(args) not in (2, 4):
        print(__doc__)
        return 2
    link = TapoConnection(args[1], (args[2], args[3]) if len(args) == 4 else None)
    driver = TapoDriver(connection_factory=lambda target: link)
    try:
        view = driver._read(link)
    except DriverError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    print(json.dumps({"family": link.family, "transport": link.transport, "model": driver.model_for(view.get("model"))["name"],
                      "view": view}, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
