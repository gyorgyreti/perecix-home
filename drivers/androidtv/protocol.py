"""Android TV / Google TV: the messages and formats only (no sockets; tested on its own).

Protocol buffers for the remote (TCP 6466) and pairing (TCP 6467) messages, the Cast envelope (TCP 8009), the
pairing secret, the controller's certificate, and reading mDNS answers. The links themselves are in
connection.py.
"""

import datetime
import hashlib
import json
import struct

REMOTE_PORT, PAIRING_PORT, CAST_PORT = 6466, 6467, 8009
SERVICE_REMOTE, SERVICE_CAST = "_androidtvremote2._tcp.local", "_googlecast._tcp.local"
CLIENT_NAME = "Perecix Home"

# Android key codes of the remote keys the platform knows (TV_KEYS of the central).
KEYCODES = {
    "power": 26, "source": 178, "home": 3, "back": 4, "menu": 82, "exit": 3,
    "up": 19, "down": 20, "left": 21, "right": 22, "ok": 23,
    "vol_up": 24, "vol_down": 25, "mute": 164, "ch_up": 166, "ch_down": 167,
    "play": 126, "pause": 127, "stop": 86, "rewind": 89, "fast_forward": 90,
    **{"num_%d" % digit: 7 + digit for digit in range(10)},
    "assist": 219, "settings": 176, "info": 165, "guide": 172, "captions": 175, "search": 84, "all_apps": 284,
    "red": 183, "green": 184, "yellow": 185, "blue": 186, "audio_track": 222, "last_channel": 229,
    "play_pause": 85, "next": 87, "previous": 88, "teletext": 233,
}
KEY_WAKEUP, KEY_SLEEP = 224, 223
# Every Android key code by its name (KEYCODE_ without the prefix, lower case; a digit is "key_<n>"): the full
# remote of the protocol (0-304), for any key a TV or an app understands.
ANDROID_KEYCODES = {
    'unknown': 0,
    'soft_left': 1,
    'soft_right': 2,
    'home': 3,
    'back': 4,
    'call': 5,
    'endcall': 6,
    'key_0': 7,
    'key_1': 8,
    'key_2': 9,
    'key_3': 10,
    'key_4': 11,
    'key_5': 12,
    'key_6': 13,
    'key_7': 14,
    'key_8': 15,
    'key_9': 16,
    'star': 17,
    'pound': 18,
    'dpad_up': 19,
    'dpad_down': 20,
    'dpad_left': 21,
    'dpad_right': 22,
    'dpad_center': 23,
    'volume_up': 24,
    'volume_down': 25,
    'power': 26,
    'camera': 27,
    'clear': 28,
    'a': 29,
    'b': 30,
    'c': 31,
    'd': 32,
    'e': 33,
    'f': 34,
    'g': 35,
    'h': 36,
    'i': 37,
    'j': 38,
    'k': 39,
    'l': 40,
    'm': 41,
    'n': 42,
    'o': 43,
    'p': 44,
    'q': 45,
    'r': 46,
    's': 47,
    't': 48,
    'u': 49,
    'v': 50,
    'w': 51,
    'x': 52,
    'y': 53,
    'z': 54,
    'comma': 55,
    'period': 56,
    'alt_left': 57,
    'alt_right': 58,
    'shift_left': 59,
    'shift_right': 60,
    'tab': 61,
    'space': 62,
    'sym': 63,
    'explorer': 64,
    'envelope': 65,
    'enter': 66,
    'del': 67,
    'grave': 68,
    'minus': 69,
    'equals': 70,
    'left_bracket': 71,
    'right_bracket': 72,
    'backslash': 73,
    'semicolon': 74,
    'apostrophe': 75,
    'slash': 76,
    'at': 77,
    'num': 78,
    'headsethook': 79,
    'focus': 80,
    'plus': 81,
    'menu': 82,
    'notification': 83,
    'search': 84,
    'media_play_pause': 85,
    'media_stop': 86,
    'media_next': 87,
    'media_previous': 88,
    'media_rewind': 89,
    'media_fast_forward': 90,
    'mute': 91,
    'page_up': 92,
    'page_down': 93,
    'pictsymbols': 94,
    'switch_charset': 95,
    'button_a': 96,
    'button_b': 97,
    'button_c': 98,
    'button_x': 99,
    'button_y': 100,
    'button_z': 101,
    'button_l1': 102,
    'button_r1': 103,
    'button_l2': 104,
    'button_r2': 105,
    'button_thumbl': 106,
    'button_thumbr': 107,
    'button_start': 108,
    'button_select': 109,
    'button_mode': 110,
    'escape': 111,
    'forward_del': 112,
    'ctrl_left': 113,
    'ctrl_right': 114,
    'caps_lock': 115,
    'scroll_lock': 116,
    'meta_left': 117,
    'meta_right': 118,
    'function': 119,
    'sysrq': 120,
    'break': 121,
    'move_home': 122,
    'move_end': 123,
    'insert': 124,
    'forward': 125,
    'media_play': 126,
    'media_pause': 127,
    'media_close': 128,
    'media_eject': 129,
    'media_record': 130,
    'f1': 131,
    'f2': 132,
    'f3': 133,
    'f4': 134,
    'f5': 135,
    'f6': 136,
    'f7': 137,
    'f8': 138,
    'f9': 139,
    'f10': 140,
    'f11': 141,
    'f12': 142,
    'num_lock': 143,
    'numpad_0': 144,
    'numpad_1': 145,
    'numpad_2': 146,
    'numpad_3': 147,
    'numpad_4': 148,
    'numpad_5': 149,
    'numpad_6': 150,
    'numpad_7': 151,
    'numpad_8': 152,
    'numpad_9': 153,
    'numpad_divide': 154,
    'numpad_multiply': 155,
    'numpad_subtract': 156,
    'numpad_add': 157,
    'numpad_dot': 158,
    'numpad_comma': 159,
    'numpad_enter': 160,
    'numpad_equals': 161,
    'numpad_left_paren': 162,
    'numpad_right_paren': 163,
    'volume_mute': 164,
    'info': 165,
    'channel_up': 166,
    'channel_down': 167,
    'zoom_in': 168,
    'zoom_out': 169,
    'tv': 170,
    'window': 171,
    'guide': 172,
    'dvr': 173,
    'bookmark': 174,
    'captions': 175,
    'settings': 176,
    'tv_power': 177,
    'tv_input': 178,
    'stb_power': 179,
    'stb_input': 180,
    'avr_power': 181,
    'avr_input': 182,
    'prog_red': 183,
    'prog_green': 184,
    'prog_yellow': 185,
    'prog_blue': 186,
    'app_switch': 187,
    'button_1': 188,
    'button_2': 189,
    'button_3': 190,
    'button_4': 191,
    'button_5': 192,
    'button_6': 193,
    'button_7': 194,
    'button_8': 195,
    'button_9': 196,
    'button_10': 197,
    'button_11': 198,
    'button_12': 199,
    'button_13': 200,
    'button_14': 201,
    'button_15': 202,
    'button_16': 203,
    'language_switch': 204,
    'manner_mode': 205,
    'key_3d_mode': 206,
    'contacts': 207,
    'calendar': 208,
    'music': 209,
    'calculator': 210,
    'zenkaku_hankaku': 211,
    'eisu': 212,
    'muhenkan': 213,
    'henkan': 214,
    'katakana_hiragana': 215,
    'yen': 216,
    'ro': 217,
    'kana': 218,
    'assist': 219,
    'brightness_down': 220,
    'brightness_up': 221,
    'media_audio_track': 222,
    'sleep': 223,
    'wakeup': 224,
    'pairing': 225,
    'media_top_menu': 226,
    'key_11': 227,
    'key_12': 228,
    'last_channel': 229,
    'tv_data_service': 230,
    'voice_assist': 231,
    'tv_radio_service': 232,
    'tv_teletext': 233,
    'tv_number_entry': 234,
    'tv_terrestrial_analog': 235,
    'tv_terrestrial_digital': 236,
    'tv_satellite': 237,
    'tv_satellite_bs': 238,
    'tv_satellite_cs': 239,
    'tv_satellite_service': 240,
    'tv_network': 241,
    'tv_antenna_cable': 242,
    'tv_input_hdmi_1': 243,
    'tv_input_hdmi_2': 244,
    'tv_input_hdmi_3': 245,
    'tv_input_hdmi_4': 246,
    'tv_input_composite_1': 247,
    'tv_input_composite_2': 248,
    'tv_input_component_1': 249,
    'tv_input_component_2': 250,
    'tv_input_vga_1': 251,
    'tv_audio_description': 252,
    'tv_audio_description_mix_up': 253,
    'tv_audio_description_mix_down': 254,
    'tv_zoom_mode': 255,
    'tv_contents_menu': 256,
    'tv_media_context_menu': 257,
    'tv_timer_programming': 258,
    'help': 259,
    'navigate_previous': 260,
    'navigate_next': 261,
    'navigate_in': 262,
    'navigate_out': 263,
    'stem_primary': 264,
    'stem_1': 265,
    'stem_2': 266,
    'stem_3': 267,
    'dpad_up_left': 268,
    'dpad_down_left': 269,
    'dpad_up_right': 270,
    'dpad_down_right': 271,
    'media_skip_forward': 272,
    'media_skip_backward': 273,
    'media_step_forward': 274,
    'media_step_backward': 275,
    'soft_sleep': 276,
    'cut': 277,
    'copy': 278,
    'paste': 279,
    'system_navigation_up': 280,
    'system_navigation_down': 281,
    'system_navigation_left': 282,
    'system_navigation_right': 283,
    'all_apps': 284,
    'refresh': 285,
    'thumbs_up': 286,
    'thumbs_down': 287,
    'profile_switch': 288,
    'video_app_1': 289,
    'video_app_2': 290,
    'video_app_3': 291,
    'video_app_4': 292,
    'video_app_5': 293,
    'video_app_6': 294,
    'video_app_7': 295,
    'video_app_8': 296,
    'featured_app_1': 297,
    'featured_app_2': 298,
    'featured_app_3': 299,
    'featured_app_4': 300,
    'demo_app_1': 301,
    'demo_app_2': 302,
    'demo_app_3': 303,
    'demo_app_4': 304,
}
DIRECTIONS = {"start_long": 1, "end_long": 2, "short": 3}  # a key pressed down, released, or tapped


