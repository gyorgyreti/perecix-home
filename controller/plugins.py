"""Plugins (bővítmények): optional add-ons that travel through Perecix Home's own release and update channel, installed
only where they are turned on (docs/dev/plugins.md). A plugin, a mod, extra packages, an
outside program: every kind goes this one way; nothing is ever fetched from its maker at run time.

This module is shared by the central and the controllers (it ships with the controller, pairing.APP_FILES):

- **The definition** (`plugins/<id>/plugin.json`, checked by `check`): what it is, what it gives, where it runs,
  how important it is, what it needs (`requires`), its licence, its build-time sources.
- **Requirements** (`problems`): a controller's facts (operating system, machine, memory, disk, hardware, the
  Perecix Home version, the plugins it has) against a definition: the reasons it cannot run there, in words' codes.
- **A controller's own plugins** (`Store`): a package offered by the central is asked for piece by piece, its
  SHA-256 checked, unpacked beside the others and switched to at once; removed when it is turned off.
"""

import base64
import hashlib
import io
import json
import os
import platform
import re
import shutil
import sys
import tarfile
import threading
import time
from contextlib import closing
from pathlib import Path

PROTOCOL = 1                # the plugin messages a controller understands (told in its heartbeat)
CHUNK_BYTES = 512 * 1024
CHUNK_TIMEOUT = 30
MAX_PACKAGE_BYTES = 600 * 2 ** 20
ID = re.compile(r"[a-z][a-z0-9-]{1,39}")
KINDS = ("program", "python", "data", "mod")
CRITICALITY = ("essential", "optional")
RUNS_ON = ("central", "where_needed", "every_controller")
STAGES = ("stable", "experimental", "deprecated")
ACCESS = ("internet", "local_network", "files", "runs_program", "own_code", "microphone")
HARDWARE = ("bluetooth", "microphone", "speaker", "gpu", "zigbee", "gpio")
PROVIDES = ("ai_provider", "driver", "voice", "speech", "tts", "test")
PYTHON = "3.11"  # the controllers' Python: a `python` plugin's packages are built for it
PLATFORMS = ("macos-arm64", "macos-x64", "linux-arm64", "linux-x64", "windows-x64")
OS_NAMES = ("darwin", "linux", "win32")
SETTING_TYPES = ("string", "number", "integer", "boolean", "enum")
STATES = ("downloading", "installing", "failed")


class PluginError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail


# ---- versions ---------------------------------------------------------------------------------------------------------

def version_tuple(text):
    numbers = re.findall(r"\d+", str(text or ""))
    return tuple(int(number) for number in numbers[:3]) + (0,) * (3 - len(numbers[:3]))


def satisfies(have, wanted):
    """Whether a version meets a requirement: "*", ">=1.2", "<2", ">=10,<12" (comma: all of them)."""
    if wanted in (None, "", "*"):
        return True
    if have is None:
        return False
    for part in str(wanted).split(","):
        match = re.fullmatch(r"\s*(>=|<=|>|<|==)?\s*([\d.]+)\s*", part)
        if not match:
            return False
        sign, number = match.group(1) or ">=", version_tuple(match.group(2))
        mine = version_tuple(have)
        if not {">=": mine >= number, "<=": mine <= number, ">": mine > number, "<": mine < number,
                "==": mine == number}[sign]:
            return False
    return True


# ---- the definition ---------------------------------------------------------------------------------------------------

def load(root):
    """Every plugin definition under `root` ({id: definition}); a folder without plugin.json is skipped."""
    found = {}
    root = Path(root)
    if not root.is_dir():
        return found
    for path in sorted(root.glob("*/plugin.json")):
        try:
            definition = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(definition, dict) and definition.get("id") == path.parent.name:
            definition["_folder"] = str(path.parent)
            strings = path.parent / "strings.hu.json"
            try:
                definition["_hu"] = json.loads(strings.read_text(encoding="utf-8")) if strings.is_file() else {}
            except ValueError:
                definition["_hu"] = {}
            packages = path.parent / "packages.json"
            try:
                definition["_packages"] = json.loads(packages.read_text(encoding="utf-8")) if packages.is_file() else {}
            except ValueError:
                definition["_packages"] = {}
            found[definition["id"]] = definition
    return found


