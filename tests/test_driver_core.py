import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core import legacy  # noqa: E402
from drivers._core.address import Address  # noqa: E402
from drivers._core.catalog import Catalog, default_catalog  # noqa: E402
from drivers._core.driver import Driver, PairStep  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers._core.mock import MockConnection, MockDevice  # noqa: E402
from drivers._core.model import CapabilityInstance  # noqa: E402
from drivers._core.schema import SchemaError, check_manifest, check_models, load_driver_folder  # noqa: E402
from server import pairing  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "drivers" / "sample_plug"


def driver_folders():
    """Every real driver folder (drivers/<id>/manifest.json) and the sample one the tests carry."""
    return sorted(path.parent for path in (ROOT / "drivers").glob("*/manifest.json")) + [SAMPLE]


class AddressTest(unittest.TestCase):
    def test_text_form_round_trips(self):
        for text in ("d-123/2/switch", "d-123/2/switch/on", "d-9/1/sensor:temperature#2/value"):
            self.assertEqual(str(Address.parse(text)), text)
        address = Address.parse("d-9/1/sensor:temperature#2/value")
        self.assertEqual((address.device, address.channel, address.capability, address.instance, address.property),
                         ("d-9", 1, "sensor:temperature", 2, "value"))
        self.assertEqual(address.base, "sensor")
        self.assertEqual(Address.from_dict(address.to_dict()), address)

    def test_bad_addresses_are_refused(self):
        for text in ("d-1/0/switch", "d-1/01/switch", "d-1/x/switch", "d-1/1/Switch", "d-1/1/switch#0",
                     "../1/switch", "d-1/1", "d-1/1/switch/on/x", "d-1/1/switch/On"):
            with self.assertRaises(ValueError, msg=text):
                Address.parse(text)
        with self.assertRaises(ValueError):
            Address.from_dict({"device": "d-1", "channel": True, "capability": "switch"})
        with self.assertRaises(ValueError):
            Address.from_dict({"device": "d-1", "channel": 1, "capability": "switch", "extra": 1})


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.catalog = default_catalog()

    def test_the_catalogue_describes_every_property_completely(self):
        for name, spec in self.catalog.capabilities.items():
            types = ["sensor:" + sensor for sensor in spec["classes"]] if "classes" in spec else [name]
            for kind in types:
                options = {"access": ["read", "write"], "min": 0, "max": 10, "step": 1} if spec.get("generic") else {}
                self.catalog.check_instance(CapabilityInstance(kind, options=options))

    def test_values_are_checked_by_type_and_range(self):
        light = CapabilityInstance("light", options={"color_modes": ["rgb"], "effects": ["rainbow", "strobe"]})
        self.assertEqual(self.catalog.check_set(light, {"color": "#FF8800"}), {"color": "#ff8800"})
        self.assertEqual(self.catalog.check_set(light, {"brightness": 40, "on": True}), {"brightness": 40, "on": True})
        self.assertEqual(self.catalog.check_set(light, {"effect": None}), {"effect": None})
        for bad in ({"brightness": 0}, {"brightness": 101}, {"brightness": 40.5}, {"brightness": True},
                    {"color": "red"}, {"effect": "disco"}, {"on": 1}, {"color_mode": "rgb"}, {"nope": 1}, {}):
            with self.assertRaises(DriverError, msg=bad):
                self.catalog.check_set(light, bad)

    def test_only_live_properties_take_live_values(self):
        light = CapabilityInstance("light", options={"color_modes": ["rgb"]})
        self.assertEqual(self.catalog.check_set(light, {"brightness": 10}, live=True), {"brightness": 10})
        with self.assertRaises(DriverError) as raised:
            self.catalog.check_set(light, {"on": True}, live=True)
        self.assertEqual(raised.exception.code, "unsupported")

    def test_without_a_list_any_well_formed_id_is_accepted(self):
        light = CapabilityInstance("light", options={"color_modes": ["rgb"]})
        self.assertEqual(self.catalog.check_set(light, {"effect": "rainbow_fade"}), {"effect": "rainbow_fade"})
        with self.assertRaises(DriverError):
            self.catalog.check_set(light, {"effect": "no spaces"})

    def test_half_steps_and_actions(self):
        climate = CapabilityInstance("climate", options={"modes": ["heat", "cool"], "fan_modes": ["auto"]})
        self.assertEqual(self.catalog.check_set(climate, {"target_temperature": 21.5}), {"target_temperature": 21.5})
        with self.assertRaises(DriverError):
            self.catalog.check_set(climate, {"target_temperature": 21.3})
        media = CapabilityInstance("media", options={"apps": ["youtube"], "keys": ["home", "back"]})
        self.assertEqual(self.catalog.check_action(media, "launch", {"app": "youtube"}), {"app": "youtube"})
        for action, args in (("launch", {"app": "netflix"}), ("launch", {}), ("key", {"key": "home", "x": 1}),
                             ("dance", {})):
            with self.assertRaises(DriverError, msg=action):
                self.catalog.check_action(media, action, args)
        # An argument marked "optional" (added later) may be left out, and is then empty for the driver.
        self.assertEqual(self.catalog.check_action(media, "play_media", {"url": "http://a.invalid/x", "title": ""}),
                         {"url": "http://a.invalid/x", "title": "", "image": ""})
        self.assertEqual(self.catalog.check_action(media, "play_media", {"url": "u", "title": "t", "image": "i"})["image"], "i")
        with self.assertRaises(DriverError):
            self.catalog.check_action(media, "play_media", {"url": "u", "image": "i"})  # a required one is still required
        # A camera's own arrow step (ptz "steps"): each axis a relative step in (0, 1].
        self.catalog.check_instance(CapabilityInstance("ptz", options={"supported": ["relative"], "steps": {"pan": 0.25, "tilt": 0.05}}))
        for wrong in ({"pan": 0}, {"pan": 1.5}, {"zoom": 0.1}, {"pan": "0.2"}, [0.1]):
            with self.assertRaises(DriverError, msg=str(wrong)):
                self.catalog.check_instance(CapabilityInstance("ptz", options={"supported": ["relative"], "steps": wrong}))

    def test_generic_capabilities_take_their_shape_from_options(self):
        timer = CapabilityInstance("number", category="config",
                                   options={"access": ["read", "write"], "min": 0, "max": 3600, "step": 60, "unit": "s"})
        self.assertEqual(self.catalog.check_set(timer, {"value": 120}), {"value": 120})
        with self.assertRaises(DriverError):
            self.catalog.check_set(timer, {"value": 90})
        reading = CapabilityInstance("number", options={"unit": "s"})  # read-only by default
        with self.assertRaises(DriverError):
            self.catalog.check_set(reading, {"value": 1})
        sensor = CapabilityInstance("sensor:motion")
        self.assertEqual(self.catalog.property(sensor, "value")["type"], "bool")

    def test_unknown_or_malformed_capabilities_are_refused(self):
        for item in (CapabilityInstance("toaster"), CapabilityInstance("sensor"), CapabilityInstance("sensor:smell"),
                     CapabilityInstance("switch", device_class="toaster"), CapabilityInstance("switch", category="x"),
                     CapabilityInstance("light", options={"colour_modes": ["rgb"]}),
                     CapabilityInstance("light", options={"effects": "rainbow"})):
            with self.assertRaises(DriverError, msg=item.type):
                self.catalog.check_instance(item)

    def test_a_catalogue_may_come_from_data(self):
        catalog = Catalog({"version": 9, "capabilities": {"switch": {"properties": {"on": {
            "type": "bool", "access": ["read", "write"]}}}}})
        self.assertEqual(catalog.version, 9)
        self.assertEqual(catalog.check_set(CapabilityInstance("switch"), {"on": False}), {"on": False})


