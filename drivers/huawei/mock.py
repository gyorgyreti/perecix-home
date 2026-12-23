"""A simulated Huawei SUN2000 inverter: a single- or three-phase grid inverter, or a single- or three-phase hybrid
with a LUNA2000 battery, each with a DTSU666-H power meter. It answers the same Modbus PDUs as the real one from a small
energy flow at noon (fixtures/state.json). What is written acts on it: the export control caps what goes to the
grid, the derating caps the production, the battery's working mode, cut-offs and forced charge or discharge steer
the battery, the inverter can be stopped and started.

The single-phase ones (with and without a battery) behave as an inverter reached on its own Wi-Fi: a setting is only
written after a login (the installer account, its factory password 00000a unless "The installer changes the password"
was simulated); the others as a Smart Dongle, which refuses the login function and writes without it."""

import copy
import json
import struct
from pathlib import Path

from drivers._core import modbus
from drivers._core.errors import DriverError
from drivers._core.mock import MockDevice
from drivers.huawei import protocol

FOLDER = Path(__file__).parent
FIXTURE = json.loads((FOLDER / "fixtures" / "state.json").read_text(encoding="utf-8"))

GRID = "Huawei SUN2000 three-phase inverter"
HYBRID_1 = "Huawei SUN2000 single-phase inverter with LUNA2000 battery"
HYBRID_3 = "Huawei SUN2000 three-phase inverter with LUNA2000 battery"
SINGLE = "Huawei SUN2000 single-phase inverter"
SYSTEMS = {  # model -> (model name, serial, phases, strings, battery, rated power, direct)
    GRID: ("SUN2000-10KTL-M1", "HV0000000000GRID", 3, 4, False, 10000, False),
    HYBRID_1: ("SUN2000-5KTL-L1", "HV00000000HYB001", 1, 2, True, 5000, True),
    HYBRID_3: ("SUN2000-10KTL-M1", "HV00000000HYB003", 3, 2, True, 10000, False),
    SINGLE: ("SUN2000-5KTL-L1", "HV0000000SINGLE1", 1, 2, False, 5000, True),
}
NO_PERMISSION = 0x80
CHALLENGE = bytes(range(16))
OPTIMIZERS = {HYBRID_3: 4, HYBRID_1: 2}   # SUN2000-450W-P2 optimizers, half on each string
PANELS = 20
FILE_FRAME = 100                         # the mock's frame length (a real inverter's is about 240)
EMMA = "Huawei EMMA energy manager"
CHARGER = "Huawei SCharger EV charger"


def _registers(tables, values: dict) -> dict[int, int]:
    """Each table part's whole span (its gaps as 0) with the values encoded."""
    found = {}
    for table in tables:
        for part in protocol.chunks(table):
            start, size = protocol.span(part)
            found.update({register: 0 for register in range(start, start + size)})
        found.update(protocol.encode(table, values))
    return found


def _code(enum: dict, name: str) -> int:
    return protocol.code_of(enum, name)


