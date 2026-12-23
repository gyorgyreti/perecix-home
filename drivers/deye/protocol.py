"""Deye inverters: the Solarman V5 frames, Modbus RTU inside them, the register maps and what the values mean.

A Deye inverter is reached through its Solarman data logger (the Wi-Fi or LAN stick, or the built-in one of a
microinverter) on TCP port 8899. Each Modbus RTU request (unit 1; reads with function 3, writes with function 16) is
wrapped in a V5 frame that carries the logger's serial number (the digits printed on the stick, also answered to the
UDP question "WIFIKIT-214028-READ" on port 48899):

    A5 | length (LE, 15 + RTU) | 10 45 | sequence (LE) | logger serial (LE, 4 bytes)
       | 02 | 00 00 | 3 × 4 bytes of times | the RTU frame | checksum (sum of the bytes after A5) | 15

The answer has the control code 10 15 and, after a 14-byte header, the RTU answer. The logger may also send frames of
its own (heartbeats, reports: control codes 0x41, 0x42, 0x43, 0x47, 0x48): they are skipped.

The inverter family is in register 0: a string inverter, a single-phase hybrid (SUN-…-SG0xLP1), a three-phase hybrid
(SG0xLP3 with a low-voltage battery, SG01HP3 with a high-voltage one, whose some values are 10× coarser) or a
microinverter (SUN-M…G3/G4). 32-bit values are low word first.

Protocol knowledge from the Solarman V5 description (pysolarmanv5's documentation) and the ha-solarman inverter
definitions (Deye Modbus protocol V104/V105/V118), read, not copied.
"""

import struct

from drivers.deye import registers as maps

PORT = 8899
DISCOVERY_PORT = 48899
DISCOVERY_MESSAGE = b"WIFIKIT-214028-READ"
UNIT = 1
MAX_READ = 64
MAX_GAP = 16


class ModbusError(Exception):
    """An exception answer: 1 illegal function, 2 illegal address, 3 illegal value, 4 device failure."""

    def __init__(self, code: int):
        super().__init__("Modbus exception %d" % code)
        self.code = code


class NoAnswer(Exception):
    """The logger answered, but without the inverter's (it is asleep at night, or the RS485 link is down)."""


# ---- Modbus RTU ---------------------------------------------------------------------------------------------------

def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def rtu(unit: int, pdu: bytes) -> bytes:
    body = bytes([unit]) + pdu
    return body + struct.pack("<H", crc16(body))


def unrtu(data: bytes) -> tuple[int, bytes]:
    """An RTU frame -> (unit, pdu). ValueError: a broken one."""
    if len(data) < 4 or crc16(data[:-2]) != struct.unpack("<H", data[-2:])[0]:
        raise ValueError("a broken RTU frame")
    return data[0], data[1:-2]


def read_pdu(register: int, count: int) -> bytes:
    return struct.pack(">BHH", 3, register, count)


def write_pdu(register: int, values: list[int]) -> bytes:
    """Always function 16: Deye's loggers take it for one register too."""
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


# ---- Solarman V5 --------------------------------------------------------------------------------------------------

def v5_request(serial: int, sequence: int, frame: bytes) -> bytes:
    payload = b"\x02" + b"\0\0" + b"\0" * 12 + frame
    body = b"\xa5" + struct.pack("<HHHI", len(payload), 0x4510, sequence & 0xFFFF, serial & 0xFFFFFFFF) + payload
    return body + bytes([sum(body[1:]) & 0xFF, 0x15])


def v5_response(serial: int, sequence: int, frame: bytes) -> bytes:
    """The logger's answer (the mock's)."""
    payload = b"\x02\x01" + b"\0" * 12 + frame
    body = b"\xa5" + struct.pack("<HHHI", len(payload), 0x1510, sequence & 0xFFFF, serial & 0xFFFFFFFF) + payload
    return body + bytes([sum(body[1:]) & 0xFF, 0x15])


def v5_size(head: bytes) -> int:
    """The whole frame's size from its first 3 bytes."""
    if head[0] != 0xA5:
        raise ValueError("not a V5 frame")
    return 11 + struct.unpack("<H", head[1:3])[0] + 2


def v5_parse(data: bytes) -> tuple[int, int, int, bytes]:
    """A V5 frame -> (control code, sequence, logger serial, payload). ValueError: broken."""
    if len(data) < 13 or data[0] != 0xA5 or data[-1] != 0x15 or len(data) != v5_size(data[:3]):
        raise ValueError("not a V5 frame")
    if sum(data[1:-2]) & 0xFF != data[-2]:
        raise ValueError("a V5 frame with a wrong checksum")
    control, sequence, serial = struct.unpack("<HHI", data[3:11])
    return control, sequence, serial, data[11:-2]


