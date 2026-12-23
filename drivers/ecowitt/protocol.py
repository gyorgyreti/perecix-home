"""Ecowitt gateways (GW1100, GW1200, GW2000, GW3000 and the consoles with the same firmware): the local HTTP API's
answers and their meaning only (no network; tested on its own).

    GET http://<ip>/get_livedata_info  -> {"common_list": [{"id": "0x02", "val": "21.4"}, ...],
                                          "rain": [{"id": "0x0E", "val": "0.0 mm/Hr"}, ...],
                                          "wh25": [{"intemp": "22.8", "inhumi": "48%", "abs": "1002.5 hPa",
                                                    "rel": "1013.2 hPa"}], ...}
    GET http://<ip>/get_units_info     -> {"temperature": "0", "pressure": "0", "wind": "1", "rain": "0", "light": "1"}
    GET http://<ip>/get_network_info   -> {"mac": "AA:BB:CC:DD:EE:FF", ...}
    GET http://<ip>/get_device_info    -> {"apName": "GW2000A-WIFI1A2B", ...}
    GET http://<ip>/get_version        -> {"version": "Version: GW2000A_V3.1.4", ...}

Values are strings, sometimes with their unit ("1.4 m/s", "1013.2 hPa", "48%"); "--" means no reading. The unit a
bare number is in is the gateway's setting (get_units_info). Everything is turned into the catalogue's units here:
°C, %, hPa, km/h, mm/h, mm, W/m².
"""

import re
import time

NUMBER = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(.*?)\s*$")
NO_READING = {"", "--", "--.-", "---", "None"}
MAC = re.compile(r"(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}")

# get_units_info codes -> the unit a bare number is in (as Ecowitt's own client reads them).
UNIT_CODES = {
    "temperature": {"0": "C", "1": "F"},
    "pressure": {"0": "hPa", "1": "inHg", "2": "mmHg"},
    "wind": {"0": "m/s", "1": "km/h", "2": "ft/s", "3": "knots", "4": "mph", "5": "BFT"},
    "rain": {"0": "mm", "1": "in"},
    "light": {"0": "Klux", "1": "W/m2", "2": "Kfc"},
}
# The unit setting each kind of value follows, and the catalogue unit it becomes.
SETTING = {"temperature": "temperature", "pressure": "pressure", "wind": "wind", "rain": "rain",
           "rain_rate": "rain", "solar": "light"}
# Beaufort level -> its lowest wind speed (km/h).
BEAUFORT = (0, 1, 6, 12, 20, 29, 39, 50, 62, 75, 89, 103, 118)


def value_of(text):
    """"21.4" / "1.4 m/s" / "48%" -> (21.4, "m/s"); (None, None) when there is no reading."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return float(text), ""
    if not isinstance(text, str) or text.strip() in NO_READING:
        return None, None
    match = NUMBER.match(text)
    if not match:
        return None, None
    return float(match.group(1)), match.group(2)


def convert(kind, text, units):
    """One reading in the catalogue's unit, or None. `kind`: temperature, humidity, pressure, wind, direction, rain,
    rain_rate, solar, uv; `units`: get_units_info's answer (used when the value carries no unit of its own)."""
    if kind == "raining":  # the piezo gauge's "is it raining now": "0" no, else yes
        text = str(text).strip() if text is not None else ""
        return None if text in NO_READING or not text else "dry" if text == "0" else "raining"
    if kind == "moment":  # a time it tells (a last lightning): Unix seconds -> local "YYYY-MM-DD HH:MM", else as it is
        text = str(text).strip() if text is not None else ""
        if not text or text in NO_READING:
            return None
        if text.isdigit() and 10 ** 9 <= int(text) < 10 ** 10:
            return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(text)))
        return text[:40]
    if kind == "leak":
        text = str(text).strip().lower() if text is not None else ""
        return True if text in ("1", "leak", "leaking", "true") else False if text in ("0", "normal", "false", "dry") else None
    number, unit = value_of(text)
    if number is None:
        return None
    if kind == "plain":
        return round(number, 1)
    if kind == "vpd":  # vapour pressure deficit: kPa (or the pressure unit set)
        factor = {"": 1.0, "kPa": 1.0, "inHg": 3.386388, "mmHg": 0.133322}.get(unit.replace(" ", ""))
        return round(number * factor, 2) if factor else None
    if kind == "distance":
        factor = {"": 1.0, "km": 1.0, "mi": 1.609344, "nmi": 1.852}.get(unit.replace(" ", ""))
        return round(number * factor, 1) if factor else None
    if kind in ("humidity", "direction", "uv"):
        return round(number, 1)
    setting = SETTING.get(kind)
    if not unit or unit in ("/Hr", "/hr"):
        code = str((units or {}).get(setting, "0"))
        unit = UNIT_CODES[setting].get(code, UNIT_CODES[setting]["0"]) + (unit or "")
    unit = unit.replace(" ", "")
    if kind == "temperature":
        return round((number - 32) / 1.8, 1) if unit.upper().endswith("F") else round(number, 1)
    if kind == "pressure":
        factor = {"hPa": 1.0, "inHg": 33.8639, "mmHg": 1.33322}.get(unit)
        return round(number * factor, 1) if factor else None
    if kind == "wind":
        if unit == "BFT":
            return float(BEAUFORT[max(0, min(12, int(number)))])
        factor = {"m/s": 3.6, "km/h": 1.0, "mph": 1.609344, "knots": 1.852, "ft/s": 1.09728}.get(unit)
        return round(number * factor, 1) if factor else None
    if kind in ("rain", "rain_rate"):
        base = unit.split("/")[0]
        factor = {"mm": 1.0, "in": 25.4}.get(base)
        return round(number * factor, 1) if factor else None
    if kind == "solar":
        factor = {"W/m2": 1.0, "Klux": 1000 / 126.7, "Kfc": 1000 * 10.76391 / 126.7}.get(unit)
        return round(number * factor, 1) if factor else None
    if kind == "lux":  # the same reading as illuminance (Ecowitt's own factor: 1 W/m² = 126.7 lx)
        factor = {"W/m2": 126.7, "Klux": 1000.0, "Kfc": 1000 * 10.76391}.get(unit)
        return round(number * factor) if factor else None
    return None


