""""Hé, Perec" (server/voice.py) without a microphone or models: a wake-up confirmed by Whisper sends the command
to the assistant and says the answer; one Whisper does not confirm is dropped; the name alone is asked back; the
listening starts and stops with the plugins and the setting; no microphone is told. The feature computation is the
same as openWakeWord's (where it and the feature models are at hand, on a developer's machine)."""

import glob
import sys
import threading
import time
import unittest
import wave
from pathlib import Path

try:  # numpy comes with the voice plugins, not with Perecix Home itself (the CI has none)
    import numpy as np
except ImportError:
    np = None

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import voice  # noqa: E402

NEEDS_NUMPY = unittest.skipIf(np is None, "numpy is not installed here (the voice plugins bring it)")
LOUD, QUIET = (np.full(voice.STEP, 3000, np.int16), np.zeros(voice.STEP, np.int16)) if np is not None else (None, None)


class FakeWake:
    """Wakes at the given steps."""

    def __init__(self, wake_at):
        self.wake_at, self.steps, self.count = set(wake_at), 0, 0

    def score(self, chunk):
        self.count += 1
        return 0.9 if self.count in self.wake_at else 0.0


class FakeWhisper:
    def __init__(self, texts):
        self.texts, self.asked = list(texts), []

    def text(self, samples, prompt=None):
        self.asked.append(prompt)
        return self.texts.pop(0) if self.texts else ""


