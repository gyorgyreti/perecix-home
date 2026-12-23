"""Tuya WiFi devices: what the platform itself knows of the protocol (no I/O; tested on its own).

Finding them is passive: a Tuya device announces itself on the LAN every few seconds with a UDP broadcast
(ports 6666/6667), encrypted with a public, well-known key. It tells the device id, address, protocol version
and product key (the model).

A device's state is a set of data points (DPs): numbered values whose meaning depends on the product. The
mapping from DPs to capabilities lives in models.json, not in code:
    {"dp": {"on": "1"}}                                    a value as it is
    {"dp": {"power": ["19", 10]}}                          a number divided by 10 (19 = 123 -> 12.3 W)
"""

import base64
import binascii
import hashlib
import json
import struct
import time

from drivers._core.errors import DriverError

UDP_KEY = hashlib.md5(b"yGAdlopoPVldABfn").digest()  # public broadcast key, not a device key
UDP_PORTS = (6666, 6667)
VERSIONS = ("3.1", "3.2", "3.3", "3.4", "3.5")
# Data points of a Tuya smart plug (what the compatibility layer still reads by number).
DP_SWITCH, DP_CURRENT, DP_POWER, DP_VOLTAGE = "1", "18", "19", "20"


def decode_broadcast(data):
    """The announcement of a device ({"gwId", "ip", "version", "productKey", ...}) or None."""
    if data[:4] != b"\x00\x00\x55\xaa" or len(data) < 28:
        return None
    payload = data[20:-8]
    try:
        message = json.loads(payload.decode("utf-8"))  # 3.1 sends it in plain text
    except (UnicodeDecodeError, ValueError):
        try:
            decryptor = _cipher(UDP_KEY).decryptor()
            raw = decryptor.update(payload) + decryptor.finalize()
            if not raw or not 1 <= raw[-1] <= 16:
                return None
            message = json.loads(raw[:-raw[-1]].decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
    if not isinstance(message, dict) or not isinstance(message.get("gwId"), str) or not isinstance(message.get("ip"), str):
        return None
    return message


def encode_broadcast(message):
    """A device's announcement as it sends it (3.3 style, encrypted): for the mock and the tests."""
    raw = json.dumps(message).encode("utf-8")
    pad = 16 - len(raw) % 16
    encryptor = _cipher(UDP_KEY).encryptor()
    payload = encryptor.update(raw + bytes([pad]) * pad) + encryptor.finalize()
    return b"\x00\x00\x55\xaa" + bytes(16) + payload + bytes(4) + b"\x00\x00\xaa\x55"


def valid_key(key):
    return isinstance(key, str) and len(key) == 16 and all(32 < ord(char) < 127 for char in key)


def valid_address(address):
    return isinstance(address, str) and 8 <= len(address) <= 40 and address.isalnum()


def read_value(dps, rule):
    """One capability property from the DPs by its models.json rule, or None if the device does not send it.
    A rule is a DP ("1"), a scaled one (["19", 10]), or {"dp", "map"} (the device's values named as the catalogue's,
    e.g. a vacuum's "goto_charge" status is "returning"; unknown ones: "default"), or {"dp", "fault": true} (a fault
    bitmap: none when 0, else its code as text), or {"dp", "life": minutes} (a consumable's minutes used: the % left;
    with "hours": the hours left), or {"dp", "info": field} (a field of a base64 JSON the device reports), or
    {"dp", "per": 60} (the device's seconds as minutes, a started one counting; written back as seconds), or
    {"dp", "scale": 10} (divided when read, multiplied when written), or {"dp", "write": dp} (read from one DP,
    written to another: a cover's position is read from where it is, set where it should go)."""
    if isinstance(rule, dict):
        value = dps.get(rule.get("dp"))
        if value is None:
            return None
        if rule.get("life"):  # a consumable's minutes used -> what is left: % (rounded down, as the app) or hours
            if type(value) not in (int, float):
                return None
            left = max(0, rule["life"] - value)
            return round(left / 60, 1) if rule.get("hours") else int(left * 100 // rule["life"])
        if rule.get("info"):  # one field of the device's own info (base64 JSON, e.g. its firmware version)
            try:
                found = json.loads(base64.b64decode(value)).get(rule["info"])
            except (ValueError, TypeError, AttributeError):
                return None
            return str(found)[:200] if found is not None else None
        if rule.get("position_state"):  # a cover's state from where it is: closed at 0, open at 100, else stopped
            if type(value) not in (int, float):
                return None
            return "closed" if value <= 0 else "open" if value >= 100 else "stopped"
        if rule.get("scale"):  # a writable scaled value (a thermostat's 215 is 21.5 °C)
            if type(value) not in (int, float):
                return None
            return round(value / rule["scale"], max(1, len(str(int(rule["scale"]))) - 1))  # 100: two decimals
        if rule.get("scale_auto"):  # a temperature without the device's map: tenths when it is 100 or more
            if type(value) not in (int, float):
                return None
            told = dps.get(rule["scale_auto"]) if isinstance(rule["scale_auto"], str) else value
            return round(value / 10, 1) if auto_scaled(told) else value
        if not any(key in rule for key in ("map", "per", "fault", "default", "flag")):
            return value  # read here, written elsewhere ({"dp", "write"}: a cover's position)
        if rule.get("per"):  # counted in larger units than the device's (a countdown's seconds shown as minutes)
            if type(value) not in (int, float):
                return None
            return -(-int(value) // rule["per"])  # a started minute counts
        if rule.get("flag"):  # one of its fault bits as a yes / no (a dehumidifier's full tank)
            labels = rule.get("labels") or []
            if type(value) is not int or not labels:
                return None
            return any(value >> bit & 1 for bit, label in enumerate(labels) if label in rule["flag"])
        if rule.get("fault"):
            if value in (0, "0", False, ""):
                return None
            labels = rule["fault"] if isinstance(rule["fault"], list) else []
            if type(value) is int and labels:  # a bitmap: the names of the bits set (the device's own words)
                names = [label for bit, label in enumerate(labels) if value >> bit & 1]
                if names:
                    return ", ".join(names)
            return "fault code %s" % value
        word = str(value).lower() if isinstance(value, bool) else str(value)  # a switch DP named: "true" / "false"
        return (rule.get("map") or {}).get(word, rule.get("default"))
    dp, scale = (rule, None) if isinstance(rule, str) else rule
    value = dps.get(dp)
    if scale is None:
        return value
    if type(value) not in (int, float):
        return None
    result = value / scale
    return round(result, 3) if scale >= 1000 else round(result, 1)


def state_from_dps(dps, mapping):
    """{"on": True, "power": 12.3, ...} for one capability from the DPs; None when it sends none of them."""
    state = {name: read_value(dps, rule) for name, rule in mapping.items()}
    sent = any(dps.get(rule if isinstance(rule, str) else rule.get("dp") if isinstance(rule, dict) else rule[0]) is not None
               for rule in mapping.values())
    return state if sent else None


def dp_of(mapping, name):
    """The DP number a property is written to: a plain one, or a named one ({"dp", "map"}: written in the device's
    own words, see write_value). Scaled and computed ones are read only."""
    rule = mapping.get(name)
    if isinstance(rule, dict) and not any(key in rule for key in ("life", "info", "fault", "position_state", "flag")):
        return rule.get("write") or rule.get("dp")
    if not isinstance(rule, str):
        return None
    return rule


def write_value(mapping, name, value, dps=None):
    """A value as the device takes it for a property: a named one back in the device's own words. Devices say the
    same thing differently (a plug's power-on state is "power_on", "1" or "on"); the words of the family its last
    reported value belongs to ({"families": [[...], ...]}), else the first that means it."""
    rule = mapping.get(name)
    if isinstance(rule, dict) and rule.get("per"):
        return int(value * rule["per"])
    if isinstance(rule, dict) and rule.get("scale"):
        return int(round(value * rule["scale"]))
    if isinstance(rule, dict) and rule.get("scale_auto"):  # in tenths when the device counts so (see read_value)
        told = (dps or {}).get(rule["scale_auto"] if isinstance(rule["scale_auto"], str) else rule.get("dp"))
        return int(round(value * 10)) if auto_scaled(told) else int(round(value))
    if not isinstance(rule, dict) or "map" not in rule:
        return value
    said = [word for word, meant in rule["map"].items() if meant == value]
    if not said:
        raise DriverError("invalid_value", "%r cannot be written to DP %s" % (value, rule.get("dp")))
    if said[0] in ("true", "false") and isinstance((dps or {}).get(rule.get("dp"), False), bool):
        return said[0] == "true"  # a switch DP named (a swing that is on or off): written as the switch it is
    current = str((dps or {}).get(rule.get("dp")))
    for family in rule.get("families") or []:
        if current in family:
            return next((word for word in said if word in family), said[0])
    return said[0]


# ---- the local link (TCP 6668), protocol 3.2 / 3.3 -------------------------------------------------------
#
#   frame:  00 00 55 AA | seq (4) | command (4) | length (4) | payload | CRC32 (4) | 00 00 AA 55
#   length counts the payload, the CRC and the suffix; the CRC covers everything before it.
#   3.3 payload: AES-128-ECB with the local key, PKCS#7 padded. A control command carries the version
#   header "3.3" + 12 zero bytes in front of the encrypted part; a status query does not.
#   A reply's payload starts with a 4-byte return code.

PREFIX, SUFFIX = b"\x00\x00\x55\xaa", b"\x00\x00\xaa\x55"
CONTROL, STATUS, HEART_BEAT, DP_QUERY = 7, 8, 9, 10
LOCAL_PORT = 6668
OWN_VERSIONS = ("3.2", "3.3", "3.4", "3.5")  # what our own link speaks (3.4/3.5 fall back to tinytuya on failure)
SESSION_VERSIONS = ("3.4", "3.5")  # a session key is agreed first, on every connection
SESS_KEY_NEG_START, SESS_KEY_NEG_RESP, SESS_KEY_NEG_FINISH = 3, 4, 5
CONTROL_NEW, DP_QUERY_NEW = 13, 16
PREFIX_35, SUFFIX_35 = b"\x00\x00\x66\x99", b"\x00\x00\x99\x66"


def _cipher(key):
    # Imported here: what needs no encryption (the simulated device, the editor in the browser) runs without it.
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    if not isinstance(key, (bytes, bytearray)):
        key = key.encode("latin-1")
    return Cipher(algorithms.AES(bytes(key)), modes.ECB())


def encrypt(key, data):
    pad = 16 - len(data) % 16
    encryptor = _cipher(key).encryptor()
    return encryptor.update(data + bytes([pad]) * pad) + encryptor.finalize()


def decrypt(key, data):
    """The plain bytes, or ValueError when the key does not fit (garbage or bad padding)."""
    if not data or len(data) % 16:
        raise ValueError("not a whole number of AES blocks")
    decryptor = _cipher(key).decryptor()
    raw = decryptor.update(data) + decryptor.finalize()
    pad = raw[-1]
    if not 1 <= pad <= 16 or raw[-pad:] != bytes([pad]) * pad:
        raise ValueError("bad padding: the key does not fit")
    return raw[:-pad]


def frame(seq, command, payload):
    header = PREFIX + struct.pack(">III", seq, command, len(payload) + 8)
    body = header + payload
    return body + struct.pack(">I", binascii.crc32(body) & 0xFFFFFFFF) + SUFFIX


def read_frame(data):
    """(seq, command, payload, rest) of the first whole frame in data, or None when more bytes are needed.
    Raises ValueError on a broken frame."""
    start = data.find(PREFIX)
    if start < 0:
        return None
    data = data[start:]
    if len(data) < 16:
        return None
    seq, command, length = struct.unpack(">III", data[4:16])
    if length < 8 or length > 64 * 1024:
        raise ValueError("bad frame length")
    end = 16 + length
    if len(data) < end:
        return None
    body, crc, suffix = data[:end - 8], data[end - 8:end - 4], data[end - 4:end]
    if suffix != SUFFIX or struct.unpack(">I", crc)[0] != binascii.crc32(body) & 0xFFFFFFFF:
        raise ValueError("bad frame checksum")
    return seq, command, body[16:], data[end:]


def request_payload(key, command, device_id, version="3.3", dps=None, now=None):
    """The payload of a status query (DP_QUERY) or a control command (CONTROL) for 3.2/3.3."""
    stamp = str(int(time.time() if now is None else now))
    if command == CONTROL:
        message = {"devId": device_id, "uid": device_id, "t": stamp, "dps": dps or {}}
    else:
        message = {"gwId": device_id, "devId": device_id, "uid": device_id, "t": stamp}
    encrypted = encrypt(key, json.dumps(message, separators=(",", ":")).encode("utf-8"))
    return (version.encode("ascii") + bytes(12) + encrypted) if command == CONTROL else encrypted


class DataUnvalid(ValueError):
    """The device read the request with its key but does not take a status query this way ("json obj data
    unvalid"): a "device22" kind of device, asked for its DPs by name instead (CONTROL_NEW, see LocalLink)."""


def device22_payload(key, device_id, dps, version="3.3", now=None):
    """A "device22" status query: CONTROL_NEW with the wanted DPs as null; it answers with their values."""
    message = {"devId": device_id, "uid": device_id, "t": str(int(time.time() if now is None else now)),
               "dps": {str(dp): None for dp in dps}}
    return version.encode("ascii") + bytes(12) + encrypt(key, json.dumps(message, separators=(",", ":")).encode("utf-8"))


def reply_message(key, payload):
    """A device's reply payload -> its JSON message ({} for an empty acknowledgement).
    ValueError when it cannot be read with this key (DataUnvalid: read, but it refused the request's form)."""
    if len(payload) >= 4 and payload[:3] == b"\x00\x00\x00":
        payload = payload[4:]  # the return code
    if payload[:3] in (b"3.2", b"3.3"):
        payload = payload[15:]  # the version header
    if not payload:
        return {}
    text = decrypt(key, payload).decode("utf-8")
    if "data unvalid" in text:
        raise DataUnvalid(text)
    message = json.loads(text)
    if not isinstance(message, dict):
        raise ValueError("not a message")
    return message


# ---- protocol 3.4 and 3.5: a session key per connection ----------------------------------------------------
#
# 3.4: the 55AA frame ends in an HMAC-SHA256 of the header and the payload (with the key in use) instead of the
# CRC; payloads are AES-ECB with PKCS#7 padding. 3.5: the 6699 frame, every payload AES-GCM (12-byte IV before it,
# 16-byte tag after it, the header after the prefix as associated data). On both, the connection starts with the
# negotiation: START carries the client's 16-byte nonce; RESP the device's nonce and HMAC(local key, client nonce);
# FINISH HMAC(local key, device nonce). The session key is the XOR of the two nonces encrypted with the local key
# (ECB on 3.4, GCM with the client nonce's first 12 bytes as IV on 3.5), its first 16 bytes. Requests then use
# DP_QUERY_NEW and CONTROL_NEW, encrypted with the session key.


def _mac(key, data):
    import hmac as _hmac
    return _hmac.new(bytes(key), data, hashlib.sha256).digest()


def _gcm(key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(bytes(key))


def _key_bytes(key):
    return key.encode("latin-1") if isinstance(key, str) else bytes(key)


def frame_session(version, key, seq, command, plain, iv=None, retcode=None):
    """One 3.4 / 3.5 frame of a plain payload, encrypted with `key` (the local key while negotiating). retcode: a
    device's reply carries a return code: on 3.4 (the 55AA frame) in clear before the encrypted payload, on 3.5 inside it."""
    key = _key_bytes(key)
    if retcode is not None and version == "3.5":
        plain = struct.pack(">I", retcode) + plain
    if version == "3.5":
        import os
        iv = iv or os.urandom(12)
        header = PREFIX_35 + bytes(2) + struct.pack(">III", seq, command, 12 + len(plain) + 16)
        sealed = _gcm(key).encrypt(iv, plain, header[4:])
        return header + iv + sealed + SUFFIX_35
    payload = encrypt(key, plain) if plain else b""
    if retcode is not None:
        payload = struct.pack(">I", retcode) + payload
    header = PREFIX + struct.pack(">III", seq, command, len(payload) + 32 + 4)
    return header + payload + _mac(key, header + payload) + SUFFIX


def read_frame_session(version, key, data):
    """(seq, command, plain payload, rest) of the first whole 3.4 / 3.5 frame, or None when more bytes are needed.
    ValueError when it is broken or not made with this key."""
    key = _key_bytes(key)
    prefix = PREFIX_35 if version == "3.5" else PREFIX
    start = data.find(prefix)
    if start < 0:
        return None
    data = data[start:]
    head = 18 if version == "3.5" else 16
    if len(data) < head:
        return None
    seq, command, length = struct.unpack(">III", data[head - 12:head])
    if length < (28 if version == "3.5" else 36) or length > 64 * 1024:
        raise ValueError("bad frame length")
    end = head + length + (4 if version == "3.5" else 0)  # 3.4's length counts the suffix too, 3.5's not
    if len(data) < end:
        return None
    header, body, suffix = data[:head], data[head:end - 4], data[end - 4:end]
    if version == "3.5":
        if suffix != SUFFIX_35:
            raise ValueError("bad frame end")
        try:
            plain = _gcm(key).decrypt(body[:12], body[12:], header[4:])
        except Exception:
            raise ValueError("the frame is not made with this key")
        return seq, command, plain, data[end:]
    payload, mac = body[:-32], body[-32:]
    import hmac as _hmac
    if suffix != SUFFIX or not _hmac.compare_digest(mac, _mac(key, header + payload)):
        raise ValueError("the frame is not made with this key")
    if len(payload) % 16 == 4:
        payload = payload[4:]  # a device's reply: its return code in clear before the encrypted part (the HMAC covers it)
    return seq, command, (decrypt(key, payload) if payload else b""), data[end:]


def session_key(version, local_key, client_nonce, device_nonce):
    local_key = _key_bytes(local_key)
    mixed = bytes(a ^ b for a, b in zip(client_nonce, device_nonce))
    if version == "3.5":
        return _gcm(local_key).encrypt(client_nonce[:12], mixed, None)[:16]
    encryptor = _cipher(local_key).encryptor()
    return (encryptor.update(mixed) + encryptor.finalize())[:16]


def negotiation_reply(local_key, client_nonce, plain):
    """The device's RESP (plain, the return code removed) -> its nonce; ValueError when it does not prove the key."""
    import hmac as _hmac
    if plain[:3] == b"\x00\x00\x00" and len(plain) == 52:
        plain = plain[4:]
    if len(plain) != 48 or not _hmac.compare_digest(plain[16:], _mac(_key_bytes(local_key), client_nonce)):
        raise ValueError("the device does not know this key")
    return plain[:16]


def session_request(version, command, dps=None, now=None):
    """The plain payload of DP_QUERY_NEW (status) or CONTROL_NEW (switching) for 3.4 / 3.5."""
    if command == DP_QUERY_NEW:
        return b"{}"
    message = {"protocol": 5, "t": int(time.time() if now is None else now), "data": {"dps": dps or {}}}
    return version.encode("ascii") + bytes(12) + json.dumps(message, separators=(",", ":")).encode("utf-8")


def session_message(plain):
    """A 3.4 / 3.5 reply's plain payload -> its message with "dps" at the top ({} for an acknowledgement)."""
    if len(plain) >= 4 and plain[:3] == b"\x00\x00\x00":
        plain = plain[4:]
    if plain[:3] in (b"3.4", b"3.5"):
        plain = plain[15:]
    if not plain.strip():
        return {}
    message = json.loads(plain.decode("utf-8"))
    if not isinstance(message, dict):
        raise ValueError("not a message")
    if isinstance(message.get("data"), dict) and "dps" in message["data"]:
        message = dict(message, dps=message["data"]["dps"])
    return message


# ---- a device's own DP map (its codes, types and values, as the Tuya cloud tells them) ------------------------
#
#   The same kind of device numbers its DPs differently from product to product (an air conditioner's mode is DP 4
#   on one, 101 on another); what does not change is the DP's code ("mode") and its spec (an enum's words, an
#   integer's range and scale). The Tuya cloud gives them with the keys (the tinytuya wizard's devices.json
#   "mapping", or the cloud's device list with its mapping): {"<dp number>": {"code", "type", "values"}}. Kept with
#   the device ("dp_spec", see dp_spec()), a models.json rule may name a code instead of a number:
#       {"code": "temp_set", "dp": "2"}     the DP whose code is temp_set (its scale from its spec); "dp": what is
#                                           used when the device has no map at all (one found on the network only)
#       {"code": ["windspeed", "fan_speed_enum"], "map": {...}}    the first of these codes the device has; an
#                                           enum's words only as far as the device knows them
#   A device with a map that lacks every code of a rule has no such property (left out); one without a map takes
#   the rule's "dp", or leaves the property out when it names none.

SPEC_TYPES = {"boolean": "bool", "bool": "bool", "integer": "integer", "value": "integer", "enum": "enum",
              "string": "string", "bitmap": "bitmap", "fault": "bitmap", "json": "string", "raw": "raw"}
SPEC_MAX_DPS, SPEC_MAX_WORDS = 120, 64


def _word(value, limit=40):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def dp_spec(mapping):
    """A device's DP map as the cloud (or the tinytuya wizard) gives it -> {"<dp>": {"code", "type", ...}}: an
    integer's "min", "max", "scale", "step", an enum's "range", a bitmap's "label"; None when nothing usable. Bounded
    and checked: it comes from a file or the cloud."""
    if not isinstance(mapping, dict):
        return None
    found = {}
    for dp, item in list(mapping.items())[:SPEC_MAX_DPS]:
        dp = str(dp)
        if not dp.isdigit() or len(dp) > 4 or not isinstance(item, dict) or not _word(item.get("code"))                 or not all(char.isalnum() or char == "_" for char in item["code"]):
            continue
        kind = SPEC_TYPES.get(str(item.get("type") or "").lower())
        if kind is None:
            continue
        values = item.get("values")
        if isinstance(values, str):
            try:
                values = json.loads(values)
            except ValueError:
                values = {}
        values = values if isinstance(values, dict) else {}
        entry = {"code": item["code"], "type": kind}
        if kind == "integer":
            for name in ("min", "max", "scale", "step"):
                if type(values.get(name)) in (int, float) and abs(values[name]) < 10 ** 9:
                    entry[name] = values[name]
            if not 0 <= entry.get("scale", 0) <= 6:
                entry.pop("scale")
            if _word(values.get("unit"), 12):
                entry["unit"] = values["unit"]
        elif kind == "enum":
            words = values.get("range")
            entry["range"] = [word for word in words if _word(word)][:SPEC_MAX_WORDS] if isinstance(words, list) else []
        elif kind == "bitmap":
            labels = values.get("label")
            entry["label"] = [word for word in labels if _word(word)][:32] if isinstance(labels, list) else []
        found[dp] = entry
    return found or None


def spec_dp(spec, codes):
    """The DP number of the first of `codes` (a code or a list of them) the device's map has, or None."""
    for code in [codes] if isinstance(codes, str) else codes or []:
        for dp, entry in (spec or {}).items():
            if entry.get("code") == code:
                return dp
    return None


def resolve_rule(rule, spec):
    """One models.json rule for a device: a rule naming codes becomes a plain one with its DP number (and, from the
    DP's spec, its scale and the enum words it knows), or None when the device has no such property."""
    if not isinstance(rule, dict) or "code" not in rule:
        return rule
    resolved = {key: value for key, value in rule.items() if key not in ("code", "write_code")}
    if spec is None:  # a device without a map: the rule's own DP number, or nothing
        if not rule.get("dp"):
            return None
        return resolved
    dp = spec_dp(spec, rule["code"])
    if dp is None:
        return None
    resolved["dp"] = dp
    resolved.pop("scale_auto", None)  # its spec tells its scale (the rule's own "scale" is for a device without one)
    entry = spec[dp]
    if entry["type"] == "integer":
        resolved.pop("scale", None)
        if entry.get("scale"):
            resolved["scale"] = 10 ** entry["scale"]
    if "map" in rule and entry["type"] == "enum" and entry.get("range"):
        resolved["map"] = {word: meant for word, meant in rule["map"].items() if word in entry["range"]}
    if rule.get("fault") is True and entry["type"] == "bitmap" and entry.get("label"):
        resolved["fault"] = entry["label"]  # its fault bits' names, as the device's map tells them
    if rule.get("flag"):
        if entry["type"] != "bitmap" or not set(rule["flag"]) & set(entry.get("label") or []):
            return None  # it has no such bit
        resolved["labels"] = entry["label"]
    if rule.get("write_code"):
        written = spec_dp(spec, rule["write_code"])
        if written is not None:
            resolved["write"] = written
    if resolved.get("map") == {} and "default" not in resolved:
        return None  # none of its words is this device's
    return resolved


def spec_range(spec, rule):
    """An integer DP's (min, max, step) in the catalogue's units (its spec divided by its scale), or None."""
    if not isinstance(rule, dict) or not spec or rule.get("dp") not in spec:
        return None
    entry = spec[rule["dp"]]
    if entry["type"] != "integer" or "min" not in entry or "max" not in entry:
        return None
    scale = rule.get("scale") if type(rule.get("scale")) in (int, float) else 1
    return entry["min"] / scale, entry["max"] / scale, (entry.get("step") or 1) / scale


UNITS = {"℃": "°C", "c": "°C", "C": "°C", "°c": "°C", "℉": "°F", "f": "°F", "F": "°F", "°f": "°F", "ug/m3": "µg/m³",
         "μg/m³": "µg/m³", "µg/m3": "µg/m³", "mg/m3": "mg/m³", "m3": "m³"}


def spec_unit(spec, rule):
    """An integer DP's unit as its map says it (℃ -> °C, ug/m3 -> µg/m³), or None."""
    if not isinstance(rule, dict) or not spec or rule.get("dp") not in spec:
        return None
    unit = spec[rule["dp"]].get("unit")
    return UNITS.get(unit, unit) if isinstance(unit, str) and unit.strip() else None


def auto_scaled(value):
    """A temperature a device without a map tells: 16-31 as it is, 160-310 in tenths (the two ways air conditioners
    and heaters count; a room's -20-50 °C is never 100 or more as a whole number)."""
    return type(value) in (int, float) and abs(value) >= 100


# ---- a light (Tuya "dj" bulbs, "dc" LED controllers) ----------------------------------------------------------
#
#   v2 (DP 20-26): 20 on, 21 mode (white / colour / scene / music), 22 brightness 10-1000, 23 white shade 0-1000
#   (warm to cold), 24 colour "hhhhssssvvvv" (hue 0-360, saturation and value 0-1000, hex), 26 countdown (s).
#   v1 (DP 1-5): 1 on, 2 mode, 3 brightness 25-255, 4 white shade 0-255, 5 colour "rrggbb0hhhssvv" (hue 0-360,
#   saturation and value 0-255). In colour mode the brightness is the colour's value; in white mode its own DP.
#   A light's rule in models.json: {"light": {"on": "20", "mode": "21", "bright": "22", "temp": "23", "colour": "24",
#   "format": "v2"}}.

WARM_K, COLD_K = 2700, 6500
LIGHT_RANGES = {"v2": {"bright": (10, 1000), "temp": (0, 1000), "sv": 1000}, "v1": {"bright": (25, 255), "temp": (0, 255), "sv": 255}}


def _decode_colour(text, form):
    """A light's colour DP -> (hue 0-360, saturation 0-1, value 0-1), or None."""
    try:
        if form == "v2" and isinstance(text, str) and len(text) == 12:
            return int(text[0:4], 16) % 361, min(1.0, int(text[4:8], 16) / 1000), min(1.0, int(text[8:12], 16) / 1000)
        if form == "v1" and isinstance(text, str) and len(text) == 14:
            return int(text[6:10], 16) % 361, int(text[10:12], 16) / 255, int(text[12:14], 16) / 255
    except ValueError:
        return None
    return None


def _encode_colour(hue, saturation, value, form):
    if form == "v2":
        return "%04x%04x%04x" % (round(hue) % 361, round(saturation * 1000), round(value * 1000))
    import colorsys
    red, green, blue = (round(part * 255) for part in colorsys.hsv_to_rgb(hue / 360, saturation, value))
    return "%02x%02x%02x%04x%02x%02x" % (red, green, blue, round(hue) % 361, round(saturation * 255), round(value * 255))


def _hex(hue, saturation):
    import colorsys
    red, green, blue = (round(part * 255) for part in colorsys.hsv_to_rgb(hue / 360, saturation, 1.0))
    return "#%02x%02x%02x" % (red, green, blue)


def light_modes(dps, rule):
    """What a light can do by the DPs it sends: ["rgb", "color_temp"], ["color_temp"], ["brightness"] or ["onoff"]."""
    modes = [mode for mode, dp in (("rgb", rule.get("colour")), ("color_temp", rule.get("temp"))) if dp and dps.get(dp) is not None]
    return modes or (["brightness"] if rule.get("bright") and dps.get(rule["bright"]) is not None else ["onoff"])


def light_state(dps, rule):
    """A light's state ({"on", "brightness", "color", "color_temp", "color_mode"}) from its DPs, or None."""
    if dps.get(rule["on"]) is None:
        return None
    form = rule.get("format", "v2")
    ranges = LIGHT_RANGES[form]
    state = {"on": dps.get(rule["on"])}
    colour = _decode_colour(dps.get(rule.get("colour")), form) if rule.get("colour") else None
    in_colour = dps.get(rule.get("mode")) == "colour" and colour is not None
    low, high = ranges["bright"]
    bright = dps.get(rule.get("bright"))
    if in_colour:
        state["brightness"] = max(1, min(100, round(colour[2] * 100)))
    elif type(bright) in (int, float):
        state["brightness"] = max(1, min(100, round((bright - low) / (high - low) * 99 + 1)))
    if colour is not None:
        state["color"] = _hex(colour[0], colour[1])
    temp = dps.get(rule.get("temp"))
    if type(temp) in (int, float):
        low, high = ranges["temp"]
        kelvin = WARM_K + (temp - low) / (high - low) * (COLD_K - WARM_K)
        state["color_temp"] = int(round(kelvin / 50) * 50)
    modes = light_modes(dps, rule)
    state["color_mode"] = "rgb" if in_colour else "color_temp" if "color_temp" in modes else modes[0]
    return state


def light_writes(values, dps, rule):
    """[(DP, value)] that make a light so ({"on", "brightness", "color", "color_temp"}), in order (the mode first)."""
    form = rule.get("format", "v2")
    ranges = LIGHT_RANGES[form]
    writes = []
    colour = _decode_colour(dps.get(rule.get("colour")), form) if rule.get("colour") else None
    in_colour = dps.get(rule.get("mode")) == "colour" and colour is not None
    if "color" in values:
        import colorsys
        red, green, blue = (int(values["color"][index:index + 2], 16) / 255 for index in (1, 3, 5))
        hue, saturation, _ = colorsys.rgb_to_hsv(red, green, blue)
        now = (light_state(dps, rule) or {}).get("brightness") or 100  # the colour keeps the light's brightness
        level = values.get("brightness", now) / 100
        writes += [(rule["mode"], "colour"), (rule["colour"], _encode_colour(hue * 360, saturation, level, form))]
    elif "color_temp" in values:
        low, high = ranges["temp"]
        share = (min(COLD_K, max(WARM_K, values["color_temp"])) - WARM_K) / (COLD_K - WARM_K)
        writes += [(rule["mode"], "white"), (rule["temp"], int(round(low + share * (high - low))))]
        if "brightness" in values:
            low, high = ranges["bright"]
            writes.append((rule["bright"], int(round(low + (values["brightness"] - 1) / 99 * (high - low)))))
    elif "brightness" in values:
        if in_colour:
            writes.append((rule["colour"], _encode_colour(colour[0], colour[1], values["brightness"] / 100, form)))
        else:
            low, high = ranges["bright"]
            writes.append((rule["bright"], int(round(low + (values["brightness"] - 1) / 99 * (high - low)))))
    if "on" in values:
        writes.insert(0, (rule["on"], values["on"]))
    return writes