def _reading(instance, label, unit, top):
    """A reading without a sensor class of its own (a 24-hour average, PM1): a read-only number."""
    return {"type": "number", "instance": instance, "label": label, "access": ["read"], "min": 0, "max": top, "unit": unit}


PM25_24H = _reading(1, "PM2.5 24-hour average", "µg/m³", 1000)
AQI = _reading(2, "Air quality index (PM2.5)", "", 500)
# Sensors with channels (one list item per channel): (list, label, first channel index, [(capability, field, kind)]);
# a capability is its type, or the whole description of a generic one (a labelled number).
CHANNEL_LISTS = (
    ("ch_aisle", "th", 10, (("sensor:temperature", "temp", "temperature"), ("sensor:humidity", "humidity", "humidity"))),
    ("ch_temp", "temp", 20, (("sensor:temperature", "temp", "temperature"),)),
    ("ch_soil", "soil", 30, (("sensor:soil_moisture", "humidity", "humidity"),)),
    ("ch_pm25", "pm25", 40, (("sensor:pm25", "PM25", "plain"), (PM25_24H, "PM25_24H", "plain"), (AQI, "PM25_RealAQI", "plain"))),
    ("ch_leak", "leak", 50, (("sensor:leak", "status", "leak"),)),
    ("ch_leaf", "leaf", 70, (("sensor:leaf_wetness", "humidity", "humidity"),)),
)
# Single sensors with a list of their own: (list, label, channel index, [(capability, field, kind)]).
SINGLE_LISTS = (
    ("co2", "co2", 61, (("sensor:co2", "CO2", "plain"), ("sensor:pm25", "PM25", "plain"), ("sensor:pm10", "PM10", "plain"),
                        ("sensor:temperature", "temp", "temperature"), ("sensor:humidity", "humidity", "humidity"),
                        (_reading(3, "PM1", "µg/m³", 1000), "PM1", "plain"), (_reading(4, "PM4", "µg/m³", 1000), "PM4", "plain"),
                        (_reading(5, "CO2 24-hour average", "ppm", 10000), "CO2_24H", "plain"), (PM25_24H, "PM25_24H", "plain"),
                        (_reading(6, "PM10 24-hour average", "µg/m³", 1000), "PM10_24H", "plain"), (AQI, "PM25_RealAQI", "plain"))),
    ("lightning", "lightning", 62, (("sensor:lightning_distance", "distance", "distance"),
                                    ("sensor:lightning_count", "count", "plain"),
                                    ({"type": "text", "instance": 1, "label": "Last lightning", "access": ["read"]},
                                     "timestamp", "moment"))),
)
# get_sensors_info "type" -> the label of the channel the sensor belongs to (and whether its battery is only
# "ok / low"). From Ecowitt's own client (wittiot): WH31 CH1-8 = 6-13, WH51 soil CH1-8 = 14-21, WH41 PM2.5 CH1-4 =
# 22-25, WH57 lightning = 26, WH55 leak CH1-4 = 27-30; the others are less certain (see NOTES.md).
SENSOR_TYPES = {0: ("outdoor", True), 4: ("indoor", True), 26: ("lightning", False), 39: ("co2", False),
                48: ("outdoor", False), 49: ("outdoor", False)}
