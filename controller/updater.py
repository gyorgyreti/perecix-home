"""Updates of an installed controller, from its central, without anyone at the machine.

The installed layout (made by the installer, see pairing.py):

    <dir>/releases/<version>/app/        the controller's files of one release, with its VERSION
    <dir>/releases/<version>/runtime     which runtime it runs on
    <dir>/runtimes/<id>/venv/            Python and the dependencies (only rebuilt when they change)
    <dir>/current, previous, pending     the release to start, the one before, an unconfirmed switch
    <dir>/run.sh                         what the service starts: the current release; back to the
                                         previous one when a new release does not come up

How an update goes: the central offers a newer version (semantic versioning, see VERSION) over the
encrypted, pinned controller link; the controller asks for the packages piece by piece over the same
link and checks their SHA-256 and the maker's signature on their contents (release_signature.py: an unsigned or
altered release is refused, whoever the central is); it unpacks them next to the running release, switches `current`,
and restarts. The new release confirms itself once it reaches the central; if it does not within
CONFIRM_SECONDS (or does not start at all), run.sh goes back to the previous release after a few tries
and the failed version is not taken again.

A controller run from the source (DEV, run.py) has nothing to install: when its central runs a newer version
and the folder it runs from has that version too (the same folder in DEV), it reloads itself to run it.
"""

import base64
import hashlib
import io
import os
import queue
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

from controller import release_signature

CONFIRM_SECONDS = 90
CHUNK_TIMEOUT = 30
RESTART_SECONDS = 3
MAX_APP_BYTES = 50 * 2 ** 20
MAX_RUNTIME_BYTES = 500 * 2 ** 20
MAX_UNPACKED_BYTES = 2 ** 30  # of one package
SEMVER = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?")


def parse_version(text):
    """"1.2.3" -> (1, 2, 3, 1); a pre-release ("1.2.3-dev") sorts before its release: (1, 2, 3, 0). None if invalid."""
    match = SEMVER.fullmatch(text or "") if isinstance(text, str) else None
    if not match:
        return None
    return int(match[1]), int(match[2]), int(match[3]), 0 if match[4] else 1


def newer(candidate, than):
    a, b = parse_version(candidate), parse_version(than)
    return a is not None and (b is None or a > b)


def read_version(folder):
    """The version in a folder's VERSION file ("0.0.0" if missing)."""
    try:
        text = (Path(folder) / "VERSION").read_text(encoding="ascii").strip()
    except OSError:
        return "0.0.0"
    return text if parse_version(text) else "0.0.0"


def install_dir():
    """The installed controller's folder (set by run.sh), or None when running from the source."""
    folder = os.environ.get("GEORGE_HOME_INSTALL_DIR")
    return Path(folder) if folder and (Path(folder) / "current").is_file() else None


