"""P1 smart meters (DSMR and its national variants): the telegrams only, no I/O.

A meter sends a telegram on its P1 port every 1-10 s, by itself: "/" + an identification line, an empty line, one
COSEM object per line ("1-0:1.7.0(00.452*kW)"), then "!" and (from DSMR 4 on) a CRC-16 of everything from "/" to
"!" as four hexadecimal digits. Some meters (Luxembourg's Smarty "MSn", Austria's Sagemcom T210-D-R) wrap it in a
DLMS general-global-cipher frame: AES-128-GCM with a key from the network operator.

Here: the CRC, splitting a byte stream into telegrams (plain or encrypted), decrypting (and encrypting, for the
mock), parsing the objects, recognising the variant from what a telegram holds, and turning the objects into the
readings the driver shows (`readings`). Sources: the DSMR P1 companion standards 2.2-5.0.2, the E.ON Hungary P1
description (2023-02-10), Fluvius' e-MUCS P1, and how Home Assistant's `dsmr` and the `dsmr_parser` library read
them (NOTES.md); our own code.
"""

import hmac
import re
from datetime import datetime, timedelta, timezone

# The variants, as Home Assistant names them (its config flow's choices); the models.json "match" of each model.
VERSIONS = ("2.2", "4", "5", "5B", "5L", "5S", "Q3D", "5EONHU", "MSn", "SAGEMCOM_T210_D_R")
ENCRYPTED = ("MSn", "SAGEMCOM_T210_D_R")
# The active tariff's code -> its name: "0001" is the low (night) tariff, except in Belgium and at E.ON Hungary,
# where it is the normal (day) one.
SWAPPED_TARIFFS = ("5B", "5EONHU")
# The Luxembourg spec's fixed authentication key (public; the AAD of every frame is 0x30 + this key).
AUTH_KEY = bytes.fromhex("00112233445566778899AABBCCDDEEFF")
SECURITY_HEADER = 0x30
# The serial line settings to try, in order: DSMR 4 and 5 run at 115200 baud (5: 8N1, 4: 7E1; read as 8N1 with
# the parity bit masked off, both come through), DSMR 2.2 and 3 at 9600 baud 7E1.
LINES = ("115200", "9600")

_TELEGRAM = re.compile(rb"/[^/!]{1,4096}?![0-9A-Fa-f]{0,4}\r?\n", re.DOTALL)
_OBJECT = re.compile(r"^(\d+-\d+:\d+\.\d+\.\d+)((?:\([^()\r\n]*\))+)", re.MULTILINE)


# ---- framing -------------------------------------------------------------------------------------------------

def _crc_table():
    table = []
    for byte in range(256):
        crc = byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
        table.append(crc)
    return table


_CRC = _crc_table()


def crc16(data: bytes) -> int:
    """CRC-16/ARC (polynomial 0x8005 reflected, initial 0): what DSMR 4+ telegrams end with."""
    crc = 0
    for byte in data:
        crc = (crc >> 8) ^ _CRC[(crc ^ byte) & 0xFF]
    return crc


def telegram(header: str, lines: list[str], checksum: bool = True) -> bytes:
    """A telegram from its identification and its object lines (the mock's, and the tests')."""
    body = ("/%s\r\n\r\n%s\r\n!" % (header, "\r\n".join(lines))).encode("ascii")
    return body + (b"%04X" % crc16(body) if checksum else b"") + b"\r\n"


def split(buffer: bytes) -> tuple[list[bytes], bytes]:
    """A received byte stream -> (the whole plain telegrams in it, what is left to wait for). What comes before a
    telegram's "/" (a half one from before we listened, line noise) is dropped."""
    found, end = [], 0
    for match in _TELEGRAM.finditer(buffer):
        found.append(match.group(0))
        end = match.end()
    rest = buffer[end:]
    start = rest.rfind(b"/")
    rest = rest[start:] if start >= 0 else b""
    return found, rest[-8192:]


def split_encrypted(buffer: bytes) -> tuple[list[bytes], bytes]:
    """The same for encrypted frames: 0xDB, the system title's length and the title, 0x82 and a 2-byte length."""
    found = []
    while True:
        start = buffer.find(b"\xdb")
        if start < 0:
            return found, b""
        buffer = buffer[start:]
        if len(buffer) < 2:
            return found, buffer
        title = buffer[1]
        head = 2 + title + 3
        if title > 16:
            buffer = buffer[1:]
            continue
        if len(buffer) < head:
            return found, buffer
        if buffer[2 + title] != 0x82:
            buffer = buffer[1:]
            continue
        length = int.from_bytes(buffer[3 + title:5 + title], "big")
        if len(buffer) < head + length:
            return found, buffer[:65536]
        found.append(buffer[:head + length])
        buffer = buffer[head + length:]


