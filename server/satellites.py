"""Voice satellites: microphones (with speakers) in the home's other rooms, each talking to the assistant for its room.

A satellite is an ESPHome voice device the central connects to with its key (server/satellite_link.py), or a simulated
one (server/satellite_mock.py). For each, a Station keeps the connection, and works through what it hears:

    wake word (the central's model on its sound, or the satellite's own) -> which microphone heard it the clearest
    (voice.Arbiter) -> Whisper confirms -> the command until silence -> Whisper -> the assistant, with the satellite's
    room -> the answer in words to that satellite only

- **Sound stays at home:** it goes from the satellite to the central, encrypted, and nowhere else; it is not kept.
- **A command half heard is no command:** when the satellite is muted, its connection breaks or it stops while someone
  speaks, what was said so far is thrown away.
- **Muted** means the satellite is told to stop its microphone, and whatever would still come is dropped unheard. It
  stays so after a restart and after another controller takes the central's role over (it is in the database).
"""

import array
import io
import json
import queue
import threading
import time
import uuid
import wave

from drivers._core.errors import DriverError
from server import satellite_link as link_module
from server import voice
from server.errors import ApiFailure
from server.satellite_mock import MockSatellite, SimulatedEars, simulated_key

BACKOFF = (2, 5, 10, 30, 60)       # s between the tries to connect
HISTORY = int(3 * voice.RATE / voice.STEP)
QUIET_STREAM = 8.0                 # s: the satellite said it would send sound, and none came
SPEECH_LEVEL, SPEECH_OVER_NOISE = 300, 2.5  # speech: louder than this, and than so many times the room's noise
FRAME_BYTES = 1024                 # the answer's sound in one message: 32 ms
AHEAD = 0.25                       # s of the answer sent ahead of its playing (the satellite's buffer is 0.5 s)
MAX_SATELLITES = 16
WAKE_NAME = "Hé, Perec"


class Stopped(Exception):
    """What was being heard is no more: muted, disconnected, or the satellite stopped it."""


def pcm16k(wav):
    """A WAV's sound as the satellites play it: 16 kHz, mono, 16 bit (linear steps between samples)."""
    with wave.open(io.BytesIO(wav)) as file:
        rate, channels, width = file.getframerate(), file.getnchannels(), file.getsampwidth()
        if width != 2:
            raise ValueError("16-bit sound only")
        samples = array.array("h", file.readframes(file.getnframes()))
    if channels > 1:
        samples = samples[::channels]
    if rate == voice.RATE or not samples:
        return samples.tobytes()
    out, last = array.array("h"), len(samples) - 1
    for index in range(int(len(samples) * voice.RATE / rate)):
        place = index * rate / voice.RATE
        at = min(int(place), last)
        out.append(int(samples[at] + (samples[min(at + 1, last)] - samples[at]) * (place - at)))
    return out.tobytes()


class PluginEars:
    """The wake word model (one per satellite: it remembers the last seconds) and the shared Whisper."""

    def __init__(self, wake_folder, whisper_folder, whisper, activate, threshold):
        activate(wake_folder)
        activate(whisper_folder)
        self.wake_folder, self.whisper, self.threshold = wake_folder, whisper(whisper_folder), threshold
        self.reset()

    def reset(self):
        if not hasattr(self, "wake"):
            self.wake = voice.WakeWord(self.wake_folder)
        self.wake.steps = 0

    def score(self, chunk):
        import numpy as np
        return self.wake.score(np.array(chunk, np.int16)) - self.threshold() + 0.5  # 0.5: woken, at any sensitivity

    def text(self, samples):
        import numpy as np
        return self.whisper.text(np.array(samples, np.int16), voice.PROMPT)


