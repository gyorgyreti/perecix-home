"""Makes and measures the wake word model of the `wakeword` plugin ("Hé, Perec"; server/voice.py listens with it).

    python -m tools.wakeword phrases anna       the training features of one speaker's synthetic phrases (all three needed)
    python -m tools.wakeword speech anna        the same of their real speech (slow; needed once, whatever the phrase is)
    python -m tools.wakeword train              the model of all three -> <work>/he_perec.onnx
    python -m tools.wakeword train --without anna   a model that never heard Anna -> <work>/without_anna.onnx
    python -m tools.wakeword measure anna       that model on Anna's wake words and on similar phrases, Whisper too
    python -m tools.wakeword mistakes anna --part 1/3   and on her real speech, where every wake-up is a mistake

A developer's tool: it needs torch, scipy, av, openwakeword, piper-tts and faster-whisper in the environment (none of
them is needed to run Perecix Home), and in --data (data/wakeword, not in git):
  datasets/<speaker>/   OHF-Voice voice-datasets, Hungarian (CC0): real speech, where nobody says the wake word
  whisper/small/        the whisper plugin's model
  models/               melspectrogram.onnx, embedding_model.onnx (the wakeword plugin's), hu_HU-<speaker>-medium.onnx
                        with its .json (the piper plugin's)
Only these go into the model, all of them CC0, so it can be MIT. A household's own recordings may be measured
(`mistakes --recording x.wav`), but do not go into the model everybody gets.

The three Piper voices were trained on the same three speakers, so a model made without one of them is measured on a
person it never heard, on both their synthetic wake words and all of their real speech.
"""

import argparse
import glob
import sys
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import voice  # noqa: E402

SPEAKERS = ("anna", "berta", "imre")
RATE, CLIP = voice.RATE, 2 * voice.RATE  # 2 s windows; the model sees the last 16 embeddings of them (1.28 s)
WAKE = ["Hé, Perec!", "Hé Perec!", "Hé Perec.", "Hé, Perec?", "Hé, Perec,", "He, Perec!", "Héj, Perec!", "Hé, Perecz!"]
# What must not wake it: the word without "hé", words like it, and "hé" with something else.
NEAR = ["Perec.", "Perec!", "Egy perec.", "Kérek egy perecet.", "Sós perec.", "Finom ez a perec.", "Persze.", "Persze!",
        "Hát persze!", "Igen, persze.", "Hé, persze!", "Perc.", "Egy perc.", "Öt perc.", "Egy perc múlva.", "Hé, egy perc!",
        "Még két perc.", "Perces.", "Hé, Peti!", "Hé, Feri!", "Hé, Berci!", "Hé, gyere!", "Hé, gyerek!", "Hé, gyerekek!",
        "Hé, figyelj!", "Hé, várj!", "Hé, te!", "Hé!", "Hé, merre?", "Hé, Teréz!", "Hé, Ferenc!", "Hé, ember!",
        "Herceg.", "Keret.", "Képet.", "Kerek.", "Hé, kerek!", "Eperet.", "Te gyerek!", "Hé, pedig!", "Hé, beteg!",
        "Meleg.", "Szeretlek.", "Hé, George!", "Berec.", "Ferenc.", "Hét perc.", "Hét perec.", "Hétperces.", "Kevesebb."]
# Said in the measuring only: not one of these sentences is in the training.
COMMANDS = ["Kapcsold fel a lámpát.", "Hány fok van a nappaliban?", "Húzd le a redőnyt a hálóban.", "Mennyit fogyaszt a mosógép?"]
SIMILAR = {
    "perec": ["Vettem egy perecet a pékségben.", "A perec ma nagyon finom.", "Ki kér még perecet?", "Van itt perec."],
    "persze": ["Persze, mindjárt megyek.", "Hát persze, hogy tudom.", "Igen, persze, jöhetsz.", "Hé, persze, gyere csak."],
    "perc": ["Öt perc múlva ott vagyok.", "Várj egy percet!", "Hé, két perc és kész.", "Tíz perc alatt odaérünk."],
    "hey + other": ["Hé, Peti, gyere ide!", "Hé, gyerekek, kész az ebéd!", "Hé, Feri, figyelj csak!", "Hé, te ott!"]}


