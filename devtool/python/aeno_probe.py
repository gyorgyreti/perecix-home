"""Looks for the AENO RC2S robot vacuum (or any other unknown device) on the home Wi-Fi: is it a Tuya device?

Only listens and asks; it never sends the vacuum a command:
  1. the Tuya devices' UDP announcements (ports 6666, 6667, 7000), decoded with the Tuya driver's own code;
  2. an mDNS question for the common services (who announces what);
  3. a short TCP look at every address of the local /24 network: is the Tuya local port (6668) open there;
  4. the MAC address of each such host (from the ARP table) and whether its maker prefix is a known Tuya module's.

    .venv/bin/python devtool/python/aeno_probe.py               (30 s listening, then the network)
    .venv/bin/python devtool/python/aeno_probe.py --ip 192.168.0.57   (one address only: its open ports)

Run it from the Terminal; the vacuum on its dock, switched on, working in the AENO app.
"""

import argparse
import concurrent.futures
import ipaddress
import re
import select
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from drivers._core import mdns  # noqa: E402
from drivers.tuya import protocol  # noqa: E402

PORTS = (6666, 6667, 7000)  # 3.1 plain, 3.3+ encrypted, 3.5 (newer firmware)
SERVICES = ["_http._tcp.local", "_hap._tcp.local", "_googlecast._tcp.local", "_miio._udp.local", "_tuya._tcp.local",
            "_ewelink._tcp.local", "_shelly._tcp.local", "_matter._tcp.local", "_matterc._udp.local", "_airplay._tcp.local",
            "_raop._tcp.local", "_workstation._tcp.local", "_device-info._tcp.local", "_androidtvremote2._tcp.local"]
OPEN_PORTS = (80, 443, 554, 1883, 6668, 6669, 8080, 8883, 8888, 9999, 50000, 55443)
# Maker prefixes (OUI) seen on Tuya Wi-Fi modules (Tuya's own and the chip makers they use): a hint, not a proof.
TUYA_OUIS = {"d8:1f:12", "10:5a:17", "84:e3:42", "c4:82:e1", "fc:67:1f", "a0:92:08", "50:8a:06", "68:57:2d", "38:1f:8d",
             "7c:f6:66", "18:de:50", "1c:90:ff", "cc:8c:bf", "60:01:94", "d4:a6:51", "a4:7a:a4", "70:89:76", "bc:35:1e",
             "c8:f0:9e", "3c:61:05", "24:62:ab", "48:3f:da", "e8:68:e7", "ec:fa:bc", "dc:4f:22", "c0:f8:53"}


def say(text=""):
    print(text, flush=True)


def listen(seconds):
    """The Tuya announcements heard in `seconds`: {gwId: (message, port)} (unreadable ones by ip)."""
    sockets = []
    for port in PORTS:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)  # the GeorgeHome controller may listen too
        try:
            sock.bind(("", port))
            sockets.append(sock)
        except OSError as error:
            say("  (a %d-es portot nem tudom figyelni: %s)" % (port, error))
    found, unreadable = {}, {}
    own = set(mdns.lan_addresses())
    end = time.time() + seconds
    while time.time() < end and sockets:
        ready, _, _ = select.select(sockets, [], [], 0.5)
        for sock in ready:
            data, (ip, _) = sock.recvfrom(4096)
            message = protocol.decode_broadcast(data)
            port = sock.getsockname()[1]
            if ip in own:
                continue  # this machine's own question (e.g. the controller asking the air conditioners)
            if data[:1] == b"{":
                if ip not in unreadable:
                    unreadable[ip] = (port, len(data))
                    say("  nem Tuya: %s  port %d  (JSON – pl. egy Gree air conditioner vagy egy telefonos app)" % (ip, port))
                continue
            if message:
                if message["gwId"] not in found:
                    say("  Tuya-eszköz hirdette magát: %s  id=%s  verzió=%s  termék=%s  (port %d)" % (
                        message.get("ip"), message["gwId"], message.get("version"), message.get("productKey"), port))
                found[message["gwId"]] = (message, port)
            elif ip not in unreadable:
                unreadable[ip] = (port, len(data))
                say("  ismeretlen (nem dekódolható) hirdetés: %s  port %d  %d bájt%s" % (
                    ip, port, len(data), "  – valószínűleg Tuya 3.5" if port == 7000 else ""))
        remaining = int(end - time.time())
        if remaining % 10 == 0 and remaining > 0:
            say("  … még %d s" % remaining)
            time.sleep(1)
    for sock in sockets:
        sock.close()
    return found, unreadable


