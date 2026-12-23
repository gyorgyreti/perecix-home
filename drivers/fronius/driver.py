"""Fronius inverters: the capability layer.

One device is one Fronius system at one address (a Gen24's own web server, or a Datamanager's). Its channels:
1 the system (the power flow, the logger), 2 the Smart Meter, 3 the battery, 4 the Ohmpilot, 5 the (first)
inverter; a Datamanager's further inverters are channels 6, 7, … like channel 5. What the system does not have is
left out (no battery: no channel 3).

Each capability's spec in models.json says where its value comes from ("driver": {"reading": name}, a meter's
{property: name}) and, when it can be set, what it writes ("write": name; over Modbus TCP, see protocol.py). The
Solar API is read as often as Home Assistant does on a real system (the power flow every 10 s, the rest every
minute, the logger every hour); the mock every time.
"""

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
from drivers.fronius import diagnostics, protocol

SYSTEM, METER, BATTERY, OHMPILOT, INVERTER = 1, 2, 3, 4, 5
INTERVALS = {"power_flow": 10, "inverter": 60, "meter": 60, "storage": 60, "ohmpilot": 60, "logger": 3600,
             "inverter_info": 3600, "modbus": 300}
ABSENT_RETRY = 3600  # a part the system did not have (a battery, an Ohmpilot) is asked again an hour later
STICKY = ("energy_total", "site_energy_total", "energy_consumed", "energy_produced", "energy_plus", "energy_minus",
          "reactive_consumed", "reactive_produced", "energy", "pv_energy_total", "storage_charged_total",
          "storage_discharged_total")  # a 0 (left out) keeps the last good value
GEN24, GEN24_PLUS, DATAMANAGER = ("Fronius Gen24 / Tauro inverter", "Fronius Gen24 Plus with battery",
                                  "Fronius Symo / Primo / Galvo / Eco (Datamanager)")


class _System:
    """What the driver knows of one system: the readings per part, when each was read, the Modbus map per unit."""

    def __init__(self):
        self.parts = {"system": {}, "meter": {}, "battery": {}, "ohmpilot": {}, "logger": {}}
        self.inverters = {}        # number -> readings (Solar API and Modbus)
        self.infos = []            # GetInverterInfo
        self.read_at = {}          # source -> monotonic time
        self.absent = {}           # source -> monotonic time it was found missing
        self.places = {}           # unit -> {model id: (address, length)}
        self.modbus = {}           # unit -> {model id: decoded}
        self.heartbeat = {}        # unit -> monotonic time the limits were last written
        self.lock = threading.Lock()


class FroniusDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory: Callable | None = None, catalog: Catalog | None = None):
        """connection_factory(address) -> a link with request(message) (the mock's in tests and simulations)."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._links = {}
        self._systems: dict[str, _System] = {}
        self._lock = threading.Lock()
        # A real system is spared (Home Assistant's pace); a simulated one is read every time.
        self.intervals = dict(INTERVALS) if connection_factory is None else {}
        self.clock = time.monotonic

    def model_for(self, device: dict) -> dict:
        name = (device.get("product") or device.get("model")) if isinstance(device, dict) else None
        return next((model for model in self.models["models"] if model["name"] == name), self.models["models"][0])

    def _link(self, address: str):
        if self._factory:
            return self._factory(address)
        from drivers.fronius.connection import FroniusConnection
        return FroniusConnection(address)

    def setup(self, device: dict):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                link = self._links[device["id"]] = self._link(device["address"])
            self._systems.setdefault(device["id"], _System())
            return link

    def forget(self, device_id: str) -> None:
        with self._lock:
            link = self._links.pop(device_id, None)
            self._systems.pop(device_id, None)
        if link is not None and hasattr(link, "close"):
            link.close()

    # ---- reading ------------------------------------------------------------------------------------------------

    @staticmethod
    def _api(link, path: str):
        try:
            return protocol.answer(link.request(protocol.http(path)))
        except protocol.ApiError:
            raise
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None

    def _due(self, system: _System, source: str) -> bool:
        now = self.clock()
        if source in system.absent and now - system.absent[source] < self.intervals.get(source, 0) + ABSENT_RETRY * bool(self.intervals):
            return False
        return now - system.read_at.get(source, -1e9) >= self.intervals.get(source, 0)

    def _optional(self, system: _System, link, source: str, path: str, reader, part: str):
        """A part the system may not have (a meter, a battery, an Ohmpilot): its readings, or absent."""
        if not self._due(system, source):
            return
        try:
            found = reader(self._api(link, path))
        except (protocol.ApiError, DriverError) as error:
            if isinstance(error, DriverError) and error.code in ("unreachable", "timeout"):
                raise
            found = {}
        system.read_at[source] = self.clock()
        if found:
            system.absent.pop(source, None)
            system.parts[part] = self._keep(system.parts[part], found)
        else:
            system.absent[source] = self.clock()
            system.parts[part] = {}

    @staticmethod
    def _keep(old: dict, new: dict) -> dict:
        """New readings, with the last good counters where the new answer left them out (a Gen24 reads 0 while it
        updates)."""
        return {**{key: old[key] for key in STICKY if key in old and key not in new}, **new}

    def _refresh(self, device: dict, link, system: _System) -> None:
        if self._due(system, "power_flow"):
            system.parts["system"] = self._keep(system.parts["system"], protocol.readings_power_flow(
                self._api(link, protocol.POWER_FLOW)))
            system.read_at["power_flow"] = self.clock()
        if self._due(system, "logger"):
            try:
                system.parts["logger"] = protocol.readings_logger(self._api(link, protocol.LOGGER_INFO))
            except (protocol.ApiError, DriverError) as error:
                if isinstance(error, DriverError) and error.code in ("unreachable", "timeout"):
                    raise
                system.parts["logger"] = {}  # a Gen24: no logger
            system.read_at["logger"] = self.clock()
        if self._due(system, "inverter_info") or not system.infos:
            try:
                system.infos = protocol.inverters(self._api(link, protocol.INVERTER_INFO)) or system.infos
            except protocol.ApiError:
                pass
            system.read_at["inverter_info"] = self.clock()
        self._optional(system, link, "meter", protocol.METERS, protocol.readings_meter, "meter")
        self._optional(system, link, "storage", protocol.STORAGES, protocol.readings_storage, "battery")
        self._optional(system, link, "ohmpilot", protocol.OHMPILOTS, protocol.readings_ohmpilot, "ohmpilot")
        if self._due(system, "inverter"):
            for info in system.infos or [{"id": 1}]:
                number = info["id"]
                old = system.inverters.get(number, {})
                try:
                    found = protocol.readings_inverter(self._api(link, protocol.inverter_path(number)))
                except protocol.ApiError:  # asleep behind a Datamanager: it does not answer at night
                    found = {"status": "sleeping", "power_ac": 0}
                    found.update({key: old[key] for key in ("energy_day", "energy_year") if key in old})
                if info.get("name"):
                    found["name"] = info["name"]
                modbus = {key: value for key, value in old.items() if key in MODBUS_READINGS}
                system.inverters[number] = self._keep(old, {**modbus, **found})
            system.read_at["inverter"] = self.clock()
        if self._due(system, "modbus"):
            for number in list(system.inverters):
                self._read_modbus(link, system, number)
            system.read_at["modbus"] = self.clock()
            self._heartbeat(link, system)

    # ---- Modbus (SunSpec) ------------------------------------------------------------------------------------

    @staticmethod
    def _registers(link, unit: int, address: int, count: int) -> list[int]:
        found = []
        while count > 0:
            size = min(count, 120)
            found += protocol.registers(link.request({"modbus": unit, "pdu": protocol.read_pdu(address, size)}))
            address, count = address + size, count - size
        return found

    def _places(self, link, system: _System, unit: int) -> dict:
        """Where the SunSpec models are on a unit (found once): {model id: (address of its body, length)}."""
        if unit in system.places:
            return system.places[unit]
        if tuple(self._registers(link, unit, protocol.SUNSPEC_START, 2)) != protocol.SUNSPEC_MARK:
            raise ValueError("no SunSpec map")
        places, address = {}, protocol.SUNSPEC_START + 2
        for _ in range(40):
            model_id, size = self._registers(link, unit, address, 2)
            if model_id == protocol.END:
                break
            places[model_id] = (address + 2, size)
            address += 2 + size
        system.places[unit] = places
        return places

    def _read_modbus(self, link, system: _System, unit: int) -> None:
        """The limits, references and MPPT modules of an inverter; nothing when its Modbus is off."""
        try:
            places = self._places(link, system, unit)
            models = {}
            for model_id in (121, 123, 124, 160):
                if model_id in places:
                    address, size = places[model_id]
                    models[model_id] = protocol.decode_model(model_id, self._registers(link, unit, address, size))
        except (DriverError, ValueError):  # Modbus TCP off, refused, or not a SunSpec map: no limits then
            system.places.pop(unit, None)
            system.modbus.pop(unit, None)
            inverter = system.inverters.get(unit, {})
            system.inverters[unit] = {key: value for key, value in inverter.items() if key not in MODBUS_READINGS}
            return
        system.modbus[unit] = models
        found = protocol.readings_modbus(models)
        inverter = {key: value for key, value in system.inverters.get(unit, {}).items() if key not in MODBUS_READINGS}
        system.inverters[unit] = self._keep(system.inverters.get(unit, {}), {**inverter, **found})

    def _write(self, link, system: _System, unit: int, model_id: int, values: dict) -> None:
        """Raw SunSpec values written into a model's fields (each field one write)."""
        places = self._places(link, system, unit)
        if model_id not in places:
            raise DriverError("unsupported", "the inverter has no SunSpec model %s" % model_id)
        fields = protocol.layout(model_id)
        for name, value in values.items():
            offset, _ = fields[name]
            try:
                protocol.written(link.request({"modbus": unit, "pdu": protocol.write_pdu(places[model_id][0] + offset, [value])}))
            except protocol.ModbusError as error:
                raise DriverError("unsupported", "the inverter refused %s (Modbus control off?): %s" % (name, error)) from None

    def _heartbeat(self, link, system: _System) -> None:
        """With "revert the limits" on, the active limits are written again every 15 minutes: while Perecix Home
        runs they stay; when it stops, the inverter falls back an hour later."""
        now = self.clock()
        for unit, models in system.modbus.items():
            controls, storage = models.get(123) or {}, models.get(124) or {}
            if not controls.get("WMaxLimPct_RvrtTms"):
                continue
            if now - system.heartbeat.get(unit, -1e9) < protocol.HEARTBEAT_SECONDS:
                continue
            system.heartbeat[unit] = now
            try:
                if controls.get("WMaxLim_Ena") == 1:
                    self._write(link, system, unit, 123, {"WMaxLimPct": controls["WMaxLimPct"], "WMaxLim_Ena": 1})
                if storage.get("StorCtl_Mod"):
                    self._write(link, system, unit, 124, {"InWRte": storage["InWRte"] & 0xFFFF, "OutWRte": storage["OutWRte"] & 0xFFFF,
                                                          "StorCtl_Mod": storage["StorCtl_Mod"]})
            except (DriverError, ValueError):
                pass

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device: dict) -> DeviceModel:
        model = self.model_for(device)
        link = self.setup(device)
        system = self._systems[device["id"]]
        problem = None
        with system.lock:
            try:
                self._refresh(device, link, system)
            except protocol.ApiError as error:
                problem = DriverError("protocol_error", str(error))
            except DriverError as error:
                problem = error
            result = self._build(device, model, system)
        if problem is not None:
            result.online, result.problem = False, problem.code
        return result

    def _readings(self, system: _System, index: int) -> dict:
        if index == SYSTEM:
            return {**system.parts["logger"], **system.parts["system"]}
        if index == METER:
            return system.parts["meter"]
        if index == BATTERY:
            if not system.parts["battery"]:
                return {}
            first = system.inverters.get(1, {})
            return {**system.parts["battery"], **{key: first[key] for key in BATTERY_CONTROLS if key in first},
                    **{key: system.parts["system"][key] for key in ("battery_charge", "battery_discharge", "battery_mode",
                                                                     "battery_standby", "backup_mode") if key in system.parts["system"]}}
        if index == OHMPILOT:
            return system.parts["ohmpilot"]
        inverter = system.inverters.get(index - INVERTER + 1, {})
        return {key: value for key, value in inverter.items() if key not in BATTERY_CONTROLS}

    def _layout(self, model: dict, system: _System | None) -> list[dict]:
        channels = list(self.models["templates"][model["uses"]] if "uses" in model else model["channels"])
        last = channels[-1]
        for number in sorted(system.inverters if system else ()):
            if number > 1 and not any(item["channel"] == INVERTER + number - 1 for item in channels):
                channels.append(dict(last, channel=INVERTER + number - 1))
        return channels

    def _build(self, device: dict, model: dict, system: _System) -> DeviceModel:
        names = device.get("channel_names") or {}
        channels = []
        several = len(system.inverters) > 1
        for spec_channel in self._layout(model, system):
            index = spec_channel["channel"]
            found = self._readings(system, index)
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
            if index >= INVERTER and several:
                label = "Inverter {n}".replace("{n}", str(index - INVERTER + 1))
            own = found.get("name") if index >= INVERTER else None
            # The heading: the user's name, the inverter's own (the device gives it), else the driver's word.
            name = names.get(str(index)) or own or (label if index != SYSTEM else None)
            channels.append(Channel(index, items, name=name, label=label))
        firmware = system.parts["logger"].get("logger_firmware")
        return DeviceModel(device["id"], self.id, channels, model=model["name"], firmware=firmware, online=True)

    # ---- commands -------------------------------------------------------------------------------------------

    def _spec(self, device: dict, address: Address) -> dict:
        system = self._systems.get(device["id"])
        for spec_channel in self._layout(self.model_for(device), system):
            if spec_channel["channel"] != address.channel:
                continue
            for raw in spec_channel["capabilities"]:
                item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                if item.type == address.capability and item.instance == address.instance:
                    return raw
        raise DriverError("unsupported", "%s has no %s" % (device["id"], address.capability))

    def execute(self, device: dict, address: Address, command: dict) -> dict:
        raw = self._spec(device, address)
        write = (raw.get("driver") or {}).get("write")
        if not write or "set" not in command:
            raise DriverError("unsupported", "only the limits can be set, over Modbus TCP")
        item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
        values = self.catalog.check_set(item, command["set"])
        unit = 1 if address.channel == BATTERY else address.channel - INVERTER + 1
        link = self.setup(device)
        system = self._systems[device["id"]]
        with system.lock:
            self._read_modbus(link, system, unit)
            models = system.modbus.get(unit)
            if not models:
                raise DriverError("unsupported", "Modbus TCP is off on the inverter")
            self._set(link, system, unit, models, write, values["value"])
            self._read_modbus(link, system, unit)
        return dict(values)

    def _set(self, link, system, unit, models, write, value):
        controls, storage = models.get(123), models.get(124)
        revert = protocol.REVERT_SECONDS if controls and controls.get("WMaxLimPct_RvrtTms") else 0
        if write == "auto_revert":
            seconds = protocol.REVERT_SECONDS if value else 0
            if controls:
                self._write(link, system, unit, 123, {"WMaxLimPct_RvrtTms": seconds})
            if storage:
                self._write(link, system, unit, 124, {"InOutWRte_RvrtTms": seconds})
            return
        if write in ("ac_limit", "ac_limit_enabled"):
            if not controls:
                raise DriverError("unsupported", "the inverter has no power limit control")
            if write == "ac_limit":
                values = {"WMaxLimPct": protocol.unscaled(value, controls.get("WMaxLimPct_SF")), "WMaxLimPct_RvrtTms": revert}
                if controls.get("WMaxLim_Ena") == 1:
                    values["WMaxLim_Ena"] = 1  # a new value takes effect when the limit is enabled again
            else:
                values = {"WMaxLimPct_RvrtTms": revert, "WMaxLim_Ena": 1 if value else 0}
            self._write(link, system, unit, 123, values)
            system.heartbeat[unit] = self.clock()
            return
        if not storage:
            raise DriverError("unsupported", "the inverter has no battery control")
        factor = storage.get("InOutWRte_SF")
        mode = storage.get("StorCtl_Mod") or 0
        charge, discharge = protocol.scaled(storage.get("InWRte"), factor), protocol.scaled(storage.get("OutWRte"), factor)
        if write == "min_reserve":
            self._write(link, system, unit, 124, {"MinRsvPct": protocol.unscaled(value, storage.get("MinRsvPct_SF"))})
            return
        if write == "grid_charging":
            self._write(link, system, unit, 124, {"ChaGriSet": 1 if value else 0})
            return
        bit = protocol.STORAGE_CHARGE_LIMIT if write.startswith("charge") else protocol.STORAGE_DISCHARGE_LIMIT
        if write in ("charge_limit", "discharge_limit"):
            charge, discharge = (value, discharge) if write == "charge_limit" else (charge, value)
            new_mode = mode
        else:
            new_mode = mode | bit if value else mode & ~bit
        if new_mode & 3 == 3 and (charge or 0) + (discharge or 0) < 0:
            # Both limits on with a forced charge and a forced discharge: the inverter would be asked to do both.
            raise DriverError("invalid_value", "the charge and discharge limits together must be at least 0%")
        values = {"InOutWRte_RvrtTms": revert}
        if write == "charge_limit":
            values["InWRte"] = protocol.unscaled(value, factor) & 0xFFFF
        elif write == "discharge_limit":
            values["OutWRte"] = protocol.unscaled(value, factor) & 0xFFFF
        if new_mode != mode or new_mode & bit:
            values["StorCtl_Mod"] = new_mode  # a new value takes effect when its limit is enabled again
        self._write(link, system, unit, 124, values)
        system.heartbeat[unit] = self.clock()

    # ---- adding ---------------------------------------------------------------------------------------------

    def discover(self, match):
        """A machine of Fronius's network cards (MAC 00:03:AC…) in the controller's neighbour table."""
        hit = match.get("dhcp") if isinstance(match, dict) else None
        if not hit or not hit.get("ip"):
            return None
        return {"driver": self.id, "address": hit["ip"], "ip": hit["ip"], "name": "Fronius",
                "product": "Fronius inverter"}

    def pair_step(self, step: str, data: dict) -> PairStep:
        """confirm_device: the Solar API answers at the address; the system's kind (a Datamanager, a Gen24, with a
        battery) is the model."""
        if step != "confirm_device" or not isinstance(data, dict):
            return PairStep("error", code="unsupported")
        address = data.get("address")
        if not isinstance(address, str) or not address.strip() or len(address.strip()) > 120:
            return PairStep("error", code="invalid_value")
        address = address.strip()
        try:
            link = self._link(address)
        except DriverError as error:
            return PairStep("error", code=error.code)
        try:
            try:
                protocol.api_version(link.request(protocol.http(protocol.API_VERSION)))
            except ValueError as error:
                raise DriverError("protocol_error", str(error)) from None
            try:
                logger = protocol.readings_logger(self._api(link, protocol.LOGGER_INFO))
            except (protocol.ApiError, DriverError) as error:
                if isinstance(error, DriverError) and error.code in ("unreachable", "timeout"):
                    raise
                logger = {}
            infos = protocol.inverters(self._api(link, protocol.INVERTER_INFO))
            try:
                battery = protocol.readings_storage(self._api(link, protocol.STORAGES))
            except (protocol.ApiError, DriverError):
                battery = {}
        except protocol.ApiError:
            return PairStep("error", code="protocol_error")
        except DriverError as error:
            return PairStep("error", code=error.code)
        finally:
            if not self._factory and hasattr(link, "close"):
                link.close()
        name = DATAMANAGER if logger else GEN24_PLUS if battery else GEN24
        model = next((item for item in self.models["models"] if item["name"] == name), self.models["models"][0])
        return PairStep("done", data={"driver": self.id, "address": address, "model": model["name"], "key": "",
                                      "inverters": len(infos), "id": logger.get("logger_id") or (infos[0]["unique_id"] if infos else None)})

    def diagnostics(self, device: dict) -> dict:
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._systems.get(device["id"]))


BATTERY_CONTROLS = ("charge_limit", "discharge_limit", "charge_limit_enabled", "discharge_limit_enabled", "min_reserve",
                    "grid_charging", "wchamax", "storage_charged_total", "storage_discharged_total")
MODBUS_READINGS = {"wmax", "ac_limit", "ac_limit_enabled", "auto_revert", "pv_energy_total", *BATTERY_CONTROLS,
                   *("mppt_%d_%s" % (n, kind) for n in range(1, 7) for kind in ("current", "voltage", "power", "energy"))}
