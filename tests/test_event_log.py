"""The event log (event_log.py): what is kept of a request, the filters, the pages, how long it is kept."""
import sqlite3
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import event_log  # noqa: E402


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


def make_log():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    clock = Clock()
    log = event_log.EventLog(db, threading.Lock(), now=clock)
    log.initialize()
    return log, clock


class EventLogTest(unittest.TestCase):
    def test_only_the_allowed_fields_are_kept_and_never_a_secret(self):
        kept = event_log.details_of({"target": "edge-otthon", "device_id": "d-1", "name": "Pult", "password": "titok",
                                     "key": "abc", "code": "1234-5678", "token": "t",
                                     "set": {"on": True, "api_key": "x", "brightness": 40}, "name_long": "x" * 500})
        self.assertEqual(kept, {"device_id": "d-1", "name": "Pult", "set": {"on": True, "brightness": 40},
                                "target": "edge-otthon"})
        self.assertEqual(len(event_log.details_of({"name": "x" * 500})["name"]), 80)
        self.assertEqual(event_log.details_of(None), {})

    def test_filters_and_pages_newest_first(self):
        log, clock = make_log()
        user = {"id": "u-1", "name": "Anna"}
        for index in range(130):
            clock.now += 60
            log.record("device", "command", actor=user, target="edge-otthon", device_id="d-%d" % (index % 2),
                       details={"on": index % 2 == 0})
        log.record("account", "login", actor="nobody@example.com", ok=False, ip="10.0.0.9", details={"reason": "invalid_credentials"})
        log.record("automation", "automation_triggered", actor="Evening lights", source="automation")
        first = log.query()
        self.assertEqual(len(first["events"]), event_log.PAGE)
        self.assertEqual(first["events"][0]["action"], "automation_triggered", "the newest first")
        second = log.query(before=first["next"])
        self.assertEqual(len(second["events"]), 132 - event_log.PAGE)
        self.assertIsNone(second["next"])
        self.assertEqual([item["actor"] for item in log.query(failed=True)["events"]], ["nobody@example.com"])
        self.assertEqual(len(log.query(device_id="d-1", kind="device")["events"]), 65)
        self.assertEqual(log.query(actor_id="u-1")["events"][0]["actor"], "Anna")
        self.assertEqual(len(log.query(since=clock.now - 600, kind="device")["events"]), 11)  # 0, 60, ..., 600 s ago
        self.assertEqual([actor["name"] for actor in log.actors()], ["Anna", "Evening lights", "nobody@example.com"])

    def test_old_events_go(self):
        log, clock = make_log()
        log.record("device", "command", actor="old")
        clock.now += (event_log.KEEP_DAYS + 1) * 86400
        log._count = 0  # the next record prunes
        log.record("device", "command", actor="new")
        self.assertEqual([item["actor"] for item in log.query()["events"]], ["new"])


class AutomationRunTest(unittest.TestCase):
    def test_a_finished_run_is_told_and_a_failing_hook_stops_nothing(self):
        from server import automations
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        runner = automations.Automations(db, threading.Lock(), lambda: None, lambda: {"edges": []},
                                         lambda *args: (200, {}), accounts=None)
        runner.initialize()
        told = []
        runner.on_run = lambda *args: told.append(args)
        item = {"id": "a-1", "name": "Evening lights", "owner_id": "u-1"}
        self.assertTrue(runner._record("automation", item, None, [{"ok": True}])["ok"])
        self.assertEqual(told, [("automation", item, None, True)])

        def broken(*args):
            raise RuntimeError("log down")
        runner.on_run = broken
        self.assertFalse(runner._record("automation", item, None, [{"ok": False}])["ok"], "the run is recorded anyway")


if __name__ == "__main__":
    unittest.main()
