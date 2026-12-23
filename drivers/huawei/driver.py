"""Huawei SUN2000 inverters: the capability layer.

One device is one inverter with what it sees: channels 1 the inverter (PV strings, AC side, yields, status, alarms,
its settings), 2 the power meter, 3 the LUNA2000 battery (with its settings, schedules and forced charge or
discharge). What the inverter does not have (no meter, no battery) is left out.

Each capability's spec in models.json says where its value comes from ("driver": {"reading": id}, a meter's
{property: id}) and, when it can be set, what it writes ("write": id) or which button it is ("action": id). A real
inverter is read at Home Assistant's pace (the values every 30 s, the settings every 15 minutes) over one Modbus
connection; the mock every time. Three failed reads in a row make it offline; its counters are kept.

Writing: a Smart Dongle writes as it is; an inverter reached directly wants a login first (the installer account:
the device's account, or the factory one). A refused login is "auth_failed": the account is given again in the
device's settings.
"""

import json
import os
import re
import secrets
import threading
import time
from datetime import date
from typing import Callable

from drivers._core import modbus
from drivers._core.address import Address
from drivers._core.catalog import Catalog, default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.huawei import diagnostics, emma, protocol

GRID = "Huawei SUN2000 three-phase inverter"
HYBRID_3 = "Huawei SUN2000 three-phase inverter with LUNA2000 battery"
HYBRID_1 = "Huawei SUN2000 single-phase inverter with LUNA2000 battery"
SINGLE = "Huawei SUN2000 single-phase inverter"
EMMA = "Huawei EMMA energy manager"
CHARGER = "Huawei SCharger EV charger"
INTERVALS = {"values": 30, "settings": 900, "absent": 3600, "optimizers": 300, "optimizer_info": 3600}
OPTIMIZER = 100              # an optimizer's channel: 100 + its address (models.json lists the first, the template)
MAX_OPTIMIZER_ADDRESS = 3995
MAX_FILE = 64 * 1024         # a file longer than this is not asked for (a few hundred optimizers fit in 32 kB)
FAILURES_OFFLINE = 3
LOGIN_SECONDS = 60          # a login is renewed before a write after this long (the inverter forgets it)
ENERGIES = ("accumulated_yield", "total_dc_input", "daily_yield", "monthly_yield", "yearly_yield", "grid_exported",
            "grid_imported", "grid_reactive_energy", "battery_total_charge", "battery_total_discharge",
            "battery_day_charge", "battery_day_discharge")
DAILY = ("daily_yield", "hourly_yield", "battery_day_charge", "battery_day_discharge")
SETTINGS = {entry[0]: entry for table in (*protocol.INVERTER_SETTINGS.values(), *protocol.BATTERY_SETTINGS.values())
            for entry in table}
PERIODS = {"lg_tou_periods": (protocol.LG_TOU_START, protocol.parse_lg_tou, protocol.lg_tou_words),
           "tou_periods": (protocol.TOU_START, protocol.parse_tou, protocol.tou_words),
           "fixed_periods": (protocol.FIXED_START, protocol.parse_fixed, protocol.fixed_words),
           "peak_periods": (protocol.PEAK_START, protocol.parse_peak, protocol.peak_words)}
EMMA_WRITES = {entry[0]: entry for entry in (*emma.EMMA_SETTINGS, *emma.EMMA_CAPACITY)}
EMMA_PERIODS = {"emma_tou_periods": (emma.EMMA_TOU_START, protocol.TOU_SIZE, protocol.parse_tou, protocol.tou_words,
                                     protocol.tou_text),
                "emma_peak_periods": (emma.EMMA_PEAK_START, protocol.PEAK_SIZE, protocol.parse_peak, protocol.peak_words,
                                      protocol.peak_text)}
CHARGER_WRITES = {entry[0]: (entry, 0) for entry in emma.CHARGER_SETTINGS}
CHARGER_WRITES.update({entry[0]: (entry, 1) for entry in emma.CONNECTOR_SETTINGS})   # the connector: the next unit
FORCED = {"forced_charge": (1, 0), "forced_discharge": (2, 0), "forced_charge_soc": (1, 1),
          "forced_discharge_soc": (2, 1)}


class _System:
    """What the driver knows of one inverter."""

    def __init__(self):
        self.readings = {}
        self.settings = {}
        self.read_at = {}
        self.absent = {}           # block -> when it was refused (looked for again after an hour)
        self.failures = 0
        self.problem = None
        self.day = date.today()
        self.strings = None
        self.login = None          # None: not known yet; "none": not needed (a Smart Dongle); else the time
        self.login_link = None
        self.optimizers = {}       # address -> what the inverter's files tell of it
        self.optimizer_login = None   # the account the inverter refused for the optimizers' files (not tried again)
        self.lock = threading.Lock()


class HuaweiDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory: Callable | None = None, catalog: Catalog | None = None):
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._links = {}
        self._systems: dict[str, _System] = {}
        self._lock = threading.Lock()
        self.intervals = dict(INTERVALS) if connection_factory is None else {"absent": INTERVALS["absent"]}
        self.clock = time.monotonic
        self.today = date.today

    @staticmethod
    def family(model: dict) -> str:
        return {EMMA: "emma", CHARGER: "charger"}.get(model["name"], "inverter")

    def _unit(self, device: dict, model: dict) -> int:
        """The unit id the EMMA or the charger answers on: the address's when it gives one, else theirs."""
        address = device.get("address") or ""
        if modbus.is_modbus(address) and "unit=" in address:
            return modbus.parse(address)["unit"]
        return emma.EMMA_UNIT if self.family(model) == "emma" else emma.CHARGER_UNIT

    def model_for(self, device: dict) -> dict:
        name = (device.get("product") or device.get("model")) if isinstance(device, dict) else None
        return next((model for model in self.models["models"] if model["name"] == name), self.models["models"][0])

    def _link(self, address: str):
        if self._factory:
            return self._factory(address)
        if modbus.is_modbus(address):   # RS485: a converter, or the controller's own serial port
            return modbus.ModbusLink(address)
        from drivers.huawei.connection import HuaweiConnection
        return HuaweiConnection(address)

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

    # ---- the frames ---------------------------------------------------------------------------------------------

    @staticmethod
    def _read(link, start: int, count: int, unit: int = protocol.UNIT) -> list[int]:
        message = {"pdu": protocol.read_pdu(start, count), **({"unit": unit} if unit != protocol.UNIT else {})}
        try:
            return protocol.registers(link.request(message), count)
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None

    def _block(self, link, table, unit: int = protocol.UNIT) -> dict:
        start, size = protocol.span(table)
        return protocol.decode(table, self._read(link, start, size, unit), start)

    def _pack(self, link, unit: int, pack: int) -> dict:
        """One battery pack's values; a pack that is not there (no serial number) counts as refused."""
        found = self._block(link, protocol.pack_table(unit, pack))
        if not found.get("u%dp%d_serial" % (unit, pack)):
            raise protocol.ModbusError(2)
        return found

    @staticmethod
    def _file(link, file_type: int, query: bytes = b"") -> bytes:
        """One file uploaded from the inverter (function 0x41): started, read frame by frame, its CRC checked."""
        try:
            length, size = protocol.file_started(link.request({"pdu": protocol.file_start_pdu(file_type, query)}),
                                                 file_type)
            if length > MAX_FILE:
                raise DriverError("protocol_error", "a file of %d bytes" % length)
            data, frame = b"", 0
            while frame * size < length:
                data += protocol.file_frame(link.request({"pdu": protocol.file_frame_pdu(file_type, frame)}), file_type,
                                            frame)
                frame += 1
            crc = protocol.file_crc(link.request({"pdu": protocol.file_complete_pdu(file_type)}), file_type)
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None
        if crc != modbus.crc16(data):
            raise DriverError("protocol_error", "file 0x%02x: a wrong CRC" % file_type)
        return data

    @staticmethod
    def _write(link, register: int, values: list[int], unit: int = protocol.UNIT) -> None:
        message = {"pdu": protocol.write_pdu(register, values), **({"unit": unit} if unit != protocol.UNIT else {})}
        try:
            protocol.written(link.request(message))
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None

    # ---- reading ----------------------------------------------------------------------------------------------

    def _optional(self, system: _System, name: str, read, silent_too: bool = False) -> dict:
        """A part the inverter may not have (a meter, a battery, optimisers): refused once, asked again hourly.
        silent_too: no answer at all counts as refused too (another unit id behind the link: the Smart Dongle's)."""
        refused = system.absent.get(name)
        if refused is not None and self.clock() - refused < self.intervals.get("absent", 0):
            return {}
        refusals = (protocol.ModbusError, DriverError) if silent_too else (protocol.ModbusError,)
        try:
            found = read()
        except refusals:
            system.absent[name] = self.clock()
            return {}
        system.absent.pop(name, None)
        return found

    def _read_values(self, link, model: dict, system: _System) -> dict:
        found = {}
        for table in protocol.INVERTER_BLOCKS.values():
            found.update(self._block(link, table))
        system.strings = found.get("pv_strings") or system.strings or 0
        if system.strings:
            found.update(self._block(link, protocol.pv_table(system.strings)))
        for name, table in protocol.OPTIONAL_BLOCKS.items():
            found.update(self._optional(system, name, lambda table=table: self._block(link, table)))
        if self._has_battery(model):
            for name, table in protocol.BATTERY_BLOCKS.items():
                found.update(self._optional(system, name, lambda table=table: self._block(link, table)))
            found.update(self._packs(link, system, found))
        if not isinstance(link, modbus.ModbusLink):   # on the RS485 port itself there is no Smart Dongle
            found.update(self._optional(system, "dongle", lambda: self._block(link, protocol.DONGLE, protocol.DONGLE_UNIT),
                                        silent_too=True))
        return self._derived(found)

    def _packs(self, link, system: _System, found: dict) -> dict:
        """The second unit (when it runs) and each unit's battery packs (those with a serial number)."""
        if found.get("unit2_status") in (None, 0):   # no second unit (offline)
            for key in [key for key in found if key.startswith("unit2_")]:
                found.pop(key)
            units = (1,)
        else:
            units = (1, 2)
        packs = {}
        for unit in units:
            for pack in range(1, protocol.PACKS_PER_UNIT + 1):
                packs.update(self._optional(system, "pack_%d_%d" % (unit, pack),
                                            lambda unit=unit, pack=pack: self._pack(link, unit, pack)))
        present = [(unit, pack) for unit in units for pack in range(1, 4) if "u%dp%d_serial" % (unit, pack) in packs]
        if present:
            extras = protocol.pack_extra_table
            temperatures = tuple(entry for unit in (1, 2) for pack in (1, 2, 3) for entry in extras(unit, pack)[:2])
            calibration = tuple(extras(unit, pack)[2] for unit in (1, 2) for pack in (1, 2, 3))
            more = {**self._optional(system, "pack_temperatures", lambda: self._block(link, temperatures)),
                    **self._optional(system, "pack_calibration", lambda: self._block(link, calibration))}
            packs.update({key: value for key, value in more.items() if tuple(map(int, key[1:4:2])) in present})
        return packs

    @staticmethod
    def _has_battery(model: dict) -> bool:
        return any(spec["channel"] == 3 for spec in model["channels"])

    @staticmethod
    def _derived(found: dict) -> dict:
        for n in range(1, protocol.MAX_STRINGS + 1):
            voltage, current = found.get("pv%d_voltage" % n), found.get("pv%d_current" % n)
            if voltage is not None and current is not None:
                found["pv%d_power" % n] = round(voltage * current)
        trackers = found.get("mpp_trackers") or 0
        for n in range(trackers + 1, 5):   # the MPP trackers the inverter does not have
            found.pop("mppt%d_dc_energy" % n, None)
        alarm, count = protocol.alarm_of(found)
        found["alarm"], found["alarm_count"] = alarm, count
        if found.get("state_3") is not None:
            found["grid_state"] = protocol.GRID_STATES[found["state_3"] & 1]
        for key, enum in protocol.ENUMS.items():
            if isinstance(found.get(key), int):
                found[key] = enum.get(found[key], "unknown")
        if found.get("device_status"):
            found["inverter_on"] = found["device_status"] not in protocol.STOPPED
        if found.get("active_power") is not None and found.get("meter_power") is not None and found.get("meter_status") == "normal":
            found["house_consumption"] = max(0, found["active_power"] - found["meter_power"])
        if found.get("meter_status") == "offline":
            for key in [key for key in found if key.startswith("meter_") and key not in ("meter_status", "meter_type")]:
                found.pop(key)
        return found

    def _read_settings(self, link, model: dict, system: _System) -> dict:
        found = {}
        for name, table in protocol.INVERTER_SETTINGS.items():
            found.update(self._optional(system, "set_" + name, lambda table=table: self._block(link, table)))
        if self._has_battery(model) and "battery" not in system.absent:
            for name, table in protocol.BATTERY_SETTINGS.items():
                found.update(self._optional(system, "set_" + name, lambda table=table: self._block(link, table)))
            for key, (start, _, _) in PERIODS.items():
                if key == "lg_tou_periods" and system.readings.get("battery_product") != "lg_resu":
                    continue   # an LG RESU's prices: only with an LG RESU
                size = {protocol.TOU_START: protocol.TOU_SIZE, protocol.FIXED_START: protocol.FIXED_SIZE,
                        protocol.PEAK_START: protocol.PEAK_SIZE, protocol.LG_TOU_START: protocol.LG_TOU_SIZE}[start]
                text = {protocol.TOU_START: protocol.tou_text, protocol.FIXED_START: protocol.fixed_text,
                        protocol.PEAK_START: protocol.peak_text, protocol.LG_TOU_START: protocol.lg_tou_text}[start]
                words = self._optional(system, key, lambda start=start, size=size: {"words": self._read(link, start, size)})
                if words:
                    try:
                        found[key] = text(words["words"])
                    except Exception:  # noqa: BLE001 - a schedule the inverter keeps in another form: not shown
                        pass
        for key in ("mppt_scanning", "charge_from_grid", "backup_off_grid", "ess_low_power"):
            if isinstance(found.get(key), int):
                found[key] = bool(found[key])
        for key, enum in protocol.ENUMS.items():
            if isinstance(found.get(key), int):
                found[key] = enum.get(found[key], "unknown")
        return found

    def _due(self, system: _System, source: str) -> bool:
        return self.clock() - system.read_at.get(source, -1e9) >= self.intervals.get(source, 0)

    # ---- the EMMA and the SCharger ----------------------------------------------------------------------------

    def _table(self, link, table, unit: int) -> dict:
        """A table longer than one read, in parts."""
        found = {}
        for part in protocol.chunks(table):
            found.update(self._block(link, part, unit))
        return found

    @staticmethod
    def _named(found: dict, enums: dict, switches=()) -> dict:
        for key, enum in enums.items():
            if isinstance(found.get(key), int):
                found[key] = enum.get(found[key], "unknown")
        for key in switches:
            if isinstance(found.get(key), int):
                found[key] = bool(found[key])
        return found

    def _read_emma(self, link, system: _System, unit: int) -> dict:
        found = self._table(link, emma.EMMA_VALUES, unit)
        for name, table in (("meter", emma.EMMA_METER), ("external", emma.EMMA_EXTERNAL)):
            found.update(self._optional(system, "emma_" + name, lambda table=table: self._block(link, table, unit)))
        if not found.get("external_voltage_a"):   # no external meter on the EMMA
            for key in [key for key in found if key.startswith("external_")]:
                found.pop(key)
        found["grid_power"] = found.get("feed_in_power")
        return found

    def _read_emma_settings(self, link, system: _System, unit: int) -> dict:
        found = self._named(self._table(link, emma.EMMA_INFO + emma.EMMA_PLANT, unit), emma.EMMA_ENUMS)
        found.update(self._optional(system, "emma_settings", lambda: self._table(link, emma.EMMA_SETTINGS, unit)))
        battery = found.get("battery_product") not in (None, "none") or bool(system.readings.get("rated_ess_capacity"))
        if battery and found.get("battery_product") != "lg_resu":
            found.update(self._optional(system, "emma_capacity", lambda: self._block(link, emma.EMMA_CAPACITY, unit)))
        if battery:
            for key, (start, size, _, _, text) in EMMA_PERIODS.items():
                if key == "emma_peak_periods" and "capacity_control_mode" not in found:
                    continue
                words = self._optional(system, key, lambda start=start, size=size: {"words": self._read(link, start, size, unit)})
                if words:
                    try:
                        found[key] = text(words["words"])
                    except Exception:  # noqa: BLE001 - periods the EMMA keeps in another form: not shown
                        pass
        else:   # the battery's settings only with a battery
            for key in ("ess_control_mode", "excess_pv_use", "tou_grid_charge_power"):
                found.pop(key, None)
        found["phase_balance"] = bool(found["phase_balance"]) if isinstance(found.get("phase_balance"), int) else None
        devices = self._optional(system, "emma_devices", lambda: {"devices": self._devices(link, unit)}, silent_too=True)
        if devices:
            found["devices"] = emma.device_text(devices["devices"]) or "–"
        return self._named(found, emma.EMMA_ENUMS)

    def _devices(self, link, unit: int) -> list[dict]:
        """The EMMA's device list (what it found, with their unit ids)."""
        objects, start = {}, emma.DEVICE_LIST_START
        for _ in range(32):
            message = {"pdu": emma.device_list_pdu(start), **({"unit": unit} if unit != protocol.UNIT else {})}
            try:
                part, start = emma.device_list_answer(link.request(message))
            except ValueError as error:
                raise DriverError("protocol_error", str(error)) from None
            objects.update(part)
            if start is None:
                break
        return emma.parse_devices(objects)

    def _read_charger(self, link, system: _System, unit: int) -> dict:
        found = self._block(link, emma.CHARGER_VALUES, unit)
        found.update(self._optional(system, "connector", lambda: self._block(link, emma.CONNECTOR_VALUES, unit + 1),
                                    silent_too=True))
        if found.get("departure") == protocol.time_text(0):
            found.pop("departure")   # no departure planned
        for phase in "bc":   # a single-phase charger: its other phases are not there
            if not found.get("voltage_" + phase):
                found.pop("voltage_" + phase, None)
                found.pop("gun_voltage_" + phase, None)
                found.pop("gun_current_" + phase, None)
        return self._named(found, emma.CHARGER_ENUMS)

    def _read_charger_settings(self, link, system: _System, unit: int) -> dict:
        found = {**self._table(link, emma.CHARGER_INFO, unit), **self._table(link, emma.CHARGER_SETTINGS, unit)}
        found.update(self._optional(system, "connector_settings",
                                    lambda: self._table(link, emma.CONNECTOR_SETTINGS, unit + 1), silent_too=True))
        return self._named(found, emma.CHARGER_ENUMS, emma.CHARGER_SWITCHES)

    def _set_emma(self, link, system: _System, unit: int, write: str, value) -> None:
        if write in EMMA_PERIODS:
            start, _, parse, words, _ = EMMA_PERIODS[write]
            try:
                periods = parse(value)
            except ValueError as error:
                raise DriverError("invalid_value", str(error)) from None
            self._write(link, start, words(periods), unit)
            return
        entry = EMMA_WRITES.get(write)
        if entry is None:
            raise DriverError("unsupported", "nothing to write for %s" % write)
        name, register, kind, scale, _ = entry
        if name in emma.EMMA_ENUMS:
            value = self._code(emma.EMMA_ENUMS[name], value)
        elif isinstance(value, bool):
            value = int(value)
        if name == "peak_shaving_soc":
            low, high = system.settings.get("peak_soc_min"), system.settings.get("peak_soc_max")
            if low is not None and high and not low <= value <= high:
                raise DriverError("invalid_value", "the EMMA takes %s-%s %%" % (low, high))
        self._write(link, register, protocol.to_words(value, kind, scale), unit)

    def _set_charger(self, link, system: _System, unit: int, write: str, value) -> None:
        if write not in CHARGER_WRITES:
            raise DriverError("unsupported", "nothing to write for %s" % write)
        (name, register, kind, scale, _), offset = CHARGER_WRITES[write]
        if name in emma.CHARGER_ENUMS:
            value = self._code(emma.CHARGER_ENUMS[name], value)
        elif isinstance(value, bool):
            value = int(value)
        known = {**system.readings, **system.settings}
        limits = {"dynamic_power_threshold": ("min_charging_power", "max_fixed_power"),
                  "orderly_charging_power": ("min_charging_power", "max_charging_power"),
                  "gun_max_current": (None, "cable_max_current")}
        if name in limits:   # the charger's own limits (the cable's for the current)
            low, high = (known.get(key) if key else None for key in limits[name])
            if low and value < low or high and value > high:
                raise DriverError("invalid_value", "between %s and %s" % (low or 0, high))
        self._write(link, register, protocol.to_words(value, kind, scale), unit + offset)

    @staticmethod
    def _code(enum: dict, value) -> int:
        try:
            return protocol.code_of(enum, value)
        except KeyError:
            raise DriverError("invalid_value", "%s is not one of %s" % (value, ", ".join(enum.values()))) from None

    def _read_optimizers(self, link, device: dict, system: _System) -> None:
        """The optimizers' own data from the inverter's files: who they are hourly, their values every 5 minutes. A
        direct link logs in first; an account it refuses is not tried again for this (the installer's account would
        be locked), and a failure keeps the last values: the inverter itself stays online."""
        account = device.get("key") or ""
        if system.optimizer_login == account:
            return
        before = system.login
        try:
            self._login(link, device, system)
        except DriverError as error:
            if error.code == "auth_failed":
                system.optimizer_login, system.login = account, before
            return
        try:
            if not system.optimizers or self._due(system, "optimizer_info"):
                info = protocol.parse_optimizer_info(self._file(link, protocol.OPTIMIZER_INFO_FILE))
                system.optimizers = {address: dict(item) for address, item in info.items()
                                     if 1 <= address <= MAX_OPTIMIZER_ADDRESS}
                system.read_at["optimizer_info"] = self.clock()
            words = self._read(link, protocol.SET_TIME[0][1], 2)
            now = (words[0] << 16) | words[1]
            data = protocol.parse_optimizer_data(self._file(
                link, protocol.OPTIMIZER_DATA_FILE, protocol.optimizer_query(now - protocol.OPTIMIZER_QUERY_SECONDS, now)))
        except ValueError:
            return
        for address, item in system.optimizers.items():
            for key in protocol.OPTIMIZER_VALUES:
                item.pop(key, None)
            item.update(data.get(address, {}))

    def _refresh(self, link, model: dict, system: _System, device: dict | None = None) -> None:
        family = self.family(model)
        unit = self._unit(device or {}, model) if family != "inverter" else protocol.UNIT
        if self._due(system, "values"):
            try:
                if family == "emma":
                    found = self._read_emma(link, system, unit)
                elif family == "charger":
                    found = self._read_charger(link, system, unit)
                else:
                    found = self._read_values(link, model, system)
            except (DriverError, protocol.ModbusError) as error:
                code = error.code if isinstance(error, DriverError) else "protocol_error"
                system.failures += 1
                if system.failures >= FAILURES_OFFLINE or not system.readings:
                    system.problem = code
                    kept = {key: system.readings[key] for key in ENERGIES if key in system.readings}
                    if self.today() != system.day:
                        kept.update({key: 0 for key in DAILY if key in kept})
                    system.readings = kept
                return
            system.failures, system.problem = 0, None
            system.readings, system.day = found, self.today()
            system.read_at["values"] = self.clock()
        if system.problem is None and self._due(system, "settings"):
            try:
                if family == "emma":
                    system.settings = self._read_emma_settings(link, system, unit)
                elif family == "charger":
                    system.settings = self._read_charger_settings(link, system, unit)
                else:
                    system.settings = self._read_settings(link, model, system)
            except (DriverError, protocol.ModbusError):
                pass  # the last ones stay
            system.read_at["settings"] = self.clock()
        if family == "inverter" and system.problem is None and device is not None and self._due(system, "optimizers"):
            if system.readings.get("optimizers"):
                self._optional(system, "optimizer_files", lambda: self._read_optimizers(link, device, system) or {},
                               silent_too=True)
            else:
                system.optimizers = {}
            system.read_at["optimizers"] = self.clock()

    # ---- state --------------------------------------------------------------------------------------------------

    def read_state(self, device: dict) -> DeviceModel:
        model = self.model_for(device)
        link = self.setup(device)
        system = self._systems[device["id"]]
        with system.lock:
            self._refresh(link, model, system, device)
            values = {**system.readings, **(system.settings if system.problem is None else {})}
            result = self._build(device, model, values, system.optimizers if system.problem is None else {})
            if system.problem is not None:
                result.online, result.problem = False, system.problem
            elif system.login == "refused":
                result.problem = "auth_failed"
        result.firmware = system.readings.get("model_name") or None
        return result

    @staticmethod
    def _layout(model: dict, optimizers: dict) -> list[dict]:
        """The model's channels, the optimizer's (the template) repeated for each optimizer the inverter has."""
        channels = [item for item in model["channels"] if item["channel"] < OPTIMIZER]
        template = next((item for item in model["channels"] if item["channel"] > OPTIMIZER), None)
        if template is not None:
            channels += [dict(template, channel=OPTIMIZER + address) for address in sorted(optimizers)]
        return channels

    @staticmethod
    def _optimizer_values(item: dict) -> dict:
        """An optimizer's readings (its channel's own: "optimizer_<name>")."""
        values = {"optimizer_" + key: item.get(key) for key in ("online", "string", "position", "serial", "software",
                                                                 *protocol.OPTIMIZER_VALUES) if key != "alarms"}
        values["optimizer_model"] = item.get("model") or None
        alarms = item.get("alarms")
        if alarms is not None:
            values["optimizer_alarm"] = alarms[0] if alarms else "no_alarm"
            values["optimizer_alarm_count"] = len(alarms)
        return values

    def _build(self, device: dict, model: dict, values: dict, optimizers: dict | None = None) -> DeviceModel:
        names = device.get("channel_names") or {}
        optimizers = optimizers or {}
        channels = []
        for spec_channel in self._layout(model, optimizers):
            index = spec_channel["channel"]
            optimizer = optimizers.get(index - OPTIMIZER) if index > OPTIMIZER else None
            found = self._optimizer_values(optimizer) if optimizer is not None else values
            items = []
            for raw in spec_channel["capabilities"]:
                source = raw.get("driver") or {}
                if raw["type"] == "power_meter":
                    state = {prop: found.get(reading) for prop, reading in source.items()}
                    if all(value is None for value in state.values()):
                        continue
                elif raw["type"] == "button":
                    if index == 3 and found.get("battery_soc") is None:
                        continue
                    state = {}
                else:
                    value = found.get(source.get("reading"))
                    if value is None:
                        continue
                    state = {"value": value}
                item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                item.state = state
                items.append(item)
            if not any(item.type != "button" for item in items):
                continue
            label = spec_channel.get("label")
            if optimizer is not None:
                label = "Optimizer {n}".replace("{n}", str(index - OPTIMIZER))
            own = optimizer.get("alias") if optimizer is not None else None
            name = names.get(str(index)) or own or (label if index != 1 else None)
            channels.append(Channel(index, items, name=name, label=label))
        return DeviceModel(device["id"], self.id, channels, model=model["name"], online=True)

    # ---- commands -----------------------------------------------------------------------------------------------

    def _spec(self, model: dict, address: Address) -> dict:
        for spec_channel in model["channels"]:
            if spec_channel["channel"] != address.channel:
                continue
            for raw in spec_channel["capabilities"]:
                item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                if item.type == address.capability and item.instance == address.instance:
                    return raw
        raise DriverError("unsupported", "no %s on channel %d" % (address.capability, address.channel))

    def execute(self, device: dict, address: Address, command: dict) -> dict:
        model = self.model_for(device)
        raw = self._spec(model, address)
        source = raw.get("driver") or {}
        link = self.setup(device)
        system = self._systems[device["id"]]
        with system.lock:
            if raw["type"] == "button" and command.get("action") == "press" and source.get("action"):
                self._writing(link, device, system, lambda: self._press(link, system, source["action"]))
                answer = {}
            else:
                if not source.get("write") or "set" not in command:
                    raise DriverError("unsupported", "only the settings can be set")
                item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                answer = self.catalog.check_set(item, command["set"])
                family = self.family(model)
                if family == "inverter":
                    self._writing(link, device, system, lambda: self._set(link, system, source["write"], answer["value"]))
                else:   # the EMMA and the charger write without a login
                    setter = self._set_emma if family == "emma" else self._set_charger
                    try:
                        setter(link, system, self._unit(device, model), source["write"], answer["value"])
                    except protocol.ModbusError as error:
                        raise DriverError("unsupported", "it refused it (%s)" % error) from None
            system.read_at.pop("settings", None)
            system.read_at.pop("values", None)
        return dict(answer)

    def _account(self, device: dict) -> tuple[str, str]:
        try:
            account = json.loads(device.get("key") or "")
        except ValueError:
            account = None
        if isinstance(account, dict) and isinstance(account.get("password"), str) and account["password"]:
            return (account.get("username") or protocol.DEFAULT_USER), account["password"]
        return protocol.DEFAULT_USER, protocol.DEFAULT_PASSWORD

    def _login(self, link, device: dict, system: _System) -> None:
        """Logs in when the inverter wants it (a direct link); a Smart Dongle refuses the function: not needed."""
        if system.login == "none":
            return
        fresh = system.login not in (None, "refused") and system.login_link == getattr(link, "connected_at", None) \
            and self.clock() - system.login < LOGIN_SECONDS
        if fresh:
            return
        try:
            seed = protocol.challenge(link.request({"pdu": protocol.challenge_pdu()}))
        except protocol.ModbusError:
            system.login = "none"
            return
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None
        user, password = self._account(device)
        mine = secrets.token_bytes(16)
        try:
            accepted = protocol.login_ok(link.request({"pdu": protocol.login_pdu(user, password, seed, mine)}), password, mine)
        except (ValueError, protocol.ModbusError):
            accepted = False
        if not accepted:
            system.login = "refused"
            raise DriverError("auth_failed", "the inverter refused the login of %r" % user)
        system.login, system.login_link = self.clock(), getattr(link, "connected_at", None)

    def _writing(self, link, device: dict, system: _System, write) -> None:
        self._login(link, device, system)
        try:
            write()
        except protocol.ModbusError as error:
            if error.code >= 0x80 and system.login != "none":
                system.login = None          # the session expired: once more after a new login
                self._login(link, device, system)
                try:
                    write()
                    return
                except protocol.ModbusError as again:
                    error = again
            if error.code >= 0x80:
                raise DriverError("auth_failed", "no permission to write") from None
            raise DriverError("unsupported", "the inverter refused it (%s)" % error) from None

    def _set(self, link, system: _System, write: str, value) -> None:
        if write == "inverter_on":
            self._write(link, protocol.STARTUP if value else protocol.SHUTDOWN, [1])
            return
        if write in PERIODS:
            start, parse, words = PERIODS[write]
            try:
                periods = parse(value)
            except ValueError as error:
                raise DriverError("invalid_value", str(error)) from None
            self._write(link, start, words(periods))
            return
        entry = SETTINGS.get(write)
        if entry is None:
            raise DriverError("unsupported", "nothing to write for %s" % write)
        name, register, kind, scale, _ = entry
        if name in protocol.ENUMS:
            try:
                value = protocol.code_of(protocol.ENUMS[name], value)
            except KeyError:
                raise DriverError("invalid_value", "%s is not a %s" % (value, name)) from None
        elif isinstance(value, bool):
            value = int(value)
        if name in ("forced_charge_power", "forced_discharge_power", "max_charging_power", "max_discharging_power",
                    "grid_charge_power"):
            limit = system.readings.get("max_discharge_power" if "discharg" in name else "max_charge_power")
            if name == "grid_charge_power" and system.settings.get("grid_charge_power_max"):
                limit = min(limit or 1 << 31, system.settings["grid_charge_power_max"])   # the inverter's own maximum
            if limit and value > limit:
                raise DriverError("invalid_value", "at most %d W" % limit)
        self._write(link, register, protocol.to_words(value, kind, scale))

    def _press(self, link, system: _System, action: str) -> None:
        if action == "forced_stop":
            self._write(link, 47100, [0])
            self._write(link, 47247, [0, 0])
            self._write(link, 47249, [0, 0])
            return
        if action not in FORCED:
            raise DriverError("unsupported", "no button %s" % action)
        direction, target = FORCED[action]
        # What was set a moment ago is on the inverter, not yet in the last read: read it now.
        settings = {**self._block(link, protocol.SET_GRID_CHARGE), **self._block(link, protocol.SET_BATTERY)}
        power = settings.get("forced_charge_power" if direction == 1 else "forced_discharge_power") or 0
        if not power:
            raise DriverError("invalid_value", "set the forced power first")
        if target == 0 and not settings.get("forced_period"):
            raise DriverError("invalid_value", "set the duration first")
        self._write(link, 47246, [target])
        self._write(link, 47100, [direction])

    # ---- adding -------------------------------------------------------------------------------------------------

    @staticmethod
    def single_phase(model_name: str) -> bool:
        return re.search(r"-L\d|-LB\d|-LC\d", model_name or "") is not None

    def pair_step(self, step: str, data: dict) -> PairStep:
        """confirm_device: the inverter answers at the address; its model name tells one or three phases, the
        battery registers whether a LUNA2000 is there. An account given (the installer's) is checked by a login."""
        if step != "confirm_device" or not isinstance(data, dict):
            return PairStep("error", code="unsupported")
        address = data.get("address")
        if not isinstance(address, str) or not address.strip() or len(address.strip()) > 120:
            return PairStep("error", code="invalid_value")
        address = address.strip()
        try:
            if modbus.is_modbus(address):
                modbus.parse(address)
            else:
                from drivers.huawei.connection import split_address
                split_address(address)
            link = self._link(address)
        except DriverError as error:
            return PairStep("error", code=error.code)
        try:
            found = self._other_device(link, address)
            if found is not None:
                return PairStep("done", data={"driver": self.id, "address": address, "model": found[0], "key": "",
                                              "id": found[1] or address})
            info = self._block(link, protocol.INFO)
            try:
                battery = self._block(link, protocol.BATTERY_MODEL).get("battery_product") == 2 or \
                    bool(self._block(link, protocol.BATTERY).get("rated_capacity"))
            except protocol.ModbusError:
                battery = False
            if data.get("key"):
                system = _System()
                self._login(link, data, system)
        except protocol.ModbusError:
            return PairStep("error", code="protocol_error")
        except DriverError as error:
            return PairStep("error", code=error.code)
        finally:
            if not self._factory and hasattr(link, "close"):
                link.close()
        single = self.single_phase(info.get("model_name"))
        name = (HYBRID_1 if battery else SINGLE) if single else HYBRID_3 if battery else GRID
        return PairStep("done", data={"driver": self.id, "address": address, "model": name,
                                      "key": data.get("key") or "", "id": info.get("serial_number") or address})

    def _other_device(self, link, address: str) -> tuple[str, str] | None:
        """An EMMA (on unit 0, or the unit the address gives) or an SCharger (on unit 1, or the address's): (its
        model, its serial number); None: an inverter (or nothing that says otherwise)."""
        given = modbus.is_modbus(address) and "unit=" in address
        units = [modbus.parse(address)["unit"]] if given else [emma.EMMA_UNIT, emma.CHARGER_UNIT]
        for unit in units:
            try:
                name = self._block(link, protocol.INFO[:1], unit).get("model_name") or ""
            except (protocol.ModbusError, DriverError):
                if given:
                    raise   # nothing on the unit the address gives
                continue
            if name.startswith(emma.EMMA_PREFIX) and unit == units[0]:
                serial = self._block(link, (("serial", 30015, "str10", 1, "Serial number"),), unit).get("serial")
                return EMMA, serial
            if name.startswith(emma.CHARGER_PREFIX):
                serial = self._block(link, (("serial", 30015, "str16", 1, "Serial number"),), unit).get("serial")
                return CHARGER, serial
            if name and not given:
                return None   # an inverter (it answers on unit 0 too behind a Smart Dongle)
        return None

    def diagnostics(self, device: dict) -> dict:
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._systems.get(device["id"]))
