"""The Shelly driver against simulated Gen2+ devices speaking the real JSON-RPC over HTTP: a Plus 2PM (relays and,
in the cover profile, a cover), a dimmer, an RGBW, a Pro 3EM, an H&T, an i4."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core.address import Address  # noqa: E402
from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.shelly import protocol  # noqa: E402
from drivers.shelly.driver import ShellyDriver  # noqa: E402
from drivers.shelly.mock import MockShelly, MockShellyDevice  # noqa: E402

FOLDER = ROOT / "drivers" / "shelly"


class ShellyDriverTest(unittest.TestCase):
    def setUp(self):
        self.shelly = MockShelly()
        self.driver = ShellyDriver()
        self.device = {"id": "d-2pm", "ip": self.shelly.address, "app": "Plus2PM",
                       "channel_names": {"1": "Kitchen lamp", "2": "Cooker hood"}}

    def tearDown(self):
        self.shelly.close()

    def test_a_2pm_is_two_channels_each_with_a_switch_and_a_meter(self):
        model = self.driver.read_state(self.device)
        self.assertEqual((model.model, model.online, len(model.channels)), ("Shelly Plus 2PM", True, 3))
        first, second, own = model.channels
        self.assertEqual((first.name, first.label, second.name, own.index, own.name), ("Kitchen lamp", "switch:0", "Cooker hood", 99, "Device"))
        self.assertEqual([item.type for item in first.capabilities if item.category == "main"], ["switch", "power_meter"])
        self.assertEqual(first.capabilities[0].state, {"on": True})
        meter = first.capabilities[1].state
        self.assertEqual({key: meter[key] for key in ("power", "voltage", "current", "energy")},
                         {"power": 42.7, "voltage": 230.4, "current": 0.21, "energy": 1.532})
        self.assertEqual(second.capabilities[0].state, {"on": False})
        diagnostics = {item.type: item.state for item in first.capabilities if item.category == "diagnostic"}
        self.assertEqual(diagnostics["sensor:temperature"], {"value": 41.2}, "the relay's own temperature")
        self.assertEqual([item.type for item in own.capabilities], ["sensor:signal", "sensor:uptime", "binary", "text", "button", "button", "text", "button"])
        for channel in model.channels:
            for item in channel.capabilities:
                default_catalog().check_instance(item)

    def test_each_channel_switches_its_own_relay(self):
        self.driver.execute(self.device, Address("d-2pm", 2, "switch"), {"set": {"on": True}})
        self.assertEqual(self.shelly.calls[-1], ("Switch.Set", {"id": 1, "on": True}))
        self.driver.execute(self.device, Address("d-2pm", 1, "switch"), {"set": {"on": False}})
        state = self.driver.read_state(self.device)
        self.assertEqual([channel.capabilities[0].state["on"] for channel in state.channels[:2]], [False, True])
        self.assertEqual(state.channels[0].capabilities[1].state["power"], 0.0)

    def test_wrong_commands_are_refused(self):
        for address, command in ((Address("d-2pm", 3, "switch"), {"set": {"on": True}}),
                                 (Address("d-2pm", 1, "power_meter"), {"set": {"power": 1}}),
                                 (Address("d-2pm", 1, "switch"), {"set": {"on": "yes"}}),
                                 (Address("d-2pm", 1, "switch"), {"action": "press", "args": {}})):
            with self.assertRaises(DriverError, msg=str(address)):
                self.driver.execute(self.device, address, command)
        # A Gen2+ device without a model of its own works too: its components make the channels.
        self.assertEqual(self.driver.read_state(dict(self.device, app="Plus99Unknown")).model, "Shelly (Gen2+)")

    def test_offline_and_password_protected(self):
        offline = self.driver.read_state(dict(self.device, id="d-off", ip="127.0.0.1:1"))
        self.assertEqual((offline.online, offline.problem), (False, "unreachable"))
        locked = MockShelly(password=True)
        try:
            model = self.driver.read_state(dict(self.device, id="d-locked", ip=locked.address))
            self.assertEqual(model.problem, "auth_failed")
            self.assertEqual(self.driver.pair_step("confirm_device", {"ip": locked.address}).code, "auth_failed")
        finally:
            locked.close()

    def test_pairing_asks_the_device_then_names_the_channels(self):
        first = self.driver.pair_step("confirm_device", {"ip": self.shelly.address})
        self.assertEqual((first.kind, first.step, first.data["channels"], first.data["model"]),
                         ("next", "choose_channels", [1, 2], "Shelly Plus 2PM"))
        done = self.driver.pair_step("choose_channels", dict(first.data, channel_names={"1": "Lamp"}))
        self.assertEqual((done.kind, done.data["app"], done.data["channel_names"]), ("done", "Plus2PM", {"1": "Lamp"}))
        self.shelly.device_info["gen"] = 1
        self.assertEqual(self.driver.pair_step("confirm_device", {"ip": self.shelly.address}).code, "unsupported",
                         "a Gen1 device speaks another protocol")

    def test_discovery_reads_the_mdns_answers(self):
        records = [("192.168.0.80", protocol.SERVICE, "PTR", "shellyplus2pm-a8032ab1c2d3." + protocol.SERVICE),
                   ("192.168.0.80", "shellyplus2pm-a8032ab1c2d3." + protocol.SERVICE, "TXT", {"gen": "2", "app": "Plus2PM", "ver": "1.3.3"})]
        found = self.driver.discover({"mdns": {"ip": "192.168.0.80", "records": records}})
        self.assertEqual((found["address"], found["ip"], found["model"]), ("shellyplus2pm-a8032ab1c2d3", "192.168.0.80", "Shelly Plus 2PM"))
        self.assertIsNone(self.driver.discover({"mdns": {"ip": "1.2.3.4", "records": [("1.2.3.4", protocol.SERVICE, "PTR", "printer." + protocol.SERVICE)]}}))

    def test_urls_and_diagnostics(self):
        self.assertEqual(protocol.rpc_url("10.0.0.5", "Switch.Set", {"id": 0, "on": True}), "http://10.0.0.5/rpc/Switch.Set?id=0&on=true")
        self.driver.read_state(self.device)
        report = self.driver.diagnostics(self.device)
        self.assertEqual((report["available"], report["components"]), (True, ["switch:0", "switch:1"]))
        self.assertEqual(protocol.result_of({"id": 1, "result": {"was_on": True}}), {"was_on": True})
        with self.assertRaises(DriverError) as bad:
            protocol.result_of({"id": 1, "error": {"code": -105, "message": "Argument 'id', value 7 not found!"}}, "Switch.Set")
        self.assertEqual(bad.exception.code, "invalid_value")
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["quality"], "draft")  # until it has run on a real device



class ShellyFamiliesTest(unittest.TestCase):
    """Every family through the driver and the real HTTP link: its channels, its commands, the device's own buttons."""

    def run_device(self, kind, names=None):
        mock = MockShelly(device=MockShellyDevice(kind=kind))
        self.addCleanup(mock.close)
        device = {"id": "d-" + kind.lower(), "ip": mock.address, "app": mock.device_info["app"], "channel_names": names or {}}
        return mock, ShellyDriver(), device

    def main(self, model):
        return {channel.index: {item.type: item.state for item in channel.capabilities if item.category == "main"}
                for channel in model.channels}

    def check(self, model):
        for channel in model.channels:
            for item in channel.capabilities:
                default_catalog().check_instance(item)
                for name, value in item.state.items():
                    default_catalog().check_value(item, name, value)

    def test_a_cover_opens_closes_stops_and_goes_to_a_position_and_its_slats(self):
        mock, driver, device = self.run_device("S2PMG3-cover")
        model = driver.read_state(device)
        self.check(model)
        self.assertEqual(model.channels[0].name, "Reluxa")
        self.assertEqual(self.main(model)[1]["cover"], {"position": 100, "state": "open", "tilt": 50})
        cover = Address(device["id"], 1, "cover")
        driver.execute(device, cover, {"action": "close", "args": {}})
        self.assertEqual(mock.calls[-1], ("Cover.Close", {"id": 0}))
        driver.execute(device, cover, {"set": {"position": 40}})
        driver.execute(device, cover, {"set": {"tilt": 20}})
        commands = [call for call in mock.calls if not call[0].startswith("Shelly.Get")]
        self.assertEqual(commands[-2:], [("Cover.GoToPosition", {"id": 0, "pos": 40}), ("Cover.GoToPosition", {"id": 0, "slat_pos": 20})])
        driver.execute(device, cover, {"action": "stop", "args": {}})
        self.assertEqual(self.main(driver.read_state(device))[1]["cover"], {"position": 40, "state": "stopped", "tilt": 20})
        # A 2PM without slats: no tilt, and its slats cannot be set.
        mock2, driver2, device2 = self.run_device("Plus2PM-cover")
        self.assertIsNone(self.main(driver2.read_state(device2))[1]["cover"]["tilt"])
        with self.assertRaises(DriverError):
            driver2.execute(device2, Address(device2["id"], 1, "cover"), {"set": {"tilt": 10}})

    def test_a_dimmer_and_an_rgbw(self):
        mock, driver, device = self.run_device("PlusDimmer")
        model = driver.read_state(device)
        self.check(model)
        self.assertEqual(self.main(model)[1]["light"], {"on": True, "brightness": 60, "color_mode": "brightness"})
        self.assertEqual([channel.index for channel in model.channels], [1, 2, 3, 99], "its two push buttons: event channels")
        self.assertEqual(self.main(model)[2], {"event": {"event": None, "count": 0, "at": None}})
        driver.execute(device, Address(device["id"], 1, "light"), {"set": {"brightness": 25}})
        self.assertEqual(mock.calls[-1], ("Light.Set", {"id": 0, "brightness": 25}))
        mock, driver, device = self.run_device("PlusRGBWPM")
        light = self.main(driver.read_state(device))[1]["light"]
        self.assertEqual((light["color"], light["white"], light["color_mode"]), ("#ff7800", 25, "rgbw"))
        driver.execute(device, Address(device["id"], 1, "light"), {"set": {"color": "#00ff80", "white": 100}})
        self.assertEqual(mock.calls[-1], ("RGBW.Set", {"id": 0, "rgb": [0, 255, 128], "white": 255}))

    def test_a_pro_3em_by_phase_and_in_total(self):
        mock, driver, device = self.run_device("Pro3EM")
        model = driver.read_state(device)
        self.check(model)
        self.assertEqual([channel.name for channel in model.channels], ["Phase A", "Phase B", "Phase C", "Total", None, "Device"])
        phase_c = self.main(model)[3]["power_meter"]
        self.assertEqual((phase_c["power"], phase_c["power_factor"], phase_c["frequency"], phase_c["energy"], phase_c["returned_energy"]),
                         (1210.0, 0.97, 50.0, 300.5, 1.52))
        total = self.main(model)[4]["power_meter"]
        self.assertEqual((total["power"], total["energy"], total["returned_energy"]), (1770.7, 460.857, 1.52))

    def test_sensors_inputs_and_the_devices_own_buttons(self):
        mock, driver, device = self.run_device("PlusHT")
        model = driver.read_state(device)
        self.check(model)
        self.assertEqual([state for channel in model.channels[:3] for state in self.main(model)[channel.index].values()],
                         [{"value": 22.4}, {"value": 48.1}, {"value": 83}])
        mock, driver, device = self.run_device("PlusI4")
        model = driver.read_state(device)
        self.assertEqual([(channel.name, self.main(model)[channel.index]) for channel in model.channels[:2]],
                         [("Door", {"binary": {"value": True}}), ("Input 2", {"binary": {"value": False}})])
        own = model.channels[-1]
        self.assertEqual(own.capabilities[3].state, {"value": "1.6.0"}, "a new firmware is offered")
        driver.execute(device, Address(device["id"], 99, "button", 1), {"action": "press", "args": {}})
        driver.execute(device, Address(device["id"], 99, "button", 2), {"action": "press", "args": {}})
        self.assertEqual((mock.device.reboots, mock.device.updates), (1, 1))
        with self.assertRaises(DriverError):
            driver.execute(device, Address(device["id"], 1, "binary"), {"set": {"value": False}})