def _read(path):
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _write(path, text):
    """Written whole or not at all (a power cut leaves the old file)."""
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def unpack(data, folder):
    """A package (tar.gz) into a folder; nothing may land outside it."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        if hasattr(tarfile, "data_filter"):
            archive.extractall(folder, filter="data")
        else:  # older Pythons: checked by hand
            root = folder.resolve()
            for member in archive.getmembers():
                target = (folder / member.name).resolve()
                if root not in target.parents and target != root or member.issym() or member.islnk():
                    raise ValueError("unsafe package entry: %s" % member.name)
            archive.extractall(folder)


WINDOWS = sys.platform == "win32"


def venv_python(folder):
    """A runtime's venv Python (Windows keeps it in Scripts\\)."""
    return Path(folder) / "venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def build_runtime(folder, log=print):
    """A runtime folder (python.tar.gz, wheels/, requirements-controller.txt) -> its own Python and venv."""
    folder = Path(folder)
    if (folder / "python.tar.gz").is_file():
        with tarfile.open(folder / "python.tar.gz", mode="r:gz") as archive:
            archive.extractall(folder, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        (folder / "python.tar.gz").unlink()
        # python-build-standalone: python\python.exe on Windows, python/bin/python3 elsewhere.
        python = folder / "python" / ("python.exe" if WINDOWS else "bin/python3")
    else:
        python = Path(shutil.which("python3") or sys.executable)
    # A clean environment: the running controller may have PYTHONHOME / PYTHONPATH set for its own runtime (the
    # macOS app does), and the new runtime's pip would then see that one and install nothing here.
    env = {name: value for name, value in os.environ.items()
           if name not in ("PYTHONHOME", "PYTHONPATH", "GEORGE_HOME_BLUETOOTH", "VIRTUAL_ENV")}
    subprocess.run([str(python), "-m", "venv", str(folder / "venv")], check=True, capture_output=True, env=env)
    pip = [str(venv_python(folder)), "-m", "pip", "install", "--quiet"]
    if (folder / "wheels").is_dir():
        pip += ["--no-index", "--find-links", str(folder / "wheels")]
    subprocess.run(pip + ["-r", str(folder / "requirements-controller.txt")], check=True, capture_output=True, env=env)
    # Checked, not trusted: the controller must be able to start on it.
    subprocess.run([str(venv_python(folder)), "-c", "import websockets, cryptography"],
                   check=True, capture_output=True, env=env)
    shutil.rmtree(folder / "wheels", ignore_errors=True)


LOG_TAIL_LINES = 40
LOG_TAIL_CHARS = 4000
# For the admin's view of a controller: a longer end of its log.
REPORT_TAIL_LINES = 200
REPORT_TAIL_CHARS = 20000
# Anything that looks like a key, secret, token or password in a log line is masked before it leaves.
SECRET_IN_LOG = re.compile(r"""((?:local_?key|key|secret|token|password)["']?\s*[:=]\s*["']?)[^\s"',}]{6,}""",
                           re.IGNORECASE)


def log_tail(path, lines_wanted=LOG_TAIL_LINES, chars=LOG_TAIL_CHARS):
    """The end of the controller's log (what the failed release printed), for the central: nobody has to
    look on the machine itself. Anything that looks like a key, secret or token is masked."""
    try:
        with open(path, "rb") as file:
            file.seek(0, 2)
            file.seek(max(0, file.tell() - 64 * 1024))
            lines = file.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    text = "\n".join(SECRET_IN_LOG.sub(r"\1***", line.replace("\t", "    ")) for line in lines[-lines_wanted:])
    return "".join(char for char in text if char == "\n" or ord(char) >= 32)[-chars:] or None


def runtime_ready(folder):
    """A runtime that is complete: built here and finished (".ready"), or the installer's own. One built
    elsewhere and moved (0.9.7 and before built it in a ".partial" folder) has a venv pointing nowhere."""
    folder = Path(folder)
    if (folder / ".ready").is_file():
        return True
    config = _read(folder / "venv" / "pyvenv.cfg")
    return bool(config) and ".partial" not in config


class Updater:
    """The update side of one controller. `exit(code)` ends the process (the service starts it again)."""

    def __init__(self, version, log=print, exit=os._exit, directory=None, build=build_runtime, reload=None, source=None,
                 keys=None):
        self.version, self.log, self.exit, self.build, self.reload = version, log, exit, build, reload
        self.dir = Path(directory) if directory is not None else install_dir()
        self.source = Path(source) if source is not None else Path(__file__).resolve().parent.parent
        # The maker's public keys: {} = signing is not turned on in this release yet, None = the list is damaged.
        self.keys = release_signature.load_keys() if keys is None else keys
        self.refused = None      # the last refusal: (version, code), told once in the log
        self.refused_offer = None  # (what was offered, code) of a refused download: not downloaded again
        self.mismatch_logged = set()
        self.status = None
        self.replies = queue.Queue()
        self.lock = threading.Lock()
        self.busy = False
        self.confirmed = threading.Event()
        if not self.dir:
            return
        rolled_back = _read(self.dir / "rolled_back")
        if rolled_back:
            # run.sh went back to this release: the new one did not come up.
            self.status = {"state": "rolled_back", "version": rolled_back, "progress": None, "error": "did_not_start",
                           "log": log_tail(self.dir / "controller.log")}
            (self.dir / "rolled_back").unlink()
            self.log("the update to %s did not come up: back on %s" % (rolled_back, version))
        if (self.dir / "pending").is_file() and _read(self.dir / "current") == version:
            threading.Thread(target=self._watch, daemon=True, name="update-confirm").start()

    # ---- what the controller reports -------------------------------------------------------------

    def recent_log(self):
        """The end of an installed controller's log for the admin's view (None when run from source)."""
        return log_tail(self.dir / "controller.log", REPORT_TAIL_LINES, REPORT_TAIL_CHARS) if self.dir else None

    def info(self):
        """For the self-report: where this controller can be updated from (None: from the source, never)."""
        if not self.dir:
            return None
        return {"platform": _read(self.dir / "platform"), "runtime": self._runtime(self.version),
                "signed_only": self.signed_only()}

    def signed_only(self):
        """Whether only a signed release is taken: from the first release on that has a key in its list."""
        return self.keys != {}

    def report(self):
        with self.lock:
            return dict(self.status) if self.status else None

    def _set(self, **status):
        with self.lock:
            self.status = status

    def _runtime(self, version):
        return _read(self.dir / "releases" / version / "runtime")

    # ---- the new release confirms itself ---------------------------------------------------------

    def _watch(self):
        if not self.confirmed.wait(CONFIRM_SECONDS):
            # run.sh counts the tries and goes back to the previous release.
            self.log("%s did not reach the central in %d s: restarting (the previous release takes over soon)"
                     % (self.version, CONFIRM_SECONDS))
            self.exit(1)

    def confirm(self):
        """Called once connected to the central: this release works."""
        if self.confirmed.is_set():
            return
        self.confirmed.set()
        if not self.dir or not (self.dir / "pending").is_file() or _read(self.dir / "current") != self.version:
            return
        (self.dir / "pending").unlink()
        self.log("running %s: the update is confirmed" % self.version)
        self._set(state="updated", version=self.version, progress=None, error=None)
        self._clean()
        self.refresh_launcher()

    def refresh_launcher(self):
        """run.sh comes with the installer; a release that changes it writes the new one (once it works) and
        restarts through it, so no machine needs a reinstall for that."""
        launcher = self.dir / "run.sh"
        if _read(launcher) == RUN_SH.strip():
            return False
        _write(launcher, RUN_SH.lstrip())
        os.chmod(launcher, 0o755)
        self.log("the launcher (run.sh) changed: restarting through the new one")
        threading.Thread(target=lambda: (time.sleep(3), self.exit(0)), daemon=True).start()
        return True

    def _clean(self):
        """Keeps the current and the previous release (and their runtimes)."""
        keep = {_read(self.dir / "current"), _read(self.dir / "previous")} - {None}
        runtimes = {self._runtime(version) for version in keep} - {None}
        for folder, kept in ((self.dir / "releases", keep), (self.dir / "runtimes", runtimes)):
            for item in folder.iterdir() if folder.is_dir() else []:
                if item.name not in kept:
                    shutil.rmtree(item, ignore_errors=True)

    # ---- an offer from the central ---------------------------------------------------------------

    def failed_versions(self):
        text = _read(self.dir / "failed_versions") or ""
        return {line.strip() for line in text.splitlines() if line.strip()}

    def offer(self, message, send):
        """{"version", "app": {"sha256", "size"}, "runtime": {"id", "sha256", "size"}, "release": the signed statement};
        downloads in the background over `send` (chunk requests); answers come through `chunk()`."""
        version = message.get("version")
        if not self.dir:
            self._follow_source(version)
            return
        if not newer(version, self.version) or version in self.failed_versions():
            return
        parts = {}
        for name, limit in (("app", MAX_APP_BYTES), ("runtime", MAX_RUNTIME_BYTES)):
            part = message.get(name)
            if not isinstance(part, dict) or type(part.get("size")) is not int or not 0 < part["size"] <= limit \
                    or not isinstance(part.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", part["sha256"]):
                return
            parts[name] = part
        if not isinstance(parts["runtime"].get("id"), str) or not re.fullmatch(r"[0-9a-f]{16}", parts["runtime"]["id"]):
            return
        with self.lock:
            if self.busy:
                return
            self.busy = True
        statement = None
        if self.signed_only():
            try:
                statement = self._signed(version, parts, message)
            except release_signature.Refused as error:
                self._refuse(version, str(error))
                return
        threading.Thread(target=self._update, args=(version, parts, send, statement), daemon=True, name="update").start()

    def _signed(self, version, parts, message):
        """The offer's signed statement, checked before anything is downloaded; Refused otherwise."""
        statement = release_signature.verify(message.get("release"), self.keys, version)
        if not runtime_ready(self.dir / "runtimes" / parts["runtime"]["id"]) \
                and _read(self.dir / "platform") not in statement["runtimes"]:
            raise release_signature.Refused("runtime_not_signed")
        if self.refused_offer and self.refused_offer[0] == self._offer_id(version, parts, statement):
            raise release_signature.Refused(self.refused_offer[1])
        return statement

    @staticmethod
    def _offer_id(version, parts, statement):
        return version, parts["app"]["sha256"], parts["runtime"]["sha256"], repr(statement)

    def _refuse(self, version, code):
        """Stays on the running release; the central (its admin's view) sees why. Offered again later: it is taken
        once it is signed."""
        if self.refused != (version, code):
            self.refused = (version, code)
            self.log("the update to %s is refused: %s" % (version, code))
        self._set(state="failed", version=version, progress=None, error=code)
        with self.lock:
            self.busy = False

    def _follow_source(self, version):
        """Run from the source: reload when the folder already has the central's newer version."""
        if self.reload is None or not newer(version, self.version):
            return
        on_disk = read_version(self.source)
        if on_disk != version:
            if version not in self.mismatch_logged:
                self.mismatch_logged.add(version)
                self.log("the central runs %s; this folder has %s, so this controller stays on %s"
                         % (version, on_disk, self.version))
            return
        self.log("the central runs %s, and so does the code in this folder: reloading (from %s)" % (version, self.version))
        self.reload()

    def chunk(self, message):
        self.replies.put(message)

    def _download(self, version, name, part, send, done, total):
        data = bytearray()
        while len(data) < part["size"]:
            send({"type": "update_chunk_request", "version": version, "part": name, "offset": len(data)})
            deadline = time.monotonic() + CHUNK_TIMEOUT
            while True:
                reply = self.replies.get(timeout=max(0.1, deadline - time.monotonic()))
                if reply.get("part") == name and reply.get("offset") == len(data):
                    break
            if reply.get("error"):
                raise RuntimeError(reply["error"])
            piece = base64.b64decode(reply.get("data") or "")
            if not piece:
                raise RuntimeError("empty_chunk")
            data += piece
            self._set(state="downloading", version=version, progress=round((done + len(data)) * 100 / total), error=None)
        if len(data) != part["size"] or hashlib.sha256(data).hexdigest() != part["sha256"]:
            raise RuntimeError("checksum")
        return bytes(data)

    def _update(self, version, parts, send, statement=None):
        runtime_id = parts["runtime"]["id"]
        have_runtime = runtime_ready(self.dir / "runtimes" / runtime_id)
        try:
            while not self.replies.empty():
                self.replies.get_nowait()
            total = parts["app"]["size"] + (0 if have_runtime else parts["runtime"]["size"])
            self.log("updating %s -> %s (%d kB to download)" % (self.version, version, total // 1024))
            self._set(state="downloading", version=version, progress=0, error=None)
            app = self._download(version, "app", parts["app"], send, 0, total)
            runtime = None if have_runtime else self._download(version, "runtime", parts["runtime"], send, len(app), total)
            self._set(state="installing", version=version, progress=None, error=None)
            if statement is not None:  # both, before a byte of either is written
                release_signature.check_app(statement, app, MAX_UNPACKED_BYTES)
                if runtime is not None:
                    release_signature.check_runtime(statement, _read(self.dir / "platform"), runtime, MAX_UNPACKED_BYTES)
            if runtime is not None:
                # Built where it stays: a venv names its Python by absolute path, so it cannot be moved after.
                final = self.dir / "runtimes" / runtime_id
                shutil.rmtree(final, ignore_errors=True)
                unpack(runtime, final)
                self.build(final, self.log)
                _write(final / ".ready", runtime_id)
            partial = self.dir / "releases" / (version + ".partial")
            shutil.rmtree(partial, ignore_errors=True)
            unpack(app, partial)
            if read_version(partial / "app") != version:
                raise RuntimeError("wrong_version")
            _write(partial / "runtime", runtime_id)
            shutil.rmtree(self.dir / "releases" / version, ignore_errors=True)
            os.replace(partial, self.dir / "releases" / version)
            # The switch: run.sh starts `current`; `pending` until the new release confirms itself.
            _write(self.dir / "previous", self.version)
            _write(self.dir / "pending", "0")
            _write(self.dir / "current", version)
            self._set(state="restarting", version=version, progress=None, error=None)
            self.log("%s installed: restarting into it" % version)
        except release_signature.Refused as error:
            self.refused_offer = self._offer_id(version, parts, statement), str(error)
            self._refuse(version, str(error))
            return
        except (OSError, ValueError, RuntimeError, queue.Empty, tarfile.TarError, subprocess.CalledProcessError) as error:
            code = str(error) if isinstance(error, RuntimeError) else "timeout" if isinstance(error, queue.Empty) \
                else "install_failed"
            self.log("the update to %s failed: %s" % (version, error or code))
            self._set(state="failed", version=version, progress=None, error=code[:40])
            with self.lock:
                self.busy = False
            return
        time.sleep(RESTART_SECONDS)  # the next heartbeat tells the central
        self.exit(0)


# What the service starts. Kept small and stable: it is written by the installer, not by updates.
RUN_SH = r"""#!/bin/sh
# Starts the current George Home controller release. A new release that does not confirm itself (it does
# not start, or does not reach the central) is tried 3 times, then the previous release starts again.
# On macOS the controller runs inside a small "George Home" app (made here, signed ad hoc): the system lets
# a background program use Bluetooth only with a usage text in its app, and asks the user once.
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
CURRENT="$(cat current)"
if [ -f pending ] && [ -f previous ]; then
  TRIES=$(( $(cat pending) + 1 ))
  if [ "$TRIES" -gt 3 ]; then
    echo "$CURRENT" >> failed_versions
    echo "$CURRENT" > rolled_back
    cp previous current
    rm -f pending
    CURRENT="$(cat current)"
  else
    echo "$TRIES" > pending
  fi
fi
RUNTIME="$(cat "releases/$CURRENT/runtime")"
PY="runtimes/$RUNTIME/venv/bin/python"
export GEORGE_HOME_INSTALL_DIR="$DIR"
if [ "$(uname -s)" = "Darwin" ]; then
  # The real Python binary, its home and the venv's packages (the app's copy of the binary needs them).
  BIN="$("$PY" -c 'import os, sys; print(os.path.realpath(sys.executable))')"
  HOME_DIR="$("$PY" -c 'import sys; print(sys.base_prefix)')"
  SITE="$("$PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
  APP="$DIR/GeorgeHome.app"
  if ! cmp -s "$BIN" "$APP/Contents/MacOS/GeorgeHome" || [ "$(readlink "$APP/Contents/lib")" != "$HOME_DIR/lib" ]; then
    rm -rf "$APP"
    mkdir -p "$APP/Contents/MacOS"
    cp "$BIN" "$APP/Contents/MacOS/GeorgeHome"
    ln -s "$HOME_DIR/lib" "$APP/Contents/lib"
    cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleIdentifier</key><string>hu.georgehome.controller</string>
  <key>CFBundleName</key><string>George Home</string>
  <key>CFBundleDisplayName</key><string>George Home</string>
  <key>CFBundleExecutable</key><string>GeorgeHome</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
  <key>NSBluetoothAlwaysUsageDescription</key><string>The George Home controller reaches nearby devices over Bluetooth (e.g. an LED strip, a thermometer).</string>
</dict></plist>
PLIST
    mkdir -p "$APP/Contents/Resources/hu.lproj"
    cat > "$APP/Contents/Resources/hu.lproj/InfoPlist.strings" <<STRINGS
"NSBluetoothAlwaysUsageDescription" = "A George Home vezérlő Bluetooth-on éri el a közeli eszközöket (pl. LED-szalag, hőmérő).";
STRINGS
    codesign --force --sign - "$APP" >/dev/null 2>&1 || true
  fi
  # Only if the app's Python works (it finds its libraries and packages); otherwise as before, without Bluetooth.
  if PYTHONHOME="$HOME_DIR" PYTHONPATH="$SITE" "$APP/Contents/MacOS/GeorgeHome" -c 'import websockets, cryptography' 2>/dev/null; then
    # The controller uses Bluetooth only when this is set: outside the app macOS would stop it at once.
    export PYTHONHOME="$HOME_DIR" PYTHONPATH="$SITE" GEORGE_HOME_BLUETOOTH=1
    exec "$APP/Contents/MacOS/GeorgeHome" "releases/$CURRENT/app/edge.py" --config "$DIR/config.json" --id "$(cat edge-id)"
  fi
  echo "the George Home app wrapper did not start Python; running without it"
fi
exec "$PY" "releases/$CURRENT/app/edge.py" --config "$DIR/config.json" --id "$(cat edge-id)"
"""


# What starts the controller on Windows (a logon task runs it, hidden). Kept small and stable like run.sh: written by
# the installer, not by updates. The same three tries before the previous release starts again; and since Windows
# has no launchd or systemd to start it again, it starts the controller again itself whenever it ends (an update
# ends it on purpose). Its output goes to controller.log through cmd (PowerShell 5 would write UTF-16 there).
RUN_PS1 = r"""# Starts the current George Home controller release, and again whenever it ends.
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Dir
$env:GEORGE_HOME_INSTALL_DIR = $Dir
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONUTF8 = '1'
function Read-Text($Name) { (Get-Content -LiteralPath (Join-Path $Dir $Name) -Raw).Trim() }
function Write-Text($Name, $Text) { [IO.File]::WriteAllText((Join-Path $Dir $Name), [string]$Text) }
while ($true) {
  $Current = Read-Text 'current'
  if ((Test-Path -LiteralPath (Join-Path $Dir 'pending')) -and (Test-Path -LiteralPath (Join-Path $Dir 'previous'))) {
    $Tries = [int](Read-Text 'pending') + 1
    if ($Tries -gt 3) {
      [IO.File]::AppendAllText((Join-Path $Dir 'failed_versions'), "$Current`n")
      Write-Text 'rolled_back' $Current
      Write-Text 'current' (Read-Text 'previous')
      Remove-Item -LiteralPath (Join-Path $Dir 'pending') -Force
      $Current = Read-Text 'current'
    } else {
      Write-Text 'pending' $Tries
    }
  }
  $Runtime = Read-Text "releases\$Current\runtime"
  $Python = Join-Path $Dir "runtimes\$Runtime\venv\Scripts\python.exe"
  $Edge = Join-Path $Dir "releases\$Current\app\edge.py"
  $Id = Read-Text 'edge-id'
  & cmd.exe /d /c "`"`"$Python`" `"$Edge`" --config `"$Dir\config.json`" --id $Id >> `"$Dir\controller.log`" 2>&1`""
  Start-Sleep -Seconds 5
}
"""
