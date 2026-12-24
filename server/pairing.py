"""Adding a controller on another machine (a Mac, a PC, a Pi): pairing code, installer, encrypted link.

- The central has a certificate of its own for the controllers' link (TLS); it is kept in the database, so
  a central that takes over uses the same one. A controller pins it when it pairs.
- An admin adds a controller and gets a one-time pairing code; on the new machine one command downloads the
  installer from the central, which installs the controller (with its own Python, nothing system-wide),
  pairs it with the code and starts it as a service.
- The package: the controller's own files, plus for each supported machine its Python and dependencies,
  from the `dist/<platform>/` folder (python.tar.gz, wheels/). Built and kept on the controllers that may
  take the central role, so any central can serve it.
"""

import datetime
import hashlib
import re
import secrets
import ssl
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from controller.updater import RUN_PS1, RUN_SH
from server.updates import PLATFORMS, Releases

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_SECONDS = 15 * 60
# The controller's own files (what edge.py needs), relative to the project folder: the app files here, the drivers
# found on the disk (driver_files). Together they are the controller package (the installer and the updates).
APP_FILES = ("edge.py", "requirements-controller.txt", "controller/release_keys.json",
             "drivers/__init__.py", "controller/__init__.py",
             *("controller/%s.py" % name for name in (
                 "analytics", "cluster", "controller_log", "controller_pair", "machine", "node", "plugins", "real_adding",
                 "real_cameras", "real_common", "real_devices", "real_handover", "real_live", "real_settings",
                 "release_signature", "shared", "simulated_devices", "storage", "updater")))
# What a driver folder ships: its code and data (fixtures too: the mocks read them); never notes, caches or tests.
DRIVER_SUFFIXES = (".py", ".json")


def driver_files(root=None):
    """Every file of drivers/_core and of every driver folder (one with a manifest.json), found on the disk: a new
    driver is shipped to the controllers by being there, nobody lists it by hand."""
    drivers = Path(root or Path(__file__).resolve().parent.parent) / "drivers"
    folders = [drivers / "_core"] + sorted(path.parent for path in drivers.glob("*/manifest.json"))
    found = []
    for folder in folders:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.suffix in DRIVER_SUFFIXES and "__pycache__" not in path.parts:
                found.append(path.relative_to(drivers.parent).as_posix())
    return tuple(found)


def plugin_files(root=None):
    """The plugins' package hashes (plugins/<id>/packages.json): a controller installs only a plugin package that its own
    signed release names (controller/plugins.py trusted_packages)."""
    root = Path(root or Path(__file__).resolve().parent.parent)
    return tuple(path.relative_to(root).as_posix() for path in sorted((root / "plugins").glob("*/packages.json")))


CONTROLLER_FILES = APP_FILES + driver_files() + plugin_files()


def new_code():
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    return "%s-%s" % (raw[:4], raw[4:])


def code_hash(code):
    return hashlib.sha256(code.strip().upper().replace(" ", "").encode("utf-8")).hexdigest()


