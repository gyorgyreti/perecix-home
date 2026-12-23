"""A simulated Tuya device: it keeps data points (DPs) like the real one and announces itself with the real
broadcast format. MockTuyaConnection answers at DP level (the calls TuyaConnection makes); MockTuyaServer
speaks the real protocol 3.3 on a local port (frames, encryption) for our own LocalLink."""

import json
import time

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice
from drivers.tuya import protocol
from drivers.tuya.connection import TuyaError

# A metered plug as the real ones report it: on, 0.054 A, 12.3 W, 231.0 V, 0.012 kWh, its countdown off, after an
# outage as before ("memory", the older words), its LED showing the switch state, no child lock.
METERED_PLUG = {"1": True, "9": 0, "17": 12, "18": 54, "19": 123, "20": 2310, "38": "memory", "40": "relay", "41": False}
PLAIN_PLUG = {"1": False, "9": 0}
# A power strip: six sockets (1-6) with their countdowns (9-14), a USB port (7), one meter for the whole strip, its
# backlight (42) and power warning (51, W); sockets 5 and 6, the backlight and the warning only by their codes (its map).
STRIP = {"1": True, "2": False, "3": True, "4": False, "5": False, "6": True, "7": True, "9": 0, "10": 0, "11": 0, "12": 0,
         "13": 0, "14": 0, "17": 30, "18": 260, "19": 598, "20": 2302, "38": "power_off", "40": "relay", "41": False,
         "42": True, "51": 2500}
