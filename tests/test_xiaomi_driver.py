"""The Xiaomi camera driver: its protocol pieces against known vectors, and the driver against its mock (the cloud
login with the e-mailed code, the properties on miIO and through the cloud, the video over CS2/MISS on UDP and TCP,
both lenses of a dual camera, the pan/tilt steps, the speaker, a picture)."""

import json
import math
import os
import sys
import threading
import time
import unittest
import warnings
from unittest import mock as mocking

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from controller.real_common import pairing_hint  # noqa: E402
from drivers._core import streams  # noqa: E402
from drivers._core.address import Address  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.xiaomi import mock as xiaomi_mock  # noqa: E402
from drivers.xiaomi import protocol, sound  # noqa: E402
from drivers.xiaomi.driver import Talker, XiaomiDriver  # noqa: E402
from drivers.xiaomi.mock import ACCOUNT, C026, C200, CAPTCHA, CODE, CW100, FIRMWARE, MockXiaomi, MockXiaomiConnection  # noqa: E402

KEY = json.dumps({"username": ACCOUNT[0], "password": ACCOUNT[1]})


class ProtocolTest(unittest.TestCase):
    def test_nacl_box_key(self):
        # NaCl's own test vector (Alice's secret, Bob's public key -> the box's precomputed key).
        alice = bytes.fromhex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
        bob = bytes.fromhex("de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f")
        self.assertEqual(protocol.shared_key(bob, alice).hex(),
                         "1b27556473e985d462cd51197a9a46c76009549eac6474f206c4ee0844f68389")

    def test_seal_round_trip(self):
        key = bytes(range(32))
        sealed = protocol.seal(key, b"hello camera", nonce8=b"\x01" * 8)
        self.assertEqual(sealed[:8], b"\x01" * 8)
        self.assertNotIn(b"hello", sealed)
        self.assertEqual(protocol.unseal(key, sealed), b"hello camera")

    def test_rc4_drops_1024(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4
            except ImportError:
                from cryptography.hazmat.primitives.ciphers.algorithms import ARC4
            from cryptography.hazmat.primitives.ciphers import Cipher
        key, data = b"0123456789abcdef", b"some data to hide"
        stream = Cipher(ARC4(key), mode=None).encryptor().update(bytes(1024) + data)[1024:]
        self.assertEqual(protocol.rc4(key, data), stream)

    def test_signed_request_round_trip(self):
        ssecurity = b"0123456789abcdef"
        fields, key = protocol.signed_request("/miotspec/prop/get", {"params": [1]}, ssecurity)
        params, opened = protocol.open_request(fields, "/miotspec/prop/get", ssecurity)
        self.assertEqual((params, opened), ({"params": [1]}, key))
        self.assertEqual(protocol.open_answer(protocol.seal_answer({"ok": 1}, key), key), {"ok": 1})
        with self.assertRaises(protocol.CloudRefused):
            protocol.open_answer(protocol.seal_answer(None, key, code=-8, message="no"), key)
        fields["data"] = fields["data"][:-4] + "AAAA"
        with self.assertRaises(ValueError):
            protocol.open_request(fields, "/miotspec/prop/get", ssecurity)

    def test_login_answer(self):
        self.assertEqual(protocol.login_answer(b'&&&START&&&{"code":0}'), {"code": 0})
        with self.assertRaises(ValueError):
            protocol.login_answer(b'{"code":0}')
        self.assertEqual(protocol.password_hash("abc"), "900150983CD24FB0D6963F7D28E17F72")

    def test_miio_round_trip(self):
        token = bytes.fromhex("00112233445566778899aabbccddeeff")
        packet = protocol.miio_packet(token, 0x1234, 99, protocol.miio_call(7, "get_properties", []))
        self.assertEqual(protocol.miio_open(token, packet), {"id": 7, "method": "get_properties", "params": []})

    def test_miss_commands(self):
        code, body = protocol.parse_request(protocol.video_start("chuangmi.camera.046c04", lens=1))
        self.assertEqual((code, json.loads(body)["videoquality"]), (protocol.VIDEO_START, 3))
        _, body = protocol.parse_request(protocol.video_start("chuangmi.camera.075ae1", lens=2))
        self.assertEqual(json.loads(body)["videoquality"], -1)
        self.assertEqual(json.loads(body)["videoquality2"], 2)
        header = protocol.media_header(protocol.CODEC_H265, 5, 1, 1234, 3)
        self.assertEqual(protocol.parse_media(header + b"abc")["codec"], protocol.CODEC_H265)

    def test_camera_answers_little_endian(self):
        # The camera writes its command codes little-endian (go2rtc's ReadCommand); the app big-endian.
        answer = protocol.answer(protocol.AUTH_RES, b'{"result":"success"}')
        self.assertEqual(protocol.parse_command(answer[4:]), (protocol.AUTH_RES, b'{"result":"success"}'))
        self.assertEqual(protocol.command(protocol.AUTH_REQ)[4:8], bytes.fromhex("00000100"))
        self.assertTrue(protocol.same_code(0x07010000, protocol.SPEAKER_STARTED))

    def test_message_length_from_what_came(self):
        # go2rtc takes the body from the datagram's / TCP frame's size, not the message's own length field.
        frame = bytes([protocol.MAGIC, protocol.DRW, 0, 0]) + bytes([protocol.MAGIC_DRW, 0, 0, 5]) + b"data"
        kind, body = protocol.parse_message(frame)
        self.assertEqual((kind, protocol.parse_drw(body)), (protocol.DRW, (0, 5, b"data")))

    def test_media_times(self):
        self.assertEqual(protocol.media_ms("yunlu.door.sd2106", {"ms": 5_000_000}), 5000)
        self.assertEqual(protocol.media_ms("chuangmi.camera.046c04", {"ms": 5000}), 5000)
        self.assertEqual((protocol.sample_rate(0b1_0011_000), protocol.sample_rate(0b100_00_01_0000_000)), (16000, 8000))

    def test_camera_keys(self):
        self.assertEqual(streams.camera_key("d1", 1), "d1")
        self.assertEqual(streams.camera_key("d1", 2), "d1~2")
        self.assertEqual(streams.split_key("d1~2"), ("d1", 2))
        self.assertEqual(streams.split_key("d1"), ("d1", 1))
        self.assertEqual(streams.split_key("a~b"), ("a~b", 1))


class SessionMessagesTest(unittest.TestCase):
    """The camera session's reading of what comes (as go2rtc's CS2 worker): a frame on a channel it does not use is
    acknowledged (UDP) and dropped, an unreadable message is dropped; the session goes on."""

    def session(self):
        from drivers.xiaomi.camera import MissSession
        device_public, _ = protocol.new_keys()
        _, app_private = protocol.new_keys()
        session = MissSession("192.0.2.9", 32108, {"device_public": device_public, "app_private": app_private}, C200)
        sent = []
        session.udp, session.tcp, session.remote = type("Udp", (), {"sendto": lambda _, data, to: sent.append(data)})(), \
            None, ("192.0.2.9", 32108)
        return session, sent

    def test_unknown_channel_acknowledged(self):
        session, sent = self.session()
        for channel in (1, 9):
            session._take(protocol.drw(channel, 1, b"junk"))
            self.assertEqual(sent[-1], protocol.drw_ack(channel, 1))
        self.assertEqual(session.future, {})  # nothing kept for them

    def test_unreadable_dropped(self):
        session, sent = self.session()
        for junk in (b"\x00\x01", b"\xf1\xd0\x00\x04\x00", protocol.drw(protocol.CH_MEDIA, 0, b"\x10\x00\x00\x00" + b"x" * 8)):
            session._take(junk)
        self.assertGreaterEqual(session.dropped, 2)
        session._take(protocol.message(protocol.PING))  # still answering
        self.assertEqual(sent[-1], protocol.message(protocol.PONG))


class FakeCloud:
    """Xiaomi's account pages for XiaomiConnection._http: routes[path] -> (status, body, cookies, headers) or a
    function of (url, form, cookies) giving it; every request kept (url, form, cookies)."""

    def __init__(self, routes):
        self.routes, self.asked = routes, []

    def __call__(self, url, form=None, cookies=None, headers=None):
        from urllib.parse import urlsplit
        self.asked.append((url, form, cookies))
        answer = self.routes[urlsplit(url).path]
        return answer(url, form, cookies) if callable(answer) else answer


def answer(data):
    return 200, b"&&&START&&&" + json.dumps(data).encode(), {}, {}


def moved(location, cookies=None, headers=None):
    return 302, b"", cookies or {}, {"Location": location, **(headers or {})}


class CloudLoginTest(unittest.TestCase):
    """The real connection's login steps against Xiaomi's pages (as go2rtc's cloud tests): the confirmation page
    skipped once, the credentials gathered across the redirects, the code's fallback through the pass token, the
    captcha at the login."""

    PRAGMA = {"Extension-Pragma": '{"ssecurity":"c2VjcmV0"}'}

    def connection(self, routes):
        from drivers.xiaomi.connection import XiaomiConnection
        connection = XiaomiConnection("192.0.2.9", device_id="TESTDEVICE000001")
        connection._http = FakeCloud(routes)
        return connection

    def test_finish_skips_the_confirmation_once(self):
        for skip in ("/skip", "https://account.xiaomi.com/skip"):
            connection = self.connection({
                "/location": moved("/fe/confirm?skipUrl=" + skip, {"userId": "42", "passToken": "V1:pt"}, self.PRAGMA),
                "/fe/confirm": (200, b"<html>confirm</html>", {}, {}),
                "/skip": moved("/sts"),
                "/sts": (200, b"ok", {"cUserId": "c42", "serviceToken": "st"}, {})})
            session = connection._finish("https://account.xiaomi.com/location", {})
            self.assertEqual((session["user_id"], session["pass_token"], session["ssecurity"], session["service_token"],
                              session["c_user_id"]), ("42", "V1:pt", "c2VjcmV0", "st", "c42"))
        looping = self.connection({"/fe/confirm": (200, b"<html>confirm</html>", {}, {}),
                                   "/skip": moved("/fe/confirm?skipUrl=/skip")})
        with self.assertRaises(DriverError):
            looping._finish("https://account.xiaomi.com/fe/confirm?skipUrl=/skip", {})
        self.assertEqual([url for url, _, _ in looping._http.asked].count("https://account.xiaomi.com/skip"), 1)

    def test_code_then_the_pass_token(self):
        """The code's check gives a pass token but no service token: the pass token logs in."""
        connection = self.connection({
            "/identity/auth/verifyPhone": answer({"location": "https://account.xiaomi.com/location"}),
            "/location": (200, b"", {"userId": "42", "passToken": "V1:pt"}, {}),
            "/pass/serviceLogin": lambda url, form, cookies: answer(
                {"passToken": "V1:pt", "ssecurity": "c2VjcmV0", "location": "https://account.xiaomi.com/sts"})
            if cookies.get("passToken") == "V1:pt" and cookies.get("userId") == "42" else answer({"code": 70016}),
            "/sts": (200, b"ok", {"userId": "42", "cUserId": "c42", "serviceToken": "st"}, {})})
        found = connection.request({"login": {"username": "u", "password": "p", "code": "123456",
                                              "pending": {"flag": 4, "identity_session": "sess"}}})
        self.assertEqual(found["session"]["service_token"], "st")
        url, _, cookies = connection._http.asked[0]
        self.assertIn("ticket=123456", url)
        self.assertEqual(cookies, {"identity_session": "sess"})

    def test_captcha_at_the_login(self):
        def auth(url, form, cookies):
            if form.get("captCode") == "AB12" and cookies.get("ick") == "ick-1":
                return answer({"location": "https://account.xiaomi.com/sts", "userId": 42, "ssecurity": "c2VjcmV0"})
            return answer({"code": 87001, "captchaUrl": "/pass/getCode?icodeType=login"})
        connection = self.connection({
            "/pass/serviceLogin": answer({"_sign": "s", "qs": "q", "callback": "c"}),
            "/pass/serviceLoginAuth2": auth,
            "/pass/getCode": (200, b"\x89PNG picture", {"ick": "ick-1"}, {"Content-Type": "image/png"}),
            "/sts": (200, b"ok", {"userId": "42", "cUserId": "c42", "serviceToken": "st"}, self.PRAGMA)})
        first = connection.request({"login": {"username": "u", "password": "p"}})
        self.assertTrue(first["captcha"]["image"].startswith("data:image/png;base64,"))
        self.assertEqual(first["captcha"]["pending"], {"captcha_stage": "login", "ick": "ick-1"})
        done = connection.request({"login": {"username": "u", "password": "p", "captcha": "AB12",
                                             "pending": first["captcha"]["pending"]}})
        self.assertEqual(done["session"]["service_token"], "st")


    def test_captcha_before_the_code_is_sent(self):
        def ticket(url, form, cookies):
            if form.get("icode") == "CD34" and cookies.get("ick") == "ick-2":
                return answer({"code": 0})
            return answer({"code": 87001, "captchaUrl": "/pass/getCode?icodeType=antispam"})
        connection = self.connection({
            "/pass/serviceLogin": answer({"_sign": "s"}),
            "/pass/serviceLoginAuth2": answer({"code": 0, "notificationUrl":
                                               "https://account.xiaomi.com/fe/service/identity/authStart?x=1"}),
            "/identity/list": (200, b'&&&START&&&{"flag":8}', {"identity_session": "sess"}, {}),
            "/identity/auth/verifyEmail": answer({"maskedEmail": "ca****@example.com"}),
            "/identity/auth/sendEmailTicket": ticket,
            "/pass/getCode": (200, b"\xff\xd8 picture", {"ick": "ick-2"}, {"Content-Type": "image/jpeg"})})
        first = connection.request({"login": {"username": "u", "password": "p"}})
        self.assertEqual(first["captcha"]["pending"]["captcha_stage"], "verify")
        sent = connection.request({"login": {"username": "u", "password": "p", "captcha": "CD34",
                                             "pending": first["captcha"]["pending"]}})
        self.assertEqual(sent["verify"], {"masked": "ca****@example.com",
                                          "pending": {"flag": 8, "identity_session": "sess"}})


    def test_old_camera_is_unsupported(self):
        from unittest import mock
        connection = self.connection({})
        refused = protocol.CloudRefused(-2, "no available vendor support")
        with mock.patch.object(connection, "_cloud", side_effect=refused), self.assertRaises(DriverError) as caught:
            connection.request({"cloud": "/v2/device/miss_get_vendor", "session": {}, "params": {}})
        self.assertEqual(caught.exception.code, "unsupported")


class FakeSession:
    def __init__(self, model, codec=None, flags=0):
        self.model, self.audio_codec, self.audio_flags, self.pieces, self.started = model, codec, flags, [], False
        self.sent = b""

    def speaker_start(self):
        self.started = True

    def speaker(self, codec, payload, flags=0):
        self.pieces.append((codec, len(payload), flags) if flags else (codec, len(payload)))
        self.sent += payload


class FakeDriver:
    def __init__(self, session):
        self.session = session
        self.lines = []

    def log(self, text):
        self.lines.append(text)

    def _acquire(self, device, lens, who="stream"):
        return self.session

    def _release(self, device_id, lens, session, who="stream"):
        pass


class BusyCameraTest(unittest.TestCase):
    """A camera that takes no more connections (the Xiaomi Home app has them): it takes the session, then closes it
    before any picture. Told apart from a camera that sends nothing, shown as "busy", and asked again less often."""

    def test_a_session_closed_before_any_picture_is_busy(self):
        from drivers.xiaomi.camera import MissReader

        class Closed:
            running = False

            def on_media(self, _callback):
                pass

            def off_media(self, _callback):
                pass

        released = []
        reader = MissReader(lambda: Closed(), 1, lambda *_: None, release=released.append)
        started = time.monotonic()
        with self.assertRaises(DriverError) as refused:
            reader.open()
        self.assertEqual(refused.exception.code, "busy")
        self.assertLess(time.monotonic() - started, 2)  # at once, not after the first picture's whole wait
        self.assertEqual(len(released), 1)  # its session given back (one kept would hold the camera)

    def test_the_gateway_shows_busy_and_waits_longer(self):
        gateway = streams.Gateway(lambda key: (_ for _ in ()).throw(DriverError("busy", "full")), None, log=lambda *_: None)
        try:
            gateway.worker("cam")
            for _ in range(50):
                if gateway.status("cam") == "busy":
                    break
                time.sleep(0.05)
            self.assertEqual(gateway.status("cam"), "busy")
            self.assertGreaterEqual(streams.BUSY_RETRY[0], 10)
        finally:
            gateway.forget("cam")


class TalkerTest(unittest.TestCase):
    def talk(self, model, codec, size=800):
        session = FakeSession(model, codec)
        talker = Talker(FakeDriver(session), {"id": "d"}, 1)
        talker.open()
        talker.send(b"\xff" * size)
        return talker, session.pieces

    def test_alaw_in_40ms_pieces(self):
        talker, pieces = self.talk("chuangmi.camera.075ae1", protocol.CODEC_PCMA)
        self.assertEqual(pieces, [(protocol.CODEC_PCMA, 320)] * 2)  # 800 bytes: two whole 40 ms pieces, the rest waits

    def test_16khz_camera_hears_the_voice_at_its_pitch(self):
        """A 16 kHz camera (the Mi 360°: A-law at 16 kHz) gets the browser's 8 kHz voice doubled, with the 16 kHz
        flags: sent at 8 kHz it played twice as fast and high."""
        session = FakeSession("chuangmi.camera.026c02", protocol.CODEC_PCMA, 0b10011000)
        talker = Talker(FakeDriver(session), {"id": "d"}, 1)
        talker.open()
        talker.send(b"\xff" * 800)  # 100 ms at 8 kHz: 1600 samples at 16 kHz, two whole 40 ms pieces
        self.assertEqual(session.pieces, [(protocol.CODEC_PCMA, 640, 0b10011000)] * 2)
        session = FakeSession("chuangmi.camera.026c02", protocol.CODEC_PCMU, 0b10011000)
        talker = Talker(FakeDriver(session), {"id": "d"}, 1)
        talker.open()
        tone = bytes(sound.MULAW.index(min(sound.MULAW, key=lambda value: abs(value - round(
            8000 * math.sin(2 * math.pi * 500 * index / 8000))))) for index in range(1600))  # 500 Hz, 200 ms
        talker.send(tone)
        heard = [sound.MULAW[byte] for byte in session.sent]  # 16 kHz samples
        rises = sum(1 for before, after in zip(heard, heard[1:]) if before < 0 <= after)
        self.assertEqual(len(heard), 3200)
        self.assertAlmostEqual(rises / (len(heard) / 16000), 500, delta=10)  # still 500 Hz at the camera's rate

    def test_model_codecs(self):
        self.assertEqual(self.talk("isa.camera.hlc6", protocol.CODEC_PCMA)[1], [(protocol.CODEC_PCM, 640)] * 2)
        talker, pieces = self.talk("chuangmi.camera.72ac1", protocol.CODEC_PCMA)  # Opus whatever it sends
        self.assertEqual((talker.codec, len(pieces)), (protocol.CODEC_OPUS, 2))  # 100 ms: two 40 ms packets
        talker, pieces = self.talk("chuangmi.camera.075ae1", protocol.CODEC_OPUS)  # the CW100 sends Opus
        self.assertEqual((talker.codec, len(pieces)), (protocol.CODEC_OPUS, 2))

    def test_opus_as_the_cameras_send_it(self):
        """16 kHz CELT, two 20 ms frames a packet (the CW100's own sound: TOC config 23, wideband)."""
        from drivers.xiaomi import sound
        packets = sound.OpusEncoder().encode(b"\x00\x10" * 1280)  # 160 ms at 8 kHz
        self.assertEqual(len(packets), 4)
        self.assertTrue(all(packet[0] >> 3 == 23 and packet[0] & 3 in (1, 2, 3) for packet in packets))


class DriverTest(unittest.TestCase):
    def make(self, model=C200, **changes):
        mock = MockXiaomi(model)
        for name, value in changes.items():
            setattr(mock, name, value)
        driver = XiaomiDriver(connection_factory=lambda address: MockXiaomiConnection(address, mock))
        device = {"id": "dev-%s" % "".join(char for char in model[-6:] if char.isalnum()), "address": mock.ip, "ip": mock.ip, "key": KEY, "product": model}
        self.addCleanup(lambda: mock.server and mock.server.close())
        return mock, driver, device

    def test_pairing_asks_for_the_code(self):
        mock, driver, _ = self.make(ask_code=True)
        step = driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": KEY})
        self.assertEqual((step.kind, step.code), ("error", "verify_code"))
        wrong = json.dumps({"username": ACCOUNT[0], "password": "wrong"})
        self.assertEqual(driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": wrong}).code,
                         "auth_failed")
        coded = json.dumps({"username": ACCOUNT[0], "password": ACCOUNT[1], "code": CODE})
        step = driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": coded})
        self.assertEqual(step.kind, "done")
        self.assertEqual(step.data["model"], C200)
        self.assertNotIn("code", json.loads(step.data["key"]))  # never kept

    def test_pairing_shows_where_the_code_went(self):
        mock, driver, _ = self.make(ask_code=True)
        step = driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": KEY})
        self.assertEqual(pairing_hint(step), {"sent_to": "ca****@example.com"})

    def test_pairing_with_a_captcha(self):
        mock, driver, _ = self.make(ask_captcha=True, ask_code=True)
        step = driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": KEY})
        self.assertEqual(step.code, "captcha_needed")
        self.assertTrue(pairing_hint(step)["captcha"].startswith("data:image/svg+xml;base64,"))
        wrong = json.dumps({"username": ACCOUNT[0], "password": ACCOUNT[1], "captcha": "NOPE"})
        step = driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": wrong})
        self.assertEqual(step.code, "captcha_needed")  # a new picture
        typed = json.dumps({"username": ACCOUNT[0], "password": ACCOUNT[1], "captcha": CAPTCHA.lower()})
        step = driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": typed})
        self.assertEqual((step.code, pairing_hint(step)), ("verify_code", {"sent_to": "ca****@example.com"}))
        coded = json.dumps({"username": ACCOUNT[0], "password": ACCOUNT[1], "captcha": CAPTCHA, "code": CODE})
        step = driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": coded})
        self.assertEqual(step.kind, "done")
        self.assertEqual(set(json.loads(step.data["key"])), {"username", "password"})  # neither is kept

    def test_no_new_login_while_waiting(self):
        """While Xiaomi waits for the captcha (or the code), the device's own reads do not log in again: that would
        show another picture (send another code) while the user types the last one. A new password does."""
        mock, driver, device = self.make()
        driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": KEY})
        mock.simulate("ask_captcha")
        logins = []
        respond = mock.respond
        mock.respond = lambda request: (logins.append(1) if "login" in request else None) or respond(request)
        driver.kept.set("camera", device["id"], None)  # the account's device list is read again
        for _ in range(3):
            with self.assertRaises(DriverError) as caught:
                driver._find(driver._link(mock.ip), driver.account_of(KEY), ip=mock.ip)
            self.assertEqual(caught.exception.code, "captcha_needed")
        self.assertEqual(len(logins), 1)
        other = json.dumps({"username": ACCOUNT[0], "password": "changed"})
        self.assertEqual(driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": other}).code,
                         "auth_failed")
        self.assertEqual(len(logins), 2)

    def test_a_logout_during_a_login_is_not_undone(self):
        """A read in flight when the account is logged out of does not keep the login it got afterwards, and a later
        read with the old key does not log in again: only the account given again does."""
        mock, driver, _ = self.make()
        account = driver.account_of(KEY)
        name = account["username"].lower()
        respond = mock.respond

        def logged_out_meanwhile(request):
            answer = respond(request)
            if "login" in request:
                driver.forget_account(name, [])
            return answer
        mock.respond = logged_out_meanwhile
        with self.assertRaises(DriverError) as caught:
            driver._session(driver._link(mock.ip), account)
        self.assertEqual(caught.exception.code, "auth_failed")
        self.assertIsNone(driver.kept.get("account", name))
        mock.respond = respond
        with self.assertRaises(DriverError) as caught:  # a read that still has the old key: no new login either
            driver._session(driver._link(mock.ip), account)
        self.assertEqual(caught.exception.code, "auth_failed")
        self.assertIsNone(driver.kept.get("account", name))
        step = driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": KEY})
        self.assertEqual(step.kind, "done")  # given again by the user: logged in and kept
        self.assertIsNotNone(driver.kept.get("account", name))

    def test_a_new_login_replaces_the_old_one_in_one_step(self):
        """While a read logs in again (the kept login is no longer taken), another camera's read never finds the
        account without a login; a login that fails is not kept."""
        mock, driver, _ = self.make()
        account = driver.account_of(KEY)
        name = account["username"].lower()
        link = driver._link(mock.ip)
        old = driver._session(link, account)
        mock.ssecurity = "bmV3IHNlY3VyaXR5IGtleQ=="  # the cloud no longer takes the old login, nor its pass token
        mock.trusted.clear()
        respond, during = mock.respond, []

        def watched(request):
            if "login" in request:
                during.append(driver.kept.get("account", name))
            return respond(request)
        mock.respond = watched
        self.assertIsNotNone(driver._find(link, account, ip=mock.ip))
        self.assertEqual([kept["session"] for kept in during], [old])
        self.assertNotEqual(driver.kept.get("account", name)["session"], old)
        mock.ssecurity, mock.account = "YW5vdGhlciBvbmU=", ("someone", "else")
        mock.trusted.clear()
        with self.assertRaises(DriverError) as caught:
            driver._find(link, account, ip=mock.ip)
        self.assertEqual(caught.exception.code, "auth_failed")
        self.assertIsNone(driver.kept.get("account", name))

    def test_an_account_given_again_is_searched_at_once(self):
        """A read still under way with the old account may have used up the camera's turn to search the account's
        device list: the account just given does not wait LIST_EVERY seconds for its own."""
        mock, driver, device = self.make()
        self.assertTrue(driver._may_list(device))
        self.assertFalse(driver._may_list(device))
        driver.forget(device["id"])                             # the same account given again
        self.assertTrue(driver.read_state(device).online)
        driver.kept.set("camera", device["id"], None)
        self.assertFalse(driver._may_list(device))
        other = dict(device, key=json.dumps({"username": "other@example.com", "password": "x"}))
        self.assertTrue(driver._may_list(other))

    def test_found_by_its_id_and_errors_told(self):
        mock, driver, _ = self.make()
        log = []
        driver.log = log.append
        step = driver.pair_step("confirm_device", {"address": mock.ip, "ip": "192.0.2.250", "key": KEY})
        self.assertEqual(step.kind, "done")  # its id (miIO hello) found it, whatever address the account lists
        self.assertTrue(any("de region: 1 device(s)" in line for line in log))
        respond = mock.respond
        mock.respond = lambda request: {"did": "999"} if "hello" in request else respond(request)
        mock.miot, mock.model = "xiaomi.plug.v1", mock.model
        cloud = mock._cloud
        mock._cloud = lambda path, params, region: {"list": [{"did": "999", "model": "chuangmi.plug.m1"}]} \
            if region == "de" and path.endswith("device_list_page") else cloud(path, params, region)
        self.assertEqual(driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": KEY}).code,
                         "unsupported")  # in the account, not a camera
        mock._cloud = lambda path, params, region: (_ for _ in ()).throw(DriverError("protocol_error", "broken"))
        self.assertEqual(driver.pair_step("confirm_device", {"address": mock.ip, "ip": mock.ip, "key": KEY}).code,
                         "protocol_error")  # no region answered: said so, not "not in the account"

    def test_hint_is_checked(self):
        from drivers._core.driver import PairStep
        self.assertIsNone(pairing_hint(PairStep("error", code="verify_code", data={"hint": {"sent_to": "x" * 81}})))
        self.assertIsNone(pairing_hint(PairStep("error", code="captcha_needed",
                                                data={"hint": {"captcha": "javascript:alert(1)"}})))
        self.assertIsNone(pairing_hint(PairStep("error", code="auth_failed")))

    def test_state_and_settings(self):
        mock, driver, device = self.make()
        state = driver.read_state(device)
        self.assertTrue(state.online)
        kinds = [item.type for item in state.channels[0].capabilities]
        self.assertIn("camera", kinds)
        self.assertIn("ptz", kinds)
        night = self.by_label(state, "Night vision")
        self.assertEqual(night.state["value"], "auto")
        driver.execute(device, Address(device["id"], 1, "enum", night.instance), {"set": {"value": "off"}})
        self.assertEqual(mock.properties[(2, 3)], 1)

    def test_camera_events_from_the_event_list(self):
        """XMC-18: the camera's events from Mi Home's event list (the cloud's): the first look only notes what is
        there; then each new one counted on its lens (a CW100's second lens is its channel "10"), the most telling
        name for automations, the camera's last event, its stream gateway told with the event's own moment."""
        mock, driver, device = self.make(CW100)
        told = []

        class Gateway:
            lookbacks = {}

            def status(self, key):
                return "idle"

            def set_lookback(self, key, seconds=30):
                self.lookbacks[key] = seconds

            def event(self, key, event, at=None):
                told.append((key, event, at))

        driver.camera_streams = Gateway()
        from drivers.xiaomi import driver as module
        self.addCleanup(setattr, module, "EVENT_PICTURE_GAP", module.EVENT_PICTURE_GAP)
        module.EVENT_PICTURE_GAP = float("inf")  # no picture here (the gateway is a stand-in)
        mock.simulate("motion")  # before the first look: noted, not counted
        state = driver.read_state(device)
        self.assertTrue(state.online, state.problem)
        events = [item for channel in state.channels for item in channel.capabilities if item.type == "event"]
        self.assertEqual([item.options["events"] for item in events], [["motion", "person", "vehicle"]] * 2)
        self.assertEqual([item.state["count"] for item in events], [0, 0])
        mock.simulate("person")
        mock.simulate("person_2")
        state = driver.read_state(device)
        first, second = ([item for item in channel.capabilities if item.type == "event"][0] for channel in state.channels)
        self.assertEqual((first.state["event"], first.state["count"]), ("person", 1))
        self.assertEqual((second.state["event"], second.state["count"]), ("person", 1))
        camera = next(item for item in state.channels[1].capabilities if item.type == "camera")
        self.assertAlmostEqual(camera.state["last_event_at"], time.time() - 3, delta=2)
        self.assertEqual(camera.options["events"], ["motion", "person", "vehicle"])
        self.assertEqual(camera.state["recording_trigger"], "any")
        # Each lens's event starts a clip on every lens (the owner: a motion seen by one is the camera's).
        self.assertEqual(sorted(key for key, _, _ in told), [device["id"]] * 2 + [device["id"] + "~2"] * 2)
        self.assertTrue(all(event == "person" and at < time.time() - 2 for _, event, at in told))
        self.assertEqual(Gateway.lookbacks, {device["id"]: 30, device["id"] + "~2": 30}, "late events: a longer ring")
        driver.read_state(device)
        self.assertEqual(len(told), 4, "each event once (on each lens)")

    def test_event_list_words(self):
        found = protocol.camera_events({"thirdPartPlayUnits": [
            {"createTime": "1700000010000", "channel": "10", "eventType": "IgnoreEvent:PeopleMotion", "duration": 9.1},
            {"createTime": "1700000005000", "channel": "0", "eventType": "IgnoreEvent"},
            {"createTime": "1700000000000", "eventType": "ObjectMotion:PeopleMotion"},
            {"createTime": "bad", "eventType": "ObjectMotion"}]})
        self.assertEqual([(item["lens"], item["events"], item["at"]) for item in found],
                         [(2, ["person"], 1700000010.0), (1, ["motion", "person"], 1700000000.0)])
        self.assertEqual([protocol.event_name(word) for word in ("CarDetected", "PetMotion", "BabyCry", "FaceDetected")],
                         ["vehicle", "animal", "cry", "face"])

    @staticmethod
    def by_label(state, label):
        return next(item for item in state.channels[0].capabilities if item.options.get("label") == label)

    def test_memory_card_and_motion_settings(self):
        """The 026c02 (Mi 360° 1080p): the card's KB as GB, nothing while there is no card (it says 2304 then);
        the watched time of day HH:MM <-> HH:MM:SS; formatting and ejecting as MIoT actions, locally and through the
        cloud; its firmware from miIO.info."""
        mock, driver, device = self.make(C026)
        state = driver.read_state(device)
        self.assertEqual(state.model, "Xiaomi Mi 360° Camera (1080p)")
        self.assertEqual((self.by_label(state, "Memory card size").state["value"],
                          self.by_label(state, "Used space on the memory card").state["value"]), (28.9, 4.2))
        start = self.by_label(state, "Motion detection from")
        self.assertEqual(start.state["value"], "00:00")
        driver.execute(device, Address(device["id"], 1, "text", start.instance), {"set": {"value": "08:30"}})
        self.assertEqual(mock.properties[(5, 4)], "08:30:00")
        with self.assertRaises(DriverError):  # not a time of day: the catalogue refuses it
            driver.execute(device, Address(device["id"], 1, "text", start.instance), {"set": {"value": "8.30"}})
        interval = self.by_label(state, "Time between motion alerts")
        driver.execute(device, Address(device["id"], 1, "number", interval.instance), {"set": {"value": 0}})
        self.assertEqual(mock.properties[(5, 2)], 0)  # the 026c02's interval starts at 0 (a C200's at 1)
        fmt = self.by_label(state, "Format the memory card")
        self.assertTrue(fmt.options["confirm"])
        self.assertTrue(fmt.state["available"])  # a card is in
        driver.execute(device, Address(device["id"], 1, "button", fmt.instance), {"action": "press", "args": {}})
        state = driver.read_state(device)
        self.assertEqual(self.by_label(state, "Used space on the memory card").state["value"], 0.0)
        mock.local = False  # ejected through the cloud: no card, so no sizes
        eject = self.by_label(state, "Eject the memory card")
        driver.execute(device, Address(device["id"], 1, "button", eject.instance), {"action": "press", "args": {}})
        state = driver.read_state(device)
        self.assertEqual(self.by_label(state, "Memory card").state["value"], "ejected")
        self.assertIsNone(self.by_label(state, "Memory card size").state["value"])
        self.assertFalse(self.by_label(state, "Format the memory card").state["available"])  # no card: greyed
        mock.local = True
        self.assertEqual(driver.diagnostics(device)["firmware"], FIRMWARE)

    def test_other_model_takes_its_own_entry(self):
        """A 026c02 added as "other model" (before the driver knew it) gets its own settings once its MIoT model is
        known from the account."""
        mock, driver, device = self.make(C026)
        device["product"] = "Xiaomi camera (other model)"
        self.assertEqual(driver.model_for(device)["name"], "Xiaomi camera (other model)")  # not looked up yet
        state = driver.read_state(device)
        self.assertEqual(driver.model_for(device)["name"], C026)
        state = driver.read_state(device)
        self.assertEqual(state.model, C026)
        self.assertTrue(any(item.type == "ptz" for item in state.channels[0].capabilities))

    def test_cw100_settings(self):
        """The CW100's own values: its recording mode counts the other way, three sensitivities, a restart."""
        mock, driver, device = self.make(CW100)
        state = driver.read_state(device)
        mode = self.by_label(state, "Recording to the memory card")
        driver.execute(device, Address(device["id"], 1, "enum", mode.instance), {"set": {"value": "always"}})
        self.assertEqual(mock.properties[(2, 11)], 2)
        self.assertEqual(self.by_label(state, "Motion sensitivity").options["values"], ["low", "medium", "high"])
        restart = self.by_label(state, "Restart")
        driver.execute(device, Address(device["id"], 1, "button", restart.instance), {"action": "press", "args": {}})
        self.assertEqual(mock.restarts, 1)

    def test_dual_lens_and_light(self):
        mock, driver, device = self.make(CW100)
        state = driver.read_state(device)
        self.assertEqual([channel.index for channel in state.channels], [1, 2])
        self.assertEqual(state.channels[1].capabilities[0].type, "camera")
        light = next(item for item in state.channels[0].capabilities if item.type == "light")
        driver.execute(device, Address(device["id"], 1, "light", light.instance), {"set": {"on": True, "brightness": 40}})
        self.assertEqual((mock.properties[(16, 1)], mock.properties[(16, 2)]), (True, 40))
        # The second lens's own settings: privacy on it alone.
        driver.execute(device, Address(device["id"], 2, "camera", 1), {"set": {"privacy": True}})
        state = driver.read_state(device)
        self.assertTrue(state.channels[1].capabilities[0].state["privacy"])
        self.assertFalse(state.channels[0].capabilities[0].state["privacy"])
        with self.assertRaises(DriverError):
            driver.stream_source(device, channel=2)

    def test_the_lenses_record_alike(self):
        """What the controller records is the camera's: set on either lens, it holds for both; a minute after the last
        motion at first (the camera tells a motion at most once per its alarm interval)."""
        mock, driver, device = self.make(CW100)

        class Gateway:
            lookbacks = {}

            def status(self, key):
                return "idle"

            def set_lookback(self, key, seconds=30):
                self.lookbacks[key] = seconds

        driver.camera_streams = Gateway()
        cameras = lambda: [next(item.state for item in channel.capabilities if item.type == "camera")  # noqa: E731
                           for channel in driver.read_state(device).channels]
        self.assertEqual([(state["recording"], state["record_after"]) for state in cameras()], [("off", 60)] * 2)
        driver.execute(device, Address(device["id"], 2, "camera", 1),
                       {"set": {"recording": "events", "recording_trigger": "person", "record_after": 90}})
        self.assertEqual([(state["recording"], state["recording_trigger"], state["record_after"]) for state in cameras()],
                         [("events", "person", 90)] * 2)
        driver.execute(device, Address(device["id"], 2, "camera", 1), {"set": {"privacy": True}})  # a lens's own
        self.assertEqual([state["privacy"] for state in cameras()], [False, True])

    def test_an_unplugged_camera_is_offline_though_the_cloud_tells_its_last_values(self):
        """A camera unplugged: it answers nowhere, the cloud still gives its last values (code 0), its account's device
        list says offline: it is offline (not "on" with old values); plugged in again, it is back."""
        mock, driver, device = self.make(CW100)
        self.assertTrue(driver.read_state(device).online)
        mock.simulate("unplugged")
        driver._values.pop(device["id"], None)  # its next read is a fresh one
        state = driver.read_state(device)
        self.assertEqual((state.online, state.problem), (False, "unreachable"))
        mock.simulate("unplugged")
        driver._values.pop(device["id"], None)
        driver._online_lists.clear()  # the account's list asked again (as after CLOUD_EVERY)
        self.assertTrue(driver.read_state(device).online)

    def test_cloud_when_not_local(self):
        mock, driver, device = self.make(local=False)
        self.assertTrue(driver.read_state(device).online)
        self.assertFalse(driver.diagnostics(device)["properties_local"])

    def watch(self, driver, device, channel=1, seconds=1.2):
        frames = []
        reader = driver.stream_source(device, channel=channel)["reader"](lambda nals, ts: frames.append(nals))
        reader.open()
        thread = threading.Thread(target=reader.run, daemon=True)
        thread.start()
        time.sleep(seconds)
        reader.stop()
        thread.join(3)
        return reader, frames

    def test_video_udp(self):
        mock, driver, device = self.make(CW100)
        reader, frames = self.watch(driver, device)
        self.assertEqual(reader.codec, "H265")
        self.assertEqual(len(reader.parameters), 3)
        self.assertGreater(len(frames), 1)
        self.assertEqual(driver.diagnostics(device)["video_sessions"], {"1": "udp"})

    def test_video_goes_on_after_a_lost_datagram(self):
        """A busy machine's UDP buffer runs over now and then: the camera sends again what was not acknowledged."""
        mock, driver, device = self.make(CW100)
        put, sent = xiaomi_mock.Peer._put, []

        def losing(peer, frame):
            if frame[1] == protocol.DRW and frame[5] == protocol.CH_MEDIA:
                sent.append(frame)
                if len(sent) == 40:  # in the middle of the first picture
                    return
            put(peer, frame)
        with mocking.patch.object(xiaomi_mock.Peer, "_put", losing):
            reader, frames = self.watch(driver, device)
        self.assertGreater(len(sent), 40)
        self.assertGreater(len(frames), 1)

    def test_video_tcp(self):
        mock, driver, device = self.make()  # the C200 answers over TCP, as the real one
        reader, frames = self.watch(driver, device)
        self.assertGreater(len(frames), 1)
        self.assertEqual(driver.diagnostics(device)["video_sessions"], {"1": "tcp"})

    def test_second_lens(self):
        mock, driver, device = self.make(CW100)
        lenses = []
        reader, frames = self.watch(driver, device, channel=2, seconds=0.6)
        lenses = [peer.lens for peer in mock.server.peers.values()]
        self.assertGreater(len(frames), 0)
        self.assertIn(2, lenses + [None])  # the session asked for the second lens (stopped: None after)
        data, kind = driver.snapshot(device, channel=2)
        self.assertEqual((kind, data[:2]), ("image/jpeg", b"\xff\xd8"))

    def test_ptz_talk_snapshot(self):
        mock, driver, device = self.make()
        driver.execute(device, Address(device["id"], 1, "ptz", 1),
                       {"action": "move", "args": {"mode": "relative", "pan": 0.5, "tilt": 0, "zoom": 0, "speed": 0.5}})
        deadline = time.time() + 3  # over TCP a command goes without an acknowledgement: the camera takes it a moment later
        while mock.steps < 2 and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(mock.steps, 2)
        self.assertGreater(mock.pan, 0)
        talker = driver.stream_source(device)["talker"]()
        self.assertTrue(talker.open())
        talker.send(bytes(800))
        deadline = time.time() + 3
        while mock.heard == 0 and time.time() < deadline:
            time.sleep(0.05)
        talker.end()
        self.assertGreater(mock.heard, 0)
        data, kind = driver.snapshot(device, width=160)
        self.assertEqual((kind, data[:2]), ("image/jpeg", b"\xff\xd8"))

    def test_keys_expired(self):
        mock, driver, device = self.make()
        self.watch(driver, device, seconds=0.3)
        for (device_id, lens), entry in list(driver._sessions.items()):  # its idle session let go (as after IDLE)
            entry["idle_at"] = time.monotonic() - 60
            driver._close_idle(device_id, lens, entry["session"])
        mock.simulate("keys_expired")
        reader, frames = self.watch(driver, device, seconds=0.6)
        self.assertGreater(len(frames), 0)
        self.assertFalse(mock.keys_expired)  # it asked the cloud for new ones

    def test_a_camera_that_stops_answering_keeps_what_the_account_told(self):
        """XMC-H1: a camera that does not answer (off, or the cloud's regions slow) keeps its id, token and address:
        its error stays "timeout" (never "not in the account's device list"); the account's list is read again at
        most every LIST_EVERY seconds, and a new address found there is taken."""
        from unittest import mock as patching

        from drivers.xiaomi import camera
        mock, driver, device = self.make(CW100)
        self.watch(driver, device, seconds=0.3)
        known = driver.kept.get("camera", device["id"])
        self.assertIsNotNone(known)
        driver.forget(device["id"])
        with patching.patch.object(camera.MissSession, "open", side_effect=DriverError("timeout", "no answer")):
            for _ in range(3):
                with self.assertRaises(DriverError) as caught:
                    driver._open_session(device, 1)
                self.assertEqual(caught.exception.code, "timeout")
                self.assertEqual(driver.kept.get("camera", device["id"]), known)
            driver.kept.set("camera", device["id"], dict(known, ip="192.0.2.9"))  # it was elsewhere before
            driver._listed.clear()
            with self.assertRaises(DriverError):
                driver._open_session(device, 1)
        self.assertEqual(driver.kept.get("camera", device["id"])["ip"], known["ip"], "its new address from the account")

    def test_a_real_mi_360s_answer(self):
        """The real Mi 360° Camera (1080p)'s answer (fixtures/mi360-real-properties.json): the driver asks for what
        the camera has (every answer code 0) and builds its state from it."""
        with open(os.path.join(os.path.dirname(protocol.__file__), "fixtures", "mi360-real-properties.json")) as file:
            real = json.load(file)
        mock, driver, device = self.make(C026)
        model = driver.model_for(device)
        asked = {(item["siid"], item["piid"]) for item in real["get_properties"]["params"]}
        self.assertEqual(set(driver._props(model)), asked)
        self.assertTrue(all(item["code"] == 0 for item in real["get_properties"]["result"]))
        built = driver._build(device, model, protocol.values_of(real["get_properties"]["result"]))
        camera = next(item for channel in built.channels for item in channel.capabilities if item.type == "camera")
        self.assertIs(camera.state["on"], True)
        self.assertIs(camera.state["motion_detection"], True)

if __name__ == "__main__":
    unittest.main()