class _Registers:
    """A Huawei device other than the inverter, by its register tables: reads, and writes to its settings."""

    def __init__(self):
        self.words = {}       # written settings: register -> word

    def tables(self, unit: int) -> tuple[dict, None] | None:
        """The registers the device has at that unit (None: nothing answers there)."""
        raise NotImplementedError

    def writable(self, unit: int) -> set[int]:
        raise NotImplementedError

    def respond(self, unit: int, pdu: bytes) -> bytes | None:
        found = self.tables(unit)
        if found is None:
            raise DriverError("timeout", "no device at that unit")
        table = {**found[0], **{register: word for (where, register), word in self.words.items() if where == unit}}
        function = pdu[0]
        if function == 3:
            register, count = struct.unpack(">HH", pdu[1:5])
            if count > protocol.MAX_READ or any(register + n not in table for n in range(count)):
                return bytes([0x83, 2])
            return bytes([3, 2 * count]) + b"".join(struct.pack(">H", table[register + n]) for n in range(count))
        if function in (6, 16):
            register = struct.unpack(">H", pdu[1:3])[0]
            values = [struct.unpack(">H", pdu[3:5])[0]] if function == 6 else \
                list(struct.unpack(">%dH" % (pdu[5] // 2), pdu[6:6 + pdu[5]]))
            if any(register + n not in self.writable(unit) for n in range(len(values))):
                return bytes([function | 0x80, 2])
            for n, word in enumerate(values):
                self.words[(unit, register + n)] = word
            self.written(unit)
            return bytes([function]) + pdu[1:5]
        return bytes([function | 0x80, 1])

    def written(self, unit: int) -> None:
        pass

    def setting(self, unit: int, entry) -> int | float:
        """A setting's value now (as written, else its default)."""
        name, register, kind, scale, _ = entry
        words = [self.words.get((unit, register + n)) for n in range(protocol.size_of(kind))]
        if None in words:
            return self.defaults[name]
        return protocol.decode((entry,), words, register)[name]


class _Emma(_Registers):
    """An EMMA-A02 with a SUN2000 hybrid, a LUNA2000 and an SCharger behind it, at noon."""
    from drivers.huawei import emma as layout

    defaults = {"ess_control_mode": 2, "excess_pv_use": 0, "tou_grid_charge_power": 5000, "active_power_control_mode": 0,
                "limitation_mode": 0, "max_feed_grid_power": 10000, "max_feed_grid_power_percent": 100.0,
                "phase_balance": 0, "capacity_control_mode": 0, "peak_shaving_soc": 20.0}

    def __init__(self):
        super().__init__()
        self.night = False
        self.soc = 62.0
        self.periods = {self.layout.EMMA_TOU_START: protocol.tou_words(protocol.parse_tou("00:00-06:00/1234567/+")),
                        self.layout.EMMA_PEAK_START: protocol.peak_words([])}

    def writable(self, unit):
        found = set()
        for entry in (*self.layout.EMMA_SETTINGS, *self.layout.EMMA_CAPACITY):
            found.update(range(entry[1], entry[1] + protocol.size_of(entry[2])))
        found.update(range(self.layout.EMMA_TOU_START, self.layout.EMMA_TOU_START + protocol.TOU_SIZE))
        found.update(range(self.layout.EMMA_PEAK_START, self.layout.EMMA_PEAK_START + protocol.PEAK_SIZE))
        return found

    def written(self, unit):
        for start, size in ((self.layout.EMMA_TOU_START, protocol.TOU_SIZE), (self.layout.EMMA_PEAK_START, protocol.PEAK_SIZE)):
            if any((unit, start + n) in self.words for n in range(size)):
                self.periods[start] = [self.words.pop((unit, start + n), self.periods[start][n]) for n in range(size)]

    def value(self, name):
        entry = next(entry for entry in (*self.layout.EMMA_SETTINGS, *self.layout.EMMA_CAPACITY) if entry[0] == name)
        return self.setting(self.layout.EMMA_UNIT, entry)

    def flow(self) -> dict:
        pv, load = (0 if self.night else 6200), 1500
        mode = self.value("ess_control_mode")
        battery = 0 if mode == 4 else max(-3000, min(3000, pv - load))   # fully fed to grid: the battery waits
        grid = pv - load - battery
        control = self.value("active_power_control_mode")
        cap = 0 if control == 5 else self.value("max_feed_grid_power") if control == 6 else None
        if cap is not None and grid > cap:
            pv, grid = pv - (grid - cap), cap
        return {"pv": pv, "load": load, "battery": battery, "grid": grid}

    def tables(self, unit):
        if unit != self.layout.EMMA_UNIT:
            return None
        flow, layout = self.flow(), self.layout
        values = {
            "model_name": "EMMA-A02", "software_version": "V100R024C00SPC103", "emma_model": "EMMA-A02",
            "pv_power": flow["pv"], "load_power": flow["load"], "feed_in_power": flow["grid"],
            "battery_power": flow["battery"], "inverter_rated_power": 10000, "inverter_power": flow["pv"] - flow["battery"],
            "battery_soc": self.soc, "backup_soc": 20.0, "rated_ess_capacity": 10.0,
            "ess_chargeable_energy": round(10 * (100 - self.soc) / 100, 3),
            "ess_dischargeable_energy": round(10 * (self.soc - 5) / 100, 3),
            "ess_chargeable_capacity": round(10 * (100 - self.soc) / 100, 3),
            "ess_dischargeable_capacity": round(10 * (self.soc - 5) / 100, 3), "backup_time_threshold": 30,
            "battery_day_charge": 3.2, "battery_month_charge": 61.5, "battery_total_charge": 2140.3,
            "battery_day_discharge": 2.1, "battery_month_discharge": 55.2, "battery_total_discharge": 1985.7,
            "consumption_today": 9.4, "consumption_month": 210.6, "consumption_year": 2480.1, "consumption_total": 9120.5,
            "feed_in_today": 6.3, "feed_in_month": 140.2, "feed_in_year": 1820.4, "feed_in_total": 6410.2,
            "supply_today": 1.2, "supply_month": 60.8, "supply_year": 990.3, "supply_total": 3870.9,
            "inverter_yield_today": 14.6, "inverter_yield_total": 12890.4, "inverter_absorbed_total": 410.6,
            "pv_yield_today": 15.1, "pv_yield_month": 290.4, "pv_yield_year": 3510.8, "pv_yield_total": 13260.7,
            "peak_soc_min": 0.0, "peak_soc_max": 100.0, "battery_product": 2, "inverters_found": 1, "chargers_found": 1,
            "emma_time": "2026-12-07 12:00:00",
            "meter_voltage_a": 230.1, "meter_voltage_b": 231.2, "meter_voltage_c": 229.8,
            "meter_line_voltage_ab": 399.1, "meter_line_voltage_bc": 400.2, "meter_line_voltage_ca": 398.7,
            "meter_power": flow["grid"], "meter_power_factor": 0.99, "meter_apparent_power": abs(flow["grid"]) + 40,
            "meter_energy": 2539.3, "meter_exported": 6410.2, "meter_imported": 3870.9,
        }
        # the external meter measures the heat pump's circuit
        values.update({"external_voltage_a": 230.0, "external_voltage_b": 231.0, "external_voltage_c": 229.9,
                       "external_line_voltage_ab": 399.0, "external_line_voltage_bc": 400.1,
                       "external_line_voltage_ca": 398.6, "external_power": -900, "external_power_factor": 0.97,
                       "external_apparent_power": 930, "external_energy": -1520.4, "external_exported": 0.0,
                       "external_imported": 1520.4})
        for phase in "abc":
            values["external_power_" + phase] = -300
            values["external_current_" + phase] = -1.3
            values["meter_power_" + phase] = round(flow["grid"] / 3)
            values["meter_current_" + phase] = round(flow["grid"] / 3 / values["meter_voltage_" + phase], 1)
        for entry in (*layout.EMMA_SETTINGS, *layout.EMMA_CAPACITY):
            values[entry[0]] = self.setting(unit, entry)
        found = _registers((layout.EMMA_INFO, layout.EMMA_VALUES, layout.EMMA_PLANT, layout.EMMA_METER, layout.EMMA_EXTERNAL,
                            layout.EMMA_SETTINGS, layout.EMMA_CAPACITY), values)
        for start, words in self.periods.items():
            found.update({start + n: word for n, word in enumerate(words)})
        return found, None

    def respond(self, unit, pdu):
        if unit == self.layout.EMMA_UNIT and pdu[:2] == b"\x2b\x0e":
            layout = self.layout
            return layout.device_list_reply({
                layout.DEVICE_LIST_START: layout.number_of_devices(3),
                0x88: layout.device_object(0, "EMMA-A02", "EMMA0000000001"),
                0x89: layout.device_object(1, "SUN2000-10KTL-M1", "HV00000000HYB003", 0),
                0x8A: layout.device_object(3, "FusionCharge AC22KT", "CH0000000000001", 0)})
        return super().respond(unit, pdu)


class _Charger(_Registers):
    """A FusionCharge AC (22 kW, three-phase) and its connector on the next unit id."""
    from drivers.huawei import emma as layout

    defaults = {"dynamic_power_threshold": 22.0, "orderly_charging_power": 11.0, "indicator": 0, "max_fixed_power": 22.0,
                "random_delay": 0, "gun_work_mode": 0, "gun_max_current": 16.0, "three_phase": 1, "lock_mode": 1,
                "max_grid_power": 11.0, "surplus_start": 1.4, "dynamic_power_control": 0}

    def __init__(self, unit: int = 1):
        super().__init__()
        self.unit, self.plugged, self.energy = unit, False, 1284.512

    def writable(self, unit):
        table = self.layout.CHARGER_SETTINGS if unit == self.unit else self.layout.CONNECTOR_SETTINGS
        found = set()
        for entry in table:
            if entry[0] != "max_fixed_power" and entry[0] != "indicator":
                found.update(range(entry[1], entry[1] + protocol.size_of(entry[2])))
        return found

    def current(self) -> float:
        connector = self.unit + 1
        get = {entry[0]: self.setting(connector, entry) for entry in self.layout.CONNECTOR_SETTINGS}
        if not self.plugged:
            return 0.0
        phases = 3 if get["three_phase"] else 1
        limit = min(get["gun_max_current"], 32.0, get["max_grid_power"] * 1000 / 230 / phases)
        return round(max(0.0, limit), 1)

    def tables(self, unit):
        layout = self.layout
        if unit not in (self.unit, self.unit + 1):
            return None
        amps = self.current()
        phases = 3 if self.setting(self.unit + 1, layout.CONNECTOR_SETTINGS[2]) else 1
        power = round(amps * 230 * phases / 1000, 1)
        status = "charging" if amps else "plugged_in" if self.plugged else "standby"
        values = {"model_name": "FusionCharge AC", "software_version": "V100R023C10SPC108",
                  "hardware_version": "VER.A", "rated_power": 22.0, "charger_model": "AC22KT", "connectors": 1,
                  "voltage_a": 230.1, "voltage_b": 231.2, "voltage_c": 229.8, "energy_total": self.energy,
                  "temperature": 31.5, "min_charging_power": 1.4, "max_charging_power": 22.0, "wifi_signal": -58,
                  "wait_reason": 0 if amps or not self.plugged else 3, "meter_connected": 1,
                  "gun_rated_power": 22.0, "gun_status": _code(layout.CHARGER_ENUMS["gun_status"], status),
                  "gun_relay": 1 if amps else 0, "gun_temperature": 34.0 if amps else 24.0,
                  "gun_power": power, "gun_energy": self.energy, "gun_lock": 0 if self.plugged else 1,
                  "cable_max_current": 32 if self.plugged else 0, "gun_mode_reported": 0,
                  # the car's app planned the next trip: by 7 in the morning, 20 kWh
                  "departure": "2026-12-08 07:00:00" if self.plugged else 0, "target_energy": 20.0 if self.plugged else 0,
                  "charging_method": 2 if self.plugged else 0,
                  "indicator": _code(layout.CHARGER_ENUMS["indicator"], "charging" if amps else "standby")}
        for n, phase in enumerate("abc"):
            values["gun_voltage_" + phase] = values["voltage_" + phase] if amps else 0
            values["gun_current_" + phase] = amps if n < phases else 0
        if unit == self.unit:
            for entry in layout.CHARGER_SETTINGS:
                values.setdefault(entry[0], self.setting(unit, entry))
            return _registers((layout.CHARGER_INFO, layout.CHARGER_VALUES, layout.CHARGER_SETTINGS), values), None
        for entry in layout.CONNECTOR_SETTINGS:
            values[entry[0]] = self.setting(unit, entry)
        return _registers((layout.CONNECTOR_VALUES, layout.CONNECTOR_SETTINGS), values), None


class MockHuawei(MockDevice):
    def __init__(self, model: str | None = None):
        super().__init__()
        self.part = _Emma() if model == EMMA else _Charger() if model == CHARGER else None
        if self.part is not None:   # an EMMA or an SCharger: its own registers
            self.model, self.direct, self.optimizers = model, False, 0
            return
        self.model = model if model in SYSTEMS else HYBRID_3
        (self.model_name, self.serial, self.phases, self.strings, self.battery, self.rated,
         self.direct) = SYSTEMS[self.model]
        state = copy.deepcopy(FIXTURE)
        self.sun, self.load, self.soc = state["sun"], state["load"], float(state["soc"])
        self.capacity = state["battery_capacity_wh"]
        self.energy = dict(state["energy"])
        self.night = self.outage = self.meter_lost = self.stopped = False
        self.alarm = 0
        self.lg_resu = False   # the battery is an LG RESU (its time-of-use prices), not a LUNA2000
        # Battery packs per unit: a single-phase hybrid has one unit of two packs, a three-phase one a second unit too.
        self.packs = {} if not self.battery else {1: 2, 2: 1} if self.phases == 3 else {1: 2}
        self.optimizers = OPTIMIZERS.get(self.model, 0)
        self.optimizer_fault = False         # optimizer 2 is overheated and stops
        self.uploads = {}                    # file type -> the file being uploaded
        self.password = protocol.DEFAULT_PASSWORD
        self.logged_in = False
        # The settings as their registers (what the inverter keeps); read back and written as words.
        self.settings = {
            "system_time": "2026-12-07 12:00:00", "derating_percent": 100.0, "derating_fixed": self.rated,
            "mppt_scanning": 0, "mppt_scanning_interval": 15, "active_power_control_mode": 0,
            "max_feed_grid_power": self.rated, "max_feed_grid_power_percent": 100.0,
            "active_power_limitation_mode": 0, "fail_safe_threshold": 0.0,
        }
        if self.battery:
            self.settings.update({
                "max_charging_power": 5000, "max_discharging_power": 5000, "charging_cutoff": 100.0,
                "discharging_cutoff": 5.0, "forced_period": 0, "working_mode": 2, "charge_from_grid": 0,
                "grid_charge_cutoff": 50.0, "forced_state": 0, "forced_soc": 0.0, "backup_soc": 0.0,
                "grid_charge_power": 2500, "forced_target_mode": 0, "forced_charge_power": 0,
                "forced_discharge_power": 0, "excess_pv_use": 0, "backup_off_grid": 0, "backup_voltage": 1,
                "ess_low_power": 0, "capacity_control_mode": 0, "peak_shaving_soc": 0.0,
                "grid_charge_power_max": 5000, "plant_grid_charge_power": 5000, "grid_power_during_discharge": 0,
                "adjustment_deadband": 50,
            })
        self.periods = {protocol.TOU_START: protocol.tou_words(protocol.parse_tou("00:00-06:00/1234567/+")),
                        protocol.FIXED_START: protocol.fixed_words([]),
                        protocol.PEAK_START: protocol.peak_words([]),
                        protocol.LG_TOU_START: protocol.lg_tou_words([])} if self.battery else {}
        self.flow = {}
        self._step()

    @classmethod
    def for_record(cls, record: dict) -> "MockHuawei":
        return cls(record.get("product") or record.get("model"))

    def pairing_hints(self):
        return {"account_email": protocol.DEFAULT_USER, "account_password": self.password} if self.direct else {}

    # ---- the energy flow --------------------------------------------------------------------------------------

    def _step(self):
        s = self.settings
        pv = 0 if self.night or self.stopped else self.sun
        pv = min(pv, self.rated * s["derating_percent"] / 100, s["derating_fixed"])
        battery = 0  # + charging, - discharging
        if self.battery:
            top, bottom = s["charging_cutoff"], s["discharging_cutoff"]
            forced = s["forced_state"]
            if forced == 1 and (s["forced_target_mode"] == 0 or self.soc < s["forced_soc"]):
                battery = s["forced_charge_power"]
            elif forced == 2 and (s["forced_target_mode"] == 0 or self.soc > s["forced_soc"]):
                battery = -s["forced_discharge_power"]
            elif s["working_mode"] == 4:   # fully fed to grid: the battery waits
                battery = 0
            elif s["working_mode"] == 5 and self._tou_charging():
                battery = s["max_charging_power"] if s["charge_from_grid"] else max(0, pv - self.load)
            else:                          # self-consumption: the surplus in, the shortfall out
                battery = pv - self.load
            battery = max(-s["max_discharging_power"], min(s["max_charging_power"], battery))
            if battery > 0 and self.soc >= top or battery < 0 and self.soc <= bottom:
                battery = 0
        if self.outage:
            battery = pv - self.load if self.battery else 0
        grid = pv - self.load - battery          # + export
        cap = self._export_cap()
        if not self.outage and cap is not None and grid > cap:
            pv -= grid - cap
            grid = cap
        self.flow = {"pv": round(pv), "load": self.load, "battery": round(battery), "grid": 0 if self.outage else round(grid)}

    def _export_cap(self):
        s = self.settings
        mode = s["active_power_control_mode"]
        if mode == 5:
            return 0
        if mode == 6:
            return s["max_feed_grid_power"]
        if mode == 7:
            return self.rated * s["max_feed_grid_power_percent"] / 100
        return None

    def _tou_charging(self) -> bool:
        text = protocol.tou_text(self.periods.get(protocol.TOU_START, protocol.tou_words([])))
        return any(line.endswith("/+") for line in text.splitlines())

    def _status(self) -> int:
        if self.stopped:
            return 0x0301
        if self.alarm:
            return 0x0300
        if self.outage:
            return 0x0203
        if self.night:
            return 0xA000
        if self._export_cap() is not None and self.flow["grid"] >= (self._export_cap() or 0) and self.flow["pv"] < self.sun:
            return 0x0201
        return 0x0200

    def _readings(self) -> dict:
        flow, phases = self.flow, self.phases
        active = flow["pv"] - max(0, flow["battery"]) + max(0, -flow["battery"])
        voltages = [230.1, 231.2, 229.8][:phases]
        per_string = flow["pv"] / self.strings if self.strings else 0
        found = {
            "model_name": self.model_name, "serial_number": self.serial, "pn": "01074500",
            "model_id": 428, "pv_strings": self.strings, "mpp_trackers": max(1, self.strings // 2),
            "rated_power": self.rated, "p_max": self.rated, "s_max": self.rated,
            "state_1": 0x0002 if not self.stopped else 0x0020, "state_2": 0, "state_3": 1 if self.outage else 0,
            "alarm_1": self.alarm & 0xFFFF, "alarm_2": 0, "alarm_3": 0,
            "input_power": flow["pv"], "day_peak_power": max(flow["pv"], 5400), "active_power": active,
            "reactive_power": 0, "power_factor": 1.0, "grid_frequency": 50.01,
            "efficiency": 0 if not flow["pv"] else 98.3, "internal_temperature": 38.5 if flow["pv"] else 21.0,
            "insulation_resistance": 3.0, "device_status": self._status(), "fault_code": 2034 if self.alarm else 0,
            "startup_time": "2026-12-07 07:31:00", "shutdown_time": "2026-12-06 16:02:00",
            "total_dc_input": round(self.energy["accumulated_yield"] * 1.02, 2), "hourly_yield": 3.1,
            "optimizers": self.optimizers, "optimizers_online": self.optimizers, "statistics_time": "2026-12-07 12:00:00",
            "pv_voltage_max": 0 if not per_string else 380.0 + 5 * self.strings, "pv_voltage_min": 0 if not per_string else 385.0,
        }
        for n in range(1, found["mpp_trackers"] + 1):
            found["mppt%d_dc_energy" % n] = round(self.energy["accumulated_yield"] * 1.02 / found["mpp_trackers"], 2)
        for key in ("accumulated_yield", "daily_yield", "monthly_yield", "yearly_yield"):
            found[key] = self.energy[key]
        if phases == 3:
            found.update({"line_voltage_ab": 399.1, "line_voltage_bc": 400.2, "line_voltage_ca": 398.7})
        for n, voltage in enumerate(voltages):
            found["phase_%s_voltage" % "abc"[n]] = voltage
            found["phase_%s_current" % "abc"[n]] = round(active / phases / voltage, 3)
        per_string = flow["pv"] / self.strings if self.strings else 0
        for n in range(1, self.strings + 1):
            voltage = 0 if not per_string else 380.0 + 5 * n
            found["pv%d_voltage" % n] = voltage
            found["pv%d_current" % n] = round(per_string / voltage, 2) if voltage else 0
        if not self.meter_lost:
            found.update({
                "meter_status": 1, "meter_power": flow["grid"], "meter_reactive_power": 0, "meter_power_factor": 0.99,
                "meter_frequency": 50.0, "grid_exported": self.energy["grid_exported"],
                "grid_imported": self.energy["grid_imported"], "grid_reactive_energy": 12.3,
                "meter_type": 1 if phases == 3 else 0,
            })
            for n, voltage in enumerate(voltages):
                found["meter_voltage_%s" % "abc"[n]] = voltage
                found["meter_current_%s" % "abc"[n]] = round(abs(flow["grid"]) / phases / voltage, 2)
                found["meter_power_%s" % "abc"[n]] = round(flow["grid"] / phases)
            if phases == 3:
                found.update({"meter_line_voltage_ab": 399.1, "meter_line_voltage_bc": 400.2, "meter_line_voltage_ca": 398.7})
        else:
            found["meter_status"] = 0
        if self.battery:
            status = 2 if flow["battery"] else 1
            found.update({
                "rated_capacity": self.capacity, "battery_soc": round(self.soc, 1), "battery_status": status,
                "battery_bus_voltage": 450.0, "battery_bus_current": round(flow["battery"] / 450.0, 1),
                "battery_power": flow["battery"], "unit_status": status, "unit_power": flow["battery"],
                "unit_bus_voltage": 450.0, "unit_soc": round(self.soc, 1), "unit_soh": 99.0,
                "unit_working_mode": {0: 0, 1: 3, 2: 4, 4: 5, 5: 6}.get(self.settings["working_mode"], 4)
                if not self.settings["forced_state"] else 1,
                "unit_rated_charge_power": 5000, "unit_rated_discharge_power": 5000, "unit_fault_id": 0,
                "unit_bus_current": round(flow["battery"] / 450.0, 1), "battery_temperature": 24.5,
                "remaining_time": 0, "max_charge_power": 5000, "max_discharge_power": 5000,
                "battery_total_charge": self.energy["battery_total_charge"],
                "battery_total_discharge": self.energy["battery_total_discharge"],
                "battery_day_charge": self.energy["battery_day_charge"],
                "battery_day_discharge": self.energy["battery_day_discharge"],
                "battery_product": 1 if self.lg_resu else 2, "soh_calibration": 0,
            })
            units = len(self.packs)
            share = {unit: flow["battery"] / units for unit in self.packs}
            found.update({"unit_day_charge": round(self.energy["battery_day_charge"] / units, 2),
                          "unit_day_discharge": round(self.energy["battery_day_discharge"] / units, 2),
                          "unit_total_charge": round(self.energy["battery_total_charge"] / units, 2),
                          "unit_total_discharge": round(self.energy["battery_total_discharge"] / units, 2)})
            if 2 in self.packs:
                found.update({"unit2_soc": round(self.soc, 1), "unit2_status": 2 if flow["battery"] else 1,
                              "unit2_power": round(share[2]), "unit2_day_charge": found["unit_day_charge"],
                              "unit2_day_discharge": found["unit_day_discharge"], "unit2_voltage": 450.0,
                              "unit2_current": round(share[2] / 450.0, 1), "unit2_temperature": 24.0,
                              "unit2_total_charge": found["unit_total_charge"],
                              "unit2_total_discharge": found["unit_total_discharge"]})
            for unit, count in self.packs.items():
                for pack in range(1, count + 1):
                    name = "u%dp%d_" % (unit, pack)
                    power = round(share[unit] / count)
                    found.update({name + "serial": "PK%d%d0000000001" % (unit, pack), name + "firmware": "V100R002C00",
                                  name + "working_status": 2, name + "soc": round(self.soc, 1), name + "power": power,
                                  name + "voltage": 450.0, name + "current": round(power / 450.0, 1),
                                  name + "total_charge": round(self.energy["battery_total_charge"] / units / count, 2),
                                  name + "total_discharge": round(self.energy["battery_total_discharge"] / units / count, 2),
                                  name + "max_temperature": 25.5, name + "min_temperature": 23.0, name + "soh_calibration": 0})
        return found

    def _table(self) -> dict[int, int]:
        """Every register this inverter answers: its blocks (the gaps in them read 0), then the values."""
        tables = {**protocol.INVERTER_BLOCKS, **protocol.OPTIONAL_BLOCKS, **protocol.INVERTER_SETTINGS}
        if self.battery:
            tables.update({**protocol.BATTERY_BLOCKS, **protocol.BATTERY_SETTINGS})
            for unit in (1, 2):
                for pack in (1, 2, 3):
                    tables["pack_%d_%d" % (unit, pack)] = protocol.pack_table(unit, pack)
                    tables["pack_extra_%d_%d" % (unit, pack)] = protocol.pack_extra_table(unit, pack)
        if self.meter_lost:
            tables.pop("meter")
        table = {}
        for block in tables.values():
            start, size = protocol.span(block)
            table.update({register: 0 for register in range(start, start + size)})
        pv = protocol.pv_table(self.strings)
        start, size = protocol.span(pv)
        table.update({register: 0 for register in range(start, start + size)})
        values = {**self._readings(), **self.settings}
        for block in [*tables.values(), pv]:
            table.update(protocol.encode(block, values))
        for start, words in self.periods.items():
            table.update({start + n: word for n, word in enumerate(words)})
        return table

    def _writable(self, register: int) -> bool:
        if register in (protocol.STARTUP, protocol.SHUTDOWN, protocol.HEARTBEAT_REGISTER):
            return True
        blocks = [*protocol.INVERTER_SETTINGS.values()] + ([*protocol.BATTERY_SETTINGS.values()] if self.battery else [])
        for block in blocks:
            start, size = protocol.span(block)
            if start <= register < start + size:
                return True
        for start, words in self.periods.items():
            if start <= register < start + len(words):
                return True
        return False

    def _write(self, register: int, values: list[int]) -> None:
        if register == protocol.STARTUP:
            self.stopped = False
            return
        if register == protocol.SHUTDOWN:
            self.stopped = True
            return
        if register == protocol.HEARTBEAT_REGISTER:
            return
        for start, words in self.periods.items():
            if start <= register < start + len(words):
                for n, value in enumerate(values):
                    words[register - start + n] = value
                return
        table = self._table()
        for n, value in enumerate(values):
            table[register + n] = value
        blocks = [*protocol.INVERTER_SETTINGS.values()] + ([*protocol.BATTERY_SETTINGS.values()] if self.battery else [])
        for block in blocks:
            start, size = protocol.span(block)
            found = protocol.decode(block, [table.get(start + n, 0) for n in range(size)], start)
            self.settings.update({key: value for key, value in found.items() if key in self.settings})

    # ---- the frames -------------------------------------------------------------------------------------------

    def respond(self, request):
        pdu = request.get("pdu") if isinstance(request, dict) else None
        if not isinstance(pdu, (bytes, bytearray)) or not pdu:
            raise DriverError("invalid_value", "not a Modbus request")
        if self.part is not None:
            return self.part.respond(request.get("unit", protocol.UNIT), bytes(pdu))
        if request.get("unit", protocol.UNIT) == protocol.DONGLE_UNIT and pdu[:1] == b"\x03":
            if self.direct:   # no Smart Dongle behind a direct link
                return bytes([0x83, 0x0B])
            register, count = struct.unpack(">HH", pdu[1:5])
            self._step()
            start, size = protocol.span(protocol.DONGLE)
            flow = self.flow
            table = {register: 0 for register in range(start, start + size)}
            table.update(protocol.encode(protocol.DONGLE, {
                "dongle_input_power": flow["pv"], "dongle_load_power": flow["load"], "dongle_grid_power": flow["grid"],
                "dongle_battery_power": flow["battery"], "dongle_active_power": flow["pv"] - flow["battery"]}))
            if any(register + n not in table for n in range(count)):
                return bytes([0x83, 2])
            return bytes([3, 2 * count]) + b"".join(struct.pack(">H", table[register + n]) for n in range(count))
        if request.get("unit", protocol.UNIT) not in (protocol.UNIT, 0):   # unit 0: the device itself too (HA's default)
            raise DriverError("timeout", "no device at that unit")
        function = pdu[0]
        if function == protocol.FILE and len(pdu) > 1 and pdu[1] in (protocol.FILE_START, protocol.FILE_FRAME,
                                                                     protocol.FILE_COMPLETE):
            return self._upload(bytes(pdu))
        if function == protocol.LOGIN:
            return self._login(bytes(pdu))
        if function == 3:
            register, count = struct.unpack(">HH", pdu[1:5])
            if count > protocol.MAX_READ:
                return bytes([0x83, 3])
            self._step()
            table = self._table()
            if any(register + n not in table for n in range(count)):
                return bytes([0x83, 2])
            data = b"".join(struct.pack(">H", table[register + n]) for n in range(count))
            return bytes([3, len(data)]) + data
        if function in (6, 16):
            register = struct.unpack(">H", pdu[1:3])[0]
            values = [struct.unpack(">H", pdu[3:5])[0]] if function == 6 else \
                list(struct.unpack(">%dH" % (pdu[5] // 2), pdu[6:6 + pdu[5]]))
            if self.direct and not self.logged_in and register != protocol.HEARTBEAT_REGISTER:
                return bytes([function | 0x80, NO_PERMISSION])
            if any(not self._writable(register + n) for n in range(len(values))):
                return bytes([function | 0x80, 2])
            self._write(register, values)
            self._step()
            return bytes([function]) + pdu[1:5]
        return bytes([function | 0x80, 1])

    # ---- files ----------------------------------------------------------------------------------------------------

    def optimizer_list(self) -> dict[int, dict]:
        """The optimizers as the inverter's files tell them: address -> information and values."""
        found = {}
        per_string = max(1, self.optimizers // max(1, self.strings))
        # Optimizers on a few shaded panels of about twenty: each gives a panel's share, at most its 450 W.
        pv = min(self.flow["pv"] / PANELS, 430.0)
        for address in range(1, self.optimizers + 1):
            string, position = (address - 1) // per_string + 1, (address - 1) % per_string + 1
            fault = self.optimizer_fault and address == 2
            power = 0 if fault else round(pv, 1)
            found[address] = {
                "online": "online", "string": string, "position": position, "serial": "OPT00000000000%02d" % address,
                "software": "V100R001C00SPC127", "alias": "", "model": "SUN2000-450W-P2",
                "output_power": power, "voltage_to_ground": 120.0, "output_voltage": 0 if fault else 45.0,
                "output_current": 0 if fault else round(power / 45.0, 2), "input_voltage": 38.5,
                "input_current": 0 if fault else round(power / 38.5 * 1.01, 2), "temperature": 85.0 if fault else 41.5,
                "running": "faulty" if fault else "standby" if not power else "running",
                "energy": round(self.energy["accumulated_yield"] / PANELS, 3),
                "alarms": ["overtemperature"] if fault else []}
        return found

    def _upload(self, pdu: bytes) -> bytes:
        refused = bytes([protocol.FILE | 0x80, 2])
        if self.direct and not self.logged_in:
            return bytes([protocol.FILE | 0x80, NO_PERMISSION])
        sub, file_type = pdu[1], pdu[3] if len(pdu) > 3 else None
        if sub == protocol.FILE_START:
            if not self.optimizers or file_type not in (protocol.OPTIMIZER_INFO_FILE, protocol.OPTIMIZER_DATA_FILE):
                return refused
            optimizers = self.optimizer_list()
            if file_type == protocol.OPTIMIZER_INFO_FILE:
                data = protocol.optimizer_info_file(optimizers)
            else:
                start, end = protocol.parse_optimizer_query(pdu[4:])
                when = protocol.parse_time(self.settings["system_time"]) - 60   # the last 5-minute unit
                data = protocol.optimizer_data_file(when, optimizers) if start <= when <= end else b""
            self.uploads[file_type] = data
            return protocol.file_start_reply(file_type, len(data), FILE_FRAME)
        data = self.uploads.get(file_type)
        if data is None:
            return refused
        if sub == protocol.FILE_FRAME:
            frame = struct.unpack(">H", pdu[4:6])[0]
            if frame * FILE_FRAME >= max(1, len(data)):
                return refused
            return protocol.file_frame_reply(file_type, frame, data[frame * FILE_FRAME:(frame + 1) * FILE_FRAME])
        del self.uploads[file_type]
        return protocol.file_complete_reply(file_type, modbus.crc16(data))

    def _login(self, pdu: bytes) -> bytes:
        if not self.direct:
            return bytes([protocol.LOGIN | 0x80, 1])   # a Smart Dongle: no login, it writes anyway
        if pdu[1] == protocol.LOGIN_CHALLENGE:
            return bytes([protocol.LOGIN, protocol.LOGIN_CHALLENGE, 17]) + CHALLENGE + b"\0"
        if pdu[1] == protocol.LOGIN_ANSWER:
            reply = protocol.login_reply(pdu, self.password, CHALLENGE)
            self.logged_in = reply[3] == 0
            return reply
        return bytes([protocol.LOGIN | 0x80, 1])

    def connection_lost(self):
        """A new connection (the real link reconnected): the login is gone."""
        self.logged_in = False

    # ---- the EMMA's and the charger's own ------------------------------------------------------------------

    PART_SIMULATIONS = {
        EMMA: [{"id": "night", "label": {"hu": "Leszáll az éj (nincs napelemes termelés)", "en": "Night falls (no PV power)"}},
               {"id": "day", "label": {"hu": "Felkel a nap", "en": "The sun rises"}}],
        CHARGER: [{"id": "plug_in", "label": {"hu": "Az autót rádugják", "en": "The car is plugged in"}},
                  {"id": "unplug", "label": {"hu": "Az autót lehúzzák", "en": "The car is unplugged"}}],
    }

    def _simulate_part(self, action):
        if self.model == EMMA and action in ("night", "day"):
            self.part.night = action == "night"
        elif self.model == CHARGER and action in ("plug_in", "unplug"):
            self.part.plugged = action == "plug_in"
        else:
            raise DriverError("unsupported", "no simulation %r" % action)

    # ---- what a person (or the weather) does ---------------------------------------------------------------

    def simulations(self):
        if self.part is not None:
            return [dict(item) for item in self.PART_SIMULATIONS[self.model]]
        found = [{"id": "night", "label": {"hu": "Leszáll az éj (nincs napelemes termelés)", "en": "Night falls (no PV power)"}},
                 {"id": "day", "label": {"hu": "Felkel a nap", "en": "The sun rises"}},
                 {"id": "clouds", "label": {"hu": "Beborul (30% napfény)", "en": "Clouds come (30% sunshine)"}},
                 {"id": "alarm", "label": {"hu": "Hálózati túlfeszültség (riasztás)", "en": "Grid overvoltage (alarm)"}},
                 {"id": "alarm_cleared", "label": {"hu": "A riasztás elmúlik", "en": "The alarm clears"}},
                 {"id": "meter_lost", "label": {"hu": "A mérő kapcsolata megszakad / visszajön",
                                                "en": "The meter's link is lost / back"}}]
        if self.battery:
            found += [{"id": "outage", "label": {"hu": "Áramszünet (back-up az akkuról)", "en": "Power cut (back-up from the battery)"}},
                      {"id": "grid_back", "label": {"hu": "Visszajön a hálózat", "en": "The grid is back"}}]
        if self.battery:
            found.append({"id": "lg_resu", "label": {"hu": "Az akku LG RESU / újra LUNA2000",
                                                     "en": "The battery is an LG RESU / a LUNA2000 again"}})
        if self.optimizers:
            found.append({"id": "optimizer_fault", "label": {"hu": "A 2. optimalizáló túlmelegszik / rendben",
                                                             "en": "Optimizer 2 overheats / is fine again"}})
        if self.direct:
            found.append({"id": "password_changed", "label": {"hu": "A telepítő megváltoztatja a jelszót",
                                                              "en": "The installer changes the password"}})
        return found

    def simulate(self, action):
        if self.part is not None:
            self._simulate_part(action)
            return
        if action == "night":
            self.night = True
        elif action == "day":
            self.night, self.sun = False, FIXTURE["sun"]
        elif action == "clouds":
            self.night, self.sun = False, FIXTURE["sun"] * 0.3
        elif action == "alarm":
            self.alarm = 1 << 9   # grid overvoltage
        elif action == "alarm_cleared":
            self.alarm = 0
        elif action == "meter_lost":
            self.meter_lost = not self.meter_lost
        elif action == "outage" and self.battery:
            self.outage = True
        elif action == "grid_back" and self.battery:
            self.outage = False
        elif action == "lg_resu" and self.battery:
            self.lg_resu = not self.lg_resu
        elif action == "optimizer_fault" and self.optimizers:
            self.optimizer_fault = not self.optimizer_fault
        elif action == "password_changed" and self.direct:
            self.password, self.logged_in = "changed1", False
        else:
            raise DriverError("unsupported", "no simulation %r" % action)
        self._step()


class MockHuaweiServer:
    """A MockHuawei on 127.0.0.1 over Modbus TCP (for the real link's tests). close() stops it."""

    def __init__(self, device: MockHuawei | None = None):
        import socket  # here: the mock itself also runs in the browser, without sockets and threads
        import threading
        self.device = device or MockHuawei()
        self.lock = threading.Lock()
        self.silent = False
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(4)
        self.port = self.server.getsockname()[1]
        self.closed = False
        self.threading = threading
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self.closed:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            with self.lock:
                self.device.connection_lost()
            self.threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client):
        with client:
            buffer = b""
            while not self.closed:
                try:
                    data = client.recv(1024)
                except OSError:
                    return
                if not data:
                    return
                buffer += data
                while len(buffer) >= 6 and len(buffer) >= 6 + int.from_bytes(buffer[4:6], "big"):
                    size = 6 + int.from_bytes(buffer[4:6], "big")
                    try:
                        transaction, unit, pdu = protocol.unframe(buffer[:size])
                    except ValueError:
                        return
                    buffer = buffer[size:]
                    if self.silent:
                        continue
                    try:
                        with self.lock:
                            reply = self.device.respond({"pdu": pdu, "unit": unit})
                    except (DriverError, ValueError):
                        continue
                    client.sendall(protocol.frame(transaction, unit, reply))

    def close(self):
        self.closed = True
        try:
            self.server.close()
        except OSError:
            pass
