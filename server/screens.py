"""Screens: views a user builds for a wall tablet, a kitchen panel or a TV – a background with glass tiles on a fixed
grid, each tile one device (or one channel of it) shown by its usual widget. Each user's own: nobody else sees or
edits them, an admin neither. A tile may only hold a device the user has access to (checked when saving and again
when listing).
"""

import json
import re
import time
import uuid

from server.errors import ApiFailure

# Screen types: aspect and grid. The cells are about 4:3, like the dashboard's (184 × 136 px), so every widget
# looks as it does there. Kept in step with SCREEN_TYPES in shared/ui (screens.ts).
TYPES = {
    "tablet_landscape": {"aspect": (3, 2), "cols": 6, "rows": 5},
    "tablet_portrait": {"aspect": (2, 3), "cols": 4, "rows": 8},
    "phone": {"aspect": (9, 19.5), "cols": 2, "rows": 6},
    "tv": {"aspect": (16, 9), "cols": 8, "rows": 6},
}
# Widget size -> cells (columns, rows), as WIDGET_SPAN on the dashboard.
SPANS = {"small": (1, 1), "medium": (2, 1), "large": (2, 2)}
BUILTIN_BACKGROUNDS = ("aurora", "dusk", "slate")
# How the tiles look on the background: "frosted" glass (a strong veil, readable on anything) or "clear" glass
# (see-through and blurred; its text turns light or dark by the background's brightness, in the browser).
TILE_STYLES = ("frosted", "clear")
# Tiles of the Screen itself, not of a device (target SCREEN_TARGET): a clock with the date.
SCREEN_TARGET = "$screen"
SCREEN_ITEMS = ("clock",)
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
DIM_LEVELS = (50, 70, 85)
IMAGE_TYPES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "image/webp": b"RIFF"}
MAX_IMAGE_BYTES = 3 * 1024 * 1024
MAX_SCREENS = 30
# Live video tiles (a camera's) a Screen may have at once: the tablet showing it decodes each (an admin's setting).
LIVE_LIMIT_DEFAULT, LIVE_LIMIT_MAX = 4, 16
ID = re.compile(r"s-[0-9a-f]{12}")
IMAGE_ID = re.compile(r"i-[0-9a-f]{16}")


