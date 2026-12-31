"""CAM-H5: a camera's clips mirrored to another controller (camera_mirror.py and the controllers' copy store)."""
import base64
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from drivers._core.errors import DriverError  # noqa: E402
from drivers._core.streams import Gateway, clean_entry  # noqa: E402
from server import camera_mirror  # noqa: E402
from server.camera_mirror import CameraMirror, merge  # noqa: E402
from server.errors import ApiFailure  # noqa: E402

CAMERA = "d-camera"


def setUpModule():
    # Clip IDs are Unix milliseconds. Keep even the continuous clip inside its retention window.
    clock = patch("drivers._core.streams.time", wraps=time)
    clock.start().time.return_value = 1796000400
    unittest.addModuleCleanup(clock.stop)


class Controllers:
    """Controllers as the central reaches them (DeviceDirectory.camera): each with its recordings and its copies."""

    def __init__(self, folder):
        self.own, self.copies = {}, {}
        for name in ("edge-a", "edge-b", "edge-c"):
            self.own[name] = Gateway(None, data_dir=os.path.join(folder, name), log=lambda *args: None)
            self.copies[name] = Gateway(None, data_dir=os.path.join(folder, name), log=lambda *args: None, folder="camera-mirror")
        self.asked = []
        self.older = set()  # controllers of an older version: a recording whole, no pieces taken

    def camera(self, target, device_id, what, picture_id=None, **extra):
        self.asked.append((target, what))
        own, copies = self.own[target], self.copies[target]
        if what == "recordings":
            return {"recordings": own.recordings(device_id)}
        if what == "recording":
            if target in self.older:
                return {"data": base64.b64encode(own.recording(device_id, picture_id)).decode("ascii")}
            data, size = own.recording_part(device_id, picture_id, extra["offset"], extra["length"])
            return {"data": base64.b64encode(data).decode("ascii"), "size": size}
        if what == "mirror_part":
            if target in self.older:
                raise ApiFailure(400, "invalid_request", "unknown request")
            return {"whole": copies.store_part(device_id, extra["entry"], extra["offset"], extra["size"],
                                               base64.b64decode(extra["data"]))}
        if what == "mirror_list":
            return {"recordings": copies.recordings(device_id)}
        if what == "mirror_store":
            copies.store(device_id, extra["entry"], base64.b64decode(extra["data"]))
            return {}
        if what == "mirror_keep":
            copies.keep(device_id, picture_id, extra["keep"])
            return {}
        if what == "mirror_delete":
            copies.delete_recording(device_id, picture_id)
            return {}
        raise AssertionError(what)


def camera_device(mode="events"):
    return {"id": CAMERA, "channels": [{"index": 1, "capabilities": [{"type": "camera", "state": {"recording": mode}}]}]}


class MirrorTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.controllers = Controllers(folder)
        self.edges = [{"id": "edge-a", "name": "Living room", "online": True, "central": False, "devices": [camera_device()]},
                      {"id": "edge-b", "name": "Attic", "online": True, "central": True, "devices": []},
                      {"id": "edge-c", "name": "Garage", "online": True, "central": False, "devices": []}]
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        self.mirror = CameraMirror(db, threading.RLock(), self.controllers, lambda: self.edges, log=lambda *args: None)
        self.mirror.initialize()

    def clip(self, identifier, kind="event", keep=False):
        self.controllers.own["edge-a"].store(CAMERA, {"id": identifier, "seconds": 12.5, "kind": kind,
                                                      "event": "person,motion", "keep": keep}, b"mp4-" + identifier.encode())

    def test_a_long_clip_goes_in_pieces_and_to_an_older_controller_only_small(self):
        """A clip is more than one message (the controller's link carries 8 MB): read and stored piece by piece."""
        original = (camera_mirror.PIECE, camera_mirror.WHOLE_MAX)
        camera_mirror.PIECE, camera_mirror.WHOLE_MAX = 4, 20
        self.addCleanup(lambda: (setattr(camera_mirror, "PIECE", original[0]), setattr(camera_mirror, "WHOLE_MAX", original[1])))
        self.controllers.own["edge-a"].store(CAMERA, {"id": "1796000000001", "seconds": 300, "kind": "event", "event": "motion"},
                                             b"a long clip of many pieces")
        self.assertEqual(self.mirror.sync("edge-a", "edge-b", CAMERA), 1)
        self.assertEqual(self.controllers.copies["edge-b"].recording(CAMERA, "1796000000001"), b"a long clip of many pieces")
        self.assertGreater(self.controllers.asked.count(("edge-b", "mirror_part")), 5)
        # An older mirror takes no pieces: a small clip whole, a large one not (it would break its link).
        self.controllers.older.add("edge-c")
        self.clip("1796000000002")
        self.assertEqual(self.mirror.sync("edge-a", "edge-c", CAMERA), 1)
        self.assertEqual([item["id"] for item in self.controllers.copies["edge-c"].recordings(CAMERA)], ["1796000000002"])

    def test_auto_goes_to_the_centrals_controller_else_the_first_other(self):
        self.assertEqual(self.mirror.target("edge-a", CAMERA), "edge-b", "the central's own machine first")
        self.edges[1]["online"] = False
        self.assertEqual(self.mirror.target("edge-a", CAMERA), "edge-c")
        self.edges[2]["online"] = False
        self.assertIsNone(self.mirror.target("edge-a", CAMERA), "with no other controller there is no mirror")

    def test_the_setting_off_or_a_chosen_controller(self):
        self.mirror.set_setting(CAMERA, "edge-c")
        self.assertEqual(self.mirror.target("edge-a", CAMERA), "edge-c")
        self.mirror.set_setting(CAMERA, "off")
        self.assertIsNone(self.mirror.target("edge-a", CAMERA))
        with self.assertRaises(ValueError):
            self.mirror.set_setting(CAMERA, "edge-nowhere")
        self.mirror.set_setting(CAMERA, "auto")
        described = self.mirror.describe("edge-a", CAMERA)
        self.assertEqual(described["setting"], "auto")
        self.assertEqual(described["active"], "edge-b")
        self.assertEqual([choice["id"] for choice in described["choices"]], ["edge-b", "edge-c"])

    def test_event_and_manual_clips_are_copied_continuous_ones_not(self):
        self.clip("1796000000000")
        self.clip("1796000100000", kind="manual")
        self.clip("1796000200000", kind="continuous")
        self.mirror.tick()
        copies = self.controllers.copies["edge-b"].recordings(CAMERA)
        self.assertEqual(sorted(item["id"] for item in copies), ["1796000000000", "1796000100000"])
        self.assertEqual(self.controllers.copies["edge-b"].recording(CAMERA, "1796000000000"), b"mp4-1796000000000",
                         "the same bytes")
        event = next(item for item in copies if item["kind"] == "event")
        self.assertEqual((event["seconds"], event["event"]), (12.5, "person,motion"))
        asked = len(self.controllers.asked)
        self.assertEqual(self.mirror.sync("edge-a", "edge-b", CAMERA), 0, "nothing copied twice")
        self.assertLessEqual(len(self.controllers.asked) - asked, 2, "a list on each side only")

    def test_a_camera_that_does_not_record_is_left_alone(self):
        self.edges[0]["devices"] = [camera_device("off")]
        self.clip("1796000000000")
        self.mirror.tick()
        self.assertEqual(self.controllers.copies["edge-b"].recordings(CAMERA), [])

    def test_each_lens_of_a_two_lens_camera_is_mirrored(self):
        self.edges[0]["devices"] = [{"id": CAMERA, "channels": [
            {"index": 1, "capabilities": [{"type": "camera", "state": {"recording": "events"}}]},
            {"index": 2, "capabilities": [{"type": "camera", "state": {"recording": "events"}}]}]}]
        self.clip("1796000000000")
        self.controllers.own["edge-a"].store(CAMERA + "~2", {"id": "1796000000001", "seconds": 12.5, "kind": "manual",
                                                             "event": None, "keep": False}, b"mp4-lens2")
        self.mirror.set_setting(CAMERA + "~2", "edge-c", self.edges)  # one setting for the camera, any lens
        self.assertEqual((self.mirror.setting(CAMERA), self.mirror.setting(CAMERA + "~2")), ("edge-c", "edge-c"))
        self.mirror.set_setting(CAMERA, "auto", self.edges)
        self.mirror.tick()
        self.assertEqual([item["id"] for item in self.controllers.copies["edge-b"].recordings(CAMERA)], ["1796000000000"])
        self.assertEqual([item["id"] for item in self.controllers.copies["edge-b"].recordings(CAMERA + "~2")],
                         ["1796000000001"])

    def test_the_keep_mark_follows_and_a_copy_outlives_its_original(self):
        self.clip("1796000000000")
        self.mirror.tick()
        self.controllers.own["edge-a"].keep(CAMERA, "1796000000000", True)
        self.mirror.tick()
        self.assertTrue(self.controllers.copies["edge-b"].recordings(CAMERA)[0]["keep"])
        self.controllers.own["edge-a"].delete_recording(CAMERA, "1796000000000")  # its controller dropped it
        self.mirror.tick()
        self.assertEqual(len(self.controllers.copies["edge-b"].recordings(CAMERA)), 1)
        listed = merge(self.controllers.own["edge-a"].recordings(CAMERA), self.mirror.copies("edge-a", CAMERA))
        self.assertEqual(listed[0]["copy"], "Attic")
        self.assertEqual(listed[0]["copy_target"], "edge-b")
        self.mirror.delete_copies("edge-a", CAMERA, "1796000000000")
        self.assertEqual(self.controllers.copies["edge-b"].recordings(CAMERA), [])

    def test_the_list_marks_what_is_copied(self):
        self.clip("1796000000000")
        self.clip("1796000300000")
        self.mirror.tick()
        listed = merge(self.controllers.own["edge-a"].recordings(CAMERA), self.mirror.copies("edge-a", CAMERA))
        self.assertEqual([item["id"] for item in listed], ["1796000300000", "1796000000000"], "newest first")
        self.assertTrue(all(item["mirrored"] == "Attic" and "copy" not in item for item in listed))

    def test_a_copy_from_the_network_is_checked(self):
        store = self.controllers.copies["edge-b"]
        for entry in ({"id": "../x", "seconds": 1, "kind": "event"}, {"id": "1", "seconds": 1, "kind": "other"},
                      {"id": "1", "seconds": 1, "kind": "event", "event": "a/b"}, {"id": "1", "seconds": "1", "kind": "event"},
                      None):
            self.assertIsNone(clean_entry(entry), entry)
            with self.assertRaises(DriverError):
                store.store(CAMERA, entry, b"data")
        with self.assertRaises(DriverError):
            store.store(CAMERA, {"id": "1", "seconds": 1, "kind": "event"}, b"")