class Clock:
    """Real time as the microphone gives it: 80 ms a chunk."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def stream(self, chunks):
        for chunk in chunks:
            self.now += voice.STEP / voice.RATE
            yield chunk


def run(chunks, wake_at, texts, settings=None):
    heard, said = [], []
    whisper, clock = FakeWhisper(texts), Clock()
    listener = voice.Listener(lambda pid: Path("/plugins") / pid, lambda: settings or {}, lambda text: heard.append(text) or "Kész.",
                              log=lambda *_: None, source=lambda: clock.stream(chunks), speak=said.append,
                              ding=lambda: said.append("♪"), clock=clock,
                              wake_factory=lambda path: FakeWake(wake_at), whisper_factory=lambda path: whisper)
    listener._run((Path("/plugins/wakeword"), Path("/plugins/whisper")), threading.Event())
    return heard, said, whisper, listener


@NEEDS_NUMPY
class ListenerTest(unittest.TestCase):
    def test_a_confirmed_wake_up_sends_the_command_and_says_the_answer(self):
        chunks = [QUIET] * 30 + [LOUD] * 20 + [QUIET] * 15
        heard, said, whisper, listener = run(chunks, {31}, ["Hé, Perec!", "Hé, Perec, kapcsold fel a lámpát."])
        self.assertEqual((heard, said), (["kapcsold fel a lámpát"], ["♪", "Kész."]))  # a sound once it is confirmed
        self.assertEqual(whisper.asked, [voice.PROMPT, voice.PROMPT])
        self.assertEqual((listener.status()["heard"], listener.status()["answer"]), ("kapcsold fel a lámpát", "Kész."))
        self.assertIsNotNone(listener.status()["woke_at"])  # the voice's user's chat opens

    def test_a_wake_up_whisper_does_not_confirm_is_dropped(self):
        heard, said, _, listener = run([QUIET] * 30 + [LOUD] * 10 + [QUIET] * 15, {31}, ["Hé, Gyuri!"])
        self.assertEqual((heard, said), ([], []))
        self.assertIsNone(listener.status()["heard"])
        self.assertIsNone(listener.status()["woke_at"])  # a dropped wake-up opens nothing

    def test_the_name_alone_is_dropped_after_five_seconds(self):
        # "Hé, Perec", the sound, then 5.6 s of silence: nothing is asked back; the words after it are not a command.
        chunks = [QUIET] * 30 + [LOUD] * 3 + [QUIET] * 70 + [LOUD] * 15 + [QUIET] * 15
        heard, said, _, listener = run(chunks, {31}, ["Hé, Perec!", "Hé, Perec!"])
        self.assertEqual((heard, said), ([], ["♪"]))

    def test_a_new_wake_word_stops_the_answer_being_said(self):
        class Speech:
            def __init__(self, text):
                self.text, self.stopped = text, False

            def poll(self):
                return 0 if self.stopped else None  # still talking until stopped

            def terminate(self):
                self.stopped = True

        spoken = []

        def speak(text):
            spoken.append(Speech(text))
            return spoken[-1]
        heard, clock = [], Clock()
        chunks = [QUIET] * 30 + [LOUD] * 10 + [QUIET] * 40 + [LOUD] * 10 + [QUIET] * 15
        whisper = FakeWhisper(["Hé, Perec!", "Hé, Perec, mesélj a napról.", "Hé, Perec!", "Hé, Perec, elég."])
        listener = voice.Listener(lambda pid: Path("/p") / pid, lambda: {}, lambda text: heard.append(text) or "Hosszú válasz…",
                                  log=lambda *_: None, source=lambda: clock.stream(chunks), speak=speak, ding=lambda: None,
                                  wake_factory=lambda path: FakeWake({31, 81}), whisper_factory=lambda path: whisper, clock=clock)
        listener._run((Path("/p/wakeword"), Path("/p/whisper")), threading.Event())
        self.assertEqual(heard, ["mesélj a napról", "elég"])
        self.assertTrue(spoken[0].stopped)  # the first answer was cut off by the second "Hé, Perec"
        self.assertFalse(spoken[1].stopped)

    def test_a_pause_after_the_sound_still_takes_the_command(self):
        # "Hé, Perec", the sound, 2.4 s of silence, then the command: within the 5 s it is the command.
        chunks = [QUIET] * 30 + [LOUD] * 3 + [QUIET] * 30 + [LOUD] * 15 + [QUIET] * 15
        heard, said, _, _ = run(chunks, {31}, ["Hé, Perec!", "Hé, Perec, kapcsold fel a lámpát."])
        self.assertEqual((heard, said), (["kapcsold fel a lámpát"], ["♪", "Kész."]))

    def test_the_command_is_what_follows_the_name(self):
        self.assertEqual(voice.command_of("Hé, Peretz! Kapcsold le a tévét."), "Kapcsold le a tévét")
        self.assertEqual(voice.command_of("Hé Perec."), "")
        self.assertEqual(voice.command_of("Hé, Béret! Kapcsold le a tévét."), "Kapcsold le a tévét")  # confirmed before
        self.assertEqual(voice.command_of("Kapcsold le a tévét."), "Kapcsold le a tévét")
        for text in ("hé peretz", "Hé, Péret!", "Héj, Perec, mennyi az idő?"):
            self.assertTrue(voice.CONFIRM.search(text), text)
        for text in ("hé gyuri", "Hé, persze!", "Hé, két perc és kész.", "Hé, perc!", "Hé, perecet kérek!", "Kikér még, Perec!"):
            self.assertIsNone(voice.CONFIRM.search(text), text)
        self.assertTrue(voice.CONFIRM.search("Hé, Perec!") and voice.CONFIRM.search("He Perec"))
        self.assertIsNone(voice.CONFIRM.search("Perec, legyen inkább sárga"))  # the name alone does not wake it
        self.assertIsNone(voice.CONFIRM.search("Szia Perec"))


@NEEDS_NUMPY
class LifecycleTest(unittest.TestCase):
    def test_verbs_as_they_are_spelled(self):
        for heard, meant in (("Hé, Perec, kapcsolt fel a lámpát.", "kapcsold fel a lámpát"),
                             ("Hé, Perec! Húsz le a redőnyt!", "Húzd le a redőnyt"),
                             ("Hé, Perec, mikor kapcsolt a fűtés?", "mikor kapcsolt a fűtés"),
                             ("Hé, Perec, legyen húsz fok", "legyen húsz fok")):
            self.assertEqual(voice.command_of(heard), meant)

    def test_it_listens_only_while_both_plugins_are_there_and_it_is_turned_on(self):
        installed, settings, stop = {"wakeword"}, {"listen": True}, threading.Event()

        def endless():
            while not stop.is_set():
                time.sleep(0.01)
                yield QUIET

        listener = voice.Listener(lambda pid: Path("/p") / pid if pid in installed else None, lambda: settings,
                                  lambda text: "", log=lambda *_: None, source=endless, speak=lambda text: None,
                                  wake_factory=lambda path: FakeWake(()), whisper_factory=lambda path: FakeWhisper(()))
        listener.tick()
        self.assertEqual(listener.status()["state"], "off")  # no Whisper yet
        installed.add("whisper")
        listener.tick()
        for _ in range(100):
            if listener.status()["state"] == "listening":
                break
            time.sleep(0.02)
        self.assertEqual(listener.status()["state"], "listening")
        settings["listen"] = False
        listener.tick()
        self.assertEqual(listener.status()["state"], "off")
        stop.set()

    def test_anyone_mutes_it_the_microphone_closes_and_it_stays_muted(self):
        import tempfile
        stop, opened = threading.Event(), []

        def endless():
            opened.append(True)
            while not stop.is_set():
                time.sleep(0.01)
                yield QUIET

        def wait_for(state):
            for _ in range(150):
                if listener.status()["state"] == state:
                    return True
                time.sleep(0.02)
            return False

        with tempfile.TemporaryDirectory() as folder:
            mute_file = Path(folder) / "voice-muted"

            def make():
                return voice.Listener(lambda pid: Path("/p") / pid, lambda: {}, lambda text: "", log=lambda *_: None,
                                      source=endless, speak=lambda text: None, wake_factory=lambda path: FakeWake(()),
                                      whisper_factory=lambda path: FakeWhisper(()), mute_file=mute_file)
            listener = make()
            listener.tick()
            self.assertTrue(wait_for("listening"))
            listener.mute(True)
            self.assertEqual(listener.status()["state"], "muted")
            self.assertFalse(listener.thread.is_alive())  # the microphone is closed, not only ignored
            listener = make()  # after a restart: still muted
            listener.tick()
            self.assertEqual((listener.status()["state"], listener.thread), ("muted", None))
            listener.mute(False)
            self.assertTrue(wait_for("listening"))
            self.assertFalse(mute_file.exists())
            stop.set()

    def test_no_microphone_is_told(self):
        def none():
            raise voice.Unsupported("no microphone")
            yield  # pragma: no cover

        listener = voice.Listener(lambda pid: Path("/p") / pid, lambda: {}, lambda text: "", log=lambda *_: None, source=none,
                                  wake_factory=lambda path: FakeWake(()), whisper_factory=lambda path: FakeWhisper(()))
        listener._run((Path("/p/wakeword"), Path("/p/whisper")), threading.Event())
        self.assertEqual(listener.status()["state"], "unsupported")


class CentralTest(unittest.TestCase):
    def test_anyone_mutes_the_central_and_the_chat_gets_only_its_own_turns(self):
        from tests.central_harness import Central
        with Central([]) as central:
            status, body = central.call("/api/voice/mute", {"muted": True})
            self.assertEqual((status, body["voice"]["state"]), (200, "off"))  # no plugins here: off, but muted
            self.assertEqual(central.call("/api/voice/mute", {"muted": "yes"})[0], 400)
            self.assertEqual(central.call("/api/voice/turns?since=0"), (200, {"turns": [], "cleared_at": None}))
            self.assertEqual(central.call("/api/assistant/forget", {"one": True, "turn_id": "x1"})[0], 200)
            self.assertEqual(central.call("/api/voice/turns?since=0")[1]["cleared_at"], None)  # one: no mark
            self.assertEqual(central.call("/api/assistant/forget", {})[0], 200)
            self.assertIsNotNone(central.call("/api/voice/turns?since=0")[1]["cleared_at"])  # all: the browsers follow
            events = central.call("/api/admin/events?kind=system")[1]
            self.assertIn("voice_muted", [item["action"] for item in events.get("events") or events.get("items") or []])
            central.call("/api/voice/mute", {"muted": False})
            # The Piper voice's "Try it": its values are the plugin's; without the plugin on the central it says so.
            self.assertEqual(central.call("/api/voice/try", {"voice": "zoltan", "speed": "normal"})[0], 400)
            self.assertEqual(central.call("/api/voice/try", {"voice": "berta", "speed": "fast"})[1]["code"], "no_piper")


@NEEDS_NUMPY
class PiperTest(unittest.TestCase):
    def test_a_piper_voice_says_the_answer_and_its_file_goes(self):
        if sys.platform != "darwin":
            self.skipTest("played with macOS afplay")
        try:
            import piper_tts  # noqa: F401
        except ImportError:
            self.skipTest("Piper is not installed here (the plugin brings it)")
        voice_file = ROOT / "dist" / ".cache" / "134086669d0c0565672a4d9db812d8a8578d8dfc8f675a3f730456cf535bd1f2"
        config_file = ROOT / "dist" / ".cache" / "29471452aad97f5d6143c2fe346bf205cb0e42acdb7b6595413695d792efe5e5"
        if not voice_file.is_file() or not config_file.is_file():
            self.skipTest("the anna voice is not in dist/.cache (build the piper plugin first)")
        import subprocess
        import tempfile
        played = []

        class Player:
            def __init__(self, command, **_):
                with wave.open(command[-1]) as file:
                    played.append((command[0], file.getnframes() / file.getframerate()))
                self.path = Path(command[-1])

            def wait(self, timeout=None):
                return 0

        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "voices").mkdir()
            (Path(folder) / "voices" / "hu_HU-anna-medium.onnx").symlink_to(voice_file)
            (Path(folder) / "voices" / "hu_HU-anna-medium.onnx.json").symlink_to(config_file)
            original, voice.subprocess.Popen = subprocess.Popen, Player
            try:
                process = voice.piper_say(Path(folder), "Felkapcsoltam a lámpát.", {"voice": "anna", "speed": "normal"})
            finally:
                voice.subprocess.Popen = original
            for _ in range(50):
                if not process.path.exists():
                    break
                time.sleep(0.02)
        self.assertEqual(played[0][0], "afplay")
        self.assertGreater(played[0][1], 0.8)  # a sentence's worth of speech
        self.assertFalse(process.path.exists())  # the WAV goes once played


@NEEDS_NUMPY
class FeaturesTest(unittest.TestCase):
    def test_the_features_are_openwakewords(self):
        try:
            from openwakeword.model import Model
        except ImportError:
            self.skipTest("openWakeWord is not installed here (a developer's tool)")
        cache = sorted(Path(ROOT / "dist" / ".cache").glob("*"))
        melspec = next((path for path in cache if path.name.startswith("ba2b0e0f8b7b")), None)
        embedding = next((path for path in cache if path.name.startswith("70d164290c1d")), None)
        if melspec is None or embedding is None:
            self.skipTest("the feature models are not in dist/.cache (build the wakeword plugin first)")
        import onnxruntime
        model = str(ROOT / "plugins" / "wakeword" / "he_perec.onnx")
        ours = voice.Features(melspec, embedding)
        classifier = onnxruntime.InferenceSession(model)
        reference = Model(wakeword_models=[model], inference_framework="onnx", melspec_model_path=str(melspec),
                          embedding_model_path=str(embedding))
        recordings = glob.glob(str(ROOT / "data" / "wakeword" / "owner" / "*.wav"))
        if recordings:
            with wave.open(recordings[0]) as file:
                audio = np.frombuffer(file.readframes(file.getnframes()), np.int16)[:16000 * 30]
        else:
            audio = (np.random.default_rng(1).standard_normal(16000 * 10) * 2000).astype(np.int16)
        differences = []
        for i in range(0, len(audio) - voice.STEP, voice.STEP):
            chunk = audio[i:i + voice.STEP]
            ours_score = float(classifier.run(None, {"input": ours.step(chunk)})[0][0][0])
            reference_score = float(list(reference.predict(chunk).values())[0])
            if i >= 30 * voice.STEP:
                differences.append(abs(ours_score - reference_score))
        self.assertLess(max(differences), 1e-3)


if __name__ == "__main__":
    unittest.main()