def to_rate(audio, rate):
    from scipy.signal import resample_poly
    g = np.gcd(rate, RATE)
    return resample_poly(audio, RATE // g, rate // g).astype(np.float32)


def pitched(audio, factor):
    """Higher and faster (above 1) or deeper and slower (below 1)."""
    from scipy.signal import resample_poly
    return resample_poly(audio, 100, int(100 * factor)).astype(np.float32)


class Speaker:
    def __init__(self, data, name):
        from piper import PiperVoice
        self.voice = PiperVoice.load(str(data / "models" / f"hu_HU-{name}-medium.onnx"))

    def say(self, text, length=1.0, noise=0.667, noise_w=0.8):
        from piper import SynthesisConfig
        config = SynthesisConfig(length_scale=length, noise_scale=noise, noise_w_scale=noise_w)
        parts = [np.frombuffer(part.audio_int16_bytes, np.int16) for part in self.voice.synthesize(text, syn_config=config)]
        audio = to_rate(np.concatenate(parts).astype(np.float32) / 32768, self.voice.config.sample_rate)
        loud = np.where(np.abs(audio) > 0.01)[0]
        return audio[max(0, loud[0] - 800):loud[-1] + 800] if len(loud) else audio

    def person(self, text, rng):
        """The text as somebody else would say it: another pitch (a woman's voice down to a man's and back), another
        tempo, another way of saying it."""
        pitch = np.exp(rng.uniform(np.log(0.68), np.log(1.4)))
        said = self.say(text, rng.uniform(0.75, 1.25) * pitch, rng.uniform(0.3, 1.0), rng.uniform(0.4, 1.0))
        return pitched(said, pitch)


def real_speech(data, name, limit=None):
    """The speaker's real recordings (sorted: always the same); `limit`: that many of them, evenly spread."""
    import av
    paths = sorted(path for path in glob.glob(str(data / "datasets" / name / "**" / "*"), recursive=True)
                   if path.endswith((".webm", ".flac")))
    clips = []
    for path in paths[::max(1, len(paths) // limit)] if limit else paths:
        with av.open(path) as container:
            resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
            parts = [out.to_ndarray().reshape(-1) for frame in container.decode(audio=0) for out in resampler.resample(frame)]
        if parts:
            clips.append(np.concatenate(parts).astype(np.float32))
    return clips


class Room:
    """Other voices, rooms, distances and noises out of one clean clip."""

    def __init__(self, seed, speech):
        self.rng, self.speech = np.random.default_rng(seed), speech

    def noise(self, length=CLIP):
        white = self.rng.standard_normal(length)
        if self.rng.random() < 0.3:
            return white.astype(np.float32)
        spectrum = np.fft.rfft(white) / np.maximum(1, np.arange(length // 2 + 1)) ** self.rng.uniform(0.3, 1.0)
        sound = np.fft.irfft(spectrum, length)
        return (sound / (np.std(sound) + 1e-9)).astype(np.float32)

    def talk(self, length=CLIP):
        clip = self.speech[self.rng.integers(len(self.speech))]
        if len(clip) < length:
            return np.pad(clip, (0, length - len(clip)))
        start = self.rng.integers(len(clip) - length + 1)
        return clip[start:start + length]

    def echo(self, audio):
        rt60 = self.rng.uniform(0.15, 0.7)
        t = np.arange(int(RATE * rt60)) / RATE
        tail = self.rng.standard_normal(len(t)) * np.exp(-6.9 * t / rt60) * self.rng.uniform(0.02, 0.25)
        tail[0] = 1.0
        from scipy.signal import fftconvolve
        return fftconvolve(audio, tail / np.sqrt(np.sum(tail ** 2)))[:len(audio) + RATE // 5].astype(np.float32)

    def other_voice(self, audio):
        """Slower and deeper, or faster and higher: other people."""
        return pitched(audio, self.rng.uniform(0.82, 1.25))

    def window(self, audio, after=None):
        """A 2 s window where `audio` ends in the last quarter second; `after`: the speech that goes on after it."""
        if self.rng.random() < 0.6:
            audio = self.other_voice(audio)
        if self.rng.random() < 0.6:
            audio = self.echo(audio)
        late = int(self.rng.uniform(0, 0.25) * RATE)
        audio = audio[-(CLIP - late):]
        window = np.zeros(CLIP, np.float32)
        window[CLIP - late - len(audio):CLIP - late] = audio
        level = np.sqrt(np.mean(audio ** 2)) + 1e-9
        if after is not None and late:
            window[CLIP - late:] += after[:late]
        kind = self.rng.random()
        if kind < 0.85:
            sound = self.talk() if kind < 0.3 else self.noise()
            window += sound * level / (np.sqrt(np.mean(sound ** 2)) + 1e-9) / 10 ** (self.rng.uniform(5, 35) / 20)
        return self.volume(window)

    def volume(self, window):
        return window / (np.max(np.abs(window)) + 1e-9) * 10 ** (self.rng.uniform(-30, -1) / 20)


def embedder(data):
    from openwakeword.utils import AudioFeatures
    features = AudioFeatures(melspec_model_path=str(data / "models" / "melspectrogram.onnx"),
                             embedding_model_path=str(data / "models" / "embedding_model.onnx"),
                             inference_framework="onnx", ncpu=2)

    def embed(windows):
        batches = [np.stack(windows[i:i + 256]) for i in range(0, len(windows), 256)]
        return np.concatenate([features.embed_clips((np.clip(batch, -1, 1) * 32767).astype(np.int16), batch_size=256)[:, -16:, :]
                               for batch in batches]).astype(np.float32)
    return embed


def make_phrases(data, work, name):
    speaker, seed = Speaker(data, name), SPEAKERS.index(name) + 1
    room, embed = Room(seed, real_speech(data, name, 300)), embedder(data)
    wake = [speaker.person(text, room.rng) for text in WAKE for _ in range(60)]
    near = [speaker.person(text, room.rng) for text in NEAR for _ in range(16)]
    save(work / f"phrases_{name}.npz", {
        "wake": embed([room.window(audio, room.talk() if room.rng.random() < 0.4 else None) for audio in wake for _ in range(5)]),
        "near": embed([room.window(audio) for audio in near for _ in range(3)])})


def make_speech(data, work, name):
    """2 s windows at every 0.4 s, as recorded and as other people would say it; and noise."""
    clips, embed, windows = real_speech(data, name), embedder(data), []
    room = Room(SPEAKERS.index(name) + 1, clips)
    for clip in clips:
        for version in (clip, room.other_voice(clip)):
            for start in range(0, max(1, len(version) - CLIP), int(0.4 * RATE)):
                piece = version[start:start + CLIP]
                window = np.pad(piece, (CLIP - len(piece), 0))
                if room.rng.random() < 0.3:
                    window = window + room.noise() * room.rng.uniform(0.001, 0.02)
                windows.append(room.volume(window))
    save(work / f"speech_{name}.npz", {"speech": embed(windows), "noise": embed([room.volume(room.noise()) for _ in range(1000)])})


def save(path, sets):
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, **sets)
    print(path, {key: value.shape[0] for key, value in sets.items()})


def train(data, work, without=None):
    import torch
    from torch import nn
    torch.manual_seed(7)
    torch.set_num_threads(3)
    loaded = [{**np.load(work / f"phrases_{name}.npz"), **np.load(work / f"speech_{name}.npz")} for name in SPEAKERS if name != without]
    sets = {key: np.concatenate([item[key] for item in loaded]) for key in loaded[0]}
    negatives = np.concatenate([sets["near"], sets["speech"], sets["noise"]])
    x = torch.tensor(np.concatenate([sets["wake"], negatives]))
    y = torch.cat([torch.ones(len(sets["wake"])), torch.zeros(len(negatives))])
    base = np.concatenate([np.full(len(sets["near"]), 4.0), np.ones(len(negatives) - len(sets["near"]))])

    def fit(weights, epochs=25):
        model = nn.Sequential(nn.Flatten(), nn.Linear(16 * 96, 128), nn.LayerNorm(128), nn.ReLU(), nn.Dropout(0.3),
                              nn.Linear(128, 64), nn.LayerNorm(64), nn.ReLU(), nn.Linear(64, 1), nn.Sigmoid())
        weight = torch.tensor(np.concatenate([np.full(len(sets["wake"]), 0.3 * weights.sum() / len(sets["wake"])), weights]),
                              dtype=torch.float32)
        optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-2)
        schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, epochs)
        for _ in range(epochs):
            for index in torch.randperm(len(x)).split(1024):
                loss = (nn.functional.binary_cross_entropy(model(x[index]).squeeze(1), y[index], reduction="none") * weight[index]).mean()
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
            schedule.step()
        return model.eval()

    model = fit(base)
    with torch.no_grad():  # what the first model takes for the wake word counts much more the second time
        taken = torch.cat([model(part).squeeze(1) for part in torch.tensor(negatives).split(8192)]).numpy()
    model = fit(base * np.where(taken > 0.05, 15.0, 1.0))
    path = work / (f"without_{without}.onnx" if without else "he_perec.onnx")
    torch.onnx.export(model, torch.zeros(1, 16, 96), str(path), input_names=["input"], output_names=["output"],
                      opset_version=13, dynamo=False)
    print(path)


class Measure:
    """The product's own listening (voice.Features, the model, voice.CONFIRM on Whisper's text) on a given sound."""

    def __init__(self, data, model, threads=2):
        import onnxruntime
        from faster_whisper import WhisperModel
        self.data, self.model = data, onnxruntime.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        self.whisper = voice.Whisper.__new__(voice.Whisper)
        self.whisper.model = WhisperModel(str(data / "whisper" / "small"), device="cpu", compute_type="int8", cpu_threads=threads)

    def scores(self, audio):
        features = voice.Features(self.data / "models" / "melspectrogram.onnx", self.data / "models" / "embedding_model.onnx")
        found = []
        for i in range(0, len(audio) - voice.STEP + 1, voice.STEP):
            score = float(self.model.run(None, {"input": features.step(audio[i:i + voice.STEP])})[0][0][0])
            found.append(score if i >= voice.WARMUP_STEPS * voice.STEP else 0.0)
        return np.array(found)

    def wakes(self, scores, threshold):
        """The steps where it wakes; as the listener does, the next one only after its buffers are full again."""
        found, free = [], 0
        for step in np.where(scores >= threshold)[0]:
            if step >= free:
                found.append(int(step))
                free = step + voice.WARMUP_STEPS + 5
        return found

    def confirmed(self, audio, step):
        end = (step + 1) * voice.STEP
        heard = audio[max(0, end - int(voice.WAKE_SECONDS * RATE)):end + int(0.4 * RATE)]
        return bool(voice.CONFIRM.search(self.whisper.text(heard, voice.PROMPT)))


def as_int16(audio, peak=0.35):
    return (audio / (np.max(np.abs(audio)) + 1e-9) * peak * 32767).astype(np.int16)


def measure_phrases(measure, groups, room):
    """groups {label: [clean clips]}: each clip alone in a room, after 2.6 s and before 1 s of quiet noise."""
    for label, clips in groups.items():
        found = {key: [0, 0] for key in voice.THRESHOLDS}
        for clip in clips:
            clip = room.echo(clip) if room.rng.random() < 0.5 else clip
            audio = np.concatenate([np.zeros(int(2.6 * RATE), np.float32), clip, np.zeros(RATE, np.float32)])
            audio += room.noise(len(audio)) * np.sqrt(np.mean(clip ** 2)) / 10 ** (room.rng.uniform(12, 30) / 20)
            audio = as_int16(audio)
            scores, checked = measure.scores(audio), {}
            for key, threshold in voice.THRESHOLDS.items():
                steps = measure.wakes(scores, threshold)
                for step in steps:
                    if step not in checked:
                        checked[step] = measure.confirmed(audio, step)
                found[key][0] += bool(steps)
                found[key][1] += any(checked[step] for step in steps)
        print("%-12s %3d said | woke, and confirmed by Whisper: %s" % (label, len(clips), ", ".join(
            "%s %d, %d" % (key, *value) for key, value in found.items())), flush=True)


def measure_long(measure, audio, label):
    hours, scores, checked = len(audio) / RATE / 3600, measure.scores(audio), {}
    for key, threshold in voice.THRESHOLDS.items():
        steps = measure.wakes(scores, threshold)
        for step in steps:
            if step not in checked:
                checked[step] = measure.confirmed(audio, step)
        passed = sum(checked[step] for step in steps)
        print("%s, %.2f h, %s: woke by mistake %d (%.1f/h), confirmed by Whisper %d (%.2f/h)"
              % (label, hours, key, len(steps), len(steps) / hours, passed, passed / hours), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("phrases", "speech", "train", "measure", "mistakes"))
    parser.add_argument("speaker", nargs="?", choices=SPEAKERS)
    parser.add_argument("--without", choices=SPEAKERS)
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "wakeword")
    parser.add_argument("--work", type=Path, help="where the features and models are made (default: <data>/work/he_perec)")
    parser.add_argument("--part", default="1/1", help="mistakes: the k-th of n parts of the real speech (run them side by side)")
    parser.add_argument("--recording", type=Path, help="mistakes: a 16 kHz mono WAV with no wake word in it, with the full model")
    args = parser.parse_args()
    work, started = args.work or args.data / "work" / "he_perec", time.monotonic()
    if args.step in ("phrases", "speech"):
        {"phrases": make_phrases, "speech": make_speech}[args.step](args.data, work, args.speaker)
    elif args.step == "train":
        train(args.data, work, args.without)
    elif args.recording:
        with wave.open(str(args.recording)) as file:
            audio = np.frombuffer(file.readframes(file.getnframes()), np.int16)
        measure_long(Measure(args.data, work / "he_perec.onnx"), audio, args.recording.name)
    elif args.step == "mistakes":
        part, parts = map(int, args.part.split("/"))
        audio = as_int16(np.concatenate(real_speech(args.data, args.speaker)[part - 1::parts]))
        measure_long(Measure(args.data, work / f"without_{args.speaker}.onnx", 1), audio, f"{args.speaker} {args.part}")
    else:
        speaker, room = Speaker(args.data, args.speaker), Room(99, [])
        wake = [speaker.say(f"Hé, Perec! {command}", length) for command in COMMANDS for length in (0.85, 1.0, 1.15)]
        wake += [speaker.say("Hé, Perec!", length, noise) for length in (0.8, 0.9, 1.0, 1.1) for noise in (0.5, 0.65, 0.8)]
        measure = Measure(args.data, work / f"without_{args.speaker}.onnx")
        measure_phrases(measure, {"hé, perec": wake, **{
            label: [speaker.say(text, length) for text in texts for length in (0.85, 1.0, 1.15)] for label, texts in SIMILAR.items()}}, room)
    print("%.0f s" % (time.monotonic() - started))


if __name__ == "__main__":
    main()
