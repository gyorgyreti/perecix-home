"""Triones Bluetooth LED controllers on a controller, with a fake Bluetooth (no radio, no real strip)."""
import asyncio
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import real_devices  # noqa: E402
from controller.analytics import AnalyticsStore  # noqa: E402
from drivers import triones  # noqa: E402

ADDRESS = "3F2A9C1E-5B7D-4E8A-9C21-7D4E5F6A8B90"
STRIP = {}


class FakeRunner:
    def run(self, value, timeout=30, priority=False):
        if isinstance(value, Exception):
            raise value
        return value


def fake_read_state(address):
    return dict(STRIP) if STRIP["reachable"] else triones.TrionesError("unreachable")


def fake_apply(address, on=None, rgb=None, effect=None, speed=50, white=None, dream=None):
    """Like the real one: sends, reads nothing back."""
    STRIP.setdefault("sent", []).append(("on" if on else "off") if on is not None else "colour")
    if rgb is not None:
        STRIP["rgb"] = rgb
    if on is not None:
        STRIP["on"] = on
    if effect is not None:
        STRIP["effect"] = (effect, speed)


class TrionesTest(unittest.TestCase):
    def setUp(self):
        self.originals = triones.available, triones.Runner, triones.read_state, triones.apply
        triones.available, triones.Runner = (lambda: True), FakeRunner
        triones.read_state, triones.apply = fake_read_state, fake_apply
        # The driver host's Bluetooth link uses the same two calls, from the connection module.
        self.link_originals = triones.connection.read_state, triones.connection.apply
        triones.connection.read_state, triones.connection.apply = fake_read_state, fake_apply
        STRIP.clear()
        STRIP.update(on=False, rgb=(255, 255, 255), reachable=True)
        # On macOS a controller touches Bluetooth only inside the Perecix Home app (it says so with this).
        self.environment = mock.patch.dict(os.environ, {"GEORGE_HOME_BLUETOOTH": "1"})
        self.environment.start()
        self.folder = tempfile.TemporaryDirectory()
        analytics = AnalyticsStore(Path(self.folder.name) / "a.sqlite3")
        self.devices = real_devices.RealDevices(Path(self.folder.name) / "d.sqlite3", analytics, log=lambda text: None,
                                                discovery=True)
        self.devices._seen(ADDRESS, "", "ble", None, driver=triones.DRIVER, name="Triones-A1B2")

    def tearDown(self):
        triones.available, triones.Runner, triones.read_state, triones.apply = self.originals
        triones.connection.read_state, triones.connection.apply = self.link_originals
        self.environment.stop()
        self.devices.close()
        self.folder.cleanup()

    def command(self, device_id, **operation):
        self.devices.execute({"id": "c", "device_id": device_id, "expires_at": 10 ** 12, **operation})
        for _ in range(200):
            results = self.devices.take_results()
            if results:
                return results[0]
            threading.Event().wait(0.01)
        raise AssertionError("no result")

    def test_a_strip_in_range_connects_with_one_click_and_takes_colours(self):
        found = self.devices.request({"op": "discover"})["data"]["devices"]
        self.assertEqual([(item["address"], item["ble"], item["key_known"]) for item in found
                          if item["driver"] == triones.DRIVER], [(ADDRESS, True, True)])
        added = self.devices.request({"op": "add", "address": ADDRESS, "name": "LED-szalag"})
        self.assertTrue(added["ok"], added)
        device_id = added["data"]["device"]["id"]
        self.assertTrue(self.command(device_id, on=True)["ok"])
        self.assertTrue(STRIP["on"])
        self.assertTrue(self.command(device_id, action="color", params={"rgb": "#ff8800"})["ok"])
        state = next(item for item in self.devices.snapshot() if item["id"] == device_id)
        self.assertEqual((state["kind"], state["on"], state["color"], state["online"]), ("lamp", True, "#ff8800", True))
        self.assertEqual(self.command(device_id, action="color", params={"rgb": "nope"})["error"], "invalid")

    def test_brightness_scales_the_colour_and_animations_run_on_the_strip(self):
        device_id = self.devices.request({"op": "add", "address": ADDRESS, "name": "LED"})["data"]["device"]["id"]
        state = lambda: next(item for item in self.devices.snapshot() if item["id"] == device_id)
        self.assertTrue(self.command(device_id, action="color", params={"rgb": "#ff8800"})["ok"])
        self.assertTrue(self.command(device_id, brightness=50)["ok"])
        # Only the first colour switched the strip on; the next changes send no power command (no flicker).
        self.assertEqual(STRIP["sent"], ["on", "colour"])
        self.assertEqual(STRIP["rgb"], (128, 68, 0))
        self.assertEqual((state()["color"], state()["brightness"], state()["on"]), ("#ff8800", 50, True))
        self.assertTrue(self.command(device_id, brightness=0)["ok"])  # 0 is off; colour and brightness are kept
        self.assertEqual((STRIP["on"], state()["color"], state()["brightness"]), (False, "#ff8800", 50))
        self.assertTrue(self.command(device_id, action="effect", params={"effect": "rainbow_fade", "speed": 80})["ok"])
        self.assertEqual((STRIP["effect"], STRIP["on"], state()["effect"], state()["effect_speed"]),
                         (("rainbow_fade", 80), True, "rainbow_fade", 80))
        self.assertTrue(self.command(device_id, action="color", params={"rgb": "#0000ff"})["ok"])
        self.assertIsNone(state()["effect"])  # a colour ends the animation
        self.assertEqual(self.command(device_id, action="effect", params={"effect": "disco"})["error"], "invalid")
        # The strip's own report: an animation by its mode byte, a colour split into colour and brightness.
        self.devices._led_refresh(device_id, ADDRESS, state={"on": True, "mode": 0x30, "speed": 1, "rgb": (0, 0, 0)}, ok=True)
        self.assertEqual((state()["effect"], state()["effect_speed"]), ("rainbow_strobe", 100))
        self.devices._led_refresh(device_id, ADDRESS, state={"on": True, "mode": 0x41, "speed": 1, "rgb": (0, 51, 102)}, ok=True)
        self.assertEqual((state()["effect"], state()["color"], state()["brightness"]), (None, "#0080ff", 40))

    def test_dragged_values_go_out_newest_first_without_results(self):
        device_id = self.devices.request({"op": "add", "address": ADDRESS, "name": "LED"})["data"]["device"]["id"]
        self.assertTrue(self.command(device_id, action="color", params={"rgb": "#ff0000"})["ok"])
        STRIP["sent"] = []
        for color in ("#00ff00", "#0000ff", "#ff8800"):
            self.devices.live({"device_id": device_id, "color": color})
        self.devices.live({"device_id": device_id, "brightness": 50})
        for _ in range(200):
            if not self.devices.live_writers:
                break
            threading.Event().wait(0.01)
        self.assertEqual(STRIP["rgb"], (128, 68, 0))  # the newest colour at the newest brightness
        self.assertNotIn("on", STRIP["sent"])  # no power command while dragging
        self.assertEqual(self.devices.take_results(), [])  # nothing reported: the final value is a command
        self.devices.live({"device_id": device_id, "effect": "rainbow_fade", "speed": 70})
        for _ in range(200):
            if not self.devices.live_writers:
                break
            threading.Event().wait(0.01)
        self.assertEqual(STRIP["effect"], ("rainbow_fade", 70))
        self.devices.live({"device_id": device_id, "effect": "disco"})  # ignored
        self.devices.live({"device_id": device_id, "color": "not a colour"})  # ignored
        self.devices.live({"device_id": "unknown", "color": "#ffffff"})

    def test_prepare_opens_the_link_without_setting_anything(self):
        """The pointer over the colours: the strip's Bluetooth link opens ahead, nothing changes on the strip."""
        device_id = self.devices.request({"op": "add", "address": ADDRESS, "name": "LED"})["data"]["device"]["id"]
        self.assertTrue(self.command(device_id, action="color", params={"rgb": "#ff0000"})["ok"])
        STRIP["sent"], before = [], dict(STRIP)
        calls = []
        original = triones.connection.apply

        def counting_apply(address, on=None, rgb=None, effect=None, speed=50, white=None, dream=None):
            calls.append((on, rgb, effect))
            return original(address, on=on, rgb=rgb, effect=effect, speed=speed)
        triones.connection.apply = counting_apply
        try:
            self.devices.live({"device_id": device_id, "prepare": True})
            for _ in range(200):
                if calls:
                    break
                threading.Event().wait(0.01)
        finally:
            triones.connection.apply = original
        self.assertEqual(calls, [(None, None, None)])  # connected, nothing sent
        self.assertEqual((STRIP["rgb"], STRIP["on"]), (before["rgb"], before["on"]))
        self.assertEqual(self.devices.take_results(), [])
        self.devices.live({"device_id": "unknown", "prepare": True})  # ignored

    def test_a_strip_out_of_reach_is_not_added(self):
        STRIP["reachable"] = False
        self.assertEqual(self.devices.request({"op": "add", "address": ADDRESS, "name": "LED"})["error"], "unreachable")

    def test_apply_does_not_wait_for_status_readback(self):
        calls = []
        connections = []
        disconnects = []

        class FakeController:
            def __init__(self, address):
                self.address = address
                self.client = type("Client", (), {"is_connected": True})()
                connections.append(self)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                disconnects.append(self)

            async def color(self, *rgb):
                calls.append(("color", rgb))

            async def power(self, on):
                calls.append(("power", on))

            async def status(self, seconds=3):
                raise AssertionError("commands should not wait for a status readback")

        with mock.patch.object(triones.connection, "Controller", FakeController):
            async def send_colors():
                await self.originals[3](ADDRESS, on=True, rgb=(255, 136, 0))
                await self.originals[3](ADDRESS, rgb=(0, 0, 255))

            try:
                result = asyncio.run(send_colors())
            finally:
                triones.connection._connections.clear()

        self.assertIsNone(result)
        self.assertEqual(calls, [("color", (255, 136, 0)), ("power", True), ("color", (0, 0, 255))])
        self.assertEqual(len(connections), 1)
        self.assertEqual(disconnects, [])

    def test_apply_disconnects_after_ten_seconds_without_activity(self):
        connections = []
        disconnects = []

        class FakeController:
            def __init__(self, address):
                self.client = type("Client", (), {"is_connected": True})()
                connections.append(self)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                disconnects.append(self)

            async def color(self, *rgb):
                pass

            async def power(self, on):
                pass

        with mock.patch.object(triones.connection, "Controller", FakeController), \
                mock.patch.object(triones.connection, "CONNECTION_IDLE_SECONDS", 0.01):
            async def send_and_wait():
                await self.originals[3](ADDRESS, rgb=(0, 0, 255))
                self.assertEqual(disconnects, [])
                await asyncio.sleep(0.02)

            try:
                asyncio.run(send_and_wait())
            finally:
                triones.connection._connections.clear()

        self.assertEqual(len(connections), 1)
        self.assertEqual(disconnects, connections)

    def test_apply_reconnects_and_retries_once_when_a_connection_goes_stale(self):
        connections = []
        commands = []
        fail_next_color = [False]

        class FakeController:
            def __init__(self, address):
                self.client = type("Client", (), {"is_connected": True})()
                self.closed = False
                connections.append(self)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                self.closed = True
                self.client.is_connected = False

            async def color(self, *rgb):
                if fail_next_color[0]:
                    fail_next_color[0] = False
                    raise OSError("connection dropped")
                commands.append(rgb)

            async def power(self, on):
                pass

        with mock.patch.object(triones.connection, "Controller", FakeController):
            async def send():
                await self.originals[3](ADDRESS, on=True)
                fail_next_color[0] = True
                await self.originals[3](ADDRESS, rgb=(0, 0, 255))

            try:
                asyncio.run(send())
            finally:
                triones.connection._connections.clear()

        self.assertEqual(len(connections), 2)
        self.assertTrue(connections[0].closed)
        self.assertFalse(connections[1].closed)
        self.assertEqual(commands, [(0, 0, 255)])


if __name__ == "__main__":
    unittest.main()
