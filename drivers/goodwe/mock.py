"""A simulated GoodWe inverter: an ET hybrid (with a battery and a meter), a DT three-phase or MS single-phase grid
inverter, or an older ES hybrid. It answers the same frames as the real ones (Modbus RTU wrapped in AA55, or the
ES family's AA55 blocks) from a small energy flow at noon (fixtures/state.json): the sun, the house's load, the
battery, the grid. What is written acts on it: the export limit caps what goes to the grid, the operation mode
and the discharge depth steer the battery."""

import copy
import json
import struct
from pathlib import Path

from drivers._core.errors import DriverError
from drivers._core.mock import MockDevice
from drivers.goodwe import protocol

FOLDER = Path(__file__).parent
FIXTURE = json.loads((FOLDER / "fixtures" / "state.json").read_text(encoding="utf-8"))

ET = "GoodWe ET / EH / BT / BH hybrid inverter"
DT = "GoodWe DT / SDT three-phase inverter"
MS = "GoodWe MS / DNS / XS single-phase inverter"
ES = "GoodWe ES / EM / BP hybrid inverter"
SYSTEMS = {  # model -> (family, serial, model name, phases, battery)
    ET: ("ET", "9010KETU000W0001", "GW10K-ET", 3, True),
    DT: ("DT", "5010KDTU000W0001", "GW10K-DT", 3, False),
    MS: ("DT", "5003KDSN000W0001", "GW3000D-NS", 1, False),
    ES: ("ES", "95048ESU000W0001", "GW5048-ES", 1, True),
}
STEP_SECONDS = 5


