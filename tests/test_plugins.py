"""Plugins (controller/plugins.py, server/plugins.py, devtool/python/build_plugins.py): the definition's check, the
requirements, the packages (the same inputs give the same bytes), a controller's store (piece by piece, the hash
checked, unpacked safely, removed), where each goes (central only, essential everywhere, where a device needs it),
turning on and off (licence at the first install, needed plugins, conflicts), the central-role rule, and the whole way
on a real central with a controller that knows the plugin messages."""

import base64
import copy
import gzip
import hashlib
import io
import json
import sqlite3
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "devtool" / "python"))

import build_plugins  # noqa: E402

from controller import plugins as standard  # noqa: E402
from server import plugins as central_plugins  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "plugins"
DIST = ROOT / "tests" / "fixtures" / "plugins-dist"
NODE = {"facts": {"os": "darwin", "os_version": "14.5", "machine": "arm64", "memory_gb": 16}, "app": "0.107.0",
        "disk_free_gb": 100, "hardware": {"bluetooth": True}, "platform": "macos-arm64"}


def system(installed=None, busy=None, protocol=1):
    return {"version": "0.107.0", "disk_free_gb": 50,
            "plugins": {"protocol": protocol, "installed": installed or {}, "busy": busy or {},
                        "facts": {"os": "darwin", "os_version": "14.5", "machine": "arm64", "memory_gb": 16}},
            "machine": {"capabilities": {"bluetooth": True}}}


class DefinitionTest(unittest.TestCase):
    def test_the_fixtures_and_the_shipped_plugins_are_right(self):
        for root in (FIXTURES, ROOT / "plugins"):
            definitions = standard.load(root)
            for pid, definition in definitions.items():
                with self.subTest(plugin=pid):
                    self.assertEqual(standard.check(definition, definitions), [])

    def test_wrong_definitions_are_told(self):
        definitions = standard.load(FIXTURES)
        bad = copy.deepcopy(definitions["test-hello"])
        bad.update(id="Bad Id", criticality="maybe", runs_on="moon", kind=["toy"], conflicts=["test-needs-hello"])
        bad["requires"] = {"plugins": {"nope": "*"}, "machine": ["sparc"], "hardware": ["laser"], "os": {"beos": "*"}}
        bad["_hu"] = {}
        problems = " | ".join(standard.check(bad, definitions))
        for text in ("id:", "criticality", "runs_on", "kind", "Hungarian", "nope does not exist", "requires.machine",
                     "requires.hardware", "requires.os"):
            self.assertIn(text, problems)
        looped = copy.deepcopy(definitions)
        looped["test-hello"]["requires"] = {"plugins": {"test-needs-hello": "*"}}
        self.assertIn("requires.plugins: a cycle", standard.check(looped["test-hello"], looped))
        clash = copy.deepcopy(definitions["test-needs-hello"])
        clash["conflicts"] = ["test-hello"]
        self.assertIn("conflicts: test-hello is also required", standard.check(clash, definitions))

    def test_versions_and_requirements(self):
        self.assertTrue(standard.satisfies("14.5", ">=14"))
        self.assertTrue(standard.satisfies("0.107.0", ">=0.100.0,<1.0.0"))
        self.assertFalse(standard.satisfies("10.0", ">=11"))
        self.assertTrue(standard.satisfies("1", "*"))
        definition = {"requires": {"os": {"darwin": ">=15", "linux": "*"}, "machine": ["x64"], "app": ">=9.0.0",
                                   "resources": {"memory_gb": 32, "disk_gb": 500}, "hardware": ["gpu"],
                                   "plugins": {"other": "*"}},
                      "conflicts": ["rival"], "sources": {"linux-x64": []}, "_packages": {"linux-x64": {}}}
        codes = [code for code, _ in standard.problems(definition, NODE, enabled={"rival"})]
        self.assertEqual(codes, ["os_version", "machine", "app", "no_package", "memory", "disk", "hardware", "plugin", "conflict"])
        self.assertEqual(standard.problems({"requires": {}}, NODE), [])

    def test_needs_and_dependents(self):
        definitions = standard.load(FIXTURES)
        self.assertEqual(standard.needs("test-needs-hello", definitions), ["test-hello"])
        self.assertEqual(standard.dependents("test-hello", definitions, {"test-hello", "test-needs-hello"}), ["test-needs-hello"])


