"""Signs a release, so installed controllers take it (docs/dev/releases.md; the check: controller/release_signature.py).

    python -m tools.release_signing new-key --out <file outside the project>   a new key pair (the owner only)
    python -m tools.release_signing trust --name "release 1" --public <text>   its public half into release_keys.json
    python -m tools.release_signing untrust <key id>                           a key that no longer signs
    python -m tools.release_signing sign [--key-file <file>]                   RELEASE.json of the committed VERSION
    python -m tools.release_signing check                                      what a controller would say to it
    python -m tools.release_signing sign-home [--key-file <file>]              an installed home's update file (docs/dev/updates.md)

The private key never comes into the project folder: `sign` asks for it (paste it; it is not shown and not stored), or
reads it from a file outside the project. Nothing here prints a private key.
"""

import argparse
import base64
import getpass
import hashlib
import json
import os
import subprocess
import tarfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from controller import release_signature
from controller.updater import read_version
from server.updates import PLATFORMS, Releases

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "perecix-home-private-key-1:"  # then the 32 bytes in base64: one line, easy to keep in a password safe


def public_bytes(private):
    return private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def private_text(private):
    raw = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    return PREFIX + base64.b64encode(raw).decode("ascii")


def parse_private(text):
    text = text.strip()
    try:
        if not text.startswith(PREFIX):
            raise ValueError
        return Ed25519PrivateKey.from_private_bytes(base64.b64decode(text[len(PREFIX):], validate=True))
    except ValueError:
        raise SystemExit("this is not a release key (one line that starts with %s)" % PREFIX)


def outside(path, root):
    path = Path(path).expanduser().resolve()
    if Path(root).resolve() in path.parents:
        raise SystemExit("a private key must not be in the project folder: %s" % path)
    return path


def new_key(out, root=ROOT):
    """Writes a new private key (readable by its owner only) and gives its public half."""
    path = outside(out, root)
    private = Ed25519PrivateKey.generate()
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise SystemExit("already there, not overwritten: %s" % path)
    with os.fdopen(descriptor, "w", encoding="ascii") as file:
        file.write(private_text(private) + "\n")
    return base64.b64encode(public_bytes(private)).decode("ascii")


def _keys_path(root):
    return Path(root) / "controller" / release_signature.KEYS_FILE


def _write_keys(root, items):
    text = json.dumps({"keys": items}, indent=2, ensure_ascii=False) + "\n"
    release_signature.parse_keys(text)
    _keys_path(root).write_text(text, encoding="utf-8", newline="\n")


def trust(name, public, root=ROOT):
    """Adds a public key to the list the next release brings to the controllers; gives its id."""
    try:
        raw = base64.b64decode(public, validate=True)
        if len(raw) != 32:
            raise ValueError
    except ValueError:
        raise SystemExit("this is not a public key (the line that new-key printed)")
    items = json.loads(_keys_path(root).read_text(encoding="utf-8"))["keys"]
    key = release_signature.key_id(raw)
    if any(item["id"] == key for item in items):
        raise SystemExit("already in the list: %s" % key)
    _write_keys(root, items + [{"id": key, "name": name, "public": public}])
    return key


def untrust(key, root=ROOT):
    items = json.loads(_keys_path(root).read_text(encoding="utf-8"))["keys"]
    left = [item for item in items if item["id"] != key]
    if len(left) == len(items):
        raise SystemExit("not in the list: %s" % key)
    if not left:
        raise SystemExit("the last key cannot be removed: no later release could be signed")
    _write_keys(root, left)