def v5_answer(payload: bytes) -> bytes:
    """An answer's payload -> the RTU frame in it. NoAnswer: the logger has nothing from the inverter."""
    frame = payload[14:]
    if len(frame) < 5:
        raise NoAnswer("no answer from the inverter")
    return frame


def v5_question(payload: bytes) -> bytes:
    """A request's payload -> the RTU frame in it (the mock's)."""
    if len(payload) < 15 or payload[0] != 2:
        raise ValueError("not a V5 request")
    return payload[15:]


def parse_discovery(answer: bytes) -> dict | None:
    """A Solarman logger's answer to "WIFIKIT-214028-READ": "<ip>,<mac>,<serial>" (the serial only digits)."""
    try:
        parts = answer.decode("ascii").strip().split(",")
    except UnicodeDecodeError:
        return None
    if len(parts) < 3 or parts[0].count(".") != 3 or not parts[2].isdigit() or not 0 < int(parts[2]) < 2 ** 32:
        return None
    mac = parts[1].upper()
    if len(mac) == 12:
        mac = ":".join(mac[n:n + 2] for n in range(0, 12, 2))
    return {"ip": parts[0], "mac": mac, "serial": int(parts[2])}


# ---- the register maps (drivers/deye/registers.py, here: maps) ----------------------------------------------------------------

FAMILIES = ("hybrid1", "hybrid3", "string", "micro")
DEVICE_TYPES = {0x0002: "string", 0x0200: "string", 0x0003: "hybrid1", 0x0300: "hybrid1", 0x0004: "micro",
                0x0400: "micro", 0x0005: "hybrid3", 0x0500: "hybrid3", 0x0006: "hybrid3", 0x0007: "hybrid3",
                0x0600: "hybrid3", 0x0008: "hybrid3", 0x0601: "hybrid3"}
HIGH_VOLTAGE = {0x0006, 0x0007, 0x0600, 0x0008, 0x0601}   # some values 10× coarser (SG01HP3)
PROGRAM_SLOTS = 6
CHARGE_SOURCES = {0: "-", 1: "grid", 2: "gen", 3: "both"}


def words_of(fields) -> list[int]:
    """The registers the fields need."""
    return sorted({word for field in fields for word in maps.word_list(field)})


def plan(words: list[int]) -> list[tuple[int, int]]:
    """The registers wanted -> reads of at most MAX_READ, bridging gaps of up to MAX_GAP."""
    found = []
    for word in sorted(set(words)):
        if found and word - (found[-1][0] + found[-1][1]) <= MAX_GAP and word - found[-1][0] < MAX_READ:
            found[-1] = (found[-1][0], word - found[-1][0] + 1)
        else:
            found.append((word, 1))
    return found


def program_words(family: str) -> list[int]:
    starts = maps.PROGRAMS.get(family) or {}
    return [start + n for start in starts.values() for n in range(PROGRAM_SLOTS)]


# ---- values -------------------------------------------------------------------------------------------------------

def scale_of(field, high_voltage: bool = False) -> float:
    return field.hv if high_voltage and field.hv is not None else field.scale


def _number(value: float, scale: float):
    """A value as its scale shows it: whole (an int) at a scale of 1 or coarser or when it is whole, else to the
    scale's decimals."""
    if scale <= 1:
        return int(round(value))
    value = round(value, len(str(int(scale))) - 1 if float(scale).is_integer() else 3)
    return int(value) if value.is_integer() else value


def decode_field(field, parts: list[int], high_voltage: bool = False):
    """One field's registers -> its value (a number, a truth value, an enum's name or a text)."""
    kind = field.kind
    if kind in ("text", "text_swapped"):
        data = b"".join(struct.pack("<H" if kind == "text_swapped" else ">H", part) for part in parts)
        return data.split(b"\0")[0].decode("ascii", "replace").strip()
    if kind == "version":
        return "-".join(".".join("%x" % (part >> shift & 0xF) for shift in (12, 8, 4, 0)) for part in parts)
    if kind == "clock":
        year, month, day, hour, minute, second = (parts[0] >> 8, parts[0] & 0xFF, parts[1] >> 8, parts[1] & 0xFF,
                                                  parts[2] >> 8, parts[2] & 0xFF)
        return "%04d-%02d-%02d %02d:%02d:%02d" % (2000 + year, month, day, hour, minute, second)
    if kind == "flag":
        return parts[0] != field.off if len(parts) == 1 else any(parts)
    if kind == "bit":
        return bool(parts[0] >> field.bit & 1)
    if kind == "enum":
        return field.enum.get(parts[0], ("unknown",))[0]
    if kind == "bits":
        return next((name for bit, (name, _) in field.enum.items() if parts[0] >> bit & 1), "none")
    if kind == "mppts":
        return (parts[0] & 0x0F00) >> 8
    if kind == "phases":
        return parts[0] & 0x000F
    if kind in ("u32", "i32"):
        raw = parts[0] | parts[1] << 16
        if kind == "i32" and raw & 0x80000000:
            raw -= 0x100000000
    else:
        raw = parts[0]
        if kind == "i16" and raw & 0x8000:
            raw -= 0x10000
    if kind == "t10":
        return round((raw - 1000) / 10, 1)
    if kind == "t100":
        return round((raw - 1000) / 100, 2)
    scale = scale_of(field, high_voltage)
    return _number(raw / scale, scale)


