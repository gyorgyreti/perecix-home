import json
import tempfile
import time
import unittest
from pathlib import Path

from controller import machine
from controller.controller_log import ControllerLog
from controller.shared import clean_system_info, system_info


class MachineTest(unittest.TestCase):
    def test_describes_this_machine(self):
        info = machine.describe()
        self.assertIn(info["kind"], ("pi", "pc", "mac", "linux", "unknown"))
        self.assertTrue(info["booted_at"] is None or info["booted_at"] <= time.time())
        caps = machine.capabilities()
        self.assertEqual(set(caps), set(machine.CAPABILITIES))
        self.assertTrue(all(value in (True, False, None) for value in caps.values()))

    def test_report_passes_the_central_check(self):
        snapshot = {**machine.describe(), "capabilities": machine.capabilities()}
        clean = clean_system_info(json.loads(json.dumps(system_info(time.time(), ".", snapshot, simulated=True))))
        self.assertTrue(clean["simulated"])
        self.assertEqual(clean["machine"]["kind"], snapshot["kind"])
        self.assertIsNotNone(clean["disk_total_gb"])


class SystemInfoCheckTest(unittest.TestCase):
    def base(self, **machine_fields):
        info = system_info(1000.0)
        info["machine"] = {"kind": "pi", "model": "Raspberry Pi 5", "os": "Debian", "arch": "aarch64",
                           "booted_at": 900, "memory_total_mb": 8000, "memory_available_mb": 6000,
                           "local_ip": "192.168.0.50",
                           "capabilities": {"ethernet": True, "wifi": True, "bluetooth": None}, **machine_fields}
        return info

    def test_older_controllers_still_accepted(self):
        old = {"version": "0.1.0", "platform": "Linux", "started_at": 1000, "cpu_temp_c": None, "disk_free_percent": 50}
        clean = clean_system_info(old, now=2000)
        self.assertNotIn("machine", clean)
        self.assertFalse(clean["simulated"])

    def test_missing_capabilities_are_unknown(self):
        clean = clean_system_info(self.base(), now=2000)
        self.assertIsNone(clean["machine"]["capabilities"]["zigbee"])
        self.assertTrue(clean["machine"]["capabilities"]["wifi"])

    def test_rejects_bad_values(self):
        for fields in ({"kind": "toaster"}, {"local_ip": "not an ip"}, {"model": "x" * 200},
                       {"capabilities": {"wifi": "yes"}}, {"capabilities": {"laser": True}},
                       {"memory_total_mb": -1}, {"model": "bad\nline"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                clean_system_info(self.base(**fields), now=2000)


class ControllerLogTest(unittest.TestCase):
    def test_runs_clean_and_unexpected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log.sqlite3"
            first = ControllerLog(path, booted_at=100, now=1000)
            first.alive(now=1500, force=True)
            first.db.close()  # the machine lost power: no clean stop
            second = ControllerLog(path, booted_at=2000, now=2100)
            second.alive(now=2110)  # within 30 s: not written yet
            second.stopped(now=2500)
            second.db.close()
            third = ControllerLog(path, booted_at=2000, now=3000)
            runs = third.runs(now=3100)
            third.db.close()
        self.assertEqual([run["started_at"] for run in runs], [3000, 2100, 1000], "newest first")
        self.assertIsNone(runs[0]["ended_at"], "the current run")
        self.assertEqual((runs[1]["ended_at"], runs[1]["clean"]), (2500, True))
        self.assertEqual((runs[2]["ended_at"], runs[2]["clean"]), (1500, False), "last sign of life")

    def test_old_runs_are_dropped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log.sqlite3"
            ControllerLog(path, now=0).db.close()
            log = ControllerLog(path, now=200 * 86400)
            count = log.db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            log.db.close()
        self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main()