def DeviceError_():
    from controller.real_devices import DeviceError
    return DeviceError


class ControllerOpsTest(unittest.TestCase):
    """The controller's side (RealDevices.camera "mirror_*"): copies of a camera that is not its own."""

    def test_store_list_get_keep_delete(self):
        from controller.real_devices import RealDevices
        folder = tempfile.mkdtemp()
        real = RealDevices(os.path.join(folder, "devices.sqlite3"), None, log=lambda *args: None, discovery=False)
        entry = {"id": "1796000000000", "seconds": 10, "kind": "event", "event": "doorbell"}
        data = base64.b64encode(b"clip").decode("ascii")
        self.assertEqual(real.camera({"device_id": CAMERA, "what": "mirror_store", "entry": entry, "data": data}), {})
        self.assertTrue(os.path.isdir(os.path.join(folder, "camera-mirror")), "kept apart from its own recordings")
        listed = real.camera({"device_id": CAMERA, "what": "mirror_list"})["recordings"]
        self.assertEqual([(item["id"], item["event"]) for item in listed], [("1796000000000", "doorbell")])
        got = real.camera({"device_id": CAMERA, "what": "mirror_get", "picture": "1796000000000"})
        self.assertEqual(base64.b64decode(got["data"]), b"clip")
        got = real.camera({"device_id": CAMERA, "what": "mirror_get", "picture": "1796000000000", "offset": 1, "length": 2})
        self.assertEqual((base64.b64decode(got["data"]), got["size"]), (b"li", 4), "a piece of it, as a recording")
        real.camera({"device_id": CAMERA, "what": "mirror_keep", "picture": "1796000000000", "keep": True})
        self.assertTrue(real.camera({"device_id": CAMERA, "what": "mirror_list"})["recordings"][0]["keep"])
        real.camera({"device_id": CAMERA, "what": "mirror_delete", "picture": "1796000000000"})
        self.assertEqual(real.camera({"device_id": CAMERA, "what": "mirror_list"})["recordings"], [])
        # A copy in pieces: kept once the last one is in; one out of order is refused.
        second = dict(entry, id="1796000000009")
        for offset, piece in ((0, b"lo"), (2, b"ng")):
            whole = real.camera({"device_id": CAMERA, "what": "mirror_part", "entry": second, "offset": offset, "size": 4,
                                 "data": base64.b64encode(piece).decode("ascii")})["whole"]
        self.assertTrue(whole)
        got = real.camera({"device_id": CAMERA, "what": "mirror_get", "picture": "1796000000009"})
        self.assertEqual(base64.b64decode(got["data"]), b"long")
        with self.assertRaises(DeviceError_()):
            real.camera({"device_id": CAMERA, "what": "mirror_part", "entry": dict(entry, id="1796000000010"), "offset": 2,
                         "size": 4, "data": base64.b64encode(b"ng").decode("ascii")})
        from controller.real_devices import DeviceError
        with self.assertRaises(DeviceError):
            real.camera({"device_id": CAMERA, "what": "mirror_store", "entry": dict(entry, kind="x"), "data": data})


if __name__ == "__main__":
    unittest.main()