def key_code(name):
    """A key's code by our name (KEYCODES) or Android's (ANDROID_KEYCODES, with or without KEYCODE_); None if unknown.
    With KEYCODE_ it is always Android's ("KEYCODE_MUTE" is the microphone, 91; our "mute" is the sound, 164)."""
    if not isinstance(name, str):
        return None
    name = name.strip().lower()
    android = name.startswith("keycode_")
    name = name[8:] if android else name
    if name in KEYCODES and not android:
        return KEYCODES[name]
    return ANDROID_KEYCODES.get("key_" + name if name.isdigit() else name, ANDROID_KEYCODES.get("key_" + name))


def app_link(app):
    """A package name -> its launch link (market://launch?id=...); a link with a scheme (https://, plex://) as it is."""
    app = (app or "").strip()
    return app if "://" in app or app.startswith(("intent:", "market:")) else "market://launch?id=" + app
# Apps started with one tap (deep links the remote protocol opens).
APPS = {
    "youtube": "https://www.youtube.com",
    "netflix": "https://www.netflix.com/title",
    "plex": "market://launch?id=com.plexapp.android",
    "spotify": "market://launch?id=com.spotify.tv.android",
}
# Package -> name for the app in front (the remote protocol tells the package; Cast tells a name, when it knows).
APP_NAMES = {
    "com.google.android.youtube.tv": "YouTube", "com.netflix.ninja": "Netflix", "com.plexapp.android": "Plex",
    "com.spotify.tv.android": "Spotify", "com.amazon.amazonvideo.livingroom": "Prime Video",
    "com.disney.disneyplus": "Disney+", "com.hbo.hbonow": "Max", "com.wbd.stream": "Max",
    "com.google.android.tvlauncher": None, "com.google.android.apps.tv.launcherx": None,
    "com.android.tv.settings": "Settings", "com.google.android.katniss": "Google Assistant",
}


