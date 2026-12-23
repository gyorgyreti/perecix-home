"""Huawei SUN2000: the Modbus TCP frames, the register map and what the values mean.

The inverter (through its Smart Dongle, or its own Wi-Fi on newer firmware) speaks Modbus TCP on port 502 (6607 on
older firmware), unit 1. Reads are function 3, at most 64 registers each (gaps of a few unknown registers are fine);
writes are function 16 (6 for one register). Huawei's own function 0x41 logs in (sub-function 0x24: a 16-byte
challenge; 0x25: the user name and HMAC-SHA256(SHA256(password), challenge)): a direct link to the inverter needs it
before a setting is written; a Smart Dongle refuses the function and writes without it.

Protocol knowledge from Huawei's "SUN2000 Modbus Interface Definitions" and the huawei-solar library (read, not
copied).
"""

import hashlib
import hmac
import struct
from datetime import datetime, timezone

PORT = 502
UNIT = 1
MAX_READ = 64
WAIT_AFTER_CONNECT = 1.0       # the inverter drops a request sent at once after the connection opens
HEARTBEAT_REGISTER = 49999
LOGIN = 0x41
LOGIN_CHALLENGE = 0x24
LOGIN_ANSWER = 0x25
DEFAULT_USER, DEFAULT_PASSWORD = "installer", "00000a"   # the factory installer account


class ModbusError(Exception):
    """An exception answer: 1 illegal function, 2 illegal address, 3 illegal value, 4 device failure, 0x80+ Huawei's
    own (no permission)."""

    def __init__(self, code: int):
        super().__init__("Modbus exception %d" % code)
        self.code = code


# ---- frames -------------------------------------------------------------------------------------------------------

def frame(transaction: int, unit: int, pdu: bytes) -> bytes:
    return struct.pack(">HHHB", transaction & 0xFFFF, 0, len(pdu) + 1, unit) + pdu


def unframe(data: bytes) -> tuple[int, int, bytes]:
    """A Modbus TCP frame -> (transaction, unit, pdu). ValueError: not one."""
    if len(data) < 8:
        raise ValueError("a short frame")
    transaction, protocol_id, length, unit = struct.unpack(">HHHB", data[:7])
    if protocol_id != 0 or length != len(data) - 6:
        raise ValueError("not a Modbus TCP frame")
    return transaction, unit, data[7:]


def read_pdu(register: int, count: int) -> bytes:
    return struct.pack(">BHH", 3, register, count)


def write_pdu(register: int, values: list[int]) -> bytes:
    if len(values) == 1:
        return struct.pack(">BHH", 6, register, values[0] & 0xFFFF)
    return struct.pack(">BHHB", 16, register, len(values), 2 * len(values)) + b"".join(
        struct.pack(">H", value & 0xFFFF) for value in values)


