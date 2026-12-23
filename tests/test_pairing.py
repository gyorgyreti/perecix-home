"""Adding a controller on another machine: the pinned encrypted link, pairing codes, the installer package."""
import io
import sqlite3
import ssl
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path

from websockets.sync.client import connect
from websockets.sync.server import serve

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller.node import Follower  # noqa: E402
from server import pairing  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class PairingTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.pairing = pairing.Pairing(self.db, threading.Lock(), ROOT, self.folder.name)
        self.pairing.initialize()

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def link(self, certificate):
        """Connects to a TLS WebSocket server of this central, trusting only `certificate`."""
        def echo(ws):
            ws.send(ws.recv())

        with serve(echo, "127.0.0.1", 0, ssl=self.pairing.server_context()) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            client = ssl.create_default_context(cadata=certificate)
            client.check_hostname = False
            try:
                # Generous timeouts: the quick test runs this beside the other modules and a browser, and the TLS
                # handshake then took over 3 s now and then (a success comes at once either way).
                with connect("wss://127.0.0.1:%s/edge" % server.socket.getsockname()[1], ssl=client, open_timeout=15) as ws:
                    ws.send("szia")
                    return ws.recv(timeout=15)
            finally:
                server.shutdown()

    def test_the_link_is_encrypted_to_the_pinned_certificate_only(self):
        self.assertEqual(self.link(self.pairing.certificate()), "szia")
        other, _ = pairing.make_certificate()
        with self.assertRaises(ssl.SSLError):
            self.link(other)

    def test_the_link_sends_no_session_tickets(self):
        """A ticket read by the controller's reading thread while its other thread writes hung the link (OpenSSL 1.1)."""
        self.assertEqual(self.pairing.server_context().num_tickets, 0)

    def test_the_certificate_is_kept(self):
        first = self.pairing.certificate()
        self.pairing.initialize()
        self.assertEqual(self.pairing.certificate(), first, "the same after a restart (and in the copies of the database)")

    def test_a_code_is_used_once_and_expires(self):
        code, expires_at = self.pairing.create_code("edge-mac")
        self.assertRegex(code, r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")
        self.assertAlmostEqual(expires_at, time.time() + 15 * 60, delta=5)
        self.assertIsNone(self.pairing.redeem("AAAA-BBBB"))
        self.assertEqual(self.pairing.redeem(code.lower()), "edge-mac", "typed in any case")
        self.assertIsNone(self.pairing.redeem(code), "used once")
        old, _ = self.pairing.create_code("edge-mac")
        self.db.execute("UPDATE pairing_codes SET expires_at = 0")
        self.assertIsNone(self.pairing.redeem(old), "expired")
        newer, _ = self.pairing.create_code("edge-mac")
        newest, _ = self.pairing.create_code("edge-mac")
        self.assertIsNone(self.pairing.redeem(newer), "a new code replaces the earlier one")
        self.assertEqual(self.pairing.redeem(newest), "edge-mac")

    def test_the_package_has_the_controller_and_the_platform_parts(self):
        with tarfile.open(fileobj=io.BytesIO(self.pairing.bundle("linux-x64"))) as archive:
            self.assertTrue({"app.tar.gz", "version"} <= set(archive.getnames()))
            with tarfile.open(fileobj=io.BytesIO(archive.extractfile("app.tar.gz").read())) as app:
                names = set(app.getnames())
        self.assertTrue({"app/edge.py", "app/controller/__init__.py", "app/controller/real_devices.py", "app/drivers/tuya/__init__.py",
                         "app/drivers/tuya/models.json", "app/drivers/androidtv/__init__.py", "app/controller/updater.py",
                         "app/controller/controller_pair.py", "app/requirements-controller.txt", "app/VERSION"} <= names)
        self.assertFalse(any(name.startswith(("app/central", "app/server")) for name in names), "the central's own files stay out")
        with self.assertRaises(ValueError):
            self.pairing.bundle("../etc")

    def test_the_package_has_every_module_the_controller_imports(self):
        """A module missing from CONTROLLER_FILES would stop an installed controller from starting."""
        import ast
        local = {path.stem for path in ROOT.glob("*.py")} | {
            ".".join(path.relative_to(ROOT).with_suffix("").parts)
            for folder in ("drivers", "controller", "server", "tools") for path in (ROOT / folder).rglob("*.py")}
        local |= {"controller", "server", "tools"}
        shipped = {name[:-3].replace("/", ".").removesuffix(".__init__") for name in pairing.CONTROLLER_FILES if name.endswith(".py")}
        missing = set()
        for name in pairing.CONTROLLER_FILES:
            if not name.endswith(".py"):
                continue
            for node in ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8"))):
                modules = [alias.name for alias in node.names] if isinstance(node, ast.Import) else                     [node.module] + ["%s.%s" % (node.module, alias.name) for alias in node.names]                     if isinstance(node, ast.ImportFrom) and node.module and not node.level else []
                missing |= {module for module in modules if module in local and module not in shipped}
        self.assertEqual(missing, set())

    @unittest.skipUnless(__import__("shutil").which("sh"), "needs a POSIX shell")
    def test_the_installer_is_a_valid_shell_script(self):
        import subprocess
        script = Path(self.folder.name) / "install.sh"
        script.write_text(pairing.install_script("http://192.168.0.10:8765"), encoding="utf-8", newline="\n")
        checked = subprocess.run(["sh", "-n", str(script)], capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_the_installer_points_at_this_central(self):
        script = pairing.install_script("http://192.168.0.213:8765")
        self.assertIn('BASE="http://192.168.0.213:8765"', script)
        self.assertIn("launchctl bootstrap", script)
        self.assertIn("--no-index --find-links \"runtimes/$RUNTIME/wheels\"", script)
        self.assertIn("/bin/sh</string><string>$DIR/run.sh", script)

    def test_the_windows_installer_points_at_this_central_with_its_code(self):
        script = pairing.install_script_windows("http://192.168.0.213:8795", "ABCD-EFGH")
        self.assertIn("$Base = 'http://192.168.0.213:8795'", script)
        self.assertIn("$Code = 'ABCD-EFGH'", script)
        self.assertIn("bundle.tar.gz?platform=$Platform", script)
        self.assertIn("Register-ScheduledTask -TaskName $Task", script)
        self.assertIn("venv\\Scripts\\python.exe", script)
        # The launcher goes in whole, as a PowerShell literal (its quotes doubled).
        launcher = script.split("Write-Text 'run.ps1' '", 1)[1].split("'\n\nWrite-Host '3/4", 1)[0]
        from controller.updater import RUN_PS1
        self.assertEqual(launcher.replace("''", "'"), RUN_PS1.strip())
        self.assertEqual(pairing.install_command_windows("http://192.168.0.213:8795", "ABCD-EFGH"),
                         'irm "http://192.168.0.213:8795/install.ps1?code=ABCD-EFGH" | iex')

    def test_nothing_but_an_address_and_a_code_goes_into_an_installer(self):
        for base in ('http://x";rm -rf ~;"', "http://a b", "http://h'; Remove-Item", "https://h", ""):
            with self.subTest(base=base), self.assertRaises(ValueError):
                pairing.install_script(base)
            with self.subTest(base=base), self.assertRaises(ValueError):
                pairing.install_script_windows(base, "ABCD-EFGH")
        for code in ("ABCD-EFG'", "abcd-efgh", "ABCD-EFGH; x", "", "ABCD-EFG1"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                pairing.install_script_windows("http://192.168.0.10:8795", code)
        pairing.install_script_windows("http://[fe80::1]:8795", "ABCD-EFGH")  # an IPv6 address is an address

    @unittest.skipUnless(__import__("shutil").which("pwsh"), "needs PowerShell")
    def test_the_windows_installer_is_valid_powershell(self):
        import subprocess
        script = Path(self.folder.name) / "install.ps1"
        script.write_text(pairing.install_script_windows("http://192.168.0.10:8795", "ABCD-EFGH"), encoding="utf-8")
        check = "$e = $null; [System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, [ref]$e) | Out-Null; " \
                "if ($e) { $e | ForEach-Object { $_.Message }; exit 1 }" % script
        checked = subprocess.run(["pwsh", "-NoProfile", "-Command", check], capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

    def test_a_windows_pc_gets_its_package(self):
        with tarfile.open(fileobj=io.BytesIO(self.pairing.bundle("windows-x64"))) as archive:
            self.assertTrue({"app.tar.gz", "version"} <= set(archive.getnames()))

    def test_a_controller_finds_a_central_on_another_machine_over_the_encrypted_link(self):
        config = {"central_url": "http://127.0.0.1:8765", "websocket_port": 8767,
                  "cluster": {"nodes": [{"id": "a", "central_port": 8765, "websocket_port": 8767, "node_port": None,
                                         "host": "192.168.0.213"},
                                        {"id": "b", "central_port": 8775, "websocket_port": 8777, "node_port": None,
                                         "host": "192.168.0.50", "edge_port": 9000}]}}
        urls = [url for _, url in Follower(config, "edge-mac").candidates()]
        self.assertEqual(urls, ["wss://192.168.0.213:8768/edge?id=edge-mac", "wss://192.168.0.50:9000/edge?id=edge-mac"])


if __name__ == "__main__":
    unittest.main()
