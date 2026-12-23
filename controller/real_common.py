"""What the parts of RealDevices (controller/real_devices.py and its mixins) share: the timings, the drivers' groups,
a device record's checks."""

import hashlib
import json
import os
import re
from pathlib import Path

from controller import simulated_devices
from drivers import androidtv, triones, tuya
from drivers._core import registry
from drivers._core.camera import camera_key

POLL_SECONDS = 5
EXTENDER_SECONDS = 300  # a Range Extender's clients are looked for this often
# The battery Shelly devices open a WebSocket to the controller on this port when they wake up.
SHELLY_WS_PORT = int(os.environ.get("GEORGE_HOME_SHELLY_WS_PORT", "8789"))
# Unanswered polls before a device counts as offline (one may be lost when the plug is busy).
OFFLINE_AFTER = 2
# Heard within this: "visible now"; earlier: "seen before". Tuya devices announce themselves about every
# 5 seconds, so this is 3-4 missed announcements (an unplugged device moves on within about half a minute).
VISIBLE_SECONDS = 20
# A fresh listen (the Refresh button): a bit longer than the announcement interval.
MAX_LISTEN_SECONDS = 10
# A waiting device is tried at most this often while it keeps announcing itself.
VERIFY_SECONDS = 30
SIGHTING_WRITE_SECONDS = 60
# Tuya categories this controller can manage (plugs and switches); others are listed as not supported yet.
# Tuya categories the driver's model table knows: plugs, strips and switches, lights, sensors, covers, thermostats,
# fans, humidifiers, air conditioners, heaters, dehumidifiers, air purifiers (models.json "category").
SUPPORTED_CATEGORIES = {"cz", "pc", "kg", "tdq", "dj", "dd", "dc", "xdd", "fwd", "tyndj", "gyd", "wsdcg", "mcs", "pir",
                        "ywbj", "sj", "cl", "clkg", "wk", "fs", "fsd", "jsq", "kt", "qn", "cs", "kj"}
# A Tuya category whose device has a view of its own kind (an air conditioner's: the climate panel); any other is a
# "switch" (its channel model shown as everywhere).
TUYA_KINDS = {"kt": "climate", "qn": "climate"}


def tuya_kind(category):
    return TUYA_KINDS.get(category, "switch")


SCENES_ADDRESS = "tuyaappscenes"  # the Tuya app's scenes as a device (through the kept cloud account)
OTHER_TUYA_CATEGORIES = SUPPORTED_CATEGORIES - {"cz", "pc", "kg", "tdq"}  # more than a plug or a switch
MAX_IMPORT = 500
# Android TVs are looked for in the background this often (one mDNS question; TVs do not announce themselves).
TV_FIND_SECONDS = 30
TV_VISIBLE_SECONDS = 3 * TV_FIND_SECONDS
# A started pairing (the code on the TV) is kept this long for the code to be typed in.
PAIRING_SECONDS = 600
TV_VERSION = "atv2"
# Drivers whose real devices go only through the driver host (their own channel model, found by the shared
# discovery, added with one click, their state pushed by the driver): the newer standard drivers, and every
# contributed driver found on the disk (drivers/_core/registry.py), with the kind its models give.
CONTRIBUTED = registry.contributed()
STANDARD_DRIVERS = {"cast": "media_player", "hue": "lamp", "shelly": "switch", "ecowitt": "weather_station",
                    "gree": "climate", "mamaroo": "baby_swing", "itag": "key_finder", **CONTRIBUTED}
# Standard drivers whose devices are reached over Bluetooth (their address: a MAC, or the system's own UUID on macOS).
BLUETOOTH_DRIVERS = {"mamaroo", "itag"}
BLUETOOTH_ADDRESS = re.compile(r"([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}|[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}")


BUILTIN_MANUAL = ("ecowitt", "gree")  # the built-in drivers added by address (their pairing may give their own id)


def manual_drivers():
    """Added by the address the user types (no discovery of their own): an Ecowitt gateway, every contributed driver."""
    return (*BUILTIN_MANUAL, *CONTRIBUTED)