def registers(pdu: bytes, count: int | None = None) -> list[int]:
    """A read answer -> its registers. ModbusError: an exception answer; ValueError: broken."""
    if len(pdu) >= 2 and pdu[0] & 0x80:
        raise ModbusError(pdu[1])
    if len(pdu) < 2 or pdu[0] != 3 or len(pdu) != 2 + pdu[1] or pdu[1] % 2:
        raise ValueError("not a read answer")
    found = list(struct.unpack(">%dH" % (pdu[1] // 2), pdu[2:]))
    if count is not None and len(found) != count:
        raise ValueError("%d registers instead of %d" % (len(found), count))
    return found


def written(pdu: bytes) -> None:
    if len(pdu) >= 2 and pdu[0] & 0x80:
        raise ModbusError(pdu[1])
    if len(pdu) != 5 or pdu[0] not in (6, 16):
        raise ValueError("not a write answer")


def challenge_pdu() -> bytes:
    return bytes([LOGIN, LOGIN_CHALLENGE, 1, 0])


def challenge(pdu: bytes) -> bytes:
    if len(pdu) >= 2 and pdu[0] & 0x80:
        raise ModbusError(pdu[1])
    if len(pdu) < 19 or pdu[:2] != bytes([LOGIN, LOGIN_CHALLENGE]) or pdu[2] != 17:
        raise ValueError("not a login challenge")
    return pdu[3:19]


def digest(password: str, seed: bytes) -> bytes:
    return hmac.digest(hashlib.sha256(password.encode("utf-8")).digest(), seed, "sha256")


def login_pdu(user: str, password: str, inverter_challenge: bytes, client_challenge: bytes) -> bytes:
    name = user.encode("utf-8")
    hashed = digest(password, inverter_challenge)
    body = client_challenge + bytes([len(name)]) + name + bytes([len(hashed)]) + hashed
    return bytes([LOGIN, LOGIN_ANSWER, len(body)]) + body


def login_ok(pdu: bytes, password: str, client_challenge: bytes) -> bool:
    """The login answer: 0 = accepted; the inverter's own MAC over our challenge proves it knows the password too."""
    if len(pdu) >= 2 and pdu[0] & 0x80:
        raise ModbusError(pdu[1])
    if len(pdu) < 5 or pdu[:2] != bytes([LOGIN, LOGIN_ANSWER]):
        raise ValueError("not a login answer")
    if pdu[3] != 0:
        return False
    size = pdu[4]
    return hmac.compare_digest(pdu[5:5 + size], digest(password, client_challenge))


def login_reply(request: bytes, password: str, inverter_challenge: bytes) -> bytes:
    """The inverter's answer to a login (the mock's)."""
    client = request[3:19]
    size = request[19]
    hashed = request[21 + size:21 + size + request[20 + size]]
    good = hmac.compare_digest(hashed, digest(password, inverter_challenge))
    mac = digest(password, client) if good else b""
    body = bytes([0 if good else 1, len(mac)]) + mac
    return bytes([LOGIN, LOGIN_ANSWER, len(body)]) + body


# ---- the register map ---------------------------------------------------------------------------------------------
# (reading id, register, kind, scale, English label). Kinds: u16, i16, u32, i32, ts (seconds), str<n> (n registers).

KINDS = {"u16": 1, "i16": 1, "u32": 2, "i32": 2, "ts": 2, "u64": 4, "i64": 4}


def size_of(kind: str) -> int:
    return int(kind[3:]) if kind.startswith("str") else KINDS[kind]


INFO = (
    ("model_name", 30000, "str15", 1, "Model"),
    ("serial_number", 30015, "str10", 1, "Serial number"),
    ("pn", 30025, "str10", 1, "Part number"),
)
INFO_B = (
    ("model_id", 30070, "u16", 1, "Model id"),
    ("pv_strings", 30071, "u16", 1, "PV strings"),
    ("mpp_trackers", 30072, "u16", 1, "MPP trackers"),
    ("rated_power", 30073, "u32", 1, "Rated power"),
    ("p_max", 30075, "u32", 1, "Maximum active power"),
    ("s_max", 30077, "u32", 1, "Maximum apparent power"),
)
STATE = (
    ("state_1", 32000, "u16", 1, "State 1"),
    ("state_2", 32002, "u16", 1, "State 2"),
    ("state_3", 32003, "u32", 1, "State 3"),
    ("alarm_1", 32008, "u16", 1, "Alarm 1"),
    ("alarm_2", 32009, "u16", 1, "Alarm 2"),
    ("alarm_3", 32010, "u16", 1, "Alarm 3"),
)
PV_START = 32016
MAX_STRINGS = 4
AC = (
    ("input_power", 32064, "i32", 1, "PV input power"),
    ("line_voltage_ab", 32066, "u16", 10, "Line voltage L1–L2"),
    ("line_voltage_bc", 32067, "u16", 10, "Line voltage L2–L3"),
    ("line_voltage_ca", 32068, "u16", 10, "Line voltage L3–L1"),
    ("phase_a_voltage", 32069, "u16", 10, "L1 voltage"),
    ("phase_b_voltage", 32070, "u16", 10, "L2 voltage"),
    ("phase_c_voltage", 32071, "u16", 10, "L3 voltage"),
    ("phase_a_current", 32072, "i32", 1000, "L1 current"),
    ("phase_b_current", 32074, "i32", 1000, "L2 current"),
    ("phase_c_current", 32076, "i32", 1000, "L3 current"),
    ("day_peak_power", 32078, "i32", 1, "Today's peak power"),
    ("active_power", 32080, "i32", 1, "Active power"),
    ("reactive_power", 32082, "i32", 1, "Reactive power"),
    ("power_factor", 32084, "i16", 1000, "Power factor"),
    ("grid_frequency", 32085, "u16", 100, "Grid frequency"),
    ("efficiency", 32086, "u16", 100, "Efficiency"),
    ("internal_temperature", 32087, "i16", 10, "Internal temperature"),
    ("insulation_resistance", 32088, "u16", 1000, "Insulation resistance"),
    ("device_status", 32089, "u16", 1, "Device status"),
    ("fault_code", 32090, "u16", 1, "Fault code"),
    ("startup_time", 32091, "ts", 1, "Started at"),
    ("shutdown_time", 32093, "ts", 1, "Stopped at"),
)
ENERGY = (
    ("accumulated_yield", 32106, "u32", 100, "Total yield"),
    ("total_dc_input", 32108, "u32", 100, "Total DC input energy"),
    ("hourly_yield", 32112, "u32", 100, "This hour's yield"),
    ("daily_yield", 32114, "u32", 100, "Today's yield"),
    ("monthly_yield", 32116, "u32", 100, "This month's yield"),
    ("yearly_yield", 32118, "u32", 100, "This year's yield"),
)
OPTIMIZERS = (
    ("optimizers", 37200, "u16", 1, "Optimizers"),
    ("optimizers_online", 37201, "u16", 1, "Optimizers online"),
)
METER = (
    ("meter_status", 37100, "u16", 1, "Meter status"),
    ("meter_voltage_a", 37101, "i32", 10, "Meter L1 voltage"),
    ("meter_voltage_b", 37103, "i32", 10, "Meter L2 voltage"),
    ("meter_voltage_c", 37105, "i32", 10, "Meter L3 voltage"),
    ("meter_current_a", 37107, "i32", 100, "Meter L1 current"),
    ("meter_current_b", 37109, "i32", 100, "Meter L2 current"),
    ("meter_current_c", 37111, "i32", 100, "Meter L3 current"),
    ("meter_power", 37113, "i32", 1, "Grid power (+ export, − import)"),
    ("meter_reactive_power", 37115, "i32", 1, "Meter reactive power"),
    ("meter_power_factor", 37117, "i16", 1000, "Meter power factor"),
    ("meter_frequency", 37118, "i16", 100, "Meter frequency"),
    ("grid_exported", 37119, "i32", 100, "Energy exported"),
    ("grid_imported", 37121, "i32", 100, "Energy imported"),
    ("grid_reactive_energy", 37123, "i32", 100, "Reactive energy"),
    ("meter_type", 37125, "u16", 1, "Meter type"),
    ("meter_line_voltage_ab", 37126, "i32", 10, "Meter L1–L2 voltage"),
    ("meter_line_voltage_bc", 37128, "i32", 10, "Meter L2–L3 voltage"),
    ("meter_line_voltage_ca", 37130, "i32", 10, "Meter L3–L1 voltage"),
    ("meter_power_a", 37132, "i32", 1, "Meter L1 power"),
    ("meter_power_b", 37134, "i32", 1, "Meter L2 power"),
    ("meter_power_c", 37136, "i32", 1, "Meter L3 power"),
)
BATTERY_UNIT = (
    ("unit_status", 37000, "u16", 1, "Battery unit status"),
    ("unit_power", 37001, "i32", 1, "Battery unit power"),
    ("unit_bus_voltage", 37003, "u16", 10, "Battery unit voltage"),
    ("unit_soc", 37004, "u16", 10, "Battery unit charge"),
    ("unit_soh", 37005, "u16", 10, "Battery state of health"),
    ("unit_working_mode", 37006, "u16", 1, "Battery working state"),
    ("unit_rated_charge_power", 37007, "u32", 1, "Rated charge power"),
    ("unit_rated_discharge_power", 37009, "u32", 1, "Rated discharge power"),
    ("unit_fault_id", 37014, "u16", 1, "Battery fault id"),
    ("unit_bus_current", 37021, "i16", 10, "Battery unit current"),
    ("battery_temperature", 37022, "i16", 10, "Battery temperature"),
    ("remaining_time", 37025, "u16", 1, "Remaining charge / discharge time"),
)
BATTERY_LIMITS = (
    ("max_charge_power", 37046, "u32", 1, "Maximum charge power (battery)"),
    ("max_discharge_power", 37048, "u32", 1, "Maximum discharge power (battery)"),
)
BATTERY = (
    ("rated_capacity", 37758, "u32", 1, "Rated capacity"),
    ("battery_soc", 37760, "u16", 10, "State of charge"),
    ("battery_status", 37762, "u16", 1, "Battery status"),
    ("battery_bus_voltage", 37763, "u16", 10, "Battery voltage"),
    ("battery_bus_current", 37764, "i16", 10, "Battery current"),
    ("battery_power", 37765, "i32", 1, "Battery power (+ charge, − discharge)"),
    ("battery_total_charge", 37780, "u32", 100, "Total battery charge"),
    ("battery_total_discharge", 37782, "u32", 100, "Total battery discharge"),
    ("battery_day_charge", 37784, "u32", 100, "Battery charge today"),
    ("battery_day_discharge", 37786, "u32", 100, "Battery discharge today"),
)
BATTERY_MODEL = (("battery_product", 47000, "u16", 1, "Battery product"),)
# The first unit's own counters, the SoH calibration (Home Assistant's battery template values).
BATTERY_UNIT_COUNTERS = (
    ("unit_day_charge", 37015, "u32", 100, "Unit 1 charged today"),
    ("unit_day_discharge", 37017, "u32", 100, "Unit 1 discharged today"),
)
BATTERY_UNIT_TOTALS = (
    ("unit_total_charge", 37066, "u32", 100, "Unit 1 charged in total"),
    ("unit_total_discharge", 37068, "u32", 100, "Unit 1 discharged in total"),
)
BATTERY_CALIBRATION = (("soh_calibration", 37926, "u16", 1, "SoH calibration"),)
# A second LUNA2000 unit on the same inverter (its own channel).
BATTERY_UNIT_2 = (
    ("unit2_soc", 37738, "u16", 10, "State of charge"),
    ("unit2_status", 37741, "u16", 1, "Status"),
    ("unit2_power", 37743, "i32", 1, "Power (+ charge, − discharge)"),
    ("unit2_day_charge", 37746, "u32", 100, "Charged today"),
    ("unit2_day_discharge", 37748, "u32", 100, "Discharged today"),
    ("unit2_voltage", 37750, "u16", 10, "Voltage"),
    ("unit2_current", 37751, "i16", 10, "Current"),
    ("unit2_temperature", 37752, "i16", 10, "Temperature"),
    ("unit2_total_charge", 37753, "u32", 100, "Charged in total"),
    ("unit2_total_discharge", 37755, "u32", 100, "Discharged in total"),
)
# Each unit's battery packs (1–3): unit u pack p from 38200 + 126 (u − 1) + 42 (p − 1); their temperatures and SoH
# calibration elsewhere.
PACK_START, PACK_STRIDE, UNIT_STRIDE, PACKS_PER_UNIT, UNITS = 38200, 42, 126, 3, 2
PACK_TEMPERATURES, PACK_CALIBRATION = 38452, 37920


def pack_table(unit: int, pack: int) -> tuple:
    base = PACK_START + UNIT_STRIDE * (unit - 1) + PACK_STRIDE * (pack - 1)
    name = "u%dp%d_" % (unit, pack)
    return (
        (name + "serial", base, "str10", 1, "Serial number"),
        (name + "firmware", base + 10, "str15", 1, "Firmware"),
        (name + "working_status", base + 28, "u16", 1, "Working status (code)"),
        (name + "soc", base + 29, "u16", 10, "State of charge"),
        (name + "power", base + 33, "i32", 1, "Power (+ charge, − discharge)"),
        (name + "voltage", base + 35, "u16", 10, "Voltage"),
        (name + "current", base + 36, "i16", 10, "Current"),
        (name + "total_charge", base + 38, "u32", 100, "Charged in total"),
        (name + "total_discharge", base + 40, "u32", 100, "Discharged in total"),
    )


def pack_extra_table(unit: int, pack: int) -> tuple:
    n = PACKS_PER_UNIT * (unit - 1) + pack - 1
    name = "u%dp%d_" % (unit, pack)
    return ((name + "max_temperature", PACK_TEMPERATURES + 2 * n, "i16", 10, "Highest temperature"),
            (name + "min_temperature", PACK_TEMPERATURES + 2 * n + 1, "i16", 10, "Lowest temperature"),
            (name + "soh_calibration", PACK_CALIBRATION + n, "u16", 1, "SoH calibration"))


# The Smart Dongle's own sums of the plant (its unit id 100).
DONGLE_UNIT = 100
DONGLE = (
    ("dongle_input_power", 37498, "u32", 1, "Plant input power"),
    ("dongle_load_power", 37500, "u32", 1, "Plant load power"),
    ("dongle_grid_power", 37502, "i32", 1, "Plant grid power (+ export, − import)"),
    ("dongle_battery_power", 37504, "i32", 1, "Plant battery power"),
    ("dongle_active_power", 37516, "i32", 1, "Plant active power"),
)
MPPT_ENERGY = tuple(("mppt%d_dc_energy" % n, 32212 + 2 * (n - 1), "u32", 100, "MPPT%d DC energy in total" % n)
                    for n in range(1, 5))
PV_EXTREMES = (
    ("pv_voltage_max", 32177, "i16", 10, "Highest PV voltage"),
    ("pv_voltage_min", 32178, "i16", 10, "Lowest PV voltage"),
)
STATISTICS_TIME = (("statistics_time", 32110, "ts", 1, "Yield statistics time"),)

# The settings (read every 15 minutes, as Home Assistant; written one by one).
SET_TIME = (("system_time", 40000, "ts", 1, "Inverter time"),)
SET_DERATING = (
    ("derating_percent", 40125, "i16", 10, "Active power derating (%)"),
    ("derating_fixed", 40126, "u32", 1, "Active power derating (W)"),
)
SET_MPPT = (
    ("mppt_scanning", 42054, "u16", 1, "MPPT multi-peak scanning"),
    ("mppt_scanning_interval", 42055, "u16", 1, "MPPT scanning interval"),
)
SET_EXPORT = (
    ("active_power_control_mode", 47415, "u16", 1, "Export control"),
    ("max_feed_grid_power", 47416, "i32", 1, "Export limit (W)"),
    ("max_feed_grid_power_percent", 47418, "i16", 10, "Export limit (%)"),
    ("active_power_limitation_mode", 47419, "u16", 1, "Export limit measured"),
    ("fail_safe_threshold", 47424, "u16", 10, "Fail-safe power limit"),
)
SET_BATTERY = (
    ("max_charging_power", 47075, "u32", 1, "Maximum charging power"),
    ("max_discharging_power", 47077, "u32", 1, "Maximum discharging power"),
    ("charging_cutoff", 47081, "u16", 10, "End-of-charge SoC"),
    ("discharging_cutoff", 47082, "u16", 10, "End-of-discharge SoC"),
    ("forced_period", 47083, "u16", 1, "Forced charge / discharge duration"),
    ("working_mode", 47086, "u16", 1, "Battery working mode"),
    ("charge_from_grid", 47087, "u16", 1, "Charge from the grid"),
    ("grid_charge_cutoff", 47088, "u16", 10, "Grid charge up to"),
)
SET_FORCED = (
    ("forced_state", 47100, "u16", 1, "Forced charge / discharge"),
    ("forced_soc", 47101, "u16", 10, "Forced target SoC"),
    ("backup_soc", 47102, "u16", 10, "Back-up power SoC"),
)
SET_GRID_CHARGE = (
    ("grid_charge_power", 47242, "u32", 1, "Grid charge power"),
    ("forced_target_mode", 47246, "u16", 1, "Forced charge / discharge target"),
    ("forced_charge_power", 47247, "u32", 1, "Forced charge power"),
    ("forced_discharge_power", 47249, "u32", 1, "Forced discharge power"),
)
SET_GRID_CHARGE_MAX = (("grid_charge_power_max", 47244, "u32", 1, "Maximum grid charge power"),)
SET_PLANT = (
    ("plant_grid_charge_power", 47590, "u32", 1, "Plant: maximum grid charge power"),
    ("grid_power_during_discharge", 47592, "u16", 1, "Maximum grid power while discharging"),
    ("adjustment_deadband", 47593, "u16", 1, "Adjustment deadband"),
)
SET_EXCESS = (("excess_pv_use", 47299, "u16", 1, "Excess PV energy in time-of-use"),)
SET_BACKUP = (
    ("backup_off_grid", 47604, "u16", 1, "Back-up: switch to off-grid"),
    ("backup_voltage", 47605, "u16", 1, "Back-up voltage when off-grid"),
)
SET_ESS_LOW = (("ess_low_power", 47842, "u16", 1, "Battery low-power mode"),)
SET_CAPACITY = (
    ("capacity_control_mode", 47954, "u16", 1, "Peak shaving"),
    ("peak_shaving_soc", 47955, "u16", 10, "Peak shaving reserve"),
)
LG_TOU_START, LG_TOU_SIZE, LG_TOU_PERIODS = 47028, 41, 10
TOU_START, TOU_SIZE = 47255, 43
FIXED_START, FIXED_SIZE = 47200, 41
PEAK_START, PEAK_SIZE = 47956, 64
STARTUP, SHUTDOWN = 40200, 40201
TOU_PERIODS, FIXED_PERIODS, PEAK_PERIODS = 14, 10, 14

INVERTER_BLOCKS = {"info": INFO, "info_b": INFO_B, "state": STATE, "ac": AC, "energy": ENERGY}
OPTIONAL_BLOCKS = {"optimizers": OPTIMIZERS, "meter": METER, "mppt_energy": MPPT_ENERGY, "pv_extremes": PV_EXTREMES,
                   "statistics_time": STATISTICS_TIME}
BATTERY_BLOCKS = {"battery": BATTERY, "battery_unit": BATTERY_UNIT, "battery_limits": BATTERY_LIMITS,
                  "battery_model": BATTERY_MODEL, "unit_counters": BATTERY_UNIT_COUNTERS,
                  "unit_totals": BATTERY_UNIT_TOTALS, "calibration": BATTERY_CALIBRATION, "unit_2": BATTERY_UNIT_2}
INVERTER_SETTINGS = {"time": SET_TIME, "derating": SET_DERATING, "mppt": SET_MPPT, "export": SET_EXPORT}
BATTERY_SETTINGS = {"battery_settings": SET_BATTERY, "forced": SET_FORCED, "grid_charge": SET_GRID_CHARGE,
                    "grid_charge_max": SET_GRID_CHARGE_MAX, "plant": SET_PLANT, "excess": SET_EXCESS,
                    "backup": SET_BACKUP, "ess_low": SET_ESS_LOW, "capacity": SET_CAPACITY}


def pv_table(strings: int) -> tuple:
    found = []
    for n in range(1, min(strings, MAX_STRINGS) + 1):
        register = PV_START + 2 * (n - 1)
        found += [("pv%d_voltage" % n, register, "i16", 10, "PV%d voltage" % n),
                  ("pv%d_current" % n, register + 1, "i16", 100, "PV%d current" % n)]
    return tuple(found)


def chunks(table, limit: int = MAX_READ) -> list[tuple]:
    """A table split into parts each read at once (at most `limit` registers from its first to its last)."""
    parts, part = [], []
    for entry in sorted(table, key=lambda entry: entry[1]):
        if part and entry[1] + size_of(entry[2]) - part[0][1] > limit:
            parts.append(tuple(part))
            part = []
        part.append(entry)
    return parts + ([tuple(part)] if part else [])


def span(table) -> tuple[int, int]:
    start = min(entry[1] for entry in table)
    end = max(entry[1] + size_of(entry[2]) for entry in table)
    return start, end - start


# ---- values -------------------------------------------------------------------------------------------------------

def _raw(words: list[int], kind: str):
    if kind.startswith("str"):
        return b"".join(struct.pack(">H", word) for word in words).split(b"\0")[0].decode("ascii", "replace").strip()
    if kind == "u16":
        return words[0]
    if kind == "i16":
        return words[0] - 0x10000 if words[0] & 0x8000 else words[0]
    value = 0
    for word in words:
        value = (value << 16) | word
    if kind == "i32":
        return value - 0x100000000 if value & 0x80000000 else value
    if kind == "i64":
        return value - (1 << 64) if value >> 63 else value
    return value


INVALID = {"u16": 0xFFFF, "i16": 0x7FFF, "u32": 0xFFFFFFFF, "i32": 0x7FFFFFFF, "u64": (1 << 64) - 1,
           "i64": (1 << 63) - 1}


def decode(table, words: list[int], start: int) -> dict:
    found = {}
    for name, register, kind, scale, _ in table:
        offset = register - start
        part = words[offset:offset + size_of(kind)]
        if len(part) < size_of(kind):
            continue
        raw = _raw(part, kind)
        if raw == INVALID.get(kind):
            continue  # "not available" on this inverter
        if kind == "ts":
            found[name] = time_text(raw)
        elif kind.startswith("str"):
            found[name] = raw
        else:
            found[name] = raw / scale if scale != 1 else raw
    return found


def to_words(value, kind: str, scale: int = 1) -> list[int]:
    if kind.startswith("str"):
        data = str(value).encode("ascii")[:2 * size_of(kind)].ljust(2 * size_of(kind), b"\0")
        return list(struct.unpack(">%dH" % size_of(kind), data))
    raw = int(round(float(value) * scale))
    size = size_of(kind)
    raw &= (1 << 16 * size) - 1
    return [(raw >> 16 * (size - 1 - n)) & 0xFFFF for n in range(size)]


def encode(table, values: dict) -> dict[int, int]:
    """Values -> {register: word} (the mock's)."""
    found = {}
    for name, register, kind, scale, _ in table:
        if values.get(name) is None:
            continue
        value = values[name]
        if kind == "ts":
            value = parse_time(value) if isinstance(value, str) else value
        for n, word in enumerate(to_words(value, kind, scale)):
            found[register + n] = word
    return found


def time_text(seconds: int) -> str:
    """Huawei's timestamps are the inverter's local time as seconds since 1970."""
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def parse_time(text: str) -> int:
    return int(datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp())


# ---- enumerations -------------------------------------------------------------------------------------------------

DEVICE_STATUS = {
    0x0000: "standby_initializing", 0x0001: "standby_insulation", 0x0002: "standby_irradiation",
    0x0003: "standby_grid", 0x0100: "starting", 0x0200: "on_grid", 0x0201: "on_grid_power_limited",
    0x0202: "on_grid_self_derating", 0x0203: "off_grid", 0x0300: "shutdown_fault", 0x0301: "shutdown_command",
    0x0302: "shutdown_ovgr", 0x0303: "shutdown_communication", 0x0304: "shutdown_power_limited",
    0x0305: "shutdown_manual_startup", 0x0306: "shutdown_dc_switches", 0x0307: "shutdown_rapid_cutoff",
    0x0308: "shutdown_input_underpowered", 0x030C: "shutdown_ess_end_of_discharge", 0x0401: "scheduling_cosphi_p",
    0x0402: "scheduling_q_u", 0x0403: "scheduling_pf_u", 0x0404: "scheduling_dry_contact", 0x0405: "scheduling_q_p",
    0x0500: "spot_check_ready", 0x0501: "spot_checking", 0x0600: "inspecting", 0x0700: "afci_self_check",
    0x0800: "iv_scanning", 0x0900: "dc_input_detection", 0x0A00: "off_grid_charging", 0xA000: "standby_no_irradiation",
}
DEVICE_STATUS_TITLES = {
    "standby_initializing": "Standby: initialising", "standby_insulation": "Standby: checking insulation",
    "standby_irradiation": "Standby: checking sunlight", "standby_grid": "Standby: checking the grid",
    "starting": "Starting", "on_grid": "On the grid", "on_grid_power_limited": "On the grid: power limited",
    "on_grid_self_derating": "On the grid: self-derating", "off_grid": "Off-grid: running",
    "shutdown_fault": "Stopped: fault", "shutdown_command": "Stopped: by command", "shutdown_ovgr": "Stopped: OVGR",
    "shutdown_communication": "Stopped: communication lost", "shutdown_power_limited": "Stopped: power limited",
    "shutdown_manual_startup": "Stopped: needs a manual start", "shutdown_dc_switches": "Stopped: DC switches off",
    "shutdown_rapid_cutoff": "Stopped: rapid shutdown", "shutdown_input_underpowered": "Stopped: too little input",
    "shutdown_ess_end_of_discharge": "Stopped: battery at end of discharge",
    "scheduling_cosphi_p": "Grid scheduling: cosφ-P curve", "scheduling_q_u": "Grid scheduling: Q-U curve",
    "scheduling_pf_u": "Grid scheduling: PF-U curve", "scheduling_dry_contact": "Grid scheduling: dry contact",
    "scheduling_q_p": "Grid scheduling: Q-P curve", "spot_check_ready": "Spot check ready",
    "spot_checking": "Spot checking", "inspecting": "Inspecting", "afci_self_check": "AFCI self-check",
    "iv_scanning": "I-V scanning", "dc_input_detection": "Checking the DC input",
    "off_grid_charging": "Off-grid: charging", "standby_no_irradiation": "Standby: no sunlight",
    "unknown": "Unknown",
}
STOPPED = {"shutdown_command", "shutdown_manual_startup"}

# Alarm bits (register, bit) -> id, from the most serious; the device shows the first that is set.
ALARMS = (
    ("alarm_1", 0, "high_string_voltage", "High string input voltage"),
    ("alarm_1", 1, "dc_arc_fault", "DC arc fault"),
    ("alarm_1", 2, "string_reverse", "String connected in reverse"),
    ("alarm_1", 6, "phase_to_pe_short", "Phase wire short-circuited to PE"),
    ("alarm_1", 7, "grid_loss", "Grid lost"),
    ("alarm_1", 8, "grid_undervoltage", "Grid undervoltage"),
    ("alarm_1", 9, "grid_overvoltage", "Grid overvoltage"),
    ("alarm_1", 10, "grid_voltage_imbalance", "Grid voltage imbalance"),
    ("alarm_1", 11, "grid_overfrequency", "Grid overfrequency"),
    ("alarm_1", 12, "grid_underfrequency", "Grid underfrequency"),
    ("alarm_1", 13, "grid_frequency_unstable", "Unstable grid frequency"),
    ("alarm_1", 14, "output_overcurrent", "Output overcurrent"),
    ("alarm_1", 15, "output_dc_component", "Output DC component too high"),
    ("alarm_2", 0, "residual_current", "Abnormal residual current"),
    ("alarm_2", 1, "grounding", "Abnormal grounding"),
    ("alarm_2", 2, "low_insulation", "Low insulation resistance"),
    ("alarm_2", 3, "overtemperature", "Overtemperature"),
    ("alarm_2", 4, "device_fault", "Device fault"),
    ("alarm_2", 5, "upgrade_failed", "Upgrade failed or version mismatch"),
    ("alarm_2", 6, "license_expired", "License expired"),
    ("alarm_2", 7, "monitoring_unit", "Faulty monitoring unit"),
    ("alarm_2", 8, "power_collector", "Faulty power collector"),
    ("alarm_2", 9, "battery_abnormal", "Battery abnormal"),
    ("alarm_2", 10, "active_islanding", "Active islanding"),
    ("alarm_2", 11, "passive_islanding", "Passive islanding"),
    ("alarm_2", 12, "transient_ac_overvoltage", "Transient AC overvoltage"),
    ("alarm_2", 13, "peripheral_short", "Peripheral port short circuit"),
    ("alarm_2", 14, "off_grid_overload", "Off-grid output overload"),
    ("alarm_2", 15, "pv_configuration", "Abnormal PV module configuration"),
    ("alarm_3", 0, "optimizer_fault", "Optimiser fault"),
    ("alarm_3", 1, "pid_abnormal", "Built-in PID abnormal"),
    ("alarm_3", 2, "string_voltage_to_ground", "High string voltage to ground"),
    ("alarm_3", 3, "external_fan", "External fan abnormal"),
    ("alarm_3", 4, "battery_reverse", "Battery connected in reverse"),
    ("alarm_3", 5, "on_off_grid_controller", "On-grid/off-grid controller abnormal"),
    ("alarm_3", 6, "pv_string_loss", "PV string lost"),
    ("alarm_3", 7, "internal_fan", "Internal fan abnormal"),
    ("alarm_3", 8, "dc_protection_unit", "DC protection unit abnormal"),
    ("alarm_3", 9, "el_unit", "EL unit abnormal"),
    ("alarm_3", 10, "active_adjustment", "Active power command abnormal"),
    ("alarm_3", 11, "reactive_adjustment", "Reactive power command abnormal"),
    ("alarm_3", 12, "ct_wiring", "CT wiring abnormal"),
    ("alarm_3", 13, "dc_arc_fault_manual", "DC arc fault (clear it by hand)"),
    ("alarm_3", 14, "dc_switch", "DC switch abnormal"),
    ("alarm_3", 15, "battery_low_capacity", "Battery's allowed discharge capacity low"),
    ("alarm_1", 3, "string_backfeed", "String current backfeed"),
    ("alarm_1", 4, "string_power", "Abnormal string power"),
    ("alarm_1", 5, "afci_self_check", "AFCI self-check failed"),
)
ALARM_TITLES = {"no_alarm": "No alarm", **{alarm: title for _, _, alarm, title in ALARMS}}


def alarm_of(values: dict) -> tuple[str, int]:
    """(the first alarm set, how many are set)."""
    found = [alarm for register, bit, alarm, _ in ALARMS if (values.get(register) or 0) >> bit & 1]
    return (found[0] if found else "no_alarm"), len(found)


GRID_STATES = {0: "on_grid", 1: "off_grid"}
GRID_STATE_TITLES = {"on_grid": "On the grid", "off_grid": "Off-grid"}
METER_STATUS = {0: "offline", 1: "normal"}
METER_STATUS_TITLES = {"offline": "Offline", "normal": "Normal"}
METER_TYPES = {0: "single_phase", 1: "three_phase"}
METER_TYPE_TITLES = {"single_phase": "Single-phase", "three_phase": "Three-phase"}
STORAGE_STATUS = {0: "offline", 1: "standby", 2: "running", 3: "fault", 4: "sleep"}
STORAGE_STATUS_TITLES = {"offline": "Offline", "standby": "Standby", "running": "Running", "fault": "Fault",
                         "sleep": "Sleeping"}
UNIT_WORKING = {0: "none", 1: "forced_charge_discharge", 2: "time_of_use", 3: "fixed_charge_discharge",
                4: "maximise_self_consumption", 5: "fully_fed_to_grid", 6: "time_of_use_luna2000",
                7: "remote_scheduling", 8: "remote_self_consumption", 9: "remote_fully_fed", 10: "remote_tou"}
UNIT_WORKING_TITLES = {"none": "None", "forced_charge_discharge": "Forced charge / discharge",
                       "time_of_use": "Time of use", "fixed_charge_discharge": "Fixed charge / discharge",
                       "maximise_self_consumption": "Maximise self-consumption", "fully_fed_to_grid": "Fully fed to grid",
                       "time_of_use_luna2000": "Time of use (LUNA2000)", "remote_scheduling": "Remote scheduling",
                       "remote_self_consumption": "Remote: maximise self-consumption",
                       "remote_fully_fed": "Remote: fully fed to grid", "remote_tou": "Remote: time of use"}
BATTERY_PRODUCTS = {0: "none", 1: "lg_resu", 2: "luna2000"}
BATTERY_PRODUCT_TITLES = {"none": "None", "lg_resu": "LG RESU", "luna2000": "Huawei LUNA2000"}
WORKING_MODES = {0: "adaptive", 1: "fixed_charge_discharge", 2: "maximise_self_consumption", 3: "time_of_use_lg",
                 4: "fully_fed_to_grid", 5: "time_of_use_luna2000", 6: "third_party"}
WORKING_MODE_TITLES = {"adaptive": "Adaptive", "fixed_charge_discharge": "Fixed charge / discharge periods",
                       "maximise_self_consumption": "Maximise self-consumption", "time_of_use_lg": "Time of use (LG)",
                       "fully_fed_to_grid": "Fully fed to grid", "time_of_use_luna2000": "Time of use",
                       "third_party": "Third-party control"}
# What a LUNA2000 offers in the app (and Home Assistant).
WORKING_MODE_CHOICES = ("maximise_self_consumption", "fully_fed_to_grid", "time_of_use_luna2000",
                        "fixed_charge_discharge")
CONTROL_MODES = {0: "unlimited", 1: "di_scheduling", 5: "zero_export", 6: "limited_watt", 7: "limited_percent"}
CONTROL_MODE_TITLES = {"unlimited": "Unlimited", "di_scheduling": "DI active scheduling",
                       "zero_export": "Zero export", "limited_watt": "Limited (W)", "limited_percent": "Limited (%)"}
LIMITATION_MODES = {0: "total", 1: "per_phase"}
LIMITATION_MODE_TITLES = {"total": "Total power", "per_phase": "Each phase"}
EXCESS_PV = {0: "fed_to_grid", 1: "charge"}
EXCESS_PV_TITLES = {"fed_to_grid": "Fed to the grid", "charge": "Charge the battery"}
CAPACITY_MODES = {0: "disabled", 1: "active_capacity_control", 2: "apparent_power_limit"}
CAPACITY_MODE_TITLES = {"disabled": "Off", "active_capacity_control": "Active power limit",
                        "apparent_power_limit": "Apparent power limit"}
BACKUP_VOLTAGES = {0: "101v", 1: "202v"}
BACKUP_VOLTAGE_TITLES = {"101v": "101 V", "202v": "202 V"}
CALIBRATION = {0: "idle", 1: "required", 2: "in_progress", 3: "completed"}
CALIBRATION_TITLES = {"idle": "Idle", "required": "Required", "in_progress": "In progress", "completed": "Completed"}
FORCED_STATES = {0: "stopped", 1: "charging", 2: "discharging"}
FORCED_STATE_TITLES = {"stopped": "Off", "charging": "Charging", "discharging": "Discharging"}

ENUMS = {
    "device_status": DEVICE_STATUS, "meter_status": METER_STATUS, "meter_type": METER_TYPES,
    "battery_status": STORAGE_STATUS, "unit_status": STORAGE_STATUS, "unit_working_mode": UNIT_WORKING,
    "battery_product": BATTERY_PRODUCTS, "working_mode": WORKING_MODES, "active_power_control_mode": CONTROL_MODES,
    "active_power_limitation_mode": LIMITATION_MODES, "excess_pv_use": EXCESS_PV,
    "capacity_control_mode": CAPACITY_MODES, "backup_voltage": BACKUP_VOLTAGES, "forced_state": FORCED_STATES,
    "unit2_status": STORAGE_STATUS, "soh_calibration": CALIBRATION,
    **{"u%dp%d_soh_calibration" % (unit, pack): CALIBRATION for unit in (1, 2) for pack in (1, 2, 3)},
}


def code_of(enum: dict, value: str) -> int:
    for code, name in enum.items():
        if name == value:
            return code
    raise KeyError(value)


# ---- periods (the battery's schedules) ----------------------------------------------------------------------------
# As Home Assistant's services take them, one per line:
#   time of use        "00:00-06:00/1234567/+"   (days 1 = Monday … 7 = Sunday; + charge, - discharge)
#   fixed periods      "01:00-05:00/3000W"       (+ charge, - discharge power is written as signed)
#   peak shaving       "17:00-21:00/12345/5000W" (the grid's peak power on those days)

DAY_BITS = {str(day): day % 7 for day in range(1, 8)}   # bit 0 = Sunday


def _minutes(text: str) -> int:
    hours, minutes = text.split(":")
    value = int(hours) * 60 + int(minutes)
    if not (0 <= int(minutes) < 60 and 0 <= value <= 1440):
        raise ValueError("a time is HH:MM, 00:00-24:00")
    return value


def _clock(minutes: int) -> str:
    return "%02d:%02d" % divmod(minutes, 60)


def _days_mask(days: str) -> int:
    if not days or any(day not in DAY_BITS for day in days):
        raise ValueError("days are digits 1 (Monday) to 7 (Sunday)")
    mask = 0
    for day in days:
        mask |= 1 << DAY_BITS[day]
    return mask


def _days_text(mask: int) -> str:
    return "".join(str(day) for day in range(1, 8) if mask >> (day % 7) & 1)


def _lines(text: str) -> list[str]:
    return [line.strip() for line in str(text).replace(";", "\n").splitlines() if line.strip()]


def _span(text: str) -> tuple[int, int]:
    start, _, end = text.partition("-")
    start, end = _minutes(start), _minutes(end)
    if start >= end:
        raise ValueError("a period ends after it starts")
    return start, end


def _packed(fmt: str, values: list, size: int) -> list[int]:
    data = struct.pack(fmt, *values)
    data = data.ljust(2 * size, b"\0")
    return list(struct.unpack(">%dH" % size, data))


def _unpacked(fmt: str, words: list[int]):
    data = b"".join(struct.pack(">H", word) for word in words)
    return struct.unpack_from(fmt, data)


def parse_tou(text: str) -> list[tuple[int, int, int, int]]:
    """Time-of-use lines -> [(start, end, 0 charge / 1 discharge, days mask)]. ValueError: wrong."""
    periods = []
    for line in _lines(text):
        try:
            span_text, days, flag = line.split("/")
        except ValueError:
            raise ValueError("a line is HH:MM-HH:MM/days/+ or -") from None
        if flag not in "+-" or len(flag) != 1:
            raise ValueError("+ charges, - discharges")
        start, end = _span(span_text)
        periods.append((start, end, 0 if flag == "+" else 1, _days_mask(days)))
    if len(periods) > TOU_PERIODS:
        raise ValueError("at most %d periods" % TOU_PERIODS)
    for day in range(7):  # no two periods of one day overlap
        spans = sorted((start, end) for start, end, _, mask in periods if mask >> day & 1)
        if any(spans[n][0] < spans[n - 1][1] for n in range(1, len(spans))):
            raise ValueError("two periods overlap on the same day")
    return periods


def tou_words(periods) -> list[int]:
    values = [len(periods)]
    for period in periods:
        values += list(period)
    values += [0, 0, 0, 0] * (TOU_PERIODS - len(periods))
    return _packed(">H" + "HHBB" * TOU_PERIODS, values, TOU_SIZE)


def tou_text(words: list[int]) -> str:
    values = _unpacked(">H" + "HHBB" * TOU_PERIODS, words)
    count = min(values[0], TOU_PERIODS)
    lines = []
    for n in range(count):
        start, end, flag, mask = values[1 + 4 * n:5 + 4 * n]
        lines.append("%s-%s/%s/%s" % (_clock(start), _clock(end), _days_text(mask), "-" if flag else "+"))
    return "; ".join(lines)


def parse_fixed(text: str) -> list[tuple[int, int, int]]:
    periods = []
    for line in _lines(text):
        try:
            span_text, power = line.split("/")
            power = int(power.rstrip("Ww"))
        except ValueError:
            raise ValueError("a line is HH:MM-HH:MM/<power>W") from None
        start, end = _span(span_text)
        periods.append((start, end, power))
    if len(periods) > FIXED_PERIODS:
        raise ValueError("at most %d periods" % FIXED_PERIODS)
    return periods


def fixed_words(periods) -> list[int]:
    values = [len(periods)]
    for start, end, power in periods:
        values += [start, end, power & 0xFFFFFFFF]
    values += [0, 0, 0] * (FIXED_PERIODS - len(periods))
    return _packed(">H" + "HHI" * FIXED_PERIODS, values, FIXED_SIZE)


def fixed_text(words: list[int]) -> str:
    values = _unpacked(">H" + "HHi" * FIXED_PERIODS, words)
    count = min(values[0], FIXED_PERIODS)
    return "; ".join("%s-%s/%dW" % (_clock(values[1 + 3 * n]), _clock(values[2 + 3 * n]), values[3 + 3 * n])
                     for n in range(count))


def parse_peak(text: str) -> list[tuple[int, int, int, int]]:
    periods = []
    for line in _lines(text):
        try:
            span_text, days, power = line.split("/")
            power = int(power.rstrip("Ww"))
        except ValueError:
            raise ValueError("a line is HH:MM-HH:MM/days/<power>W") from None
        if power < 0:
            raise ValueError("the peak power is positive")
        start, end = _span(span_text)
        periods.append((start, end, power, _days_mask(days)))
    if len(periods) > PEAK_PERIODS:
        raise ValueError("at most %d periods" % PEAK_PERIODS)
    return periods


def peak_words(periods) -> list[int]:
    values = [len(periods)]
    for period in periods:
        values += list(period)
    values += [0, 0, 0, 0] * (PEAK_PERIODS - len(periods))
    return _packed(">H" + "HHIB" * PEAK_PERIODS, values, PEAK_SIZE)


def peak_text(words: list[int]) -> str:
    values = _unpacked(">H" + "HHIB" * PEAK_PERIODS, words)
    count = min(values[0], PEAK_PERIODS)
    lines = []
    for n in range(count):
        start, end, power, mask = values[1 + 4 * n:5 + 4 * n]
        if start != end and mask:
            lines.append("%s-%s/%s/%dW" % (_clock(start), _clock(end), _days_text(mask), power))
    return "; ".join(lines)


# LG RESU's time-of-use prices (an LG RESU battery on the inverter): "HH:MM-HH:MM/<price>", up to ten, the price in
# the currency's units with three decimals (kept in thousandths).

def parse_lg_tou(text: str) -> list[tuple[int, int, int]]:
    periods = []
    for line in _lines(text):
        try:
            span_text, price = line.split("/")
            price = int(round(float(price.replace(",", ".")) * 1000))
        except ValueError:
            raise ValueError("a line is HH:MM-HH:MM/<price>") from None
        if not 0 <= price < 2 ** 31:
            raise ValueError("the price is positive")
        start, end = _span(span_text)
        periods.append((start, end, price))
    if len(periods) > LG_TOU_PERIODS:
        raise ValueError("at most %d periods" % LG_TOU_PERIODS)
    spans = sorted((start, end) for start, end, _ in periods)
    if any(spans[n][0] < spans[n - 1][1] for n in range(1, len(spans))):
        raise ValueError("two periods overlap")
    return periods


def lg_tou_words(periods) -> list[int]:
    values = [len(periods)]
    for period in periods:
        values += list(period)
    values += [0, 0, 0] * (LG_TOU_PERIODS - len(periods))
    return _packed(">H" + "HHI" * LG_TOU_PERIODS, values, LG_TOU_SIZE)


def lg_tou_text(words: list[int]) -> str:
    values = _unpacked(">H" + "HHI" * LG_TOU_PERIODS, words)
    count = min(values[0], LG_TOU_PERIODS)
    return "; ".join("%s-%s/%s" % (_clock(values[1 + 3 * n]), _clock(values[2 + 3 * n]),
                                   ("%.3f" % (values[3 + 3 * n] / 1000)).rstrip("0").rstrip("."))
                     for n in range(count))


# ---- files: the optimizers' own data ------------------------------------------------------------------------------
# Huawei's function 0x41 also uploads "files" from the inverter: sub-function 0x05 starts one (the file type and an
# optional query; the answer tells its length and the frame length), 0x06 asks for one frame by its number (from 0)
# until the whole length is there, 0x0C completes it and gives the file's CRC (Modbus CRC-16 of the data). File 0x45
# is the optimizers' system information (address, online, string, position, serial, software, alias, model), 0x44
# their real-time data (5-minute units, newest first). A direct link needs the installer's login first.

FILE = 0x41
FILE_START, FILE_FRAME, FILE_COMPLETE = 0x05, 0x06, 0x0C
OPTIMIZER_DATA_FILE, OPTIMIZER_INFO_FILE = 0x44, 0x45
OPTIMIZER_QUERY_SECONDS = 600     # the real-time file asked for the last ten minutes (what the FusionSolar app does)


def file_start_pdu(file_type: int, query: bytes = b"") -> bytes:
    return struct.pack(">BBBB", FILE, FILE_START, 1 + len(query), file_type) + query


def file_frame_pdu(file_type: int, frame: int) -> bytes:
    return struct.pack(">BBBBH", FILE, FILE_FRAME, 3, file_type, frame)


def file_complete_pdu(file_type: int) -> bytes:
    return struct.pack(">BBBB", FILE, FILE_COMPLETE, 1, file_type)


def _file_answer(pdu: bytes, sub: int, file_type: int, header: str) -> tuple:
    if len(pdu) >= 2 and pdu[0] & 0x80:
        raise ModbusError(pdu[1])
    if len(pdu) < struct.calcsize(header) or pdu[0] != FILE or pdu[1] != sub:
        raise ValueError("not a file answer (0x%02x)" % sub)
    values = struct.unpack_from(header, pdu)
    if values[2] != len(pdu) - 3 or values[3] != file_type:
        raise ValueError("a file answer of a wrong length or file")
    return values


def file_started(pdu: bytes, file_type: int) -> tuple[int, int]:
    """The start's answer -> (file length, frame length)."""
    _, _, _, _, length, frame = _file_answer(pdu, FILE_START, file_type, ">BBBBLB")
    if length and not frame:
        raise ValueError("a file without a frame length")
    return length, frame


def file_frame(pdu: bytes, file_type: int, frame: int) -> bytes:
    values = _file_answer(pdu, FILE_FRAME, file_type, ">BBBBH")
    if values[4] != frame:
        raise ValueError("frame %d instead of %d" % (values[4], frame))
    return bytes(pdu[6:])


def file_crc(pdu: bytes, file_type: int) -> int:
    return _file_answer(pdu, FILE_COMPLETE, file_type, ">BBBBH")[4]


def file_start_reply(file_type: int, length: int, frame: int, query: bytes = b"") -> bytes:
    """The inverter's answers (the mock's)."""
    return struct.pack(">BBBBLB", FILE, FILE_START, 6 + len(query), file_type, length, frame) + query


def file_frame_reply(file_type: int, frame: int, data: bytes) -> bytes:
    return struct.pack(">BBBBH", FILE, FILE_FRAME, 3 + len(data), file_type, frame) + data


def file_complete_reply(file_type: int, crc: int) -> bytes:
    return struct.pack(">BBBBH", FILE, FILE_COMPLETE, 3, file_type, crc)


def optimizer_query(start: int, end: int) -> bytes:
    return struct.pack(">BBIII", 0x10, 12, start, end, 0)


def parse_optimizer_query(query: bytes) -> tuple[int, int]:
    tag, size, start, end, _ = struct.unpack(">BBIII", query)
    if tag != 0x10 or size != 12:
        raise ValueError("not a time span query")
    return start, end


ONLINE_STATES = {0: "offline", 1: "online", 2: "disconnected"}
RUNNING_STATES = {0: "offline", 1: "standby", 3: "faulty", 4: "running", 12: "power_off"}
OPTIMIZER_ALARMS = (  # (bit, id, English title); the inverter repeats some in its upper bits
    (0, "input_overvoltage", "Input overvoltage"), (1, "input_undervoltage", "Input undervoltage"),
    (3, "output_overvoltage", "Output overvoltage"), (4, "overtemperature", "Overtemperature"),
    (5, "output_short_circuit", "Output short circuit"), (6, "eeprom_fault", "EEPROM fault"),
    (7, "internal_hardware_fault", "Internal hardware fault"),
    (8, "abnormal_voltage_to_ground", "Abnormal voltage to ground"),
    (9, "heartbeat_timeout", "Powered off: heartbeat timeout"), (10, "fast_shutdown", "Fast shutdown"),
    (11, "escape_request", "Escape request"), (12, "version_mismatch", "Version mismatch"),
    (15, "input_overvoltage", "Input overvoltage"), (16, "overtemperature", "Overtemperature"),
    (17, "output_short_circuit", "Output short circuit"), (18, "internal_hardware_fault", "Internal hardware fault"),
    (19, "version_mismatch", "Version mismatch"), (20, "backfeed", "Backfeed"),
    (21, "abnormal_output_voltage", "Abnormal output voltage"), (22, "upgrade_failure", "Upgrade failure"),
)
OPTIMIZER_VALUES = ("output_power", "voltage_to_ground", "output_voltage", "output_current", "input_voltage",
                    "input_current", "temperature", "running", "energy", "alarms")
OPTIMIZER_ALARM_TITLES = {"no_alarm": "No alarm", **{alarm: title for _, alarm, title in OPTIMIZER_ALARMS}}
_INFO_HEAD = ">4sHH?3xH"
_INFO_ENTRY = {b"V100": ">HHxbH20s30s", b"V101": ">HHxbH20s30s20s", b"V102": ">HHxbH20s30s20s30s",
               b"V103": ">HHxbH20s30s20s30sHHHH"}
_DATA_HEAD, _DATA_UNIT, _DATA_ENTRY = "<4s8x", "<i4xhh", "<3hI6hI"


def _text(raw: bytes) -> str:
    return raw.split(b"\0")[0].decode("utf-8", "replace").strip()


def parse_optimizer_info(data: bytes) -> dict[int, dict]:
    """File 0x45 -> {address: {"online", "string", "position", "serial", "software", "alias", "model"}}."""
    try:
        version, _, _, _, count = struct.unpack_from(_INFO_HEAD, data)
        entry = _INFO_ENTRY.get(version)
        if entry is None:
            raise ValueError("an optimizer information file of version %r" % version)
        found, offset = {}, struct.calcsize(_INFO_HEAD)
        for _ in range(count):
            values = struct.unpack_from(entry, data, offset)
            offset += struct.calcsize(entry)
            address, online, string, position, serial, software = values[:6]
            found[address] = {"online": ONLINE_STATES.get(online, "unknown"), "string": string,
                              "position": None if position == 0xFFFF else position, "serial": _text(serial),
                              "software": _text(software), "alias": _text(values[6]) if len(values) > 6 else "",
                              "model": _text(values[7]) if len(values) > 7 else ""}
        return found
    except struct.error:
        raise ValueError("a broken optimizer information file") from None


def optimizer_info_file(optimizers: dict[int, dict]) -> bytes:
    """The mock's file 0x45 (version V102)."""
    entry = _INFO_ENTRY[b"V102"]
    online = {name: code for code, name in ONLINE_STATES.items()}
    body = b"".join(struct.pack(entry, address, online[item["online"]], item["string"],
                                0xFFFF if item["position"] is None else item["position"], item["serial"].encode(),
                                item["software"].encode(), item["alias"].encode(), item["model"].encode())
                    for address, item in sorted(optimizers.items()))
    return struct.pack(_INFO_HEAD, b"V102", 0, len(body), False, len(optimizers)) + body


def parse_optimizer_data(data: bytes) -> dict[int, dict]:
    """File 0x44 -> the newest unit's {address: values}; an empty file -> {}."""
    if len(data) < struct.calcsize(_DATA_HEAD):
        return {}
    try:
        offset = struct.calcsize(_DATA_HEAD)
        units = []
        while offset < len(data):
            when, _, count = struct.unpack_from(_DATA_UNIT, data, offset)
            offset += struct.calcsize(_DATA_UNIT)
            unit = {}
            for _ in range(count):
                (address, power, to_ground, alarm, out_voltage, out_current, in_voltage, in_current, temperature,
                 running, energy) = struct.unpack_from(_DATA_ENTRY, data, offset)
                offset += struct.calcsize(_DATA_ENTRY)
                alarms = []
                for bit, name, _ in OPTIMIZER_ALARMS:
                    if alarm >> bit & 1 and name not in alarms:
                        alarms.append(name)
                unit[address] = {"output_power": power / 10, "voltage_to_ground": to_ground / 10,
                                 "output_voltage": out_voltage / 10, "output_current": out_current / 100,
                                 "input_voltage": in_voltage / 10, "input_current": in_current / 100,
                                 "temperature": temperature / 10, "running": RUNNING_STATES.get(running, "unknown"),
                                 "energy": energy / 1000, "alarms": alarms}
            units.append((when, unit))
    except struct.error:
        raise ValueError("a broken optimizer data file") from None
    return max(units, key=lambda found: found[0])[1] if units else {}


def optimizer_data_file(when: int, optimizers: dict[int, dict]) -> bytes:
    """The mock's file 0x44: one unit."""
    running = {name: code for code, name in RUNNING_STATES.items()}
    bits = {name: bit for bit, name, _ in reversed(OPTIMIZER_ALARMS)}
    body = b"".join(struct.pack(_DATA_ENTRY, address, round(item["output_power"] * 10),
                                round(item["voltage_to_ground"] * 10),
                                sum(1 << bits[name] for name in item["alarms"]), round(item["output_voltage"] * 10),
                                round(item["output_current"] * 100), round(item["input_voltage"] * 10),
                                round(item["input_current"] * 100), round(item["temperature"] * 10),
                                running[item["running"]], round(item["energy"] * 1000))
                    for address, item in sorted(optimizers.items()))
    return struct.pack(_DATA_HEAD, b"V100") + struct.pack(_DATA_UNIT, when, len(body), len(optimizers)) + body
