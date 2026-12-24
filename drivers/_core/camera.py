"""What every camera driver shares (docs/driver-standard.md, the cameras' starting feature set): the camera event registry, the kept
George-side settings, the event pictures kept on the controller, and a drawn scene for the simulated cameras.

A camera driver never sends pictures through the device model: its state says what the camera can do (the `camera`
capability's `supported` list) and the controller asks the driver for a picture when one is wanted
(`Driver.snapshot(device)` -> (bytes, content type)). Pure Python only (the browser's Python runs it too).
"""

import json
import os
import struct
import threading
import time
import zlib

# A camera with more lenses (channels) is one camera per lens for the stream gateway, its recordings and settings.
CHANNEL_MARK = "~"


def camera_key(device_id, channel=1):
    """A camera's key: the device's id for its first (or only) lens, "<device id>~<channel>" for another."""
    channel = int(channel or 1)
    return device_id if channel == 1 else "%s%s%d" % (device_id, CHANNEL_MARK, channel)


def split_key(key):
    """(device id, channel) of a camera's key; channel 1 when it names no lens."""
    device_id, mark, channel = str(key).rpartition(CHANNEL_MARK)
    if mark and device_id and channel.isdigit() and 1 < int(channel) <= 64:
        return device_id, int(channel)
    return str(key), 1

# Every event a camera may report (the `event` capability's values on a camera's channel). A new kind is a new id
# here (and its English and Hungarian name in the UI's capability messages), never a change of an old one.
EVENTS = ("motion", "person", "vehicle", "animal", "package", "face", "license_plate",
          "line_cross", "intrusion", "loitering", "object_left", "object_removed",
          "sound", "cry", "glass_break", "smoke_alarm", "co_alarm", "siren", "car_alarm", "bark", "speak",
          "doorbell", "known_person", "access_granted", "access_denied",
          "tamper", "io_input", "storage_failure")

# What a kept picture may be: a camera event's, or one taken on purpose (the `snapshot` action, an automation).
PICTURE_KINDS = EVENTS + ("snapshot",)

# What the `camera` capability's `supported` option may name.
SUPPORTED = ("on_off", "snapshot", "snapshot_at", "mjpeg", "stream", "webrtc", "talk", "privacy", "motion_detection",
             "record", "refresh", "wake", "sleep", "save_clips", "playback")  # playback: the camera's own recordings

KEPT_EVENTS = 50                 # event pictures kept per camera
KEPT_EVENT_BYTES = 20 * 1024 * 1024  # and at most this much per camera
KEPT_EVENT_DAYS = 7