def make_certificate():
    """A self-signed certificate for the controllers' link (they pin it; no host name is checked)."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "George Home central")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    return (cert.public_bytes(serialization.Encoding.PEM).decode("ascii"),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()).decode("ascii"))


class Pairing:
    def __init__(self, db, lock, root, data_dir):
        self.db, self.lock, self.root, self.data_dir = db, lock, Path(root), Path(data_dir)
        self.releases = Releases(self.root, CONTROLLER_FILES)  # the installer and the automatic updates

    def initialize(self):
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS pairing_codes (
                code_hash TEXT PRIMARY KEY, edge_id TEXT NOT NULL, expires_at REAL NOT NULL)""")
            self.db.execute("CREATE TABLE IF NOT EXISTS central_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            row = self.db.execute("SELECT value FROM central_settings WHERE key = 'edge_tls_cert'").fetchone()
            if row is None:
                cert, key = make_certificate()
                self.db.execute("INSERT INTO central_settings (key, value) VALUES ('edge_tls_cert', ?)", (cert,))
                self.db.execute("INSERT INTO central_settings (key, value) VALUES ('edge_tls_key', ?)", (key,))

    def certificate(self):
        with self.lock:
            return self.db.execute("SELECT value FROM central_settings WHERE key = 'edge_tls_cert'").fetchone()[0]

    def server_context(self):
        """The TLS context of the controllers' link (the key goes to a private file for the ssl module)."""
        with self.lock:
            cert, key = (self.db.execute("SELECT value FROM central_settings WHERE key = ?", (name,)).fetchone()[0]
                         for name in ("edge_tls_cert", "edge_tls_key"))
        self.data_dir.mkdir(parents=True, exist_ok=True)
        path = self.data_dir / "edge-tls.pem"
        path.write_text(cert + key, encoding="ascii")
        try:
            path.chmod(0o600)
        except OSError:
            pass
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        # No TLS 1.3 session tickets: a controller's link (websockets' sync client) reads in one thread and writes in
        # another on the same connection, and a ticket arriving while its first message is written mixed the two up
        # in OpenSSL 1.1 (the link hung until a timeout, now and then; once a crash in libssl). A controller does not
        # resume sessions anyway: it keeps its one link open.
        context.num_tickets = 0
        context.load_cert_chain(path)
        return context

    def create_code(self, edge_id):
        code = new_code()
        with self.lock, self.db:
            self.db.execute("DELETE FROM pairing_codes WHERE edge_id = ? OR expires_at < ?", (edge_id, time.time()))
            self.db.execute("INSERT INTO pairing_codes VALUES (?, ?, ?)", (code_hash(code), edge_id, time.time() + CODE_SECONDS))
        return code, time.time() + CODE_SECONDS

    def redeem(self, code):
        """The controller id of a valid code (used once), or None."""
        if not isinstance(code, str) or len(code) > 20:
            return None
        with self.lock, self.db:
            row = self.db.execute("SELECT edge_id, expires_at FROM pairing_codes WHERE code_hash = ?", (code_hash(code),)).fetchone()
            if row is None:
                return None
            self.db.execute("DELETE FROM pairing_codes WHERE code_hash = ?", (code_hash(code),))
        return row[0] if row[1] >= time.time() else None

    def bundle(self, platform):
        """The installer package of one platform: the release's app and runtime packages (see updates.py)."""
        if platform not in PLATFORMS:
            raise ValueError("Unsupported platform")
        return self.releases.install_bundle(platform)

    def ready(self, platform):
        return self.releases.ready(platform)


# What may go into an installer: the address the browser reached the central at (a host name or an IP, a port), and
# a pairing code. Checked, so nothing else can be written into a script that runs on the new machine.
SAFE_BASE = re.compile(r"http://[A-Za-z0-9.\-]{1,253}(:[0-9]{1,5})?|http://\[[0-9A-Fa-f:.]{2,45}\](:[0-9]{1,5})?")
SAFE_CODE = re.compile(r"[%s]{4}-[%s]{4}" % (CODE_ALPHABET, CODE_ALPHABET))


def safe_base(base_url):
    if not isinstance(base_url, str) or not SAFE_BASE.fullmatch(base_url):
        raise ValueError("Invalid central address")
    return base_url


def install_script(base_url):
    """The installer the new machine runs (`curl … | sh -s CODE`): its own folder, own Python, a service."""
    return INSTALL_SH.replace("__BASE__", safe_base(base_url)).replace("__RUN_SH__", RUN_SH.lstrip())


def install_command_windows(base_url, code):
    """What to paste into PowerShell on a Windows PC (the code rides in the address: `irm … | iex` takes no
    arguments, and runs no script file, so the machine's script policy is not touched)."""
    return 'irm "%s/install.ps1?code=%s" | iex' % (safe_base(base_url), code)


def install_script_windows(base_url, code):
    """The Windows installer (PowerShell 5 or newer, no admin rights): the same folder layout as on a Mac under
    %LOCALAPPDATA%\\GeorgeHome, its own Python, a logon task that keeps the controller running."""
    if not isinstance(code, str) or not SAFE_CODE.fullmatch(code):
        raise ValueError("Invalid pairing code")
    return INSTALL_PS1.replace("__BASE__", safe_base(base_url)).replace("__CODE__", code) \
        .replace("__RUN_PS1__", RUN_PS1.strip().replace("'", "''"))


INSTALL_SH = r"""#!/bin/sh
# Perecix Home controller installer. Usage: curl -fsSL __BASE__/install.sh | sh -s PAIRING-CODE
set -eu
CODE="${1:-}"
BASE="__BASE__"
case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in hu*) HUNGARIAN=1 ;; *) HUNGARIAN= ;; esac
say() { if [ -n "$HUNGARIAN" ]; then echo "$2"; else echo "$1"; fi; }  # the text in English, in Hungarian
if [ -z "$CODE" ]; then say "Give the pairing code: ... | sh -s XXXX-XXXX" "Add meg a párosító kódot: ... | sh -s XXXX-XXXX"; exit 1; fi

case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) PLATFORM=macos-arm64 ;;
  Darwin-x86_64) PLATFORM=macos-x64 ;;
  Linux-aarch64) PLATFORM=linux-arm64 ;;
  Linux-x86_64) PLATFORM=linux-x64 ;;
  *) say "This machine is not supported yet: $(uname -s) $(uname -m)" "Ez a gép még nem támogatott: $(uname -s) $(uname -m)"; exit 1 ;;
esac
if [ "$(uname -s)" = "Darwin" ]; then
  DIR="$HOME/Library/Application Support/GeorgeHome"
else
  DIR="$HOME/.local/share/george-home"
fi

say "Installing the Perecix Home controller to: $DIR" "Perecix Home vezérlő telepítése ide: $DIR"
mkdir -p "$DIR"
cd "$DIR"
if [ -f uninstall.sh ]; then sh ./uninstall.sh --keep-data >/dev/null 2>&1 || true; fi

say "1/4 Downloading the package from the central…" "1/4 A csomag letöltése a központtól…"
rm -rf download && mkdir download
curl -fsSL "$BASE/install/bundle.tar.gz?platform=$PLATFORM" | tar -xzf - -C download
VERSION="$(cat download/version)"
rm -rf app venv wheels python "releases/$VERSION"   # an older layout, or this release again
mkdir -p "releases/$VERSION" runtimes
tar -xzf download/app.tar.gz -C "releases/$VERSION"
echo "$PLATFORM" > platform

say "2/4 Its own Python and packages (nothing system-wide)…" "2/4 Saját Python és a függőségek (rendszerszintű telepítés nélkül)…"
if [ -f download/runtime-id ]; then
  RUNTIME="$(cat download/runtime-id)"
  if [ ! -x "runtimes/$RUNTIME/venv/bin/python" ]; then
    rm -rf "runtimes/$RUNTIME" && mkdir -p "runtimes/$RUNTIME"
    tar -xzf download/runtime.tar.gz -C "runtimes/$RUNTIME"
    (cd "runtimes/$RUNTIME" && tar -xzf python.tar.gz && rm -f python.tar.gz)
    "runtimes/$RUNTIME/python/bin/python3" -m venv "runtimes/$RUNTIME/venv"
    "runtimes/$RUNTIME/venv/bin/python" -m pip install --quiet --no-index --find-links "runtimes/$RUNTIME/wheels"       -r "runtimes/$RUNTIME/requirements-controller.txt"
    rm -rf "runtimes/$RUNTIME/wheels"
  fi
else
  # No Python for this machine in the package: the machine's own python3 (updates then need a reinstall).
  RUNTIME="system"
  PY="$(command -v python3 || true)"
  if [ -z "$PY" ]; then say "The package has no Python for this machine, and the machine has no python3 either." "Nincs Python ehhez a géphez a csomagban, és a gépen sincs python3."; exit 1; fi
  rm -rf runtimes/system
  "$PY" -m venv runtimes/system/venv
  runtimes/system/venv/bin/python -m pip install --quiet -r "releases/$VERSION/app/requirements-controller.txt"
fi
echo "$RUNTIME" > "releases/$VERSION/runtime"
rm -rf download
echo "$VERSION" > current
rm -f previous pending rolled_back
cat > run.sh <<'RUNSH'
__RUN_SH__RUNSH
chmod +x run.sh

say "3/4 Pairing with the central…" "3/4 Párosítás a központtal…"
"runtimes/$RUNTIME/venv/bin/python" "releases/$VERSION/app/controller/controller_pair.py" --base "$BASE" --code "$CODE" --dir "$DIR"
EDGE_ID="$(cat edge-id)"

say "4/4 Starting it as a service…" "4/4 Indítás szolgáltatásként…"
cat > uninstall.sh <<UNINSTALL
#!/bin/sh
# Removes the Perecix Home controller from this machine (--keep-data: only the service, for a reinstall).
if [ "\$(uname -s)" = "Darwin" ]; then
  launchctl bootout "gui/\$(id -u)/hu.georgehome.controller" 2>/dev/null || true
  rm -f "\$HOME/Library/LaunchAgents/hu.georgehome.controller.plist"
else
  systemctl --user disable --now george-home-controller.service 2>/dev/null || true
  rm -f "\$HOME/.config/systemd/user/george-home-controller.service"
fi
if [ "\${1:-}" != "--keep-data" ]; then rm -rf "$DIR"; echo "$(say "The Perecix Home controller is removed." "A Perecix Home vezérlő eltávolítva.")"; fi
UNINSTALL
chmod +x uninstall.sh

if [ "$(uname -s)" = "Darwin" ]; then
  PLIST="$HOME/Library/LaunchAgents/hu.georgehome.controller.plist"
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>hu.georgehome.controller</string>
  <key>ProgramArguments</key><array>
    <string>/bin/sh</string><string>$DIR/run.sh</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/controller.log</string>
  <key>StandardErrorPath</key><string>$DIR/controller.log</string>
</dict></plist>
PLIST
  launchctl bootout "gui/$(id -u)/hu.georgehome.controller" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
else
  mkdir -p "$HOME/.config/systemd/user"
  cat > "$HOME/.config/systemd/user/george-home-controller.service" <<UNIT
[Unit]
Description=Perecix Home controller
After=network-online.target
[Service]
WorkingDirectory=$DIR
ExecStart=/bin/sh $DIR/run.sh
Restart=always
RestartSec=5
[Install]
WantedBy=default.target
UNIT
  systemctl --user daemon-reload
  systemctl --user enable --now george-home-controller.service
fi

echo ""
say "Done: the controller runs ($EDGE_ID). It appears in Perecix Home in a few seconds." "Kész: a vezérlő fut ($EDGE_ID). Pár másodperc múlva megjelenik a Perecix Home felületén."
say "Log: $DIR/controller.log" "Napló: $DIR/controller.log"
say "Remove: sh \"$DIR/uninstall.sh\"" "Eltávolítás: sh \"$DIR/uninstall.sh\""
"""


INSTALL_PS1 = r"""# Perecix Home controller installer for Windows. Usage, in PowerShell: irm "__BASE__/install.ps1?code=XXXX-XXXX" | iex
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
& {
$Base = '__BASE__'
$Code = '__CODE__'
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
  Write-Host "This machine is not supported yet ($env:PROCESSOR_ARCHITECTURE). / Ez a gep meg nem tamogatott."
  return
}
$Platform = 'windows-x64'
$Dir = Join-Path $env:LOCALAPPDATA 'GeorgeHome'
$Task = 'GeorgeHomeController'
function Write-Text($Name, $Text) { [IO.File]::WriteAllText((Join-Path $Dir $Name), [string]$Text) }
function Read-Text($Name) { (Get-Content -LiteralPath (Join-Path $Dir $Name) -Raw).Trim() }

Write-Host "Installing the Perecix Home controller to / Perecix Home vezerlo telepitese ide: $Dir"
New-Item -ItemType Directory -Force -Path $Dir | Out-Null
Set-Location -LiteralPath $Dir
if (Test-Path -LiteralPath (Join-Path $Dir 'uninstall.ps1')) { & (Join-Path $Dir 'uninstall.ps1') -KeepData }

Write-Host '1/4 Downloading the package from the central / A csomag letoltese a kozponttol...'
Remove-Item -LiteralPath (Join-Path $Dir 'download') -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path (Join-Path $Dir 'download') | Out-Null
Invoke-WebRequest -UseBasicParsing -Uri "$Base/install/bundle.tar.gz?platform=$Platform" -OutFile (Join-Path $Dir 'download\bundle.tar.gz')
tar.exe -xzf (Join-Path $Dir 'download\bundle.tar.gz') -C (Join-Path $Dir 'download')
if ($LASTEXITCODE) { throw 'The package could not be unpacked.' }
$Version = Read-Text 'download\version'
Remove-Item -LiteralPath (Join-Path $Dir "releases\$Version") -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path (Join-Path $Dir "releases\$Version"), (Join-Path $Dir 'runtimes') | Out-Null
tar.exe -xzf (Join-Path $Dir 'download\app.tar.gz') -C (Join-Path $Dir "releases\$Version")
if ($LASTEXITCODE) { throw 'The package could not be unpacked.' }
Write-Text 'platform' $Platform

Write-Host '2/4 Its own Python and packages (nothing system-wide) / Sajat Python es a fuggosegek...'
if (-not (Test-Path -LiteralPath (Join-Path $Dir 'download\runtime-id'))) {
  throw 'The central has no Python package for Windows yet (dist/windows-x64).'
}
$Runtime = Read-Text 'download\runtime-id'
$RuntimeDir = Join-Path $Dir "runtimes\$Runtime"
if (-not (Test-Path -LiteralPath (Join-Path $RuntimeDir 'venv\Scripts\python.exe'))) {
  Remove-Item -LiteralPath $RuntimeDir -Recurse -Force -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Path $RuntimeDir | Out-Null
  tar.exe -xzf (Join-Path $Dir 'download\runtime.tar.gz') -C $RuntimeDir
  tar.exe -xzf (Join-Path $RuntimeDir 'python.tar.gz') -C $RuntimeDir
  if ($LASTEXITCODE) { throw 'The Python package could not be unpacked.' }
  Remove-Item -LiteralPath (Join-Path $RuntimeDir 'python.tar.gz') -Force
  & (Join-Path $RuntimeDir 'python\python.exe') -m venv (Join-Path $RuntimeDir 'venv')
  if ($LASTEXITCODE) { throw 'The Python environment could not be made.' }
  & (Join-Path $RuntimeDir 'venv\Scripts\python.exe') -m pip install --quiet --no-index --find-links (Join-Path $RuntimeDir 'wheels') -r (Join-Path $RuntimeDir 'requirements-controller.txt')
  if ($LASTEXITCODE) { throw 'The packages could not be installed.' }
  Remove-Item -LiteralPath (Join-Path $RuntimeDir 'wheels') -Recurse -Force
}
Write-Text "releases\$Version\runtime" $Runtime
Remove-Item -LiteralPath (Join-Path $Dir 'download') -Recurse -Force
Write-Text 'current' $Version
foreach ($Name in 'previous', 'pending', 'rolled_back') {
  Remove-Item -LiteralPath (Join-Path $Dir $Name) -Force -ErrorAction SilentlyContinue
}
Write-Text 'run.ps1' '__RUN_PS1__'

Write-Host '3/4 Pairing with the central / Parositas a kozponttal...'
& (Join-Path $RuntimeDir 'venv\Scripts\python.exe') (Join-Path $Dir "releases\$Version\app\controller\controller_pair.py") --base $Base --code $Code --dir $Dir
if ($LASTEXITCODE) { throw 'Pairing failed: get a new code in Perecix Home and run the command again.' }
$EdgeId = Read-Text 'edge-id'

Write-Host '4/4 Starting it at sign-in / Inditas bejelentkezeskor...'
Write-Text 'uninstall.ps1' @'
# Removes the Perecix Home controller from this PC (-KeepData: only its task and processes, for a reinstall).
param([switch]$KeepData)
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Unregister-ScheduledTask -TaskName 'GeorgeHomeController' -Confirm:$false -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine.Contains($Dir) } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if (-not $KeepData) {
  Set-Location -LiteralPath $env:TEMP
  Remove-Item -LiteralPath $Dir -Recurse -Force
  Write-Host 'The Perecix Home controller is removed. / A Perecix Home vezerlo eltavolitva.'
}
'@
$Action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $Dir `
  -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Dir\run.ps1`""
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
  -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $Task -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Start-ScheduledTask -TaskName $Task

Write-Host ''
Write-Host "Done: the controller runs ($EdgeId). It appears in Perecix Home in a few seconds. / Kesz: a vezerlo fut, par masodperc mulva megjelenik a Perecix Home feluleten."
Write-Host "Log / Naplo: $Dir\controller.log"
Write-Host "Remove / Eltavolitas: powershell -ExecutionPolicy Bypass -File `"$Dir\uninstall.ps1`""
}
"""
