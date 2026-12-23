"""iTag key finders (Blow KL01 and clones): the protocol, the driver on its mock (button, beep, link loss, out of
range as a state), finding and adding it."""
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.itag import protocol  # noqa: E402
from drivers.itag.driver import ItagDriver  # noqa: E402
from drivers.itag.mock import MockItagConnection, MockTag  # noqa: E402

DEVICE = {"id": "d-0123456789ab", "address": "0A1B2C3D-4E5F-4061-8273-94A5B6C7D8E9", "name": "Kulcs"}
BEEP, LINK_LOSS = Address(DEVICE["id"], 2, "binary"), Address(DEVICE["id"], 1, "enum")


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class ProtocolTest(unittest.TestCase):
    def test_levels_battery_and_names(self):
        self.assertEqual([protocol.alert(level) for level in protocol.LEVELS], [b"\x00", b"\x01", b"\x02"])
        self.assertEqual((protocol.level_from(b"\x02"), protocol.level_from(b"\x07")), ("high", None))
        self.assertEqual((protocol.battery_from(b"\x57"), protocol.battery_from(b"\xff"), protocol.battery_from(b"")), (87, None, None))
        for name in ("iTAG            ", "iTag", "KL01", "Blow tag"):
            self.assertTrue(protocol.looks_like_tag(name), name)
        for name in ("Blimp1.0", "Triones-1", None, ""):
            self.assertFalse(protocol.looks_like_tag(name), name)

    def test_presses_become_single_and_double_presses(self):
        presses = protocol.Presses()
        self.assertEqual([presses.press(t) for t in (0.0, 0.4, 0.9, 5.0)], ["single_push", "double_push", "single_push", "single_push"])


