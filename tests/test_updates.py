"""Automatic controller updates: versions, the release packages, an update end to end between a central's
releases and an installed controller (in temporary folders), checks, confirmation and going back."""
import base64
import gzip
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import updater  # noqa: E402
from server.updates import Releases  # noqa: E402

PLATFORM = "linux-x64"


def project(folder, version, edge_text="print('edge')\n", wheel=b"wheel-1"):
    """A tiny project folder: one controller file, VERSION, requirements and one machine type's runtime."""
    root = Path(folder)
    (root / "dist" / PLATFORM / "wheels").mkdir(parents=True, exist_ok=True)
    (root / "edge.py").write_text(edge_text, encoding="utf-8")
    (root / "VERSION").write_text(version + "\n", encoding="ascii")
    (root / "requirements-controller.txt").write_text("websockets\n", encoding="ascii")
    (root / "dist" / PLATFORM / "python.tar.gz").write_bytes(gzip.compress(b"python", mtime=0))
    (root / "dist" / PLATFORM / "wheels" / "w-1.whl").write_bytes(wheel)
    return Releases(root, ("edge.py",))


def installed(folder, version, runtime="0" * 16):
    """An installed controller's folder on `version`."""
    root = Path(folder)
    (root / "releases" / version / "app").mkdir(parents=True)
    (root / "releases" / version / "app" / "VERSION").write_text(version, encoding="ascii")
    (root / "releases" / version / "runtime").write_text(runtime, encoding="ascii")
    (root / "runtimes" / runtime / "venv").mkdir(parents=True)
    (root / "runtimes" / runtime / "venv" / "pyvenv.cfg").write_text("home = /x/runtimes/%s/python/bin" % runtime)
    (root / "current").write_text(version, encoding="ascii")
    (root / "platform").write_text(PLATFORM, encoding="ascii")
    return root


class Controller:
    """An Updater wired to a central's releases, as over the controller link."""

    def __init__(self, folder, version, releases, corrupt=False):
        self.releases, self.corrupt = releases, corrupt
        self.exited = threading.Event()
        self.exit_code = None
        self.requests = []
        self.built = []
        self.updater = updater.Updater(version, log=lambda text: None, exit=self.exit, directory=folder, build=self.build)

    def exit(self, code):
        self.exit_code = code
        self.exited.set()

    def build(self, folder, log):
        self.built.append(Path(folder).name)
        (Path(folder) / "venv").mkdir()

    def send(self, message):
        self.requests.append((message["part"], message["offset"]))
        reply = self.releases.chunk(PLATFORM, message)
        if self.corrupt and reply.get("data"):
            data = bytearray(base64.b64decode(reply["data"]))
            data[0] ^= 0xFF
            reply["data"] = base64.b64encode(bytes(data)).decode("ascii")
        self.updater.chunk(reply)

    def offer(self):
        self.updater.offer(self.releases.offer(PLATFORM), self.send)


def wait(condition, seconds=10):
    event = threading.Event()
    for _ in range(int(seconds / 0.02)):
        if condition():
            return
        event.wait(0.02)
    raise AssertionError("timed out")


