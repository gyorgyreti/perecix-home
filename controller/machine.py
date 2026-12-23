"""What machine a controller runs on and what it can connect to: any machine with Python can be a controller
(a Raspberry Pi, a Windows PC, a Mac, a NAS). Everything here is detected, never configured; a value the OS does
not tell is None ("unknown"), not a guess. Standard library only.

    describe()      -> {"kind", "model", "os", "booted_at", "memory_total_mb", "memory_available_mb", "local_ip"}
    capabilities()  -> {"ethernet", "wifi", "bluetooth", "zigbee", "gpio", "cec"}: True / False / None (unknown)

Capabilities are slow to detect on some systems (a PowerShell call on Windows), so `Machine` refreshes them in the
background every few minutes and the heartbeat only reads the last result.
"""

import ctypes
import os
import platform
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

DEVICE_TREE_MODEL = Path("/proc/device-tree/model")
# USB serial adapters of common Zigbee coordinators (vendor:product), lower case.
ZIGBEE_USB_IDS = {
    "10c4:ea60",  # Silicon Labs CP210x: Sonoff ZBDongle-P, many CC2652 sticks
    "1a86:55d4",  # WCH CH9102: Sonoff ZBDongle-E
    "303a:831a",  # Espressif: Home Assistant Connect ZBT-1 / SkyConnect
    "10c4:8a2a",  # Silicon Labs: Home Assistant ZBT-2
    "1cf1:0030",  # dresden elektronik ConBee II
    "0451:16a8",  # TI CC2531
}
ZIGBEE_NAMES = re.compile(r"zigbee|zbdongle|sonoff.*dongle|skyconnect|zbt-|conbee|cc2652|cc2531|efr32", re.I)