# ---- protocol buffers, just what these messages need ----------------------------------------------------

def _varint(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def encode(message):
    """{field number: int | bool | str | bytes | dict | list} -> protobuf bytes (fields in number order)."""
    out = bytearray()
    for number in sorted(message):
        values = message[number] if isinstance(message[number], list) else [message[number]]
        for value in values:
            if isinstance(value, bool) or isinstance(value, int):
                out += _varint(number << 3) + _varint(int(value))
            else:
                data = encode(value) if isinstance(value, dict) else value.encode("utf-8") if isinstance(value, str) else value
                out += _varint(number << 3 | 2) + _varint(len(data)) + data
    return bytes(out)


def _read_varint(data, offset):
    result = shift = 0
    while True:
        byte = data[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, offset
        shift += 7


def decode(data):
    """protobuf bytes -> {field number: [int | bytes]} (nested messages stay bytes; decode them when needed)."""
    fields, offset = {}, 0
    while offset < len(data):
        tag, offset = _read_varint(data, offset)
        number, kind = tag >> 3, tag & 7
        if kind == 0:
            value, offset = _read_varint(data, offset)
        elif kind == 2:
            length, offset = _read_varint(data, offset)
            value, offset = data[offset:offset + length], offset + length
        elif kind == 5:
            value, offset = data[offset:offset + 4], offset + 4
        elif kind == 1:
            value, offset = data[offset:offset + 8], offset + 8
        else:
            raise ValueError("unknown protobuf wire type %d" % kind)
        fields.setdefault(number, []).append(value)
    return fields


def _first(fields, number, default=None):
    return fields.get(number, [default])[0]


def _text(value):
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else None


def device_info(configure):
    """What the TV tells of itself in its remote_configure (ATV-17): its RemoteDeviceInfo (field 2) has the model (1),
    the vendor (2) and the remote service's version (6). {"manufacturer", "model", "sw_version"}, each None when
    not told; None when nothing is."""
    device = decode(_first(decode(configure), 2, b""))
    told = {name: (_text(_first(device, number)) or "").strip()[:100] or None
            for name, number in (("manufacturer", 2), ("model", 1), ("sw_version", 6))}
    return told if any(told.values()) else None


# ---- the controller's certificate ---------------------------------------------------------------------

def new_certificate():
    """A self-signed RSA certificate (the protocol's code check uses its modulus): (certificate PEM, key PEM)."""
    # The certificate library is imported where it is used: the simulated TV and the editor in the browser need none.
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "atvremote"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "George Home")])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                   .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                   .not_valid_after(now + datetime.timedelta(days=3650)).sign(key, hashes.SHA256()))
    return (certificate.public_bytes(serialization.Encoding.PEM).decode("ascii"),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                              serialization.NoEncryption()).decode("ascii"))


