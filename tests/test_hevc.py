"""CAM-H4: H.265 cameras without re-encoding (drivers/_core/hevc.py, rtsp.py, streams.py): the parameter sets and
the codec string, the hvc1 init segment, RTP fragmentation (RFC 7798), the PCM encoder of the simulated cameras, the
gateway reading an H.265 stream, the ONVIF driver's profile choice and the simulated camera's "H.265 only" switch.
(That Chrome decodes the encoder's pictures was checked by hand: see drivers/onvif/NOTES.md.)"""

import os
import struct
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from drivers._core import hevc, rtsp  # noqa: E402
from drivers._core.streams import Gateway  # noqa: E402

ACCOUNT = ("admin", "secret")


def picture(width=64, height=48):
    luma = bytes((x * 3 + y) & 0xFF for y in range(height) for x in range(width))
    chroma = bytes([128]) * ((width // 2) * (height // 2))
    return hevc.encode_idr(width, height, luma, chroma, chroma)


def until(check, seconds=8):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return False


class BitstreamTest(unittest.TestCase):
    def test_the_parameter_sets_tell_the_size_and_the_codec(self):
        vps, sps, pps = hevc.encoder_parameters(320, 180)
        self.assertEqual([hevc.nal_type(nal) for nal in (vps, sps, pps)], [32, 33, 34])
        info = hevc.parse_sps(sps)
        self.assertEqual((info["width"], info["height"], info["chroma"], info["luma_bits"]), (320, 180, 1, 8),
                         "180 is coded as 192 and cropped")
        self.assertEqual(hevc.codec_string(sps), "hvc1.1.6.L93.90", "Main profile, level 3.1, progressive frames")

    def test_the_init_segment_carries_the_parameter_sets(self):
        vps, sps, pps = hevc.encoder_parameters(64, 48)
        init = hevc.init_segment(vps, sps, pps)
        self.assertEqual(init[4:8], b"ftyp")
        self.assertIn(b"hvc1", init)
        config = init[init.index(b"hvcC") + 4:]
        self.assertEqual(config[0], 1, "configurationVersion")
        self.assertEqual(config[1], 1, "Main profile")
        self.assertEqual(config[12], 93, "level")
        self.assertEqual(config[21] & 3, 3, "four-byte NAL lengths")
        self.assertEqual(config[22], 3, "VPS, SPS and PPS arrays")
        for nal in (vps, sps, pps):
            self.assertIn(nal, init)

    def test_a_picture_is_an_idr_of_pcm_blocks(self):
        nal = picture()
        self.assertEqual(hevc.nal_type(nal), hevc.NAL_IDR_W_RADL)
        self.assertTrue(hevc.is_keyframe([nal]))
        self.assertGreater(len(nal), 64 * 48 * 3 // 2, "the samples as they are")

    def test_the_cabac_contexts_start_as_the_standard_says(self):
        for qp in (0, 26, 51):  # initValue 154: slope 0, the middle state at any QP
            context = hevc.Context(154, qp)
            self.assertEqual((context.state, context.mps), (0, 1))
        context = hevc.Context(139)  # slope 8, offset 11 at QP 26: (-5 * 26 >> 4) + 72 = 63
        self.assertEqual((context.state, context.mps), (0, 0))
        context = hevc.Context(hevc.PART_MODE_INIT)
        self.assertEqual((context.state, context.mps), (0, 1))


class RtpTest(unittest.TestCase):
    def test_fragments_come_back_whole(self):
        nal = picture()
        packets, _ = rtsp.packetize([nal], 9000, 0, 1234, codec="H265")
        self.assertGreater(len(packets), 2, "a big picture goes in fragmentation units")
        self.assertTrue(all((packet[12] >> 1) & 0x3F == 49 for packet in packets))
        got = []
        depacketizer = rtsp.H265Depacketizer(lambda nals, timestamp: got.append((nals, timestamp)))
        for packet in packets:
            depacketizer.packet(packet)
        self.assertEqual(got, [([nal], 9000)])

    def test_an_aggregation_packet_is_split(self):
        vps, sps, pps = hevc.encoder_parameters(64, 48)
        payload = bytes([48 << 1, 1]) + b"".join(struct.pack(">H", len(nal)) + nal for nal in (vps, sps, pps))
        packet = struct.pack(">BBHII", 0x80, 0x80 | 96, 1, 0, 1) + payload
        got = []
        rtsp.H265Depacketizer(lambda nals, timestamp: got.append(nals)).packet(packet)
        self.assertEqual(got, [[vps, sps, pps]])

    def test_the_sdp_gives_the_parameter_sets(self):
        vps, sps, pps = hevc.encoder_parameters(64, 48)
        import base64
        fmtp = "sprop-vps=%s;sprop-sps=%s;sprop-pps=%s" % tuple(base64.b64encode(nal).decode() for nal in (vps, sps, pps))
        self.assertEqual(rtsp.sprop(fmtp, "H265"), [vps, sps, pps])
        self.assertEqual(rtsp.sprop(fmtp), [], "not H.264's")


class StreamTest(unittest.TestCase):
    def test_the_reader_takes_an_h265_stream(self):
        server = rtsp.RtspServer(lambda when=None: [picture()], ACCOUNT, fps=10, size=(64, 48), codec="H265")
        self.addCleanup(server.close)
        got = []
        reader = rtsp.StreamReader(server.url, *ACCOUNT, on_frame=lambda nals, timestamp: got.append(nals))
        reader.open()
        self.assertEqual(reader.codec, "H265")
        self.assertEqual([hevc.nal_type(nal) for nal in reader.parameters], [32, 33, 34])
        threading.Thread(target=self._run, args=(reader,), daemon=True).start()
        self.assertTrue(until(lambda: len(got) >= 2))
        reader.stop()
        self.assertEqual(got[0], [picture()])

    @staticmethod
    def _run(reader):
        try:
            reader.run()
        except rtsp.RtspError:
            pass

    def test_the_gateway_gives_an_hvc1_stream_without_re_encoding(self):
        server = rtsp.RtspServer(lambda when=None: [picture()], ACCOUNT, fps=10, size=(64, 48), codec="H265")
        self.addCleanup(server.close)
        gateway = Gateway(lambda device_id: {"url": server.url, "username": ACCOUNT[0], "password": ACCOUNT[1]},
                          log=lambda *args: None)
        chunks = []
        token = gateway.subscribe("cam", chunks.append)
        self.addCleanup(gateway.unsubscribe, ("cam", token) if not isinstance(token, tuple) else token)
        self.assertTrue(until(lambda: len(chunks) >= 3))
        worker = gateway.worker("cam", create=False)
        self.assertEqual(worker.codec, "hvc1.1.6.L93.90")
        self.assertIn(b"hvcC", chunks[0])
        sample = chunks[1][chunks[1].index(b"mdat") + 4:]
        self.assertEqual(hevc.nal_type(sample[4:]), hevc.NAL_IDR_W_RADL, "the picture only: its parameter sets are in hvcC")


class OnvifTest(unittest.TestCase):
    def test_h264_profiles_first_then_h265(self):
        from drivers.onvif import protocol
        items = [{"token": "a", "encoding": "H265", "width": 2560, "height": 1440},
                 {"token": "b", "encoding": "H264", "width": 1280, "height": 720},
                 {"token": "c", "encoding": "H264", "width": 640, "height": 360}]
        self.assertEqual([item["token"] for item in protocol.choose_profiles(items)], ["b", "c"])
        items = [item for item in items if item["encoding"] == "H265"] + [{"token": "d", "encoding": "H265", "width": 640, "height": 360}]
        self.assertEqual([item["token"] for item in protocol.choose_profiles(items)], ["a", "d"])

    def test_the_simulated_camera_can_send_h265_only(self):
        from drivers.onvif.driver import H265_NOTE
        from tests.test_onvif_driver import capabilities, on_mock
        driver, device, record = on_mock("fixed", threads=False)
        gateway = Gateway(lambda device_id: driver.stream_source(record), log=lambda *args: None)
        driver.camera_streams = gateway
        camera = capabilities(driver.read_state(record))[("camera", 1)]
        self.assertNotIn("note", camera.options)
        device.simulate("h265")
        camera = capabilities(driver.read_state(record))[("camera", 1)]
        self.assertEqual(camera.options.get("note"), H265_NOTE, "the profiles were asked again")
        self.assertIn("H265", camera.options["streams"]["main"])
        self.assertIn("stream", camera.options["supported"], "its live video is offered (for a browser that decodes it)")
        chunks = []
        token = gateway.subscribe(record["id"], chunks.append)
        self.addCleanup(gateway.unsubscribe, token if isinstance(token, tuple) else (record["id"], token))
        self.assertTrue(until(lambda: len(chunks) >= 2, 15))
        self.assertIn(b"hvcC", chunks[0])
        device.simulate("h265")
        self.assertIsNone(device.server)


if __name__ == "__main__":
    unittest.main()