# A metered plug as the cloud lists it (with its map): the plug's DPs, its backlight (42), power warning (51, W) and
# the energy it fed back (52, Wh).
GENERIC_PLUG = {**METERED_PLUG, "42": True, "51": 3000, "52": 7}
PLUG_MODEL = "Tuya Wi-Fi smart plug (generic)"
STRIP_MODEL = "Tuya Wi-Fi power strip (generic)"
AC_MODEL = "Tuya air conditioner"
HEATER_MODEL, DEHUMIDIFIER_MODEL, PURIFIER_MODEL = "Tuya heater", "Tuya dehumidifier", "Tuya air purifier"
# The other kinds, by their models.json name: their DPs as Tuya's usual schemas for the category say.
MODEL_DPS = {
    STRIP_MODEL: STRIP,
    PLUG_MODEL: GENERIC_PLUG,
    "Tuya Wi-Fi light / LED controller": {"20": True, "21": "white", "22": 600, "23": 400, "24": "00f003e803e8", "26": 0,
                                          "27": False, "28": 500},  # its second light (switch_1, bright_value_1)
    "Tuya Wi-Fi light (older)": {"1": True, "2": "colour", "3": 200, "4": 128, "5": "ff8000001effff",
                                 "33": False, "34": False},  # a ceiling light: its night light, "do not disturb"
    "Tuya solar light": {"1": True, "2": "white", "3": 255, "4": 128, "101": False, "102": 76},
    "Tuya temperature and humidity sensor": {"1": 215, "2": 48, "3": "high", "4": 87, "5": False, "6": 54, "7": 320},
    "Tuya door / window sensor": {"1": False, "2": 92, "3": False},
    "Tuya motion sensor": {"1": "none", "4": 76, "5": False},
    # 1 smoke, 2 its density, 4 tamper, 8 self-test, 9 its result, 11 fault (bits), 14 battery state, 15 battery, 16 muted
    "Tuya smoke detector": {"1": "normal", "2": 0, "4": False, "8": False, "9": "check_success", "11": 0, "14": "high",
                            "15": 95, "16": False},
    "Tuya water leak sensor": {"1": "normal", "4": 88, "5": False},
    "Tuya curtain / blind motor": {"1": "stop", "2": 0, "3": 0, "4": "morning", "5": "forward", "6": 0, "7": False,
                                   "8": "stop", "9": 0, "10": 0},  # a motor with two curtains
    "Tuya thermostat": {"1": True, "2": 210, "3": 195, "4": "manual", "6": False, "10": False, "19": 0, "20": "open"},
    "Tuya radiator valve": {"2": 210, "3": 185, "4": "manual", "7": False, "8": True, "9": "close", "10": False, "27": 0,
                            "35": 64, "45": 0},
    "Tuya fan": {"1": False, "2": "normal", "3": "2", "5": False, "8": "forward", "11": True, "14": False, "15": False,
                 "16": 500, "17": "cancel", "18": 0, "19": 23},
    "Tuya humidifier": {"1": False, "2": "auto", "4": "level_3", "5": "0", "6": False, "7": False, "8": True, "9": "cancel",
                        "10": 0, "13": 50, "14": 41, "15": 21},
    "Tuya Wi-Fi wall switch (multi-gang)": {**{str(n): n % 2 == 1 for n in range(1, 9)},
                                            **{str(100 + n): 0 for n in range(1, 9)}, "38": "memory", "40": "relay",
                                            "41": False, "42": True},
    "Tuya app scenes": {},
    # An air conditioner numbering its DPs its own way (as many do; the cloud's map below tells which is which): off,
    # cooling to 24.0 °C (tenths), 26.5 °C in the room, fan on auto, display on.
    AC_MODEL: {"1": False, "2": 240, "3": 265, "4": "cold", "5": "auto", "8": False, "13": True, "20": 0, "21": "cancel",
               "22": 0, "101": False, "104": False, "106": False, "107": False, "108": "c", "109": "off", "110": False,
               "111": True, "112": 48, "113": 50},
    # A heater: off, set to 22 °C (whole degrees), 18 °C in the room, level 2.
    HEATER_MODEL: {"1": False, "2": 22, "3": 18, "4": "smart", "5": "2", "6": False, "7": False, "12": 0, "19": "cancel",
                   "20": 0, "101": "warming", "102": 0, "103": True, "104": False},
    # A dehumidifier: off, to 50 %, the room at 65 % and 21 °C, its fan low.
    DEHUMIDIFIER_MODEL: {"1": False, "2": 50, "4": "low", "5": "dehumidify", "6": 65, "7": 21, "10": False, "12": "cancel",
                         "13": 0, "16": False, "19": 0},
    # An air purifier: off, PM2.5 at 35 µg/m³, automatic, speed 2, its filter at 80 %.
    PURIFIER_MODEL: {"1": False, "2": 35, "3": "auto", "4": "2", "5": 80, "6": False, "7": False, "9": False, "11": False,
                     "18": "cancel", "19": 0, "21": "good", "22": 0, "101": 12, "102": 22, "103": 45},
}
SCENES_MODEL = "Tuya app scenes"
# The DP map the Tuya cloud gives with a device's key (tinytuya's "mapping": number -> code, type, values), for the
# kinds that number their DPs their own way.
AC_FAULTS = ["sensor_fault", "compressor_fault", "fan_fault", "refrigerant_low", "high_pressure", "communication"]
HEATER_FAULTS = ["overheat", "sensor_fault", "tip_over"]
DEHUMIDIFIER_FAULTS = ["tankfull", "coil_fault", "fan_fault"]
MODEL_SPEC = {
    AC_MODEL: {
        "1": {"code": "switch", "type": "Boolean", "values": {}},
        "2": {"code": "temp_set", "type": "Integer", "values": {"unit": "°C", "min": 160, "max": 310, "scale": 1, "step": 5}},
        "3": {"code": "temp_current", "type": "Integer", "values": {"unit": "°C", "min": -200, "max": 600, "scale": 1, "step": 1}},
        "4": {"code": "mode", "type": "Enum", "values": {"range": ["cold", "hot", "wet", "wind", "auto"]}},
        "5": {"code": "windspeed", "type": "Enum", "values": {"range": ["auto", "mute", "low", "low_mid", "mid", "mid_high", "high", "turbo"]}},
        "8": {"code": "mode_eco", "type": "Boolean", "values": {}},
        "13": {"code": "light", "type": "Boolean", "values": {}},
        "20": {"code": "fault", "type": "Bitmap", "values": {"label": AC_FAULTS}},
        "21": {"code": "countdown_set", "type": "Enum", "values": {"range": ["cancel", "1h", "2h", "4h", "8h"]}},
        "22": {"code": "countdown_left", "type": "Integer", "values": {"unit": "min", "min": 0, "max": 480, "scale": 0, "step": 1}},
        "101": {"code": "sleep", "type": "Boolean", "values": {}},
        "104": {"code": "anion", "type": "Boolean", "values": {}},
        "106": {"code": "switch_vertical", "type": "Boolean", "values": {}},
        "107": {"code": "switch_horizontal", "type": "Boolean", "values": {}},
        "108": {"code": "temp_unit_convert", "type": "Enum", "values": {"range": ["c", "f"]}},
        "109": {"code": "work_status", "type": "Enum", "values": {"range": ["cooling", "heating", "ventilation", "dehumidify", "off"]}},
        "110": {"code": "lock", "type": "Boolean", "values": {}},
        "111": {"code": "beep", "type": "Boolean", "values": {}},
        "112": {"code": "humidity_current", "type": "Integer", "values": {"unit": "%", "min": 0, "max": 100, "scale": 0, "step": 1}},
        "113": {"code": "humidity_set", "type": "Integer", "values": {"unit": "%", "min": 30, "max": 80, "scale": 0, "step": 5}},
    },
    HEATER_MODEL: {
        "1": {"code": "switch", "type": "Boolean", "values": {}},
        "2": {"code": "temp_set", "type": "Integer", "values": {"unit": "℃", "min": 5, "max": 35, "scale": 0, "step": 1}},
        "3": {"code": "temp_current", "type": "Integer", "values": {"unit": "℃", "min": -20, "max": 50, "scale": 0, "step": 1}},
        "4": {"code": "mode", "type": "Enum", "values": {"range": ["smart", "auto"]}},
        "5": {"code": "level", "type": "Enum", "values": {"range": ["1", "2", "3"]}},
        "6": {"code": "lock", "type": "Boolean", "values": {}},
        "7": {"code": "shake", "type": "Boolean", "values": {}},
        "12": {"code": "fault", "type": "Bitmap", "values": {"label": HEATER_FAULTS}},
        "19": {"code": "countdown_set", "type": "Enum", "values": {"range": ["cancel", "1h", "2h", "3h", "4h", "5h", "6h"]}},
        "20": {"code": "countdown_left", "type": "Integer", "values": {"unit": "min", "min": 0, "max": 360, "scale": 0, "step": 1}},
        "101": {"code": "work_state", "type": "Enum", "values": {"range": ["heating", "warming"]}},
        "102": {"code": "work_power", "type": "Integer", "values": {"unit": "W", "min": 0, "max": 5000, "scale": 0, "step": 1}},
        "103": {"code": "light", "type": "Boolean", "values": {}},
        "104": {"code": "mode_eco", "type": "Boolean", "values": {}},
    },
    DEHUMIDIFIER_MODEL: {
        "1": {"code": "switch", "type": "Boolean", "values": {}},
        "2": {"code": "dehumidify_set_value", "type": "Integer", "values": {"unit": "%", "min": 35, "max": 80, "scale": 0, "step": 5}},
        "4": {"code": "fan_speed_enum", "type": "Enum", "values": {"range": ["low", "high"]}},
        "5": {"code": "mode", "type": "Enum", "values": {"range": ["dehumidify", "drying", "continuous"]}},
        "6": {"code": "humidity_indoor", "type": "Integer", "values": {"unit": "%", "min": 0, "max": 100, "scale": 0, "step": 1}},
        "7": {"code": "temp_indoor", "type": "Integer", "values": {"unit": "℃", "min": -20, "max": 60, "scale": 0, "step": 1}},
        "10": {"code": "anion", "type": "Boolean", "values": {}},
        "12": {"code": "countdown_set", "type": "Enum", "values": {"range": ["cancel", "1h", "2h", "3h"]}},
        "13": {"code": "countdown_left", "type": "Integer", "values": {"unit": "min", "min": 0, "max": 180, "scale": 0, "step": 1}},
        "16": {"code": "child_lock", "type": "Boolean", "values": {}},
        "19": {"code": "fault", "type": "Bitmap", "values": {"label": DEHUMIDIFIER_FAULTS}},
    },
    PURIFIER_MODEL: {
        "1": {"code": "switch", "type": "Boolean", "values": {}},
        "2": {"code": "pm25", "type": "Integer", "values": {"unit": "ug/m3", "min": 0, "max": 999, "scale": 0, "step": 1}},
        "3": {"code": "mode", "type": "Enum", "values": {"range": ["auto", "sleep", "manual"]}},
        "4": {"code": "speed", "type": "Enum", "values": {"range": ["1", "2", "3", "4"]}},
        "5": {"code": "filter", "type": "Integer", "values": {"unit": "%", "min": 0, "max": 100, "scale": 0, "step": 1}},
        "6": {"code": "anion", "type": "Boolean", "values": {}},
        "7": {"code": "lock", "type": "Boolean", "values": {}},
        "9": {"code": "uv", "type": "Boolean", "values": {}},
        "11": {"code": "filter_reset", "type": "Boolean", "values": {}},
        "18": {"code": "countdown_set", "type": "Enum", "values": {"range": ["cancel", "2h", "4h", "6h", "8h"]}},
        "19": {"code": "countdown_left", "type": "Integer", "values": {"unit": "min", "min": 0, "max": 480, "scale": 0, "step": 1}},
        "21": {"code": "air_quality", "type": "Enum", "values": {"range": ["great", "good", "medium", "severe"]}},
        "22": {"code": "fault", "type": "Bitmap", "values": {"label": ["filter_end", "motor_fault"]}},
        "101": {"code": "tvoc", "type": "Integer", "values": {"unit": "mg/m3", "min": 0, "max": 999, "scale": 2, "step": 1}},
        "102": {"code": "temp", "type": "Integer", "values": {"unit": "℃", "min": -20, "max": 60, "scale": 0, "step": 1}},
        "103": {"code": "humidity", "type": "Integer", "values": {"unit": "%", "min": 0, "max": 100, "scale": 0, "step": 1}},
    },
}