def checked(raw: bytes) -> bool:
    """Whether a telegram's CRC is right (one without a CRC, DSMR 2.2 / 3 / Q3D, passes)."""
    raw = raw.rstrip(b"\r\n")
    end = raw.rfind(b"!")
    if end < 0:
        return False
    given = raw[end + 1:]
    return not given or int(given, 16) == crc16(raw[:end + 1])


def has_checksum(raw: bytes) -> bool:
    raw = raw.rstrip(b"\r\n")
    return len(raw) > raw.rfind(b"!") + 1


# ---- encryption ----------------------------------------------------------------------------------------------

def decrypt(frame: bytes, key: bytes) -> bytes:
    """An encrypted frame -> its telegram. ValueError when the key is wrong (the GCM tag does not match) or the
    frame is not one."""
    title_length = frame[1]
    title = frame[2:2 + title_length]
    apdu = frame[2 + title_length + 3:]
    if len(apdu) < 5 + 12 or apdu[0] != SECURITY_HEADER or len(key) != 16:
        raise ValueError("not an encrypted P1 frame")
    counter, sealed, tag = apdu[1:5], apdu[5:-12], apdu[-12:]
    plain, full_tag = gcm(key, title + counter, bytes([SECURITY_HEADER]) + AUTH_KEY, sealed, decrypt=True)
    # The meters send a 12-byte GCM tag (the first 12 bytes of the full one).
    if not hmac.compare_digest(full_tag[:12], tag):
        raise ValueError("the key does not open the frame")
    return plain


def encrypt(plain: bytes, key: bytes, title: bytes, counter: int) -> bytes:
    """A telegram -> an encrypted frame (the mock's, as a meter makes it: a 12-byte GCM tag)."""
    sealed, tag = gcm(key, title + counter.to_bytes(4, "big"), bytes([SECURITY_HEADER]) + AUTH_KEY, plain)
    apdu = bytes([SECURITY_HEADER]) + counter.to_bytes(4, "big") + sealed + tag[:12]
    return bytes([0xDB, len(title)]) + title + b"\x82" + len(apdu).to_bytes(2, "big") + apdu