def named_address(driver):
    """Whose address is a name or an IP (registry.ADDRESS), not a hex id: Shelly (its mDNS name), the manual ones."""
    return driver == "shelly" or driver in manual_drivers()


# Pairing steps a standard driver may ask next that need nothing from the user: taken at once with what the
# previous step gave (Shelly: the relays keep their own names; an admin renames them later).
NEW_IP_HEARD_SECONDS = 3  # a simulated device that got a new IP address is heard there this much later
# The pairing failures told to the user as they are (the others: "unsupported_device"); a maker's account may ask
# for the code it sent (verify_code), a captcha first, or not hold the device at all.
PAIRING_ERRORS = ("unreachable", "timeout", "auth_failed", "verify_code", "captcha_needed", "not_in_account")
AUTO_STEPS = {"choose_channels": {"channel_names": {}}}
# How a device is reached, by driver (its settings show it).
PROTOCOLS = {"triones": "bluetooth_le", "cast": "google_cast", "hue": "hue_bridge", "shelly": "shelly_local",
             "ecowitt": "ecowitt_local", "gree": "gree_local", "tuya": "tuya_local",
             "mamaroo": "bluetooth_le", "itag": "bluetooth_le", "tapo": "tapo_local"}
# Standard drivers whose pairing gives a secret the controller keeps (the record's key), e.g. a Hue application key.
KEYED_DRIVERS = {"hue", "gree"}
# Drivers whose devices are bound to the maker's account (manifest "account", e.g. TP-Link ID): the account is
# asked for when a device refuses to be added without it, kept as the record's key, and given anew in the device's
# settings when its password changed.
ACCOUNT_DRIVERS = {driver_id for driver_id in CONTRIBUTED if registry.manifest(driver_id).get("account")}
# A simulated device logged out of its account (an empty key would give it its mock's account again).
LOGGED_OUT = '{"username":"","password":""}'


def account_name(key):
    """The account's user name (lower case) in a device's key ({"username", "password"}), else None."""
    try:
        account = json.loads(key) if isinstance(key, str) and key.startswith("{") else None
    except ValueError:
        return None
    name = account.get("username") if isinstance(account, dict) else None
    return name.strip().lower() if isinstance(name, str) and name.strip() else None


def logged_out(key):
    """Whether a device's key is a logged-out account's (no user name, no password)."""
    try:
        account = json.loads(key) if isinstance(key, str) and key.startswith("{") else None
    except ValueError:
        return False
    return isinstance(account, dict) and not account.get("username") and not account.get("password")


# Standard drivers whose devices may have a secret (a Shelly's password, an account): kept when given, not required.
OPTIONAL_KEY_DRIVERS = {"shelly", *ACCOUNT_DRIVERS}
# Bluetooth LED controllers: looked for this often; heard within BLE_VISIBLE_SECONDS = in range.
BLE_FIND_SECONDS = 60
BLE_VISIBLE_SECONDS = 180


# A captcha's picture as a data URL: at most this long (a maker's is a few kB).
CAPTCHA_LIMIT = 280_000


class DeviceError(Exception):
    """A refused request: its HTTP status, its code and, for an account's check, a hint for the user (a maker's
    {"sent_to": where its code went} or {"captcha": its picture as a data URL}, see pairing_hint)."""

    def __init__(self, status, code, hint=None):
        super().__init__(code)
        self.status, self.code, self.hint = status, code, hint

    def reply(self):
        return {"ok": False, "status": self.status, "error": self.code, **({"hint": self.hint} if self.hint else {})}


def pairing_hint(step):
    """A failed pairing step's hint for the user (a driver's {"hint": ...}), see clean_hint."""
    return clean_hint(step.data.get("hint") if isinstance(step.data, dict) else None)


def clean_hint(hint):
    """A refusal's hint as it may go on (the central checks it again): the masked address a maker sent its code to
    (at most 80 characters) or a captcha's picture (an image data URL); anything else -> None."""
    if not isinstance(hint, dict):
        return None
    if isinstance(hint.get("sent_to"), str) and len(hint["sent_to"]) <= 80:
        return {"sent_to": hint["sent_to"]}
    captcha = hint.get("captcha")
    if isinstance(captcha, str) and captcha.startswith("data:image/") and len(captcha) <= CAPTCHA_LIMIT:
        return {"captcha": captcha}
    return None


