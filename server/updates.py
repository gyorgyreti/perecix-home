"""The controller releases a central hands out: the installer package and the automatic updates.

A release has two packages per machine type, so an update carries only what changed:

- app: the controller's own files and VERSION (a few hundred kB; every release);
- runtime: Python and the dependencies of one machine type (tens of MB; only when they change).

Both are built so that the same files always give the same bytes (fixed times and owners), which makes the
SHA-256 a stable id: a controller that has a runtime already is not sent it again.

A central hands out the release it runs itself: its version and app package are taken when its process
starts (`capture`), so files changed on the disk afterwards are not sent until the central itself runs them
(in DEV: it is restarted). The version is the project's VERSION file (semantic versioning: MAJOR when the central-controller protocol changes in an
incompatible way, MINOR for new features, PATCH for fixes). The update messages themselves never change
incompatibly, so any older controller can always be brought up to date. An offer carries the maker's signed statement
about the release (controller/release_signature.py); a controller from before signing ignores it.
"""

import gzip
import hashlib
import io
import json
import logging
import tarfile
import tempfile
import threading
from copy import deepcopy
from pathlib import Path

from controller import release_signature
from controller.updater import read_version
from server.controller_companion import APP, CHUNK_BYTES, RUNTIMES, require

captured = {}  # project folder -> {"version", "app"}: what this process runs (see capture)
PLATFORMS = ("macos-arm64", "macos-x64", "linux-arm64", "linux-x64", "windows-x64")


def _package(entries):
    """[(name in the package, file)] -> tar.gz bytes, the same for the same files."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name, path in sorted(entries):
            data = Path(path).read_bytes()
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode = len(data), 0, 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            archive.addfile(info, io.BytesIO(data))
    return gzip.compress(raw.getvalue(), compresslevel=6, mtime=0)


def capture(root, files):
    """Takes this process's release (version and app package) at its start, before the files can change."""
    root = Path(root).resolve()
    if root not in captured:
        releases = Releases(root, files)
        captured[root] = {"version": read_version(root), "app": releases._build_app()}
    return captured[root]


class _VerifiedReader:
    """TarFile copies in CHUNK_BYTES blocks with one shorter final read."""

    def __init__(self, source, name):
        self.source, self.name, self.offset = source, name, 0

    def read(self, size):
        block = self.source.read(self.name, self.offset)
        require(len(block) == size)
        self.offset += size
        return block


def _member(archive, name, size, stream):
    info = tarfile.TarInfo(name)
    info.size = size
    archive.addfile(info, stream)


SERVING_ERRORS = (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError, release_signature.Refused)