class PackageTest(unittest.TestCase):
    def test_the_same_inputs_give_the_same_package(self):
        definition = standard.load(FIXTURES)["test-hello"]
        first = build_plugins.pack(build_plugins.package_entries(definition, "any", "/nonexistent"))
        second = build_plugins.pack(build_plugins.package_entries(definition, "any", "/nonexistent"))
        self.assertEqual(first, second)
        # packages.json is current: the published package has its hash and the same content (the compressed bytes
        # may differ on another machine's zlib; the release is built on one machine).
        published = DIST / "any" / "plugins" / ("test-hello-%s.tar.gz" % definition["_packages"]["any"]["sha256"][:16])
        self.assertEqual(hashlib.sha256(published.read_bytes()).hexdigest(), definition["_packages"]["any"]["sha256"])
        self.assertEqual(gzip.decompress(first), gzip.decompress(published.read_bytes()))
        with tarfile.open(fileobj=io.BytesIO(first)) as archive:
            self.assertEqual(sorted(archive.getnames()), ["LICENSE.txt", "files/hello.txt", "plugin.json", "strings.hu.json"])

    def test_a_pinned_source_with_another_hash_is_refused(self):
        definition = dict(standard.load(FIXTURES)["test-hello"])
        item = {"url": "https://example.invalid/x.bin", "sha256": "0" * 64}
        with tempfile.TemporaryDirectory() as cache, self.assertRaises(SystemExit):
            build_plugins.source_entries(definition, item, cache, fetch=lambda url: b"not that")

    def test_unpacking_refuses_a_name_outside(self):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w:gz") as archive:
            info = tarfile.TarInfo("../evil.txt")
            info.size = 1
            archive.addfile(info, io.BytesIO(b"x"))
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(standard.PluginError):
            standard.unpack(raw.getvalue(), Path(folder) / "p")


class StoreTest(unittest.TestCase):
    def test_piece_by_piece_checked_installed_and_removed(self):
        data = (DIST / "any" / "plugins").glob("test-hello-*.tar.gz").__next__().read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            store = standard.Store(folder, log=lambda *_: None)
            sent = []

            def send(message):
                sent.append(message)
                offset = message["offset"]
                store.chunk({"type": "plugin_chunk", "id": "test-hello", "sha256": sha, "offset": offset,
                             "data": base64.b64encode(data[offset:offset + 300]).decode()})
            store.offer({"id": "test-hello", "version": 1, "sha256": sha, "size": len(data)}, send)
            for _ in range(50):
                if store.installed():
                    break
                time.sleep(0.05)
            self.assertEqual(store.installed(), {"test-hello": {"version": 1, "sha256": sha}})
            self.assertGreater(len(sent), 1)  # in pieces
            self.assertEqual((store.path("test-hello") / "files" / "hello.txt").read_text(), "hello from a plugin\n")
            report = store.report()
            self.assertEqual((report["protocol"], report["busy"]), (standard.PROTOCOL, {}))
            # The same one again: nothing to do; a wrong hash: refused, told as failed.
            store.offer({"id": "test-hello", "version": 1, "sha256": sha, "size": len(data)}, lambda message: self.fail())
            with self.assertRaises(standard.PluginError):
                store.install("test-hello", 1, "1" * 64, data)
            store.remove("test-hello")
            self.assertEqual(store.installed(), {})

    def test_a_download_with_another_hash_is_refused_and_removed(self):
        data = next((DIST / "any" / "plugins").glob("test-hello-*.tar.gz")).read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            store = standard.Store(folder, log=lambda *_: None)
            wrong = "0" * 64
            store.offer({"id": "test-hello", "version": 1, "sha256": wrong, "size": len(data)}, lambda message: None)
            store.chunk({"type": "plugin_chunk", "id": "test-hello", "sha256": wrong, "offset": 0,
                         "data": base64.b64encode(data).decode()})
            self.assertEqual((store.installed(), store.report()["busy"]["test-hello"]["error"]), ({}, "checksum"))
            self.assertEqual(list((Path(folder) / "test-hello").glob(".download-*")), [])

    def test_a_stalled_download_is_given_up(self):
        with tempfile.TemporaryDirectory() as folder:
            store = standard.Store(folder, log=lambda *_: None)
            store.offer({"id": "test-hello", "version": 1, "sha256": "a" * 64, "size": 10}, lambda message: None)
            store.downloads["test-hello"]["asked_at"] -= standard.CHUNK_TIMEOUT + 1
            store.stalled()
            self.assertEqual(store.report()["busy"]["test-hello"]["state"], "failed")
            self.assertEqual(list((Path(folder) / "test-hello").glob(".download-*")), [])  # its partial file went


