"""Run generated installers against disposable homes, stopping before any real setup."""
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from server import pairing

BASE = "http://127.0.0.1:1"
CODE = "ABCD-EFGH"
SH = shutil.which("sh")
PS = shutil.which("pwsh") or shutil.which("powershell")


def pack(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name, data in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            entry.mode = 0o755
            archive.addfile(entry, io.BytesIO(data))
    return stream.getvalue()


def bundle(case):
    app = {"app/VERSION": b"1.2.3\n", "app/edge.py": b"#",
           "app/controller/controller_pair.py": b"#", "app/requirements-controller.txt": b"#"}
    if case == "missing":
        del app["app/edge.py"]
    files = {"version": b"../data" if case == "version" else b"1.2.3",
             "app.tar.gz": b"broken" if case == "app" else pack(app)}
    if case != "system":
        python = pack({"python/bin/python3": b"#!/bin/sh\nexit 1\n", "python/python.exe": b"#"})
        runtime = pack({"python.tar.gz": b"broken" if case == "python" else python,
                        "requirements-controller.txt": b"#", "wheels/example.whl": b"#"})
        files["runtime-id"] = b"../data" if case == "id" else b"0123456789abcdef"
        files["runtime.tar.gz"] = b"broken" if case == "runtime" else runtime
    return pack(files)


class InstallerTest(unittest.TestCase):
    def exercise(self, windows):
        cases = ["download", "tar", "version", "app", "missing", "id", "runtime", "python", "valid"]
        if not windows:
            cases.append("system")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                home = root / ("GeorgeHome" if windows else ".local/share/george-home")
                for name in ("current", "releases/1.2.3/old", "data/settings"):
                    path = home / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("1.2.3")
                (root / "fixture").write_bytes(bundle(case))
                if windows:
                    (home / "uninstall.ps1").write_text("throw 'swap reached'")
                    script = pairing.install_script_windows(BASE, CODE)
                    # Stop at the first side effect, even if a regression accepts bad input.
                    (root / "installer.txt").write_text(script, encoding="utf-8")
                    command = [PS, "-NoProfile", "-NonInteractive", "-Command", r"""
$env:LOCALAPPDATA = $PWD.Path
$env:PROCESSOR_ARCHITECTURE = 'AMD64'
function Invoke-WebRequest([switch]$UseBasicParsing, $Uri, $OutFile) {
  Copy-Item "$env:LOCALAPPDATA\fixture" $OutFile
  if ($env:CASE -eq 'download') { throw 'interrupted' }
}
function tar.exe {
  & "$env:SystemRoot\System32\tar.exe" @args
  $global:LASTEXITCODE = $LASTEXITCODE
  if ($env:CASE -eq 'tar') { $global:LASTEXITCODE = 2 }
}
Get-Content installer.txt -Raw -Encoding UTF8 | Invoke-Expression
"""]
                    source = None
                else:
                    (home / "uninstall.sh").write_text("touch stopped")
                    script = pairing.install_script(BASE)
                    source = r"""
export HOME="$PWD"
uname() { if [ "$1" = -s ]; then echo Linux; else echo x86_64; fi; }
curl() { cp "$HOME/fixture" "$4"; [ "$CASE" != download ]; }
tar() { command tar "$@" && [ "$CASE" != tar ]; }
sh() { echo "swap reached" >&3; exit 9; }
exec 3>&1
""" + script
                    command = [SH, "-s", CODE]
                result = subprocess.run(command, cwd=root, env=dict(os.environ, CASE=case), input=source,
                                        capture_output=True, encoding="utf-8", errors="replace", timeout=10)
                output = result.stdout + result.stderr
                self.assertIn("1/4", output)
                self.assertNotEqual(result.returncode, 0, output)
                self.assertEqual("swap reached" in output, case in ("valid", "system"), output)
                for name in ("current", "releases/1.2.3/old", "data/settings"):
                    self.assertEqual((home / name).read_text(), "1.2.3")
                self.assertEqual(sorted(p.name for p in home.iterdir()),
                                 ["current", "data", "releases", "uninstall.ps1" if windows else "uninstall.sh"])

    @unittest.skipUnless(SH, "needs sh")
    def test_shell(self):
        self.exercise(False)

    @unittest.skipUnless(os.name == "nt" and PS, "needs Windows PowerShell")
    def test_windows(self):
        self.exercise(True)