class MockGoodwe(MockDevice):
    def __init__(self, model: str | None = None):
        super().__init__()
        self.model = model if model in SYSTEMS else ET
        self.family, self.serial, self.model_name, self.phases, self.battery = SYSTEMS[self.model]
        state = copy.deepcopy(FIXTURE)
        self.sun, self.load, self.rated = state["sun"], state["load"], state["rated_power"]
        self.soc = float(state["soc"])
        self.capacity = state["battery_capacity_wh"]
        self.energy = dict(state["energy"])
        self.night = self.fault = self.outage = self.meter_lost = self.stopped = False
        self.settings = {"export_enabled": 0, "export_limit": self.rated if self.family != "DT" or self.phases == 1 else 100,
                         "work_mode": 0, "min_soc": 10, "charge_current": 250,
                         "eco_words": protocol.eco_group(0, v2=True, on=False), "time": "2026-12-07 12:00:00"}
        self.eco_v2 = self.family == "ET"
        self.flow = {}
        self.ets = {}  # ET/DT: the register table (made on each read)
        self._step()

    @classmethod
    def for_record(cls, record: dict) -> "MockGoodwe":
        return cls(record.get("product") or record.get("model"))

    # ---- the energy flow --------------------------------------------------------------------------------------

    def _step(self):
        pv = 0 if self.night or self.stopped else self.sun
        load = self.load
        charge = discharge = 0
        mode = self.settings["work_mode"]
        eco = self.eco()
        if self.battery:
            room = 5000
            floor = self.settings["min_soc"]
            if eco == "eco_charge":
                charge = room if self.soc < 100 else 0
            elif eco == "eco_discharge":
                discharge = room if self.soc > floor else 0
            elif mode == 2:  # back-up: keep the battery full
                charge = room if self.soc < 100 else 0
            elif pv > load and self.soc < 100:
                charge = min(pv - load, room)
            elif pv < load and self.soc > floor:
                discharge = min(load - pv, room)
            self.soc = min(100.0, max(0.0, self.soc + (charge - discharge) * STEP_SECONDS / 3600 / self.capacity * 100))
        export = pv + discharge - charge - load
        if export > 0 and self.settings["export_enabled"]:
            limit = self.settings["export_limit"]
            cap = limit if self.family != "DT" or self.phases == 1 else self.rated * limit / 100
            if export > cap:  # the inverter holds the panels back
                pv -= export - cap
                export = cap
        if self.outage or mode == 1:  # off the grid
            pv, export = min(pv, load + charge - discharge), 0
        self.flow = {"pv": round(pv, 1), "load": round(load, 1), "grid": round(export, 1),
                     "battery": round(discharge - charge, 1)}
        hours = STEP_SECONDS / 3600 / 1000
        self.energy["pv"] += pv * hours
        self.energy["day"] += pv * hours
        self.energy["export"] += max(export, 0) * hours
        self.energy["import"] += max(-export, 0) * hours
        self.energy["load"] += load * hours
        self.energy["charge"] += charge * hours
        self.energy["discharge"] += discharge * hours

    def eco(self) -> str | None:
        """The all-day eco charge / discharge, when the work mode is eco and its first group says so."""
        if self.settings["work_mode"] != 3:
            return None
        return protocol.eco_state(getattr(self, "es_eco", None) if self.family == "ES" and hasattr(self, "es_eco")
                                  else self.settings["eco_words"])

    def _readings(self) -> dict:
        """The values the inverter reports now, by reading id."""
        pv, grid, battery, load = self.flow["pv"], self.flow["grid"], self.flow["battery"], self.flow["load"]
        phases = self.phases
        values = {"pv_time": self.settings["time"], "vpv1": 0 if self.night else 412.5, "ipv1": round(pv / 2 / 412.5, 1),
                  "ppv1": round(pv / 2), "vpv2": 0 if self.night else 398.1, "ipv2": round(pv / 2 / 398.1, 1),
                  "ppv2": round(pv / 2), "pv1_mode": 0 if self.night else 2, "pv2_mode": 0 if self.night else 2,
                  "total_inverter_power": round(pv + battery), "active_power": round(grid),
                  "reactive_power": 0, "apparent_power": round(abs(pv + battery)),
                  "temperature": 41.2, "temperature_air": 35.0, "temperature_module": 44.8, "temperature_heatsink": 43.0,
                  "work_mode": 3 if self.fault else 0 if self.night and not self.battery else 2 if self.outage else 1,
                  "grid_mode": 0 if self.outage else 2 if self.fault else 1,
                  "error_codes": 1 << 17 if self.fault else 0, "warning_code": 0, "safety_country": 32,
                  "e_total": round(self.energy["pv"], 1), "e_day": round(self.energy["day"], 1),
                  "h_total": 8123, "e_total_exp": round(self.energy["export"], 1), "e_day_exp": 4.2,
                  "e_total_imp": round(self.energy["import"], 1), "e_day_imp": 1.1,
                  "e_load_total": round(self.energy["load"], 1), "e_load_day": 9.8,
                  "load_ptotal": round(load), "backup_ptotal": 0, "ups_load": 0, "function_bit": 0,
                  "bus_voltage": 380.0, "nbus_voltage": 190.0, "diagnose_result": 0, "operation_mode_code": 0,
                  "power_factor": 1.0, "total_input_power": round(pv), "derating_mode": 0, "rssi": 78,
                  "pload": round(max(pv + battery, 0)), "energy_mode": 2, "effective_work_mode": 1,
                  "grid_in_out": 1 if grid > 0 else 2 if grid < 0 else 0, "meter_status": 1}
        for n in range(1, phases + 1):
            values.update({"vgrid%d" % n: 0 if self.outage else 230.1 + n, "igrid%d" % n: round(abs(pv + battery) / 230 / phases, 1),
                           "fgrid%d" % n: 0 if self.outage else 50.01, "pgrid%d" % n: round((pv + battery) / phases),
                           "backup_v%d" % n: 230.0, "backup_i%d" % n: 0.0, "backup_f%d" % n: 50.0, "backup_p%d" % n: 0,
                           "load_mode%d" % n: 1, "load_p%d" % n: round(load / phases)})
        if phases == 3:
            values.update({"vline1": 400.2, "vline2": 399.8, "vline3": 401.1})
        if self.battery:
            values.update({"vbattery1": 51.2 if self.family == "ES" else 409.6,
                           "ibattery1": round(battery / (51.2 if self.family == "ES" else 409.6), 1),
                           "pbattery1": round(battery),
                           "battery_mode": 2 if battery > 0 else 3 if battery < 0 else 1,
                           "e_bat_charge_total": round(self.energy["charge"], 1), "e_bat_charge_day": 3.4,
                           "e_bat_discharge_total": round(self.energy["discharge"], 1), "e_bat_discharge_day": 2.1,
                           "battery_bms": 255, "battery_index": 1, "battery_status": 0, "battery_temperature": 23.5,
                           "battery_charge_limit": 25, "battery_discharge_limit": 25, "battery_error_l": 0,
                           "battery_error_h": 0, "battery_warning_l": 0, "battery_warning_h": 0, "battery_error": 0,
                           "battery_warning": 0, "battery_soc": round(self.soc), "battery_soh": 99, "battery_modules": 4,
                           "battery_protocol": 287, "battery_sw_version": 12, "battery_hw_version": 3,
                           "battery_max_cell_temp": 24.1, "battery_min_cell_temp": 22.9,
                           "battery_max_cell_voltage": 3342, "battery_min_cell_voltage": 3321})
        if self.family == "ET":  # a big hybrid's further strings and MPPTs, its reactive power by phase, a second meter
            extra = 0 if self.night else 1
            values.update({"ppv_total": round(pv), "pv_channel": 6,
                           "vpv5": 0 if self.night else 385.0, "ipv5": round(1.8 * extra, 1),
                           "vpv6": 0 if self.night else 379.2, "ipv6": round(1.7 * extra, 1),
                           "pmppt1": round(pv / 2), "imppt1": round(pv / 2 / 412.5, 1),
                           "pmppt2": round(pv / 2), "imppt2": round(pv / 2 / 398.1, 1),
                           "pmppt3": round(690 * extra), "imppt3": round(1.8 * extra, 1),
                           "meter2_active_power": round(-850 * extra), "meter2_comm_status": 1, "apparent_power1": round(abs(pv + battery) / phases)})
            values.update({"reactive_power%d" % n: 12 for n in range(1, phases + 1)})
            if self.battery:  # a second battery stack beside the first
                values.update({"vbattery2": 408.8, "ibattery2": round(battery / 409.6 / 2, 1), "pbattery2": round(battery / 2),
                               "battery2_mode": 2 if battery > 0 else 3 if battery < 0 else 1, "battery2_status": 0,
                               "battery2_temperature": 22.9, "battery2_charge_limit": 25, "battery2_discharge_limit": 25,
                               "battery2_error_l": 0, "battery2_error_h": 0, "battery2_warning_l": 0, "battery2_warning_h": 0,
                               "battery2_soc": round(self.soc) - 1, "battery2_soh": 98, "battery2_modules": 3,
                               "battery2_protocol": 287, "battery2_sw_version": 12, "battery2_hw_version": 3,
                               "battery2_max_cell_temp": 23.6, "battery2_min_cell_temp": 22.4,
                               "battery2_max_cell_voltage": 3338, "battery2_min_cell_voltage": 3318})
        if self.family == "DT":
            values["leakage_current"] = 14  # mA
        meter = -grid
        values.update({"meter_comm_status": 2 if self.meter_lost else 1, "meter_power": round(-meter),
                       "meter_reactive_power": 0, "meter_power_factor": 0.99, "meter_freq": 50.0,
                       "meter_e_total_exp": round(self.energy["export"], 3), "meter_e_total_imp": round(self.energy["import"], 3),
                       "meter_apparent_power": round(abs(meter)), "meter_type": 1, "meter_sw_version": 5})
        for n in range(1, phases + 1):
            values.update({"meter_power%d" % n: round(-meter / phases), "meter_power_factor%d" % n: 0.99,
                           "meter_voltage%d" % n: 230.4, "meter_current%d" % n: round(abs(meter) / 230 / phases, 1),
                           "meter_e_total_exp%d" % n: round(self.energy["export"] / phases, 2),
                           "meter_e_total_imp%d" % n: round(self.energy["import"] / phases, 2)})
        return values

    # ---- the registers ------------------------------------------------------------------------------------------

    def _table(self) -> dict[int, int]:
        values = self._readings()
        table = {}

        def put(block, registers):
            start, size = block
            for n, word in enumerate(protocol.encode(registers, values, start, size)):
                table[start + n] = word

        if self.family == "ET":
            info = [0] * protocol.INFO_ET[1]
            info[0], info[1], info[2] = 2, self.rated, 1 if self.phases == 3 else 0
            info[3:11] = protocol.text_words(self.serial, 8)
            info[11:16] = protocol.text_words(self.model_name, 5)
            info[16], info[17], info[19] = 9, 9, 22
            info[21:27] = protocol.text_words("04029-09-S11", 6)
            info[27:33] = protocol.text_words("02041-22-S00", 6)
            table.update({protocol.INFO_ET[0] + n: word for n, word in enumerate(info)})
            put(protocol.RUNTIME_ET, protocol.REGISTERS_ET)
            put(protocol.BATTERY_ET, protocol.REGISTERS_ET_BATTERY)
            put(protocol.METER_ET, protocol.REGISTERS_ET_METER)
            put(protocol.METER_ET_ENERGIES, protocol.REGISTERS_ET_METER_ENERGIES)
            put(protocol.MPPT_ET, protocol.REGISTERS_ET_MPPT)
            if self.battery:
                put(protocol.BATTERY2_ET, protocol.REGISTERS_ET_BATTERY2)
                put(protocol.BATTERY2_EXT_ET, protocol.REGISTERS_ET_BATTERY2_EXT)
            table.update(dict(zip(range(protocol.ET_TIME, protocol.ET_TIME + 3), protocol.encode_time(self.settings["time"]))))
            table[protocol.ET_BACKUP_SUPPLY] = 1
            table[protocol.ET_COLD_START] = 0
            table[protocol.ET_BATTERY_CHARGE_CURRENT] = self.settings["charge_current"]
            table[protocol.ET_MIN_SOC] = self.settings["min_soc"]
            table[protocol.ET_WORK_MODE] = self.settings["work_mode"]
            table[protocol.ET_EXPORT_ENABLED] = self.settings["export_enabled"]
            table[protocol.ET_EXPORT_LIMIT] = int(self.settings["export_limit"])
            for n, base in enumerate((protocol.ET_ECO_V2, 47553, 47559, 47565)):
                group = self.settings["eco_words"] if n == 0 else protocol.eco_group(0, v2=True, on=False)
                table.update({base + k: word for k, word in enumerate(group)})
            for n in range(6):
                table[protocol.ET_PEAK_SHAVING + n] = 0
            table[protocol.ET_OFFLINE], table[protocol.ET_OFFLINE + 1] = 1, 0
            table[protocol.ET_CLEAR_BATTERY_MODE] = 0
        else:
            info = [0] * protocol.INFO_DT[1]
            info[3:11] = protocol.text_words(self.serial, 8)
            info[11:16] = protocol.text_words(self.model_name, 5)
            info[33], info[34], info[35] = 7, 7, 0x10
            table.update({protocol.INFO_DT[0] + n: word for n, word in enumerate(info)})
            put(protocol.RUNTIME_DT, protocol.REGISTERS_DT)
            put(protocol.METER_DT_LEAK, protocol.REGISTERS_DT_METER)
            table.update(dict(zip(range(protocol.DT_TIME, protocol.DT_TIME + 3), protocol.encode_time(self.settings["time"]))))
            table[protocol.DT_EXPORT_ENABLED] = self.settings["export_enabled"]
            if self.phases == 1:
                limit = int(self.settings["export_limit"])
                table[protocol.DT_EXPORT_LIMIT_1PH], table[protocol.DT_EXPORT_LIMIT_1PH + 1] = limit >> 16, limit & 0xFFFF
            else:
                table[protocol.DT_EXPORT_LIMIT_3PH] = int(self.settings["export_limit"])
            for register in (protocol.DT_START, protocol.DT_STOP, protocol.DT_RESTART):
                table[register] = 0
        return table

    def _writable(self, register: int) -> bool:
        if self.family == "ET":
            return register >= 45000
        return register >= 40000

    def _written(self, before: dict[int, int], after: dict[int, int]) -> None:
        """What a write changed, back into the settings."""
        changed = {register for register in after if after.get(register) != before.get(register)}
        if not changed:
            return
        if self.family == "ET":
            if protocol.ET_EXPORT_ENABLED in changed:
                self.settings["export_enabled"] = after[protocol.ET_EXPORT_ENABLED]
            if protocol.ET_EXPORT_LIMIT in changed:
                self.settings["export_limit"] = after[protocol.ET_EXPORT_LIMIT]
            if protocol.ET_MIN_SOC in changed:
                self.settings["min_soc"] = after[protocol.ET_MIN_SOC]
            if protocol.ET_BATTERY_CHARGE_CURRENT in changed:
                self.settings["charge_current"] = after[protocol.ET_BATTERY_CHARGE_CURRENT]
            if changed & set(range(protocol.ET_TIME, protocol.ET_TIME + 3)):
                self.settings["time"] = protocol.decode_time([after[protocol.ET_TIME + n] for n in range(3)])
            if changed & set(range(protocol.ET_ECO_V2, protocol.ET_ECO_V2 + 6)):
                self.settings["eco_words"] = [after[protocol.ET_ECO_V2 + n] for n in range(6)]
            if protocol.ET_WORK_MODE in changed:
                self.settings["work_mode"] = after[protocol.ET_WORK_MODE]
        else:
            if protocol.DT_EXPORT_ENABLED in changed:
                self.settings["export_enabled"] = after[protocol.DT_EXPORT_ENABLED]
            if self.phases == 1 and changed & {protocol.DT_EXPORT_LIMIT_1PH, protocol.DT_EXPORT_LIMIT_1PH + 1}:
                self.settings["export_limit"] = after[protocol.DT_EXPORT_LIMIT_1PH] << 16 | after[protocol.DT_EXPORT_LIMIT_1PH + 1]
            if self.phases == 3 and protocol.DT_EXPORT_LIMIT_3PH in changed:
                self.settings["export_limit"] = after[protocol.DT_EXPORT_LIMIT_3PH]
            if changed & set(range(protocol.DT_TIME, protocol.DT_TIME + 3)):
                self.settings["time"] = protocol.decode_time([after[protocol.DT_TIME + n] for n in range(3)])
            if after.get(protocol.DT_STOP):
                self.stopped = True  # stopped: no power until started
            if after.get(protocol.DT_START):
                self.stopped = False

    # ---- the ES family ------------------------------------------------------------------------------------------

    def _es(self, frame: bytes) -> bytes:
        code, payload = protocol.aa55_request(frame)
        values = self._readings()
        if code == protocol.AA55_DEVICE_INFO[0]:
            info = bytearray(86)
            info[0:5] = b"14200"
            info[5:15] = self.model_name.encode().ljust(10)
            info[31:47] = self.serial.encode()
            info[51:63] = b"02041-14-S00"
            return protocol.aa55_reply(protocol.AA55_DEVICE_INFO[1], bytes(info))
        if code == protocol.AA55_RUNTIME[0]:
            values["energy_mode"] = 64 if self.flow["battery"] < 0 else 128 if self.flow["battery"] > 0 else 2
            return protocol.aa55_reply(protocol.AA55_RUNTIME[1], protocol.encode_bytes(protocol.REGISTERS_ES, values,
                                                                                      protocol.RUNTIME_ES_SIZE))
        if code == protocol.AA55_SETTINGS[0]:
            settings = {"backup_supply": 1, "export_enabled": self.settings["export_enabled"], "capacity": 100,
                        "min_soc": self.settings["min_soc"], "export_limit": self.settings["export_limit"],
                        "soc_protection": 1, "work_mode_setting": self.settings["work_mode"]}
            return protocol.aa55_reply(protocol.AA55_SETTINGS[1], protocol.encode_bytes(protocol.SETTINGS_ES, settings,
                                                                                       protocol.SETTINGS_ES_SIZE))
        if code == "011A":
            register, count = struct.unpack(">HB", payload)
            words = [self._es_register(register + n) for n in range(count)]
            return protocol.aa55_reply("019A", b"".join(struct.pack(">H", word) for word in words))
        if code == protocol.ES_WRITE_REGISTER:
            register, words = protocol.es_written(payload)
            for n, word in enumerate(words):
                self._es_set(register + n, word)
            return protocol.aa55_reply("02B9", b"\x06")
        if code == protocol.ES_EXPORT_LIMIT:
            self.settings["export_limit"] = struct.unpack(">H", payload)[0]
            self.settings["export_enabled"] = 1
            return protocol.aa55_reply("03B5", b"\x06")
        if code == protocol.ES_WORK_MODE:
            self.settings["work_mode"] = payload[0]
            return protocol.aa55_reply("03D9", b"\x06")
        if code in (protocol.ES_OFFGRID_WORK_MODE, protocol.ES_STORE_ENERGY_MODE):
            return protocol.aa55_reply("03B6", b"\x06")
        if code == protocol.ES_RELAY_CONTROL:
            return protocol.aa55_reply("03B7", b"\x06")
        raise DriverError("protocol_error", "the mock does not know %s" % code)

    def _es_register(self, register: int) -> int:
        eco = getattr(self, "es_eco", protocol.eco_group(0, v2=False, on=False))
        if protocol.ES_ECO_V1 <= register < protocol.ES_ECO_V1 + 4:
            return eco[register - protocol.ES_ECO_V1]
        if protocol.ES_ECO_V1 + 4 <= register < protocol.ES_ECO_V1 + 16:
            return protocol.eco_group(0, v2=False, on=False)[(register - protocol.ES_ECO_V1) % 4]
        return 0

    def _es_set(self, register: int, word: int) -> None:
        if register == protocol.ES_DOD_REGISTER:
            self.settings["min_soc"] = word
        elif protocol.ES_ECO_V1 <= register < protocol.ES_ECO_V1 + 4:
            eco = list(getattr(self, "es_eco", protocol.eco_group(0, v2=False, on=False)))
            eco[register - protocol.ES_ECO_V1] = word
            self.es_eco = eco

    # ---- answering ---------------------------------------------------------------------------------------------

    def respond(self, request):
        if self.night and self.family == "DT":
            raise DriverError("timeout", "asleep")  # a grid inverter switches off at night
        if "aa55" in request:
            code, _ = protocol.aa55_request(request["aa55"])
            if self.family != "ES" and code != protocol.AA55_DEVICE_INFO[0]:
                raise DriverError("timeout", "no answer")  # the others answer only the device info this way
            self._step()
            return self._es(request["aa55"])
        frame = request["rtu"]
        if self.family == "ES":
            raise DriverError("timeout", "no answer")
        expected = protocol.ADDRESS_ET if self.family == "ET" else protocol.ADDRESS_DT
        if frame[0] != expected:
            raise DriverError("timeout", "no answer to another address")
        self._step()
        table = self._table()
        before = dict(table)
        reply = protocol.rtu_reply(frame, table, self._writable)
        self._written(before, table)
        return reply

    # ---- what a person (or the weather) does ---------------------------------------------------------------

    def simulations(self):
        found = [{"id": "night", "label": {"hu": "Leszáll az éj (nincs napelemes termelés)", "en": "Night falls (no PV power)"}},
                 {"id": "day", "label": {"hu": "Felkel a nap", "en": "The sun rises"}},
                 {"id": "clouds", "label": {"hu": "Beborul (30% napfény)", "en": "Clouds come (30% sunshine)"}},
                 {"id": "fault", "label": {"hu": "Hálózati feszültséghiba", "en": "Grid voltage failure"}},
                 {"id": "fault_cleared", "label": {"hu": "A hiba elmúlik", "en": "The fault clears"}}]
        if self.battery:
            found += [{"id": "outage", "label": {"hu": "Áramszünet (szigetüzem az akkuról)", "en": "Power cut (back-up from the battery)"}},
                      {"id": "grid_back", "label": {"hu": "Visszajön a hálózat", "en": "The grid is back"}}]
        found.append({"id": "meter_lost", "label": {"hu": "A mérő kapcsolata megszakad", "en": "The meter's link is lost"}})
        return found

    def simulate(self, action):
        if action == "night":
            self.night = True
        elif action == "day":
            self.night, self.sun = False, FIXTURE["sun"]
        elif action == "clouds":
            self.night, self.sun = False, FIXTURE["sun"] * 0.3
        elif action == "fault":
            self.fault = True
        elif action == "fault_cleared":
            self.fault = False
        elif action == "outage" and self.battery:
            self.outage = True
        elif action == "grid_back" and self.battery:
            self.outage = False
        elif action == "meter_lost":
            self.meter_lost = not self.meter_lost
        else:
            raise DriverError("unsupported", "no simulation %r" % action)
        self._step()