def registry_path(config_path, config, edge_id):
    state_dir = Path(config_path).resolve().parent / config.get("mock_state_dir", "mock-state")
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / ("devices-%s.sqlite3" % hashlib.sha256(edge_id.encode("utf-8")).hexdigest()[:16])


def clean_name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80 \
            or any(ord(char) < 32 for char in value):
        raise DeviceError(400, "invalid_name")
    return value.strip()


def clean_record(record):
    """A device as it moves between controllers (through the central): only known fields, checked."""
    if isinstance(record, dict) and record.get("simulated") is True:
        driver = record.get("driver")
        try:
            extra = simulated_devices.clean_extra(driver, record.get("extra"))
        except ValueError:
            raise DeviceError(400, "invalid_record")
        if driver not in simulated_devices.KINDS or not isinstance(record.get("id"), str) \
                or not re.fullmatch(r"d-[0-9a-f]{12}", record["id"]) \
                or not isinstance(record.get("address"), str) or not simulated_devices.ADDRESS.fullmatch(record["address"]) \
                or record.get("kind") != simulated_devices.KINDS[driver] or type(record.get("protected", False)) is not bool:
            raise DeviceError(400, "invalid_record")
        return {"id": record["id"], "name": clean_name(record.get("name")), "kind": record["kind"], "driver": driver,
                "address": record["address"], "ip": "", "version": "sim",
                "key": record["key"] if isinstance(record.get("key"), str) and len(record["key"]) <= 200 else "",
                "protected": record.get("protected", False), "product": str(record.get("product") or "")[:80] or None,
                "simulated": True, "extra": extra}
    if isinstance(record, dict) and record.get("driver") == androidtv.DRIVER:
        try:
            credentials = json.loads(record.get("key") or "")
        except (TypeError, ValueError):
            credentials = None
        if not isinstance(record.get("id"), str) or not re.fullmatch(r"d-[0-9a-f]{12}", record["id"]) \
                or not androidtv.valid_address(record.get("address")) or not androidtv.valid_credentials(credentials) \
                or record.get("kind") != "tv" or not isinstance(record.get("ip"), str) or len(record["ip"]) > 45 \
                or type(record.get("protected", False)) is not bool:
            raise DeviceError(400, "invalid_record")
        return {"id": record["id"], "name": clean_name(record.get("name")), "kind": "tv", "driver": androidtv.DRIVER,
                "address": record["address"], "ip": record["ip"], "version": TV_VERSION, "key": record["key"],
                "protected": record.get("protected", False), "product": str(record.get("product") or "")[:80] or None}
    if isinstance(record, dict) and record.get("driver") in STANDARD_DRIVERS:
        driver = record["driver"]
        try:
            extra = simulated_devices.clean_extra(driver, record.get("extra"))
        except ValueError:
            raise DeviceError(400, "invalid_record")
        # A contributed driver's address is what the user typed (registry.valid_address); the built-in ones' are ids.
        address_ok = registry.valid_address if named_address(driver) else BLUETOOTH_ADDRESS.fullmatch \
            if driver in BLUETOOTH_DRIVERS else re.compile(r"[0-9a-f]{16}|[0-9a-f]{32}").fullmatch
        if not isinstance(record.get("id"), str) or not re.fullmatch(r"d-[0-9a-f]{12}", record["id"]) \
                or not isinstance(record.get("address"), str) or not address_ok(record["address"]) \
                or record.get("kind") != STANDARD_DRIVERS[driver] or not isinstance(record.get("ip"), str) \
                or not 0 < len(record["ip"]) <= (128 if named_address(driver) else 51) or type(record.get("protected", False)) is not bool:
            raise DeviceError(400, "invalid_record")
        # A secret the pairing gave (a Hue application key; a contributed driver's, when its pairing gives one).
        key = (record.get("key") or "") if driver in KEYED_DRIVERS or driver in CONTRIBUTED or driver in OPTIONAL_KEY_DRIVERS else ""
        if not isinstance(key, str) or len(key) > 200 or (driver in KEYED_DRIVERS and not key):
            raise DeviceError(400, "invalid_record")
        return {"id": record["id"], "name": clean_name(record.get("name")), "kind": record["kind"], "driver": driver,
                "address": record["address"], "ip": record["ip"], "version": driver, "key": key,
                "protected": record.get("protected", False), "product": str(record.get("product") or "")[:80] or None,
                "extra": extra}
    if isinstance(record, dict) and record.get("driver") == triones.DRIVER:
        if not isinstance(record.get("id"), str) or not re.fullmatch(r"d-[0-9a-f]{12}", record["id"]) \
                or not isinstance(record.get("address"), str) or not 6 <= len(record["address"]) <= 64 \
                or record.get("kind") != "lamp" or type(record.get("protected", False)) is not bool:
            raise DeviceError(400, "invalid_record")
        return {"id": record["id"], "name": clean_name(record.get("name")), "kind": "lamp", "driver": triones.DRIVER,
                "address": record["address"], "ip": "", "version": "ble", "key": "",
                "protected": record.get("protected", False), "product": str(record.get("product") or "")[:80] or None}
    if not isinstance(record, dict) or record.get("driver") != tuya.DRIVER:
        raise DeviceError(400, "invalid_record")
    if not isinstance(record.get("id"), str) or not re.fullmatch(r"d-[0-9a-f]{12}", record["id"]) \
            or not tuya.valid_address(record.get("address")) or not tuya.valid_key(record.get("key")) \
            or record.get("kind") != "switch" or record.get("version") not in tuya.VERSIONS \
            or not isinstance(record.get("ip"), str) or len(record["ip"]) > 45 \
            or type(record.get("protected", False)) is not bool:
        raise DeviceError(400, "invalid_record")
    return {"id": record["id"], "name": clean_name(record.get("name")), "kind": "switch", "driver": tuya.DRIVER,
            "address": record["address"], "ip": record["ip"], "version": record["version"], "key": record["key"],
            "protected": record.get("protected", False), "product": str(record.get("product") or "")[:80] or None}


