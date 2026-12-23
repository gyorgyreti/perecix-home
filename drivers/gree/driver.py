"""Gree air conditioners: the capability layer. One unit is one climate channel; its state is read when asked (the
unit pushes nothing), and a command sends only the columns that change. The unit's own key (from bind) is the
device record's `key`; its encryption (ECB or GCM, by firmware) is the record's `extra.gcm`."""

import json
import os
import re
import threading

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.gree import diagnostics, protocol


class GreeDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, identify=None, bind=None, catalog=None):
        """connection_factory(record) -> a connection with ask(message), like GreeConnection; identify(ip) and
        bind(ip, mac, gcm) as in connection.py (for pairing)."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory, self._identify, self._bind = connection_factory, identify, bind
        self._links = {}
        self._raw = {}
        self._lock = threading.Lock()

    @staticmethod
    def mac(device):
        """The unit's MAC: a real unit's address is its MAC; a simulated one keeps it beside its address."""
        return device.get("mac") or device["address"]

    def setup(self, device):
        if len(device.get("key") or "") != 16:
            raise DriverError("not_paired", "the unit's key is missing: pair it again")
        with self._lock:
            link = self._links.get(device["id"])
            if link is not None and (getattr(link, "ip", device["ip"]) != device["ip"]
                                     or getattr(link, "key", device["key"]) != device["key"]):
                link = None  # the unit moved to another address, or was paired again
            if link is None:
                if self._factory:
                    link = self._factory(device)
                else:
                    from drivers.gree.connection import GreeConnection
                    link = GreeConnection(device["ip"], self.mac(device), device["key"], bool(device.get("gcm")))
                self._links[device["id"]] = link
            return link

    def _ask(self, device, message, read):
        link = self.setup(device)
        try:
            return read(link.ask(message))
        except ValueError as error:
            raise DriverError("protocol_error", str(error))

    def _item(self, kind="climate"):
        """The model's climate capability, or its display unit (an enum: GREE-18)."""
        spec = next(item for item in self.models["models"][0]["channels"][0]["capabilities"] if item["type"] == kind)
        return capability_from(spec, "models.json")

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device):
        item, unit = self._item(), self._item("enum")
        model = self.models["models"][0]["name"]
        try:
            columns = self._ask(device, protocol.status_message(self.mac(device)), protocol.read_status)
        except DriverError as error:
            item.state = {"on": None, "mode": None, "target_temperature": None, "current_temperature": None, "fan_mode": None,
                          "swing_mode": None, "swing_horizontal_mode": None, "preset_mode": None,
                          **{name: None for name in protocol.SWITCHES}}
            unit.state = {"value": None}
            return DeviceModel(device["id"], self.id, [Channel(1, [item, unit], name=device.get("name"))], model=model,
                               online=False, problem=error.code)
        self._raw[device["id"]] = columns
        item.state = protocol.climate_state(columns)
        unit.state = protocol.unit_state(columns)
        channel = [item, unit] if unit.state["value"] is not None else [item]  # a unit not telling it: not shown
        return DeviceModel(device["id"], self.id, [Channel(1, channel, name=device.get("name"))], model=model, online=True)

    # ---- commands -------------------------------------------------------------------------------------------

    def execute(self, device, address, command):
        if address.channel != 1 or address.capability not in ("climate", "enum") or address.instance != 1:
            raise DriverError("unsupported", "a Gree unit has one climate channel (and its display unit)")
        if "action" in command:
            raise DriverError("unsupported", "a Gree unit has no actions")
        values = self.catalog.check_set(self._item(address.capability), command.get("set"))
        columns = protocol.unit_command(values) if address.capability == "enum" else protocol.climate_command(values)
        if not columns:
            return {}
        taken = self._ask(device, protocol.command_message(columns), protocol.read_command)
        if any(name in taken and taken[name] != value for name, value in columns.items()):
            raise DriverError("invalid_value", "the unit did not take %r" % columns)
        return dict(values)

    def live_write(self, device, address, values):
        """A dragged target temperature: sent at once (the unit answers fast)."""
        return self.execute(device, address, {"set": values})

    # ---- finding -------------------------------------------------------------------------------------------

    def discover(self, match):
        """An answer to the scan broadcast (manifest: udp_scan) -> the unit as a candidate (its MAC is its address:
        a unit that gets a new IP from the router is found again by it), None for anything else."""
        hit = match.get("udp_scan") if isinstance(match, dict) else None
        if not hit:
            return None
        try:
            unit = protocol.read_scan(json.loads(bytes(hit["data"]).decode("utf-8")))
        except (ValueError, TypeError, KeyError):
            return None
        port = hit.get("port") or protocol.PORT
        ip = hit["ip"] if port == protocol.PORT else "%s:%d" % (hit["ip"], port)
        # Real units often answer model "gree" and a factory name (8 hex digits): neither helps the user.
        model = unit.get("model") if unit.get("model") and unit["model"].lower() != "gree" else None
        name = unit.get("name") if unit.get("name") and not re.fullmatch(r"[0-9a-fA-F]{8}", unit["name"]) else None
        return {"driver": self.id, "address": unit["mac"], "ip": ip, "name": name, "model": model,
                "product": "Gree air conditioner" + (" (%s)" % model if model else "")}

    # ---- adding ---------------------------------------------------------------------------------------------

    def pair_step(self, step, data):
        """address: the unit's IP -> it is asked who it is, then for its own key (no button: as the Gree app)."""
        if step != "address" or not isinstance(data, dict) or not isinstance(data.get("ip"), str) \
                or not 0 < len(data["ip"].strip()) <= 64:
            return PairStep("error", code="invalid_value")
        ip = data["ip"].strip()
        if self._identify:
            identify, bind = self._identify, self._bind
        else:
            from drivers.gree.connection import bind, identify
        try:
            unit = identify(ip)
            key = bind(ip, unit["mac"], unit["gcm"])
        except DriverError as error:
            return PairStep("error", code=error.code)
        return PairStep("done", data={"driver": self.id, "address": unit["mac"], "ip": ip, "key": key,
                                      "gcm": unit["gcm"], "model": unit.get("model"), "name": unit.get("name"),
                                      "firmware": unit.get("firmware")})

    def diagnostics(self, device):
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._raw.get(device["id"]))
