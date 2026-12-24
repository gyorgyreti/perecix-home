"""Screens: each user's own views with tiles on a fixed grid (screens.py)."""
import sqlite3
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import screens  # noqa: E402
from server.errors import ApiFailure  # noqa: E402

ADMIN = {"id": "admin", "role": "admin"}
ANNA = {"id": "anna", "role": "user"}
BELA = {"id": "bela", "role": "user"}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 50


class FakeAccounts:
    def __init__(self):
        self.levels = {}  # (user id, target, device id, channel) -> level

    def level(self, user, target, device_id="", channel=None):
        if user["role"] == "admin":
            return "control"
        return self.levels.get((user["id"], target, device_id, channel)) or self.levels.get((user["id"], target, device_id, None))


class ScreensTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.accounts = FakeAccounts()
        self.devices = {("edge", "lamp"), ("edge", "plug"), ("edge", "2pm"), ("edge", "2pm#1"), ("edge", "2pm#2")}
        self.store = screens.Screens(self.db, threading.Lock(), self.accounts, lambda: set(self.devices))
        self.accounts.levels[("anna", "edge", "lamp", None)] = "control"
        self.accounts.levels[("anna", "edge", "2pm", 1)] = "view"

    def tearDown(self):
        self.db.close()

    def new(self, user=ANNA, **data):
        return self.store.create(user, {"name": "Konyha panel", "type": "tablet_landscape", **data})

    def tile(self, device_id, col, row, size="small", target="edge"):
        return {"target": target, "device_id": device_id, "col": col, "row": row, "size": size}

    def failure(self, call, *args):
        with self.assertRaises(ApiFailure) as caught:
            call(*args)
        return caught.exception

    def test_create_list_and_rename(self):
        first = self.new()
        second = self.new(name="TV", type="tv", background="builtin:dusk")
        listed = self.store.list(ANNA)
        self.assertEqual([(item["name"], item["type"], item["background"]) for item in listed],
                         [("Konyha panel", "tablet_landscape", "builtin:aurora"), ("TV", "tv", "builtin:dusk")])
        self.store.update(ANNA, {"id": first, "name": "  Fali   tablet ", "background": "builtin:slate"})
        self.assertEqual([(item["id"], item["name"], item["background"]) for item in self.store.list(ANNA)],
                         [(first, "Fali tablet", "builtin:slate"), (second, "TV", "builtin:dusk")], "in the order made")
        for data, code in (({"name": ""}, "invalid_name"), ({"type": "watch"}, "invalid_type"),
                           ({"background": "builtin:nope"}, "invalid_background"),
                           ({"background": "https://example.invalid/x.png"}, "invalid_background")):
            with self.subTest(code=code):
                self.assertEqual(self.failure(lambda: self.new(**data)).code, code)  # noqa: B023 (called at once, in this round)

    def test_the_tiles_look_frosted_or_clear(self):
        screen = self.new()
        self.assertEqual(self.store.list(ANNA)[0]["tile_style"], "frosted")
        self.store.update(ANNA, {"id": screen, "tile_style": "clear"})
        self.assertEqual(self.store.list(ANNA)[0]["tile_style"], "clear")
        self.store.update(ANNA, {"id": screen, "name": "Another name"})
        self.assertEqual(self.store.list(ANNA)[0]["tile_style"], "clear", "another change keeps it")
        self.assertEqual(self.failure(self.store.update, ANNA, {"id": screen, "tile_style": "neon"}).code, "invalid_tile_style")
        self.assertEqual(self.failure(lambda: self.new(tile_style="neon")).code, "invalid_tile_style")
        self.assertEqual(self.new(name="TV", tile_style="clear") and self.store.list(ANNA)[1]["tile_style"], "clear")

    def test_kiosk_lock_night_dimming_and_the_clock(self):
        screen = self.new()
        item = self.store.list(ANNA)[0]
        self.assertEqual((item["locked"], item["night"]), (False, None))
        night = {"from": "22:00", "to": "06:30", "level": 70}
        self.store.update(ANNA, {"id": screen, "locked": True, "night": night})
        item = self.store.list(ANNA)[0]
        self.assertEqual((item["locked"], item["night"]), (True, night))
        self.store.update(ANNA, {"id": screen, "night": None})
        self.assertIsNone(self.store.list(ANNA)[0]["night"])
        for bad in ({"from": "22:00", "to": "22:00", "level": 70}, {"from": "25:00", "to": "06:00", "level": 70},
                    {"from": "22:00", "to": "06:00", "level": 40}, {"from": "22:00", "to": "06:00"}, "22-06"):
            with self.subTest(night=bad):
                self.assertEqual(self.failure(self.store.update, ANNA, {"id": screen, "night": bad}).code, "invalid_night")
        self.assertEqual(self.failure(self.store.update, ANNA, {"id": screen, "locked": "yes"}).code, "invalid_locked")
        # The clock is the Screen's own tile: no device, no access needed, once.
        clock = {"target": screens.SCREEN_TARGET, "device_id": "clock", "col": 0, "row": 0, "size": "medium"}
        self.store.save_tiles(ANNA, screen, [clock, self.tile("lamp", 2, 0)])
        self.assertEqual([(tile["device_id"], tile["allowed"]) for tile in self.store.list(ANNA)[0]["tiles"]],
                         [("clock", True), ("lamp", True)])
        self.assertEqual(self.failure(self.store.save_tiles, ANNA, screen, [dict(clock, device_id="weather")]).code, "forbidden")

    def test_an_older_database_gets_the_column(self):
        db = sqlite3.connect(":memory:")
        db.execute("""CREATE TABLE screens (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL,
            background TEXT NOT NULL, position INTEGER NOT NULL, created_at REAL NOT NULL)""")
        db.execute("INSERT INTO screens VALUES ('s-000000000001', 'anna', 'Old', 'tv', 'builtin:dusk', 0, 0)")
        screens.create_tables(db)
        self.assertEqual(db.execute("SELECT tile_style FROM screens").fetchone()[0], "frosted")
        db.close()

    def test_live_video_tiles_up_to_the_admins_limit(self):
        """A camera's tile may play its live video; a Screen has at most the admin's limit of them (4 by default)."""
        self.devices |= {("edge", "cam%d" % index) for index in range(6)}
        for index in range(6):
            self.accounts.levels[("anna", "edge", "cam%d" % index, None)] = "view"
        screen = self.new()
        live = [dict(self.tile("cam%d" % index, index, 0), live=True) for index in range(5)]
        self.assertEqual(self.store.live_limit(), 4)
        self.assertEqual(self.failure(self.store.save_tiles, ANNA, screen, live).code, "too_many_live")
        self.store.save_tiles(ANNA, screen, live[:4] + [self.tile("cam5", 5, 0)])
        listed = self.store.list(ANNA)[0]
        self.assertEqual(([tile["live"] for tile in listed["tiles"]], listed["live_limit"]), ([True] * 4 + [False], 4))
        self.store.set_live_limit(5)
        self.store.save_tiles(ANNA, screen, live)
        self.assertEqual(self.store.list(ANNA)[0]["live_limit"], 5)
        for wrong in (0, 17, "4", None):
            with self.subTest(limit=wrong):
                self.assertEqual(self.failure(self.store.set_live_limit, wrong).code, "invalid_live_limit")
        self.assertEqual(self.failure(self.store.save_tiles, ANNA, screen, [dict(live[0], live="yes")]).code, "invalid_tiles")

    def test_tiles_fit_the_grid_and_never_overlap(self):
        screen = self.new()  # 6 x 5
        self.store.save_tiles(ANNA, screen, [self.tile("lamp", 0, 0, "large"), self.tile("2pm#1", 2, 0, "medium")])
        tiles = self.store.list(ANNA)[0]["tiles"]
        self.assertEqual([(item["device_id"], item["col"], item["row"], item["size"], item["allowed"]) for item in tiles],
                         [("lamp", 0, 0, "large", True), ("2pm#1", 2, 0, "medium", True)])
        cases = [([self.tile("lamp", 5, 0, "medium")], "outside_grid"),
                 ([self.tile("lamp", 0, 4, "large")], "outside_grid"),
                 ([self.tile("lamp", -1, 0)], "outside_grid"),
                 ([self.tile("lamp", 0, 0, "large"), self.tile("2pm#1", 1, 1)], "overlap"),
                 ([self.tile("lamp", 0, 0), self.tile("lamp", 3, 3)], "duplicate_tile"),
                 ([self.tile("lamp", 0, 0, "huge")], "invalid_tiles"),
                 ([{"target": "edge", "device_id": "lamp"}], "invalid_tiles")]
        for tiles, code in cases:
            with self.subTest(code=code):
                self.assertEqual(self.failure(self.store.save_tiles, ANNA, screen, tiles).code, code)
        self.assertEqual(len(self.store.list(ANNA)[0]["tiles"]), 2, "a refused layout changes nothing")

    def test_only_devices_the_user_may_see(self):
        screen = self.new()
        for device_id in ("plug", "2pm#2", "2pm", "gone"):
            with self.subTest(device=device_id):
                failure = self.failure(self.store.save_tiles, ANNA, screen, [self.tile(device_id, 0, 0)])
                self.assertEqual((failure.status, failure.code), (403, "forbidden"))
        # An admin may put any device on their own screen, but not one that is not there.
        admins = self.new(ADMIN)
        self.store.save_tiles(ADMIN, admins, [self.tile("plug", 0, 0)])
        self.assertEqual(self.failure(self.store.save_tiles, ADMIN, admins, [self.tile("gone", 0, 0)]).code, "forbidden")

    def test_access_is_checked_again_when_listing(self):
        screen = self.new()
        self.store.save_tiles(ANNA, screen, [self.tile("lamp", 0, 0), self.tile("2pm#1", 1, 0)])
        del self.accounts.levels[("anna", "edge", "lamp", None)]
        self.devices.discard(("edge", "2pm#1"))
        self.assertEqual([item["allowed"] for item in self.store.list(ANNA)[0]["tiles"]], [False, False])

    def test_nobody_else_sees_or_changes_a_screen_not_even_an_admin(self):
        screen = self.new()
        self.assertEqual(self.store.list(BELA), [])
        self.assertEqual(self.store.list(ADMIN), [])
        for user in (BELA, ADMIN):
            for call, args in ((self.store.update, ({"id": screen, "name": "X"},)), (self.store.delete, (screen,)),
                               (self.store.save_tiles, (screen, [])), (self.store.upload_background, (screen, PNG, "image/png"))):
                with self.subTest(user=user["id"], call=call.__name__):
                    self.assertEqual(self.failure(call, user, *args).status, 404)
        self.assertEqual(len(self.store.list(ANNA)), 1)

    def test_background_pictures(self):
        screen = self.new()
        background = self.store.upload_background(ANNA, screen, PNG, "image/png")
        self.assertEqual(self.store.list(ANNA)[0]["background"], "builtin:aurora", "kept, not yet the background")
        self.store.update(ANNA, {"id": screen, "background": background})  # saved with it
        self.assertEqual(self.store.list(ANNA)[0]["background"], background)
        image_id = background.split(":", 1)[1]
        self.assertEqual(self.store.image(ANNA, image_id), ("image/png", PNG))
        self.assertEqual(self.failure(self.store.image, BELA, image_id).status, 404, "only its owner gets it")
        self.assertEqual(self.failure(self.store.image, ADMIN, image_id).status, 404)
        # Another user cannot point their screen at it either.
        self.assertEqual(self.failure(lambda: self.new(BELA, background=background)).code, "invalid_background")
        # A new picture saved instead of the old one: the old one goes.
        newer = self.store.upload_background(ANNA, screen, WEBP, "image/webp")
        self.assertEqual(self.store.image(ANNA, image_id)[0], "image/png", "still shown until the new one is saved")
        self.store.update(ANNA, {"id": screen, "background": newer})
        self.assertEqual(self.failure(self.store.image, ANNA, image_id).status, 404)
        self.assertEqual(self.store.image(ANNA, newer.split(":", 1)[1])[0], "image/webp")
        # An upload never saved is dropped at the next upload.
        unsaved = self.store.upload_background(ANNA, screen, PNG, "image/png")
        self.store.upload_background(ANNA, screen, PNG, "image/png")
        self.assertEqual(self.failure(self.store.image, ANNA, unsaved.split(":", 1)[1]).status, 404)
        self.assertEqual(self.store.image(ANNA, newer.split(":", 1)[1])[0], "image/webp", "the saved one stays")
        for data, mime, status in ((b"<svg/>", "image/svg+xml", 415), (PNG, "image/jpeg", 415), (b"GIF89a", "image/png", 415),
                                   (PNG + b"\x00" * screens.MAX_IMAGE_BYTES, "image/png", 413)):
            with self.subTest(mime=mime, status=status):
                self.assertEqual(self.failure(self.store.upload_background, ANNA, screen, data, mime).status, status)
        # Back to a built-in one: the picture is no longer kept.
        self.store.update(ANNA, {"id": screen, "background": "builtin:aurora"})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM screen_images").fetchone()[0], 0)

    def test_deleting_a_screen_a_device_or_a_user(self):
        screen = self.new()
        self.store.save_tiles(ANNA, screen, [self.tile("lamp", 0, 0), self.tile("2pm#1", 1, 0)])
        self.store.update(ANNA, {"id": screen, "background": self.store.upload_background(ANNA, screen, PNG, "image/png")})
        with self.db:
            screens.forget_device(self.db, "edge", "2pm")
        self.assertEqual([item["device_id"] for item in self.store.list(ANNA)[0]["tiles"]], ["lamp"])
        with self.db:
            screens.move_device(self.db, "edge", "lamp", "edge-2")
        self.devices.add(("edge-2", "lamp"))
        self.accounts.levels[("anna", "edge-2", "lamp", None)] = "control"
        self.assertEqual([(item["target"], item["allowed"]) for item in self.store.list(ANNA)[0]["tiles"]], [("edge-2", True)])
        other = self.new()
        self.store.delete(ANNA, other)
        self.assertEqual(len(self.store.list(ANNA)), 1)
        with self.db:
            screens.forget_user(self.db, "anna")
        for table in ("screens", "screen_tiles", "screen_images"):
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0], 0, table)

    def test_the_types_give_cells_like_the_dashboards(self):
        for name, kind in screens.TYPES.items():
            width, height = kind["aspect"]
            cell = (width / kind["cols"]) / (height / kind["rows"])
            with self.subTest(type=name):
                self.assertTrue(1.2 <= cell <= 1.4, "cell aspect %.2f" % cell)


if __name__ == "__main__":
    unittest.main()