def mdns_hosts(seconds=4):
    hosts = {}
    for ip, name, kind, value in mdns.ask(SERVICES, seconds):
        if kind == "PTR":
            hosts.setdefault(ip, set()).add("%s → %s" % (name, value))
    return hosts


def open_ports(ip, ports, timeout=0.4):
    found = []
    for port in ports:
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                found.append(port)
        except OSError:
            pass
    return found


def mac_of(ip):
    try:
        out = subprocess.run(["arp", "-n", ip], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"(([0-9a-f]{1,2}:){5}[0-9a-f]{1,2})", out, re.I)
    if not match:
        return None
    return ":".join(part.zfill(2) for part in match.group(1).lower().split(":"))


def scan_network():
    """Every address of the local /24 networks with the Tuya port (6668) open: [(ip, mac)]."""
    networks = {ipaddress.ip_network(address + "/24", strict=False) for address in mdns.lan_addresses()}
    hosts = [str(host) for network in networks for host in network.hosts()]
    say("  %d cím (%s)…" % (len(hosts), ", ".join(str(network) for network in networks)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        results = list(pool.map(lambda ip: (ip, open_ports(ip, (6668,), timeout=2.0)), hosts))
    return [(ip, mac_of(ip)) for ip, ports in results if ports]


def main():
    parser = argparse.ArgumentParser(description="Az AENO RC2S (vagy más ismeretlen eszköz) keresése a wifin")
    parser.add_argument("--seconds", type=int, default=30, help="ennyi ideig hallgatja a Tuya-hirdetéseket")
    parser.add_argument("--ip", help="csak ezt a címet nézi meg (pl. amit a router vagy az AENO app mutat)")
    args = parser.parse_args()

    if args.ip:
        say("== %s" % args.ip)
        mac = mac_of(args.ip)
        ports = open_ports(args.ip, OPEN_PORTS, timeout=1.0)
        mac = mac or mac_of(args.ip)
        say("  MAC: %s%s" % (mac or "?", "  (Tuya-modulok gyártói előtagja)" if mac and mac[:8] in TUYA_OUIS else ""))
        say("  nyitott portok: %s" % (", ".join(map(str, ports)) or "egy sem a megnézettek közül"))
        say("  Tuya helyi port (6668): %s" % ("NYITVA – nagy valószínűséggel Tuya-eszköz" if 6668 in ports else "zárva"))
        return

    say("1. Tuya-hirdetések figyelése %d másodpercig (a porszívó legyen bekapcsolva, a wifin)…" % args.seconds)
    found, unreadable = listen(args.seconds)
    say("   → %d Tuya-eszköz hirdette magát, %d nem dekódolható hirdetés" % (len(found), len(unreadable)))

    say("\n2. mDNS: ki mit hirdet a hálózaton…")
    hosts = mdns_hosts()
    for ip in sorted(hosts, key=lambda value: tuple(int(part) for part in value.split("."))):
        say("  %s: %s" % (ip, "; ".join(sorted(hosts[ip]))[:200]))
    if not hosts:
        say("  (senki nem válaszolt)")

    say("\n3. A Tuya helyi portja (6668) a hálózat címein…")
    tuya_hosts = scan_network()
    announced = {message.get("ip") for message, _ in found.values()}
    for ip, mac in tuya_hosts:
        hint = "  (Tuya-modul gyártói előtag)" if mac and mac[:8] in TUYA_OUIS else ""
        say("  %s  MAC %s%s%s" % (ip, mac or "?", hint, "  – hirdette is magát" if ip in announced else "  – NEM hirdette magát"))
    if not tuya_hosts:
        say("  (egy címen sincs nyitva)")

    say("\nÖsszegzés")
    if found or tuya_hosts:
        say("  Tuya-eszközök: %d hirdetett, %d címen nyitott a 6668-as port." % (len(found), len(tuya_hosts)))
        say("  Melyik a porszívó? Hasonlítsd össze az AENO appban (porszívó → beállítások → Eszközinformáció) látható")
        say("  IP- és MAC-címmel. Ha az app „Virtual ID”-t / „Eszközazonosítót” mutat (pl. bf… kezdetű), az Tuya-eszköz,")
        say("  és az itt kiírt id-vel egyeznie kell.")
    else:
        say("  Tuya-eszközt nem találtam. Ha az AENO app mutat IP-címet, futtasd: --ip <cím>")
    say("  Küldd el nekem ezt a kimenetet (a helyi kulcs nincs benne, az eszközazonosító igen – csak nekem küldd).")


if __name__ == "__main__":
    main()
