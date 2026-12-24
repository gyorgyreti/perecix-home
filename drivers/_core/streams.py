"""The camera stream gateway on a controller (docs/driver-standard.md, the cameras' starting feature set, steps 3–4), pure Python.

Each camera is read once (rtsp.StreamReader) while anyone wants it, and its H.264 goes on as it came (no re-encoding):
- to live viewers as fragmented MP4 (Media Source Extensions in the browser), each starting at a keyframe;
- as HLS (fMP4 segments of about 2 s) for a media player (Cast);
- into recordings (an MP4 file each, with the seconds before the start from a ring buffer): made by hand or by an
  automation ("manual"), at the camera's events ("event": EVENT_BEFORE s before, until EVENT_AFTER s after the last
  one) or all the time ("continuous": CONTINUOUS_PIECE s pieces, from keyframe to keyframe, without a gap); each
  kind kept within its own limits, and one marked "keep" never deleted by them;
and talking back goes to the camera's speaker (rtsp.Talker). A camera nobody wants is let go after IDLE seconds,
unless it is preloaded (kept open: the live picture starts at once, and a recording has its seconds before).

`source(device_id)` gives where a camera's stream is: {"url", "username", "password"}; a DriverError when it has none.
A camera that is not read over RTSP gives {"reader": make(on_frame)} instead (an object with rtsp.StreamReader's
open(), codec, parameters, run() and stop()), and {"talker": make()} for its speaker (rtsp.Talker's open(), send(),
end(), close(), sent).
`replay_source(device_id, start)` the same for the camera's own recording from a moment (its SD card, an NVR): a
replay is read for its one viewer only, and ends with it.

A camera with more lenses (channels) is one camera per lens here: its key is `camera_key(device_id, channel)`, the
device's id for its first lens and "<device id>~<channel>" for the others (`split_key` gives them back). The
recordings, the preload and the recording mode go by this key.
"""

import collections
import os
import secrets
import threading
import time

from drivers._core import audio, hevc, motion, rtsp, video
from drivers._core.camera import camera_key, split_key  # noqa: F401 (the gateway's keys; imported from here too)
from drivers._core.errors import DriverError

FORMATS = {"H264": video.H264, "H265": hevc.H265}

IDLE = 30               # seconds a stream stays open with nobody wanting it
LOOKBACK = 10           # seconds kept for a recording's start
LATE_LOOKBACK = 30      # for a camera whose events come late (through its maker's cloud: set_lookback)
TRIGGERS = ("any", "person")  # what starts an event clip: any event, or only one with a person in it
SEGMENT = 2.0           # an HLS segment's length at least (it starts at a keyframe)
SEGMENTS = 6            # HLS segments kept
MAX_RECORDING = 120     # seconds of a recording by hand (an automation may ask up to the catalogue's 3600)
MAX_RECORDING_BYTES = 40 * 1024 * 1024
MIRROR_MAX_BYTES = 64 * 1024 * 1024
SOUND_WAIT = 1.0        # seconds a finished recording waits for the sound of its last moments  # a copy from another controller (its pieces put together) at most
EVENT_BEFORE = 5        # an event clip: seconds before the event
EVENT_AFTER = 10        # and after the last event in it (the camera's `record_after` setting: AFTER_MIN-AFTER_MAX s)
AFTER_MIN, AFTER_MAX = 5, 300
EVENT_MAX = 300         # seconds of one clip at most (events one after the other); a movement going on continues
                        # in the next clip (the picture still moving: motion.py)
CONTINUOUS_PIECE = 60   # seconds of a continuous recording's piece
MODES = ("off", "events", "continuous")
KINDS = ("manual", "event", "continuous")
# What is kept per camera: clips (by hand and at events) and the continuous pieces, each within its own limits
# (count, bytes, days); a recording marked "keep" is never deleted by them. In memory (no folder): a tenth.
KEPT = {"clips": {"count": 100, "bytes": 1024 * 1024 * 1024, "days": 30},
        "continuous": {"count": 7 * 24 * 60, "bytes": 4 * 1024 * 1024 * 1024, "days": 7}}
RETRY = (2, 5, 15, 30)  # seconds before reconnecting, growing
BUSY_RETRY = (10, 20, 40, 60)  # a camera that takes no more connections now: asked less often
TALK_IDLE = 10


