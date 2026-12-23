"""GoodWe inverters: the local protocol (encoding and decoding only; no sockets here).

A GoodWe inverter (or its Wi-Fi/LAN dongle) answers on UDP port 8899, a newer LAN dongle also on Modbus TCP port 502.
Three families speak differently:

- **ET** (ET, EH, BT, BH hybrids, with a battery) and **DT** (DT, MS, D-NS, XS grid inverters): Modbus RTU frames
  over UDP (address 0xF7 for ET, 0x7F for DT; CRC-16/Modbus). The answer starts with AA 55, then the address,
  the function, the length, the data and the CRC of everything after AA 55. Over TCP: plain Modbus TCP.
- **ES** (ES, EM, BP, older hybrids): the "AA55" protocol: AA 55 C0 7F, control code, function code, length,
  payload, a 16-bit plain sum. Its runtime data and settings are fixed byte blocks.

Every value is described in one table per family (REGISTERS_ET, …): (reading id, register or byte offset, kind,
English label). `decode(table, block, start)` turns a block into readings; `encode(table, values, start, size)`
makes such a block back (the mock's).
"""

import struct
from datetime import datetime

UDP_PORT = 8899
TCP_PORT = 502
DISCOVERY_PORT = 48899
DISCOVERY_MESSAGE = b"WIFIKIT-214028-READ"
ADDRESS_ET = 0xF7
ADDRESS_DT = 0x7F

# ---- Modbus RTU over UDP, Modbus TCP --------------------------------------------------------------------------