class ShellyPasswordAndPushTest(unittest.TestCase):
    """A password-protected device (digest, SHA-256) and the WebSocket push: changes and button presses."""

    def setUp(self):
        self.mock = MockShelly(device=MockShellyDevice(kind="PlusI4", password="titok"))
        self.addCleanup(self.mock.close)
        self.driver = ShellyDriver()
        self.device = {"id": "d-i4", "ip": self.mock.address, "app": "PlusI4", "key": "titok"}

    def test_pairing_asks_for_the_password_and_keeps_it(self):
        self.assertEqual(self.driver.pair_step("confirm_device", {"ip": self.mock.address}).code, "auth_failed")
        self.assertEqual(self.driver.pair_step("confirm_device", {"ip": self.mock.address, "key": "rossz"}).code, "auth_failed")
        first = self.driver.pair_step("confirm_device", {"ip": self.mock.address, "key": "titok"})
        self.assertEqual((first.kind, first.data["key"]), ("next", "titok"))
        done = self.driver.pair_step("choose_channels", dict(first.data, channel_names={}))
        self.assertEqual(done.data["key"], "titok", "kept as the record's key")

    def test_every_call_is_signed_and_the_password_never_shows(self):
        model = self.driver.read_state(self.device)
        self.assertTrue(model.online)
        self.driver.execute(self.device, Address("d-i4", 99, "button", 1), {"action": "press", "args": {}})
        self.assertEqual(self.mock.device.reboots, 1)
        wrong = self.driver.read_state(dict(self.device, id="d-wrong", key="rossz"))
        self.assertEqual((wrong.online, wrong.problem), (False, "auth_failed"))
        report = self.driver.diagnostics(self.device)
        self.assertTrue(report["password"])
        self.assertNotIn("titok", json.dumps(report))
        self.assertEqual(protocol.challenge_from('Digest qop="auth", realm="shellyplusi4-c4d8d5445566", nonce="17", algorithm=SHA-256'),
                         {"realm": "shellyplusi4-c4d8d5445566", "nonce": 17, "algorithm": "SHA-256"})

    def test_pushed_changes_and_button_presses(self):
        import time
        heard = []
        self.driver.on_update = heard.append
        address = self.mock.start_push()
        from drivers.shelly.connection import ShellyConnection

        def link_for(ip):  # the real link, its WebSocket on the mock's own port
            link = ShellyConnection(ip)
            link.push_address = address
            return link
        self.driver = ShellyDriver(connection_factory=link_for)
        self.driver.on_update = heard.append
        link = self.driver.setup(self.device)
        deadline = time.time() + 5
        while not link.pushing and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(link.pushing, "the push link is up (signed: the device has a password)")
        self.mock.notify("NotifyStatus", {"ts": 1.0, "input:0": {"id": 0, "state": False}})
        self.mock.notify("NotifyEvent", {"ts": 2.0, "events": [{"component": "input:2", "id": 2, "event": "long_push", "ts": 2.0},
                                                               {"component": "sys", "event": "config_changed", "ts": 2.0}]})
        while len(heard) < 2 and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(heard, ["d-i4", "d-i4"], "every push makes the controller read it at once")
        button = next(channel for channel in self.driver.read_state(self.device).channels if channel.name == "Input 3")
        self.assertEqual(button.capabilities[0].state, {"event": "long_push", "count": 1, "at": 2.0})
        # The mock link (simulated devices) has the same presses.
        device = MockShellyDevice(kind="PlusI4")
        from drivers.shelly.mock import MockShellyConnection
        simulated = ShellyDriver(connection_factory=lambda ip: MockShellyConnection(ip, device))
        simulated.read_state({"id": "d-sim", "ip": "x", "app": "PlusI4"})
        device.press(3, "single_push")
        pressed = next(channel for channel in simulated.read_state({"id": "d-sim", "ip": "x", "app": "PlusI4"}).channels
                       if channel.name == "Input 4")
        self.assertEqual(pressed.capabilities[0].state["count"], 1)