class Worker:
    """One camera's stream while it is wanted."""

    def __init__(self, gateway, device_id, source=None):
        """`source()`: where to read (the camera's live stream by default; a replay of its own recording else)."""
        self.gateway, self.device_id = gateway, device_id
        self.source = source or (lambda: gateway.source(device_id))
        self.replay = source is not None
        self.lock = threading.Lock()
        self.viewers = {}                  # token -> [callback(bytes), whether it has the init segment]
        self.init = None                   # the picture's init segment (HLS, recordings)
        self.live_init = None              # the live video's: with the sound beside it (track 2) when there is one
        self.aac = None                    # the camera's sound made AAC (audio.AacStream), for a reader that gives it
        self.audio_pos, self.audio_started = 0, False  # the next sound's time (audio.RATE samples since the start)
        self.audio_told = None             # what was logged of the camera's sound (once a connection)
        self.format = video.H264           # the stream's codec (video.H264, hevc.H265): what its NALs are
        self.parameters = {}               # its parameter sets by NAL type (SPS, PPS; H.265: VPS too)
        self.codec = None                  # its codec string ("avc1.640028", "hvc1.1.6.L93.90")
        self.ring = collections.deque()    # (time, frame, its start in the stream's ticks) of the last LOOKBACK
                                           # seconds; frame = (nals, ticks, key)
        self.sound_ring = collections.deque()  # (time, its start in audio.RATE samples, AAC packets): the same for sound
        self.gop = []                      # fragments since the last keyframe (a new viewer starts there)
        self.segments = collections.deque(maxlen=SEGMENTS)  # (number, seconds, bytes)
        self.segment_frames, self.segment_start, self.segment_base, self.segment_number = [], None, 0, 0
        self.recordings = []               # active: {"id", "until", "file", "bytes"}
        self.sequence, self.base, self.last_ts, self.elapsed = 0, 0, None, 0
        self.wanted_at = time.monotonic()
        self.hls_at = 0.0
        self.error = None
        self.reader = None
        # The picture moving (motion.Watch on its keyframes, while an event clip is made): the clip goes on.
        self.watch, self.watching, self.moved_at = motion.Watch(), False, 0.0
        self.key_at, self.gop_seconds = None, 2.0
        self.running = True
        self.started = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="camera-%s" % device_id)
        self.thread.start()

    # ---- the reading loop -------------------------------------------------------------------------------------

    def _run(self):
        attempt = 0
        while self.running:
            try:
                source = self.source()
                if "reader" in source:  # a camera that is not read over RTSP (its driver's own reader, e.g. Xiaomi)
                    self.reader = source["reader"](self._frame)
                    if getattr(self.reader, "sound", False) and not self.replay and audio.available():
                        if self.aac is None:
                            self.aac = audio.AacStream()
                        self.reader.on_audio = self._audio
                else:
                    self.reader = rtsp.StreamReader(source["url"], source.get("username", ""), source.get("password", ""),
                                                    on_frame=self._frame, replay_from=source.get("replay_from"))
                self.reader.open()
                self.audio_started, self.audio_told = False, None  # the sound goes on from where the picture is
                found = FORMATS[self.reader.codec]
                if found is not self.format:
                    self.format, self.parameters, self.init = found, {}, None
                for nal in self.reader.parameters:
                    self._parameter(nal)
                self.error, attempt = None, 0
                self.started.set()
                self.reader.run()
            except (rtsp.RtspError, DriverError) as error:
                if not self.running:
                    break
                if self.replay and self.init is not None:
                    self.running = False  # the recording ended (or broke off): a replay is not started again
                    self.started.set()
                    break
                self.error = getattr(error, "code", "protocol_error")
                self.gateway.log("camera %s: stream %s (%s)" % (self.device_id, self.error, error))
                self.started.set()
                retry = BUSY_RETRY if self.error == "busy" else RETRY
                delay = retry[min(attempt, len(retry) - 1)]
                attempt += 1
                for _ in range(int(delay * 10)):
                    if not self.running:
                        break
                    time.sleep(0.1)
            finally:
                if self.reader is not None:
                    self.reader.stop()
                    self.reader = None
        self._finish_recordings(force=True)

    def stop(self):
        self.running = False
        if self.reader is not None:
            self.reader.stop()

    def _parameter(self, nal):
        kind = self.format.nal_type(nal)
        if kind in self.format.parameter_types and self.parameters.get(kind) != nal:
            self.parameters[kind], self.init = nal, None
        if self.init is None and self.format.ready(self.parameters):
            try:
                self.init = self.format.init(self.parameters)
                self.codec = self.format.codec(self.parameters)
            except (ValueError, IndexError):  # parameter sets it cannot read: wait for the next ones
                self.init = None
                return
            self.live_init = video.with_audio(self.init, audio.RATE, self.aac.config) if self.aac else self.init
            with self.lock:  # the camera changed its stream (size, codec): its viewers get the new init first
                for viewer in self.viewers.values():
                    viewer[1] = False

    def _frame(self, nals, timestamp):
        form = self.format
        for nal in nals:
            if form.nal_type(nal) in form.parameter_types:
                self._parameter(nal)
        if self.init is None:
            return
        key = form.is_keyframe(nals)
        duration = 9000 if self.last_ts is None else max(1, (timestamp - self.last_ts) & 0xFFFFFFFF)
        if duration > 90000 * 5:
            duration = 9000  # a jump (the camera restarted its clock)
        self.last_ts = timestamp
        pictures = [nal for nal in nals if form.nal_type(nal) not in form.dropped]
        # H.264 repeats its parameter sets at each keyframe; an H.265 (hvc1) track has them in its init segment only.
        frame = (form.ordered(self.parameters) + pictures if key and form.inband else pictures, duration, key)
        now = time.monotonic()
        with self.lock:
            self.sequence += 1
            data = video.fragment(self.sequence, [frame], self.elapsed)
            tick = self.elapsed
            self.elapsed += duration
            self.ring.append((now, frame, tick))
            kept = self.gateway.lookbacks.get(self.device_id, LOOKBACK)
            while self.ring and now - self.ring[0][0] > kept:
                self.ring.popleft()
            while self.sound_ring and now - self.sound_ring[0][0] > kept:
                self.sound_ring.popleft()
            if key:
                self.gop = []
            self.gop.append(data)
            sends = []
            for viewer in self.viewers.values():
                if viewer[1]:
                    sends.append((viewer[0], [data]))
                elif key:  # one who came before the stream had started: from this keyframe, with the init segment
                    viewer[1] = True
                    sends.append((viewer[0], [self.live_init, data]))
            self._quiet(sends)
            self._segment(frame, key, now)
            if key and not self.replay:  # continuous pieces end and start at a keyframe: nothing between them is lost
                continuous = self.gateway.modes.get(self.device_id) == "continuous"
                for recording in self.recordings:
                    if recording["kind"] == "continuous" and (not continuous or now >= recording["until"]):
                        recording["closed"] = True
                if continuous and not any(item["kind"] == "continuous" and not item.get("closed") for item in self.recordings):
                    self.recordings.append(self._new_recording("continuous", None, CONTINUOUS_PIECE, time.time()))
            for recording in self.recordings:
                if not recording.get("closed"):
                    self._record(recording, frame, tick)
        for callback, pieces in sends:
            try:
                for piece in pieces:
                    callback(piece)
            except Exception:  # a viewer that went away is dropped by its own end
                pass
        if key and not self.replay:
            self._look(form, form.ordered(self.parameters) + pictures, now)
        self._finish_recordings()

    # ---- the sound beside the picture ---------------------------------------------------------------------------

    def _audio(self, codec, payload, rate):
        """A piece of the camera's sound (from its reader, on this worker's thread): made AAC, to the viewers."""
        sends = []
        with self.lock:
            if self.aac is None or self.live_init is None:
                return
            now = self.elapsed * audio.RATE // video.TIMESCALE
            if not self.audio_started:
                self.audio_pos, self.audio_started = now, True
            if self.audio_pos + self.aac.waiting > now + audio.RATE:
                return  # a second ahead of the picture: dropped (the camera's clock runs fast)
            added = self.aac.add(codec, payload, rate)
            if self.audio_told != bool(added):  # once a connection: the camera's sound, or that it cannot be read
                self.audio_told = bool(added)
                self.gateway.log("camera %s: sound %s %d Hz%s" % (self.device_id, codec, rate, "" if added else " not readable"))
            self._sound(sends)
        self._send(sends)

    def _quiet(self, sends):
        """Silence where the camera sent no sound (the lock held): a browser plays a video only as far as both its
        tracks go."""
        if self.aac is None:
            return
        now = self.elapsed * audio.RATE // video.TIMESCALE
        if not self.audio_started:
            self.audio_pos, self.audio_started = now, True
        behind = now - (self.audio_pos + self.aac.waiting)
        if behind > audio.RATE // 2:
            self.aac.silence(behind - audio.RATE // 5)
        self._sound(sends)

    def _sound(self, sends):
        packets = self.aac.packets()
        if not packets:
            return
        self.sequence += 1
        data = video.audio_fragment(self.sequence, packets, self.audio_pos, audio.SAMPLES)
        self.sound_ring.append((time.monotonic(), self.audio_pos, packets))
        for recording in self.recordings:
            if not recording.get("closed") or "ending" in recording:  # one closed waits for its last sound
                self._record_sound(recording, self.audio_pos, packets)
        self.audio_pos += len(packets) * audio.SAMPLES
        if self.gop:
            self.gop.append(data)
        for viewer in self.viewers.values():
            if viewer[1]:
                sends.append((viewer[0], [data]))

    @staticmethod
    def _send(sends):
        for callback, pieces in sends:
            try:
                for piece in pieces:
                    callback(piece)
            except Exception:  # a viewer that went away is dropped by its own end
                pass

    # ---- the picture moving -------------------------------------------------------------------------------------

    def _after_motion(self):
        """Seconds an event clip goes on after the picture last moved: a keyframe or two more."""
        return max(self.gateway.after(self.device_id), 2.5 * self.gop_seconds)

    def _look(self, form, nals, now):
        """A keyframe while an event clip is made: compared with the last one (in a thread: decoding takes some
        milliseconds); a movement makes the clip longer."""
        if self.key_at is not None:
            self.gop_seconds = min(10.0, max(0.2, now - self.key_at))
        self.key_at = now
        with self.lock:
            active = any(item["kind"] == "event" and not item.get("closed") for item in self.recordings)
        if not active or self.watching or not motion.available():
            return
        self.watching = True
        codec = "H265" if form is hevc.H265 else "H264"

        def look():
            try:
                moved = self.watch.moved(codec, nals, now)
            finally:
                self.watching = False
            if moved:
                self.moving(time.monotonic())
        threading.Thread(target=look, daemon=True, name="camera-motion-%s" % self.device_id).start()

    def moving(self, at):
        """The picture moved: the event clip being made goes on (up to EVENT_MAX; then the next one)."""
        with self.lock:
            self.moved_at = at
            for item in self.recordings:
                if item["kind"] == "event" and not item.get("closed"):
                    item["until"] = max(item["until"], min(item["since"] + EVENT_MAX, at + self._after_motion()))

    # ---- HLS ----------------------------------------------------------------------------------------------------

    def _segment(self, frame, key, now):
        """Called after the frame's time was added (self.elapsed): a segment closes at a keyframe once SEGMENT
        seconds are in it, and each keeps the time of its first frame."""
        if key and self.segment_frames and now - self.segment_start >= SEGMENT:
            seconds = sum(item[1] for item in self.segment_frames) / video.TIMESCALE
            self.segment_number += 1
            self.segments.append((self.segment_number, seconds,
                                  video.fragment(self.segment_number, self.segment_frames, self.segment_base)))
            self.segment_frames = []
        if key and not self.segment_frames:
            self.segment_start, self.segment_base = now, self.elapsed - frame[1]
        if self.segment_frames or key:
            self.segment_frames.append(frame)

    def playlist(self):
        with self.lock:
            segments = list(self.segments)
        if not segments:
            return None
        target = max(int(seconds + 0.999) for _, seconds, _ in segments)
        lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-TARGETDURATION:%d" % target,
                 "#EXT-X-MEDIA-SEQUENCE:%d" % segments[0][0], '#EXT-X-MAP:URI="init.mp4"']
        for number, seconds, _ in segments:
            lines += ["#EXTINF:%.3f," % seconds, "segment%d.m4s" % number]
        return ("\n".join(lines) + "\n").encode()

    def segment(self, number):
        with self.lock:
            return next((data for item, _, data in self.segments if item == number), None)

    # ---- viewers ------------------------------------------------------------------------------------------------

    def subscribe(self, callback):
        token = secrets.token_hex(8)
        with self.lock:
            start = ([self.live_init] + list(self.gop)) if self.live_init and self.gop else []
            self.viewers[token] = [callback, bool(start)]
        for data in start:
            callback(data)
        return token

    def unsubscribe(self, token):
        with self.lock:
            self.viewers.pop(token, None)
            self.wanted_at = time.monotonic()

    # ---- recordings ---------------------------------------------------------------------------------------------

    def _new_recording(self, kind, event, duration, started):
        """A recording's record (the worker's lock held): its id is its start in milliseconds, unique per gateway."""
        return {"id": self.gateway.new_id(started), "kind": kind, "events": [word for word in str(event or "").split(",") if word],
                "until": time.monotonic() + duration, "since": time.monotonic(), "frames": [], "started": started,
                "bytes": 0}

    def start_recording(self, duration, lookback, kind="manual", event=None):
        """A recording of `duration` seconds from now, with up to `lookback` seconds before (from the first keyframe
        in them): its id. Written to the gateway's folder (an MP4 file)."""
        with self.lock:
            now, wall = time.monotonic(), time.time()
            cutoff = now - min(lookback, self.gateway.lookbacks.get(self.device_id, LOOKBACK))
            # From the last keyframe at or before the moment wanted (a camera sends one every few seconds: the first
            # after it would start the clip after the moment itself), else the first one there is.
            earlier = list(self.ring)
            keys = [index for index, (at, frame, _) in enumerate(earlier) if frame[2]]
            first_key = next((index for index in reversed(keys) if earlier[index][0] <= cutoff), keys[0] if keys else None)
            earlier = earlier[first_key:] if first_key is not None else []
            started = wall - (now - earlier[0][0]) if earlier else wall
            recording = self._new_recording(kind, event, duration, started)
            for _, frame, tick in earlier:
                self._record(recording, frame, tick)
            if earlier:  # the sound of those seconds too
                for _, position, packets in self.sound_ring:
                    self._record_sound(recording, position, packets)
            self.recordings.append(recording)
        return recording["id"]

    def event_clip(self, event, at=None):
        """An event: a clip from EVENT_BEFORE s before it until EVENT_AFTER s after it; an event while one is being
        made makes it longer (up to EVENT_MAX s). `at`: when it happened (Unix s), for one told late (a cloud's):
        the clip starts before that moment, as far as the ring goes. -> the clip's id."""
        with self.lock:
            active = next((item for item in self.recordings if item["kind"] == "event" and not item.get("closed")), None)
            if active is not None:
                active["until"] = min(active["since"] + EVENT_MAX, time.monotonic() + self.gateway.after(self.device_id))
                for word in str(event or "").split(","):  # "motion" then "motion,person": motion once
                    if word and word not in active["events"]:
                        active["events"].append(word)
                return active["id"]
        late = max(0.0, time.time() - at) if at is not None else 0.0
        return self.start_recording(self.gateway.after(self.device_id), EVENT_BEFORE + late, "event", event)

    def _record(self, recording, frame, tick=None):
        if not recording["frames"] and not frame[2]:
            return  # it starts at a keyframe
        if not recording["frames"]:
            recording["tick"] = tick  # where it starts in the stream (its sound is put beside it from there)
        recording["end"] = (tick or 0) + frame[1]
        recording["frames"].append(frame)
        recording["bytes"] += sum(len(nal) for nal in frame[0])

    @staticmethod
    def _record_sound(recording, position, packets):
        """A piece of the camera's sound into a recording (from its first picture on)."""
        if not recording["frames"] or recording.get("tick") is None:
            return
        if position + len(packets) * audio.SAMPLES <= recording["tick"] * audio.RATE // video.TIMESCALE:
            return  # before its first picture
        recording.setdefault("sound", []).append((position, packets))
        recording["bytes"] += sum(len(packet) for packet in packets)

    def _finish_recordings(self, force=False):
        now = time.monotonic()
        with self.lock:
            done = [item for item in self.recordings if force or item.get("closed") or item["bytes"] > MAX_RECORDING_BYTES
                    or item["kind"] != "continuous" and now >= item["until"]]
            init, form, parameters, live_init = self.init, self.format, dict(self.parameters), self.live_init
            # An event clip ended by its limits (EVENT_MAX, its size) while the picture still moves: the next one
            # goes on from the last keyframe (at once: no gap in the picture).
            going_on = None if force or not self.running else next(
                (item for item in done if item["kind"] == "event" and "ending" not in item
                 and now - self.moved_at < self._after_motion()
                 and (item["bytes"] > MAX_RECORDING_BYTES or item["until"] >= item["since"] + EVENT_MAX - 0.01)), None)
            # One with the camera's sound waits a little for the sound of its last moments (it comes a bit later
            # than the picture: AAC packets of 64 ms); its picture is closed meanwhile.
            for item in list(done):
                if not force and item.get("sound") and self.audio_pos < item["end"] * audio.RATE // video.TIMESCALE \
                        and now - item.setdefault("ending", now) < SOUND_WAIT:
                    item["closed"] = True
                    done.remove(item)
            self.recordings = [item for item in self.recordings if item not in done]
        for recording in done:
            if recording["frames"] and init:
                self.gateway.save_recording(self.device_id, recording, live_init if recording.get("sound") else init,
                                            (form, parameters))
        if going_on is not None:
            since_key = now - self.key_at if self.key_at is not None else LOOKBACK
            self.start_recording(self._after_motion(), since_key + 0.5, "event", ",".join(going_on["events"]))

    @property
    def recording(self):
        """Whether a recording is being made (a continuous one is the camera's steady state, not "recording")."""
        return any(item["kind"] != "continuous" for item in self.recordings)

    def busy(self):
        return bool(self.viewers or self.recordings or time.monotonic() - self.hls_at < IDLE)