class DriverTest(unittest.TestCase):
    def setUp(self):
        self.tag, self.clock = MockTag(), Clock()
        self.driver = ItagDriver(connection_factory=lambda address: MockItagConnection(address, self.tag), clock=self.clock)
        self.updates = []
        self.driver.on_update = self.updates.append

    def states(self):
        model = self.driver.read_state(DEVICE)
        return model, {(channel.index, item.type): item.state for channel in model.channels for item in channel.capabilities}

    def test_state_of_a_tag_in_range(self):
        model, states = self.states()
        self.assertTrue(model.online)
        self.assertEqual(states[(1, "binary")], {"value": True})
        self.assertEqual(states[(2, "binary")], {"value": False})
        self.assertEqual((states[(1, "sensor:battery")], states[(1, "sensor:signal")]), ({"value": 87}, {"value": -62}))
        self.assertEqual(states[(1, "enum")], {"value": "off"}, "quiet by default when it walks away")

    def test_the_button_is_an_event_counted(self):
        self.states()  # the link is up
        self.tag.simulate("press")
        self.clock.t += 3
        self.tag.simulate("double_press")
        event = self.states()[1][(3, "event")]
        self.assertEqual((event["event"], event["count"]), ("double_push", 3))
        self.assertTrue(self.updates, "a press is pushed at once")

    def test_beep_on_and_off_and_link_loss(self):
        self.driver.execute(DEVICE, BEEP, {"set": {"value": True}})
        self.assertEqual(self.tag.alert, "high")
        self.assertEqual(self.states()[1][(2, "binary")], {"value": True})
        self.driver.execute(DEVICE, BEEP, {"set": {"value": False}})
        self.assertEqual((self.tag.alert, self.states()[1][(2, "binary")]), ("off", {"value": False}))
        self.driver.execute(DEVICE, LINK_LOSS, {"set": {"value": "high"}})
        self.assertEqual((self.tag.link_loss, self.states()[1][(1, "enum")]), ("high", {"value": "high"}))
        with self.assertRaises(DriverError):
            self.driver.execute(DEVICE, LINK_LOSS, {"set": {"value": "siren"}})
        with self.assertRaises(DriverError):
            self.driver.execute(DEVICE, Address(DEVICE["id"], 1, "binary"), {"set": {"value": False}})

    def test_a_beep_stops_by_itself_without_threads_too(self):
        """The browser's Python (the Dev Tool) has no threads: the beep's deadline stops it when the state is read."""
        from unittest import mock
        with mock.patch("threading.Timer.start", side_effect=RuntimeError("can't start new thread")):
            self.driver.execute(DEVICE, BEEP, {"set": {"value": True}})
        self.assertEqual(self.states()[1][(2, "binary")], {"value": True})
        self.clock.t += protocol.BEEP_SECONDS + 1
        self.assertEqual((self.states()[1][(2, "binary")], self.tag.alert), ({"value": False}, "off"))

    def test_a_tag_without_link_loss_has_no_such_setting(self):
        tag = MockTag(link_loss_service=False)  # as the Blow KL01: 1802, 1804, 180F, FFE0 only
        driver = ItagDriver(connection_factory=lambda address: MockItagConnection(address, tag))
        types = [item.type for channel in driver.read_state(DEVICE).channels for item in channel.capabilities]
        self.assertNotIn("enum", types)
        with self.assertRaises(DriverError):
            driver.execute(DEVICE, LINK_LOSS, {"set": {"value": "high"}})
        driver.execute(DEVICE, BEEP, {"set": {"value": True}})
        self.assertEqual(tag.alert, "high")

    def test_out_of_range_is_a_state_not_an_error(self):
        self.driver.execute(DEVICE, BEEP, {"set": {"value": True}})
        self.tag.simulate("walk_away")
        model, states = self.states()
        self.assertTrue(model.online)
        self.assertEqual((states[(1, "binary")], states[(2, "binary")]), ({"value": False}, {"value": False}))
        with self.assertRaises(DriverError) as raised:
            self.driver.execute(DEVICE, BEEP, {"set": {"value": True}})
        self.assertEqual(raised.exception.code, "unreachable")
        self.tag.simulate("come_back")
        self.assertEqual(self.states()[1][(1, "binary")], {"value": True})

    def test_a_short_dropout_is_not_a_leaving(self):
        """ITAG-08 (HA's consider_home, 180 s): a lost link still counts as in range for the wait, then not; 0 at once."""
        wait = Address(DEVICE["id"], 1, "number")
        self.assertEqual(self.states()[1][(1, "number")], {"value": 180})
        self.tag.simulate("walk_away")
        self.assertEqual(self.states()[1][(1, "binary")], {"value": True}, "within the wait")
        self.clock.t += 100
        self.tag.simulate("come_back")
        self.assertEqual(self.states()[1][(1, "binary")], {"value": True})
        self.tag.simulate("walk_away")
        self.states()  # read at once (the loss is pushed: on_update)
        self.clock.t += 179
        self.assertEqual(self.states()[1][(1, "binary")], {"value": True}, "the wait starts again at each loss")
        self.clock.t += 2
        self.assertEqual(self.states()[1][(1, "binary")], {"value": False})
        self.assertEqual(self.states()[1][(1, "binary")], {"value": False}, "and stays so")
        self.tag.simulate("come_back")
        answer = self.driver.execute(DEVICE, wait, {"set": {"value": 0}})
        self.assertEqual(answer, {"value": 0, "remember": {"away_after": 0}}, "kept by the controller")
        self.assertEqual(self.states()[1][(1, "binary")], {"value": True})
        self.tag.simulate("walk_away")
        self.assertEqual(self.states()[1][(1, "binary")], {"value": False}, "no wait: at once")
        for value in (-10, 610, 15.5):
            with self.assertRaises(DriverError, msg=value):
                self.driver.execute(DEVICE, wait, {"set": {"value": value}})
        # A restart: its record brings the kept wait; a tag not seen since then is not waited for.
        driver = ItagDriver(connection_factory=lambda address: MockItagConnection(address, self.tag), clock=self.clock)
        model = driver.read_state(dict(DEVICE, away_after=60))
        states = {(channel.index, item.type): item.state for channel in model.channels for item in channel.capabilities}
        self.assertEqual((states[(1, "number")], states[(1, "binary")]), ({"value": 60}, {"value": False}))

    def test_the_end_of_the_wait_is_told(self):
        """A timer reads it again when the wait ends (the tile turns to out of range without anything else)."""
        driver = ItagDriver(connection_factory=lambda address: MockItagConnection(address, self.tag))
        told = []
        driver.on_update = told.append
        driver.execute(DEVICE, Address(DEVICE["id"], 1, "number"), {"set": {"value": 0}})
        record = dict(DEVICE, away_after=0)
        driver.read_state(record)
        driver._away_after[DEVICE["id"]] = 1  # (the catalogue's step is 10 s: a second only here, for the test)
        self.tag.simulate("walk_away")
        self.assertTrue(driver.read_state(record).channels[0].capabilities[0].state["value"])
        told.clear()  # (the loss itself was told too)
        deadline = time.monotonic() + 3
        while DEVICE["id"] not in told and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertIn(DEVICE["id"], told)
        self.assertFalse(driver.read_state(record).channels[0].capabilities[0].state["value"])

    def test_found_and_added_with_one_click(self):
        found = self.driver.discover({"ble": {"address": DEVICE["address"], "local_name": "iTAG            ", "rssi": -70}})
        self.assertEqual((found["driver"], found["address"], found["product"]), ("itag", DEVICE["address"], "iTag key finder"))
        self.assertIsNone(self.driver.discover({"ble": {"address": "x", "local_name": "Blimp1.0"}}))
        done = self.driver.pair_step("confirm_device", {"address": DEVICE["address"]})
        self.assertEqual((done.kind, done.data["driver"]), ("done", "itag"))


if __name__ == "__main__":
    unittest.main()
