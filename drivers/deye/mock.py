"""A simulated Deye inverter behind its Solarman data logger: a single- or three-phase hybrid with a battery (a
three-phase one with two battery packs), a string inverter or a microinverter. It answers the same Modbus PDUs as the
real one, from the same register tables (registers.py), with a small energy flow at noon (fixtures/state.json). Every
setting the real one has is there with a likely value and can be written; what is written acts on it where it matters
to the flow: the work mode, solar sell and the sell limit cap the export, the energy pattern and the battery's
currents and levels steer the battery, the time-of-use programs charge it from the grid, grid peak shaving discharges
it, the inverter can be switched off, a microinverter's output limit caps it, a generator on the GEN port feeds the
house when it runs.

At night a string inverter or a microinverter sleeps: its logger has no answer from it (a timeout)."""

import copy
import json
import struct
from pathlib import Path

from drivers._core.errors import DriverError
from drivers._core.mock import MockDevice
from drivers.deye import protocol
from drivers.deye import registers as maps

FOLDER = Path(__file__).parent
FIXTURE = json.loads((FOLDER / "fixtures" / "state.json").read_text(encoding="utf-8"))

HYBRID_1 = "Deye single-phase hybrid inverter"
HYBRID_3 = "Deye three-phase hybrid inverter"
STRING = "Deye string inverter"
MICRO = "Deye microinverter"
SYSTEMS = {  # model -> (family, device type, rated power W, PV strings, phases, logger serial, inverter serial)
    HYBRID_1: ("hybrid1", 0x0300, 6000, 2, 1, 2700000001, "2300000001"),
    HYBRID_3: ("hybrid3", 0x0500, 12000, 2, 3, 2700000003, "2300000003"),
    STRING: ("string", 0x0200, 8000, 2, 3, 2700000002, "2300000002"),
    MICRO: ("micro", 0x0400, 800, 4, 1, 4100000004, "2300000004"),
}
PACKS = 2   # a three-phase hybrid's battery packs
GENERATOR = 3000   # W, a running generator gives
DEFAULT_PROGRAMS = "00:00/3000/80/grid; 05:00/3000/30/-; 09:00/5000/20/-; 17:00/5000/30/-; 21:00/5000/40/-; 23:00/3000/80/grid"
# The settings as a freshly installed inverter has them (a 48 V lithium battery); a battery voltage is 8× on a
# high-voltage hybrid. The settings not here start at their lowest value (off, the first choice).
DEFAULTS = {
    "self_check_time": 60, "inverter_on": True, "max_solar_power": 6500, "battery_type": "lithium",
    "battery_equalization_voltage": 57.6, "battery_absorption_voltage": 57.6, "battery_float_voltage": 55.2,
    "battery_capacity": FIXTURE["battery_capacity_ah"], "battery_empty_voltage": 46, "zero_export_power": 20,
    "battery_equalization_cycle": 90, "battery_equalization_time": 2, "battery_temperature_compensation": 0,
    "max_charge_current": 100, "max_discharge_current": 100, "battery_mode": "capacity", "battery_wake_up": False,
    "battery_resistance": 25, "battery_efficiency": 99, "battery_shutdown_soc": 10, "battery_restart_soc": 20,
    "battery_low_soc": 15, "battery_shutdown_voltage": 46, "battery_restart_voltage": 52, "battery_low_voltage": 47.5,
    "generator_run_time": 24, "generator_cooling_time": 0, "generator_charge_start_voltage": 49,
    "generator_charge_start_soc": 30, "generator_charge_current": 40, "grid_charge_start_voltage": 49,
    "grid_charge_start_soc": 30, "grid_charge_current": 40, "generator_charge": False, "grid_charge": False,
    "io_mode": "generator", "smartload_off_voltage": 49, "smartload_off_soc": 30, "smartload_on_voltage": 52,
    "smartload_on_soc": 90, "generator_min_pv_power": 500, "charging_signal": "normal", "energy_pattern": "load_first",
    "work_mode": "zero_export_to_ct", "max_sell_power": 5000, "solar_sell": True, "grid_reconnect_time": 60,
    "grid_frequency_setting": "50", "grid_voltage_setting": "230_398", "grid_voltage_high": 264.5,
    "grid_voltage_low": 184, "grid_frequency_high": 51.5, "grid_frequency_low": 47.5, "generator_peak_power": 8000,
    "grid_peak_power": 8000, "grid_max_export_power": 12000, "grid_max_import_power": 12000, "bms_type": "pylon",
    "meter": True, "ac_coupling": "none", "generator_input": True, "mppt_scanning": True,
    "over_frequency_start": 50.2, "over_frequency_reduction": 40, "power_factor": 1, "active_power_limit": 100,
    "island_protection": True, "soft_start": True, "gfdi": True, "over_frequency_derating": True, "riso": True,
}
HIGH_VOLTAGE_SETTINGS = {name for name in DEFAULTS if name.startswith(("battery_", "smartload_")) and
                         name.endswith("voltage") or name.endswith("_start_voltage")}


