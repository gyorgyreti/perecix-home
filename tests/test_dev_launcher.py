"""tools/dev.py: the starting order, a clean stop (the process's finally runs, as edge.py's run log needs) and the
restart after a self-update (exit code 75)."""

import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import dev  # noqa: E402

# Waits like edge.py; on a clean stop it writes "clean" (edge.py: run_log.stopped() in its finally).
SERVER = """
import signal, sys, time
if hasattr(signal, "SIGBREAK"):
    signal.signal(signal.SIGBREAK, signal.default_int_handler)
try:
    print("up", flush=True)  # inside: the stop may come right after it
    while True:
        time.sleep(0.1)
finally:
    open(sys.argv[1], "w").write("clean")
"""


def wait_until(check, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


class DevLauncherTest(unittest.TestCase):
    def setUp(self):  # as the launcher starts, also when the tests themselves run in the background
        self.addCleanup(signal.signal, signal.SIGINT, signal.getsignal(signal.SIGINT))
        dev.accept_ctrl_c()

    def test_relays_then_the_central_then_the_others(self):
        config = {"edge_ids": ["edge-a", "edge-central", "edge-b"], "central_edge_id": "edge-central",
                  "dev_lan_address": "192.0.2.10", "remote": {"relays": [{"name": "relay-a"}, {"name": "relay-b"}]}}
        found = dev.commands(config)
        self.assertEqual([name for name, _ in found], ["relay-a", "relay-b", "edge-central", "edge-a", "edge-b"])
        self.assertEqual(found[2][1], ["edge.py", "--id", "edge-central", "--lan-address", "192.0.2.10"])
        self.assertEqual(found[3][1], ["edge.py", "--id", "edge-a"])

    def test_a_stop_is_clean_and_logged(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / "stopped"
            process = dev.Process("server", ["-c", SERVER, str(marker)], verbose=False)
            process.log = Path(temp) / "server.log"
            process.start()
            self.assertTrue(wait_until(lambda: "\nup\n" in process.log.read_text(encoding="utf-8")))
            process.stop()
            self.assertFalse(process.running())
            self.assertEqual(marker.read_text(), "clean")
            self.assertTrue(wait_until(lambda: "exit code" in process.log.read_text(encoding="utf-8")))

    @unittest.skipIf(sys.platform == "win32", "Windows stops them with Ctrl+Break")
    def test_a_stop_is_clean_when_started_in_the_background(self):
        """A shell starts a background program with Ctrl+C ignored; the launcher's processes must not inherit that."""
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        dev.accept_ctrl_c()
        self.test_a_stop_is_clean_and_logged()

    def test_started_again_after_an_update(self):
        with tempfile.TemporaryDirectory() as temp:
            counter = Path(temp) / "runs"
            # The first run exits with 75 (it "updated itself"), the second keeps running.
            script = ("import pathlib, sys, time\np = pathlib.Path(sys.argv[1])\nn = int(p.read_text()) if p.exists() else 0\n"
                      "p.write_text(str(n + 1))\nsys.exit(75) if n == 0 else time.sleep(30)")
            process = dev.Process("updater", ["-c", script, str(counter)], verbose=False)
            process.log = Path(temp) / "updater.log"
            process.start()
            try:
                self.assertTrue(wait_until(lambda: counter.exists() and counter.read_text() == "2"))
                self.assertTrue(process.running())
            finally:
                process.stop()


if __name__ == "__main__":
    unittest.main()