def _bool(code):
    return {"code": code, "type": "Boolean", "values": {}}


def _int(code, unit, low, high, scale=0, step=1):
    return {"code": code, "type": "Integer", "values": {"unit": unit, "min": low, "max": high, "scale": scale, "step": step}}


def _enum(code, words):
    return {"code": code, "type": "Enum", "values": {"range": list(words)}}


PLUG_SPEC = {"1": _bool("switch_1"), "9": _int("countdown_1", "s", 0, 86400), "17": _int("add_ele", "kWh", 0, 50000, 3),
             "18": _int("cur_current", "mA", 0, 30000), "19": _int("cur_power", "W", 0, 50000, 1),
             "20": _int("cur_voltage", "V", 0, 5000, 1), "38": _enum("relay_status", ["power_off", "power_on", "last", "memory"]),
             "40": _enum("light_mode", ["relay", "pos", "none"]), "41": _bool("child_lock"), "42": _bool("switch_backlight"),
             "51": _int("warn_power1", "W", 0, 50000), "52": _int("pro_add_ele", "kWh", 0, 50000, 3)}
MODEL_SPEC.update({
    PLUG_MODEL: PLUG_SPEC,
    STRIP_MODEL: {**{str(n): _bool("switch_%d" % n) for n in range(1, 7)}, "7": _bool("switch_usb1"),
                  **{str(8 + n): _int("countdown_%d" % n, "s", 0, 86400) for n in range(1, 7)},
                  **{dp: PLUG_SPEC[dp] for dp in ("17", "18", "19", "20", "38", "40", "41", "42", "51")}},
    "Tuya Wi-Fi wall switch (multi-gang)": {**{str(n): _bool("switch_%d" % n) for n in range(1, 9)},
                                            **{str(100 + n): _int("countdown_%d" % n, "s", 0, 86400) for n in range(1, 9)},
                                            "38": _enum("relay_status", ["power_off", "power_on", "last"]),
                                            "40": _enum("light_mode", ["relay", "pos", "none"]), "41": _bool("child_lock"),
                                            "42": _bool("switch_backlight")},
    "Tuya Wi-Fi light / LED controller": {"20": _bool("switch_led"), "21": _enum("work_mode", ["white", "colour", "scene", "music"]),
                                          "22": _int("bright_value_v2", "", 10, 1000), "23": _int("temp_value_v2", "", 0, 1000),
                                          "24": {"code": "colour_data_v2", "type": "Json", "values": {}},
                                          "26": _int("countdown_1", "s", 0, 86400), "27": _bool("switch_1"),
                                          "28": _int("bright_value_1", "%", 10, 1000)},
    "Tuya Wi-Fi light (older)": {"1": _bool("switch_led"), "2": _enum("work_mode", ["white", "colour", "scene"]),
                                 "3": _int("bright_value", "", 25, 255), "4": _int("temp_value", "", 0, 255),
                                 "5": {"code": "colour_data", "type": "String", "values": {}},
                                 "33": _bool("switch_night_light"), "34": _bool("do_not_disturb")},
    "Tuya solar light": {"1": _bool("switch_led"), "2": _enum("work_mode", ["white"]), "3": _int("bright_value", "", 25, 255),
                         "4": _int("temp_value", "", 0, 255), "101": _bool("switch_save_energy"),
                         "102": _int("battery_percentage", "%", 0, 100)},
    "Tuya temperature and humidity sensor": {"1": _int("va_temperature", "℃", -200, 600, 1), "2": _int("va_humidity", "%", 0, 100),
                                             "3": _enum("battery_state", ["low", "middle", "high"]),
                                             "4": _int("battery_percentage", "%", 0, 100), "5": _bool("temper_alarm"),
                                             "6": _int("ext_temp", "℃", -50, 150), "7": _int("bright_value", "lux", 0, 10000)},
    "Tuya door / window sensor": {"1": _bool("doorcontact_state"), "2": _int("battery_percentage", "%", 0, 100),
                                  "3": _bool("temper_alarm")},
    "Tuya motion sensor": {"1": _enum("pir", ["pir", "none"]), "4": _int("battery_percentage", "%", 0, 100), "5": _bool("temper_alarm")},
    "Tuya water leak sensor": {"1": _enum("watersensor_state", ["normal", "alarm"]), "4": _int("battery_percentage", "%", 0, 100),
                               "5": _bool("temper_alarm")},
    "Tuya curtain / blind motor": {"1": _enum("control", ["open", "stop", "close"]), "2": _int("percent_control", "%", 0, 100),
                                   "3": _int("percent_state", "%", 0, 100), "4": _enum("mode", ["morning", "night"]),
                                   "5": _enum("control_back_mode", ["forward", "back"]), "6": _int("time_total", "s", 0, 120),
                                   "7": _bool("switch_backlight"), "8": _enum("control_2", ["open", "stop", "close"]),
                                   "9": _int("percent_control_2", "%", 0, 100), "10": _int("percent_state_2", "%", 0, 100)},
    "Tuya thermostat": {"1": _bool("switch"), "2": _int("temp_set", "℃", 50, 350, 1, 5), "3": _int("temp_current", "℃", -200, 600, 1),
                        "4": _enum("mode", ["manual", "program"]), "6": _bool("child_lock"), "10": _bool("frost"),
                        "19": _int("temp_correction", "℃", -9, 9), "20": _enum("valve_state", ["open", "close"])},
    "Tuya radiator valve": {"2": _int("temp_set", "℃", 50, 300, 1, 5), "3": _int("temp_current", "℃", -200, 600, 1),
                            "4": _enum("mode", ["auto", "manual"]), "7": _bool("child_lock"), "8": _bool("window_check"),
                            "9": _enum("window_state", ["close", "open"]), "10": _bool("frost"),
                            "27": _int("temp_correction", "℃", -9, 9), "35": _int("battery_percentage", "%", 0, 100),
                            "45": {"code": "fault", "type": "Bitmap", "values": {"label": ["motor_fault", "low_battery"]}}},
    "Tuya fan": {"1": _bool("switch"), "2": _enum("fan_mode", ["normal", "sleep", "nature"]),
                 "3": _enum("fan_speed", ["1", "2", "3", "4", "5", "6"]), "5": _bool("switch_horizontal"),
                 "8": _enum("fan_direction", ["forward", "reverse"]), "11": _bool("fan_beep"), "14": _bool("child_lock"),
                 "15": _bool("light"), "16": _int("bright_value", "", 10, 1000),
                 "17": _enum("countdown_set", ["cancel", "1h", "2h", "4h", "8h"]), "18": _int("countdown_left", "min", 0, 480),
                 "19": _int("temp_current", "℃", -20, 60)},
    "Tuya humidifier": {"1": _bool("switch"), "2": _enum("spray_mode", ["auto", "health", "sleep", "humidity"]),
                        "4": _enum("level", ["level_1", "level_2", "level_3", "level_4", "level_5"]),
                        "5": _enum("moodlighting", ["0", "1", "2", "3"]), "6": _bool("sleep"), "7": _bool("sterilization"),
                        "8": _bool("switch_sound"), "9": _enum("countdown_set", ["cancel", "1h", "2h", "4h"]),
                        "10": _int("countdown_left", "min", 0, 240), "13": _int("humidity_set", "%", 40, 90, 0, 5),
                        "14": _int("humidity_current", "%", 0, 100), "15": _int("temp_current", "℃", -20, 60)},
})
# What it does in each mode while on (its "work_status" words).
AC_WORK = {"cold": "cooling", "hot": "heating", "wet": "dehumidify", "wind": "ventilation", "auto": "cooling"}
# The app's tap-to-run scenes a simulated account has.
SCENES = [{"id": "sim-scene-1", "name": "Movie night", "home": "sim-home"},
          {"id": "sim-scene-2", "name": "Good morning", "home": "sim-home"},
          {"id": "sim-scene-3", "name": "All off", "home": "sim-home"}]