def picture_type(data):
    """The content type of a picture by its first bytes (JPEG or PNG), or None."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


# ---- George-side settings ----------------------------------------------------------------------------------------

class SettingsStore:
    """Per-device settings kept by the controller, not on the camera (switched off, privacy mode, motion detection
    for a camera that cannot do these itself; the picture's orientation). A file in the controller's data folder;
    in memory when there is none (simulated devices, the browser)."""

    def __init__(self, data_dir=None, name="camera-settings.json"):
        self.path = os.path.join(data_dir, name) if data_dir else None
        self.lock = threading.Lock()
        self.values = {}
        if self.path and os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as source:
                    loaded = json.load(source)
                self.values = loaded if isinstance(loaded, dict) else {}
            except (OSError, ValueError):
                self.values = {}

    def get(self, device_id, name, default=None):
        with self.lock:
            return (self.values.get(device_id) or {}).get(name, default)

    def set(self, device_id, name, value):
        with self.lock:
            self.values.setdefault(device_id, {})[name] = value
            if self.path:
                temporary = self.path + ".tmp"
                with open(temporary, "w", encoding="utf-8") as target:
                    json.dump(self.values, target)
                os.replace(temporary, self.path)

    def forget(self, device_id):
        with self.lock:
            if self.values.pop(device_id, None) is not None and self.path:
                with open(self.path, "w", encoding="utf-8") as target:
                    json.dump(self.values, target)


# ---- event pictures ----------------------------------------------------------------------------------------------

class EventPictures:
    """The pictures taken at a camera's events, kept on the controller (as Home Assistant's Nest integration keeps
    its event media): the newest KEPT_EVENTS, at most KEPT_EVENT_BYTES and KEPT_EVENT_DAYS per camera. In memory
    when there is no data folder."""

    def __init__(self, data_dir=None, folder="camera-events"):
        self.root = os.path.join(data_dir, folder) if data_dir else None
        self.lock = threading.Lock()
        self.memory = {}  # device id -> [{"id", "at", "event", "type", "data"}] (newest last)

    def _folder(self, device_id):
        return os.path.join(self.root, "".join(char for char in device_id if char.isalnum() or char in "-_"))

    def add(self, device_id, event, data, at=None):
        kind = picture_type(data)
        if kind is None:
            return None
        at = time.time() if at is None else at
        entry = {"id": "%d-%s" % (int(at * 1000), event), "at": at, "event": event, "type": kind}
        with self.lock:
            if self.root is None:
                self.memory.setdefault(device_id, []).append(dict(entry, data=data))
                self._trim_memory(device_id)
            else:
                folder = self._folder(device_id)
                os.makedirs(folder, exist_ok=True)
                with open(os.path.join(folder, entry["id"] + (".jpg" if kind == "image/jpeg" else ".png")), "wb") as target:
                    target.write(data)
                self._trim_folder(folder)
        return entry

    def _trim_memory(self, device_id):
        items = self.memory[device_id]
        cutoff = time.time() - KEPT_EVENT_DAYS * 86400
        items[:] = [item for item in items if item["at"] >= cutoff][-KEPT_EVENTS:]
        while sum(len(item["data"]) for item in items) > KEPT_EVENT_BYTES and len(items) > 1:
            items.pop(0)

    def _files(self, folder):
        found = []
        for name in os.listdir(folder) if os.path.isdir(folder) else []:
            stem, _, extension = name.rpartition(".")
            millis, _, event = stem.partition("-")
            if extension in ("jpg", "png") and millis.isdigit() and event in PICTURE_KINDS:
                found.append((int(millis) / 1000, event, name))
        return sorted(found)

    def _trim_folder(self, folder):
        files = self._files(folder)
        cutoff = time.time() - KEPT_EVENT_DAYS * 86400
        keep = [item for item in files if item[0] >= cutoff][-KEPT_EVENTS:]
        sizes = {name: os.path.getsize(os.path.join(folder, name)) for _, _, name in keep}
        while sum(sizes[name] for _, _, name in keep) > KEPT_EVENT_BYTES and len(keep) > 1:
            keep.pop(0)
        kept = {name for _, _, name in keep}
        for _, _, name in files:
            if name not in kept:
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass

    def list(self, device_id):
        """[{"id", "at", "event"}], newest first."""
        with self.lock:
            if self.root is None:
                return [{key: item[key] for key in ("id", "at", "event")} for item in reversed(self.memory.get(device_id, []))]
            return [{"id": name.rpartition(".")[0], "at": at, "event": event}
                    for at, event, name in reversed(self._files(self._folder(device_id)))]

    def get(self, device_id, picture_id):
        """(bytes, content type) of one kept picture, or None."""
        with self.lock:
            if self.root is None:
                for item in self.memory.get(device_id, []):
                    if item["id"] == picture_id:
                        return item["data"], item["type"]
                return None
            for _, _, name in self._files(self._folder(device_id)):
                if name.rpartition(".")[0] == picture_id:
                    with open(os.path.join(self._folder(device_id), name), "rb") as source:
                        data = source.read()
                    return data, picture_type(data)
        return None

    def forget(self, device_id):
        with self.lock:
            self.memory.pop(device_id, None)
            if self.root is not None:
                folder = self._folder(device_id)
                for _, _, name in self._files(folder):
                    try:
                        os.remove(os.path.join(folder, name))
                    except OSError:
                        pass


# ---- a drawn scene (simulated cameras) ---------------------------------------------------------------------------

def png(width, height, palette, pixels):
    """A palette PNG (colour type 3) from `pixels` (bytes, one palette index per pixel, rows top down)."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + bytes(pixels[row * width:(row + 1) * width]) for row in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", b"".join(bytes(colour) for colour in palette)) + chunk(b"IDAT", zlib.compress(rows, 1))
            + chunk(b"IEND", b""))