def valid_credentials(credentials):
    if not isinstance(credentials, dict) or not all(isinstance(credentials.get(name), str) and 100 < len(credentials[name]) < 5000
                                                    for name in ("cert", "key")):
        return False
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    try:
        x509.load_pem_x509_certificate(credentials["cert"].encode("ascii"))
        serialization.load_pem_private_key(credentials["key"].encode("ascii"), password=None)
        return True
    except (ValueError, TypeError):
        return False


# ---- pairing ------------------------------------------------------------------------------------------

# PairingMessage fields and values.
P_VERSION, P_STATUS, P_REQUEST, P_REQUEST_ACK, P_OPTION, P_CONFIG, P_CONFIG_ACK, P_SECRET, P_SECRET_ACK = 1, 2, 10, 11, 20, 30, 31, 40, 41
STATUS_OK, STATUS_BAD_SECRET = 200, 402
ENCODING_HEX, ROLE_INPUT = 3, 1


def _hex_bytes(number):
    text = "%X" % number
    return bytes.fromhex(text if len(text) % 2 == 0 else "0" + text)


def pairing_secret(client, server, code):
    """SHA-256 of both certificates' RSA modulus and exponent and the code's last 4 characters."""
    digest = hashlib.sha256()
    for certificate in (client, server):
        numbers = certificate.public_key().public_numbers()
        digest.update(_hex_bytes(numbers.n))
        digest.update(_hex_bytes(numbers.e))
    digest.update(bytes.fromhex(code[2:]))
    return digest.digest()


