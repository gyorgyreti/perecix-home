"""Unit tests of a controller's self-report: what an edge sends and what the central accepts."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import shared  # noqa: E402
from controller.shared import APP_VERSION, clean_system_info, system_info  # noqa: E402

NOW = 1_800_000_000


def report(**changes):
    value = {"version": "0.1.0-dev", "platform": "Linux aarch64", "started_at": NOW - 3600,
             "cpu_temp_c": 51.5, "disk_free_percent": 63.2}
    value.update(changes)
    return value


class SystemInfoTest(unittest.TestCase):
    def test_own_report_is_accepted(self):
        info = system_info(NOW - 10)
        self.assertEqual(info["version"], APP_VERSION)
        self.assertEqual(clean_system_info(info, now=NOW), info)

    def test_missing_temperature_file_gives_none_not_a_guess(self):
        original = shared.CPU_TEMPERATURE_FILE
        shared.CPU_TEMPERATURE_FILE = str(Path(__file__).with_name("no-such-thermal-file"))
        try:
            self.assertIsNone(system_info(NOW)["cpu_temp_c"])
        finally:
            shared.CPU_TEMPERATURE_FILE = original

    def test_optional_values_may_be_null(self):
        cleaned = clean_system_info(report(cpu_temp_c=None, disk_free_percent=None), now=NOW)
        self.assertIsNone(cleaned["cpu_temp_c"])
        self.assertIsNone(cleaned["disk_free_percent"])

    def test_unknown_keys_are_dropped(self):
        self.assertNotIn("secret", clean_system_info(report(secret="x"), now=NOW))

    def test_invalid_reports_are_rejected(self):
        for bad in (None, [], report(version=""), report(version="v" * 41), report(platform=5),
                    report(started_at=NOW + 3600), report(started_at=None), report(cpu_temp_c=500),
                    report(cpu_temp_c=float("nan")), report(disk_free_percent=101), report(disk_free_percent="50"),
                    report(cpu_temp_c=True)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                clean_system_info(bad, now=NOW)


if __name__ == "__main__":
    unittest.main()


class ServeTest(unittest.TestCase):
    def test_a_lan_address_the_machine_lost_is_left_out(self):
        """A laptop on another network: its old LAN address is skipped, localhost still serves (2026-12-09: the
        dev central stopped on 'Can't assign requested address' and another controller took its role)."""
        import socket
        import threading
        import urllib.request
        from http.server import BaseHTTPRequestHandler

        class Ok(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *args):
                pass

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        started = threading.Event()
        servers = []
        original = shared.LocalServer.serve_forever

        def serve_forever(server, *args, **kwargs):
            servers.append(server)
            started.set()
            return original(server, *args, **kwargs)

        shared.LocalServer.serve_forever = serve_forever
        self.addCleanup(setattr, shared.LocalServer, "serve_forever", original)
        threading.Thread(target=shared.serve, args=(port, Ok), kwargs={"addresses": ("127.0.0.1", "192.0.2.211")},
                         daemon=True).start()
        self.assertTrue(started.wait(5))
        self.addCleanup(servers[0].shutdown)
        with urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=5) as answer:
            self.assertEqual(answer.read(), b"ok")
        self.assertEqual([server.server_address[0] for server in servers], ["127.0.0.1"])
