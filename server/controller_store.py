"""Local admission under the central's persistent, trusted data directory."""

import errno
import hashlib
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from controller import release_signature as sig
from controller import updater
from server import controller_companion as companion

LIMITS = {
    sig.STATEMENT_FILE: 262144,
    companion.APP: updater.MAX_APP_BYTES,
    **{name: updater.MAX_RUNTIME_BYTES for name in companion.RUNTIMES.values()},
}


def _directory(path):
    path = Path(path).absolute()
    for parent in reversed(path.parents):
        companion.plain(parent, True)
    companion.plain(path, True)
    return path


def _sync_directory(path):
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    except OSError as error:
        if error.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise
    finally:
        os.close(fd)


def copy_checked(source, target, limit, *, pin=None):
    info = companion.plain(source)
    companion.require(0 < info.st_size <= limit)
    if pin is not None:
        companion.require(info.st_size == pin["size"])
        digest = hashlib.sha256()
    snapshot = companion.identity(info)

    def open_source(path, flags):
        return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

    with open(source, "rb", opener=open_source) as reader, target.open("xb") as writer:
        companion.require(companion.identity(os.fstat(reader.fileno())) == snapshot)
        remaining = info.st_size
        while remaining:
            block = reader.read(min(remaining, companion.BLOCK))
            companion.require(block and writer.write(block) == len(block))
            if pin is not None:
                digest.update(block)
            remaining -= len(block)
        if pin is not None:
            companion.require(digest.hexdigest() == pin["sha256"])
        companion.require(not reader.read(1) and companion.identity(os.fstat(reader.fileno())) == snapshot)
        writer.flush()
        os.fsync(writer.fileno())
    companion.require(companion.identity(companion.plain(source)) == snapshot)


def _protected(path):
    info = companion.plain(path, True)
    if os.name == "posix":
        companion.require(info.st_uid == os.geteuid() and not info.st_mode & 0o077)
    return info


@contextmanager
def _publication_lock(root):
    if os.name == "nt":
        # Windows rename already refuses an existing destination.
        yield
        return
    import fcntl

    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        companion.require(os.path.samestat(os.fstat(fd), _protected(root)))
        yield
    finally:
        os.close(fd)


def _target(data_dir, version):
    """Use the central's captured version and independent keys. Propagate any failure."""
    companion.require_version(version)
    root = _directory(data_dir) / "controller-packages"
    _protected(root)
    target = root / version
    _protected(target)
    return target


def lookup(data_dir, trusted_keys, version, *, serving=False):
    target = _target(data_dir, version)
    files = companion.verify(target, trusted_keys, version, serving=serving)
    return (target, files) if serving else target


def import_offline(staging_dir, *, version, data_dir):
    """Import from stationary staging as the central user. Propagate all failures."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise PermissionError("Root import refused / RootkĂ©nt nem importĂˇlhatĂł")
    companion.require_version(version)
    companion.require(version != "0.0.0")
    keys = sig.load_keys()
    companion.require(bool(keys))
    return admit(Path(staging_dir) / f"perecix-controller-{version}", data_dir, keys, version)


def admit(source, data_dir, trusted_keys, version):
    """Publish once. The caller supplies stationary input and an independent keyring."""
    source = _directory(source)
    root = _directory(data_dir) / "controller-packages"
    missing = set(LIMITS)
    with os.scandir(source) as entries:
        for entry in entries:
            companion.require(entry.name in missing)
            missing.remove(entry.name)
    companion.require(not missing)
    root.mkdir(mode=0o700, exist_ok=True)
    _protected(root)
    _sync_directory(root.parent)
    stage = Path(tempfile.mkdtemp(dir=root, prefix=".incoming-"))
    try:
        for name, limit in LIMITS.items():
            copy_checked(source / name, stage / name, limit)
        receipts = companion.verify(stage, trusted_keys, version)
        _sync_directory(stage)
        # Verification also restricts version to three numeric components.
        destination = root / version
        with _publication_lock(root):
            try:
                destination.lstat()
            except FileNotFoundError:
                try:
                    stage.rename(destination)
                except FileExistsError:
                    # A concurrent Windows writer won. Verify its package below.
                    pass
                else:
                    stage = None
        if stage is not None:
            _protected(destination)
            companion.require(companion.verify(destination, trusted_keys, version) == receipts)
        _sync_directory(root)
        return destination
    finally:
        if stage is not None:
            shutil.rmtree(stage)


class Companion:
    """One verified, immutable version per source. Keys come from outside the store."""

    def __init__(self, data_dir, trusted_keys):
        self.data = Path(data_dir).absolute()
        self.keys = dict(trusted_keys)
        self.folder = None
        self.invalid = False

    def check(self, version):
        companion.require(bool(self.keys) and not self.invalid and version != "0.0.0")
        if self.folder is None:
            folder, verified = lookup(self.data, self.keys, version, serving=True)
            self.files, self.release, self.pins = verified
            self.folder = folder
        companion.require(self.folder == _target(self.data, version))
        for name, (snapshot, _) in self.pins.items():
            companion.require(companion.identity(companion.plain(self.folder / name)) == snapshot)

    def read(self, name, offset):
        snapshot, blocks = self.pins[name]
        size = self.files[name]["size"]
        companion.require(type(offset) is int and 0 <= offset < size)
        width = companion.CHUNK_BYTES
        index, skip = divmod(offset, width)
        with (self.folder / name).open("rb") as stream:
            companion.require(companion.identity(os.fstat(stream.fileno())) == snapshot)
            stream.seek(index * width)
            result = bytearray()
            while len(result) < width and index < len(blocks):
                block = stream.read(width)
                # Windows allows restoring mtime after an in-place write.
                if hashlib.sha256(block).digest() != blocks[index]:
                    self.invalid = True
                    companion.require(False)
                result.extend(block[skip:skip + width - len(result)])
                skip = 0
                index += 1
            companion.require(companion.identity(os.fstat(stream.fileno())) == snapshot)
        return result