class VersionTest(unittest.TestCase):
    def test_semantic_versions_compare_by_number(self):
        self.assertTrue(updater.newer("0.10.0", "0.9.9"))
        self.assertTrue(updater.newer("1.0.0", "0.99.0"))
        self.assertTrue(updater.newer("0.9.0", "0.9.0-dev"))  # a release comes after its pre-release
        self.assertFalse(updater.newer("0.9.0", "0.9.0"))
        self.assertFalse(updater.newer("0.8.5", "0.9.0"))
        self.assertFalse(updater.newer("latest", "0.9.0"))
        self.assertIsNone(updater.parse_version("01.2.3"))

    def test_the_project_has_a_valid_version(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIsNotNone(updater.parse_version((root / "VERSION").read_text(encoding="ascii").strip()))


class ReleasesTest(unittest.TestCase):
    def test_the_same_files_give_the_same_package(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = project(folder, "1.0.0")
            first = releases.app()["sha256"], releases.runtime(PLATFORM)["sha256"]
            os.utime(Path(folder) / "edge.py", (1, 1))  # touched, not changed: rebuilt, same bytes
            again = Releases(Path(folder), ("edge.py",))
            self.assertEqual((again.app()["sha256"], again.runtime(PLATFORM)["sha256"]), first)
            (Path(folder) / "edge.py").write_text("print('new')\n", encoding="utf-8")
            self.assertNotEqual(again.app()["sha256"], first[0])
            self.assertEqual(again.runtime(PLATFORM)["sha256"], first[1])

    def test_the_central_hands_out_what_it_runs_not_what_changed_on_the_disk(self):
        from server import updates
        with tempfile.TemporaryDirectory() as folder:
            releases = project(folder, "1.0.0")
            taken = updates.capture(folder, ("edge.py",))
            try:
                (Path(folder) / "VERSION").write_text("1.1.0", encoding="ascii")
                (Path(folder) / "edge.py").write_text("print('changed')", encoding="utf-8")
                self.assertEqual(releases.version(), "1.0.0")
                self.assertEqual(releases.offer(PLATFORM)["app"]["sha256"], taken["app"]["sha256"])
            finally:
                updates.captured.pop(Path(folder).resolve(), None)

    def test_a_machine_type_without_a_runtime_gets_no_offer(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = project(folder, "1.0.0")
            self.assertIsNone(releases.offer("linux-arm64"))
            self.assertEqual(releases.chunk(PLATFORM, {"version": "0.1.0", "part": "app", "offset": 0})["error"], "version_changed")
            self.assertEqual(releases.chunk(PLATFORM, {"version": "1.0.0", "part": "app", "offset": -1})["error"], "invalid_request")

    def test_the_installer_bundle_has_both_packages(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = project(folder, "1.2.3")
            with tarfile.open(fileobj=io.BytesIO(releases.install_bundle(PLATFORM))) as archive:
                self.assertEqual(sorted(archive.getnames()), ["app.tar.gz", "runtime-id", "runtime.tar.gz", "version"])
                self.assertEqual(archive.extractfile("version").read(), b"1.2.3")
                with tarfile.open(fileobj=io.BytesIO(archive.extractfile("app.tar.gz").read())) as app:
                    self.assertEqual(sorted(app.getnames()), ["app/VERSION", "app/edge.py"])


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.central = Path(self.temp.name) / "central"
        self.machine = installed(Path(self.temp.name) / "machine", "1.0.0")

    def tearDown(self):
        self.temp.cleanup()

    def test_an_older_controller_takes_the_new_release_and_restarts(self):
        releases = project(self.central, "1.1.0")
        controller = Controller(self.machine, "1.0.0", releases)
        controller.offer()
        wait(controller.exited.is_set)
        self.assertEqual(controller.exit_code, 0)
        self.assertEqual((self.machine / "current").read_text(), "1.1.0")
        self.assertEqual((self.machine / "previous").read_text(), "1.0.0")
        self.assertTrue((self.machine / "pending").is_file())
        self.assertEqual((self.machine / "releases" / "1.1.0" / "app" / "edge.py").read_text(), "print('edge')\n")
        runtime = releases.runtime(PLATFORM)["id"]
        self.assertEqual((self.machine / "releases" / "1.1.0" / "runtime").read_text(), runtime)
        self.assertEqual(controller.built, [runtime])  # built where it stays (a venv cannot be moved)
        self.assertTrue((self.machine / "runtimes" / runtime / ".ready").is_file())
        self.assertEqual(controller.updater.report()["state"], "restarting")

        # The new release starts and reaches the central: confirmed; only the previous release is kept.
        (self.machine / "releases" / "0.9.0").mkdir()
        started = Controller(self.machine, "1.1.0", releases)
        started.updater.confirm()
        self.assertFalse((self.machine / "pending").exists())
        self.assertEqual(sorted(item.name for item in (self.machine / "releases").iterdir()), ["1.0.0", "1.1.0"])
        self.assertEqual(started.updater.report()["state"], "updated")

    def test_an_unchanged_runtime_is_not_sent_again(self):
        releases = project(self.central, "1.0.1")
        runtime = releases.runtime(PLATFORM)["id"]
        shutil.rmtree(self.machine)
        installed(self.machine, "1.0.0", runtime=runtime)
        controller = Controller(self.machine, "1.0.0", releases)
        controller.offer()
        wait(controller.exited.is_set)
        self.assertEqual({part for part, _ in controller.requests}, {"app"})
        self.assertEqual(controller.built, [])

    def test_a_runtime_built_elsewhere_and_moved_is_built_again(self):
        """0.9.7 and before built the venv in a ".partial" folder and moved it: its Python path pointed nowhere."""
        releases = project(self.central, "1.0.1")
        runtime = releases.runtime(PLATFORM)["id"]
        broken = self.machine / "runtimes" / runtime / "venv"
        broken.mkdir(parents=True)
        (broken / "pyvenv.cfg").write_text("home = /x/runtimes/%s.partial/python/bin" % runtime)
        controller = Controller(self.machine, "1.0.0", releases)
        controller.offer()
        wait(controller.exited.is_set)
        self.assertEqual(controller.built, [runtime])

    def test_a_damaged_download_changes_nothing(self):
        controller = Controller(self.machine, "1.0.0", project(self.central, "1.1.0"), corrupt=True)
        controller.offer()
        wait(lambda: (controller.updater.report() or {}).get("state") == "failed")
        self.assertEqual(controller.updater.report()["error"], "checksum")
        self.assertEqual((self.machine / "current").read_text(), "1.0.0")
        self.assertFalse(controller.exited.is_set())

    def test_offers_that_are_not_taken(self):
        releases = project(self.central, "1.0.0")
        controller = Controller(self.machine, "1.0.0", releases)
        controller.offer()  # the same version
        (self.machine / "failed_versions").write_text("1.1.0\n")
        controller.updater.offer(dict(project(self.central, "1.1.0").offer(PLATFORM)), controller.send)  # went back from it
        source = Controller(None, "1.0.0", releases)  # run from the source: never updated
        source.updater.dir = None
        source.updater.offer(dict(releases.offer(PLATFORM), version="2.0.0"), source.send)
        self.assertEqual(controller.requests + source.requests, [])
        self.assertIsNone(source.updater.info())

    def test_an_unconfirmed_release_restarts_so_the_previous_one_can_take_over(self):
        (self.machine / "pending").write_text("1")
        original = updater.CONFIRM_SECONDS
        updater.CONFIRM_SECONDS = 0.2
        try:
            controller = Controller(self.machine, "1.0.0", project(self.central, "1.0.0"))
            wait(controller.exited.is_set)
        finally:
            updater.CONFIRM_SECONDS = original
        self.assertEqual(controller.exit_code, 1)


class SourceTest(unittest.TestCase):
    """A controller run from the source (DEV): it reloads when its folder has the central's newer version."""

    def updater(self, folder, version):
        self.reloads = []
        return updater.Updater(version, log=lambda text: None, directory=None, reload=lambda: self.reloads.append(1),
                               source=folder)

    def test_it_reloads_when_the_folder_has_the_central_version(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "VERSION").write_text("0.9.2", encoding="ascii")
            source = self.updater(folder, "0.9.0")
            source.dir = None
            source.offer({"type": "update_offer", "version": "0.9.2"}, send=None)
            self.assertEqual(self.reloads, [1])

    def test_it_stays_when_the_folder_has_another_version_or_the_central_is_not_newer(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "VERSION").write_text("0.9.1", encoding="ascii")
            source = self.updater(folder, "0.9.0")
            source.dir = None
            source.offer({"type": "update_offer", "version": "0.9.2"}, send=None)
            same = self.updater(folder, "0.9.2")
            same.dir = None
            same.offer({"type": "update_offer", "version": "0.9.2"}, send=None)
            self.assertEqual(self.reloads, [])


@unittest.skipUnless(shutil.which("sh"), "needs a POSIX shell")
class RunScriptTest(unittest.TestCase):
    def run_script(self, folder):
        python = folder / "runtimes" / "r" / "venv" / "bin" / "python"
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_text('#!/bin/sh\necho "$@" > "$GEORGE_HOME_INSTALL_DIR/ran"\n', encoding="ascii", newline="\n")
        python.chmod(0o755)
        (folder / "run.sh").write_text(updater.RUN_SH.lstrip(), encoding="utf-8", newline="\n")
        subprocess.run(["sh", str(folder / "run.sh")], check=True, timeout=20)
        return (folder / "ran").read_text().strip()

    def layout(self, folder):
        for version in ("1.0.0", "1.1.0"):
            (folder / "releases" / version).mkdir(parents=True)
            (folder / "releases" / version / "runtime").write_text("r")
        (folder / "edge-id").write_text("edge-mac")
        (folder / "current").write_text("1.1.0")
        (folder / "previous").write_text("1.0.0")

    def test_it_starts_the_current_release_and_counts_unconfirmed_tries(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.layout(folder)
            (folder / "pending").write_text("0")
            self.assertIn("releases/1.1.0/app/edge.py", self.run_script(folder))
            self.assertIn("--id edge-mac", self.run_script(folder))
            self.assertEqual((folder / "pending").read_text().strip(), "2")

    def test_after_three_tries_the_previous_release_starts(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.layout(folder)
            (folder / "pending").write_text("3")
            self.assertIn("releases/1.0.0/app/edge.py", self.run_script(folder))
            self.assertEqual((folder / "current").read_text().strip(), "1.0.0")
            self.assertEqual((folder / "failed_versions").read_text().strip(), "1.1.0")
            self.assertEqual((folder / "rolled_back").read_text().strip(), "1.1.0")
            self.assertFalse((folder / "pending").exists())
            # The release it went back to says so, once, with the end of the log (what the failed one printed).
            (folder / "controller.log").write_text("".join("line %d\n" % n for n in range(100))
                                                   + "ModuleNotFoundError: No module named 'websockets'\n", encoding="utf-8")
            back = updater.Updater("1.0.0", log=lambda text: None, exit=lambda code: None, directory=folder)
            report = back.report()
            log = report.pop("log")
            self.assertEqual(report, {"state": "rolled_back", "version": "1.1.0", "progress": None, "error": "did_not_start"})
            self.assertTrue(log.endswith("ModuleNotFoundError: No module named 'websockets'"))
            self.assertEqual(len(log.splitlines()), updater.LOG_TAIL_LINES)
            from controller import shared
            self.assertEqual(shared.clean_system_info({"version": "1.0.0", "platform": "Darwin arm64", "started_at": 1,
                                                       "update": back.report()})["update"]["log"], log)
            self.assertFalse((folder / "rolled_back").exists())


class WindowsTest(unittest.TestCase):
    def test_a_windows_runtime_has_its_python_in_scripts(self):
        with unittest.mock.patch.object(updater, "WINDOWS", True):
            self.assertEqual(updater.venv_python(Path("r")).as_posix(), "r/venv/Scripts/python.exe")
        with unittest.mock.patch.object(updater, "WINDOWS", False):
            self.assertEqual(updater.venv_python(Path("r")).as_posix(), "r/venv/bin/python")

    @unittest.skipUnless(sys.platform == "win32", "needs Windows (its PowerShell and a venv)")
    def test_run_ps1_starts_the_current_release_counts_tries_and_goes_back_after_three(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            subprocess.run([sys.executable, "-m", "venv", str(folder / "runtimes" / "r" / "venv")], check=True)
            for version in ("1.0.0", "1.1.0"):
                app = folder / "releases" / version / "app"
                app.mkdir(parents=True)
                (folder / "releases" / version / "runtime").write_text("r")
                (app / "edge.py").write_text("import pathlib, sys\npathlib.Path(sys.argv[2]).with_name('ran')"
                                             ".write_text(%r + ' ' + ' '.join(sys.argv[1:]))\n" % version)
            (folder / "edge-id").write_text("edge-pc1")
            (folder / "current").write_text("1.1.0")
            (folder / "previous").write_text("1.0.0")
            (folder / "run.ps1").write_text(updater.RUN_PS1.strip(), encoding="utf-8")

            def start(pending):
                (folder / "pending").write_text(pending)
                (folder / "ran").unlink(missing_ok=True)
                process = subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                            str(folder / "run.ps1")])
                try:
                    deadline = time.time() + 60
                    while not (folder / "ran").exists() and time.time() < deadline:
                        time.sleep(0.2)
                finally:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
                return (folder / "ran").read_text()

            ran = start("0")
            self.assertTrue(ran.startswith("1.1.0 --config") and ran.endswith("--id edge-pc1"), ran)
            self.assertEqual((folder / "pending").read_text().strip(), "1")
            self.assertTrue(start("3").startswith("1.0.0 "), "after three tries the previous release starts")
            self.assertEqual((folder / "current").read_text().strip(), "1.0.0")
            self.assertEqual((folder / "failed_versions").read_text().strip(), "1.1.0")


class LogTailTest(unittest.TestCase):
    def test_the_end_of_the_log_goes_out_with_secrets_masked(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "controller.log"
            lines = ["line %d" % number for number in range(300)] + [
                'tuya: adding {"key": "0123456789abcdef", "ip": "192.168.0.5"}',
                "cloud login secret=SuperSecretValue123 ok",
                "token: abcdefghijkl", "\x1b[31mcoloured\x1b[0m"]
            log.write_text("\n".join(lines), encoding="utf-8")
            tail = updater.log_tail(log, 200, 20000)
            self.assertNotIn("0123456789abcdef", tail)
            self.assertNotIn("SuperSecretValue123", tail)
            self.assertNotIn("abcdefghijkl", tail)
            self.assertIn('"key": "***"', tail)
            self.assertNotIn("line 99\n", tail)  # only the last 200 lines
            self.assertIn("line 299", tail)
            self.assertNotIn("\x1b", tail)
            installed = updater.Updater("0.1.0", log=lambda text: None, exit=lambda code: None, directory=folder,
                                        build=lambda *args, **kwargs: None)
            self.assertIn("line 299", installed.recent_log())
            self.assertIsNone(updater.log_tail(Path(folder) / "missing.log"))


if __name__ == "__main__":
    unittest.main()