class Station:
    """One satellite's connection and conversation, on its own thread."""

    def __init__(self, owner, row, connect=link_module.local_connection):
        self.owner, self.row, self.connect = owner, row, connect
        self.id = row["id"]
        self.lock = threading.RLock()
        self.state, self.online, self.error, self.info = "connecting", False, None, {}
        self.sound, self.wake = queue.Queue(maxsize=2000), threading.Event()
        self.link, self.run, self.subscribed = None, 0, False  # run: the number of the current question
        self.talk = {"id": None, "at": 0.0}
        self.stopping, self.ears = False, None
        self.thread = threading.Thread(target=self._loop, daemon=True, name="satellite-%s" % self.id[:6])

    # ---- from outside ----

    def start(self):
        self.thread.start()

    def muted(self):
        return bool(self.row["muted"]) or self.owner.all_muted

    def refresh(self):
        """The muting, the settings or the plugins may have changed: what is being heard goes at once if muted."""
        if self.muted():
            self._drop()
            self._subscribe(False)
        self.wake.set()

    def close(self):
        self.stopping = True
        self._drop()
        link = self.link
        if link:
            link.close()
        self.wake.set()

    def set(self, state, error=None):
        with self.lock:
            changed = (self.state, self.error) != (state, error)
            self.state, self.error = state, error
        if changed:
            self.owner.changed()

    # ---- the link's events (its reader's thread) ----

    def _drop(self):
        """The current question ends here: its sound goes, and whoever works on it stops (Stopped)."""
        with self.lock:
            self.run += 1
            self.sound = queue.Queue(maxsize=2000)
        self.wake.set()

    def _on_start(self, wake_wanted):
        with self.lock:
            self._drop()
            if self.muted() or not self.subscribed:
                return
            self.asked = (self.run, wake_wanted)
        self.wake.set()

    def _on_audio(self, data):
        with self.lock:
            if self.muted() or not self.subscribed:
                return  # nobody may hear it
            try:
                self.sound.put_nowait(data)
            except queue.Full:
                pass

    def _on_lost(self):
        self._drop()
        with self.lock:
            self.online = self.subscribed = False

    def _subscribe(self, on):
        with self.lock:
            link, was = self.link, self.subscribed
            if link is None or was == on:
                return
            self.subscribed = on
        self.owner.arbiter.listening(self.id, on)
        link.subscribe(on)

    # ---- its thread ----

    asked = None

    def _loop(self):
        failures = 0
        while not self.stopping:
            try:
                self._connect()
                failures = 0
                self._stay()
                if not self.stopping:
                    self.set("offline")
            except DriverError as error:
                wrong = error.code in ("auth_failed", "unsupported", "not_local")
                self.set({"auth_failed": "wrong_key"}.get(error.code, "offline"), error.code)
                failures = max(failures, 3 if wrong else 0)  # nothing changes by itself soon
            except Exception as error:  # a fault with one satellite never stops the others; it tries again
                self.owner.log("satellite %s: %s: %s" % (self.id[:6], type(error).__name__, error))
                self.set("offline", "failed")
            self.owner.arbiter.listening(self.id, False)
            link, self.link = self.link, None
            if link:
                link.close()
            if not self.stopping:
                self.wake.clear()
                self.wake.wait(self.owner.backoff[min(failures, len(self.owner.backoff) - 1)])
                failures += 1

    def _connect(self):
        host, port, key = self.owner.address(self.row)
        link = link_module.SatelliteLink(host, port, key, self.connect)
        link.on_start, link.on_audio, link.on_stop, link.on_lost = self._on_start, self._on_audio, self._drop, self._on_lost
        link.open()
        with self.lock:
            self.link, self.info, self.online = link, link.info, link.connected
        if link.info.get("mac") and self.row.get("mac") and link.info["mac"] != self.row["mac"]:
            raise DriverError("auth_failed", "another device answers at this address")

    def _stay(self):
        """While connected: listens when it may, and serves each question."""
        while not self.stopping and self.link.connected:
            self.wake.clear()
            if self.muted():
                self._subscribe(False)
                self.set("muted")
            elif not self.owner.can_hear(self.row):
                self._subscribe(False)
                self.ears = None
                self.set("no_plugins")
            else:
                if self.ears is None:
                    self.set("starting")
                    self.ears = self.owner.make_ears(self.row)
                self._subscribe(True)
                with self.lock:
                    asked, self.asked = self.asked, None
                if asked:
                    self._question(*asked)
                    continue
                self.set("listening")
            self.wake.wait(self.owner.recheck)

    def _question(self, run, wake_wanted):
        link, follow_up = self.link, self.talk.pop("go_on", False)
        try:
            link.accept(True)
            link.event(link_module.RUN_START)
            self._converse(run, wake_wanted, follow_up and not wake_wanted)
        except Stopped:
            pass
        except Exception as error:  # told to the satellite; the next question starts anew
            self.owner.log("satellite %s: %s: %s" % (self.id[:6], type(error).__name__, error))
            link.event(link_module.ERROR, code="failed", message="Perecix Home")
        link.event(link_module.RUN_END)

    def _alive(self, run):
        if self.run != run or self.stopping or self.muted() or not self.link.connected:
            raise Stopped()

    def _chunks(self, run):
        """The satellite's sound in 80 ms steps, while this question lives."""
        pending, size, quiet_since = bytearray(), voice.STEP * 2, time.monotonic()
        while True:
            self._alive(run)
            try:
                pending += self.sound.get(timeout=0.5)
                quiet_since = time.monotonic()
            except queue.Empty:
                if time.monotonic() - quiet_since > QUIET_STREAM:
                    raise Stopped()
                continue
            while len(pending) >= size:
                yield array.array("h", bytes(pending[:size]))
                del pending[:size]

    def _converse(self, run, wake_wanted, follow_up):
        link, ears, chunks, heard = self.link, self.ears, self._chunks(run), array.array("h")
        noise = 0.0
        if wake_wanted:
            link.event(link_module.WAKE_WORD_START)
            heard, noise = self._wait_wake(chunks, ears)
            link.event(link_module.WAKE_WORD_END, wake_word_phrase=WAKE_NAME)
        elif not follow_up and not self.owner.arbiter.claim(self.id):
            link.event(link_module.ERROR, code="duplicate_wake_up_detected", message="Another one answers")
            return
        self.set("hearing")
        link.event(link_module.STT_START)
        said, spoke = self._record(chunks, noise)
        link.event(link_module.STT_VAD_END)
        self.set("answering")
        text = ears.text(heard + said) if spoke or heard else ""
        command = voice.command_of(text) if wake_wanted or voice.CONFIRM.search(text) else voice.as_meant(text)
        self._alive(run)  # muted or gone while it was written down: not carried out
        if not command:
            link.event(link_module.ERROR, code="stt-no-text-recognized", message="Nothing was said")
            return
        link.event(link_module.STT_END, text=command)
        link.event(link_module.INTENT_START)
        now = time.monotonic()
        if now - self.talk["at"] > self.owner.TALK_SECONDS:
            self.talk = {"id": None, "at": now}
        reply, self.talk["id"], go_on = self.owner.answer(self.row, command, self.talk["id"])
        self.talk.update(at=time.monotonic(), go_on=go_on)
        link.event(link_module.INTENT_END, conversation_id=self.talk["id"] or "", continue_conversation=int(go_on))
        self._speak(run, reply)

    def _wait_wake(self, chunks, ears):
        """Until "Hé, Perec" is heard, it is this satellite's to answer and Whisper confirms it -> the sound of it, and
        the room's noise level."""
        ears.reset()
        history, levels = [], []
        self.set("listening")
        for chunk in chunks:
            history, levels = (history + [chunk])[-HISTORY:], (levels + [voice.level(chunk)])[-HISTORY:]
            if ears.score(chunk) < 0.5:
                continue
            noise = sorted(levels)[int(len(levels) * 0.2)]
            if self.owner.arbiter.claim(self.id, voice.clearness(levels)):
                self.set("checking")
                heard = array.array("h")
                for part in history[-int(voice.WAKE_SECONDS * voice.RATE / voice.STEP):]:
                    heard += part
                for part in chunks:  # the wake word's end and what follows at once
                    heard += part
                    if len(heard) >= (voice.WAKE_SECONDS + 0.4) * voice.RATE or len(part) == 0:
                        break
                if voice.CONFIRM.search(ears.text(heard)):
                    return heard, noise
                self.set("listening")
            history, levels = [], []
            ears.reset()
        raise Stopped()

    def _record(self, chunks, noise):
        """The command, until silence after speech (by the sound's own time) -> (its samples, whether any was speech)."""
        said, quiet, spoke, length = array.array("h"), 0.0, False, 0.0
        limit = max(SPEECH_LEVEL, min(noise * SPEECH_OVER_NOISE, 3000))
        for chunk in chunks:
            said += chunk
            length += voice.STEP / voice.RATE
            loud = voice.level(chunk) > limit
            spoke, quiet = spoke or loud, 0.0 if loud else quiet + voice.STEP / voice.RATE
            if spoke and quiet >= voice.SILENCE_END or length >= voice.COMMAND_MAX + voice.START_WAIT \
                    or not spoke and length >= voice.START_WAIT:
                break
        return said, spoke

    def _speak(self, run, reply):
        link = self.link
        link.event(link_module.TTS_START, text=reply)
        wav = None
        try:
            wav = self.owner.sound(reply) if reply else None
        except Exception as error:  # it stays silent; the answer is in the chat
            self.owner.log("satellite: no spoken answer: %s" % error)
        self._alive(run)
        if wav and not link.has_speaker:
            link.event(link_module.TTS_END, url=self.owner.clip_url(wav, link.host))
            return
        link.event(link_module.TTS_END, url="-")
        if not wav:
            return
        data = pcm16k(wav)
        link.event(link_module.TTS_STREAM_START)
        begun, step = time.monotonic(), FRAME_BYTES / 2 / voice.RATE
        for index, start in enumerate(range(0, len(data), FRAME_BYTES)):
            wait = begun + index * step - AHEAD - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._alive(run)  # muted: it stops talking too
            link.audio(data[start:start + FRAME_BYTES])
        link.event(link_module.TTS_STREAM_END)