class ShellySettingsScriptsVirtualTest(unittest.TestCase):
    """Stage 3: the settings (after a power cut, the input lock, a plug's LED ring and button), the scripts, the
    virtual components and the circuit breaker, through the real HTTP link to the mock."""

    def driver_for(self, kind):
        self.shelly = MockShelly(kind=kind)
        self.addCleanup(self.shelly.close)
        self.device = {"id": "d-" + kind.lower(), "ip": self.shelly.address, "app": kind}
        return ShellyDriver()

    def items(self, driver, channel):
        state = driver.read_state(self.device)
        for item in next(c for c in state.channels if c.index == channel).capabilities:
            default_catalog().check_instance(item)
        return {(item.type, item.instance): item for item in next(c for c in state.channels if c.index == channel).capabilities}

    def test_a_relay_has_its_power_cut_state_and_input_lock(self):
        driver = self.driver_for("Plus2PM")
        found = self.items(driver, 1)
        self.assertEqual(found[("enum", 1)].state["value"], "restore_last")
        self.assertEqual((found[("enum", 1)].category, found[("binary", 1)].category), ("config", "config"))
        driver.execute(self.device, Address(self.device["id"], 1, "enum", 1), {"set": {"value": "off"}})
        driver.execute(self.device, Address(self.device["id"], 1, "binary", 1), {"set": {"value": True}})
        self.assertEqual((self.shelly.device.config["switch:0"]["initial_state"], self.shelly.device.config["switch:0"]["in_locked"]),
                         ("off", True))
        found = self.items(driver, 1)
        self.assertEqual((found[("enum", 1)].state["value"], found[("binary", 1)].state["value"]), ("off", True),
                         "the changed settings are read again at once")
        with self.assertRaises(DriverError):
            driver.execute(self.device, Address(self.device["id"], 1, "enum", 1), {"set": {"value": "toggle"}})

    def test_virtual_components_and_scripts(self):
        driver = self.driver_for("Pro1PM")
        virtual = self.items(driver, 2)
        self.assertEqual(virtual[("binary", 1)].options["label"], "Guest mode")
        self.assertEqual(virtual[("binary", 2)].options["access"], ["read"], "a label view only shows")
        self.assertEqual((virtual[("number", 1)].options["min"], virtual[("number", 1)].options["max"],
                          virtual[("number", 1)].options["unit"]), (15, 30, "°C"))
        self.assertNotIn("min", virtual[("number", 2)].options, "a field view is typed in, not a slider")
        self.assertEqual(virtual[("enum", 1)].options["values"], ["eco", "comfort", "option_3"])
        address = lambda kind, instance=1, channel=2: Address(self.device["id"], channel, kind, instance)
        driver.execute(self.device, address("binary"), {"set": {"value": True}})
        driver.execute(self.device, address("number"), {"set": {"value": 25.5}})
        driver.execute(self.device, address("text"), {"set": {"value": "Hello"}})
        driver.execute(self.device, address("enum"), {"set": {"value": "option_3"}})
        driver.execute(self.device, address("button"), {"action": "press"})
        status = self.shelly.device.status
        self.assertEqual((status["boolean:200"]["value"], status["number:200"]["value"], status["text:200"]["value"],
                          status["enum:200"]["value"]), (True, 25.5, "Hello", "Café"))
        self.assertEqual(self.shelly.device.triggered, [(200, "single_push")])
        with self.assertRaises(DriverError):
            driver.execute(self.device, address("binary", 2), {"set": {"value": False}})
        with self.assertRaises(DriverError):
            driver.execute(self.device, address("number"), {"set": {"value": 40}})
        scripts = self.items(driver, 3)
        self.assertEqual([scripts[("binary", n)].options["label"] for n in (1, 2)], ["Running: Night switch-off", "Running: Ventilating"])
        driver.execute(self.device, address("binary", 2, channel=3), {"set": {"value": True}})
        driver.execute(self.device, address("binary", 1, channel=3), {"set": {"value": False}})
        self.assertEqual((status["script:1"]["running"], status["script:2"]["running"]), (False, True))

    def test_a_plug_has_its_led_ring_and_button_lock(self):
        driver = self.driver_for("PlusPlugS")
        own = self.items(driver, protocol.DEVICE_CHANNEL)
        self.assertEqual(own[("enum", 1)].state["value"], "power")
        driver.execute(self.device, Address(self.device["id"], protocol.DEVICE_CHANNEL, "enum", 1), {"set": {"value": "off"}})
        driver.execute(self.device, Address(self.device["id"], protocol.DEVICE_CHANNEL, "binary", 2), {"set": {"value": True}})
        driver.execute(self.device, Address(self.device["id"], protocol.DEVICE_CHANNEL, "binary", 3), {"set": {"value": True}})
        ui = self.shelly.device.config["plugs_ui"]
        self.assertEqual((ui["leds"]["mode"], ui["leds"]["night_mode"]["enable"], ui["controls"]["switch:0"]["in_mode"]),
                         ("off", True, "detached"))
        self.assertEqual(ui["leds"]["night_mode"]["brightness"], 10, "a partial setting keeps the rest")

    def test_a_relay_tells_its_times_and_who_switched_it(self):
        driver = self.driver_for("PowerStrip")
        relay = self.items(driver, 4)
        self.assertEqual((relay[("number", 2)].state["value"], relay[("number", 2)].options["unit"]), (374400, "s"))
        self.assertEqual((relay[("number", 3)].state["value"], relay[("number", 3)].options["unit"]), (21600, "s"))
        self.assertEqual(relay[("text", 2)].state["value"], "power_on")
        driver.execute(self.device, Address(self.device["id"], 4, "switch"), {"set": {"on": False}})
        self.assertEqual(self.items(driver, 4)[("text", 2)].state["value"], "remote_command")
        self.shelly.device.status["switch:3"].update(source="Some New-Thing", errors=["overvoltage"])
        relay = self.items(driver, 4)
        self.assertEqual((relay[("text", 2)].state["value"], relay[("text", 1)].state["value"]), ("some_new_thing", "overvoltage"))

    def test_a_power_strip_locks_each_button(self):
        driver = self.driver_for("PowerStrip")
        own = self.items(driver, protocol.DEVICE_CHANNEL)
        self.assertEqual([own[("binary", 3 + n)].options["label"] for n in range(4)], ["Button %d locked" % n for n in range(1, 5)])
        driver.execute(self.device, Address(self.device["id"], protocol.DEVICE_CHANNEL, "binary", 5), {"set": {"value": True}})
        driver.execute(self.device, Address(self.device["id"], protocol.DEVICE_CHANNEL, "enum", 1), {"set": {"value": "off"}})
        ui = self.shelly.device.config["powerstrip_ui"]
        self.assertEqual([ui["controls"]["switch:%d" % n]["in_mode"] for n in range(4)], ["momentary", "momentary", "detached", "momentary"])
        self.assertEqual(ui["leds"]["mode"], "off")

    def test_a_led_strip_has_its_own_effects(self):
        driver = self.driver_for("LedStrip")
        status = self.shelly.device.status["ledstrip:0"]
        send = lambda kind, command, instance=1: driver.execute(self.device, Address(self.device["id"], 1, kind, instance), command)
        light = self.items(driver, 1)[("light", 1)]
        self.assertEqual(light.options["effects"], ["blink", "fade", "rainbow", "colorwipe", "aurora"], "every page of the list, without solid")
        self.assertEqual((light.state["on"], light.state["color"], light.state["effect"]), (True, "#ffa040", None))
        self.assertIsNone(light.state["background_color"])
        send("light", {"set": {"effect": "aurora"}})
        self.assertEqual(status["effect"], "aurora")
        found = self.items(driver, 1)
        self.assertEqual((found[("light", 1)].state["effect"], found[("light", 1)].state["color"]), ("aurora", None), "aurora takes no colour")
        send("enum", {"set": {"value": "ocean"}})
        send("number", {"set": {"value": 80}}, 5)
        send("light", {"set": {"background_color": "#000080"}})
        send("light", {"set": {"effect_speed": 30}})
        self.assertEqual((status["palette"], status["intensity"], status["bg_rgb"], status["speed"]), ("ocean", 80, [0, 0, 128], 30))
        with self.assertRaises(DriverError):
            send("binary", {"set": {"value": True}})  # aurora has no direction
        send("light", {"set": {"color": "#ff0000"}})
        self.assertEqual((status["effect"], status["rgb"]), ("solid", [255, 0, 0]), "a colour stops an animation that takes none")
        send("button", {"action": "press"})
        self.assertEqual(status["effect"], "blink")
        send("light", {"set": {"color": "#00ff00"}})
        self.assertEqual((status["effect"], status["rgb"]), ("blink", [0, 255, 0]), "blink keeps going in the new colour")
        send("light", {"set": {"effect": None}})
        self.assertEqual(status["effect"], "solid")
        send("light", {"set": {"on": False}})
        self.assertFalse(self.items(driver, 1)[("light", 1)].state["on"])

    def test_a_led_strip_without_its_lists_is_still_a_light(self):
        driver = self.driver_for("LedStrip")
        self.shelly.device.effects, self.shelly.device.palettes = [], []
        light = self.items(driver, 1)[("light", 1)]
        self.assertEqual((light.options["effects"], light.state["color"]), ([], "#ffa040"))

    def test_an_rgbcct_bulb_is_white_or_coloured(self):
        driver = self.driver_for("RGBCCTBulbG3")
        light = self.items(driver, 1)[("light", 1)]
        self.assertEqual((light.state["color_mode"], light.state["color_temp"], light.state["color"]), ("color_temp", 3000, None))
        address = Address(self.device["id"], 1, "light")
        driver.execute(self.device, address, {"set": {"color": "#00ff00"}})
        self.assertEqual(self.shelly.calls[-1], ("RGBCCT.Set", {"id": 0, "rgb": [0, 255, 0], "mode": "rgb"}))
        self.assertEqual(self.items(driver, 1)[("light", 1)].state["color"], "#00ff00")
        driver.execute(self.device, address, {"set": {"color_temp": 9000}})
        self.assertEqual(self.shelly.calls[-1], ("RGBCCT.Set", {"id": 0, "mode": "cct", "ct": 6500}), "within what the bulb can do")

    def test_a_uni_scales_its_inputs(self):
        driver = self.driver_for("PlusUni")
        state = driver.read_state(self.device)
        named = {channel.label: {(item.type, item.instance): item for item in channel.capabilities} for channel in state.channels}
        reading = lambda label, instance: (named[label][("number", instance)].state["value"], named[label][("number", instance)].options.get("unit"))
        self.assertEqual(reading("input:1", 1), (420.0, "l"))
        self.assertEqual([reading("input:2", n) for n in (1, 2, 3, 4)], [(18230, None), (0.4, "Hz"), (18.23, "m³"), (24.0, "l/min")])
        self.assertEqual(reading("voltmeter:100", 1), (1.91, "bar"))
        self.shelly.device.simulate("pulses:2")
        self.assertEqual(self.shelly.device.status["input:2"]["counts"]["total"], 18240)

    def test_meters_tell_the_neutral_current_and_the_energy(self):
        driver = self.driver_for("Pro3EM")
        total = next(channel for channel in driver.read_state(self.device).channels
                     if any(item.options.get("label") == "Neutral current" for item in channel.capabilities))
        self.assertEqual(next(item.state["value"] for item in total.capabilities if item.type == "number"), 1.4)
        driver = self.driver_for("ProEM")
        meters = [item.state for channel in driver.read_state(self.device).channels for item in channel.capabilities if item.type == "power_meter"]
        self.assertEqual([(m["power"], m["energy"], m["returned_energy"]) for m in meters], [(705.0, 2512.34, 0.0), (-1390.0, 1.2, 845.12)])

    def test_a_flood_sensor_tells_its_cable_and_its_power(self):
        driver = self.driver_for("FloodG4")
        self.shelly.device.status["sys"].pop("wakeup_period")  # kept awake here: read at once, not by its last report
        flood = self.items(driver, 1)
        self.assertEqual((flood[("sensor:leak", 1)].state["value"], flood[("binary", 1)].state["value"], flood[("binary", 2)].state["value"]),
                         (False, False, False))
        self.shelly.device.simulate("water:0")
        self.shelly.device.simulate("cable:0")
        flood = self.items(driver, 1)
        self.assertEqual((flood[("sensor:leak", 1)].state["value"], flood[("binary", 1)].state["value"]), (True, True))
        labels = [item.options.get("label") for channel in driver.read_state(self.device).channels for item in channel.capabilities]
        self.assertIn("External power", labels)

    def test_a_presence_sensor_has_its_zones(self):
        driver = self.driver_for("PresenceG4")
        zones = {channel.label: channel for channel in driver.read_state(self.device).channels}
        self.assertEqual((zones["presencezone:200"].name, zones["presencezone:201"].name), ("Room", "Zone 2"))
        value = lambda label: [item.state["value"] for item in zones[label].capabilities]
        self.assertEqual((value("presencezone:200"), value("presencezone:201"), value("illuminance:0")), ([True, 1], [False, 0], ["twilight"]))
        self.shelly.device.simulate("enter:201")
        self.shelly.device.simulate("leave:200")
        self.shelly.device.simulate("light_level:0")
        zones = {channel.label: channel for channel in driver.read_state(self.device).channels}
        self.assertEqual((value("presencezone:200"), value("presencezone:201"), value("illuminance:0")), ([False, 0], [True, 1], ["bright"]))

    def test_older_presence_firmware_and_a_plain_occupancy_sensor(self):
        channels = protocol.channels_from({"presence": {"num_objects": 2}, "occupancy:0": {"id": 0, "value": False}}, {})
        found = {label: [state["value"] for _spec, state, _mapping in items if "value" in state] for _index, label, _name, items in channels}
        self.assertEqual((found["presence"], found["occupancy:0"]), ([True, 2], [False]))

    def send(self, driver, channel, kind, command, instance=1):
        driver.execute(self.device, Address(self.device["id"], channel, kind, instance), command)

    def test_the_firmware_extras(self):
        driver = self.driver_for("Fan")
        own = self.items(driver, protocol.DEVICE_CHANNEL)
        self.assertEqual((own[("text", 2)].state["value"], own[("button", 3)].state["available"]), ("1.8.0-beta1", True))
        self.assertEqual((own[("text", 3)].state["value"], own[("binary", 20)].state["value"], own[("number", 1)].state["value"]),
                         ("02:00:00:00:00:01", False, 636))
        self.send(driver, protocol.DEVICE_CHANNEL, "button", {"action": "press"}, 3)
        self.assertEqual(self.shelly.calls[-1], ("Shelly.Update", {"stage": "beta"}))
        driver = self.driver_for("Pro1PM")
        own = self.items(driver, protocol.DEVICE_CHANNEL)
        self.assertEqual((own[("text", 4)].state["value"], own[("text", 5)].state["value"], own[("button", 3)].state["available"]), ("1.0.3", "1.1.0", False))
        self.send(driver, protocol.DEVICE_CHANNEL, "button", {"action": "press"}, 4)
        self.assertEqual(self.shelly.calls[-1][0], "AddOn.Update")

    def test_a_blu_trv_is_updated_and_told_the_room_temperature(self):
        driver = self.driver_for("BluGwG3")
        channel = next(c for c in driver.read_state(self.device).channels if (c.label or "").startswith("blutrv:"))
        number = int(channel.label[7:])
        self.assertEqual(self.items(driver, channel.index)[("text", 2)].state["value"], "1.2.4")
        self.send(driver, channel.index, "button", {"action": "press"}, 2)
        self.assertEqual(self.shelly.calls[-1], ("BluTrv.UpdateFirmware", {"id": number}))
        self.send(driver, channel.index, "number", {"set": {"value": 20.5}})
        self.assertEqual(self.shelly.calls[-1], ("BluTRV.Call", {"id": number, "method": "Trv.SetExternalTemperature", "params": {"id": 0, "t_C": 20.5}}))
        self.assertNotIn(("number", 2), self.items(driver, channel.index), "it regulates itself")
        driver = self.driver_for("BluGwG3")
        self.shelly.device.config[channel.label] = {"id": number, "enable": False}
        self.assertEqual(self.items(driver, channel.index)[("number", 2)].state["value"], 40)
        self.send(driver, channel.index, "number", {"set": {"value": 65}}, 2)
        self.assertEqual(self.shelly.device.status[channel.label]["pos"], 65)

    def test_a_thermostat_of_virtual_components_is_one_thing(self):
        driver = self.driver_for("ST802")
        found = self.items(driver, 1)
        climate = found[("climate", 1)]
        self.assertEqual((climate.options["modes"], climate.options["fan_modes"]), (["off", "cool", "dry", "heat", "fan_only"], ["auto", "low", "medium", "high"]))
        self.assertEqual((climate.state["mode"], climate.state["target_temperature"], climate.state["current_temperature"]), ("heat", 22, 21.4))
        self.assertEqual((found[("sensor:humidity", 1)].state["value"], found[("number", 1)].options["label"], found[("binary", 1)].options["label"]),
                         (52, "Target humidity", "Frost protection"))
        self.assertNotIn("virtual", [c.label for c in driver.read_state(self.device).channels], "nothing is shown twice")
        status = self.shelly.device.status
        self.send(driver, 1, "climate", {"set": {"mode": "off"}})
        self.assertFalse(status["boolean:201"]["value"])
        self.assertEqual(self.items(driver, 1)[("climate", 1)].state["mode"], "off")
        self.send(driver, 1, "climate", {"set": {"mode": "fan_only"}})
        self.assertEqual((status["boolean:201"]["value"], status["enum:201"]["value"]), (True, "ventilation"))
        self.send(driver, 1, "climate", {"set": {"target_temperature": 23.5}})
        self.send(driver, 1, "climate", {"set": {"fan_mode": "high"}})
        self.send(driver, 1, "number", {"set": {"value": 60}})
        self.assertEqual((status["number:203"]["value"], status["enum:200"]["value"], status["number:202"]["value"]), (23.5, "high", 60))
        driver = self.driver_for("ST1820")
        found = self.items(driver, 1)
        self.assertEqual((found[("climate", 1)].options["modes"], found[("climate", 1)].options["min"]), (["off", "heat"], 15))
        self.send(driver, 1, "binary", {"set": {"value": True}}, 2)
        self.assertTrue(self.shelly.device.status["boolean:201"]["value"], "the child lock")

    def test_a_car_charger(self):
        driver = self.driver_for("EVCharger")
        self.shelly.device.status["object:200"]["value"].update(total_power=11.04, phase_a={"voltage": 231, "current": 16, "power": 3.68})
        found = self.items(driver, 1)
        self.assertEqual((found[("enum", 1)].state["value"], found[("number", 2)].options["unit"]), ("charger_free", "kWh"))
        self.assertEqual(self.items(driver, 2)[("power_meter", 1)].state["power"], 3680, "kW on the device")
        total = self.items(driver, 5)[("power_meter", 1)].state
        self.assertEqual((total["power"], total["energy"]), (11040, 412.5))
        self.send(driver, 1, "binary", {"set": {"value": True}})
        self.send(driver, 1, "number", {"set": {"value": 10}})
        self.assertEqual((self.shelly.device.status["boolean:200"]["value"], self.shelly.device.status["number:200"]["value"]), (True, 10))
        with self.assertRaises(DriverError):
            self.send(driver, 1, "number", {"set": {"value": 40}})
        self.shelly.device.simulate("car:0")
        self.assertEqual(self.items(driver, 1)[("enum", 1)].state["value"], "charger_insert")

    def test_water_and_irrigation(self):
        driver = self.driver_for("WaterValve")
        self.assertEqual(self.items(driver, 1)[("number", 1)].state["value"], 128.4)
        found = self.items(driver, 2)
        self.assertEqual([(found[("number", n)].options["label"], found[("number", n)].options["unit"]) for n in (1, 2, 3)],
                         [("Water flow", "m³/min"), ("Water pressure", "kPa"), ("Water temperature", "°C")])
        driver = self.driver_for("FK06X")
        found = self.items(driver, 1)
        self.assertEqual((found[("binary", 6)].options["label"], found[("number", 2)].options["unit"], found[("enum", 1)].options["titles"]),
                         ("Irrigation zone 6", "mm", {"none": "None", "seq_0": "All"}))
        self.send(driver, 1, "enum", {"set": {"value": "seq_0"}})
        self.assertEqual(self.shelly.device.status["enum:200"]["value"], "seq_0")

    def test_a_fan(self):
        driver = self.driver_for("Fan")
        part = self.shelly.device.status["fan:0"]
        found = self.items(driver, 1)
        self.assertEqual((found[("enum", 1)].state["value"], found[("enum", 2)].state["value"], found[("enum", 3)].state["value"]), ("auto", "dark", "medium"))
        self.send(driver, 1, "binary", {"set": {"value": True}})
        self.assertTrue(self.items(driver, 1)[("binary", 1)].state["value"])
        self.send(driver, 1, "number", {"set": {"value": 70}})
        self.assertEqual((part["mode"], part["speed"], part["on"]), ("manual", 70, True))
        with self.assertRaises(DriverError):
            self.send(driver, 1, "binary", {"set": {"value": True}})  # a boost is for the automatic mode
        self.send(driver, 1, "number", {"set": {"value": 0}})
        self.assertEqual((part["on"], part["speed"]), (False, 70))
        self.send(driver, 1, "switch", {"set": {"on": True}})
        self.send(driver, 1, "enum", {"set": {"value": "auto"}})
        self.assertEqual((part["mode"], part["on"]), ("auto", True))

    def test_a_scent_diffuser(self):
        driver = self.driver_for("Cury")
        slots = self.shelly.device.status["cury:0"]["slots"]
        self.send(driver, 1, "switch", {"set": {"on": True}})
        self.send(driver, 2, "number", {"set": {"value": 20}})
        self.send(driver, 2, "binary", {"set": {"value": True}})
        self.assertEqual((slots["left"]["on"], slots["right"]["intensity"], bool(slots["right"]["boost"]), slots["left"]["boost"]), (True, 20, True, None))
        self.send(driver, 3, "enum", {"set": {"value": "none"}})
        self.send(driver, 3, "binary", {"set": {"value": True}})
        self.assertEqual((self.shelly.device.status["cury:0"]["mode"], self.shelly.device.status["cury:0"]["away_mode"]), (None, True))
        self.assertEqual(self.items(driver, 3)[("enum", 1)].state["value"], "none")
        self.shelly.device.simulate("vial:0")
        left = self.items(driver, 1)
        self.assertEqual((left[("number", 1)].state["value"], left[("number", 2)].state["value"], left[("text", 1)].state["value"]), (None, None, None))
        self.shelly.device.status["cury:0"]["errors"] = ["orientation_tilt"]
        self.assertTrue(self.items(driver, 3)[("binary", 2)].state["value"])

    def test_infrared_codes_are_sent_and_heard(self):
        driver = self.driver_for("IR")
        found = self.items(driver, 1)
        self.assertEqual((found[("button", 2)].options["label"], found[("button", 1)].state["available"]), ("TV on / off", False))
        self.send(driver, 1, "button", {"action": "press"}, 3)
        self.assertEqual(self.shelly.device.emitted, [1])
        with self.assertRaises(DriverError):
            self.send(driver, 1, "button", {"action": "press"})  # nothing heard yet
        heard = protocol.events_from({"events": [{"component": "ir", "event": "raw_receive", "ts": 5, "timings": [9000, 4500, 560]},
                                                 {"component": "ir", "event": "raw_receive", "ts": 6, "timings": ["x"]}]})
        self.assertEqual(heard, [("ir:0", "raw_receive", 5, [9000, 4500, 560])], "a broken code is left alone")
        driver._heard(self.device["id"], {"events": heard})
        found = self.items(driver, 1)
        self.assertEqual((found[("event", 1)].state, found[("button", 1)].state["available"]), ({"event": "raw_receive", "count": 1, "at": 5}, True))
        self.send(driver, 1, "button", {"action": "press"})
        self.assertEqual(self.shelly.device.emitted, [1, [9000, 4500, 560]])
        self.send(driver, 1, "binary", {"set": {"value": False}})
        self.assertFalse(self.items(driver, 1)[("binary", 1)].state["value"])

    def test_a_circuit_breaker_is_switched_unless_its_safety_lock_is_on(self):
        driver = self.driver_for("ProCB")
        breaker = self.items(driver, 1)
        self.assertEqual((breaker[("switch", 1)].state["on"], breaker[("number", 1)].state["value"]), (True, 12))
        driver.execute(self.device, Address(self.device["id"], 1, "switch", 1), {"set": {"on": False}})
        self.assertFalse(self.shelly.device.status["cb:0"]["output"])
        self.shelly.device.simulate("safety:0")
        with self.assertRaises(DriverError) as caught:
            driver.execute(self.device, Address(self.device["id"], 1, "switch", 1), {"set": {"on": True}})
        self.assertEqual(caught.exception.code, "busy")
        self.assertTrue(self.items(driver, 1)[("binary", 1)].state["value"])


