"""Offline cross-check against the existing producers and installed verifiers."""

import base64
import gzip
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tracemalloc
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from boot.update import package
from controller import release_signature as sig
from server.updates import Releases, _package
from tests.test_release_signature import FILES, Maker, git
from tools import release_artifacts as contract
from tools import release_signing as signer

VERSION = "1.2.3"
HOME = (*FILES, "VERSION", "requirements-controller.txt")
PLATFORMS = ("windows-x64", "macos-arm64", "macos-x64")


class Artifacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        base = Path(temp.name)
        root = cls.root = base / "source"
        cache = cls.cache = base / "cache"
        maker = Maker(root)
        private = cls.private = Ed25519PrivateKey.generate()
        maker.keep([private])
        cls.keys = sig.load_keys(root / FILES[1])
        for name in HOME[2:]:
            (root / name).write_bytes((VERSION if name == "VERSION" else "dependency").encode())
        (root / "edge.py").write_bytes(b"pass")
        git(root, "add", ".")
        git(root, "commit", "-qm", "Fixture")
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        releases = Releases(root, FILES)
        (cache / "data/controller").mkdir(parents=True)
        (cache / "data/controller/app.tar.gz").write_bytes(releases.app()["data"])
        for platform in PLATFORMS:
            dist = root / "dist" / platform
            (dist / "wheels").mkdir(parents=True)
            (dist / "python.tar.gz").write_bytes(platform.encode())
            (dist / "wheels/test.whl").write_bytes(b"wheel")
            folder = cache / "data/controller" / platform
            folder.mkdir()
            (folder / "runtime.tar.gz").write_bytes(releases.runtime(platform)["data"])
        boot = cache / "data/boot"
        boot.mkdir()
        (boot / "perecix-home.img").write_bytes(b"fixture")
        payload = boot / "payload.tar.gz"
        size = package.pack(payload, [("app/" + n, root / n) for n in HOME] + [("wheels/test.whl", dist / "wheels/test.whl")])
        (boot / "payload.json").write_bytes(package.statement(VERSION, "3.13", payload, size).encode())
        signer.sign([private], root, FILES, say=lambda *_: None)
        cls.legacy = sig.read_statement(root)
        cls.update, cls.sidecar = signer.sign_home([private], payload, root, root, HOME)
        shutil.rmtree(root / "dist")
        cls.pins = dict(sha=sha, version=VERSION, run_id="a"*32, producer_id="b"*32,
                        root=root, app_files=FILES, home_files=HOME)
        cls.manifest = cls.seal()
        cls.pins["manifest_sha256"] = cls.manifest["manifest_sha256"]

        text, _ = contract.statements(cache, cls.manifest, **cls.pins)
        (root / sig.STATEMENT_FILE).write_text(json.dumps(signer.signature_of(text, [private])))

    @classmethod
    def seal(cls):
        files = {p.relative_to(cls.cache).as_posix(): dict(size=p.stat().st_size, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                 for p in cls.cache.rglob("*") if p.is_file()}
        body = dict(schema=1, repo="perecix-home", platform="multi", step="build", kind="unsigned-build",
                    files=files, **{k: cls.pins[k] for k in ("sha", "version", "run_id", "producer_id")})
        return dict(body, manifest_sha256=hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest())

    def verify(self, **changes):
        contract.verify_outputs(self.root, self.keys, self.cache, self.manifest, **dict(self.pins, **changes))

    def test_exact(self):
        self.verify()
        statement = sig.verify(sig.read_statement(self.root), self.keys, VERSION)
        legacy = sig.verify(self.legacy, self.keys, VERSION)
        self.assertEqual(legacy, {k: v for k, v in statement.items() if k != "downloads"})
        sig.check_app(statement, (self.cache / contract.APP).read_bytes(), 10000)
        for platform in PLATFORMS:
            sig.check_runtime(statement, platform, (self.cache / contract.RUNTIMES[platform]).read_bytes(), 10000)

    def test_identity(self):
        for field, value in dict(sha="0"*40, version="1.2.4", run_id="0"*32, producer_id="0"*32, manifest_sha256="0"*64).items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.verify(**{field: value})

    def test_foreign_key(self):
        with self.assertRaises(sig.Refused):
            contract.verify_outputs(self.root, {"other": bytes(32)}, self.cache, self.manifest, **self.pins)

    def test_changed_files(self):
        for name in self.manifest["files"]:
            path = self.cache / name
            data = path.read_bytes()
            try:
                path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.verify()
            finally:
                path.write_bytes(data)

    def test_outputs(self):
        for path in (self.update, self.sidecar):
            data = path.read_bytes()
            try:
                path.write_bytes(data[:-1] + b"!")
                with self.assertRaises((sig.Refused, ValueError)):
                    self.verify()
            finally:
                path.write_bytes(data)

    def test_missing_platform(self):
        path = self.cache / contract.RUNTIMES["windows-x64"]
        data = path.read_bytes()
        try:
            path.unlink()
            self.assert_invalid_inventory()
        finally:
            path.write_bytes(data)

    def assert_invalid_inventory(self):
        manifest = self.seal()
        with self.assertRaises(ValueError):
            contract.statements(self.cache, manifest, **dict(self.pins, manifest_sha256=manifest["manifest_sha256"]))

    def test_invalid_archive_even_when_pinned(self):
        path = self.cache / contract.APP
        data = path.read_bytes()
        entries = Releases(self.root, FILES).app_entries()
        try:
            for bad in (entries[:-1], entries + [entries[0]], entries + [("app/extra", self.root / "VERSION")],
                        entries + [("../edge.py", self.root / "edge.py")]):
                path.write_bytes(_package(bad))
                with self.assertRaises((ValueError, sig.Refused)):
                    manifest = self.seal()
                    contract.statements(self.cache, manifest, **dict(self.pins, manifest_sha256=manifest["manifest_sha256"]))
        finally:
            path.write_bytes(data)

    def test_signed_but_different_runtime(self):
        path = self.root / sig.STATEMENT_FILE
        data = path.read_bytes()
        try:
            statement = sig.statement_of(json.loads(data))
            statement["runtimes"]["windows-x64"] = "0" * 64
            other = signer.signature_of(json.dumps(statement, sort_keys=True), [self.private])
            sig.verify(other, self.keys, VERSION)
            path.write_bytes(json.dumps(other).encode())
            with self.assertRaises(ValueError):
                self.verify()
        finally:
            path.write_bytes(data)

    def test_unexpected_cache_file(self):
        extra = self.cache / "unexpected"
        try:
            extra.write_bytes(b"extra")
            self.assert_invalid_inventory()
        finally:
            extra.unlink()

    def _companion(self, folder):
        from server import controller_companion as companion

        shutil.copyfile(self.root / sig.STATEMENT_FILE, folder / sig.STATEMENT_FILE)
        shutil.copyfile(self.cache / contract.APP, folder / companion.APP)
        for platform, name in contract.RUNTIMES.items():
            shutil.copyfile(self.cache / name, folder / companion.RUNTIMES[platform])

    def _sign_companion(self, folder, body):
        body["downloads"] = {
            path.name: dict(size=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            for path in folder.glob("*.tar.gz")
        }
        release = signer.signature_of(json.dumps(body), [self.private])
        (folder / sig.STATEMENT_FILE).write_text(json.dumps(release))
        return release

    def _installer_source(self, data, platform):
        from server import controller_store as store

        source = data / "source"
        source.mkdir()
        self._companion(source)
        name = store.companion.RUNTIMES[platform]
        payload = os.urandom(9 * 1024 * 1024)
        (data / "python").write_bytes(payload)
        runtime = _package([("python.tar.gz", data / "python")])
        (source / name).write_bytes(runtime)
        body = sig.statement_of(sig.read_statement(source))
        body["runtimes"][platform] = sig.contents_hash([("python.tar.gz", payload)])
        release = self._sign_companion(source, body)
        app = (source / store.companion.APP).read_bytes()
        (data / "VERSION").write_text(VERSION)
        return source, name, release, app, runtime

    def test_installer_http(self):
        import sqlite3
        from contextlib import closing
        from http.client import HTTPConnection
        from http.server import HTTPServer
        from threading import Thread
        from unittest.mock import MagicMock

        from server import controller_store as store
        from server.errors import ApiFailure

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            config = data / "config.json"
            config.write_text(json.dumps(dict(edge_ids=["one"], secrets_file="tokens.json", database_file="test.db")))
            (data / "tokens.json").write_text(json.dumps(dict(edge_tokens=dict(one="test"))))
            # Keep the optional YAML importer out of this isolated HTTP fixture.
            with patch.dict(sys.modules, {"server.ha_rules": MagicMock()}), \
                    patch.object(sys, "argv", ["central", "--config", str(config)]):
                import central

            platform = PLATFORMS[0]
            source, name, release, app, runtime = self._installer_source(data, platform)
            (data / "VERSION").write_text("9.9.9")
            with patch.object(central, "installed_home", False), patch("server.updates.capture") as capture:
                self.assertIsNone(central.capture_controllers())
                capture.assert_called_once()
            db = sqlite3.connect(":memory:")
            self.addCleanup(db.close)
            with patch.object(central, "config_path", config), patch.object(central, "db", db), \
                    patch.object(central, "installed_home", True), patch.object(central, "APP_VERSION", VERSION), \
                    patch.object(central, "__file__", str(self.root / "central.py")), \
                    patch.object(Releases, "_build_app", side_effect=AssertionError):
                releases = central.capture_controllers()
                with patch.object(central, "controller_releases", releases):
                    pairing = central.initialize_pairing()
            self.assertTrue(pairing.certificate())
            self.assertEqual(releases.version(), VERSION)
            self.assertFalse(pairing.ready(platform))
            with self.assertRaises(ApiFailure):
                pairing.create_code("one")
            remote = dict(enabled=True, hostname="remote.example")
            with patch.object(central, "installed_home", True), patch.object(central, "pairing", pairing), \
                    patch.object(central, "remote_cache", remote), \
                    HTTPServer(("127.0.0.1", 0), central.CentralHandler) as http:
                thread = Thread(target=http.serve_forever)
                thread.start()
                try:
                    def fetch(target, status, headers=None):
                        with closing(HTTPConnection(*http.server_address, timeout=15)) as client:
                            client.request("GET", "/install/bundle.tar.gz?platform=" + target, headers=headers or {})
                            with client.getresponse() as response:
                                self.assertEqual(response.status, status)
                                if status != 200:
                                    self.assertIn("application/json", response.getheader("Content-Type"))
                                    return
                                self.assertEqual(response.getheader("Content-Type"), "application/gzip")
                                with tempfile.TemporaryFile() as output:
                                    shutil.copyfileobj(response, output)
                                    self.assertEqual(output.tell(), int(response.getheader("Content-Length")))
                                    output.seek(0)
                                    with tarfile.open(fileobj=output) as archive:
                                        return {m.name: hashlib.file_digest(archive.extractfile(m), "sha256").digest()
                                                for m in archive}

                    fetch(platform, 503)
                    folder = store.admit(source, data, self.keys, VERSION)
                    fetch(platform, 404, {"Host": remote["hostname"], "X-George-Tunnel": central.tunnel_secret})
                    fetch("unknown", 404)
                    with patch.object(central, "edge_systems", {"one": {"version": "0.1.0", "install": {"platform": platform}}}), \
                            patch.object(central, "update_offers", {}):
                        ws = MagicMock()
                        central.offer_update("one", ws)
                        self.assertEqual(json.loads(ws.send.call_args.args[0])["version"], VERSION)
                    self.assertTrue(pairing.ready(platform))
                    self.assertTrue(pairing.ready("linux-arm64"))
                    self.assertIsNone(releases.offer("linux-arm64"))
                    self.assertEqual(releases.offer(platform)["version"], VERSION)
                    code, _ = pairing.create_code("one")
                    self.assertEqual(pairing.redeem(code), "one")
                    bad = data / "bad-app"
                    (bad / "controller").mkdir(parents=True)
                    for content in (None, "broken", '{"keys":[]}'):
                        if content:
                            (bad / FILES[1]).write_text(content)
                        unavailable = Releases.installed(bad, data, VERSION)
                        self.assertFalse(unavailable.ready(platform))
                        self.assertIsNone(unavailable.offer(platform))
                        with self.assertRaises(ValueError):
                            unavailable.install_bundle(platform)
                    with patch.object(pairing.releases, "companion", store.Companion(data, {"other": bytes(32)})):
                        fetch(platform, 503)
                    with patch("server.updates.tempfile.TemporaryFile", side_effect=OSError):
                        fetch(platform, 503)
                    streams = []

                    def disconnect(stream, destination, length):
                        streams.append(stream)
                        raise ConnectionResetError

                    with patch.object(central.shutil, "copyfileobj", disconnect):
                        with closing(HTTPConnection(*http.server_address, timeout=15)) as client:
                            client.request("GET", "/install/bundle.tar.gz?platform=linux-arm64")
                            with client.getresponse() as response:
                                self.assertEqual(response.status, 200)
                                self.assertEqual(response.read(1), b"")
                    self.assertTrue(streams[0].closed)
                    expected = {"version": VERSION.encode(), "app.tar.gz": app,
                                sig.STATEMENT_FILE: json.dumps(release).encode()}
                    self.assertEqual(fetch("linux-x64", 200), {k: hashlib.sha256(v).digest() for k, v in expected.items()})
                    expected.update({"runtime.tar.gz": runtime, "runtime-id": hashlib.sha256(runtime).hexdigest()[:16].encode()})
                    tracemalloc.start()
                    try:
                        actual = fetch(platform, 200)
                        self.assertLess(tracemalloc.get_traced_memory()[1], len(runtime) // 2)
                    finally:
                        tracemalloc.stop()
                    self.assertEqual(actual, {k: hashlib.sha256(v).digest() for k, v in expected.items()})
                    path = folder / name
                    before = path.stat()
                    with path.open("r+b") as output:
                        output.seek(-1, 2)
                        output.write(b"X")
                    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                    fetch(platform, 503)
                finally:
                    http.shutdown()
                    thread.join()

    def test_companion_updates(self):
        from server import controller_store as store
        from server import updates

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            platform = PLATFORMS[0]
            source, name, release, app, runtime = self._installer_source(data, platform)
            with patch.dict(updates.captured):
                updates.capture(data, [])
                (data / "VERSION").write_text("1.2.4")
                server = Releases(data, [], companion=store.Companion(data, self.keys))
                request = dict(version=VERSION, part="runtime", offset=0)
                self.assertIsNone(server.offer(platform))
                self.assertIn("error", server.chunk(platform, request))
                folder = store.admit(source, data, self.keys, VERSION)
                wrong = Releases(data, [], companion=store.Companion(data, {"other": bytes(32)}))
                self.assertIsNone(wrong.offer(platform))
                self.assertIsNone(server.offer("linux-x64"))
                digest = hashlib.sha256(runtime).hexdigest()
                width = updates.CHUNK_BYTES
                with patch.object(store.companion, "verify", wraps=store.companion.verify) as verify:
                    tracemalloc.start()
                    try:
                        offer = server.offer(platform)
                        self.assertEqual(offer, dict(type="update_offer", version=VERSION, release=release,
                            app=dict(size=len(app), sha256=hashlib.sha256(app).hexdigest()),
                            runtime=dict(size=len(runtime), sha256=digest, id=digest[:16])))
                        for part, raw in (("app", app), ("runtime", runtime)):
                            for offset in [1, *range(0, len(raw), width)]:
                                reply = server.chunk(platform, dict(request, part=part, offset=offset))
                                self.assertEqual(reply, dict(type="update_chunk", part=part, offset=offset,
                                    data=base64.b64encode(raw[offset:offset + width]).decode("ascii")))
                        self.assertLess(tracemalloc.get_traced_memory()[1], len(runtime) // 2)
                    finally:
                        tracemalloc.stop()
                    verify.assert_called_once()
                for change in (dict(version="1.2.4"), dict(offset=True), dict(offset=len(runtime)), dict(part="x")):
                    self.assertIn("error", server.chunk(platform, dict(request, **change)))
                path = folder / name
                before = path.stat()
                with path.open("r+b") as output:
                    output.write(b"X")
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                self.assertIn("error", server.chunk(platform, request))
                self.assertIsNone(server.offer(platform))
                (folder / sig.STATEMENT_FILE).unlink()
                self.assertIsNone(server.offer(platform))
                self.assertIn("error", server.chunk(platform, dict(request, part="app")))

    def _change_version(self, data, source, newer):
        from server import controller_store as store

        project = data / "project"
        for name in FILES:
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.root / name, project / name)
        (project / "VERSION").write_text(newer)
        releases = Releases(project, FILES)
        statement = source / sig.STATEMENT_FILE
        body = json.loads(json.loads(statement.read_bytes())["statement"])
        body.update(version=newer, app=signer._contents(releases.app_entries()))
        (source / store.companion.APP).write_bytes(releases.app()["data"])
        self._sign_companion(source, body)
        return statement

    def test_controller_download_startup(self):
        import sys
        from unittest.mock import MagicMock, call

        from server import controller_download as download

        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text(json.dumps(dict(edge_ids=["one"], secrets_file="tokens.json", database_file="test.db")))
            config.with_name("tokens.json").write_text(json.dumps(dict(edge_tokens=dict(one="test"))))
            with patch.dict(sys.modules, {"server.ha_rules": MagicMock()}), patch.object(
                    sys, "argv", ["central", "--config", str(config)]):
                import central

            services = {name: MagicMock() for name in (
                "socket", "threading", "initialize_database", "accounts", "mailer", "automations", "camera_mirror",
                "serve_websocket", "pairing", "satellites", "load_remote", "HomeUpdate")}
            started = []

            def thread(**kwargs):
                return MagicMock(start=lambda: started.append(kwargs))

            services["threading"].Thread = thread
            with patch.dict(vars(central), **services, config_path=config, APP_VERSION=VERSION, listen_addresses=[],
                            config={"websocket_port": 9000}, node_config=None, remote_config=None), patch("builtins.print"):
                for installed in (False, True):
                    central.installed_home = installed
                    started.clear()
                    central.initialize_services()
                    workers = [w for w in started if w["target"] is download.prepare]
                    self.assertEqual(len(workers), int(installed))
                self.assertIn(central.home_update.follow, [w["target"] for w in started])
                worker = workers[0]
                self.assertTrue(worker["daemon"])
                central.APP_VERSION = "9.9.9"
                failures = [OSError("https://example.invalid/secret") for _ in range(8)]
                with patch.object(download, "ensure", side_effect=[*failures, Path(tmp)]) as ensure, patch.object(
                        download.time, "sleep") as sleep, patch("builtins.print") as log:
                    worker["target"](*worker["args"])
                self.assertEqual(ensure.call_args_list, [call(config.parent, VERSION)] * 9)
                self.assertEqual(sleep.call_args_list, [call(n) for n in (60, 120, 240, 480, 960, 1920, 3600, 3600)])
                self.assertNotIn("secret", str(log.call_args_list))

    def test_online_home_controller_packages(self):
        from threading import enumerate as threads

        from server import controller_download as download
        from server import controller_store as store
        from server import home_update

        with tempfile.TemporaryDirectory() as tmp, patch.object(sig, "load_keys", return_value=self.keys):
            data = Path(tmp)
            old = "1.2.2"
            files = {home_update.NEWEST: self.sidecar.read_bytes(),
                     home_update.FILE % (VERSION, package.file_name(VERSION)): self.update.read_bytes()}
            source = data / "assets"
            source.mkdir()
            self._companion(source)
            for version in (VERSION, old):
                if version == old:
                    self._change_version(data, source, old)
                files.update({download.BASE + version + "/" + p.name: p.read_bytes() for p in source.iterdir()})

            calls, announced = [], []

            def opener(url, timeout):
                calls.append(url)
                raw = files[url]
                if isinstance(raw, Exception):
                    raise raw
                stream = io.BytesIO(raw)
                stream.status, stream.headers = 200, {}
                return stream

            home = home_update.HomeUpdate(data, old, "3.13", lambda: False, None, announced.append,
                                          updater=data / "state", opener=opener, log=lambda _: None,
                                          ensure_controller=lambda d, v: download.ensure(d, v, opener=opener))
            self.assertEqual(home.look()["available"]["version"], VERSION)
            home.inbox.mkdir()
            ready = home.inbox / "download.update"

            def install():
                calls.clear()
                home.install()
                for thread in threads():
                    if thread.name == "home-update":
                        thread.join(10)
                self.assertIsNone(home.view()["download"])

            rollback = download.BASE + old + "/" + sig.STATEMENT_FILE
            candidate = download.BASE + VERSION + "/app.tar.gz"
            for url, problem in ((rollback, FileNotFoundError()), (candidate, TimeoutError()), (candidate, b"bad")):
                ready.write_bytes(b"stale")
                with patch.dict(files, {url: problem}):
                    install()
                self.assertEqual(calls.count(url), 1)
                self.assertEqual(home.view()["failure"], "controller_download")
                self.assertEqual(home.view()["version"], old)
                self.assertFalse(announced or home.waiting() or ready.exists() or (home.inbox / "download.part").exists())
                if url == candidate:
                    store.lookup(data, self.keys, old)

            install()
            self.assertNotIn(rollback, calls)
            self.assertIsNone(home.view()["failure"])
            self.assertEqual(announced, [VERSION])
            self.assertEqual(json.loads((home.inbox / "request.json").read_bytes()), {"op": "install_download"})
            self.assertEqual(ready.read_bytes(), self.update.read_bytes())
            for version in (old, VERSION):
                store.lookup(data, self.keys, version)

    def test_controller_download(self):
        from server import controller_download as download
        from server import controller_store as store

        with tempfile.TemporaryDirectory() as tmp, patch.object(sig, "load_keys", return_value=self.keys) as keys:
            data = Path(tmp)
            source = data / "source"
            source.mkdir()
            self._companion(source)
            old = store.admit(source, data, self.keys, VERSION)
            original = store.lookup(data, self.keys, VERSION, serving=True)
            version = "1.2.4"
            self._change_version(data, source, version)
            names = ["app.tar.gz", "macos-arm64-runtime.tar.gz", "macos-x64-runtime.tar.gz",
                     "windows-x64-runtime.tar.gz"]
            assets = {name: (source / name).read_bytes() for name in names}
            pins = {name: dict(size=len(raw), sha256=hashlib.sha256(raw).hexdigest()) for name, raw in assets.items()}
            body = sig.statement_of(sig.read_statement(source))

            body.pop("downloads")

            def signed(**changes):
                return json.dumps(signer.signature_of(json.dumps(dict(body, **changes)), [self.private])).encode()

            metadata = signed(downloads=pins)
            base = "https://github.com/gyorgyreti/perecix-home/releases/download/v1.2.4/"
            calls = []

            def fetch(meta=metadata, **overrides):
                calls.clear()
                files = {"RELEASE.json": meta, **assets, **overrides}

                def opener(url, *, timeout):
                    self.assertTrue(0 < timeout <= 30)
                    calls.append(url)
                    raw = files[url.split("/")[-1]]
                    if isinstance(raw, Exception):
                        raise raw
                    stream = io.BytesIO(raw)
                    stream.status, stream.headers = 200, {}
                    return stream

                return download.ensure(data, version, opener=opener)

            for bad in (b"{}", b"{", b"x" * 262145, signed(), signed(version=VERSION, downloads=pins),
                        metadata.replace(b"1.2.4", b"1.2.5"), signed(downloads={**pins, names[-1]: {}}),
                        signed(downloads={**pins, names[-1]: dict(size=True, sha256="0"*64)})):
                with self.assertRaises((ValueError, sig.Refused)):
                    fetch(bad)
                self.assertEqual(calls, [base + "RELEASE.json"])
            with self.assertRaises(ValueError):
                download.ensure(data, "../latest", opener=self.fail)
            with self.assertRaises(ValueError):
                download._ReleaseRedirect().redirect_request(None, None, 302, "", {}, "https://example.org/")
            # Correct transport hashes cannot override the signed package contents.
            with self.assertRaises(sig.Refused):
                fetch(signed(downloads=pins, app="0"*64))
            last = assets[names[-1]]
            for bad in (last[:-1], last + b"x", b"!" + last[1:], TimeoutError(), FileNotFoundError()):
                with self.assertRaises((ValueError, OSError)):
                    fetch(**{names[-1]: bad})
            with patch.object(store, "copy_checked", side_effect=OSError("disk full")), self.assertRaises(OSError):
                fetch()
            self.assertEqual(list(old.parent.iterdir()), [old])
            self.assertFalse(list(data.glob(".download-*")))
            self.assertEqual(store.lookup(data, self.keys, VERSION, serving=True), original)
            current = fetch()
            self.assertEqual(calls, [base + name for name in ["RELEASE.json", *names]])
            self.assertEqual(fetch(), current)
            self.assertEqual(calls, [])
            keys.assert_called_with()
            keys.return_value = {"other": bytes(32)}
            with self.assertRaises(sig.Refused):
                fetch()
            self.assertEqual(calls, [])


    def test_installed_download_pins(self):
        from server import controller_store as store

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            source = data / "source"
            source.mkdir()
            self._companion(source)
            body = sig.statement_of(sig.read_statement(source))
            pins = body.pop("downloads")
            name = store.companion.APP
            pin = pins[name]
            invalid = [body, dict(body, downloads={}), dict(body, downloads={**pins, "extra": pin})]
            for change in (dict(size=True), dict(size=1.0), dict(size=0), dict(size=store.LIMITS[name] + 1),
                           dict(size=pin["size"] + 1), dict(sha256=42), dict(sha256="A"*64),
                           dict(sha256="0"*64), dict(extra=True)):
                invalid.append(dict(body, downloads={**pins, name: {**pin, **change}}))
            for statement in invalid:
                signed = signer.signature_of(json.dumps(statement), [self.private])
                (source / sig.STATEMENT_FILE).write_text(json.dumps(signed))
                with self.assertRaises(ValueError):
                    store.admit(source, data, self.keys, VERSION)
            with self.assertRaises(FileNotFoundError):
                store.lookup(data, self.keys, VERSION)

    def test_controller_store_lookup(self):
        from server import controller_store as store

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            source = data / "source"
            source.mkdir()
            self._companion(source)
            old = store.admit(source, data, self.keys, VERSION)
            original = store.companion.verify(old, self.keys, VERSION)
            newer = "1.2.4"
            with self.assertRaises(FileNotFoundError):
                store.lookup(data, self.keys, newer)
            with self.assertRaises(ValueError):
                store.lookup(data, self.keys, "../" + VERSION)
            with self.assertRaises(sig.Refused):
                store.lookup(data, {"other": bytes(32)}, VERSION)

            statement = self._change_version(data, source, newer)
            current = store.admit(source, data, self.keys, newer)
            with self.assertRaises(FileNotFoundError):
                store.lookup(data, self.keys, "1.2.2")
            self.assertEqual(store.lookup(data, self.keys, VERSION), old)
            self.assertEqual(store.lookup(data, self.keys, newer), current)
            shutil.copyfile(old / sig.STATEMENT_FILE, current / sig.STATEMENT_FILE)
            with self.assertRaises(sig.Refused):
                store.lookup(data, self.keys, newer)
            shutil.copyfile(statement, current / sig.STATEMENT_FILE)
            app = current / store.companion.APP
            raw = app.read_bytes()
            app.write_bytes(raw[:4] + bytes([raw[4] ^ 1]) + raw[5:])
            with self.assertRaises(ValueError):
                store.lookup(data, self.keys, newer, serving=True)
            app.write_bytes(b"bad")
            with self.assertRaises(sig.Refused):
                store.lookup(data, self.keys, newer)
            self.assertEqual(store.companion.verify(old, self.keys, VERSION), original)

    @unittest.skipUnless(os.name == "posix", "POSIX directory lock")
    def test_controller_store_publication_lock(self):
        import fcntl

        from server import controller_store as store

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            source = data / "source"
            source.mkdir()
            self._companion(source)
            root = data / "controller-packages"
            target = root / VERSION
            rename = Path.rename
            lstat = Path.lstat
            checks = []

            def probe():
                fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    checks.append(True)
                finally:
                    os.close(fd)

            def check(path):
                if path == target:
                    probe()
                return lstat(path)

            def publish(path, destination):
                probe()
                return rename(path, destination)

            with patch.object(Path, "lstat", check), patch.object(Path, "rename", publish):
                self.assertEqual(store.admit(source, data, self.keys, VERSION), target)
            self.assertEqual(len(checks), 2)

    def test_controller_store_concurrent(self):
        from server import controller_store as store

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            source = data / "source"
            source.mkdir()
            self._companion(source)
            root = data / "controller-packages"
            target = root / VERSION
            ready = Barrier(2, timeout=5)
            sync = store._sync_directory

            def synchronize(path):
                sync(path)
                if path.name.startswith(".incoming-"):
                    ready.wait()

            with patch.object(store, "_sync_directory", synchronize), ThreadPoolExecutor(2) as pool:
                writers = [pool.submit(store.admit, source, data, self.keys, VERSION) for _ in range(2)]
                self.assertEqual([writer.result() for writer in writers], [target, target])
            original = target.stat()
            self.assertEqual(store.admit(source, data, self.keys, VERSION), target)
            self.assertEqual(target.stat().st_ino, original.st_ino)
            self.assertEqual(list(root.iterdir()), [target])

    def test_machine_controller_gate(self):
        from contextlib import ExitStack
        from types import SimpleNamespace
        from unittest.mock import Mock

        from boot.update import machine, offline
        from server import controller_store as store
        from tests.test_home_update import make_update

        old = "1.2.2"
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root = Path(tmp)
            system = Mock(spec=machine.System, python="3.13")
            system.check_controllers = machine.System().check_controllers
            home = machine.Machine(root, system, log=lambda message: None)
            app = home.release(old) / "app"
            python = app.parent / "venv/bin/python"
            (app / "controller").mkdir(parents=True)
            (app / "VERSION").write_text(old, encoding="utf-8")
            shutil.copyfile(self.root / FILES[1], app / "controller" / sig.KEYS_FILE)
            home.data.mkdir(parents=True)
            source = root / f"perecix-controller-{VERSION}"
            source.mkdir()
            self._companion(source)
            enter = stack.enter_context
            uid = os.geteuid() if hasattr(os, "geteuid") else 123
            uid = uid or 123
            enter(patch.object(offline, "OPT", home.opt))
            enter(patch.object(offline, "DATA", home.data))
            enter(patch.object(offline, "account", return_value=(uid, 456)))
            enter(patch.object(offline, "confirmed", return_value=(app, python)))
            enter(patch.object(offline, "trusted"))
            enter(patch.object(machine, "sync_folder"))
            enter(patch.object(os, "sync", create=True))
            enter(patch.object(home, "_room"))
            enter(patch.object(home, "linked", return_value=old))
            snapshot = enter(patch.object(home, "_copy_data"))
            switch = enter(patch.object(home, "point"))
            enter(patch.object(home, "watch"))
            lstat = Path.lstat
            enter(patch.object(Path, "lstat", lambda p: SimpleNamespace(st_uid=0)
                               if p == home.opt / "current" else lstat(p)))
            enter(patch.object(os, "readlink", return_value="releases/" + old))
            enter(patch.object(os, "geteuid", return_value=0, create=True))
            enter(patch.object(os, "getegid", return_value=456, create=True))

            def child(args, **opts):
                self.assertEqual(args, [str(python), "-I", "-B", "-c", offline.CHECK, old, VERSION])
                self.assertEqual(opts, dict(cwd=app, env={}, user=uid, group=456, extra_groups=(), umask=0o077,
                                            stdin=subprocess.DEVNULL, check=True, timeout=600, shell=False))
                self.assertTrue((home.release(VERSION) / ".ready").is_file())
                system.try_out.assert_called_with(home.release(VERSION))
                system.stop.assert_not_called()
                snapshot.assert_not_called()
                switch.assert_not_called()
                with patch.object(os, "geteuid", return_value=uid), patch.object(sys, "argv", ["-c", old, VERSION]), \
                        patch.object(sys, "path", sys.path.copy()):
                    try:
                        exec(args[4], {})
                    except (ValueError, OSError, sig.Refused) as error:
                        raise subprocess.CalledProcessError(1, args) from error

            launch = enter(patch.object(subprocess, "run", side_effect=child))

            def attempt(keys=(self.private,), failure="controller_download"):
                update = make_update(root, VERSION, self.private, keys)
                launch.reset_mock()
                with update.open("rb") as stream:
                    home.install(stream)
                if failure:
                    self.assertEqual(home.state()["result"], dict(state="refused", code=failure, version=VERSION))
                    system.stop.assert_not_called()
                    snapshot.assert_not_called()
                    switch.assert_not_called()
                if failure != "invalid_keys":
                    launch.assert_called_once()

            def publish(version):
                with patch.object(os, "geteuid", return_value=uid), patch.object(sig, "load_keys", return_value=self.keys):
                    return store.import_offline(root, version=version, data_dir=home.data)

            attempt()
            publish(VERSION)
            attempt()
            self._change_version(root, source, old)
            source.rename(root / f"perecix-controller-{old}")
            publish(old)
            packages = home.data / "controller-packages"
            (packages / VERSION).rename(root / "absent")
            attempt()
            (root / "absent").rename(packages / VERSION)
            attempt((), "invalid_keys")
            attempt((Ed25519PrivateKey.generate(),))
            for version in (old, VERSION):
                archive = packages / version / store.companion.APP
                original = archive.read_bytes()
                archive.write_bytes(original + b"x")
                attempt()
                archive.write_bytes(original)
            manifest = packages / VERSION / sig.STATEMENT_FILE
            original = manifest.read_bytes()
            manifest.write_bytes((packages / old / sig.STATEMENT_FILE).read_bytes())
            attempt()
            manifest.write_bytes(original)
            with patch.object(os, "getegid", return_value=0):
                attempt()
            with patch.object(home, "linked", side_effect=lambda name: old if name == "confirmed" else "1.2.1"):
                launch.reset_mock()
                with make_update(root, VERSION, self.private, (self.private,)).open("rb") as stream:
                    home.install(stream)
                self.assertEqual(home.state()["result"]["code"], "controller_download")
                launch.assert_not_called()
                system.stop.assert_not_called()
            attempt(failure=None)
            system.stop.assert_called_once()
            snapshot.assert_called_once()
            switch.assert_called_once_with("current", VERSION)

    def test_controller_store_recovery(self):
        from unittest.mock import Mock

        from boot.update import machine
        from server import controller_store as store
        from tests.test_home_update import PowerCut

        old = "1.2.2"
        with tempfile.TemporaryDirectory() as tmp, patch.object(machine, "sync_folder") as sync, \
                patch.object(os, "sync", create=True), patch.object(os, "chown", create=True):
            root = Path(tmp)
            home = machine.Machine(root, Mock(), log=lambda message: None)
            home.data.mkdir(parents=True)
            home.own.mkdir()
            source = root / "source"
            source.mkdir()
            self._companion(source)
            store.admit(source, home.data, self.keys, VERSION)
            self._change_version(root, source, old)
            store.admit(source, home.data, self.keys, old)
            packages = home.data / machine.STORE
            aside = home.aside / machine.STORE
            identity = packages.stat().st_ino
            (home.data / "plugins").mkdir()
            self.assertEqual(home._copied(), [])
            home._copy_data()
            self.assertFalse((home.snapshot / "data" / machine.STORE).exists())
            home.tell(phase="back", version=VERSION, previous=old)
            rename = os.rename

            def interrupt(src, dst):
                rename(src, dst)
                raise PowerCut

            with patch.object(os, "rename", interrupt):
                for moved in (home.aside, home.data):
                    with self.assertRaises(PowerCut):
                        home.recover()
                    self.assertTrue(moved.is_dir())
            packages.mkdir()
            with self.assertRaisesRegex(FileExistsError, "controller-packages"):
                home.resume()
            self.assertEqual(home.state()["phase"], "back")
            self.assertEqual(aside.stat().st_ino, identity)
            packages.rmdir()
            with patch.object(machine, "link") as link:
                home.resume()
                link.assert_called_once_with(home.opt / "current", "releases/" + old)
                home.recover()
            sync.assert_any_call(home.aside)
            sync.assert_any_call(home.data)
            self.assertTrue((home.data / "plugins").is_dir())
            self.assertEqual(packages.stat().st_ino, identity)
            for version in (old, VERSION):
                self.assertEqual(store.lookup(home.data, self.keys, version), packages / version)

    def test_unsafe_controller_store(self):
        import stat
        from types import SimpleNamespace

        from boot.update import machine

        with tempfile.TemporaryDirectory() as tmp:
            home = machine.Machine(tmp)
            home.data.mkdir(parents=True)
            home.aside.mkdir(parents=True)
            source = home.aside / machine.STORE
            source.mkdir()
            lstat = Path.lstat
            for unsafe in (source, home.data / machine.STORE):
                with patch.object(Path, "lstat", lambda p, unsafe=unsafe: SimpleNamespace(st_mode=stat.S_IFLNK)
                                  if p == unsafe else lstat(p)), self.assertRaisesRegex(OSError, "plain directory"):
                    home._put_data_back()
            with self.assertRaisesRegex(OSError, "Preserving"):
                home.clean()
            self.assertTrue(source.is_dir())

    def test_confirmed_importer(self):
        import stat
        from types import SimpleNamespace

        from boot.update import offline

        release = offline.OPT / "releases/1.0.0"
        python = release / "venv/bin/python"
        app = release / "app"
        info = SimpleNamespace(st_uid=0, st_mode=stat.S_IFREG | 0o755)
        with patch.object(os, "readlink", return_value="releases/1.0.0") as link, \
                patch.object(Path, "lstat", return_value=info), patch.object(os, "access", return_value=True), \
                patch.object(Path, "resolve", return_value=python), \
                patch.object(offline.companion, "plain", return_value=info) as plain:
            self.assertEqual(offline.confirmed(), (app, python))
            plain.assert_any_call(python, False)
            plain.assert_any_call(app / "boot/update/offline.py", False)
            plain.assert_any_call(app / "controller" / sig.KEYS_FILE, False)
            link.return_value = "../other/1.0.0"
            with self.assertRaises(ValueError):
                offline.confirmed()
            link.return_value = "releases/1.0.0"
            for uid, mode in [(123, 0o755), (0, 0o775)]:
                info.st_uid, info.st_mode = uid, mode
                with self.assertRaises(ValueError):
                    offline.confirmed()

    def test_stick_transport(self):
        from contextlib import ExitStack, contextmanager

        from boot.update import offline, stick

        with ExitStack() as stack:
            base = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            data = base / "data"
            data.mkdir()
            mount = base / "stick"
            mount.mkdir()
            source = mount / f"perecix-controller-{VERSION}"
            source.mkdir()
            self._companion(source)
            app = base / "confirmed/app"
            python = app.parent / "venv/bin/python"
            temp = tempfile.TemporaryDirectory
            stages = []
            # The simulated child creates the store as the actual test user on POSIX.
            uid = getattr(os, "geteuid", lambda: 123)() or 123

            def private(**kwargs):
                self.assertEqual(kwargs["dir"], "/tmp")
                folder = temp(dir=base)
                stages.append(Path(folder.name))
                return folder

            def child(args, **opts):
                self.assertTrue(active)
                self.assertEqual(args, [str(python), "-I", "-B", "-c", offline.ENTRY, str(stages[-1]), VERSION])
                self.assertEqual(opts, dict(cwd=app, env={}, user=uid, group=456, extra_groups=(),
                                            umask=0o077, stdin=subprocess.DEVNULL, check=True, timeout=600, shell=False))
                self.assertEqual(set(stages[-1].iterdir()), {stages[-1] / source.name})
                with patch.object(sys, "argv", ["-c", *args[-2:]]), patch.object(sys, "path", sys.path.copy()):
                    with self.assertRaises(PermissionError):
                        offline.receive(*args[-2:])
                    with patch.object(os, "geteuid", return_value=uid):
                        exec(args[4], {})

            enter = stack.enter_context
            enter(patch.object(offline, "DATA", data))
            enter(patch.object(offline, "account", return_value=(uid, 456)))
            enter(patch.object(offline, "confirmed", return_value=(app, python)))
            enter(patch.object(tempfile, "TemporaryDirectory", side_effect=private))
            enter(patch.object(os, "geteuid", return_value=0, create=True))
            enter(patch.object(os, "getegid", return_value=456, create=True))
            keys = enter(patch.object(sig, "load_keys", return_value=self.keys))
            run = enter(patch.object(subprocess, "run", side_effect=child))

            @contextmanager
            def mounted(part):
                nonlocal active
                active = True
                try:
                    yield mount
                finally:
                    active = False

            active = False
            enter(patch.object(stick, "mounted", side_effect=mounted))

            def attempt(version=VERSION):
                try:
                    with stick.mounted("fake") as folder:
                        stick.import_controllers(folder, version)
                finally:
                    self.assertFalse(any(path.exists() for path in stages))

            def reject(version=VERSION):
                with self.assertRaises((ValueError, OSError, sig.Refused)):
                    attempt(version)
                run.assert_not_called()
                self.assertFalse(list(data.iterdir()))

            reject("../1.2.3")
            reject("1.2.4")
            source.rename(mount / "perecix-controller-1.2.4")
            reject("1.2.4")
            (mount / "perecix-controller-1.2.4").rename(source)
            extra = source / "extra"
            extra.touch()
            reject()
            extra.unlink()
            archive = source / "app.tar.gz"
            original = archive.read_bytes()
            archive.unlink()
            reject()
            archive.mkdir()
            reject()
            archive.rmdir()
            archive.write_bytes(original[:-1])
            reject()
            archive.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            reject()
            archive.write_bytes(original)
            import stat
            from types import SimpleNamespace

            lstat = Path.lstat
            for unsafe, info in [(archive, SimpleNamespace(st_mode=stat.S_IFLNK)),
                                 (source, SimpleNamespace(st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT))]:
                with patch.object(Path, "lstat", lambda path, info=info, unsafe=unsafe: info if path == unsafe else lstat(path)):
                    reject()
            with patch.object(shutil, "disk_usage") as usage:
                usage.return_value.free = 0
                reject()
            with patch.object(sig, "load_keys", return_value={}):
                reject()
            run.side_effect = subprocess.TimeoutExpired("python", 600)
            with self.assertRaises(subprocess.TimeoutExpired):
                attempt()
            self.assertFalse(list(data.iterdir()))
            run.side_effect = child
            from boot.update import service
            from server.home_update import HomeUpdate, NotNow

            machine = service.Machine(base, system=SimpleNamespace(python="3.13"))
            machine.keys = lambda version: self.keys
            machine.own.mkdir(parents=True)
            out = machine.own / "stick.update"
            enter(patch.object(stick, "listed", return_value={"blockdevices": [
                {"tran": "usb", "fstype": "vfat", "path": "fake"}]}))
            enter(patch("boot.update.machine.sync_folder"))

            def search(installed):
                machine.linked = lambda name: installed
                home = HomeUpdate(data, installed, "3.13", lambda: False, None, keys=self.keys, updater=machine.own,
                                  ensure_controller=lambda *_: self.fail("unexpected online download"))
                out.write_bytes(b"stale")
                home.look_on_stick()
                request = home.inbox / "request.json"
                op = json.loads(request.read_text(encoding="utf-8"))["op"]
                request.unlink()  # stand in for the POSIX-only request reader
                service.answer(machine, op)
                self.assertFalse(active)
                result = home.view()["stick"]
                self.assertFalse(out.with_suffix(".partial").exists())
                if result["state"] != "found":
                    self.assertFalse(out.exists())
                    with self.assertRaises(NotNow):
                        home.install_from_stick()
                return result

            self.assertEqual(search("1.0.0")["state"], "none")
            keys.reset_mock()
            self.assertEqual(search(VERSION), {"state": "controllers", "version": VERSION})
            self.assertEqual([c.args for c in keys.call_args_list], [(app / "controller" / sig.KEYS_FILE,), ()])
            self.assertEqual((data / "controller-packages" / VERSION / archive.name).read_bytes(), original)

            shutil.copyfile(self.update, mount / package.file_name(VERSION))
            source.rename(mount / "perecix-controller-1.0.0")
            self.assertEqual(search("1.0.0"), {"state": "none", "code": "controller_import"})
            (mount / "perecix-controller-1.0.0").rename(source)
            archive.write_bytes(original[:-1])
            self.assertEqual(search("1.0.0")["state"], "none")
            archive.write_bytes(original)
            shutil.rmtree(data / "controller-packages")
            self.assertEqual(search("1.0.0"), {"state": "found", "version": VERSION})
            self.assertEqual(out.read_bytes(), self.update.read_bytes())
            self.assertEqual((data / "controller-packages" / VERSION / archive.name).read_bytes(), original)
            self.assertFalse(any(path.exists() for path in stages))

    def test_offline_import(self):
        from server import controller_store as store

        with patch.object(os, "geteuid", return_value=0, create=True):
            with self.assertRaises(PermissionError):
                store.import_offline(None, version=VERSION, data_dir=None)

        with tempfile.TemporaryDirectory() as tmp, patch.object(sig, "load_keys", return_value=self.keys) as keys:
            base = Path(tmp)
            data = base / "data"
            data.mkdir()
            source = base / f"perecix-controller-{VERSION}"
            source.mkdir()
            self._companion(source)

            def run(version=VERSION):
                return store.import_offline(base, version=version, data_dir=data)

            def reject(version=VERSION):
                with self.assertRaises((ValueError, OSError, sig.Refused)):
                    run(version)
                self.assertFalse(list((data / "controller-packages").glob("*")))

            reject("../1.2.3")
            reject("1.2.4")
            wrong = source.rename(base / "perecix-controller-1.2.4")
            reject("1.2.4")
            wrong.rename(source)
            keys.return_value = {"unknown": next(iter(self.keys.values()))}
            reject()
            keys.return_value = {}
            reject()
            keys.return_value = self.keys
            extra = source / "extra"
            extra.touch()
            reject()
            extra.unlink()
            app = source / store.companion.APP
            saved = app.rename(base / "saved")
            reject()
            app.write_bytes(saved.read_bytes()[:-1])
            reject()
            app.unlink()
            try:
                app.symlink_to(saved)
            except OSError:
                # Simulate a link on Windows hosts without symlink privileges.
                import stat
                from types import SimpleNamespace

                app.write_bytes(saved.read_bytes())
                original = Path.lstat
                link = SimpleNamespace(st_mode=stat.S_IFLNK)
                with patch.object(Path, "lstat", lambda path: link if path == app else original(path)):
                    reject()
                app.unlink()
            else:
                reject()
                app.unlink()
            saved.rename(app)
            with patch.dict(store.LIMITS, {app.name: 1}):
                reject()
            self.assertEqual(run(), store.lookup(data, self.keys, VERSION))
            keys.assert_called_with()

    def test_controller_store(self):
        from server import controller_store as store

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            source = data / "source"
            source.mkdir()
            self._companion(source)
            root = data / "controller-packages"
            target = root / VERSION

            def admit(keys=self.keys, version=VERSION):
                return store.admit(source, data, keys, version)

            def no_space(fd):
                self.assertFalse(target.exists())
                self.assertEqual(len(list(root.glob(".incoming-*"))), 1)
                raise OSError(28, "No space")

            with patch.object(store, "_sync_directory"), patch.object(store.os, "fsync", no_space):
                with self.assertRaises(OSError):
                    admit()
            self.assertEqual(list(root.iterdir()), [])
            self.assertEqual(admit(), target)
            original = store.companion.verify(target, self.keys, VERSION)
            inode = target.stat().st_ino
            self.assertEqual(admit(), target)
            self.assertEqual(target.stat().st_ino, inode)
            for keys, version in (({"other": bytes(32)}, VERSION), (self.keys, "1.2.4")):
                with self.assertRaises(sig.Refused):
                    admit(keys, version)

            app = source / store.companion.APP
            raw = app.read_bytes()
            # Same signed content, distinct gzip header and byte inventory.
            app.write_bytes(raw[:4] + bytes([raw[4] ^ 1]) + raw[5:])
            with self.assertRaises(ValueError):
                store.companion.verify(source, self.keys, VERSION)
            with self.assertRaises(ValueError):
                admit()
            app.write_bytes(b"bad")
            with self.assertRaises(sig.Refused):
                admit()
            app.unlink()
            with self.assertRaises(ValueError):
                admit()
            other = data / "other"
            other.write_bytes(raw)
            app.hardlink_to(other)
            with self.assertRaises(ValueError):
                admit()
            app.unlink()
            app.write_bytes(raw)
            self.assertEqual(list(root.iterdir()), [target])
            self.assertEqual(store.companion.verify(target, self.keys, VERSION), original)
            existing = target / app.name
            existing.unlink()
            with self.assertRaises(ValueError):
                admit()
            self.assertFalse(existing.exists())

    def test_companion(self):
        from server import controller_companion as companion

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self._companion(folder)
            release = folder / sig.STATEMENT_FILE

            def check(keys=self.keys, version=VERSION):
                return companion.verify(folder, keys, version)

            receipts = check()
            self.assertEqual(len(receipts), 5)
            output = subprocess.check_output([sys.executable, "-m", "server.controller_companion",
                                              folder, VERSION, self.root / FILES[1]])
            self.assertEqual(json.loads(output), receipts)
            runtime = folder / companion.RUNTIMES[PLATFORMS[0]]
            data = runtime.read_bytes()
            self.assertEqual(receipts[runtime.name], dict(size=len(data), sha256=hashlib.sha256(data).hexdigest()))
            with patch.object(companion.updater, "MAX_RUNTIME_BYTES", len(data) - 1):
                with self.assertRaises(ValueError):
                    check()
            for broken in (data[:-1], data[:len(data)//2], data[:-8] + bytes(8)):
                runtime.write_bytes(broken)
                with self.assertRaises(sig.Refused):
                    check()
            runtime.write_bytes(data)
            changed = bytearray(data)
            changed[4] ^= 1
            runtime.write_bytes(changed)
            with self.assertRaises(ValueError):
                check()
            runtime.write_bytes(data)
            for keys, version in (({}, VERSION), ({"other": bytes(32)}, VERSION), (self.keys, "1.2.4")):
                with self.assertRaises(sig.Refused):
                    check(keys, version)
            extra = folder / "extra"
            extra.mkdir()
            with self.assertRaises(ValueError):
                check()
            extra.rmdir()
            for path in list(folder.iterdir()):
                data = path.read_bytes()
                path.unlink()
                with self.assertRaises(ValueError):
                    check()
                path.write_bytes(data)
                if path != release:
                    path.write_bytes(b"bad")
                    with self.assertRaises(sig.Refused):
                        check()
                    path.write_bytes(data)
            signed = sig.read_statement(folder)
            app = folder / companion.APP
            original = app.read_bytes()
            for name in ("app/../escape", "app/VERSION"):
                entries = [("app/" + n, self.root / n) for n in FILES]
                entries.append((name, self.root / "edge.py"))
                app.write_bytes(_package(entries))
                statement = sig.statement_of(signed)
                statement["app"] = sig.contents_hash((n, p.read_bytes()) for n, p in entries)
                release.write_text(json.dumps(signer.signature_of(json.dumps(statement), [self.private])))
                with self.assertRaises(ValueError):
                    check()
            release.write_text(json.dumps(signed))
            for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                with tarfile.open(app, "w:gz") as archive:
                    link = tarfile.TarInfo("app/edge.py")
                    link.type, link.linkname = kind, "../outside"
                    archive.addfile(link)
                # tarfile versions expose the link either to Header.frombuf or to the regular-file check.
                with self.assertRaises((sig.Refused, ValueError)):
                    check()
            app.write_bytes(original)
            signed["signatures"][0]["signature"] = "AAAA"
            release.write_text(json.dumps(signed))
            with self.assertRaises(sig.Refused):
                check()
            for platform in (*PLATFORMS, "extra"):
                statement = sig.statement_of(signed)
                statement["runtimes"][platform] = "0"*64
                release.write_text(json.dumps(signer.signature_of(json.dumps(statement), [self.private])))
                with self.assertRaises((ValueError, sig.Refused)):
                    check()
            with release.open("wb") as stream:
                stream.truncate(262145)
            with self.assertRaises(ValueError):
                check()
            for name in ("../x", "/x", "C:/x", "app/../x", "app/CON", "app/a\\b"):
                with self.assertRaises(ValueError):
                    companion.safe_names({name: b""})

    def test_streaming(self):
        from server import controller_companion as companion

        payload = b"x" * (8 * 1024 * 1024)
        entries = [("z", payload), ("a" * 140, b"wheel")]
        expected = sig.contents_hash(entries)
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for name, data in entries:
                member = tarfile.TarInfo(name)
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
        raw = buffer.getvalue()
        compressed = gzip.compress(raw)

        def verify(data=compressed):
            return companion.package(companion.ReceiptReader(io.BytesIO(data), len(data)), expected, False)

        tracemalloc.start()
        try:
            with patch.object(Path, "read_bytes", side_effect=AssertionError):
                self.assertEqual(verify(), {})
            self.assertLess(tracemalloc.get_traced_memory()[1], len(payload) // 2)
        finally:
            tracemalloc.stop()
        with patch.object(companion, "MAX_MEMBERS", 1), self.assertRaises(ValueError):
            verify()
        with patch.object(companion.updater, "MAX_UNPACKED_BYTES", len(payload)), self.assertRaises(ValueError):
            verify()
        with self.assertRaises(sig.Refused):
            verify(gzip.compress(raw[:1024]))
        with self.assertRaises(sig.Refused):
            verify(gzip.compress(raw[:512] + b"Y" + raw[513:]))
        for names in (["x", "X"], ["x", "x"], ["a?"], ["x."], ["aux.txt"]):
            with self.assertRaises(ValueError):
                companion.safe_names(names)