# Their Tuya category, as the cloud gives it with the key (what kind the driver takes them for).
MODEL_CATEGORY = {"Tuya Wi-Fi light (older)": "dj", "Tuya temperature and humidity sensor": "wsdcg",
                  "Tuya door / window sensor": "mcs", "Tuya motion sensor": "pir", "Tuya smoke detector": "ywbj",
                  "Tuya water leak sensor": "sj", "Tuya curtain / blind motor": "cl", "Tuya thermostat": "wk",
                  "Tuya fan": "fs", "Tuya humidifier": "jsq", SCENES_MODEL: "scenes", AC_MODEL: "kt",
                  HEATER_MODEL: "qn", DEHUMIDIFIER_MODEL: "cs", PURIFIER_MODEL: "kj", "Tuya solar light": "tyndj",
                  "Tuya radiator valve": "wkf", "Tuya Wi-Fi wall switch (multi-gang)": "kg"}
# What a person does to a simulated sensor: (its label, the DP and the value it flips between).
SENSOR_SIMULATIONS = {
    "Tuya door / window sensor": ("door", {"hu": "Kinyitják / becsukják", "en": "Opened / closed"}, "1", (True, False)),
    "Tuya motion sensor": ("motion", {"hu": "Mozgás előtte / elmúlik", "en": "Motion in front of it / gone"}, "1", ("pir", "none")),
    "Tuya smoke detector": ("smoke", {"hu": "Füst / elszáll", "en": "Smoke / cleared"}, "1", ("alarm", "normal")),
    "Tuya water leak sensor": ("leak", {"hu": "Víz alatta / felszárad", "en": "Water under it / dried"}, "1", ("alarm", "normal")),
    "Tuya temperature and humidity sensor": ("warmer", {"hu": "Melegebb lesz (+1 °C)", "en": "It gets warmer (+1 °C)"}, "1", None),
}
# Battery Wi-Fi sensors sleep off the network: awake (answering) only for a while after an event or a periodic report,
# as the real ones (a leak sensor: about 10 s after its announcement).
SLEEPING_MODELS = ("Tuya temperature and humidity sensor", "Tuya door / window sensor", "Tuya motion sensor",
                   "Tuya smoke detector", "Tuya water leak sensor")
AWAKE_SECONDS = 10
WAKE = {"id": "wake", "label": {"hu": "Felébred és jelent (napi jelentés, az elem fogy)",
                                "en": "Wakes up and reports (its daily report, the battery runs down)"}}
BATTERY_DPS = {"Tuya temperature and humidity sensor": "4", "Tuya door / window sensor": "2", "Tuya motion sensor": "4",
               "Tuya smoke detector": "15", "Tuya water leak sensor": "4"}
SMOKE_MODEL = "Tuya smoke detector"
TAMPER = {"id": "tamper", "label": {"hu": "Leveszik a tartóról / visszateszik", "en": "Taken off its mount / put back"}}
# The DP of a sensor's tamper alarm (the smoke detector's own; the others' by their map's temper_alarm).
TAMPER_DPS = {"Tuya smoke detector": "4", "Tuya door / window sensor": "3", "Tuya motion sensor": "5",
              "Tuya water leak sensor": "5", "Tuya temperature and humidity sensor": "5"}
