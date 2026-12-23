"""The Triones driver on its mock: the real driver code, the real bytes, a simulated strip."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core.address import Address  # noqa: E402
from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.triones import protocol  # noqa: E402
from drivers.triones.driver import TrionesDriver  # noqa: E402
from drivers.triones.mock import MockStrip, MockTrionesConnection  # noqa: E402

FOLDER = ROOT / "drivers" / "triones"
DEVICE = {"id": "d-led", "address": "AA:BB:CC:DD:EE:FF", "name": "Triones-39DBDC69"}
LIGHT = Address("d-led", 1, "light")


class TrionesDriverTest(unittest.TestCase):
    def setUp(self):
        self.strips = {}
        self.links = {}

        def factory(address):
            strip = self.strips.setdefault(address, MockStrip(on=True, rgb=(255, 0, 0)))
            self.links[address] = MockTrionesConnection(address, strip)
            return self.links[address]

        self.driver = TrionesDriver(connection_factory=factory)

    def strip(self):
        return self.strips[DEVICE["address"]]

    def test_the_model_comes_from_models_json(self):
        model = self.driver.read_state(DEVICE)
        self.assertEqual((model.model, model.online, len(model.channels)), ("Triones RGB LED strip", True, 1))
        light = model.channels[0].capabilities[0]
        self.assertEqual(light.type, "light")
        self.assertEqual(light.options["effects"], list(protocol.EFFECTS))
        self.assertEqual(light.state, {"on": True, "color_mode": "rgb", "color": "#ff0000", "brightness": 100,
                                       "effect": None, "effect_speed": 50, "white": 0})
        default_catalog().check_instance(light)

    def test_the_white_leds_alone_and_back_to_a_colour(self):
        self.driver.read_state(DEVICE)
        state = self.driver.execute(DEVICE, LIGHT, {"set": {"white": 60}})
        self.assertEqual((state["color_mode"], state["white"], state["brightness"]), ("white", 60, 60))
        self.assertEqual(self.strip().white, 153)
        self.driver.execute(DEVICE, LIGHT, {"set": {"brightness": 20}})
        self.assertEqual(self.strip().white, 51, "in white mode the brightness is the white LEDs' level")
        read = self.driver.read_state(DEVICE).channels[0].capabilities[0].state
        self.assertEqual((read["color_mode"], read["white"]), ("white", 20))
        state = self.driver.execute(DEVICE, LIGHT, {"set": {"color": "#00ff00"}})
        self.assertEqual((state["color_mode"], self.strip().white, self.strip().rgb), ("rgb", 0, (0, 51, 0)),
                         "the white LEDs go off; the colour keeps the brightness set (20 %)")

    def test_every_family_and_the_dream_effects(self):
        for name, model in (("BLE-LED-12", "BLE-LED RGB LED strip"), ("QHM-095F", "QHM RGB LED controller"),
                            ("Dream~A1B2", "Dream LED controller"), ("LD-0003", "LD-0003 RGB LED controller")):
            self.assertTrue(protocol.looks_like_triones(name), name)
            self.assertEqual(self.driver.model_for(name)["name"], model)
        self.assertFalse(protocol.looks_like_triones("LEDnetWF0123"), "the Wi-Fi sockets are another protocol")
        dream = dict(DEVICE, id="d-dream", address="AA:DR", name="Dream~A1B2")
        light = self.driver.read_state(dream).channels[0].capabilities[0]
        self.assertEqual(len(light.options["effects"]), 255)
        state = self.driver.execute(dream, LIGHT, {"set": {"effect": "effect_42", "effect_speed": 80}})
        self.assertEqual(state["effect"], "effect_42")
        self.assertEqual(self.links["AA:DR"].requests[-1], protocol.dream_command(42, 80, 100))
        read = self.driver.read_state(dream).channels[0].capabilities[0].state
        self.assertEqual((read["effect"], read["effect_speed"]), ("effect_42", 80))

    def test_the_state_tells_the_model_and_firmware_and_short_answers(self):
        status = protocol.parse_status(protocol.status_reply(True, 0x41, 10, (1, 2, 3), 0, model=0x54, version=0x0B))
        self.assertEqual((status["model"], status["version"]), (0x54, 0x0B))
        self.assertEqual(protocol.parse_status(bytes([0xCC, 0x24, 0x00, 0x00])), {"on": False})
        self.assertIsNone(protocol.parse_status(protocol.power_command(True)), "our own command is not an answer")
        self.assertEqual(self.driver.read_state(DEVICE).firmware, "model 0x15, version 10", "shown in its settings")

    def test_brightness_scales_the_colour_and_keeps_it_exact(self):
        self.driver.read_state(DEVICE)
        self.driver.execute(DEVICE, LIGHT, {"set": {"color": "#FF8800"}})
        state = self.driver.execute(DEVICE, LIGHT, {"set": {"brightness": 40}})
        self.assertEqual(self.strip().rgb, (102, 54, 0))
        self.assertEqual((state["color"], state["brightness"]), ("#ff8800", 40))
        # Reading back the scaled colour does not round the colour the user chose.
        state = self.driver.read_state(DEVICE).channels[0].capabilities[0].state
        self.assertEqual((state["color"], state["brightness"]), ("#ff8800", 40))

    def test_a_colour_change_does_not_switch_it_on_again(self):
        self.driver.read_state(DEVICE)
        link = self.links[DEVICE["address"]]
        link.requests.clear()
        self.driver.execute(DEVICE, LIGHT, {"set": {"color": "#00ff00"}})
        self.assertEqual(link.requests, [protocol.color_command(0, 255, 0)])
        self.driver.execute(DEVICE, LIGHT, {"set": {"on": False}})
        self.assertFalse(self.strip().on)

    def test_animations_and_their_speed(self):
        self.driver.read_state(DEVICE)
        state = self.driver.execute(DEVICE, LIGHT, {"set": {"effect": "rainbow_fade", "effect_speed": 100}})
        self.assertEqual((self.strip().mode, self.strip().speed), (0x25, 1))
        self.assertEqual(state["effect"], "rainbow_fade")
        self.driver.execute(DEVICE, LIGHT, {"set": {"effect_speed": 1}})
        self.assertEqual(self.strip().speed, 31)
        state = self.driver.read_state(DEVICE).channels[0].capabilities[0].state
        self.assertEqual((state["effect"], state["effect_speed"]), ("rainbow_fade", 1))
        self.driver.execute(DEVICE, LIGHT, {"set": {"effect": None}})  # back to the steady colour
        self.assertEqual((self.strip().rgb, self.strip().mode), ((255, 0, 0), 0x41))

    def test_live_values_only_for_live_properties(self):
        self.driver.read_state(DEVICE)
        self.driver.live_write(DEVICE, LIGHT, {"brightness": 50})
        self.assertEqual(self.strip().rgb, (128, 0, 0))
        with self.assertRaises(DriverError) as raised:
            self.driver.live_write(DEVICE, LIGHT, {"on": False})
        self.assertEqual(raised.exception.code, "unsupported")

    def test_wrong_commands_are_refused_by_the_catalogue(self):
        self.driver.read_state(DEVICE)
        for address, command in ((LIGHT, {"set": {"brightness": 0}}), (LIGHT, {"set": {"effect": "disco"}}),
                                 (LIGHT, {"set": {"color": "red"}}), (Address("d-led", 2, "light"), {"set": {"on": 1}}),
                                 (Address("d-led", 1, "switch"), {"set": {"on": True}}),
                                 (LIGHT, {"action": "key", "args": {}}), (LIGHT, {"set": {"effect_speed": 5}})):
            with self.assertRaises(DriverError, msg=str(command)):
                self.driver.execute(DEVICE, address, command)

    def test_a_strip_that_does_not_answer_is_assumed_and_an_offline_one_is_offline(self):
        self.strips[DEVICE["address"]] = MockStrip(answers_status=False)
        model = self.driver.read_state(DEVICE)
        self.assertTrue(model.online)
        self.assertTrue(model.channels[0].capabilities[0].assumed)
        self.links[DEVICE["address"]].offline = True
        model = self.driver.read_state(DEVICE)
        self.assertFalse(model.online)
        self.assertFalse(self.driver.diagnostics(DEVICE)["available"])

    def test_discovery_and_pairing_follow_the_manifest(self):
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([rule["ble"]["local_name"].rstrip("*") for rule in manifest["discovery"]],
                         list(protocol.NAME_PREFIXES))
        found = self.driver.discover({"ble": {"local_name": "LEDBlue-1234", "address": "11:22", "rssi": -60}})
        self.assertEqual((found["model"], found["address"]), ("LEDBlue RGB LED strip", "11:22"))
        self.assertIsNone(self.driver.discover({"ble": {"local_name": "Mi Band"}}))
        done = self.driver.pair_step("confirm_device", {"address": "11:22", "name": "Triones-1"})
        self.assertEqual((done.kind, done.data["address"]), ("done", "11:22"))
        self.assertEqual(self.driver.pair_step("code", {}).code, "unsupported")
        self.assertEqual(self.driver.pair_step("confirm_device", {"address": "11:22", "name": "Sony TV"}).code,
                         "invalid_value")

    def test_fixtures_and_strings_match_the_protocol(self):
        fixtures = json.loads((FOLDER / "fixtures" / "status.json").read_text(encoding="utf-8"))
        red = protocol.state_from_status(protocol.parse_status(bytes.fromhex(fixtures["status"]["on_red_full"])))
        self.assertEqual((red["on"], red["color"], red["brightness"]), (True, "#ff0000", 100))
        orange = protocol.state_from_status(protocol.parse_status(bytes.fromhex(fixtures["status"]["on_orange_40"])))
        self.assertEqual((orange["color"], orange["brightness"]), ("#ff8700", 40))
        rainbow = protocol.state_from_status(protocol.parse_status(bytes.fromhex(fixtures["status"]["rainbow_fade_fast"])))
        self.assertEqual((rainbow["effect"], rainbow["effect_speed"]), ("rainbow_fade", 100))
        self.assertIsNone(protocol.parse_status(bytes.fromhex(fixtures["not_a_status"])))
        strings = json.loads((FOLDER / "strings.hu.json").read_text(encoding="utf-8"))
        self.assertEqual(set(strings["effects"]), set(protocol.EFFECTS) | set(protocol.dream_effects()))

    def test_the_mock_can_be_slow_or_flaky_like_a_real_strip(self):
        link = MockTrionesConnection("x", MockStrip(), fail_every=2)
        self.assertIsNotNone(link.status())
        with self.assertRaises(DriverError) as raised:
            link.status()
        self.assertEqual(raised.exception.code, "timeout")


if __name__ == "__main__":
    unittest.main()
