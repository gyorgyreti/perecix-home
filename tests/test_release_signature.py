"""Signed releases: a controller takes only what a trusted key signed (unsigned, altered, replayed and foreign releases
are refused, and nothing of them reaches the disk), a key can be replaced, controllers from before signing move over
without being locked out, and the signing tool. Every key here is made for the test and thrown away."""

import base64
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from controller import plugins, release_signature, shared, updater  # noqa: E402
from server.updates import Releases  # noqa: E402
from tests.test_updates import PLATFORM, Controller, installed, project, wait  # noqa: E402
from tools import release_signing  # noqa: E402

FILES = ("edge.py", "controller/release_keys.json")


def git(folder, *arguments):
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                    "-c", "core.autocrlf=false", *arguments], cwd=folder, check=True, capture_output=True)


def quiet(*_):
    pass


class Maker:
    """The maker's project folder (a git checkout) with its keys: makes releases, signed or not."""

    def __init__(self, folder):
        self.root = Path(folder)
        (self.root / "controller").mkdir(parents=True)
        git(self.root, "init", "-q")
        self.keep([])

    def keep(self, privates):
        """The keys the next release trusts."""
        items = [{"id": key(private), "name": "test", "public": public(private)} for private in privates]
        (self.root / "controller" / "release_keys.json").write_text(json.dumps({"keys": items}), encoding="utf-8")

    def release(self, version, *signers, text="print('edge')\n", wheel=b"wheel-1"):
        project(self.root, version, text, wheel)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", version)
        if signers:
            release_signing.sign(signers, self.root, FILES, say=quiet)
        return Releases(self.root, FILES)


def public(private):
    return base64.b64encode(release_signing.public_bytes(private)).decode("ascii")


def key(private):
    return release_signature.key_id(release_signing.public_bytes(private))


def trusted(*privates):
    return {key(private): release_signing.public_bytes(private) for private in privates}


