"""Ecowitt gateways: the capability layer. Every reading the gateway sends becomes a sensor capability of the
outdoor or indoor channel; where each one is and what unit it is in comes from models.json and protocol.py."""

import os
import threading
import time

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.ecowitt import diagnostics, protocol

# The gateway's unit settings are read again after this long (someone may change them in its app).
UNITS_SECONDS = 600


class EcowittDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, catalog=None):
        """connection_factory(ip) -> a connection with get(what)."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._links = {}
        self._units = {}   # device id -> (when, get_units_info answer)
        self._sensors = {}  # device id -> (when, get_sensors_info items): batteries and signals
        self._raw = {}
        self._lock = threading.Lock()

    def _model(self):
        return self.models["models"][0]

    def _layout(self):
        layout = self.models["templates"][self._model()["uses"]]
        return [(item["channel"], item.get("label"),
                 [(capability_from(spec, "models.json"), spec.get("driver") or {}) for spec in item["capabilities"]])
                for item in layout]

    def _link(self, ip):
        if self._factory:
            return self._factory(ip)
        from drivers.ecowitt.connection import EcowittConnection
        return EcowittConnection(ip)

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None or getattr(link, "ip", device["ip"]) != device["ip"]:
                link = self._links[device["id"]] = self._link(device["ip"])
            return link

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device):
        link = self.setup(device)
        try:
            live = link.get("live")
            known = self._units.get(device["id"])
            if known is None or time.time() - known[0] > UNITS_SECONDS:
                known = self._units[device["id"]] = (time.time(), link.get("units"))
        except DriverError as error:
            result = self._build(device, {}, {}, keep_all=True)
            result.online, result.problem = False, error.code
            return result
        self._raw[device["id"]] = live
        sensors = self._sensors.get(device["id"])
        if sensors is None or time.time() - sensors[0] > UNITS_SECONDS:
            items = []
            for page in (1, 2):
                try:
                    items += link.sensors(page)
                except DriverError:
                    break  # an older firmware has no such page: no batteries then
            sensors = self._sensors[device["id"]] = (time.time(), items)
        return self._build(device, live, known[1], sensors[1])

    def _build(self, device, live, units, sensors=(), keep_all=False):
        names = device.get("channel_names") or {}
        health = protocol.sensor_health(sensors)
        channels = []
        for index, label, items in self._layout():
            kept = []
            for item, mapping in items:
                value = protocol.reading(live, mapping, units)
                if value is None and not keep_all:
                    continue  # no such sensor on this gateway
                item.state = {"value": value}
                kept.append(item)
            if kept:
                channels.append(Channel(index, kept, name=names.get(str(index)), label=label))
        # The channel sensors it has (extra thermometers, soil, PM2.5, leak, CO2, lightning): a channel each.
        for index, label, own_name, values in protocol.channel_readings(live, units):
            items = []
            for capability, value in values:
                item = capability_from(capability if isinstance(capability, dict) else {"type": capability}, "ecowitt")
                item.state = {"value": value}
                items.append(item)
            channels.append(Channel(index, items, name=names.get(str(index)) or own_name, label=label))
        # Each sensor's battery and signal on its channel (diagnostic: the full view shows them).
        for channel in channels:
            for capability, value in health.get(channel.label, []):
                item = capability_from({"type": capability, "category": "diagnostic"}, "ecowitt")
                item.state = {"value": value}
                channel.capabilities.append(item)
        return DeviceModel(device["id"], self.id, channels, model=self._model()["name"], online=True)

    def execute(self, device, address, command):
        raise DriverError("unsupported", "a weather station only reports")

    # ---- adding ---------------------------------------------------------------------------------------------

    def pair_step(self, step, data):
        """address: the gateway's IP (it does not announce itself) -> it is asked who it is and what it measures."""
        if step != "address" or not isinstance(data, dict) or not isinstance(data.get("ip"), str) \
                or not 0 < len(data["ip"]) <= 64:
            return PairStep("error", code="invalid_value")
        link = self._link(data["ip"].strip())
        try:
            network = link.get("network")
            live = link.get("live")
            version = link.get("version")
        except DriverError as error:
            return PairStep("error", code=error.code)
        if not protocol.valid_mac(network.get("mac")) or not isinstance(live.get("common_list") or live.get("wh25"), list):
            return PairStep("error", code="unsupported")
        return PairStep("done", data={"driver": self.id, "address": protocol.device_id(network["mac"]),
                                      "ip": data["ip"].strip(), "firmware": protocol.firmware(version)})

    def diagnostics(self, device):
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._raw.get(device["id"]),
                                   (self._units.get(device["id"]) or (None, None))[1])
