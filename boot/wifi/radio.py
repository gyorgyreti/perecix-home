"""The Raspberry Pi's Wi-Fi through NetworkManager (nmcli): the setup network of its own, and joining the home's."""

import re
import subprocess
from pathlib import Path

OWN, HOME = "perecix-setup", "perecix-home"  # NetworkManager's names of the two connections
ADDRESS = "10.42.0.1"
COUNTRIES = Path("/usr/share/zoneinfo/iso3166.tab")


def fields(line):
    """A line of `nmcli -t`: its fields are separated by colons, a colon in a field is written as \\: ."""
    return [re.sub(r"\\(.)", r"\1", part) for part in re.findall(r"(?:^|:)((?:\\.|[^:\\])*)", line)]


def networks_in(listing, own_name=None):
    """`nmcli -t -f SSID,SIGNAL,SECURITY device wifi list` -> the networks, each once, the strongest first."""
    found = {}
    for line in listing.splitlines():
        parts = fields(line)
        if len(parts) != 3 or not parts[0] or parts[0] == own_name:
            continue
        ssid, signal, security = parts[0], int(parts[1] or 0), parts[2].split()
        secured = bool(security) and security != ["--"]
        # An open network under the name of a protected one is somebody else's: never offered in its place, however strong.
        if ssid not in found or (found[ssid]["secured"], found[ssid]["signal"]) < (secured, signal):
            # A company network asks for a user (802.1X), a WEP one is not safe: neither can be set here.
            found[ssid] = {"ssid": ssid, "signal": signal, "secured": secured,
                           "supported": "802.1X" not in security and "WEP" not in security,
                           "sae": "WPA3" in security and "WPA2" not in security and "WPA1" not in security}
    return sorted(found.values(), key=lambda network: -network["signal"])


def why(said):
    """What nmcli said when the home's Wi-Fi was not joined -> our reason."""
    said = said.lower()
    if "secrets were required" in said or "802-11-wireless-security" in said or "invalid passphrase" in said:
        return "wrong_password"
    if "could not be found" in said or "no network with ssid" in said or "not find" in said:
        return "not_found"
    if "ip configuration" in said or "ip-config" in said:
        return "no_address"
    return "failed"


class Radio:
    def __init__(self, interface=None, net=Path("/sys/class/net")):
        self.net = net
        self.interface = interface or next((path.name for path in sorted(net.glob("*")) if (path / "wireless").exists()), None)
        self.known = {}

    def nmcli(self, *arguments, wait=30):
        return subprocess.run(["nmcli", "--wait", str(wait), *arguments], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace", timeout=wait + 30, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"})

    def wired(self):
        """Whether a cable is in."""
        for path in self.net.glob("*"):
            if path.name.startswith("e"):
                try:
                    if (path / "carrier").read_text().strip() == "1":
                        return True
                except OSError:
                    pass  # it is off: it has no carrier to tell
        return False

    def configured(self):
        """Whether a Wi-Fi was given already (here, or by Raspberry Pi Imager when the card was written)."""
        listed = self.nmcli("-t", "-f", "TYPE,NAME", "connection", "show").stdout
        return any(fields(line)[0] == "802-11-wireless" and fields(line)[1:] != [OWN] for line in listed.splitlines() if line)

    def connected(self):
        return self.nmcli("-g", "GENERAL.STATE", "device", "show", self.interface).stdout.startswith("100")

    def countries(self):
        try:
            lines = COUNTRIES.read_text(encoding="utf-8").splitlines()
        except OSError:
            return ["HU"]
        return [line[:2] for line in lines if re.match(r"[A-Z]{2}\t", line)]

    def switch_on(self):
        subprocess.run(["rfkill", "unblock", "wifi"], check=False)  # it is off until its country is told
        self.nmcli("radio", "wifi", "on")
        self.nmcli("device", "set", self.interface, "managed", "yes")

    def scan(self, own_name=None):
        listed = self.nmcli("-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list", "ifname", self.interface, "--rescan", "yes").stdout
        found = networks_in(listed, own_name)
        self.known.update({network["ssid"]: network for network in found})
        return found

    def open(self, name):
        """The setup network: open (nobody could tell its password), with nothing behind it."""
        self.close()
        done = self.nmcli("connection", "add", "save", "no", "type", "wifi", "ifname", self.interface, "con-name", OWN, "autoconnect", "no",
                          "ssid", name, "802-11-wireless.mode", "ap", "802-11-wireless.band", "bg", "ipv4.method", "shared",
                          "ipv4.addresses", ADDRESS + "/24", "ipv6.method", "disabled")
        if done.returncode == 0:
            done = self.nmcli("connection", "up", OWN)
        if done.returncode:
            raise OSError("the setup Wi-Fi could not be opened: " + done.stdout.strip())

    def close(self):
        self.nmcli("connection", "delete", OWN)

    def join(self, ssid, password, country, hidden=False):
        """None when the machine is on the home's Wi-Fi with an address; otherwise why not, and nothing is kept."""
        subprocess.run(["raspi-config", "nonint", "do_wifi_country", country], check=False, stdout=subprocess.DEVNULL)
        self.nmcli("connection", "delete", HOME)
        security = ["802-11-wireless-security.key-mgmt", "sae" if self.known.get(ssid, {}).get("sae") else "wpa-psk",
                    "802-11-wireless-security.psk", password] if password else []
        done = self.nmcli("connection", "add", "type", "wifi", "ifname", self.interface, "con-name", HOME, "autoconnect", "yes", "ssid", ssid,
                          "802-11-wireless.hidden", "yes" if hidden else "no", *security)
        if done.returncode == 0:
            self.nmcli("device", "wifi", "rescan", "ifname", self.interface, *(("ssid", ssid) if hidden else ()))
            for _ in range(2):  # right after the setup network the first try may not see it yet
                done = self.nmcli("connection", "up", HOME, wait=60)
                if done.returncode == 0:
                    return None
                if why(done.stdout) != "not_found":
                    break
        self.nmcli("connection", "delete", HOME)
        return why(done.stdout)