WINDOW = {"id": "window", "label": {"hu": "Kinyitják / becsukják az ablakot", "en": "The window is opened / closed"}}
COUNTDOWNS = {"9": "1", "10": "2", "11": "3", "12": "4"}  # a countdown DP -> the socket it switches when it ends
# A LiDAR robot vacuum (Tuya "sd"), on its dock: 1 start/stop, 2 pause, 3 return home, 4 mode, 5 status, 6 cleaning
# time, 7 area, 8 battery, 9 suction, 10 water, 11 locate, 28 fault.
VACUUM_PRODUCTS = ("v0pgfrtfjohuyd4a",)
VACUUM = {"1": False, "2": False, "3": False, "4": "smart", "5": "charge_done", "6": 0, "7": 0, "8": 100, "9": "normal",
          "10": "middle", "11": False, "12": "stop", "13": False, "17": 458, "18": False, "19": 458, "20": False,
          "21": 458, "22": False, "23": 423, "24": False, "25": False, "26": 40, "27": False, "28": 0, "29": 459,
          "30": 48, "31": 421, "34": "eyJEZXZpY2VfU04iOiJ2MHBnZnJ0ZmpvaHV5ZDRhIiwiRmlybXdhcmVfVmVyc2lvbiI6IjEuNS4yOSIsIklQIjoiMTkyLjE2OC4wLjUwIiwiTUNVX1ZlcnNpb24iOiIwMDAxLTAwMDEiLCJNYWMiOiIwMDowMDowMDowMDowMDowMCIsIk1vZHVsZV9VVUlEIjoic2ltdWxhdGVkIiwiV2lGaV9OYW1lIjoiIn0=",
          "36": "english", "39": False, "40": "installed", "41": "only_sweep", "45": True, "48": False, "49": False, "50": False}
# Its map as the cloud lists it: only what is read by its codes (its voice switch, its map's reset).
VACUUM_SPEC = {"49": {"code": "voice_switch", "type": "Boolean", "values": {}},
               "50": {"code": "reset_map", "type": "Boolean", "values": {}}}
LIFE_RESETS = {"18": "17", "20": "19", "22": "21", "24": "23"}  # a consumable's reset DP -> its minutes used
RETURN_SECONDS = 6  # a simulated vacuum sent home is on its dock this much later
APPLIANCE_STEP = 20  # seconds: a simulated heater warms the room a degree, a dehumidifier dries it a per cent