# A weather station's outdoor sensors -> today's readings (what automations and the central read).
WEATHER_READINGS = (("sensor:temperature", "temperature_c"), ("sensor:humidity", "humidity_percent"),
                    ("sensor:pressure", "pressure_hpa"), ("sensor:wind_speed", "wind_speed_kmh"),
                    ("sensor:wind_direction", "wind_direction_degrees"), ("sensor:rainfall", "rainfall_mm_per_hour"))


def weather_readings(model, now):
    """The outdoor channel's (the first) readings in today's form, or None unless every one is there."""
    channel = model.channels[0] if model.channels and model.online else None
    found = {item.type: item.state.get("value") for item in (channel.capabilities if channel else [])}
    readings = {key: found.get(kind) for kind, key in WEATHER_READINGS}
    if any(type(value) not in (int, float) for value in readings.values()):
        return None
    return dict(readings, measured_at=now)


REPORT_GAP = 30  # s: a sensor's report this much after its last logged one is a new report (a wake is 10-15 s)

# A simulated camera's made-up recordings (each lens's), to try the timeline and the event list with.
DEMO_RECORDINGS = {"id": "demo_recordings", "label": {"hu": "Bemutató felvételek (kitalált, az elmúlt órákból)",
                                                      "en": "Demo recordings (made up, the past hours)"}}


def camera_keys(device_id, channels):
    """The camera keys (camera.camera_key) of a device's lenses, from its channels in the state."""
    return [camera_key(device_id, channel.get("index", 1)) for channel in channels or [] if isinstance(channel, dict)
            and any(isinstance(item, dict) and item.get("type") == "camera" for item in channel.get("capabilities") or [])]


def with_demo(simulations, device_id, channels):
    """A simulated device's "Szimuláció" list, with the made-up recordings for a camera."""
    return simulations + ([DEMO_RECORDINGS] if camera_keys(device_id, channels) else [])
