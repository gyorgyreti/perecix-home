"""Read-only signing contract. The caller supplies independent pins from validated build evidence."""

import hashlib
import json
import re
import stat
import subprocess
import tarfile
import tempfile
from pathlib import Path

from boot.update import package
from controller import release_signature as sig
from controller import updater
from devtool.python.build_runtime import TARGETS
from server import controller_companion as companion
from server.updates import Releases
from tools import release_signing

APP = "data/controller/app.tar.gz"
RUNTIMES = {p: f"data/controller/{p}/runtime.tar.gz" for p in TARGETS}
IMAGE = "data/boot/perecix-home.img"
PAYLOAD = "data/boot/payload.tar.gz"
ABOUT = "data/boot/payload.json"


def require(ok):
    if not ok:
        raise ValueError("Invalid release artifacts")


def plain(path, directory=False):
    mode = path.lstat()
    require(not getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    require((stat.S_ISDIR if directory else stat.S_ISREG)(mode.st_mode))
    return mode.st_size


def inventory(folder):
    plain(folder, True)
    for path in folder.iterdir():
        if path.is_dir():
            yield from inventory(path)
        else:
            plain(path)
            yield path


def digest(file):
    return hashlib.file_digest(file, "sha256").hexdigest()


def validate_cache(cache, manifest, sha, version, run_id, producer_id, manifest_sha256):
    body = dict(manifest)
    require(body.pop("manifest_sha256") == manifest_sha256 ==
            hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest())
    require(re.fullmatch("[a-f0-9]{40}", sha) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version))
    require(all(re.fullmatch("[a-f0-9]{32}", value) for value in (run_id, producer_id)))
    identity = dict(schema=1, repo="perecix-home", step="build", platform="multi", kind="unsigned-build",
                    sha=sha, version=version, run_id=run_id, producer_id=producer_id)
    require(identity.items() <= body.items())
    files = body["files"]
    require(set(files) == {APP, *RUNTIMES.values(), IMAGE, PAYLOAD, ABOUT} ==
            {path.relative_to(cache).as_posix() for path in inventory(cache)})
    for name, item in files.items():
        path = cache / name
        size = plain(path)
        require(type(item["size"]) is int and size > 0)
        with path.open("rb") as file:
            require(item == dict(size=size, sha256=digest(file)))
    return files


def wheel(name):
    return re.fullmatch(r"wheels/[a-zA-Z0-9_][a-zA-Z0-9_.+-]*\.whl", name)


def controller_text(cache, files, root, version, app_files):
    def contents(name, limit):
        require(files[name]["size"] <= limit)
        data = (cache / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == files[name]["sha256"])
        return sig.package_contents(data, updater.MAX_UNPACKED_BYTES)

    app = contents(APP, updater.MAX_APP_BYTES)
    entries = Releases(root, app_files).app_entries()
    require(app == {name: path.read_bytes() for name, path in entries})
    require(sig.parse_keys(app[sig.KEYS_IN_APP].decode()))
    runtimes = {}
    for platform, name in RUNTIMES.items():
        # runtime_entries consists of the interpreter, pinned requirements and flat wheel files.
        parts = contents(name, updater.MAX_RUNTIME_BYTES)
        req = "requirements-controller.txt"
        wheels = parts.keys() - {req, "python.tar.gz"}
        require(parts.get("python.tar.gz") and parts.get(req) == (root / req).read_bytes())
        require(wheels and len({w.casefold() for w in wheels}) == len(wheels))
        require(all(wheel(w) and parts[w] for w in wheels))
        runtimes[platform] = sig.contents_hash(parts.items())
        del parts
    downloads = {companion.APP: files[APP]}
    downloads.update({companion.RUNTIMES[p]: files[name] for p, name in RUNTIMES.items()})
    companion.download_pins({"downloads": downloads})
    return json.dumps(dict(downloads=downloads, product=sig.PRODUCT, version=version, app=sig.contents_hash(app.items()),
                           runtimes=runtimes), sort_keys=True)


def machine_text(cache, files, root, version, home_files):
    payload = cache / PAYLOAD
    require(files[PAYLOAD]["size"] <= package.MAX_PAYLOAD and files[ABOUT]["size"] <= package.MAX_HEAD)
    raw = (cache / ABOUT).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == files[ABOUT]["sha256"])
    about = json.loads(raw)
    require(re.fullmatch(r"3\.[0-9]+", about["python"]))
    expected = {"app/" + name for name in home_files}
    require({sig.KEYS_IN_APP, "app/VERSION"} <= expected)
    seen, total = set(), 0
    with tarfile.open(payload, "r|gz") as archive:
        for member in archive:
            name = member.name
            total += member.size
            require(member.isreg() and member.size >= 0 and total <= package.MAX_UNPACKED and name not in seen)
            seen.add(name)
            if name in expected:
                with (root / name[4:]).open("rb") as source:
                    require(digest(archive.extractfile(member)) == digest(source))
            else:
                require(wheel(name) and member.size)
    require(expected < seen)
    text = package.statement(version, about["python"], payload, total)
    require(text.encode() == raw)
    require(json.loads(text)["sha256"] == files[PAYLOAD]["sha256"])
    return text


def statements(cache, manifest, *, sha, version, run_id, producer_id, manifest_sha256,
               root=release_signing.ROOT, app_files=None, home_files=None):
    """Run in the clean candidate checkout with verified web assets restored. No dist runtimes needed."""
    cache, root = Path(cache), Path(root)
    files = validate_cache(cache, manifest, sha, version, run_id, producer_id, manifest_sha256)
    require(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() == sha)
    require(updater.read_version(root) == version)
    if app_files is None:
        from server.pairing import CONTROLLER_FILES
        app_files = CONTROLLER_FILES
    if home_files is None:
        from tools.boot_env import app_files as installed_files
        home_files = installed_files()
    require(not release_signing.uncommitted(root, set(app_files) | set(home_files) | {"requirements-controller.txt"}))
    return (controller_text(cache, files, root, version, app_files),
            machine_text(cache, files, root, version, home_files))


def verify_outputs(folder, trusted_keys, cache, manifest, **pins):
    """Recheck the cache and detached outputs using independently trusted public keys."""
    controller, machine = statements(cache, manifest, **pins)
    folder, version = Path(folder), pins["version"]
    plain(folder, True)
    require(plain(folder / sig.STATEMENT_FILE) <= package.MAX_HEAD)
    release = sig.read_statement(folder)
    candidate_keys = sig.load_keys(Path(pins.get("root", release_signing.ROOT)) / "controller" / sig.KEYS_FILE)
    sig.verify(release, trusted_keys, version)
    sig.verify(release, candidate_keys, version)
    require(release["statement"] == controller)
    sidecar = folder / ("perecix-home-%s.json" % package.MACHINE)
    require(plain(sidecar) <= package.MAX_HEAD)
    update = folder / package.file_name(version)
    plain(update)
    with update.open("rb") as file, tempfile.TemporaryDirectory() as tmp:
        head = package.read_head(file)
        found = package.check(head, trusted_keys, "0.0.0", json.loads(machine)["python"])
        package.check(head, candidate_keys, "0.0.0", found["python"])
        require(head == json.loads(sidecar.read_bytes()) and head["statement"] == machine)
        package.take_payload(file, found, Path(tmp) / "payload.tar.gz")
