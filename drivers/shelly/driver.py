"""Shelly Gen2/Gen3/Gen4: the capability layer. The channels come from the device's own components (see
protocol.channels_from): every relay, cover, dimmer and colour light is a channel with its meter and diagnostics,
then the energy meters (an EM by phase), the inputs, the sensors, and the device's own channel (signal, uptime,
firmware, reboot). models.json gives the product names and the known faults; any Gen2+ device works without one.

A password-protected device: its password is the record's `key` (asked for when it is added), every call is signed.
The real link also listens to the device (WebSocket push): a change is read at once (`on_update`), a button's press
becomes its channel's event (the last one, how many so far, when) – automations start from it.

Gen1 devices (the record's "gen": 1, or a Gen1 type such as SHSW-25 as its app) are read over HTTP GET; their CoIoT
multicast tells when one changed. A battery (sleeping) device answers only while awake: it is shown by what it told
last (its WebSocket to the controller when it wakes up, or its last read) while that is recent. A Range Extender's
clients are found through it and reached at its ip:port.
"""

import fnmatch
import os
import re
import threading
import time

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.shelly import diagnostics, protocol

CONFIG_SECONDS = 600  # the names and input types are read again this often (or when the components change)
SLEEP_TRUST = 3      # a sleeping device's last report counts this many wake-up periods long
GEN1_APP = re.compile(r"SH[A-Z0-9]{2}")  # Gen1 type codes (SHSW-25, SHRGBW2…); Gen2+ apps are named (Plus2PM, Pro3EM…)


class ShellyDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, catalog=None):
        """connection_factory(ip) -> a connection with rpc() / device_info() / status() / config()."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._links = {}
        self._raw = {}
        self._config = {}   # device id -> (read at, components, Shelly.GetConfig)
        self._events = {}   # device id -> {"input:2": {"event", "count", "at"}}
        self._heard_at = {}  # device id -> when it last told or answered (a sleeping device is shown by that)
        self._woke = {}      # device id -> when it last woke up (it may be read for a few seconds then)
        self._addresses = {}  # its own id (record address) -> device id, for the listeners
        self._lock = threading.Lock()
        self.on_update = None  # set by the controller: on_update(device_id) when the device pushed a change
        self.outbound_port = None  # the controller's port for the battery devices' WebSocket (start_listeners)
        self._listeners = []

    def model_for(self, app):
        """The models.json entry of an app (its product name and faults); the last one ("*") fits any Gen2+."""
        for model in self.models["models"]:
            if isinstance(app, str) and fnmatch.fnmatchcase(app, model["match"].get("app", "")):
                return model
        return self.models["models"][-1] if self.models["models"][-1]["match"].get("app") == "*" else None

    def _link(self, ip, password=None):
        if self._factory:
            link = self._factory(ip)
        else:
            from drivers.shelly.connection import ShellyConnection
            link = ShellyConnection(ip)
        link.password = password or None
        return link

    @staticmethod
    def gen(device):
        """1 for a Gen1 device, else 2 (Gen2, Gen3, Gen4 speak the same)."""
        app = device.get("app")
        return 1 if device.get("gen") == 1 or (isinstance(app, str) and GEN1_APP.match(app)) else 2

    def sleep_period(self, device):
        """A battery device's wake-up period in seconds (stored at pairing, or told by its last status), else 0."""
        if type(device.get("sleep_period")) is int and device["sleep_period"] > 0:
            return device["sleep_period"]
        raw = self._raw.get(device["id"]) or {}
        mode = (self._config.get(device["id"]) or (0, (), {}))[2].get("sleep_mode")
        if isinstance(mode, dict) and type(mode.get("period")) is int:
            return mode["period"] * (3600 if mode.get("unit") == "h" else 60)
        return protocol.wakeup_period(raw)

    def setup(self, device):
        if device.get("address"):
            self._addresses[device["address"]] = device["id"]
        with self._lock:
            link = self._links.get(device["id"])
            if link is None or getattr(link, "ip", device["ip"]) != device["ip"] \
                    or (getattr(link, "password", None) or None) != (device.get("key") or None):
                if link is not None:
                    link.close()
                link = self._links[device["id"]] = self._link(device["ip"], device.get("key"))
                link.on_change(lambda message, device_id=device["id"]: self._heard(device_id, message))
                if hasattr(link, "start_push") and self.gen(device) == 2 and not self.sleep_period(device):
                    link.start_push("georgehome-%s" % device["id"])
            return link

    def _heard(self, device_id, message):
        """The device pushed something: a button's events are counted on its channel; a sleeping device's full
        status is kept (it is shown by it); then it is read again."""
        if message.get("coiot"):
            self._woke[device_id] = time.time()  # a Gen1 device told something: it is awake to be read now
        if isinstance(message.get("full_status"), dict):
            self._raw[device_id] = message["full_status"]
            self._heard_at[device_id] = self._woke[device_id] = time.time()
        elif isinstance(message.get("status"), dict) and device_id in self._raw and self._heard_at.get(device_id):
            self._raw[device_id] = protocol.merge_status(self._raw[device_id], message["status"])
            self._heard_at[device_id] = time.time()
        for component, event, ts, *timings in message.get("events") or []:
            known = self._events.setdefault(device_id, {}).setdefault(component, {"event": None, "count": 0, "at": None})
            known.update(event=event, count=known["count"] + 1, at=ts)
            if timings:
                known["timings"] = timings[0]  # a raw IR code heard: it can be sent again
        if self.on_update:
            self.on_update(device_id)

    def _read(self, device, link):
        """Its status now: Shelly.GetStatus, or a Gen1 device's /status (its new input presses counted)."""
        if self.gen(device) == 1:
            status = link.get("/status")
            if protocol.gen1_events(self._events.setdefault(device["id"], {}), status if isinstance(status, dict) else {}):
                pass  # the presses are on the inputs' event capabilities now
            return status if isinstance(status, dict) else {}
        return link.status()

    def _device_config(self, device, link, status):
        """The names and input types (Shelly.GetConfig, a Gen1 device's /settings), kept a while; read again when
        the components change."""
        keys = tuple(sorted(key for key in status if ":" in key))
        cached = self._config.get(device["id"])
        if cached and cached[1] == keys and time.time() - cached[0] < CONFIG_SECONDS:
            return cached[2]
        try:
            config = link.get("/settings") if self.gen(device) == 1 else link.config()
        except DriverError:
            return cached[2] if cached else {}
        config = config if isinstance(config, dict) else {}
        if any(key.startswith("ledstrip:") for key in keys):
            known = (cached[2] if cached else {}).get(protocol.LED_LISTS)
            config[protocol.LED_LISTS] = known or self._led_lists(link)
        self._config[device["id"]] = (time.time(), keys, config)
        return self._config[device["id"]][2]

    @staticmethod
    def _led_lists(link):
        """A LED strip's own effects (each with what it takes) and palettes, page by page; {} when it tells none
        (the strip is still switched, coloured and dimmed then)."""
        effects = []
        try:
            for _ in range(20):
                page = link.rpc("LedStrip.ListAllEffects", {"offset": len(effects)})
                effects += page.get("effects") or []
                if not page.get("effects") or len(effects) >= (page.get("total") or 0):
                    break
            return protocol.led_lists(effects, link.rpc("LedStrip.ListAllPalettes").get("palettes"))
        except DriverError:
            return {}

    # ---- state ----------------------------------------------------------------------------------------------

    def _layout(self, device, status, config):
        """[(index, label, name, [(CapabilityInstance, mapping)])] with the states filled in."""
        names = device.get("channel_names") or {}
        layout = []
        events = self._events.get(device["id"]) or {}
        for index, label, own_name, items in protocol.channels_from(status, config, events):
            built = []
            for spec, state, mapping in items:
                item = capability_from(spec, "shelly")
                item.state = state
                item.native = protocol.native_of(item, mapping)
                if spec["type"] == "event":
                    known = events.get("%s:%d" % (mapping["component"], mapping["id"])) or {}
                    item.state = {"event": known.get("event"), "count": known.get("count", 0), "at": known.get("at")}
                built.append((item, mapping))
            name = names.get(str(index)) or own_name or ("Device" if index == protocol.DEVICE_CHANNEL else None)
            layout.append((index, label, name, built))
        return layout

    def read_state(self, device):
        model = self.model_for(device.get("app"))
        link = self.setup(device)
        sleep = self.sleep_period(device)
        trusted = sleep and device["id"] in self._raw and time.time() - self._heard_at.get(device["id"], 0) < SLEEP_TRUST * sleep
        try:
            if trusted and not self._fresh_wake(device["id"]):
                raise DriverError("unreachable", "asleep")  # it told recently: shown by that, not woken by a read
            status = self._read(device, link)
            self._heard_at[device["id"]] = time.time()
        except DriverError as error:
            known = self._raw.get(device["id"])
            if known and trusted:  # a battery device asleep: what it told last, while recent
                config = self._config.get(device["id"], (0, (), {}))[2]
                channels = [Channel(index, [item for item, _ in items], name=name, label=label)
                            for index, label, name, items in self._layout(device, known, config)]
                return DeviceModel(device["id"], self.id, channels, model=model["name"] if model else None,
                                   firmware=device.get("firmware") or (known.get("sys") or {}).get("ver"), online=True,
                                   reported_at=self._heard_at.get(device["id"]))  # asleep: when it last told
            channels = [Channel(index, [item for item, _ in items], name=name, label=label)
                        for index, label, name, items in self._layout(device, known, {})] if known else []
            for channel in channels:
                for item in channel.capabilities:
                    item.state = {key: None for key in item.state} if item.type not in ("button",) else {}
            return DeviceModel(device["id"], self.id, channels, model=model["name"] if model else None, online=False,
                               problem=error.code)
        self._raw[device["id"]] = status
        config = self._device_config(device, link, status)
        channels = [Channel(index, [item for item, _ in items], name=name, label=label)
                    for index, label, name, items in self._layout(device, status, config)]
        info = status.get("sys") or {}
        return DeviceModel(device["id"], self.id, channels, model=model["name"] if model else None,
                           firmware=device.get("firmware") or info.get("ver"), online=True)

    # ---- commands -------------------------------------------------------------------------------------------

    def _fresh_wake(self, device_id):
        """A sleeping device that pushed its status just now is awake: it may be asked (its settings, say)."""
        return time.time() - self._woke.get(device_id, 0) < 5

    def _target(self, device, address):
        link = self.setup(device)
        status = self._raw.get(device["id"]) or self._read(device, link)
        self._raw[device["id"]] = status
        config = self._device_config(device, link, status)
        for index, _, _, items in self._layout(device, status, config):
            for item, mapping in items:
                if index == address.channel and item.type == address.capability and item.instance == (address.instance or 1):
                    return link, item, mapping
        raise DriverError("unsupported", "%s has no %s" % (device["id"], address))

    def execute(self, device, address, command):
        link, item, mapping = self._target(device, address)
        if "action" in command:
            self.catalog.check_action(item, command["action"], command.get("args") or {})
            call = protocol.command_for(mapping, action=command["action"])
            values = {}
        else:
            values = self.catalog.check_set(item, command.get("set"))
            call = protocol.command_for(mapping, values)
        if call is None:
            raise DriverError("unsupported", "%s cannot do that" % mapping.get("component"))
        if mapping.get("gen1"):
            link.get(*call)
        else:
            for one in call if isinstance(call, list) else [call]:  # a thermostat of virtual parts takes more calls
                link.rpc(*one)
        self._raw.pop(device["id"], None)  # the next read asks the device again
        if mapping.get("setting") or mapping.get("component") in protocol.VIRTUAL + ("script",):
            self._config.pop(device["id"], None)  # a setting changed: its config is read again too
        return dict(item.state, **values)

    def live_write(self, device, address, values):
        """A dragged brightness, colour or cover position: sent at once (the device answers fast)."""
        return self.execute(device, address, {"set": values})

    # ---- finding and adding ---------------------------------------------------------------------------------

    def discover(self, match):
        """The mDNS answers of one machine (as the shared discovery has them) -> a candidate, or None."""
        found = match.get("mdns") if isinstance(match, dict) else None
        if isinstance(found, dict) and isinstance(found.get("records"), list):
            found = protocol.from_mdns(found["records"]) or protocol.gen1_from_mdns(found["records"])
        if not isinstance(found, dict) or not protocol.valid_device_id(found.get("id")):
            return None
        model = self.model_for(found.get("app"))
        return {"driver": self.id, "address": found["id"], "ip": found.get("ip"), "product": found.get("app"),
                "model": model["name"] if model else None, "name": model["name"] if model else found["id"]}

    def pair_step(self, step, data):
        """confirm_device: asks the device who it is and what it has; choose_channels: the channels' names."""
        if not isinstance(data, dict) or not isinstance(data.get("ip"), str):
            return PairStep("error", code="invalid_value")
        if step == "confirm_device":
            password = data.get("key") if isinstance(data.get("key"), str) and 0 < len(data["key"]) <= 100 else None
            link = self._link(data["ip"], password)
            try:
                info = link.device_info()
            except DriverError as error:
                if error.code != "protocol_error":
                    return PairStep("error", code=error.code)
                return self._pair_gen1(link, data, password)  # no /rpc: a Gen1 device
            try:
                if info.get("auth_en") and not password:
                    return PairStep("error", code="auth_failed")  # the UI asks for its password, then again
                status = link.status()  # a wrong password: auth_failed
            except DriverError as error:
                return PairStep("error", code=error.code)
            model = self.model_for(info.get("app"))
            if model is None or not isinstance(info.get("gen"), int) or info["gen"] < 2:
                return PairStep("error", code="unsupported")  # a Gen1 device: its own protocol (not yet)
            channels = [index for index, _, _, _ in protocol.channels_from(status) if index != protocol.DEVICE_CHANNEL]
            sleep = protocol.wakeup_period(status)
            if sleep and self.outbound_port:
                # A battery device is awake now (its button was pressed): it is told to report to the controller
                # whenever it wakes up.
                try:
                    from drivers.shelly.connection import local_address
                    link.set_outbound("ws://%s:%d%s" % (local_address(data["ip"]), self.outbound_port, "/shelly"))
                except (DriverError, OSError):
                    pass  # it is still read whenever it is awake
            return PairStep("next", step="choose_channels", data={
                "address": info.get("id"), "ip": data["ip"], "app": info["app"], "model": model["name"], "channels": channels,
                "profile": info.get("profile"), **({"key": password} if info.get("auth_en") else {}),
                **({"sleep_period": sleep} if sleep else {})})
        if step == "choose_channels":
            names = data.get("channel_names") or {}
            if not isinstance(names, dict) or not all(isinstance(value, str) and 0 < len(value) <= 80 for value in names.values()):
                return PairStep("error", code="invalid_value")
            return PairStep("done", data={"driver": self.id, "address": data.get("address"), "ip": data["ip"],
                                          "app": data.get("app"), "channel_names": names,
                                          **({"key": data["key"]} if data.get("key") else {}),
                                          **({"gen": 1} if data.get("gen") == 1 else {}),
                                          **({"sleep_period": data["sleep_period"]} if type(data.get("sleep_period")) is int else {})})
        return PairStep("error", code="unsupported")

    def _pair_gen1(self, link, data, password):
        """confirm_device for a Gen1 device: /shelly (who it is, whether it asks for a password), then /status."""
        try:
            shelly = link.get("/shelly")
            if shelly.get("auth") and not password:
                return PairStep("error", code="auth_failed")
            status = link.get("/status")
            settings = link.get("/settings")
        except DriverError as error:
            return PairStep("error", code=error.code)
        kind = shelly.get("type") if isinstance(shelly.get("type"), str) else None
        model = self.model_for(kind) if kind else None
        if model is None or model["match"].get("app") == "*":
            return PairStep("error", code="unsupported")  # a Gen1 type the model table does not know
        host = ((settings.get("device") or {}).get("hostname") or "").lower()
        address = data.get("address") if protocol.valid_device_id(data.get("address")) else host or None
        mode = settings.get("sleep_mode") if isinstance(settings.get("sleep_mode"), dict) else {}
        sleep = mode["period"] * (3600 if mode.get("unit") == "h" else 60) if type(mode.get("period")) is int else 0
        channels = [index for index, _, _, _ in protocol.channels_from(status, settings) if index != protocol.DEVICE_CHANNEL]
        return PairStep("next", step="choose_channels", data={
            "address": address, "ip": data["ip"], "app": kind, "model": model["name"], "channels": channels, "gen": 1,
            **({"key": password} if shelly.get("auth") else {}), **({"sleep_period": sleep} if sleep else {})})

    # ---- the controller's listeners, a Range Extender's clients ---------------------------------------------

    def start_listeners(self, outbound_port, log=print):
        """The Gen1 devices' CoIoT and the battery devices' WebSocket (real devices only; once)."""
        if self._listeners:
            return
        from drivers.shelly.connection import CoiotListener, OutboundServer
        coiot = CoiotListener(self._coiot, log=log)
        outbound = OutboundServer(outbound_port, self._outbound, log=log)
        if coiot.start():
            self._listeners.append(coiot)
        if outbound.start():
            self._listeners.append(outbound)
            self.outbound_port = outbound_port

    def _coiot(self, ip, packet):
        mac = protocol.coiot_device(packet)
        device_id = next((device_id for address, device_id in self._addresses.items() if mac and address.endswith(mac)), None)
        if device_id is not None:
            self._heard(device_id, {"coiot": True})  # it changed or woke up: read it now

    def _outbound(self, source, method, params):
        device_id = self._addresses.get(source)
        if device_id is None:
            return
        if method == "NotifyFullStatus":
            self._heard(device_id, {"full_status": params})
        elif method == "NotifyStatus":
            self._heard(device_id, {"status": params})
        elif method == "NotifyEvent":
            self._heard(device_id, {"events": protocol.events_from(params)})

    def extender_clients(self, devices):
        """The devices behind the Range Extenders among `devices` (records): [{"driver", "address", "ip"
        (extender ip:port), "product", "model", "name"}], each asked who it is."""
        found = []
        for device in devices:
            raw = self._raw.get(device["id"]) or {}
            if self.gen(device) != 2 or not (raw.get("wifi") or {}).get("ap_client_count"):
                continue
            try:
                clients = self.setup(device).ap_clients()
            except DriverError:
                continue
            host = str(device["ip"])  # the extender itself is reached directly (a test's mock: on a port of its own)
            host = host.rsplit(":", 1)[0] if re.fullmatch(r"[0-9.]+:[0-9]+", host) else host
            for client in clients:
                port = client.get("mport") if isinstance(client, dict) else None
                if type(port) is not int or not 0 < port < 65536:
                    continue
                ip = "%s:%d" % (host, port)
                try:
                    info = self._link(ip).device_info()
                except DriverError:
                    continue
                model = self.model_for(info.get("app"))
                found.append({"driver": self.id, "address": info.get("id"), "ip": ip, "product": info.get("app"),
                              "model": model["name"] if model else None, "name": model["name"] if model else info.get("id")})
        return found

    def diagnostics(self, device):
        from drivers._core.quirks import active
        link = self._links.get(device["id"])
        report = diagnostics.collect(self.id, device, link, self._raw.get(device["id"]))
        report.update(password=bool(device.get("key")), push=bool(getattr(link, "pushing", False)), gen=self.gen(device),
                      sleep_period=self.sleep_period(device) or None)
        report["quirks"] = [quirk["id"] for quirk in active(self.model_for(device.get("app")), device.get("firmware"))]
        return report
