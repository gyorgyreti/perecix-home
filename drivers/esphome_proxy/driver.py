"""ESPHome Bluetooth proxy: the capability layer. The proxy is a device of its own (what it reaches and hears is its
state); the Bluetooth devices it reaches are added as their own devices, found through it (drivers/_core/ble_proxy:
its connection is registered there while it is connected, and the Bluetooth drivers connect through it).

The record's key is the proxy's API encryption key (base64, as its ESPHome configuration has it) or "" for a proxy
without encryption. The user gives it as an "account" of the "key" kind (manifest account_login): the add dialog and
the device settings send {"username": "", "password": "<key>"}; pairing answers with the key itself.
"""

import json
import os
import threading

from drivers._core import ble_proxy
from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.esphome_proxy import diagnostics, protocol


def read_key(key):
    """A record's key, or an account the user gave ({"password": key}) -> the base64 API key, or "" (none);
    DriverError("auth_failed") for something that is no key."""
    if not isinstance(key, str) or not key.strip():
        return ""
    text = key.strip()
    if text.startswith("{"):
        try:
            text = str((json.loads(text) or {}).get("password") or "").strip()
        except (ValueError, AttributeError):
            raise DriverError("auth_failed", "not an API key")
        if not text:
            return ""
    try:
        ble_proxy.decode_key(text)
    except ValueError as error:
        raise DriverError("auth_failed", "the API key: %s" % error)
    return text


class EspHomeProxyDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, catalog=None, log=None):
        """connection_factory(target) -> a proxy link (the mock's in tests and simulations); target: the device
        record, or {"address", "ip", "key"} while pairing."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self.log = log or (lambda *args: None)
        self._links = {}
        self._lock = threading.Lock()
        self.on_update = None  # set by the controller: on_update(device_id) when the proxy told something new

    def _link(self, target):
        if self._factory:
            return self._factory(target)
        from drivers.esphome_proxy.connection import ProxyConnection
        try:
            host, port = protocol.split_address(target.get("ip") or target.get("address"))
        except ValueError as error:
            raise DriverError("invalid_value", str(error))
        return ProxyConnection(host, port, read_key(target.get("key")), log=self.log)

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            wanted = (device.get("ip"), device.get("key") or "")
            if link is not None and getattr(link, "_target", None) != wanted:
                link.close()  # moved, or its key given anew
                link = None
            if link is None:
                link = self._links[device["id"]] = self._link(device)
                link._target = wanted
                link.on_state = lambda device_id=device["id"]: self._told(device_id)
            return link

    def _told(self, device_id):
        if self.on_update:
            try:
                self.on_update(device_id)
            except Exception as error:  # the controller's trouble must not stop the proxy's reader
                self.log("esphome_proxy %s: %s" % (device_id, error))

    def forget(self, device_id):
        with self._lock:
            link = self._links.pop(device_id, None)
        if link is not None:
            link.close()

    # ---- state ----------------------------------------------------------------------------------------------

    def _model(self, device, values, online, problem=None):
        entry = self.models["models"][0]
        items = []
        for spec in entry["channels"][0]["capabilities"]:
            item = capability_from(spec, "models.json")
            value = values.get(spec["driver"]["read"]) if online else None
            item.state = {"value": value}
            items.append(item)
        name = (device.get("channel_names") or {}).get("1")
        return DeviceModel(device["id"], self.id, [Channel(1, items, name=name)], model=entry["name"],
                           firmware=values.get("esphome_version") if online else None, online=online, problem=problem)

    def read_state(self, device):
        link = self.setup(device)
        try:
            link.connect()
        except DriverError as error:
            return self._model(device, {}, False, error.code)
        return self._model(device, protocol.readings(link.state(), bool(device.get("key"))), True)

    def execute(self, device, address, command):
        raise DriverError("unsupported", "a Bluetooth proxy only reports: nothing on it can be set")

    # ---- finding and adding ---------------------------------------------------------------------------------

    def discover(self, match):
        """The mDNS answers of one machine -> its ESPHome devices as candidates (whether one is a Bluetooth proxy is
        asked when it is added)."""
        found = match.get("mdns") if isinstance(match, dict) else None
        if not isinstance(found, dict) or not isinstance(found.get("records"), list):
            return []
        return [{"driver": self.id, "address": item["mac"] or item["name"],
                 "ip": item["ip"] if item["port"] == ble_proxy.PORT else "%s:%d" % (item["ip"], item["port"]),
                 "name": item["friendly_name"] or item["name"], "product": "ESPHome Bluetooth proxy",
                 "model": "ESPHome Bluetooth proxy"}
                for item in protocol.from_mdns(found["records"]) if item["ip"]]

    def pair_step(self, step, data):
        """confirm_device: the proxy is connected to (with the key given, if any) and asked whether it is a Bluetooth
        proxy with active connections -> done with its key; auth_failed when it wants a (another) key."""
        if step != "confirm_device" or not isinstance(data, dict):
            return PairStep("error", code="invalid_value")
        try:
            key = read_key(data.get("key"))
            link = self._link({"ip": data.get("ip") or data.get("address"), "address": data.get("address"), "key": key})
        except DriverError as error:
            return PairStep("error", code=error.code)
        try:
            link.connect()
            info = dict(link.state().get("info") or {})
        except DriverError as error:
            return PairStep("error", code=error.code)
        finally:
            link.close()
        return PairStep("done", data={"driver": self.id, "address": data.get("address"), "ip": data.get("ip"),
                                      "key": key, "model": "ESPHome Bluetooth proxy",
                                      "name": info.get("friendly_name") or info.get("name")})

    def diagnostics(self, device):
        return diagnostics.collect(self.id, device, self._links.get(device["id"]))