class MockDeye(MockDevice):
    def __init__(self, model: str | None = None, high_voltage: bool = False):
        super().__init__()
        self.model = model if model in SYSTEMS else HYBRID_1
        (self.family, self.device_type, self.rated, self.strings, self.phases, self.logger_serial,
         self.serial) = SYSTEMS[self.model]
        if high_voltage and self.family == "hybrid3":
            self.device_type = 0x0006
        self.high_voltage = self.device_type in protocol.HIGH_VOLTAGE
        self.battery = self.family in maps.PROGRAMS
        self.fields = maps.FIELDS[self.family]
        self.writable = [field for field in self.fields if field.write]
        state = copy.deepcopy(FIXTURE)
        self.sun, self.load, self.soc = state["sun"] * self.rated / 6000, state["load"], float(state["soc"])
        self.voltage = state["battery_voltage"] * (8 if self.high_voltage else 1)
        self.energy = dict(state["energy"], generator_total_energy=123.4, generator_day_energy=0.0)
        if not self.family.startswith("hybrid"):   # a smaller plant: its yields too
            for key in ("total_yield", "daily_yield"):
                self.energy[key] = round(self.energy[key] * self.rated / 6000, 1)
        hours, minutes = state["clock"].split(":")
        self.clock = "2026-06-21 %02d:%02d:00" % (int(hours), int(minutes))
        self.night = self.outage = self.generator = False
        self.fault = 0
        self.eeprom = None   # the last EEPROM initialisation asked (a microinverter's)
        self.words = self._settings_words()
        self.flow = {}
        self._step()

    @classmethod
    def for_record(cls, record: dict) -> "MockDeye":
        return cls(record.get("product") or record.get("model"))

    # ---- the settings: kept as the inverter keeps them, in its registers ---------------------------------------

    def _settings_words(self) -> dict[int, int]:
        values = {}
        for field in self.writable:
            if field.kind == "clock":
                continue
            value = DEFAULTS.get(field.id)
            if value is None:
                value = False if field.kind in ("flag", "bit") else next(iter(field.enum.values()))[0] \
                    if field.enum else field.low or 0
            elif self.high_voltage and field.id in HIGH_VOLTAGE_SETTINGS:
                value *= 8
            if field.low is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
                value = max(field.low, min(field.high, value))
            values[field.id] = value
        words = protocol.encode(self.writable, values, self.high_voltage)
        starts = maps.PROGRAMS.get(self.family)
        if starts:
            rows = protocol.parse_programs(DEFAULT_PROGRAMS, self.high_voltage)
            rows["voltage"] = protocol.parse_voltages("49; 49; 49; 49; 49; 49" if not self.high_voltage else
                                                      "392; 392; 392; 392; 392; 392", self.high_voltage)
            for row, start in starts.items():
                words.update({start + n: word for n, word in enumerate(rows[row])})
            words[maps.TOU[self.family]] = 0
        return words

    @property
    def settings(self) -> dict:
        """The settings as the inverter shows them (its units)."""
        return protocol.decode(self.writable, self.words, self.high_voltage)

    @property
    def programs(self) -> dict[str, list[int]]:
        return {row: [self.words[start + n] for n in range(protocol.PROGRAM_SLOTS)]
                for row, start in maps.PROGRAMS.get(self.family, {}).items()}

    # ---- the energy flow --------------------------------------------------------------------------------------

    def _program(self, programs) -> int:
        now = int(self.clock[11:13]) * 100 + int(self.clock[14:16])
        times = programs["time"]
        return max([n for n in range(protocol.PROGRAM_SLOTS) if times[n] <= now] or [protocol.PROGRAM_SLOTS - 1])

    def _step(self):
        s = self.settings
        on = s.get("inverter_on", True)
        pv = 0 if self.night or not on else self.sun
        if self.family == "micro":
            pv = min(pv, self.rated * s["active_power_limit"] / 100)
        if not self.battery:
            pv = min(pv, self.rated)
            self.flow = {"pv": round(pv), "battery": 0, "grid": 0, "load": 0, "generator": 0}
            return
        volts = self.voltage / (8 if self.high_voltage else 1)
        charge_max = s["max_charge_current"] * volts
        discharge_max = s["max_discharge_current"] * volts
        floor = max(s["battery_shutdown_soc"], s["battery_low_soc"])
        generator = GENERATOR if self.generator and s["io_mode"] == "generator" else 0
        battery = 0  # + charging, - discharging (Deye's own sign is the other way)
        if on:
            tou = self.words[maps.TOU[self.family]] & 1
            programs = self.programs
            program = self._program(programs)
            target = programs["soc"][program] if tou else floor
            if tou and programs["charge"][program] & 1 and s["grid_charge"] and self.soc < target:
                battery = min(charge_max, s["grid_charge_current"] * volts, programs["power"][program] *
                              (10 if self.high_voltage else 1))
            elif s["energy_pattern"] == "battery_first":   # the sun fills the battery, the house gets the rest
                battery = min(pv, charge_max)
                if pv < self.load and self.soc > target:
                    battery = 0
            else:                                          # load first: the surplus in, the shortfall out
                battery = pv + generator - self.load
                if battery < 0 and self.soc <= target:
                    battery = 0
            if s["grid_peak_shaving"] and self.soc > floor:
                over = self.load + battery - pv - generator - s["grid_peak_power"]
                if over > 0:
                    battery -= over
            battery = max(-discharge_max, min(charge_max, battery))
            if battery > 0 and self.soc >= 100 or battery < 0 and self.soc <= floor:
                battery = 0
        grid = self.load + battery - pv - generator           # + import
        if not self.outage and grid < 0:
            selling = s["work_mode"] == "selling_first" or s["solar_sell"]
            cap = s["max_sell_power"] if selling else 0
            if -grid > cap:
                keep = cap if selling else -s["zero_export_power"]   # zero export: a little import stays
                pv -= -grid - keep
                grid = -keep
        if self.outage:
            battery, grid = pv + generator - self.load, 0
        self.flow = {"pv": round(max(0, pv)), "battery": round(battery), "grid": round(grid), "load": self.load,
                     "generator": generator}

    # ---- what it reads ----------------------------------------------------------------------------------------

    def _readings(self) -> dict:
        flow, phases = self.flow, self.phases
        found = {"device_type": self.device_type, "modbus_address": 1, "protocol_version": "1.0.5.0",
                 "serial_number": self.serial, "control_firmware": "1.0.5.6-3.3.2.0-1.1.0.0",
                 "communication_firmware": "1.0.2.3-1.0.0.0", "mppts": self.strings, "phases": phases,
                 "rated_phase": phases, "chip_type": 1, "rated_power": self.rated, "device_flags": 0,
                 "mcu_board_version": "1.0.0.0", "afci_version": "0.0.0.0", "mcu_version": "1.0.1.0",
                 "self_check": "disabled", "clock": self.clock,
                 "device_state": "fault" if self.fault else "normal" if flow["pv"] or self.battery else "standby",
                 "alarm_1": 0, "alarm_2": 0, "fault_1": self.fault & 0xFFFF, "fault_2": self.fault >> 16 & 0xFFFF,
                 "fault_3": 0, "fault_4": 0, "grid_frequency": 50.01,
                 "dc_temperature": 41.5 if flow["pv"] else 22.0, "ac_temperature": 44.0 if flow["pv"] else 22.5}
        for key in ("total_yield", "daily_yield"):
            found[key] = self.energy[key]
        per_string = flow["pv"] / self.strings
        for n in range(1, self.strings + 1):
            voltage = (36.5 if self.family == "micro" else 380.0 + 5 * n) if per_string else 0
            found["pv%d_voltage" % n] = voltage
            found["pv%d_current" % n] = round(per_string / voltage, 1) if voltage else 0
            found["pv%d_power" % n] = round(per_string)
            found["pv%d_day_yield" % n] = round(self.energy["daily_yield"] / self.strings, 1)
            found["pv%d_total_yield" % n] = round(self.energy["total_yield"] / self.strings, 1)
        voltages = [230.1, 231.2, 229.8][:phases]
        lines = ("a", "b", "c")
        if self.family in ("string", "micro"):
            found.update({"active_power": flow["pv"], "output_ac_power": flow["pv"], "input_power": flow["pv"],
                          "apparent_power": flow["pv"], "reactive_power": 0, "temperature": 39.5 if flow["pv"] else 21.0,
                          "grid_voltage": voltages[0], "grid_current": round(flow["pv"] / voltages[0], 1),
                          "meter_load_power": 1400, "meter_grid_power": 1400 - flow["pv"], "meter_load_day": 11.2,
                          "meter_load_total": 10234.2, "meter_day_export": 7.9, "meter_total_export": 6789.1,
                          "meter_day_import": 2.3, "meter_total_import": 3456.7})
            for n, voltage in enumerate(voltages):
                found["grid_voltage_%s" % lines[n]] = voltage
                found["grid_current_%s" % lines[n]] = round(flow["pv"] / phases / voltage, 1)
            for n, pair in enumerate(("ab", "bc", "ca")[:phases if phases > 1 else 0]):
                found["grid_voltage_%s" % pair] = round(voltages[n] * 3 ** 0.5, 1)
            return found
        output = flow["pv"] - flow["battery"]
        found.update({key: self.energy[key] for key in self.energy})
        battery_power = -flow["battery"]   # Deye's sign: + discharge
        found.update({
            "grid_voltage": voltages[0], "grid_current": round(flow["grid"] / voltages[0], 2),
            "grid_power": flow["grid"], "external_power": flow["grid"], "internal_power": flow["grid"],
            "inverter_power": round(output), "load_power": flow["load"], "ups_power": 0,
            "battery_temperature": 24.5, "battery_voltage": round(self.voltage, 2), "battery_soc": round(self.soc),
            "battery_power": battery_power, "battery_current": round(battery_power / self.voltage, 2),
            "battery_corrected_capacity": FIXTURE["battery_capacity_ah"], "load_frequency": 50.0,
            "output_frequency": 50.0, "grid_connected": not self.outage, "power_on": True,
            "relays": "inverter_grid" if not self.outage else "inverter",
            "generator_running": bool(flow["generator"]), "generator_power": flow["generator"],
            "generator_voltage": 230.0 if flow["generator"] else 0, "generator_frequency": 50.0 if flow["generator"] else 0,
            "bms_charge_voltage": 56.8, "bms_discharge_voltage": 47.0, "bms_charge_current": 100,
            "bms_discharge_current": 100, "bms_soc": round(self.soc), "bms_voltage": round(self.voltage, 2),
            "bms_current": round(battery_power / self.voltage), "bms_max_charge_current": 100,
            "bms_max_discharge_current": 100, "battery_alarm": False, "battery_fault": False, "bms_flags": 0,
            "grid_power_factor": 0.99,
        })
        if self.high_voltage:   # the BMS counts in the high-voltage pack's own units
            for key in ("bms_charge_voltage", "bms_discharge_voltage"):
                found[key] *= 8
        names = ("l1", "l2", "l3") if self.family == "hybrid1" else lines
        for n, voltage in enumerate(voltages):
            line, number = names[n], "l%d" % (n + 1)
            found.update({"grid_voltage_" + line: voltage, "grid_power_" + line: round(flow["grid"] / phases),
                          "load_power_" + line: round(flow["load"] / phases), "load_power_" + lines[n]: round(flow["load"] / phases),
                          "output_voltage_" + number: voltage, "output_power_" + number: round(output / phases),
                          "output_current_" + number: round(output / phases / voltage, 1),
                          "load_voltage_" + number: voltage, "load_current_" + number: round(flow["load"] / phases / voltage, 1),
                          "internal_ct%d_power" % (n + 1): round(flow["grid"] / phases),
                          "external_ct%d_power" % (n + 1): round(flow["grid"] / phases),
                          "internal_ct%d_current" % (n + 1): round(flow["grid"] / phases / voltage, 1),
                          "external_ct%d_current" % (n + 1): round(flow["grid"] / phases / voltage, 1),
                          "generator_voltage_" + number: 230.0 if flow["generator"] else 0,
                          "generator_power_" + number: round(flow["generator"] / phases), "ups_power_" + number: 0})
        found["output_voltage"] = voltages[0]
        return found

    def _packs(self) -> dict:
        found = {}
        for n in range(1, PACKS + 1):
            pack = "pack%d_" % n
            found.update({pack + "serial": "PK2300000%d" % n, pack + "voltage": round(self.voltage, 1),
                          pack + "current": round(-self.flow["battery"] / self.voltage / PACKS, 1),
                          pack + "temperature": 24.5, pack + "max_cell_temperature": 25.1,
                          pack + "min_cell_temperature": 23.9, pack + "mos_temperature": 26.0, pack + "soc": round(self.soc),
                          pack + "soh": 99.0, pack + "capacity": FIXTURE["battery_capacity_ah"] / PACKS,
                          pack + "max_cell_voltage": 3.31, pack + "min_cell_voltage": 3.29, pack + "cycles": 112 + n,
                          pack + "mos": 0, pack + "alarm": False, pack + "fault": False,
                          pack + "software_version": "1.2.0.0", pack + "hardware_version": "1.0.0.0"})
        return found

    def _table(self) -> dict[int, int]:
        """Every register this inverter answers: its tables (the rest of the first 0x300, and a three-phase
        hybrid's battery-pack block, read 0)."""
        table = {register: 0 for register in range(0x0300)}
        readings = [field for field in self.fields if not field.write]
        table.update(protocol.encode(readings, self._readings(), self.high_voltage))
        table.update(self.words)
        clock = next(field for field in self.fields if field.id == "clock")
        table.update(protocol.encode([clock], {"clock": self.clock}))
        if self.family == "hybrid3":
            table.update({register: 0 for register in range(maps.PACK_COUNT, maps.PACK_START + maps.PACKS * maps.PACK_STRIDE)})
            table[maps.PACK_COUNT] = PACKS
            fields = [field for n in range(1, PACKS + 1) for field in maps.pack_fields(n)]
            table.update(protocol.encode(fields, self._packs()))
        return table

    def _can_write(self, register: int) -> bool:
        if any(register in maps.word_list(field) for field in self.writable):
            return True
        if self.family == "micro" and register == maps.EEPROM:
            return True
        return register in protocol.program_words(self.family) or register == maps.TOU.get(self.family)

    def _write(self, register: int, values: list[int]) -> None:
        clock = next(field for field in self.fields if field.id == "clock")
        for n, value in enumerate(values):
            where = register + n
            if where in maps.word_list(clock):
                words = dict(zip(maps.word_list(clock), protocol.encode_field(clock, self.clock)))
                words[where] = value
                self.clock = protocol.decode([clock], words)["clock"]
            elif self.family == "micro" and where == maps.EEPROM:
                self.eeprom = value
            else:
                self.words[where] = value

    # ---- the frames -------------------------------------------------------------------------------------------

    def respond(self, request):
        pdu = request.get("pdu") if isinstance(request, dict) else None
        if not isinstance(pdu, (bytes, bytearray)) or not pdu:
            raise DriverError("invalid_value", "not a Modbus request")
        if self.night and not self.battery:
            raise DriverError("timeout", "the inverter sleeps: the data logger has no answer from it")
        function = pdu[0]
        if function == 3:
            register, count = struct.unpack(">HH", pdu[1:5])
            self._step()
            table = self._table()
            if count > 125 or any(register + n not in table for n in range(count)):
                return bytes([0x83, 2])
            data = b"".join(struct.pack(">H", table[register + n]) for n in range(count))
            return bytes([3, len(data)]) + data
        if function in (6, 16):
            register = struct.unpack(">H", pdu[1:3])[0]
            values = [struct.unpack(">H", pdu[3:5])[0]] if function == 6 else \
                list(struct.unpack(">%dH" % (pdu[5] // 2), pdu[6:6 + pdu[5]]))
            if any(not self._can_write(register + n) for n in range(len(values))):
                return bytes([function | 0x80, 2])
            self._write(register, values)
            self._step()
            return bytes([function]) + pdu[1:5]
        return bytes([function | 0x80, 1])

    # ---- what a person (or the weather) does ---------------------------------------------------------------

    def simulations(self):
        found = [{"id": "night", "label": {"hu": "Leszáll az éj (nincs napelemes termelés)", "en": "Night falls (no PV power)"}},
                 {"id": "day", "label": {"hu": "Felkel a nap", "en": "The sun rises"}},
                 {"id": "clouds", "label": {"hu": "Beborul (30% napfény)", "en": "Clouds come (30% sunshine)"}},
                 {"id": "fault", "label": {"hu": "Hálózati túlfeszültség (F13-as hiba)", "en": "Grid overvoltage (fault F13)"}},
                 {"id": "fault_cleared", "label": {"hu": "A hiba elmúlik", "en": "The fault clears"}}]
        if self.battery:
            found += [{"id": "outage", "label": {"hu": "Áramszünet (az akkuról megy a ház)", "en": "Power cut (the house runs from the battery)"}},
                      {"id": "grid_back", "label": {"hu": "Visszajön a hálózat", "en": "The grid is back"}},
                      {"id": "evening", "label": {"hu": "Este 6 óra (nagy fogyasztás)", "en": "6 pm (a big load)"}},
                      {"id": "generator_on", "label": {"hu": "Elindul az aggregát (3 kW)", "en": "The generator starts (3 kW)"}},
                      {"id": "generator_off", "label": {"hu": "Leáll az aggregát", "en": "The generator stops"}}]
        return found

    def simulate(self, action):
        if action == "night":
            self.night = True
        elif action == "day":
            self.night, self.sun = False, FIXTURE["sun"] * self.rated / 6000
        elif action == "clouds":
            self.night, self.sun = False, FIXTURE["sun"] * self.rated / 6000 * 0.3
        elif action == "fault":
            self.fault = 1 << 12   # F13
        elif action == "fault_cleared":
            self.fault = 0
        elif action == "outage" and self.battery:
            self.outage = True
        elif action == "grid_back" and self.battery:
            self.outage = False
        elif action == "evening" and self.battery:
            self.clock, self.night, self.load = self.clock[:11] + "18:00:00", True, 9500
        elif action in ("generator_on", "generator_off") and self.battery:
            self.generator = action == "generator_on"
        else:
            raise DriverError("unsupported", "no simulation %r" % action)
        self._step()


class MockDeyeServer:
    """A MockDeye behind a Solarman V5 logger on 127.0.0.1 (TCP), which also answers the UDP serial question.
    close() stops it."""

    def __init__(self, device: MockDeye | None = None):
        import socket  # here: the mock itself also runs in the browser, without sockets and threads
        import threading
        self.device = device or MockDeye()
        self.lock = threading.Lock()
        self.silent = False
        self.chatty = False   # sends a heartbeat frame of its own before each answer
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(4)
        self.port = self.server.getsockname()[1]
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.udp_port = self.udp.getsockname()[1]
        self.closed = False
        self.threading = threading
        threading.Thread(target=self._accept, daemon=True).start()
        threading.Thread(target=self._discovery, daemon=True).start()

    @property
    def serial(self) -> int:
        return self.device.logger_serial

    def _discovery(self):
        while not self.closed:
            try:
                data, sender = self.udp.recvfrom(1024)
            except OSError:
                return
            if data == protocol.DISCOVERY_MESSAGE:
                self.udp.sendto(b"127.0.0.1,AABBCCDDEEFF,%d" % self.serial, sender)

    def _accept(self):
        while not self.closed:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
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
                while len(buffer) >= 3 and len(buffer) >= protocol.v5_size(buffer[:3]):
                    size = protocol.v5_size(buffer[:3])
                    try:
                        _, sequence, serial, payload = protocol.v5_parse(buffer[:size])
                        unit, pdu = protocol.unrtu(protocol.v5_question(payload))
                    except ValueError:
                        return
                    buffer = buffer[size:]
                    if self.silent or serial != self.serial or unit != protocol.UNIT:
                        continue  # a logger ignores a frame with another serial number
                    try:
                        with self.lock:
                            reply = protocol.rtu(unit, self.device.respond({"pdu": pdu}))
                    except DriverError:
                        reply = b""   # the inverter sleeps: the logger answers with nothing in it
                    except ValueError:
                        continue
                    if self.chatty:
                        body = b"\xa5" + struct.pack("<HHHI", 1, 0x4710, 0, self.serial) + b"\x00"
                        client.sendall(body + bytes([sum(body[1:]) & 0xFF, 0x15]))
                    client.sendall(protocol.v5_response(self.serial, sequence, reply))

    def close(self):
        self.closed = True
        for sock in (self.server, self.udp):
            try:
                sock.close()
            except OSError:
                pass
