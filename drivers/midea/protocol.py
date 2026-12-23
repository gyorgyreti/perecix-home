"""Midea air conditioners (0xAC) and dehumidifiers (0xA1): the messages only, no network.

Layers, from the inside out:
- the frame (AA …): device type, frame type, a body that ends with a message id and a CRC-8, a checksum;
- the V2 packet (5A 5A …): a 40-byte header, the frame AES-128-ECB with a fixed key, an MD5 signature;
- the V3 envelope (83 70 …): a handshake with the unit's token and key, then the V2 packet AES-256-CBC with the
  session key and a SHA-256.
The discovery answer, the cloud's signatures and the device id hash for the cloud are here too.

States are plain dicts of named attributes (`parse_ac`, `parse_a1`), and a set is built from such a dict.
"""

import hashlib
import hmac
import itertools
import os
import struct
import time

AC, A1 = 0xAC, 0xA1
KINDS = {AC: "ac", A1: "a1"}
TYPES = {name: code for code, name in KINDS.items()}
PORT = 6444
DISCOVERY_PORTS = (6445, 20086)
SET, QUERY, REPORT, REPORT2 = 0x02, 0x03, 0x04, 0x05

SIGN_KEY = b"xhdiwjnchekd4d512chdjx5d8e4c394D2D7S"
ENC_KEY = hashlib.md5(SIGN_KEY).digest()
DISCOVERY = bytes.fromhex(
    "5a5a011148009200" + "00" * 32
    + "7f75bd6b3e4f8b762e849c6e578d6590036e9d4342a50f1f569eb8ec918e92e5")

# ---- small helpers -----------------------------------------------------------------------------------------------


def _crc8_table():
    table = []
    for byte in range(256):
        crc = byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
        table.append(crc)
    return table


CRC8 = _crc8_table()


def crc8(data):
    crc = 0
    for byte in data:
        crc = CRC8[crc ^ byte]
    return crc


def checksum(data):
    return (~sum(data) + 1) & 0xFF


_ids = itertools.count(1)


def _cipher(key, mode):
    # Imported here: the driver runs on its mock in the browser, where `cryptography` is not there.
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    return Cipher(algorithms.AES(key), modes.ECB() if mode == "ecb" else modes.CBC(bytes(16)))


def _ecb(data, decrypt=False):
    cipher = _cipher(ENC_KEY, "ecb")
    if decrypt:
        if not data or len(data) % 16:
            raise ValueError("a packet's payload is not whole AES blocks")
        plain = cipher.decryptor().update(data)
        pad = plain[-1]
        if not 1 <= pad <= 16 or plain[-pad:] != bytes([pad]) * pad:
            raise ValueError("bad padding")
        return plain[:-pad]
    pad = 16 - len(data) % 16
    return cipher.encryptor().update(data + bytes([pad]) * pad)


def _cbc(key, data, decrypt=False):
    worker = _cipher(key, "cbc")
    worker = worker.decryptor() if decrypt else worker.encryptor()
    return worker.update(data) + worker.finalize()


# ---- the frame ---------------------------------------------------------------------------------------------------


def frame(device_type, frame_type, body):
    """body (starting with its body type) -> the whole AA frame, with its message id, CRC-8 and checksum."""
    data = bytes(body) + bytes([next(_ids) & 0xFF])
    data += bytes([crc8(data)])
    head = bytes([0xAA, len(data) + 10, device_type, 0, 0, 0, 0, 0, 0, frame_type])
    whole = head + data
    return whole + bytes([checksum(whole[1:])])


def read_frame(data):
    """An AA frame -> (device type, frame type, body without its message id and CRC); ValueError if broken."""
    data = bytes(data)
    if len(data) < 13 or data[0] != 0xAA or data[1] + 1 != len(data):
        raise ValueError("not a Midea frame")
    if checksum(data[1:-1]) != data[-1]:
        raise ValueError("frame checksum")
    return data[2], data[9], data[10:-3]


# ---- the V2 packet -----------------------------------------------------------------------------------------------