def gcm(key: bytes, iv: bytes, aad: bytes, data: bytes, decrypt: bool = False) -> tuple[bytes, bytes]:
    """AES-128-GCM with a 12-byte IV, the tag not checked here (a meter's is truncated: the caller compares) ->
    (the output, the full 16-byte tag). The counter mode and GHASH are done here, block by block: a telegram is a
    few dozen blocks."""
    block = _aes_block(key)
    out = bytearray()
    for offset in range(0, len(data), 16):
        stream = block(iv + (offset // 16 + 2).to_bytes(4, "big"))
        out += bytes(a ^ b for a, b in zip(data[offset:offset + 16], stream))
    sealed = data if decrypt else bytes(out)
    h = int.from_bytes(block(bytes(16)), "big")
    tagged = 0
    for part in (aad, sealed):
        for offset in range(0, len(part), 16):
            tagged = _gf_multiply(tagged ^ int.from_bytes(part[offset:offset + 16].ljust(16, b"\0"), "big"), h)
    tagged = _gf_multiply(tagged ^ (len(aad) * 8 << 64 | len(sealed) * 8), h)
    mask = int.from_bytes(block(iv + b"\0\0\0\1"), "big")
    return bytes(out), (tagged ^ mask).to_bytes(16, "big")


def _gf_multiply(x: int, y: int) -> int:
    """GHASH's multiplication in GF(2^128) (the bits reflected, as GCM has them)."""
    result = 0
    for bit in range(127, -1, -1):
        if x >> bit & 1:
            result ^= y
        y = y >> 1 ^ (0xE1 << 120 if y & 1 else 0)
    return result


def _aes_block(key: bytes):
    """AES-128 encryption of one block: the `cryptography` package where there is one; in the browser's Python (the
    Dev Tool runs the driver there on its mock, without the package) the same in plain Python."""
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError:
        return _PlainAes(key).encrypt
    return Cipher(algorithms.AES(key), modes.ECB()).encryptor().update


def _sbox() -> list[int]:
    box, p, q = [0] * 256, 1, 1
    while True:  # p runs through GF(2^8)'s non-zero elements, q through their inverses
        p = (p ^ (p << 1) ^ (0x1B if p & 0x80 else 0)) & 0xFF
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        rotated = q ^ ((q << 1 | q >> 7) & 0xFF) ^ ((q << 2 | q >> 6) & 0xFF) ^ ((q << 3 | q >> 5) & 0xFF) ^ ((q << 4 | q >> 4) & 0xFF)
        box[p] = rotated ^ 0x63
        if p == 1:
            break
    box[0] = 0x63
    return box


class _PlainAes:
    """AES-128 (encryption only) in plain Python: for the browser, where `cryptography` is not there."""

    SBOX = _sbox()

    def __init__(self, key: bytes):
        words = [list(key[i:i + 4]) for i in range(0, 16, 4)]
        rcon = 1
        for i in range(4, 44):
            word = list(words[i - 1])
            if i % 4 == 0:
                word = [self.SBOX[b] for b in word[1:] + word[:1]]
                word[0] ^= rcon
                rcon = (rcon << 1) ^ (0x11B if rcon & 0x80 else 0)
            words.append([a ^ b for a, b in zip(words[i - 4], word)])
        self.rounds = [sum(words[r * 4:r * 4 + 4], []) for r in range(11)]

    @staticmethod
    def _double(b: int) -> int:
        return ((b << 1) ^ (0x1B if b & 0x80 else 0)) & 0xFF

    def encrypt(self, block: bytes) -> bytes:
        state = [a ^ b for a, b in zip(block, self.rounds[0])]
        for number in range(1, 11):
            state = [self.SBOX[b] for b in state]
            state = [state[(i + 4 * (i % 4)) % 16] for i in range(16)]  # rows shifted (column-major)
            if number < 10:
                mixed = []
                for c in range(4):
                    a = state[c * 4:c * 4 + 4]
                    total = a[0] ^ a[1] ^ a[2] ^ a[3]
                    mixed += [a[i] ^ total ^ self._double(a[i] ^ a[(i + 1) % 4]) for i in range(4)]
                state = mixed
            state = [a ^ b for a, b in zip(state, self.rounds[number])]
        return bytes(state)


def read_key(text) -> bytes | None:
    """A decryption key as the user types it (32 hexadecimal digits, spaces allowed) -> 16 bytes, or None."""
    if not isinstance(text, str):
        return None
    text = re.sub(r"[\s:-]", "", text)
    return bytes.fromhex(text) if re.fullmatch(r"[0-9A-Fa-f]{32}", text) else None


# ---- parsing ---------------------------------------------------------------------------------------------------

def parse(raw: bytes) -> tuple[str, dict[str, list[str]]]:
    """A telegram -> (its identification line, {OBIS code: its values}). The DSMR 2.2 gas reading's second line
    (a lone "(value)") is joined to the 24.3.0 object before it. ValueError when it is not a telegram or its CRC
    is wrong."""
    text = raw.decode("ascii", "replace")
    if not text.startswith("/") or "!" not in text:
        raise ValueError("not a P1 telegram")
    if not checked(raw):
        raise ValueError("the telegram's CRC is wrong")
    header = text[1:].split("\r\n", 1)[0].split("\n", 1)[0].strip()
    text = re.sub(r"(\d+-\d+:24\.3\.0(?:\([^()]*\))+)\r?\n(\([^()]*\))", r"\1\2", text)
    objects = {}
    for match in _OBJECT.finditer(text):
        objects[match.group(1)] = re.findall(r"\(([^()]*)\)", match.group(2))
    return header, objects


def _find(objects: dict, pattern: str) -> tuple[str, list[str]] | None:
    """The first object whose code matches "x-x:96.1.1" style (x: any digit)."""
    regex = re.compile("^" + pattern.replace(".", r"\.").replace("x", r"\d+") + "$")
    return next(((code, values) for code, values in objects.items() if regex.match(code)), None)


def recognise(header: str, objects: dict, checksum: bool, encrypted: bool) -> str:
    """Which variant a telegram is (Home Assistant's version code), from what it holds."""
    has = lambda pattern: _find(objects, pattern) is not None  # noqa: E731
    if encrypted:
        return "MSn" if has("x-x:42.0.0") or has("x-x:96.1.1") else "SAGEMCOM_T210_D_R"
    if has("x-x:96.1.4") or has("x-x:1.6.0") or has("x-x:98.1.0"):
        return "5B"
    if has("x-x:15.8.0") or has("x-x:13.7.0") or has("x-x:14.7.0"):
        return "5EONHU"
    if not checksum:
        return "Q3D" if has("x-x:96.5.5") or has("x-x:0.0.0") else "2.2"
    if has("x-x:42.0.0"):
        return "5L"
    if not has("x-x:96.1.1") and not has("x-x:1.8.1"):
        return "5S"
    version = _find(objects, "x-x:0.2.8")
    return "5" if version and version[1] and version[1][0].startswith("5") else "4"


# ---- values ------------------------------------------------------------------------------------------------

def number(text: str | None) -> tuple[float | None, str]:
    """"001234.567*kWh" -> (1234.567, "kWh"); "" or junk -> (None, "")."""
    if not text:
        return None, ""
    value, _, unit = text.partition("*")
    try:
        return float(value), unit
    except ValueError:
        return None, unit


def timestamp(text: str | None) -> str | None:
    """"231207153000W" (W winter, S summer; Central European time) -> "2023-12-07T15:30:00+01:00"."""
    if not text or not re.fullmatch(r"\d{12}[SW]?", text):
        return None
    try:
        local = datetime.strptime(text[:12], "%y%m%d%H%M%S")
    except ValueError:
        return None
    offset = 2 if text.endswith("S") else 1
    return local.replace(tzinfo=timezone(timedelta(hours=offset))).isoformat()


def text_message(text: str | None) -> str | None:
    """A text message: hex-encoded ASCII in most meters ("48656C6C6F"), plain in some; empty -> None."""
    if not text:
        return None
    if re.fullmatch(r"(?:[0-9A-Fa-f]{2})+", text):
        try:
            decoded = bytes.fromhex(text).decode("ascii")
        except ValueError:
            return text
        return decoded.strip("\x00 ") or None
    return text.strip() or None


def _power(values: list[str] | None) -> float | None:
    """kW in the telegram -> W."""
    value, unit = number(values[-1] if values else None)
    if value is None:
        return None
    return round(value * 1000 if unit.lower() == "kw" else value, 1)


def _value(values: list[str] | None, last: bool = True) -> float | None:
    value, _ = number((values[-1] if last else values[0]) if values else None)
    return value


def _heat_gj(values: list[str]) -> float | None:
    value, unit = number(values[-1] if values else None)
    if value is None:
        return None
    return round(value * {"kwh": 0.0036, "mwh": 3.6}.get(unit.lower(), 1.0), 3)


MBUS_KINDS = {3: "gas", 4: "heat", 12: "heat", 7: "water"}


def readings(version: str, header: str, objects: dict) -> dict:
    """The objects -> what the driver shows, by our own names (models.json "driver": {"reading": ...}). Only what
    the telegram has; energies in kWh, power in W, gas and water in m3, heat in GJ."""
    out = {"header": header, "version": version}

    def get(pattern):
        found = _find(objects, pattern)
        return found[1] if found else None

    def put(name, value):
        if value is not None:
            out[name] = value

    put("timestamp", timestamp((get("x-x:1.0.0") or [None])[0]))
    for name, pattern in (("power_drawn", "x-x:1.7.0"), ("power_returned", "x-x:2.7.0"),
                          ("threshold", "x-x:17.0.0"), ("average_demand", "x-x:1.4.0")):
        put(name, _power(get(pattern)))
    for tariff in (1, 2, 3, 4):
        put("used_%d" % tariff, _value(get("x-x:1.8.%d" % tariff)))
        put("delivered_%d" % tariff, _value(get("x-x:2.8.%d" % tariff)))
    put("imported_total", _value(get("x-x:1.8.0")))
    put("exported_total", _value(get("x-x:2.8.0")))
    put("combined_total", _value(get("x-x:15.8.0")))
    code = (get("x-x:96.14.0") or [None])[0]
    if code in ("0001", "0002", "1", "2"):
        low = code.endswith("2") if version in SWAPPED_TARIFFS else code.endswith("1")
        out["active_tariff"] = "low" if low else "normal"
    for name, pattern in (("short_failures", "x-x:96.7.21"), ("long_failures", "x-x:96.7.9"),
                          ("switch_position", "x-x:96.3.10")):
        value = _value(get(pattern))
        put(name, int(value) if value is not None else None)
    put("power_factor", _value(get("x-x:13.7.0")))
    put("frequency", _value(get("x-x:14.7.0")))
    month = get("x-x:1.6.0")
    put("month_peak", _power(month))
    put("month_peak_at", timestamp(month[0]) if month and len(month) > 1 else None)
    history = get("x-x:98.1.0")
    if history and len(history) >= 3:
        try:
            count = int(history[0])
        except ValueError:
            count = 0
        records = history[3:3 + 3 * count]
        if len(records) >= 3:
            put("last_month_peak", _power([records[-1]]))
            put("last_month_peak_at", timestamp(records[-2]))
    put("text", text_message((get("x-x:96.13.0") or [None])[0]))
    for name, pattern in (("equipment", "x-x:96.1.1"), ("logical_name", "x-x:42.0.0"), ("q3d_equipment", "x-x:0.0.0"),
                          ("version_info", "x-x:96.1.4")):
        value = (get(pattern) or [None])[0]
        put(name, text_message(value) if value else None)
    for phase, (power_pos, power_neg, voltage, current, sag, swell, fuse, factor) in enumerate((
            ("21.7.0", "22.7.0", "32.7.0", "31.7.0", "32.32.0", "32.36.0", "31.4.0", "33.7.0"),
            ("41.7.0", "42.7.0", "52.7.0", "51.7.0", "52.32.0", "52.36.0", "51.4.0", "53.7.0"),
            ("61.7.0", "62.7.0", "72.7.0", "71.7.0", "72.32.0", "72.36.0", "71.4.0", "73.7.0")), start=1):
        put("l%d_power_drawn" % phase, _power(get("x-x:" + power_pos)))
        put("l%d_power_returned" % phase, _power(get("x-x:" + power_neg)))
        put("l%d_voltage" % phase, _value(get("x-x:" + voltage)))
        put("l%d_current" % phase, _value(get("x-x:" + current)))
        put("l%d_fuse" % phase, _value(objects.get("1-0:" + fuse)))  # 1-1:31.4.0 is a CT ratio (Luxembourg)
        put("l%d_power_factor" % phase, _value(get("x-x:" + factor)))
        for name, pattern in (("sags", sag), ("swells", swell)):
            value = _value(get("x-x:" + pattern))
            put("l%d_%s" % (phase, name), int(value) if value is not None else None)
    # The sub-meters on the M-Bus (channels 1-4): gas, water, heat; DSMR 2.2's gas and 4's hourly gas are channel 1's.
    for channel in (1, 2, 3, 4):
        def bus(code, channel=channel):
            return objects.get("0-%d:%s" % (channel, code))
        kind_code = _value(bus("24.1.0"))
        reading = bus("24.2.1") or bus("24.2.3")
        old = bus("24.3.0")
        if reading is None and old is None:
            continue
        kind = MBUS_KINDS.get(int(kind_code)) if kind_code is not None else "gas"
        if kind is None:
            continue
        prefix = "mbus%d_" % channel
        out[prefix + "kind"] = kind
        if old is not None:  # DSMR 2.2: (time)(...)(...)(...)(code)(m3)(value)
            out[prefix + "reading"] = _value(old)
            put(prefix + "read_at", timestamp(old[0]))
        else:
            out[prefix + "reading"] = _heat_gj(reading) if kind == "heat" else _value(reading)
            put(prefix + "read_at", timestamp(reading[0]) if len(reading) > 1 else None)
        put(prefix + "equipment", text_message((bus("96.1.0") or bus("96.1.1") or [None])[0]))
        valve = _value(bus("24.4.0"))
        put(prefix + "valve", int(valve) if valve is not None else None)
    # What every model shows on its main meter: the power drawn minus the power returned, the totals.
    drawn, returned = out.get("power_drawn"), out.get("power_returned")
    if drawn is not None or returned is not None:
        out["net_power"] = round((drawn or 0.0) - (returned or 0.0), 1)
    used = [out.get("used_%d" % tariff) for tariff in (1, 2, 3, 4) if out.get("used_%d" % tariff) is not None]
    delivered = [out.get("delivered_%d" % tariff) for tariff in (1, 2, 3, 4) if out.get("delivered_%d" % tariff) is not None]
    put("energy_in", out.get("imported_total", round(sum(used), 3) if used else None))
    put("energy_out", out.get("exported_total", round(sum(delivered), 3) if delivered else None))
    for phase in (1, 2, 3):
        drawn, returned = out.get("l%d_power_drawn" % phase), out.get("l%d_power_returned" % phase)
        if drawn is not None or returned is not None:
            out["l%d_net_power" % phase] = round((drawn or 0.0) - (returned or 0.0), 1)
    return out


def identity(found: dict) -> str | None:
    """The meter's own id (its equipment identifier, as the telegram gives it), for the record."""
    for name in ("equipment", "logical_name", "q3d_equipment"):
        if found.get(name):
            return found[name]
    return None
