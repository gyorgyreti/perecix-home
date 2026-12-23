""""Hé, Perec" on the central's microphone: two plugins, both on the central's own controller.

- `wakeword` (plugins/wakeword): our wake word model with the two feature models it runs on (a mel spectrogram and
  a speech embedding, from the openWakeWord project) and onnxruntime. The features are computed here (Features), in
  80 ms steps: the last 16 embeddings (1.28 s) go to the model, which says how sure it is that "Hé, Perec" ended.
- `whisper` (plugins/whisper): faster-whisper with Whisper's small model. It checks every wake-up on the same sound
  (did it hear "Hé, Perec"?: a wake word model alone wakes far too often on ordinary speech), then writes down the
  command, in Hungarian.
- The command goes to the assistant as a typed sentence would (central.py `voice_answer`, with the rights of the
  admin who turned the listening on); the answer is said aloud (macOS's own voice) and is in the event log.
- Nothing is recorded: the sound is kept in memory, the last few seconds only. While it listens, every page shows it
  (state["voice"]).
"""

import collections
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

WAKE_PLUGIN, WHISPER_PLUGIN = "wakeword", "whisper"
RATE, STEP = 16000, 1280                    # 16 kHz, 80 ms steps
THRESHOLDS = {"low": 0.7, "medium": 0.5, "high": 0.3}  # sensitivity -> the model's score that wakes it
WARMUP_STEPS = 25                           # the first 2 s after starting are not scored (the buffers fill)
WAKE_SECONDS = 1.8                          # the sound before a wake-up checked by Whisper
COMMAND_MAX, SILENCE_END = 7.0, 0.8         # a command: at most 7 s, ended by 0.8 s of silence
START_WAIT = 5.0                            # after the sound: this long (real time) to start saying the command
# Whisper's hint: it writes the name as it is spelled here ("Perec", not "Peretz" or "Béret").
PROMPT = "Perec, a házvezérlő. Hé, Perec!"
WORD = r"p[eé]re(?:cz|c|tsz|ts|tz|t)\b"    # how Whisper writes it (never "perc", "persze", "perecet")
# The whole wake word: "Hé" and the name ("perec" alone, e.g. someone talking about a pretzel, does not wake it).
CONFIRM = re.compile(r"\bh[eé]j?[\s,.!?-]*" + WORD, re.I)
NAME = re.compile(r"^.*?" + WORD + r"[\s,.!?:;-]*", re.I)
ANY_NAME = re.compile(r"^.*?\bh[eé]j?[\s,.!?-]+\w+[\s,.!?:;-]*", re.I)


class Unsupported(Exception):
    """No microphone this way on this machine."""


def microphone():
    """The default microphone as 80 ms int16 chunks at 16 kHz (macOS: AVFoundation through PyAV)."""
    if sys.platform != "darwin":
        raise Unsupported("the microphone is supported on macOS only for now")
    import av
    import numpy as np
    container = av.open(":default", format="avfoundation")
    stream = container.streams.audio[0]
    resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
    pending = np.zeros(0, np.int16)
    try:
        while True:
            try:
                packet = next(container.demux(stream))
            except BlockingIOError:  # no new sound yet
                time.sleep(0.01)
                continue
            for frame in packet.decode():
                for out in resampler.resample(frame):
                    pending = np.concatenate([pending, out.to_ndarray().reshape(-1).astype(np.int16)])
            while len(pending) >= STEP:
                chunk, pending = pending[:STEP], pending[STEP:]
                yield chunk
    finally:
        container.close()


