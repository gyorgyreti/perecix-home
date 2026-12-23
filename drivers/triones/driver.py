"""Triones / HappyLighting LED strips: the capability layer (one channel with one `light`, RGB + 20 animations).

RGB mode has no brightness of its own: the brightness is the colour scaled down, so the driver keeps the full
colour and the brightness it last set and sends their product (reading them back from the scaled colour would
round them a little each time).
"""

import fnmatch
import os
import threading

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.triones import diagnostics, protocol

NEW_STATE = {"on": None, "color": "#ffffff", "brightness": 100, "effect": None, "effect_speed": 50, "white": 0,
             "color_mode": "rgb"}


class TrionesDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, catalog=None):
        """connection_factory(address) -> a connection with status() / send(); by default the Bluetooth one."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._runner = None
        self._links = {}
        self._known = {}   # device id -> {"color", "brightness", "effect", "effect_speed", "on"}
        self._raw = {}     # device id -> the last state notification (for diagnostics)
        self._lock = threading.Lock()

    # ---- models -------------------------------------------------------------------------------------------

    def model_for(self, name):
        """The models.json entry whose match fits a controller's advertised name (or None)."""
        for model in self.models["models"]:
            pattern = model["match"].get("local_name")
            if pattern and isinstance(name, str) and fnmatch.fnmatchcase(name, pattern):
                return model
        return None

    def _channels(self, model):
        layout = self.models["templates"][model["uses"]] if "uses" in model else model["channels"]
        return [(item["channel"], [capability_from(spec, "models.json") for spec in item["capabilities"]])
                for item in layout]

    # ---- the link -------------------------------------------------------------------------------------------

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                if self._factory:
                    link = self._factory(device["address"])
                else:
                    from drivers.triones.connection import Runner, TrionesConnection
                    self._runner = self._runner or Runner()
                    link = TrionesConnection(device["address"], self._runner)
                self._links[device["id"]] = link
            return link

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device):
        link = self.setup(device)
        try:
            status = link.status()
        except DriverError:
            status, online = None, False
        else:
            online = True
        known = self._known.setdefault(device["id"], dict(NEW_STATE))
        if status and "mode" not in status:
            known["on"] = status["on"]  # a short answer: on or off only
        elif status:
            self._raw[device["id"]] = status
            reported = protocol.state_from_status(status, self.dream(device))
            known["on"], known["effect"] = reported["on"], reported["effect"]
            if reported["effect"]:
                known["effect_speed"] = reported["effect_speed"]
            elif reported["color_mode"] == "white":
                known.update(color_mode="white", white=reported["white"], brightness=reported["brightness"])
            elif "color" in reported and (known.get("color_mode") == "white" or protocol.with_brightness(
                    protocol.parse_color(known["color"]), known["brightness"]) != status["rgb"]):
                known.update(color=reported["color"], brightness=reported["brightness"], color_mode="rgb", white=0)
        return self._model(device, known, online, assumed=online and status is None)

    def _model(self, device, known, online, assumed=False):
        model = self.model_for(device.get("name")) or self.models["models"][0]
        channels = []
        for index, items in self._channels(model):
            for item in items:
                if item.type == "light":
                    item.assumed = assumed
                    item.state = {"on": known["on"], "color_mode": known.get("color_mode", "rgb"), "color": known["color"],
                                  "brightness": known["brightness"], "effect": known["effect"],
                                  "effect_speed": known["effect_speed"], "white": known.get("white", 0)}
            channels.append(Channel(index, items, name=device.get("name")))
        raw = self._raw.get(device["id"]) or {}
        firmware = "model 0x%02X, version %d" % (raw["model"], raw["version"]) if "model" in raw else None
        return DeviceModel(device["id"], self.id, channels, model=model["name"], firmware=firmware, online=online)

    def knows(self, device_id):
        return device_id in self._known

    def remember(self, device_id, state):
        """What the controller already knows of a strip (its last colour, brightness, animation), so the first
        command after a restart builds on it rather than on defaults."""
        known = self._known.setdefault(device_id, dict(NEW_STATE))
        for key in ("on", "color", "brightness", "effect", "effect_speed", "white", "color_mode"):
            if state.get(key) is not None or key in ("on", "effect"):
                known[key] = state.get(key, known[key])

    # ---- commands -------------------------------------------------------------------------------------------

    def _light(self, device):
        model = self.model_for(device.get("name")) or self.models["models"][0]
        for _, items in self._channels(model):
            for item in items:
                if item.type == "light":
                    return item
        raise DriverError("unsupported", "no light in the model")

    def dream(self, device):
        """A Dream-family controller: its own numbered effects (by its name, or the model it reports)."""
        raw = self._raw.get(device["id"]) or {}
        return protocol.is_dream(device.get("name") or device.get("product"), raw.get("model"))

    def _plan(self, device, values):
        """Checked values -> (what to send, the state after it). White: the white LEDs alone (brightness is their
        level then); a colour: the white LEDs off first (the colour command leaves them)."""
        known = dict(self._known.get(device["id"]) or dict(NEW_STATE))
        send = {}
        white_mode = known.get("color_mode") == "white"
        if "white" in values:
            level = values["white"]
            if level:
                known.update(color_mode="white", white=level, brightness=level, effect=None)
                send["white"] = round(level * 255 / 100)
                if "on" not in values and known["on"] is not True:
                    send["on"], known["on"] = True, True
                return send, known
            known.update(color_mode="rgb", white=0)
            send["white"] = 0
            values = dict(values, color=values.get("color", known["color"]))
        if white_mode and "brightness" in values and "color" not in values and "effect" not in values:
            known.update(white=values["brightness"], brightness=values["brightness"])
            send["white"] = round(values["brightness"] * 255 / 100)
            if "on" in values:
                send["on"] = known["on"] = values["on"]
            return send, known
        if "color" in values:
            if white_mode:
                send["white"] = 0
            known.update(color=values["color"], effect=None, color_mode="rgb", white=0)
        if "brightness" in values:
            known["brightness"] = values["brightness"]
        if "effect_speed" in values:
            known["effect_speed"] = values["effect_speed"]
        if "effect" in values:
            known["effect"] = values["effect"]
        if "effect" in values and values["effect"] or "effect_speed" in values and "effect" not in values:
            if not known["effect"]:
                raise DriverError("unsupported", "no animation is running to change its speed")
            if known["effect"].startswith("effect_"):  # a Dream effect: its number, speed and brightness
                send["dream"] = (int(known["effect"][7:]), known["effect_speed"], known["brightness"] or 100)
            else:
                send.update(effect=known["effect"], speed=known["effect_speed"])
            known.update(color_mode="rgb", white=0)
        elif {"color", "brightness"} & set(values) or "effect" in values:
            send["rgb"] = protocol.with_brightness(protocol.parse_color(known["color"]), known["brightness"])
            known["effect"] = None  # a steady colour ends the animation
        if "on" in values:
            send["on"] = values["on"]
            known["on"] = values["on"]
        return send, known

    def execute(self, device, address, command):
        item = self._light(device)
        if address.channel != 1 or address.capability != "light" or "set" not in command:
            raise DriverError("unsupported", "a Triones strip has one light")
        values = self.catalog.check_set(item, command["set"])
        send, known = self._plan(device, values)
        self.setup(device).send(**send, priority=True)
        self._known[device["id"]] = known
        return self._model(device, known, True).channels[0].capabilities[0].state

    def live_write(self, device, address, value):
        item = self._light(device)
        if address.channel != 1 or address.capability != "light":
            raise DriverError("unsupported", "a Triones strip has one light")
        send, known = self._plan(device, self.catalog.check_set(item, value, live=True))
        self.setup(device).send(**send, timeout=10, priority=True)
        self._known[device["id"]] = known

    def prepare(self, device):
        """Opens the pooled Bluetooth link (it closes by itself when idle): nothing is sent to the strip."""
        self.setup(device).send(timeout=10, priority=False)

    # ---- finding and adding ---------------------------------------------------------------------------------

    def discover(self, match):
        found = match.get("ble") if isinstance(match, dict) else None
        if not isinstance(found, dict) or not protocol.looks_like_triones(found.get("local_name")):
            return None
        model = self.model_for(found["local_name"])
        return {"driver": self.id, "address": found.get("address"), "name": found["local_name"],
                "model": model["name"] if model else None, "rssi": found.get("rssi")}

    def pair_step(self, step, data):
        if step != "confirm_device":
            return PairStep("error", code="unsupported")
        if not isinstance(data, dict) or not isinstance(data.get("address"), str) \
                or not protocol.looks_like_triones(data.get("name")):
            return PairStep("error", code="invalid_value")
        return PairStep("done", data={"driver": self.id, "address": data["address"], "name": data["name"]})

    def diagnostics(self, device):
        return diagnostics.collect(self.id, (self.model_for(device.get("name")) or {}).get("name"), device,
                                   self._links.get(device["id"]), self._raw.get(device["id"]),
                                   self._known.get(device["id"]))
