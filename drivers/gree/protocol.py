"""Gree Wi-Fi air conditioners (Gree, Cooper&Hunter and other Gree-made units): the local protocol (no I/O).

The unit listens on UDP port 7000. Every message is JSON; the payload ("pack") is a JSON object encrypted with AES
and base64-coded. Before binding, the unit's generic key is used; `bind` gives the unit's own key, which every later
request uses. Two kinds of firmware exist: the older one encrypts with AES-ECB (PKCS#7 padding), the newer one
(module firmware from about V1.21) with AES-GCM: a fixed IV and associated data, and a "tag" field beside the pack.

    scan   {"t": "scan"}                         -> pack {"t": "dev", "mac", "name", "model", "ver", ...}
    bind   pack {"mac", "t": "bind", "uid": 0}   -> pack {"t": "bindok", "key"}
    status pack {"cols": [...], "mac", "t": "status"} -> pack {"t": "dat", "cols": [...], "dat": [...]}
    cmd    pack {"opt": [...], "p": [...], "t": "cmd"} -> pack {"t": "res", "opt": [...], "p"/"val": [...]}

The values: Pow 0/1; Mod 0 auto, 1 cool, 2 dry, 3 fan, 4 heat; SetTem the target in °C (TemUn 0 = Celsius);
WdSpd 0 auto, 1-5 (low..high); Tur turbo, Quiet quiet; TemSen the room temperature (most units add 40 to it);
SwUpDn the vertical louvres (0 the unit's default, 1 full swing, 2-6 fixed top..bottom, 7-11 swinging in a band
top..bottom); SwingLfRig the horizontal louvres (0 default, 1 full swing, 2-6 fixed left..right).
The presets (one at a time, as Home Assistant): SvSt eco, StHt the 8 °C frost guard heating, Tur turbo, sleep
(SwhSlp and SlpMod together). The switches: Lig the panel light, Quiet (2 on, 0 off; any non-zero read is on), Air
fresh air, Blo X-Fan (dries the coil after cooling), Health the ioniser.
"""

import base64
import json

PORT = 7000
GENERIC_KEY_ECB = b"a3K8Bx%2r8Y7#xDh"
GENERIC_KEY_GCM = b"{yxAHAY_Lm6pbC/<"
GCM_IV = bytes.fromhex("5440784449675a516c5e6313")
GCM_AAD = b"qualcomm-test"

COLUMNS = ["Pow", "Mod", "SetTem", "WdSpd", "TemSen", "TemUn", "Tur", "Quiet", "SwUpDn", "SwingLfRig", "SvSt", "StHt",
           "SwhSlp", "SlpMod", "Lig", "Air", "Blo", "Health"]
MODES = {0: "auto", 1: "cool", 2: "dry", 3: "fan_only", 4: "heat"}
MODE_LIST = ["off", "auto", "cool", "dry", "fan_only", "heat"]  # "off": the unit is switched off (Pow 0)
FANS = {0: "auto", 1: "low", 2: "medium_low", 3: "medium", 4: "medium_high", 5: "high"}
FAN_LIST = ["auto", "low", "medium_low", "medium", "medium_high", "high"]
PRESETS = ["none", "eco", "away", "boost", "sleep"]  # Home Assistant's names: away is the 8 °C frost guard
PRESET_COLUMNS = {"eco": ("SvSt",), "away": ("StHt",), "boost": ("Tur",), "sleep": ("SwhSlp", "SlpMod")}
SWITCHES = {"display_light": "Lig", "quiet": "Quiet", "fresh_air": "Air", "xfan": "Blo", "ionizer": "Health"}
MIN_TEMPERATURE, MAX_TEMPERATURE = 16, 30
# The louvres, by their column value (the list index).
VERTICAL_SWING = ["default", "full_swing", "fixed_upper", "fixed_upper_middle", "fixed_middle", "fixed_lower_middle",
                  "fixed_lower", "swing_upper", "swing_upper_middle", "swing_middle", "swing_lower_middle", "swing_lower"]
HORIZONTAL_SWING = ["default", "full_swing", "left", "left_center", "center", "right_center", "right"]
SCAN = b'{"t":"scan"}'  # who is there: every unit on the network answers (the discovery broadcasts it)


def _aes():
    # Imported here: what needs no encryption (the editor in the browser) runs without it.
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    return Cipher, algorithms, modes


def _key(key):
    return key.encode("ascii") if isinstance(key, str) else bytes(key)


