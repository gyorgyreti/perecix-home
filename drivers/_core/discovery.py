"""The shared discovery service: one listener per source for every driver, as their manifests ask for it.

    {"udp": {"port": 6667}}               packets on that port go to the driver's discover({"udp": {...}})
    {"mdns": "_androidtvremote2._tcp"}    asked every MDNS_SECONDS; a driver gets the answers of each machine
                                          that offers one of its services: discover({"mdns": {"ip", "records"}})
    {"ble": {"local_name": "Triones*"}}   a Bluetooth scan every BLE_SECONDS: discover({"ble": {...}})
    {"udp_scan": {"port": 7000, "message": "{\"t\":\"scan\"}"}}
                                          the message broadcast to that port every SCAN_SECONDS (devices that
                                          answer only when asked, e.g. Gree air conditioners); every answer:
                                          discover({"udp_scan": {"ip", "port", "data"}})
    {"udp_scan": {"port": 20002, "query": "driver"}}
                                          the same with a binary question the driver makes (its scan_query(port),
                                          e.g. TP-Link's discovery packet)
    {"udp_scan": {"port": 3702, "address": "239.255.255.250", "query": "driver"}}
                                          asked of a multicast group instead of the broadcast address
                                          (WS-Discovery: ONVIF cameras)
    {"dhcp": {"mac": "00:03:AC*"}}        the machines in the controller's neighbour (ARP) table whose MAC address
                                          starts so (the network card's maker, as Home Assistant's DHCP matcher),
                                          read every NEIGHBOUR_SECONDS: discover({"dhcp": {"ip", "mac"}})

A driver's `discover` turns a hit into a candidate ({"driver", "address", "ip", ...}) or None; the service
hands every candidate to `on_found`. Nothing is ever sent to one device here: only listening and asking the whole
network who is there (an mDNS question, a scan broadcast), as the makers' own apps do.
"""

import fnmatch
import os
import re
import select
import socket
import subprocess
import threading
import time

from drivers._core import mdns

MDNS_SECONDS = 30
BLE_SECONDS = 60
SCAN_SECONDS = 30
NEIGHBOUR_SECONDS = 60
SCAN_LISTEN = 2  # seconds to wait for the answers of one scan broadcast
BROADCAST = "255.255.255.255"


