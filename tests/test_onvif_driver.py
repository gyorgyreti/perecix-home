"""The ONVIF camera driver: its protocol, the driver on its mock (picture, events, PTZ, settings kept by the
controller), the real HTTP link against the mock's local server, and a simulated camera on a controller."""

import base64
import hashlib
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core import camera  # noqa: E402
from drivers._core.address import Address  # noqa: E402
from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.onvif import protocol  # noqa: E402
from drivers.onvif.driver import OnvifDriver  # noqa: E402
from drivers.onvif.mock import ACCOUNT, MockOnvif, MockOnvifCamera, MockOnvifConnection  # noqa: E402

KEY = json.dumps({"username": ACCOUNT[0], "password": ACCOUNT[1]})


def on_mock(kind="ptz", data_dir=None, threads=True):
    device = MockOnvifCamera(kind)
    driver = OnvifDriver(connection_factory=lambda target: MockOnvifConnection(target, device), data_dir=data_dir)
    driver.threads = threads
    return driver, device, {"id": "d-cam", "ip": "10.0.0.20", "key": KEY}


def until(check, seconds=3):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if check():
            return True
        time.sleep(0.01)
    return False


def capabilities(model):
    return {(item.type, item.instance): item for item in model.channels[0].capabilities}


class ProtocolTest(unittest.TestCase):
    def test_the_password_digest_is_the_standard_one(self):
        header = protocol.security_header("admin", "secret", created="2026-12-04T10:00:00.000Z", nonce=b"0123456789abcdef")
        expected = base64.b64encode(hashlib.sha1(b"0123456789abcdef" + b"2026-12-04T10:00:00.000Z" + b"secret").digest()).decode()
        self.assertIn(expected, header)
        self.assertIn("<wsse:Username>admin</wsse:Username>", header)

    def test_a_refused_user_is_auth_failed_and_an_unknown_action_unsupported(self):
        with self.assertRaises(protocol.OnvifError) as refused:
            protocol.parse(MockOnvifCamera().respond(("soap", "device", protocol.envelope(
                "device", protocol.operation("device", "GetDeviceInformation"), "admin", "wrong"))))
        self.assertEqual(refused.exception.code, "auth_failed")
        with self.assertRaises(protocol.OnvifError) as unknown:
            protocol.parse(MockOnvifCamera().respond(("soap", "device", protocol.envelope(
                "device", protocol.operation("device", "NoSuchThing"), *ACCOUNT))))
        self.assertEqual(unknown.exception.code, "unsupported")

    def test_topics_become_our_events(self):
        self.assertEqual(protocol.topic_event("tns1:RuleEngine/CellMotionDetector/Motion"), "motion")
        self.assertEqual(protocol.topic_event("tns1:RuleEngine/MyRuleDetector/PeopleDetect"), "person")
        self.assertEqual(protocol.topic_event("tns1:VideoSource/MotionAlarm"), "motion")
        self.assertEqual(protocol.topic_event("tns1:Device/Trigger/DigitalInput"), "io_input")
        self.assertIsNone(protocol.topic_event("tns1:Monitoring/ProcessorUsage"))
        for _, _, event in protocol.TOPICS:
            self.assertIn(event, camera.EVENTS, "every event is in the camera event registry")

    def test_the_largest_and_smallest_h264_profiles_are_chosen(self):
        items = [{"token": "a", "encoding": "H265", "width": 3840, "height": 2160},
                 {"token": "b", "encoding": "H264", "width": 1920, "height": 1080},
                 {"token": "c", "encoding": "H264", "width": 640, "height": 360}]
        main, sub = protocol.choose_profiles(items)
        self.assertEqual((main["token"], sub["token"]), ("b", "c"))
        self.assertEqual(protocol.choose_profiles(items[:1]), (items[0], None))

    def test_ws_discovery(self):
        self.assertIn("NetworkVideoTransmitter", protocol.probe())
        answer = ('<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
                  'xmlns:a="http://schemas.xmlsoap.org/ws/2004/08/addressing"><e:Body><d:ProbeMatches><d:ProbeMatch>'
                  '<a:EndpointReference><a:Address>urn:uuid:ABCD-1234</a:Address></a:EndpointReference>'
                  '<d:Scopes>onvif://www.onvif.org/name/Front_Door onvif://www.onvif.org/hardware/C200</d:Scopes>'
                  '<d:XAddrs>http://192.168.0.20:8000/onvif/device_service</d:XAddrs></d:ProbeMatch></d:ProbeMatches>'
                  '</e:Body></e:Envelope>').encode()
        driver = OnvifDriver()
        found = driver.discover({"udp_scan": {"ip": "192.168.0.20", "port": 3702, "data": answer}})
        self.assertEqual((found["address"], found["ip"], found["name"]), ("abcd-1234", "192.168.0.20:8000", "Front Door"))
        self.assertIsNone(driver.discover({"udp_scan": {"ip": "1.2.3.4", "port": 3702, "data": b"junk"}}))


