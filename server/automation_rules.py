"""The rules' shared constants and checks: the watched properties, the limits, the time and sun helpers, and the
cleaning of names, schedules and days."""

import datetime
import math
import re
import time

from server.errors import ApiFailure

DEFAULT_LOCATION = {"latitude": 47.4979, "longitude": 19.0402}  # Budapest
# Device properties a trigger can watch: value type and the device kinds that have it (None: every device).
PROPERTIES = {
    "on": ("bool", ("lamp", "switch", "tv", "media_player", "climate", "baby_swing")),
    "room_temperature_c": ("number", ("climate",)),  # what an air conditioner measures in the room
    "in_range": ("bool", ("key_finder",)),  # a key finder near its controller (out of range: keys left behind)
    "online": ("bool", None),
    "brightness": ("number", ("lamp", "switch")),  # a switch-kind device's only when it is a light (a dimmer, a bulb)
    "power_w": ("number", ("switch",)),  # a plug that measures it (meter)
    "temperature_c": ("number", ("weather_station",)),
    "humidity_percent": ("number", ("weather_station",)),
    "pressure_hpa": ("number", ("weather_station",)),
    "wind_speed_kmh": ("number", ("weather_station",)),
    "rainfall_mm_per_hour": ("number", ("weather_station",)),
}
# A controller's own health values (admins only, as is the data): allowed threshold range.
SYSTEM_PROPERTIES = {"cpu_temp_c": (-40, 150), "disk_free_percent": (0, 100)}
# A key finder's "on" is its beep (to find it), switched on or off.
CONTROLLABLE = ("lamp", "switch", "tv", "media_player", "climate", "baby_swing", "key_finder")
# A baby swing: what an automation may change while it runs (its `on: true` means "if it is already on"). Never may
# an automation switch it on or start its motion: a safety rule (MAMAROO-B1), refused when saved and when run.
SWING_SETTINGS = {"pattern": "patterns", "track": "tracks"}
SWING_LEVELS = ("speed", "volume")
CLIMATE_MODES = ("auto", "cool", "dry", "fan_only", "heat")
# An air conditioner's other settings an automation may give (each optional: unchanged when left out): a choice from
# the unit's own list (the capability's option), or a switch. As Home Assistant's climate services.
CLIMATE_CHOICES = {"fan_mode": "fan_modes", "swing_mode": "swing_modes", "swing_horizontal_mode": "swing_horizontal_modes",
                   "preset_mode": "preset_modes"}
CLIMATE_SWITCHES = ("display_light", "quiet", "fresh_air", "xfan", "ionizer")
CHOICE_ID = re.compile(r"[a-z][a-z0-9_]{0,39}")
# What a media player may be told to play: an http(s) address (a stream, a file), one of the controller's own
# sounds ("chime:<name>", made and served by the controller itself) or a spoken announcement ("say:<text>", said in
# the central's voice: central.py `announcement`, CAST-13).
PLAY_URL = re.compile(r"(https?://\S{1,190}|chime:[a-z_]{1,20}|say:(?=[^\x00-\x1f]*\S)[^\x00-\x1f]{1,190})")
RANK = {None: 0, "view": 1, "control": 2}
SCHEDULE_GRACE = 300  # a time trigger missed by at most this many seconds (e.g. a restart) still runs
COMMAND_WAIT = 12
RUNS_KEPT = 200
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def sun_times(day, latitude, longitude):
    """Sunrise and sunset (unix seconds) on the given date, or (None, None) in polar day or night.
    The common sunrise equation; accurate to about a minute, enough for switching lights."""
    n = day.toordinal() - datetime.date(2000, 1, 1).toordinal()
    j_star = n - longitude / 360
    m = math.radians((357.5291 + 0.98560028 * j_star) % 360)
    c = 1.9148 * math.sin(m) + 0.02 * math.sin(2 * m) + 0.0003 * math.sin(3 * m)
    ecliptic = math.radians((math.degrees(m) + c + 180 + 102.9372) % 360)
    transit = 2451545.0 + j_star + 0.0053 * math.sin(m) - 0.0069 * math.sin(2 * ecliptic)
    declination = math.asin(math.sin(ecliptic) * math.sin(math.radians(23.4397)))
    lat = math.radians(latitude)
    cos_hour = (math.sin(math.radians(-0.833)) - math.sin(lat) * math.sin(declination)) / (math.cos(lat) * math.cos(declination))
    if not -1 <= cos_hour <= 1:
        return None, None
    hour = math.degrees(math.acos(cos_hour)) / 360

    def unix(julian):
        return (julian - 2440587.5) * 86400
    return unix(transit - hour), unix(transit + hour)


def wait_until_moment(value):
    """Unix time of a "YYYY-MM-DDTHH:MM" local date and time of the central, or None if it is not one."""
    if not isinstance(value, str) or len(value) != 16:
        return None
    try:
        return time.mktime(datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M").timetuple())
    except (ValueError, OverflowError):
        return None


def clean_name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80:
        raise ApiFailure(400, "invalid_name", "The name must be 1-80 characters", {"name": "invalid_name"})
    return value.strip()


def clean_schedule(value, field="trigger.schedule"):
    """The hours of the week a condition may start the automation in: None (the whole of its days) or
    {"0".."6": [hours 0-23]} (0: Monday; hour 8 is 8:00-9:00), e.g. mixed opening hours."""
    if value is None:
        return None
    if not isinstance(value, dict) or not set(value) <= {str(day) for day in range(7)} or not all(
            isinstance(hours, list) and all(type(hour) is int and 0 <= hour <= 23 for hour in hours) for hours in value.values()):
        raise ApiFailure(400, "invalid_schedule", "Hours 0-23 for days 0-6", {field: "invalid_schedule"})
    clean = {day: sorted(set(hours)) for day, hours in sorted(value.items()) if hours}
    if not clean:
        raise ApiFailure(400, "invalid_schedule", "Pick at least one hour", {field: "invalid_schedule"})
    return clean


def in_schedule(moment, schedule):
    """Whether a unix time is in one of the schedule's hours (None: always)."""
    if not schedule:
        return True
    local = time.localtime(moment)
    return local.tm_hour in schedule.get(str(local.tm_wday), ())


def clean_days(value, field="days"):
    if value is None:
        return list(range(7))
    if not isinstance(value, list) or not value or any(type(day) is not int or not 0 <= day <= 6 for day in value):
        raise ApiFailure(400, "invalid_days", "Pick at least one day", {field: "invalid_days"})
    return sorted(set(value))


def clean_minutes(value, low, high, field):
    if type(value) is not int or not low <= value <= high:
        raise ApiFailure(400, "invalid_minutes", "Minutes must be %s-%s" % (low, high), {field: "invalid_minutes"})
    return value


def is_admin(user):
    return user["role"] == "admin"

# After taking over from a failed central the rules wait this long (seconds) for the controllers to reconnect.
TAKEOVER_GRACE = 12

# An automation without a loop limit may run this many times a minute; one more and it is stopped
# (a loop that could not be seen when it was saved, e.g. through a sensor or another device).
RUNAWAY_RUNS = 7
RUNAWAY_SECONDS = 60
# Waiting between actions: "wait" (an amount of seconds, minutes or hours) and "wait_until" (a local date and time of
# the central). A wait is kept in memory only: a restart or takeover of the central ends it.
WAIT_UNITS = {"s": 1, "min": 60, "h": 3600}
MAX_WAIT_SECONDS = 7 * 24 * 3600
WAIT_UNTIL_DAYS = 366