class TimedLock:
    """A non-reentrant lock that fails instead of hanging when it is taken twice."""

    def __init__(self):
        self.inner = threading.Lock()

    def __enter__(self):
        if not self.inner.acquire(timeout=2):
            raise AssertionError("the lock was taken while held (a deadlock in the central)")
        return self

    def __exit__(self, *_):
        self.inner.release()


def central_store():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    # The central's own lock is not reentrant (central.py): a nested use would hang, so the tests use the same kind.
    return central_plugins.Plugins(db, TimedLock(), [FIXTURES], DIST, "0.107.0", log=lambda *_: None,
                                   fetch=lambda url: (_ for _ in ()).throw(OSError("no internet")))


class CentralTest(unittest.TestCase):
    def test_turning_on_needs_the_licence_and_the_needed_plugins(self):
        plugins = central_store()
        with self.assertRaises(central_plugins.PluginRefused) as refused:
            plugins.enable("u1", "test-needs-hello")
        self.assertEqual((refused.exception.code, refused.exception.details), ("needs_plugins", {"plugins": ["test-hello"]}))
        with self.assertRaises(central_plugins.PluginRefused) as refused:
            plugins.enable("u1", "test-needs-hello", with_requirements=True)
        self.assertEqual(refused.exception.code, "licence_not_accepted")
        self.assertEqual(plugins.enable("u1", "test-needs-hello", accept=True, with_requirements=True), ["test-hello", "test-needs-hello"])
        self.assertEqual(plugins.enabled(), {"test-hello", "test-needs-hello"})
        with self.assertRaises(central_plugins.PluginRefused) as refused:
            plugins.disable("u1", "test-hello")
        self.assertEqual((refused.exception.code, refused.exception.details), ("needed_by", {"plugins": ["test-needs-hello"]}))
        plugins.disable("u1", "test-needs-hello")
        plugins.enable("u1", "test-needs-hello")  # off and on again: the licence is not asked again
        self.assertEqual(plugins.settings("test-hello"), {"greeting": "hello", "loud": False})
        self.assertEqual(plugins.set_settings("u1", "test-hello", {"loud": True})["loud"], True)
        with self.assertRaises(central_plugins.PluginRefused):
            plugins.set_settings("u1", "test-hello", {"loud": "very"})

    def test_where_each_goes_and_what_is_sent(self):
        plugins = central_store()
        plugins.enable("u1", "test-needs-hello", accept=True, with_requirements=True)
        central, other = {"id": "pc", "devices": []}, {"id": "pi", "devices": []}
        self.assertEqual(plugins.plan(central, system(), "pc")["test-needs-hello"][0], "install")
        self.assertEqual(plugins.plan(other, system(), "pc")["test-needs-hello"][0], "not_here")  # central only
        self.assertEqual(plugins.plan(other, system(), "pc")["test-hello"][0], "install")  # every controller
        sent = []
        plugins.tick(other, system(protocol=None), "pc", sent.append)
        self.assertEqual(sent, [])  # an older controller gets no plugin message (it would close the link)
        plugins.tick(other, system(), "pc", sent.append)
        self.assertEqual([(item["type"], item["id"]) for item in sent], [("plugin_offer", "test-hello")])
        sent.clear()
        plugins.tick(other, system(), "pc", sent.append)
        self.assertEqual(sent, [])  # not offered again at once
        package = standard.load(FIXTURES)["test-hello"]["_packages"]["any"]
        answer = plugins.chunk(other, system(), {"id": "test-hello", "sha256": package["sha256"], "offset": 0})
        self.assertEqual(len(base64.b64decode(answer["data"])), package["size"])
        self.assertEqual(plugins.chunk(other, system(), {"id": "test-hello", "sha256": "0" * 64, "offset": 0})["error"], "invalid_request")
        # Installed where it should not be (turned off): removed.
        plugins.disable("u1", "test-needs-hello")
        plugins.disable("u1", "test-hello")
        sent.clear()
        plugins.tick(other, system(installed={"test-hello": {"version": 1, "sha256": package["sha256"]}}), "pc", sent.append)
        self.assertEqual([(item["type"], item["id"]) for item in sent], [("plugin_remove", "test-hello")])

    def test_an_essential_plugin_goes_everywhere_and_a_missing_central_one_is_told(self):
        plugins = central_store()
        plugins.enable("u1", "test-needs-hello", accept=True, with_requirements=True)
        definitions = plugins.definitions()
        definitions["test-hello"]["criticality"] = "essential"
        definitions["test-hello"]["runs_on"] = "central"
        plugins.definitions = lambda: definitions
        self.assertTrue(plugins.wanted_on(definitions["test-hello"], {"id": "pi"}, "pc"))
        edges = [{"id": "pc", "devices": []}]
        notice = plugins.central_notice(edges, {"pc": system()}, "pc")
        self.assertEqual([(item["id"], item["state"]) for item in notice], [("test-hello", "waiting"), ("test-needs-hello", "waiting")])
        busy = system(busy={"test-needs-hello": {"state": "downloading", "progress": 40, "error": None}})
        self.assertEqual({item["id"]: item["state"] for item in plugins.central_notice(edges, {"pc": busy}, "pc")}["test-needs-hello"], "installing")
        overview = plugins.overview(edges, {"pc": busy}, "pc")
        needs = next(item for item in overview if item["id"] == "test-needs-hello")
        self.assertEqual((needs["name_hu"], needs["controllers"][0]["state"], needs["controllers"][0]["progress"]),
                         ("Teszt függő", "downloading", 40))

    def test_a_missing_package_is_fetched_from_the_release_host_with_its_hash(self):
        plugins = central_store()
        package = standard.load(FIXTURES)["test-hello"]["_packages"]["any"]
        data = next((DIST / "any" / "plugins").glob("test-hello-*.tar.gz")).read_bytes()
        with tempfile.TemporaryDirectory() as dist:
            plugins.dist = Path(dist)
            asked = []
            plugins.fetch = lambda url: asked.append(url) or data
            self.assertIsNone(plugins._package_path("test-hello", "any", package))  # fetched in the background
            for _ in range(50):
                if plugins._package_file("test-hello", "any", package).is_file():
                    break
                time.sleep(0.05)
            self.assertIsNotNone(plugins._package_path("test-hello", "any", package))
            self.assertTrue(asked[0].endswith("test-hello-%s.tar.gz" % package["sha256"][:16]))
            plugins.dist = Path(dist) / "other"
            plugins.fetch = lambda url: b"something else"
            plugins._package_path("test-hello", "any", package)
            for _ in range(50):
                if plugins.fetching.get(("test-hello", "any"), "").startswith("failed"):
                    break
                time.sleep(0.05)
            self.assertIn("SHA-256", plugins.fetching[("test-hello", "any")])


