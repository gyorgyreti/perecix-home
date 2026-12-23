"""The Hue driver against a simulated Hue Bridge answering the real CLIP v2 API over HTTPS, with its event stream."""

import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core.address import Address  # noqa: E402
from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.hue import protocol  # noqa: E402
from drivers.hue.connection import HueConnection, register  # noqa: E402
from drivers.hue.driver import HueDriver  # noqa: E402
from drivers.hue.mock import FIXTURE, MockHueBridge  # noqa: E402

BRIDGE = "ecb5fafffe0a1b2c"


def until(check, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


class HueProtocolTest(unittest.TestCase):
    def test_colours_round_trip(self):
        for color in ("#ff0000", "#00ff00", "#0000ff", "#ffffff", "#ff8000"):
            with self.subTest(color=color):
                back = protocol.xy_to_hex(*protocol.hex_to_xy(color))
                self.assertTrue(all(abs(int(back[i:i + 2], 16) - int(color[i:i + 2], 16)) <= 3 for i in (1, 3, 5)), back)
        self.assertEqual(protocol.mirek_to_kelvin(370), 2700)
        self.assertEqual(protocol.kelvin_to_mirek(9000, {"mirek_minimum": 153, "mirek_maximum": 500}), 153)

    def test_lights_and_their_modes(self):
        nappali, konyha, halo, folyoso = FIXTURE["lights"]
        self.assertEqual([protocol.channel_of(item) for item in FIXTURE["lights"]], [1, 2, 3, 5])
        self.assertEqual([protocol.color_modes(item) for item in FIXTURE["lights"]],
                         [["rgb", "color_temp"], ["rgb", "color_temp"], ["color_temp"], ["brightness"]])
        state = protocol.light_state(halo)
        self.assertEqual((state["on"], state["brightness"], state["color_mode"], state["color_temp"]), (True, 40, "color_temp", 2750))
        self.assertEqual(protocol.light_state(nappali)["color_mode"], "rgb")
        self.assertEqual(protocol.light_update(folyoso, {"brightness": 30}), {"dimming": {"brightness": 30.0}, "on": {"on": True}})

    def test_mdns_pairing_and_events(self):
        records = [("192.168.1.2", "_hue._tcp.local", "PTR", "Hue Bridge - 0A1B2C._hue._tcp.local"),
                   ("192.168.1.2", "Hue Bridge - 0A1B2C._hue._tcp.local", "TXT", {"bridgeid": "ECB5FAFFFE0A1B2C", "modelid": "BSB002"})]
        self.assertEqual(protocol.from_mdns(records), {"id": BRIDGE, "ip": "192.168.1.2", "model": "BSB002"})
        self.assertIsNone(protocol.from_mdns(records[:1]))
        self.assertEqual(protocol.pairing_result([{"error": {"type": 101}}]), ("press_button", None))
        self.assertEqual(protocol.pairing_result([{"success": {"username": "a" * 40}}]), ("ok", "a" * 40))
        line = 'data: ' + json.dumps([{"type": "update", "data": [{"id": "x", "type": "light", "on": {"on": False}}]}])
        self.assertEqual(protocol.events(line), [{"id": "x", "type": "light", "on": {"on": False}, "_event": "update"}])
        self.assertEqual(protocol.events(": hi"), [])


AREA = "3f1c2b1e-3333-4a6b-9a0e-000000000070"
KONYHA = "3f1c2b1e-1111-4a6b-9a0e-000000000002"


class HueDriverTest(unittest.TestCase):
    def setUp(self):
        self.bridge = MockHueBridge()
        self.driver = HueDriver()
        self.updates = []
        self.driver.on_update = self.updates.append
        self.device = {"id": "d-hue", "ip": self.bridge.address, "key": self.bridge.username}
        self.driver.setup(self.device)
        self.assertTrue(until(lambda: self.driver.read_state(self.device).online))

    def tearDown(self):
        self.driver.forget("d-hue")
        self.bridge.close()

    def light(self, channel):
        model = self.driver.read_state(self.device)
        return next(item for item in model.channels if item.index == channel).capabilities[0]

    def channel(self, index):
        return next(item for item in self.driver.read_state(self.device).channels if item.index == index)

    def labelled(self, index, label):
        """(type, instance, state) of the capability with this label on a channel."""
        item = next(item for item in self.channel(index).capabilities if item.options.get("label") == label)
        return item.type, item.instance, item.state

    def press(self, index, label):
        kind, instance, _ = self.labelled(index, label)
        self.driver.execute(self.device, Address("d-hue", index, kind, instance), {"action": "press"})

    def put(self, index, label, value):
        kind, instance, _ = self.labelled(index, label)
        self.driver.execute(self.device, Address("d-hue", index, kind, instance), {"set": {"value": value}})

    def test_each_light_room_sensor_and_the_bridge_is_a_channel(self):
        model = self.driver.read_state(self.device)
        door = next(item["id"] for item in FIXTURE["devices"] if item["metadata"]["name"] == "Bejárati ajtó")
        self.assertEqual([(channel.index, channel.label, channel.name) for channel in model.channels], [
            (1, None, "Nappali mennyezet"), (2, None, "Konyhapult"), (3, None, "Hálószoba"), (5, None, "Folyosó"),
            (1001, "Room", "Nappali"), (1002, "Room", "Hálószoba"), (1003, "Zone", "Földszint"),
            (2005, "Motion sensor", "Előszoba érzékelő"), (2008, "Switch", "Nappali kapcsoló"),
            (2009, "Dial switch", "Hálószoba tekerő"), (3000, "Bridge", "Hue Bridge"),
            (protocol.UNNUMBERED.start + protocol.instance_of(door) % len(protocol.UNNUMBERED), "Contact sensor", "Bejárati ajtó"),
            (protocol.AREA_BASE + protocol.instance_of(AREA) % 100, "MotionAware", "Előszoba"),
            (5021, "Gradient point", "Konyhapult 1"), (5022, "Gradient point", "Konyhapult 2"),
            (5023, "Gradient point", "Konyhapult 3")])
        lights = [channel.capabilities[0].options["color_modes"] for channel in model.channels if channel.index < 1000]
        self.assertEqual(lights, [["rgb", "color_temp"], ["rgb", "color_temp"], ["color_temp"], ["brightness"]])
        self.assertIn("candle", self.channel(1).capabilities[0].options["effects"])
        self.assertIn("sunrise", self.channel(1).capabilities[0].options["effects"])
        self.assertNotIn("effects", self.channel(3).capabilities[0].options)
        self.assertEqual(self.channel(1002).capabilities[0].options["color_modes"], ["color_temp"])
        self.assertEqual(self.labelled(2005, "Motion detection on")[2], {"value": True})
        sensors = {item.type: item.state["value"] for item in self.channel(2005).capabilities if item.type.startswith("sensor:")}
        self.assertEqual(sensors, {"sensor:motion": False, "sensor:temperature": 21.4, "sensor:illuminance": 120.0,
                                   "sensor:battery": 86, "sensor:battery_low": False})
        self.assertEqual(self.labelled(3000, "Firmware")[2], {"value": "1.66.1966060010"})
        self.assertEqual(self.labelled(2009, "Rotary dial")[0], "event")
        self.assertTrue(self.updates, "the bridge's lights reached the controller")
        # Every capability is one the central takes (checked against the catalogue as the central checks it).
        from drivers._core import legacy
        from drivers._core.catalog import default_catalog
        for channel in legacy.describe(dict(model.to_dict(), id="d-hue")).channels:
            for item in channel.capabilities:
                with self.subTest(channel=channel.index, capability=item.type, instance=item.instance):
                    default_catalog().check_instance(item)

    def test_effects_transition_and_identify(self):
        light = Address("d-hue", 1, "light")
        self.driver.execute(self.device, light, {"set": {"effect": "candle", "effect_speed": 40}})
        self.assertEqual(self.bridge.puts[-1][1]["effects_v2"], {"action": {"effect": "candle", "parameters": {"speed": 0.4}}})
        self.assertTrue(until(lambda: (self.light(1).state["effect"], self.light(1).state.get("effect_speed")) == ("candle", 40)))
        self.driver.execute(self.device, light, {"set": {"effect": "sunrise"}})
        self.assertEqual(self.bridge.puts[-1][1]["timed_effects"]["effect"], "sunrise")
        self.assertTrue(until(lambda: self.light(1).state["effect"] == "sunrise"))
        self.driver.execute(self.device, light, {"set": {"effect": None}})
        self.assertTrue(until(lambda: self.light(1).state["effect"] is None))
        for channel, values in ((3, {"effect": "candle"}), (1001, {"effect": "candle"}), (5, {"effect_speed": 10})):
            with self.subTest(channel=channel), self.assertRaises(DriverError):
                self.driver.execute(self.device, Address("d-hue", channel, "light"), {"set": values})
        self.put(1, "Transition", 2.5)
        self.assertEqual(self.labelled(1, "Transition")[2], {"value": 2.5})
        self.driver.execute(self.device, light, {"set": {"brightness": 30}})
        self.assertEqual(self.bridge.puts[-1][1]["dynamics"], {"duration": 2500})
        self.press(1, "Identify (blink)")
        self.assertEqual(self.bridge.puts[-1][1], {"identify": {"action": "identify"}})
        self.press(1, "Breathe")
        self.assertEqual(self.bridge.puts[-1][1], {"alert": {"action": "breathe"}})

    def test_home_assistants_newer_hue_parts(self):
        """HUE-21…25: a gradient light's points (each its colour, the light's mode), a room's motion and light level, a
        MotionAware area, a device's Zigbee link in the bridge's words, a scene recalled with its brightness and speed."""
        device = self.bridge.device
        self.driver.execute(self.device, Address("d-hue", 5022, "light"), {"set": {"color": "#0000ff"}})
        points = device.resources[KONYHA]["gradient"]["points"]
        self.assertEqual(len(points), 3)
        x, y = points[1]["color"]["xy"]["x"], points[1]["color"]["xy"]["y"]
        self.assertEqual((round(x, 3), round(y, 3)), tuple(round(value, 3) for value in protocol.hex_to_xy("#0000ff")))
        self.assertEqual(points[0], FIXTURE["lights"][1]["gradient"]["points"][0], "the other points as they were")
        gradient_mode = next(item for item in self.channel(2).capabilities if item.options.get("label") == "Gradient mode")
        self.assertEqual(gradient_mode.state["value"], "interpolated_palette")
        self.driver.execute(self.device, Address("d-hue", 2, "enum", 2), {"set": {"value": "random_pixelated"}})
        self.assertEqual(device.resources[KONYHA]["gradient"]["mode"], "random_pixelated")
        room = {item.type: item.state.get("value") for item in self.channel(1001).capabilities if item.type.startswith("sensor:")}
        self.assertEqual((room["sensor:motion"], room["sensor:illuminance"]), (False, round(10 ** (17999 / 10000), 1)))
        device.simulate("motion")
        device.simulate("motion_aware")
        room_motion = lambda: next(item for item in self.channel(1001).capabilities if item.type == "sensor:motion").state["value"]  # noqa: E731
        area = lambda: [item.state["value"] for item in self.channel(protocol.AREA_BASE + protocol.instance_of(AREA) % 100).capabilities]  # noqa: E731
        deadline = time.time() + 5  # the bridge tells it on its event stream
        while (room_motion() is not True or area() != [True, True]) and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(room_motion())
        self.assertEqual(area(), [True, True])
        link = next(item for item in self.channel(1).capabilities if item.options.get("label") == "Zigbee link")
        self.assertEqual(link.state["value"], "connected")
        self.driver.execute(self.device, Address("d-hue", 1001, "number", 2), {"set": {"value": 40}})
        self.driver.execute(self.device, Address("d-hue", 1001, "number", 3), {"set": {"value": 60}})
        scene = next(item for item in self.channel(1001).capabilities if item.type == "enum" and item.options.get("label") == "Scene")
        dynamic = next(value for value in scene.options["values"] if value.endswith(protocol.DYNAMIC))
        device.puts.clear()
        self.driver.execute(self.device, Address("d-hue", 1001, "enum", scene.instance), {"set": {"value": dynamic}})
        bodies = [body for _, body in device.puts]
        self.assertIn({"speed": 0.6}, bodies)
        recall = next(body["recall"] for body in bodies if "recall" in body)
        self.assertEqual(recall["dimming"], {"brightness": 40.0})
        for channel in self.driver.read_state(self.device).channels:
            for item in channel.capabilities:
                default_catalog().check_instance(item)

    def test_rooms_zones_and_scenes(self):
        room = Address("d-hue", 1001, "light")
        self.driver.execute(self.device, room, {"set": {"on": False}})
        self.assertTrue(until(lambda: not self.light(1).state["on"] and not self.light(2).state["on"]
                              and self.channel(1001).capabilities[0].state["on"] is False))
        self.assertTrue(self.light(3).state["on"], "another room's light stays")
        self.driver.execute(self.device, room, {"set": {"brightness": 70}})
        self.assertTrue(until(lambda: self.light(1).state["brightness"] == 70 and self.channel(1001).capabilities[0].state["brightness"] == 70))
        scene = next(item for item in self.channel(1001).capabilities if item.type == "enum")
        self.assertEqual([scene.options["titles"][value] for value in scene.options["values"]],
                         ["Naplemente", "Naplemente (dynamic)", "Olvasás", "Természetes fény (smart scene)"])
        reading, sunset, natural = (next(value for value in scene.options["values"] if scene.options["titles"][value] == title)
                                    for title in ("Olvasás", "Naplemente (dynamic)", "Természetes fény (smart scene)"))
        self.assertIsNone(scene.state["value"])
        self.put(1001, "Scene", reading)
        self.assertTrue(until(lambda: self.labelled(1001, "Scene")[2] == {"value": reading}))
        self.assertTrue(until(lambda: self.light(1).state["color_temp"] == 4300 and self.light(1).state["brightness"] == 100))
        self.put(1001, "Scene", sunset)
        self.assertEqual(self.bridge.puts[-1][1], {"recall": {"action": "dynamic_palette"}})
        self.assertTrue(until(lambda: self.labelled(1001, "Scene")[2] == {"value": sunset}))
        self.put(1001, "Scene", natural)
        self.assertEqual(self.bridge.puts[-1][1], {"recall": {"action": "activate"}})
        for wrong in ("x" * 36, None):
            with self.subTest(scene=wrong), self.assertRaises(DriverError):
                self.put(1001, "Scene", wrong)
        self.put(1003, "Transition", 4)
        evening = next(item for item in self.channel(1003).capabilities if item.type == "enum").options["values"][0]
        self.put(1003, "Scene", evening)
        self.assertEqual(self.bridge.puts[-1][1], {"recall": {"action": "active", "duration": 4000}})
        self.assertTrue(until(lambda: self.light(2).state["on"] is False and self.light(5).state["brightness"] == 20))

    def test_events_heard_from_the_moment_it_is_online(self):
        """The event stream is open before the state is read: a change right after the bridge is reported online
        (or while it is read) is not lost."""
        listen = HueConnection._listen

        def slow_listen(connection, *args, **kwargs):
            time.sleep(0.5)  # the stream opens late: the state must not be read (and online told) before it
            return listen(connection, *args, **kwargs)
        bridge, driver = MockHueBridge(), HueDriver()
        self.addCleanup(bridge.close)
        device = {"id": "d-hue-2", "ip": bridge.address, "key": bridge.username}
        with mock.patch.object(HueConnection, "_listen", slow_listen):
            driver.setup(device)
            self.addCleanup(driver.forget, "d-hue-2")
            self.assertTrue(until(lambda: driver.read_state(device).online))
            self.assertTrue(bridge.device.streams)

    def test_sensors_switches_and_the_bridge(self):
        self.bridge.device.simulate("motion")
        self.assertTrue(until(lambda: next(item for item in self.channel(2005).capabilities if item.type == "sensor:motion").state["value"] is True))
        self.put(2005, "Motion detection on", False)
        self.assertTrue(until(lambda: self.labelled(2005, "Motion detection on")[2] == {"value": False}))
        self.assertTrue(until(lambda: next(item for item in self.channel(2005).capabilities if item.type == "sensor:motion").state["value"] is None))
        for _ in range(2):
            self.bridge.device.simulate("button:1:short_release")
        self.assertTrue(until(lambda: self.labelled(2008, "Button 1")[2]["count"] == 2))
        self.bridge.device.simulate("button:4:long_press")
        self.assertTrue(until(lambda: self.labelled(2008, "Button 4")[2]["event"] == "long_press"))
        self.bridge.device.simulate("rotate")
        self.assertTrue(until(lambda: self.labelled(2009, "Rotary dial")[2]["event"] == "counter_clock_wise"))
        door = next(item.index for item in self.driver.read_state(self.device).channels if item.label == "Contact sensor")
        self.bridge.device.simulate("door")
        self.assertTrue(until(lambda: next(item for item in self.channel(door).capabilities if item.type == "sensor:contact").state["value"] is True))
        self.bridge.device.simulate("tamper")
        self.assertTrue(until(lambda: self.labelled(door, "Tampered")[2] == {"value": True}))
        self.bridge.device.simulate("zigbee")
        self.assertTrue(until(lambda: self.labelled(5, "Connected (Zigbee)")[2] == {"value": False}))
        self.put(3000, "Hue automation: Távol otthonról", True)
        self.assertTrue(until(lambda: self.labelled(3000, "Hue automation: Távol otthonról")[2] == {"value": True}))
        self.bridge.device.simulate("entertainment")
        self.assertTrue(until(lambda: self.labelled(3000, "Entertainment area active: TV-terület")[2] == {"value": True}))
        with self.assertRaises(DriverError):
            self.put(3000, "Entertainment area active: TV-terület", False)

    def test_commands_and_the_pushed_change(self):
        self.driver.execute(self.device, Address("d-hue", 2, "light"), {"set": {"color": "#00ff00"}})
        self.assertEqual(self.bridge.puts[-1][1]["on"], {"on": True})
        self.assertTrue(until(lambda: self.light(2).state["on"] and self.light(2).state["color_mode"] == "rgb"))
        self.driver.execute(self.device, Address("d-hue", 1, "light"), {"set": {"color_temp": 2700}})
        self.assertTrue(until(lambda: self.light(1).state["color_mode"] == "color_temp" and self.light(1).state["color_temp"] == 2700))
        self.driver.execute(self.device, Address("d-hue", 5, "light"), {"set": {"brightness": 25}})
        self.assertTrue(until(lambda: self.light(5).state["brightness"] == 25 and self.light(5).state["on"]))
        for channel, values in ((5, {"color": "#ff0000"}), (3, {"color": "#ff0000"}), (5, {"color_temp": 3000}), (9, {"on": True})):
            with self.subTest(channel=channel), self.assertRaises(DriverError):
                self.driver.execute(self.device, Address("d-hue", channel, "light"), {"set": values})
        # The Hue app switches a light: the event stream brings it without a poll.
        before = len(self.updates)
        self.bridge.change(FIXTURE["lights"][2]["id"], {"on": {"on": False}})
        self.assertTrue(until(lambda: self.light(3).state["on"] is False))
        self.assertGreater(len(self.updates), before)

    def test_live_values(self):
        self.driver.live_write(self.device, Address("d-hue", 1, "light"), {"brightness": 10})
        self.assertTrue(until(lambda: self.light(1).state["brightness"] == 10))

    def test_offline_and_a_forgotten_key(self):
        stranger = HueConnection(self.bridge.address, "wrong-key")
        stranger.connect()
        self.assertTrue(until(lambda: stranger.error == "not_paired"))
        stranger.close()
        self.bridge.close()
        self.assertTrue(until(lambda: not self.driver.read_state(self.device).online, 8))

    def test_finding_and_pairing(self):
        records = [("192.168.1.2", "x._hue._tcp.local", "TXT", {"bridgeid": BRIDGE, "modelid": "BSB002"})]
        found = self.driver.discover({"mdns": {"ip": "192.168.1.2", "records": records}})
        self.assertEqual((found["address"], found["ip"]), (BRIDGE, "192.168.1.2"))
        self.bridge.link_pressed = False
        step = self.driver.pair_step("press_button", {"address": BRIDGE, "ip": self.bridge.address})
        self.assertEqual((step.kind, step.code, step.data["reason"]), ("error", "not_paired", "press_button"))
        self.bridge.link_pressed = True
        step = self.driver.pair_step("press_button", {"address": BRIDGE, "ip": self.bridge.address})
        self.assertEqual((step.kind, step.data["key"]), ("done", self.bridge.username))
        self.assertEqual(register(self.bridge.address), ("ok", self.bridge.username))
        self.assertEqual(self.driver.pair_step("press_button", {"address": BRIDGE, "ip": "127.0.0.1:1"}).code, "unreachable")

    def test_diagnostics_hold_no_key(self):
        report = json.dumps(self.driver.diagnostics(self.device))
        self.assertNotIn(self.bridge.username, report)
        self.assertIn("color_temperature", report)


if __name__ == "__main__":
    unittest.main()
