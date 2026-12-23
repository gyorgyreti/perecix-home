"""A whole system's backup in one encrypted file, and back onto the disk bit by bit.

The file: a line that says what it is, a header (JSON: the system, the disk's size, the parts that are in it, the wrapped
key), then the parts in pieces, each compressed and sealed on its own. A piece is bound to its place and to the header, so
one that is missing, moved or changed is found out. Only the recovery code opens it; it is shown once and kept nowhere.
"""

import base64
import hashlib
import json
import os
import secrets
import struct
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from itertools import islice

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from boot.drive import disk, writing

MAGIC = b"Perecix boot backup 1\n"
PIECE = 4 << 20
MAX_SEALED = PIECE + (PIECE >> 8) + 64  # one that cannot be made smaller grows a little
WORKERS = 4
MAX_HEADER = 16 << 20
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # no I, L, O or U: nothing to mistake
CODE_GROUPS, CODE_GROUP = 5, 4  # 100 bits


class BadBackup(ValueError):
    """not_a_backup, damaged or wrong_code."""


def new_code():
    return "-".join("".join(secrets.choice(ALPHABET) for _ in range(CODE_GROUP)) for _ in range(CODE_GROUPS))


def plain_code(typed):
    """A code as it was typed: lower case, spaces, and the letters that look like numbers are forgiven."""
    typed = "".join(char for char in str(typed).upper() if char.isalnum())
    return typed.translate(str.maketrans("OIL", "011"))


def stretched(code, salt):
    """A key out of a code: slow, so that guessing is."""
    return Scrypt(salt=salt, length=32, n=1 << 15, r=8, p=1).derive(plain_code(code).encode())


def _pieces(extents):
    for start, end in extents:
        for at in range(start, end, PIECE):
            yield at, min(PIECE, end - at)


def _in_order(work, items):
    """`work` on several cores, the results in order, never more than a few pieces in memory."""
    items = iter(items)
    with ThreadPoolExecutor(WORKERS) as pool:
        waiting = [pool.submit(work, item) for item in islice(items, WORKERS * 2)]
        while waiting:
            yield waiting.pop(0).result()
            waiting += [pool.submit(work, item) for item in islice(items, 1)]


def make(disk_path, extents, target, code, about, progress=lambda done, whole: None):
    """The backup of these parts of the disk; the hash of what was read, for `check`. The file is there whole or not at all."""
    key, salt = ChaCha20Poly1305.generate_key(), os.urandom(16)
    header = {**about, "made": int(time.time()), "piece": PIECE, "extents": extents, "salt": base64.b64encode(salt).decode(),
              "key": base64.b64encode(ChaCha20Poly1305(stretched(code, salt)).encrypt(bytes(12), key, MAGIC)).decode()}
    raw = json.dumps(header, separators=(",", ":")).encode()
    if len(raw) > MAX_HEADER:
        raise ValueError("too many parts")
    bound, box = hashlib.sha256(MAGIC + raw).digest(), ChaCha20Poly1305(key)
    whole, done, seen = sum(end - start for start, end in extents), 0, hashlib.sha256()

    def pieces():
        with open(disk_path, "rb") as source:
            for number, (at, size) in enumerate(_pieces(extents)):
                source.seek(at)
                data = source.read(size)
                if len(data) != size:
                    raise OSError("the disk ended early")
                seen.update(data)
                yield number, data

    def sealed(item):
        number, data = item
        return len(data), box.encrypt(struct.pack(">4xQ", number), zlib.compress(data, 1), bound)

    part = target.with_name(target.name + ".part")
    try:
        with open(part, "wb") as out:
            os.chmod(part, 0o600)
            out.write(MAGIC + struct.pack(">I", len(raw)) + raw)
            for size, piece in _in_order(sealed, pieces()):
                out.write(struct.pack(">I", len(piece)) + piece)
                done += size
                progress(done, whole)
            out.flush()
            os.fsync(out.fileno())
        part.replace(target)
        disk.sync_folder(target.parent)
    finally:
        part.unlink(missing_ok=True)
    return seen.hexdigest()


def about(path):
    """The header, for a list of the backups; it is only sure to be true once a code has opened the file."""
    with open(path, "rb") as file:
        return _header(file)[0]


def _header(file):
    if file.read(len(MAGIC)) != MAGIC:
        raise BadBackup("not_a_backup")
    try:
        size = struct.unpack(">I", file.read(4))[0]
        raw = file.read(size) if size <= MAX_HEADER else b""
        header = json.loads(raw)
        header["extents"] = extents = [(int(start), int(end)) for start, end in header["extents"]]
        places = [place for extent in extents for place in extent]
        if not places or places[0] < 0 or places != sorted(places) or any(start == end for start, end in extents):
            raise ValueError("parts")  # none at all would be a backup in which there is nothing to check
        return header, raw
    except (struct.error, ValueError, KeyError, TypeError) as error:
        raise BadBackup("damaged") from error


def _opened(path, code, progress):
    """(place on the disk, data) of every piece, each checked before it is given."""
    with open(path, "rb") as file:
        if hasattr(os, "posix_fadvise"):  # from the drive itself, not from memory
            os.fsync(file.fileno())
            os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        header, raw = _header(file)
        try:
            key = ChaCha20Poly1305(stretched(code, base64.b64decode(header["salt"]))).decrypt(bytes(12), base64.b64decode(header["key"]), MAGIC)
        except InvalidTag as error:
            raise BadBackup("wrong_code") from error
        except (KeyError, TypeError, ValueError) as error:
            raise BadBackup("damaged") from error
        bound, box = hashlib.sha256(MAGIC + raw).digest(), ChaCha20Poly1305(key)
        whole, done = sum(end - start for start, end in header["extents"]), 0

        def pieces():
            for number, (at, size) in enumerate(_pieces(header["extents"])):
                length = file.read(4)
                size_sealed = struct.unpack(">I", length)[0] if len(length) == 4 else 0
                piece = file.read(size_sealed) if size_sealed <= MAX_SEALED else b""  # a damaged length must not fill the memory
                yield number, at, size, piece

        def unsealed(item):
            number, at, size, piece = item
            try:
                data = zlib.decompress(box.decrypt(struct.pack(">4xQ", number), piece, bound))
            except (InvalidTag, ValueError, zlib.error) as error:
                raise BadBackup("damaged") from error
            if len(data) != size:
                raise BadBackup("damaged")
            return at, data

        for at, data in _in_order(unsealed, pieces()):
            yield at, data
            done += len(data)
            progress(done, whole)
        if file.read(1):
            raise BadBackup("damaged")


def check(path, code, expected=None, progress=lambda done, whole: None):
    """Reads the whole backup back from the drive: that it opens with the code, and holds what was read from the disk."""
    seen = hashlib.sha256()
    for _, data in _opened(path, code, progress):
        seen.update(data)
    if expected is not None and seen.hexdigest() != expected:
        raise BadBackup("damaged")
    return seen.hexdigest()


def restore(path, code, disk_path, size, job, progress=lambda done, whole: None, ready=lambda: None, give=lambda first: None):
    """The system back onto its disk. The backup is read through before the first byte is written; `ready` is called between."""
    header = about(path)
    if size < header["disk_size"]:
        raise ValueError("the disk is smaller than the one it was made of")
    check(path, code, progress=lambda done, whole: progress(done, whole * 3))
    ready()
    whole = sum(end - start for start, end in header["extents"])
    writing.write(disk_path, _opened(path, code, lambda done, whole: None), whole, job, give,
                  lambda done, _: progress(whole + done, whole * 3))