class Gateway:
    """Every camera stream of a controller. data_dir: where recordings are kept (in memory without one)."""

    def __init__(self, source, data_dir=None, log=print, replay_source=None, folder="camera-recordings"):
        """`folder`: where under data_dir the recordings are ("camera-mirror": the copies of another controller's
        event clips, which the central brings here; that store reads no camera)."""
        self.source, self.log, self.replay_source = source, log, replay_source
        self.replays = {}      # token -> the Worker of one viewer's replay
        self.root = os.path.join(data_dir, folder) if data_dir else None
        self.workers = {}
        self.preloaded = set()
        self.memory = {}       # device id -> [{"id", "at", "seconds", "data"}] when there is no folder
        self.parts = {}        # (device id, recording id) -> the pieces of a copy come so far (store_part)
        self.talkers = {}      # session -> (Talker, last use, device id)
        self.talked = {}       # device id -> mu-law bytes sent to its speaker since the controller started
        self.modes = {}        # device id -> its recording mode (MODES): "events" and "continuous" keep it open
        self.triggers = {}     # device id -> what starts its event clips (TRIGGERS) when not "any"
        self.lookbacks = {}    # device id -> seconds its ring keeps when not LOOKBACK (events told late)
        self.afters = {}       # device id -> seconds its event clips go on after the last event or movement
        self.last_id = 0
        self.lock = threading.Lock()
        threading.Thread(target=self._tidy, daemon=True, name="camera-gateway").start()

    def worker(self, device_id, create=True):
        with self.lock:
            worker = self.workers.get(device_id)
            if worker is None and create:
                worker = self.workers[device_id] = Worker(self, device_id)
            return worker

    def _tidy(self):
        while True:
            time.sleep(2)
            with self.lock:
                idle = [(device_id, worker) for device_id, worker in self.workers.items()
                        if not self._kept_open(device_id) and not worker.busy() and time.monotonic() - worker.wanted_at > IDLE]
                for device_id, _ in idle:
                    del self.workers[device_id]
                talkers = [(session, item) for session, item in self.talkers.items() if time.monotonic() - item[1] > TALK_IDLE]
                for session, _ in talkers:
                    del self.talkers[session]
            for _, worker in idle:
                worker.stop()
            for _, (talker, _, _) in talkers:
                talker.end()

    def new_id(self, started):
        """A recording's id: its start in milliseconds, one later than the last when two start together."""
        with self.lock:
            self.last_id = max(self.last_id + 1, int(started * 1000))
            return str(self.last_id)

    def _kept_open(self, device_id):
        return device_id in self.preloaded or self.modes.get(device_id, "off") != "off"

    def set_mode(self, device_id, mode):
        """The camera's recording mode (MODES; "off" while it is off, private or offline): "events" and
        "continuous" keep its stream open (the seconds before an event are in the ring then)."""
        mode = mode if mode in MODES else "off"
        with self.lock:
            if mode == "off":
                self.modes.pop(device_id, None)
            else:
                self.modes[device_id] = mode
        if mode != "off":
            self.worker(device_id).wanted_at = time.monotonic()

    def set_trigger(self, device_id, trigger):
        """What starts the camera's event clips: "any" event, or only one with a "person" in it."""
        with self.lock:
            if trigger in TRIGGERS and trigger != "any":
                self.triggers[device_id] = trigger
            else:
                self.triggers.pop(device_id, None)

    def trigger(self, device_id):
        return self.triggers.get(device_id, "any")

    def set_after(self, device_id, seconds):
        """How long the camera's event clips go on after its last event or movement (its `record_after`): a new one
        meanwhile starts the count again (60 s, motion again at 30 s: 90 s), up to EVENT_MAX a clip."""
        with self.lock:
            if seconds is None or float(seconds) == EVENT_AFTER:
                self.afters.pop(device_id, None)
            else:
                self.afters[device_id] = max(AFTER_MIN, min(float(seconds), AFTER_MAX))

    def after(self, device_id):
        return self.afters.get(device_id, EVENT_AFTER)

    def set_lookback(self, device_id, seconds=LATE_LOOKBACK):
        """A camera whose events come late (its maker's cloud tells them): its ring keeps more seconds."""
        with self.lock:
            self.lookbacks[device_id] = max(LOOKBACK, min(int(seconds), 60))

    def event(self, device_id, event, at=None):
        """One of the camera's events ("person", or more: "motion,person"): a clip when its mode is "events" and its
        trigger takes it (-> its id), else None. `at`: when it happened, for one told late."""
        if self.modes.get(device_id) != "events":
            return None
        if self.trigger(device_id) == "person" and "person" not in str(event or "").split(","):
            return None
        worker = self.worker(device_id)
        if worker.init is None:
            return None  # not streaming yet (just switched on): nothing to put in it
        return worker.event_clip(event, at)

    def forget(self, device_id):
        """A device's cameras let go (every lens of it)."""
        with self.lock:
            keys = {key for key in [*self.workers, *self.preloaded, *self.modes] if split_key(key)[0] == device_id}
            workers = [self.workers.pop(key) for key in keys if key in self.workers]
            self.preloaded -= keys
            for key in keys:
                self.modes.pop(key, None)
        for worker in workers:
            worker.stop()

    def holders(self, device_id):
        """Why a camera's stream is open now (for its diagnostics): its viewers, recordings, the last HLS request,
        whether its mode or preloading keeps it, and how long since it was last wanted. Empty when it is closed."""
        worker = self.worker(device_id, create=False)
        if worker is None:
            return {}
        now = time.monotonic()
        with self.lock:
            return {"viewers": len(worker.viewers), "recordings": [item["kind"] for item in worker.recordings],
                    "hls_age": round(now - worker.hls_at, 1) if worker.hls_at else None,
                    "kept_open": self._kept_open(device_id), "mode": self.modes.get(device_id, "off"),
                    "wanted_age": round(now - worker.wanted_at, 1), "error": worker.error}

    def status(self, device_id):
        """"recording" / "streaming" / "idle" for the camera capability's state."""
        worker = self.worker(device_id, create=False)
        if worker is None:
            return "idle"
        if worker.error == "busy":
            return "busy"  # it takes no more connections now; asked again now and then
        return "recording" if worker.recording else "streaming" if worker.viewers or worker.started.is_set() and not worker.error else "idle"

    def mode(self, device_id):
        return self.modes.get(device_id, "off")

    def keyframe(self, device_id):
        """The last whole picture of a camera being read now: (codec name, its NALs with the parameter sets first),
        or None (nobody reads it, or no keyframe yet): a picture without asking the camera again."""
        worker = self.worker(device_id, create=False)
        if worker is None or worker.init is None:
            return None
        with worker.lock:
            for _, (nals, _, key), _ in reversed(worker.ring):
                if key:
                    form = worker.format
                    pictures = [nal for nal in nals if form.nal_type(nal) not in form.parameter_types]
                    return form.name, form.ordered(worker.parameters) + pictures
        return None

    # ---- live ---------------------------------------------------------------------------------------------------

    def subscribe(self, device_id, callback):
        """Live fMP4 to callback(bytes): the init segment and the frames from the last keyframe first. -> token."""
        worker = self.worker(device_id)
        worker.wanted_at = time.monotonic()
        return device_id, worker.subscribe(callback)

    def replay(self, device_id, start, callback):
        """The camera's own recording from `start` (Unix seconds) as fMP4 to callback(bytes), for one viewer
        -> (handle, error code or None)."""
        if self.replay_source is None:
            raise DriverError("unsupported", "no replay here")
        worker = Worker(self, device_id, source=lambda: self.replay_source(device_id, start))
        token = worker.subscribe(callback)
        with self.lock:
            self.replays[token] = worker
        handle = ("#replay", token)
        worker.started.wait(8)
        deadline = time.monotonic() + 8
        while worker.init is None and worker.error is None and time.monotonic() < deadline:
            time.sleep(0.05)
        return handle, (worker.error or "timeout") if worker.init is None else None

    def unsubscribe(self, handle):
        if handle[0] == "#replay":
            with self.lock:
                worker = self.replays.pop(handle[1], None)
            if worker is not None:
                worker.stop()
            return
        device_id, token = handle
        worker = self.worker(device_id, create=False)
        if worker is not None:
            worker.unsubscribe(token)

    def wait(self, device_id, seconds=8):
        """Waits until the camera's stream is open (or failed): its error code, or None."""
        worker = self.worker(device_id)
        worker.started.wait(seconds)
        if worker.init is None and worker.error is None:
            deadline = time.monotonic() + seconds
            while worker.init is None and worker.error is None and time.monotonic() < deadline:
                time.sleep(0.05)
        return worker.error if worker.init is None else None

    def preload(self, device_id, keep):
        with self.lock:
            if keep:
                self.preloaded.add(device_id)
            else:
                self.preloaded.discard(device_id)
        if keep:
            self.worker(device_id)

    # ---- HLS ----------------------------------------------------------------------------------------------------

    def hls(self, device_id, name):
        """index.m3u8, init.mp4 or segment<n>.m4s of the camera's HLS -> (bytes, content type), or None (not yet)."""
        worker = self.worker(device_id)
        worker.hls_at = time.monotonic()
        if name == "index.m3u8":
            deadline = time.monotonic() + 8
            while worker.playlist() is None and time.monotonic() < deadline and not worker.error:
                time.sleep(0.1)
            data = worker.playlist()
            return (data, "application/vnd.apple.mpegurl") if data else None
        if name == "init.mp4":
            return (worker.init, "video/mp4") if worker.init else None
        if name.startswith("segment") and name.endswith(".m4s") and name[7:-4].isdigit():
            data = worker.segment(int(name[7:-4]))
            return (data, "video/iso.segment") if data else None
        return None

    # ---- recordings ---------------------------------------------------------------------------------------------

    def record(self, device_id, duration, lookback=0):
        worker = self.worker(device_id)
        error = self.wait(device_id)
        if error:
            raise DriverError(error, "the camera's stream is not available")
        return worker.start_recording(min(duration, MAX_RECORDING), lookback)

    def save_recording(self, device_id, recording, init, picture=None):
        """A finished recording kept, with a small picture of its start (`picture`: the stream's (format, parameter
        sets), for its first keyframe) for the lists."""
        data, ticks = _mp4(init, recording["frames"], recording.get("sound"), recording.get("tick") or 0)
        entry = {"id": recording["id"], "at": int(recording["id"]) / 1000, "seconds": round(ticks / video.TIMESCALE, 1),
                 "kind": recording.get("kind", "manual"), "event": ",".join(recording.get("events") or []) or None,
                 "keep": False}
        self.store(device_id, entry, data, _thumbnail(picture, recording["frames"]))
        self.log("camera %s: %s recording %s kept (%.1f s)" % (device_id, entry["kind"], entry["id"], entry["seconds"]))

    def store(self, device_id, entry, data, thumb=None):
        """Keeps a recording ({"id", "seconds", "kind", "event", "keep"}; one with the same id is replaced) within the
        limits, with its small picture (JPEG, beside it: "<id>.jpg"). A copy from another controller comes this way
        too (checked: it is from the network)."""
        entry = clean_entry(entry)
        if entry is None or not isinstance(data, bytes) or not data:
            raise DriverError("invalid_value", "not a recording")
        if self.root is None:
            with self.lock:
                kept = self.memory.setdefault(device_id, [])
                kept[:] = [item for item in kept if item["id"] != entry["id"]]
                kept.append(dict(entry, data=data, size=len(data), thumb=thumb))
                kept.sort(key=lambda item: int(item["id"]))
                self._trim_memory(device_id)
        else:
            folder = self._folder(device_id)
            os.makedirs(folder, exist_ok=True)
            for old, name in self._files(folder):
                if old["id"] == entry["id"]:
                    os.remove(os.path.join(folder, name))
            with open(os.path.join(folder, _file_name(entry)), "wb") as target:
                target.write(data)
            if thumb:
                with open(os.path.join(folder, entry["id"] + ".jpg"), "wb") as target:
                    target.write(thumb)
            self._trim(folder)

    def store_part(self, device_id, entry, offset, size, data):
        """A piece of a copy from another controller (a recording is more than one message): from `offset`, the
        whole being `size` bytes; kept (store) once the last piece is in. -> whether it is whole now."""
        if type(offset) is not int or type(size) is not int or not 0 < size <= MIRROR_MAX_BYTES \
                or not isinstance(data, bytes) or not data or clean_entry(entry) is None:
            raise DriverError("invalid_value", "not a piece of a recording")
        key = (device_id, clean_entry(entry)["id"])
        with self.lock:
            parts = self.parts.get(key)
            if offset == 0:
                parts = self.parts[key] = bytearray()
            if parts is None or offset != len(parts) or offset + len(data) > size:
                self.parts.pop(key, None)
                raise DriverError("invalid_value", "a piece out of order")
            parts += data
            whole = len(parts) == size
            if whole:
                self.parts.pop(key)
        if whole:
            self.store(device_id, entry, bytes(parts))
        return whole

    def _folder(self, device_id):
        device_id, channel = split_key(device_id)
        name = "".join(char for char in device_id if char.isalnum() or char in "-_")
        return os.path.join(self.root, name if channel == 1 else "%s_ch%d" % (name, channel))

    def _files(self, folder):
        """[(entry, file name)] of a camera's folder, oldest first."""
        found = []
        for name in os.listdir(folder) if os.path.isdir(folder) else []:
            entry = _parse_name(name)
            if entry is not None:
                found.append((entry, name))
        return sorted(found, key=lambda item: int(item[0]["id"]))

    @staticmethod
    def _over(entries, sizes):
        """The entries (oldest first, each with its size in `sizes`) the limits drop: per group, beyond its count,
        bytes or days; a kept one never."""
        dropped = []
        for group, limits in KEPT.items():
            items = [entry for entry in entries if _group(entry) == group and not entry["keep"]]
            cutoff = time.time() - limits["days"] * 86400
            old = [entry for entry in items if entry["at"] < cutoff]
            items = [entry for entry in items if entry["at"] >= cutoff]
            while len(items) > limits["count"] or sum(sizes[entry["id"]] for entry in items) > limits["bytes"]:
                old.append(items.pop(0))
            dropped += old
        return dropped

    def _trim(self, folder):
        files = self._files(folder)
        sizes = {entry["id"]: os.path.getsize(os.path.join(folder, name)) for entry, name in files}
        names = {entry["id"]: name for entry, name in files}
        for entry in self._over([entry for entry, _ in files], sizes):
            for name in (names[entry["id"]], entry["id"] + ".jpg"):
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass

    def _trim_memory(self, device_id):
        kept = self.memory.get(device_id, [])
        sizes = {item["id"]: item["size"] * 10 for item in kept}  # a tenth of the limits in memory
        dropped = {entry["id"] for entry in self._over(kept, sizes)}
        kept[:] = [item for item in kept if item["id"] not in dropped]

    def recordings(self, device_id):
        """[{"id", "at", "seconds", "kind", "event", "keep"}], newest first."""
        fields = ("id", "at", "seconds", "kind", "event", "keep")
        if self.root is None:
            with self.lock:
                return [{key: item[key] for key in fields} for item in reversed(self.memory.get(device_id, []))]
        return [entry for entry, _ in reversed(self._files(self._folder(device_id)))]

    def recording(self, device_id, identifier):
        """One recording's MP4 bytes, or None."""
        found = self.recording_part(device_id, identifier)
        return found and found[0]

    def recording_part(self, device_id, identifier, offset=0, length=None):
        """A piece of a recording's MP4 (from `offset`, at most `length` bytes; all of it without one) and its whole
        size, or None: a minute of video is more than one message to the central may carry."""
        if self.root is None:
            with self.lock:
                data = next((item["data"] for item in self.memory.get(device_id, []) if item["id"] == identifier), None)
            return None if data is None else (data[offset:None if length is None else offset + length], len(data))
        for entry, name in self._files(self._folder(device_id)):
            if entry["id"] == identifier:
                with open(os.path.join(self._folder(device_id), name), "rb") as source:
                    size = os.fstat(source.fileno()).st_size
                    source.seek(min(offset, size))
                    return source.read() if length is None else source.read(length), size
        return None

    def thumbnail(self, device_id, identifier):
        """A recording's small picture (JPEG), or None (a copy, a recording of an older version)."""
        if self.root is None:
            with self.lock:
                return next((item.get("thumb") for item in self.memory.get(device_id, []) if item["id"] == identifier), None)
        if not identifier.isdigit():
            return None
        try:
            with open(os.path.join(self._folder(device_id), identifier + ".jpg"), "rb") as source:
                return source.read()
        except OSError:
            return None

    def keep(self, device_id, identifier, keep):
        """Marks a recording to keep (never deleted by the limits) or not. -> whether there was one."""
        if self.root is None:
            with self.lock:
                item = next((item for item in self.memory.get(device_id, []) if item["id"] == identifier), None)
                if item is not None:
                    item["keep"] = bool(keep)
                return item is not None
        folder = self._folder(device_id)
        for entry, name in self._files(folder):
            if entry["id"] == identifier:
                os.replace(os.path.join(folder, name), os.path.join(folder, _file_name(dict(entry, keep=bool(keep)))))
                if not keep:
                    self._trim(folder)
                return True
        return False

    def delete_recording(self, device_id, identifier):
        if self.root is None:
            with self.lock:
                kept = self.memory.get(device_id, [])
                kept[:] = [item for item in kept if item["id"] != identifier]
            return
        for entry, name in self._files(self._folder(device_id)):
            if entry["id"] == identifier:
                os.remove(os.path.join(self._folder(device_id), name))
                try:
                    os.remove(os.path.join(self._folder(device_id), identifier + ".jpg"))
                except OSError:
                    pass

    def demo_recordings(self, device_id, now=None):
        """Made-up recordings of a (simulated) camera to try the timeline and the event list with: its live picture's
        last seconds, repeated to the lengths wanted: continuous pieces over the last hour, event clips and recordings
        by hand over the day, one kept, two yesterday. -> how many were added (none twice: same moments, same ids)."""
        worker = self.worker(device_id)
        error = self.wait(device_id)
        if error:
            raise DriverError(error, "the camera's stream is not available")
        deadline = time.monotonic() + 15
        while True:  # a few seconds of it from a keyframe
            with worker.lock:
                frames = [frame for _, frame, _ in worker.ring]
                init, form, parameters = worker.init, worker.format, dict(worker.parameters)
            first = next((index for index, frame in enumerate(frames) if frame[2]), None)
            frames = frames[first:] if first is not None else []
            if init and sum(frame[1] for frame in frames) >= 3 * video.TIMESCALE or time.monotonic() > deadline:
                break
            time.sleep(0.5)
        if not frames or not init:
            raise DriverError("timeout", "no picture of the camera yet")
        thumb = _thumbnail((form, parameters), frames)
        now = time.time() if now is None else now
        made = []
        for minutes in range(62, 2, -1):  # the last hour, without a gap
            made.append((now - minutes * 60, 60, "continuous", None, False))
        for minutes, seconds, kind, event, keep in ((8, 18, "event", "person", False), (21, 12, "event", "motion", False),
                                                    (35, 15, "manual", None, False), (47, 25, "event", "motion,person", False),
                                                    (130, 14, "event", "vehicle", False), (210, 20, "manual", None, True),
                                                    (300, 16, "event", "motion", False), (465, 22, "event", "person", False),
                                                    (1500, 15, "event", "motion", False), (1620, 19, "event", "person", False)):
            made.append((now - minutes * 60 + 17, seconds, kind, event, keep))  # not on a piece's start (its id)
        known = {entry["id"] for entry in self.recordings(device_id)}
        added = 0
        for at, seconds, kind, event, keep in made:
            identifier = str(int(at * 1000))
            if identifier in known:
                continue
            looped, ticks = [], 0
            while ticks < seconds * video.TIMESCALE:
                for frame in frames:
                    looped.append(frame)
                    ticks += frame[1]
                    if ticks >= seconds * video.TIMESCALE:
                        break
            data, ticks = _mp4(init, looped)
            self.store(device_id, {"id": identifier, "seconds": round(ticks / video.TIMESCALE, 1), "kind": kind,
                                   "event": event, "keep": keep}, data, thumb if kind != "continuous" else None)
            added += 1
        self.log("camera %s: %d made-up recordings added" % (device_id, added))
        return added

    # ---- talking ------------------------------------------------------------------------------------------------

    def talk(self, device_id, session, mulaw=b"", end=False):
        """Sound to the camera's speaker (mu-law, 8 kHz), in pieces of one session; end closes it. -> bytes sent."""
        with self.lock:
            item = self.talkers.get(session)
        if item is None:
            if end:
                return 0
            source = self.source(device_id)
            talker = source["talker"]() if "talker" in source else \
                rtsp.Talker(source["url"], source.get("username", ""), source.get("password", ""))
            try:
                if not talker.open():
                    talker.close()
                    raise DriverError("unsupported", "the camera has no speaker (no audio backchannel)")
            except rtsp.RtspError as error:
                talker.close()
                raise DriverError(error.code, str(error))
            item = (talker, time.monotonic(), device_id)
        talker = item[0]
        try:
            if mulaw:
                talker.send(mulaw)
                with self.lock:
                    self.talked[device_id] = self.talked.get(device_id, 0) + len(mulaw)
        except rtsp.RtspError as error:
            end = True
            raise DriverError(error.code, str(error))
        finally:
            with self.lock:
                if end:
                    self.talkers.pop(session, None)
                else:
                    self.talkers[session] = (talker, time.monotonic(), device_id)
            if end:
                talker.end()
        return talker.sent