class Satellites:
    """The home's satellites: their records, their stations, and what the pages see of them."""

    TALK_SECONDS = 300  # commands this close to each other are one conversation ("legyen inkább sárga")

    def __init__(self, db, lock, fernet, *, answer, plugin_ears, sound, clip_url, arbiter, changed=lambda: None, log=print,
                 connect=link_module.local_connection, backoff=BACKOFF, recheck=3.0, sim_speed=1.0):
        """`answer(row, text, conversation) -> (words, conversation, whether it asked back)`; `plugin_ears()`: a function
        making a satellite's ears, or None without the voice plugins; `sound(text)`: WAV or None; `clip_url(wav, host)`."""
        self.db, self.db_lock, self.fernet = db, lock, fernet
        self.answer, self.plugin_ears, self.sound, self.clip_url = answer, plugin_ears, sound, clip_url
        self.arbiter, self.changed, self.log, self.connect = arbiter, changed, log, connect
        self.backoff, self.recheck, self.sim_speed = backoff, recheck, sim_speed
        self.lock = threading.RLock()
        self.stations, self.mocks, self.all_muted, self.running = {}, {}, False, False

    def initialize(self):
        with self.db_lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS satellites (id TEXT PRIMARY KEY, name TEXT NOT NULL,
                room TEXT NOT NULL, host TEXT, port INTEGER, key TEXT, key_ours INTEGER NOT NULL DEFAULT 0,
                user_id TEXT NOT NULL, muted INTEGER NOT NULL DEFAULT 0, simulated INTEGER NOT NULL DEFAULT 0,
                mac TEXT, model TEXT, created_at REAL NOT NULL)""")
            self.db.execute("CREATE TABLE IF NOT EXISTS central_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            row = self.db.execute("SELECT value FROM central_settings WHERE key = 'satellites_muted'").fetchone()
        self.all_muted = bool(row and json.loads(row["value"]))

    def start(self):
        with self.lock:
            self.running = True
            for row in self.rows():
                self._start(row)

    def stop(self):
        with self.lock:
            self.running = False
            for station in self.stations.values():
                station.close()
            for mock in self.mocks.values():
                mock.close()
            self.stations, self.mocks = {}, {}

    def rows(self):
        with self.db_lock:
            return [dict(row) for row in self.db.execute("SELECT * FROM satellites ORDER BY created_at, id")]

    def row(self, satellite_id):
        found = next((row for row in self.rows() if row["id"] == satellite_id), None)
        if found is None:
            raise ApiFailure(404, "unknown_satellite", "No such satellite")
        return found

    # ---- what a station needs ----

    def address(self, row):
        if row["simulated"]:
            with self.lock:
                mock = self.mocks.get(row["id"])
            if mock is None:
                raise DriverError("unreachable", "the simulated satellite is off")
            return "127.0.0.1", mock.port, mock.key
        return row["host"], row["port"], self.fernet().decrypt(row["key"].encode("ascii")).decode("ascii")

    def can_hear(self, row):
        return bool(row["simulated"]) or self.plugin_ears() is not None

    def make_ears(self, row):
        return SimulatedEars() if row["simulated"] else self.plugin_ears()()

    def _start(self, row):
        if not self.running:
            return
        if row["simulated"]:
            self.mocks[row["id"]] = MockSatellite(simulated_key(row["id"]), row["name"], speed=self.sim_speed)
        station = self.stations[row["id"]] = Station(self, row, self.connect)
        station.start()

    # ---- the pages ----

    def status(self, admin=False):
        """Every satellite and its state (everyone sees where a microphone is and whether it listens); the rest is an
        admin's."""
        items = []
        for row in self.rows():
            station = self.stations.get(row["id"])
            state = station.state if station else "offline"
            if (row["muted"] or self.all_muted) and state != "wrong_key" and (station and station.online):
                state = "muted"
            item = {"id": row["id"], "name": row["name"], "room": row["room"], "muted": bool(row["muted"]), "state": state,
                    "simulated": bool(row["simulated"])}
            if admin:
                item.update(host=row["host"], port=row["port"], user_id=row["user_id"], model=row["model"],
                            error=station.error if station else None)
            items.append(item)
        return {"items": items, "muted": self.all_muted}

    # ---- changes (an admin's, but the muting) ----

    def _words(self, data, name, limit=40):
        value = data.get(name)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
            raise ApiFailure(400, "invalid_%s" % name, "%s: 1-%d characters" % (name, limit), {name: "invalid_%s" % name})
        return " ".join(value.split())

    def add(self, data, user_id):
        """A satellite added: a real one is connected to first (with its key, or given one when it has none yet)."""
        name, room = self._words(data, "name"), self._words(data, "room")
        rows = self.rows()
        if len(rows) >= MAX_SATELLITES:
            raise ApiFailure(409, "too_many_satellites", "At most %d satellites" % MAX_SATELLITES)
        row = {"id": uuid.uuid4().hex[:12], "name": name, "room": room, "host": None, "port": None, "key": None, "key_ours": 0,
               "user_id": user_id, "muted": 0, "simulated": 1 if data.get("simulated") is True else 0, "mac": None,
               "model": None, "created_at": time.time()}
        if not row["simulated"]:
            row.update(self._meet(data, rows))
        with self.db_lock, self.db:
            self.db.execute("INSERT INTO satellites (%s) VALUES (%s)" % (", ".join(row), ", ".join("?" * len(row))),
                            list(row.values()))
        with self.lock:
            self._start(row)
        self.changed()
        return row

    def _meet(self, data, rows):
        host, port, key = self._words(data, "host", 253), data.get("port") or link_module.PORT, data.get("key") or ""
        if type(port) is not int or not 1 <= port <= 65535:
            raise ApiFailure(400, "invalid_port", "The port is 1-65535", {"port": "invalid_port"})
        if not isinstance(key, str) or len(key) > 100:
            raise ApiFailure(400, "satellite_auth_failed", "Not a key", {"key": "satellite_auth_failed"})
        ours = not key.strip()
        try:
            if ours:
                key, info = link_module.pair(host, port, self.connect)
            else:
                key = key.strip()
                link = link_module.SatelliteLink(host, port, key, self.connect).open()
                info = link.info
                link.close()
        except DriverError as error:
            code = error.code if error.code in ("auth_failed", "not_local", "unsupported", "pairing_refused") else "unreachable"
            field = "key" if code == "auth_failed" else "host"
            raise ApiFailure(409, "satellite_%s" % code, "The satellite: %s" % code, {field: "satellite_%s" % code})
        if info.get("mac") and any(row["mac"] == info["mac"] for row in rows):
            raise ApiFailure(409, "satellite_known", "This satellite is here already", {"host": "satellite_known"})
        return {"host": host, "port": port, "key": self.fernet().encrypt(key.encode("ascii")).decode("ascii"),
                "key_ours": int(ours), "mac": info.get("mac"), "model": info.get("model")}

    def _store(self, satellite_id, **values):
        with self.db_lock, self.db:
            self.db.execute("UPDATE satellites SET %s WHERE id = ?" % ", ".join("%s = ?" % name for name in values),
                            [*values.values(), satellite_id])
        row = self.row(satellite_id)
        station = self.stations.get(satellite_id)
        if station:
            station.row = row
            station.refresh()
        self.changed()
        return row

    def update(self, satellite_id, data):
        self.row(satellite_id)
        values = {name: self._words(data, name) for name in ("name", "room") if name in data}
        if "user_id" in data:
            values["user_id"] = data["user_id"]
        if not values:
            raise ApiFailure(400, "invalid_name", "Nothing to change")
        station = self.stations.get(satellite_id)
        if station:
            station.talk = {"id": None, "at": 0.0}  # "that one" was another room's, another user's
        return self._store(satellite_id, **values)

    def mute(self, satellite_id, muted):
        """One satellite, or all of them (`satellite_id` None)."""
        if satellite_id is not None:
            self.row(satellite_id)
            return self._store(satellite_id, muted=int(muted))
        with self.db_lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO central_settings (key, value) VALUES ('satellites_muted', ?)",
                            (json.dumps(bool(muted)),))
        self.all_muted = bool(muted)
        for station in list(self.stations.values()):
            station.refresh()
        self.changed()
        return None

    def remove(self, satellite_id):
        row = self.row(satellite_id)
        with self.lock:
            station, mock = self.stations.pop(satellite_id, None), self.mocks.pop(satellite_id, None)
        if station:
            if row["key_ours"] and station.link:
                link_module.forget(station.link)  # so it can be paired again
            station.close()
        if mock:
            mock.close()
        with self.db_lock, self.db:
            self.db.execute("DELETE FROM satellites WHERE id = ?", (satellite_id,))
        self.changed()
        return row

    def forget(self, user_id):
        """The user deleted their conversations: what "that one" meant goes too."""
        for station in list(self.stations.values()):
            if station.row["user_id"] == user_id:
                station.talk = {"id": None, "at": 0.0}

    # ---- the simulation ----

    def _mock(self, satellite_id):
        self.row(satellite_id)
        mock = self.mocks.get(satellite_id)
        if mock is None:
            raise ApiFailure(409, "not_simulated", "Only a simulated satellite can be told what to hear")
        return mock

    def say(self, satellite_id, text, others=False):
        """A sentence said beside a simulated satellite; `others`: the other simulated ones hear it too, from afar."""
        mock = self._mock(satellite_id)
        if not isinstance(text, str) or not text.strip() or len(text) > 300:
            raise ApiFailure(400, "invalid_text", "text: 1-300 characters", {"text": "invalid_text"})
        for other in list(self.mocks.values()):
            if other is not mock and others:
                other.hear(text.strip(), 0.2)
        mock.hear(text.strip())

    def drop(self, satellite_id):
        self._mock(satellite_id).drop()