def check(definition, others=None):
    """The problems of one definition (empty: it is right). `others`: every definition (for references)."""
    problems = []
    others = others or {}

    def wrong(text):
        problems.append(text)

    if not isinstance(definition, dict):
        return ["plugin.json is not an object"]
    pid = definition.get("id")
    if not isinstance(pid, str) or not ID.fullmatch(pid):
        wrong("id: lower-case letters, digits and -, 2-40 characters")
    for key in ("name", "description"):
        if not isinstance(definition.get(key), str) or not 0 < len(definition[key]) <= (60 if key == "name" else 400):
            wrong("%s: an English text" % key)
    hu = definition.get("_hu") or {}
    for key in ("name", "description"):
        if not isinstance(hu.get(key), str) or not hu[key].strip():
            wrong("strings.hu.json: %s in Hungarian" % key)
    if type(definition.get("version")) is not int or definition["version"] < 1:
        wrong("version: a whole number from 1")
    kinds = definition.get("kind")
    if not isinstance(kinds, list) or not kinds or any(kind not in KINDS for kind in kinds):
        wrong("kind: a list of %s" % ", ".join(KINDS))
    provides = definition.get("provides")
    if not isinstance(provides, dict) or not provides or any(key not in PROVIDES for key in provides):
        wrong("provides: what it gives (%s)" % ", ".join(PROVIDES))
    if definition.get("criticality") not in CRITICALITY:
        wrong("criticality: essential or optional")
    if definition.get("runs_on") not in RUNS_ON:
        wrong("runs_on: %s" % ", ".join(RUNS_ON))
    if definition.get("stage", "stable") not in STAGES:
        wrong("stage: %s" % ", ".join(STAGES))
    access = definition.get("access", [])
    if not isinstance(access, list) or any(item not in ACCESS for item in access):
        wrong("access: a list of %s" % ", ".join(ACCESS))
    licence = definition.get("licence")
    if not isinstance(licence, dict) or not isinstance(licence.get("name"), str) or type(licence.get("accept")) is not bool:
        wrong("licence: {name, file, accept}")
    elif licence.get("file"):
        if not (Path(definition.get("_folder", ".")) / licence["file"]).is_file():
            wrong("licence: its file %s is missing" % licence["file"])
    requires = definition.get("requires", {})
    if not isinstance(requires, dict):
        wrong("requires: an object")
        requires = {}
    for name, wanted in (requires.get("os") or {}).items():
        if name not in OS_NAMES or not isinstance(wanted, str):
            wrong("requires.os: {darwin|linux|win32: version}")
    if any(item not in ("arm64", "x64") for item in requires.get("machine") or []):
        wrong("requires.machine: arm64, x64")
    if requires.get("app") is not None and not isinstance(requires["app"], str):
        wrong("requires.app: a version requirement")
    for name in (requires.get("plugins") or {}):
        if name == pid:
            wrong("requires.plugins: not itself")
        elif others and name not in others:
            wrong("requires.plugins: %s does not exist" % name)
    resources = requires.get("resources") or {}
    if any(key not in ("memory_gb", "disk_gb") or type(value) not in (int, float) or value < 0 for key, value in resources.items()):
        wrong("requires.resources: memory_gb, disk_gb")
    if any(item not in HARDWARE for item in requires.get("hardware") or []):
        wrong("requires.hardware: %s" % ", ".join(HARDWARE))
    if requires.get("network") not in (None, "internet"):
        wrong("requires.network: internet or nothing")
    conflicts = definition.get("conflicts", [])
    if not isinstance(conflicts, list) or pid in conflicts:
        wrong("conflicts: a list of other plugins")
    if others and pid:
        if _cycle(pid, others):
            wrong("requires.plugins: a cycle")
        for name in conflicts if isinstance(conflicts, list) else []:
            if name in ((requires.get("plugins") or {})):
                wrong("conflicts: %s is also required" % name)
    for key, setting in (definition.get("settings") or {}).items():
        if not isinstance(setting, dict) or setting.get("type") not in SETTING_TYPES \
                or (setting["type"] == "enum" and not setting.get("values")):
            wrong("settings.%s: {type: %s, default, label, …}" % (key, "|".join(SETTING_TYPES)))
        elif not setting.get("label") or not ((definition.get("_hu") or {}).get("settings") or {}).get(key):
            wrong("settings.%s: a label in English (label) and in Hungarian (strings.hu.json settings)" % key)
    sources = definition.get("sources", {})
    if not isinstance(sources, dict):
        wrong("sources: per machine type")
    else:
        for name, items in sources.items():
            if name not in PLATFORMS and name != "any":
                wrong("sources: %s is not a machine type" % name)
            for item in items if isinstance(items, list) else [None]:
                if not isinstance(item, dict) or not (item.get("file") or (item.get("url") and re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256"))))):
                    wrong("sources.%s: {url, sha256, extract} or {file}" % name)
    return problems


def _cycle(start, others, seen=None):
    seen = seen or []
    for name in ((others.get(start) or {}).get("requires") or {}).get("plugins") or {}:
        if name in seen + [start] and name == (seen or [start])[0]:
            return True
        if name not in seen and name in others and _cycle(name, others, seen + [start]):
            return True
    return False


def needs(pid, definitions):
    """Every plugin `pid` needs, the deepest first (its own requirements and theirs)."""
    order = []

    def walk(name, path):
        for wanted in ((definitions.get(name) or {}).get("requires") or {}).get("plugins") or {}:
            if wanted not in path and wanted not in order:
                walk(wanted, path + [wanted])
                order.append(wanted)
    walk(pid, [pid])
    return order


def dependents(pid, definitions, enabled):
    """The turned-on plugins that need `pid` (it cannot be turned off while they are on)."""
    return [name for name in sorted(enabled) if name != pid and pid in needs(name, definitions)]


# ---- facts and requirements -------------------------------------------------------------------------------------------

def os_version():
    if sys.platform == "darwin":
        return platform.mac_ver()[0] or platform.release()
    if sys.platform == "win32":
        return platform.version().split(".")[0] if platform.release() == "10" else platform.release()
    return platform.release().split("-")[0]


def memory_gb():
    try:
        if sys.platform == "darwin":
            import subprocess
            return round(int(subprocess.run(["/usr/sbin/sysctl", "-n", "hw.memsize"], capture_output=True, text=True,
                                            timeout=5).stdout.strip()) / 2 ** 30, 1)
        if sys.platform.startswith("linux"):
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 2 ** 20, 1)
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("page_total", ctypes.c_ulonglong), ("page_avail", ctypes.c_ulonglong),
                            ("virtual_total", ctypes.c_ulonglong), ("virtual_avail", ctypes.c_ulonglong), ("extended", ctypes.c_ulonglong)]
            status = Status()
            status.length = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return round(status.total / 2 ** 30, 1)
    except (OSError, ValueError, AttributeError):
        pass
    return None