class ShellyGen1SleepExtenderTest(unittest.TestCase):
    """Stages 4-6: Gen1 devices over HTTP (with Basic auth), a battery device that sleeps, a Range Extender's
    client, the battery devices' WebSocket, CoIoT, the BLU devices of a gateway, a thermostat."""

    def serve(self, kind, **options):
        shelly = MockShelly(kind=kind, **options)
        self.addCleanup(shelly.close)
        return shelly

    def test_a_gen1_device_is_paired_read_and_switched_over_http(self):
        shelly = self.serve("SHSW-25", password="titok")
        driver = ShellyDriver()
        self.assertEqual(driver.pair_step("confirm_device", {"ip": shelly.address}).code, "auth_failed")
        step = driver.pair_step("confirm_device", {"ip": shelly.address, "key": "titok"})
        self.assertEqual((step.kind, step.data["gen"], step.data["app"], step.data["model"]), ("next", 1, "SHSW-25", "Shelly 2.5 (Gen1)"))
        done = driver.pair_step("choose_channels", dict(step.data, channel_names={}))
        self.assertEqual((done.data["gen"], done.data["address"]), (1, "shellyswitch25-a4cf12f45678"))
        device = {"id": "d-g1", "ip": shelly.address, "app": "SHSW-25", "gen": 1, "key": "titok", "address": done.data["address"]}
        state = driver.read_state(device)
        self.assertEqual((state.online, state.channels[0].name, state.channels[0].capabilities[0].state["on"]), (True, "Kitchen", True))
        driver.execute(device, Address("d-g1", 2, "switch"), {"set": {"on": True}})
        self.assertTrue(shelly.device.status["relays"][1]["ison"])
        self.assertEqual(shelly.device.calls[-1], ("/relay/1", {"turn": "on"}))
        # Its "Restart" button: Gen1's own /reboot (not the Gen2 RPC Shelly.Reboot, which a Gen1 device answers 404).
        channel = next(channel.index for channel in state.channels
                       if any(item.type == "button" and item.instance == 1 for item in channel.capabilities))
        driver.execute(device, Address("d-g1", channel, "button", 1), {"action": "press", "args": {}})
        self.assertEqual(shelly.device.calls[-1], ("/reboot", {}))

    def test_a_gen1_roller_light_and_gas_valve(self):
        for kind, address, command, check in (
                ("SHSW-25-roller", Address("d", 1, "cover"), {"set": {"position": 30}}, lambda d: d.status["rollers"][0]["current_pos"] == 30),
                ("SHRGBW2", Address("d", 1, "light"), {"set": {"on": False}}, lambda d: d.status["lights"][0]["ison"] is False),
                ("SHGS-1", Address("d", 2, "binary"), {"set": {"value": False}}, lambda d: d.status["valves"][0]["state"] == "closed")):
            with self.subTest(kind=kind):
                shelly = self.serve(kind)
                driver = ShellyDriver()
                device = {"id": "d", "ip": shelly.address, "app": kind, "address": "x"}
                driver.read_state(device)
                driver.execute(device, address, command)
                self.assertTrue(check(shelly.device))

    def test_a_gen1_inputs_presses_become_events(self):
        shelly = self.serve("SHIX3-1")
        driver = ShellyDriver()
        device = {"id": "d-i3", "ip": shelly.address, "app": "SHIX3-1", "address": "x"}
        driver.read_state(device)
        shelly.device.simulate("g1press:2:L")
        event = driver.read_state(device).channels[2].capabilities[0]
        self.assertEqual((event.type, event.state["event"], event.state["count"]), ("event", "long_push", 1))

    def test_a_sleeping_device_is_shown_by_what_it_told_last(self):
        shelly = self.serve("PlusHT")
        driver = ShellyDriver()
        device = {"id": "d-ht", "ip": shelly.address, "app": "PlusHT", "address": shelly.device.device_info["id"]}
        self.assertTrue(driver.read_state(device).online)
        self.assertEqual(driver.sleep_period(device), 7200)
        shelly.device.awake_until = 0  # asleep: it does not answer
        calls = len(shelly.device.calls)
        state = driver.read_state(device)
        self.assertTrue(state.online, "its last reading counts while recent")
        self.assertEqual(len(shelly.device.calls), calls, "a sleeping device is not asked")
        driver._outbound(device["address"], "NotifyFullStatus", dict(shelly.device.status, **{"temperature:0": {"id": 0, "tC": 26.5}}))
        self.assertEqual(driver.read_state(device).channels[0].capabilities[0].state["value"], 26.5,
                         "what it sends on its WebSocket when it wakes up")

    def test_a_battery_device_is_told_to_report_to_the_controller(self):
        shelly = self.serve("PlusSmoke")
        driver = ShellyDriver()
        driver.outbound_port = 8789
        step = driver.pair_step("confirm_device", {"ip": shelly.address})
        self.assertEqual(step.data["sleep_period"], 86400)
        self.assertRegex(shelly.device.outbound or "", r"^ws://[0-9.]+:8789/shelly$")

    def test_a_range_extenders_client_is_found(self):
        extender, client = self.serve("Plus2PM"), self.serve("Pro1PM")
        extender.device.simulate("extender_join")
        extender.device.clients[0]["mport"] = int(client.address.rsplit(":", 1)[1])
        driver = ShellyDriver()
        device = {"id": "d-ext", "ip": extender.address, "app": "Plus2PM", "address": "x"}
        driver.read_state(device)
        found = driver.extender_clients([device])
        self.assertEqual([(item["address"], item["ip"], item["model"]) for item in found],
                         [(client.device.device_info["id"], client.address, "Shelly Pro 1PM")])

    def test_coiot_tells_which_device_changed(self):
        packet = protocol.coiot_packet("SHSW-25", "A4CF12F45678", b'{"G":[[0,112,1]]}')
        self.assertEqual(protocol.coiot_device(packet), "f45678")
        self.assertIsNone(protocol.coiot_device(b"\x40\x01\x00\x00"))
        driver = ShellyDriver()
        told = []
        driver.on_update = told.append
        driver.setup({"id": "d-g1", "ip": "127.0.0.1:1", "app": "SHSW-25", "address": "shellyswitch25-a4cf12f45678"})
        driver._coiot("192.168.0.5", packet)
        self.assertEqual(told, ["d-g1"])

    def test_blu_devices_trv_and_thermostat(self):
        shelly = self.serve("BluGwG3")
        driver = ShellyDriver()
        device = {"id": "d-gw", "ip": shelly.address, "app": "BluGwG3", "address": "x"}
        channels = {channel.name: channel for channel in driver.read_state(device).channels}
        self.assertEqual([item.type for item in channels["Bedroom H&T"].capabilities],
                         ["sensor:temperature", "sensor:humidity", "sensor:battery", "sensor:signal"])
        self.assertEqual(channels["BLU button"].capabilities[0].type, "event")
        driver.execute(device, Address("d-gw", channels["Living room radiator"].index, "climate"), {"set": {"target_temperature": 23}})
        self.assertEqual(shelly.device.status["blutrv:200"]["target_C"], 23)
        driver.execute(device, Address("d-gw", channels["Living room radiator"].index, "button"), {"action": "press"})
        self.assertEqual(shelly.device.status["blutrv:200"]["calibrated"], 1)
        display = self.serve("WallDisplay")
        device = {"id": "d-wd", "ip": display.address, "app": "WallDisplay", "address": "y"}
        driver.read_state(device)
        driver.execute(device, Address("d-wd", 2, "climate"), {"set": {"mode": "off"}})
        self.assertFalse(display.device.config["thermostat:0"]["enable"])
        self.assertEqual(driver.read_state(device).channels[1].capabilities[0].state["mode"], "off")


if __name__ == "__main__":
    unittest.main()