def encrypt(key, message, gcm=False):
    """A message (dict) -> (pack, tag): base64 texts; tag is None on the older (ECB) firmware."""
    data = json.dumps(message, separators=(",", ":")).encode("utf-8")
    if gcm:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        sealed = AESGCM(_key(key)).encrypt(GCM_IV, data, GCM_AAD)
        return base64.b64encode(sealed[:-16]).decode("ascii"), base64.b64encode(sealed[-16:]).decode("ascii")
    Cipher, algorithms, modes = _aes()
    pad = 16 - len(data) % 16
    encryptor = Cipher(algorithms.AES(_key(key)), modes.ECB()).encryptor()
    return base64.b64encode(encryptor.update(data + bytes([pad]) * pad) + encryptor.finalize()).decode("ascii"), None


def decrypt(key, pack, tag=None):
    """A pack (base64) -> its message (dict); ValueError when it cannot be read with this key."""
    try:
        data = base64.b64decode(pack)
        if tag is not None:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            plain = AESGCM(_key(key)).decrypt(GCM_IV, data + base64.b64decode(tag), GCM_AAD)
        else:
            if not data or len(data) % 16:
                raise ValueError("not whole AES blocks")
            Cipher, algorithms, modes = _aes()
            decryptor = Cipher(algorithms.AES(_key(key)), modes.ECB()).decryptor()
            plain = decryptor.update(data) + decryptor.finalize()
            pad = plain[-1]
            # Some units pad with zeros or spaces instead of PKCS#7: the JSON ends at the last "}".
            plain = plain[:-pad] if 1 <= pad <= 16 and plain[-pad:] == bytes([pad]) * pad else plain.rstrip(b"\x00 ")
        message = json.loads(plain.decode("utf-8"))
    except ValueError:
        raise
    except Exception as error:  # a wrong key: bad tag, bad padding, not text
        raise ValueError("cannot read the pack: %s" % type(error).__name__)
    if not isinstance(message, dict):
        raise ValueError("not a message")
    return message


def wrap(mac, key, message, gcm=False, bind=False):
    """The envelope of an encrypted request to the unit (i = 1 while binding)."""
    pack, tag = encrypt(key, message, gcm)
    envelope = {"cid": "app", "i": 1 if bind else 0, "t": "pack", "uid": 0, "tcid": mac or "", "pack": pack}
    if tag is not None:
        envelope["tag"] = tag
    return envelope


def unwrap(key, envelope):
    """A unit's reply envelope -> its message; ValueError when it is not one or cannot be read."""
    if not isinstance(envelope, dict) or envelope.get("t") != "pack" or not isinstance(envelope.get("pack"), str):
        raise ValueError("not a pack")
    return decrypt(key, envelope["pack"], envelope.get("tag"))


def generic_key(gcm):
    return GENERIC_KEY_GCM if gcm else GENERIC_KEY_ECB


def read_scan(envelope):
    """A reply to scan -> {"mac", "name", "model", "firmware", "gcm"} (the firmware's encryption from the reply).
    ValueError when it is not a Gree unit's answer."""
    gcm = isinstance(envelope, dict) and "tag" in envelope
    message = unwrap(generic_key(gcm), envelope)
    mac = message.get("mac") or message.get("cid")
    if message.get("t") != "dev" or not valid_mac(mac):
        raise ValueError("not a Gree unit")
    return {"mac": mac.lower(), "name": str(message.get("name") or "")[:80] or None,
            "model": str(message.get("model") or message.get("series") or "")[:80] or None,
            "firmware": str(message.get("ver") or message.get("hid") or "")[:40] or None, "gcm": gcm}


def valid_mac(value):
    return isinstance(value, str) and len(value) == 12 and all(char in "0123456789abcdefABCDEF" for char in value)


def bind_request(mac, gcm):
    return wrap(mac, generic_key(gcm), {"mac": mac, "t": "bind", "uid": 0}, gcm, bind=True)


def read_bind(envelope, gcm):
    """A reply to bind -> the unit's own key; ValueError when it was refused."""
    message = unwrap(generic_key(gcm), envelope)
    key = message.get("key")
    if message.get("t") != "bindok" or not isinstance(key, str) or len(key) != 16:
        raise ValueError("the unit did not bind")
    return key


def status_message(mac):
    return {"cols": COLUMNS, "mac": mac, "t": "status"}