class Features:
    """The wake word model's input, step by step: a mel spectrogram of each 80 ms (with 30 ms before it), scaled as
    the embedding model expects (x / 10 + 2); an embedding of the last 76 mel frames; the last 16 embeddings."""

    def __init__(self, melspec_path, embedding_path):
        import numpy as np
        import onnxruntime
        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        self.np = np
        self.melspec = onnxruntime.InferenceSession(str(melspec_path), options, providers=["CPUExecutionProvider"])
        self.embedding = onnxruntime.InferenceSession(str(embedding_path), options, providers=["CPUExecutionProvider"])
        self.mel = np.ones((76, 32), np.float32)
        self.embeddings = np.zeros((16, 96), np.float32)
        self.previous = np.zeros(480, np.int16)

    def mel_frames(self, samples):
        spec = self.melspec.run(None, {self.melspec.get_inputs()[0].name: samples.astype(self.np.float32)[None, :]})[0]
        return self.np.squeeze(spec).reshape(-1, 32) / 10 + 2

    def step(self, chunk):
        """One 80 ms chunk (1280 int16 samples) -> the last 16 embeddings, [1, 16, 96]."""
        np = self.np
        samples = np.concatenate([self.previous, chunk])
        self.previous = chunk[-480:]
        self.mel = np.vstack([self.mel, self.mel_frames(samples)])[-76:]
        window = self.mel[None, :, :, None].astype(np.float32)
        vector = self.embedding.run(None, {self.embedding.get_inputs()[0].name: window})[0].reshape(1, 96)
        self.embeddings = np.vstack([self.embeddings, vector])[-16:]
        return self.embeddings[None, :, :]


class WakeWord:
    def __init__(self, folder):
        import onnxruntime
        self.features = Features(folder / "files" / "melspectrogram.onnx", folder / "files" / "embedding_model.onnx")
        self.model = onnxruntime.InferenceSession(str(folder / "files" / "he_perec.onnx"), providers=["CPUExecutionProvider"])
        self.steps = 0

    def score(self, chunk):
        """How sure the model is, after this chunk, that "Hé, Perec" just ended (0-1)."""
        frames = self.features.step(chunk)
        self.steps += 1
        if self.steps <= WARMUP_STEPS:
            return 0.0
        return float(self.model.run(None, {"input": frames})[0][0][0])


class Whisper:
    def __init__(self, folder):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(str(folder / "model"), device="cpu", compute_type="int8")

    def text(self, samples, prompt=None):
        import numpy as np
        audio = samples.astype(np.float32) / 32768
        segments, _ = self.model.transcribe(audio, language="hu", beam_size=2, without_timestamps=True, vad_filter=False,
                                            condition_on_previous_text=False, initial_prompt=prompt)
        return " ".join(segment.text for segment in segments).strip()


def command_of(text):
    """What was said after the name ("Hé, Perec, kapcsold fel a lámpát" -> "kapcsold fel a lámpát"). The wake-up is
    confirmed by now: where Whisper writes another name this time ("Hé, Béret, ..."), that one goes."""
    name = NAME if NAME.search(text) else ANY_NAME
    return name.sub("", text, count=1).strip(" ,.!?")


CHIME = "/System/Library/Sounds/Tink.aiff"  # macOS's own short sound: "I heard you"


