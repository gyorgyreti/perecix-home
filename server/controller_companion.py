"""Read-only check of a private, stationary staging directory. Never extract or install."""

import argparse
import hashlib
import json
import ntpath
import re
import stat
from pathlib import Path, PureWindowsPath

from controller import release_signature as sig
from controller import updater

PLATFORMS = ("macos-arm64", "macos-x64", "windows-x64")
APP = "app.tar.gz"
RUNTIMES = {p: f"{p}-runtime.tar.gz" for p in PLATFORMS}


def require(ok):
    if not ok:
        raise ValueError("Invalid controller packages / Hibás vezérlőcsomagok")


def plain(path, directory=False):
    info = path.lstat()
    require(not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return info.st_size


def safe_names(files):
    require(len({name.casefold() for name in files}) == len(files))
    for name in files:
        require("\\" not in name and ":" not in name)
        for part in name.split("/"):
            require(part and not part.endswith((" ", ".")))
            reserved = ntpath.isreserved(part) if hasattr(ntpath, "isreserved") else PureWindowsPath(part).is_reserved()
            require(not reserved)


def verify(folder, trusted_keys, version):
    """Return original byte receipts only after checking the whole signed set."""
    folder = Path(folder).absolute()
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version))
    for parent in reversed(folder.parents):
        plain(parent, True)
    plain(folder, True)
    require({p.name for p in folder.iterdir()} == {sig.STATEMENT_FILE, APP, *RUNTIMES.values()})
    files = {}

    def read(name, limit):
        path = folder / name
        size = plain(path)
        require(0 < size <= limit)
        with path.open("rb") as stream:
            data = stream.read(size + 1)
        require(len(data) == size)
        files[name] = dict(size=size, sha256=hashlib.sha256(data).hexdigest())
        return data

    release = json.loads(read(sig.STATEMENT_FILE, 262144).decode("utf-8"))
    statement = sig.verify(release, trusted_keys, version)
    require(set(statement["runtimes"]) == set(RUNTIMES))
    app = sig.check_app(statement, read(APP, updater.MAX_APP_BYTES), updater.MAX_UNPACKED_BYTES)
    safe_names(app)
    require(all(name.startswith("app/") for name in app))
    require(app.get("app/VERSION", b"").strip() == version.encode("ascii"))
    del app
    for platform, name in RUNTIMES.items():
        safe_names(sig.check_runtime(statement, platform, read(name, updater.MAX_RUNTIME_BYTES),
                                     updater.MAX_UNPACKED_BYTES))
    return files


def main():
    parser = argparse.ArgumentParser(description="Verify controller packages / Vezérlőcsomagok ellenőrzése")
    parser.add_argument("folder")
    parser.add_argument("version")
    parser.add_argument("trusted_keys")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.folder, sig.load_keys(args.trusted_keys), args.version), sort_keys=True))
    except (OSError, ValueError, sig.Refused, RecursionError):
        parser.error("Verification failed / Sikertelen ellenőrzés")


if __name__ == "__main__":
    main()