class MockTuyaDevice(MockDevice):
    def __init__(self, dps=None, product="keyjup78v54myhan", device_id="bf0123456789abcdefgh", ip="192.168.0.50",
                 version="3.3", wrong_key=False, model=None):
        super().__init__()
        self.model = model  # a kind known by its models.json name (a light, a sensor…), or None
        self.dps = dict(METERED_PLUG if dps is None else dps)
        self.product, self.device_id, self.ip, self.version = product, device_id, ip, version
        self.wrong_key = wrong_key  # the device answers, but not readably (a key or version that does not fit)
        self.local_key = None       # its own local key (one found on the simulated network); None: any key reads it
        # A sleeping sensor is awake at first (it was just set up, as after pairing), then sleeps until an event.
        self.awake_until = time.time() + AWAKE_SECONDS if model in SLEEPING_MODELS else None

    @classmethod
    def for_record(cls, record):
        """A simulated plug of the stored product (a plain one when its model names none), with the stored key."""
        product = record.get("product") or ""
        made = cls(product=product, device_id=record.get("address") or "bf0123456789abcdefgh", model=record.get("model"),
                   dps=VACUUM if product in VACUUM_PRODUCTS else MODEL_DPS.get(record.get("model")))
        made.local_key = record.get("key") or None
        return made

    @property
    def vacuum(self):
        return self.product in VACUUM_PRODUCTS

    def simulations(self):
        if self.vacuum:
            label = lambda hu, en: {"hu": hu, "en": en}
            return [{"id": "vacuum_button", "label": label("A porszívó saját gombja (indítás / szünet)", "Its own button (start / pause)")},
                    {"id": "vacuum_stuck", "label": label("Elakad (hiba)", "Gets stuck (fault)")},
                    {"id": "vacuum_dock", "label": label("Kézzel a dokkolóra teszik", "Put on its dock by hand")}] + (
                [{"id": "repair", "label": label("Újrapárosítás a gyártó appjából (új kulcsot kap)",
                                                 "Paired again in the maker's app (it gets a new key)")}] if self.local_key else [])
        repair = [{"id": "repair", "label": {"hu": "Újrapárosítás a gyártó appjából (új kulcsot kap)",
                                             "en": "Paired again in the maker's app (it gets a new key)"}}] if self.local_key else []
        if self.model in SENSOR_SIMULATIONS:
            action, label = SENSOR_SIMULATIONS[self.model][:2]
            return [{"id": action, "label": label}] + ([TAMPER] if self.model in TAMPER_DPS else [])                 + ([WAKE] if self.model in SLEEPING_MODELS else []) + repair
        if self.model == "Tuya radiator valve":
            return [WINDOW] + repair
        if self.model == HEATER_MODEL:
            return [{"id": "tip_over", "label": {"hu": "Felborul (és kikapcsol) / visszaállítják",
                                                 "en": "Tips over (and switches off) / stood up again"}}] + repair
        if self.model == DEHUMIDIFIER_MODEL:
            return [{"id": "tank_full", "label": {"hu": "Megtelik a víztartály (megáll) / kiürítik",
                                                  "en": "Its water tank fills up (it stops) / is emptied"}}] + repair
        if self.model == PURIFIER_MODEL:
            return [{"id": "smoke", "label": {"hu": "Főznek mellette: nő a PM2.5", "en": "Cooking beside it: PM2.5 goes up"}}] + repair
        if self.model == AC_MODEL:
            return [{"id": "ac_remote", "label": {"hu": "A távirányítóval bekapcsolják fűtésre, 23,5 °C-ra",
                                                  "en": "Switched on with its remote: heating to 23.5 °C"}},
                    {"id": "ac_fault", "label": {"hu": "A kompresszor meghibásodik / megjavul",
                                                 "en": "Its compressor fails / is mended"}}] + repair
        if not isinstance(self.dps.get("1"), bool):
            return repair
        return [{"id": "button", "label": {"hu": "A dugalj saját gombja (be / ki)", "en": "The plug's own button (on / off)"}}] + repair

    def simulate(self, action):
        if action == "repair" and self.local_key:
            import secrets
            import string
            self.local_key = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))
            return
        if self.vacuum and action in ("vacuum_button", "vacuum_stuck", "vacuum_dock"):
            if action == "vacuum_button":
                cleaning = self.dps["5"] in ("smart", "part_clean", "goto_charge")
                self._vacuum_set("2" if cleaning else "1", True)
            elif action == "vacuum_stuck":
                self.dps.update({"28": 2, "5": "fault", "1": False})
            else:
                self.dps.update({"5": "charging", "1": False, "2": False, "3": False, "28": 0})
            return self.report({"dps": dict(self.dps)})
        if self.model in TAMPER_DPS and action == TAMPER["id"]:
            self.awake_until = time.time() + AWAKE_SECONDS  # it wakes and tells
            dp = TAMPER_DPS[self.model]
            self.dps[dp] = not self.dps[dp]
            return self.report({"dps": {dp: self.dps[dp]}})
        if self.model == "Tuya radiator valve" and action == WINDOW["id"]:
            self.dps["9"] = "open" if self.dps["9"] == "close" else "close"
            return self.report({"dps": {"9": self.dps["9"]}})
        if self.model in SLEEPING_MODELS and action in (SENSOR_SIMULATIONS[self.model][0], WAKE["id"]):
            self.awake_until = time.time() + AWAKE_SECONDS  # it wakes, announces itself and answers for a while
        if action == WAKE["id"] and self.model in SLEEPING_MODELS:
            battery = BATTERY_DPS[self.model]
            self.dps[battery] = max(0, self.dps[battery] - 1)
            return self.report({"dps": {battery: self.dps[battery]}})
        if self.model in SENSOR_SIMULATIONS and action == SENSOR_SIMULATIONS[self.model][0]:
            _, _, dp, values = SENSOR_SIMULATIONS[self.model]
            self.dps[dp] = self.dps[dp] + 10 if values is None else values[1] if self.dps[dp] == values[0] else values[0]
            if self.model == SMOKE_MODEL:  # its density rises with the smoke; a new alarm (or its end) is not muted
                self.dps.update({"2": 120 if self.dps["1"] == "alarm" else 0, "16": False})
                return self.report({"dps": {key: self.dps[key] for key in ("1", "2", "16")}})
            return self.report({"dps": {dp: self.dps[dp]}})
        if self.model == AC_MODEL and action == "ac_remote":  # its remote: on, heating to 23.5 °C
            self.dps.update({"1": True, "4": "hot", "2": 235})
            self._climate_tick()
            return self.report({"dps": {key: self.dps[key] for key in ("1", "2", "4", "109")}})
        if self.model == HEATER_MODEL and action == "tip_over":  # its tip-over switch: off while it lies
            tipped = not self.dps["12"] & 4
            self.dps["12"] = self.dps["12"] | 4 if tipped else self.dps["12"] & ~4
            if tipped:
                self.dps["1"] = False
            self._appliance_tick()
            return self.report({"dps": {key: self.dps[key] for key in ("1", "12", "101", "102")}})
        if self.model == DEHUMIDIFIER_MODEL and action == "tank_full":  # it stops until the tank is emptied
            self.dps["19"] = 0 if self.dps["19"] & 1 else self.dps["19"] | 1
            return self.report({"dps": {"19": self.dps["19"]}})
        if self.model == PURIFIER_MODEL and action == "smoke":
            self.dps.update({"2": 160, "21": "severe", "101": 85})
            return self.report({"dps": {key: self.dps[key] for key in ("2", "21", "101")}})
        if self.model == AC_MODEL and action == "ac_fault":  # its compressor fails (or comes back)
            self.dps["20"] = 0 if self.dps["20"] else 2
            return self.report({"dps": {"20": self.dps["20"]}})
        if action != "button" or not isinstance(self.dps.get("1"), bool):
            return super().simulate(action)
        self.dps["1"] = not self.dps["1"]
        self.report({"dps": {"1": self.dps["1"]}})

    # ---- a robot vacuum's behaviour -------------------------------------------------------------------------

    def _vacuum_tick(self):
        """Time goes by: a returning vacuum reaches its dock, a cleaning one uses its battery, a docked one charges."""
        now = time.time()
        since, self._since = getattr(self, "_since", now), now
        if self.dps["5"] == "goto_charge" and now - getattr(self, "_returning", now) >= RETURN_SECONDS:
            self.dps.update({"5": "charging", "3": False})
        minutes = (now - since) / 60
        if self.dps["5"] in ("smart", "part_clean"):
            self.dps["8"] = max(5, round(self.dps["8"] - minutes))
            self._worked = getattr(self, "_worked", 0.0) + minutes
            self.dps["6"] = int(self._worked)  # this cleaning's minutes
        elif self.dps["5"] == "charging":
            self.dps["8"] = min(100, round(self.dps["8"] + 2 * minutes))
            if self.dps["8"] >= 100:
                self.dps["5"] = "charge_done"

    def _vacuum_set(self, dp, value):
        """A command as the vacuum takes it (what it does next shows in its status, DP 5)."""
        self.dps[dp] = value
        if dp == "1":
            self.dps["2"] = False
            if value:
                self.dps["28"] = 0
                self.dps["5"] = "part_clean" if self.dps["4"] == "part" else "smart"
            else:
                self.dps["5"] = "standby"
        elif dp == "2" and self.dps["5"] in ("smart", "part_clean", "paused"):
            self.dps["5"] = "paused" if value else ("part_clean" if self.dps["4"] == "part" else "smart")
        elif dp == "3" and value:
            self.dps.update({"5": "goto_charge", "1": False, "2": False})
            self._returning = time.time()
        elif dp == "11":
            self.dps["11"] = False  # it beeps once
        elif dp == "50":
            self.dps["50"] = False  # its map forgotten: it maps the rooms again at its next cleaning
        elif dp in LIFE_RESETS and value:
            self.dps.update({LIFE_RESETS[dp]: 0, dp: False})  # a new brush, filter or mop: its time starts again

    def record_fields(self):
        """Its Tuya category (what the cloud's key list would have stored with it)."""
        fields = {"category": MODEL_CATEGORY[self.model]} if self.model in MODEL_CATEGORY else {}
        if self.model in MODEL_SPEC:  # and its DP map, as the cloud gives it with the key
            fields["dp_spec"] = MODEL_SPEC[self.model]
        elif self.vacuum:
            fields["dp_spec"] = VACUUM_SPEC
        return fields

    def pairing_hints(self):
        return {"key": self.local_key} if self.local_key else {}

    @property
    def asleep(self):
        return self.awake_until is not None and time.time() >= self.awake_until

    def respond(self, request):
        if self.asleep:
            raise TuyaError("unreachable", "asleep")  # off the network until it wakes
        if self.wrong_key:
            raise TuyaError("bad_key")
        if request == ("status",):
            if self.vacuum:
                self._vacuum_tick()
            else:
                self._plug_tick()
            if self.model == AC_MODEL:
                self._climate_tick()
            elif self.model in (HEATER_MODEL, DEHUMIDIFIER_MODEL, PURIFIER_MODEL):
                self._appliance_tick()
            return {"dps": dict(self.dps)}
        kind, dp, value = request
        if kind != "set" or dp not in self.dps:
            raise TuyaError("unreachable", "unknown DP %s" % dp)
        if self.vacuum:
            self._vacuum_set(dp, value)
            self.report({"dps": {dp: self.dps[dp], "5": self.dps["5"]}})
            return {"dps": {dp: self.dps[dp]}}
        self._plug_tick()
        self.dps[dp] = value
        if self.model == SMOKE_MODEL and dp == "8" and value:  # its self-test: it sounds once and passes
            self.dps.update({"8": False, "9": "check_success"})
            self.report({"dps": {"8": False, "9": "check_success"}})
            return {"dps": {"8": False}}
        if self.model == "Tuya curtain / blind motor":  # it goes where it is told (at once, in the simulation)
            if dp == "2":
                self.dps["3"] = value
            elif dp == "1" and value in ("open", "close"):
                self.dps.update({"2": 100 if value == "open" else 0, "3": 100 if value == "open" else 0})
            elif dp == "9" and "10" in self.dps:  # its second curtain
                self.dps["10"] = value
            elif dp == "8" and value in ("open", "close") and "10" in self.dps:
                self.dps.update({"9": 100 if value == "open" else 0, "10": 100 if value == "open" else 0})
            if dp in ("1", "2", "8", "9"):
                self.dps["6"] = 12  # how long its last move took (s)
        if self.model == AC_MODEL:  # what it does now follows its switch and mode
            self._climate_tick()
            self.report({"dps": {dp: value, "109": self.dps["109"]}})
            return {"dps": {dp: value}}
        if self.model == PURIFIER_MODEL and dp == "11" and value:  # a new filter
            self.dps.update({"5": 100, "11": False, "22": self.dps["22"] & ~1})
        if self.model in (HEATER_MODEL, DEHUMIDIFIER_MODEL, PURIFIER_MODEL):
            self._appliance_tick()
            self.report({"dps": dict(self.dps)})
            return {"dps": {dp: self.dps[dp]}}
        if dp in COUNTDOWNS and self.model in (None, STRIP_MODEL, PLUG_MODEL):  # a socket's: switches it over at the end
            self._ends = dict(getattr(self, "_ends", {}), **{dp: time.time() + value if value else None})
        self.report({"dps": {dp: value}})
        return {"dps": {dp: value}}

    def _climate_tick(self):
        """An air conditioner: what it does follows its switch and mode; the room creeps towards the target (a tenth
        of a degree a read while it works)."""
        on = bool(self.dps.get("1"))
        self.dps["109"] = AC_WORK.get(self.dps.get("4"), "cooling") if on else "off"
        if on and self.dps.get("4") in ("cold", "hot", "auto") and self.dps["3"] != self.dps["2"]:
            self.dps["3"] += 1 if self.dps["2"] > self.dps["3"] else -1

    def _appliance_tick(self):
        """A heater warms the room to its target (a degree a read) and draws its level's power; a dehumidifier dries
        it to its target unless its tank is full; a purifier cleans the air while it runs."""
        dps, on, now = self.dps, bool(self.dps.get("1")), time.time()
        step = now - getattr(self, "_stepped", now) >= APPLIANCE_STEP  # a degree, a per cent: at this pace
        if step or not hasattr(self, "_stepped"):
            self._stepped = now
        if self.model == HEATER_MODEL:
            heating = on and dps["3"] < dps["2"]
            if heating and step:
                dps["3"] += 1
            dps["101"] = "heating" if heating else "warming"
            dps["102"] = {"1": 800, "2": 1300, "3": 2000}.get(dps["5"], 1300) if heating else (60 if on else 0)
        elif self.model == DEHUMIDIFIER_MODEL:
            if on and step and not dps["19"] & 1 and dps["6"] > dps["2"]:
                dps["6"] -= 1
        elif self.model == PURIFIER_MODEL and on and step and dps["2"] > 8:
            dps["2"] = max(8, dps["2"] - 10 * int(dps.get("4") or 1))
            dps["21"] = "great" if dps["2"] <= 12 else "good" if dps["2"] <= 35 else "medium" if dps["2"] <= 75 else "severe"
            dps["101"] = max(5, dps["101"] - 5)

    def _plug_tick(self):
        """Time goes by: a countdown runs down and switches its socket over at 0; a metered plug counts its energy."""
        now = time.time()
        since, self._since = getattr(self, "_since", now), now
        for dp, end in list(getattr(self, "_ends", {}).items()):
            if end is None:
                continue
            left = max(0, int(round(end - now)))
            self.dps[dp] = left
            if not left:
                self._ends[dp] = None
                socket = COUNTDOWNS[dp]
                if isinstance(self.dps.get(socket), bool):
                    self.dps[socket] = not self.dps[socket]
        if isinstance(self.dps.get("17"), int) and isinstance(self.dps.get("19"), int) and self.dps.get("1"):
            self._wh = getattr(self, "_wh", 0.0) + self.dps["19"] / 10 * (now - since) / 3600
            whole, self._wh = int(self._wh), self._wh - int(self._wh)
            self.dps["17"] += whole  # Wh: the device's 0.001 kWh steps

    def announcement(self):
        """The UDP broadcast the device sends every few seconds."""
        return protocol.encode_broadcast({"gwId": self.device_id, "ip": self.ip, "version": self.version,
                                          "productKey": self.product, "active": 2, "encrypt": True})