def decode(fields, words: dict[int, int], high_voltage: bool = False) -> dict:
    """{register: word} -> {field id: value}; a field whose registers are not all there is left out."""
    found = {}
    for field in fields:
        parts = [words.get(word) for word in maps.word_list(field)]
        if all(part is not None for part in parts):
            found[field.id] = decode_field(field, parts, high_voltage)
    return found


def code_of(enum: dict, value: str) -> int:
    for code, (name, _) in enum.items():
        if name == value:
            return code
    raise KeyError(value)


def parse_clock(text: str) -> tuple[int, ...]:
    """"YYYY-MM-DD HH:MM:SS" (the seconds may be left out) -> its six numbers. ValueError: another text or date."""
    import datetime
    text = (text or "").strip()
    for form in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            moment = datetime.datetime.strptime(text, form)
            break
        except ValueError:
            continue
    else:
        raise ValueError("a time is YYYY-MM-DD HH:MM:SS")
    if not 2000 <= moment.year <= 2099:
        raise ValueError("a year of 2000-2099")
    return moment.year, moment.month, moment.day, moment.hour, moment.minute, moment.second


def encode_field(field, value, current: list[int] | None = None, high_voltage: bool = False) -> list[int]:
    """A value -> the field's registers (a bit field keeps the other bits of `current`). ValueError: not its value."""
    kind, size = field.kind, len(maps.word_list(field))
    current = list(current or [0] * size)
    if kind in ("text", "text_swapped"):
        data = str(value).encode("ascii")[:2 * size].ljust(2 * size, b"\0")
        return list(struct.unpack(("<" if kind == "text_swapped" else ">") + "%dH" % size, data))
    if kind == "version":
        found = []
        for part in str(value).split("-")[:size]:
            digits = [int(digit, 16) for digit in part.split(".")]
            found.append(sum(digit << shift for digit, shift in zip(digits, (12, 8, 4, 0))))
        return found + [0] * (size - len(found))
    if kind == "clock":
        year, month, day, hour, minute, second = parse_clock(value)
        return [(year - 2000) << 8 | month, day << 8 | hour, minute << 8 | second]
    if kind == "flag":
        if size > 1:
            return [1 if value else 0] + [0] * (size - 1)
        return [field.on if value else field.off]
    if kind == "bit":
        return [current[0] & ~(1 << field.bit) | (1 << field.bit if value else 0)]
    if kind == "enum":
        try:
            return [code_of(field.enum, value)]
        except KeyError:
            raise ValueError("%s is not a %s" % (value, field.id)) from None
    if kind == "bits":
        mask = sum(1 << bit for bit in field.enum)
        chosen = next((bit for bit, (name, _) in field.enum.items() if name == value), None)
        if chosen is None and value != "none":
            raise ValueError("%s is not a %s" % (value, field.id))
        return [current[0] & ~mask | (1 << chosen if chosen is not None else 0)]
    if kind == "mppts":
        return [current[0] & ~0x0F00 | (int(value) & 0xF) << 8]
    if kind == "phases":
        return [current[0] & ~0x000F | int(value) & 0xF]
    if kind == "t10":
        raw = int(round(float(value) * 10)) + 1000
    elif kind == "t100":
        raw = int(round(float(value) * 100)) + 1000
    else:
        raw = int(round(float(value) * scale_of(field, high_voltage)))
    if kind in ("u32", "i32"):
        raw &= 0xFFFFFFFF
        return [raw & 0xFFFF, raw >> 16]
    return [raw & 0xFFFF]


def encode(fields, values: dict, high_voltage: bool = False, table: dict[int, int] | None = None) -> dict[int, int]:
    """Values -> {register: word} (the mock's); bit fields on one register are put together."""
    found = dict(table or {})
    for field in fields:
        if values.get(field.id) is None:
            continue
        words = maps.word_list(field)
        current = [found.get(word, 0) for word in words]
        found.update(zip(words, encode_field(field, values[field.id], current, high_voltage)))
    return found


