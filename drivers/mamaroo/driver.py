"""4moms mamaRoo: the capability layer. A swing is one channel with one `swing` capability: on/off, the motion
(start and stop), the pattern, the speed, the sound, the track, the volume, a stop timer and the built-in auto-off.

The swing reports its state by itself (about once a second): the link keeps the newest report, the driver turns it
into the capability's state and tells the controller at once when something changed (`on_update`). A command is
checked against the swing's next report: a value it ignored (it gives no error) is reported as not taken.

What it never decides: whether an automation may start the swing. That is the central's safety rule (automations
may change a moving swing but never switch it on or start its motion), checked where automations are saved and run.
"""

import os
import threading

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.mamaroo import diagnostics, protocol


class MamarooDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, runner=None, catalog=None):
        """connection_factory(address) -> a link with status() / send(commands), like MamarooConnection; or a
        shared Bluetooth `runner` for the real links (the controller's)."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory, self._runner = connection_factory, runner
        self._links = {}
        self._known = {}  # device id -> what the swing does not show by itself (speed, track while silent, timer)
        self._raw = {}
        self._lock = threading.Lock()
        self.on_update = None  # set by the controller: on_update(device_id) when the swing reported a change

    def _item(self):
        return capability_from(self.models["models"][0]["channels"][0]["capabilities"][0], "models.json")

    # ---- the link -------------------------------------------------------------------------------------------

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                if self._factory:
                    link = self._factory(device["address"])
                else:
                    from drivers.mamaroo.connection import MamarooConnection
                    link = MamarooConnection(device["address"], self._runner)
                link.on_change(lambda fields, device_id=device["id"]: self._changed(device_id, fields))
                self._links[device["id"]] = link
            return link

    def _changed(self, device_id, fields):
        self._remember(device_id, fields)
        if self.on_update:
            self.on_update(device_id)

    def _remember(self, device_id, fields):
        known = self._known.setdefault(device_id, {})
        self._raw[device_id] = fields
        state = protocol.state_from(fields, known)
        for key in ("pattern", "speed", "volume"):
            known[key] = state[key]
        if state["track"]:
            known["track"] = state["track"]
        if not fields["motion"]:
            known["timer"] = 0  # a timer lasts one run: the next start begins with the factory 4 hours
        return state

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device):
        item = self._item()
        model = self.models["models"][0]["name"]
        try:
            fields = self.setup(device).status()
        except DriverError as error:
            item.state = {name: None for name in self.catalog.spec("swing")["properties"]}
            return DeviceModel(device["id"], self.id, [Channel(1, [item], name=device.get("name"))], model=model,
                               online=False, problem=error.code)
        item.state = self._remember(device["id"], fields)
        return DeviceModel(device["id"], self.id, [Channel(1, [item], name=device.get("name"))], model=model, online=True)

    # ---- commands -------------------------------------------------------------------------------------------

    def execute(self, device, address, command):
        if address.channel != 1 or address.capability != "swing":
            raise DriverError("unsupported", "a mamaRoo has one swing channel")
        if "action" in command:
            raise DriverError("unsupported", "a mamaRoo has no actions")
        values = self.catalog.check_set(self._item(), command.get("set"))
        link = self.setup(device)
        now = protocol.state_from(link.status(), self._known.get(device["id"], {}))
        plan = protocol.commands_for(values, now)
        if not plan:
            return now
        fields = link.send(plan)
        if fields is None:
            raise DriverError("timeout", "the swing did not report after the command")
        state = self._remember(device["id"], fields)
        if "timer" in values:
            self._known[device["id"]]["timer"] = state["timer"] = values["timer"] if fields["motion"] else 0
        for field, value in plan:
            check = protocol.expected(field, value)
            if check is None:
                continue
            key, wanted = check
            # Stopping takes a few seconds (it slows down first): "stopping" counts as taken.
            if key == "motion" and wanted is False and fields["stopping"]:
                continue
            if fields[key] != wanted:
                raise DriverError("invalid_value", "the swing did not take %s=%s" % (key, value))
        if "speed" in values and fields["motion"] and not fields["stopping"] and fields["speed"] != values["speed"]:
            raise DriverError("invalid_value", "the swing did not take speed=%s" % values["speed"])
        if values.get("timer") and fields["motion"] and fields["auto_off_seconds"] > values["timer"] * 60 + 5:
            # The swing shows its timer in the auto-off countdown: a countdown longer than the timer: not taken.
            self._known[device["id"]]["timer"] = 0
            raise DriverError("invalid_value", "the swing did not take timer=%s" % values["timer"])
        if values.get("track") and fields["sound"] and protocol.TRACKS[fields["track"] - 1:fields["track"]] != [values["track"]]:
            raise DriverError("invalid_value", "the swing did not take track=%s" % values["track"])
        return state

    # ---- finding and adding ---------------------------------------------------------------------------------

    def discover(self, match):
        found = match.get("ble") if isinstance(match, dict) else None
        if not isinstance(found, dict) or not protocol.looks_like_mamaroo(found.get("local_name")):
            return None
        return {"driver": self.id, "address": found.get("address"), "ip": "bluetooth", "name": None,
                "model": self.models["models"][0]["name"], "product": "4moms mamaRoo", "rssi": found.get("rssi")}

    def pair_step(self, step, data):
        """confirm_device: the swing found in range (the mamaRoo 4 needs no pairing, no button, no key)."""
        if step != "confirm_device":
            return PairStep("error", code="unsupported")
        if not isinstance(data, dict) or not isinstance(data.get("address"), str) or not 6 <= len(data["address"]) <= 64:
            return PairStep("error", code="invalid_value")
        return PairStep("done", data={"driver": self.id, "address": data["address"], "model": "4moms mamaRoo"})

    def diagnostics(self, device):
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._raw.get(device["id"]),
                                   self._known.get(device["id"]))