# ---- recording files: <id>+<tenths of seconds>+<kind>+<events or "">[+keep].mp4 ------------------------------------
# (an older "<id>-<tenths>.mp4" is a manual one)

def _mp4(init, frames, sound=None, tick=0):
    """An MP4 of frames [(nals, ticks, keyframe)] after the init segment -> (bytes, its length in ticks). `sound`:
    the camera's sound beside them [(its start in audio.RATE samples since the stream began, AAC packets)], `tick`:
    where the first frame is in the stream (the init segment has the sound's track then: Worker.live_init)."""
    pieces, ticks = [], 0
    for frame in frames:
        pieces.append((ticks / video.TIMESCALE, 0, frame, ticks))
        ticks += frame[1]
    start = tick * audio.RATE // video.TIMESCALE
    for position, packets in sound or []:
        base = position - start
        if base < 0:  # what is before the first picture is left out
            skip = -(base // audio.SAMPLES)  # whole packets, rounded up
            packets, base = packets[skip:], base + skip * audio.SAMPLES
        if packets and base / audio.RATE < ticks / video.TIMESCALE:
            pieces.append((base / audio.RATE, 1, packets, base))
    pieces.sort(key=lambda piece: piece[:2])  # in time order: a player reads it front to back
    parts = [init]
    for number, (_, track, content, base) in enumerate(pieces, 1):
        parts.append(video.fragment(number, [content], base) if track == 0 else
                     video.audio_fragment(number, content, base, audio.SAMPLES))
    return b"".join(parts), ticks


def _thumbnail(picture, frames):
    """A small JPEG of the first keyframe of frames (`picture`: the stream's (format, parameter sets)), or None."""
    if picture is None or not frames or not frames[0][2]:
        return None
    form, parameters = picture
    try:
        from drivers._core.frames import jpeg_from_nals
        pictures = [nal for nal in frames[0][0] if form.nal_type(nal) not in form.parameter_types]
        return jpeg_from_nals(form.name, form.ordered(parameters) + pictures, width=320)
    except Exception:  # no decoder here, a picture it cannot read: the list shows the kind instead
        return None


def _file_name(entry):
    return "%s+%d+%s+%s%s.mp4" % (entry["id"], int(round(entry["seconds"] * 10)), entry["kind"],
                                  (entry.get("event") or "").replace(",", "."), "+keep" if entry.get("keep") else "")


def _parse_name(name):
    stem, _, extension = name.rpartition(".")
    if extension != "mp4":
        return None
    parts = stem.split("+")
    if len(parts) == 1:  # the first format
        millis, _, tenths = stem.partition("-")
        parts = [millis, tenths, "manual", ""]
    if len(parts) < 4 or not parts[0].isdigit() or not parts[1].isdigit() or parts[2] not in KINDS:
        return None
    return {"id": parts[0], "at": int(parts[0]) / 1000, "seconds": int(parts[1]) / 10, "kind": parts[2],
            "event": parts[3].replace(".", ",") or None, "keep": parts[4:] == ["keep"]}


def clean_entry(entry):
    """A recording's fields as kept ({"id", "at", "seconds", "kind", "event", "keep"}), or None when they are not
    a recording's (an id of digits, a known kind, events of letters and "_")."""
    if not isinstance(entry, dict):
        return None
    identifier, seconds, kind = entry.get("id"), entry.get("seconds"), entry.get("kind")
    event = entry.get("event") or None
    if not isinstance(identifier, str) or not identifier.isdigit() or len(identifier) > 16 or kind not in KINDS \
            or type(seconds) not in (int, float) or not 0 <= seconds <= 86400:
        return None
    if event is not None and (not isinstance(event, str) or len(event) > 200
                              or not all(char.isalnum() or char in "_," for char in event)):
        return None
    return {"id": identifier, "at": int(identifier) / 1000, "seconds": round(float(seconds), 1), "kind": kind,
            "event": event, "keep": entry.get("keep") is True}


def _group(entry):
    return "continuous" if entry["kind"] == "continuous" else "clips"