class SignedUpdateTest(unittest.TestCase):
    def setUp(self):
        no_wait = unittest.mock.patch.object(updater, "RESTART_SECONDS", 0)
        no_wait.start()
        self.addCleanup(no_wait.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.machine = installed(Path(self.temp.name) / "machine", "1.0.0")
        self.maker = Maker(Path(self.temp.name) / "maker")
        self.first, self.spare = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
        self.maker.keep([self.first, self.spare])

    def controller(self, releases, keys, version="1.0.0"):
        controller = Controller(self.machine, version, releases)
        controller.updater.keys = keys
        return controller

    def refused(self, controller, offer=None):
        """Offers (an altered offer, or the releases' own) and gives the refusal's code; nothing was changed."""
        before = sorted(path.relative_to(self.machine) for path in self.machine.rglob("*"))
        controller.updater.offer(offer or controller.releases.offer(PLATFORM), controller.send)
        wait(lambda: (controller.updater.report() or {}).get("state") == "failed")
        self.assertEqual((self.machine / "current").read_text(), "1.0.0")
        self.assertEqual(sorted(path.relative_to(self.machine) for path in self.machine.rglob("*")), before)
        self.assertEqual(controller.built, [])
        self.assertFalse(controller.exited.is_set())
        self.assertFalse(controller.updater.busy)
        return controller.updater.report()["error"]

    def taken(self, controller, version):
        controller.offer()
        wait(controller.exited.is_set)
        self.assertEqual((self.machine / "current").read_text(), version)

    def test_a_signed_release_is_taken(self):
        controller = self.controller(self.maker.release("1.1.0", self.first), trusted(self.first))
        self.assertIs(controller.updater.info()["signed_only"], True)
        self.taken(controller, "1.1.0")

    def test_an_unsigned_release_is_refused_without_downloading_it_and_taken_once_it_is_signed(self):
        controller = self.controller(self.maker.release("1.1.0"), trusted(self.first))
        self.assertEqual(self.refused(controller), "unsigned")
        self.assertEqual(controller.requests, [])
        release_signing.sign([self.first], self.maker.root, FILES, say=quiet)  # signed while the central runs
        self.taken(controller, "1.1.0")

    def test_an_altered_app_is_refused(self):
        self.maker.release("1.1.0", self.first)
        (self.maker.root / "edge.py").write_text("print('evil')\n", encoding="utf-8")  # the hashes of the offer follow it
        controller = self.controller(Releases(self.maker.root, FILES), trusted(self.first))
        self.assertEqual(self.refused(controller), "not_as_signed")
        asked = len(controller.requests)
        self.assertEqual(self.refused(controller), "not_as_signed")
        self.assertEqual(len(controller.requests), asked, "the same altered release is not downloaded again")

    def test_an_altered_or_unsigned_runtime_is_refused(self):
        self.maker.release("1.1.0", self.first)
        dist = self.maker.root / "dist" / PLATFORM
        (dist / "wheels" / "w-1.whl").write_bytes(b"evil")
        self.assertEqual(self.refused(self.controller(Releases(self.maker.root, FILES), trusted(self.first))), "not_as_signed")
        (dist / "python.tar.gz").rename(dist / "elsewhere")  # signed on a machine without this runtime
        release_signing.sign([self.first], self.maker.root, FILES, say=quiet)
        (dist / "elsewhere").rename(dist / "python.tar.gz")
        controller = self.controller(Releases(self.maker.root, FILES), trusted(self.first))
        self.assertEqual(self.refused(controller), "runtime_not_signed")
        self.assertEqual(controller.requests, [])

    def test_an_altered_statement_a_foreign_key_and_an_old_statement_are_refused(self):
        releases = self.maker.release("1.1.0", self.first)
        good = releases.offer(PLATFORM)
        release = good["release"]
        controller = self.controller(releases, trusted(self.first))

        def with_release(**changes):
            return dict(good, release=dict(release, **changes))
        self.assertEqual(self.refused(controller, with_release(statement=release["statement"].replace("1.1.0", "1.2.0"))), "bad_signature")
        self.assertEqual(self.refused(controller, dict(good, version="1.2.0")), "wrong_release")  # an old one as a newer
        stranger = [{"key": key(self.spare), "signature": release["signatures"][0]["signature"]}]
        self.assertEqual(self.refused(controller, with_release(signatures=stranger)), "unknown_key")
        for signatures in ([{"key": key(self.first), "signature": bad} for bad in (None, 5, "%%", "", "AAAA")],):
            self.assertEqual(self.refused(controller, with_release(signatures=signatures)), "bad_signature")
        for broken in (None, [], "x", {}, {"statement": 5, "signatures": [1]}, {"statement": "{}", "signatures": []}):
            self.assertEqual(self.refused(controller, dict(good, release=broken)), "unsigned")
        self.assertEqual(self.refused(controller, with_release(signatures=[None, 5, {"key": []}])), "unknown_key")
        self.assertEqual(controller.requests, [])

    def test_a_signature_made_for_something_else_is_refused(self):
        offer = self.maker.release("1.1.0", self.first).offer(PLATFORM)
        text = offer["release"]["statement"]
        for signed in (text.encode(), b"another product\n" + text.encode()):  # not as a release's statement
            offer["release"]["signatures"] = [{"key": key(self.first), "signature": base64.b64encode(self.first.sign(signed)).decode()}]
            self.assertEqual(self.refused(self.controller(Releases(self.maker.root, FILES), trusted(self.first)), offer), "bad_signature")

    def test_a_damaged_key_list_does_not_turn_the_check_off(self):
        releases = self.maker.release("1.1.0", self.first)
        broken = self.maker.root / "broken.json"
        for text in ("", "{", "[]", '{"keys": [{"id": "x", "public": "AAAA"}]}',
                     json.dumps({"keys": [{"id": key(self.spare), "public": public(self.first)}]})):
            broken.write_text(text, encoding="utf-8")
            self.assertIsNone(release_signature.load_keys(broken))
        self.assertIsNone(release_signature.load_keys(self.maker.root / "missing.json"))
        controller = self.controller(releases, None)
        self.assertEqual(self.refused(controller), "invalid_keys")
        self.assertIs(controller.updater.info()["signed_only"], True)

    def test_a_signed_release_without_keys_is_refused(self):
        """Signed by mistake (the tool refuses it too): after it no release could be checked."""
        for text in ('{"keys": []}', "{"):
            with self.subTest(keys=text):
                self.maker.release("1.1.0", self.first)
                (self.maker.root / "controller" / "release_keys.json").write_text(text, encoding="utf-8")
                text_signed = release_signing.statement(self.maker.root, FILES)
                (self.maker.root / "RELEASE.json").write_text(json.dumps({"statement": text_signed, "signatures": [
                    {"key": key(self.first), "signature": base64.b64encode(
                        self.first.sign(release_signature.CONTEXT + text_signed.encode())).decode()}]}), encoding="utf-8")
                controller = self.controller(Releases(self.maker.root, FILES), trusted(self.first))
                self.assertEqual([self.refused(controller), self.refused(controller)], ["invalid_keys"] * 2)
                self.maker.keep([self.first, self.spare])

    def test_controllers_move_over_from_unsigned_updates_without_being_locked_out(self):
        self.assertEqual(self.controller(None, {}).updater.info()["signed_only"], False)
        self.taken(self.controller(self.maker.release("1.1.0"), {}), "1.1.0")  # as before signing
        brought = release_signature.load_keys(self.machine / "releases" / "1.1.0" / "app" / "controller" / "release_keys.json")
        self.assertEqual(brought, trusted(self.first, self.spare))  # and from here on:
        (self.machine / "current").write_text("1.0.0", encoding="ascii")
        self.assertEqual(self.refused(self.controller(self.maker.release("1.2.0"), brought)), "unsigned")
        self.taken(self.controller(self.maker.release("1.3.0", self.first), brought), "1.3.0")

    def test_a_key_is_replaced_and_a_controller_that_missed_it_still_updates(self):
        new = Ed25519PrivateKey.generate()
        self.maker.keep([new, self.spare])  # the first key is retired; the spare signs the release that says so
        self.taken(self.controller(self.maker.release("1.1.0", self.spare), trusted(self.first, self.spare)), "1.1.0")
        brought = release_signature.load_keys(self.machine / "releases" / "1.1.0" / "app" / "controller" / "release_keys.json")
        self.assertEqual(brought, trusted(new, self.spare))
        (self.machine / "current").write_text("1.0.0", encoding="ascii")
        self.maker.release("1.2.0", new)
        offer = Releases(self.maker.root, FILES)
        # A controller that was off meanwhile knows only the old keys: signed with the new key alone it is refused…
        self.assertEqual(self.refused(self.controller(offer, trusted(self.first, self.spare))), "unknown_key")
        release_signing.sign([self.spare], self.maker.root, FILES, say=quiet)  # …and taken with the spare's signature too
        self.assertEqual({item["key"] for item in release_signature.read_statement(self.maker.root)["signatures"]},
                         {key(new), key(self.spare)})
        self.taken(self.controller(offer, trusted(self.first, self.spare)), "1.2.0")

    def test_a_controller_from_before_signing_can_read_the_offer(self):
        """It looks at the version, the app and the runtime only: these stay as they were."""
        offer = self.maker.release("1.1.0", self.first).offer(PLATFORM)
        self.assertEqual(set(offer), {"type", "version", "app", "runtime", "release"})
        self.assertEqual((set(offer["app"]), set(offer["runtime"])), ({"sha256", "size"}, {"id", "sha256", "size"}))


class ContentsTest(unittest.TestCase):
    def test_only_plain_files_each_once_are_hashed(self):
        import tarfile

        def package(*members):
            raw = io.BytesIO()
            with tarfile.open(fileobj=raw, mode="w:gz") as archive:
                for name, kind in members:
                    info = tarfile.TarInfo(name)
                    info.type, info.linkname = kind, "elsewhere"
                    archive.addfile(info)
            return raw.getvalue()
        self.assertEqual(release_signature.package_contents(package(("a", tarfile.REGTYPE)), 10), {"a": b""})
        for bad in (package(("a", tarfile.SYMTYPE)), package(("a", tarfile.REGTYPE), ("a", tarfile.REGTYPE)),
                    package(("a", tarfile.DIRTYPE)), b"not a package", package(("a", tarfile.REGTYPE))[:15]):
            with self.assertRaises(release_signature.Refused):
                release_signature.package_contents(bad, 10)

    def test_too_much_content_is_refused(self):
        from server.updates import _package
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a"
            path.write_bytes(b"0" * 100)
            self.assertEqual(release_signature.package_contents(_package([("a", path)]), 100), {"a": b"0" * 100})
            with self.assertRaises(release_signature.Refused):
                release_signature.package_contents(_package([("a", path)]), 99)

    def test_a_name_cannot_be_moved_into_the_contents(self):
        one, two = release_signature.contents_hash([("a", b"bc")]), release_signature.contents_hash([("ab", b"c")])
        self.assertNotEqual(one, two)
        self.assertEqual(release_signature.contents_hash([("a", b"1"), ("b", b"2")]), release_signature.contents_hash([("b", b"2"), ("a", b"1")]))


class PluginPackageTest(unittest.TestCase):
    def test_only_a_package_of_the_signed_release_is_asked_for(self):
        with tempfile.TemporaryDirectory() as folder:
            release = Path(folder) / "app"
            (release / "plugins" / "hello").mkdir(parents=True)
            (release / "plugins" / "hello" / "packages.json").write_text(json.dumps({"any": {"sha256": "a" * 64, "size": 5}}))
            (release / "plugins" / "broken").mkdir()
            (release / "plugins" / "broken" / "packages.json").write_text("{")
            store = plugins.Store(Path(folder) / "plugins", log=quiet, trusted=plugins.trusted_packages(release))
            sent = []
            for pid, sha in (("hello", "b" * 64), ("other", "a" * 64), ("broken", "a" * 64)):
                store.offer({"id": pid, "version": 1, "sha256": sha, "size": 5}, sent.append)
                self.assertEqual(store.report()["busy"][pid]["error"], "not_signed")
            self.assertEqual(sent, [])
            store.offer({"id": "hello", "version": 1, "sha256": "a" * 64, "size": 5}, sent.append)
            self.assertEqual([item["type"] for item in sent], ["plugin_chunk_request"])
            store.remove("hello")  # closes its download

    def test_the_project_ships_its_plugins_hashes(self):
        from server.pairing import CONTROLLER_FILES
        root = Path(__file__).resolve().parents[1]
        shipped = {name.split("/")[1] for name in CONTROLLER_FILES if name.startswith("plugins/")}
        self.assertEqual(shipped, set(plugins.trusted_packages(root)))
        self.assertIn("piper", shipped)


class ToolTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.maker = Maker(Path(self.temp.name) / "maker")
        self.private = Ed25519PrivateKey.generate()

    def test_a_new_key_goes_outside_the_project_and_is_never_overwritten(self):
        path = Path(self.temp.name) / "key.txt"
        shown = release_signing.new_key(path, self.maker.root)
        private = release_signing.parse_private(path.read_text())
        self.assertEqual(public(private), shown)
        if sys.platform != "win32":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for bad in (path, self.maker.root / "key.txt", self.maker.root / "controller" / "key.txt"):
            with self.assertRaises(SystemExit):
                release_signing.new_key(bad, self.maker.root)
        with self.assertRaises(SystemExit) as told:
            release_signing.parse_private("secret-looking text")
        self.assertNotIn("secret-looking", str(told.exception))

    def test_the_key_list_is_edited_but_never_emptied(self):
        other = Ed25519PrivateKey.generate()
        self.assertEqual(release_signing.trust("one", public(self.private), self.maker.root), key(self.private))
        for bad in (public(self.private), "AAAA", "%"):
            with self.assertRaises(SystemExit):
                release_signing.trust("again", bad, self.maker.root)
        with self.assertRaises(SystemExit):
            release_signing.untrust(key(self.private), self.maker.root)
        release_signing.trust("two", public(other), self.maker.root)
        release_signing.untrust(key(self.private), self.maker.root)
        self.assertEqual(release_signature.load_keys(self.maker.root / "controller" / "release_keys.json"), trusted(other))

    def test_it_signs_only_what_is_committed_and_what_can_be_followed(self):
        def refuse(*signers):
            with self.assertRaises(SystemExit) as told:
                release_signing.sign(signers, self.maker.root, FILES, say=quiet)
            return str(told.exception)
        self.maker.release("1.0.0")
        self.assertIn("has no key", refuse(self.private))
        self.maker.keep([self.private])
        self.assertIn("commit these first", refuse(self.private))
        self.maker.release("1.0.1")
        self.assertIn("none of these keys", refuse(Ed25519PrivateKey.generate()))
        told = []
        release_signing.sign([self.private], self.maker.root, FILES, say=told.append)
        self.assertIn("only one key", told[0])
        self.assertEqual(release_signing.check(self.maker.root, FILES)["version"], "1.0.1")
        (self.maker.root / "edge.py").write_text("changed")
        with self.assertRaises(SystemExit):
            release_signing.check(self.maker.root, FILES)

    def test_the_command_line_never_shows_the_private_key(self):
        path = Path(self.temp.name) / "key.txt"
        out = io.StringIO()
        with contextlib.redirect_stdout(out), unittest.mock.patch.object(sys, "argv", ["x", "new-key", "--out", str(path)]):
            release_signing.main()
        self.assertIn(public(release_signing.parse_private(path.read_text())), out.getvalue())
        self.assertNotIn(path.read_text().strip()[len(release_signing.PREFIX):], out.getvalue())


class ProjectTest(unittest.TestCase):
    def test_the_projects_key_list_is_right_and_a_signed_version_was_not_changed_since(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIsNotNone(release_signature.load_keys(), "controller/release_keys.json is damaged")
        release = release_signature.read_statement(root)
        version = updater.read_version(root)
        if release_signature.statement_of(release).get("version") == version:
            from server.pairing import CONTROLLER_FILES
            signed = release_signature.verify(release, release_signature.load_keys(), version)
            self.assertEqual(json.loads(release_signing.statement(root, CONTROLLER_FILES))["app"], signed["app"],
                             "a shipped file changed after %s was signed: raise VERSION" % version)

    def test_the_central_passes_on_whether_a_controller_takes_only_signed_releases(self):
        for told, kept in ((True, True), (False, False), (None, False)):
            install = {"platform": PLATFORM, "runtime": "0" * 16, **({} if told is None else {"signed_only": told})}
            clean = shared.clean_system_info({"version": "1.0.0", "platform": "Linux", "started_at": 1, "install": install})
            self.assertIs(clean["install"]["signed_only"], kept)


if __name__ == "__main__":
    unittest.main()