class CentralRoleTest(unittest.TestCase):
    def test_a_controller_lacking_an_essential_plugin_knows_it(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "state.sqlite3"
            with closing(sqlite3.connect(db_path)) as db, db:
                db.execute("CREATE TABLE plugin_state (id TEXT PRIMARY KEY, enabled INTEGER, essential INTEGER)")
                db.execute("INSERT INTO plugin_state VALUES ('test-hello', 1, 1), ('test-needs-hello', 1, 0)")
            self.assertEqual(standard.essential_missing(db_path, Path(folder) / "plugins"), ["test-hello"])
            self.assertEqual(standard.essential_missing(Path(folder) / "none.sqlite3", Path(folder) / "plugins"), [])


class WholeWayTest(unittest.TestCase):
    def test_a_controller_gets_a_turned_on_plugin_from_a_real_central(self):
        from websockets.sync.client import connect

        from tests.central_harness import Central
        from tests.test_integration import ws_base_of
        with Central([], config={"plugin_roots": [str(FIXTURES)], "plugin_dist": str(DIST)}) as central:
            status, body = central.call("/api/admin/plugins/enable", {"id": "test-hello"})
            self.assertEqual(status, 200, body)
            hello = next(item for item in body["plugins"] if item["id"] == "test-hello")
            self.assertTrue(hello["enabled"])
            status, body = central.call("/api/admin/plugins/enable", {"id": "test-needs-hello"})
            self.assertEqual((status, body["code"]), (409, "licence_not_accepted"))
            self.assertEqual(central.call("/api/admin/plugins/licence?id=test-needs-hello")[1]["text"].splitlines()[0], "Test Licence")
            with tempfile.TemporaryDirectory() as folder:
                store = standard.Store(folder, log=lambda *_: None)
                ws_url = ws_base_of(json.loads((Path(central.temp.name) / "config.json").read_text())["websocket_port"])
                central.controller.close()  # the harness's controller makes way for one that knows plugins
                with connect(ws_url + "/edge?id=one", additional_headers={"Authorization": "Bearer token-one"}, proxy=None) as ws:
                    deadline = time.time() + 15
                    while time.time() < deadline and not store.installed():
                        ws.send(json.dumps({"type": "heartbeat", "devices": [], "results": [], "epoch": 0, "system": {
                            "version": "0.107.0", "platform": "Darwin arm64", "started_at": time.time(), "simulated": True,
                            "plugins": store.report()}}))
                        end = time.time() + 1
                        while time.time() < end:
                            try:
                                message = json.loads(ws.recv(timeout=0.3))
                            except TimeoutError:
                                break
                            if message["type"] == "plugin_offer":
                                store.offer(message, lambda reply: ws.send(json.dumps(reply)))
                            elif message["type"] == "plugin_chunk":
                                store.chunk(message)
                    self.assertIn("test-hello", store.installed())
                    status, body = central.call("/api/admin/plugins/disable", {"id": "test-hello"})
                    self.assertEqual(status, 200)
                    removed = False
                    deadline = time.time() + 10
                    while time.time() < deadline and not removed:
                        ws.send(json.dumps({"type": "heartbeat", "devices": [], "results": [], "epoch": 0, "system": {
                            "version": "0.107.0", "platform": "Darwin arm64", "started_at": time.time(), "simulated": True,
                            "plugins": store.report()}}))
                        try:
                            while True:
                                message = json.loads(ws.recv(timeout=0.5))
                                if message["type"] == "plugin_remove":
                                    store.remove(message["id"])
                                    removed = True
                        except TimeoutError:
                            pass
                    self.assertEqual(store.installed(), {})


if __name__ == "__main__":
    unittest.main()