def _timestamp(now=None):
    moment = time.gmtime(now if now is not None else time.time())
    centi = int(((now if now is not None else time.time()) % 1) * 100)
    year = moment.tm_year
    return bytes([centi, moment.tm_sec, moment.tm_min, moment.tm_hour, moment.tm_mday, moment.tm_mon, year % 100,
                  year // 100])


def packet(device_id, frame_bytes):
    """A frame -> the V2 packet sent to the unit (or inside the V3 envelope)."""
    payload = _ecb(frame_bytes)
    length = 40 + len(payload) + 16
    head = b"\x5a\x5a\x01\x11" + struct.pack("<H", length) + b"\x20\x00" + bytes(4) + _timestamp() \
        + struct.pack("<Q", device_id) + bytes(12)
    body = head + payload
    return body + hashlib.md5(body + SIGN_KEY).digest()


def read_packet(data):
    """A V2 packet -> the frame inside; ValueError if broken."""
    data = bytes(data)
    if len(data) < 56 or data[:2] != b"\x5a\x5a":
        raise ValueError("not a Midea packet")
    if struct.unpack("<H", data[4:6])[0] != len(data):
        raise ValueError("packet length")
    if hashlib.md5(data[:-16] + SIGN_KEY).digest() != data[-16:]:
        raise ValueError("packet signature")
    return _ecb(data[40:-16], decrypt=True)


def packet_length(head):
    """The whole length of a packet from its first 6 bytes (V2 or V3), or None when it is neither."""
    if head[:2] == b"\x5a\x5a":
        return struct.unpack("<H", head[4:6])[0]
    if head[:2] == b"\x83\x70":
        return struct.unpack(">H", head[2:4])[0] + 8
    return None


# ---- the V3 envelope ---------------------------------------------------------------------------------------------

HANDSHAKE, HANDSHAKE_ANSWER, ENCRYPTED_ANSWER, ENCRYPTED_REQUEST, V3_ERROR = 0x0, 0x1, 0x3, 0x6, 0xF


def handshake_request(token, request_id=0):
    token = bytes(token)
    return b"\x83\x70" + struct.pack(">H", len(token)) + bytes([0x20, HANDSHAKE]) + struct.pack(">H", request_id) + token


def handshake_answer(token_key, payload):
    """The unit's handshake answer (the 64 bytes after the header and the 2-byte id) -> the session key."""
    if len(payload) < 64:
        raise ValueError("short handshake answer")
    plain = _cbc(token_key, payload[:32], decrypt=True)
    if hashlib.sha256(plain).digest() != payload[32:64]:
        raise ValueError("the handshake answer does not fit the key")
    return bytes(a ^ b for a, b in zip(plain, token_key))


def make_handshake_answer(token_key, session_seed):
    """The unit's side of the handshake (for the mock): the 64 bytes it answers, from a 32-byte seed."""
    plain = bytes(a ^ b for a, b in zip(session_seed, token_key))
    return _cbc(token_key, plain) + hashlib.sha256(plain).digest()


def envelope(session_key, data, kind=ENCRYPTED_REQUEST, request_id=0):
    """data (a V2 packet) -> the V3 envelope, encrypted with the session key."""
    pad = (16 - (len(data) + 2) % 16) % 16
    head = b"\x83\x70" + struct.pack(">H", len(data) + pad + 32) + bytes([0x20, (pad << 4) | kind])
    plain = struct.pack(">H", request_id & 0xFFF) + bytes(data) + os.urandom(pad)
    return head + _cbc(session_key, plain) + hashlib.sha256(head + plain).digest()


def open_envelope(session_key, data):
    """A V3 envelope -> (kind, the data inside); ValueError if broken. A handshake answer is returned as it is
    (its 64 bytes after the request id)."""
    data = bytes(data)
    if len(data) < 8 or data[:2] != b"\x83\x70" or struct.unpack(">H", data[2:4])[0] + 8 != len(data):
        raise ValueError("not a V3 envelope")
    kind = data[5] & 0x0F
    if kind in (HANDSHAKE, HANDSHAKE_ANSWER):
        return kind, data[8:]
    if kind == V3_ERROR:
        raise ValueError("the unit refused the request (V3 error)")
    plain = _cbc(session_key, data[6:-32], decrypt=True)
    if hashlib.sha256(data[:6] + plain).digest() != data[-32:]:
        raise ValueError("V3 signature")
    pad = data[5] >> 4
    return kind, plain[2:len(plain) - pad]


# ---- discovery and the cloud's device id -------------------------------------------------------------------------


def read_discovery(data, ip=None):
    """A unit's answer to the discovery message -> {"id", "ip", "port", "sn", "type", "kind", "version", "name"};
    ValueError when it is not one."""
    data = bytes(data)
    version = 2
    if data[:2] == b"\x83\x70":
        version, data = 3, data[8:-16]
    if data[:2] != b"\x5a\x5a" or len(data) < 72:
        raise ValueError("not a Midea discovery answer")
    device_id = int.from_bytes(data[20:26], "little")
    plain = _ecb(data[40:-16], decrypt=True)
    if len(plain) < 41:
        raise ValueError("short discovery answer")
    found_ip = ".".join(str(byte) for byte in plain[3::-1][:4])
    name = plain[41:41 + plain[40]].decode("ascii", "replace")
    try:
        device_type = int(name.split("_")[1], 16)
    except (IndexError, ValueError):
        raise ValueError("no device type in %r" % name)
    return {"id": device_id, "ip": ip or found_ip, "port": struct.unpack("<H", plain[4:6])[0],
            "sn": plain[8:40].decode("ascii", "replace").strip("\x00"), "type": device_type,
            "kind": KINDS.get(device_type), "version": version, "name": name}


def discovery_answer(device_id, ip, device_type, version=3, sn="000000P0000000Q1F0C9D153FE6D0000", port=PORT):
    """What a unit answers to discovery (for the mock)."""
    name = ("net_%02x_%s" % (device_type, sn[-4:])).encode("ascii")
    plain = bytes(int(part) for part in reversed(ip.split("."))) + struct.pack("<H", port) + bytes(2) \
        + sn.encode("ascii")[:32].ljust(32, b"\x00") + bytes([len(name)]) + name + bytes(8)
    payload = _ecb(plain)
    head = b"\x5a\x5a\x01\x11" + struct.pack("<H", 40 + len(payload) + 16) + b"\x00\x00" + bytes(12) \
        + device_id.to_bytes(6, "little") + bytes(14)
    body = head + payload
    answer = body + hashlib.md5(body + SIGN_KEY).digest()
    if version == 3:
        answer = b"\x83\x70" + struct.pack(">H", len(answer) + 16) + b"\x20\x00" + bytes(2) + answer + bytes(16)
    return answer


def udpid(device_id, order="little"):
    """The id the cloud knows a unit's token by: SHA-256 of its 6-byte id, the two halves XORed, in hex."""
    digest = hashlib.sha256(int(device_id).to_bytes(6, order)).digest()
    return bytes(a ^ b for a, b in zip(digest[:16], digest[16:])).hex()


# ---- the cloud (MSmartHome): signatures and password hashes ------------------------------------------------------
# The app's own keys, as every integration of these units uses them (they identify the maker's app).

CLOUD_URL = "https://mp-prod.appsmb.com"
CLOUD_APP_ID = "1010"
CLOUD_HMAC_KEY = b"PROD_VnoClJI9aikS8dyy"
CLOUD_IOT_KEY = "meicloud"
CLOUD_LOGIN_KEY = "ac21b9f9cbfe4ca5a88562ef25e2b768"


def cloud_sign(body_text, random):
    return hmac.new(CLOUD_HMAC_KEY, (CLOUD_IOT_KEY + body_text + random).encode("utf-8"), hashlib.sha256).hexdigest()


def cloud_password(login_id, password):
    first = hashlib.sha256(password.encode("utf-8")).hexdigest()
    return hashlib.sha256((login_id + first + CLOUD_LOGIN_KEY).encode("utf-8")).hexdigest()


def cloud_iam_password(login_id, password):
    first = hashlib.md5(password.encode("utf-8")).hexdigest()
    second = hashlib.md5(first.encode("utf-8")).hexdigest()
    return hashlib.sha256((login_id + second + CLOUD_LOGIN_KEY).encode("utf-8")).hexdigest()


# ---- the stored key ----------------------------------------------------------------------------------------------


def key_text(version, kind, device_id, token=b"", key=b""):
    """What the device record keeps: "3:ac:<unit id>:<token and key, base64>" (V3) or "2:a1:<unit id>:" (V2):
    under 200 characters (a record's key may not be longer)."""
    import base64
    secret = base64.b64encode(bytes(token) + bytes(key)).decode("ascii") if version == 3 else ""
    return "%d:%s:%d:%s" % (version, kind, int(device_id), secret)


def read_key(text):
    """A stored key -> (version, kind, unit id, token, key); None when it is not one (e.g. an account given anew)."""
    import base64
    import binascii
    if not isinstance(text, str):
        return None
    parts = text.split(":")
    if len(parts) != 4 or parts[0] not in ("2", "3") or parts[1] not in TYPES or not parts[2].isdigit():
        return None
    try:
        secret = base64.b64decode(parts[3], validate=True)
    except (ValueError, binascii.Error):
        return None
    if parts[0] == "3":
        if len(secret) < 33:
            return None
        return 3, parts[1], int(parts[2]), secret[:-32], secret[-32:]
    return 2, parts[1], int(parts[2]), b"", b""


# ---- the air conditioner -----------------------------------------------------------------------------------------

MODES = {1: "auto", 2: "cool", 3: "dry", 4: "heat", 5: "fan_only", 6: "dry"}
MODE_CODES = {"auto": 1, "cool": 2, "dry": 3, "heat": 4, "fan_only": 5}
# The fan: the unit's speed byte -> our 5-step names (silent … full), auto.
FANS = {20: "low", 40: "medium_low", 60: "medium", 80: "medium_high", 100: "high", 102: "auto"}
FAN_CODES = {name: code for code, name in FANS.items()}
SWING_OFF, SWING_VERTICAL, SWING_HORIZONTAL = 0x0, 0xC, 0x3
ANGLES = {1: 0, 25: 1, 50: 2, 75: 3, 100: 4}  # angle property value -> index of the five positions
VERTICAL = ["fixed_upper", "fixed_upper_middle", "fixed_middle", "fixed_lower_middle", "fixed_lower"]
HORIZONTAL = ["left", "left_center", "center", "right_center", "right"]
ANGLE_VALUES = [1, 25, 50, 75, 100]

# Properties (B0/B1): id -> name.
PROPERTIES = {0x0009: "angle_vertical", 0x000A: "angle_horizontal", 0x0015: "indoor_humidity_prop",
              0x0017: "display_alt", 0x0018: "breezeless", 0x001A: "buzzer", 0x0039: "self_clean",
              0x0042: "breeze_away", 0x0043: "breeze", 0x0048: "rate_select", 0x004B: "fresh_air",
              0x0058: "breeze_away_direction", 0x0059: "cascade", 0x0067: "flash", 0x00CD: "out_silent",
              0x00E3: "ieco", 0x022C: "sound"}
PROPERTY_IDS = {name: pid for pid, name in PROPERTIES.items()}
BREEZE = {1: "off", 2: "breeze_away", 3: "breeze_mild", 4: "breezeless"}
DIRECTIONS = {0: "off", 2: "up", 3: "down"}
CASCADE = {0: "off", 1: "up", 2: "down"}
FRESH_AIR = {0: "off", 40: "low", 60: "medium", 80: "high", 100: "full"}
RATES = {100: "no_limit", 75: "gear_75", 50: "gear_50", 80: "level_5", 60: "level_4", 40: "level_3", 20: "level_2", 1: "level_1"}
RATE_CODES = {name: code for code, name in RATES.items()}


def ac_query():
    return frame(AC, QUERY, bytes([0x41, 0x81, 0x00, 0xFF, 0x03, 0xFF, 0x00, 0x02]) + bytes(12) + b"\x03")


def ac_capabilities_query(additional=False):
    return frame(AC, QUERY, b"\xb5\x01\x01\x01" if additional else b"\xb5\x01\x00")


def ac_group_query(group):
    return frame(AC, QUERY, bytes([0x41, 0x21, 0x01, 0x40 | group]) + bytes(16))


def ac_properties_query(names):
    ids = [PROPERTY_IDS[name] for name in names]
    return frame(AC, QUERY, bytes([0xB1, len(ids)]) + b"".join(struct.pack("<H", pid) for pid in ids))


def property_value(name, value):
    """A property's value -> its bytes."""
    if name == "breeze_away":
        return bytes([2 if value else 1])
    if name == "out_silent":
        return bytes([3 if value else 0])
    if name == "cascade":
        return bytes([1 if value else 0, value])
    if name == "fresh_air":
        return bytes([1 if value else 0, value, 0xFF])
    if name == "ieco":
        return bytes([0, 1 if value else 0]) + bytes(10)
    if isinstance(value, bool):
        return bytes([1 if value else 0])
    return bytes([int(value) & 0xFF])


def ac_properties_set(values):
    """{property name: value} -> the B0 frame."""
    body = bytes([0xB0, len(values)])
    for name, value in values.items():
        data = property_value(name, value)
        body += struct.pack("<H", PROPERTY_IDS[name]) + bytes([len(data)]) + data
    return frame(AC, SET, body)


def ac_toggle_display(beep):
    return frame(AC, QUERY, bytes([0x41, 0x02 | (0x40 if beep else 0), 0x00, 0xFF, 0x02, 0x00, 0x02, 0x00, 0x00])
                 + bytes(12))


def ac_follow_me_temperature(temperature, beep):
    value = 0xFF if temperature is None else int(round(temperature * 2) / 2 * 2 + 50) & 0xFF
    return frame(AC, QUERY, bytes([0x41, 0x02 | (0x40 if beep else 0) | 0x21, 0x00, 0xFF, 0x01, value, 0, 0, 0, 0, 0]))


def ac_set(state, beep=True, reset_filter=False):
    """The whole state (as parse_ac gives it) -> the 0x40 set frame."""
    target = float(state.get("target_temperature") or 24)
    whole = int(target)
    half = 0x10 if target - whole >= 0.5 else 0
    in_range = 17 <= whole <= 30
    mode = MODE_CODES.get(state.get("mode") or "auto", 1)
    if state.get("mode") == "dry" and state.get("smart_dry"):
        mode = 6
    body = bytearray(24)
    body[0] = 0x40
    body[1] = 0x02 | (0x40 if beep else 0) | (0x01 if state.get("power") else 0)
    body[2] = (((whole - 16) & 0x0F) if in_range else 0) | half | ((mode & 7) << 5)
    body[3] = int(state.get("fan_speed") or 102) & 0x7F
    body[4], body[5], body[6] = 0x7F, 0x7F, 0x00
    body[7] = 0x30 | ((SWING_VERTICAL if state.get("swing_vertical") else 0)
                      | (SWING_HORIZONTAL if state.get("swing_horizontal") else 0))
    body[8] = (0x80 if state.get("follow_me") else 0) | (0x20 if state.get("turbo") else 0)
    body[9] = (0x80 if state.get("eco") else 0) | (0x20 if state.get("purifier") else 0) \
        | (0x08 if state.get("aux_mode") == "aux_heat" else 0) | (0x01 if state.get("smart_eye") else 0)
    body[10] = (0x01 if state.get("sleep") else 0) | (0x02 if state.get("turbo") else 0) \
        | (0x04 if state.get("fahrenheit") else 0) | (0x80 if reset_filter else 0)
    body[18] = 0 if in_range else (whole - 12) & 0x1F
    body[19] = int(state.get("target_humidity") or 40) & 0x7F
    body[21] = 0x80 if state.get("freeze_protection") else 0
    body[22] = (0x08 if state.get("aux_mode") == "aux_only" else 0) | (0x01 if state.get("comfort") else 0)
    return frame(AC, SET, bytes(body))


def _temperature(raw, decimal):
    if raw == 0xFF:
        return None
    value = (raw - 50) / 2
    if decimal:
        return int(value) + (decimal / 10 if value >= 0 else -decimal / 10)
    return value


def _bcd(byte):
    return 10 * (byte >> 4) + (byte & 0x0F)


def _is_bcd(data):
    return all((byte >> 4) <= 9 and (byte & 0x0F) <= 9 for byte in data)


def energy(data):
    """4 bytes of energy -> kWh (BCD when it is valid BCD, else binary in 0.1 kWh)."""
    if _is_bcd(data):
        return round(10000 * _bcd(data[0]) + 100 * _bcd(data[1]) + _bcd(data[2]) + 0.01 * _bcd(data[3]), 2)
    return int.from_bytes(data, "big") / 10


def power(data):
    """3 bytes of power -> W (BCD when it is valid BCD, else binary in 0.1 W)."""
    if _is_bcd(data):
        return round(1000 * _bcd(data[0]) + 10 * _bcd(data[1]) + 0.1 * _bcd(data[2]), 1)
    return int.from_bytes(data, "big") / 10


def parse_capabilities(body):
    """A B5 answer -> ({capability name: value}, whether a second query is due). A flag once true stays true (an id
    may come twice)."""
    caps = {}

    def flags(**values):
        for name, value in values.items():
            caps[name] = caps.get(name) or value

    count = body[1] if len(body) > 1 else 0
    rest = body[2:]
    for _ in range(count):
        if len(rest) < 3:
            break
        cid, size = struct.unpack("<H", rest[:2])[0], rest[2]
        value = rest[3:3 + size]
        rest = rest[3 + size:]
        first = value[0] if value else 0
        if cid == 0x0214:
            flags(heat=first in (1, 2, 4, 6, 7, 9, 10, 11, 12, 13), cool=first in (0, 1, 3, 4, 5, 6, 7, 8, 9, 11, 13, 14, 15),
                  dry=first in (0, 1, 5, 6, 9, 11, 13, 14, 15), auto=first in (0, 1, 2, 7, 8, 9, 13, 14),
                  aux=first in (9, 10, 11, 13, 14, 15), aux_heat=first == 9)
        elif cid == 0x0215:
            flags(swing_horizontal=first in (1, 3), swing_vertical=first in (0, 1))
        elif cid == 0x0210:
            flags(fan_silent=first in (6, 9), fan_low=first in (3, 4, 5, 6, 7, 9), fan_medium=first in (5, 6, 7),
                  fan_high=first in (3, 4, 5, 6, 7, 9), fan_auto=first in (4, 5, 6, 9), fan_custom=first == 1)
        elif cid == 0x0212:
            flags(eco=first in (1, 2))
        elif cid == 0x0213:
            flags(freeze_protection=first == 1)
        elif cid == 0x021A:
            flags(turbo_heat=first in (1, 3), turbo_cool=first in (0, 1))
        elif cid == 0x0216:
            flags(energy=first in (2, 3, 4, 5))
        elif cid in (0x0217, 0x0221):
            flags(filter_reminder=first in (1, 2, 4) if cid == 0x0217 else first == 1)
        elif cid == 0x0219:
            flags(aux_heat=first == 1)
        elif cid == 0x021F:
            flags(humidity=first in (1, 2, 3), target_humidity=first in (2, 3))
        elif cid == 0x0224:
            flags(display_control=first in (1, 2, 100))
        elif cid == 0x0225 and len(value) >= 6:
            caps.update(min_temperature=min(value[0], value[2], value[4]) / 2,
                        max_temperature=max(value[1], value[3], value[5]) / 2,
                        half_degrees=(value[6] if len(value) > 6 else 0) != 0)
        elif cid == 0x0048:
            caps["rate_select"] = 5 if first in (2, 3) else 2 if first == 1 else 0
        elif cid == 0x00E3:
            flags(ieco=first != 0)
        else:
            names = {0x0009: "angle_vertical", 0x000A: "angle_horizontal", 0x0018: "breezeless", 0x0030: "smart_eye",
                     0x0039: "self_clean", 0x0042: "breeze_away", 0x0043: "breeze", 0x004B: "fresh_air",
                     0x0058: "breeze_away_direction", 0x0059: "cascade", 0x0067: "flash", 0x00CD: "out_silent",
                     0x021E: "anion", 0x022C: "sound"}
            if cid in names:
                flags(**{names[cid]: first in (1, 3) if cid == 0x00CD else first in (1, 2, 3, 4) if cid in (0x0058, 0x0067)
                         else first == 1})
    # After the entries: a flag byte, 1 when the unit has more to tell (a second query, B5 01 01 01).
    return caps, bool(rest) and rest[-1] == 1


def capabilities_answer(caps):
    """{capability name: True / value} -> a B5 answer (for the mock): the ids that give those flags."""
    entries = []
    # The modes byte: 9 all with auxiliary heat, 1 all, 4 cooling and heating, 3 cooling only.
    every = caps.get("dry") or caps.get("auto")
    modes = 9 if caps.get("aux") else 1 if caps.get("heat") and every else 4 if caps.get("heat") else 3
    entries.append((0x0214, bytes([modes])))
    swing = 1 if caps.get("swing_horizontal") else 0
    entries.append((0x0215, bytes([swing])))
    entries.append((0x0210, bytes([6])))  # silent, low, medium, high, auto
    if caps.get("fan_custom"):
        entries.append((0x0210, bytes([1])))  # and a speed of its own (a simulated unit has both)
    for cid, name in ((0x0212, "eco"), (0x0213, "freeze_protection"), (0x0217, "filter_reminder"),
                      (0x0224, "display_control"), (0x00E3, "ieco"), (0x0009, "angle_vertical"),
                      (0x000A, "angle_horizontal"), (0x0030, "smart_eye"), (0x0039, "self_clean"), (0x0043, "breeze"),
                      (0x0042, "breeze_away"), (0x0018, "breezeless"), (0x004B, "fresh_air"), (0x0058, "breeze_away_direction"),
                      (0x0059, "cascade"), (0x0067, "flash"), (0x00CD, "out_silent"), (0x021E, "anion"), (0x022C, "sound")):
        if caps.get(name):
            entries.append((cid, bytes([1])))
    if caps.get("turbo_heat") or caps.get("turbo_cool"):
        entries.append((0x021A, bytes([1])))
    if caps.get("energy"):
        entries.append((0x0216, bytes([2])))
    if caps.get("target_humidity"):
        entries.append((0x021F, bytes([2])))
    if caps.get("rate_select"):
        entries.append((0x0048, bytes([2 if caps["rate_select"] == 5 else 1])))
    if caps.get("min_temperature"):
        low, high = int(caps["min_temperature"] * 2), int(caps["max_temperature"] * 2)
        entries.append((0x0225, bytes([low, high, low, high, low, high, 1 if caps.get("half_degrees") else 0])))
    body = bytes([0xB5, len(entries)])
    for cid, value in entries:
        body += struct.pack("<H", cid) + bytes([len(value)]) + value
    return body + b"\x00"


def parse_properties(body):
    """A B0/B1 answer -> {property name: value}."""
    found = {}
    count = body[1] if len(body) > 1 else 0
    rest = body[2:]
    for _ in range(count):
        if len(rest) < 4:
            break
        pid, size = struct.unpack("<H", rest[:2])[0], rest[3]
        value = rest[4:4 + size]
        rest = rest[4 + size:]
        name = PROPERTIES.get(pid)
        if name is None or not value or rest is None:
            continue
        first = value[0]
        if name == "breeze_away":
            found[name] = first == 2
        elif name == "out_silent":
            found[name] = first == 3
        elif name in ("cascade", "fresh_air"):
            found[name] = (value[1] if len(value) > 1 else 0) if first else 0
        elif name == "ieco":
            found[name] = bool(value[1]) if len(value) > 1 else False
        elif name in ("breezeless", "flash", "self_clean", "sound", "buzzer"):
            found[name] = bool(first)
        elif name == "display_alt":
            found[name] = first > 0
        elif name == "indoor_humidity_prop":
            found[name] = None if first in (0, 0xFF) else first
        else:
            found[name] = first
    return found


def properties_answer(values, kind=0xB1):
    """{property name: value} -> a B1 (or B0) answer (for the mock)."""
    body = bytes([kind, len(values)])
    for name, value in values.items():
        data = property_value(name, value)
        body += struct.pack("<H", PROPERTY_IDS[name]) + bytes([0, len(data)]) + data
    return body


def parse_ac(body):
    """An answer body (C0 state, C1 group data, B0/B1 properties, B5 capabilities) -> {attribute: value}.
    Capabilities come under "capabilities" (with "more_capabilities"), properties under their names."""
    if not body:
        return {}
    kind = body[0]
    if kind == 0xC0 and len(body) >= 17:
        state = {"power": bool(body[1] & 0x01), "mode": MODES.get((body[2] >> 5) & 0x07, "auto"),
                 "smart_dry": ((body[2] >> 5) & 0x07) == 6, "fan_speed": body[3] & 0x7F,
                 "swing_vertical": bool(body[7] & 0x0C), "swing_horizontal": bool(body[7] & 0x03),
                 "turbo": bool(body[8] & 0x20) or bool(body[10] & 0x02), "aux_only": bool(body[8] & 0x40),
                 "follow_me": bool(body[8] & 0x80), "eco": bool(body[9] & 0x10), "purifier": bool(body[9] & 0x20),
                 "aux_heat": bool(body[9] & 0x08), "smart_eye": bool(body[9] & 0x01), "sleep": bool(body[10] & 0x01),
                 "fahrenheit": bool(body[10] & 0x04),
                 "indoor_temperature": _temperature(body[11], body[15] & 0x0F if len(body) > 15 else 0),
                 "outdoor_temperature": _temperature(body[12], body[15] >> 4 if len(body) > 15 else 0),
                 "filter_alert": bool(body[13] & 0x20), "display": body[14] != 0x70,
                 "pmv": (body[14] & 0x0F) * 0.5 - 3.5, "error_code": body[16]}
        target = (body[2] & 0x0F) + 16.0
        if body[13] & 0x1F:
            target = (body[13] & 0x1F) + 12.0
        state["target_temperature"] = target + (0.5 if body[2] & 0x10 else 0)
        state["aux_mode"] = "aux_only" if state.pop("aux_only") else "aux_heat" if state.pop("aux_heat") else "off"
        state.pop("aux_heat", None)
        if len(body) > 19:
            state["target_humidity"] = body[19] & 0x7F
        if len(body) > 21:
            state["freeze_protection"] = bool(body[21] & 0x80)
        if len(body) > 22:
            state["comfort"] = bool(body[22] & 0x01)
        return state
    if kind == 0xC1 and len(body) > 4:
        group = body[3] & 0x0F
        if group == 1 and len(body) > 14:
            return {"group1": True, "compressor_frequency": body[4], "target_compressor_frequency": body[5],
                    "compressor_current": body[7], "compressor_voltage": body[8],
                    "indoor_coil_temperature": (body[11] - 30) / 2, "outdoor_coil_temperature": (body[12] - 50) / 2,
                    "discharge_temperature": body[14]}
        if group == 2 and len(body) > 8:
            return {"group2": True, "target_indoor_fan_speed": body[4] * 8, "indoor_fan_speed": body[5] * 8,
                    "water_pump": bool(body[8] & 0x10)}
        if group == 4 and len(body) >= 19:
            return {"total_energy": energy(body[4:8]), "current_energy": energy(body[12:16]),
                    "realtime_power": power(body[16:19])}
        if group == 5 and len(body) > 10:
            return {"group5": True, "indoor_humidity": body[4] or None, "outdoor_fan_speed": body[8] * 8,
                    "defrosting": bool(body[10])}
        if group == 7 and len(body) > 11:
            return {"group7": True, "outdoor_unit_power": body[10] + 256 * body[11]}
        if group == 11 and len(body) > 12:
            return {"group11": True, "louvre_angle_horizontal": body[9], "louvre_angle_vertical": body[12]}
        return {}
    if kind in (0xB0, 0xB1):
        return parse_properties(body)
    if kind == 0xB5:
        caps, more = parse_capabilities(body)
        return {"capabilities": caps, "more_capabilities": more}
    return {}


def ac_state_answer(state):
    """The whole state -> a C0 answer body (for the mock)."""
    body = bytearray(24)
    body[0] = 0xC0
    target = float(state.get("target_temperature") or 24)
    whole = int(target)
    mode = 6 if state.get("mode") == "dry" and state.get("smart_dry") else MODE_CODES.get(state.get("mode"), 1)
    body[1] = 0x01 if state.get("power") else 0
    body[2] = (((whole - 16) & 0x0F) if 17 <= whole <= 30 else 0) | (0x10 if target - whole >= 0.5 else 0) | (mode << 5)
    body[3] = int(state.get("fan_speed") or 102) & 0x7F
    body[7] = (SWING_VERTICAL if state.get("swing_vertical") else 0) | (SWING_HORIZONTAL if state.get("swing_horizontal") else 0)
    body[8] = (0x20 if state.get("turbo") else 0) | (0x40 if state.get("aux_mode") == "aux_only" else 0) \
        | (0x80 if state.get("follow_me") else 0)
    body[9] = (0x10 if state.get("eco") else 0) | (0x20 if state.get("purifier") else 0) \
        | (0x08 if state.get("aux_mode") == "aux_heat" else 0) | (0x01 if state.get("smart_eye") else 0)
    body[10] = (0x01 if state.get("sleep") else 0) | (0x04 if state.get("fahrenheit") else 0)

    def raw(value):
        return 0xFF if value is None else int(round(value * 2)) + 50

    indoor, outdoor = state.get("indoor_temperature"), state.get("outdoor_temperature")
    body[11], body[12] = raw(indoor), raw(outdoor)
    body[13] = ((whole - 12) & 0x1F if not 17 <= whole <= 30 else 0) | (0x20 if state.get("filter_alert") else 0)
    body[14] = 0x70 if not state.get("display", True) else 0x07
    body[16] = int(state.get("error_code") or 0)
    body[19] = int(state.get("target_humidity") or 40) & 0x7F
    body[21] = 0x80 if state.get("freeze_protection") else 0
    body[22] = 0x01 if state.get("comfort") else 0
    return bytes(body)


def group_answer(group, state):
    """Group data for the mock: a C1 answer body."""
    body = bytearray(24)
    body[0], body[1], body[2], body[3] = 0xC1, 0x21, 0x01, 0x40 | group
    if group == 1:
        body[4], body[5], body[7], body[8] = state.get("compressor_frequency", 0), state.get("target_compressor_frequency", 0), \
            state.get("compressor_current", 0), state.get("compressor_voltage", 0)
        body[11] = int(state.get("indoor_coil_temperature", 10) * 2 + 30)
        body[12] = int(state.get("outdoor_coil_temperature", 30) * 2 + 50)
        body[14] = state.get("discharge_temperature", 0)
    elif group == 2:
        body[4], body[5] = state.get("target_indoor_fan_speed", 0) // 8, state.get("indoor_fan_speed", 0) // 8
        body[8] = 0x10 if state.get("water_pump") else 0
    elif group == 4:
        def bcd(number, places):
            digits = ("%0*d" % (places * 2, number))[-places * 2:]
            return bytes(int(digits[i]) << 4 | int(digits[i + 1]) for i in range(0, len(digits), 2))
        body[4:8] = bcd(int(round(state.get("total_energy", 0) * 100)), 4)
        body[12:16] = bcd(int(round(state.get("current_energy", 0) * 100)), 4)
        body[16:19] = bcd(int(round(state.get("realtime_power", 0) * 10)), 3)
    elif group == 5:
        body[4] = state.get("indoor_humidity") or 0
        body[8] = state.get("outdoor_fan_speed", 0) // 8
        body[10] = 1 if state.get("defrosting") else 0
    elif group == 7:
        watts = state.get("outdoor_unit_power", 0)
        body[10], body[11] = watts & 0xFF, watts >> 8
    elif group == 11:
        body[9], body[12] = state.get("louvre_angle_horizontal", 0), state.get("louvre_angle_vertical", 0)
    return bytes(body)


# ---- the dehumidifier --------------------------------------------------------------------------------------------

A1_MODES = {1: "manual", 2: "continuous", 3: "auto", 4: "clothes_dry", 5: "shoes_dry", 10: "silent", 11: "auto"}
A1_MODE_CODES = {"manual": 1, "continuous": 2, "auto": 3, "clothes_dry": 4, "shoes_dry": 5, "silent": 10}
A1_FANS = {1: "lowest", 40: "low", 60: "medium", 80: "high", 102: "auto"}
A1_FAN_CODES = {name: code for code, name in A1_FANS.items()}
WATER_LEVELS = ("25", "50", "75", "100")


def a1_query():
    return frame(A1, QUERY, bytes([0x41, 0x81, 0x00, 0xFF]) + bytes(16))


def a1_set(state, beep=True, reset_filter=False):
    body = bytearray(21)
    body[0] = 0x48
    body[1] = 0x02 | (0x40 if beep else 0) | (0x01 if state.get("power") else 0)
    body[2] = A1_MODE_CODES.get(state.get("mode"), 1)
    body[3] = A1_FAN_CODES.get(state.get("fan_speed"), 40)
    body[7] = int(state.get("target_humidity") or 50)
    body[8] = 0x80 if state.get("child_lock") else 0
    body[9] = (0x40 if state.get("anion") else 0) | (0x08 if state.get("pump") else 0) \
        | (0x10 if state.get("has_pump") else 0) | (0x80 if reset_filter else 0)
    body[10] = 0x08 if state.get("swing") else 0
    body[13] = int(state.get("water_level_set") or 50)
    return frame(A1, SET, bytes(body))


def parse_a1(body):
    """A dehumidifier's answer body -> {attribute: value}."""
    if not body or body[0] in (0xB0, 0xB1, 0xB5) or len(body) < 22:
        return {}
    fan = body[3] & 0x7F
    return {"power": bool(body[1] & 0x01), "mode": A1_MODES.get(body[2] & 0x0F, "manual"),
            "fan_speed": A1_FANS.get(fan if fan >= 5 else 1, "auto" if fan > 100 else "low"),
            "target_humidity": max(35, min(85, body[7])), "child_lock": bool(body[8] & 0x80),
            "anion": bool(body[9] & 0x40), "pump": bool(body[9] & 0x08), "has_pump": bool(body[9] & 0x10),
            "filter_alert": bool(body[9] & 0x80), "tank": body[10] & 0x7F, "water_level_set": body[15],
            "current_humidity": body[16], "current_temperature": (body[17] - 50) / 2, "swing": bool(body[19] & 0x20),
            "error_code": body[21]}


def a1_state_answer(state):
    """The whole state -> an answer body (for the mock), the layout parse_a1 reads."""
    body = bytearray(24)
    body[0] = 0xC8
    body[1] = 0x01 if state.get("power") else 0
    body[2] = A1_MODE_CODES.get(state.get("mode"), 1)
    body[3] = A1_FAN_CODES.get(state.get("fan_speed"), 40)
    body[7] = int(state.get("target_humidity") or 50)
    body[8] = 0x80 if state.get("child_lock") else 0
    body[9] = (0x40 if state.get("anion") else 0) | (0x08 if state.get("pump") else 0) \
        | (0x10 if state.get("has_pump") else 0) | (0x80 if state.get("filter_alert") else 0)
    body[10] = int(state.get("tank") or 0) & 0x7F
    body[15] = int(state.get("water_level_set") or 50)
    body[16] = int(state.get("current_humidity") or 0)
    body[17] = int(round((state.get("current_temperature") or 0) * 2)) + 50
    body[19] = 0x20 if state.get("swing") else 0
    body[21] = int(state.get("error_code") or 0)
    return bytes(body)


def read_a1_set(body):
    """A set frame's body (0x48 …) -> the state it asks for (for the mock); filter reset under "reset_filter"."""
    return {"power": bool(body[1] & 0x01), "mode": A1_MODES.get(body[2], "manual"), "fan_speed": A1_FANS.get(body[3], "low"),
            "target_humidity": body[7], "child_lock": bool(body[8] & 0x80), "anion": bool(body[9] & 0x40),
            "pump": bool(body[9] & 0x08), "reset_filter": bool(body[9] & 0x80), "swing": bool(body[10] & 0x08),
            "water_level_set": body[13], "beep": bool(body[1] & 0x40)}


def read_ac_set(body):
    """A 0x40 set frame's body -> the state it asks for (for the mock)."""
    mode_code = (body[2] >> 5) & 0x07
    whole = (body[2] & 0x0F) + 16 if body[2] & 0x0F else (body[18] & 0x1F) + 12 if body[18] & 0x1F else 16
    return {"power": bool(body[1] & 0x01), "beep": bool(body[1] & 0x40), "mode": MODES.get(mode_code, "auto"),
            "smart_dry": mode_code == 6, "target_temperature": whole + (0.5 if body[2] & 0x10 else 0),
            "fan_speed": body[3] & 0x7F, "swing_vertical": bool(body[7] & 0x0C), "swing_horizontal": bool(body[7] & 0x03),
            "follow_me": bool(body[8] & 0x80), "turbo": bool(body[8] & 0x20) or bool(body[10] & 0x02),
            "eco": bool(body[9] & 0x80), "purifier": bool(body[9] & 0x20), "smart_eye": bool(body[9] & 0x01),
            "aux_mode": "aux_only" if body[22] & 0x08 else "aux_heat" if body[9] & 0x08 else "off",
            "sleep": bool(body[10] & 0x01), "fahrenheit": bool(body[10] & 0x04), "reset_filter": bool(body[10] & 0x80),
            "target_humidity": body[19] & 0x7F, "freeze_protection": bool(body[21] & 0x80), "comfort": bool(body[22] & 0x01)}