def faults_of(values: dict) -> str:
    """The fault words -> the active fault codes as Deye shows them ("F13, F56"), or "–" when there is none."""
    codes = []
    for n in range(4):
        word = values.get("fault_%d" % (n + 1)) or 0
        codes += ["F%02d" % (16 * n + bit + 1) for bit in range(16) if word >> bit & 1]
    return ", ".join(codes) or "–"


def alarms_of(values: dict) -> int:
    return sum(bin(values.get(key) or 0).count("1") for key in ("alarm_1", "alarm_2"))


# ---- time of use --------------------------------------------------------------------------------------------------
# The six programs as one line: "HH:MM/power W/SoC %/charge; …", charge: - (none), grid, gen (generator) or both.
# Program n runs from its time to the next one's. The days: "1234567" (1 = Monday … 7 = Sunday).

def days_text(word: int) -> str:
    return "".join(str(day) for day in range(1, 8) if word >> day & 1)


def days_word(text: str, enabled: bool) -> int:
    text = (text or "").replace(" ", "")
    if any(char not in "1234567" for char in text):
        raise ValueError("the days are digits 1 (Monday) to 7 (Sunday)")
    word = sum(1 << int(char) for char in set(text))
    return word | (1 if enabled else 0)


def programs_text(words: dict[str, list[int]], tenfold: bool = False) -> str:
    found = []
    for n in range(PROGRAM_SLOTS):
        time, power = words["time"][n], words["power"][n] * (10 if tenfold else 1)
        found.append("%02d:%02d/%d/%d/%s" % (time // 100, time % 100, power, words["soc"][n],
                                              CHARGE_SOURCES.get(words["charge"][n] & 3, "-")))
    return "; ".join(found)


def parse_programs(text: str, tenfold: bool = False, max_power: int = 30000) -> dict[str, list[int]]:
    """The line -> the four register rows. ValueError: not six programs, a wrong part, or times not in order."""
    parts = [part.strip() for part in (text or "").replace("\n", ";").split(";") if part.strip()]
    if len(parts) != PROGRAM_SLOTS:
        raise ValueError("six programs are needed, separated by ;")
    found = {"time": [], "power": [], "soc": [], "charge": []}
    for part in parts:
        fields = [field.strip() for field in part.split("/")]
        if len(fields) != 4:
            raise ValueError("a program is HH:MM/power/SoC/charge: %r" % part)
        clock, power, soc, charge = fields
        hours, _, minutes = clock.partition(":")
        if not (hours.isdigit() and minutes.isdigit() and int(hours) < 24 and int(minutes) < 60 and len(minutes) == 2):
            raise ValueError("a time is HH:MM: %r" % clock)
        if not power.isdigit() or int(power) > max_power:
            raise ValueError("a power is 0-%d W: %r" % (max_power, power))
        if not soc.isdigit() or int(soc) > 100:
            raise ValueError("a SoC is 0-100: %r" % soc)
        if charge not in CHARGE_SOURCES.values():
            raise ValueError("the charge is -, grid, gen or both: %r" % charge)
        found["time"].append(int(hours) * 100 + int(minutes))
        found["power"].append(int(power) // 10 if tenfold else int(power))
        found["soc"].append(int(soc))
        found["charge"].append(next(code for code, name in CHARGE_SOURCES.items() if name == charge))
    if any(later < earlier for earlier, later in zip(found["time"], found["time"][1:])):
        raise ValueError("the programs' times go in order through the day")
    return found


# The programs' battery targets in volts (a battery managed by its voltage): six numbers, "48.5; 49; …".

def voltages_text(words: list[int], high_voltage: bool = False) -> str:
    scale = 10 if high_voltage else 100
    return "; ".join(("%.1f" % (word / scale)).rstrip("0").rstrip(".") for word in words)


def parse_voltages(text: str, high_voltage: bool = False) -> list[int]:
    """The line -> the six registers. ValueError: not six voltages of 0-800 V."""
    parts = [part.strip() for part in (text or "").replace("\n", ";").split(";") if part.strip()]
    if len(parts) != PROGRAM_SLOTS:
        raise ValueError("six voltages are needed, separated by ;")
    found = []
    for part in parts:
        try:
            volts = float(part.replace(",", "."))
        except ValueError:
            raise ValueError("a voltage is a number: %r" % part) from None
        if not 0 <= volts <= (800 if high_voltage else 63):
            raise ValueError("a voltage is 0-%d V: %r" % (800 if high_voltage else 63, part))
        found.append(int(round(volts * (10 if high_voltage else 100))))
    return found
