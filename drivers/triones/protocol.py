"""Triones / HappyLighting LED controllers: the bytes only (no Bluetooth, no I/O; tested on its own).

    on            CC 23 33
    off           CC 24 33
    colour        56 RR GG BB 00 F0 AA
    white         56 00 00 00 WW 0F AA
    built-in mode BB MM SS 44           (MM 0x25-0x38, SS speed 1 fast - 31 slow)
    Dream effect  9E 00 NN SS BB 00 E9  (the "Dream" family: NN effect 0-254, SS speed and BB brightness 0-255)
    ask state     EF 01 77  ->  66 TT PP MM DD SS RR GG BB WW VV 99   (TT model, PP 0x23 on / 0x24 off, MM mode,
                                DD the Dream effect when MM is 0, VV firmware version)
    short answer  CC 23 / CC 24 (on / off only)

The same protocol under many names (the LEDnet "original" family): Triones, LEDBlue, LEDBLE, BLE-LED, LEDnet (not the
LEDnetWF Wi-Fi sockets), Dream~, QHM-, AP-, LD-0003, Trick-. Variants differ in the characteristic: most write FFD9
(service FFD5) and notify on FFD4; some use FFE9 / FFE4, FFD5 / FFD0, FFE5 / FFE0 or FF01 / FF02 (tried in that order).
"""

NAME_PREFIXES = ("Triones", "LEDBlue", "LEDBLE", "BLE-LED", "LEDnet", "Dream~", "QHM-", "AP-", "LD-0003", "Trick-")
NOT_OURS = ("LEDnetWF",)  # Wi-Fi sockets of the same maker: another protocol
_UUID = "0000%s-0000-1000-8000-00805f9b34fb"
WRITE_CHARACTERISTICS = tuple(_UUID % short for short in ("ffd9", "ffe9", "ffd5", "ffe5", "ff01"))
NOTIFY_CHARACTERISTICS = tuple(_UUID % short for short in ("ffd4", "ffe4", "ffd0", "ffe0", "ff02"))
DREAM_MODEL = 0x10
DREAM_EFFECTS = 255  # "effect_1" ... "effect_255"
STATUS_COMMAND = bytes([0xEF, 0x01, 0x77])

# The controller's built-in animations: it runs them by itself, so no lasting connection is needed. The id is
# what the platform uses; the byte is the mode the controller knows (also what it reports back).
EFFECTS = {
    "rainbow_fade": 0x25, "red_pulse": 0x26, "green_pulse": 0x27, "blue_pulse": 0x28, "yellow_pulse": 0x29,
    "cyan_pulse": 0x2A, "purple_pulse": 0x2B, "white_pulse": 0x2C, "red_green_fade": 0x2D, "red_blue_fade": 0x2E,
    "green_blue_fade": 0x2F, "rainbow_strobe": 0x30, "red_strobe": 0x31, "green_strobe": 0x32, "blue_strobe": 0x33,
    "yellow_strobe": 0x34, "cyan_strobe": 0x35, "purple_strobe": 0x36, "white_strobe": 0x37, "rainbow_jump": 0x38,
}
EFFECT_OF_MODE = {mode: name for name, mode in EFFECTS.items()}

COLORS = {
    "red": (255, 0, 0), "piros": (255, 0, 0), "green": (0, 255, 0), "zold": (0, 255, 0), "zöld": (0, 255, 0),
    "blue": (0, 0, 255), "kek": (0, 0, 255), "kék": (0, 0, 255), "white": (255, 255, 255), "feher": (255, 255, 255),
    "fehér": (255, 255, 255), "warm": (255, 140, 40), "meleg": (255, 140, 40), "yellow": (255, 200, 0),
    "sarga": (255, 200, 0), "sárga": (255, 200, 0), "purple": (160, 0, 255), "lila": (160, 0, 255),
    "cyan": (0, 255, 255), "orange": (255, 90, 0), "narancs": (255, 90, 0), "pink": (255, 40, 120),
    "rozsaszin": (255, 40, 120), "rózsaszín": (255, 40, 120),
}


def effect_speed(speed):
    """Platform speed 1 (slow) - 100 (fast) -> the controller's 31 (slow) - 1 (fast)."""
    return max(1, min(31, round(31 - (speed - 1) * 30 / 99)))


def platform_speed(device_speed):
    return max(1, min(100, round(1 + (31 - device_speed) * 99 / 30)))


