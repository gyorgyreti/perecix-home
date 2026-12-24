"""Update files for a trial (tools/boot_env.py update), out of the payload the image was made from: signed with a key
that is made here and thrown away. In the workshop container.

    good      a newer version that works
    crashes   one whose program ends at once
    silent    one that runs but never answers

The updater in them waits only 45 s for an answer instead of 10 minutes.
"""

import base64
import json
import os
import shutil
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, "/src")
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from boot.update import package  # noqa: E402
from controller.release_signature import key_id  # noqa: E402
from tools import release_signing  # noqa: E402

OUT = Path(os.environ.get("OUT", "/work/updates"))
VERSIONS = {"good": "900.0.0", "crashes": "900.0.1", "silent": "900.0.2"}
CHANGES = {"good": "", "crashes": "raise SystemExit('a trial: this release does not work')\n",
           "silent": "import time\nwhile True:\n    time.sleep(60)\n"}


def main():
    OUT.mkdir(exist_ok=True)
    private = Ed25519PrivateKey.generate()
    keys = OUT / "release_keys.json"
    raw = release_signing.public_bytes(private)
    keys.write_text(json.dumps({"keys": [{"id": key_id(raw), "name": "trial", "public": base64.b64encode(raw).decode()}]}))
    about = json.loads(Path("/work/payload.json").read_text())
    folder = OUT / "files"
    with tarfile.open("/work/payload.tar.gz") as archive:
        archive.extractall(folder, filter="data")
    (folder / "app/controller/release_keys.json").write_bytes(keys.read_bytes())
    updater = folder / "app/boot/update/machine.py"
    text = updater.read_text(encoding="utf-8")
    assert "\nLIMIT_SECONDS = 600" in text
    updater.write_text(text.replace("\nLIMIT_SECONDS = 600", "\nLIMIT_SECONDS = 45"), encoding="utf-8")
    edge = (folder / "app/edge.py").read_text(encoding="utf-8")
    for name, version in VERSIONS.items():
        (folder / "app/VERSION").write_text(version + "\n")
        (folder / "app/edge.py").write_text(CHANGES[name] + edge, encoding="utf-8")
        entries = [(path.relative_to(folder).as_posix(), path) for path in folder.rglob("*") if path.is_file()]
        unpacked = package.pack(OUT / "payload", entries)
        text = package.statement(version, about["python"], OUT / "payload", unpacked)
        package.write(OUT / ("%s.update" % name), release_signing.signature_of(text, [private], package.CONTEXT), OUT / "payload")
    (OUT / "payload").unlink()
    shutil.rmtree(folder)


if __name__ == "__main__":
    main()