# ---- the remote connection ------------------------------------------------------------------------------

# RemoteMessage fields.
R_CONFIGURE, R_SET_ACTIVE, R_ERROR, R_PING, R_PONG, R_KEY = 1, 2, 3, 8, 9, 10
R_IME_KEY, R_START, R_VOLUME, R_APP_LINK = 20, 40, 50, 90
R_IME_EDIT, R_IME_SHOW = 21, 22  # a text field's edits, and the TV asking for text (its counters)
FEATURES = 622  # ping, key, IME, power, volume, app link
DIRECTION_SHORT = 3


# ---- Cast (no pairing) ----------------------------------------------------------------------------------

def _cast_message(namespace, payload, destination="receiver-0"):
    body = encode({1: 0, 2: "sender-gh", 3: destination, 4: namespace, 5: 0, 6: json.dumps(payload)})
    return struct.pack(">I", len(body)) + body








def _tvs(records):
    by_ip = {}
    for ip, name, kind, value in records:
        entry = by_ip.setdefault(ip, {"ip": ip, "remote": None, "cast": None, "txt": {}, "port": REMOTE_PORT})
        if kind == "PTR" and name == SERVICE_REMOTE:
            entry["remote"] = value
        elif kind == "PTR" and name == SERVICE_CAST:
            entry["cast"] = value
        elif kind == "SRV" and name.endswith(SERVICE_REMOTE):
            entry["port"] = value[0]
        elif kind == "TXT" and name.endswith(SERVICE_CAST):
            entry["txt"].update(value)
    tvs = []
    for entry in by_ip.values():
        if not entry["remote"]:
            continue  # a Cast speaker or a Chromecast without the remote service: not a TV this driver handles
        txt = entry["txt"]
        name = txt.get("fn") or entry["remote"][:-len(SERVICE_REMOTE) - 1]
        address = txt.get("id") or hashlib.sha256(entry["remote"].encode("utf-8")).hexdigest()[:32]
        tvs.append({"address": address.lower(), "ip": entry["ip"], "name": name, "model": txt.get("md") or None,
                    "port": entry["port"]})
    return tvs


def valid_address(address):
    return isinstance(address, str) and 8 <= len(address) <= 64 and all(char in "0123456789abcdef" for char in address)


# mDNS lives in the common core now; these names stay for the callers of this driver.
# Used by the driver's other modules through this one (drivers/androidtv/__init__.py).
from drivers._core.mdns import dns_name as _dns_name  # noqa: E402,F401
from drivers._core.mdns import parse as _parse_mdns  # noqa: E402,F401
from drivers._core.mdns import question as _query  # noqa: E402,F401