def chime():
    """A short sound when a wake-up is confirmed (not waited for)."""
    if sys.platform != "darwin" or not Path(CHIME).is_file():
        return None
    try:
        return subprocess.Popen(["afplay", "-v", "0.6", CHIME], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return None


PIPER_PLUGIN = "piper"
PIPER_SPEED = {"slow": 1.15, "normal": 1.0, "fast": 0.88}  # Piper's length scale
_piper_voices = {}


def piper_wav(folder, text, settings):
    """`text` said by a Piper voice (the `piper` plugin: anna, berta or imre, at its speed) -> WAV bytes."""
    import io
    import wave
    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:
        from piper import PiperVoice, SynthesisConfig
    name = settings.get("voice") if settings.get("voice") in ("anna", "berta", "imre") else "anna"
    key = (str(folder), name)
    if key not in _piper_voices:
        _piper_voices[key] = PiperVoice.load(str(Path(folder) / "voices" / ("hu_HU-%s-medium.onnx" % name)))
    config = SynthesisConfig(length_scale=PIPER_SPEED.get(settings.get("speed"), 1.0))
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        _piper_voices[key].synthesize_wav(text[:600], file, syn_config=config)
    return out.getvalue()


def piper_say(folder, text, settings):
    """The answer with a Piper voice, played by the machine (macOS `afplay`), not waited for -> the playing process;
    the WAV goes when it has been played."""
    if sys.platform != "darwin" or not text:
        return None
    import os
    import tempfile
    data = piper_wav(folder, text, settings)
    handle, path = tempfile.mkstemp(prefix="george-voice-", suffix=".wav")
    with os.fdopen(handle, "wb") as file:
        file.write(data)
    process = subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def clean():
        process.wait()
        os.unlink(path)
    threading.Thread(target=clean, daemon=True, name="voice-clean").start()
    return process


def say_wav(text, language="hu"):
    """`text` in the machine's own voice as WAV bytes (macOS `say`), or None where there is none."""
    if sys.platform != "darwin" or not text:
        return None
    import os
    import tempfile
    handle, path = tempfile.mkstemp(prefix="george-say-", suffix=".wav")
    os.close(handle)
    try:
        voice = ["-v", "Tünde"] if language == "hu" else []
        done = subprocess.run(["say", *voice, "-o", path, "--file-format=WAVE", "--data-format=LEI16@22050", text[:400]],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        return Path(path).read_bytes() if done.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        os.unlink(path)


def say(text, language="hu"):
    """The answer aloud with the machine's own voice (macOS `say`; a Hungarian voice when there is one), started and
    not waited for: the listening goes on, and a new "Hé, Perec" stops it. -> the speaking process, or None."""
    if sys.platform != "darwin" or not text:
        return None
    voice = ["-v", "Tünde"] if language == "hu" else []
    try:
        return subprocess.Popen(["say", *voice, text[:400]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return None


class Listener:
    """Listens while both plugins are on the central's controller and the listening is turned on (the wake word
    plugin's settings); stops when either goes. `answer(text) -> str`: what the assistant says to a command."""

    def __init__(self, plugin_path, settings, answer, log=print, source=microphone, speak=say, ding=chime,
                 wake_factory=WakeWord, whisper_factory=Whisper, activate=None, changed=lambda: None, mute_file=None,
                 clock=time.monotonic):
        """`mute_file`: where the muting is kept (it stays muted after a restart)."""
        self.plugin_path, self.settings, self.answer, self.log = plugin_path, settings, answer, log
        self.changed, self.mute_file, self.clock = changed, mute_file, clock
        self.source, self.speak, self.ding = source, speak, ding
        self.wake_factory, self.whisper_factory = wake_factory, whisper_factory
        self.activate = activate or (lambda path: None)
        self.lock = threading.Lock()
        self.state = {"state": "off", "heard": None, "answer": None, "at": None, "error": None, "woke_at": None}
        self.thread, self.stopping, self.running_paths = None, threading.Event(), None
        self.speaking = None  # the answer being said (a process with poll / terminate), or None
        self.muted = bool(mute_file) and Path(mute_file).is_file()

    def status(self):
        with self.lock:
            return dict(self.state)

    def _set(self, **values):
        with self.lock:
            before = dict(self.state)
            self.state.update(values)
            moved = self.state != before
        if moved:
            self.changed()  # every page shows whether it listens

    def available(self):
        """The two plugins' folders when both are here and the listening is turned on, else None."""
        wake, whisper = self.plugin_path(WAKE_PLUGIN), self.plugin_path(WHISPER_PLUGIN)
        if wake is None or whisper is None or not self.settings().get("listen", True):
            return None
        return wake, whisper

    def wanted(self):
        return None if self.muted else self.available()

    def _talking(self):
        return self.speaking is not None and self.speaking.poll() is None

    def _hush(self):
        """Stops the answer being said (a new "Hé, Perec" interrupts it; muting too)."""
        if self._talking():
            try:
                self.speaking.terminate()
            except OSError:
                pass
        self.speaking = None

    def forget(self):
        """What it heard and answered last goes (the user deleted their conversation)."""
        self._set(heard=None, answer=None, at=None)

    def mute(self, muted):
        """Anyone may mute it (the microphone is closed, not only ignored) and turn it back on."""
        self.muted = bool(muted)
        if self.muted:
            self._hush()
        if self.mute_file:
            path = Path(self.mute_file)
            if self.muted:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("muted\n", encoding="ascii")
            else:
                path.unlink(missing_ok=True)
        self.tick()

    def tick(self):
        """Starts or stops the listening as the plugins and the settings say (called every few seconds)."""
        wanted = self.wanted()
        alive = self.thread is not None and self.thread.is_alive()
        if alive and wanted != self.running_paths:
            self.stopping.set()
            self.thread.join(timeout=5)
            alive = False
        if wanted is None:
            state = "muted" if self.muted and self.available() is not None else "off"
            if self.status()["state"] != state and (self.status()["state"] != "unsupported" or self.muted):
                self._set(state=state, error=None)
            return
        if not alive and self.status()["state"] not in ("unsupported",):
            self.stopping = threading.Event()
            self.running_paths = wanted
            self.thread = threading.Thread(target=self._run, args=(wanted, self.stopping), daemon=True, name="voice")
            self.thread.start()

    def stop(self):
        self.stopping.set()

    def _run(self, paths, stopping):
        import numpy as np
        wake_path, whisper_path = paths
        self._set(state="starting", error=None)
        try:
            self.activate(wake_path)
            self.activate(whisper_path)
            wake, whisper = self.wake_factory(wake_path), self.whisper_factory(whisper_path)
            chunks = self.source()
            history = collections.deque(maxlen=int(3 * RATE / STEP))
            self._set(state="listening")
            self.log("voice: listening for \"Hé, Perec\"")
            for chunk in chunks:
                if stopping.is_set():
                    break
                history.append(chunk)
                if self.speaking is not None and not self._talking():  # the answer has been said
                    self.speaking = None
                    self._set(state="listening")
                threshold = THRESHOLDS.get(self.settings().get("sensitivity"), THRESHOLDS["medium"])
                if wake.score(chunk) < threshold:
                    continue
                heard = np.concatenate(list(history))[-int(WAKE_SECONDS * RATE):]
                self._woken(heard, chunks, whisper, stopping)
                history.clear()
                wake.steps = 0  # the next wake-up only after its buffers hold new sound
                if not stopping.is_set() and not self._talking():
                    self._set(state="listening")
        except Unsupported as error:
            self._set(state="unsupported", error=str(error))
        except Exception as error:  # told on every page; tried again at the next tick
            self.log("voice: stopped: %s" % error)
            self._set(state="failed", error=str(error)[:200])
            time.sleep(5)

    def _record(self, chunks, seconds, stopping, start_wait=START_WAIT):
        """The command: until 0.8 s of silence after some speech, or the limit; with no speech, it gives up
        `start_wait` seconds of real time from now (sound buffered while Whisper checked does not use it up)."""
        import numpy as np
        parts, quiet, spoke, give_up = [], 0.0, False, self.clock() + start_wait
        for chunk in chunks:
            parts.append(chunk)
            loud = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2))) > 300
            spoke = spoke or loud
            quiet = 0.0 if loud else quiet + STEP / RATE
            if stopping.is_set() or len(parts) * STEP / RATE >= seconds + start_wait or (spoke and quiet >= SILENCE_END) \
                    or (not spoke and self.clock() >= give_up):
                break
        return np.concatenate(parts) if parts else np.zeros(0, np.int16), spoke

    @staticmethod
    def _take(chunks, seconds):
        """The next `seconds` of sound, whatever it is."""
        import numpy as np
        parts = []
        for chunk in chunks:
            parts.append(chunk)
            if len(parts) * STEP / RATE >= seconds:
                break
        return np.concatenate(parts) if parts else np.zeros(0, np.int16)

    def _woken(self, heard, chunks, whisper, stopping):
        """A wake-up: checked at once (the wake word and 0.4 s after it), so the sign says "Hearing…" and an answer
        being said stops right away; then the command, until silence."""
        import numpy as np
        self._set(state="checking")
        early = self._take(chunks, 0.4)
        wake_text = whisper.text(np.concatenate([heard, early]), PROMPT)
        if not CONFIRM.search(wake_text):
            self.log("voice: a wake-up not confirmed")  # what was heard is not written anywhere
            if self._talking():
                self._set(state="answering")
            return
        self._hush()  # "Hé, Perec" while it talks: it stops and listens to the new command
        self._set(woke_at=time.time())  # the voice's user's chat opens
        if self.settings().get("chime", True):
            self.ding()
        rest, _ = self._record(chunks, COMMAND_MAX, stopping)
        after = np.concatenate([early, rest])
        said = whisper.text(np.concatenate([heard, after]), PROMPT)
        command = command_of(said)
        if not command:  # "Hé, Perec" and nothing in the 5 s after the sound: back to listening
            return
        self._set(state="answering", heard=command, at=time.time())
        reply = self.answer(command)
        self._set(answer=reply)
        self.speaking = self.speak(reply) if self.settings().get("speak", True) else None
