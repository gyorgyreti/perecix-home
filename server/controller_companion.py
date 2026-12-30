"""Read-only check of a private, stationary staging directory. Never extract or install."""

import argparse
import gzip
import hashlib
import json
import ntpath
import os
import re
import stat
import tarfile
import zlib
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
    return info


def safe_names(files):
    require(len({name.casefold() for name in files}) == len(files))
    for name in files:
        require("\\" not in name and ":" not in name)
        for part in name.split("/"):
            require(not re.search(r'[<>"|?*\x00-\x1f]', part))
            require(part and not part.endswith((" ", ".")))
            reserved = ntpath.isreserved(part) if hasattr(ntpath, "isreserved") else PureWindowsPath(part).is_reserved()
            require(not reserved)


CHUNK_BYTES = 512 * 1024
BLOCK = 65536
MAX_MEMBERS = 16384
MAX_KEYS = 65536


class ReceiptReader:
    """Hash exactly the compressed bytes consumed by gzip, including its trailer."""

    def __init__(self, stream, size):
        self.stream = stream
        self.remaining = size
        self.digest = hashlib.sha256()
        self.blocks = []
        self.pending = bytearray()

    def read(self, count):
        data = self.stream.read(min(count, self.remaining + 1, BLOCK))
        self.remaining -= len(data)
        require(self.remaining >= 0)
        self.digest.update(data)
        self.pending.extend(data)
        if len(self.pending) >= CHUNK_BYTES:
            self.blocks.append(hashlib.sha256(self.pending[:CHUNK_BYTES]).digest())
            del self.pending[:CHUNK_BYTES]
        if not self.remaining and self.pending:
            self.blocks.append(hashlib.sha256(self.pending).digest())
            self.pending.clear()
        return data


class Header(tarfile.TarInfo):
    def _proc_pax(self, archive):
        # A local PAX header may precede one file, never another extension.
        require(not getattr(archive, "_reading_pax", False))
        archive._reading_pax = True
        try:
            return super()._proc_pax(archive)
        finally:
            archive._reading_pax = False

    def _proc_gnusparse_10(self, *args):
        # Reject before tarfile reads the variable-length sparse map.
        raise sig.Refused("not_as_signed")

    @classmethod
    def frombuf(cls, *args):
        # tarfile buffers extension records before yielding a member.
        item = super().frombuf(*args)
        if item.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.XHDTYPE):
            raise sig.Refused("not_as_signed")
        require(item.size >= 0 and (item.type != tarfile.XHDTYPE or item.size <= 4096))
        return item


def package(reader, expected, app):
    rows, fields = {}, {}
    total = 0
    limits = {"app/VERSION": 128, sig.KEYS_IN_APP: MAX_KEYS} if app else {}
    try:
        with gzip.GzipFile(fileobj=reader, mode="rb") as raw, tarfile.open(
                fileobj=raw, mode="r|", tarinfo=Header) as archive:
            for member in archive:
                archive.members.clear()  # No lookups or links in this forward-only pass.
                name = member.name
                require(len(rows) < MAX_MEMBERS and name not in rows and len(name) <= 1024)
                require(member.isreg() and member.sparse is None and member.size >= 0)
                require(not app or name.startswith("app/"))
                total += member.size
                require(total <= updater.MAX_UNPACKED_BYTES)
                if name in limits:
                    require(member.size <= limits[name])
                digest = hashlib.sha256()
                remaining = member.size
                with archive.extractfile(member) as source:
                    while remaining:
                        chunk = source.read(min(BLOCK, remaining))
                        require(chunk)
                        digest.update(chunk)
                        remaining -= len(chunk)
                        if name in limits:
                            fields[name] = chunk
                rows[name] = (member.size, digest.hexdigest())
            # tarfile stops at the first zero block. Check padding and gzip CRC/EOF.
            tail = archive.fileobj.read(tarfile.RECORDSIZE + 1)
            require(512 <= len(tail) <= tarfile.RECORDSIZE and len(tail) % 512 == 0 and not any(tail))
    except (tarfile.TarError, OSError, EOFError, zlib.error, OverflowError) as error:
        raise sig.Refused("not_as_signed") from error
    safe_names(rows)
    digest = hashlib.sha256()
    for name in sorted(rows):
        digest.update(json.dumps([name, *rows[name]]).encode("ascii") + b"\n")
    if digest.hexdigest() != expected:
        raise sig.Refused("not_as_signed")
    return fields


def identity(info):
    changed = info.st_ctime_ns if os.name != "nt" else getattr(info, "st_birthtime_ns", None)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, changed, info.st_nlink


def require_version(version):
    require(isinstance(version, str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version))


def download_pins(statement):
    """Installed companions require signed receipts for every original archive."""
    pins = statement.get("downloads")
    names = [APP, *RUNTIMES.values()]
    require(isinstance(pins, dict) and set(pins) == set(names))
    for name in names:
        pin = pins[name]
        limit = updater.MAX_APP_BYTES if name == APP else updater.MAX_RUNTIME_BYTES
        require(isinstance(pin, dict) and set(pin) == {"size", "sha256"})
        require(type(pin["size"]) is int and 0 < pin["size"] <= limit)
        require(isinstance(pin["sha256"], str) and sig.HASH.fullmatch(pin["sha256"]))
    return pins


def verify(folder, trusted_keys, version, *, serving=False):
    """Return original byte receipts only after checking the whole signed set."""
    folder = Path(folder).absolute()
    require_version(version)
    for parent in reversed(folder.parents):
        plain(parent, True)
    plain(folder, True)
    require({p.name for p in folder.iterdir()} == {sig.STATEMENT_FILE, APP, *RUNTIMES.values()})
    files = {}

    snapshots = {}
    pins = {}

    def read(name, limit, expected=None):
        path = folder / name
        info = plain(path)
        size = info.st_size
        require(0 < size <= limit)
        snapshots[path] = identity(info)
        with path.open("rb") as stream:
            require(identity(os.fstat(stream.fileno())) == snapshots[path])
            reader = ReceiptReader(stream, size)
            if name == sig.STATEMENT_FILE:
                data = b"".join(iter(lambda: reader.read(BLOCK), b""))
            else:
                data = package(reader, expected, name == APP)
            require(reader.remaining == 0 and not reader.read(1))
            require(identity(os.fstat(stream.fileno())) == snapshots[path])
        files[name] = dict(size=size, sha256=reader.digest.hexdigest())
        if name != sig.STATEMENT_FILE:
            require(files[name] == downloads[name])
        if serving:
            pins[name] = (snapshots[path], reader.blocks)
        return data

    release = json.loads(read(sig.STATEMENT_FILE, 262144).decode("utf-8"))
    statement = sig.verify(release, trusted_keys, version)
    require(set(statement["runtimes"]) == set(RUNTIMES))
    downloads = download_pins(statement)
    app = read(APP, updater.MAX_APP_BYTES, statement["app"])
    require(app.get("app/VERSION", b"").strip() == version.encode("ascii"))
    if not sig.parse_keys(app.get(sig.KEYS_IN_APP, b"").decode("utf-8")):
        raise sig.Refused("invalid_keys")
    for platform, name in RUNTIMES.items():
        read(name, updater.MAX_RUNTIME_BYTES, statement["runtimes"][platform])
    for path, snapshot in snapshots.items():
        require(identity(plain(path)) == snapshot)
    return (files, release, pins) if serving else files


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
