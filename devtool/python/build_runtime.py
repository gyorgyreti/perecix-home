"""Builds the controllers' runtime package of one machine type: dist/<platform>/python.tar.gz (its own Python, from
python-build-standalone) and dist/<platform>/wheels/ (requirements-controller.txt as wheels). With it the central
can offer updates to the installed controllers of that machine type (updates.Releases.runtime), and its installer
gives new ones their own Python.

    .venv/bin/python devtool/python/build_runtime.py                       this machine's type
    .venv/bin/python devtool/python/build_runtime.py --platform windows-x64

It downloads (the owner says yes first): the Python from GitHub (astral-sh/python-build-standalone, a pinned
release, checked against the release's SHA256SUMS) and the wheels from PyPI. Any machine builds any type: uv
resolves requirements-controller.txt for the target (its markers and its packages' own, e.g. bleak's WinRT packages
on Windows), then pip downloads exactly those wheels for the target, without resolving again. On a machine of the
same type a venv is also built from the package in a scratch folder and the controller's imports are tried, as the
controllers' own updater does (updater.build_runtime).
"""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

RELEASE, PYTHON = "20261110", "3.11.18"  # python-build-standalone: a release some weeks old, the controllers' 3.11
BASE = "https://github.com/astral-sh/python-build-standalone/releases/download/%s/" % RELEASE
TARGETS = {  # platform -> (python-build-standalone triple, pip platform tag, uv's target, the oldest macOS)
    # Apple silicon: macOS 14 or newer (av, the camera pictures' FFmpeg, has its arm64 wheels for 14 and later).
    "macos-arm64": ("aarch64-apple-darwin", "macosx_14_0_arm64", "aarch64-apple-darwin", "14.0"),
    "macos-x64": ("x86_64-apple-darwin", "macosx_11_0_x86_64", "x86_64-apple-darwin", "11.0"),
    "windows-x64": ("x86_64-pc-windows-msvc", "win_amd64", "x86_64-pc-windows-msvc", None),
}


def this_platform():
    return {("Darwin", "arm64"): "macos-arm64", ("Darwin", "x86_64"): "macos-x64",
            ("Windows", "AMD64"): "windows-x64"}.get((platform.system(), platform.machine()))


def fetch(url, target):
    # curl: it uses the system's certificates (python.org's Python on macOS has none until its own installer
    # script is run, which is a system setting this tool does not touch).
    subprocess.run(["curl", "-fsSL", "--retry", "2", "-A", "george-home-build", "-o", str(target), url], check=True)


def main():
    parser = argparse.ArgumentParser(description="Builds dist/<platform>/ (Python + wheels) for the controllers.")
    parser.add_argument("--platform", default=this_platform(), choices=sorted(TARGETS))
    args = parser.parse_args()
    if not args.platform:
        parser.error("this machine type has no runtime target yet: give --platform")
    triple, tag, uv_target, macos = TARGETS[args.platform]
    out = ROOT / "dist" / args.platform
    with tempfile.TemporaryDirectory(prefix="gh-runtime-") as scratch:
        scratch = Path(scratch)
        name = "cpython-%s+%s-%s-install_only.tar.gz" % (PYTHON, RELEASE, triple)
        print("downloading", name)
        fetch(BASE + "SHA256SUMS", scratch / "SHA256SUMS")
        sums = dict(reversed(line.split()) for line in (scratch / "SHA256SUMS").read_text().splitlines() if line.strip())
        fetch(BASE + name, scratch / "python.tar.gz")
        digest = hashlib.sha256((scratch / "python.tar.gz").read_bytes()).hexdigest()
        if sums.get(name) != digest:
            sys.exit("the Python archive does not match the release's SHA256SUMS: not used")
        wheels = scratch / "wheels"
        print("resolving the packages for", args.platform)
        pinned = scratch / "pinned.txt"
        subprocess.run([sys.executable, "-m", "uv", "pip", "compile", "--quiet", "--no-header", "--only-binary", ":all:",
                        "--python-platform", uv_target, "--python-version", PYTHON.rsplit(".", 1)[0],
                        "-o", str(pinned), str(ROOT / "requirements-controller.txt")], check=True,
                       env=dict(os.environ, **({"MACOSX_DEPLOYMENT_TARGET": macos} if macos else {})))
        print("downloading the wheels for", tag)
        subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:",
                        "--platform", tag, "--python-version", PYTHON.rsplit(".", 1)[0], "--implementation", "cp",
                        "-d", str(wheels), "-r", str(pinned)], check=True)
        # Tried before it is used: a venv from exactly this package, as a controller builds it.
        if args.platform == this_platform():
            from controller.updater import build_runtime
            trial = scratch / "trial"
            trial.mkdir()
            shutil.copy(scratch / "python.tar.gz", trial / "python.tar.gz")
            shutil.copytree(wheels, trial / "wheels")
            shutil.copy(ROOT / "requirements-controller.txt", trial / "requirements-controller.txt")
            build_runtime(trial)
            from controller.updater import venv_python
            subprocess.run([str(venv_python(trial)), "-c", "import websockets, cryptography, tinytuya, av, bleak"], check=True)
            print("tried: a venv builds from it and the controller's packages import")
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        shutil.copy(scratch / "python.tar.gz", out / "python.tar.gz")
        shutil.copytree(wheels, out / "wheels")
    size = sum(path.stat().st_size for path in out.rglob("*") if path.is_file())
    print("%s: %d wheels, %.1f MB" % (out.relative_to(ROOT), len(list((out / "wheels").glob("*.whl"))), size / 2 ** 20))


if __name__ == "__main__":
    main()