class SchemaTest(unittest.TestCase):
    def manifest(self, **changes):
        data = json.loads((SAMPLE / "manifest.json").read_text(encoding="utf-8"))
        data.update(changes)
        return data

    def test_every_driver_folder_is_valid_and_shipped(self):
        """The general driver test: manifest, models, catalogue, strings and the controller package."""
        shipped = set(pairing.CONTROLLER_FILES)
        for folder in driver_folders():
            with self.subTest(driver=folder.name):
                manifest, models = load_driver_folder(str(folder))
                self.assertEqual(manifest["id"], folder.name)
                strings = folder / "strings.hu.json"
                if strings.exists():
                    self.assertIn("name", json.loads(strings.read_text(encoding="utf-8")))
                if folder.parent == ROOT / "drivers":
                    for path in folder.rglob("*"):
                        if path.is_file() and path.suffix in (".py", ".json") and "fixtures" not in path.parts:
                            self.assertIn(path.relative_to(ROOT).as_posix(), shipped)
                    self.assertTrue((folder / "mock.py").exists(), "every driver brings a mock")

    def test_core_files_are_shipped(self):
        for path in (ROOT / "drivers" / "_core").glob("*"):
            if path.suffix in (".py", ".json"):
                self.assertIn(path.relative_to(ROOT).as_posix(), pairing.CONTROLLER_FILES)

    def test_bad_manifests_are_refused_with_a_reason(self):
        for changes in ({"id": "Bad-Id"}, {"transport": "carrier_pigeon"}, {"platforms": []},
                        {"requirements": ["bleak"]}, {"discovery": [{"mdns": "_a._tcp", "ble": {"x": 1}}]},
                        {"discovery": [{"radio": "x"}]}, {"pairing": ["dance"]}, {"quality": "platinum"},
                        {"extra": 1}, {"version": 0}, {"ui": {"theme": "dark"}}):
            with self.assertRaises(SchemaError, msg=changes):
                check_manifest(self.manifest(**changes))
        data = self.manifest()
        del data["pairing"]
        with self.assertRaises(SchemaError):
            check_manifest(data)
        self.assertEqual(check_manifest(self.manifest(ui={"extras": ["android-tv-remote"]}))["id"], "sample_plug")

    def test_bad_models_are_refused(self):
        catalog = default_catalog()
        good = json.loads((SAMPLE / "models.json").read_text(encoding="utf-8"))
        check_models(good, catalog)
        cases = [
            {"models": []},
            {"models": [{"match": {}, "name": "x", "channels": [{"channel": 1, "capabilities": [{"type": "switch"}]}]}]},
            {"models": [{"match": {"a": 1}, "name": "x", "uses": "missing"}]},
            {"models": [{"match": {"a": 1}, "name": "x"}]},
            {"models": [{"match": {"a": 1}, "name": "x", "channels": [{"channel": 0, "capabilities": [{"type": "switch"}]}]}]},
            {"models": [{"match": {"a": 1}, "name": "x", "channels": [
                {"channel": 1, "capabilities": [{"type": "switch"}]}, {"channel": 1, "capabilities": [{"type": "switch"}]}]}]},
            {"models": [{"match": {"a": 1}, "name": "x", "channels": [
                {"channel": 1, "capabilities": [{"type": "switch"}, {"type": "switch"}]}]}]},
            {"models": [{"match": {"a": 1}, "name": "x", "channels": [{"channel": 1, "capabilities": [{"type": "toaster"}]}]}]},
            {"models": [{"match": {"a": 1}, "name": "x", "channels": [{"channel": 1, "capabilities": []}]}]},
            {"models": [{"match": {"a": 1}, "name": "x", "channels": [
                {"channel": 1, "capabilities": [{"type": "switch"}]}], "quirks": [{"firmware": "<1"}]}]},
        ]
        for data in cases:
            with self.assertRaises(SchemaError, msg=json.dumps(data)):
                check_models(data, catalog)

    def test_the_folder_name_must_be_the_id(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "other_name"
            target.mkdir()
            for name in ("manifest.json", "models.json"):
                (target / name).write_text((SAMPLE / name).read_text(encoding="utf-8"), encoding="utf-8")
            with self.assertRaises(SchemaError):
                load_driver_folder(str(target))


class LegacyTest(unittest.TestCase):
    LAMP = {"id": "d-led", "name": "LED", "kind": "lamp", "driver": "triones", "on": True, "online": True,
            "brightness": 60, "color": "#ff0000", "effect": None, "effect_speed": 50}
    PLUG = {"id": "d-plug", "name": "Aljzat", "kind": "switch", "driver": "tuya", "on": False, "online": True,
            "meter": {"power_w": 12.5, "voltage_v": 231.0, "current_ma": 54}}
    TV = {"id": "d-tv", "name": "TV", "kind": "tv", "driver": "androidtv", "on": True, "volume": 12, "muted": False,
          "app": "youtube", "input": None, "state_source": "reported"}

    def test_devices_become_one_channel_with_capabilities(self):
        model = legacy.describe(self.LAMP).to_dict()
        self.assertEqual(model["channels"][0]["index"], 1)
        light = model["channels"][0]["capabilities"][0]
        self.assertEqual((light["type"], light["options"]["color_modes"], light["state"]["brightness"],
                          light["state"]["color"]), ("light", ["rgb"], 60, "#ff0000"))
        plug = legacy.describe(self.PLUG).channels[0].capabilities
        self.assertEqual([item.type for item in plug], ["switch", "power_meter"])
        self.assertEqual(plug[1].state, {"power": 12.5, "voltage": 231.0, "current": 0.054})
        dimmer = legacy.describe({"id": "lamp-1", "kind": "lamp", "on": True, "brightness": 30}).channels[0].capabilities[0]
        self.assertEqual(dimmer.options["color_modes"], ["brightness"])
        weather = legacy.describe({"id": "w", "kind": "weather_station", "readings": {"temperature_c": 4.5}})
        self.assertEqual(weather.channels[0].capabilities[0].state, {"value": 4.5})
        catalog = default_catalog()
        for device in (self.LAMP, self.PLUG, self.TV, {"id": "w", "kind": "weather_station", "readings": None}):
            for item in legacy.describe(device).channels[0].capabilities:
                catalog.check_instance(item)

    def test_capability_commands_become_todays_commands(self):
        light = Address("d-led", 1, "light")
        self.assertEqual(legacy.to_command(self.LAMP, light, {"on": False}), {"on": False})
        self.assertEqual(legacy.to_command(self.LAMP, light, {"brightness": 20}), {"brightness": 20})
        self.assertEqual(legacy.to_command(self.LAMP, light, {"color": "#00FF00"}),
                         {"action": "color", "params": {"rgb": "#00ff00"}})
        self.assertEqual(legacy.to_command(self.LAMP, light, {"effect": "rainbow", "effect_speed": 70}),
                         {"action": "effect", "params": {"effect": "rainbow", "speed": 70}})
        self.assertEqual(legacy.to_command(self.PLUG, Address("d-plug", 1, "switch"), {"on": True}), {"on": True})
        media = Address("d-tv", 1, "media")
        self.assertEqual(legacy.to_command(self.TV, media, {"volume": 30}), {"action": "volume", "params": {"level": 30}})
        self.assertEqual(legacy.to_command(self.TV, media, action="key", args={"key": "home"}),
                         {"action": "key", "params": {"key": "home"}})

    def test_commands_that_do_not_fit_are_refused(self):
        cases = [(self.LAMP, Address("d-led", 1, "light"), {"brightness": 0}, None),
                 (self.LAMP, Address("d-led", 2, "light"), {"on": True}, None),
                 (self.LAMP, Address("d-other", 1, "light"), {"on": True}, None),
                 (self.LAMP, Address("d-led", 1, "switch"), {"on": True}, None),
                 (self.LAMP, Address("d-led", 1, "light"), {"effect_speed": 10}, None),  # no effect running
                 (self.PLUG, Address("d-plug", 1, "power_meter"), {"power": 1}, None),
                 (self.TV, Address("d-tv", 1, "media"), {"muted": True}, None),
                 (self.TV, Address("d-tv", 1, "media"), {"on": True, "volume": 3}, None),
                 (self.TV, Address("d-tv", 1, "media"), None, None)]
        for device, address, values, action in cases:
            with self.assertRaises(DriverError, msg=str(address) + json.dumps(values)):
                legacy.to_command(device, address, values, action)


class Echo(MockDevice):
    def respond(self, request):
        return b"ok:" + request


class MockAndDriverTest(unittest.TestCase):
    def test_the_mock_answers_and_can_be_slow_flaky_or_offline(self):
        link = MockConnection(Echo(), fail_every=3)
        self.assertEqual(link.request(b"a"), b"ok:a")
        self.assertTrue(link.available)
        self.assertEqual(link.request(b"b"), b"ok:b")
        with self.assertRaises(DriverError) as raised:
            link.request(b"c")
        self.assertEqual(raised.exception.code, "timeout")
        self.assertEqual(link.requests, [b"a", b"b", b"c"])
        seen = []
        link.on_change(seen.append)
        link.device.report({"on": True})
        self.assertEqual(seen, [{"on": True}])
        link.offline = True
        with self.assertRaises(DriverError) as raised:
            link.request(b"d")
        self.assertEqual(raised.exception.code, "unreachable")
        self.assertFalse(link.available)
        with self.assertRaises(DriverError):
            MockConnection(Echo(), offline=True).connect()

    def test_a_driver_loads_its_folder(self):
        class SamplePlug(Driver):
            FOLDER = str(SAMPLE)

            def setup(self, device):
                return MockConnection(Echo())

            def read_state(self, device):
                return legacy.describe(device)

            def execute(self, device, address, command):
                return {}

        driver = SamplePlug()
        self.assertEqual((driver.id, len(driver.models["models"])), ("sample_plug", 2))
        with self.assertRaises(DriverError):
            driver.pair_step("code", {})
        with self.assertRaises(DriverError):
            driver.live_write({}, Address("d-1", 1, "switch"), {"on": True})
        self.assertEqual(driver.diagnostics({}), {"driver": "sample_plug"})
        self.assertEqual(PairStep("next", step="credentials").step, "credentials")
        with self.assertRaises(ValueError):
            PairStep("error")

    def test_errors_use_the_common_codes(self):
        self.assertEqual(DriverError("busy", "x").code, "busy")
        with self.assertRaises(ValueError):
            DriverError("exploded")


class HostAndBridgeTest(unittest.TestCase):
    def test_todays_commands_become_capability_commands(self):
        off_lamp = {"kind": "lamp", "on": False, "effect_speed": 40}
        on_lamp = {"kind": "lamp", "on": True}
        self.assertEqual(legacy.capability_command(on_lamp, {"brightness": 30}), ("light", {"set": {"brightness": 30}}))
        self.assertEqual(legacy.capability_command(off_lamp, {"brightness": 30}),
                         ("light", {"set": {"brightness": 30, "on": True}}))  # it switches an off lamp on
        self.assertEqual(legacy.capability_command(on_lamp, {"brightness": 0}), ("light", {"set": {"on": False}}))
        self.assertEqual(legacy.capability_command(on_lamp, {"action": "color", "params": {"rgb": "#00ff00"}}),
                         ("light", {"set": {"color": "#00ff00"}}))
        self.assertEqual(legacy.capability_command(off_lamp, {"action": "effect", "params": {"effect": "x"}}),
                         ("light", {"set": {"effect": "x", "effect_speed": 40, "on": True}}))
        self.assertEqual(legacy.capability_command({"kind": "switch"}, {"on": True}), ("switch", {"set": {"on": True}}))
        self.assertEqual(legacy.capability_command({"kind": "tv"}, {"action": "volume", "params": {"level": 9}}),
                         ("media", {"set": {"volume": 9}}))
        self.assertEqual(legacy.capability_command({"kind": "tv"}, {"action": "key", "params": {"key": "ok"}}),
                         ("media", {"action": "key", "args": {"key": "ok"}}))
        for device, command in (({"kind": "switch"}, {"brightness": 3}), ({"kind": "lamp"}, {"action": "dance"}),
                                ({"kind": "tv"}, {"action": "dance"})):
            with self.assertRaises(DriverError):
                legacy.capability_command(device, command)
        self.assertEqual(legacy.live_values({"effect_speed": 20}, {"effect": "x"}), {"effect": "x", "effect_speed": 20})
        with self.assertRaises(DriverError):
            legacy.live_values({}, {})

    def test_the_host_routes_by_driver_and_checks_the_address(self):
        from drivers._core.host import DriverHost

        class Fake:
            id = "fake"

            def execute(self, record, address, command):
                return {"ran": command}

            def live_write(self, record, address, values):
                return values

        host = DriverHost()
        host.add(Fake())
        record = {"id": "d-1", "driver": "fake"}
        self.assertEqual(host.execute(record, Address("d-1", 1, "switch"), {"set": {"on": True}}),
                         {"ran": {"set": {"on": True}}})
        self.assertEqual(host.live(record, Address("d-1", 1, "light"), {"brightness": 5}), {"brightness": 5})
        self.assertTrue(host.handles("fake"))
        with self.assertRaises(DriverError):
            host.execute(record, Address("d-2", 1, "switch"), {"set": {"on": True}})
        with self.assertRaises(DriverError):
            host.execute({"id": "d-1", "driver": "missing"}, Address("d-1", 1, "switch"), {})


class DiscoveryServiceTest(unittest.TestCase):
    class Fake:
        def __init__(self, driver_id, discovery):
            self.id, self.manifest, self.hits = driver_id, {"discovery": discovery}, []

        def discover(self, match):
            self.hits.append(match)
            source, value = next(iter(match.items()))
            return {"driver": self.id, "address": "a-%s" % source, "seen": value}

    def test_a_network_cards_maker_in_the_neighbour_table(self):
        """{"dhcp": {"mac": "00:03:AC*"}}: the machines of the controller's neighbour table whose MAC address fits
        go to the driver; the table's three formats (Linux, macOS without leading zeros, Windows) are read alike."""
        from drivers._core import discovery
        inverter = self.Fake("inverter", [{"dhcp": {"mac": "00:03:ac*"}}])
        service = discovery.DiscoveryService([inverter], lambda item: None, log=lambda text: None)
        service.read_neighbours([("192.0.2.5", "00:03:AC:01:02:03"), ("192.0.2.6", "AA:BB:CC:00:00:01")])
        self.assertEqual(inverter.hits, [{"dhcp": {"ip": "192.0.2.5", "mac": "00:03:AC:01:02:03"}}])
        text = ("? (192.0.2.5) at 0:3:ac:1:2:3 on en0 ifscope [ethernet]\n"
                "192.0.2.6 0x1 0x2 00:03:ac:aa:bb:cc * eth0\n"
                "  192.0.2.7            00-03-ac-11-22-33     dynamic\n"
                "? (192.0.2.255) at ff:ff:ff:ff:ff:ff on en0 ifscope [ethernet]\n")
        self.assertEqual(discovery.parse_neighbours(text), [("192.0.2.5", "00:03:AC:01:02:03"), ("192.0.2.6", "00:03:AC:AA:BB:CC"),
                                     ("192.0.2.7", "00:03:AC:11:22:33")])

    def test_every_source_reaches_the_drivers_that_asked_for_it(self):
        import socket
        from unittest import mock

        from drivers._core import discovery
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        plug = self.Fake("plug", [{"udp": {"port": port}}])
        tv = self.Fake("tv", [{"mdns": "_remote._tcp"}, {"mdns": "_cast._tcp"}])
        led = self.Fake("led", [{"ble": {"local_name": "Strip*"}}])
        found = []
        service = discovery.DiscoveryService([plug, tv, led], found.append, log=lambda text: None,
                                             ble_scan=lambda: [{"address": "x", "local_name": "Strip-1", "rssi": -50},
                                                               {"address": "y", "local_name": "Phone", "rssi": -40}])
        self.assertTrue(service._listen_udp())
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sender.sendto(b"hello", ("127.0.0.1", port))
        sender.close()
        for _ in range(100):
            if plug.hits:
                break
            threading.Event().wait(0.02)
        self.assertEqual(plug.hits[0]["udp"]["data"], b"hello")
        records = [("192.168.0.5", "_remote._tcp.local", "PTR", "TV._remote._tcp.local"),
                   ("192.168.0.5", "TV._cast._tcp.local", "TXT", {"id": "1"}),
                   ("192.168.0.9", "_printer._tcp.local", "PTR", "P._printer._tcp.local")]
        with mock.patch.object(discovery.mdns, "ask", return_value=records) as asked:
            service.ask_mdns(1)
        self.assertEqual(sorted(asked.call_args[0][0]), ["_cast._tcp.local", "_remote._tcp.local"])
        self.assertEqual([hit["mdns"]["ip"] for hit in tv.hits], ["192.168.0.5"])
        self.assertEqual(len(tv.hits[0]["mdns"]["records"]), 2)
        service.scan_ble()
        self.assertEqual([hit["ble"]["local_name"] for hit in led.hits], ["Strip-1"])
        self.assertEqual({item["driver"] for item in found}, {"plug", "tv", "led"})
        for sock in service.sockets:
            sock.close()

    def test_a_failing_driver_does_not_stop_the_others(self):
        from drivers._core import discovery

        class Broken(self.Fake):
            def discover(self, match):
                raise RuntimeError("bug")

        broken, led = Broken("broken", [{"ble": {"local_name": "*"}}]), self.Fake("led", [{"ble": {"local_name": "*"}}])
        logged, found = [], []
        service = discovery.DiscoveryService([broken, led], found.append, log=logged.append,
                                             ble_scan=lambda: [{"address": "x", "local_name": "A"}])
        service.scan_ble()
        self.assertEqual(found, [])  # the first pattern that fits takes the device; its driver failed
        self.assertTrue(logged)


class CheckCommandTest(unittest.TestCase):
    """The one set of command rules the central and the controllers share."""

    def test_good_commands_by_capability_and_driver_options(self):
        led = {"id": "d-led", "kind": "lamp", "driver": "triones", "on": True, "brightness": 50, "color": "#ff0000"}
        tv = {"id": "d-tv", "kind": "tv", "driver": "androidtv", "on": True, "volume": 3}
        plug = {"id": "d-plug", "kind": "switch", "driver": "tuya", "on": False}
        for device, operation in ((led, {"action": "color", "params": {"rgb": "#00ff00"}}),
                                  (led, {"action": "effect", "params": {"effect": "rainbow_fade", "speed": 80}}),
                                  (led, {"brightness": 0}), (led, {"on": False}),
                                  (tv, {"action": "key", "params": {"key": "home"}}),
                                  (tv, {"action": "launch", "params": {"app": "youtube"}}),
                                  (tv, {"action": "volume", "params": {"level": 40}}), (plug, {"on": True})):
            legacy.check_command(device, operation)
        self.assertEqual(legacy.driver_options("androidtv", "media")["apps"], ["youtube", "netflix", "plex", "spotify"])
        self.assertEqual(legacy.driver_options("../etc", "media"), {})

    def test_bad_commands_are_refused(self):
        led = {"id": "d-led", "kind": "lamp", "driver": "triones", "on": True, "brightness": 50, "color": "#ff0000"}
        tv = {"id": "d-tv", "kind": "tv", "driver": "androidtv", "on": True}
        cases = [(led, {"action": "effect", "params": {"effect": "disco"}}),  # not one of the strip's animations
                 (led, {"action": "effect", "params": {"effect": "rainbow_fade", "speed": 0}}),
                 (led, {"action": "color", "params": {"rgb": "red"}}), (led, {"brightness": 101}),
                 (led, {"brightness": 20, "on": True}), (led, {"action": "color"}),
                 (tv, {"action": "key", "params": {"key": "self_destruct"}}),
                 (tv, {"action": "launch", "params": {"app": "tiktok"}}),
                 (tv, {"action": "volume", "params": {"level": 101}}),
                 ({"id": "s", "kind": "switch", "on": False}, {"brightness": 10})]
        for device, operation in cases:
            with self.assertRaises(DriverError, msg=str(operation)):
                legacy.check_command(device, operation)
        simulated_tv = {"id": "tv", "kind": "tv", "on": True}  # no driver: the platform's lists
        legacy.check_command(simulated_tv, {"action": "key", "params": {"key": "num_5"}}, extra_options={"keys": ["num_5"]})
        with self.assertRaises(DriverError):
            legacy.check_command(simulated_tv, {"action": "key", "params": {"key": "x"}}, extra_options={"keys": ["num_5"]})


class ChannelModelTest(unittest.TestCase):
    """A device that brings its own channels (e.g. a 2-relay Shelly) through the shared rules."""
    DEVICE = {"id": "d-2pm", "kind": "switch", "driver": "shelly", "on": True, "online": True, "channels": [
        {"index": 1, "name": "Lámpa", "capabilities": [{"type": "switch", "category": "main", "state": {"on": True}},
                                                       {"type": "power_meter", "category": "main", "state": {"power": 4.2}}]},
        {"index": 2, "capabilities": [{"type": "switch", "category": "main", "state": {"on": False}}]}]}

    def test_the_model_is_used_as_it_is(self):
        model = legacy.describe(self.DEVICE)
        self.assertEqual([(channel.index, [item.type for item in channel.capabilities]) for channel in model.channels],
                         [(1, ["switch", "power_meter"]), (2, ["switch"])])
        self.assertEqual(model.channels[0].name, "Lámpa")

    def test_any_channel_gets_a_capability_command(self):
        command = legacy.to_command(self.DEVICE, Address("d-2pm", 2, "switch"), {"on": True})
        self.assertEqual(command, {"action": "capability", "params": {"channel": 2, "capability": "switch", "instance": 1,
                                                                      "set": {"on": True}}})
        self.assertEqual(legacy.check_command(self.DEVICE, command), ("switch", {"set": {"on": True}}))
        for bad in ({"action": "capability", "params": {"channel": 3, "capability": "switch", "set": {"on": True}}},
                    {"action": "capability", "params": {"channel": 2, "capability": "switch", "set": {"on": "x"}}},
                    {"action": "capability", "params": {"channel": 1, "capability": "power_meter", "set": {"power": 1}}},
                    {"action": "capability", "params": {"channel": 1, "set": {"on": True}}}):
            with self.assertRaises(DriverError, msg=str(bad)):
                legacy.check_command(self.DEVICE, bad)
        with self.assertRaises(DriverError):
            legacy.to_command(self.DEVICE, Address("d-2pm", 3, "switch"), {"on": True})


if __name__ == "__main__":
    unittest.main()