class DiscoveryService:
    def __init__(self, drivers, on_found, log=print, ble_scan=None):
        """ble_scan() -> [{"address", "local_name", "rssi"}] (None where there is no Bluetooth)."""
        self.on_found, self.log, self.ble_scan = on_found, log, ble_scan
        self.udp, self.mdns, self.ble = {}, {}, []  # port -> drivers, service -> drivers, (pattern, driver)
        self.scans = []  # (port, message, driver)
        self.dhcp = []  # (MAC pattern, driver)
        for driver in drivers:
            for rule in driver.manifest.get("discovery", []):
                (source, value), = rule.items()
                if source == "udp":
                    self.udp.setdefault(value["port"], []).append(driver)
                elif source == "mdns":
                    self.mdns.setdefault(value if value.endswith(".local") else value + ".local", []).append(driver)
                elif source == "ble" and value.get("local_name"):
                    self.ble.append((value["local_name"], driver))
                elif source == "dhcp":
                    self.dhcp.append((value["mac"].upper(), driver))
                elif source == "udp_scan":
                    message = value["message"].encode("utf-8") if "message" in value else None  # None: the driver's own
                    self.scans.append((value["port"], message, driver, value.get("address")))
        self.sockets = []
        self.asking = threading.Lock()
        self.scanning = threading.Lock()
        self._reported = set()

    # ---- running -------------------------------------------------------------------------------------------

    def start(self):
        """Starts every source; True when at least one UDP port could be listened on (or none was asked)."""
        listening = self._listen_udp()
        if self.mdns:
            threading.Thread(target=self._loop, args=(self.ask_mdns, MDNS_SECONDS), daemon=True, name="mdns").start()
        if self.scans:
            threading.Thread(target=self._loop, args=(self.scan_udp, SCAN_SECONDS), daemon=True, name="udp-scan").start()
        if self.dhcp:
            threading.Thread(target=self._loop, args=(self.read_neighbours, NEIGHBOUR_SECONDS), daemon=True,
                             name="neighbours").start()
        if self.ble and self.ble_scan:
            threading.Thread(target=self._loop, args=(self.scan_ble, BLE_SECONDS), daemon=True, name="ble-scan").start()
        return listening

    def _loop(self, step, seconds):
        while True:
            step()
            time.sleep(seconds)

    def _found(self, driver, hit):
        try:
            candidate = driver.discover(hit)
        except Exception as error:  # a driver's bug must not stop the others' discovery
            self._once("discover-%s" % driver.id, "%s: discover failed (%s)" % (driver.id, error))
            return
        # One machine may offer several devices (a Cast speaker also announces the groups it leads): a list then.
        for item in candidate if isinstance(candidate, list) else [candidate] if candidate else []:
            self.on_found(item)

    def _once(self, key, text):
        if key not in self._reported:
            self._reported.add(key)
            self.log(text)

    # ---- UDP broadcasts ------------------------------------------------------------------------------------

    def _listen_udp(self):
        for port in self.udp:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # Several controllers on one machine may listen at the same time (a broadcast reaches each);
            # macOS and Linux need SO_REUSEPORT for that too, Windows has SO_REUSEADDR only.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            try:
                sock.bind(("", port))
            except OSError as error:
                self.log("discovery: cannot listen on UDP %s (%s)" % (port, error))
                sock.close()
                continue
            self.sockets.append(sock)
        if self.sockets:
            threading.Thread(target=self._udp_loop, daemon=True, name="udp-discovery").start()
        return bool(self.sockets) or not self.udp

    def _udp_loop(self):
        while True:
            try:
                ready, _, _ = select.select(self.sockets, [], [], 5)
                for sock in ready:
                    data, (ip, _) = sock.recvfrom(4096)
                    port = sock.getsockname()[1]
                    for driver in self.udp.get(port, []):
                        self._found(driver, {"udp": {"port": port, "ip": ip, "data": data}})
            except ValueError:
                return  # its sockets were closed: nothing more to listen on
            except OSError as error:
                # Logged once per kind (e.g. a system's privacy setting refusing the network), not every second.
                self._once("udp-%s" % error.errno, "discovery: listening failed (error %s): %s" % (error.errno, error.strerror))
                time.sleep(1)

    # ---- scan broadcasts ------------------------------------------------------------------------------------

    def scan_udp(self, seconds=SCAN_LISTEN, target=BROADCAST):
        """Every driver's scan message broadcast once; each answer goes to the driver (concurrent callers wait).
        `target`: where to send it (a broadcast address; a test's local address with its own port)."""
        if not self.scans:
            return
        with self.scanning:
            for port, message, driver, group in self.scans:
                # A multicast group of its own (WS-Discovery) instead of the broadcast address; a test's target wins.
                host, _, own_port = (group if group and target == BROADCAST else target).partition(":")
                if message is None:  # "query": "driver": a binary question the driver makes (its scan_query)
                    try:
                        message = driver.scan_query(port)
                    except Exception as error:  # a driver's bug must not stop the others' scans
                        self._once("query-%s" % driver.id, "%s: no scan question (%s)" % (driver.id, error))
                        continue
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    if group:
                        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
                    sock.settimeout(0.2)
                    sock.sendto(message, (host, int(own_port) if own_port else port))
                    until = time.monotonic() + seconds
                    while time.monotonic() < until:
                        try:
                            data, (ip, sender_port) = sock.recvfrom(65536)
                        except socket.timeout:
                            continue
                        self._found(driver, {"udp_scan": {"ip": ip, "port": sender_port, "data": data}})
                except OSError as error:
                    self._once("scan-%s-%s" % (port, error.errno), "discovery: scan on UDP %s failed (%s)" % (port, error))
                finally:
                    sock.close()

    # ---- mDNS ----------------------------------------------------------------------------------------------

    def ask_mdns(self, seconds=3):
        """One mDNS question for every driver's services (concurrent callers wait for the running one)."""
        if not self.mdns:
            return
        with self.asking:
            try:
                records = mdns.ask(list(self.mdns), seconds)
            except OSError as error:
                self._once("mdns-%s" % error.errno, "discovery: mDNS failed (%s)" % error)
                return
        by_ip = {}
        for record in records:
            by_ip.setdefault(record[0], []).append(record)
        for driver in {driver for drivers in self.mdns.values() for driver in drivers}:
            services = [service for service, drivers in self.mdns.items() if driver in drivers]
            for ip, found in by_ip.items():
                if any(name == service or name.endswith("." + service) for _, name, _, _ in found for service in services):
                    self._found(driver, {"mdns": {"ip": ip, "records": found}})

    # ---- the neighbour (ARP) table -------------------------------------------------------------------------

    def read_neighbours(self, table=None):
        """The machines the controller's system knows on the local network (`table`: [(ip, mac)], a test's):
        each whose MAC address fits a driver's pattern goes to that driver."""
        try:
            found = neighbours() if table is None else table
        except OSError as error:
            self._once("neighbours-%s" % error.errno, "discovery: the neighbour table cannot be read (%s)" % error)
            return
        for ip, mac in found:
            for pattern, driver in self.dhcp:
                if fnmatch.fnmatchcase(mac, pattern):
                    self._found(driver, {"dhcp": {"ip": ip, "mac": mac}})

    # ---- Bluetooth -----------------------------------------------------------------------------------------

    def scan_ble(self):
        try:
            heard = self.ble_scan() or []
        except Exception as error:  # Bluetooth off, or the system refused it
            self.log("bluetooth: looking for devices failed (%s)" % error)
            return
        self.ble_heard(heard)

    def ble_heard(self, heard):
        """Bluetooth devices heard (a scan's, or what an ESPHome Bluetooth proxy heard just now): each whose name
        fits a driver's pattern goes to that driver."""
        for item in heard:
            for pattern, driver in self.ble:
                if isinstance(item.get("local_name"), str) and fnmatch.fnmatchcase(item["local_name"], pattern):
                    self._found(driver, {"ble": item})
                    break


