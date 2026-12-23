"""A contributed driver (a drivers/<id>/ folder, e.g. made by the contributor tool) works on a controller without a
line elsewhere: found on the disk, loaded, added by its address, commanded, moved between controllers, simulated
with its own mock; a broken one is left out and the controller goes on."""

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "devtool" / "python"))

import skeleton  # noqa: E402

import drivers  # noqa: E402
from controller import real_adding, real_common, real_devices, simulated_devices
from drivers._core import registry  # noqa: E402

# The contributed connection: devices "on the network" are mocks in this process; 10.0.0.99 does not answer.
CONNECTION = '''from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection
from drivers.dt_contrib.mock import MockDtContrib

NETWORK = {}


class DtContribConnection(MockConnection):
    def __init__(self, address, timeout=4):
        super().__init__(NETWORK.setdefault(address, MockDtContrib()), offline=address == "10.0.0.99")
        self.address = address
'''


def write_driver(root, driver_id, capabilities, connection=None, broken=False):
    manifest = {"id": driver_id, "name": "Contributed %s" % driver_id, "version": 1, "transport": "wifi",
                "iot_class": "local_polling", "platforms": ["darwin", "linux", "win32"], "requirements": [],
                "discovery": [], "pairing": ["confirm_device"], "quality": "draft"}
    models = {"models": [{"match": {"model": driver_id}, "name": "Model %s" % driver_id,
                          "channels": [{"channel": 1, "capabilities": capabilities}]}]}
    for path, text in skeleton.make_folder(manifest, models, "Aljzat").items():
        target = Path(root) / driver_id / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    if connection:
        (Path(root) / driver_id / "connection.py").write_text(connection, encoding="utf-8")
    if broken:
        (Path(root) / driver_id / "driver.py").write_text("def broken(:\n", encoding="utf-8")


def ok(reply):
    assert reply["ok"], reply
    return reply["data"]


class ContributedDriverTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.TemporaryDirectory()
        write_driver(cls.root.name, "dt_contrib", [{"type": "switch", "device_class": "outlet"}, {"type": "power_meter"}], CONNECTION)
        write_driver(cls.root.name, "dt_lamp", [{"type": "light", "color_modes": ["brightness"]}])
        write_driver(cls.root.name, "dt_broken", [{"type": "switch"}], broken=True)
        drivers.__path__.append(cls.root.name)
        cls.found = registry.contributed(cls.root.name)

    @classmethod
    def tearDownClass(cls):
        drivers.__path__.remove(cls.root.name)
        for name in [name for name in sys.modules if name.startswith(("drivers.dt_contrib", "drivers.dt_lamp", "drivers.dt_broken"))]:
            del sys.modules[name]
        cls.root.cleanup()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.logged = []
        # Each part of RealDevices that reads the contributed drivers (controller/real_*.py).
        patches = [mock.patch.object(module, "CONTRIBUTED", dict(self.found)) for module in (real_devices, real_common, real_adding)]
        patches += [mock.patch.dict(real_devices.STANDARD_DRIVERS, self.found),
                    mock.patch.object(simulated_devices, "CONTRIBUTED", dict(self.found)),
                    mock.patch.dict(simulated_devices.KINDS, self.found)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.devices = self.controller("a")

    def tearDown(self):
        for devices in getattr(self, "opened", []):
            for device in devices.snapshot():
                devices.request({"op": "remove", "device_id": device["id"]})
            devices.close()
        self.folder.cleanup()

    def controller(self, name):
        devices = real_devices.RealDevices(Path(self.folder.name) / ("%s.sqlite3" % name), None,
                                           log=self.logged.append, discovery=False)
        self.opened = getattr(self, "opened", []) + [devices]
        return devices

    def state(self, devices, device_id, ready):
        deadline = time.time() + 5
        while time.time() < deadline:
            device = next((item for item in devices.snapshot() if item["id"] == device_id), None)
            if device and ready(device):
                return device
            time.sleep(0.02)
        self.fail("no state for %s" % device_id)

    def command(self, devices, device_id, params):
        devices.execute({"id": "c", "device_id": device_id, "expires_at": time.time() + 10, "action": "capability", "params": params})
        deadline = time.time() + 5
        while time.time() < deadline:
            results = devices.take_results()
            if results:
                return results[0]
            time.sleep(0.02)
        self.fail("no result")

    def test_the_disk_tells_which_drivers_are_contributed_and_their_kind(self):
        self.assertEqual(self.found, {"dt_broken": "switch", "dt_contrib": "switch", "dt_lamp": "lamp"})
        self.assertFalse(set(registry.contributed()) & set(registry.BUILTIN), "a built-in driver is never contributed")

    def test_a_broken_driver_is_left_out_and_the_controller_goes_on(self):
        manual = {item["driver"] for item in ok(self.devices.request({"op": "discover"}))["manual"]}
        self.assertEqual(manual - {"ecowitt", "gree"}, {"dt_contrib", "dt_lamp"}, "the built-in Ecowitt and Gree are added by address too")
        self.assertTrue(any("dt_broken not loaded" in line for line in self.logged))
        refused = self.devices.request({"op": "add", "driver": "dt_broken", "address": "10.0.0.5", "name": "X"})
        self.assertEqual(refused["error"], "driver_unavailable")

    def test_added_by_address_commanded_and_moved(self):
        added = ok(self.devices.request({"op": "add", "driver": "dt_contrib", "address": "10.0.0.5", "name": "Asztali lámpa"}))
        device_id = added["device"]["id"]
        self.assertEqual((added["record"]["kind"], added["record"]["ip"], added["record"]["product"]), ("switch", "10.0.0.5", "Model dt_contrib"))
        device = self.state(self.devices, device_id, lambda item: "channels" in item)
        self.assertTrue(device["channels"][0]["capabilities"][0]["state"]["on"])
        result = self.command(self.devices, device_id, {"channel": 1, "capability": "switch", "set": {"on": False}})
        self.assertTrue(result["ok"], result)
        device = self.state(self.devices, device_id, lambda item: item["channels"][0]["capabilities"][0]["state"]["on"] is False)
        self.assertEqual(device["channels"][0]["capabilities"][1]["state"]["power"], 0.0)
        refused = self.command(self.devices, device_id, {"channel": 1, "capability": "switch", "set": {"on": "yes"}})
        self.assertFalse(refused["ok"])
        # It moves to another controller like any device (the central carries its record).
        record = real_devices.clean_record(ok(self.devices.request({"op": "export_record", "device_id": device_id}))["record"])
        self.assertEqual((record["driver"], record["address"], record["key"]), ("dt_contrib", "10.0.0.5", ""))

    def test_a_wrong_or_silent_address_is_refused_with_a_reason(self):
        for address, code in (("bad address!", "invalid_address"), ("", "invalid_address"), ("10.0.0.99", "unreachable")):
            with self.subTest(address=address):
                reply = self.devices.request({"op": "add", "driver": "dt_contrib", "address": address, "name": "X"})
                self.assertEqual(reply["error"], code)
        first = ok(self.devices.request({"op": "add", "driver": "dt_contrib", "address": "10.0.0.6", "name": "A"}))
        # Asked again (the central gave up waiting the first time): the same device, not a second one.
        again = ok(self.devices.request({"op": "add", "driver": "dt_contrib", "address": "10.0.0.6", "name": "B"}))
        self.assertEqual((again["device"]["id"], again["device"]["name"], again["record"]["id"]),
                         (first["device"]["id"], "A", first["device"]["id"]))

    def test_simulated_with_its_own_mock(self):
        offer = {item["driver"]: item for item in ok(self.devices.request({"op": "discover"}))["simulators"]}
        self.assertEqual(offer["dt_lamp"]["models"], ["Model dt_lamp"])
        self.assertNotIn("dt_broken", offer)
        device_id = ok(self.devices.request({"op": "simulate", "driver": "dt_lamp", "model": "Model dt_lamp", "name": "Próba"}))["device"]["id"]
        self.state(self.devices, device_id, lambda item: "channels" in item)
        result = self.command(self.devices, device_id, {"channel": 1, "capability": "light", "set": {"brightness": 30}})
        self.assertTrue(result["ok"], result)
        device = self.state(self.devices, device_id, lambda item: item["channels"][0]["capabilities"][0]["state"].get("brightness") == 30)
        self.assertEqual(device["kind"], "lamp")
        moved = real_devices.clean_record(ok(self.devices.request({"op": "export_record", "device_id": device_id}))["record"])
        self.assertEqual(moved["driver"], "dt_lamp")


if __name__ == "__main__":
    unittest.main()