class Releases:
    @classmethod
    def installed(cls, project, data, version):
        from server.controller_store import Companion

        try:
            keys = release_signature.load_keys(project / "controller" / release_signature.KEYS_FILE)
        except RecursionError:
            keys = None
        return cls(project, (), companion=Companion(data, keys or {}), running_version=version)

    def _check(self, version):
        try:
            self.companion.check(version)
        except SERVING_ERRORS as error:
            reason = "invalid release keys" if not self.companion.keys else type(error).__name__
            if self.failure != reason:
                logging.getLogger(__name__).warning("Controller packages unavailable for %s (%s)", version, reason)
                self.failure = reason
            raise
        self.failure = None

    def available(self):
        if self.companion is None:
            return True
        with self.lock:
            try:
                self._check(self.version())
                return True
            except SERVING_ERRORS:
                return False

    def __init__(self, root, files, *, companion=None, running_version=None):
        self.failure = None
        self.running_version = running_version
        # Optional controller_store.Companion for updates and installation.
        self.companion = companion
        self.root, self.files = Path(root), files
        self.lock = threading.Lock()
        self.cache = {}

    def _captured(self):
        return captured.get(self.root.resolve())

    def version(self):
        """The version this central runs (what it offers); the file's when nothing was captured (tests)."""
        if self.running_version is not None:
            return self.running_version
        taken = self._captured()
        return taken["version"] if taken else read_version(self.root)

    def _cached(self, key, sources, build):
        stamp = tuple((str(path), path.stat().st_mtime_ns, path.stat().st_size) for path in sources)
        with self.lock:
            cached = self.cache.get(key)
            if cached and cached[0] == stamp:
                return cached[1]
        data = build()
        part = {"data": data, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
        with self.lock:
            self.cache[key] = (stamp, part)
        return part

    def app(self):
        taken = self._captured()
        return taken["app"] if taken else self._build_app()

    def app_entries(self):
        """[(name in the app package, file)]"""
        return [("app/" + name, self.root / name) for name in self.files] + [("app/VERSION", self.root / "VERSION")]

    def runtime_entries(self, platform):
        """[(name in the runtime package, file)] of one machine type (it must be `ready`)"""
        folder = self.root / "dist" / platform
        return [("python.tar.gz", folder / "python.tar.gz"),
                ("requirements-controller.txt", self.root / "requirements-controller.txt"),
                *(("wheels/" + path.name, path) for path in sorted((folder / "wheels").glob("*.whl")))]

    def signed_statement(self):
        """The maker's signed statement about the version this central runs (RELEASE.json), or None. Read each time: a
        release may be signed after the central started. Only passed on; the controllers check it."""
        release = release_signature.read_statement(self.root)
        return release if release_signature.statement_of(release).get("version") == self.version() else None

    def _build_app(self):
        entries = self.app_entries()
        return self._cached("app", [path for _, path in entries], lambda: _package(entries))

    def ready(self, platform):
        """Installed homes can install on Linux without offering a bundled runtime."""
        if self.companion is not None:
            return platform in PLATFORMS and self.available()
        folder = self.root / "dist" / platform
        return platform in PLATFORMS and (folder / "python.tar.gz").is_file() and (folder / "wheels").is_dir()

    def runtime(self, platform):
        """Python and the dependencies of one machine type, or None if they are not built for it."""
        if self.companion is not None or not self.ready(platform):
            return None
        entries = self.runtime_entries(platform)
        part = self._cached("runtime-" + platform, [path for _, path in entries], lambda: _package(entries))
        return dict(part, id=part["sha256"][:16])

    def offer(self, platform):
        """The update offer for a controller of this machine type (None if it cannot be served)."""
        if self.companion is not None:
            return self._companion_update(platform)
        runtime = self.runtime(platform)
        if runtime is None:
            return None
        app, release = self.app(), self.signed_statement()
        return {"type": "update_offer", "version": self.version(), **({"release": release} if release else {}),
                "app": {"sha256": app["sha256"], "size": app["size"]},
                "runtime": {"id": runtime["id"], "sha256": runtime["sha256"], "size": runtime["size"]}}

    def _companion_update(self, platform, request=None):
        source = self.companion
        with self.lock:
            try:
                require(platform in RUNTIMES)
                version = self.version()
                self._check(version)
                runtime = RUNTIMES[platform]
                if request is None:
                    meta = source.files[runtime]
                    return dict(type="update_offer", version=version, release=deepcopy(source.release),
                                app=source.files[APP].copy(), runtime=dict(meta, id=meta["sha256"][:16]))
                require(request.get("version") == version)
                name = {"app": APP, "runtime": runtime}[request.get("part")]
                data = source.read(name, request.get("offset"))
                self._check(version)
                return data
            except SERVING_ERRORS:
                return None

    def chunk(self, platform, message):
        """The answer to an `update_chunk_request` ({"version", "part", "offset"})."""
        import base64
        part_name, offset = message.get("part"), message.get("offset")
        reply = {"type": "update_chunk", "part": part_name, "offset": offset}
        try:
            version = self.version()
        except ValueError:
            return dict(reply, error="version_changed")
        if message.get("version") != version:
            return dict(reply, error="version_changed")
        if self.companion is not None:
            data = self._companion_update(platform, message)
            if data is None:
                return dict(reply, error="invalid_request")
            return dict(reply, data=base64.b64encode(data).decode("ascii"))
        part = self.app() if part_name == "app" else self.runtime(platform) if part_name == "runtime" else None
        if part is None or type(offset) is not int or not 0 <= offset < part["size"]:
            return dict(reply, error="invalid_request")
        return dict(reply, data=base64.b64encode(part["data"][offset:offset + CHUNK_BYTES]).decode("ascii"))

    def _write_bundle(self, output, platform):
        source = self.companion
        with self.lock:
            require(platform in RUNTIMES or platform in ("linux-arm64", "linux-x64"))
            version = self.version()
            self._check(version)
            parts = {APP: APP}
            metadata = {"version": version.encode("ascii"),
                        release_signature.STATEMENT_FILE: json.dumps(source.release).encode("utf-8")}
            if platform in RUNTIMES:
                runtime = RUNTIMES[platform]
                parts["runtime.tar.gz"] = runtime
                metadata["runtime-id"] = source.files[runtime]["sha256"][:16].encode("ascii")
            with tarfile.open(fileobj=output, mode="w:gz", compresslevel=1, copybufsize=CHUNK_BYTES) as archive:
                for member, name in parts.items():
                    _member(archive, member, source.files[name]["size"], _VerifiedReader(source, name))
                for member, data in metadata.items():
                    _member(archive, member, len(data), io.BytesIO(data))
            self._check(version)

    def install_bundle(self, platform):
        """Legacy bytes or a complete verified archive at EOF, owned by the caller."""
        if self.companion is not None:
            try:
                output = tempfile.TemporaryFile()
                try:
                    self._write_bundle(output, platform)
                    output.flush()
                    return output
                except BaseException:
                    output.close()
                    raise
            except SERVING_ERRORS as error:
                raise ValueError("Installer unavailable") from error
        runtime, app = self.runtime(platform), self.app()
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as archive:
            files = [("app.tar.gz", app["data"]), ("version", self.version().encode("ascii"))]
            if runtime:
                files += [("runtime.tar.gz", runtime["data"]), ("runtime-id", runtime["id"].encode("ascii"))]
            for name, data in files:
                info = tarfile.TarInfo(name)
                info.size, info.mode = len(data), 0o644
                archive.addfile(info, io.BytesIO(data))
        return gzip.compress(raw.getvalue(), compresslevel=1)
