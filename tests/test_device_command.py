"""The device command route (server/routes/devices.py device_command): an installer's setting (option "installer",
a grid protection limit) is written by an admin only, even by a user who controls the device; the device's other
settings stay theirs."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.accounts import ApiFailure  # noqa: E402
from server.routes.devices import device_command  # noqa: E402

ADMIN = {"id": "admin", "role": "admin"}
ANNA = {"id": "anna", "role": "user"}
INVERTER = {"id": "inverter", "name": "Inverter", "kind": "switch", "driver": "deye", "online": True, "channels": [
    {"index": 2, "capabilities": [
        {"type": "number", "instance": 20, "options": {"label": "Grid voltage protection high", "min": 230, "max": 300,
                                                       "step": 0.1, "unit": "V", "access": ["read", "write"],
                                                       "installer": True}, "state": {"value": 264.5}},
        {"type": "number", "instance": 9, "options": {"label": "Maximum sell power", "min": 0, "max": 12000, "step": 10,
                                                      "unit": "W", "access": ["read", "write"]}, "state": {"value": 5000}}]}]}


class Accounts:
    def require(self, user, target, device_id, level, channel=None):
        pass  # both control the inverter

    @staticmethod
    def require_admin(user):
        if user["role"] != "admin":
            raise ApiFailure(403, "forbidden", "Admin rights required")


class App:
    def __init__(self):
        self.accounts, self.queued = Accounts(), []

    def controllers_state(self):
        return {"edges": [{"id": "edge", "devices": [INVERTER]}]}

    def queue_device_command(self, target, device_id, operation):
        self.queued.append((device_id, operation))
        return 202, {"queued": True}


class Request:
    def send(self, status, body):
        return status, body


def command(instance, value):
    return {"target": "edge", "device_id": "inverter", "action": "capability",
            "params": {"channel": 2, "capability": "number", "instance": instance, "set": {"value": value}}}


class DeviceCommandTest(unittest.TestCase):
    def test_an_installers_setting_needs_an_admin(self):
        app = App()
        with self.assertRaises(ApiFailure) as refused:
            device_command(Request(), app, ANNA, command(20, 260))
        self.assertEqual(refused.exception.status, 403)
        self.assertEqual(app.queued, [], "nothing goes to the controller")
        self.assertEqual(device_command(Request(), app, ANNA, command(9, 4000))[0], 202, "her other settings stay hers")
        self.assertEqual(device_command(Request(), app, ADMIN, command(20, 260))[0], 202)
        self.assertEqual([instance for _, operation in app.queued for instance in [operation["params"]["instance"]]], [9, 20])


if __name__ == "__main__":
    unittest.main()
