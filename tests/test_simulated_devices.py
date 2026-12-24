"""Simulated devices on a controller: a driver's own mock added by an admin, run by the driver's real code."""
import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import real_adding, real_devices, simulated_devices  # noqa: E402
from server.automations import Automations  # noqa: E402
from server.device_directory import DeviceDirectory  # noqa: E402


def ok(reply):
    assert reply["ok"], reply
    return reply["data"]


def controller(folder, name):
    return real_devices.RealDevices(Path(folder) / ("%s.sqlite3" % name), None, log=lambda text: None, discovery=False)


class SimulatedDevicesTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.devices = controller(self.folder.name, "a")

    def tearDown(self):
        for device in self.devices.snapshot():
            self.devices.request({"op": "remove", "device_id": device["id"]})
        with self.devices.lock:  # not under a background read (a closed connection mid-query crashes SQLite)
            self.devices.close()
        self.folder.cleanup()

    def simulate(self, driver, model, name="Trial", **fields):
        return self.devices.request({"op": "simulate", "driver": driver, "model": model, "name": name, **fields})

    def state(self, device_id, ready=lambda device: "channels" in device, seconds=5):
        deadline = time.time() + seconds
        while time.time() < deadline:
            device = next((item for item in self.devices.snapshot() if item["id"] == device_id), None)
            if device and ready(device):
                return device
            time.sleep(0.02)
        self.fail("no state for %s" % device_id)

    def run_command(self, device_id, **command):
        self.devices.execute({"id": "c", "device_id": device_id, "expires_at": time.time() + 10, **command})
        deadline = time.time() + 5
        while time.time() < deadline:
            results = self.devices.take_results()
            if results:
                return results[0]
            time.sleep(0.02)
        self.fail("no result")

    def test_the_offer_lists_each_driver_with_its_models(self):
        offer = {item["driver"]: item for item in ok(self.devices.request({"op": "discover"}))["simulators"]}
        # Every driver folder of the repository (a new one too, with no line here).
        folders = {path.parent.name for path in (Path(__file__).resolve().parents[1] / "drivers").glob("*/manifest.json")}
        self.assertEqual(set(offer), folders)
        self.assertTrue({"tuya", "triones", "androidtv", "shelly", "ecowitt", "cast", "hue", "gree", "mamaroo", "itag", "onvif",
                         "tapo"} <= folders)
        self.assertEqual(offer["tapo"]["kind"], "switch")
        self.assertIn("Shelly Plus 2PM", offer["shelly"]["models"])
        self.assertEqual((offer["shelly"]["kind"], offer["shelly"]["quality"]), ("switch", "draft"))
        self.assertEqual(offer["androidtv"]["kind"], "tv")

    def test_each_driver_reports_its_own_channel_model(self):
        expected = {("tuya", "Tuya Wi-Fi smart plug (type A)"): [["switch", "power_meter"]],
                    ("triones", "Triones RGB LED strip"): [["light"]],
                    ("androidtv", "Android TV / Google TV"): [["media"]],
                    ("shelly", "Shelly Plus 2PM"): [["switch", "power_meter"], ["switch", "power_meter"], []],
                    ("shelly", "Shelly Plus 1"): [["switch"], []]}
        for (driver, model), channels in expected.items():
            device_id = ok(self.simulate(driver, model))["device"]["id"]
            device = self.state(device_id)
            # The main capabilities (a Shelly's channels have their diagnostics too, and the device its own channel).
            self.assertEqual([[item["type"] for item in channel["capabilities"] if item.get("category", "main") == "main"]
                              for channel in device["channels"]], channels, model)
            self.assertEqual((device["simulated"], device["real"], device["online"], device["driver"]),
                             (True, True, True, driver), model)
            self.assertEqual(device["kind"], {"triones": "lamp", "androidtv": "tv"}.get(driver, "switch"))

    def test_a_channel_is_switched_through_the_driver(self):
        device_id = ok(self.simulate("shelly", "Shelly Plus 2PM"))["device"]["id"]
        self.state(device_id)
        result = self.run_command(device_id, action="capability",
                                  params={"channel": 2, "capability": "switch", "set": {"on": True}})
        self.assertEqual(result, {"id": "c", "ok": True})
        device = self.state(device_id, lambda device: device["channels"][1]["capabilities"][0]["state"]["on"] is True)
        self.assertTrue(device["channels"][0]["capabilities"][0]["state"]["on"])  # the first relay as it was

    def test_todays_commands_go_to_the_first_channel(self):
        """A scene or automation sends {"on"} / {"brightness"}: it reaches the simulated device too."""
        plug = ok(self.simulate("tuya", "Tuya Wi-Fi smart plug (generic)"))["device"]["id"]
        self.state(plug)
        self.assertEqual(self.run_command(plug, on=False), {"id": "c", "ok": True})
        self.assertIs(self.state(plug, lambda device: device["on"] is False)["on"], False)
        strip = ok(self.simulate("triones", "Triones RGB LED strip"))["device"]["id"]
        self.state(strip)
        self.assertEqual(self.run_command(strip, brightness=40), {"id": "c", "ok": True})
        light = self.state(strip, lambda device: device["on"] is True)["channels"][0]["capabilities"][0]["state"]
        self.assertEqual((light["on"], light["brightness"]), (True, 40))

    def test_a_dragged_colour_goes_to_the_mock_strip(self):
        strip = ok(self.simulate("triones", "Triones RGB LED strip"))["device"]["id"]
        self.state(strip)
        self.assertEqual(self.run_command(strip, on=True), {"id": "c", "ok": True})
        self.state(strip, lambda device: device["on"] is True)
        address = self.devices.db.execute("SELECT address FROM devices WHERE id = ?", (strip,)).fetchone()[0]
        self.devices.live({"device_id": strip, "color": "#ff0000"})
        deadline = time.time() + 5
        while self.devices.sim.mocks[address].rgb != (255, 0, 0) and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.devices.sim.mocks[address].rgb, (255, 0, 0))

    def test_a_tv_takes_its_remote_keys(self):
        tv = ok(self.simulate("androidtv", "Android TV / Google TV"))["device"]["id"]
        self.state(tv)
        result = self.run_command(tv, action="capability", params={"channel": 1, "capability": "media",
                                                                   "action": "launch", "args": {"app": "youtube"}})
        self.assertEqual(result, {"id": "c", "ok": True})
        self.assertEqual(self.state(tv, lambda device: device["channels"][0]["capabilities"][0]["state"]["app"])
                         ["channels"][0]["capabilities"][0]["state"]["app"], "YouTube")

    def test_protection_and_wrong_commands_are_refused(self):
        device_id = ok(self.simulate("shelly", "Shelly Plus 2PM", protected=True))["device"]["id"]
        self.state(device_id)
        command = {"action": "capability", "params": {"channel": 1, "capability": "switch", "set": {"on": False}}}
        self.assertEqual(self.run_command(device_id, **command)["error"], "protected")
        ok(self.devices.request({"op": "protect", "device_id": device_id, "protected": False}))
        wrong = {"action": "capability", "params": {"channel": 3, "capability": "switch", "set": {"on": False}}}
        self.assertEqual(self.run_command(device_id, **wrong)["error"], "invalid")

    def test_a_sensors_reports_go_to_its_log(self):
        """A sleeping sensor's reports (the Analytics tab's log, as the maker's app lists them): each wake, even with
        nothing changed, with its states and battery; a poll in between adds nothing."""
        from controller.analytics import AnalyticsStore
        analytics = AnalyticsStore(Path(self.folder.name) / "log.sqlite3")
        devices = real_devices.RealDevices(Path(self.folder.name) / "log-devices.sqlite3", analytics,
                                           log=lambda text: None, discovery=False)
        try:
            device_id = ok(devices.request({"op": "simulate", "driver": "tuya", "model": "Tuya smoke detector",
                                            "name": "Smoke"}))["device"]["id"]
            log = lambda: analytics.query(device_id, "24h")["log"]  # noqa: E731
            for _ in range(3):
                devices._refresh_model(device_id)
            first = len(log())
            self.assertEqual(first, 1, "its first report")
            devices._refresh_model(device_id)
            self.assertEqual(len(log()), first, "a poll in between adds nothing")
            devices.simulate_event({"device_id": device_id, "action": "smoke"})  # smoke: it wakes and tells it
            deadline = time.time() + 5
            while time.time() < deadline and len(log()) == first:
                devices._refresh_model(device_id)
                time.sleep(0.05)
            newest = {(item[1], item[2]): item[3] for item in log()[0]["items"]}
            self.assertIs(newest[("sensor:smoke", 1)], True)
            self.assertIn(("sensor:battery", 1), newest)
        finally:
            for item in devices.snapshot():
                devices.request({"op": "remove", "device_id": item["id"]})
            devices.close()

    def test_switching_a_relay_goes_to_the_analytics(self):
        from controller.analytics import AnalyticsStore
        analytics = AnalyticsStore(Path(self.folder.name) / "an.sqlite3")
        devices = real_devices.RealDevices(Path(self.folder.name) / "an-devices.sqlite3", analytics,
                                           log=lambda text: None, discovery=False)
        try:
            device_id = ok(devices.request({"op": "simulate", "driver": "shelly", "model": "Shelly Plus 2PM",
                                            "name": "Kitchen"}))["device"]["id"]
            devices._refresh_model(device_id)
            # The first relay of the fixture is on: the device counts as on.
            self.assertEqual([event[1:] for event in analytics.events(device_id) if event[1] == "on"][-1:], [["on", 1.0]])
            devices.execute({"id": "c", "device_id": device_id, "expires_at": time.time() + 10, "action": "capability",
                             "params": {"channel": 1, "capability": "switch", "set": {"on": False}}})
            deadline = time.time() + 5
            while time.time() < deadline and [e[1:] for e in analytics.events(device_id) if e[1] == "on"][-1:] != [["on", 0.0]]:
                time.sleep(0.02)
            self.assertEqual([event[1:] for event in analytics.events(device_id) if event[1] == "on"][-1:], [["on", 0.0]])
        finally:
            for item in devices.snapshot():
                devices.request({"op": "remove", "device_id": item["id"]})
            devices.close()

    def test_starting_devices_come_once_and_later_ones_at_the_next_start(self):
        from controller import simulated_devices
        first = [dict(spec) for spec in simulated_devices.seed_for("edge-otthon") if spec.get("since", 1) == 1]
        self.devices.seed(first)
        self.devices.seed(first)  # again: nothing more
        names = sorted(item["name"] for item in self.devices.snapshot())
        self.assertEqual(names, ["Lamp", "Living room TV", "Switch"])
        lamp = next(item["id"] for item in self.devices.snapshot() if item["name"] == "Lamp")
        ok(self.devices.request({"op": "remove", "device_id": lamp}))
        self.devices.seed(simulated_devices.seed_for("edge-otthon"))  # a newer list: only its new device comes
        names = sorted(item["name"] for item in self.devices.snapshot())
        self.assertEqual(names, ["Baby swing", "Entrance buttons", "Hue Bridge", "Living room AC", "Living room TV", "Living room speaker", "Switch", "Weather station"])

    def test_a_weather_station_reports_its_readings(self):
        from controller.analytics import AnalyticsStore
        analytics = AnalyticsStore(Path(self.folder.name) / "weather.sqlite3")
        self.devices.analytics = analytics
        try:
            station = ok(self.simulate("ecowitt", "Ecowitt gateway (GW1100/GW1200/GW2000/GW3000)", name="Kert"))["device"]["id"]
            device = self.state(station, lambda item: item.get("readings"))
            self.assertEqual(device["kind"], "weather_station")
            self.assertEqual(set(device["readings"]), {"temperature_c", "humidity_percent", "pressure_hpa", "wind_speed_kmh",
                                                       "wind_direction_degrees", "rainfall_mm_per_hour", "measured_at"})
            self.assertEqual([channel["label"] for channel in device["channels"]][:2], ["outdoor", "indoor"])
            self.assertIsNone(device["on"])
            stats = analytics.query(station, "24h")["stats"]
            self.assertIsNotNone(stats["temperature_avg"])
            command = {"action": "capability", "params": {"channel": 1, "capability": "sensor:temperature", "set": {"value": 1}}}
            self.assertEqual(self.run_command(station, **command)["ok"], False)
        finally:
            self.devices.analytics = None
            analytics.close()

    def test_a_cast_speaker_plays_and_pushes_its_changes(self):
        speaker = ok(self.simulate("cast", "Google Cast speaker", name="Living room"))["device"]["id"]
        device = self.state(speaker, lambda item: item.get("online") and item["channels"][0]["capabilities"][0]["state"].get("title"))
        self.assertEqual(device["kind"], "media_player")
        media = device["channels"][0]["capabilities"][0]
        self.assertEqual((media["device_class"], media["state"]["playback"], device["on"]), ("speaker", "playing", True))
        command = {"action": "capability", "params": {"channel": 1, "capability": "media", "action": "next", "args": {}}}
        self.assertTrue(self.run_command(speaker, **command)["ok"])
        self.state(speaker, lambda item: item["channels"][0]["capabilities"][0]["state"]["title"] == "Morning coffee")
        # Another sender (a phone) changes the volume: the push reaches the state without a poll.
        address = self.devices.db.execute("SELECT address FROM devices WHERE id = ?", (speaker,)).fetchone()[0]
        from drivers.cast import protocol as cast
        phone = lambda *message: None  # noqa: E731 - the phone's own answers are not looked at
        self.devices.sim.mocks[address].respond(("message", phone, "sender-phone", cast.RECEIVER, cast.NS["receiver"],
                                                 {"type": "SET_VOLUME", "volume": {"level": 0.8}, "requestId": 1}))
        self.state(speaker, lambda item: item["channels"][0]["capabilities"][0]["state"]["volume"] == 80)

    def test_a_cast_group_has_its_members_as_channels(self):
        group = ok(self.simulate("cast", "Speaker group", name="Whole house"))["device"]["id"]
        device = self.state(group, lambda item: len(item.get("channels") or []) == 4)
        self.assertEqual([channel["name"] for channel in device["channels"][1:]], ["Living room", "Kitchen", "Bedroom"])
        command = {"action": "capability", "params": {"channel": 3, "capability": "media", "set": {"volume": 55}}}
        self.assertTrue(self.run_command(group, **command)["ok"])
        self.state(group, lambda item: item["channels"][2]["capabilities"][0]["state"]["volume"] == 55)

    def test_a_real_cast_device_is_found_added_and_followed(self):
        from drivers.cast.mock import MockCast
        mock = MockCast(playing=True)
        try:
            records = [("127.0.0.1", "_googlecast._tcp.local", "PTR", "Nest-Audio-x._googlecast._tcp.local"),
                       ("127.0.0.1", "Nest-Audio-x._googlecast._tcp.local", "SRV", (mock.port, "x.local")),
                       ("127.0.0.1", "Nest-Audio-x._googlecast._tcp.local", "TXT",
                        {"id": "0f1e2d3c4b5a69788796a5b4c3d2e1f0", "md": "Nest Audio", "fn": "Kitchen speaker"})]
            for candidate in self.devices.host.driver("cast").discover({"mdns": {"ip": "127.0.0.1", "records": records}}):
                self.devices._candidate(candidate)
            listed = [item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item["driver"] == "cast"]
            self.assertEqual([(item["name"], item["kind"], item["key_known"]) for item in listed],
                             [("Kitchen speaker", "media_player", True)])
            added = ok(self.devices.request({"op": "add", "address": listed[0]["address"], "name": "Kitchen"}))
            speaker = added["device"]["id"]
            self.assertFalse(added["device"]["simulated"])
            # Online with its channel first (the receiver's status), what plays a moment later (the media status).
            device = self.state(speaker, lambda item: item.get("online") and item.get("channels")
                                and item["channels"][0]["capabilities"][0]["state"].get("title") == "Evening jazz")
            self.assertEqual(device["channels"][0]["capabilities"][0]["state"]["title"], "Evening jazz")
            command = {"action": "capability", "params": {"channel": 1, "capability": "media", "set": {"volume": 12}}}
            self.assertTrue(self.run_command(speaker, **command)["ok"])
            self.assertEqual(mock.volume, 12)
            record = self.devices.request({"op": "export_record", "device_id": speaker})
            self.assertEqual(real_devices.clean_record(ok(record)["record"])["extra"], {"class": "speaker"})
        finally:
            mock.close()

    def test_a_simulated_hue_bridge_has_its_lamps_as_channels(self):
        bridge = ok(self.simulate("hue", "Philips Hue Bridge", name="Hue"))["device"]["id"]
        device = self.state(bridge, lambda item: item.get("online") and len(item.get("channels") or []) == 16)  # 12 + a MotionAware area + 3 gradient points
        self.assertEqual(device["kind"], "lamp")
        self.assertEqual([channel["name"] for channel in device["channels"]][:7], [
            "Living room ceiling", "Kitchen counter", "Bedroom", "Corridor", "Living room", "Bedroom", "Ground floor"])
        command = {"action": "capability", "params": {"channel": 5, "capability": "light", "set": {"brightness": 30}}}
        self.assertTrue(self.run_command(bridge, **command)["ok"])
        self.state(bridge, lambda item: item["channels"][3]["capabilities"][0]["state"].get("brightness") == 30)
        # A room: its lights switched together (channel 1000 + its group number).
        command = {"action": "capability", "params": {"channel": 1001, "capability": "light", "set": {"on": False}}}
        self.assertTrue(self.run_command(bridge, **command)["ok"])
        self.state(bridge, lambda item: item["channels"][0]["capabilities"][0]["state"].get("on") is False)

    def test_a_simulated_tuya_plug_speaks_each_protocol_over_the_real_local_link(self):
        for version in simulated_devices.PROTOCOLS:
            with self.subTest(version=version):
                address = ok(self.devices.request({"op": "simulate_place", "driver": "tuya", "protocol": version,
                                                   "model": "Tuya Wi-Fi smart plug (generic)"}))["address"]
                found = next(item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item["address"] == address)
                refused = self.devices.request({"op": "add", "address": address, "name": "P", "key": "0" * 16})
                self.assertEqual(refused["error"], "wrong_key", "another key does not read it (the real encryption)")
                device_id = ok(self.devices.request({"op": "add", "address": address, "name": "P" + version,
                                                     "key": found["hints"]["key"]}))["device"]["id"]
                before = self.state(device_id, lambda item: item.get("online"))["on"]
                command = {"action": "capability", "params": {"channel": 1, "capability": "switch", "set": {"on": not before}}}
                self.assertTrue(self.run_command(device_id, **command)["ok"])
                self.state(device_id, lambda item: item["on"] is (not before))  # noqa: B023 (called at once, in this round)
                server = self.devices.sim.servers[address]
                self.assertEqual(server.version, version)
                self.assertTrue(server.requests, "it went through the local server, frame by frame")
                ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "repair"}))
                self.state(device_id, lambda item: item.get("problem") == "wrong_key", seconds=10)
        self.assertEqual(self.devices.request({"op": "simulate_place", "driver": "tuya", "protocol": "3.5",
                                               "model": "AENO RC2S robot vacuum"})["error"], "invalid_protocol")

    def test_the_simulated_clouds_keys_are_no_real_devices(self):
        address = ok(self.devices.request({"op": "simulate_place", "driver": "tuya", "model": "Tuya Wi-Fi smart plug (generic)"}))["address"]
        fetched = ok(self.devices.request({"op": "cloud_keys", "access_id": simulated_devices.SIM_CLOUD[0],
                                           "access_secret": simulated_devices.SIM_CLOUD[1]}))
        self.assertEqual(fetched["entries"], [], "a simulated device's key does not go to the home's key store")
        listed = ok(self.devices.request({"op": "discover"}))["devices"]
        self.assertFalse([item for item in listed if item["address"].startswith("bfsim")], "not listed as a real device")
        self.assertTrue(next(item for item in listed if item["address"] == address)["key_known"], "the simulated one knows it")
        self.assertEqual(ok(self.devices.request({"op": "export_keys"}))["entries"], [])

    def test_a_device_with_a_new_ip_address_is_followed_there(self):
        self.addCleanup(setattr, real_adding, "NEW_IP_HEARD_SECONDS", real_adding.NEW_IP_HEARD_SECONDS)
        real_adding.NEW_IP_HEARD_SECONDS = 0.2  # read where simulated devices are moved (controller/real_adding.py)
        device_id = ok(self.simulate("gree", "Gree air conditioner", name="AC"))["device"]["id"]
        self.state(device_id, lambda item: item.get("online"))
        ip = lambda: self.devices.db.execute("SELECT ip FROM devices WHERE id = ?", (device_id,)).fetchone()["ip"]  # noqa: E731
        before = ip()
        self.assertTrue(before.startswith("198.51.100."))
        ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "new_ip"}))
        self.state(device_id, lambda item: item.get("online") is True and ip() != before, seconds=5)
        listed = ok(self.devices.request({"op": "discover"}))["devices"]
        self.assertFalse([item for item in listed if item["address"].startswith("sim-") and not item.get("simulated")],
                         "a simulated device is not listed as a real sighting")

    def test_a_tv_in_deep_standby_is_woken_over_cast(self):
        device_id = ok(self.simulate("androidtv", "Android TV / Google TV", name="TV"))["device"]["id"]
        self.state(device_id, lambda item: item.get("online"))
        ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "deep_standby"}))
        self.state(device_id, lambda item: item.get("online") is False)
        command = {"action": "capability", "params": {"channel": 1, "capability": "media", "set": {"on": True}}}
        self.assertTrue(self.run_command(device_id, **command)["ok"], "switched on while offline: woken over Cast")
        self.state(device_id, lambda item: item.get("online") is True and item.get("on") is True)
        tv = next(device for device in self.devices.sim.mocks.values() if hasattr(device, "woken"))
        self.assertEqual(tv.woken, 1)

    def test_a_tv_that_forgot_the_controller_is_paired_again_in_place(self):
        """ATV-19: the settings ask the TV for a code and take it; the same device links again (a wrong code first)."""
        device_id = ok(self.simulate("androidtv", "Android TV / Google TV", name="TV"))["device"]["id"]
        self.state(device_id, lambda item: item.get("online"))
        ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "forget_controller"}))
        self.state(device_id, lambda item: item.get("problem") == "not_paired" and item.get("online") is False)
        before = self.devices.settings({"device_id": device_id, "op": "get"})["data"]
        self.assertIn({"id": "tv_pair", "custom": True}, before["actions"])
        self.assertEqual((before["extra"]["tv_pair"]["problem"], before["extra"]["tv_pair"]["started"]), (True, False))
        refused = self.devices.settings({"device_id": device_id, "op": "action", "action": "tv_pair", "params": {"code": "8A3267"}})
        self.assertEqual((refused["ok"], refused["error"]), (False, "pairing_expired"), "no code asked for yet")
        started = ok(self.devices.settings({"device_id": device_id, "op": "action", "action": "tv_pair_start"}))
        code = started["extra"]["tv_pair"]["simulated_code"]
        self.assertTrue(started["extra"]["tv_pair"]["started"] and code)
        wrong = self.devices.settings({"device_id": device_id, "op": "action", "action": "tv_pair", "params": {"code": "000000"}})
        self.assertEqual((wrong["ok"], wrong["error"]), (False, "bad_code"))
        ok(self.devices.settings({"device_id": device_id, "op": "action", "action": "tv_pair_start"}))  # a new code asked
        ok(self.devices.settings({"device_id": device_id, "op": "action", "action": "tv_pair", "params": {"code": code.lower()}}))
        device = self.state(device_id, lambda item: item.get("online") is True and not item.get("problem"))
        self.assertEqual(device["name"], "TV", "the same device")
        command = {"action": "capability", "params": {"channel": 1, "capability": "media", "action": "key", "args": {"key": "home"}}}
        self.assertTrue(self.run_command(device_id, **command)["ok"])
        after = self.devices.settings({"device_id": device_id, "op": "get"})["data"]["extra"]["tv_pair"]
        self.assertEqual((after["problem"], after["started"]), (False, False))

    def test_a_real_hue_bridge_is_paired_with_its_button(self):
        from drivers.hue.mock import MockHueBridge
        mock = MockHueBridge(link_pressed=False)
        try:
            records = [("127.0.0.1", "Hue._hue._tcp.local", "TXT", {"bridgeid": "ECB5FAFFFE0A1B2C", "modelid": "BSB002"})]
            candidate = self.devices.host.driver("hue").discover({"mdns": {"ip": "127.0.0.1", "records": records}})
            self.devices._candidate(dict(candidate, ip=mock.address))
            listed = [item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item["driver"] == "hue"]
            self.assertEqual([(item["kind"], item.get("press_button")) for item in listed], [("lamp", True)])
            refused = self.devices.request({"op": "add", "address": "ecb5fafffe0a1b2c", "name": "Hue"})
            self.assertEqual((refused["ok"], refused["error"]), (False, "press_button"))
            mock.link_pressed = True
            added = ok(self.devices.request({"op": "add", "address": "ecb5fafffe0a1b2c", "name": "Hue"}))
            self.assertEqual(added["record"]["key"], mock.username, "the controller keeps the application key")
            device = self.state(added["device"]["id"], lambda item: item.get("online") and item.get("channels"))
            self.assertEqual(len(device["channels"]), 16)  # 12 + a MotionAware area + 3 gradient points
            self.assertNotIn(mock.username, json.dumps(self.devices.diagnostics({"device_id": added["device"]["id"]})))
            moved = real_devices.clean_record(ok(self.devices.request({"op": "export_record", "device_id": added["device"]["id"]}))["record"])
            self.assertEqual(moved["key"], mock.username, "it goes with the device to another controller")
        finally:
            mock.close()

    def test_a_real_shelly_is_found_added_and_switched(self):
        from drivers.shelly import protocol as shelly
        from drivers.shelly.mock import MockShelly
        mock = MockShelly()
        try:
            name = "shellyplus2pm-a8032ab1c2d3"
            records = [("127.0.0.1", shelly.SERVICE, "PTR", name + "." + shelly.SERVICE),
                       ("127.0.0.1", name + "." + shelly.SERVICE, "TXT", {"gen": "2", "app": "Plus2PM", "ver": "1.3.3"})]
            candidate = self.devices.host.driver("shelly").discover({"mdns": {"ip": "127.0.0.1", "records": records}})
            self.devices._candidate(dict(candidate, ip=mock.address))
            listed = [item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item["driver"] == "shelly"]
            self.assertEqual([(item["address"], item["kind"]) for item in listed], [(name, "switch")])
            added = ok(self.devices.request({"op": "add", "address": name, "name": "Kitchen"}))
            self.assertEqual(added["record"]["extra"]["app"], "Plus2PM", "the relays' model is kept with the device")
            device = self.state(added["device"]["id"], lambda item: item.get("online") and len(item.get("channels") or []) == 3)
            self.assertFalse(device["simulated"])
            command = {"action": "capability", "params": {"channel": 2, "capability": "switch", "set": {"on": True}}}
            self.assertTrue(self.run_command(added["device"]["id"], **command)["ok"])
            self.assertTrue(any(call == ("Switch.Set", {"id": 1, "on": True}) for call in mock.calls))
            moved = real_devices.clean_record(ok(self.devices.request({"op": "export_record", "device_id": added["device"]["id"]}))["record"])
            self.assertEqual((moved["address"], moved["extra"]["app"]), (name, "Plus2PM"), "it can move to another controller")
        finally:
            mock.close()

    def test_a_password_protected_shelly_is_added_with_its_password(self):
        from drivers.shelly import protocol as shelly
        from drivers.shelly.mock import MockShelly, MockShellyDevice
        mock = MockShelly(device=MockShellyDevice(kind="PlusI4", password="titok"))
        try:
            name = mock.device_info["id"]
            records = [("127.0.0.1", shelly.SERVICE, "PTR", name + "." + shelly.SERVICE),
                       ("127.0.0.1", name + "." + shelly.SERVICE, "TXT", {"gen": "2", "app": "PlusI4", "ver": "1.5.0"})]
            candidate = self.devices.host.driver("shelly").discover({"mdns": {"ip": "127.0.0.1", "records": records}})
            self.devices._candidate(dict(candidate, ip=mock.address))
            refused = self.devices.request({"op": "add", "address": name, "name": "Gombok"})
            self.assertEqual((refused["ok"], refused["error"]), (False, "auth_failed"), "the UI then asks for its password")
            wrong = self.devices.request({"op": "add", "address": name, "name": "Gombok", "key": "rossz"})
            self.assertEqual(wrong["error"], "auth_failed")
            added = ok(self.devices.request({"op": "add", "address": name, "name": "Gombok", "key": "titok"}))
            self.assertEqual(added["record"]["key"], "titok")
            device = self.state(added["device"]["id"], lambda item: item.get("online") and item.get("channels"))
            self.assertEqual([channel["name"] for channel in device["channels"]][:2], ["Door", "Input 2"])
            moved = real_devices.clean_record(ok(self.devices.request({"op": "export_record", "device_id": added["device"]["id"]}))["record"])
            self.assertEqual(moved["key"], "titok", "the password goes with it to another controller")
        finally:
            mock.close()

    def test_a_real_ecowitt_is_added_by_its_address(self):
        from drivers.ecowitt.mock import MockEcowitt
        mock = MockEcowitt(drift=False)
        try:
            offered = ok(self.devices.request({"op": "discover"}))["manual"]
            self.assertIn("ecowitt", [item["driver"] for item in offered])
            added = ok(self.devices.request({"op": "add", "driver": "ecowitt", "address": mock.address, "name": "Kert"}))
            device = self.state(added["device"]["id"], lambda item: item.get("online") and item.get("channels"))
            self.assertEqual(device["kind"], "weather_station")
            self.assertIn("sensor:temperature", [item["type"] for item in device["channels"][0]["capabilities"]])
            refused = self.devices.request({"op": "add", "driver": "ecowitt", "address": "127.0.0.1:1", "name": "Sehol"})
            self.assertEqual((refused["ok"], refused["error"]), (False, "unreachable"))
        finally:
            mock.close()

    def test_a_simulated_gree_unit_is_switched_by_its_mode(self):
        unit = ok(self.simulate("gree", "Gree air conditioner", name="Bedroom AC"))["device"]["id"]
        device = self.state(unit, lambda item: item.get("online") and item.get("channels"))
        self.assertEqual((device["kind"], device["on"]), ("climate", False))
        command = {"action": "capability", "params": {"channel": 1, "capability": "climate",
                                                      "set": {"mode": "heat", "target_temperature": 23}}}
        self.assertTrue(self.run_command(unit, **command)["ok"])
        device = self.state(unit, lambda item: item["channels"][0]["capabilities"][0]["state"]["mode"] == "heat")
        self.assertTrue(device["on"], "an air conditioner is on in any mode but off")
        self.assertEqual(device["channels"][0]["capabilities"][0]["state"]["target_temperature"], 23)

    def test_a_real_gree_unit_is_added_by_its_address(self):
        from drivers.gree.mock import KEY, MAC, MockGreeServer
        mock = MockGreeServer(gcm=True)
        try:
            self.assertIn("gree", [item["driver"] for item in ok(self.devices.request({"op": "discover"}))["manual"]])
            added = ok(self.devices.request({"op": "add", "driver": "gree", "address": mock.address, "name": "Living room"}))
            record = added["record"]
            self.assertEqual((record["address"], record["ip"], record["key"], record["extra"]), (MAC, mock.address, KEY, {"gcm": True}))
            device = self.state(added["device"]["id"], lambda item: item.get("online") and item.get("channels"))
            self.assertEqual((device["kind"], device["simulated"]), ("climate", False))
            command = {"action": "capability", "params": {"channel": 1, "capability": "climate", "set": {"mode": "cool"}}}
            self.assertTrue(self.run_command(added["device"]["id"], **command)["ok"])
            self.assertEqual((mock.device.columns["Pow"], mock.device.columns["Mod"]), (1, 1))
            again = ok(self.devices.request({"op": "add", "driver": "gree", "address": mock.address, "name": "Megint"}))
            self.assertEqual(again["device"]["id"], added["device"]["id"], "the same unit (MAC) once")
            moved = real_devices.clean_record(ok(self.devices.request({"op": "export_record", "device_id": added["device"]["id"]}))["record"])
            self.assertEqual((moved["address"], moved["key"], moved["extra"]), (MAC, KEY, {"gcm": True}))
        finally:
            mock.close()

    def test_a_real_gree_unit_is_found_added_with_one_click_and_followed_to_a_new_ip(self):
        from drivers._core.discovery import DiscoveryService
        from drivers.gree.mock import KEY, MAC, MockGreeServer
        mock = MockGreeServer(gcm=True)
        moved_to = None
        try:
            # The shared discovery's scan broadcast (here to the mock's own port): the unit answers, it is listed.
            finder = DiscoveryService([self.devices.host.driver("gree")], self.devices._candidate)
            finder.scan_udp(seconds=0.5, target=mock.address)
            listed = [item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item["driver"] == "gree"]
            self.assertEqual([(item["address"], item["ip"], item["kind"], item["key_known"], item["product"]) for item in listed],
                             [(MAC, mock.address, "climate", True, "Gree air conditioner (Pular)")])
            added = ok(self.devices.request({"op": "add", "address": MAC, "name": "Living room"}))
            record = added["record"]
            self.assertEqual((record["address"], record["key"], record["extra"]), (MAC, KEY, {"gcm": True}))
            unit = added["device"]["id"]
            device = self.state(unit, lambda item: item.get("online") and item.get("channels"))
            self.assertEqual(device["channels"][0]["capabilities"][0]["state"]["swing_mode"], "default")
            # The louvres.
            command = {"action": "capability", "params": {"channel": 1, "capability": "climate",
                                                          "set": {"swing_mode": "full_swing", "swing_horizontal_mode": "left"}}}
            self.assertTrue(self.run_command(unit, **command)["ok"])
            self.assertEqual((mock.device.columns["SwUpDn"], mock.device.columns["SwingLfRig"]), (1, 2))
            # The router gives the unit a new address: the next scan finds it by its MAC, the record follows.
            moved_to = MockGreeServer(device=mock.device)
            mock.close()
            finder.scan_udp(seconds=0.5, target=moved_to.address)
            row = self.devices.db.execute("SELECT ip FROM devices WHERE id = ?", (unit,)).fetchone()
            self.assertEqual(row["ip"], moved_to.address)
            command = {"action": "capability", "params": {"channel": 1, "capability": "climate", "set": {"mode": "heat"}}}
            self.assertTrue(self.run_command(unit, **command)["ok"])
            self.assertEqual(mock.device.columns["Mod"], 4, "commands reach it at the new address")
        finally:
            mock.close()
            if moved_to:
                moved_to.close()

    def test_a_simulated_baby_swing_starts_by_hand_and_stops(self):
        swing = ok(self.simulate("mamaroo", "4moms mamaRoo", name="Baby swing"))["device"]["id"]
        device = self.state(swing, lambda item: item.get("online") and item.get("channels"))
        self.assertEqual((device["kind"], device["on"]), ("baby_swing", False))
        command = lambda values: {"action": "capability", "params": {"channel": 1, "capability": "swing", "set": values}}
        self.assertTrue(self.run_command(swing, **command({"moving": True, "pattern": "motion_5", "speed": 2}))["ok"])
        device = self.state(swing, lambda item: item["channels"][0]["capabilities"][0]["state"]["moving"] is True)
        self.assertEqual((device["on"], device["channels"][0]["capabilities"][0]["state"]["pattern"]), (True, "motion_5"))
        self.assertTrue(self.run_command(swing, **command({"moving": False}))["ok"])
        self.state(swing, lambda item: item["channels"][0]["capabilities"][0]["state"]["moving"] is False)

    def test_a_real_baby_swing_is_found_added_with_one_click_and_controlled(self):
        from drivers.mamaroo.driver import MamarooDriver
        from drivers.mamaroo.mock import MockMamarooConnection, MockSwing
        swing = MockSwing()
        # The controller's Bluetooth (here: the mock swing in its place), as the driver host has it on a Mac.
        driver = self.devices.host.add(MamarooDriver(connection_factory=lambda address: MockMamarooConnection(address, swing)))
        driver.on_update = self.devices._pushed
        address = "0A1B2C3D-4E5F-4061-8273-94A5B6C7D8E9"
        self.devices._candidate(driver.discover({"ble": {"address": address, "local_name": "Blimp1.0", "rssi": -66}}))
        listed = [item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item["driver"] == "mamaroo"]
        self.assertEqual([(item["address"], item["kind"], item["key_known"], item["product"]) for item in listed],
                         [(address, "baby_swing", True, "4moms mamaRoo")])
        added = ok(self.devices.request({"op": "add", "address": address, "name": "Baby swing"}))
        self.assertEqual((added["record"]["address"], added["record"]["key"]), (address, ""))
        device = self.state(added["device"]["id"], lambda item: item.get("online") and item.get("channels"))
        self.assertFalse(device["simulated"])
        command = {"action": "capability", "params": {"channel": 1, "capability": "swing", "set": {"on": True, "sound": True, "track": "track_4"}}}
        self.assertTrue(self.run_command(added["device"]["id"], **command)["ok"])
        self.assertEqual((swing.power, swing.sound, swing.track), (True, True, 4))
        moved = real_devices.clean_record(ok(self.devices.request({"op": "export_record", "device_id": added["device"]["id"]}))["record"])
        self.assertEqual((moved["address"], moved["kind"]), (address, "baby_swing"), "it can move to another controller")
        with self.assertRaises(real_devices.DeviceError):
            real_devices.clean_record(dict(moved, address="not a bluetooth address"))

    def test_a_real_key_finder_is_found_stays_visible_on_refresh_and_beeps(self):
        from drivers.itag.driver import ItagDriver
        from drivers.itag.mock import MockItagConnection, MockTag
        tag = MockTag()
        driver = self.devices.host.add(ItagDriver(connection_factory=lambda address: MockItagConnection(address, tag)))
        driver.on_update = self.devices._pushed
        address = "1A2B3C4D-5E6F-4071-8293-A4B5C6D7E8F9"
        self.devices._candidate(driver.discover({"ble": {"address": address, "local_name": "iTAG            ", "rssi": -70}}))
        # A fresh listen (the dialog's Refresh) runs no Bluetooth search: a tag heard a moment ago is still in range.
        listed = [item for item in ok(self.devices.request({"op": "discover", "listen": 1}))["devices"] if item["driver"] == "itag"]
        self.assertEqual([(item["address"], item["kind"], item["visible"], item.get("ble")) for item in listed],
                         [(address, "key_finder", True, True)])
        added = ok(self.devices.request({"op": "add", "address": address, "name": "Kulcs"}))
        self.state(added["device"]["id"], lambda item: item.get("online") and item.get("channels"))
        command = {"action": "capability", "params": {"channel": 2, "capability": "binary", "set": {"value": True}}}
        self.assertTrue(self.run_command(added["device"]["id"], **command)["ok"])
        self.assertEqual(tag.alert, "high")

    def test_unknown_drivers_models_and_names_are_refused(self):
        self.assertEqual(self.simulate("zigbee", "Bridge")["error"], "unknown_driver")
        self.assertEqual(self.simulate("shelly", "Shelly Plus 99")["error"], "unknown_model")
        self.assertEqual(self.simulate("shelly", "Shelly Plus 1", name=" ")["error"], "invalid_name")
        self.assertEqual(self.devices.request({"op": "simulate", "driver": "shelly"})["error"], "invalid_name")
        self.assertEqual(self.simulate("shelly", "Shelly Plus 1", protected="yes")["error"], "invalid_request")

    def test_removing_stops_the_mock(self):
        device_id = ok(self.simulate("shelly", "Shelly Plus 1"))["device"]["id"]
        self.state(device_id)
        address = self.devices.db.execute("SELECT address FROM devices WHERE id = ?", (device_id,)).fetchone()[0]
        self.assertIn(address, self.devices.sim.mocks)
        ok(self.devices.request({"op": "remove", "device_id": device_id}))
        self.assertNotIn(address, self.devices.sim.mocks)
        self.assertFalse(self.devices.sim.host.driver("shelly")._links, "its link is gone too")

    def test_a_restart_keeps_the_device_with_a_fresh_mock(self):
        device_id = ok(self.simulate("shelly", "Shelly Plus 2PM", name="Kitchen"))["device"]["id"]
        self.state(device_id)
        again = controller(self.folder.name, "a")
        try:
            device = next(item for item in again.snapshot() if item["id"] == device_id)
            self.assertEqual((device["name"], device["simulated"]), ("Kitchen", True))
            deadline = time.time() + 5
            while "channels" not in device and time.time() < deadline:
                time.sleep(0.02)
                device = next(item for item in again.snapshot() if item["id"] == device_id)
            self.assertEqual(len(device["channels"]), 3, "two relays and the device's own channel")
        finally:
            for item in again.snapshot():
                address = again.db.execute("SELECT address FROM devices WHERE id = ?", (item["id"],)).fetchone()[0]
                again.sim.forget(item["id"], address)
            again.close()

    def test_settings_and_diagnostics_say_simulated(self):
        device_id = ok(self.simulate("tuya", "Tuya Wi-Fi smart plug (type A)"))["device"]["id"]
        self.state(device_id)
        settings = self.devices.settings({"op": "get", "device_id": device_id})["data"]
        self.assertEqual(settings["connection"]["protocol"], "simulated")
        self.assertTrue(settings["extra"]["simulated"])
        report = ok(self.devices.request({"op": "diagnostics", "device_id": device_id}))
        self.assertTrue(report["simulated"])
        self.assertEqual(report["driver_report"]["driver"], "tuya")

    def test_the_record_moves_with_its_driver_fields(self):
        device_id = ok(self.simulate("shelly", "Shelly Plus 1PM"))["device"]["id"]
        record = ok(self.devices.request({"op": "export_record", "device_id": device_id}))["record"]
        self.assertEqual((record["simulated"], record["extra"]["app"]), (True, "Plus1PM"))
        self.assertEqual(real_devices.clean_record(record)["extra"], {"app": "Plus1PM", "channel_names": {}})
        for broken in (dict(record, address="192.168.0.5"), dict(record, kind="lamp"),
                       dict(record, extra={"key": "x"}), dict(record, driver="hue")):
            with self.assertRaises(real_devices.DeviceError):
                real_devices.clean_record(broken)

    # ---- the simulated network: found by the discovery, added through the driver's own pairing --------------

    def place(self, driver, model, **fields):
        address = ok(self.devices.request({"op": "simulate_place", "driver": driver, "model": model, **fields}))["address"]
        found = [item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item["address"] == address]
        self.assertEqual(len(found), 1, "listed among the found devices")
        self.assertTrue(found[0]["simulated"] and found[0]["visible"])
        return address, found[0]

    def add(self, address, **fields):
        return self.devices.request({"op": "add", "address": address, "name": "Found", **fields})

    def test_a_placed_tuya_plug_needs_its_own_key(self):
        address, found = self.place("tuya", "Tuya Wi-Fi smart plug (generic)")
        self.assertFalse(found["key_known"])
        self.assertEqual(len(found["hints"]["key"]), 16)
        self.assertEqual(self.add(address)["error"], "key_required")
        self.assertEqual(self.add(address, key="0123456789abcdef")["error"], "wrong_key")
        device_id = ok(self.add(address, key=found["hints"]["key"]))["device"]["id"]
        device = self.state(device_id, ready=lambda item: item.get("online") and "channels" in item)
        self.assertTrue(device["simulated"])
        self.assertNotIn(address, [item["address"] for item in ok(self.devices.request({"op": "discover"}))["devices"]
                                   if item.get("simulated")], "no longer waiting on the network")
        # The plug's own button: the change shows (it pushes it).
        before = device["on"]
        ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "button"}))
        self.state(device_id, ready=lambda item: item["on"] is not before)

    def test_a_placed_protected_shelly_asks_for_its_password(self):
        address, found = self.place("shelly", "Shelly Plus 2PM", password="titok")
        self.assertEqual(found["hints"], {"password": "titok"})
        self.assertEqual(self.add(address)["error"], "auth_failed")
        self.assertEqual(self.add(address, key="rossz")["error"], "auth_failed")
        device_id = ok(self.add(address, key="titok"))["device"]["id"]
        device = self.state(device_id, ready=lambda item: item.get("online") and "channels" in item)
        self.assertEqual(len(device["channels"]), 3)

    def test_a_placed_hue_bridge_waits_for_its_button(self):
        address, found = self.place("hue", "Philips Hue Bridge")
        self.assertTrue(found["press_button"])
        self.assertEqual(self.add(address)["error"], "press_button")
        ok(self.devices.request({"op": "simulate_event", "address": address, "action": "link_button"}))
        device_id = ok(self.add(address))["device"]["id"]
        device = self.state(device_id, ready=lambda item: item.get("online") and "channels" in item)
        self.assertGreater(len(device["channels"]), 1, "its lamps, read with the application key it gave")

    def test_a_placed_gree_unit_is_bound_for_its_own_key(self):
        address, _ = self.place("gree", "Gree air conditioner")
        device_id = ok(self.add(address))["device"]["id"]
        self.state(device_id, ready=lambda item: item.get("online") and "channels" in item)
        row = self.devices.db.execute("SELECT key FROM devices WHERE id = ?", (device_id,)).fetchone()
        self.assertEqual(row[0], self.devices.sim.mocks[address].key, "the key the unit gave when bound")

    def test_a_placed_tv_shows_its_code(self):
        address, found = self.place("androidtv", "Android TV / Google TV")
        self.assertTrue(found["pairing"])
        self.assertEqual(self.add(address)["error"], "pairing_required")
        started = ok(self.devices.request({"op": "pair_start", "address": address}))
        self.assertEqual(started["simulated_code"], found["hints"]["code"])
        device_id = ok(self.devices.request({"op": "pair_finish", "address": address, "code": started["simulated_code"],
                                             "name": "Living room TV"}))["device"]["id"]
        self.state(device_id, ready=lambda item: item.get("online") and "channels" in item)

    def test_the_one_click_kinds_are_added_from_the_network(self):
        for driver, model in (("cast", "Google Cast speaker"), ("triones", "Triones RGB LED strip"),
                              ("mamaroo", "4moms mamaRoo")):
            address, found = self.place(driver, model)
            self.assertTrue(found["key_known"])
            device_id = ok(self.add(address))["device"]["id"]
            self.state(device_id)

    def test_a_placed_device_can_be_taken_off_the_network(self):
        address, _ = self.place("cast", "Google Cast speaker")
        ok(self.devices.request({"op": "simulate_unplace", "address": address}))
        self.assertEqual(self.add(address)["error"], "invalid_address")
        self.assertEqual(self.devices.request({"op": "simulate_place", "driver": "tuya", "model": "missing"})["error"], "unknown_model")
        self.assertEqual(self.devices.request({"op": "simulate_place", "driver": "tuya", "model": "Tuya Wi-Fi smart plug (generic)",
                                               "password": "x"})["error"], "invalid_password")

    # ---- "Simulation": what a person does at the device ------------------------------------------------------

    def test_a_shelly_button_press_becomes_its_channels_event(self):
        device_id = ok(self.simulate("shelly", "Shelly Plus i4"))["device"]["id"]
        device = self.state(device_id)
        self.assertIn("press:2:double_push", [item["id"] for item in device["simulations"]])
        ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "press:2:double_push"}))
        event = lambda item: next((capability["state"] for channel in item["channels"] for capability in channel["capabilities"]
                                   if capability["type"] == "event" and capability["state"].get("count")), None)
        device = self.state(device_id, ready=lambda item: event(item) is not None)
        self.assertEqual((event(device)["event"], event(device)["count"]), ("double_push", 1))

    def test_a_relay_switched_at_the_wall_and_a_cut_power(self):
        device_id = ok(self.simulate("shelly", "Shelly Plus 2PM"))["device"]["id"]
        device = self.state(device_id, ready=lambda item: item.get("online") and "channels" in item)
        relay = lambda item: item["channels"][0]["capabilities"][0]["state"]["on"]
        before = relay(device)
        ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "toggle:0"}))
        self.state(device_id, ready=lambda item: relay(item) is not before)
        ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "power_cut"}))
        device = self.state(device_id, ready=lambda item: item["online"] is False)
        self.assertIn("power_back", [item["id"] for item in device["simulations"]])
        ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "power_back"}))
        self.state(device_id, ready=lambda item: item["online"] is True)

    def test_the_swing_panel_starts_it_by_hand(self):
        device_id = ok(self.simulate("mamaroo", "4moms mamaRoo"))["device"]["id"]
        self.state(device_id)
        for action in ("power", "motion"):
            ok(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": action}))
        swing = lambda item: item["channels"][0]["capabilities"][0]["state"]
        self.state(device_id, ready=lambda item: swing(item).get("moving") is True)

    def test_a_simulated_range_extenders_client_shows_on_the_simulated_network(self):
        extender = ok(self.simulate("shelly", "Shelly Plus 2PM"))["device"]["id"]
        self.state(extender, ready=lambda item: item.get("online") and "channels" in item)
        ok(self.devices.request({"op": "simulate_event", "device_id": extender, "action": "extender_join"}))
        found = [item for item in ok(self.devices.request({"op": "discover"}))["devices"] if item.get("simulated")]
        self.assertEqual(len(found), 1)
        self.assertRegex(found[0]["address"], r"^sim-[0-9a-f]{12}:8001$", "reached at the extender's port")
        client = ok(self.add(found[0]["address"]))["device"]["id"]
        self.state(client, ready=lambda item: item.get("online") and "channels" in item)

    def test_simulated_gen1_and_battery_devices(self):
        relay = ok(self.simulate("shelly", "Shelly 2.5 (Gen1)"))["device"]["id"]
        device = self.state(relay, ready=lambda item: item.get("online") and "channels" in item)
        self.assertEqual(device["channels"][0]["name"], "Kitchen")
        self.assertTrue(self.run_command(relay, action="capability", params={"channel": 2, "capability": "switch", "set": {"on": True}})["ok"])
        self.state(relay, ready=lambda item: item["channels"][1]["capabilities"][0]["state"]["on"] is True)
        door = ok(self.simulate("shelly", "Shelly Door/Window 2 (Gen1)"))["device"]["id"]
        self.state(door, ready=lambda item: item.get("online") and "channels" in item)
        address = self.devices.db.execute("SELECT address FROM devices WHERE id = ?", (door,)).fetchone()[0]
        self.devices.sim.mocks[address].awake_until = 0  # it went to sleep
        ok(self.devices.request({"op": "simulate_event", "device_id": door, "action": "door"}))
        contact = lambda item: item["channels"][0]["capabilities"][0]["state"]["value"]
        device = self.state(door, ready=lambda item: contact(item) is True)
        self.assertTrue(device["online"], "a sleeping sensor stays online by what it told last")

    def test_logging_out_of_a_makers_account_logs_out_each_device_on_it(self):
        """XMC-32: a Xiaomi account logged out of in one camera's settings: every camera here on the account loses
        it (it is given again in its settings) and the driver drops the login; the account's last device removed
        logs out too."""
        first = ok(self.simulate("xiaomi", "Xiaomi Smart Camera C200", name="First"))["device"]["id"]
        second = ok(self.simulate("xiaomi", "Xiaomi Mi 360° Camera (1080p)", name="Second"))["device"]["id"]
        self.state(first, lambda device: device.get("online"))
        driver = self.devices.sim.host.driver("xiaomi")
        account = ok(self.devices.settings({"op": "get", "device_id": first}))["extra"]["account"]
        self.assertTrue(account["given"])
        self.assertEqual([item["id"] for item in account["devices"]], [first, second])
        name = account["hints"]["account_email"].lower()
        self.assertIsNotNone(driver.kept.get("account", name), "the login is kept while it is used")
        data = ok(self.devices.settings({"op": "action", "action": "account_logout", "device_id": first}))
        self.assertEqual(sorted(data["extra"]["logged_out"]), sorted([first, second]))
        for device_id in (first, second):
            account = ok(self.devices.settings({"op": "get", "device_id": device_id}))["extra"]["account"]
            self.assertFalse(account["given"])
            self.assertNotIn("devices", account)
        self.assertIsNone(driver.kept.get("account", name))
        self.assertIsNone(driver.kept.get("camera", first), "its cloud id and token came from the account")
        self.assertEqual(self.state(first, lambda device: device.get("problem") == "auth_failed")["online"], False)
        self.assertEqual(self.devices.settings({"op": "action", "action": "account_logout", "device_id": first})["error"],
                         "no_account")
        hints = account["hints"]
        data = ok(self.devices.settings({"op": "action", "action": "account", "device_id": first,
                                         "params": {"username": hints["account_email"], "password": hints["account_password"]}}))
        # Given again on one camera: the other one logged out with it takes it back too.
        self.assertEqual(data["extra"]["account_shared"], [second])
        self.assertTrue(ok(self.devices.settings({"op": "get", "device_id": second}))["extra"]["account"]["given"])
        self.state(first, lambda device: device.get("online"))
        self.state(second, lambda device: device.get("online") and not device.get("problem"))
        self.assertIsNotNone(driver.kept.get("account", name))
        ok(self.devices.request({"op": "remove", "device_id": first}))
        self.assertIsNotNone(driver.kept.get("account", name), "the other camera still uses it")
        ok(self.devices.request({"op": "remove", "device_id": second}))
        self.assertIsNone(driver.kept.get("account", name), "its account's last device here: logged out")
        tapo = ok(self.simulate("tapo", "Tapo P100/P105 smart plug"))["device"]["id"]
        data = ok(self.devices.settings({"op": "action", "action": "account_logout", "device_id": tapo}))
        self.assertEqual(data["extra"]["logged_out"], [tapo], "another maker's account: its own devices only")

    def test_unknown_simulated_events_are_refused(self):
        device_id = ok(self.simulate("tuya", "Tuya Wi-Fi smart plug (generic)"))["device"]["id"]
        self.state(device_id)
        self.assertEqual(self.devices.request({"op": "simulate_event", "device_id": device_id, "action": "x"})["error"], "unknown_action")
        self.assertEqual(self.devices.request({"op": "simulate_event", "device_id": "d-000000000000", "action": "button"})["error"],
                         "unknown_device")


class SimulatedHandoverTest(unittest.TestCase):
    """A simulated device goes from controller a to b through the central's directory, like a real one."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.controllers = {"a": controller(self.folder.name, "a"), "b": controller(self.folder.name, "b")}
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.db.executescript("""
            CREATE TABLE edges (id TEXT PRIMARY KEY, seen REAL, devices TEXT NOT NULL);
            CREATE TABLE device_settings (target TEXT, device_id TEXT, name TEXT, room_id TEXT, PRIMARY KEY (target, device_id));
            CREATE TABLE widget_layout (target TEXT, device_id TEXT, size TEXT, PRIMARY KEY (target, device_id));
            CREATE TABLE user_widget_layout (user_id TEXT, target TEXT, device_id TEXT, size TEXT, PRIMARY KEY (user_id, target, device_id));
            CREATE TABLE camera_layout (target TEXT, device_id TEXT, layout TEXT, PRIMARY KEY (target, device_id));
            CREATE TABLE user_camera_layout (user_id TEXT, target TEXT, device_id TEXT, layout TEXT, PRIMARY KEY (user_id, target, device_id));
            CREATE TABLE grants (user_id TEXT, target TEXT, device_id TEXT DEFAULT '', level TEXT, granted_by TEXT, granted_at REAL,
                PRIMARY KEY (user_id, target, device_id));
            CREATE TABLE access_requests (id TEXT, user_id TEXT, target TEXT, device_id TEXT, status TEXT);
            CREATE TABLE commands (id TEXT, edge_id TEXT, device_id TEXT, status TEXT);
            CREATE TABLE scenes (id TEXT, name TEXT, actions TEXT);
            CREATE TABLE automations (id TEXT, name TEXT, trigger TEXT, actions TEXT);
            INSERT INTO edges VALUES ('a', 0, '[]'), ('b', 0, '[]');
        """)
        automations = Automations.__new__(Automations)
        automations.db, automations.lock = self.db, self.lock
        users = type("Users", (), {"users": staticmethod(lambda: [])})
        key = Fernet(Fernet.generate_key())
        self.directory = DeviceDirectory(self.db, self.lock, self.ask, automations, users, lambda: None, lambda: key,
                                         lambda: {name: {"name": name.upper(), "online": True} for name in self.controllers},
                                         log=lambda text: None)
        self.directory.initialize()

    def tearDown(self):
        for devices in self.controllers.values():
            for device in devices.snapshot():
                devices.request({"op": "remove", "device_id": device["id"]})
            with devices.lock:  # not under a background read (a closed connection mid-query crashes SQLite)
                devices.close()
        self.db.close()
        self.folder.cleanup()

    def ask(self, target, message, timeout=6):
        return self.controllers[target].request(message), None

    def test_added_by_the_central_and_handed_over(self):
        device_id = self.directory.simulate("a", {"driver": "shelly", "model": "Shelly Plus 2PM", "name": "Kitchen"})["device"]["id"]
        self.assertEqual(self.directory.owner(device_id), "a")
        preview = self.directory.preview("a", device_id)
        self.assertEqual([(item["target"], item["eligible"]) for item in preview["candidates"]], [("b", True)])
        self.directory.hand_over("a", device_id, "b")
        self.assertTrue(self.controllers["b"].owns(device_id))
        row = self.controllers["b"].db.execute("SELECT simulated, extra FROM devices WHERE id = ?", (device_id,)).fetchone()
        self.assertEqual((row["simulated"], '"app": "Plus2PM"' in row["extra"]), (1, True))

    def test_the_central_tells_why_it_was_refused(self):
        with self.assertRaises(Exception) as caught:
            self.directory.simulate("a", {"driver": "shelly", "model": "nincs ilyen", "name": "X"})
        self.assertEqual(getattr(caught.exception, "code", None), "unknown_model")


if __name__ == "__main__":
    unittest.main()