def machine_name():
    raw = platform.machine().lower()
    return "arm64" if raw in ("arm64", "aarch64") else "x64" if raw in ("x86_64", "amd64") else raw[:10]


def platform_name(os_name=None, machine=None):
    """Our machine type (macos-arm64, …) of an OS and machine, or None."""
    os_name, machine = os_name or sys.platform, machine or machine_name()
    os_part = {"darwin": "macos", "linux": "linux", "win32": "windows"}.get("linux" if os_name.startswith("linux") else os_name)
    found = "%s-%s" % (os_part, machine) if os_part else None
    return found if found in PLATFORMS else None


def facts():
    """What a controller tells about itself for the plugins' requirements (with its heartbeat)."""
    return {"os": "linux" if sys.platform.startswith("linux") else sys.platform, "os_version": os_version()[:20],
            "machine": machine_name(), "memory_gb": memory_gb(), "python": "%d.%d" % sys.version_info[:2]}


def problems(definition, node, enabled=()):
    """Why a plugin cannot run on a controller -> [(code, detail)] (empty: it can). `node`: {"facts", "app",
    "disk_free_gb", "hardware": {name: bool}, "plugins": installed ids, "platform"}; `enabled`: the plugins on."""
    found = []
    requires = definition.get("requires") or {}
    facts_ = node.get("facts") or {}
    wanted_os = requires.get("os")
    if wanted_os:
        if facts_.get("os") not in wanted_os:
            found.append(("os", ", ".join(sorted(wanted_os))))
        elif not satisfies(facts_.get("os_version"), wanted_os[facts_["os"]]):
            found.append(("os_version", "%s %s" % (facts_["os"], wanted_os[facts_["os"]])))
    machines = requires.get("machine")
    if machines and facts_.get("machine") not in machines:
        found.append(("machine", ", ".join(machines)))
    if not satisfies(node.get("app"), requires.get("app")):
        found.append(("app", requires.get("app")))
    if definition.get("python") and facts_.get("python") and facts_["python"] != PYTHON:
        found.append(("python", PYTHON))  # its packages are built for the controllers' Python
    packages = definition.get("_packages") or {}
    if definition.get("sources") and node.get("platform") not in packages and "any" not in packages:
        found.append(("no_package", node.get("platform") or "?"))
    resources = requires.get("resources") or {}
    memory = facts_.get("memory_gb")
    if resources.get("memory_gb") and memory is not None and memory < resources["memory_gb"]:
        found.append(("memory", "%s GB < %s GB" % (memory, resources["memory_gb"])))
    disk = node.get("disk_free_gb")
    if resources.get("disk_gb") and disk is not None and disk < resources["disk_gb"]:
        found.append(("disk", "%s GB < %s GB" % (disk, resources["disk_gb"])))
    hardware = node.get("hardware") or {}
    for name in requires.get("hardware") or []:
        if not hardware.get(name):
            found.append(("hardware", name))
    for name in (requires.get("plugins") or {}):
        if name not in enabled:
            found.append(("plugin", name))
    for name in definition.get("conflicts") or []:
        if name in enabled:
            found.append(("conflict", name))
    return found