def _run(command, timeout=8, any_exit=False):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.stdout if result.returncode == 0 or any_exit else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _read(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").replace("\x00", "").strip()
    except OSError:
        return ""


def _clip(text, limit=80):
    text = " ".join(str(text or "").split())
    return text[:limit] or None


# ---- describe ----------------------------------------------------------------------------------------------------

def _windows_model():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as key:
            maker = winreg.QueryValueEx(key, "SystemManufacturer")[0]
            product = winreg.QueryValueEx(key, "SystemProductName")[0]
    except OSError:
        return None
    placeholders = {"", "system manufacturer", "system product name", "to be filled by o.e.m.", "default string"}
    parts = [part.strip() for part in (maker, product) if part and part.strip().lower() not in placeholders]
    return _clip(" ".join(parts))


def _windows_memory():
    class MemoryStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(MemoryStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None, None
    return status.ullTotalPhys // 2 ** 20, status.ullAvailPhys // 2 ** 20


def _linux_memory():
    values = {}
    for line in _read("/proc/meminfo").splitlines():
        name, _, rest = line.partition(":")
        number = rest.strip().split(" ")[0]
        if number.isdigit():
            values[name] = int(number) // 1024
    return values.get("MemTotal"), values.get("MemAvailable")


def _booted_at(now):
    if sys.platform == "win32":
        ticks = ctypes.windll.kernel32.GetTickCount64
        ticks.restype = ctypes.c_ulonglong
        return round(now - ticks() / 1000)
    if sys.platform == "darwin":
        match = re.search(r"sec = (\d+)", _run(["sysctl", "-n", "kern.boottime"]))
        return int(match.group(1)) if match else None
    uptime = _read("/proc/uptime").split(" ")[0]
    try:
        return round(now - float(uptime))
    except ValueError:
        return None


def local_ip():
    """The address other machines on the home network reach this one at: the one on the default route
    (towards the internet, where the home router is). Connecting a UDP socket sends no packet."""
    for target in ("8.8.8.8", "10.255.255.255"):
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect((target, 53))
            address = probe.getsockname()[0]
            if not address.startswith("127.") and address != "0.0.0.0":
                return address
        except OSError:
            pass
        finally:
            probe.close()
    return None


def describe(now=None):
    now = time.time() if now is None else now
    kind, model, total, available = "unknown", None, None, None
    if sys.platform == "win32":
        kind, model = "pc", _windows_model()
        total, available = _windows_memory()
        release, version = platform.release(), platform.version()
        # Windows 11 still reports release "10"; the build number tells them apart.
        build = int(version.split(".")[-1]) if version.split(".")[-1].isdigit() else 0
        os_name = "Windows %s" % ("11" if release == "10" and build >= 22000 else release)
    elif sys.platform == "darwin":
        kind, model = "mac", _clip(_run(["sysctl", "-n", "hw.model"]))
        memory = _run(["sysctl", "-n", "hw.memsize"]).strip()
        total = int(memory) // 2 ** 20 if memory.isdigit() else None
        os_name = "macOS %s" % platform.mac_ver()[0]
    else:
        tree_model = _read(DEVICE_TREE_MODEL)
        if tree_model.startswith("Raspberry Pi"):
            kind, model = "pi", _clip(tree_model)
        else:
            kind = "linux"
            model = _clip(" ".join(filter(None, (_read("/sys/class/dmi/id/sys_vendor"),
                                                 _read("/sys/class/dmi/id/product_name")))) or tree_model)
        total, available = _linux_memory()
        pretty = re.search(r'^PRETTY_NAME="?([^"\n]+)', _read("/etc/os-release"), re.M)
        os_name = pretty.group(1) if pretty else "Linux %s" % platform.release()
    return {"kind": kind, "model": model, "os": _clip(os_name, 60), "arch": _clip(platform.machine(), 20),
            "booted_at": _booted_at(now), "memory_total_mb": total, "memory_available_mb": available,
            "local_ip": local_ip()}


# ---- capabilities ------------------------------------------------------------------------------------------------

def _windows_capabilities():
    # One PowerShell call: network adapters (physical medium + status), Bluetooth radios, USB serial ports.
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "Get-NetAdapter -Physical | ForEach-Object { 'NET|' + $_.PhysicalMediaType + '|' + $_.Status };"
        "Get-PnpDevice -Class Bluetooth -PresentOnly | ForEach-Object { 'BT|' + $_.Status };"
        "Get-PnpDevice -Class Ports -PresentOnly | ForEach-Object { 'PORT|' + $_.InstanceId + '|' + $_.FriendlyName }"
    )
    # PowerShell exits with 1 when a query found nothing (e.g. no Bluetooth); the lines it printed still count.
    output = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=20, any_exit=True)
    if not output:
        return {}
    lines = [line.split("|") for line in output.splitlines() if "|" in line]
    adapters = [(parts[1], parts[2]) for parts in lines if parts[0] == "NET" and len(parts) >= 3]
    ports = " ".join("|".join(parts[1:]) for parts in lines if parts[0] == "PORT")
    usb_ids = {"%s:%s" % (vid.lower(), pid.lower()) for vid, pid in re.findall(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", ports, re.I)}
    return {
        "ethernet": any(medium == "802.3" and status == "Up" for medium, status in adapters),
        "wifi": any("802.11" in medium for medium, _ in adapters),
        "bluetooth": any(parts[0] == "BT" and parts[1] == "OK" for parts in lines),
        "zigbee": bool(usb_ids & ZIGBEE_USB_IDS) or bool(ZIGBEE_NAMES.search(ports)),
        "gpio": False, "cec": False,
    }


def _linux_capabilities():
    ethernet = wifi = False
    for interface in Path("/sys/class/net").glob("*"):
        if interface.name == "lo" or not (interface / "device").exists():
            continue  # loopback and virtual interfaces (docker, VPN)
        if (interface / "wireless").exists() or (interface / "phy80211").exists():
            wifi = True
        elif _read(interface / "operstate") == "up":
            ethernet = True
    serial = [path.name for path in Path("/dev/serial/by-id").glob("*")] if Path("/dev/serial/by-id").is_dir() else []
    usb_ids = set()
    for device in Path("/sys/bus/usb/devices").glob("*"):
        vendor, product = _read(device / "idVendor"), _read(device / "idProduct")
        if vendor and product:
            usb_ids.add("%s:%s" % (vendor.lower(), product.lower()))
    return {
        "ethernet": ethernet, "wifi": wifi,
        "bluetooth": any(Path("/sys/class/bluetooth").glob("hci*")) if Path("/sys/class/bluetooth").is_dir() else False,
        "zigbee": bool(usb_ids & ZIGBEE_USB_IDS) or any(ZIGBEE_NAMES.search(name) for name in serial),
        "gpio": any(Path("/dev").glob("gpiochip*")),
        "cec": any(Path("/dev").glob("cec*")),
    }


def _mac_capabilities():
    ports = _run(["networksetup", "-listallhardwareports"])
    serial = " ".join(os.listdir("/dev")) if os.path.isdir("/dev") else ""
    return {
        "ethernet": bool(re.search(r"Hardware Port: .*(Ethernet|LAN|Thunderbolt Bridge)", ports)) or None,
        "wifi": "Wi-Fi" in ports or "AirPort" in ports,
        "bluetooth": True,  # every Mac has it
        "zigbee": bool(ZIGBEE_NAMES.search(serial)),
        "gpio": False, "cec": False,
    }


CAPABILITIES = ("ethernet", "wifi", "bluetooth", "zigbee", "gpio", "cec")


def capabilities():
    detect = {"win32": _windows_capabilities, "darwin": _mac_capabilities}.get(sys.platform, _linux_capabilities)
    try:
        found = detect()
    except Exception:  # detection must never stop a controller
        found = {}
    return {name: found.get(name) if isinstance(found.get(name), bool) else None for name in CAPABILITIES}


class Machine:
    """The machine's description for the heartbeat. Memory and the address are re-read every minute, the
    capabilities (slower) every five minutes in a background thread."""

    def __init__(self, refresh_capabilities=300):
        self.lock = threading.Lock()
        self.info = describe()
        self.info_at = time.monotonic()
        self.caps = {name: None for name in CAPABILITIES}
        self.refresh_capabilities = refresh_capabilities
        threading.Thread(target=self._capabilities_loop, daemon=True).start()

    def _capabilities_loop(self):
        while True:
            found = capabilities()
            with self.lock:
                self.caps = found
            time.sleep(self.refresh_capabilities)

    def snapshot(self):
        with self.lock:
            if time.monotonic() - self.info_at >= 60:
                self.info, self.info_at = describe(), time.monotonic()
            return {**self.info, "capabilities": dict(self.caps)}


if __name__ == "__main__":
    import json
    print(json.dumps({**describe(), "capabilities": capabilities()}, indent=2, ensure_ascii=False))
