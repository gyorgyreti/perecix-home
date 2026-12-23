"""iTag-style key finders (Blow KL01, iTAG and its clones): the Bluetooth LE GATT layout, no I/O.

The tags need no pairing, no bonding and no key. Everything goes through standard services, the button through a
vendor one:

    FFE0 / FFE1   the button: a notification on every press (one byte, 0x01 on most tags; any value counts)
    1802 / 2A06   Immediate Alert: 0x00 silent, 0x01 mild, 0x02 high. Written to make it beep now ("find my keys").
                  Most tags beep at 0x02 (some at 0x01 too) until 0x00 comes or their own time runs out.
    1803 / 2A06   Link Loss: the same levels; what the tag does when the link drops (walked out of range). Most tags
                  beep at "high" by default, so it is written on every connection (the tag forgets it).
    180F / 2A19   battery level in percent (not on every tag)

The button's notifications come only over a live connection, so the controller keeps one per tag. A connected tag
usually stops advertising: "in range" is whether the link is up.

A double press is two presses within DOUBLE_PRESS_SECONDS (the tag itself only sends single presses).

Knowledge from the Bluetooth SIG's service specifications (Immediate Alert, Link Loss, Battery) and the community's
notes (ESPHome's BLE iTag cookbook, iTag MQTT bridges, a Home Assistant custom integration); no code taken from them.
"""

import fnmatch

BASE = "0000%s-0000-1000-8000-00805f9b34fb"
BUTTON_SERVICE, BUTTON = BASE % "ffe0", BASE % "ffe1"
IMMEDIATE_ALERT, LINK_LOSS, BATTERY_SERVICE = BASE % "1802", BASE % "1803", BASE % "180f"
ALERT_LEVEL, BATTERY_LEVEL = BASE % "2a06", BASE % "2a19"

# The names these tags advertise (often padded with spaces: "iTAG            ").
NAME_PATTERNS = ("iTAG*", "iTag*", "ITAG*", "Itag*", "KL01*", "KL-01*", "Blow*", "BLOW*")
LEVELS = ["off", "mild", "high"]
EVENTS = ["single_push", "double_push"]  # the common names (as a Shelly input's)
DOUBLE_PRESS_SECONDS = 0.6
# A beep started from here is stopped after this long (some tags never stop by themselves).
BEEP_SECONDS = 30


def looks_like_tag(name):
    return isinstance(name, str) and any(fnmatch.fnmatchcase(name.strip(), pattern) for pattern in NAME_PATTERNS)


def alert(level):
    """An Alert Level value (Immediate Alert or Link Loss): one byte."""
    return bytes([LEVELS.index(level)])


def level_from(data):
    """An Alert Level read back -> its name; None for anything else."""
    data = bytes(data or b"")
    return LEVELS[data[0]] if len(data) == 1 and data[0] < len(LEVELS) else None


def battery_from(data):
    """The Battery Level characteristic -> percent; None when it is not one."""
    data = bytes(data or b"")
    return data[0] if len(data) >= 1 and data[0] <= 100 else None


class Presses:
    """Turns the tag's single presses into events: "single_push", and "double_push" for a second press within
    DOUBLE_PRESS_SECONDS (both are told: the first at once, so a single press is never delayed)."""

    def __init__(self):
        self.last = None

    def press(self, now):
        double = self.last is not None and now - self.last <= DOUBLE_PRESS_SECONDS
        self.last = None if double else now  # a third press starts again
        return "double_push" if double else "single_push"
