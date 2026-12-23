"""The camera stream path in pure Python: the I_PCM H.264 encoder and fMP4 boxes (drivers/_core/video.py), the RTSP
client, depacketizer, talk-back and the test server (drivers/_core/rtsp.py), and the controller's gateway
(drivers/_core/streams.py): live, HLS, recordings with the seconds before, talking, wrong passwords."""

import os
import struct
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from drivers._core import audio, motion, rtsp, streams, video  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402

ACCOUNT = ("admin", "secret")


def picture(width=64, height=48, shade=0):
    luma = bytes((x + y + shade) & 0xFF for y in range(height) for x in range(width))
    chroma = bytes([128]) * ((width // 2) * (height // 2))
    return video.encode_idr(width, height, luma, chroma, chroma)


def square(left, width=64, height=48):
    """A grey picture with a white square at `left` (a movement when it goes elsewhere)."""
    luma = bytes(250 if left <= x < left + 12 and 18 <= y < 30 else 60 for y in range(height) for x in range(width))
    chroma = bytes([128]) * ((width // 2) * (height // 2))
    return video.encode_idr(width, height, luma, chroma, chroma)


class SoundReader:
    """A driver's own reader (as Xiaomi's) that gives the camera's sound too: a picture and 100 ms of A-law (a
    440 Hz tone, 16 kHz) every 0.1 s, or no sound at all (`beeping` False)."""
    sound = True

    def __init__(self, on_frame, beeping=True):
        self.on_frame, self.on_audio, self.beeping = on_frame, None, beeping
        self.codec, self.parameters = "H264", list(video.encoder_parameters(64, 48))
        self.stopped = __import__("threading").Event()

    def open(self):
        pass

    def run(self):
        import math

        from drivers.xiaomi import sound
        count = 0
        while not self.stopped.is_set():
            self.on_frame([*self.parameters, picture(shade=count)], count * 9000)
            if self.beeping and self.on_audio is not None:
                tone = [int(8000 * math.sin(2 * math.pi * 440 * (count * 1600 + n) / 16000)) for n in range(1600)]
                self.on_audio("PCMA", bytes(sound._alaw_byte(sample) for sample in tone), 16000)
            count += 1
            time.sleep(0.1)

    def stop(self):
        self.stopped.set()


class SparseKeyReader:
    """A camera that sends a keyframe once a second (10 frames a second; the others are not keyframes)."""
    def __init__(self, on_frame):
        self.on_frame, self.codec, self.parameters = on_frame, "H264", list(video.encoder_parameters(64, 48))
        self.stopped = __import__("threading").Event()

    def open(self):
        pass

    def run(self):
        count = 0
        while not self.stopped.is_set():
            nals = [*self.parameters, picture(shade=count)] if count % 10 == 0 else [b"\x41\x9a" + bytes(20)]
            self.on_frame(nals, count * 9000)
            count += 1
            time.sleep(0.1)

    def stop(self):
        self.stopped.set()


def boxes(data):
    """The top-level MP4 boxes' kinds."""
    found, index = [], 0
    while index + 8 <= len(data):
        size = struct.unpack(">I", data[index:index + 4])[0]
        found.append(data[index + 4:index + 8].decode("latin-1"))
        index += size
    return found


class Wait:
    @staticmethod
    def until(check, seconds=8):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if check():
                return True
            time.sleep(0.05)
        return False


class VideoTest(unittest.TestCase):
    def test_bits_and_exp_golomb_round_trip(self):
        writer = video.BitWriter()
        for value in (0, 1, 2, 7, 255, 1000):
            writer.ue(value)
        for value in (0, 1, -1, 5, -9):
            writer.se(value)
        writer.trailing()
        reader = video.BitReader(bytes(writer.bytes))
        self.assertEqual([reader.ue() for _ in range(6)], [0, 1, 2, 7, 255, 1000])
        self.assertEqual([reader.se() for _ in range(5)], [0, 1, -1, 5, -9])

    def test_emulation_prevention_round_trip(self):
        raw = b"\x00\x00\x00\x00\x00\x01\x00\x00\x03\x12"
        escaped = video.escape(raw)
        self.assertNotIn(b"\x00\x00\x00", escaped)
        self.assertNotIn(b"\x00\x00\x01", escaped)
        self.assertEqual(video.unescape(escaped), raw)

    def test_parameters_tell_the_size_and_codec_back(self):
        sps, pps = video.encoder_parameters(320, 180)
        self.assertEqual(video.nal_type(sps), video.NAL_SPS)
        self.assertEqual(video.nal_type(pps), video.NAL_PPS)
        self.assertEqual(video.parse_sps(sps)[:2], (320, 180))  # cropped from 320 x 192
        self.assertRegex(video.codec_string(sps), r"^avc1\.[0-9A-F]{6}$")

    def test_an_idr_picture_is_a_keyframe_annexb_splits(self):
        nal = picture()
        self.assertEqual(video.nal_type(nal), video.NAL_IDR)
        self.assertTrue(video.is_keyframe([nal]))
        sps, pps = video.encoder_parameters(64, 48)
        stream = b"".join(b"\x00\x00\x00\x01" + item for item in (sps, pps, nal))
        self.assertEqual(video.split_annexb(stream), [sps, pps, nal])

    def test_init_segment_and_fragment_boxes(self):
        sps, pps = video.encoder_parameters(64, 48)
        init = video.init_segment(sps, pps)
        self.assertEqual(boxes(init), ["ftyp", "moov"])
        self.assertIn(b"avcC", init)
        part = video.fragment(1, [([sps, pps, picture()], 9000, True)], 0)
        self.assertEqual(boxes(part), ["moof", "mdat"])


class RtspTest(unittest.TestCase):
    def setUp(self):
        self.frames = 0

        def frame():
            self.frames += 1
            return [picture(shade=self.frames)]
        self.server = rtsp.RtspServer(frame, ACCOUNT, fps=10, size=(64, 48))
        self.addCleanup(self.server.close)

    def test_sdp_and_sprop(self):
        media = rtsp.parse_sdp(self.server._sdp(True).decode(), self.server.url)
        kinds = {item["kind"]: item for item in media}
        self.assertEqual(kinds["video"]["codec"], "H264")
        self.assertTrue(kinds["audio"]["sendonly"])
        self.assertEqual(rtsp.sprop(kinds["video"]["fmtp"]), [self.server.sps, self.server.pps])

    def test_packetize_and_depacketize_large_and_small_nals(self):
        got = []
        depacketizer = rtsp.H264Depacketizer(lambda nals, timestamp: got.append((nals, timestamp)))
        big, small = picture(), b"\x09\xf0"  # an IDR larger than one packet (FU-A) and an access unit delimiter
        packets, _ = rtsp.packetize([small, big], 1234, 0, 42)
        self.assertGreater(len(packets), 1)
        for packet in packets:
            depacketizer.packet(packet)
        self.assertEqual(got, [([small, big], 1234)])

    def test_reads_frames_with_digest_auth(self):
        got = []
        reader = rtsp.StreamReader(self.server.url, *ACCOUNT, on_frame=lambda nals, timestamp: got.append(nals))
        reader.open()
        self.assertEqual(reader.parameters, [self.server.sps, self.server.pps])
        import threading
        threading.Thread(target=lambda: self._run(reader), daemon=True).start()
        self.assertTrue(Wait.until(lambda: len(got) >= 3))
        reader.stop()
        self.assertTrue(video.is_keyframe(got[0]))

    @staticmethod
    def _run(reader):
        try:
            reader.run()
        except rtsp.RtspError:
            pass

    def test_a_wrong_password_is_refused(self):
        reader = rtsp.StreamReader(self.server.url, "admin", "wrong")
        with self.assertRaises(rtsp.RtspError) as caught:
            reader.open()
        reader.close()
        self.assertEqual(caught.exception.code, "auth_failed")

    def test_a_replay_starts_at_the_asked_moment(self):
        moment = 1733378400
        self.assertEqual(rtsp.parse_clock(rtsp.clock_range(moment)), moment)
        self.assertEqual(rtsp.clock_range(moment), "clock=20241205T060000Z-")
        seen = []
        server = rtsp.RtspServer(lambda when=None: (seen.append(when), [picture()])[1], ACCOUNT, fps=10, size=(64, 48))
        self.addCleanup(server.close)
        got = []
        reader = rtsp.StreamReader(server.url, *ACCOUNT, on_frame=lambda nals, timestamp: got.append(nals), replay_from=moment)
        reader.open()
        import threading
        threading.Thread(target=lambda: self._run(reader), daemon=True).start()
        self.assertTrue(Wait.until(lambda: len(got) >= 2))
        reader.stop()
        self.assertEqual(server.replays, [moment])
        self.assertTrue(all(when is not None and moment <= when < moment + 30 for when in seen), seen[:3])

    def test_talking_on_the_backchannel(self):
        talker = rtsp.Talker(self.server.url, *ACCOUNT)
        self.assertTrue(talker.open())
        talker.send(b"\xff" * 800)
        self.assertTrue(Wait.until(lambda: self.server.heard >= 800))
        talker.end()
        self.assertEqual(talker.sent, 800)

    def test_no_backchannel_no_talking(self):
        quiet = rtsp.RtspServer(lambda: [picture()], ACCOUNT, fps=10, backchannel=False, size=(64, 48))
        self.addCleanup(quiet.close)
        talker = rtsp.Talker(quiet.url, *ACCOUNT)
        self.assertFalse(talker.open())
        talker.close()


class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.server = rtsp.RtspServer(lambda: [picture()], ACCOUNT, fps=10, size=(64, 48))
        self.addCleanup(self.server.close)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.logs = []
        self.sources = {"cam": {"url": self.server.url, "username": ACCOUNT[0], "password": ACCOUNT[1]},
                        "locked": {"url": self.server.url, "username": "admin", "password": "wrong"}}
        self.gateway = streams.Gateway(self.source, self.folder.name, log=self.logs.append)
        self.addCleanup(self._stop_workers)

    def _stop_workers(self):
        """Every camera let go, and its thread ended before the folder goes (a last write could race the removal)."""
        workers = list(self.gateway.workers.values())
        for key in list(self.gateway.workers):
            self.gateway.forget(streams.split_key(key)[0])
        for worker in workers:
            worker.thread.join(5)

    def source(self, device_id):
        if device_id not in self.sources:
            raise DriverError("unsupported", "no stream")
        return self.sources[device_id]

    def test_live_starts_with_the_init_segment_at_a_keyframe(self):
        chunks = []
        handle = self.gateway.subscribe("cam", chunks.append)
        self.assertIsNone(self.gateway.wait("cam"))
        self.assertTrue(Wait.until(lambda: len(chunks) >= 3))
        self.assertEqual(boxes(chunks[0]), ["ftyp", "moov"])
        self.assertEqual(boxes(chunks[1]), ["moof", "mdat"])
        self.assertEqual(self.gateway.status("cam"), "streaming")
        # A second viewer joins a running stream: init and the frames since the last keyframe first.
        later = []
        second = self.gateway.subscribe("cam", later.append)
        self.assertEqual(boxes(later[0]), ["ftyp", "moov"])
        self.gateway.unsubscribe(handle)
        self.gateway.unsubscribe(second)

    def test_a_wrong_password_is_told(self):
        self.assertEqual(self.gateway.wait("locked", seconds=4), "auth_failed")
        with self.assertRaises(DriverError):
            self.gateway.record("locked", 1)

    def test_hls_playlist_and_segments(self):
        found = self.gateway.hls("cam", "index.m3u8")
        self.assertIsNotNone(found)
        playlist, kind = found
        self.assertEqual(kind, "application/vnd.apple.mpegurl")
        text = playlist.decode()
        self.assertTrue(text.startswith("#EXTM3U"))
        self.assertIn('#EXT-X-MAP:URI="init.mp4"', text)
        name = next(line for line in text.splitlines() if line.startswith("segment"))
        self.assertEqual(boxes(self.gateway.hls("cam", "init.mp4")[0]), ["ftyp", "moov"])
        self.assertEqual(boxes(self.gateway.hls("cam", name)[0])[:2], ["moof", "mdat"])
        self.assertIsNone(self.gateway.hls("cam", "../secret"))

    def test_a_recording_has_the_seconds_before_and_is_kept_as_mp4(self):
        self.gateway.preload("cam", True)
        self.assertIsNone(self.gateway.wait("cam"))
        time.sleep(1.2)  # seconds before, in the ring
        identifier = self.gateway.record("cam", 0.5, lookback=1)
        self.assertEqual(self.gateway.status("cam"), "recording")
        self.assertTrue(Wait.until(lambda: self.gateway.recordings("cam")))
        listed = self.gateway.recordings("cam")[0]
        self.assertEqual(listed["id"], identifier)
        self.assertGreaterEqual(listed["seconds"], 1.2)  # 0.5 s plus about 1 s before
        data = self.gateway.recording("cam", identifier)
        self.assertEqual(boxes(data)[:3], ["ftyp", "moov", "moof"])
        self.gateway.delete_recording("cam", identifier)
        self.assertEqual(self.gateway.recordings("cam"), [])

    def test_a_recording_has_a_small_picture_of_its_start(self):
        self.gateway.preload("cam", True)
        self.assertIsNone(self.gateway.wait("cam"))
        time.sleep(0.6)
        identifier = self.gateway.record("cam", 0.3, lookback=1)
        self.assertTrue(Wait.until(lambda: self.gateway.recordings("cam")))
        thumb = self.gateway.thumbnail("cam", identifier)
        self.assertTrue(thumb and thumb[:2] == b"\xff\xd8", "a JPEG")
        self.assertIsNone(self.gateway.thumbnail("cam", "1"))
        self.gateway.delete_recording("cam", identifier)
        self.assertIsNone(self.gateway.thumbnail("cam", identifier))

    def test_made_up_recordings_fill_the_timeline(self):
        now = time.time()
        added = self.gateway.demo_recordings("cam", now=now)
        found = self.gateway.recordings("cam")
        self.assertEqual(added, len(found))
        pieces = sorted((entry for entry in found if entry["kind"] == "continuous"), key=lambda entry: entry["at"])
        self.assertEqual(len(pieces), 60)
        self.assertTrue(all(abs(later["at"] - (earlier["at"] + 60)) < 1 for earlier, later in zip(pieces, pieces[1:])),
                        "the last hour without a gap")
        self.assertTrue(all(59 <= entry["seconds"] <= 61 for entry in pieces))
        clips = [entry for entry in found if entry["kind"] != "continuous"]
        self.assertEqual({entry["kind"] for entry in clips}, {"event", "manual"})
        self.assertEqual(sum(entry["keep"] for entry in clips), 1)
        self.assertTrue(any(entry["at"] < now - 86400 + 3 * 3600 for entry in clips), "yesterday's too")
        event = next(entry for entry in clips if entry["event"] == "person")
        self.assertEqual(boxes(self.gateway.recording("cam", event["id"]))[:3], ["ftyp", "moov", "moof"])
        self.assertEqual(self.gateway.thumbnail("cam", event["id"])[:2], b"\xff\xd8")
        self.assertEqual(self.gateway.demo_recordings("cam", now=now), 0, "not twice")

    def test_recordings_in_memory_without_a_folder(self):
        gateway = streams.Gateway(self.source, None, log=self.logs.append)
        self.addCleanup(lambda: gateway.forget("cam"))
        identifier = gateway.record("cam", 0.3)
        self.assertTrue(Wait.until(lambda: gateway.recordings("cam")))
        self.assertEqual(boxes(gateway.recording("cam", identifier))[:2], ["ftyp", "moov"])

    def test_talking_counts_what_reached_the_speaker(self):
        sent = self.gateway.talk("cam", "s1", b"\xff" * 320)
        self.assertEqual(sent, 320)
        self.gateway.talk("cam", "s1", b"\xff" * 160, end=True)
        self.assertEqual(self.gateway.talked["cam"], 480)
        self.assertTrue(Wait.until(lambda: self.server.heard >= 480))
        self.assertEqual(self.gateway.talk("cam", "gone", end=True), 0)

    def patch(self, **values):
        for name, value in values.items():
            original = getattr(streams, name)
            setattr(streams, name, value)
            self.addCleanup(setattr, streams, name, original)

    def test_event_clips_have_the_seconds_before_and_grow_with_more_events(self):
        self.patch(EVENT_BEFORE=1, EVENT_AFTER=0.6)
        self.assertIsNone(self.gateway.event("cam", "person"), "no clip while the mode is off")
        self.gateway.set_mode("cam", "events")
        self.assertIsNone(self.gateway.wait("cam"))
        time.sleep(1.2)
        first = self.gateway.event("cam", "person")
        time.sleep(0.3)
        self.assertEqual(self.gateway.event("cam", "motion"), first, "an event while the clip is made makes it longer")
        self.assertEqual(self.gateway.status("cam"), "recording")
        self.assertTrue(Wait.until(lambda: self.gateway.recordings("cam")))
        clip = self.gateway.recordings("cam")[0]
        self.assertEqual((clip["id"], clip["kind"], clip["event"], clip["keep"]), (first, "event", "person,motion", False))
        self.assertGreaterEqual(clip["seconds"], 1.6)  # about 1 s before, 0.3 s between, 0.6 s after
        self.assertLess(clip["at"], int(first) / 1000 + 0.01)

    def test_an_event_told_late_starts_its_clip_before_it_and_a_trigger_filters(self):
        """A cloud's event comes seconds after it began: its clip starts EVENT_BEFORE s before its own moment (as far
        as the ring, made longer for such a camera, goes). "Only a person": a motion alone starts no clip."""
        self.patch(EVENT_BEFORE=0.5, EVENT_AFTER=0.3, LOOKBACK=1)
        self.gateway.set_lookback("cam", 3)
        self.gateway.set_mode("cam", "events")
        self.gateway.set_trigger("cam", "person")
        self.assertIsNone(self.gateway.wait("cam"))
        time.sleep(3.2)
        self.assertIsNone(self.gateway.event("cam", "motion"), "only a person starts a clip")
        happened = time.time() - 2
        first = self.gateway.event("cam", "motion,person", at=happened)
        self.assertIsNotNone(first)
        self.assertEqual(self.gateway.event("cam", "person"), first, "a later event lengthens the same clip")
        self.assertTrue(Wait.until(lambda: self.gateway.recordings("cam")))
        clip = self.gateway.recordings("cam")[0]
        self.assertEqual(clip["event"], "motion,person", "each kind once")
        self.assertLess(clip["at"], happened - 0.2, "from before the event's own moment")
        self.assertGreaterEqual(clip["seconds"], 2.5)
        self.gateway.set_trigger("cam", "any")
        self.assertEqual(self.gateway.trigger("cam"), "any")

    def test_the_time_after_the_last_event_is_the_cameras_and_starts_again(self):
        """The camera's `record_after`: its clip goes on that long after the last event, and a new event meanwhile
        starts the count again (60 s, an event again at 30 s: 90 s; here 1 s, again at 0.5 s: 1.5 s after the first)."""
        self.patch(EVENT_BEFORE=0.2, EVENT_AFTER=0.3, AFTER_MIN=0.1)
        self.gateway.set_mode("cam", "events")
        self.gateway.set_after("cam", 1.0)
        self.assertEqual(self.gateway.after("cam"), 1.0)
        self.assertIsNone(self.gateway.wait("cam"))
        time.sleep(0.5)
        first = self.gateway.event("cam", "motion")
        time.sleep(0.5)
        self.assertEqual(self.gateway.event("cam", "motion"), first)
        self.assertTrue(Wait.until(lambda: self.gateway.recordings("cam"), 6))
        clip = self.gateway.recordings("cam")[0]
        self.assertGreaterEqual(clip["seconds"], 1.4, "0.2 s before, 0.5 s between, 1 s after the second")
        self.assertLess(clip["seconds"], 2.8)
        self.gateway.set_after("cam", 10_000)
        self.assertEqual(self.gateway.after("cam"), 300, "at most AFTER_MAX")
        self.gateway.set_after("cam", None)
        self.assertEqual(self.gateway.after("cam"), 0.3, "the default")

    def test_a_moving_picture_keeps_its_event_clip_going_into_the_next(self):
        """A camera telling its events only now and then (a Xiaomi through its cloud): the clip goes on while the
        picture moves (its keyframes compared), past EVENT_MAX into a next clip, and ends once it is still."""
        if not motion.available():
            self.skipTest("no PyAV here")
        self.patch(EVENT_BEFORE=0.3, EVENT_AFTER=0.6, EVENT_MAX=1.5)
        scene = {"moving": True, "n": 0}

        def frame():
            scene["n"] += 1
            return [square((scene["n"] * 6) % 52 if scene["moving"] else 0)]
        server = rtsp.RtspServer(frame, ACCOUNT, fps=10, size=(64, 48))
        self.addCleanup(server.close)
        self.sources["moving"] = {"url": server.url, "username": ACCOUNT[0], "password": ACCOUNT[1]}
        self.gateway.set_mode("moving", "events")
        self.assertIsNone(self.gateway.wait("moving"))
        time.sleep(0.5)
        self.assertIsNotNone(self.gateway.event("moving", "motion"))
        time.sleep(2.6)  # one event, 0.6 s after it, but the picture moves on: past EVENT_MAX, into the next clip
        self.assertEqual(self.gateway.status("moving"), "recording")
        scene["moving"] = False
        self.assertTrue(Wait.until(lambda: self.gateway.status("moving") != "recording" and len(self.gateway.recordings("moving")) >= 2))
        clips = sorted(self.gateway.recordings("moving"), key=lambda item: item["at"])
        self.assertEqual({clip["kind"] for clip in clips}, {"event"})
        self.assertEqual(clips[1]["event"], "motion", "the next one carries the events on")
        self.assertGreaterEqual(clips[0]["seconds"], 1.2)
        self.assertLess(clips[1]["at"] - (clips[0]["at"] + clips[0]["seconds"]), 0.5, "no gap between them")

    def test_the_live_video_carries_the_cameras_sound_and_silence_without_it(self):
        """XMC-29: a reader that gives the sound: the live MP4 has an AAC track beside the picture (what any
        browser plays), the tone heard in it; without a sound from the camera, silence keeps the track going."""
        if not audio.available():
            self.skipTest("no PyAV here")
        import io

        import av
        for beeping in (True, False):
            self.sources["sound"] = {"reader": lambda on_frame, beeping=beeping: SoundReader(on_frame, beeping)}
            chunks = []
            handle = self.gateway.subscribe("sound", chunks.append)
            self.assertIsNone(self.gateway.wait("sound"))
            time.sleep(1.5)
            self.gateway.record("sound", 1.0, 1.0)  # a recording by hand: with its sound too, from a second before
            time.sleep(1.5)
            self.gateway.unsubscribe(handle)
            self.assertTrue(Wait.until(lambda: self.gateway.recordings("sound")))
            kept = self.gateway.recordings("sound")[0]
            data = self.gateway.recording("sound", kept["id"])
            self.gateway.forget("sound")
            with av.open(io.BytesIO(data)) as container:
                self.assertEqual(sorted(stream.type for stream in container.streams), ["audio", "video"])
                times = [float(packet.pts * packet.time_base) for packet in container.demux(audio=0) if packet.pts is not None]
                self.assertLess(times[0], 0.3, "its sound from its first picture")
                self.assertGreater(times[-1], kept["seconds"] - 0.5, "and to its end (the last AAC packet may wait)")
            with av.open(io.BytesIO(b"".join(chunks))) as container:
                kinds = sorted(stream.type for stream in container.streams)
                self.assertEqual(kinds, ["audio", "video"])
                self.assertEqual(container.streams.audio[0].codec_context.name, "aac")
                loud, samples = 0, 0
                plain = av.AudioResampler(format="s16", layout="mono", rate=audio.RATE)
                for frame in container.decode(audio=0):
                    samples += frame.samples
                    for made in plain.resample(frame):
                        data = bytes(made.planes[0])[:made.samples * 2]
                        loud = max([loud, *(abs(value) for value in struct.unpack("<%dh" % (len(data) // 2), data))])
                self.assertGreater(samples, audio.RATE, "more than a second of sound (%s)" % beeping)
                if beeping:
                    self.assertGreater(loud, 3000, "the tone is heard")
                else:
                    self.assertLess(loud, 300, "silence where the camera sent none")

    def test_a_clip_starts_at_the_keyframe_before_the_moment_wanted(self):
        """Keyframes a second apart: a clip from half a second back starts at the keyframe before that moment, not
        at the one after it (an event picture's moment is in its recording)."""
        self.sources["sparse"] = {"reader": SparseKeyReader}
        self.gateway.subscribe("sparse", lambda data: None)
        self.assertIsNone(self.gateway.wait("sparse"))
        time.sleep(2.55)
        wanted = time.time() - 0.5
        self.gateway.record("sparse", 0.5, 0.5)
        self.assertTrue(Wait.until(lambda: self.gateway.recordings("sparse")))
        clip = self.gateway.recordings("sparse")[0]
        self.assertLessEqual(clip["at"], wanted + 0.05)
        self.assertGreater(clip["at"], wanted - 1.2, "the keyframe just before it")

    def test_motion_sees_a_movement_not_the_light(self):
        still = bytes([60]) * 2304
        moved = bytearray(still)
        for index in range(30):
            moved[100 + index] = 250
        self.assertFalse(motion.changed(still, still))
        self.assertTrue(motion.changed(still, bytes(moved)), "a small thing moved")
        self.assertFalse(motion.changed(still, bytes([160]) * 2304), "the light switched: everything brighter at once")
        if motion.available():
            nals = [*video.encoder_parameters(64, 48), square(0)]
            watch = motion.Watch()
            self.assertIsNone(watch.moved("H264", nals, 1.0), "nothing to compare with yet")
            self.assertFalse(watch.moved("H264", nals, 2.0))
            self.assertTrue(watch.moved("H264", [*nals[:2], square(40)], 3.0))
            self.assertIsNone(watch.moved("H264", nals, 30.0), "too long after: a new start")

    def test_continuous_pieces_follow_each_other_without_a_gap(self):
        self.patch(CONTINUOUS_PIECE=0.5)
        self.gateway.set_mode("cam", "continuous")
        self.assertTrue(Wait.until(lambda: len(self.gateway.recordings("cam")) >= 3, 10))
        self.assertNotEqual(self.gateway.status("cam"), "recording", "continuous recording is the steady state")
        pieces = sorted(self.gateway.recordings("cam"), key=lambda item: item["at"])[:3]
        self.assertEqual({item["kind"] for item in pieces}, {"continuous"})
        for earlier, later in zip(pieces, pieces[1:]):
            self.assertAlmostEqual(earlier["at"] + earlier["seconds"], later["at"], delta=0.25)
        self.gateway.set_mode("cam", "off")
        time.sleep(0.4)
        count = len(self.gateway.recordings("cam"))
        time.sleep(1.2)
        self.assertEqual(len(self.gateway.recordings("cam")), count, "no new piece once it is off")

    def test_a_kept_recording_outlives_the_limits(self):
        self.patch(KEPT={"clips": {"count": 2, "bytes": 1 << 30, "days": 30}, "continuous": streams.KEPT["continuous"]})
        made = []
        for _ in range(4):
            made.append(self.gateway.record("cam", 0.2))
            self.assertTrue(Wait.until(lambda: made[-1] in [item["id"] for item in self.gateway.recordings("cam")]))
            if len(made) == 1:
                self.assertTrue(self.gateway.keep("cam", made[0], True))
        listed = {item["id"]: item for item in self.gateway.recordings("cam")}
        self.assertEqual(sorted(listed), sorted([made[0], made[2], made[3]]), "the oldest one not kept went")
        self.assertTrue(listed[made[0]]["keep"])
        self.assertTrue(boxes(self.gateway.recording("cam", made[0]))[:2] == ["ftyp", "moov"])
        self.assertTrue(self.gateway.keep("cam", made[0], False))  # no longer kept: the limits take it now
        self.assertEqual(sorted(item["id"] for item in self.gateway.recordings("cam")), sorted(made[2:]))
        self.assertFalse(self.gateway.keep("cam", "123", True))

    def test_a_recording_of_the_first_format_is_listed_as_manual(self):
        folder = os.path.join(self.folder.name, "camera-recordings", "cam")
        os.makedirs(folder)
        with open(os.path.join(folder, "1733400000000-45.mp4"), "wb") as target:
            target.write(b"old")
        self.assertEqual(self.gateway.recordings("cam"), [{"id": "1733400000000", "at": 1733400000.0, "seconds": 4.5,
                                                           "kind": "manual", "event": None, "keep": False}])
        self.assertEqual(self.gateway.recording("cam", "1733400000000"), b"old")

    def test_no_stream_is_an_error_and_forget_lets_it_go(self):
        self.assertEqual(self.gateway.wait("nothing", seconds=2), "unsupported")
        self.gateway.forget("nothing")
        self.assertIsNone(self.gateway.worker("nothing", create=False))
        self.assertEqual(self.gateway.status("nothing"), "idle")


class AudioTest(unittest.TestCase):
    def test_silence_and_a_new_codec_or_rate_go_with_the_cameras_sound(self):
        """Silence between the camera's pieces, and its sound changing form (another rate, another codec): AAC goes
        on (the resampler took one form only, and silence in another form stopped the camera's stream)."""
        if not audio.available():
            self.skipTest("no PyAV here")
        stream = audio.AacStream()
        stream.silence(800)
        self.assertGreater(stream.add("PCMA", bytes(640), 16000), 0)
        stream.silence(800)
        self.assertGreater(stream.add("PCMA", bytes(320), 8000), 0, "8 kHz after 16 kHz")
        self.assertGreater(stream.add("PCMU", bytes(320), 8000), 0, "another codec")
        stream.silence(3000)
        self.assertTrue(stream.packets())


if __name__ == "__main__":
    unittest.main()
