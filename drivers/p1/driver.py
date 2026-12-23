"""P1 smart meters (DSMR and its national variants): the capability layer.

A meter has one model per variant (models.json; Home Assistant's DSMR version codes in "match"): pairing reads its
first telegram and recognises the variant, so the user only gives the port (or the network reader's address) and,
for an encrypted meter, its key. Each capability's spec in models.json says where its values come from
("driver": {"reading": ...}, or for a meter {property: reading}): protocol.readings' names. What the meter does not
send is left out. Nothing on a meter can be set.

The record's key (JSON, under 200 characters): {"line": "115200" | "9600", "key": "<32 hex digits>" or ""}. The
user gives an encrypted meter's key as an "account" of the "key" kind (manifest account_login): the add dialog and
the device settings send {"username": "", "password": "<key>"}, and pairing answers with the record's key.
"""

import json
import os
import threading
import time
from typing import Callable

from drivers._core.address import Address
from drivers._core.catalog import Catalog, default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.p1 import diagnostics, protocol

MBUS_LABELS = {"gas": "Gas meter", "water": "Water meter", "heat": "Heat meter"}


def read_record_key(key) -> tuple[str | None, bytes | None]:
    """A record's key (ours, or an account the user gave) -> (the serial speed or None, the decryption key or None)."""
    if not isinstance(key, str) or not key.strip():
        return None, None
    try:
        data = json.loads(key)
    except ValueError:
        return None, protocol.read_key(key)
    if not isinstance(data, dict):
        return None, None
    line = data.get("line") if data.get("line") in protocol.LINES else None
    return line, protocol.read_key(data.get("key") or data.get("password"))


def record_key(line: str | None, key: bytes | None) -> str:
    return json.dumps({"line": line or protocol.LINES[0], "key": key.hex().upper() if key else ""}, separators=(",", ":"))


class P1Driver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory: Callable | None = None, catalog: Catalog | None = None):
        """connection_factory(target) -> a link with request(b"telegram") (the mock's in tests and simulations);
        target: the device record, or {"address", "key"} while pairing."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._links = {}
        self._last = {}      # device id -> (readings, when)
        self._lock = threading.Lock()

    def model_for(self, device: dict) -> dict:
        """The models.json entry of a stored device: its model's name ("product" on a controller, "model" in the Dev
        Tool) or its variant's code; else the first model."""
        name = (device.get("product") or device.get("model")) if isinstance(device, dict) else None
        models = self.models["models"]
        return next((model for model in models if name in (model["name"], model["match"]["version"])), models[0])

    def _link(self, target: dict):
        if self._factory:
            return self._factory(target)
        from drivers.p1.connection import P1Connection
        line, _ = read_record_key(target.get("key"))
        return P1Connection(target["address"], line=line)

    def setup(self, device: dict):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                link = self._links[device["id"]] = self._link(device)
            return link

    def forget(self, device_id: str) -> None:
        with self._lock:
            link = self._links.pop(device_id, None)
        self._last.pop(device_id, None)
        if link is not None:
            link.close()

    @staticmethod
    def _open(raw: bytes, key: bytes | None) -> tuple[bytes, bool]:
        """A received unit -> (the plain telegram, whether it was encrypted). DriverError("auth_failed") when an
        encrypted meter's key is missing or wrong."""
        if raw[:1] != b"\xdb":
            return raw, False
        if key is None:
            raise DriverError("auth_failed", "the meter is encrypted: its key is needed")
        try:
            return protocol.decrypt(raw, key), True
        except ValueError as error:
            raise DriverError("auth_failed", str(error)) from None

    def _readings(self, raw: bytes, key: bytes | None) -> dict:
        plain, encrypted = self._open(raw, key)
        try:
            header, objects = protocol.parse(plain)
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None
        version = protocol.recognise(header, objects, protocol.has_checksum(plain), encrypted)
        return protocol.readings(version, header, objects)

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device: dict) -> DeviceModel:
        model = self.model_for(device)
        _, key = read_record_key(device.get("key"))
        problem = None
        try:
            found = self._readings(self.setup(device).request(b"telegram"), key)
            self._last[device["id"]] = (found, time.time())
        except DriverError as error:
            found, problem = (self._last.get(device["id"]) or ({}, 0))[0], error.code
        result = self._build(device, model, found)
        if problem is not None:
            result.online, result.problem = False, problem
        return result

    def _build(self, device: dict, model: dict, found: dict) -> DeviceModel:
        names = device.get("channel_names") or {}
        channels = []
        for spec_channel in model["channels"]:
            index = spec_channel["channel"]
            items = []
            for raw in spec_channel["capabilities"]:
                source = raw.get("driver") or {}
                if raw["type"] == "power_meter":
                    state = {prop: found.get(reading) for prop, reading in source.items()}
                    if all(value is None for value in state.values()):
                        continue
                else:
                    value = found.get(source.get("reading"))
                    if value is None:
                        continue
                    state = {"value": value}
                item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                item.state = state
                items.append(item)
            if not items:
                continue
            label = spec_channel.get("label")
            kind = found.get("mbus%d_kind" % (index - 4)) if index > 4 else None
            if kind:
                label = MBUS_LABELS.get(kind, label)
            # The label is the heading (docs/dev/driver-reference.md "A channel"); channel 1 keeps the device's name.
            channels.append(Channel(index, items, name=names.get(str(index)) or (label if index != 1 else None), label=label))
        return DeviceModel(device["id"], self.id, channels, model=model["name"], firmware=found.get("header"),
                           online=True)

    def execute(self, device: dict, address: Address, command: dict) -> dict:
        raise DriverError("unsupported", "a P1 meter only reports: nothing on it can be set")

    # ---- adding ---------------------------------------------------------------------------------------------

    def pair_step(self, step: str, data: dict) -> PairStep:
        """confirm_device: the meter's first telegram comes at the port (or reader) the user gave; its variant is
        the model. An encrypted meter needs its key (data "key": the account the user gave, or ours)."""
        if step != "confirm_device" or not isinstance(data, dict):
            return PairStep("error", code="unsupported")
        address = data.get("address")
        if not isinstance(address, str) or not address.strip():
            return PairStep("error", code="invalid_value")
        address = address.strip()
        line, key = read_record_key(data.get("key"))
        target = {"address": address, "ip": data.get("ip"), "key": record_key(line, key), "product": data.get("model")}
        link = self._link(target)
        try:
            if hasattr(link, "detect"):
                line = link.detect()
            raw = link.request(b"telegram")
            found = self._readings(raw, key)
        except DriverError as error:
            return PairStep("error", code=error.code)
        finally:
            if not self._factory:
                link.close()
        model = self.model_for({"model": found["version"]})
        return PairStep("done", data={"driver": self.id, "address": address, "model": model["name"],
                                      "key": record_key(line, key if raw[:1] == b"\xdb" else None),
                                      "meter": protocol.identity(found)})

    def diagnostics(self, device: dict) -> dict:
        found, when = self._last.get(device["id"]) or ({}, None)
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), found, when)
