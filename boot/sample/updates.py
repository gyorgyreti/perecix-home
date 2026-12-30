"""Update files for a trial (tools/boot_env.py update), out of the payload the image was made from: signed with a key
that is made here and thrown away. In the workshop container.

    good      a newer version that works
    crashes   one whose program ends at once
    silent    one that runs but never answers

The updater in them waits only 45 s for an answer instead of 10 minutes.
"""

import base64
import hashlib
import json
import shutil
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, "/src")
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from boot.update import package  # noqa: E402
from controller import release_signature as sig  # noqa: E402
from server import controller_companion as companion  # noqa: E402
from server.updates import _package  # noqa: E402
from tools import release_signing  # noqa: E402

WORK = Path("/work")
VERSIONS = {"good": "900.0.0", "crashes": "900.0.1", "silent": "900.0.2"}
CHANGES = {"good": "", "crashes": "raise SystemExit('a trial: this release does not work')\n",
           "silent": "import time\nwhile True:\n    time.sleep(60)\n"}


def bundle(out, app, version, private):
    companion.require_version(version)
    companion.require((app / "VERSION").read_text().strip() == version)
    target = out / f"perecix-controller-{version}"
    target.mkdir()
    downloads = {}

    def archive(name, entries):
        data = _package(entries)
        (target / name).write_bytes(data)
        downloads[name] = dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())
        return sig.contents_hash((n, path.read_bytes()) for n, path in entries)

    files = [app / name for name in ("VERSION", "edge.py", "controller/release_keys.json")]
    required = set(files)
    files.extend(path for path in app.rglob("*") if path.is_file() and
                 (path.relative_to(app).parts[0] in ("controller", "drivers", "plugins")
                  or path.name == "requirements-controller.txt") and path not in required)
    digest = archive(companion.APP, [("app/" + path.relative_to(app).as_posix(), path) for path in files])
    marker = out / "TEST-ONLY"
    runtimes = {}
    for platform, name in companion.RUNTIMES.items():
        marker.write_bytes(f"TEST-ONLY: no executable runtime for {platform} {version}".encode())
        runtimes[platform] = archive(name, [("TEST-ONLY", marker)])
    marker.unlink()
    body = dict(product=sig.PRODUCT, version=version, app=digest, runtimes=runtimes, downloads=downloads)
    companion.download_pins(body)
    signed = release_signing.signature_of(json.dumps(body), [private])
    (target / sig.STATEMENT_FILE).write_text(json.dumps(signed), encoding="utf-8")
    companion.verify(target, sig.load_keys(out / "release_keys.json"), version)


def generate(work, out):
    out.mkdir()
    private = Ed25519PrivateKey.generate()
    keys = out / "release_keys.json"
    raw = release_signing.public_bytes(private)
    keys.write_text(json.dumps({"keys": [{"id": sig.key_id(raw), "name": "trial", "public": base64.b64encode(raw).decode()}]}))
    about = json.loads((work / "payload.json").read_text())
    folder = out / "files"
    with tarfile.open(work / "payload.tar.gz") as archive:
        archive.extractall(folder, filter="data")
    (folder / "app/controller/release_keys.json").write_bytes(keys.read_bytes())
    bundle(out, folder / "app", about["version"], private)
    updater = folder / "app/boot/update/machine.py"
    text = updater.read_text(encoding="utf-8")
    assert "\nLIMIT_SECONDS = 600" in text
    updater.write_text(text.replace("\nLIMIT_SECONDS = 600", "\nLIMIT_SECONDS = 45"), encoding="utf-8")
    edge = (folder / "app/edge.py").read_text(encoding="utf-8")
    for name, version in VERSIONS.items():
        (folder / "app/VERSION").write_text(version + "\n")
        (folder / "app/edge.py").write_text(CHANGES[name] + edge, encoding="utf-8")
        bundle(out, folder / "app", version, private)
        entries = [(path.relative_to(folder).as_posix(), path) for path in folder.rglob("*") if path.is_file()]
        unpacked = package.pack(out / "payload", entries)
        text = package.statement(version, about["python"], out / "payload", unpacked)
        package.write(out / ("%s.update" % name), release_signing.signature_of(text, [private], package.CONTEXT), out / "payload")
    (out / "payload").unlink()
    shutil.rmtree(folder)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--stick"]):
        raise SystemExit("Expected no arguments or --stick")
    generate(WORK, WORK / ("stick/updates" if sys.argv[1:] else "updates"))
