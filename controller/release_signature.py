"""Signed releases: a controller installs only what the maker's release key signed (docs/dev/releases.md).

The central hands out the packages, but it is not what a controller trusts: it carries the maker's statement with the
offer. The statement (RELEASE.json beside VERSION, made by `python -m tools.release_signing sign`) names one version
and the contents of its packages, signed with one or more Ed25519 keys:

    {"statement": "<JSON text, signed exactly as it stands>", "signatures": [{"key": "<id>", "signature": "<base64>"}]}
    the statement: {"product", "version", "app": "<contents>", "runtimes": {"<machine type>": "<contents>"}}

`<contents>` is a hash of the files in a package (their names and bytes), not of the package: another zlib may press
the same files into other bytes, and the signature must hold for the same files packed by any central.

The public keys a controller trusts are in `release_keys.json` beside this file, part of the (signed) release: a new
key arrives with a release signed by an old one. While that file lists no key, updates are taken as before signing
existed; the release that brings the first key turns the check on, for every update after it.

Shared by the controller (updater.py), the central (server/updates.py) and the signing tool.
"""

import base64
import binascii
import hashlib
import io
import json
import re
import tarfile
import zlib
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PRODUCT = "perecix-home"
STATEMENT_FILE = "RELEASE.json"
KEYS_FILE = "release_keys.json"
KEYS_IN_APP = "app/controller/" + KEYS_FILE
# Before the statement when it is signed: a signature made for anything else can never pass as a release's.
CONTEXT = b"perecix-home release statement v1\n"
MAX_STATEMENT = 64 * 1024
MAX_SIGNATURES = 10
HASH = re.compile(r"[0-9a-f]{64}")


class Refused(RuntimeError):
    """Why a release is not installed; its text is the code the UI explains (shared/ui messages `update_refused_*`)."""


def key_id(public):
    """A key's short name: the start of its hash."""
    return hashlib.sha256(public).hexdigest()[:16]


def parse_keys(text):
    """release_keys.json -> {id: public key bytes}; ValueError when it is not right (never a shorter list)."""
    value = json.loads(text)
    if not isinstance(value, dict) or not isinstance(value.get("keys"), list):
        raise ValueError("no list of keys")
    found = {}
    for item in value["keys"]:
        if not isinstance(item, dict) or not isinstance(item.get("public"), str):
            raise ValueError("a key without its public part")
        public = base64.b64decode(item["public"], validate=True)
        if len(public) != 32 or item.get("id") != key_id(public):
            raise ValueError("a key that does not match its id")
        found[item["id"]] = public
    return found


def load_keys(path=None):
    """The keys this release trusts: {} while signing is not turned on, None when the file is missing or damaged
    (then nothing is installed: a damaged list must not turn the check off)."""
    try:
        return parse_keys((Path(path) if path else Path(__file__).with_name(KEYS_FILE)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def contents_hash(entries):
    """[(name in the package, bytes)] -> one hash of the names and the bytes, in the names' order."""
    digest = hashlib.sha256()
    for name, data in sorted(entries):
        digest.update(json.dumps([name, len(data), hashlib.sha256(data).hexdigest()]).encode("ascii") + b"\n")
    return digest.hexdigest()


def package_contents(data, limit):
    """A package's (tar.gz) files -> {name: bytes}, read in memory only: nothing is written before it is checked.
    Only plain files, each name once, at most `limit` bytes together: what is hashed is exactly what gets unpacked."""
    found, total = {}, 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for member in archive:
                total += member.size
                if not member.isreg() or member.name in found or total > limit:
                    raise Refused("not_as_signed")
                found[member.name] = archive.extractfile(member).read()
    except (tarfile.TarError, OSError, EOFError, zlib.error, ValueError):  # not even a package
        raise Refused("not_as_signed")
    return found


def read_statement(folder):
    """The project folder's RELEASE.json as it is sent with an offer, or None (not signed, or not readable)."""
    try:
        value = json.loads((Path(folder) / STATEMENT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def statement_of(release):
    """The statement inside a RELEASE.json, without checking any signature ({} when there is none to read)."""
    try:
        value = json.loads(release["statement"])
    except (KeyError, TypeError, ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def signed(release, keys, context=CONTEXT):
    """What a signed statement says, or Refused. One good signature of a trusted key is enough."""
    if not keys:
        raise Refused("invalid_keys")
    if not isinstance(release, dict) or not isinstance(release.get("statement"), str) \
            or not isinstance(release.get("signatures"), list) or not release["signatures"]:
        raise Refused("unsigned")
    text = release["statement"].encode("utf-8", "replace")
    if len(text) > MAX_STATEMENT or len(release["signatures"]) > MAX_SIGNATURES:
        raise Refused("bad_signature")
    known = [item for item in release["signatures"] if isinstance(item, dict) and isinstance(item.get("key"), str)
             and item["key"] in keys]
    if not known:
        raise Refused("unknown_key")
    if not any(_signed_by(keys[item["key"]], item.get("signature"), context + text) for item in known):
        raise Refused("bad_signature")
    return statement_of(release)


def verify(release, keys, version):
    """The signed statement about `version` of the controllers' packages, or Refused."""
    statement = signed(release, keys)
    if statement.get("product") != PRODUCT or statement.get("version") != version:
        raise Refused("wrong_release")
    if not _is_hash(statement.get("app")) or not isinstance(statement.get("runtimes"), dict):
        raise Refused("bad_signature")
    return statement


def _signed_by(public, signature, text):
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(base64.b64decode(signature, validate=True), text)
    except (InvalidSignature, TypeError, ValueError, binascii.Error):
        return False
    return True


def _is_hash(value):
    return isinstance(value, str) and HASH.fullmatch(value) is not None


def check_app(statement, data, limit):
    """The app package is what was signed, and carries a list of keys: a release without one could never be
    followed by another."""
    files = package_contents(data, limit)
    if contents_hash(files.items()) != statement["app"]:
        raise Refused("not_as_signed")
    try:
        if not parse_keys(files[KEYS_IN_APP].decode("utf-8")):
            raise ValueError("an empty list")
    except (KeyError, ValueError):
        raise Refused("invalid_keys")
    return files


def check_runtime(statement, platform, data, limit):
    """The runtime package (Python and the dependencies) of this machine type is what was signed."""
    files = package_contents(data, limit)
    if contents_hash(files.items()) != statement["runtimes"].get(platform):
        raise Refused("not_as_signed")
    return files