# A 3x5 font for the clock and the labels on the drawn picture.
FONT = {
    "0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111",
    "4": "101101111001001", "5": "111100111001111", "6": "111100111101111", "7": "111001001001001",
    "8": "111101111101111", "9": "111101111001111", ":": "000010000010000", "-": "000000111000000",
    " ": "000000000000000", ".": "000000000000010", "%": "101001010100101",
    "A": "010101111101101", "B": "110101110101110", "C": "011100100100011", "D": "110101101101110",
    "E": "111100110100111", "F": "111100110100100", "G": "011100101101011", "H": "101101111101101",
    "I": "111010010010111", "J": "001001001101010", "K": "101101110101101", "L": "100100100100111",
    "M": "101111111101101", "N": "110101101101101", "O": "010101101101010", "P": "110101110100100",
    "Q": "010101101110011", "R": "110101110101101", "S": "011100010001110", "T": "111010010010010",
    "U": "101101101101111", "V": "101101101101010", "W": "101101111111101", "X": "101101010101101",
    "Y": "101101010010010", "Z": "111001010100111",
}

# Palette: day colours, then night (grey-green infrared) colours at the same places + NIGHT.
DAY = [(135, 190, 235), (120, 170, 90), (90, 140, 70), (200, 80, 60), (235, 225, 205), (120, 80, 50), (60, 120, 50),
       (250, 220, 90), (40, 40, 40), (255, 255, 255), (30, 30, 30), (245, 160, 40), (80, 80, 200), (110, 110, 110)]
