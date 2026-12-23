"""GoodWe inverters: the capability layer.

One device is one inverter. Its channels: 1 the inverter (the PV strings, the flow, the totals, the status, the
settings), 2 the smart meter, 3 the battery, 4 the back-up output, 5 the grid side (per phase). What a family does
not have is left out (a DT has no battery and no back-up output).

Each capability's spec in models.json says where its value comes from ("driver": {"reading": id}, a meter's
{property: id}) and, when it can be set, what it writes ("write": id). The runtime data is read every 10 s and the
settings every minute (Home Assistant's pace) on a real inverter; the mock every time. UDP may lose a packet: the
last readings stay until three reads in a row fail; then the inverter is offline (at night a grid inverter switches
off) and only its energy counters are kept (today's are 0 after midnight).
"""

import os
import struct
import threading
import time
from datetime import date, datetime
from typing import Callable

from drivers._core.address import Address
from drivers._core.catalog import Catalog, default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.goodwe import diagnostics, protocol

ET, ES, DT, MS = ("GoodWe ET / EH / BT / BH hybrid inverter", "GoodWe ES / EM / BP hybrid inverter",
                  "GoodWe DT / SDT three-phase inverter", "GoodWe MS / DNS / XS single-phase inverter")
FAMILIES = {ET: "ET", ES: "ES", DT: "DT", MS: "DT"}
INTERVALS = {"runtime": 10, "settings": 60}
FAILURES_OFFLINE = 3
ENERGIES = ("e_total", "e_day", "e_total_exp", "e_total_imp", "e_day_exp", "e_day_imp", "e_load_total", "e_load_day",
            "e_bat_charge_total", "e_bat_charge_day", "e_bat_discharge_total", "e_bat_discharge_day", "meter_e_total_exp",
            "meter_e_total_imp", "h_total")
DAILY = ("e_day", "e_day_exp", "e_day_imp", "e_load_day", "e_bat_charge_day", "e_bat_discharge_day")
ENUM_CODES = {"pv1_mode": protocol.PV_MODES, "pv2_mode": protocol.PV_MODES, "pv3_mode": protocol.PV_MODES,
              "pv4_mode": protocol.PV_MODES, "battery_mode": protocol.BATTERY_MODES, "grid_mode": protocol.GRID_MODES,
              "load_mode1": protocol.LOAD_MODES, "load_mode2": protocol.LOAD_MODES, "load_mode3": protocol.LOAD_MODES,
              "meter_comm_status": protocol.METER_STATUS, "meter_status": protocol.METER_STATUS,
              "battery2_mode": protocol.BATTERY_MODES, "meter2_comm_status": protocol.METER_STATUS,
              "grid_in_out": protocol.GRID_DIRECTIONS, "energy_mode": protocol.ENERGY_MODES_ES}


class _Inverter:
    """What the driver knows of one inverter: its readings, settings, the optional blocks it lacks, failures."""

    def __init__(self):
        self.readings = {}
        self.settings = {}
        self.read_at = {}
        self.absent = set()      # blocks the inverter refused (no battery, an older meter)
        self.failures = 0
        self.problem = None
        self.day = date.today()
        self.eco_v2 = True
        self.info = {}
        self.lock = threading.Lock()


class GoodweDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory: Callable | None = None, catalog: Catalog | None = None):
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._links = {}
        self._inverters: dict[str, _Inverter] = {}
        self._lock = threading.Lock()
        # A real inverter is read at Home Assistant's pace; a simulated one every time.
        self.intervals = dict(INTERVALS) if connection_factory is None else {}
        self.clock = time.monotonic
        self.today = date.today
        self.now = datetime.now

    def model_for(self, device: dict) -> dict:
        name = (device.get("product") or device.get("model")) if isinstance(device, dict) else None
        return next((model for model in self.models["models"] if model["name"] == name), self.models["models"][0])

    def _link(self, address: str):
        if self._factory:
            return self._factory(address)
        from drivers.goodwe.connection import GoodweConnection
        return GoodweConnection(address)

    def setup(self, device: dict):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                link = self._links[device["id"]] = self._link(device["address"])
            self._inverters.setdefault(device["id"], _Inverter())
            return link

    def forget(self, device_id: str) -> None:
        with self._lock:
            link = self._links.pop(device_id, None)
            self._inverters.pop(device_id, None)
        if link is not None and hasattr(link, "close"):
            link.close()

    # ---- the frames ---------------------------------------------------------------------------------------------

    @staticmethod
    def _address(family: str) -> int:
        return protocol.ADDRESS_DT if family == "DT" else protocol.ADDRESS_ET

    def _registers(self, link, family: str, register: int, count: int) -> list[int]:
        request = protocol.rtu_read(self._address(family), register, count)
        try:
            return protocol.rtu_answer(link.request({"rtu": request}), request)
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None

    def _write(self, link, family: str, register: int, values: list[int]) -> None:
        if family == "ES":
            self._es(link, protocol.es_write(register, values), "02B9")
            return
        request = protocol.rtu_write(self._address(family), register, values)
        try:
            protocol.rtu_answer(link.request({"rtu": request}), request)
        except protocol.Refused as error:
            raise DriverError("unsupported", "the inverter refused register %d (%s)" % (register, error)) from None
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None

    @staticmethod
    def _es(link, frame: bytes, answer: str) -> bytes:
        try:
            return protocol.aa55_answer(link.request({"aa55": frame}), answer)
        except ValueError as error:
            raise DriverError("protocol_error", str(error)) from None

    # ---- reading ----------------------------------------------------------------------------------------------

    def _due(self, inverter: _Inverter, source: str) -> bool:
        return self.clock() - inverter.read_at.get(source, -1e9) >= self.intervals.get(source, 0)

    def _optional(self, inverter, name, read) -> dict:
        """A block the inverter may not have (a battery, the extended meter): {} once it refused."""
        if name in inverter.absent:
            return {}
        try:
            return read()
        except protocol.Refused:
            inverter.absent.add(name)
            return {}

    def _read_runtime(self, link, family: str, model: dict, inverter: _Inverter) -> dict:
        found = {}
        if family == "ET":
            start, size = protocol.RUNTIME_ET
            found.update(protocol.decode(protocol.REGISTERS_ET, self._registers(link, family, start, size), start))
            if any(channel["channel"] == 3 for channel in model["channels"]):
                start, size = protocol.BATTERY_ET
                found.update(self._optional(inverter, "battery", lambda: protocol.decode(
                    protocol.REGISTERS_ET_BATTERY, self._registers(link, family, start, size), start)))
            start, size = protocol.METER_ET
            meter = self._optional(inverter, "meter", lambda: protocol.decode(
                protocol.REGISTERS_ET_METER, self._registers(link, family, start, size), start))
            if not meter and "meter" in inverter.absent and "meter_basic" not in inverter.absent:
                meter = self._optional(inverter, "meter_basic", lambda: protocol.decode(
                    protocol.REGISTERS_ET_METER, self._registers(link, family, start, 45), start))
            found.update(meter)
            start, size = protocol.METER_ET_ENERGIES
            found.update(self._optional(inverter, "meter_energies", lambda: protocol.decode(
                protocol.REGISTERS_ET_METER_ENERGIES, self._registers(link, family, start, size), start)))
            # More PV strings and the MPPTs; a second battery (GW-21, 22): read where it answers.
            start, size = protocol.MPPT_ET
            found.update(self._optional(inverter, "mppt", lambda: protocol.decode(
                protocol.REGISTERS_ET_MPPT, self._registers(link, family, start, size), start)))
            if any(channel["channel"] == 6 for channel in model["channels"]):
                start, size = protocol.BATTERY2_ET
                battery2 = self._optional(inverter, "battery2", lambda: protocol.decode(
                    protocol.REGISTERS_ET_BATTERY2, self._registers(link, family, start, size), start))
                if battery2:
                    start, size = protocol.BATTERY2_EXT_ET
                    battery2.update(self._optional(inverter, "battery2_ext", lambda: protocol.decode(
                        protocol.REGISTERS_ET_BATTERY2_EXT, self._registers(link, family, start, size), start)))
                found.update(battery2)
        elif family == "DT":
            start, size = protocol.RUNTIME_DT
            found.update(protocol.decode(protocol.REGISTERS_DT, self._registers(link, family, start, size), start))
            start, size = protocol.METER_DT_LEAK  # with the leakage current (GW-24); without it where refused
            meter = self._optional(inverter, "meter_leak", lambda: protocol.decode(
                protocol.REGISTERS_DT_METER, self._registers(link, family, start, size), start))
            if not meter:
                start, size = protocol.METER_DT
                meter = self._optional(inverter, "meter", lambda: protocol.decode(
                    [item for item in protocol.REGISTERS_DT_METER if item[1] < start + size],
                    self._registers(link, family, start, size), start))
            found.update(meter)
        else:
            data = self._es(link, protocol.aa55(protocol.AA55_RUNTIME[0]), protocol.AA55_RUNTIME[1])
            found.update(protocol.decode_bytes(protocol.REGISTERS_ES, data))
        return self._derived(family, found)

    @staticmethod
    def _derived(family: str, found: dict) -> dict:
        """The calculated readings (as Home Assistant's library makes them) and the enumerations' ids."""
        strings = [found.get("ppv%d" % n) for n in range(1, 5) if found.get("ppv%d" % n) is not None]
        if strings:
            found["ppv"] = sum(max(0, value) for value in strings)
        elif family == "DT":
            found["ppv"] = found.get("total_input_power", 0)
        else:
            found["ppv"] = round(sum((found.get("vpv%d" % n) or 0) * (found.get("ipv%d" % n) or 0) for n in (1, 2)))
        if family == "DT":
            if "meter_power" in found:
                found["house_consumption"] = abs(found["ppv"] - found["meter_power"])
            found["active_power"] = found.get("meter_power", found.get("total_inverter_power"))
        elif "active_power" in found:
            found["house_consumption"] = found["ppv"] + found.get("pbattery1", 0) - found["active_power"]
        for reading, codes in ENUM_CODES.items():
            if reading in found:
                found[reading] = codes.get(found[reading], None)
        modes = protocol.WORK_MODES_DT if family == "DT" else protocol.WORK_MODES_ET
        if family != "ES" and "work_mode" in found:
            found["work_mode"] = modes.get(found["work_mode"])
        found["error"] = protocol.error_of(found.get("error_codes"))
        # The strings and MPPTs it has (its "PV channels" count): the others' places in the block are empty.
        count = found.get("pv_channel")
        if isinstance(count, int) and 0 < count <= 16:
            for n in range(max(5, count + 1), 17):
                found.pop("vpv%d" % n, None)
                found.pop("ipv%d" % n, None)
            for n in range(count + 1, 9):
                found.pop("pmppt%d" % n, None)
                found.pop("imppt%d" % n, None)
        return {key: value for key, value in found.items() if value is not None}

    def _read_settings(self, link, family: str, model: dict, inverter: _Inverter) -> dict:
        found = {}
        if family == "ET":
            words = self._registers(link, family, protocol.ET_EXPORT_ENABLED, 2)
            found["export_enabled"], found["export_limit"] = words[0] == 1, words[1]
            found["pv_time"] = protocol.decode_time(self._registers(link, family, protocol.ET_TIME, 3))
            if any(channel["channel"] == 3 for channel in model["channels"]) and "battery" not in inverter.absent:
                found["charge_current"] = round(self._registers(link, family, protocol.ET_BATTERY_CHARGE_CURRENT, 1)[0] / 10, 1)
                found["discharge_depth"] = 100 - self._registers(link, family, protocol.ET_MIN_SOC, 1)[0]
            mode = self._registers(link, family, protocol.ET_WORK_MODE, 1)[0]
            found["operation_mode"] = next((key for key, value in protocol.ET_WORK_MODE_VALUES.items() if value == mode), None)
            if mode == 3:
                found["operation_mode"] = self._eco(link, family, inverter) or "eco"
        elif family == "DT":
            found["export_enabled"] = self._registers(link, family, protocol.DT_EXPORT_ENABLED, 1)[0] == 1
            if "single" in model["name"]:
                high, low = self._registers(link, family, protocol.DT_EXPORT_LIMIT_1PH, 2)
                found["export_limit"] = high << 16 | low
            else:
                found["export_limit"] = self._registers(link, family, protocol.DT_EXPORT_LIMIT_3PH, 1)[0]
            found["pv_time"] = protocol.decode_time(self._registers(link, family, protocol.DT_TIME, 3))
        else:
            data = self._es(link, protocol.aa55(protocol.AA55_SETTINGS[0]), protocol.AA55_SETTINGS[1])
            settings = protocol.decode_bytes(protocol.SETTINGS_ES, data)
            found["export_limit"] = settings.get("export_limit")
            found["discharge_depth"] = 100 - settings.get("min_soc", 0)
            mode = settings.get("work_mode_setting")
            found["operation_mode"] = next((key for key, value in protocol.ES_WORK_MODES.items() if value == mode), None)
            if mode == 3:
                words = list(struct.unpack(">4H", self._es(link, protocol.es_read(protocol.ES_ECO_V1, 4), "019A")))
                found["operation_mode"] = protocol.eco_state(words) or "eco"
        return {key: value for key, value in found.items() if value is not None}

    def _eco(self, link, family: str, inverter: _Inverter) -> str | None:
        """ET: whether the eco schedule's first group is the all-day charge or discharge."""
        if inverter.eco_v2:
            try:
                return protocol.eco_state(self._registers(link, family, protocol.ET_ECO_V2, 6))
            except protocol.Refused:
                inverter.eco_v2 = False
        return protocol.eco_state(self._registers(link, family, protocol.ET_ECO_V1, 4))

    def _refresh(self, link, family: str, model: dict, inverter: _Inverter) -> None:
        if self._due(inverter, "runtime"):
            try:
                found = self._read_runtime(link, family, model, inverter)
            except (DriverError, protocol.Refused) as error:
                code = error.code if isinstance(error, DriverError) else "protocol_error"
                inverter.failures += 1
                if inverter.failures >= FAILURES_OFFLINE or not inverter.readings:
                    inverter.problem = code
                    # Asleep (or gone): only the counters stay; today's start again after midnight.
                    kept = {key: inverter.readings[key] for key in ENERGIES if key in inverter.readings}
                    if self.today() != inverter.day:
                        kept.update({key: 0 for key in DAILY if key in kept})
                    inverter.readings = kept
                return
            inverter.failures, inverter.problem = 0, None
            inverter.readings, inverter.day = found, self.today()
            inverter.read_at["runtime"] = self.clock()
        if inverter.problem is None and self._due(inverter, "settings"):
            try:
                inverter.settings = self._read_settings(link, family, model, inverter)
            except (DriverError, protocol.Refused):
                pass  # a setting it does not have, or a lost packet: the last ones stay
            inverter.read_at["settings"] = self.clock()

    # ---- state --------------------------------------------------------------------------------------------------

    def read_state(self, device: dict) -> DeviceModel:
        model = self.model_for(device)
        family = FAMILIES.get(model["name"], "ET")
        link = self.setup(device)
        inverter = self._inverters[device["id"]]
        with inverter.lock:
            self._refresh(link, family, model, inverter)
            values = {**inverter.readings, **(inverter.settings if inverter.problem is None else {})}
            result = self._build(device, model, values)
            if inverter.problem is not None:
                result.online, result.problem = False, inverter.problem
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
                    state = {}
                else:
                    value = values.get(source.get("reading"))
                    if value is None:
                        continue
                    state = {"value": value}
                item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                item.state = state
                items.append(item)
            if not items or (len(items) == 1 and items[0].type == "button"):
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
        family = FAMILIES.get(model["name"], "ET")
        raw = self._spec(model, address)
        source = raw.get("driver") or {}
        link = self.setup(device)
        inverter = self._inverters[device["id"]]
        with inverter.lock:
            if raw["type"] == "button" and command.get("action") == "press" and source.get("action") == "sync_clock":
                self._sync_clock(link, family)
                inverter.read_at.pop("settings", None)
                return {}
            if not source.get("write") or "set" not in command:
                raise DriverError("unsupported", "only the settings can be set")
            item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
            values = self.catalog.check_set(item, command["set"])
            self._set(link, family, model, inverter, source["write"], values["value"])
            inverter.read_at.pop("settings", None)  # read them again next time
            inverter.read_at.pop("runtime", None)
        return dict(values)

    def _sync_clock(self, link, family: str) -> None:
        if family == "ES":
            raise DriverError("unsupported", "the ES family has no clock setting")
        register = protocol.ET_TIME if family == "ET" else protocol.DT_TIME
        self._write(link, family, register, protocol.encode_time(self.now().replace(microsecond=0)))

    def _set(self, link, family, model, inverter, write, value):
        if write == "export_enabled":
            self._write(link, family, protocol.ET_EXPORT_ENABLED if family == "ET" else protocol.DT_EXPORT_ENABLED,
                        [1 if value else 0])
        elif write == "export_limit":
            value = int(value)
            if family == "ES":
                self._es(link, protocol.aa55(protocol.ES_EXPORT_LIMIT, struct.pack(">H", value)), "03B5")
            elif family == "ET":
                self._write(link, family, protocol.ET_EXPORT_LIMIT, [value])
            elif "single" in model["name"]:
                self._write(link, family, protocol.DT_EXPORT_LIMIT_1PH, [value >> 16, value & 0xFFFF])
            else:
                self._write(link, family, protocol.DT_EXPORT_LIMIT_3PH, [value])
        elif write == "discharge_depth":
            register = protocol.ES_DOD_REGISTER if family == "ES" else protocol.ET_MIN_SOC
            self._write(link, family, register, [100 - int(value)])
        elif write == "charge_current":
            self._write(link, family, protocol.ET_BATTERY_CHARGE_CURRENT, [int(round(float(value) * 10))])
        elif write == "operation_mode":
            if family == "ES":
                self._es_mode(link, value)
            else:
                self._et_mode(link, inverter, value)
        else:
            raise DriverError("unsupported", "nothing to write for %s" % write)

    def _et_mode(self, link, inverter: _Inverter, mode: str) -> None:
        """The operation mode as Home Assistant sets it: the work mode, the off-grid flag, the battery mode
        parameter; eco charge / discharge: an all-day eco group at 100% (and the other groups off)."""
        def offline(on: bool):
            self._write(link, "ET", protocol.ET_OFFLINE, [7 if on else 1, 0])

        def clear():
            self._write(link, "ET", protocol.ET_CLEAR_BATTERY_MODE, [1])

        if mode in ("eco_charge", "eco_discharge"):
            power = -100 if mode == "eco_charge" else 100
            if inverter.eco_v2:
                try:
                    self._write(link, "ET", protocol.ET_ECO_V2, protocol.eco_group(power, 100, v2=True))
                except DriverError:
                    inverter.eco_v2 = False
            if not inverter.eco_v2:
                self._write(link, "ET", protocol.ET_ECO_V1, protocol.eco_group(power, v2=False))
            for register in protocol.ET_ECO_SWITCHES_V2 if inverter.eco_v2 else protocol.ET_ECO_SWITCHES_V1:
                word = self._registers(link, "ET", register, 1)[0]
                self._write(link, "ET", register, [word & 0x00FF])  # the group's on/off byte to 0
            self._write(link, "ET", protocol.ET_WORK_MODE, [3])
            offline(False)
            return
        self._write(link, "ET", protocol.ET_WORK_MODE, [protocol.ET_WORK_MODE_VALUES[mode]])
        if mode == "off_grid":
            offline(True)
            self._write(link, "ET", protocol.ET_BACKUP_SUPPLY, [1])
            self._write(link, "ET", protocol.ET_COLD_START, [4])
            clear()
        else:
            offline(False)
            if mode != "eco":
                clear()

    def _es_mode(self, link, mode: str) -> None:
        def command(code, payload, answer):
            self._es(link, protocol.aa55(code, payload), answer)

        def clear():
            self._es(link, protocol.es_write(protocol.ES_CLEAR_BATTERY_MODE, [1]), "02B9")

        if mode in ("eco_charge", "eco_discharge"):
            group = protocol.eco_group(-100 if mode == "eco_charge" else 100, v2=False)
            self._es(link, protocol.es_write(protocol.ES_ECO_V1, group), "02B9")
            for register in protocol.ES_ECO_SWITCHES:
                word = struct.unpack(">H", self._es(link, protocol.es_read(register, 1), "019A"))[0]
                self._es(link, protocol.es_write(register, [word & 0x00FF]), "02B9")
            mode = "eco"
        elif mode != "eco":
            clear()
        command(protocol.ES_OFFGRID_WORK_MODE, bytes([1 if mode == "off_grid" else 0]), "03B6")
        if mode == "off_grid":
            command(protocol.ES_RELAY_CONTROL, b"\x00\x30", "03B7")
            command(protocol.ES_STORE_ENERGY_MODE, b"\x04", "03B6")
        command(protocol.ES_WORK_MODE, bytes([protocol.ES_WORK_MODES[mode]]), "03D9")

    # ---- adding -------------------------------------------------------------------------------------------------

    def discover(self, match):
        """An inverter that answered the broadcast "WIFIKIT-214028-READ" (UDP 48899)."""
        hit = match.get("udp_scan") if isinstance(match, dict) else None
        data = hit.get("data") if isinstance(hit, dict) else None
        found = protocol.parse_discovery(data.encode() if isinstance(data, str) else data or b"")
        if not found:
            return None
        return {"driver": self.id, "address": found["ip"], "ip": found["ip"], "mac": found["mac"],
                "name": "GoodWe", "product": "GoodWe inverter"}

    def _identify(self, link, tcp: bool) -> tuple[str, str] | None:
        """(family, serial) of the inverter at the link: the AA55 device info first (every family answers it on
        UDP), then the ET and DT register maps."""
        if not tcp:
            try:
                info = self._es(link, protocol.aa55(protocol.AA55_DEVICE_INFO[0]), protocol.AA55_DEVICE_INFO[1])
                serial = info[31:47].decode("ascii", "replace")
                family = protocol.family_of(serial)
                if family:
                    return family, serial
            except DriverError as error:
                if error.code == "unreachable":
                    raise
        for family, (start, size) in (("ET", protocol.INFO_ET), ("DT", protocol.INFO_DT)):
            try:
                words = self._registers(link, family, start, size)
            except (DriverError, protocol.Refused):
                continue
            serial = protocol.text(words[3:11])
            return protocol.family_of(serial) or family, serial
        return None

    def pair_step(self, step: str, data: dict) -> PairStep:
        """confirm_device: the inverter answers at the address; its family (from its serial number) is the model."""
        if step != "confirm_device" or not isinstance(data, dict):
            return PairStep("error", code="unsupported")
        address = data.get("address")
        if not isinstance(address, str) or not address.strip() or len(address.strip()) > 120:
            return PairStep("error", code="invalid_value")
        address = address.strip()
        try:
            from drivers.goodwe.connection import split_address
            _host, port = split_address(address)
            link = self._link(address)
        except DriverError as error:
            return PairStep("error", code=error.code)
        try:
            found = self._identify(link, port != protocol.UDP_PORT)
        except DriverError as error:
            return PairStep("error", code=error.code)
        finally:
            if not self._factory and hasattr(link, "close"):
                link.close()
        if found is None:
            return PairStep("error", code="timeout")
        family, serial = found
        name = {"ET": ET, "ES": ES}.get(family) or (MS if protocol.single_phase(serial) else DT)
        return PairStep("done", data={"driver": self.id, "address": address, "model": name, "key": "", "id": serial})

    def diagnostics(self, device: dict) -> dict:
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._inverters.get(device["id"]))