def crc16(data: bytes) -> int:
    """CRC-16/Modbus."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def rtu_read(address: int, register: int, count: int) -> bytes:
    body = struct.pack(">BBHH", address, 3, register, count)
    return body + struct.pack("<H", crc16(body))


def rtu_write(address: int, register: int, values: list[int]) -> bytes:
    """One register: function 6; several: function 16."""
    if len(values) == 1:
        body = struct.pack(">BBHH", address, 6, register, values[0] & 0xFFFF)
    else:
        body = struct.pack(">BBHHB", address, 16, register, len(values), 2 * len(values)) + \
            b"".join(struct.pack(">H", value & 0xFFFF) for value in values)
    return body + struct.pack("<H", crc16(body))


class Refused(Exception):
    """The inverter answered with a Modbus exception (2: it does not have that register)."""

    def __init__(self, code: int):
        super().__init__("Modbus exception %d" % code)
        self.code = code


def rtu_answer(frame: bytes, request: bytes) -> list[int] | None:
    """An AA55-wrapped RTU answer to `request` -> its registers (a read) or None (a write). ValueError: broken or
    an answer to another request; Refused: an exception answer."""
    if len(frame) < 7 or frame[:2] != b"\xaa\x55":
        raise ValueError("not a GoodWe answer")
    function = request[1]
    if frame[3] == function | 0x80:
        if len(frame) < 7 or crc16(frame[2:5]) != struct.unpack("<H", frame[5:7])[0]:
            raise ValueError("bad CRC")
        raise Refused(frame[4])
    if frame[3] != function:
        raise ValueError("an answer to another function")
    if function == 3:
        size = frame[4]
        end = 5 + size
        if len(frame) < end + 2 or size != 2 * struct.unpack(">H", request[4:6])[0]:
            raise ValueError("a short or wrong-sized answer")
        if crc16(frame[2:end]) != struct.unpack("<H", frame[end:end + 2])[0]:
            raise ValueError("bad CRC")
        return list(struct.unpack(">%dH" % (size // 2), frame[5:end]))
    if len(frame) < 10 or crc16(frame[2:8]) != struct.unpack("<H", frame[8:10])[0]:
        raise ValueError("bad CRC")
    if frame[4:6] != request[2:4]:
        raise ValueError("an answer to another register")
    return None


def rtu_reply(request: bytes, table: dict[int, int], writable=lambda register: True) -> bytes:
    """The inverter's answer to an RTU request from its register table (the mock's)."""
    if len(request) < 8 or crc16(request[:-2]) != struct.unpack("<H", request[-2:])[0]:
        raise ValueError("bad request CRC")
    address, function, register = request[0], request[1], struct.unpack(">H", request[2:4])[0]

    def wrap(body: bytes) -> bytes:
        return b"\xaa\x55" + body + struct.pack("<H", crc16(body))

    if function == 3:
        count = struct.unpack(">H", request[4:6])[0]
        if any(register + n not in table for n in range(count)):
            return wrap(bytes([address, 0x83, 2]))
        data = b"".join(struct.pack(">H", table[register + n]) for n in range(count))
        return wrap(bytes([address, 3, len(data)]) + data)
    if function in (6, 16):
        if function == 6:
            values = [struct.unpack(">H", request[4:6])[0]]
        else:
            values = list(struct.unpack(">%dH" % (request[6] // 2), request[7:7 + request[6]]))
        if any(register + n not in table or not writable(register + n) for n in range(len(values))):
            return wrap(bytes([address, function | 0x80, 2]))
        for n, value in enumerate(values):
            table[register + n] = value
        return wrap(bytes([address, function]) + request[2:6])
    return wrap(bytes([address, function | 0x80, 1]))


def tcp_frame(transaction: int, rtu: bytes) -> bytes:
    """An RTU request as Modbus TCP (MBAP header, no CRC)."""
    pdu = rtu[:-2]
    return struct.pack(">HHH", transaction & 0xFFFF, 0, len(pdu)) + pdu


def tcp_to_rtu(frame: bytes) -> tuple[int, bytes]:
    """A Modbus TCP frame -> (transaction, the same as an AA55-wrapped RTU answer), so one parser reads both."""
    if len(frame) < 8:
        raise ValueError("a short Modbus TCP frame")
    transaction, protocol_id, _ = struct.unpack(">HHH", frame[:6])
    if protocol_id != 0:
        raise ValueError("not Modbus TCP")
    body = frame[6:]
    return transaction, b"\xaa\x55" + body + struct.pack("<H", crc16(body))


def rtu_to_tcp(transaction: int, answer: bytes) -> bytes:
    """An AA55-wrapped RTU answer as a Modbus TCP frame (the mock's TCP side)."""
    body = answer[2:-2]
    return struct.pack(">HHH", transaction & 0xFFFF, 0, len(body)) + body


# ---- the ES family's AA55 protocol --------------------------------------------------------------------------

AA55_DEVICE_INFO = ("0102", "0182")
AA55_RUNTIME = ("0106", "0186")
AA55_SETTINGS = ("0109", "0189")


def aa55(code: str, payload: bytes = b"") -> bytes:
    """A request: AA 55 C0 7F, the control and function code ("0106"), the length, the payload, a plain sum."""
    body = bytes.fromhex("AA55C07F" + code) + bytes([len(payload)]) + payload
    return body + struct.pack(">H", sum(body) & 0xFFFF)


def aa55_answer(frame: bytes, expected: str) -> bytes:
    """An answer (AA 55 7F C0, its code, length, payload, sum) -> its payload. ValueError when broken."""
    if len(frame) < 9 or frame[:4] != b"\xaa\x55\x7f\xc0":
        raise ValueError("not an AA55 answer")
    size = frame[6]
    if len(frame) != size + 9:
        raise ValueError("wrong AA55 length")
    if frame[4:6].hex().upper() != expected.upper():
        raise ValueError("an answer to another request")
    if sum(frame[:-2]) & 0xFFFF != struct.unpack(">H", frame[-2:])[0]:
        raise ValueError("bad AA55 checksum")
    return frame[7:-2]


def aa55_reply(code: str, payload: bytes) -> bytes:
    """An answer frame (the mock's)."""
    body = b"\xaa\x55\x7f\xc0" + bytes.fromhex(code) + bytes([len(payload)]) + payload
    return body + struct.pack(">H", sum(body) & 0xFFFF)


def aa55_request(frame: bytes) -> tuple[str, bytes]:
    """A request -> (its code, its payload) (the mock's). ValueError when broken."""
    if len(frame) < 9 or frame[:4] != b"\xaa\x55\xc0\x7f" or sum(frame[:-2]) & 0xFFFF != struct.unpack(">H", frame[-2:])[0]:
        raise ValueError("not an AA55 request")
    return frame[4:6].hex().upper(), frame[7:7 + frame[6]]


# ES commands (code, payload, the answer's code)
ES_EXPORT_LIMIT = "0335"      # payload: 2 bytes W; answer 03B5
ES_OFFGRID_WORK_MODE = "0336"  # 1 byte; answer 03B6
ES_RELAY_CONTROL = "0327"     # 2 bytes; answer 03B7
ES_STORE_ENERGY_MODE = "0326"  # 1 byte; answer 03B6
ES_WORK_MODE = "0359"         # 1 byte; answer 03D9
ES_WRITE_REGISTER = "0239"    # register (2), count (1), value(s); answer 02B9
ES_DOD_REGISTER = 0x560
ES_CLEAR_BATTERY_MODE = 0x0700
ES_ECO_V1 = 1793                 # 4 registers per group; groups 2-4 at 1797, 1801, 1805
ES_ECO_SWITCHES = (1800, 1804, 1808)
ES_WORK_MODES = {"general": 0, "off_grid": 1, "backup": 2, "eco": 3}


def es_read(register: int, count: int) -> bytes:
    """Registers over AA55 (answer "019A": the registers' bytes)."""
    return aa55("011A", struct.pack(">HB", register, count))


def es_write(register: int, values: list[int]) -> bytes:
    """One register (count 1) or several (count: their bytes), as the ES firmware expects (answer "02B9")."""
    data = b"".join(struct.pack(">H", value & 0xFFFF) for value in values)
    return aa55(ES_WRITE_REGISTER, struct.pack(">HB", register, 1 if len(values) == 1 else len(data)) + data)


def es_written(payload: bytes) -> tuple[int, list[int]]:
    """A write request's payload -> (register, values) (the mock's)."""
    register, count = struct.unpack(">HB", payload[:3])
    data = payload[3:]
    return register, list(struct.unpack(">%dH" % (len(data) // 2), data))

# ---- the value tables ---------------------------------------------------------------------------------------------

# kind -> (registers (ES: bytes), how it reads)
KINDS = {
    "u16": 1, "s16": 1, "u32": 2, "s32": 2, "u64": 4, "v": 1, "a": 1, "as": 1, "hz": 1, "t": 1, "e": 1, "e4": 2,
    "e4w": 2, "e8": 4, "pf": 1, "f1000": 2, "hi": 1, "lo": 1, "b": 1, "time": 3,
}


def _raw(words: list[int], kind: str):
    if kind in ("u16", "v", "a", "e"):
        return words[0]
    if kind in ("s16", "as", "hz", "t", "pf"):
        return words[0] - 0x10000 if words[0] & 0x8000 else words[0]
    if kind in ("u32", "e4", "e4w"):
        return words[0] << 16 | words[1]
    if kind in ("s32", "f1000"):
        value = words[0] << 16 | words[1]
        return value - (1 << 32) if value & 0x80000000 else value
    if kind in ("u64", "e8"):
        return words[0] << 48 | words[1] << 32 | words[2] << 16 | words[3]
    if kind == "hi":
        return words[0] >> 8
    if kind == "lo":
        return words[0] & 0xFF
    raise KeyError(kind)


def _value(raw: int, kind: str):
    if kind in ("v", "a"):
        return None if raw == 0xFFFF else round(raw / 10, 1)
    if kind == "as":
        return round(raw / 10, 1)
    if kind == "hz":
        return round(raw / 100, 2)
    if kind == "t":
        return None if raw in (-1, 32767) else round(raw / 10, 1)
    if kind in ("e", "e4"):
        return round(raw / 10, 1)
    if kind in ("e4w", "f1000"):
        return round(raw / 1000, 3)
    if kind == "e8":
        return round(raw / 100, 2)
    if kind == "pf":
        return round(raw / 1000, 3)
    return raw


def _scaled(value, kind: str) -> int:
    """A reading back to its raw number (the mock's)."""
    factor = {"v": 10, "a": 10, "as": 10, "hz": 100, "t": 10, "e": 10, "e4": 10, "e4w": 1000, "f1000": 1000,
              "e8": 100, "pf": 1000}.get(kind, 1)
    return int(round(float(value) * factor))


def _words(raw: int, kind: str) -> list[int]:
    size = KINDS[kind]
    raw &= (1 << (16 * size)) - 1
    return [raw >> (16 * (size - 1 - n)) & 0xFFFF for n in range(size)]


def decode(table, words: list[int], start: int) -> dict:
    """A block of registers from `start` -> {reading: value} for the table's entries inside it."""
    found = {}
    for reading, register, kind, _label in table:
        offset = register - start
        size = KINDS[kind] if kind != "time" else 3
        if offset < 0 or offset + size > len(words):
            continue
        if kind == "time":
            found[reading] = decode_time(words[offset:offset + 3])
            continue
        value = _value(_raw(words[offset:offset + size], kind), kind)
        if value is not None:
            found[reading] = value
    return found


def encode(table, values: dict, start: int, size: int, fill: int = 0) -> list[int]:
    """{reading: value} -> a block of `size` registers from `start` (the mock's); "hi"/"lo" share a register."""
    words = [fill] * size
    for reading, register, kind, _label in table:
        offset = register - start
        if reading not in values or offset < 0 or offset >= size:
            continue
        if kind == "time":
            words[offset:offset + 3] = encode_time(values[reading])
        elif kind in ("hi", "lo"):
            word = words[offset]
            byte = int(values[reading]) & 0xFF
            words[offset] = (byte << 8 | word & 0xFF) if kind == "hi" else (word & 0xFF00 | byte)
        else:
            words[offset:offset + KINDS[kind]] = _words(_scaled(values[reading], kind), kind)
    return words


def decode_bytes(table, data: bytes) -> dict:
    """The ES family: a byte block -> readings (offsets are bytes; "b" is one byte)."""
    found = {}
    for reading, offset, kind, _label in table:
        if kind == "b":
            if offset < len(data):
                found[reading] = data[offset]
            continue
        size = 2 * KINDS[kind]
        if offset + size > len(data):
            continue
        words = list(struct.unpack(">%dH" % KINDS[kind], data[offset:offset + size]))
        value = _value(_raw(words, kind), kind)
        if value is not None:
            found[reading] = value
    return found


def encode_bytes(table, values: dict, size: int) -> bytes:
    data = bytearray(size)
    for reading, offset, kind, _label in table:
        if reading not in values:
            continue
        if kind == "b":
            data[offset] = int(values[reading]) & 0xFF
            continue
        raw = b"".join(struct.pack(">H", word) for word in _words(_scaled(values[reading], kind), kind))
        data[offset:offset + len(raw)] = raw
    return bytes(data)


def decode_time(words: list[int]) -> str | None:
    """Three registers: year-2000 and month, day and hour, minute and second -> "YYYY-MM-DD HH:MM:SS"."""
    raw = b"".join(struct.pack(">H", word) for word in words)
    try:
        return datetime(2000 + raw[0], raw[1], raw[2], raw[3], raw[4], raw[5]).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def encode_time(moment) -> list[int]:
    if isinstance(moment, str):
        moment = datetime.strptime(moment, "%Y-%m-%d %H:%M:%S")
    raw = bytes([moment.year - 2000, moment.month, moment.day, moment.hour, moment.minute, moment.second])
    return list(struct.unpack(">3H", raw))


def text(words: list[int]) -> str:
    """Registers holding ASCII -> the text (zero bytes and spaces stripped)."""
    raw = b"".join(struct.pack(">H", word) for word in words)
    return raw.decode("ascii", "replace").replace("\x00", "").strip()


def text_words(value: str, size: int) -> list[int]:
    raw = value.encode("ascii")[:2 * size].ljust(2 * size, b" ")
    return list(struct.unpack(">%dH" % size, raw))


# The ET family (hybrids): runtime 35100+ (125 registers), battery 37000+ (24), meter 36000+ (58, the extended
# energies 36092+ (32) where the inverter has them), device info 35000+ (33), settings.
RUNTIME_ET = (35100, 125)
BATTERY_ET = (37000, 24)
METER_ET = (36000, 58)
METER_ET_ENERGIES = (36092, 32)
# Blocks only some ET inverters have (Home Assistant's library reads them by model; here: tried, and left once refused):
# a second battery (39000+, 22; and 35262+, 6), more PV strings and the MPPTs (35301+, 61).
BATTERY2_ET = (39000, 22)
BATTERY2_EXT_ET = (35262, 6)
MPPT_ET = (35301, 61)
INFO_ET = (35000, 33)
REGISTERS_ET = (
    ("pv_time", 35100, "time", "Inverter time"),
    ("vpv1", 35103, "v", "PV1 voltage"), ("ipv1", 35104, "a", "PV1 current"), ("ppv1", 35105, "u32", "PV1 power"),
    ("vpv2", 35107, "v", "PV2 voltage"), ("ipv2", 35108, "a", "PV2 current"), ("ppv2", 35109, "u32", "PV2 power"),
    ("vpv3", 35111, "v", "PV3 voltage"), ("ipv3", 35112, "a", "PV3 current"), ("ppv3", 35113, "u32", "PV3 power"),
    ("vpv4", 35115, "v", "PV4 voltage"), ("ipv4", 35116, "a", "PV4 current"), ("ppv4", 35117, "u32", "PV4 power"),
    ("pv4_mode", 35119, "hi", "PV4 mode"), ("pv3_mode", 35119, "lo", "PV3 mode"),
    ("pv2_mode", 35120, "hi", "PV2 mode"), ("pv1_mode", 35120, "lo", "PV1 mode"),
    ("vgrid1", 35121, "v", "Grid L1 voltage"), ("igrid1", 35122, "a", "Grid L1 current"),
    ("fgrid1", 35123, "hz", "Grid L1 frequency"), ("pgrid1", 35125, "s16", "Grid L1 power"),
    ("vgrid2", 35126, "v", "Grid L2 voltage"), ("igrid2", 35127, "a", "Grid L2 current"),
    ("fgrid2", 35128, "hz", "Grid L2 frequency"), ("pgrid2", 35130, "s16", "Grid L2 power"),
    ("vgrid3", 35131, "v", "Grid L3 voltage"), ("igrid3", 35132, "a", "Grid L3 current"),
    ("fgrid3", 35133, "hz", "Grid L3 frequency"), ("pgrid3", 35135, "s16", "Grid L3 power"),
    ("grid_mode", 35136, "u16", "Grid mode"),
    ("total_inverter_power", 35138, "s16", "Inverter power"), ("active_power", 35140, "s16", "Grid power"),
    ("reactive_power", 35142, "s16", "Reactive power"), ("apparent_power", 35144, "s16", "Apparent power"),
    ("backup_v1", 35145, "v", "Back-up L1 voltage"), ("backup_i1", 35146, "a", "Back-up L1 current"),
    ("backup_f1", 35147, "hz", "Back-up L1 frequency"), ("load_mode1", 35148, "u16", "Load mode L1"),
    ("backup_p1", 35150, "s16", "Back-up L1 power"),
    ("backup_v2", 35151, "v", "Back-up L2 voltage"), ("backup_i2", 35152, "a", "Back-up L2 current"),
    ("backup_f2", 35153, "hz", "Back-up L2 frequency"), ("load_mode2", 35154, "u16", "Load mode L2"),
    ("backup_p2", 35156, "s16", "Back-up L2 power"),
    ("backup_v3", 35157, "v", "Back-up L3 voltage"), ("backup_i3", 35158, "a", "Back-up L3 current"),
    ("backup_f3", 35159, "hz", "Back-up L3 frequency"), ("load_mode3", 35160, "u16", "Load mode L3"),
    ("backup_p3", 35162, "s16", "Back-up L3 power"),
    ("load_p1", 35164, "s16", "Load L1"), ("load_p2", 35166, "s16", "Load L2"), ("load_p3", 35168, "s16", "Load L3"),
    ("backup_ptotal", 35170, "s16", "Back-up load"), ("load_ptotal", 35172, "s16", "Load"),
    ("ups_load", 35173, "u16", "UPS load"),
    ("temperature_air", 35174, "t", "Inverter temperature (air)"),
    ("temperature_module", 35175, "t", "Inverter temperature (module)"),
    ("temperature", 35176, "t", "Inverter temperature (radiator)"),
    ("function_bit", 35177, "u16", "Function bits"), ("bus_voltage", 35178, "v", "Bus voltage"),
    ("nbus_voltage", 35179, "v", "N-bus voltage"),
    ("vbattery1", 35180, "v", "Battery voltage"), ("ibattery1", 35181, "as", "Battery current"),
    ("pbattery1", 35182, "s32", "Battery power"), ("battery_mode", 35184, "u16", "Battery mode"),
    ("warning_code", 35185, "u16", "Warning code"), ("safety_country", 35186, "u16", "Safety country code"),
    ("work_mode", 35187, "u16", "Work mode"), ("operation_mode_code", 35188, "u16", "Operation mode code"),
    ("error_codes", 35189, "u32", "Error codes"),
    ("e_total", 35191, "e4", "Total PV generation"), ("e_day", 35193, "e4", "Today's PV generation"),
    ("e_total_exp", 35195, "e4", "Total energy exported"), ("h_total", 35197, "u32", "Operating hours"),
    ("e_day_exp", 35199, "e", "Energy exported today"), ("e_total_imp", 35200, "e4", "Total energy imported"),
    ("e_day_imp", 35202, "e", "Energy imported today"), ("e_load_total", 35203, "e4", "Total load"),
    ("e_load_day", 35205, "e", "Load today"),
    ("e_bat_charge_total", 35206, "e4", "Total battery charge"), ("e_bat_charge_day", 35208, "e", "Battery charge today"),
    ("e_bat_discharge_total", 35209, "e4", "Total battery discharge"),
    ("e_bat_discharge_day", 35211, "e", "Battery discharge today"),
    ("diagnose_result", 35220, "u32", "Diagnostic status code"),
)
REGISTERS_ET_BATTERY = (
    ("battery_bms", 37000, "u16", "Battery BMS"), ("battery_index", 37001, "u16", "Battery index"),
    ("battery_status", 37002, "u16", "Battery status"), ("battery_temperature", 37003, "t", "Battery temperature"),
    ("battery_charge_limit", 37004, "u16", "Battery charge limit"),
    ("battery_discharge_limit", 37005, "u16", "Battery discharge limit"),
    ("battery_error_l", 37006, "u16", "Battery error (low)"), ("battery_soc", 37007, "u16", "Battery state of charge"),
    ("battery_soh", 37008, "u16", "Battery state of health"), ("battery_modules", 37009, "u16", "Battery modules"),
    ("battery_warning_l", 37010, "u16", "Battery warning (low)"), ("battery_protocol", 37011, "u16", "Battery protocol"),
    ("battery_error_h", 37012, "u16", "Battery error (high)"), ("battery_warning_h", 37013, "u16", "Battery warning (high)"),
    ("battery_sw_version", 37014, "u16", "Battery software version"),
    ("battery_hw_version", 37015, "u16", "Battery hardware version"),
    ("battery_max_cell_temp", 37020, "t", "Highest cell temperature"),
    ("battery_min_cell_temp", 37021, "t", "Lowest cell temperature"),
    ("battery_max_cell_voltage", 37022, "u16", "Highest cell voltage (mV)"),
    ("battery_min_cell_voltage", 37023, "u16", "Lowest cell voltage (mV)"),
)
REGISTERS_ET_BATTERY2 = (
    ("battery2_status", 39000, "u16", "Battery 2 status"), ("battery2_temperature", 39001, "t", "Battery 2 temperature"),
    ("battery2_charge_limit", 39002, "u16", "Battery 2 charge limit"),
    ("battery2_discharge_limit", 39003, "u16", "Battery 2 discharge limit"),
    ("battery2_error_l", 39004, "u16", "Battery 2 error (low)"), ("battery2_soc", 39005, "u16", "Battery 2 state of charge"),
    ("battery2_soh", 39006, "u16", "Battery 2 state of health"), ("battery2_modules", 39007, "u16", "Battery 2 modules"),
    ("battery2_warning_l", 39008, "u16", "Battery 2 warning (low)"), ("battery2_protocol", 39009, "u16", "Battery 2 protocol"),
    ("battery2_error_h", 39010, "u16", "Battery 2 error (high)"), ("battery2_warning_h", 39011, "u16", "Battery 2 warning (high)"),
    ("battery2_sw_version", 39012, "u16", "Battery 2 software version"),
    ("battery2_hw_version", 39013, "u16", "Battery 2 hardware version"),
    ("battery2_max_cell_temp", 39018, "t", "Battery 2 highest cell temperature"),
    ("battery2_min_cell_temp", 39019, "t", "Battery 2 lowest cell temperature"),
    ("battery2_max_cell_voltage", 39020, "u16", "Battery 2 highest cell voltage (mV)"),
    ("battery2_min_cell_voltage", 39021, "u16", "Battery 2 lowest cell voltage (mV)"),
)
REGISTERS_ET_BATTERY2_EXT = (
    ("vbattery2", 35262, "v", "Battery 2 voltage"), ("ibattery2", 35263, "as", "Battery 2 current"),
    ("pbattery2", 35264, "s32", "Battery 2 power"), ("battery2_mode", 35266, "u16", "Battery 2 mode"),
)
REGISTERS_ET_MPPT = (
    ("ppv_total", 35301, "u32", "PV power in total"), ("pv_channel", 35303, "u16", "PV channels"),
    *((("vpv%d" % n, 35304 + 2 * (n - 5), "v", "PV%d voltage" % n), ("ipv%d" % n, 35305 + 2 * (n - 5), "a", "PV%d current" % n))[i]
      for n in range(5, 17) for i in (0, 1)),
    *(("pmppt%d" % n, 35336 + n, "u16", "MPPT%d power" % n) for n in range(1, 9)),
    *(("imppt%d" % n, 35344 + n, "a", "MPPT%d current" % n) for n in range(1, 9)),
    ("reactive_power1", 35353, "s32", "Reactive power L1"), ("reactive_power2", 35355, "s32", "Reactive power L2"),
    ("reactive_power3", 35357, "s32", "Reactive power L3"), ("apparent_power1", 35359, "s32", "Apparent power L1"),
)
REGISTERS_ET_METER = (
    ("meter_comm_status", 36004, "u16", "Meter communication"),
    ("meter_power1", 36005, "s16", "Meter power L1"), ("meter_power2", 36006, "s16", "Meter power L2"),
    ("meter_power3", 36007, "s16", "Meter power L3"), ("meter_power", 36008, "s16", "Meter power"),
    ("meter_reactive_power", 36009, "s16", "Meter reactive power"),
    ("meter_power_factor1", 36010, "pf", "Meter power factor L1"), ("meter_power_factor2", 36011, "pf", "Meter power factor L2"),
    ("meter_power_factor3", 36012, "pf", "Meter power factor L3"), ("meter_power_factor", 36013, "pf", "Meter power factor"),
    ("meter_freq", 36014, "hz", "Meter frequency"),
    ("meter_e_total_exp", 36015, "f1000", "Meter energy exported"), ("meter_e_total_imp", 36017, "f1000", "Meter energy imported"),
    ("meter_apparent_power", 36041, "s32", "Meter apparent power"), ("meter_type", 36043, "u16", "Meter type"),
    ("meter_sw_version", 36044, "u16", "Meter software version"),
    ("meter2_active_power", 36045, "s32", "Meter 2 power"), ("meter2_comm_status", 36051, "u16", "Meter 2 communication"),
    ("meter_voltage1", 36052, "v", "Meter L1 voltage"), ("meter_voltage2", 36053, "v", "Meter L2 voltage"),
    ("meter_voltage3", 36054, "v", "Meter L3 voltage"), ("meter_current1", 36055, "a", "Meter L1 current"),
    ("meter_current2", 36056, "a", "Meter L2 current"), ("meter_current3", 36057, "a", "Meter L3 current"),
)
REGISTERS_ET_METER_ENERGIES = (
    ("meter_e_total_exp1", 36092, "e8", "Meter energy exported L1"),
    ("meter_e_total_exp2", 36096, "e8", "Meter energy exported L2"),
    ("meter_e_total_exp3", 36100, "e8", "Meter energy exported L3"),
    ("meter_e_total_imp1", 36108, "e8", "Meter energy imported L1"),
    ("meter_e_total_imp2", 36112, "e8", "Meter energy imported L2"),
    ("meter_e_total_imp3", 36116, "e8", "Meter energy imported L3"),
)
# ET settings: (id, register, kind)
ET_TIME = 45200
ET_BACKUP_SUPPLY = 45252
ET_COLD_START = 45248
ET_BATTERY_CHARGE_CURRENT = 45353   # 0.1 A
ET_MIN_SOC = 45356                  # the discharge depth is 100 - this
ET_WORK_MODE = 47000
ET_EXPORT_ENABLED = 47509
ET_EXPORT_LIMIT = 47510             # W
ET_ECO_V1 = 47515                   # 4 registers
ET_ECO_V2 = 47547                   # 6 registers (newer ARM firmware)
ET_ECO_SWITCHES_V2 = (47555, 47561, 47567)  # groups 2-4 (V2): their on/off byte
ET_ECO_SWITCHES_V1 = (47522, 47526, 47530)  # groups 2-4 (V1)
ET_OFFLINE = 0xB997                 # 2 registers
ET_CLEAR_BATTERY_MODE = 0xB9AD
ET_PEAK_SHAVING = 47589

# The DT family (grid inverters, no battery): runtime 30100+ (73), meter 30195+ (15), device info 30001+ (40).
RUNTIME_DT = (30100, 73)
METER_DT = (30195, 15)
METER_DT_LEAK = (30195, 16)  # and the leakage current after it (30210, mA), where the inverter answers for it
INFO_DT = (30001, 40)
REGISTERS_DT = (
    ("pv_time", 30100, "time", "Inverter time"),
    ("vpv1", 30103, "v", "PV1 voltage"), ("ipv1", 30104, "a", "PV1 current"),
    ("vpv2", 30105, "v", "PV2 voltage"), ("ipv2", 30106, "a", "PV2 current"),
    ("vpv3", 30107, "v", "PV3 voltage"), ("ipv3", 30108, "a", "PV3 current"),
    ("vpv4", 30109, "v", "PV4 voltage"), ("ipv4", 30110, "a", "PV4 current"),
    ("vline1", 30115, "v", "Grid L1–L2 voltage"), ("vline2", 30116, "v", "Grid L2–L3 voltage"),
    ("vline3", 30117, "v", "Grid L3–L1 voltage"),
    ("vgrid1", 30118, "v", "Grid L1 voltage"), ("vgrid2", 30119, "v", "Grid L2 voltage"), ("vgrid3", 30120, "v", "Grid L3 voltage"),
    ("igrid1", 30121, "a", "Grid L1 current"), ("igrid2", 30122, "a", "Grid L2 current"), ("igrid3", 30123, "a", "Grid L3 current"),
    ("fgrid1", 30124, "hz", "Grid L1 frequency"), ("fgrid2", 30125, "hz", "Grid L2 frequency"),
    ("fgrid3", 30126, "hz", "Grid L3 frequency"),
    ("total_inverter_power", 30127, "u32", "Inverter power"), ("work_mode", 30129, "u16", "Work mode"),
    ("error_codes", 30130, "u32", "Error codes"), ("warning_code", 30132, "u16", "Warning code"),
    ("apparent_power", 30133, "s32", "Apparent power"), ("reactive_power", 30135, "s32", "Reactive power"),
    ("total_input_power", 30137, "s16", "PV input power"), ("power_factor", 30139, "pf", "Power factor"),
    ("temperature", 30141, "t", "Inverter temperature"), ("temperature_heatsink", 30142, "t", "Heatsink temperature"),
    ("e_day", 30144, "e", "Today's PV generation"), ("e_total", 30145, "e4", "Total PV generation"),
    ("h_total", 30147, "u32", "Operating hours"), ("safety_country", 30149, "u16", "Safety country code"),
    ("function_bit", 30162, "u16", "Function bits"), ("bus_voltage", 30163, "v", "Bus voltage"),
    ("nbus_voltage", 30164, "v", "N-bus voltage"), ("derating_mode", 30165, "u32", "Derating mode code"),
    ("rssi", 30172, "u16", "Wi-Fi signal"),
)
REGISTERS_DT_METER = (
    ("meter_power", 30195, "s32", "Meter power"),
    ("meter_e_total_exp", 30197, "e4w", "Meter energy exported"), ("meter_e_total_imp", 30199, "e4w", "Meter energy imported"),
    ("meter_comm_status", 30209, "u16", "Meter communication"),
    ("leakage_current", 30210, "s16", "Leakage current (mA)"),
)
DT_TIME = 40313
DT_EXPORT_ENABLED = 40327
DT_EXPORT_LIMIT_1PH = 40328  # W, 2 registers (single phase)
DT_EXPORT_LIMIT_3PH = 40336  # 0.1 % (three phase)
DT_START, DT_STOP, DT_RESTART = 40330, 40331, 40332

# The ES family: the runtime block (bytes), the settings block (bytes).
RUNTIME_ES_SIZE = 93
SETTINGS_ES_SIZE = 70
REGISTERS_ES = (
    ("vpv1", 0, "v", "PV1 voltage"), ("ipv1", 2, "a", "PV1 current"), ("pv1_mode", 4, "b", "PV1 mode"),
    ("vpv2", 5, "v", "PV2 voltage"), ("ipv2", 7, "a", "PV2 current"), ("pv2_mode", 9, "b", "PV2 mode"),
    ("vbattery1", 10, "v", "Battery voltage"), ("battery_status", 14, "u16", "Battery status"),
    ("battery_temperature", 16, "t", "Battery temperature"), ("ibattery1", 18, "a", "Battery current"),
    ("battery_charge_limit", 20, "u16", "Battery charge limit"), ("battery_discharge_limit", 22, "u16", "Battery discharge limit"),
    ("battery_error", 24, "u16", "Battery error code"), ("battery_soc", 26, "b", "Battery state of charge"),
    ("battery_soh", 29, "b", "Battery state of health"), ("battery_mode", 30, "b", "Battery mode"),
    ("battery_warning", 31, "u16", "Battery warning"), ("meter_status", 33, "b", "Meter status"),
    ("vgrid1", 34, "v", "Grid L1 voltage"), ("igrid1", 36, "a", "Grid L1 current"), ("pgrid1", 38, "s16", "Grid L1 power"),
    ("fgrid1", 40, "hz", "Grid L1 frequency"), ("grid_mode", 42, "b", "Grid mode"),
    ("backup_v1", 43, "v", "Back-up L1 voltage"), ("backup_i1", 45, "a", "Back-up L1 current"),
    ("pload", 47, "u16", "On-grid power"), ("backup_f1", 49, "hz", "Back-up L1 frequency"),
    ("load_mode1", 51, "b", "Load mode L1"), ("energy_mode", 52, "b", "Energy mode"),
    ("temperature", 53, "t", "Inverter temperature"), ("error_codes", 55, "u32", "Error codes"),
    ("e_total", 59, "e4", "Total PV generation"), ("h_total", 63, "u32", "Operating hours"),
    ("e_day", 67, "e", "Today's PV generation"), ("e_load_day", 69, "e", "Load today"),
    ("e_load_total", 71, "e4", "Total load"), ("active_power", 75, "s16", "Grid power"),
    ("effective_work_mode", 77, "b", "Effective work mode"), ("grid_in_out", 80, "b", "Grid direction"),
    ("backup_p1", 81, "u16", "Back-up power"), ("diagnose_result", 89, "u32", "Diagnostic status code"),
)
SETTINGS_ES = (
    ("backup_supply", 12, "u16", "Back-up supply"), ("export_enabled", 18, "u16", "Export limit enabled"),
    ("capacity", 22, "u16", "Battery capacity (Ah)"), ("min_soc", 32, "u16", "Minimum state of charge"),
    ("export_limit", 52, "u16", "Export limit"), ("soc_protection", 56, "u16", "Battery SoC protection"),
    ("work_mode_setting", 66, "u16", "Work mode setting"),
)

# ---- enumerations (value id -> English title) ----------------------------------------------------------------

PV_MODES = {0: "not_connected", 1: "no_power", 2: "producing"}
PV_MODE_TITLES = {"not_connected": "PV panels not connected", "no_power": "Connected, no power",
                  "producing": "Producing power"}
BATTERY_MODES = {0: "no_battery", 1: "standby", 2: "discharging", 3: "charging", 4: "to_be_charged",
                 5: "to_be_discharged"}
BATTERY_MODE_TITLES = {"no_battery": "No battery", "standby": "Standby", "discharging": "Discharging",
                       "charging": "Charging", "to_be_charged": "Waiting to charge",
                       "to_be_discharged": "Waiting to discharge"}
GRID_MODES = {0: "disconnected", 1: "connected", 2: "fault"}
GRID_MODE_TITLES = {"disconnected": "Not connected to the grid", "connected": "Connected to the grid", "fault": "Fault"}
WORK_MODES_ET = {0: "wait", 1: "on_grid", 2: "off_grid", 3: "fault", 4: "flash", 5: "check"}
WORK_MODES_DT = {0: "wait", 1: "on_grid", 2: "fault", 4: "check"}
ENERGY_MODES_ES = {0: "check", 1: "wait", 2: "on_grid", 4: "off_grid", 8: "flash", 16: "fault", 32: "battery_standby",
                   64: "battery_charging", 128: "battery_discharging"}
WORK_MODE_TITLES = {"wait": "Waiting", "on_grid": "Normal (on the grid)", "off_grid": "Normal (off the grid)",
                    "fault": "Fault", "flash": "Updating firmware", "check": "Self-check",
                    "battery_standby": "Battery standby", "battery_charging": "Battery charging",
                    "battery_discharging": "Battery discharging"}
LOAD_MODES = {0: "disconnected", 1: "connected"}
LOAD_MODE_TITLES = {"disconnected": "Load disconnected", "connected": "Load connected"}
METER_STATUS = {0: "unknown", 1: "normal", 2: "disconnected"}
METER_STATUS_TITLES = {"unknown": "Unknown", "normal": "Normal", "disconnected": "Disconnected"}
GRID_DIRECTIONS = {0: "idle", 1: "exporting", 2: "importing"}
GRID_DIRECTION_TITLES = {"idle": "Idle", "exporting": "Exporting", "importing": "Importing"}

# The operation modes (the HA "operation mode" select): id -> (ET work_mode register value)
OPERATION_MODES = ("general", "off_grid", "backup", "eco", "peak_shaving", "self_use", "eco_charge", "eco_discharge")
OPERATION_MODE_TITLES = {"general": "General", "off_grid": "Off-grid", "backup": "Back-up", "eco": "Eco",
                         "peak_shaving": "Peak shaving", "self_use": "Self-use", "eco_charge": "Eco charge",
                         "eco_discharge": "Eco discharge"}
ET_WORK_MODE_VALUES = {"general": 0, "off_grid": 1, "backup": 2, "eco": 3, "peak_shaving": 4, "self_use": 5}

# The error bitmap (error_codes): bit -> id; the first set bit is "the" error.
ERROR_BITS = {
    31: "internal_communication", 30: "eeprom", 29: "frequency", 28: "dsp_communication", 27: "phase_angle",
    25: "relay_check", 23: "voltage_consistency", 22: "frequency_consistency", 20: "backup_overload",
    19: "dc_injection_high", 18: "isolation", 17: "grid_voltage", 16: "external_fan", 15: "pv_over_voltage",
    14: "utility_phase", 13: "over_temperature", 12: "internal_fan", 11: "dc_bus_high", 10: "ground_current",
    9: "utility_loss", 8: "ac_hct", 7: "relay_device", 6: "gfci_device", 4: "gfci_consistency", 3: "dci_consistency",
    1: "ac_hct_check", 0: "gfci_device_check",
}
ERROR_TITLES = {
    "no_error": "No error", "internal_communication": "Internal communication failure", "eeprom": "EEPROM read/write failure",
    "frequency": "Grid frequency failure", "dsp_communication": "DSP communication failure",
    "phase_angle": "Phase angle failure", "relay_check": "Relay check failure",
    "voltage_consistency": "Grid voltage consistency failure", "frequency_consistency": "Grid frequency consistency failure",
    "backup_overload": "Back-up overload", "dc_injection_high": "DC injection too high", "isolation": "Isolation failure",
    "grid_voltage": "Grid voltage failure", "external_fan": "External fan failure", "pv_over_voltage": "PV over-voltage",
    "utility_phase": "Grid phase failure", "over_temperature": "Over temperature", "internal_fan": "Internal fan failure",
    "dc_bus_high": "DC bus voltage too high", "ground_current": "Ground current failure", "utility_loss": "Grid lost",
    "ac_hct": "AC current sensor failure", "relay_device": "Relay failure", "gfci_device": "Residual current device failure",
    "gfci_consistency": "Residual current consistency failure", "dci_consistency": "DC injection consistency failure",
    "ac_hct_check": "AC current sensor check failure", "gfci_device_check": "Residual current device check failure",
    "unknown_error": "Unknown error",
}


def error_of(bits) -> str | None:
    if not isinstance(bits, int):
        return None
    if not bits:
        return "no_error"
    for bit in sorted(ERROR_BITS, reverse=True):
        if bits >> bit & 1:
            return ERROR_BITS[bit]
    return "unknown_error"


# ---- the eco mode schedule (operation modes "eco charge" / "eco discharge") ---------------------------------------

def eco_group(power: int, soc: int = 100, v2: bool = True, on: bool = True) -> list[int]:
    """One eco-mode group, all day every day: power in % (negative charges, positive discharges), the target SoC
    (V2 only). V1: 4 registers; V2: 6 (with the SoC). Off: the "unused" pattern."""
    if not on:
        raw = bytes.fromhex("3000300000640000") if not v2 else bytes.fromhex("300030000000006400640000")
    elif v2:
        raw = struct.pack(">BBBBBBhHH", 0, 0, 23, 59, 0xFF, 0x7F, int(power), int(soc), 0)
    else:
        raw = struct.pack(">BBBBhBB", 0, 0, 23, 59, int(power), 0xFF, 0x7F)
    return list(struct.unpack(">%dH" % (len(raw) // 2), raw))


def eco_state(words: list[int]) -> str | None:
    """A group's registers -> "eco_charge", "eco_discharge" or None (another schedule)."""
    raw = b"".join(struct.pack(">H", word) for word in words)
    if len(raw) < 8 or raw[:4] != bytes([0, 0, 23, 59]):
        return None
    if len(raw) >= 12:
        on, power = raw[4] != 0 and raw[4] & 0x80, struct.unpack(">h", raw[6:8])[0]
    else:
        power, on = struct.unpack(">h", raw[4:6])[0], raw[6] != 0
    if not on:
        return None
    return "eco_charge" if power < 0 else "eco_discharge" if power > 0 else None


# ---- the models (by the serial number's letters) ---------------------------------------------------------------

ET_TAGS = ("ETU", "ETL", "ETR", "BHN", "EHU", "BHU", "EHR", "BTU", "ESN", "EBN", "EMN", "SPN", "ERN", "ESC", "HLB",
           "HMB", "HBB", "EOA", "ETT", "HTA", "HUB", "AEB", "SPB", "CUB", "EUB", "HEB", "ERB", "BTT", "ETF", "ARB",
           "URB", "EBR", "NAH", "AES", "HHI", "ABP", "EHB", "HSB", "HUA", "CUA", "ETC", "BTC", "BTN")
ES_TAGS = ("ESU", "EMU", "ESA", "BPS", "BPU", "EMJ", "IJL")
DT_TAGS = ("DTU", "DTS", "KMT", "MSU", "MST", "MSC", "DSN", "DTN", "DST", "NSU", "SSN", "SST", "SSX", "SSY", "PSB", "PSC")
SINGLE_PHASE_TAGS = ("MSU", "MST", "MSC", "DSN", "NSU", "SSN", "SST", "SSX", "SSY", "PSB", "PSC", "EHU", "EHR", "HSB",
                     "BHU", "ESU", "EMU", "ESA", "BPS", "BPU", "EMJ", "ESN", "EMN", "ERN", "EBN", "HLB", "HMB", "HBB",
                     "SPN")


def family_of(serial: str) -> str | None:
    for family, tags in (("ET", ET_TAGS), ("ES", ES_TAGS), ("DT", DT_TAGS)):
        if any(tag in serial for tag in tags):
            return family
    return None


def single_phase(serial: str) -> bool:
    return any(tag in serial for tag in SINGLE_PHASE_TAGS)


def parse_discovery(answer: bytes) -> dict | None:
    """The answer to the broadcast "WIFIKIT-214028-READ": "<ip>,<mac>,<name>" -> {"ip", "mac", "name"}."""
    try:
        parts = answer.decode("ascii").strip().split(",")
    except UnicodeDecodeError:
        return None
    if len(parts) < 2 or parts[0].count(".") != 3:
        return None
    if len(parts) > 2 and parts[2].strip().isdigit():
        return None  # a Solarman data logger (a Deye inverter's): it answers the same question with its serial
    mac = parts[1].upper()
    if len(mac) == 12:
        mac = ":".join(mac[n:n + 2] for n in range(0, 12, 2))
    return {"ip": parts[0], "mac": mac, "name": parts[2] if len(parts) > 2 else "GoodWe"}