class MockTuyaConnection(MockConnection):
    """Drop-in for TuyaConnection: the same `dps()` / `set_dp()`."""

    def __init__(self, record, device=None, **behaviour):
        super().__init__(device or MockTuyaDevice(), **behaviour)
        self.record = record

    def request(self, data):
        # A plug with its own key answers unreadably to any other (as the real one: the frames do not decrypt).
        key = self.record.get("key") if isinstance(self.record, dict) else None
        if self.device.local_key and key != self.device.local_key:
            raise TuyaError("bad_key")
        return super().request(data)

    def dps(self, wanted=None, local=True):
        try:
            return {str(key): value for key, value in self.request(("status",))["dps"].items()}
        except TuyaError:
            raise
        except DriverError as error:
            raise TuyaError("unreachable", error.detail)

    def set_dp(self, dp, value):
        self.request(("set", str(dp), value))

    def scenes(self):
        """The simulated account's scenes (the "Tuya app scenes" device)."""
        self.request(("status",))  # offline / slow like any simulated device
        return [dict(scene) for scene in SCENES]

    def run_scene(self, scene):
        self.request(("status",))
        self.device.ran = getattr(self.device, "ran", []) + [scene["id"]]


class MockTuyaServer:
    """A simulated device on the network: a local TCP server speaking protocol 3.2-3.5 (the real frames, the real
    encryption; 3.4 / 3.5 with the session key agreed first) around a MockTuyaDevice. For trying LocalLink without a
    plug, and for a simulated plug placed on the simulated network with a protocol version."""

    def __init__(self, device=None, key="0123456789abcdef", version="3.3", device22=False):
        """device22: it refuses the plain status query ("json obj data unvalid") and answers a CONTROL_NEW that
        names the wanted DPs with those DPs only (as some robot vacuums do)."""
        import socket
        import threading
        self.device, self._key, self.version, self.device22 = device or MockTuyaDevice(), key, version, device22
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(4)
        self.port = self.server.getsockname()[1]
        self.requests = []
        threading.Thread(target=self._serve, daemon=True).start()

    @property
    def key(self):
        """Its local key: the device's own (a simulated one paired again gets a new one), else the one given."""
        return self.device.local_key or self._key

    def close(self):
        try:
            self.server.close()
        except OSError:
            pass

    def _serve(self):
        while True:
            try:
                connection, _ = self.server.accept()
            except OSError:
                return
            with connection:
                try:
                    self._answer(connection)
                except (OSError, ValueError):
                    pass

    def _answer(self, connection):
        if self.version in protocol.SESSION_VERSIONS:
            return self._answer_session(connection)
        buffer = b""
        while True:
            chunk = connection.recv(4096)
            if not chunk:
                return
            buffer += chunk
            parsed = protocol.read_frame(buffer)
            if parsed is None:
                continue
            seq, command, payload, buffer = parsed
            try:
                message = protocol.reply_message(self.key, payload)  # a wrong key on the client side fails here
            except ValueError:
                # As a real device: it answers, in its own key (the client cannot read it: "bad key").
                connection.sendall(protocol.frame(seq, command, bytes(4) + protocol.encrypt(self.key, b"data format error")))
                continue
            self.requests.append((command, message))
            code = bytes(4)  # the return code: 0
            if command == protocol.DP_QUERY and self.device22:
                connection.sendall(protocol.frame(seq, protocol.DP_QUERY, code + protocol.encrypt(self.key, b"json obj data unvalid")))
            elif command == protocol.CONTROL_NEW and self.device22:
                asked = {dp: self.device.dps[dp] for dp in (message.get("dps") or {}) if dp in self.device.dps}
                connection.sendall(protocol.frame(seq, protocol.CONTROL_NEW, code))
                body = protocol.encrypt(self.key, json.dumps({"dps": asked, "t": 1}).encode())
                connection.sendall(protocol.frame(0, protocol.STATUS, code + b"3.3" + bytes(12) + body))
            elif command == protocol.DP_QUERY:
                body = protocol.encrypt(self.key, json.dumps({"devId": self.device.device_id,
                                                             "dps": self.device.dps}).encode())
                connection.sendall(protocol.frame(seq, protocol.DP_QUERY, code + body))
            elif command == protocol.CONTROL:
                for dp, value in (message.get("dps") or {}).items():
                    self.device.dps[str(dp)] = value
                connection.sendall(protocol.frame(seq, protocol.CONTROL, code))
                pushed = protocol.encrypt(self.key, json.dumps({"dps": message.get("dps") or {}}).encode())
                connection.sendall(protocol.frame(0, protocol.STATUS, code + b"3.3" + bytes(12) + pushed))

    def _answer_session(self, connection):
        """3.4 / 3.5: the negotiation (START -> RESP, FINISH), then the requests with the session key."""
        import os
        p, version = protocol, self.version
        buffer, key, device_nonce, client_nonce = b"", self.key, None, None
        while True:
            try:
                parsed = p.read_frame_session(version, key, buffer)
            except ValueError:
                # A client with another key: the device answers in its own (the client cannot read it: "bad key").
                connection.sendall(p.frame_session(version, self.key, 1, p.SESS_KEY_NEG_RESP, os.urandom(48), retcode=0))
                return
            if parsed is None:
                chunk = connection.recv(4096)
                if not chunk:
                    return
                buffer += chunk
                continue
            seq, command, plain, buffer = parsed
            self.requests.append((command, plain))
            if command == p.SESS_KEY_NEG_START:
                client_nonce, device_nonce = plain, os.urandom(16)
                answer = device_nonce + p._mac(p._key_bytes(self.key), client_nonce)
                # As a real device: its return code in clear before the encrypted part on 3.4, inside it on 3.5.
                connection.sendall(p.frame_session(version, self.key, seq, p.SESS_KEY_NEG_RESP, answer, retcode=0))
            elif command == p.SESS_KEY_NEG_FINISH:
                if plain != p._mac(p._key_bytes(self.key), device_nonce):
                    return
                key = p.session_key(version, self.key, client_nonce, device_nonce)
            elif command == p.DP_QUERY_NEW:
                body = json.dumps({"protocol": 4, "t": 0, "data": {"dps": self.device.dps}}).encode()
                connection.sendall(p.frame_session(version, key, seq, p.DP_QUERY_NEW, body, retcode=0))
            elif command == p.CONTROL_NEW:
                message = p.session_message(plain)
                for dp, value in (message.get("dps") or {}).items():
                    self.device.dps[str(dp)] = value
                connection.sendall(p.frame_session(version, key, seq, p.CONTROL_NEW, b"", retcode=0))
                pushed = version.encode() + bytes(12) + json.dumps({"protocol": 4, "t": 0, "data": {"dps": message.get("dps") or {}}}).encode()
                connection.sendall(p.frame_session(version, key, 0, protocol.STATUS, pushed, retcode=0))