def uncommitted(root, names):
    """The shipped files that differ from the last commit: what is signed must be what everyone gets from git."""
    shipped = set(names) | {"VERSION"}
    done = subprocess.run(["git", "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames"], cwd=root,
                          capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise SystemExit("not a git checkout: %s" % done.stderr.strip())
    return sorted(line[3:] for line in done.stdout.split("\0") if line[3:] in shipped)


def _contents(entries):
    return release_signature.contents_hash([(name, Path(path).read_bytes()) for name, path in entries])


def statement(root, files):
    """The text to sign: the same files always give the same text, so another key can sign it later too."""
    releases = Releases(root, files)
    return json.dumps({
        "product": release_signature.PRODUCT, "version": read_version(root), "app": _contents(releases.app_entries()),
        "runtimes": {name: _contents(releases.runtime_entries(name)) for name in PLATFORMS if releases.ready(name)},
    }, sort_keys=True)


def signature_of(text, privates, context=release_signature.CONTEXT):
    """{"statement", "signatures"}: the text and what each key signs about it."""
    ids = {release_signature.key_id(public_bytes(private)): private for private in privates}
    return {"statement": text, "signatures": [
        {"key": key, "signature": base64.b64encode(private.sign(context + text.encode("utf-8"))).decode("ascii")}
        for key, private in ids.items()]}


def sign(privates, root=ROOT, files=None, say=print):
    """Writes RELEASE.json. Refuses what would leave the controllers without a next release."""
    root, files = Path(root), _files(files)
    changed = uncommitted(root, files)
    if changed:
        raise SystemExit("commit these first, only what is committed is signed: %s" % ", ".join(changed[:10]))
    keys = release_signature.load_keys(_keys_path(root))
    if not keys:
        raise SystemExit("%s has no key: `trust` one first" % release_signature.KEYS_FILE)
    ids = {release_signature.key_id(public_bytes(private)): private for private in privates}
    if not set(ids) & set(keys):
        raise SystemExit("none of these keys is in %s: this release could not be followed by another" % release_signature.KEYS_FILE)
    if len(keys) < 2:
        say("WARNING: only one key is trusted. If it is lost, every controller has to be installed again: add a spare.")
    text = statement(root, files)
    before = release_signature.read_statement(root) or {}
    missing = set(release_signature.statement_of(before).get("runtimes") or {}) - set(json.loads(text)["runtimes"])
    if missing:
        say("WARNING: the last signed release had a runtime for %s, this one has not (dist/)" % ", ".join(sorted(missing)))
    # The same release signed with one more key: the earlier signatures stay.
    kept = [item for item in before.get("signatures", []) if item.get("key") not in ids] if before.get("statement") == text else []
    made = signature_of(text, privates)["signatures"]
    (root / release_signature.STATEMENT_FILE).write_text(
        json.dumps({"statement": text, "signatures": kept + made}, indent=2) + "\n", encoding="utf-8", newline="\n")
    return check(root, files)


def check(root=ROOT, files=None):
    """The signed statement of the version in the folder, as a controller with this folder's keys sees it; SystemExit
    with the reason when it would be refused."""
    root, files = Path(root), _files(files)
    version = read_version(root)
    try:
        found = release_signature.verify(release_signature.read_statement(root),
                                         release_signature.load_keys(_keys_path(root)), version)
    except release_signature.Refused as error:
        raise SystemExit("%s: a controller would refuse it (%s)" % (version, error))
    now = json.loads(statement(root, files))
    if now["app"] != found["app"]:
        raise SystemExit("%s: the files changed since it was signed: raise VERSION and sign again" % version)
    for name, contents in now["runtimes"].items():
        if found["runtimes"].get(name) != contents:
            raise SystemExit("%s: dist/%s is not the signed runtime" % (version, name))
    return found


def sign_home(privates, payload, out, root=ROOT, files=None):
    """The update file of an installed home and the signed statement a home looks for, out of the payload that
    `python -m tools.boot_env payload` made of this very commit. Gives the two files."""
    from boot.update import package
    root, payload, out = Path(root), Path(payload), Path(out)
    if files is None:
        from tools.boot_env import app_files
        files = app_files()
    changed = uncommitted(root, files)
    if changed:
        raise SystemExit("commit these first, only what is committed is signed: %s" % ", ".join(changed[:10]))
    keys = release_signature.load_keys(_keys_path(root))
    if not keys or not {release_signature.key_id(public_bytes(private)) for private in privates} <= set(keys):
        raise SystemExit("%s does not have this key: no home would take the update" % release_signature.KEYS_FILE)
    try:
        about = json.loads(payload.with_name("payload.json").read_text(encoding="utf-8"))
        with tarfile.open(payload, "r:gz") as archive:
            packed = {member.name[4:]: hashlib.sha256(archive.extractfile(member).read()).digest()
                      for member in archive if member.name.startswith("app/")}
    except (OSError, ValueError, tarfile.TarError):
        raise SystemExit("no payload to sign: python -m tools.boot_env payload")
    if packed != {name: hashlib.sha256((root / name).read_bytes()).digest() for name in files}:
        raise SystemExit("the payload was not made of these files: python -m tools.boot_env payload")
    text = package.statement(read_version(root), about["python"], payload, about["unpacked"])
    release = signature_of(text, privates, package.CONTEXT)
    package.check(release, keys, "0.0.0", about["python"])
    out.mkdir(parents=True, exist_ok=True)
    made = out / package.file_name(read_version(root)), out / ("perecix-home-%s.json" % package.MACHINE)
    package.write(made[0], release, payload)
    made[1].write_text(json.dumps(release) + "\n", encoding="utf-8")
    return made


def _files(files):
    if files is None:
        from server.pairing import CONTROLLER_FILES
        return CONTROLLER_FILES
    return files


def _privates(files):
    texts = [outside(path, ROOT).read_text(encoding="ascii") for path in files] or [getpass.getpass("Release key (not shown): ")]
    return [parse_private(text) for text in texts]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("new-key").add_argument("--out", required=True)
    adding = commands.add_parser("trust")
    adding.add_argument("--name", required=True)
    adding.add_argument("--public", required=True)
    commands.add_parser("untrust").add_argument("key")
    commands.add_parser("sign").add_argument("--key-file", action="append", default=[], help="outside the project; may be given more than once")
    commands.add_parser("check")
    home = commands.add_parser("sign-home")
    home.add_argument("--key-file", action="append", default=[], help="outside the project; may be given more than once")
    home.add_argument("--payload", default=str(ROOT / "data" / "boot" / "payload.tar.gz"))
    home.add_argument("--out", default=str(ROOT / "dist" / "home"))
    args = parser.parse_args()
    if args.command == "new-key":
        print("The private key is in %s: put it into your password safe, then delete the file." % args.out)
        print("Its public half (for `trust`): %s" % new_key(args.out))
    elif args.command == "trust":
        print("trusted from the next release on: %s" % trust(args.name, args.public))
    elif args.command == "untrust":
        untrust(args.key)
    elif args.command == "sign-home":
        print("\n".join(str(path) for path in sign_home(_privates(args.key_file), args.payload, args.out)))
    else:
        if args.command == "sign":
            found = sign(_privates(args.key_file))
        else:
            found = check()
        print("%s is signed; runtimes: %s" % (found["version"], ", ".join(found["runtimes"]) or "none"))


if __name__ == "__main__":
    main()
