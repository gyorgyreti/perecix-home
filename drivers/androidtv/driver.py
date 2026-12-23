"""Android TV / Google TV: the capability layer (one channel with one `media`: power, volume, app in front,
remote keys and app shortcuts).

Power is a toggle key on the TV, so "on": True is only sent when the TV is off (and woken through Cast when the
remote link is down); the volume is set through Cast, the keys and apps through the remote link.
"""

import os
import threading

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.androidtv import diagnostics, protocol

# Playback actions -> the remote's media keys (key names, or Android key codes: 87 next, 88 previous).
MEDIA_KEYS = {"play": "play", "pause": "pause", "stop": "stop", "next": 87, "previous": 88}
# What the TV tells of itself (ATV-17): diagnostic texts beside its media capability.
INFO = (("manufacturer", "Manufacturer"), ("model", "Model"), ("sw_version", "Remote service version"))
# A key pressed again and again (ATV-18, HA's num_repeats / delay_secs): at most this long in all, in its own thread.
REPEAT_SECONDS = 60


class AndroidTvDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, pairing_factory=None, catalog=None, log=print):
        """connection_factory(record) -> a connection like TvConnection; pairing_factory(ip, credentials) -> like
        Pairing. By default the network ones."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._pairing_factory = pairing_factory
        self._log = log
        self._links = {}
        self._state = {}     # device id -> the last state the TV told ({"on", "volume", "muted", "app_package", "device_info"})
        self._repeats = {}   # device id -> the key presses running now (a new one stops the last)
        self._pairings = {}  # address -> a pairing waiting for its code
        self._lock = threading.Lock()

    # ---- the link -------------------------------------------------------------------------------------------

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                if self._factory:
                    link = self._factory(device)
                else:
                    from drivers.androidtv.connection import TvConnection
                    link = TvConnection(device, log=self._log)
                link.on_change(lambda state, device_id=device["id"]: self._state.__setitem__(device_id, dict(state)))
                self._links[device["id"]] = link
                link.connect()
            return link

    def remember(self, device_id, device):
        """What the controller already knows of the TV (on, volume, muted), told by its own remote link."""
        before = self._state.get(device_id) or {}
        self._state[device_id] = {"on": device.get("on"), "volume": device.get("volume"), "muted": device.get("muted"),
                                  "app_package": before.get("app_package"), "device_info": before.get("device_info")}

    def told(self, device, remote_state, online):
        """What the TV's own remote link told just now ({"on", "volume", "muted", "app_package"}) -> its channel
        model, made from that alone (no link touched: this runs on the link's own thread, maybe mid-command)."""
        told = self._state[device["id"]] = {key: remote_state.get(key)
                                            for key in ("on", "volume", "muted", "app_package", "device_info")}
        return self._model(device, told, online)

    # ---- state ----------------------------------------------------------------------------------------------

    def _media(self):
        layout = self.models["templates"][self.models["models"][0]["uses"]]
        return [capability_from(spec, "models.json") for spec in layout[0]["capabilities"]][0]

    def read_state(self, device):
        link = self.setup(device)
        told = self._state.get(device["id"]) or {}
        if told.get("on") is None:
            standby = link.standby()  # not told yet: Cast knows whether it is in standby
            if standby is not None:
                told = dict(told, on=not standby)
        return self._model(device, told, link.available,
                           "not_paired" if getattr(link, "error", None) == "not_paired" else None)

    def _model(self, device, told, online, problem=None):
        """The TV's one channel: its media capability, and what it told of itself (its maker, model, the remote
        service's version) as diagnostic texts."""
        package = told.get("app_package")
        item = self._media()
        item.state = {"on": told.get("on"), "volume": told.get("volume"), "muted": told.get("muted"),
                      "app": protocol.APP_NAMES.get(package, package) if package else None, "source": None}
        items = [item]
        info = told.get("device_info") or {}
        for instance, (key, label) in enumerate(INFO, 1):
            if info.get(key):
                text = capability_from({"type": "text", "instance": instance, "category": "diagnostic", "label": label,
                                        "access": ["read"]}, "androidtv")
                text.state = {"value": info[key]}
                items.append(text)
        name = " ".join(part for part in (info.get("manufacturer"), info.get("model")) if part)
        return DeviceModel(device["id"], self.id, [Channel(1, items, name=device.get("name"))],
                           model=name or self.models["models"][0]["name"], online=online, problem=problem)

    # ---- commands -------------------------------------------------------------------------------------------

    def execute(self, device, address, command):
        if address.channel != 1 or address.capability != "media":
            raise DriverError("unsupported", "a TV has one media capability")
        item = self._media()
        link = self.setup(device)
        if "action" in command:
            args = self.catalog.check_action(item, command["action"], command.get("args") or {})
            if command["action"] == "key":
                link.key(protocol.KEYCODES[args["key"]])
            elif command["action"] == "press":  # any Android key, tapped or held (a long press: down, then up)
                code = protocol.key_code(args["key"])
                if code is None:
                    raise DriverError("invalid_value", "unknown key %r" % args["key"])
                link.key(code, protocol.DIRECTIONS[args["direction"]])
            elif command["action"] == "repeat":  # a key pressed again and again (the volume ten steps up)
                self._repeat(device["id"], link, args)
            elif command["action"] == "text":
                link.text(args["text"])
            elif command["action"] == "open":  # an app by its package name, or a link into an app
                if not args["app"].strip() or len(args["app"]) > 500:
                    raise DriverError("invalid_value", "an app's package name or a link")
                link.launch(args["app"])
            elif command["action"] == "channel":
                link.channel(int(args["number"]))
            elif command["action"] == "launch":
                link.open_link(protocol.APPS[args["app"]])
            elif command["action"] in MEDIA_KEYS:  # playback by the remote's media keys
                link.key(protocol.KEYCODES[MEDIA_KEYS[command["action"]]] if MEDIA_KEYS[command["action"]] in protocol.KEYCODES
                         else MEDIA_KEYS[command["action"]])
            else:
                raise DriverError("unsupported", "a TV's remote cannot %s" % command["action"])
            return {}
        values = self.catalog.check_set(item, command.get("set"))
        if "on" in values:
            current = self.read_state(device).channels[0].capabilities[0].state["on"]
            if values["on"] != current:  # a toggle key: only when it changes anything
                if link.available:
                    link.key(protocol.KEYCODES["power"])
                elif not values["on"] or not link.wake():
                    raise DriverError("unreachable", "the TV cannot be reached to switch it")
        if "muted" in values:
            current = self.read_state(device).channels[0].capabilities[0].state.get("muted")
            if current is not None and values["muted"] != current:  # a toggle key, like the power
                link.key(protocol.KEYCODES["mute"])
        if "volume" in values and not link.set_volume(values["volume"]):
            raise DriverError("unreachable", "Cast did not take the volume")
        return dict(values)

    def _repeat(self, device_id, link, args):
        """The first press at once (its error is the command's); the others in a thread, `delay` seconds apart. A
        new repeat (or any end) stops the one running."""
        code = protocol.key_code(args["key"])
        if code is None:
            raise DriverError("invalid_value", "unknown key %r" % args["key"])
        if args["times"] != int(args["times"]):
            raise DriverError("invalid_value", "a whole number of presses")
        times, delay = int(args["times"]), float(args["delay"])
        if (times - 1) * delay > REPEAT_SECONDS:
            raise DriverError("invalid_value", "at most %d seconds of presses" % REPEAT_SECONDS)
        stop = threading.Event()
        with self._lock:
            running = self._repeats.get(device_id)
            if running:
                running.set()
            self._repeats[device_id] = stop
        link.key(code)

        def rest():
            try:
                for _ in range(times - 1):
                    if stop.wait(delay) if delay else stop.is_set():
                        return
                    link.key(code)
            except DriverError:
                pass  # the link dropped meanwhile: the rest is not pressed
            finally:
                with self._lock:
                    if self._repeats.get(device_id) is stop:
                        del self._repeats[device_id]
        if times > 1:
            threading.Thread(target=rest, daemon=True, name="androidtv-repeat-%s" % device_id).start()
        else:
            with self._lock:
                self._repeats.pop(device_id, None)

    def live_write(self, device, address, value):
        if address.channel != 1 or address.capability != "media":
            raise DriverError("unsupported", "a TV has one media capability")
        values = self.catalog.check_set(self._media(), value, live=True)
        self.setup(device).set_volume(values["volume"])

    # ---- finding and adding ---------------------------------------------------------------------------------

    def discover(self, match):
        """An mDNS answer ({"mdns": {"address", "ip", "name", "model"}}, as connection.find gives them)."""
        found = match.get("mdns") if isinstance(match, dict) else None
        if isinstance(found, dict) and isinstance(found.get("records"), list):
            tvs = protocol._tvs(found["records"])  # the mDNS answers of one machine, as the discovery service has them
            found = tvs[0] if tvs else None
        if not isinstance(found, dict) or not protocol.valid_address(found.get("address")):
            return None
        return {"driver": self.id, "address": found["address"], "ip": found.get("ip"), "name": found.get("name"),
                "model": found.get("model")}

    def pair_step(self, step, data):
        """confirm_device: the TV shows a code (a new certificate is made); code: the code the user read."""
        if not isinstance(data, dict) or not protocol.valid_address(data.get("address")):
            return PairStep("error", code="invalid_value")
        address = data["address"]
        if step == "confirm_device":
            if not isinstance(data.get("ip"), str):
                return PairStep("error", code="invalid_value")
            cert, key = protocol.new_certificate()
            credentials = {"cert": cert, "key": key}
            pairing = self._new_pairing(data["ip"], credentials)
            previous = self._pairings.pop(address, None)
            if previous:
                previous[0].close()
            try:
                pairing.start()
            except DriverError as error:
                return PairStep("error", code=error.code, data={"reason": getattr(error, "reason", error.code)})
            self._pairings[address] = (pairing, credentials, data["ip"])
            return PairStep("next", step="code", data={"address": address})
        if step == "code":
            started = self._pairings.get(address)
            code = data.get("code")
            if started is None:
                return PairStep("error", code="not_paired")
            if not isinstance(code, str) or len(code) != 6 or any(char not in "0123456789ABCDEFabcdef" for char in code):
                return PairStep("error", code="invalid_value", data={"reason": "bad_code", "retry": True})
            pairing, credentials, ip = started
            try:
                pairing.finish(code.upper())
            except DriverError as error:
                # A typo caught before asking the TV keeps the pairing open (the code can be retyped); a code the
                # TV refused ends it.
                retry = getattr(error, "reason", None) == "bad_code" and getattr(pairing, "sock", None) is not None
                if not retry:
                    self._pairings.pop(address, None)
                    pairing.close()
                return PairStep("error", code=error.code, data={"reason": getattr(error, "reason", error.code),
                                                                "retry": retry})
            del self._pairings[address]
            pairing.close()
            # The certificate stays on the controller; the browser never gets it.
            return PairStep("done", data={"driver": self.id, "address": address, "ip": ip, "key": credentials})
        return PairStep("error", code="unsupported")

    def _new_pairing(self, ip, credentials):
        if self._pairing_factory:
            return self._pairing_factory(ip, credentials)
        from drivers.androidtv.connection import Pairing
        return Pairing(ip, credentials)

    def diagnostics(self, device):
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._state.get(device["id"]))