# ---- a package --------------------------------------------------------------------------------------------------------

def package(folder, entries):
    """[(name in the package, bytes or a file Path)] -> deterministic tar.gz bytes (the same files: the same bytes)."""
    import gzip
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name, source in sorted(entries, key=lambda item: item[0]):
            data = source.read_bytes() if isinstance(source, Path) else source
            info = tarfile.TarInfo(name)
            info.size, info.mtime = len(data), 0
            info.mode = 0o755 if isinstance(source, Path) and os.access(source, os.X_OK) else 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            archive.addfile(info, io.BytesIO(data))
    return gzip.compress(raw.getvalue(), compresslevel=6, mtime=0)


def unpack(data, destination):
    """A package (its bytes, or the path of its file) into `destination`, refusing names that would leave it."""
    destination = Path(destination).resolve()
    opened = tarfile.open(name=str(data), mode="r:gz") if isinstance(data, (str, Path)) \
        else tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
    with opened as archive:
        for member in archive.getmembers():
            target = (destination / member.name).resolve()
            if destination not in target.parents and target != destination:
                raise PluginError("invalid_package", "a name outside the plugin: %s" % member.name)
            if not member.isfile():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source, open(target, "wb") as out:
                shutil.copyfileobj(source, out)
            os.chmod(target, member.mode | 0o600)


def folder_for(config_path, config, node_id):
    """Where a controller keeps its plugins (each node its own, beside its data; the central reads its node's)."""
    base = Path(config_path).resolve().parent / config.get("data_dir", ".")
    return base / "plugins" / str(node_id)


