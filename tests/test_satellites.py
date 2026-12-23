"""The voice satellites (server/satellites.py, satellite_link.py) against the simulated one (satellite_mock.py): the
encrypted link and the pairing, a command in its room, two of them hearing one sentence, muting and a lost connection."""

import array
import io
import json
import socket
import sqlite3
import threading
import time
import unittest
import wave

from cryptography.fernet import Fernet

from drivers._core import clips
from drivers._core.errors import DriverError
from drivers.cast.chime import ChimeServer
from server import satellite_link as link
from server import satellites as module
from server import voice
from server.errors import ApiFailure
from server.satellite_mock import MockSatellite, SimulatedEars, spoken
from tests.central_harness import Central

SPEED = 12  # times real time
CHIMES = ChimeServer()


def tearDownModule():
    CHIMES.close()


def wait_for(check, seconds=8.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        found = check()
        if found:
            return found
        time.sleep(0.01)
    raise AssertionError("it did not happen in %s s" % seconds)


def tone(seconds=0.1, rate=22050):
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(array.array("h", [1000] * int(seconds * rate)).tobytes())
    return out.getvalue()


class Home:
    """The satellites of a home, without a central: what each one said, and an answer to it."""

    def __init__(self, plugins=None, **options):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.fernet, self.heard, self.reply = Fernet(Fernet.generate_key()), [], ("Kész.", False)
        self.hold = None  # an Event: Whisper is slow until it is set
        self.arbiter = voice.Arbiter()
        self.arbiter.COOLDOWN = 0.6
        self.plugins, self.options = plugins, options
        self.open()

    def open(self):
        self.satellites = module.Satellites(
            self.db, threading.RLock(), lambda: self.fernet, answer=self.answer, plugin_ears=lambda: self.plugins,
            sound=lambda text: tone(), clip_url=self.clip_url, arbiter=self.arbiter,
            log=lambda text: None, backoff=(0.05,), recheck=0.05, sim_speed=SPEED, **self.options)
        self.satellites.initialize()
        self.satellites.start()

    def clip_url(self, wav, host):
        clips.put("a" * 32, wav)
        return CHIMES.clip_url("a" * 32, host)

    def answer(self, row, text, conversation):
        self.heard.append((row["room"], text, conversation))
        return self.reply[0], "talk", self.reply[1]

    def add(self, name, **data):
        row = self.satellites.add({"name": name, "room": name, "simulated": True, **data}, "u")
        self.wait_state(row["id"], "listening")
        wait_for(lambda: self.satellites.mocks[row["id"]].sent_audio > 10)  # it has heard the quiet room
        return row["id"]

    def state(self, satellite_id):
        return next(item["state"] for item in self.satellites.status()["items"] if item["id"] == satellite_id)

    def wait_state(self, satellite_id, state):
        wait_for(lambda: self.state(satellite_id) == state)


class LinkTest(unittest.TestCase):
    def satellite(self, **options):
        mock = MockSatellite(speed=SPEED, **options)
        self.addCleanup(mock.close)
        return mock

    def refused(self, code, call):
        with self.assertRaises(DriverError) as failure:
            call()
        self.assertEqual(failure.exception.code, code)

    def test_only_with_its_key(self):
        mock = self.satellite(key=link.new_key())
        self.refused("auth_failed", link.SatelliteLink("127.0.0.1", mock.port, link.new_key()).open)
        self.refused("auth_failed", link.SatelliteLink("127.0.0.1", mock.port, "").open)
        self.refused("auth_failed", lambda: link.pair("127.0.0.1", mock.port))  # it has an owner already
        good = link.SatelliteLink("127.0.0.1", mock.port, mock.key).open()
        self.addCleanup(good.close)
        self.assertEqual((good.info["name"], good.has_speaker), ("Simulated satellite", True))

    def test_pairing_gives_a_new_one_its_own_key(self):
        mock = self.satellite()
        key, info = link.pair("127.0.0.1", mock.port)
        self.assertEqual((mock.key, info["mac"]), (key, mock.mac))
        self.assertNotEqual(key, link.NO_KEY)
        self.refused("auth_failed", link.SatelliteLink("127.0.0.1", mock.port, link.NO_KEY).open)

    def test_nothing_readable_on_the_wire(self):
        """What goes over the network holds neither the command nor the answer."""
        mock, seen = self.satellite(key=link.new_key()), bytearray()

        class Tapped:
            def __init__(self, sock):
                self.sock = sock

            def __getattr__(self, name):
                return getattr(self.sock, name)

            def sendall(self, data):
                seen.extend(data)
                self.sock.sendall(data)

        def connect(host, port):
            return Tapped(socket.create_connection((host, port), 5))
        tapped = link.SatelliteLink("127.0.0.1", mock.port, mock.key, connect).open()
        self.addCleanup(tapped.close)
        tapped.event(link.TTS_START, text="Titkos valasz")
        wait_for(lambda: mock.answers)
        self.assertEqual(mock.answers, ["Titkos valasz"])
        self.assertNotIn(b"Titkos", bytes(seen))

    def test_only_on_the_home_network(self):
        self.refused("not_local", lambda: link.local_connection("8.8.8.8", 6053))

    def test_a_device_without_a_voice(self):
        mock = self.satellite(key=link.new_key(), features=0)
        self.refused("unsupported", link.SatelliteLink("127.0.0.1", mock.port, mock.key).open)

    def test_a_silent_device_is_lost(self):
        mock, lost = self.satellite(key=link.new_key()), threading.Event()
        one = link.SatelliteLink("127.0.0.1", mock.port, mock.key).open()
        one.on_lost = lost.set
        mock.drop()
        self.assertFalse(lost.wait(0.1))  # it was not subscribed: the mock keeps no session of it
        one.last_in -= link.QUIET_DROP + 1
        self.assertTrue(lost.wait(3))
        self.assertFalse(one.subscribe(True))


class ArbiterTest(unittest.TestCase):
    def claims(self, arbiter, wanted):
        results = {}
        threads = [threading.Thread(target=lambda name=name, clear=clear: results.update({name: arbiter.claim(name, clear)}))
                   for name, clear in wanted.items()]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return results

    def test_the_clearest_answers(self):
        arbiter = voice.Arbiter()
        for name in "abc":
            arbiter.listening(name, True)
        self.assertEqual(self.claims(arbiter, {"a": 5.0, "b": 40.0, "c": 7.0}), {"a": False, "b": True, "c": False})
        self.assertFalse(arbiter.claim("a", 99.0))  # late: the same sentence
        self.assertTrue(arbiter.claim("b", 1.0))    # the same one hears the next at once

    def test_alone_it_does_not_wait(self):
        slept = []
        arbiter = voice.Arbiter(sleep=slept.append)
        arbiter.listening("a", True)
        self.assertTrue(arbiter.claim("a"))
        self.assertEqual(slept, [])

    def test_clearness_is_not_loudness(self):
        loud_but_noisy = [2000] * 25 + [6000] * 12
        quiet_but_clear = [50] * 25 + [1500] * 12
        self.assertGreater(voice.clearness(quiet_but_clear), voice.clearness(loud_but_noisy))
        self.assertEqual(voice.clearness([]), 0.0)
        # Only just listening: two chunks of noise before the sentence, and still the nearer one is clearer.
        self.assertGreater(voice.clearness([40] * 2 + [12000] * 12), voice.clearness([40] * 2 + [2400] * 12))


class SatellitesTest(unittest.TestCase):
    def home(self, **options):
        home = Home(**options)
        self.addCleanup(lambda: home.satellites.stop())
        return home

    def test_a_command_and_its_answer(self):
        home = self.home()
        kitchen = home.add("Konyha")
        mock = home.satellites.mocks[kitchen]
        home.satellites.say(kitchen, "Hé, Perec, kapcsold fel a lámpát!")
        wait_for(lambda: mock.played)
        self.assertEqual(home.heard, [("Konyha", "kapcsold fel a lámpát", None)])
        self.assertEqual(mock.answers, ["Kész."])
        self.assertAlmostEqual(len(mock.played[0]) / 2 / voice.RATE, 0.1, places=2)  # at the satellite's own rate
        home.wait_state(kitchen, "listening")
        home.satellites.say(kitchen, "Hé, Perec, és a másikat is")
        wait_for(lambda: len(home.heard) == 2)
        self.assertEqual(home.heard[1][2], "talk")  # one conversation
        self.assertNotIn(link.ERROR, [kind for kind, _ in mock.events])

    def test_without_the_name_nothing_happens(self):
        home = self.home()
        kitchen = home.add("Konyha")
        mock = home.satellites.mocks[kitchen]
        home.satellites.say(kitchen, "kapcsold fel a lámpát")
        wait_for(lambda: not mock.pending)
        time.sleep(0.2)
        self.assertEqual((home.heard, home.state(kitchen)), ([], "listening"))

    def test_a_question_back_goes_on_without_the_name(self):
        home = self.home()
        kitchen = home.add("Konyha")
        mock, home.reply = home.satellites.mocks[kitchen], ("Melyikre gondolsz?", True)
        home.satellites.say(kitchen, "Hé, Perec, kapcsold fel a lámpát")
        wait_for(lambda: mock.played)
        home.reply = ("Kész.", False)
        home.wait_state(kitchen, "hearing")
        home.satellites.say(kitchen, "a konyhait")
        wait_for(lambda: len(home.heard) == 2)
        self.assertEqual(home.heard[1], ("Konyha", "a konyhait", "talk"))
        home.wait_state(kitchen, "listening")

    def test_two_hear_the_same_sentence(self):
        home = self.home()
        kitchen, hall = home.add("Konyha"), home.add("Előszoba")
        home.satellites.say(kitchen, "Hé, Perec, kapcsold fel a lámpát", others=True)
        wait_for(lambda: home.satellites.mocks[kitchen].played)
        wait_for(lambda: not home.satellites.mocks[hall].pending)
        time.sleep(0.2)
        self.assertEqual([room for room, _, _ in home.heard], ["Konyha"])
        self.assertEqual(home.satellites.mocks[hall].answers, [])
        time.sleep(home.arbiter.COOLDOWN)
        home.satellites.say(hall, "Hé, Perec, kapcsold fel a lámpát", others=True)
        wait_for(lambda: len(home.heard) == 2)
        self.assertEqual(home.heard[1][0], "Előszoba")

    def test_muting(self):
        home = self.home()
        kitchen, hall = home.add("Konyha"), home.add("Előszoba")
        mock = home.satellites.mocks[kitchen]
        home.satellites.mute(kitchen, True)
        wait_for(lambda: not mock.subscribed)
        self.assertEqual((home.state(kitchen), home.state(hall)), ("muted", "listening"))
        before = mock.sent_audio
        home.satellites.say(kitchen, "Hé, Perec, kapcsold fel a lámpát")
        time.sleep(0.4)
        self.assertEqual((mock.sent_audio, home.heard), (before, []))  # not only ignored: no sound leaves it
        # Even one that would go on sending is not heard.
        station = home.satellites.stations[kitchen]
        station._on_audio(b"\0" * 1024)
        station._on_start(True)
        self.assertTrue(station.sound.empty())
        self.assertIsNone(station.asked)
        # It stays muted after a restart; then all of them.
        home.satellites.stop()
        home.open()
        home.wait_state(kitchen, "muted")
        home.wait_state(hall, "listening")
        home.satellites.mute(kitchen, False)
        home.satellites.mute(None, True)
        home.wait_state(hall, "muted")
        self.assertTrue(home.satellites.status()["muted"])
        home.satellites.stop()
        home.open()
        home.wait_state(hall, "muted")
        home.satellites.mute(None, False)
        home.wait_state(kitchen, "listening")
        home.satellites.say(kitchen, "Hé, Perec, kapcsold fel a lámpát")
        wait_for(lambda: home.heard)

    def slow_ears(self, home, satellite_id):
        """Its Whisper waits: something may happen between the sentence and its carrying out."""
        entered, release = threading.Event(), threading.Event()
        ears = home.satellites.stations[satellite_id].ears
        plain = ears.text

        def text(samples):
            said = plain(samples)
            if "lámpát" in said:
                entered.set()
                release.wait(5)
            return said
        ears.text = text
        return entered, release

    def test_muted_or_lost_while_it_is_understood(self):
        """A command whose satellite was muted, or whose connection broke, before it was carried out: thrown away."""
        for happens in ("mute", "drop"):
            with self.subTest(happens):
                home = self.home()
                kitchen = home.add("Konyha")
                entered, release = self.slow_ears(home, kitchen)
                home.satellites.say(kitchen, "Hé, Perec, kapcsold fel a lámpát")
                self.assertTrue(entered.wait(5))
                if happens == "mute":
                    home.satellites.mute(kitchen, True)
                else:
                    station = home.satellites.stations[kitchen]
                    home.satellites.drop(kitchen)
                    wait_for(lambda station=station: not station.online)
                release.set()
                time.sleep(0.3)
                self.assertEqual(home.heard, [])

    def test_a_lost_connection_comes_back(self):
        home = self.home()
        kitchen = home.add("Konyha")
        states, station = [], home.satellites.stations[kitchen]
        home.satellites.changed = lambda: states.append(station.state)
        first = station.link
        home.satellites.drop(kitchen)
        wait_for(lambda: station.link not in (None, first) and home.state(kitchen) == "listening")
        self.assertIn("offline", states)
        home.satellites.say(kitchen, "Hé, Perec, kapcsold fel a lámpát")
        wait_for(lambda: home.heard)

    def test_a_real_one(self):
        """Added by its address: paired, its key kept encrypted, the plugins needed, and its key gone with it."""
        home = self.home()
        mock = MockSatellite(speed=SPEED, name="Kitchen puck")
        self.addCleanup(mock.close)
        data = {"name": "Konyha", "room": "Konyha", "host": "127.0.0.1", "port": mock.port}
        row = home.satellites.add(data, "u")
        self.assertTrue(mock.key)
        self.assertNotIn(mock.key, str(home.satellites.rows()))
        self.assertNotIn("key", home.satellites.status(admin=True)["items"][0])
        self.assertNotIn("host", home.satellites.status()["items"][0])
        home.wait_state(row["id"], "no_plugins")  # no wake word model, no Whisper: it is not listened to
        self.assertFalse(mock.subscribed)
        home.plugins = SimulatedEars
        home.wait_state(row["id"], "listening")
        mock.hear("Hé, Perec, kapcsold fel a lámpát")
        wait_for(lambda: mock.played)
        with self.assertRaises(ApiFailure) as failure:
            home.satellites.add({**data, "key": mock.key}, "u")
        self.assertEqual(failure.exception.code, "satellite_known")
        with self.assertRaises(ApiFailure) as failure:
            home.satellites.add({**data, "key": link.new_key()}, "u")
        self.assertEqual(failure.exception.code, "satellite_auth_failed")
        home.satellites.remove(row["id"])
        wait_for(lambda: mock.key == "")
        self.assertEqual(home.satellites.rows(), [])

    def test_its_own_wake_word(self):
        """One that hears its wake word itself (a Voice PE as sold) streams only then; of two, the first answers. It
        has a media player: it fetches the answer's sound."""
        home = self.home(plugins=SimulatedEars)
        mocks = [MockSatellite(speed=SPEED, name=name, own_wake_word=True, speaker=False) for name in ("One", "Two")]
        for mock in mocks:
            self.addCleanup(mock.close)
            row = home.satellites.add({"name": mock.name, "room": mock.name, "host": "127.0.0.1", "port": mock.port}, "u")
            home.wait_state(row["id"], "listening")
        time.sleep(0.2)
        self.assertEqual([mock.sent_audio for mock in mocks], [0, 0])
        for mock in mocks:
            mock.hear("Hé, Perec, kapcsold fel a lámpát")
        wait_for(lambda: any(mock.played for mock in mocks))
        time.sleep(0.3)
        self.assertEqual([text for _, text, _ in home.heard], ["kapcsold fel a lámpát"])
        self.assertEqual([sound for mock in mocks for sound in mock.played], [tone()])

    def test_wrong_words(self):
        home = self.home()
        for data, code in (({"name": "", "room": "x"}, "invalid_name"), ({"name": "x", "room": " "}, "invalid_room"),
                           ({"name": "x", "room": "x", "host": "8.8.8.8"}, "satellite_not_local"),
                           ({"name": "x", "room": "x", "host": "127.0.0.1", "port": 70000}, "invalid_port"),
                           ({"name": "x", "room": "x", "host": "127.0.0.1", "port": 1}, "satellite_unreachable")):
            with self.subTest(code), self.assertRaises(ApiFailure) as failure:
                home.satellites.add(data, "u")
            self.assertEqual(failure.exception.code, code)
        with self.assertRaises(ApiFailure):
            home.satellites.say("none", "x")


def channel_device(device_id, name, capability, tag):
    return {"id": device_id, "name": name, "driver": "simulated", "kind": "lamp" if capability["type"] == "light" else "switch", "on": False, "online": True, "protocol": "Simulated",
            "channels": [{"index": 1, "name": name, "tags": [tag], "capabilities": [capability]}]}


class CentralTest(unittest.TestCase):
    """The whole way: a real central, a simulated satellite, a controller that gets the command."""

    DEVICES = [channel_device("kitchen", "Konyhai lámpa", {"type": "light", "state": {"on": False}}, "Konyha"),
               channel_device("hall", "Előszobai lámpa", {"type": "light", "state": {"on": False}}, "Előszoba"),
               channel_device("gate", "Kapu", {"type": "cover", "device_class": "gate",
                                               "state": {"position": 0, "state": "closed"}}, "Konyha")]

    def test_a_simulated_satellite_in_the_kitchen(self):
        with Central(self.DEVICES, {"satellite_sim_speed": SPEED}) as central:
            def beat():  # the controller stays online while one speaks in real time
                while not central.stop.wait(1):
                    central.controller.send(json.dumps({"type": "heartbeat", "devices": self.DEVICES, "results": [], "epoch": 0}))
            threading.Thread(target=beat, daemon=True).start()
            for device, tag in (("kitchen", "Konyha"), ("hall", "Előszoba"), ("gate", "Konyha")):
                self.assertEqual(central.call("/api/devices/labels", {
                    "target": "one", "device_id": device, "channels": [{"channel": 1, "name": None, "tags": [tag]}]})[0], 200)
            status, made = central.call("/api/satellites/add", {"name": "Konyhai", "room": "Konyha", "simulated": True})
            self.assertEqual(status, 201, made)

            def shown():
                return central.call("/api/state")[1]["satellites"]["items"][0]

            def turns():
                return [turn for turn in central.call("/api/voice/turns?since=0")[1]["turns"] if not turn["pending"]]
            wait_for(lambda: shown()["state"] == "listening")
            central.call("/api/satellites/say", {"id": made["id"], "text": "Hé, Perec, kapcsold fel a lámpát"})
            wait_for(turns, 15)
            self.assertEqual([command["device_id"] for command in central.commands], ["kitchen"], turns())
            turn = turns()[0]
            self.assertEqual((turn["heard"], turn["satellite"]), ("kapcsold fel a lámpát", {"name": "Konyhai", "room": "Konyha"}))
            wait_for(lambda: shown()["state"] == "listening", 15)
            central.call("/api/satellites/say", {"id": made["id"], "text": "Hé, Perec, nyisd ki a kaput"})
            wait_for(lambda: len(turns()) == 2, 15)
            self.assertEqual(len(central.commands), 1)  # a gate never opens for a voice
            self.assertIn("hangszatellitről nem", turns()[1]["answer"])
            # The event log says that and where, never what.
            events = central.call("/api/admin/events")[1]
            self.assertNotIn("kaput", str(events))
            self.assertIn("voice_command", str(events))
            self.assertEqual(central.call("/api/satellites/mute", {"muted": True})[0], 200)
            wait_for(lambda: shown()["state"] == "muted")
            self.assertEqual(central.call("/api/satellites/mute", {"muted": "yes"})[0], 400)
            self.assertEqual(central.call("/api/satellites/add", {"name": "x", "room": "y", "user_id": "nobody"})[1]["code"],
                             "invalid_user")
            self.assertEqual(central.call("/api/satellites/remove", {"id": made["id"]})[0], 200)
            self.assertEqual(central.call("/api/satellites/remove", {"id": made["id"]})[0], 404)


class SoundTest(unittest.TestCase):
    def test_pcm16k(self):
        self.assertEqual(len(module.pcm16k(tone(0.5))), 16000)
        self.assertEqual(array.array("h", module.pcm16k(tone(0.5)))[100], 1000)

    def test_simulated_speech(self):
        mock = MockSatellite(speed=SPEED)
        self.addCleanup(mock.close)
        mock.hear("Hé, Perec, árvíztűrő tükörfúrógép")
        self.assertEqual(spoken(mock.pending), ["Hé, Perec,", "árvíztűrő tükörfúrógép"])


if __name__ == "__main__":
    unittest.main()
