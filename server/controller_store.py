"""Local admission under the central's persistent, trusted data directory."""

import errno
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


def _copy(source, target, limit):
    info = companion.plain(source)
    companion.require(0 < info.st_size <= limit)
    snapshot = companion.identity(info)
    with source.open("rb") as reader, target.open("xb") as writer:
        companion.require(companion.identity(os.fstat(reader.fileno())) == snapshot)
        remaining = info.st_size
        while remaining:
            block = reader.read(min(remaining, companion.BLOCK))
            companion.require(block and writer.write(block) == len(block))
            remaining -= len(block)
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


def lookup(data_dir, trusted_keys, version):
    """Use the central's captured version and independent keys. Propagate any failure."""
    companion.require_version(version)
    root = _directory(data_dir) / "controller-packages"
    _protected(root)
    target = root / version
    _protected(target)
    companion.verify(target, trusted_keys, version)
    return target


def admit(source, data_dir, trusted_keys, version):
    """Publish once. The caller supplies stationary input and an independent keyring."""
    source = _directory(source)
    root = _directory(data_dir) / "controller-packages"
    companion.require({p.name for p in source.iterdir()} == LIMITS.keys())
    root.mkdir(mode=0o700, exist_ok=True)
    _protected(root)
    _sync_directory(root.parent)
    stage = Path(tempfile.mkdtemp(dir=root, prefix=".incoming-"))
    try:
        for name, limit in LIMITS.items():
            _copy(source / name, stage / name, limit)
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