class MockGoodweServer:
    """A MockGoodwe on 127.0.0.1: UDP (the AA55 and RTU frames) and Modbus TCP, each on a port of its own (for the
    real link's tests). close() stops both."""

    def __init__(self, device: MockGoodwe | None = None):
        import socket  # here: the mock itself also runs in the browser, without sockets and threads
        import threading
        self.device = device or MockGoodwe()
        self.lock = threading.Lock()
        self.silent = False
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.udp_port = self.udp.getsockname()[1]
        self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp.bind(("127.0.0.1", 0))
        self.tcp.listen(4)
        self.tcp_port = self.tcp.getsockname()[1]
        self.closed = False
        self.threading = threading
        threading.Thread(target=self._udp, daemon=True).start()
        threading.Thread(target=self._accept, daemon=True).start()

    def _answer(self, message):
        with self.lock:
            return self.device.respond(message)

    def _udp(self):
        while not self.closed:
            try:
                data, sender = self.udp.recvfrom(2048)
            except OSError:
                return
            if self.silent:
                continue
            try:
                reply = self._answer({"aa55": data} if data.startswith(b"\xaa\x55") else {"rtu": data})
            except (DriverError, ValueError):
                continue
            self.udp.sendto(reply, sender)

    def _accept(self):
        while not self.closed:
            try:
                client, _ = self.tcp.accept()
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
                while len(buffer) >= 6 and len(buffer) >= 6 + int.from_bytes(buffer[4:6], "big"):
                    size = 6 + int.from_bytes(buffer[4:6], "big")
                    transaction, pdu = struct.unpack(">H", buffer[:2])[0], buffer[6:size]
                    buffer = buffer[size:]
                    rtu = pdu + struct.pack("<H", protocol.crc16(pdu))
                    try:
                        reply = self._answer({"rtu": rtu})
                    except (DriverError, ValueError):
                        continue
                    client.sendall(protocol.rtu_to_tcp(transaction, reply))

    def close(self):
        self.closed = True
        for sock in (self.udp, self.tcp):
            try:
                sock.close()
            except OSError:
                pass
