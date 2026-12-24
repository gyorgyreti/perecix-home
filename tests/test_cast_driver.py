"""The Google Cast driver against a simulated device speaking the real CASTV2 messages over TLS."""

import json
import socket
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core import protobuf  # noqa: E402
from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.cast import protocol  # noqa: E402
from drivers.cast.driver import CastDriver  # noqa: E402
from drivers.cast.mock import MockCast  # noqa: E402

FIXTURE = json.loads((ROOT / "drivers" / "cast" / "fixtures" / "messages.json").read_text(encoding="utf-8"))
MEMBERS = [{"id": "0f1e2d3c4b5a69788796a5b4c3d2e1f0", "name": "Living room", "volume": 40},
           {"id": "1a2b3c4d5e6f708192a3b4c5d6e7f809", "name": "Kitchen", "volume": 25}]


def until(check, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


class CastProtocolTest(unittest.TestCase):
    def test_protobuf_round_trip(self):
        data = protobuf.encode({1: 0, 2: "sender", 6: "{}", 7: b"\x00\x01", 8: 300})
        fields = protobuf.decode(data)
        self.assertEqual(protobuf.first(fields, 1), 0)
        self.assertEqual(protobuf.text(protobuf.first(fields, 2)), "sender")
        self.assertEqual(protobuf.first(fields, 8), 300)

    def test_frames_split_anywhere(self):
        data = protocol.frame(protocol.NS["receiver"], {"type": "GET_STATUS", "requestId": 4}) + \
            protocol.frame(protocol.NS["tp.heartbeat"], {"type": "PING"})
        messages, rest = protocol.read_frames(data[:7])
        self.assertEqual((messages, rest), ([], data[:7]))
        messages, rest = protocol.read_frames(data)
        self.assertEqual(rest, b"")
        self.assertEqual([(item[2], item[3]["type"]) for item in messages],
                         [(protocol.NS["receiver"], "GET_STATUS"), (protocol.NS["tp.heartbeat"], "PING")])

    def test_mdns_gives_the_speaker_and_the_group_it_leads(self):
        records = [tuple(item[:3]) + (tuple(item[3]) if item[2] == "SRV" else item[3],) for item in FIXTURE["mdns"]]
        devices, tv = protocol.from_mdns(records)
        self.assertFalse(tv)
        self.assertEqual([(item["id"], item["port"], item["class"]) for item in devices], [
            ("0f1e2d3c4b5a69788796a5b4c3d2e1f0", 8009, "speaker"), ("aa11bb22cc33dd44ee55ff6677889900", 32187, "group")])
        self.assertEqual(devices[0]["name"], "Living room speaker")
        records.append(("192.168.1.30", "_androidtvremote2._tcp.local", "PTR", "TV._androidtvremote2._tcp.local"))
        self.assertTrue(protocol.from_mdns(records)[1], "an Android TV is the other driver's")

    def test_statuses(self):
        receiver = protocol.receiver_status(FIXTURE["receiver_status"])
        self.assertEqual((receiver["volume"], receiver["muted"], receiver["app"], receiver["transport_id"], receiver["media"]),
                         (35, False, "Spotify", "web-5", True))
        media = protocol.media_status(FIXTURE["media_status"])
        self.assertEqual((media["playback"], media["title"], media["artist"], media["album"], media["duration"]),
                         ("playing", "Evening jazz", "Demo radio", "Tuning in", 214.5))
        self.assertEqual(media["image"], "https://example.invalid/cover.jpg")
        self.assertTrue({"pause", "seek", "next", "previous"} <= set(media["supported"]))
        self.assertEqual(protocol.media_status({"status": []})["playback"], "idle")
        members = protocol.multizone_status(FIXTURE["multizone_status"])
        self.assertEqual([(item["name"], item["volume"], item["muted"]) for item in members],
                         [("Living room speaker", 40, False), ("Kitchen speaker", 25, True)])

    def test_classes_and_loads(self):
        self.assertEqual(protocol.device_class("Google Cast Group", "0"), "group")
        self.assertEqual(protocol.device_class("Google Nest Hub", "0"), "display")
        self.assertEqual(protocol.device_class("Chromecast", None), "tv")
        self.assertEqual(protocol.device_class("Chromecast Audio", "4"), "speaker")
        self.assertEqual(protocol.device_class("Some speaker", "5"), "tv")
        self.assertEqual(protocol.load_request("http://radio.invalid/live")["media"]["streamType"], "LIVE")
        self.assertEqual(protocol.load_request("http://x.invalid/a.mp3", "A")["media"]["metadata"]["title"], "A")


class CastDriverTest(unittest.TestCase):
    def setUp(self):
        self.mock = MockCast(playing=True, volume=35)
        self.driver = CastDriver()
        self.updates = []
        self.driver.on_update = self.updates.append
        self.device = {"id": "d-cast", "name": "Living room speaker", "ip": self.mock.address, "class": "speaker"}
        self.driver.setup(self.device)
        self.assertTrue(until(lambda: self.media().get("title")), "the link opened and the media status came")

    def tearDown(self):
        self.driver.forget(self.device["id"])
        self.mock.close()

    def media(self, device=None):
        return self.driver.read_state(device or self.device).channels[0].capabilities[0].state

    def run_command(self, command, channel=1, device=None):
        return self.driver.execute(device or self.device, Address((device or self.device)["id"], channel, "media"), command)

    def test_what_plays_is_reported(self):
        model = self.driver.read_state(self.device)
        self.assertTrue(model.online)
        item = model.channels[0].capabilities[0]
        self.assertEqual(item.device_class, "speaker")
        self.assertEqual((item.state["on"], item.state["volume"], item.state["playback"], item.state["title"],
                          item.state["artist"], item.state["app"]),
                         (True, 35, "playing", "Evening jazz", "Demo radio", "Media player"))
        self.assertIn("next", item.options["supported"])
        self.assertTrue(self.updates, "the device's push reached the controller")

    def test_volume_mute_and_live_volume(self):
        self.run_command({"set": {"volume": 60}})
        self.assertEqual(self.mock.volume, 60)
        self.assertEqual(self.media()["volume"], 60, "the answer is the new status")
        self.run_command({"set": {"muted": True}})
        self.assertTrue(self.mock.muted)
        self.driver.live_write(self.device, Address("d-cast", 1, "media"), {"volume": 15})
        self.assertTrue(until(lambda: self.mock.volume == 15))

    def test_playback(self):
        self.run_command({"action": "pause", "args": {}})
        self.assertEqual(self.media()["playback"], "paused")
        self.run_command({"action": "play", "args": {}})
        self.assertEqual(self.media()["playback"], "playing")
        self.run_command({"action": "next", "args": {}})
        self.assertEqual(self.media()["title"], "Morning coffee")
        self.run_command({"action": "previous", "args": {}})
        self.assertEqual(self.media()["title"], "Evening jazz")
        self.run_command({"action": "pause", "args": {}})
        self.run_command({"action": "seek", "args": {"position": 100}})
        self.assertEqual(self.media()["position"], 100.0)

    def test_a_command_while_the_link_opens_again(self):
        """The link broke while it plays: a pause meanwhile waits for it to open again (not "nothing plays")."""
        link = self.driver.setup(self.device)
        link._sock.shutdown(socket.SHUT_RDWR)  # as if the network had broken for a moment
        self.assertTrue(until(lambda: not link.available))
        self.run_command({"action": "pause", "args": {}})
        self.assertEqual(self.mock.media["state"], "PAUSED")

    def test_a_pushed_change_from_another_sender(self):
        before = len(self.updates)
        other = CastDriver()
        twin = dict(self.device, id="d-twin")
        other.setup(twin)
        try:
            self.assertTrue(until(lambda: other.read_state(twin).online))
            other.execute(twin, Address("d-twin", 1, "media"), {"set": {"volume": 77}})
            self.assertTrue(until(lambda: self.media()["volume"] == 77), "the first link heard it by itself")
            self.assertGreater(len(self.updates), before)
        finally:
            other.forget("d-twin")

    def test_playing_a_url_and_stopping(self):
        self.run_command({"action": "play_media", "args": {"url": "http://radio.invalid/live", "title": "Radio"}})
        state = self.media()
        self.assertEqual((state["title"], state["playback"], state["duration"]), ("Radio", "playing", None))
        self.assertNotIn("next", self.driver.read_state(self.device).channels[0].capabilities[0].options["supported"])
        with self.assertRaises(DriverError) as caught:
            self.run_command({"action": "next", "args": {}})
        self.assertEqual(caught.exception.code, "unsupported")
        with self.assertRaises(DriverError):
            self.run_command({"action": "play_media", "args": {"url": "file:///etc/passwd", "title": ""}})
        self.run_command({"set": {"on": False}})
        self.assertTrue(until(lambda: self.media()["on"] is False))
        self.assertIsNone(self.mock.app)

    def test_a_title_and_a_picture_with_the_address(self):
        """CAST-16: play_media takes a picture (its address) too; left out (as saved before), it plays without one."""
        self.run_command({"action": "play_media", "args": {"url": "http://radio.invalid/live", "title": "Radio",
                                                            "image": "https://radio.invalid/logo.png"}})
        state = self.media()
        self.assertEqual((state["title"], state["image"]), ("Radio", "https://radio.invalid/logo.png"))
        self.run_command({"action": "play_media", "args": {"url": "http://radio.invalid/other", "title": "Another"}})
        self.assertEqual((self.media()["title"], self.media()["image"]), ("Another", None))
        with self.assertRaises(DriverError) as caught:
            self.run_command({"action": "play_media", "args": {"url": "http://radio.invalid/live", "title": "",
                                                                "image": "javascript:alert(1)"}})
        self.assertEqual(caught.exception.code, "invalid_value")
        with self.assertRaises(DriverError):
            self.run_command({"action": "play_media", "args": {"url": "http://radio.invalid/live", "image": ""}})

    def test_the_controllers_own_sound(self):
        import urllib.request

        from drivers.cast import chime
        self.run_command({"action": "play_media", "args": {"url": "chime:doorbell", "title": ""}})
        state = self.media()
        self.assertEqual((state["title"], state["playback"]), ("Doorbell", "playing"))
        url = self.mock.media["url"]
        self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/chime/doorbell\.wav$")
        with urllib.request.urlopen(url, timeout=5) as answer:
            data = answer.read()
        self.assertEqual((data[:4], data[8:12]), (b"RIFF", b"WAVE"), "a WAV the device can fetch")
        self.assertGreater(len(data), chime.RATE)  # about a second of sound
        with self.assertRaises(DriverError):
            self.run_command({"action": "play_media", "args": {"url": "chime:nope", "title": ""}})
        self.driver._chimes.close()

    def test_an_announcement_the_central_sent(self):
        """CAST-13: a clip the central made (edge.py "media_clip") is served to the device, then forgotten."""
        import urllib.request

        from drivers._core import clips
        clips.clear()
        clip_id = "0123456789abcdef0123456789abcdef"
        clips.put(clip_id, b"RIFF....WAVEfmt fake")
        self.run_command({"action": "play_media", "args": {"url": "clip:" + clip_id, "title": "Dinner is ready"}})
        self.assertEqual((self.media()["title"], self.media()["playback"]), ("Dinner is ready", "playing"))
        url = self.mock.media["url"]
        self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/clip/%s\.wav$" % clip_id)
        with urllib.request.urlopen(url, timeout=5) as answer:
            self.assertEqual((answer.read(), answer.headers["Content-Type"]), (b"RIFF....WAVEfmt fake", "audio/wav"))
        self.run_command({"action": "play_media", "args": {"url": "clip:" + clip_id, "title": ""}})
        self.assertEqual(self.media()["title"], "Announcement")
        clips.clear()
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(url, timeout=5)
        with self.assertRaises(DriverError) as caught:  # gone (older than a few minutes): said so
            self.run_command({"action": "play_media", "args": {"url": "clip:" + clip_id, "title": ""}})
        self.assertEqual(caught.exception.code, "invalid_value")
        self.driver._chimes.close()

    def test_wrong_commands(self):
        for command in ({"action": "key", "args": {"key": "home"}}, {"action": "launch", "args": {"app": "youtube"}}):
            with self.assertRaises(DriverError):
                self.run_command(command)
        with self.assertRaises(DriverError):
            self.run_command({"set": {"volume": 101}})
        self.run_command({"set": {"on": False}})
        self.assertTrue(until(lambda: self.media()["on"] is False))
        with self.assertRaises(DriverError) as caught:
            self.run_command({"set": {"on": True}})
        self.assertEqual(caught.exception.code, "unsupported", "a speaker is switched on by casting to it")

    def test_offline_and_back(self):
        self.mock.close()
        self.assertTrue(until(lambda: not self.driver.read_state(self.device).online, 8))
        self.assertEqual(self.driver.read_state(self.device).problem, "unreachable")
        with self.assertRaises(DriverError):
            self.run_command({"set": {"volume": 10}})

    def test_finding_and_adding(self):
        records = [tuple(item[:3]) + (tuple(item[3]) if item[2] == "SRV" else item[3],) for item in FIXTURE["mdns"]]
        found = self.driver.discover({"mdns": {"ip": "192.168.1.30", "records": records}})
        self.assertEqual([item["ip"] for item in found], ["192.168.1.30", "192.168.1.30:32187"])
        self.assertEqual(found[1]["class"], "group")
        step = self.driver.pair_step("confirm_device", {"address": "0f1e2d3c4b5a69788796a5b4c3d2e1f0",
                                                        "ip": self.mock.address, "model": "Nest Audio"})
        self.assertEqual((step.kind, step.data["class"]), ("done", "speaker"))
        step = self.driver.pair_step("confirm_device", {"address": "0f1e2d3c4b5a69788796a5b4c3d2e1f0",
                                                        "ip": "127.0.0.1:1"})
        self.assertEqual((step.kind, step.code), ("error", "unreachable"))
        self.assertEqual(self.driver.pair_step("confirm_device", {"address": "x", "ip": "1.2.3.4"}).code, "invalid_value")

    def test_diagnostics(self):
        report = self.driver.diagnostics(self.device)
        self.assertTrue(report["available"])
        self.assertEqual(report["playback"], "playing")


class CastTvTest(unittest.TestCase):
    def test_a_tv_in_standby_is_woken_and_shows_it(self):
        mock = MockCast(kind="tv", playing=False)
        driver = CastDriver()
        device = {"id": "d-tv", "name": "Living room TV", "ip": mock.address, "class": "tv"}
        try:
            driver.setup(device)
            self.assertTrue(until(lambda: driver.read_state(device).online))
            state = lambda: driver.read_state(device).channels[0].capabilities[0].state  # noqa: E731
            self.assertFalse(state()["on"], "in standby")
            started = time.time()
            driver.execute(device, Address("d-tv", 1, "media"), {"set": {"on": True}})
            self.assertLess(time.time() - started, 3, "waking waits for the receiver only (the idle screen opens no media link)")
            self.assertFalse(mock.standby)
            self.assertTrue(until(lambda: state()["on"]), "out of standby, its idle screen on: on")
            self.assertIsNone(state()["app"], "the idle screen is not an app")
            with self.assertRaises(DriverError) as refused:
                driver.execute(device, Address("d-tv", 1, "media"), {"set": {"on": False}})
            self.assertEqual(refused.exception.code, "unsupported")
        finally:
            driver.forget(device["id"])
            mock.close()


class CastCecTest(unittest.TestCase):
    def test_a_tv_on_another_input_is_off_unless_its_cec_is_ignored(self):
        """CAST-17: as Home Assistant has it, a Chromecast the TV does not show (switched off, or to another input:
        HDMI-CEC "isActiveInput" false) is off; for a TV that tells it wrong, "Ignore the TV's input" is kept by the
        controller (remember) and the Chromecast is on again while something runs on it."""
        mock = MockCast(kind="tv", playing=True)
        driver = CastDriver()
        device = {"id": "d-tv", "name": "Living room TV", "ip": mock.address, "class": "tv"}
        state = lambda: driver.read_state(device).channels[0]  # noqa: E731
        try:
            driver.setup(device)
            self.assertTrue(until(lambda: state().capabilities[0].state["on"] is True))
            setting = state().capabilities[1]
            self.assertEqual((setting.type, setting.category, setting.state["value"]), ("binary", "config", False))
            mock.device.simulate("other_input")
            self.assertTrue(until(lambda: state().capabilities[0].state["on"] is False), "another input: off")
            answer = driver.execute(device, Address("d-tv", 1, "binary"), {"set": {"value": True}})
            self.assertEqual(answer, {"value": True, "remember": {"ignore_cec": True}})
            self.assertIs(state().capabilities[0].state["on"], True, "its input news not believed: on (an app runs)")
            self.assertIs(state().capabilities[1].state["value"], True)
            fresh = CastDriver()  # after a restart the record brings it back
            remembered = dict(device, id="d-tv2", ignore_cec=True)
            fresh.setup(remembered)
            self.assertTrue(until(lambda: fresh.read_state(remembered).channels[0].capabilities[0].state["on"] is True))
            fresh.forget("d-tv2")
            driver.execute(device, Address("d-tv", 1, "binary"), {"set": {"value": False}})
            self.assertIs(state().capabilities[0].state["on"], False)
            driver.execute(device, Address("d-tv", 1, "media"), {"set": {"on": True}})  # cast to it: the TV switches over
            self.assertTrue(until(lambda: state().capabilities[0].state["on"] is True))
            self.assertFalse(mock.device.other_input)
        finally:
            driver.forget(device["id"])
            mock.close()


class CastGroupTest(unittest.TestCase):
    def test_a_member_speaker_shows_what_its_group_plays(self):
        """CAST-18: a speaker that plays nothing itself shows its playing group's media (as in Home Assistant), its
        playback commands go to the group, its volume stays its own; the group's news reach it at once."""
        group_mock = MockCast(kind="group", playing=True, members=MEMBERS)
        speaker_mock = MockCast(kind="speaker", playing=False, volume=30)
        driver = CastDriver()
        updates = []
        driver.on_update = updates.append
        group = {"id": "d-group", "name": "Whole house", "ip": group_mock.address, "class": "group"}
        speaker = {"id": "d-nappali", "name": "Living room", "ip": speaker_mock.address, "class": "speaker",
                   "address": MEMBERS[0]["id"]}
        other = {"id": "d-other", "name": "Bathroom", "ip": speaker_mock.address, "class": "speaker",
                 "address": "ffffffffffffffffffffffffffffffff"}
        media = lambda device: driver.read_state(device).channels[0].capabilities[0].state  # noqa: E731
        try:
            driver.setup(speaker)
            self.assertTrue(until(lambda: driver.read_state(speaker).online))
            self.assertFalse(media(speaker)["on"], "nothing plays on it")
            driver.setup(group)
            self.assertTrue(until(lambda: media(speaker)["title"] == "Evening jazz"), "its group plays: shown on it")
            state = media(speaker)
            self.assertEqual((state["on"], state["playback"], state["volume"]), (True, "playing", 30))
            driver.setup(other)
            self.assertTrue(until(lambda: driver.read_state(other).online))
            self.assertIsNone(media(other)["title"], "not a member: nothing")
            try:
                driver.execute(speaker, Address("d-nappali", 1, "media"), {"action": "pause", "args": {}})
            except DriverError as error:  # what each link saw, to tell why the pause did not go to the group
                links = {key: (getattr(link, "state", {}), getattr(link, "_app_link", None), link.available,
                               getattr(link, "error", None))
                         for key, link in driver._links.items()}
                raise AssertionError("pause failed (%s); links: %r; shown group: %r" % (
                    error, links, driver._shown_group(speaker, links["d-nappali"][0])))
            self.assertTrue(until(lambda: media(group)["playback"] == "paused"), "the pause went to the group")
            self.assertEqual(media(speaker)["playback"], "paused")
            updates.clear()
            driver.execute(group, Address("d-group", 1, "media"), {"action": "play", "args": {}})
            self.assertTrue(until(lambda: "d-nappali" in updates), "the group's news is the member's too")
            self.assertNotIn("d-other", updates)
            driver.execute(speaker, Address("d-nappali", 1, "media"), {"set": {"volume": 45}})
            self.assertEqual((speaker_mock.volume, media(group)["volume"]), (45, 35), "its own volume")
            driver.execute(group, Address("d-group", 1, "media"), {"set": {"on": False}})
            self.assertTrue(until(lambda: media(speaker)["title"] is None), "the group stopped: nothing on it")
        finally:
            for record in (speaker, other, group):
                driver.forget(record["id"])
            group_mock.close()
            speaker_mock.close()

    def test_members_are_channels_with_their_own_volume(self):
        mock = MockCast(kind="group", playing=True, members=MEMBERS)
        driver = CastDriver()
        device = {"id": "d-group", "name": "Whole house", "ip": mock.address, "class": "group"}
        try:
            driver.setup(device)
            self.assertTrue(until(lambda: len(driver.read_state(device).channels) == 3))
            model = driver.read_state(device)
            self.assertEqual(model.channels[0].capabilities[0].device_class, "group")
            self.assertEqual([(channel.index, channel.name, channel.capabilities[0].state["volume"])
                              for channel in model.channels[1:]], [(2, "Living room", 40), (3, "Kitchen", 25)])
            driver.execute(device, Address("d-group", 3, "media"), {"set": {"volume": 70}})
            self.assertEqual(mock.members[1]["volume"], 70)
            self.assertEqual(driver.read_state(device).channels[2].capabilities[0].state["volume"], 70)
            with self.assertRaises(DriverError):
                driver.execute(device, Address("d-group", 3, "media"), {"action": "pause", "args": {}})
            # The group's own volume moves its speakers in proportion (the device does it and pushes the members).
            driver.execute(device, Address("d-group", 1, "media"), {"set": {"volume": 70}})
            self.assertTrue(until(lambda: [channel.capabilities[0].state["volume"] for channel in driver.read_state(device).channels]
                                  == [70, 80, 100]))  # 35 -> 70: twice as loud, 70 capped at 100
        finally:
            driver.forget("d-group")
            mock.close()


if __name__ == "__main__":
    unittest.main()