def split_brightness(rgb):
    """A colour as the controller shows it -> (the full colour, brightness 0-100): RGB mode has no brightness
    of its own, it is the colour scaled down. The strongest channel tells how far."""
    top = max(rgb)
    if top == 0:
        return (255, 255, 255), 0
    return tuple(round(channel * 255 / top) for channel in rgb), round(top * 100 / 255)


def with_brightness(rgb, brightness):
    return tuple(round(channel * brightness / 100) for channel in rgb)


def power_command(on):
    return bytes([0xCC, 0x23 if on else 0x24, 0x33])


def color_command(red, green, blue):
    for value in (red, green, blue):
        if type(value) is not int or not 0 <= value <= 255:
            raise ValueError("colour components are 0-255")
    return bytes([0x56, red, green, blue, 0x00, 0xF0, 0xAA])


def white_command(level):
    if type(level) is not int or not 0 <= level <= 255:
        raise ValueError("white is 0-255")
    return bytes([0x56, 0x00, 0x00, 0x00, level, 0x0F, 0xAA])


def mode_command(mode, speed=10):
    if not 0x25 <= mode <= 0x38 or not 1 <= speed <= 31:
        raise ValueError("mode 37-56, speed 1-31")
    return bytes([0xBB, mode, speed, 0x44])


def status_reply(on, mode, speed, rgb, white=0, model=0x15, version=0x0A, dream=0x20):
    """The state notification a controller sends (what parse_status reads; used by the mock)."""
    return bytes([0x66, model, 0x23 if on else 0x24, mode, dream, speed, *rgb, white, version, 0x99])


def parse_status(data):
    """The state notification -> {"on", "mode", "dream", "speed", "rgb", "white", "model", "version"}; a short
    answer (CC 23 / CC 24) -> {"on"} only; None if it is neither."""
    if len(data) == 4 and data[0] == 0xCC and data[1] in (0x23, 0x24):
        return {"on": data[1] == 0x23}
    if len(data) < 12 or data[0] != 0x66 or data[-1] != 0x99:
        return None
    return {"on": data[2] == 0x23, "mode": data[3], "dream": data[4], "speed": data[5], "rgb": (data[6], data[7], data[8]),
            "white": data[9], "model": data[1], "version": data[10]}


def dream_command(effect, speed, brightness):
    """A Dream-family effect: number 1-255, speed and brightness 1-100."""
    if not 1 <= effect <= DREAM_EFFECTS or not 1 <= speed <= 100 or not 1 <= brightness <= 100:
        raise ValueError("Dream effect 1-255, speed and brightness 1-100")
    scale = lambda value: int(value * 255 / 100)  # noqa: E731
    return bytes([0x9E, 0x00, effect - 1, scale(speed), scale(brightness), 0x00, 0xE9])


def is_dream(name=None, model=None):
    return model == DREAM_MODEL or (isinstance(name, str) and name.startswith("Dream"))


def dream_effects():
    return ["effect_%d" % number for number in range(1, DREAM_EFFECTS + 1)]


def parse_color(text):
    """"ff8800", "#ff8800", "255,136,0" or a colour name -> (r, g, b)."""
    value = text.strip().lower()
    if value in COLORS:
        return COLORS[value]
    if "," in value:
        parts = [int(part) for part in value.split(",")]
        if len(parts) == 3:
            return tuple(parts)
    value = value.lstrip("#")
    if len(value) == 6:
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
    raise ValueError("unknown colour: %s (hex like ff8800, r,g,b, or a name)" % text)


def hex_color(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def looks_like_triones(name):
    return isinstance(name, str) and name.startswith(NAME_PREFIXES) and not name.startswith(NOT_OURS)


def state_from_status(status, dream=False):
    """A state notification -> the light capability's state: the colour at full brightness and the brightness, or
    the white channel's level (white mode), or the effect running."""
    if dream and status["mode"] == 0 and status.get("dream") is not None:
        effect = "effect_%d" % (status["dream"] + 1)
        speed = max(1, round(status["speed"] * 100 / 255))
    else:
        effect = EFFECT_OF_MODE.get(status["mode"])
        speed = platform_speed(status["speed"]) if effect else None
    state = {"on": status["on"], "color_mode": "rgb", "effect": effect, "white": round(status.get("white", 0) * 100 / 255)}
    if effect:
        state["effect_speed"] = speed
    color, brightness = split_brightness(status["rgb"])
    if not effect and status.get("white"):  # as the LEDnet family: white mode while the white LEDs are lit
        state.update(color_mode="white", brightness=state["white"])
    elif brightness:
        state.update(color=hex_color(color), brightness=brightness)
    return state
