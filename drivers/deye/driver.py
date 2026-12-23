"""Deye inverters: the capability layer.

One device is one inverter behind its Solarman data logger. A hybrid has these channels: 1 the inverter (PV strings,
production, the house's consumption and the backup output, status, faults, its information), 2 the grid (import and
export, per phase, the CTs, the export settings, grid peak shaving and the grid protection limits), 3 the battery
(charge, power, the BMS's values, its currents, levels and voltages, charging from the grid or the generator, the
time-of-use programs), 4 the generator port (a generator, a SmartLoad or a microinverter on the GEN input); a
three-phase hybrid also its battery packs (channels 11–30, as many as the BMS reports). A string inverter and a
microinverter have only the first (a microinverter with its output limit and its grid protection settings).

Every register is described once, in registers.py (a field: where, how, what it is called, where it shows, whether it
can be set). models.json is made from those tables; each capability says what it reads ("driver": {"reading": id}, a
meter's {property: id}) and what it writes ("write": id), a button its action, a setting kept by the controller its
"store". A real inverter is read at Home Assistant's pace (the values every 30 s, the settings and the battery packs
every 5 minutes, its information hourly) over one connection; the mock every time. Three failed reads in a row make it
offline (a string inverter or a microinverter sleeps at night); its counters are kept.

The logger's serial number (needed in every frame) is kept as the device's key: pairing asks the logger for it.
"""

import json
import os
import threading
import time
from datetime import date, datetime
from typing import Callable

from drivers._core import modbus
from drivers._core.address import Address
from drivers._core.catalog import Catalog, default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.deye import diagnostics, protocol
from drivers.deye import registers as maps

HYBRID_1 = "Deye single-phase hybrid inverter"
HYBRID_3 = "Deye three-phase hybrid inverter"
STRING = "Deye string inverter"
MICRO = "Deye microinverter"
MODEL_OF = {"hybrid1": HYBRID_1, "hybrid3": HYBRID_3, "string": STRING, "micro": MICRO}
FAMILY_OF = {name: family for family, name in MODEL_OF.items()}
INTERVALS = {"values": 30, "settings": 300, "packs": 300, "info": 3600}
FAILURES_OFFLINE = 3
# Counters kept while the inverter does not answer (a string inverter sleeps at night); the daily ones go to 0 at
# midnight.
DAILY = ("daily_yield", "battery_day_charge", "battery_day_discharge", "grid_day_import", "grid_day_export", "load_day",
         "inverter_day_energy", "generator_day_energy", "meter_load_day", "meter_day_export", "meter_day_import",
         "pv1_day_yield", "pv2_day_yield", "pv3_day_yield", "pv4_day_yield")
TOTALS = ("total_yield", "battery_total_charge", "battery_total_discharge", "grid_total_import", "grid_total_export",
          "load_total", "inverter_total_energy", "generator_total_energy", "meter_load_total", "meter_total_export",
          "meter_total_import", "pv1_total_yield", "pv2_total_yield", "pv3_total_yield", "pv4_total_yield")
# The controller keeps these for the driver (the inverter does not know them): Home Assistant's defaults.
STORED = {"battery_nominal_voltage": 48, "battery_cycle_rating": 6000}
SOC_LEVELS = ("battery_shutdown_soc", "battery_low_soc", "battery_restart_soc")
VOLTAGE_LEVELS = ("battery_shutdown_voltage", "battery_low_voltage", "battery_restart_voltage")
STATE_THRESHOLD = 50     # W: the battery is charging or discharging above it (Home Assistant's)
CAPACITY_SAMPLES = 50


class _System:
    """What the driver knows of one inverter."""

    def __init__(self):
        self.values, self.settings, self.info, self.packs = {}, {}, {}, {}
        self.read_at = {}
        self.failures = 0
        self.problem = None
        self.day = date.today()
        self.device_type = None
        self.capacity = []        # usable capacity estimates (kWh), and the run they are worked out from
        self.run = None
        self.lock = threading.Lock()

    @property
    def high_voltage(self) -> bool:
        return self.device_type in protocol.HIGH_VOLTAGE

    @property
    def readings(self) -> dict:  # what the diagnostics show
        return {**self.info, **self.values, **self.packs}


class DeyeDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory: Callable | None = None, catalog: Catalog | None = None):
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._links = {}
        self._systems: dict[str, _System] = {}
        self._lock = threading.Lock()
        self.intervals = dict(INTERVALS) if connection_factory is None else {}
        self.clock = time.monotonic
        self.today = date.today
        self.now = datetime.now

    def model_for(self, device: dict) -> dict:
        name = (device.get("product") or device.get("model")) if isinstance(device, dict) else None
        return next((model for model in self.models["models"] if model["name"] == name), self.models["models"][0])

    @staticmethod
    def serial_of(key: str | None) -> str | None:
        """The logger's serial from a record's key: ours (its digits), or the one the user gave in the account field
        ({"username": "", "password": "<serial>"}); None when there is none. A given one that is not a serial
        number is an "invalid_value"."""
        key = (key or "").strip()
        if key.startswith("{"):
            try:
                key = str(json.loads(key).get("password") or "").strip()
            except (ValueError, AttributeError):
                raise DriverError("invalid_value", "the logger's serial number is digits only") from None
        if not key:
            return None
        if not (key.isdigit() and 0 < int(key) < 2 ** 32):
            raise DriverError("invalid_value", "the logger's serial number is digits only")
        return key

    @classmethod
    def _full_address(cls, address: str, key: str | None) -> str:
        """The logger's serial (the key) joins the address, unless the address already has one (or is a Modbus
        link's, which needs none)."""
        if modbus.is_modbus(address):
            return address
        serial = cls.serial_of(key)
        return address if "#" in address or serial is None else "%s#%s" % (address, serial)

    def _link(self, address: str, key: str | None = None):
        if self._factory:
            return self._factory(address)
        if modbus.is_modbus(address):   # straight to the inverter's RS485 port: a converter, or the controller's own
            return modbus.ModbusLink(address)
        from drivers.deye.connection import DeyeConnection
        return DeyeConnection(self._full_address(address, key))

    def setup(self, device: dict):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                link = self._links[device["id"]] = self._link(device["address"], device.get("key"))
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
    def _words(link, wanted: list[int]) -> dict[int, int]:
        found = {}
        for start, count in protocol.plan(wanted):
            try:
                words = protocol.registers(link.request({"pdu": protocol.read_pdu(start, count)}), count)
            except ValueError as error:
                raise DriverError("protocol_error", str(error)) from None
            found.update({start + n: word for n, word in enumerate(words)})
        return found

    @staticmethod
    def _write(link, register: int, values: list[int]) -> None:
        try:
            protocol.written(link.request({"pdu": protocol.write_pdu(register, values)}))
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None
        except protocol.ModbusError as error:
            raise DriverError("unsupported", "the inverter refused it (%s)" % error) from None

    # ---- reading ----------------------------------------------------------------------------------------------

    @staticmethod
    def _fields(family: str, every: str) -> list:
        return [field for field in maps.FIELDS[family] if field.every == every]

    def _read(self, link, fields, system: _System) -> dict:
        return protocol.decode(fields, self._words(link, protocol.words_of(fields)), system.high_voltage)

    def _read_values(self, link, family: str, system: _System) -> dict:
        if system.device_type is None:
            system.device_type = self._read(link, [maps.FIELDS[family][0]], system).get("device_type")
        return self._read(link, self._fields(family, "values"), system)

    def _read_settings(self, link, family: str, system: _System) -> dict:
        fields = self._fields(family, "settings")
        starts, tou = maps.PROGRAMS.get(family), maps.TOU.get(family)
        wanted = protocol.words_of(fields) + protocol.program_words(family) + ([tou] if tou else [])
        words = self._words(link, wanted)
        found = protocol.decode(fields, words, system.high_voltage)
        if tou is not None:
            found["tou_enabled"], found["tou_days"] = bool(words[tou] & 1), protocol.days_text(words[tou])
        if starts:
            rows = {row: [words[start + n] for n in range(protocol.PROGRAM_SLOTS)] for row, start in starts.items()}
            found["tou_programs"] = protocol.programs_text(rows, system.high_voltage)
            found["tou_voltages"] = protocol.voltages_text(rows["voltage"], system.high_voltage)
        return found

    def _read_packs(self, link, system: _System) -> dict:
        count = min(maps.PACKS, self._words(link, [maps.PACK_COUNT])[maps.PACK_COUNT])
        found = {"pack_count": count}
        for n in range(1, count + 1):
            found.update(self._read(link, maps.pack_fields(n), system))
        return found

    def _due(self, system: _System, source: str) -> bool:
        return self.clock() - system.read_at.get(source, -1e9) >= self.intervals.get(source, 0)

    def _refresh(self, link, family: str, system: _System) -> None:
        if self._due(system, "values"):
            try:
                found = self._read_values(link, family, system)
            except (DriverError, protocol.ModbusError) as error:
                code = error.code if isinstance(error, DriverError) else "protocol_error"
                system.failures += 1
                if system.failures >= FAILURES_OFFLINE or not system.values:
                    system.problem = code
                    kept = {key: system.values[key] for key in DAILY + TOTALS if key in system.values}
                    if self.today() != system.day:
                        kept.update({key: 0 for key in DAILY if key in kept})
                    system.values = kept
                return
            system.failures, system.problem = 0, None
            system.values, system.day = found, self.today()
            system.read_at["values"] = self.clock()
        if system.problem is not None:
            return
        sources = [("info", lambda: self._read(link, self._fields(family, "info"), system)),
                   ("settings", lambda: self._read_settings(link, family, system))]
        if family == "hybrid3":
            sources.append(("packs", lambda: self._read_packs(link, system)))
        for source, read in sources:
            if self._due(system, source):
                try:
                    setattr(system, source, read())
                except (DriverError, protocol.ModbusError):
                    pass  # the last ones stay
                system.read_at[source] = self.clock()

    # ---- what is worked out from the values -------------------------------------------------------------------

    def _derived(self, family: str, device: dict, system: _System) -> dict:
        values = {**system.info, **system.values, **system.settings, **system.packs}
        for key, default in STORED.items():
            given = device.get(key)
            values[key] = given if type(given) in (int, float) else default
        mppts = values.get("mppts") or 0
        strings = [n for n in range(1, 9) if "pv%d_voltage" % n in values and (not mppts or n <= mppts)]
        for n in range(1, 9):
            if n not in strings:
                for name in ("voltage", "current", "power", "day_yield", "total_yield"):
                    values.pop("pv%d_%s" % (n, name), None)
        for n in strings:
            if "pv%d_power" % n not in values:
                values["pv%d_power" % n] = round(values["pv%d_voltage" % n] * values["pv%d_current" % n])
        if strings:
            values["pv_power"] = sum(values["pv%d_power" % n] for n in strings)
        values["faults"] = protocol.faults_of(values)
        values["alarms"] = protocol.alarms_of(values)
        if values.get("phases") == 1:   # a single-phase one: no second or third phase's values
            for key in [key for key in values if key.endswith(("_l2", "_l3", "_b", "_c", "_ab", "_bc", "_ca"))]:
                values.pop(key)
        if family.startswith("hybrid"):
            self._battery(values, system)
            self._losses(values)
        return values

    @staticmethod
    def _losses(values: dict) -> None:
        """What is lost in the inverter: what goes in (PV, the battery, the grid, a generator) less what comes out."""
        if all(key in values for key in ("battery_power", "inverter_power")) and "pv_power" in values:
            values["power_losses"] = max(0, round(values["pv_power"] + values["battery_power"] - values["inverter_power"]))
        for suffix, keys in (("day", ("grid_day_import", "daily_yield", "battery_day_discharge", "grid_day_export",
                                      "load_day", "battery_day_charge", "generator_day_energy")),
                             ("total", ("grid_total_import", "total_yield", "battery_total_discharge", "grid_total_export",
                                        "load_total", "battery_total_charge", "generator_total_energy"))):
            if all(key in values for key in keys[:6]):
                generator = values.get(keys[6], 0) if values.get("io_mode") in ("generator", "microinverter") else 0
                incoming = values[keys[0]] + values[keys[1]] + values[keys[2]] + generator
                values["losses_" + suffix] = round(max(0.0, incoming - values[keys[3]] - values[keys[4]] - values[keys[5]]), 1)

    def _battery(self, values: dict, system: _System) -> None:
        """The battery's state, its cycles and health worked out as Home Assistant does (from its nominal voltage
        and rated cycles, kept by the controller), and its usable capacity learnt from its charge counters."""
        power = values.get("battery_power")
        if isinstance(power, (int, float)):
            values["battery_state"] = "discharging" if power > STATE_THRESHOLD else "charging" \
                if power < -STATE_THRESHOLD else "idle"
        capacity = values.get("battery_capacity")
        corrected = values.get("battery_corrected_capacity")
        if capacity and corrected and abs(corrected - capacity) <= capacity * 0.05:
            capacity = corrected
        nominal, rating = values["battery_nominal_voltage"], values["battery_cycle_rating"]
        if capacity and nominal:
            full = capacity * nominal / 1000   # kWh
            if "battery_day_charge" in values:
                values["battery_cycles_day"] = round(values["battery_day_charge"] / full, 2)
            if "battery_total_charge" in values:
                values["battery_cycles_total"] = round(values["battery_total_charge"] / full, 2)
                if rating:
                    values["battery_soh"] = round(max(0.0, 100 - values["battery_total_charge"] / full / (rating * 0.05)), 2)
        self._learn_capacity(values, system)

    @staticmethod
    def _learn_capacity(values: dict, system: _System) -> None:
        """While the battery charges (or discharges) steadily, the energy counted for a change of its charge gives
        its usable capacity: kept as the middle of the last estimates."""
        soc, power = values.get("battery_soc"), values.get("battery_power")
        if not isinstance(soc, (int, float)) or not isinstance(power, (int, float)):
            return
        charging = power < -STATE_THRESHOLD
        if not charging and power <= STATE_THRESHOLD:
            system.run = None
        else:
            counter = values.get("battery_total_charge" if charging else "battery_total_discharge")
            if not isinstance(counter, (int, float)):
                return
            if system.run is None or system.run[0] != charging:
                system.run = (charging, soc, counter)
            elif abs(soc - system.run[1]) >= 10:   # a counter that went back (a new day, a reset) starts anew
                if counter > system.run[2] and (soc > system.run[1]) == charging:
                    system.capacity = (system.capacity + [(counter - system.run[2]) * 100 / abs(soc - system.run[1])])[
                        -CAPACITY_SAMPLES:]
                system.run = (charging, soc, counter)
        if system.capacity:
            middle = sorted(system.capacity)
            trimmed = middle[len(middle) // 10:len(middle) - len(middle) // 10] or middle
            values["battery_capacity_estimate"] = round(sum(trimmed) / len(trimmed), 1)

    # ---- state --------------------------------------------------------------------------------------------------

    def read_state(self, device: dict) -> DeviceModel:
        model = self.model_for(device)
        family = FAMILY_OF[model["name"]]
        link = self.setup(device)
        system = self._systems[device["id"]]
        with system.lock:
            self._refresh(link, family, system)
            if system.problem is None:
                values = self._derived(family, device, system)
            else:
                values = dict(system.values)
            result = self._build(device, model, values)
            if system.problem is not None:
                result.online, result.problem = False, system.problem
        result.firmware = values.get("control_firmware")
        return result

    def _build(self, device: dict, model: dict, values: dict) -> DeviceModel:
        names = device.get("channel_names") or {}
        channels = []
        for spec_channel in model["channels"]:
            index = spec_channel["channel"]
            items = []
            for raw in spec_channel["capabilities"]:
                source = raw.get("driver") or {}
                if raw["type"] == "power_meter":
                    state = {prop: values.get(reading) for prop, reading in source.items()}
                    if all(value is None for value in state.values()):
                        continue
                elif raw["type"] == "button":
                    if not values or (source.get("action") == "sync_clock" and "clock" not in values):
                        continue
                    state = {}
                else:
                    value = values.get(source.get("reading"))
                    if value is None:
                        continue
                    state = {"value": value}
                item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                item.state = state
                items.append(item)
            if not [item for item in items if item.type != "button"]:
                continue
            label = spec_channel.get("label")
            name = names.get(str(index)) or (label if index != 1 else None)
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
        family = FAMILY_OF[model["name"]]
        raw = self._spec(model, address)
        source = raw.get("driver") or {}
        item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
        link = self.setup(device)
        system = self._systems[device["id"]]
        if raw["type"] == "button":
            self.catalog.check_action(item, command.get("action"), command.get("args") or {})
            with system.lock:
                self._press(link, family, source.get("action"))
                system.read_at.pop("settings", None)
            return {"ok": True}
        if "set" not in command or not (source.get("write") or source.get("store")):
            raise DriverError("unsupported", "only the settings can be set")
        answer = dict(self.catalog.check_set(item, command["set"]))
        if source.get("store"):  # kept by the controller for the driver: nothing goes to the inverter
            return {**answer, "remember": {source["store"]: answer["value"]}}
        with system.lock:
            if system.device_type is None:
                self._read_values(link, family, system)
            self._set(link, family, system, source["write"], answer["value"])
            for key in ("settings", "values"):
                system.read_at.pop(key, None)
        return answer

    def _press(self, link, family: str, action: str | None) -> None:
        if action == "sync_clock":
            field = self._field(family, "clock")
            self._write(link, maps.word_list(field)[0], protocol.encode_field(field, self.now().strftime("%Y-%m-%d %H:%M:%S")))
        elif action in maps.EEPROM_ACTIONS and family == "micro":
            self._write(link, maps.EEPROM, [maps.EEPROM_ACTIONS[action][0]])
        else:
            raise DriverError("unsupported", "no such button")

    @staticmethod
    def _field(family: str, name: str):
        field = next((field for field in maps.FIELDS[family] if field.id == name and field.write), None)
        if field is None:
            raise DriverError("unsupported", "nothing to write for %s" % name)
        return field

    def _set(self, link, family: str, system: _System, write: str, value) -> None:
        tou = maps.TOU.get(family)
        starts = maps.PROGRAMS.get(family)
        if write in ("tou_enabled", "tou_days") and tou is not None:
            word = self._words(link, [tou])[tou]
            try:
                if write == "tou_enabled":
                    word = protocol.days_word(protocol.days_text(word), bool(value))
                else:
                    word = protocol.days_word(value, bool(word & 1))
            except ValueError as error:
                raise DriverError("invalid_value", str(error)) from None
            self._write(link, tou, [word])
            return
        if write == "tou_programs" and starts:
            try:
                rows = protocol.parse_programs(value, system.high_voltage)
            except ValueError as error:
                raise DriverError("invalid_value", str(error)) from None
            kept = self._words(link, [starts["charge"] + n for n in range(protocol.PROGRAM_SLOTS)])
            rows["charge"] = [(kept[starts["charge"] + n] & ~3) | code for n, code in enumerate(rows["charge"])]
            for row in ("time", "power", "soc", "charge"):
                self._write(link, starts[row], rows[row])
            return
        if write == "tou_voltages" and starts:
            try:
                self._write(link, starts["voltage"], protocol.parse_voltages(value, system.high_voltage))
            except ValueError as error:
                raise DriverError("invalid_value", str(error)) from None
            return
        if write in ("tou_enabled", "tou_days", "tou_programs", "tou_voltages"):
            raise DriverError("unsupported", "no time-of-use programs on this inverter")
        field = self._field(family, write)
        self._check_levels(system, write, value)
        words = maps.word_list(field)
        current = [self._words(link, [words[0]])[words[0]]] if field.kind in ("bit", "bits") else None
        try:
            encoded = protocol.encode_field(field, value, current, system.high_voltage)
        except ValueError as error:
            raise DriverError("invalid_value", str(error)) from None
        self._write(link, words[0], encoded)

    @staticmethod
    def _check_levels(system: _System, name: str, value) -> None:
        """The battery's levels stay in order: shutdown ≤ low ≤ restart (in % and in volts)."""
        for levels in (SOC_LEVELS, VOLTAGE_LEVELS):
            if name in levels:
                given = {key: system.settings.get(key) for key in levels}
                given[name] = value
                if None not in given.values() and not given[levels[0]] <= given[levels[1]] <= given[levels[2]]:
                    raise DriverError("invalid_value", "shutdown ≤ low ≤ restart level")

    # ---- adding -------------------------------------------------------------------------------------------------

    def discover(self, match):
        """A Solarman data logger that answered the broadcast "WIFIKIT-214028-READ" (UDP 48899) with its serial."""
        hit = match.get("udp_scan") if isinstance(match, dict) else None
        data = hit.get("data") if isinstance(hit, dict) else None
        found = protocol.parse_discovery(data.encode() if isinstance(data, str) else data or b"")
        if not found:
            return None
        return {"driver": self.id, "address": found["ip"], "ip": found["ip"], "mac": found["mac"],
                "name": "Deye", "product": self.manifest["name"]}

    def pair_step(self, step: str, data: dict) -> PairStep:
        """confirm_device: the logger answers at the address (its serial asked from it, or the key's); register 0
        tells the inverter's family, which is the model."""
        if step != "confirm_device" or not isinstance(data, dict):
            return PairStep("error", code="unsupported")
        address = data.get("address")
        if not isinstance(address, str) or not address.strip() or len(address.strip()) > 120:
            return PairStep("error", code="invalid_value")
        address = address.strip()
        identity = [field for field in maps.HYBRID1 if field.id in ("device_type", "serial_number")]
        try:
            if modbus.is_modbus(address):
                modbus.parse(address)
                given = None
            else:
                from drivers.deye.connection import split_address
                split_address(address)
                given = self.serial_of(data.get("key"))  # given by the user when the logger does not tell it
            link = self._link(address, given)
            info = protocol.decode(identity, self._words(link, protocol.words_of(identity)))
        except protocol.ModbusError:
            return PairStep("error", code="protocol_error")
        except DriverError as error:
            return PairStep("error", code=error.code)
        finally:
            if not self._factory and "link" in locals() and hasattr(link, "close"):
                link.close()
        family = protocol.DEVICE_TYPES.get(info.get("device_type"))
        if family is None:
            return PairStep("error", code="unsupported")
        serial = getattr(link, "serial", None) or given
        key = str(serial) if serial else ""
        return PairStep("done", data={"driver": self.id, "address": address.partition("#")[0], "model": MODEL_OF[family],
                                      "key": key, "id": info.get("serial_number") or address})

    def diagnostics(self, device: dict) -> dict:
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._systems.get(device["id"]))
