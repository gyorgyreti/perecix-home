"""mDNS (multicast DNS) for every driver: asks the network who offers some services and reads the answers.

Each LAN address of the machine asks on its own: virtual adapters (VPN, VMs) would swallow a single question.
"""

import select
import socket
import struct
import time

MDNS = ("224.0.0.251", 5353)


def lan_addresses():
    """The machine's IPv4 addresses that can reach the home network (virtual adapters too: asking on each
    costs nothing, and the TV answers on the one it is on)."""
    addresses = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addresses.add(info[4][0])
    except OSError:
        pass
    try:  # the address the default route uses (on Linux the hostname often resolves to 127.0.1.1)
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(("192.0.2.1", 9))
        addresses.add(probe.getsockname()[0])
        probe.close()
    except OSError:
        pass
    return sorted(address for address in addresses if not address.startswith("127."))


def dns_name(data, offset):
    labels, jumped, end = [], False, None
    for _ in range(64):
        length = data[offset]
        if length == 0:
            offset += 1
            break
        if length & 0xC0 == 0xC0:
            if not jumped:
                end = offset + 2
            offset, jumped = struct.unpack(">H", data[offset:offset + 2])[0] & 0x3FFF, True
            continue
        labels.append(data[offset + 1:offset + 1 + length].decode("utf-8", "replace"))
        offset += 1 + length
    return ".".join(labels), end if jumped else offset


def parse(data):
    """Records of one mDNS packet: [(name, type, value)] with PTR/SRV/TXT/A decoded."""
    count = struct.unpack(">HHHH", data[4:12])
    offset = 12
    for _ in range(count[0]):
        _, offset = dns_name(data, offset)
        offset += 4
    records = []
    for _ in range(count[1] + count[2] + count[3]):
        name, offset = dns_name(data, offset)
        kind, _, _, length = struct.unpack(">HHIH", data[offset:offset + 10])
        offset += 10
        body = data[offset:offset + length]
        if kind == 12:
            records.append((name, "PTR", dns_name(data, offset)[0]))
        elif kind == 33:
            records.append((name, "SRV", (struct.unpack(">H", body[4:6])[0], dns_name(data, offset + 6)[0])))
        elif kind == 16:
            items, position = {}, 0
            while position < len(body):
                size = body[position]
                entry = body[position + 1:position + 1 + size].decode("utf-8", "replace")
                key, _, value = entry.partition("=")
                items[key] = value
                position += 1 + size
            records.append((name, "TXT", items))
        elif kind == 1 and length == 4:
            records.append((name, "A", socket.inet_ntoa(body)))
        offset += length
    return records


def question(names):
    packet = struct.pack(">HHHHHH", 0, 0, len(names), 0, 0, 0)
    for name in names:
        for part in name.split("."):
            packet += bytes([len(part)]) + part.encode()
        packet += b"\x00" + struct.pack(">HH", 12, 0x8001)  # PTR, unicast reply asked
    return packet


def ask(services, seconds=3):
    """Asks for the given service types ("_googlecast._tcp.local", ...) on every LAN address and collects the
    answers for `seconds`: [(ip, name, type, value)]."""
    sockets = []
    for address in lan_addresses():
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(address))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            sock.bind((address, 0))
            sock.setblocking(False)
            sockets.append(sock)
        except OSError:
            continue
    records, sent, start = [], 0, time.time()
    try:
        while time.time() < start + seconds and sockets:
            if sent < 3 and time.time() >= start + sent * 1.0:
                for sock in sockets:
                    try:
                        sock.sendto(question(list(services)), MDNS)
                    except OSError:
                        pass
                sent += 1
            ready, _, _ = select.select(sockets, [], [], 0.2)
            for sock in ready:
                try:
                    data, (ip, _) = sock.recvfrom(9000)
                    records += [(ip,) + record for record in parse(data)]
                except (OSError, IndexError, struct.error, UnicodeDecodeError):
                    continue
    finally:
        for sock in sockets:
            sock.close()
    return records
