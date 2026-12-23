"""iTag key finders: the capability layer. A tag has three channels (so its tile shows each):

    1  binary            in range (the controller's link to it is up)
       enum (config)     what it does when it walks out of range: off, mild or loud beep
       sensor:battery    battery level (on tags that tell it)
       sensor:signal     the signal strength when it was last found (dBm)
       number (config)   how long a lost link still counts as in range (HA's consider_home, 180 s by default)
    2  binary            beeping: switched on, the tag beeps ("find my keys"); stopped after protocol.BEEP_SECONDS
    3  event             its button (press, double press), counted

A tag out of range is a state, not an error: the device stays online with "in range" off, so an automation can
react to it (keys left behind). Only a machine without Bluetooth reports it offline.
"""

import os
import threading
import time

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.itag import diagnostics, protocol

# A lost link counts as "in range" this long (seconds; ITAG-08, HA's bluetooth_le_tracker consider_home): a short
# dropout (a pocket, a wall) is not a leaving. Kept by the controller for the tag ("remember"), 0 to 600.
AWAY_AFTER, AWAY_KEY = 180, "away_after"


class ItagDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, runner=None, catalog=None, now=time.time, clock=time.monotonic, log=None):
        """connection_factory(address) -> a link with status() / beep(level) / set_link_loss(level), like
        ItagConnection; or a shared Bluetooth `runner` for the real links (the controller's)."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory, self._runner = connection_factory, runner
        self.now, self.clock = now, clock
        self.log = log or (lambda text: None)
        self._links = {}
        self._presses = {}   # device id -> protocol.Presses
        self._events = {}    # device id -> {"event", "count", "at"}
        self._beeping = {}   # device id -> (when the beep stops, the threading.Timer stopping it or None)
        self._fields = {}    # device id -> the link's last status
        self._lost = {}      # device id -> (when its link was lost, the timer telling the end of the wait or None)
        self._seen = set()   # device ids whose link has been up since the start (only a lost link waits)
        self._away_after = {}  # device id -> its wait just set (before its record brings it back)
        self._lock = threading.Lock()
        self.on_update = None  # set by the controller: on_update(device_id) when the tag told something

    # ---- the link -------------------------------------------------------------------------------------------

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                if self._factory:
                    link = self._factory(device["address"])
                else:
                    from drivers.itag.connection import ItagConnection
                    link = ItagConnection(device["address"], self._runner, log=self.log)
                link.on_change(lambda fields, device_id=device["id"]: self._heard(device_id, fields))
                self._links[device["id"]] = link
            return link

    def _heard(self, device_id, fields):
        """The link told something: a press of its button (counted as an event), or that it came or went."""
        if not isinstance(fields, dict):
            return
        if "press" in fields:
            with self._lock:
                event = self._presses.setdefault(device_id, protocol.Presses()).press(self.clock())
                known = self._events.setdefault(device_id, {"event": None, "count": 0, "at": None})
                known.update(event=event, count=known["count"] + 1, at=round(self.now(), 3))
        if self.on_update:
            self.on_update(device_id)

    # ---- state ----------------------------------------------------------------------------------------------

    def _layout(self):
        """[(channel number, its label, [CapabilityInstance])] from models.json."""
        return [(channel["channel"], channel.get("label"), [capability_from(item, "models.json") for item in channel["capabilities"]])
                for channel in self.models["models"][0]["channels"]]

    def _channels(self, layout, device):
        return [Channel(number, items, name=label) for number, label, items in layout]

    def read_state(self, device):
        model = self.models["models"][0]["name"]
        layout = self._layout()
        try:
            fields = self.setup(device).status()
        except DriverError as error:
            if error.code == "unsupported":  # no Bluetooth here: nothing can be known
                for _, _, items in layout:
                    for item in items:
                        item.state = {name: None for name in self.catalog.spec(item.type.partition(":")[0])["properties"]}
                return DeviceModel(device["id"], self.id, self._channels(layout, device), model=model,
                                   online=False, problem=error.code)
            fields = {"connected": False, "battery": None, "rssi": None, "link_loss": None}
        self._fields[device["id"]] = fields
        connected = bool(fields.get("connected"))
        wait = self._wait(device)
        if not connected:
            self._stop_timer(device["id"])
        else:
            self._beep_due(device["id"])
        in_range = self._in_range(device["id"], connected, wait)
        event = self._events.get(device["id"], {"event": None, "count": 0, "at": None})
        states = {
            (1, "binary"): {"value": in_range},
            (1, "enum"): {"value": fields.get("link_loss") or "off"},
            (1, "number"): {"value": wait},
            (1, "sensor:battery"): {"value": fields.get("battery")},
            (1, "sensor:signal"): {"value": fields.get("rssi")},
            (2, "binary"): {"value": connected and device["id"] in self._beeping},
            (3, "event"): {"event": event["event"], "count": event["count"], "at": event["at"]},
        }
        for number, _, items in layout:
            for item in items:
                item.state = states[(number, item.type)]
            # A tag without the Link Loss service (seen once it was connected): no such setting.
            if fields.get("link_loss") is None and fields.get("connected") is not None and getattr(self._links.get(device["id"]), "has_link_loss", True) is False:
                items[:] = [item for item in items if item.type != "enum"]
        return DeviceModel(device["id"], self.id, self._channels(layout, device), model=model, online=True)

    # ---- commands -------------------------------------------------------------------------------------------

    def execute(self, device, address, command):
        if "action" in command:
            raise DriverError("unsupported", "a tag has no actions")
        item = next((item for number, _, items in self._layout() for item in items
                     if (number, item.type, item.instance) == (address.channel, address.capability, address.instance)), None)
        if item is None:
            raise DriverError("unsupported", "a tag has no %s on channel %d" % (address.capability, address.channel))
        values = self.catalog.check_set(item, command.get("set"))
        if item.type == "number":  # the wait: the controller keeps it for the tag (nothing goes to the tag)
            if values["value"] != int(values["value"]):
                raise DriverError("invalid_value", "whole seconds")
            self._away_after[device["id"]] = int(values["value"])
            return {"value": int(values["value"]), "remember": {AWAY_KEY: int(values["value"])}}
        link = self.setup(device)
        if (address.channel, item.type) == (2, "binary"):
            self._beep(device["id"], link, values["value"])
        elif item.type == "enum":
            link.set_link_loss(values["value"])
        else:
            raise DriverError("unsupported", "%s cannot be set" % item.type)
        return values

    def _wait(self, device):
        """Its wait before "out of range" (seconds): set just now, else kept in its record, else HA's default."""
        value = self._away_after.get(device["id"], device.get(AWAY_KEY))
        return value if type(value) is int and 0 <= value <= 600 else AWAY_AFTER

    def _in_range(self, device_id, connected, wait):
        """In range while the link is up, and for `wait` seconds after a link that was up is lost; the end of the
        wait is told (on_update) by a timer, or seen when the state is read (no threads: the Dev Tool)."""
        if connected:
            self._seen.add(device_id)
            self._end_wait(device_id)
            return True
        if device_id not in self._seen:
            return False  # never in range since the start: nothing to wait for
        lost = self._lost.get(device_id)
        if lost is None:  # (the link's loss is told at once: on_update reads it then)
            since, timer = self.clock(), None  # taken before the timer starts: its read is never early
            if wait > 0:
                timer = threading.Timer(wait, self._wait_over, args=(device_id,))
                timer.daemon = True
                try:
                    timer.start()
                except RuntimeError:  # "can't start new thread"
                    timer = None
            lost = self._lost[device_id] = (since, timer)
        if self.clock() - lost[0] < wait:
            return True
        self._seen.discard(device_id)  # gone: it waits again only once it was back
        self._end_wait(device_id)
        return False

    def _wait_over(self, device_id):
        if self.on_update and device_id in self._lost:
            self.on_update(device_id)  # read again: now out of range

    def _end_wait(self, device_id):
        lost = self._lost.pop(device_id, None)
        if lost is not None and lost[1] is not None:
            lost[1].cancel()

    def _beep(self, device_id, link, on):
        self._stop_timer(device_id)
        link.beep("high" if on else "off")
        if on:
            # Some tags beep until they are told to stop: stopped here after a while in any case. A timer where
            # threads exist; where they do not (the browser's Python in the Dev Tool), the deadline alone, checked
            # whenever the state is read.
            timer = threading.Timer(protocol.BEEP_SECONDS, self._beep_over, args=(device_id, link))
            timer.daemon = True
            try:
                timer.start()
            except RuntimeError:  # "can't start new thread"
                timer = None
            self._beeping[device_id] = (self.clock() + protocol.BEEP_SECONDS, timer)

    def _beep_over(self, device_id, link):
        if self._beeping.pop(device_id, None) is None:
            return
        try:
            link.beep("off")
        except DriverError:
            pass  # out of range meanwhile: it stopped with the link
        if self.on_update:
            self.on_update(device_id)

    def _beep_due(self, device_id):
        """A beep past its deadline (no timer ran it out): stopped now."""
        beeping = self._beeping.get(device_id)
        if beeping is not None and self.clock() >= beeping[0] and device_id in self._links:
            self._beep_over(device_id, self._links[device_id])

    def _stop_timer(self, device_id):
        beeping = self._beeping.pop(device_id, None)
        if beeping is not None and beeping[1] is not None:
            beeping[1].cancel()

    # ---- finding and adding ---------------------------------------------------------------------------------

    def discover(self, match):
        found = match.get("ble") if isinstance(match, dict) else None
        if not isinstance(found, dict) or not protocol.looks_like_tag(found.get("local_name")):
            return None
        return {"driver": self.id, "address": found.get("address"), "ip": "bluetooth", "name": None,
                "model": self.models["models"][0]["name"], "product": self.models["models"][0]["name"],
                "rssi": found.get("rssi")}

    def pair_step(self, step, data):
        """confirm_device: the tag found in range (no pairing, no button, no key)."""
        if step != "confirm_device":
            return PairStep("error", code="unsupported")
        if not isinstance(data, dict) or not isinstance(data.get("address"), str) or not 6 <= len(data["address"]) <= 64:
            return PairStep("error", code="invalid_value")
        return PairStep("done", data={"driver": self.id, "address": data["address"], "model": self.models["models"][0]["name"]})

    def diagnostics(self, device):
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._fields.get(device["id"]),
                                   self._events.get(device["id"]))
