"""4moms mamaRoo baby swing: the protocol (against reports of a real mamaRoo 4), the driver on its mock (every
setting, checked against the swing's own report), finding and adding it."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.mamaroo import protocol  # noqa: E402
from drivers.mamaroo.driver import MamarooDriver  # noqa: E402
from drivers.mamaroo.mock import MockMamarooConnection, MockSwing  # noqa: E402

FIXTURES = json.loads((ROOT / "drivers" / "mamaroo" / "fixtures" / "reports.json").read_text("utf-8"))
SWING = Address("d-swing", 1, "swing")


def driver_with(swing):
    return MamarooDriver(connection_factory=lambda address: MockMamarooConnection(address, swing))


class ProtocolTest(unittest.TestCase):
    def test_real_reports(self):
        for name in ("standby", "on_moving", "stopping", "sound", "timer_ran_out"):
            with self.subTest(name):
                fields = protocol.parse_report(bytes.fromhex(FIXTURES[name]["hex"]))
                for key, value in FIXTURES[name].items():
                    if key not in ("hex", "note"):
                        self.assertEqual(fields[key], value, key)
        self.assertIsNone(protocol.parse_report(bytes.fromhex(FIXTURES["motion_data"]["hex"])), "0x44 is left alone")
        stopping = protocol.state_from(protocol.parse_report(bytes.fromhex(FIXTURES["stopping"]["hex"])), {"speed": 3})
        self.assertEqual((stopping["stopping"], stopping["speed"]), (True, 3), "the speed it reads 0 while stopping is kept")
        self.assertEqual(protocol.state_from(protocol.parse_report(bytes.fromhex(FIXTURES["on_moving"]["hex"])), {})["auto_off"], 240)
        ran_out = protocol.state_from(protocol.parse_report(bytes.fromhex(FIXTURES["timer_ran_out"]["hex"])), {})
        self.assertEqual((ran_out["stopping"], ran_out["auto_off"]), (True, None), "the wrapped countdown is not a time left")

    def test_commands_and_their_order(self):
        self.assertEqual(protocol.command(protocol.TRACK, 6), bytes([0x43, 0x05, 0x06]))
        standby = {"on": False}
        self.assertEqual(protocol.commands_for({"moving": True, "pattern": "motion_5"}, standby),
                         [(protocol.POWER, 1), (protocol.PATTERN, 5), (protocol.MOTION, 1)], "switched on first, started last")
        self.assertEqual(protocol.commands_for({"on": False, "moving": False}, {"on": True}),
                         [(protocol.MOTION, 0), (protocol.POWER, 0)], "stopped first, switched off last")
        self.assertEqual(protocol.commands_for({"track": "track_6", "volume": 4}, {"on": True}),
                         [(protocol.VOLUME, 4), (protocol.TRACK, 6)])
        self.assertTrue(protocol.looks_like_mamaroo("Blimp1.0") and protocol.looks_like_mamaroo("mamaRoo5"))
        self.assertFalse(protocol.looks_like_mamaroo("Triones-1"))


class DriverTest(unittest.TestCase):
    def setUp(self):
        self.swing = MockSwing()
        self.driver = driver_with(self.swing)
        self.device = {"id": "d-swing", "address": "0A1B2C3D-4E5F-4061-8273-94A5B6C7D8E9", "name": "Baby swing"}

    def state(self):
        return self.driver.read_state(self.device).channels[0].capabilities[0].state

    def test_every_setting_from_standby_to_off(self):
        self.assertEqual((self.state()["on"], self.state()["moving"]), (False, False))
        run = lambda **values: self.driver.execute(self.device, SWING, {"set": values})
        state = run(moving=True, pattern="motion_2", speed=2)
        self.assertEqual((state["on"], state["moving"], state["pattern"], state["speed"]), (True, True, "motion_2", 2),
                         "starting it from standby switches it on, as its own button does")
        for pattern in protocol.PATTERNS:
            self.assertEqual(run(pattern=pattern)["pattern"], pattern)
        for speed in range(1, 6):
            self.assertEqual(run(speed=speed)["speed"], speed)
        self.assertTrue(run(sound=True)["sound"])
        for track in protocol.TRACKS:
            self.assertEqual(run(track=track)["track"], track)
        for volume in range(1, 6):
            self.assertEqual(run(volume=volume)["volume"], volume)
        self.assertEqual(run(timer=30)["timer"], 30)
        self.assertEqual(self.swing.timer, 30)
        self.assertFalse(run(sound=False)["sound"])
        self.assertEqual(self.state()["track"], "track_6", "the track it plays next is remembered while it is silent")
        state = run(moving=False)
        self.assertEqual((state["moving"], state["timer"]), (False, 0), "a timer lasts one run")
        run(moving=True)
        self.assertEqual(self.state()["auto_off"], 240, "the next start begins with the factory 4 hours")
        self.assertEqual(run(timer=0)["timer"], 0)
        self.assertEqual(self.swing.writes[-1], (protocol.TIMER, 240), "no timer: the factory 4 hours, never 0")
        run(moving=False)
        self.assertFalse(run(on=False)["on"])
        self.assertEqual(self.swing.writes[0], (protocol.POWER, 1))

    def test_values_out_of_range_and_unknown_ones(self):
        run = lambda **values: self.driver.execute(self.device, SWING, {"set": values})
        for bad in ({"speed": 6}, {"volume": 0}, {"track": "track_7"}, {"pattern": "jump"}, {"timer": 300}):
            with self.subTest(bad), self.assertRaises(DriverError):
                run(**bad)
        # A value the swing ignores (it gives no error): reported as not taken.
        ignoring = MockSwing()
        ignoring.respond = lambda request, original=ignoring.respond: None if bytes(request)[:2] == b"\x43\x04" else original(request)
        with self.assertRaises(DriverError) as refused:
            driver_with(ignoring).execute(self.device, SWING, {"set": {"on": True, "pattern": "motion_5"}})
        self.assertEqual(refused.exception.code, "invalid_value")
        # A swing without a timer (its countdown stays at 4 h): the timer is reported as not taken, not pretended.
        no_timer = MockSwing(power=True, motion=True)
        no_timer.respond = lambda request, original=no_timer.respond: None if bytes(request)[:2] == b"\x43\x0a" else original(request)
        with self.assertRaises(DriverError):
            driver_with(no_timer).execute(self.device, SWING, {"set": {"timer": 15}})

    def test_a_change_on_the_panel_is_pushed(self):
        heard = []
        self.driver.on_update = heard.append
        self.state()
        self.swing.respond(protocol.command(protocol.POWER, 1))  # the swing's own button
        import time
        deadline = time.time() + 2
        while not heard and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(heard, ["d-swing"])
        self.assertTrue(self.state()["on"])

    def test_unreachable_found_and_added(self):
        gone = MamarooDriver(connection_factory=lambda address: MockMamarooConnection(address, MockSwing(), offline=True))
        model = gone.read_state(self.device)
        self.assertEqual((model.online, model.problem), (False, "unreachable"))
        self.assertIsNone(self.driver.discover({"ble": {"address": "AA:BB", "local_name": "Triones-1"}}))
        found = self.driver.discover({"ble": {"address": self.device["address"], "local_name": "Blimp1.0", "rssi": -66}})
        self.assertEqual((found["driver"], found["address"], found["product"]), ("mamaroo", self.device["address"], "4moms mamaRoo"))
        step = self.driver.pair_step("confirm_device", {"address": found["address"]})
        self.assertEqual((step.kind, step.data["address"]), ("done", self.device["address"]))
        self.assertNotIn("key", json.dumps(self.driver.diagnostics(self.device)).lower().replace("known", ""))


if __name__ == "__main__":
    unittest.main()
