"""The update file of an installed Perecix Home (docs/dev/updates.md): the same signed file from the internet and from a
USB stick.

    perecix-home update 1\\n
    <the length of the next part, in digits>\\n
    {"statement": "<JSON text, signed exactly as it stands>", "signatures": [{"key": "<id>", "signature": "<base64>"}]}
    <the payload: a tar.gz with app/... (the program and its web pages) and wheels/... (its Python packages)>

    the statement: {"product", "version", "machine", "python", "size", "sha256", "unpacked"}

The keys are the ones that sign the controllers' releases (controller/release_signature.py), but what is signed starts
with other words, so a statement about the one can never pass as the other's. Nothing here depends on the clock: a
Raspberry Pi without internet does not know what time it is.
"""

import hashlib
import io
import json
import re
import tarfile
from pathlib import Path, PurePosixPath

from controller import release_signature
from controller.release_signature import Refused
from controller.updater import newer, parse_version

MAGIC = b"perecix-home update 1\n"
CONTEXT = b"perecix-home machine statement v1\n"
PRODUCT = "perecix-home-machine"
MACHINE = "linux-arm64"
MAX_HEAD = 256 * 1024
MAX_PAYLOAD = 2 ** 30
MAX_UNPACKED = 3 * 2 ** 30
PIECE = 2 ** 20
SHA256 = re.compile(r"[0-9a-f]{64}")


def file_name(version):
    return "perecix-home-%s-%s.update" % (version, MACHINE)


def statement(version, python, payload, unpacked):
    """The text to sign about a payload file."""
    digest, size = hashlib.sha256(), 0
    with open(payload, "rb") as file:
        while piece := file.read(PIECE):
            digest.update(piece)
            size += len(piece)
    return json.dumps({"product": PRODUCT, "version": version, "machine": MACHINE, "python": python, "size": size,
                       "sha256": digest.hexdigest(), "unpacked": unpacked}, sort_keys=True)


def write(out, release, payload):
    """The update file out of the signed statement and its payload."""
    head = json.dumps(release).encode("utf-8")
    with open(out, "wb") as target, open(payload, "rb") as source:
        target.write(MAGIC + b"%d\n" % len(head) + head)
        while piece := source.read(PIECE):
            target.write(piece)


def read_head(file):
    """The signed statement at the beginning of an update file, not checked yet; the file then stands at its payload."""
    if file.read(len(MAGIC)) != MAGIC:
        raise Refused("not_an_update")
    length = file.readline(8)
    if not re.fullmatch(rb"[1-9][0-9]{0,5}\n", length) or int(length) > MAX_HEAD:
        raise Refused("not_an_update")
    head = file.read(int(length))
    try:
        release = json.loads(head.decode("utf-8"))
    except (ValueError, RecursionError):
        raise Refused("not_an_update")
    if len(head) != int(length) or not isinstance(release, dict):
        raise Refused("not_an_update")
    return release


def check(release, keys, installed, python=None):
    """What the maker signed about an update that this home may take, or Refused: signed by a key its running release
    trusts, for this kind of machine, and newer than what is `installed`."""
    found = release_signature.signed(release, keys, CONTEXT)
    if found.get("product") != PRODUCT or found.get("machine") != MACHINE or not parse_version(found.get("version")):
        raise Refused("wrong_release")
    for name, limit in (("size", MAX_PAYLOAD), ("unpacked", MAX_UNPACKED)):
        if type(found.get(name)) is not int or not 0 < found[name] <= limit:
            raise Refused("wrong_release")
    if not isinstance(found.get("sha256"), str) or not SHA256.fullmatch(found["sha256"]):
        raise Refused("wrong_release")
    if not newer(found["version"], installed):
        raise Refused("not_newer")
    if python is not None and found.get("python") != python:
        raise Refused("wrong_system")
    return found


def take_payload(file, found, out):
    """The payload into a file of our own, which is what gets unpacked: the one that was given may still change."""
    digest, left = hashlib.sha256(), found["size"]
    with open(out, "wb") as target:
        while left and (piece := file.read(min(PIECE, left))):
            digest.update(piece)
            target.write(piece)
            left -= len(piece)
    if left or file.read(1) or digest.hexdigest() != found["sha256"]:
        raise Refused("not_as_signed")


def pack(out, entries):
    """[(name in the payload, file)] -> the payload; gives the bytes it unpacks to. The same files give the same bytes."""
    import gzip
    total = 0
    with open(out, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6, mtime=0, filename="") as pressed, \
            tarfile.open(fileobj=pressed, mode="w|", format=tarfile.PAX_FORMAT) as archive:
        for name, path in sorted(entries):
            data = Path(path).read_bytes()
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o644
            archive.addfile(info, io.BytesIO(data))
            total += len(data)
    return total


def unpack(payload, folder, unpacked):
    """Only plain files under app/ and wheels/, each once, `unpacked` bytes together."""
    folder, seen, total = Path(folder), set(), 0
    try:
        with tarfile.open(payload, mode="r|gz") as archive:
            for member in archive:
                name = PurePosixPath(member.name)
                total += member.size
                if not member.isreg() or name.is_absolute() or ".." in name.parts or len(name.parts) < 2 \
                        or name.parts[0] not in ("app", "wheels") or str(name) != member.name or name in seen or total > unpacked:
                    raise Refused("not_as_signed")
                seen.add(name)
                target = folder / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with open(target, "xb") as out:
                    source = archive.extractfile(member)
                    while piece := source.read(PIECE):
                        out.write(piece)
    except (tarfile.TarError, EOFError):
        raise Refused("not_as_signed")
    if total != unpacked:
        raise Refused("not_as_signed")
