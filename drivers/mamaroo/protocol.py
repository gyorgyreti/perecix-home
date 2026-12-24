"""4moms mamaRoo baby swings (the mamaRoo 4: advertised as "Blimp…"): the Bluetooth LE protocol, no I/O.

One service and one characteristic carry everything: commands are written to it, the swing's reports come back as
notifications on it. A command is three bytes: 0x43, the field, the value; there is no checksum and no answer of
its own (a value the swing does not take is ignored silently: every command is checked against the next report).

    43 01 v   power (1 on, from standby too; 0 off)
    43 02 v   motion (1 start, 0 stop: it slows down for 3-5 s first)
    43 03 v   sound (1 on, 0 off)
    43 04 n   motion pattern 1-5 (the panel's icons, left to right)
    43 05 n   sound track 1-6 (7 and more are ignored)
    43 06 n   speed 1-5 (taken while it stands too)
    43 07 n   volume 1-5
    43 0A n   stop timer for the current run, in minutes (1-240): the auto-off countdown jumps to it at once. Each
              start begins with the factory 4 hours again; standing, the countdown only shows what was left of the
              last run (not a setting). "No timer" sends 240 (the factory 4 h); 0 is never sent.

The report (0x53, about once a second, 13 bytes on the mamaRoo 4):

    [1] pattern  [2] speed (0 while it stands or stops)  [3] track (0 while the sound is off)  [4] volume
    [5] power  [6] motion  [7] sound  [10-11] seconds to the built-in auto-off (4 h; counts down while it moves)
    [12] 1 while it slows down to stop (seen on the mamaRoo 4; the mamaRoo5 reports its timer there)

0x44 messages (16 bytes, every few seconds while it moves) are not known yet and are left alone.

Knowledge from the owner's own swing (2026-11-29, devtool/python/mamaroo_probe.py) and the community's notes
(an ESPHome configuration for the mamaRoo 4, an unofficial Home Assistant integration for the mamaRoo5); no code
taken from them.
"""

SERVICE = "622d0100-2416-0fa7-e132-2f1495cc2ce0"
CONTROL = "622d0101-2416-0fa7-e132-2f1495cc2ce0"
NAME_PREFIXES = ("Blimp", "mamaRoo")  # the mamaRoo 4 advertises "Blimp1.0"; the mamaRoo5 "mamaRoo5"

POWER, MOTION, SOUND, PATTERN, TRACK, SPEED, VOLUME, TIMER = 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x0A
WRITE, REPORT, UNKNOWN_MOTION_DATA = 0x43, 0x53, 0x44
# The ids of the patterns and tracks (their names are the UI's; the order is the swing's own numbering).
# The motions and sounds by their place on the swing ("Motion 1", "Sound 1"): their names and order are not the same
# on every swing, so they are not named.
PATTERNS = ["motion_1", "motion_2", "motion_3", "motion_4", "motion_5"]
TRACKS = ["track_1", "track_2", "track_3", "track_4", "track_5", "track_6"]
SPEEDS = VOLUMES = (1, 5)
AUTO_OFF_SECONDS = 4 * 3600
MAX_TIMER_MINUTES = 240


def looks_like_mamaroo(name):
    return isinstance(name, str) and name.startswith(NAME_PREFIXES)


def command(field, value):
    """One setting: 0x43, the field, the value (0-255)."""
    if not 0 <= int(value) <= 255:
        raise ValueError("a value is one byte")
    return bytes([WRITE, field, int(value)])


def parse_report(data):
    """A state report (0x53) -> its fields; None for anything else (the 0x44 motion data, a short message)."""
    data = bytes(data)
    if len(data) < 13 or data[0] != REPORT:
        return None
    return {"pattern": data[1], "speed": data[2], "track": data[3], "volume": data[4], "power": data[5] == 1,
            "motion": data[6] == 1, "sound": data[7] == 1, "auto_off_seconds": int.from_bytes(data[10:12], "big"),
            "stopping": data[12] == 1}


def report(pattern=1, speed=1, track=1, volume=2, power=False, motion=False, sound=False, auto_off_seconds=AUTO_OFF_SECONDS,
           stopping=False):
    """A state report as the swing sends it (for the mock and the tests): the speed reads 0 while it does not
    move, the track 0 while the sound is off, as the real one."""
    data = bytearray(13)
    data[0], data[1], data[4] = REPORT, pattern, volume
    data[2] = speed if motion and not stopping else 0
    data[3] = track if sound else 0
    data[5], data[6], data[7] = int(power), int(motion), int(sound)
    data[10:12] = int(auto_off_seconds).to_bytes(2, "big")
    data[12] = int(stopping)
    return bytes(data)


def state_from(fields, known):
    """The `swing` capability's state from a report and what the driver remembers (the speed and the track the
    swing does not show while it stands or is silent; the timer it was given)."""
    pattern = fields["pattern"]
    return {
        "on": fields["power"],
        "moving": fields["motion"] and fields["power"],
        "pattern": PATTERNS[pattern - 1] if 1 <= pattern <= len(PATTERNS) else known.get("pattern") or PATTERNS[0],
        "speed": fields["speed"] if 1 <= fields["speed"] <= 5 else known.get("speed") or 1,
        "sound": fields["sound"] and fields["power"],
        "track": TRACKS[fields["track"] - 1] if 1 <= fields["track"] <= len(TRACKS) else known.get("track"),
        "volume": fields["volume"] if 1 <= fields["volume"] <= 5 else known.get("volume") or 1,
        "timer": (known.get("timer") or 0) if fields["motion"] else 0,  # a timer lasts one run
        "stopping": fields["stopping"] and fields["motion"],
        # When a timer runs out the countdown wraps to 0xFFFF (seen 2026-11-29): no time left to show then.
        "auto_off": -(-fields["auto_off_seconds"] // 60) if 0 < fields["auto_off_seconds"] <= AUTO_OFF_SECONDS else None,
    }


def commands_for(values, state):
    """Checked `set` values -> the commands, in a safe order: switched on first, motion stopped before anything
    else changes, switched off last. `state`: the capability's state now (to switch it on for a start)."""
    plan = []
    if values.get("on") is True and not state.get("on"):
        plan.append((POWER, 1))
    if values.get("moving") is False:
        plan.append((MOTION, 0))
    if (values.get("moving") is True or values.get("sound") is True) and not state.get("on") and values.get("on") is not False \
            and (POWER, 1) not in plan:
        plan.append((POWER, 1))  # starting it from standby switches it on, as its own button does
    if "pattern" in values:
        plan.append((PATTERN, PATTERNS.index(values["pattern"]) + 1))
    if "speed" in values:
        plan.append((SPEED, values["speed"]))
    if "volume" in values:
        plan.append((VOLUME, values["volume"]))
    if values.get("track") is not None:
        plan.append((TRACK, TRACKS.index(values["track"]) + 1))
    if "sound" in values:
        plan.append((SOUND, 1 if values["sound"] else 0))
    if values.get("moving") is True:
        plan.append((MOTION, 1))
    if "timer" in values and values["timer"] is not None:
        plan.append((TIMER, values["timer"] or MAX_TIMER_MINUTES))  # none: the factory 4 hours
    if values.get("on") is False:
        plan.append((POWER, 0))
    return plan


def expected(field, value):
    """What the report shows when a command was taken: (report key, value); None for a command not shown."""
    return {POWER: ("power", value == 1), MOTION: ("motion", value == 1), SOUND: ("sound", value == 1),
            PATTERN: ("pattern", value), VOLUME: ("volume", value)}.get(field)