class DriverOnMockTest(unittest.TestCase):
    def test_what_a_ptz_camera_reports(self):
        driver, device, record = on_mock("ptz")
        model = driver.read_state(record)
        self.assertTrue(model.online, model.problem)
        found = capabilities(model)
        cam = found[("camera", 1)]
        self.assertEqual(cam.options["supported"], ["on_off", "snapshot", "mjpeg", "privacy", "motion_detection"])
        self.assertEqual(cam.state["on"], True)
        self.assertIn("person", found[("event", 1)].options["events"])
        self.assertEqual(found[("ptz", 1)].options["presets"], ["1", "2"])
        self.assertEqual(found[("binary", 1)].options["label"], "Infrared light")
        self.assertEqual([found[("button", n)].options["label"] for n in (1, 2, 3)], ["Restart", "Set the clock", "Wiper"])
        self.assertEqual(model.model, "ONVIF PTZ camera (George Sim PTZ 200)")

    def test_a_fixed_camera_and_a_doorbell(self):
        for kind, name, doorbell in (("fixed", "ONVIF camera", False), ("doorbell", "ONVIF video doorbell", True)):
            with self.subTest(kind=kind):
                driver, device, record = on_mock(kind)
                model = driver.read_state(record)
                found = capabilities(model)
                self.assertNotIn(("ptz", 1), found)
                self.assertTrue(model.model.startswith(name))
                self.assertEqual(found[("camera", 1)].device_class, "doorbell" if doorbell else "camera")
                self.assertEqual("doorbell" in found[("event", 1)].options["events"], doorbell)

    def test_the_picture_follows_the_ptz_and_privacy_hides_it(self):
        driver, device, record = on_mock("ptz")
        driver.read_state(record)
        first, kind = driver.snapshot(record)
        self.assertEqual(kind, "image/png")
        driver.execute(record, Address(record["id"], 1, "ptz"), {"action": "move", "args": {
            "mode": "relative", "pan": 0.5, "tilt": 0, "zoom": 0, "speed": 0.5}})
        self.assertAlmostEqual(device.pan, 0.5)
        moved, _ = driver.snapshot(record)
        self.assertNotEqual(first[60:], moved[60:])
        driver.execute(record, Address(record["id"], 1, "camera"), {"set": {"privacy": True}})
        with self.assertRaises(DriverError):
            driver.snapshot(record)
        self.assertTrue(capabilities(driver.read_state(record))[("camera", 1)].state["privacy"])

    def test_presets_are_saved_called_and_deleted(self):
        driver, device, record = on_mock("ptz")
        driver.read_state(record)
        ptz = Address(record["id"], 1, "ptz")
        driver.execute(record, ptz, {"action": "move", "args": {"mode": "absolute", "pan": -0.3, "tilt": 0.2, "zoom": 0.1, "speed": 1}})
        model = driver.execute(record, ptz, {"action": "save_preset", "args": {"name": "Porch"}})
        found = capabilities(model)[("ptz", 1)]
        self.assertEqual(found.options["preset_titles"]["3"], "Porch")
        driver.execute(record, ptz, {"action": "goto_preset", "args": {"preset": "1"}})
        self.assertEqual((device.pan, device.tilt), (-0.6, -0.1))
        driver.execute(record, ptz, {"action": "goto_preset", "args": {"preset": "3"}})
        self.assertEqual((round(device.pan, 2), round(device.tilt, 2)), (-0.3, 0.2))
        driver.execute(record, ptz, {"action": "home", "args": {}})
        self.assertEqual(device.pan, 0.0)
        model = driver.execute(record, ptz, {"action": "delete_preset", "args": {"preset": "3"}})
        self.assertEqual(capabilities(model)[("ptz", 1)].options["presets"], ["1", "2"])

    def test_a_continuous_move_goes_on_until_stop(self):
        driver, device, record = on_mock("ptz")
        driver.read_state(record)
        ptz = Address(record["id"], 1, "ptz")
        driver.execute(record, ptz, {"action": "move", "args": {"mode": "continuous", "pan": 1, "tilt": 0, "zoom": 0, "speed": 1}})
        time.sleep(0.1)
        driver.execute(record, ptz, {"action": "stop", "args": {}})
        stopped = device.pan
        self.assertGreater(stopped, 0)
        time.sleep(0.05)
        self.assertEqual(device.position()[0], stopped)

    def test_infrared_wiper_restart_and_clock(self):
        driver, device, record = on_mock("ptz")
        driver.read_state(record)
        model = driver.execute(record, Address(record["id"], 1, "binary"), {"set": {"value": True}})
        self.assertTrue(device.ir_lamp)
        self.assertTrue(capabilities(model)[("binary", 1)].state["value"])
        driver.execute(record, Address(record["id"], 1, "button", 3), {"action": "press", "args": {}})
        self.assertEqual(device.wipes, 1)
        driver.execute(record, Address(record["id"], 1, "button", 1), {"action": "press", "args": {}})
        self.assertEqual(device.reboots, 1)
        driver.execute(record, Address(record["id"], 1, "button", 2), {"action": "press", "args": {}})
        self.assertIsNotNone(device.clock_set)

    def test_events_count_keep_a_picture_and_respect_motion_detection(self):
        driver, device, record = on_mock("fixed")
        self.addCleanup(driver.forget, record["id"])
        driver.read_state(record)
        device.simulate("visitor")
        self.assertTrue(until(lambda: capabilities(driver.read_state(record))[("event", 1)].state["count"] == 2))
        found = capabilities(driver.read_state(record))
        self.assertEqual(found[("event", 1)].state["count"], 2)
        self.assertEqual(found[("event", 1)].state["event"], "person")
        self.assertEqual({item["event"] for item in driver.event_pictures(record)}, {"motion", "person"})
        picture = driver.event_pictures(record)[0]
        data, kind = driver.event_picture(record, picture["id"])
        self.assertEqual(kind, "image/png")
        driver.execute(record, Address(record["id"], 1, "camera"), {"set": {"motion_detection": False}})
        device.simulate("car")
        device.simulate("tamper")
        self.assertTrue(until(lambda: capabilities(driver.read_state(record))[("event", 1)].state["count"] == 3))
        found = capabilities(driver.read_state(record))
        self.assertEqual(found[("event", 1)].state["event"], "tamper", "a detection is left out, tampering is not")

    def test_the_cameras_own_state(self):
        """ONVIF-28: the status properties (relay output, recording job, processor load, the last restart / reset /
        clock synchronisation / backup) are read from their messages, "Initialized" ones too, and shown among the
        diagnostics; a camera that does not report a topic gets no capability for it."""
        body = protocol.parse(b'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:tt="t" '
                              b'xmlns:wsnt="n"><s:Body><x>'
                              b'<wsnt:NotificationMessage><wsnt:Topic>tns1:Monitoring/ProcessorUsage</wsnt:Topic>'
                              b'<wsnt:Message><tt:Message PropertyOperation="Initialized"><tt:Data>'
                              b'<tt:SimpleItem Name="Value" Value="0.42"/></tt:Data></tt:Message></wsnt:Message>'
                              b'</wsnt:NotificationMessage>'
                              b'<wsnt:NotificationMessage><wsnt:Topic>tns1:Device/Trigger/Relay</wsnt:Topic>'
                              b'<wsnt:Message><tt:Message PropertyOperation="Changed"><tt:Source>'
                              b'<tt:SimpleItem Name="RelayToken" Value="R2"/></tt:Source><tt:Data>'
                              b'<tt:SimpleItem Name="LogicalState" Value="active"/></tt:Data></tt:Message>'
                              b'</wsnt:Message></wsnt:NotificationMessage>'
                              b'<wsnt:NotificationMessage><wsnt:Topic>tns1:Monitoring/OperatingTime/LastReboot'
                              b'</wsnt:Topic><wsnt:Message><tt:Message><tt:Data><tt:SimpleItem Name="Status" '
                              b'Value="2026-12-01T10:00:00Z"/></tt:Data></tt:Message></wsnt:Message>'
                              b'</wsnt:NotificationMessage>'
                              b'<wsnt:NotificationMessage><wsnt:Topic>tns1:Monitoring/Backup/Last</wsnt:Topic>'
                              b'<wsnt:Message><tt:Message><tt:Data><tt:SimpleItem Name="Status" Value="not a date"/>'
                              b'</tt:Data></tt:Message></wsnt:Message></wsnt:NotificationMessage>'
                              b'<wsnt:NotificationMessage><wsnt:Topic>tns1:Monitoring/ProcessorUsage</wsnt:Topic>'
                              b'<wsnt:Message><tt:Message><tt:Data><tt:SimpleItem Name="Value" Value="57"/></tt:Data>'
                              b'</tt:Message></wsnt:Message></wsnt:NotificationMessage></x></s:Body></s:Envelope>')
        self.assertEqual(protocol.statuses(body), [("processor", "", 42), ("relay", "R2", True),
                                                   ("last_reboot", "", 1796119200.0), ("last_backup", "", None),
                                                   ("processor", "", 57)])
        self.assertEqual(protocol.notifications(body), [], "a status is no event")

        driver, device, record = on_mock("fixed", threads=False)
        model = driver.read_state(record)
        for item in model.channels[0].capabilities:
            default_catalog().check_instance(item)  # each one as the catalogue has it
        found = capabilities(model)
        self.assertEqual(found[("binary", 10)].options["label"], "Relay output")
        self.assertEqual(found[("binary", 10)].category, "diagnostic")
        self.assertIs(found[("binary", 10)].state["value"], False)
        self.assertIs(found[("binary", 20)].state["value"], True, "the recording job is active")
        self.assertEqual(found[("number", 1)].state["value"], 18)
        self.assertEqual(found[("number", 1)].options["unit"], "%")
        labels = {found[("text", n)].options["label"]: found[("text", n)].state["value"] for n in (1, 2, 3, 4)}
        self.assertEqual(labels["Last restart"], time.strftime("%Y-%m-%d %H:%M", time.localtime(device.started)))
        self.assertEqual(set(labels), {"Last restart", "Last factory reset", "Last clock synchronisation", "Last backup"})
        device.simulate("relay")
        device.simulate("busy")
        device.simulate("recording_job")
        driver.execute(record, Address(record["id"], 1, "button", 1), {"action": "press", "args": {}})  # restart
        found = capabilities(driver.read_state(record))
        self.assertIs(found[("binary", 10)].state["value"], True)
        self.assertIs(found[("binary", 20)].state["value"], False)
        self.assertEqual(found[("number", 1)].state["value"], 87)
        self.assertEqual(found[("text", 1)].state["value"], time.strftime("%Y-%m-%d %H:%M"), "restarted now")

        quiet = MockOnvifCamera("fixed")
        quiet._GetEventProperties = lambda envelope: (
            "<tev:GetEventPropertiesResponse><wstop:TopicSet><RuleEngine><CellMotionDetector><Motion "
            'wstop:topic="true"/></CellMotionDetector></RuleEngine></wstop:TopicSet></tev:GetEventPropertiesResponse>')
        driver = OnvifDriver(connection_factory=lambda target: MockOnvifConnection(target, quiet))
        driver.threads = False
        found = capabilities(driver.read_state(record))
        self.assertFalse({key for key in found if key in {("binary", 10), ("binary", 20), ("number", 1), ("text", 1)}})

    def test_a_simulated_camera_tells_its_events_at_once(self):
        """The mock link starts no thread (the browser has none): the simulated camera reports an event itself, and
        the controller is asked to read it again at once (on_update)."""
        driver, device, record = on_mock("doorbell")
        updates = []
        driver.on_update = updates.append
        driver.read_state(record)
        device.simulate("doorbell")
        self.assertEqual(updates, [record["id"]])
        state = capabilities(driver.read_state(record))[("event", 1)].state
        self.assertEqual((state["event"], state["count"]), ("doorbell", 1),
                         "the camera's input state sent at subscribing (Initialized) is no event")

    def test_a_pull_point_is_renewed_before_it_ends(self):
        driver, device, record = on_mock("fixed", threads=False)
        driver.read_state(record)
        driver._events[record["id"]]["until"] = time.time() + 30  # it would end soon
        driver.read_state(record)
        self.assertEqual(device.renewals, 1)
        self.assertEqual(device.calls.count("CreatePullPointSubscription"), 1)

    def test_the_cameras_own_recording_plays_from_a_moment(self):
        """CAM-H5: the camera's SD card (ONVIF Profile G): its range, and a replay from a moment through the gateway
        (RTSP with onvif-replay and a clock Range), for one viewer."""
        from drivers._core.streams import Gateway
        driver, device, record = on_mock("fixed")
        gateway = Gateway(lambda device_id: driver.stream_source(record), None, log=lambda *args: None,
                          replay_source=lambda device_id, start: driver.replay_source(record, start))
        driver.camera_streams = gateway  # offered where the controller has a stream gateway
        model = driver.read_state(record)
        self.assertIn("playback", capabilities(model)[("camera", 1)].options["supported"])
        storage = driver.storage(record)
        self.assertAlmostEqual(storage["from"], time.time() - 3 * 86400, delta=600)
        self.assertAlmostEqual(storage["until"], time.time(), delta=5)
        moment = int(time.time() - 7200)
        source = driver.replay_source(record, moment)
        self.assertEqual(source["replay_from"], moment)
        chunks = []
        handle, failed = gateway.replay(record["id"], moment, chunks.append)
        self.addCleanup(gateway.unsubscribe, handle)
        self.assertIsNone(failed)
        self.assertTrue(until(lambda: len(chunks) >= 2))
        self.assertEqual(chunks[0][4:8], b"ftyp")
        self.assertEqual(device.server.replays, [moment], "played from that moment")
        self.assertEqual(gateway.workers, {}, "a replay is not the live stream (nobody else gets it)")
        gateway.unsubscribe(handle)
        driver.settings.set(record["id"], "privacy", True)
        with self.assertRaises(DriverError):
            driver.replay_source(record, moment)

    def test_the_settings_are_kept_on_the_controller(self):
        with tempfile.TemporaryDirectory() as folder:
            driver, device, record = on_mock("fixed", data_dir=folder)
            driver.read_state(record)
            driver.execute(record, Address(record["id"], 1, "camera"), {"set": {"on": False, "rotation": "180", "mirror": True}})
            again = OnvifDriver(connection_factory=lambda target: MockOnvifConnection(target, device), data_dir=folder)
            state = capabilities(again.read_state(record))[("camera", 1)].state
            self.assertEqual((state["on"], state["rotation"], state["mirror"]), (False, "180", True))
            device.simulate("visitor")
            driver.read_state(record)
            kept = list((Path(folder) / "camera-events").rglob("*.png"))
            self.assertEqual(len(kept), 0, "no picture while the camera is off")

    def test_pairing_with_and_without_the_account(self):
        driver, device, record = on_mock("fixed")
        refused = driver.pair_step("confirm_device", {"ip": "10.0.0.20"})
        self.assertEqual((refused.kind, refused.code), ("error", "auth_failed"))
        done = driver.pair_step("confirm_device", {"ip": "10.0.0.20", "key": KEY})
        self.assertEqual(done.kind, "done")
        self.assertEqual((done.data["model"], done.data["key"]), ("ONVIF camera", KEY))
        device.simulate("password_changed")
        model = OnvifDriver(connection_factory=lambda target: MockOnvifConnection(target, device)).read_state(record)
        self.assertEqual((model.online, model.problem), (False, "auth_failed"))

    def test_the_diagnostics_hold_no_account(self):
        driver, device, record = on_mock("ptz")
        driver.read_state(record)
        report = json.dumps(driver.diagnostics(record))
        self.assertNotIn(ACCOUNT[1], report)
        self.assertNotIn(device.serial, report)


