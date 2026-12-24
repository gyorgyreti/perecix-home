"""The Android TV driver on its mock: power as a toggle, volume through Cast, keys and apps, pairing with a code."""

import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers import androidtv  # noqa: E402
from drivers._core.address import Address  # noqa: E402
from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.androidtv import protocol  # noqa: E402
from drivers.androidtv.driver import AndroidTvDriver  # noqa: E402
from drivers.androidtv.mock import MockPairing, MockTv, MockTvConnection  # noqa: E402

FOLDER = ROOT / "drivers" / "androidtv"
TV_ADDRESS = "0123456789abcdef0123456789abcdef"
DEVICE = {"id": "d-tv", "name": "Living room TV", "address": TV_ADDRESS, "ip": "192.168.0.60", "key": {"cert": "c", "key": "k"}}
MEDIA = Address("d-tv", 1, "media")


class AndroidTvDriverTest(unittest.TestCase):
    def setUp(self):
        self.tv = MockTv(on=False, volume=20)
        self.links = {}

        def factory(record):
            self.links[record["id"]] = MockTvConnection(record, self.tv)
            return self.links[record["id"]]

        self.driver = AndroidTvDriver(connection_factory=factory, pairing_factory=lambda ip, credentials: MockPairing(self.tv),
                                      log=lambda text: None)

    def media(self):
        return self.driver.read_state(DEVICE).channels[0].capabilities[0]

    def test_the_model_is_one_media_capability(self):
        model = self.driver.read_state(DEVICE)
        self.assertEqual((model.model, model.online, model.problem), ("Sony BRAVIA 4K UR2", True, None))
        item = model.channels[0].capabilities[0]
        self.assertEqual((item.type, item.device_class), ("media", "tv"))
        self.assertEqual(item.state, {"on": False, "volume": 20, "muted": False, "app": None, "source": None})
        self.assertEqual(item.options["apps"], list(protocol.APPS))
        default_catalog().check_instance(item)

    def test_power_is_a_toggle_sent_only_when_it_changes_anything(self):
        self.driver.execute(DEVICE, MEDIA, {"set": {"on": True}})
        self.driver.execute(DEVICE, MEDIA, {"set": {"on": True}})  # already on: no second toggle
        self.assertEqual(self.tv.keys, [protocol.KEYCODES["power"]])
        self.assertTrue(self.media().state["on"])
        self.driver.execute(DEVICE, MEDIA, {"set": {"on": False}})
        self.assertFalse(self.tv.on)

    def test_a_tv_whose_link_is_down_is_woken_through_cast(self):
        self.driver.read_state(DEVICE)
        self.links["d-tv"].connected.clear()
        self.driver.execute(DEVICE, MEDIA, {"set": {"on": True}})
        self.assertTrue(self.tv.on)
        self.assertEqual(self.tv.keys, [])
        self.tv.cast = False
        self.tv.on = False
        self.driver._state["d-tv"]["on"] = False
        with self.assertRaises(DriverError) as raised:
            self.driver.execute(DEVICE, MEDIA, {"set": {"on": True}})
        self.assertEqual(raised.exception.code, "unreachable")

    def test_the_ui_key_list_is_the_protocols(self):
        """packages/android-tv/src/keycodes.ts (the "any key" picker) is generated from the protocol: same keys, every
        name accepted, every row explained in both languages (devtool/python/androidtv_keys.py writes it)."""
        source = (Path(__file__).resolve().parent.parent / "packages" / "android-tv" / "src" / "keycodes.ts").read_text("utf-8")
        rows = [json.loads(line.strip().rstrip(",")) for line in source.splitlines() if line.startswith("  [")]
        self.assertEqual(sorted(code for _, code, _, _ in rows), sorted(protocol.ANDROID_KEYCODES.values()))
        for name, code, hu, en in rows:
            self.assertEqual(protocol.key_code("KEYCODE_" + name), code, name)
            self.assertTrue(hu and en and len(hu.split()) <= 4 and len(en.split()) <= 4, name)

    def test_every_key_long_press_text_any_app_and_channels(self):
        self.driver.read_state(DEVICE)
        act = lambda action, **args: self.driver.execute(DEVICE, MEDIA, {"action": action, "args": args})  # noqa: E731
        act("press", key="assist", direction="short")
        act("press", key="KEYCODE_PROG_RED", direction="short")
        self.assertEqual(self.tv.keys[-2:], [219, 183], "the full Android key set, by our name or Android's")
        act("press", key="ok", direction="start_long")
        self.assertEqual(self.tv.held, [23])
        act("press", key="ok", direction="end_long")
        self.assertEqual((self.tv.held, self.tv.keys[-1]), ([], ("long", 23)), "a long press: down, then up")
        act("text", text="Bluey")
        self.assertEqual(self.tv.typed, ["Bluey"])
        act("open", app="com.disney.disneyplus")
        self.assertEqual(self.tv.app_package, "com.disney.disneyplus", "any app by its package name")
        act("open", app="https://www.youtube.com")
        self.assertEqual(self.tv.app_package, "com.google.android.youtube.tv", "a link opens its app")
        act("channel", number=123)
        self.assertEqual(self.tv.keys[-3:], [8, 9, 10], "the channel's digits one by one")
        for bad in (("press", {"key": "no_such_key", "direction": "short"}), ("text", {"text": ""}), ("open", {"app": " "})):
            with self.subTest(bad=bad), self.assertRaises(DriverError):
                act(bad[0], **bad[1])

    def test_volume_keys_and_apps(self):
        self.driver.execute(DEVICE, MEDIA, {"set": {"volume": 35}})
        self.assertEqual(self.tv.volume, 35)
        self.driver.live_write(DEVICE, MEDIA, {"volume": 40})
        self.assertEqual(self.tv.volume, 40)
        self.driver.execute(DEVICE, MEDIA, {"action": "launch", "args": {"app": "youtube"}})
        self.assertEqual(self.media().state["app"], "YouTube")
        self.driver.execute(DEVICE, MEDIA, {"action": "key", "args": {"key": "home"}})
        self.assertIsNone(self.media().state["app"])  # the launcher has no name of its own

    def test_wrong_commands_are_refused(self):
        for address, command in ((MEDIA, {"set": {"volume": 101}}), (MEDIA, {"action": "seek", "args": {"position": 10}}),
                                 (MEDIA, {"action": "launch", "args": {"app": "tiktok"}}),
                                 (MEDIA, {"action": "key", "args": {"key": "self_destruct"}}),
                                 (Address("d-tv", 1, "light"), {"set": {"on": True}})):
            with self.assertRaises(DriverError, msg=str(command)):
                self.driver.execute(DEVICE, address, command)
        with self.assertRaises(DriverError):
            self.driver.live_write(DEVICE, MEDIA, {"on": True})
        self.assertEqual((self.tv.on, self.tv.volume, self.tv.keys), (False, 20, []))

    def test_what_the_tv_tells_of_itself(self):
        """ATV-17: its maker, model and remote service version from its remote_configure (RemoteDeviceInfo)."""
        configure = protocol.encode({1: 622, 2: {1: "BRAVIA 4K UR2", 2: "Sony", 3: 1, 4: "1", 5: "com.google.android.tv.remote.service",
                                                 6: "5.2.473254133"}})
        self.assertEqual(protocol.device_info(configure),
                         {"manufacturer": "Sony", "model": "BRAVIA 4K UR2", "sw_version": "5.2.473254133"})
        self.assertIsNone(protocol.device_info(protocol.encode({1: 622})))
        model = self.driver.read_state(DEVICE)
        texts = {item.options["label"]: item.state["value"] for item in model.channels[0].capabilities if item.type == "text"}
        self.assertEqual(texts, {"Manufacturer": "Sony", "Model": "BRAVIA 4K UR2", "Remote service version": "5.2.473254133"})
        for item in model.channels[0].capabilities:
            default_catalog().check_instance(item)
        self.tv.device_info = {"manufacturer": None, "model": None, "sw_version": None}  # one that tells nothing
        self.tv.report(self.tv.state())
        model = self.driver.read_state(DEVICE)
        self.assertEqual((model.model, len(model.channels[0].capabilities)), ("Android TV / Google TV", 1))

    def test_a_key_pressed_again_and_again(self):
        """ATV-18: HA's num_repeats / delay_secs: the first press at once, the others apart in the background."""
        self.driver.read_state(DEVICE)
        self.tv.on = True
        self.driver.execute(DEVICE, MEDIA, {"action": "repeat", "args": {"key": "vol_up", "times": 5, "delay": 0.05}})
        wait = time.monotonic() + 3
        while len(self.tv.keys) < 5 and time.monotonic() < wait:
            time.sleep(0.02)
        self.assertEqual(self.tv.keys, [protocol.KEYCODES["vol_up"]] * 5)
        self.assertEqual(self.tv.volume, 25)
        # A new repeat stops the one running.
        self.driver.execute(DEVICE, MEDIA, {"action": "repeat", "args": {"key": "vol_down", "times": 50, "delay": 1}})
        self.driver.execute(DEVICE, MEDIA, {"action": "repeat", "args": {"key": "ok", "times": 1, "delay": 0}})
        time.sleep(1.2)
        self.assertEqual(self.tv.keys[5:], [protocol.KEYCODES["vol_down"], protocol.KEYCODES["ok"]])
        for args in ({"key": "vol_up", "times": 2.5, "delay": 0}, {"key": "vol_up", "times": 51, "delay": 0},
                     {"key": "nincs_ilyen", "times": 2, "delay": 0}, {"key": "vol_up", "times": 20, "delay": 10},
                     {"key": "vol_up", "times": 2}):
            with self.assertRaises(DriverError, msg=args):
                self.driver.execute(DEVICE, MEDIA, {"action": "repeat", "args": args})

    def test_a_tv_that_forgot_the_controller_says_not_paired(self):
        self.tv.trusts = False
        model = self.driver.read_state(DEVICE)
        self.assertEqual((model.online, model.problem), (False, "not_paired"))
        with self.assertRaises(DriverError) as raised:
            self.driver.execute(DEVICE, MEDIA, {"action": "key", "args": {"key": "ok"}})
        self.assertEqual(raised.exception.code, "not_paired")

    def test_pairing_with_the_code_and_a_typo_on_the_way(self):
        self.tv.trusts = False
        first = self.driver.pair_step("confirm_device", {"address": TV_ADDRESS, "ip": "192.168.0.60"})
        self.assertEqual((first.kind, first.step), ("next", "code"))
        typo = self.driver.pair_step("code", {"address": TV_ADDRESS, "code": "xyz"})  # caught here: can be retyped
        self.assertEqual((typo.code, typo.data["retry"]), ("invalid_value", True))
        done = self.driver.pair_step("code", {"address": TV_ADDRESS, "code": "8a3267"})
        self.assertEqual(done.kind, "done")
        self.assertTrue(androidtv.valid_credentials(done.data["key"]))
        self.assertTrue(self.tv.trusts)
        self.assertEqual(self.driver.pair_step("code", {"address": TV_ADDRESS, "code": "8A3267"}).code, "not_paired")
        self.driver.pair_step("confirm_device", {"address": TV_ADDRESS, "ip": "192.168.0.60"})
        refused = self.driver.pair_step("code", {"address": TV_ADDRESS, "code": "000000"})  # the TV says no
        self.assertEqual((refused.data["reason"], refused.data["retry"]), ("bad_code", False))
        self.assertEqual(self.driver.pair_step("code", {"address": TV_ADDRESS, "code": "8A3267"}).code, "not_paired")

    def test_discovery_and_diagnostics(self):
        found = self.driver.discover({"mdns": {"address": TV_ADDRESS, "ip": "192.168.0.60", "name": "KIVI", "model": "X"}})
        self.assertEqual((found["driver"], found["name"]), ("androidtv", "KIVI"))
        self.assertIsNone(self.driver.discover({"mdns": {"address": "not hex", "ip": "1.2.3.4"}}))
        self.driver.read_state(DEVICE)
        report = self.driver.diagnostics(DEVICE)
        self.assertNotIn('"k"', json.dumps(report))
        self.assertEqual((report["paired"], report["available"]), (True, True))

    def test_fixtures_strings_and_the_old_names(self):
        fixtures = json.loads((FOLDER / "fixtures" / "remote.json").read_text(encoding="utf-8"))
        volume = protocol.decode(bytes.fromhex(fixtures["volume_20_of_100"]))
        inner = protocol.decode(volume[protocol.R_VOLUME][0])
        self.assertEqual((inner[6][0], inner[7][0]), (100, 20))
        strings = json.loads((FOLDER / "strings.hu.json").read_text(encoding="utf-8"))
        self.assertEqual(set(strings["apps"]), set(protocol.APPS))
        error = androidtv.TvError("bad_code")
        self.assertEqual((error.reason, error.code), ("bad_code", "invalid_value"))
        self.assertEqual(androidtv.DRIVER, "androidtv")


if __name__ == "__main__":
    unittest.main()