SENSOR_TYPES.update({6 + n: ("th:%d" % (n + 1), True) for n in range(8)})
SENSOR_TYPES.update({14 + n: ("soil:%d" % (n + 1), False) for n in range(8)})
SENSOR_TYPES.update({22 + n: ("pm25:%d" % (n + 1), False) for n in range(4)})
SENSOR_TYPES.update({27 + n: ("leak:%d" % (n + 1), False) for n in range(4)})
SENSOR_TYPES.update({31 + n: ("temp:%d" % (n + 1), False) for n in range(8)})
NOT_PAIRED = {"FFFFFFFF", "FFFFFFFE", "", "NONE", "N/A", "NA"}


def channel_readings(live, units):
    """The channel sensors the gateway sends -> [(channel index, label, own name, [(capability, value)])]."""
    found = []
    for key, label, first, fields in CHANNEL_LISTS:
        for item in live.get(key) or []:
            if not isinstance(item, dict) or not str(item.get("channel", "")).isdigit():
                continue
            number = int(item["channel"])
            values = [(capability, convert(kind, item.get(field), units)) for capability, field, kind in fields]
            values = [(capability, value) for capability, value in values if value is not None]
            if values:
                found.append((first + number, "%s:%d" % (label, number), item.get("name") or None, values))
    for key, label, index, fields in SINGLE_LISTS:
        item = (live.get(key) or [None])[0]
        if isinstance(item, dict):
            values = [(capability, convert(kind, item.get(field), units)) for capability, field, kind in fields]
            values = [(capability, value) for capability, value in values if value is not None]
            if values:
                found.append((index, label, None, values))
    return found


def sensor_health(sensors):
    """get_sensors_info items -> {channel label: [(capability, value)]}: the battery (a level in %, or only low)
    and the signal of each paired sensor."""
    health = {}
    for item in sensors or []:
        if not isinstance(item, dict) or str(item.get("id", "")).upper() in NOT_PAIRED:
            continue
        try:
            kind = int(item.get("type"))
        except (TypeError, ValueError):
            continue
        label, binary = SENSOR_TYPES.get(kind, (None, False))
        if label is None:
            continue
        values = []
        battery = str(item.get("batt", "")).strip()
        if binary and battery in ("0", "1"):
            values.append(("sensor:battery_low", battery == "1"))
        elif battery.isdigit() and 0 <= int(battery) <= 5:
            values.append(("sensor:battery", float(int(battery) * 20)))
        number, _ = value_of(str(item.get("rssi", "")))
        if number is not None and number < 0:
            values.append(("sensor:signal", number))
        if values:
            health.setdefault(label, []).extend(values)
    return health


def reading(live, mapping, units):
    """The value a models.json driver mapping points at ({"list", "id"} or {"list", "field"}, and "kind")."""
    part = live.get(mapping.get("list")) if isinstance(live, dict) else None
    if not isinstance(part, list):
        return None
    if "field" in mapping:
        first = part[0] if part and isinstance(part[0], dict) else {}
        return convert(mapping["kind"], first.get(mapping["field"]), units)
    for item in part:
        # Ids are strings ("0x02", or plain numbers like "3"); compared without case.
        if isinstance(item, dict) and str(item.get("id", "")).lower() == mapping["id"].lower():
            return convert(mapping["kind"], item.get("val"), units)
    return None


def valid_mac(value):
    return isinstance(value, str) and MAC.fullmatch(value) is not None


def device_id(mac):
    """The gateway's own id: its MAC address, lower case, without separators."""
    return re.sub(r"[^0-9a-f]", "", mac.lower())


def firmware(version_answer):
    """"Version: GW2000A_V3.1.4" -> "GW2000A_V3.1.4"."""
    text = (version_answer or {}).get("version") if isinstance(version_answer, dict) else None
    return text.split(":", 1)[-1].strip() if isinstance(text, str) else None