class RealLinkTest(unittest.TestCase):
    """connection.py against the mock's local HTTP server: SOAP over HTTP, the camera's addresses on its own host,
    the picture behind authentication."""

    def setUp(self):
        self.server = MockOnvif(kind="ptz")
        self.addCleanup(self.server.close)

    def test_read_move_and_picture(self):
        driver = OnvifDriver()
        record = {"id": "d-real", "ip": self.server.address, "key": KEY}
        model = driver.read_state(record)
        self.assertTrue(model.online, model.problem)
        driver.execute(record, Address(record["id"], 1, "ptz"), {"action": "goto_preset", "args": {"preset": "2"}})
        self.assertEqual(self.server.device.pan, 0.7)
        data, kind = driver.snapshot(record)
        self.assertEqual(camera.picture_type(data), "image/png")

    def test_a_wrong_password(self):
        model = OnvifDriver().read_state({"id": "d-bad", "ip": self.server.address,
                                          "key": json.dumps({"username": "admin", "password": "wrong"})})
        self.assertEqual((model.online, model.problem), (False, "auth_failed"))

    def test_nobody_there(self):
        model = OnvifDriver().read_state({"id": "d-none", "ip": "127.0.0.1:1", "key": KEY})
        self.assertEqual((model.online, model.problem), (False, "unreachable"))


    def test_events_come_at_once_on_the_listener(self):
        """CAM-H6: on the real link a PullMessages waits on its own thread, so a ring is told within a moment (it
        was up to the 5 s read before), and the controller is asked to read the camera again (on_update)."""
        self.server.close()
        self.server = MockOnvif(kind="doorbell")
        self.addCleanup(self.server.close)
        device = self.server.device
        driver = OnvifDriver()
        record = {"id": "d-bell", "ip": self.server.address, "key": KEY}
        self.addCleanup(driver.forget, record["id"])
        updates = []
        driver.on_update = updates.append
        driver.read_state(record)
        self.assertTrue(until(lambda: "PullMessages" in device.calls))
        time.sleep(0.2)  # the listener waits in PullMessages now
        updates.clear()  # the camera's state told at subscribing (ONVIF-28) was a reason to read it again too
        rang = time.time()
        device.simulate("doorbell")
        self.assertTrue(until(lambda: updates, 2))
        self.assertLess(time.time() - rang, 1.0)
        self.assertEqual(updates[0], record["id"])
        state = capabilities(driver.read_state(record))[("event", 1)].state
        self.assertEqual((state["event"], state["count"]), ("doorbell", 1),
                         "the camera's input state sent at subscribing (Initialized) is no event")
        self.assertEqual(device.calls.count("CreatePullPointSubscription"), 1)
        self.assertIn("PT50S", "".join(device.waits))
        driver.forget(record["id"])  # removed: the listener stops after its waiting pull
        device.simulate("sound")
        time.sleep(0.3)
        self.assertEqual(len(updates), 1)

    def test_without_threads_events_are_pulled_with_each_read(self):
        """The browser's Python (the Dev Tool) has no threads: each read pulls without waiting, as before."""
        driver = OnvifDriver()
        record = {"id": "d-nothread", "ip": self.server.address, "key": KEY}
        import threading
        import types

        from drivers.onvif import driver as module

        class NoThread(threading.Thread):
            def start(self):
                raise RuntimeError("can't start new thread")
        original = module.threading  # only the driver's threads are refused (the test server keeps its own)
        module.threading = types.SimpleNamespace(Thread=NoThread, Event=threading.Event, RLock=threading.RLock)
        try:
            driver.read_state(record)
        finally:
            module.threading = original
        self.assertFalse(driver.threads)
        self.server.device.simulate("visitor")
        state = capabilities(driver.read_state(record))[("event", 1)].state
        self.assertEqual(state["count"], 2)
        self.assertNotIn("PT50S", "".join(self.server.device.waits))


