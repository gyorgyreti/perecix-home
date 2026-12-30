"""Fetch one controller release using the running application's public keys."""

import hashlib
import json
import tempfile
import time
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener

from controller import release_signature as sig
from server import controller_companion as companion
from server import controller_store as store

BASE = "https://github.com/gyorgyreti/perecix-home/releases/download/v"


def prepare(data_dir, version):
    """One startup worker retries only the release this process is running."""
    delay = 60
    while True:
        try:
            ensure(data_dir, version)
            return
        except Exception as error:
            # HTTP errors can contain signed redirect URLs.
            print(f"Controller package unavailable ({type(error).__name__}), retrying in {delay}s", flush=True)
        time.sleep(delay)
        delay = min(delay * 2, 3600)


class _ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        companion.require(newurl.startswith("https://release-assets.githubusercontent.com/"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(opener, base, path, pin=None):
    remaining = pin["size"] if pin else store.LIMITS[path.name]
    digest = hashlib.sha256()
    with opener(base + path.name, timeout=30) as response, path.open("xb") as output:
        companion.require(response.status == 200)
        length = response.headers.get("Content-Length")
        if length is not None:
            companion.require(length.isascii() and length.isdecimal() and 0 < int(length) <= remaining)
            companion.require(not pin or int(length) == remaining)
        while block := response.read(min(companion.BLOCK, remaining + 1)):
            remaining -= len(block)
            companion.require(remaining >= 0 and output.write(block) == len(block))
            digest.update(block)
        companion.require(length is None or output.tell() == int(length))
        if pin:
            companion.require(remaining == 0 and digest.hexdigest() == pin["sha256"])


def ensure(data_dir, version, *, opener=None):
    """Return a verified store path or propagate failure to the retry worker."""
    companion.require_version(version)
    companion.require(version != "0.0.0")
    keys = sig.load_keys()
    companion.require(bool(keys))
    try:
        return store.lookup(data_dir, keys, version)
    except FileNotFoundError:
        pass

    base = BASE + version + "/"
    if opener is None:
        opener = build_opener(_ReleaseRedirect()).open
    with tempfile.TemporaryDirectory(dir=store._directory(data_dir), prefix=".download-") as tmp:
        folder = Path(tmp)
        metadata = folder / sig.STATEMENT_FILE
        _download(opener, base, metadata)
        statement = sig.verify(json.loads(metadata.read_text(encoding="utf-8")), keys, version)
        runtimes = statement["runtimes"]
        companion.require(runtimes.keys() == companion.RUNTIMES.keys())
        for value in runtimes.values():
            companion.require(isinstance(value, str) and sig.HASH.fullmatch(value))
        pins = statement.get("downloads")
        names = [companion.APP, *companion.RUNTIMES.values()]
        companion.require(isinstance(pins, dict) and set(pins) == set(names))
        for name, pin in pins.items():
            companion.require(isinstance(pin, dict) and set(pin) == {"size", "sha256"})
            companion.require(type(pin["size"]) is int and 0 < pin["size"] <= store.LIMITS[name])
            companion.require(isinstance(pin["sha256"], str) and sig.HASH.fullmatch(pin["sha256"]))
        for name in names:
            _download(opener, base, folder / name, pins[name])
        return store.admit(folder, data_dir, keys, version)