SKY, GRASS, FAR, ROOF, WALL, DOOR, TREE, SUN, PERSON, TEXT, SHADE, BOX, CAR, ROAD = range(len(DAY))
NIGHT_OF = lambda colour: (lambda grey: (grey // 2, grey, grey // 2))((colour[0] * 30 + colour[1] * 59 + colour[2] * 11) // 140)
PALETTE = DAY + [NIGHT_OF(colour) for colour in DAY]
NIGHT = len(DAY)

WORLD_W, WORLD_H = 1280, 480     # the whole scene; the view is a window of it (pan, tilt, zoom)


class Canvas:
    def __init__(self, width, height, fill):
        self.width, self.height = width, height
        self.pixels = bytearray([fill]) * (width * height)

    def rect(self, x0, y0, x1, y1, colour):
        x0, x1 = max(0, int(x0)), min(self.width, int(x1))
        if x1 <= x0:
            return
        row = bytes([colour]) * (x1 - x0)
        for y in range(max(0, int(y0)), min(self.height, int(y1))):
            self.pixels[y * self.width + x0:y * self.width + x1] = row

    def disc(self, cx, cy, radius, colour):
        for y in range(int(cy - radius), int(cy + radius) + 1):
            half = (radius * radius - (y - cy) ** 2) ** 0.5 if abs(y - cy) <= radius else -1
            if half >= 0:
                self.rect(cx - half, y, cx + half + 1, y + 1, colour)

    def triangle_up(self, x0, x1, top, bottom, colour):
        """A roof: its base x0..x1 at `bottom`, its tip at the middle at `top`."""
        height = max(1, bottom - top)
        for y in range(int(top), int(bottom)):
            half = (x1 - x0) / 2 * (y - top) / height
            middle = (x0 + x1) / 2
            self.rect(middle - half, y, middle + half + 1, y + 1, colour)

    def text(self, x, y, words, colour, size=2):
        for index, char in enumerate(words.upper()):
            glyph = FONT.get(char, FONT[" "])
            for bit, on in enumerate(glyph):
                if on == "1":
                    gx, gy = bit % 3, bit // 3
                    self.rect(x + index * 4 * size + gx * size, y + gy * size, x + index * 4 * size + (gx + 1) * size,
                              y + (gy + 1) * size, colour)


def draw_scene(width=320, height=180, **scene):
    """A simulated camera's picture (PNG bytes): see scene_canvas."""
    canvas = scene_canvas(width, height, **scene)
    return png(width, height, PALETTE, canvas.pixels)


def scene_canvas(width=320, height=180, pan=0.0, tilt=0.0, zoom=0.0, when=None, night=False, privacy=False,
                 visitor=None, car=False, covered=False, name="", label="SIMULATED"):
    """A simulated camera's picture as palette pixels (PALETTE): a house with a gate, trees and a sun; a clock and
    the camera's name in the corner. pan/tilt (-1..1) move the window over the scene and zoom (0..1) narrows it, so
    a PTZ move shows; `visitor` (0..1) is a person walking past the gate, `car` a car in the drive; privacy and a
    covered lens are black; at night the colours turn infrared grey-green. The video of a simulated camera is made
    from the same pixels (video.planes_from_palette)."""
    shift = NIGHT if night else 0
    canvas = Canvas(width, height, 10 + shift if privacy or covered else SKY + shift)
    if not privacy and not covered:
        view_w = WORLD_W / 2 * (1 - 0.7 * max(0.0, min(1.0, zoom)))
        view_h = view_w * height / width
        cx = WORLD_W / 2 + max(-1.0, min(1.0, pan)) * (WORLD_W - view_w) / 2
        cy = WORLD_H / 2 - max(-1.0, min(1.0, tilt)) * (WORLD_H - view_h) / 2
        scale = width / view_w
        X = lambda x: (x - (cx - view_w / 2)) * scale
        Y = lambda y: (y - (cy - view_h / 2)) * scale
        c = lambda colour: colour + shift
        canvas.disc(X(1050), Y(80), 30 * scale, c(SUN))
        canvas.rect(X(0), Y(300), X(WORLD_W), Y(WORLD_H), c(GRASS))
        canvas.rect(X(0), Y(300), X(WORLD_W), Y(310), c(FAR))
        canvas.rect(X(560), Y(380), X(720), Y(WORLD_H), c(ROAD))
        for x in (120, 260, 980, 1160):
            canvas.rect(X(x - 8), Y(240), X(x + 8), Y(320), c(DOOR))
            canvas.disc(X(x), Y(220), 45 * scale, c(TREE))
        canvas.triangle_up(X(440), X(840), Y(110), Y(200), c(ROOF))
        canvas.rect(X(470), Y(200), X(810), Y(380), c(WALL))
        canvas.rect(X(610), Y(280), X(670), Y(380), c(DOOR))
        canvas.rect(X(500), Y(230), X(570), Y(280), c(BOX))
        canvas.rect(X(710), Y(230), X(780), Y(280), c(BOX))
        if car:
            canvas.rect(X(580), Y(400), X(700), Y(440), c(CAR))
            canvas.disc(X(600), Y(442), 10 * scale, c(SHADE))
            canvas.disc(X(680), Y(442), 10 * scale, c(SHADE))
        if visitor is not None:
            px = 300 + 700 * max(0.0, min(1.0, visitor))
            canvas.disc(X(px), Y(330), 11 * scale, c(PERSON))
            canvas.rect(X(px - 9), Y(340), X(px + 9), Y(390), c(PERSON))
            canvas.rect(X(px - 9), Y(390), X(px - 3), Y(420), c(PERSON))
            canvas.rect(X(px + 3), Y(390), X(px + 9), Y(420), c(PERSON))
    clock = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() if when is None else when))
    canvas.rect(0, height - 16, width, height, SHADE + shift)
    canvas.text(4, height - 13, clock, TEXT + shift)
    if name:
        canvas.text(4, 4, name[:24], TEXT + shift)
    if label:
        canvas.text(width - 4 - len(label) * 8, 4, label, BOX + shift)
    if privacy:
        canvas.text(width // 2 - 7 * 8 // 2 * 1, height // 2 - 5, "PRIVACY", TEXT + shift)
    return canvas