def trusted_packages(root):
    """{id: the SHA-256s of its packages} from a release's own plugins/<id>/packages.json files."""
    found = {}
    for path in sorted(Path(root).glob("plugins/*/packages.json")):
        try:
            packages = json.loads(path.read_text(encoding="utf-8"))
            found[path.parent.name] = {item["sha256"] for item in packages.values()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # unreadable: none of its packages is taken
    return found


class Store:
    """A controller's own plugins: <folder>/<id>/<sha256[:16]>/ with `current` naming the one in use."""

    def __init__(self, folder, log=print, trusted=None):
        """`trusted`: only these packages are installed (trusted_packages of a signed release); None: what the central
        offers (run from the source, or signing is not turned on yet)."""
        self.folder, self.log, self.trusted = Path(folder), log, trusted
        self.lock = threading.Lock()
        self.busy = {}       # id -> {"state", "progress", "error"}
        self.downloads = {}  # id -> {"version", "sha256", "size", "file", "digest", "received", "asked_at"}

    def installed(self):
        """{id: {"version", "sha256"}} of the plugins here (complete ones only)."""
        found = {}
        if not self.folder.is_dir():
            return found
        for path in sorted(self.folder.iterdir()):
            current = path / "current"
            try:
                record = json.loads(current.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if (path / record.get("dir", "")).is_dir():
                found[path.name] = {"version": record.get("version"), "sha256": record.get("sha256")}
        return found

    def path(self, pid):
        """The folder of a plugin in use here, or None."""
        try:
            record = json.loads((self.folder / pid / "current").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        found = self.folder / pid / record.get("dir", "")
        return found if record.get("dir") and found.is_dir() else None

    def report(self):
        """What the controller tells the central (its heartbeat's system.plugins)."""
        with self.lock:
            busy = {pid: dict(state) for pid, state in self.busy.items()}
        return {"protocol": PROTOCOL, "installed": self.installed(), "busy": busy, "facts": facts()}

    def offer(self, message, send):
        """The central offers a package ({"id", "version", "sha256", "size"}): it is asked for piece by piece."""
        pid, sha, size, version = message.get("id"), message.get("sha256"), message.get("size"), message.get("version")
        if not isinstance(pid, str) or not ID.fullmatch(pid) or not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha) \
                or type(size) is not int or not 0 < size <= MAX_PACKAGE_BYTES or type(version) is not int:
            return
        if (self.installed().get(pid) or {}).get("sha256") == sha:
            return
        if self.trusted is not None and sha not in self.trusted.get(pid, ()):
            # Not from this controller's own release (or it is still to be updated to the one that has it).
            if (self.busy.get(pid) or {}).get("error") != "not_signed":
                self.log("plugin %s: refused, the package %s is not in this signed release" % (pid, sha[:16]))
            with self.lock:
                self.busy[pid] = {"state": "failed", "progress": None, "error": "not_signed"}
            return
        with self.lock:
            if (self.downloads.get(pid) or {}).get("sha256") == sha:
                return  # already coming
            # The pieces go into a file beside the plugin (a model may be hundreds of MB), hashed as they come.
            (self.folder / pid).mkdir(parents=True, exist_ok=True)
            partial = self.folder / pid / (".download-" + sha[:16])
            self.downloads[pid] = {"version": version, "sha256": sha, "size": size, "file": open(partial, "wb"),
                                   "path": partial, "digest": hashlib.sha256(), "received": 0,
                                   "asked_at": time.monotonic(), "send": send}
            self.busy[pid] = {"state": "downloading", "progress": 0, "error": None}
        self.log("plugin %s: downloading %d bytes" % (pid, size))
        send({"type": "plugin_chunk_request", "id": pid, "sha256": sha, "offset": 0})

    def chunk(self, message):
        """A piece of a package; the last one checks it and installs it."""
        pid = message.get("id")
        with self.lock:
            download = self.downloads.get(pid)
        if download is None or message.get("sha256") != download["sha256"] or message.get("offset") != download["received"]:
            return
        if message.get("error") or not isinstance(message.get("data"), str):
            self._failed(pid, message.get("error") or "invalid_chunk")
            return
        try:
            data = base64.b64decode(message["data"], validate=True)
        except ValueError:
            self._failed(pid, "invalid_chunk")
            return
        with self.lock:
            download["file"].write(data)
            download["digest"].update(data)
            download["received"] += len(data)
            download["asked_at"] = time.monotonic()
            received, size = download["received"], download["size"]
            self.busy[pid] = {"state": "downloading", "progress": round(100 * received / size), "error": None}
        if received < size:
            download["send"]({"type": "plugin_chunk_request", "id": pid, "sha256": download["sha256"], "offset": received})
            return
        download["file"].close()
        with self.lock:
            self.downloads.pop(pid, None)
            self.busy[pid] = {"state": "installing", "progress": 100, "error": None}
        if download["digest"].hexdigest() != download["sha256"]:
            download["path"].unlink(missing_ok=True)
            self._failed(pid, "checksum")
            return
        threading.Thread(target=self._install, args=(pid, download["version"], download["sha256"], download["path"]),
                         daemon=True).start()

    def _install(self, pid, version, sha, data):
        try:
            self.install(pid, version, sha, data)
            with self.lock:
                self.busy.pop(pid, None)
            self.log("plugin %s: installed (%s)" % (pid, sha[:16]))
        except (PluginError, OSError, tarfile.TarError) as error:
            self._failed(pid, getattr(error, "code", "install_failed"))
            self.log("plugin %s: could not be installed (%s)" % (pid, error))

    def install(self, pid, version, sha, data):
        """`data`: the package's bytes, or its downloaded file (already hashed piece by piece; removed after)."""
        if isinstance(data, Path):
            try:
                return self._install_from(pid, version, sha, data)
            finally:
                data.unlink(missing_ok=True)
        if len(data) > MAX_PACKAGE_BYTES or hashlib.sha256(data).hexdigest() != sha:
            raise PluginError("checksum", "the package's SHA-256 does not match")
        return self._install_from(pid, version, sha, data)

    def _install_from(self, pid, version, sha, data):
        name = sha[:16]
        root = self.folder / pid
        staging = root / (".staging-" + name)
        if staging.exists():
            shutil.rmtree(staging)
        unpack(data, staging)
        final = root / name
        if final.exists():
            shutil.rmtree(final)
        staging.replace(final)
        (root / "current.tmp").write_text(json.dumps({"dir": name, "version": version, "sha256": sha}), encoding="utf-8")
        (root / "current.tmp").replace(root / "current")
        for old in root.iterdir():  # the previous version goes once the new one is in use
            if old.is_dir() and old.name != name:
                shutil.rmtree(old, ignore_errors=True)

    def _failed(self, pid, code):
        with self.lock:
            download = self.downloads.pop(pid, None)
            self.busy[pid] = {"state": "failed", "progress": None, "error": str(code)[:40]}
        self._discard(download)

    @staticmethod
    def _discard(download):
        """A download given up: its file closed and removed."""
        if download and download.get("file"):
            download["file"].close()
            download["path"].unlink(missing_ok=True)

    def stalled(self):
        """A download that waited too long for its next piece is given up (the central offers it again)."""
        with self.lock:
            late = [pid for pid, item in self.downloads.items() if time.monotonic() - item["asked_at"] > CHUNK_TIMEOUT]
        for pid in late:
            self._failed(pid, "timeout")

    def remove(self, pid):
        """A plugin turned off: its files go."""
        if not isinstance(pid, str) or not ID.fullmatch(pid):
            return
        with self.lock:
            download = self.downloads.pop(pid, None)
            self.busy.pop(pid, None)
        self._discard(download)
        root = self.folder / pid
        if root.exists():
            shutil.rmtree(root, ignore_errors=True)
            self.log("plugin %s: removed" % pid)


def essential_missing(db_path, folder):
    """The turned-on essential plugins this controller lacks (from its copy of the central's data): a controller
    missing one does not take the central role while another has them all."""
    import sqlite3
    try:
        with closing(sqlite3.connect("file:%s?mode=ro" % Path(db_path).as_posix(), uri=True)) as db:
            wanted = [row[0] for row in db.execute("SELECT id FROM plugin_state WHERE enabled = 1 AND essential = 1")]
    except sqlite3.Error:  # no copy, or one from before plugins
        return []
    have = Store(folder).installed()
    return sorted(pid for pid in wanted if pid not in have)


def activate_python(path):
    """A `python` plugin's packages made importable in this process (its `site-packages`, if any)."""
    if path is None:
        return False
    site = Path(path) / "site-packages"
    if site.is_dir() and str(site) not in sys.path:
        sys.path.insert(0, str(site))
    return site.is_dir()