NEIGHBOUR = re.compile(r"(\d{1,3}(?:\.\d{1,3}){3})\D[^\n]*?\b([0-9a-fA-F]{1,2}(?:[:-][0-9a-fA-F]{1,2}){5})\b")


def neighbours() -> list[tuple[str, str]]:
    """[(ip, "AA:BB:CC:DD:EE:FF")] of the system's neighbour (ARP) table: Linux's /proc/net/arp, else `arp -an`
    (macOS) or `arp -a` (Windows). Nothing is sent on the network."""
    if os.path.exists("/proc/net/arp"):
        with open("/proc/net/arp", encoding="ascii", errors="replace") as table:
            text = table.read()
    else:
        command = ["arp", "-a"] if os.name == "nt" else ["arp", "-an"]
        try:
            text = subprocess.run(command, capture_output=True, text=True, timeout=10).stdout
        except (FileNotFoundError, subprocess.TimeoutExpired) as error:
            raise OSError(str(error)) from None
    return parse_neighbours(text)


def parse_neighbours(text: str) -> list[tuple[str, str]]:
    """A neighbour table's text (any of the three systems') -> [(ip, "AA:BB:CC:DD:EE:FF")], broadcasts left out."""
    found = []
    for ip, mac in NEIGHBOUR.findall(text):
        mac = ":".join(part.zfill(2) for part in re.split("[:-]", mac)).upper()  # macOS drops leading zeros
        if mac not in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"):
            found.append((ip, mac))
    return found