class SharedCameraTest(unittest.TestCase):
    def test_the_drawn_scene_is_a_png_that_follows_pan(self):
        left, right = camera.draw_scene(pan=-1), camera.draw_scene(pan=1)
        self.assertEqual(camera.picture_type(left), "image/png")
        self.assertNotEqual(left, right)
        self.assertNotEqual(camera.draw_scene(privacy=True), left)

    def test_event_pictures_are_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            pictures = camera.EventPictures(folder)
            for index in range(camera.KEPT_EVENTS + 5):
                pictures.add("d-1", "motion", camera.draw_scene(), at=time.time() + index * 0.001)
            self.assertEqual(len(pictures.list("d-1")), camera.KEPT_EVENTS)
            self.assertIsNone(pictures.add("d-1", "motion", b"not a picture"))
            pictures.forget("d-1")
            self.assertEqual(pictures.list("d-1"), [])


class ControllerTest(unittest.TestCase):
    """A simulated ONVIF camera on a controller: added from its mock, its picture through the `camera` request."""

    def test_simulated_camera(self):
        from controller import real_devices
        with tempfile.TemporaryDirectory() as folder:
            devices = real_devices.RealDevices(Path(folder) / "a.sqlite3", None, log=lambda *args: None, discovery=False)
            try:
                reply = devices.request({"op": "simulate", "driver": "onvif", "model": "ONVIF PTZ camera", "name": "Kapu"})
                self.assertTrue(reply["ok"], reply)
                device_id = reply["data"]["device"]["id"]
                deadline = time.time() + 5
                while time.time() < deadline:
                    device = next((item for item in devices.snapshot() if item["id"] == device_id), None)
                    if device and device.get("channels"):
                        break
                    time.sleep(0.02)
                self.assertEqual(device["kind"], "camera")
                picture = devices.request({"op": "camera", "device_id": device_id, "what": "snapshot"})
                self.assertTrue(picture["ok"], picture)
                self.assertEqual(camera.picture_type(base64.b64decode(picture["data"]["data"])), "image/png")
                self.assertEqual(devices.request({"op": "camera", "device_id": device_id, "what": "nothing"})["error"], "invalid_request")
                event = devices.request({"op": "simulate_event", "device_id": device_id, "action": "visitor"})
                self.assertTrue(event["ok"], event)
                self.assertTrue(until(lambda: devices.request({"op": "camera", "device_id": device_id,
                                                                "what": "events"})["data"]["pictures"]))
                device = next(item for item in devices.snapshot() if item["id"] == device_id)
                self.assertIn("demo_recordings", [item["id"] for item in device["simulations"]], "a camera offers them")
                demo = devices.request({"op": "simulate_event", "device_id": device_id, "action": "demo_recordings"})
                self.assertTrue(demo["ok"], demo)
                thumb = devices.request({"op": "camera", "device_id": device_id, "what": "recording_thumb", "picture": "1"})
                self.assertEqual(thumb["error"], "unknown_recording")
            finally:
                for device in devices.snapshot():
                    devices.request({"op": "remove", "device_id": device["id"]})
                devices.close()


if __name__ == "__main__":
    unittest.main()