def read_status(message):
    """A reply to status (decrypted) -> {column: value}."""
    if message.get("t") != "dat" or not isinstance(message.get("cols"), list) or not isinstance(message.get("dat"), list):
        raise ValueError("not a status")
    return dict(zip(message["cols"], message["dat"]))


def command_message(columns):
    return {"opt": list(columns), "p": list(columns.values()), "t": "cmd"}


def read_command(message):
    """A reply to cmd (decrypted) -> {column: value} as the unit took it."""
    values = message.get("p") if isinstance(message.get("p"), list) else message.get("val")
    if message.get("t") != "res" or not isinstance(message.get("opt"), list) or not isinstance(values, list):
        raise ValueError("not an answer to the command")
    return dict(zip(message["opt"], values))


# ---- the climate capability ------------------------------------------------------------------------------

def room_temperature(value):
    """TemSen: most units send the room temperature + 40; a value that is plausible as it is stays."""
    if not isinstance(value, (int, float)) or value <= 0:
        return None
    return value - 40 if value > 60 else value


def climate_state(columns):
    """The unit's columns -> the climate capability's state."""
    on = columns.get("Pow") == 1
    fan = FANS.get(columns.get("WdSpd"), "auto")
    target = columns.get("SetTem")
    return {"on": on, "mode": MODES.get(columns.get("Mod"), "auto") if on else "off",
            "target_temperature": target if isinstance(target, (int, float)) else None,
            "current_temperature": room_temperature(columns.get("TemSen")), "fan_mode": fan,
            "swing_mode": _listed(VERTICAL_SWING, columns.get("SwUpDn")),
            "swing_horizontal_mode": _listed(HORIZONTAL_SWING, columns.get("SwingLfRig")),
            "preset_mode": preset(columns),
            **{name: (None if columns.get(column) is None else columns[column] != 0) for name, column in SWITCHES.items()}}


UNITS = {0: "celsius", 1: "fahrenheit"}  # TemUn: the unit's display, °C or °F (the protocol's values stay °C)


def unit_state(columns):
    """The unit's display unit (GREE-18) as the enum's state."""
    return {"value": UNITS.get(columns.get("TemUn"))}


def unit_command(values):
    return {"TemUn": next(number for number, name in UNITS.items() if name == values["value"])}


def preset(columns):
    """The preset on (in Home Assistant's order when several are: frost guard, eco, sleep, turbo); None when the unit
    reports none of their columns."""
    if not any(column in columns for names in PRESET_COLUMNS.values() for column in names):
        return None
    for name in ("away", "eco", "sleep", "boost"):
        if columns.get(PRESET_COLUMNS[name][0]) == 1:
            return name
    return "none"


def _listed(names, value):
    """A louvre column -> its name; None when the unit has no such column (no such louvres); an unknown value
    (another firmware's position) reads as the default."""
    if value is None:
        return None
    return names[value] if isinstance(value, int) and 0 <= value < len(names) else "default"


def climate_command(values):
    """A capability `set` (checked by the catalogue) -> the columns to send."""
    columns = {}
    if "on" in values:
        columns["Pow"] = 1 if values["on"] else 0  # switched on: the unit's own last mode
    if "mode" in values:
        if values["mode"] == "off":
            columns["Pow"] = 0
        else:
            columns["Pow"] = 1
            columns["Mod"] = next(number for number, name in MODES.items() if name == values["mode"])
    if "target_temperature" in values:
        # Always in °C (TemUn only says what the unit's own display shows: GREE-18): its display is left as it is.
        columns["SetTem"] = int(round(min(MAX_TEMPERATURE, max(MIN_TEMPERATURE, values["target_temperature"]))))
    if "fan_mode" in values:
        columns["WdSpd"] = next(number for number, name in FANS.items() if name == values["fan_mode"])
    if "preset_mode" in values:  # one at a time: the others off
        for name, names in PRESET_COLUMNS.items():
            for column in names:
                columns[column] = 1 if values["preset_mode"] == name else 0
    for name, column in SWITCHES.items():
        if name in values:
            columns[column] = (2 if column == "Quiet" else 1) if values[name] else 0
    if "swing_mode" in values:
        columns["SwUpDn"] = VERTICAL_SWING.index(values["swing_mode"])
    if "swing_horizontal_mode" in values:
        columns["SwingLfRig"] = HORIZONTAL_SWING.index(values["swing_horizontal_mode"])
    return columns
