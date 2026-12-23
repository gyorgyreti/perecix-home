import errno
import ipaddress
import json
import math
import os
import platform
import shutil
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import available_timezones

from controller.updater import read_version

# Software version reported by every controller (shown in the controller's full view): the VERSION file
# beside this one (the project's, or the installed release's). Semantic versioning, see updates.py.
APP_VERSION = read_version(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the project (app) folder
UPDATE_STATES = ("downloading", "installing", "restarting", "updated", "failed", "rolled_back")
CPU_TEMPERATURE_FILE = "/sys/class/thermal/thermal_zone0/temp"


def system_info(started_at, disk_path=".", machine=None, simulated=False, install=None, update=None, plugins=None):
    """What a controller reports about itself. The CPU temperature is read where the OS exposes it
    (Raspberry Pi / Linux); elsewhere it is None rather than an invented value. `machine` is a
    machine.Machine snapshot (kind, model, capabilities …); a simulated controller says so."""
    temperature = None
    try:
        with open(CPU_TEMPERATURE_FILE, encoding="ascii") as file:
            temperature = round(int(file.read().strip()) / 1000, 1)
    except (OSError, ValueError):
        pass
    disk_free = disk_free_gb = disk_total_gb = None
    try:
        usage = shutil.disk_usage(disk_path)
        if usage.total:
            disk_free = round(usage.free * 100 / usage.total, 1)
            disk_free_gb, disk_total_gb = round(usage.free / 2 ** 30, 1), round(usage.total / 2 ** 30, 1)
    except OSError:
        pass
    info = {"version": APP_VERSION, "platform": ("%s %s" % (platform.system(), platform.machine())).strip()[:60],
            "started_at": started_at, "cpu_temp_c": temperature, "disk_free_percent": disk_free,
            "disk_free_gb": disk_free_gb, "disk_total_gb": disk_total_gb, "simulated": bool(simulated)}
    if machine is not None:
        info["machine"] = machine
    if install is not None:  # an installed controller (updated by its central); None: run from the source
        info["install"] = install
    if update is not None:
        info["update"] = update
    if plugins is not None:  # its plugins and the facts their requirements need (controller/plugins.py)
        info["plugins"] = plugins
    return info


MACHINE_KINDS = ("pi", "pc", "mac", "linux", "unknown")
CAPABILITY_NAMES = ("ethernet", "wifi", "bluetooth", "zigbee", "gpio", "cec")


def clean_system_info(value, now=None):
    """Validates a controller's self-report; returns a clean copy or raises ValueError."""
    now = time.time() if now is None else now
    if not isinstance(value, dict):
        raise ValueError("Invalid controller system info")

    def number(source, key, low, high, optional=True):
        item = source.get(key)
        if item is None and optional:
            return None
        if type(item) not in (int, float) or not math.isfinite(item) or not low <= item <= high:
            raise ValueError("Invalid controller system info: %s" % key)
        return item

    def text(source, key, limit, optional=True):
        item = source.get(key)
        if item is None and optional:
            return None
        if not isinstance(item, str) or not 0 < len(item) <= limit or any(ord(char) < 32 for char in item):
            raise ValueError("Invalid controller system info: %s" % key)
        return item

    for key, limit in (("version", 40), ("platform", 60)):
        text(value, key, limit, False)
    if type(value.get("simulated", False)) is not bool:
        raise ValueError("Invalid controller system info: simulated")
    clean = {"version": value["version"], "platform": value["platform"],
             "started_at": number(value, "started_at", 0, now + 300, False),
             "cpu_temp_c": number(value, "cpu_temp_c", -40, 150),
             "disk_free_percent": number(value, "disk_free_percent", 0, 100),
             "disk_free_gb": number(value, "disk_free_gb", 0, 10 ** 6),
             "disk_total_gb": number(value, "disk_total_gb", 0, 10 ** 6),
             "simulated": value.get("simulated", False)}
    install = value.get("install")
    if install is not None:
        if not isinstance(install, dict):
            raise ValueError("Invalid controller system info: install")
        clean["install"] = {"platform": text(install, "platform", 20), "runtime": text(install, "runtime", 20),
                            "signed_only": install.get("signed_only") is True}  # absent: from before signing
    update = value.get("update")
    if update is not None:
        if not isinstance(update, dict) or update.get("state") not in UPDATE_STATES:
            raise ValueError("Invalid controller system info: update")
        clean["update"] = {"state": update["state"], "version": text(update, "version", 40),
                           "progress": number(update, "progress", 0, 100), "error": text(update, "error", 40)}
        log = update.get("log")
        if log is not None:
            # The end of the controller's own log after a failed update: lines, no other control characters.
            if not isinstance(log, str) or len(log) > 4000 or any(ord(char) < 32 and char != "\n" for char in log):
                raise ValueError("Invalid controller system info: update log")
            clean["update"]["log"] = log
    machine = value.get("machine")
    if machine is not None:
        if not isinstance(machine, dict) or machine.get("kind") not in MACHINE_KINDS:
            raise ValueError("Invalid controller system info: machine")
        caps = machine.get("capabilities")
        if not isinstance(caps, dict) or set(caps) - set(CAPABILITY_NAMES)                 or any(item is not None and type(item) is not bool for item in caps.values()):
            raise ValueError("Invalid controller system info: capabilities")
        address = text(machine, "local_ip", 45)
        if address is not None:
            try:
                ipaddress.ip_address(address)
            except ValueError:
                raise ValueError("Invalid controller system info: local_ip")
        clean["machine"] = {
            "kind": machine["kind"], "model": text(machine, "model", 80), "os": text(machine, "os", 60),
            "arch": text(machine, "arch", 20), "booted_at": number(machine, "booted_at", 0, now + 300),
            "memory_total_mb": number(machine, "memory_total_mb", 0, 10 ** 8),
            "memory_available_mb": number(machine, "memory_available_mb", 0, 10 ** 8),
            "local_ip": address,
            "capabilities": {name: caps.get(name) for name in CAPABILITY_NAMES},
        }
    found = value.get("plugins")
    if found is not None:
        clean["plugins"] = clean_plugins(found, text, number)
    return clean


def clean_plugins(value, text, number):
    """A controller's plugin report (controller/plugins.Store.report), checked."""
    import re
    if not isinstance(value, dict) or type(value.get("protocol")) is not int:
        raise ValueError("Invalid controller system info: plugins")
    plugin_id = re.compile(r"[a-z][a-z0-9-]{1,39}")
    installed, busy = value.get("installed") or {}, value.get("busy") or {}
    if not isinstance(installed, dict) or not isinstance(busy, dict) or len(installed) > 50 or len(busy) > 50:
        raise ValueError("Invalid controller system info: plugins")
    clean = {"protocol": value["protocol"], "installed": {}, "busy": {}}
    for pid, item in installed.items():
        if not plugin_id.fullmatch(str(pid)) or not isinstance(item, dict) or type(item.get("version")) is not int \
                or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256"))):
            raise ValueError("Invalid controller system info: plugins")
        clean["installed"][pid] = {"version": item["version"], "sha256": item["sha256"]}
    for pid, item in busy.items():
        if not plugin_id.fullmatch(str(pid)) or not isinstance(item, dict) \
                or item.get("state") not in ("downloading", "installing", "failed"):
            raise ValueError("Invalid controller system info: plugins")
        clean["busy"][pid] = {"state": item["state"], "progress": number(item, "progress", 0, 100),
                              "error": text(item, "error", 40)}
    facts = value.get("facts") or {}
    if not isinstance(facts, dict) or facts.get("os") not in (None, "darwin", "linux", "win32"):
        raise ValueError("Invalid controller system info: plugins")
    clean["facts"] = {"os": facts.get("os"), "os_version": text(facts, "os_version", 20),
                      "machine": text(facts, "machine", 10), "memory_gb": number(facts, "memory_gb", 0, 10 ** 5),
                      "python": text(facts, "python", 10)}
    return clean


def lan_address(value):
    """Validates an opt-in LAN address for DEV testing: a private, non-loopback IPv4 address."""
    address = ipaddress.ip_address(value)
    if address.version != 4 or not address.is_private or address.is_loopback or address.is_unspecified \
            or address.is_link_local:
        raise ValueError("--lan-address must be a private LAN IPv4 address, e.g. 192.168.0.10")
    return str(address)


def local_or_private_client(address):
    """Requests are only served to this machine and to private (LAN) addresses."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    return parsed.is_loopback or (parsed.is_private and not parsed.is_link_local)


def load_config(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


CLOCK_FROM, CLOCK_TO = 1_766_000_000, 4_102_444_800  # the end of 2025 .. 2100


def set_timezone(path, name):
    """The installed home's time zone, chosen in its browser setup: kept in a file, as the service may not change the
    machine's own. False when the system does not know this name."""
    if not isinstance(name, str) or name not in available_timezones():
        return False
    temporary = Path(str(path) + ".new")
    temporary.write_text(name, encoding="utf-8")
    temporary.replace(path)
    return apply_timezone(path)


def apply_timezone(path):
    try:
        name = Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return False
    if name not in available_timezones() or not hasattr(time, "tzset"):
        return False
    if os.environ.get("TZ") != name:
        os.environ["TZ"] = name
        time.tzset()
    return True


def follow_timezone(path):
    """This process runs by the home's time zone, also when it is chosen later (by the central, another process)."""
    def watch():
        while True:
            time.sleep(10)
            apply_timezone(path)
    apply_timezone(path)
    threading.Thread(target=watch, name="timezone", daemon=True).start()


def correct_clock(now, synchronised=Path("/run/systemd/timesync/synchronized"), set_clock=None):
    """An installed home without internet: a Raspberry Pi forgets the time without power, so it takes it from its admin's
    browser. Never when the machine has the time from the internet, and only a time that is possible. True when changed."""
    if isinstance(now, bool) or not isinstance(now, (int, float)) or not CLOCK_FROM < now < CLOCK_TO or synchronised.exists():
        return False
    if abs(time.time() - now) < 60:
        return False
    try:
        (set_clock or (lambda value: time.clock_settime(time.CLOCK_REALTIME, value)))(now)
    except (OSError, AttributeError):  # not allowed here (a development setup), or no such call (Windows)
        return False
    return True


def timezone_path(config_path, config):
    return Path(config_path).resolve().parent / config.get("data_dir", ".") / "timezone"


def local_url(url):
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost") or parsed.username or parsed.password:
        raise ValueError("DEV mode only permits localhost HTTP URLs")
    return url.rstrip("/")


def request(url, data=None, timeout=2, headers=None):
    body = None if data is None else json.dumps(data).encode()
    request_headers = {"Content-Type": "application/json"}
    request_headers.update(headers or {})
    req = urllib.request.Request(local_url(url), data=body, headers=request_headers)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


class Handler(BaseHTTPRequestHandler):
    # Host names this server answers to; a LAN address is added only when explicitly enabled.
    allowed_hosts = frozenset({"localhost", "127.0.0.1"})

    def log_message(self, format, *args):
        print("%s - %s" % (self.address_string(), format % args), flush=True)

    def host_allowed(self, host):
        return host in self.allowed_hosts

    def allowed(self):
        host = self.headers.get("Host", "").split(":")[0].lower()
        origin = self.headers.get("Origin")
        if not self.host_allowed(host) or not local_or_private_client(self.client_address[0]):
            return False
        if origin:
            parsed = urlparse(origin)
            if parsed.scheme != "http" or parsed.netloc.lower() != self.headers.get("Host", "").lower():
                return False
        return True

    def read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Content-Type must be application/json")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 65536:
            raise ValueError("Invalid request length")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        return data

    def send(self, code, payload, content_type="application/json; charset=utf-8", headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if isinstance(payload, (dict, list)) else payload
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            self.close_connection = True  # the browser went away (a page closed) before the answer: nobody to tell

    def do_GET(self):
        if not self.allowed():
            return self.send(403, {"error": "Only same-origin local requests are allowed"})
        self.handle_get()

    def do_POST(self):
        if not self.allowed():
            return self.send(403, {"error": "Only same-origin local requests are allowed"})
        try:
            self.handle_post(self.read_json())
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
            self.send(400, {"error": str(error)})


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(port, handler, initialize=None, addresses=("127.0.0.1",)):
    """Serves on each given address (localhost first); never on all interfaces. A LAN address the machine no longer
    has (a laptop on another network) is left out, told in the log: the others still serve."""
    servers = []
    for address in addresses:
        try:
            servers.append(LocalServer((address, int(port)), handler))
        except OSError as error:
            if error.errno != errno.EADDRNOTAVAIL or not servers:
                for server in servers:
                    server.server_close()
                raise
            print("not serving on %s:%s: this machine has no such address now (%s)" % (address, port, error), flush=True)
    try:
        if initialize:
            initialize()
        for extra in servers[1:]:
            threading.Thread(target=extra.serve_forever, daemon=True).start()
        for server in servers:
            print("DEV server listening on http://%s:%s" % (server.server_address[0], server.server_port), flush=True)
        servers[0].serve_forever()
    finally:
        for server in servers:
            server.server_close()