def create_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS screens (
        id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL, background TEXT NOT NULL,
        position INTEGER NOT NULL, created_at REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS screen_tiles (
        screen_id TEXT NOT NULL, target TEXT NOT NULL, device_id TEXT NOT NULL,
        col INTEGER NOT NULL, row INTEGER NOT NULL, size TEXT NOT NULL CHECK(size IN ('small', 'medium', 'large')),
        PRIMARY KEY (screen_id, target, device_id))""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(screens)")}
    if "tile_style" not in columns:
        db.execute("ALTER TABLE screens ADD COLUMN tile_style TEXT NOT NULL DEFAULT 'frosted'")
    # Kiosk: locked (left only by a long press's menu), and dimmed at night ({"from", "to", "level"} or null).
    if "locked" not in columns:
        db.execute("ALTER TABLE screens ADD COLUMN locked INTEGER NOT NULL DEFAULT 0")
    if "night" not in columns:
        db.execute("ALTER TABLE screens ADD COLUMN night TEXT")
    tile_columns = {row[1] for row in db.execute("PRAGMA table_info(screen_tiles)")}
    if "live" not in tile_columns:  # a camera's tile plays its live video (else a picture now and then)
        db.execute("ALTER TABLE screen_tiles ADD COLUMN live INTEGER NOT NULL DEFAULT 0")
    db.execute("CREATE TABLE IF NOT EXISTS screen_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS screen_images (
        id TEXT PRIMARY KEY, user_id TEXT NOT NULL, mime TEXT NOT NULL, data BLOB NOT NULL, created_at REAL NOT NULL)""")


def forget_user(db, user_id):
    """A deleted user's screens, tiles and pictures (inside the caller's transaction)."""
    db.execute("DELETE FROM screen_tiles WHERE screen_id IN (SELECT id FROM screens WHERE user_id = ?)", (user_id,))
    db.execute("DELETE FROM screens WHERE user_id = ?", (user_id,))
    db.execute("DELETE FROM screen_images WHERE user_id = ?", (user_id,))


def forget_device(db, target, device_id):
    """A removed device's tiles, its channels' too (inside the caller's transaction)."""
    db.execute("DELETE FROM screen_tiles WHERE target = ? AND (device_id = ? OR device_id LIKE ?)",
               (target, device_id, device_id + "#%"))


def move_device(db, source, device_id, dest):
    """A device handed to another controller: its tiles follow it."""
    db.execute("UPDATE OR IGNORE screen_tiles SET target = ? WHERE target = ? AND (device_id = ? OR device_id LIKE ?)",
               (dest, source, device_id, device_id + "#%"))


def forget_controller(db, target):
    db.execute("DELETE FROM screen_tiles WHERE target = ?", (target,))


def _fail(code, message, field=None):
    raise ApiFailure(400, code, message, {field: code} if field else None)


def clean_name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 60 or any(ord(char) < 32 for char in value):
        _fail("invalid_name", "A name of 1-60 characters", "name")
    return " ".join(value.split())


def image_type(data, declared):
    """The picture's MIME type when it is what it says (by its first bytes), else None."""
    magic = IMAGE_TYPES.get(declared)
    if magic is None or not data.startswith(magic):
        return None
    if declared == "image/webp" and data[8:12] != b"WEBP":
        return None
    return declared


class Screens:
    def __init__(self, db, lock, accounts, device_keys, changed=lambda: None, now=time.time):
        """device_keys() -> the (target, device id) of every device now, and (target, "<id>#<n>") of their channels."""
        self.db, self.lock, self.accounts = db, lock, accounts
        self.device_keys, self.changed, self.now = device_keys, changed, now
        with lock, db:
            create_tables(db)

    # ---- reading --------------------------------------------------------------------------------------------

    def _allowed(self, user, target, device_id, existing):
        if target == SCREEN_TARGET:
            return device_id in SCREEN_ITEMS  # the Screen's own (a clock): nothing of a device
        if (target, device_id) not in existing:
            return False
        base, _, channel = device_id.partition("#")
        level = self.accounts.level(user, target, base, int(channel) if channel.isdigit() else None)
        return level in ("view", "control")

    def list(self, user):
        """The user's screens in their order, each tile marked whether it may show its device now."""
        with self.lock:
            rows = self.db.execute("SELECT * FROM screens WHERE user_id = ? ORDER BY position, created_at",
                                   (user["id"],)).fetchall()
            tiles = {}
            for row in self.db.execute("""SELECT t.* FROM screen_tiles t JOIN screens s ON s.id = t.screen_id
                    WHERE s.user_id = ? ORDER BY t.row, t.col""", (user["id"],)):
                tiles.setdefault(row["screen_id"], []).append(dict(row))
        existing = self.device_keys() if tiles else set()
        limit = self.live_limit()
        return [{"id": row["id"], "name": row["name"], "type": row["type"], "background": row["background"],
                 "tile_style": row["tile_style"], "locked": bool(row["locked"]),
                 "night": json.loads(row["night"]) if row["night"] else None, "live_limit": limit,
                 "tiles": [{"target": tile["target"], "device_id": tile["device_id"], "col": tile["col"], "row": tile["row"],
                            "size": tile["size"], "live": bool(tile["live"]),
                            "allowed": self._allowed(user, tile["target"], tile["device_id"], existing)}
                           for tile in tiles.get(row["id"], [])]}
                for row in rows]

    def live_limit(self):
        """How many live video tiles a Screen may have (an admin's setting; LIVE_LIMIT_DEFAULT)."""
        with self.lock:
            row = self.db.execute("SELECT value FROM screen_settings WHERE key = 'live_limit'").fetchone()
        return int(row["value"]) if row else LIVE_LIMIT_DEFAULT

    def set_live_limit(self, value):
        if type(value) is not int or not 1 <= value <= LIVE_LIMIT_MAX:
            _fail("invalid_live_limit", "1-%d live videos" % LIVE_LIMIT_MAX, "live_limit")
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO screen_settings (key, value) VALUES ('live_limit', ?)", (str(value),))
        self.changed()

    def _own(self, user, screen_id):
        """The user's own screen row; another user's is as unknown as a missing one."""
        if not isinstance(screen_id, str) or not ID.fullmatch(screen_id):
            raise ApiFailure(404, "unknown_screen", "Screen not found")
        row = self.db.execute("SELECT * FROM screens WHERE id = ? AND user_id = ?", (screen_id, user["id"])).fetchone()
        if row is None:
            raise ApiFailure(404, "unknown_screen", "Screen not found")
        return row

    def _background(self, user, value):
        if isinstance(value, str) and value.startswith("builtin:") and value[8:] in BUILTIN_BACKGROUNDS:
            return value
        if isinstance(value, str) and value.startswith("image:") and IMAGE_ID.fullmatch(value[6:]) and self.db.execute(
                "SELECT 1 FROM screen_images WHERE id = ? AND user_id = ?", (value[6:], user["id"])).fetchone():
            return value
        _fail("invalid_background", "Pick a background", "background")

    # ---- changing -------------------------------------------------------------------------------------------

    def create(self, user, data):
        name = clean_name(data.get("name"))
        if data.get("type") not in TYPES:
            _fail("invalid_type", "Pick a screen type", "type")
        with self.lock, self.db:
            background = self._background(user, data.get("background", "builtin:" + BUILTIN_BACKGROUNDS[0]))
            count = self.db.execute("SELECT COUNT(*) FROM screens WHERE user_id = ?", (user["id"],)).fetchone()[0]
            if count >= MAX_SCREENS:
                raise ApiFailure(409, "too_many_screens", "At most %d screens" % MAX_SCREENS)
            screen_id = "s-" + uuid.uuid4().hex[:12]
            self.db.execute("""INSERT INTO screens (id, user_id, name, type, background, position, created_at, tile_style)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (screen_id, user["id"], name, data["type"], background, count, self.now(),
                                                    self._tile_style(data.get("tile_style", "frosted"))))
        self.changed()
        return screen_id

    @staticmethod
    def _night(value):
        """Night dimming: null (none) or {"from": "HH:MM", "to": "HH:MM", "level": 50 | 70 | 85} (% darker)."""
        if value is None:
            return None
        if not isinstance(value, dict) or set(value) != {"from", "to", "level"} \
                or not all(isinstance(value[key], str) and TIME.fullmatch(value[key]) for key in ("from", "to")) \
                or value["from"] == value["to"] or value["level"] not in DIM_LEVELS:
            _fail("invalid_night", "Night dimming needs a start, an end and a level", "night")
        return json.dumps({"from": value["from"], "to": value["to"], "level": value["level"]})

    @staticmethod
    def _tile_style(value):
        if value not in TILE_STYLES:
            _fail("invalid_tile_style", "Pick how the tiles look", "tile_style")
        return value

    def update(self, user, data):
        """Name, background and the tiles' look; the type stays (the tiles are laid out for its grid)."""
        with self.lock, self.db:
            row = self._own(user, data.get("id"))
            name = clean_name(data["name"]) if "name" in data else row["name"]
            background = self._background(user, data["background"]) if "background" in data else row["background"]
            style = self._tile_style(data["tile_style"]) if "tile_style" in data else row["tile_style"]
            if "locked" in data and type(data["locked"]) is not bool:
                _fail("invalid_locked", "Locked is true or false", "locked")
            locked = data["locked"] if "locked" in data else bool(row["locked"])
            night = self._night(data["night"]) if "night" in data else row["night"]
            self.db.execute("UPDATE screens SET name = ?, background = ?, tile_style = ?, locked = ?, night = ? WHERE id = ?",
                            (name, background, style, int(locked), night, row["id"]))
            self._drop_unused_images(user)
        self.changed()

    def delete(self, user, screen_id):
        with self.lock, self.db:
            row = self._own(user, screen_id)
            self.db.execute("DELETE FROM screen_tiles WHERE screen_id = ?", (row["id"],))
            self.db.execute("DELETE FROM screens WHERE id = ?", (row["id"],))
            self._drop_unused_images(user)
        self.changed()

    def save_tiles(self, user, screen_id, tiles):
        """The whole layout at once: every tile inside the grid, none overlapping, each a device the user may see."""
        with self.lock:
            row = self._own(user, screen_id)
        grid = TYPES[row["type"]]
        if not isinstance(tiles, list) or len(tiles) > grid["cols"] * grid["rows"]:
            _fail("invalid_tiles", "Too many tiles", "tiles")
        taken, seen, clean = set(), set(), []
        existing = self.device_keys() if tiles else set()
        for index, tile in enumerate(tiles):
            field = "tiles.%d" % index
            if not isinstance(tile, dict) or not isinstance(tile.get("target"), str) or not isinstance(tile.get("device_id"), str) \
                    or not 0 < len(tile["target"]) <= 128 or not 0 < len(tile["device_id"]) <= 140 \
                    or tile.get("size") not in SPANS or type(tile.get("col")) is not int or type(tile.get("row")) is not int:
                _fail("invalid_tiles", "A tile needs a device, a size and a place", field)
            width, height = SPANS[tile["size"]]
            if tile["col"] < 0 or tile["row"] < 0 or tile["col"] + width > grid["cols"] or tile["row"] + height > grid["rows"]:
                _fail("outside_grid", "A tile is outside the screen", field)
            cells = {(tile["col"] + x, tile["row"] + y) for x in range(width) for y in range(height)}
            if cells & taken:
                _fail("overlap", "Two tiles overlap", field)
            key = (tile["target"], tile["device_id"])
            if key in seen:
                _fail("duplicate_tile", "A device is on the screen twice", field)
            if not self._allowed(user, *key, existing):
                raise ApiFailure(403, "forbidden", "No access to this device", {field: "forbidden"})
            if "live" in tile and type(tile["live"]) is not bool:
                _fail("invalid_tiles", "A tile's live video is on or off", field)
            taken |= cells
            seen.add(key)
            clean.append((row["id"], tile["target"], tile["device_id"], tile["col"], tile["row"], tile["size"],
                          int(tile.get("live") is True)))
        limit = self.live_limit()
        if sum(item[6] for item in clean) > limit:
            _fail("too_many_live", "At most %d live videos on a Screen" % limit, "tiles")
        with self.lock, self.db:
            self._own(user, screen_id)  # still there
            self.db.execute("DELETE FROM screen_tiles WHERE screen_id = ?", (row["id"],))
            self.db.executemany("INSERT INTO screen_tiles (screen_id, target, device_id, col, row, size, live) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?)", clean)
        self.changed()

    # ---- pictures -------------------------------------------------------------------------------------------

    def upload_background(self, user, screen_id, data, declared):
        """A picture of the user's own for the screen's background (PNG, JPEG or WebP, at most 3 MB). It is only
        kept: it becomes the background when the screen is saved with it (`update`); pictures no screen shows are
        dropped at the next upload or change."""
        mime = image_type(data, declared) if isinstance(data, (bytes, bytearray)) else None
        if mime is None:
            raise ApiFailure(415, "invalid_image", "PNG, JPEG or WebP only")
        if len(data) > MAX_IMAGE_BYTES:
            raise ApiFailure(413, "image_too_large", "At most 3 MB")
        image_id = "i-" + uuid.uuid4().hex[:16]
        with self.lock, self.db:
            self._own(user, screen_id)
            self._drop_unused_images(user)  # an earlier upload that was never saved
            self.db.execute("INSERT INTO screen_images VALUES (?, ?, ?, ?, ?)", (image_id, user["id"], mime, bytes(data), self.now()))
        return "image:" + image_id

    def image(self, user, image_id):
        """(MIME type, bytes) of the user's own picture; anyone else's is not found."""
        if not isinstance(image_id, str) or not IMAGE_ID.fullmatch(image_id):
            raise ApiFailure(404, "unknown_image", "Picture not found")
        with self.lock:
            row = self.db.execute("SELECT mime, data FROM screen_images WHERE id = ? AND user_id = ?",
                                  (image_id, user["id"])).fetchone()
        if row is None:
            raise ApiFailure(404, "unknown_image", "Picture not found")
        return row["mime"], bytes(row["data"])

    def _drop_unused_images(self, user):
        """Pictures no screen of the user shows any more (inside the caller's transaction)."""
        self.db.execute("""DELETE FROM screen_images WHERE user_id = ? AND 'image:' || id NOT IN (
            SELECT background FROM screens WHERE user_id = ?)""", (user["id"], user["id"]))
