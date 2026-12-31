"""End-to-end smoke test of Perecix Home in real Chrome.

By default it starts its own throwaway Perecix Home (tests/e2e_stack.py: a temporary folder, free ports, a fresh
database with a test admin, three simulated controllers; no real device is touched) and stops it at the end:

    python tests/e2e_smoke.py [--headless] [--quick --models ...]

Against the running dev stack instead (python -m tools.dev, its logs/*.log and the dev admin's login):

    set GEORGE_HOME_PASSWORD=...        (or you are prompted)
    python tests/e2e_smoke.py --url http://127.0.0.1:8795/

Logs in (as the DEV admin), registers a throwaway user and walks through an
access request, approval, view-only and control access, notifications and the
admin page (the user is deleted at the end). Toggles every switch on its widget and changes every lamp's
brightness in its full view (and back), waiting for each confirmation in the
UI. Also checks widget sizes, menus, that clicking a widget opens its full
view without acting on the device, the matching lines
in logs/*.log, the browser console/HTTP responses, and that every device ends
in the state it had before (read from the central's API).

Devices from the drivers' own mocks (a Tuya plug, a Triones strip, a Shelly 2PM, an Android TV) are added to a
controller by the admin, controlled from their widgets (switch, quick colour, brightness, each relay, app,
volume), checked by the central's state and the controller's log, and removed at the end.
"""

import argparse
import base64
import getpass
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import Error, expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
# The central's log: "central" when the central runs on its own, "edge-dev" on a Mac (run_mac.sh: edge-dev is the central).
CENTRAL_LOG = "central" if (LOGS / "central.log").exists() or not (LOGS / "edge-dev.log").exists() else "edge-dev"
LOG_NAMES = (CENTRAL_LOG, "edge-holiday-home", "edge-home")
# The simulated controllers' starting devices (simulated_devices.seed_for: the drivers' own mocks):
# (location title, target id, device name, has brightness).
DEVICES = (
    ("Holiday home (mock)", "edge-holiday-home", "Lamp", True),
    ("Holiday home (mock)", "edge-holiday-home", "Switch", False),
    ("Home (mock)", "edge-home", "Lamp", True),
    ("Home (mock)", "edge-home", "Switch", False),
)
TIMEOUT_MS = 8000
SLIDER_DELTA = 10

started = time.monotonic()
failures = []
expected_edge = []   # (log, device id, capability) confirmed in the UI
ids = {}             # (target, device name) -> device id (the starting devices' ids are made on each machine)
refusals = []        # (HTTP status, path) a check provokes on purpose (e.g. a bridge whose button was not pressed)
refused_paths = []   # (HTTP status, path prefix) refused on purpose while a check runs (any number of times)


FAIL_SHOTS = os.environ.get("E2E_FAIL_SHOTS")  # a folder: a failed check saves the browser's page there
SHOT_PAGES = []


def why(error):
    """A Playwright error's first line, with what it waited for."""
    lines = str(error).splitlines() or [repr(error)]
    return " ".join([lines[0], *[line.strip(" -") for line in lines[1:] if "waiting for" in line][:1]])


reported = 0         # checks done
told = 0.0           # when Perecix Deploy was last told so


def progress(last=False):
    """How many checks are done: Perecix Deploy shows the percentage from these lines (every two seconds at most)."""
    global told
    if last or time.monotonic() - told > 2:
        told = time.monotonic()
        print(f"PROGRESS smoke {reported}", flush=True)


def report(ok, text):
    global reported
    reported += 1
    progress()
    mark = "OK  " if ok else "FAILED"
    print(f"[{time.monotonic() - started:5.1f}s] {mark} {text}", flush=True)
    if not ok:
        failures.append(text)
        if FAIL_SHOTS:
            for page in SHOT_PAGES:
                try:
                    page.screenshot(path=os.path.join(FAIL_SHOTS, "fail-%d.png" % len(failures)), full_page=True)
                except Exception:  # a closed page: no picture
                    pass


def step(text):
    print(f"[{time.monotonic() - started:5.1f}s] ...  {text}", flush=True)


def log_offsets():
    return {n: (LOGS / f"{n}.log").stat().st_size if (LOGS / f"{n}.log").exists() else 0
            for n in LOG_NAMES}


def new_log_text(offsets):
    result = {}
    for name, offset in offsets.items():
        path = LOGS / f"{name}.log"
        result[name] = ""
        if path.exists():
            with path.open("rb") as file:
                file.seek(offset)
                result[name] = file.read().decode("utf-8", errors="replace")
    return result


def region(page, location):
    return page.get_by_role("region", name=location, exact=True)


class App:
    """Page-level helpers: API state and which full view is open."""

    def __init__(self, page, url):
        self.page, self.url, self.open_view = page, url, None

    def api_state(self):
        return self.page.request.get(self.url.rstrip("/") + "/api/state").json()

    def api_device(self, target, name):
        state = self.api_state()
        group = next(e for e in state["edges"] if e["id"] == target)
        return next(d for d in group["devices"] if d["name"] == name)

    def close_full_view(self):
        if self.open_view is not None:
            self.page.get_by_role("button", name="Back", exact=True).click()
            expect(region(self.page, self.open_view.location)).to_be_visible(timeout=TIMEOUT_MS)
            self.open_view = None

    def open_full_view(self, device):
        if self.open_view is device:
            return
        self.close_full_view()
        device.tile.get_by_role("button", name=f"Full view: {device.device_name}", exact=True).click()
        expect(device.full).to_be_visible(timeout=TIMEOUT_MS)
        self.open_view = device


class Device:
    def __init__(self, app, location, target, name, has_slider):
        self.app, self.page = app, app.page
        self.location, self.target, self.device_name = location, target, name
        self.name, self.log = f"{location} / {name}", target
        self.device_id = ids.get((target, name))
        self.has_slider = has_slider
        # Locations are labelled regions, device widgets labelled groups inside them.
        self.tile = region(self.page, location).get_by_role("group", name=name, exact=True)
        self.switch = self.tile.get_by_role("checkbox", name=f"{name} switch", exact=True)
        self.full = self.page.get_by_role("region", name=f"{name} – full view", exact=True)

    def state(self):
        device = self.app.api_device(self.target, self.device_name)
        if not self.has_slider:
            return device["on"], None
        light = next((item["state"] for channel in device.get("channels") or [] for item in channel["capabilities"]
                      if item["type"] == "light"), {})
        return device["on"], light.get("brightness", device.get("brightness"))

    def record(self, action):
        """A confirmed step: the controller's log names the capability it ran ("light", "switch")."""
        expected_edge.append((self.log, self.device_id, "light" if self.has_slider else "switch"))

    def confirm(self, what, checks, t0):
        try:
            for check in checks:
                check()
            report(True, f"{self.name}: {what} confirmed ({time.monotonic() - t0:.1f}s)")
            return True
        except AssertionError as error:
            report(False, f"{self.name}: {what} was not confirmed: {str(error).splitlines()[0]}")
            return False

    def set_on(self, target):
        """On/off via the switch on the dashboard widget."""
        self.app.close_full_view()
        label = "On" if target else "Off"
        t0 = time.monotonic()
        self.switch.click()
        ok = self.confirm("ON" if target else "OFF", (
            lambda: expect(self.switch).to_be_checked(checked=target, timeout=TIMEOUT_MS),
            lambda: expect(self.tile).to_contain_text(label, timeout=TIMEOUT_MS),
        ), t0)
        if ok:
            self.record("on" if target else "off")
        return ok

    def set_brightness(self, target):
        """Brightness via the slider in the device's full view."""
        self.app.open_full_view(self)
        slider = self.full.get_by_role("slider", name=f"{self.device_name}: Brightness", exact=True)
        current = int(slider.get_attribute("aria-valuenow"))
        t0 = time.monotonic()
        slider.focus()
        # PageUp/PageDown moves the MUI slider by 10 with a single command.
        big, small = ("PageUp", "ArrowRight") if target > current else ("PageDown", "ArrowLeft")
        tens, ones = divmod(abs(target - current), 10)
        for key in [big] * tens + [small] * ones:
            self.page.keyboard.press(key)
        ok = self.confirm(f"brightness {current}% -> {target}% (full view)", (
            lambda: expect(slider).to_have_attribute("aria-valuenow", str(target), timeout=TIMEOUT_MS),
            lambda: expect(self.full).to_contain_text(f"{target}%", timeout=TIMEOUT_MS),
            # "On" (not "In progress …") means the command was confirmed.
            lambda: expect(self.full).to_contain_text("On", timeout=TIMEOUT_MS),
        ), t0)
        if ok:
            self.record(f"brightness {target}")
        return ok

    def plan(self):
        """Steps that test the switch (and brightness) and end in the original state."""
        self.original = original_on, original_brightness = self.state()
        self.broken = False
        step(f"{self.name}: starts {'ON' if original_on else 'OFF'}"
             + (f", brightness {original_brightness}%" if self.has_slider else ""))
        if not self.has_slider:
            return [(self.set_on, not original_on), (self.set_on, original_on)]
        # Brightness can only be changed while the lamp is on.
        target = original_brightness + SLIDER_DELTA if original_brightness <= 100 - SLIDER_DELTA \
            else original_brightness - SLIDER_DELTA
        slider_steps = [(self.set_brightness, target), (self.set_brightness, original_brightness)]
        return ([(self.set_on, True)] + slider_steps + [(self.set_on, False)] if not original_on
                else slider_steps + [(self.set_on, False), (self.set_on, True)])

    def do(self, action, value):
        if not self.broken and not action(value):
            self.broken = True  # skip this device's remaining steps; restore() fixes it up

    def restore(self):
        original_on, original_brightness = self.original
        on, brightness = self.state()
        if (on, brightness) == (original_on, original_brightness):
            return
        step(f"{self.name}: putting its first state back")
        if self.has_slider and brightness != original_brightness:
            if not on:
                self.set_on(True)
            self.set_brightness(original_brightness)
        if self.state()[0] != original_on:
            self.set_on(original_on)
        self.app.close_full_view()


def run_devices(app, devices):
    """Test the devices step by step (each ends in its original state)."""
    queue = [(d, action, value) for d in devices for action, value in d.plan()]
    try:
        for device, action, value in queue:
            device.do(action, value)
    finally:
        for device in devices:
            device.restore()
        app.close_full_view()


def menu_items(page):
    return [text.split("\n")[0] for text in page.get_by_role("menuitem").all_inner_texts()]


def close_menu(page):
    page.keyboard.press("Escape")
    expect(page.locator(".MuiModal-root")).to_have_count(0, timeout=TIMEOUT_MS)  # closing animation finished


def wait_for(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.2)
    return condition()


def post_preferences(app, data):
    app.page.request.post(app.url.rstrip("/") + "/api/preferences", data=data)


def check_analytics(app, devices):
    """Analytics come from the local controllers via the central, and show in the full view."""
    base = app.url.rstrip("/") + "/api/analytics?"
    state = app.api_state()
    ids_of = {}
    for device in devices:
        group = next(e for e in state["edges"] if e["id"] == device.target)
        ids_of[device.name] = next(d["id"] for d in group["devices"] if d["name"] == device.device_name)
    failures_before = len(failures)
    for device in devices:
        for range_key in ("24h", "30d"):
            response = app.page.request.get(base + urlencode({"target": device.target, "device_id": ids_of[device.name], "range": range_key}))
            body = response.json() if response.ok else {}
            if not (response.ok and len(body.get("buckets", [])) in (24, 30) and body.get("stats")):
                report(False, f"analytics API: {device.name} {range_key} -> {response.status}")
    report(len(failures) == failures_before, f"analytics API: all {len(devices)} devices, 24 hours and 30 days, from the controllers")
    offline = [e["id"] for e in state["edges"] if not e["online"]]
    if offline:
        response = app.page.request.get(base + urlencode({"target": offline[0], "device_id": "d-000000000000", "range": "24h"}))
        report(response.status == 503, f"analytics API: 503 at an offline controller ({response.status})")

    page = app.page
    lamp = next(d for d in devices if d.name == "Holiday home (mock) / Lamp")
    app.open_full_view(lamp)
    page.get_by_role("tab", name="Analytics").click()
    section = page.get_by_role("region", name="Analytics")
    try:
        expect(section.get_by_role("img").first).to_be_visible(timeout=TIMEOUT_MS)
        charts_24h = section.get_by_role("img").count()
        section.get_by_role("button", name="30 days").click()
        expect(section.get_by_role("img").first).to_be_visible(timeout=TIMEOUT_MS)
        expect(section).to_have_attribute("aria-label", "Analytics")
        page.wait_for_function("() => !document.querySelector('[aria-busy=\"true\"]')", timeout=TIMEOUT_MS)
        report(charts_24h >= 1 and "Time on" in section.inner_text() and "simulated" not in section.inner_text(),
               f"the lamp's full view: analytics with {charts_24h} charts, the 30-day view (real history only)")
    except AssertionError as error:
        report(False, f"the lamp's analytics did not show ({str(error).splitlines()[0]})")
    app.close_full_view()


def api_settings(app, target, device_id):
    query = urlencode({"target": target, "device_id": device_id})
    return app.page.request.get(app.url.rstrip("/") + "/api/device-settings?" + query)


def tv_state(app):
    tv = app.api_device("edge-home", "Living room TV")
    media = next((item["state"] for channel in tv.get("channels") or [] for item in channel["capabilities"]
                  if item["type"] == "media"), {})
    return media.get("on"), media.get("volume")


def check_settings(app, devices):
    """Device settings live on the local controllers; the UI shows them and runs their actions (protection)."""
    page = app.page
    state = app.api_state()
    targets = [(e["id"], d["id"]) for e in state["edges"] if e["online"] for d in e["devices"]]
    bad = [f"{t}/{d}" for t, d in targets if not (api_settings(app, t, d).ok and "connection" in api_settings(app, t, d).json())]
    report(not bad, f"settings API: all {len(targets)} devices from their own controller" + (f" (faulty: {bad})" if bad else ""))
    offline = [e["id"] for e in state["edges"] if not e["online"]]
    if offline:
        status = api_settings(app, offline[0], "d-000000000000").status
        report(status == 503, f"settings API: 503 at an offline controller ({status})")

    switch = next(d for d in devices if d.name == "Holiday home (mock) / Switch")
    switch.tile.get_by_role("button", name=f"Actions: {switch.device_name}").click()
    page.get_by_role("menuitem", name="Settings").click()
    expect(page.get_by_role("tab", name="Settings", selected=True)).to_be_visible(timeout=TIMEOUT_MS)
    expect(page.get_by_role("heading", name="Connection")).to_be_visible(timeout=TIMEOUT_MS)
    app.open_view = switch
    report("Simulated" in page.get_by_role("region", name="Connection").inner_text(),
           "switch: the widget's menu opens the Settings tab, with the connection's data (simulated)")
    # Protection: set on the controller (it refuses every switching then), and taken off again.
    page.get_by_role("button", name=re.compile("^Protect")).click()
    protected = wait_for(lambda: app.api_device("edge-holiday-home", switch.device_name).get("protected") is True, 5)
    report(protected, "protection: the controller stored it (the switch cannot be switched)")
    if protected:
        refused = page.request.post(app.url.rstrip("/") + "/api/command",
                                    data={"target": "edge-holiday-home", "device_id": switch.device_id, "on": True})
        report(refused.status == 409, f"the central sends no command to a protected device ({refused.status})")
        page.get_by_role("button", name="Remove protection").click()
        report(wait_for(lambda: app.api_device("edge-holiday-home", switch.device_name).get("protected") is False, 5),
               "protection taken off")
    app.close_full_view()

    # The TV: remote keys go to the controller as commands, through the Android TV driver; its state comes back.
    tv_id = ids[("edge-home", "Living room TV")]
    tile = region(page, "Home (mock)").get_by_role("group", name="Living room TV", exact=True)
    tile.get_by_role("button", name="Full view: Living room TV").click()
    expect(page.get_by_role("region", name="Remote control")).to_be_visible(timeout=TIMEOUT_MS)
    on, volume = tv_state(app)

    def press(key, check, text):
        page.get_by_role("button", name=f"Living room TV: {key}", exact=True).click()
        ok = wait_for(check, 5)
        report(ok, text)
        if ok:
            expected_edge.append(("edge-home", tv_id, "media"))
        return ok

    if not on:
        press("Power", lambda: tv_state(app)[0] is True, "TV: switched on with the remote")
    volume = tv_state(app)[1]
    press("Volume up", lambda: tv_state(app)[1] == volume + 1, f"TV: volume up ({volume} -> {volume + 1})")
    press("Volume down", lambda: tv_state(app)[1] == volume, f"TV: volume down (back to {volume})")
    if not on:
        press("Power", lambda: tv_state(app)[0] is False, "TV: back to standby")
    page.get_by_role("button", name="Back", exact=True).click()
    expect(region(page, "Home (mock)")).to_be_visible(timeout=TIMEOUT_MS)


# Devices from the drivers' own mocks, added by the admin at the start and removed at the end:
# (driver, model, name, size).
MOCK_TARGET, MOCK_LOCATION = "edge-home", "Home (mock)"
# Every simulated device model gets a smoke test (CLAUDE.md): (driver, model, name, widget size, its check below).
MOCK_DEVICES = (
    ("tuya", "Tuya Wi-Fi smart plug (generic)", "E2E socket", None, "tuya_plug_settings"),
    ("tuya", "Tuya Wi-Fi power strip (generic)", "E2E power strip", None, "tuya_strip"),
    ("tuya", "Tuya Wi-Fi light / LED controller", "E2E Tuya bulb", None, "tapo_light"),
    ("tuya", "Tuya Wi-Fi light (older)", "E2E Tuya old bulb", None, "tapo_light"),
    ("tuya", "Tuya temperature and humidity sensor", "E2E Tuya thermometer", None, "tuya_sensor"),
    ("tuya", "Tuya door / window sensor", "E2E Tuya door", None, "tuya_sensor"),
    ("tuya", "Tuya motion sensor", "E2E Tuya motion", None, "tuya_sensor"),
    ("tuya", "Tuya smoke detector", "E2E Tuya smoke", None, "tuya_sensor"),
    ("tuya", "Tuya water leak sensor", "E2E Tuya leak", None, "tuya_sensor"),
    ("tuya", "Tuya curtain / blind motor", "E2E Tuya blind", "medium", "mock_cover"),
    ("tuya", "Tuya thermostat", "E2E Tuya thermostat", None, "tuya_thermostat"),
    ("tuya", "Tuya fan", "E2E Tuya fan", None, "tuya_fan"),
    ("tuya", "Tuya humidifier", "E2E Tuya humidifier", None, "tuya_humidifier"),
    ("tuya", "Tuya Wi-Fi wall switch (multi-gang)", "E2E Tuya wall switch", None, "tuya_wall_switch"),
    ("tuya", "Tuya solar light", "E2E Tuya solar light", None, "tuya_solar"),
    ("tuya", "Tuya radiator valve", "E2E Tuya radiator valve", None, "tuya_valve"),
    ("tuya", "Tuya air conditioner", "E2E Tuya AC", "large", "tuya_ac"),
    ("tuya", "Tuya heater", "E2E Tuya heater", "large", "tuya_heater"),
    ("tuya", "Tuya dehumidifier", "E2E Tuya dehumidifier", None, "tuya_dehumidifier"),
    ("tuya", "Tuya air purifier", "E2E Tuya air purifier", None, "tuya_purifier"),
    ("tuya", "Tuya app scenes", "E2E Tuya scenes", None, "tuya_scenes"),
    ("triones", "Triones RGB LED strip", "E2E LED strip", "medium", "mock_strip"),
    ("shelly", "Shelly Plus 2PM", "E2E Shelly 2PM", None, "mock_shelly"),
    ("androidtv", "Android TV / Google TV", "E2E TV", "large", "mock_tv"),
    ("gree", "Gree air conditioner", "E2E AC", "large", "mock_climate"),
    ("mamaroo", "4moms mamaRoo", "E2E swing", "large", "mock_swing"),
    ("shelly", "Shelly Plus 2PM (cover)", "E2E blind", "medium", "mock_cover"),
    ("shelly", "Shelly 2PM Gen3 (cover, with slats)", "E2E reluxa", "large", "mock_slats"),
    ("shelly", "Shelly Plus Wall Dimmer", "E2E dimmer", "medium", "mock_dimmer"),
    ("shelly", "Shelly Plus RGBW PM", "E2E RGBW", "medium", "mock_rgbw"),
    ("shelly", "Shelly Pro 3EM", "E2E 3EM", "large", "mock_meter"),
    ("shelly", "Shelly Plus H&T", "E2E H&T", "medium", "mock_ht"),
    ("shelly", "Shelly Plus i4", "E2E i4", "medium", "mock_buttons"),
    ("shelly", "Shelly Pro 1PM", "E2E Pro 1PM", "large", "mock_virtual"),
    ("shelly", "Shelly Plus Plug S", "E2E Plug S", None, "mock_plug_settings"),
    ("shelly", "Shelly Pro CB (circuit breaker)", "E2E Pro CB", "medium", "mock_breaker"),
    ("shelly", "Shelly Plus Smoke", "E2E smoke sensor", "medium", "mock_smoke"),
    ("shelly", "Shelly Wall Display", "E2E Wall Display", "large", "mock_thermostat"),
    ("shelly", "Shelly BLU Gateway Gen3 (with BLU devices)", "E2E BLU gateway", "large", "mock_blu"),
    ("shelly", "Shelly 2.5 (Gen1)", "E2E Shelly 2.5", None, "mock_gen1_relay"),
    ("shelly", "Shelly 2.5 (Gen1, cover)", "E2E Gen1 blind", "medium", "mock_cover"),
    ("shelly", "Shelly RGBW2 (Gen1)", "E2E RGBW2", "medium", "mock_rgbw"),
    ("shelly", "Shelly Gas (Gen1, with valve)", "E2E gas sensor", "large", "mock_gas"),
    ("shelly", "Shelly Door/Window 2 (Gen1)", "E2E door sensor", "medium", "mock_door"),
    ("shelly", "Shelly i3 (Gen1)", "E2E i3", "medium", "mock_gen1_buttons"),
    ("tuya", "AENO RC2S robot vacuum", "E2E vacuum", "medium", "mock_vacuum"),
    ("hue", "Philips Hue Bridge", "E2E Hue", "large", "mock_hue"),
    ("itag", "iTag key finder", "E2E key finder", "medium", "mock_tag"),
    # Every other model too (tests/test_e2e_coverage.py keeps it so): the checks of their kind.
    ("tuya", "Tuya Wi-Fi smart plug (type A)", "E2E socket A", None, "mock_plug"),
    ("shelly", "Shelly Plus 1", "E2E Plus 1", None, "mock_relays"),
    ("shelly", "Shelly 1 Gen3", "E2E 1 Gen3", None, "mock_relays"),
    ("shelly", "Shelly Plus 1PM", "E2E Plus 1PM", None, "mock_relays"),
    ("shelly", "Shelly 1PM Gen3", "E2E 1PM Gen3", None, "mock_relays"),
    ("shelly", "Shelly Plus 1PM Mini", "E2E 1PM Mini", None, "mock_relays"),
    ("shelly", "Shelly 1PM Mini Gen3", "E2E 1PM Mini Gen3", None, "mock_relays"),
    ("shelly", "Shelly Plug S Gen3", "E2E Plug S Gen3", None, "mock_relays"),
    ("shelly", "Shelly 2PM Gen3", "E2E 2PM Gen3", None, "mock_relays"),
    ("shelly", "Shelly Pro 2PM", "E2E Pro 2PM", None, "mock_relays"),
    ("shelly", "Shelly Pro 4PM", "E2E Pro 4PM", None, "mock_relays"),
    ("shelly", "Shelly (Gen2+)", "E2E Shelly Gen2+", None, "mock_relays"),
    ("shelly", "Shelly Dimmer 0/1-10V PM Gen3", "E2E 0-10V dimmer", "medium", "mock_dimmer"),
    ("shelly", "Shelly H&T Gen3", "E2E H&T Gen3", "medium", "mock_ht"),
    ("shelly", "Shelly Power Strip 4 Gen4", "E2E Shelly power strip", None, "mock_power_strip"),
    ("shelly", "Shelly LED strip controller", "E2E Shelly LED strip", "medium", "mock_led_effects"),
    ("shelly", "Shelly RGBCCT Bulb Gen3", "E2E RGBCCT bulb", "medium", "mock_rgbw"),
    ("shelly", "Shelly Plus Uni", "E2E Plus Uni", None, "mock_uni"),
    ("shelly", "Shelly Pro EM", "E2E Pro EM", None, "mock_em1"),
    ("shelly", "Shelly Flood Gen4", "E2E Shelly flood sensor", "medium", "mock_flood"),
    ("shelly", "Shelly Presence Gen4", "E2E presence sensor", "large", "mock_presence"),
    ("shelly", "LinkedGo ST802 thermostat (Shelly)", "E2E ST802", "large", "mock_role_thermostat"),
    ("shelly", "LinkedGo ST1820 floor thermostat (Shelly)", "E2E ST1820", "large", "mock_role_thermostat"),
    ("shelly", "EV charger (Powered by Shelly)", "E2E car charger", "medium", "mock_charger"),
    ("shelly", "Water valve with meter (Powered by Shelly)", "E2E water valve", "medium", "mock_water_valve"),
    ("shelly", "Irrigation controller (Powered by Shelly)", "E2E irrigation", "medium", "mock_irrigation"),
    ("shelly", "Shelly fan", "E2E fan", "medium", "mock_fan"),
    ("shelly", "Shelly Cury scent diffuser", "E2E scent diffuser", "medium", "mock_scent"),
    ("shelly", "Shelly IR remote", "E2E infra", "medium", "mock_infrared"),
    ("triones", "LEDBlue RGB LED strip", "E2E LEDBlue", "medium", "mock_strip"),
    ("triones", "LEDBLE RGB LED strip", "E2E LEDBLE", "medium", "mock_strip"),
    ("triones", "BLE-LED RGB LED strip", "E2E BLE-LED", "medium", "mock_strip"),
    ("triones", "LEDnet RGB LED controller", "E2E LEDnet", "medium", "mock_strip"),
    ("triones", "Dream LED controller", "E2E Dream", "medium", "mock_strip"),
    ("triones", "QHM RGB LED controller", "E2E QHM", "medium", "mock_strip"),
    ("triones", "AP RGB LED controller", "E2E AP", "medium", "mock_strip"),
    ("triones", "LD-0003 RGB LED controller", "E2E LD-0003", "medium", "mock_strip"),
    ("triones", "Trick RGB LED controller", "E2E Trick", "medium", "mock_strip"),
    ("esphome_proxy", "ESPHome Bluetooth proxy", "E2E Bluetooth-proxy", "medium", "esphome_proxy"),
    ("cast", "Google Cast speaker", "E2E Cast speaker", "large", "mock_speaker"),
    ("cast", "Chromecast (TV)", "E2E Chromecast", "large", "mock_speaker"),
    ("cast", "Nest Hub (display)", "E2E Nest Hub", "large", "mock_speaker"),
    ("cast", "Speaker group", "E2E speaker group", "large", "mock_speaker"),
    ("ecowitt", "Ecowitt gateway (GW1100/GW1200/GW2000/GW3000)", "E2E Ecowitt", "large", "mock_weather_station"),
    # TP-Link Tapo / Kasa (0.79.0): every model; a plug's LED, the lights' colour, brightness and effects, a changed
    # account password given anew in the settings.
    ("tapo", "Tapo P100/P105 smart plug", "E2E Tapo P100", None, "tapo_plug"),
    ("tapo", "Tapo P110/P115 smart plug (energy monitoring)", "E2E Tapo P110", None, "tapo_account"),
    ("tapo", "Tapo P110M/KP125M smart plug (overload protection)", "E2E Tapo P110M", None, "tapo_protection"),
    ("tapo", "Tapo P300 power strip", "E2E Tapo P300", None, "tapo_strip"),
    ("tapo", "Tapo P410M outdoor plug (energy monitoring)", "E2E Tapo P410M", None, "tapo_plug"),
    ("tapo", "Tapo P400M outdoor plug, two sockets (energy monitoring)", "E2E Tapo P400M", None, "mock_relays"),
    ("tapo", "Tapo H100 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100)", "E2E Tapo hub", "large", "tapo_hub"),
    ("tapo", "Tapo H200 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100)", "E2E Tapo H200", "large", "tapo_hub"),
    ("tapo", "Tapo C210 pan/tilt camera", "E2E Tapo C210", "large", "tapo_camera"),
    ("tapo", "Tapo C425 battery camera (siren)", "E2E Tapo C425", "medium", "tapo_camera"),
    ("tapo", "Tapo RV30 Max robot vacuum (mop)", "E2E Tapo RV30", "medium", "tapo_vacuum"),
    ("tapo", "Tapo RV20 Max Plus robot vacuum (self-emptying, mop)", "E2E Tapo RV20", "medium", "tapo_vacuum"),
    ("tapo", "Tapo P304M power strip (energy monitoring)", "E2E Tapo P304M", None, "mock_relays"),
    # P1 smart meters (0.92.0): one per variant; the meter view, a reading that moves, a message (Simulation).
    ("p1", "DSMR 2.2 / 3 smart meter", "E2E P1 2.2", "large", "p1_meter"),
    ("p1", "DSMR 4 smart meter", "E2E P1 4", "large", "p1_meter"),
    ("p1", "DSMR 5 smart meter", "E2E P1 5", "large", "p1_meter"),
    ("p1", "Belgian smart meter (Fluvius, DSMR 5B)", "E2E P1 5B", "large", "p1_meter"),
    ("p1", "Luxembourg Smarty meter (DSMR 5L)", "E2E P1 5L", "large", "p1_meter"),
    ("p1", "Swedish smart meter (DSMR 5S)", "E2E P1 5S", "large", "p1_meter"),
    ("p1", "EasyMeter Q3D", "E2E P1 Q3D", "large", "p1_meter"),
    ("p1", "E.ON Hungary smart meter", "E2E P1 5EONHU", "large", "p1_meter"),
    ("p1", "Luxembourg Smarty meter (encrypted)", "E2E P1 MSn", "large", "p1_meter"),
    ("p1", "Sagemcom T210-D-R (encrypted)", "E2E P1 SAGEMCOM_T210_D_R", "large", "p1_meter"),
    # Midea family (0.91.0): an air conditioner with every feature its capabilities tell, a dehumidifier.
    ("midea", "Midea air conditioner", "E2E Midea AC", "large", "midea_climate"),
    ("midea", "Midea dehumidifier", "E2E Midea dehumidifier", "medium", "midea_dehumidifier"),
    # Fronius inverters (0.93.0): a Gen24 (the AC limit, night), a Gen24 Plus (the battery's limits, a power cut), a
    # Datamanager with two inverters and an Ohmpilot (the second inverter's channel, the boost).
    ("fronius", "Fronius Gen24 / Tauro inverter", "E2E Fronius Gen24", "large", "fronius_inverter"),
    ("fronius", "Fronius Gen24 Plus with battery", "E2E Fronius Gen24 Plus", "large", "fronius_inverter"),
    ("fronius", "Fronius Symo / Primo / Galvo / Eco (Datamanager)", "E2E Fronius Datamanager", "large", "fronius_inverter"),
    # GoodWe inverters (0.94.0): an ET hybrid (export limit, eco charge, depth of discharge, the clock, a power cut), an
    # ES hybrid (the AA55 protocol), a DT (export limit in %, night), an MS (single phase).
    ("goodwe", "GoodWe ET / EH / BT / BH hybrid inverter", "E2E GoodWe ET", "large", "goodwe_inverter"),
    ("goodwe", "GoodWe ES / EM / BP hybrid inverter", "E2E GoodWe ES", "large", "goodwe_inverter"),
    ("goodwe", "GoodWe DT / SDT three-phase inverter", "E2E GoodWe DT", "large", "goodwe_inverter"),
    ("goodwe", "GoodWe MS / DNS / XS single-phase inverter", "E2E GoodWe MS", "large", "goodwe_inverter"),
    # Huawei SUN2000 inverters (0.94.0): a three-phase hybrid (export control, the battery's mode and schedule, forced
    # charging), a single-phase hybrid on a direct link (a login before each setting), a three-phase grid inverter, a
    # single-phase one without a battery (0.94.1).
    ("huawei", "Huawei SUN2000 three-phase inverter with LUNA2000 battery", "E2E Huawei hybrid", "large", "huawei_inverter"),
    ("huawei", "Huawei SUN2000 single-phase inverter with LUNA2000 battery", "E2E Huawei L1", "large", "huawei_inverter"),
    ("huawei", "Huawei SUN2000 three-phase inverter", "E2E Huawei KTL", "large", "huawei_inverter"),
    ("huawei", "Huawei SUN2000 single-phase inverter", "E2E Huawei L1 without battery", "large", "huawei_inverter"),
    # (0.95.0) the EMMA energy manager and the SCharger EV charger, devices of their own in the same driver.
    ("huawei", "Huawei EMMA energy manager", "E2E Huawei EMMA", "large", "huawei_emma"),
    ("huawei", "Huawei SCharger EV charger", "E2E Huawei SCharger", "large", "huawei_charger"),
    # Deye inverters (0.94.0): a single- and a three-phase hybrid (work mode, solar sell, the battery's current, the
    # time-of-use programs, switching off), a string inverter, a microinverter (its output limit).
    ("deye", "Deye single-phase hybrid inverter", "E2E Deye hybrid L1", "large", "deye_inverter"),
    ("deye", "Deye three-phase hybrid inverter", "E2E Deye hybrid L3", "large", "deye_inverter"),
    ("deye", "Deye string inverter", "E2E Deye string", "large", "deye_inverter"),
    ("deye", "Deye microinverter", "E2E Deye mikro", "large", "deye_inverter"),
    ("tapo", "Tapo S500/S505 light switch", "E2E Tapo S505", None, "tapo_plug"),
    ("tapo", "Tapo S500D/S505D dimmer switch", "E2E Tapo S500D", "medium", "tapo_light"),
    ("tapo", "Tapo L510/L520 dimmable bulb", "E2E Tapo L510", "medium", "tapo_light"),
    ("tapo", "Tapo L530/L535 colour bulb", "E2E Tapo L530", "medium", "tapo_light"),
    ("tapo", "Tapo L920/L930 light strip", "E2E Tapo L920", "medium", "tapo_light"),
    ("tapo", "Kasa HS100/HS103/HS105/KP105 smart plug", "E2E Kasa HS103", None, "tapo_plug"),
    ("tapo", "Kasa HS110/KP115 smart plug (energy monitoring)", "E2E Kasa KP115", None, "tapo_plug"),
    ("tapo", "Kasa HS300 power strip (energy monitoring)", "E2E Kasa HS300", None, "mock_relays"),
    ("tapo", "Kasa HS200/HS210 light switch", "E2E Kasa HS200", None, "tapo_plug"),
    ("tapo", "Kasa HS220 dimmer switch", "E2E Kasa HS220", "medium", "tapo_light"),
    ("tapo", "Kasa KL125/KL130 colour bulb", "E2E Kasa KL130", "medium", "tapo_light"),
    ("tapo", "TP-Link Tapo / Kasa device (other)", "E2E Tapo other", None, "tapo_plug"),
    # ONVIF cameras (0.81.0, ONVIF-01..23): the picture, privacy mode, the live picture, events with their pictures,
    # pan/tilt/zoom with presets, a doorbell's ring.
    ("onvif", "ONVIF PTZ camera", "E2E PTZ camera", "large", "onvif_ptz"),
    ("onvif", "ONVIF camera", "E2E camera", "medium", "onvif_camera"),
    ("onvif", "ONVIF video doorbell", "E2E doorbell", "medium", "onvif_doorbell"),
    # Xiaomi cameras (XMC-01..30): the picture over MISS/CS2, pan/tilt steps, night vision, both lenses of the dual
    # camera, its white light, talking to its speaker.
    ("xiaomi", "Xiaomi Smart Camera C200", "E2E Xiaomi C200", "large", "xiaomi_camera"),
    ("xiaomi", "Xiaomi Mi 360° Camera (1080p)", "E2E Xiaomi 360", "large", "xiaomi_camera"),
    ("xiaomi", "Xiaomi Outdoor Camera CW100 Dual", "E2E Xiaomi CW100", "large", "xiaomi_camera"),
    ("xiaomi", "Xiaomi camera (other model)", "E2E Xiaomi other", "medium", "xiaomi_camera"),
)


class MockDevice:
    """One device added from a driver's mock: its API state (by channel) and its widget."""

    def __init__(self, app, name, device_id):
        self.app, self.page, self.name, self.device_id = app, app.page, name, device_id
        self.widget = Device(app, MOCK_LOCATION, MOCK_TARGET, name, False)
        self.widget.device_id = device_id
        self.tile = self.widget.tile

    def api(self):
        edge = next(e for e in self.app.api_state()["edges"] if e["id"] == MOCK_TARGET)
        return next((d for d in edge["devices"] if d["id"] == self.device_id), None)

    def state(self, channel=1, capability=None):
        device = self.api() or {}
        for item in next((c for c in device.get("channels") or [] if c["index"] == channel), {}).get("capabilities", []):
            if capability is None or item["type"] == capability:
                return item["state"]
        return {}

    def item(self, channel, capability, instance=1):
        """One capability instance's state (a channel may have several of a kind: virtual switches, scripts)."""
        device = self.api() or {}
        for item in next((c for c in device.get("channels") or [] if c["index"] == channel), {}).get("capabilities", []):
            if item["type"] == capability and item.get("instance", 1) == instance:
                return item["state"]
        return {}

    def expect_item(self, what, check, channel, capability, instance=1, log=True):
        t0 = time.monotonic()
        ok = wait_for(lambda: check(self.item(channel, capability, instance)), TIMEOUT_MS / 1000)
        report(ok, f"{self.name}: {what}" + (f" ({time.monotonic() - t0:.1f}s)" if ok else
                                              f" – was not confirmed (state: {self.item(channel, capability, instance)})"))
        if ok and log:
            expected_edge.append((MOCK_TARGET, self.device_id, capability))
        return ok

    def expect_state(self, what, check, capability, channel=1, seconds=TIMEOUT_MS / 1000, log=True):
        """Waits until the central reports it (the controller's confirmation); the edge log line is expected too."""
        t0 = time.monotonic()
        ok = wait_for(lambda: check(self.state(channel, capability)), seconds)
        report(ok, f"{self.name}: {what}" + (f" ({time.monotonic() - t0:.1f}s)" if ok else
                                              f" – was not confirmed (state: {self.state(channel, capability)})"))
        if ok and log:
            expected_edge.append((MOCK_TARGET, self.device_id, capability))
        return ok


def check_driver_mocks(app, specs=MOCK_DEVICES, assistant=True, phone=True, chat=True, voice=True):
    """The admin adds a device of each driver from its mock (Tuya plug, Triones strip, Shelly 2PM, Android TV) to a
    controller; each is controlled from its widget or full view, checked by the central's state and the
    controller's log, and removed at the end. The driver's real code runs on the controller for each."""
    base = app.url.rstrip("/")
    edge = next(e for e in app.api_state()["edges"] if e["id"] == MOCK_TARGET)
    for leftover in [d for d in edge["devices"] if d["name"] in {spec[2] for spec in MOCK_DEVICES}]:
        app.page.request.post(base + "/api/devices/delete", data={"target": MOCK_TARGET, "device_id": leftover["id"]})
    offer = app.page.request.get(base + "/api/devices/discover?" + urlencode({"target": MOCK_TARGET, "listen": 0})).json()
    offered = {item["driver"]: item["models"] for item in offer.get("simulators", [])}
    report(all(model in offered.get(driver, []) for driver, model, _, _, _ in specs),
           f"the drivers' mocks: the controller offers all {len(specs)} models")
    added = {}
    try:
        for driver, model, name, size, check in specs:
            reply = app.page.request.post(base + "/api/devices/simulate", data={
                "target": MOCK_TARGET, "driver": driver, "model": model, "name": name})
            report(reply.status == 201, f"{name}: added from the driver's mock ({model}, {reply.status})")
            if reply.status != 201:
                continue
            device = MockDevice(app, name, reply.json()["device"]["id"])
            added[name] = (device, check)
            if size:
                app.page.request.post(base + "/api/layout", data={"target": MOCK_TARGET, "device_id": device.device_id, "size": size})
        late = lambda: [name for name, (d, _) in added.items()  # noqa: E731
                        if not ((d.api() or {}).get("channels") and d.api()["online"])]
        ready = wait_for(lambda: not late(), 15)
        report(ready, "the mock devices come online with their channel models (heartbeat)"
               + ("" if ready else ": did not come online " + ", ".join(late())))
        if not ready:
            return
        app.page.goto(app.url)
        expect(region(app.page, MOCK_LOCATION)).to_be_visible(timeout=TIMEOUT_MS)
        for device, check in added.values():
            try:
                globals()[check](device)
            except Exception as error:  # one device's failure is reported, the others still run
                report(False, f"{device.name}: the smoke test broke off: {why(error)}")
                device.app.close_full_view()
        if assistant and "E2E socket" in added:  # the assistant (M2), AI access (M4) and own AI (M5) on the plug
            try:
                assistant_smoke(added["E2E socket"][0])
            except Exception as error:
                report(False, f"assistant: the smoke test broke off: {why(error)}")
            try:
                ai_access_smoke(added["E2E socket"][0])
            except Exception as error:
                report(False, f"AI access: the smoke test broke off: {why(error)}")
            finally:
                app.page.goto(app.url)  # back on the overview for what follows
        if voice and "E2E socket" in added:  # speech in the assistant (M3), the browser's speech simulated
            try:
                assistant_voice_smoke(added["E2E socket"][0])
            except Exception as error:
                report(False, f"the assistant's voice: the smoke test broke off: {why(error)}")
        if chat and "E2E socket" in added:  # the user's own AI in the assistant's chat (M7), on a simulated model
            page = app.page
            try:
                ai_chat_smoke(page, app.url.rstrip("/"), added["E2E socket"][0], os.environ.get("E2E_SHOTS"))
            except Exception as error:
                report(False, f"AI in the chat: the smoke test broke off: {why(error)}")
            finally:
                base = app.url.rstrip("/")
                page.request.post(base + "/api/ai/chat/remove", data={})
                for pending in page.request.get(base + "/api/ai/approvals").json().get("pending", []):
                    page.request.post(base + "/api/ai/approvals/decide", data={"id": pending["id"], "approve": False})
                for token in page.request.get(base + "/api/account/tokens").json()["tokens"]:
                    if token["scope"] == "ai":
                        page.request.post(base + "/api/account/tokens/revoke", data={"id": token["id"]})
                page.goto(app.url)
        if phone and "E2E socket" in added:  # the own AI on the phone (M6): the wizard's ways and an app's sign-in
            page = app.page
            try:
                ai_phone_way(page, app.url.rstrip("/"), os.environ.get("E2E_SHOTS"))
            except Exception as error:
                report(False, f"own AI on the phone: the smoke test broke off: {why(error)}")
            finally:
                for token in page.request.get(app.url.rstrip("/") + "/api/account/tokens").json()["tokens"]:
                    if (token.get("options") or {}).get("via") == "oauth":
                        page.request.post(app.url.rstrip("/") + "/api/account/tokens/revoke", data={"id": token["id"]})
                page.goto(app.url)
        if added:
            device = next(iter(added.values()))[0]
            try:
                app.open_full_view(device.widget)
                expect(device.widget.full.get_by_text("Simulated", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
                report(True, f"{device.name}: the 'Simulated' mark in the full view")
            except AssertionError:
                report(False, f"{device.name}: the 'Simulated' mark is missing")
            finally:
                app.close_full_view()
    finally:
        for device, _ in added.values():
            removed = app.page.request.post(base + "/api/devices/delete", data={"target": MOCK_TARGET, "device_id": device.device_id})
            if not removed.ok:
                report(False, f"{device.name}: could not be deleted ({removed.status})")
        gone = wait_for(lambda: not any(d.api() for d, _ in added.values()), 10)
        report(gone, f"the {len(added)} mock devices deleted")


def mock_plug(plug):
    """Tuya plug, small widget: switched off and back from the widget's switch."""
    switch = plug.tile.get_by_role("checkbox", name=f"{plug.name} switch", exact=True)
    before = plug.state(capability="switch").get("on")
    for target in (not before, before):
        switch.click()
        if plug.expect_state(f"switch {'ON' if target else 'OFF'} from the widget", lambda state, t=target: state.get("on") is t, "switch"):
            expect(switch).to_be_checked(checked=target, timeout=TIMEOUT_MS)  # the widget shows it before the next click
    meter = plug.state(capability="power_meter")
    report(isinstance(meter.get("voltage"), (int, float)), f"{plug.name}: the meter's values come ({meter})")


def tuya_plug_settings(plug):
    """Tuya plug (TUYA-06..10): switched from its widget; its energy counted; in the full view its child lock, the
    state after an outage and its countdown."""
    mock_plug(plug)
    meter = plug.state(capability="power_meter")
    report(isinstance(meter.get("energy"), (int, float)), f"{plug.name}: the energy (kWh) comes too ({meter.get('energy')})")
    plug.app.open_full_view(plug.widget)
    full = plug.widget.full
    lock = full.get_by_role("checkbox", name="Child lock", exact=True)
    if lock.count():
        before = plug.item(1, "binary", 1).get("value")
        lock.click()
        plug.expect_item("child lock switched over", lambda state: state.get("value") is (not before), 1, "binary", 1)
    else:
        report(False, f"{plug.name}: no child lock in the full view")
    group = full.get_by_role("group", name="Power-on state", exact=True)
    if group.count():
        group.get_by_role("button", name="On", exact=True).click()
        plug.expect_item("after a power cut: On", lambda state: state.get("value") == "power_on", 1, "enum", 1)
    else:
        report(False, f"{plug.name}: no “State after a power cut” in the full view")
    report("Countdown" in full.inner_text() and "Indicator light" in full.inner_text(),
           f"{plug.name}: the countdown and the indicator light in the full view")
    # TUYA-20, 21, 23: by the plug's DP map: its backlight, its power warning, the energy it fed back.
    flip(plug, 1, "binary", 9, "backlight")
    report("Power warning threshold" in full.inner_text(), f"{plug.name}: the power alert's limit")
    report(isinstance(plug.state(capability="power_meter").get("returned_energy"), (int, float)),
           f"{plug.name}: the energy fed back comes too")
    plug.app.close_full_view()


def assistant_smoke(plug):
    """M2: the assistant in the corner, on the simulated plug: a typed command, a suggestion picked, a typo asked
    back ("did you mean") and answered with its button, the link to the device; pictures on a desktop and a phone."""
    page = plug.page
    shots = os.environ.get("E2E_SHOTS")
    # A nickname, given in the device's "Tags and channels" dialog: the assistant knows the device by it too.
    plug.tile.get_by_role("button", name=f"Actions: {plug.name}").click()
    page.get_by_role("menuitem", name="Tags and channels…").click()
    dialog = page.get_by_role("dialog")
    nickname = dialog.get_by_role("combobox", name="Nicknames")
    nickname.fill("test plug")
    nickname.press("Enter")
    dialog.get_by_role("button", name="Save", exact=True).click()
    expect(dialog).to_have_count(0, timeout=TIMEOUT_MS)
    channel = lambda: next(iter((plug.api() or {}).get("channels") or []), {})  # noqa: E731
    report(wait_for(lambda: "test plug" in (channel().get("aliases") or [])),
           "a nickname given in the “Tags and channels” window (test plug)")
    plug.tile.get_by_role("button", name=f"Actions: {plug.name}").click()
    page.get_by_role("menuitem", name="Tags and channels…").click()
    report(page.get_by_role("dialog").get_by_role("button", name="test plug").count() == 1 or
           "test plug" in page.get_by_role("dialog").inner_text(), "the nickname shows when it is opened again")
    page.get_by_role("dialog").get_by_role("button", name="Cancel", exact=True).click()
    expect(page.get_by_role("dialog")).to_have_count(0, timeout=TIMEOUT_MS)
    page.get_by_test_id("assistant-open").click()
    window = page.get_by_test_id("assistant-window")
    expect(window).to_be_visible(timeout=TIMEOUT_MS)
    window.get_by_role("button", name="Assistant menu", exact=True).click()
    page.get_by_role("menuitem", name="Clear the history", exact=True).click()
    box = page.get_by_test_id("assistant-input")
    replies = window.get_by_test_id("assistant-reply")

    def said(text, expected, what):
        count = replies.count()
        if text is not None:
            box.fill(text)
            box.press("Enter")
        try:
            expect(replies).to_have_count(count + 1, timeout=TIMEOUT_MS)
            expect(replies.last).to_contain_text(expected, timeout=TIMEOUT_MS)
            report(True, f"assistant: {what} → “{replies.last.inner_text()}”")
            return True
        except AssertionError:
            report(False, f"assistant: {what} – the answer: “{replies.last.inner_text() if replies.count() else ''}”")
            return False

    if said("turn off the E2E socket", "Turned off: E2E socket", "a typed command"):
        plug.expect_state("the assistant switched it off", lambda state: state.get("on") is False, "switch")
    if said("turn on the test plug", "Turned on: E2E socket", "called by its nickname"):
        plug.expect_state("switched on by its nickname", lambda state: state.get("on") is True, "switch")
    if said("turn off the E2E socket", "Turned off", "off again"):
        plug.expect_state("switched off again", lambda state: state.get("on") is False, "switch")
    box.fill("turn on e2e so")
    suggestion = page.get_by_test_id("assistant-suggestion").filter(has_text="turn on the E2E socket").first  # an "E2E socket 2" may be there too
    try:
        expect(suggestion).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "assistant: a suggestion while typing (“turn on the E2E socket”)")
        count = replies.count()
        suggestion.click()
        expect(replies).to_have_count(count + 1, timeout=TIMEOUT_MS)
        report("Turned on: E2E socket" in replies.last.inner_text(), "assistant: the chosen suggestion carried out")
        plug.expect_state("switched on by the suggestion", lambda state: state.get("on") is True, "switch")
    except AssertionError:
        report(False, "assistant: no suggestion for the typed words")
    if said("turn off the E2E sckt", "Did you mean", "a far misspelling: it asks back"):
        window.get_by_test_id("assistant-choice").filter(has_text="Yes").last.click()
        if said(None, "Turned off: E2E socket", "a “Yes” button on the question"):
            plug.expect_state("switched off after the confirmation", lambda state: state.get("on") is False, "switch")
    if shots:
        page.screenshot(path=os.path.join(shots, "assistant-desktop.png"))
    window.get_by_test_id("assistant-result").last.get_by_role("button").click()
    try:
        page.wait_for_url(re.compile(r".*#/device/.*" + re.escape(plug.device_id)), timeout=TIMEOUT_MS)
        report(True, "assistant: the ✓ row's link leads to the device's page")
    except Error:
        report(False, f"assistant: the link did not lead to the device ({page.url})")
    size = page.viewport_size
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(plug.app.url)
    try:
        page.get_by_test_id("assistant-open").click(timeout=TIMEOUT_MS)
    except Error:
        if shots:
            page.screenshot(path=os.path.join(shots, "assistant-phone-failed.png"))
        raise
    window = page.get_by_test_id("assistant-window")
    expect(window).to_be_visible(timeout=TIMEOUT_MS)
    box_ = window.bounding_box() or {}
    report(box_.get("width", 0) >= 380, f"assistant: full screen on a phone ({box_.get('width')} px wide)")
    if said("what can you do", "Try for example", "“what can you do” on a phone (this home's own examples as buttons)"):
        report(window.get_by_test_id("assistant-choice").count() >= 2, "assistant: the examples show as buttons")
    if shots:
        page.screenshot(path=os.path.join(shots, "assistant-phone.png"))
    page.get_by_test_id("assistant-close").click()
    if size:
        page.set_viewport_size(size)
    page.goto(plug.app.url)


OWN_STACK = None  # the throwaway stack's admin password: only there may the e2e turn on two-step sign-in


# The browser's speech, simulated (no microphone or speaker in a test): recognition that is only in the cloud for
# English here (as Chrome on a Mac does with Hungarian) and says what the test sets; reading out that records what it would say.
FAKE_SPEECH = """
(() => {
  window.__nextSpeech = null; window.__spoken = [];
  class FakeRecognition {
    static async available(options) { return options.processLocally ? 'unavailable' : 'available'; }
    static async install() { return false; }
    start() {
      const said = window.__nextSpeech || {text: '', confidence: 0, alternatives: []};
      setTimeout(() => {
        const interim = [{transcript: said.text.split(' ')[0], confidence: 0}]; interim.isFinal = false;
        this.onresult && this.onresult({resultIndex: 0, results: [interim]});
        const final = [{transcript: said.text, confidence: said.confidence},
                       ...(said.alternatives || []).map(text => ({transcript: text, confidence: 0.3}))];
        final.isFinal = true;
        this.onresult && this.onresult({resultIndex: 0, results: [final]});
        this.onend && this.onend();
      }, 150);
    }
    stop() { this.onend && this.onend(); }
    abort() {}
  }
  window.SpeechRecognition = FakeRecognition;
  window.webkitSpeechRecognition = FakeRecognition;
  const voices = [{name: 'Emma', lang: 'en-US', localService: true}, {name: 'Cloud voice', lang: 'en-US', localService: false}];
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  Object.defineProperty(window, 'speechSynthesis', {value: {
    getVoices: () => voices, speak: utterance => window.__spoken.push([utterance.text, utterance.voice && utterance.voice.name]),
    cancel: () => {}, addEventListener: () => {}, removeEventListener: () => {}}});
})();
"""


def assistant_voice_smoke(plug):
    """M3: speech in the assistant, with the browser's speech simulated: the cloud recognition asked first (said what
    it means), a spoken message sent and marked, an uncertain one put in the box with tips, answers read out, the
    voice picker with a cloud voice marked."""
    page, base = plug.page, plug.app.url.rstrip("/")
    shots = os.environ.get("E2E_SHOTS")
    context = page.context.browser.new_context(storage_state=page.context.storage_state(), viewport=page.viewport_size,
                                               locale="en-GB")
    try:
        voice = context.new_page()
        voice.add_init_script(FAKE_SPEECH)
        voice.goto(base + "/")
        voice.get_by_test_id("assistant-open").click()
        window = voice.get_by_test_id("assistant-window")
        expect(window).to_be_visible(timeout=TIMEOUT_MS)
        window.get_by_role("button", name="Assistant menu", exact=True).click()
        voice.get_by_role("menuitem", name="Clear the history", exact=True).click()
        voice.evaluate("window.__nextSpeech = {text: 'turn off the %s', confidence: 0.94, alternatives: []}" % plug.name)
        window.get_by_test_id("assistant-mic").click()
        consent = voice.get_by_test_id("assistant-speech-consent")
        expect(consent).to_be_visible(timeout=TIMEOUT_MS)
        report("in the cloud" in consent.inner_text() and "never the voice" in consent.inner_text(),
               "speech: this language goes through the cloud only, so it asks first, and tells where the sound goes")
        if shots:
            voice.wait_for_timeout(400)
            voice.screenshot(path=os.path.join(shots, "assistant-speech-consent.png"))
        voice.get_by_test_id("assistant-speech-allow").click()
        replies = window.get_by_test_id("assistant-reply")
        try:
            expect(replies.last).to_contain_text("Turned off", timeout=TIMEOUT_MS)
            spoken = window.get_by_test_id("assistant-spoken").last
            report("recognized in the cloud" in spoken.inner_text(), f"a spoken command carried out, marked: “{spoken.inner_text()}”")
            plug.expect_state("switched off by the spoken command", lambda state: state.get("on") is False, "switch")
        except AssertionError:
            report(False, "no answer came to the spoken command (%s)" % window.inner_text()[-300:].replace("\n", " | "))
        # Unsure: put in the box to check, with the browser's other guesses.
        voice.evaluate("window.__nextSpeech = {text: 'turn on the %s', confidence: 0.5, alternatives: ['turn on the %ss']}"
                       % (plug.name, plug.name))
        window.get_by_test_id("assistant-mic").click()
        box = voice.get_by_test_id("assistant-input")
        try:
            expect(box).to_have_value("turn on the %s" % plug.name, timeout=TIMEOUT_MS)
            note = window.get_by_test_id("assistant-voice-note")
            report("Did I get it right?" in note.inner_text() and (plug.name + "s") in note.inner_text(),
                   "an unsure recognition: it goes into the text box to be checked, with hints")
        except AssertionError:
            report(False, "the unsure recognition did not get into the text box")
        # Read out: on from the menu; the answer to the checked sentence is read with the local voice.
        window.get_by_role("button", name="Assistant menu", exact=True).click()
        voice.get_by_test_id("assistant-read-toggle").click()
        box.press("Enter")
        try:
            expect(replies.last).to_contain_text("Turned on", timeout=TIMEOUT_MS)
            voice.wait_for_timeout(200)
            read = voice.evaluate("window.__spoken")
            report(bool(read) and "Turned on" in read[-1][0] and read[-1][1] == "Emma",
                   f"reading aloud: the answer with the local voice ({read[-1] if read else None})")
        except AssertionError:
            report(False, "reading aloud: no answer came")
        window.get_by_role("button", name="Assistant menu", exact=True).click()
        voice.get_by_role("menuitem", name="The reading voice…").click()
        voices = voice.get_by_test_id("assistant-voices")
        expect(voices).to_be_visible(timeout=TIMEOUT_MS)
        report("cloud voice" in voices.inner_text(), "voice picker: two English voices, the cloud one marked")
        if shots:
            voice.wait_for_timeout(400)
            voice.screenshot(path=os.path.join(shots, "assistant-voices.png"))
    finally:
        context.close()


def ai_access_smoke(plug):
    """M4: the admins' AI access tab (what is plugged into the plug), and on the throwaway stack the approval card: an
    AI token's command to a general output waits, the user approves it on the card, then it is done."""
    page, base = plug.page, plug.app.url.rstrip("/")
    shots = os.environ.get("E2E_SHOTS")
    page.goto(base + "/#/admin/ai")
    card = page.get_by_role("region", name=plug.name, exact=True)
    try:
        expect(card).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "AI access page: the device's functions with their levels")
    except AssertionError:
        report(False, "AI access page: the E2E socket is not on it")
        return
    function = lambda: next(item for device in page.request.get(base + "/api/ai/policy").json()["devices"]  # noqa: E731
                            if device["device_id"] == plug.device_id for item in device["channels"][0]["functions"])
    report(function()["unset"], "a general outlet: “Not set” until somebody says what is plugged in")
    todo = page.get_by_test_id("ai-todo")
    report(todo.is_visible() and plug.name in todo.inner_text(), "a to-do at the top of the page: we do not know what is plugged into the socket")
    todo.get_by_role("group", name=plug.name, exact=True).get_by_role("combobox", name="What is plugged in?").click()
    page.get_by_role("option", name="A lamp, lighting", exact=True).click()
    report(wait_for(lambda: function()["plugged"] == "light" and function()["write"] == "allow"),
           "“What is plugged in?”: a lamp → the AI may switch it freely")
    card.locator(".MuiAccordionSummary-root").click()  # the device opened: its functions on the one scale
    scale = card.get_by_role("group", name="Switch").first
    try:
        expect(scale.get_by_role("button", name="Acts on its own", exact=True)).to_have_attribute("aria-pressed", "true", timeout=TIMEOUT_MS)
        report(True, "one scale for each function: the socket is at “Handles it by itself”")
        scale.get_by_role("button", name="View only", exact=True).click()
        report(wait_for(lambda: function()["read"] == "allow" and function()["write"] == "deny"), "“Only sees it”: it may read it, not switch it")
    except AssertionError:
        report(False, "one scale for each function: the socket's row is not the expected one")
    if shots:
        page.screenshot(path=os.path.join(shots, "ai-access.png"), full_page=True)
    card.get_by_role("button", name="Back to the suggested setting").click()
    page.get_by_role("dialog").get_by_role("button", name="Reset", exact=True).click()
    card.get_by_role("combobox", name="What is plugged in?").click()
    page.get_by_role("option", name="Not set", exact=True).click()
    report(wait_for(lambda: function()["write"] == "confirm" and function()["read"] == "allow"),
           "put back: “Not set” → with approval")
    if OWN_STACK is None:
        report(True, "approval card and wizard: only in the e2e's own environment (it would make an AI token in the account)")
        page.goto(base + "/")
        return
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    made = page.request.post(base + "/api/account/tokens/create", data={"name": "E2E AI", "scope": "ai"}).json()
    try:
        page.goto(base + "/")
        before = plug.state(capability="switch").get("on")
        asked = page.request.post(base + "/api/v1/devices/%s/1/switch" % plug.device_id, data={"set": {"on": not before}},
                                  headers={"Authorization": "Bearer " + made["token"]})
        report(asked.status == 202 and asked.json().get("code") == "ai_pending", f"AI token: the socket waits for approval ({asked.status})")
        approval = page.get_by_test_id("ai-approval")
        expect(approval).to_be_visible(timeout=TIMEOUT_MS)
        text = approval.get_by_test_id("ai-approval-text").inner_text()
        report(plug.name in text and ("switch on" in text or "switch off" in text),
               f"approval card with the central's text: “{text}”")
        if shots:
            page.screenshot(path=os.path.join(shots, "ai-approval.png"))
        approval.get_by_role("button", name="Approve", exact=True).click()
        plug.expect_state("carried out after the approval", lambda state: state.get("on") is (not before), "switch")
        expect(approval).to_have_count(0, timeout=TIMEOUT_MS)
        ai_proposal_smoke(page, base, plug, made["token"], shots)
        ai_connect_wizard(page, base, shots)
    finally:
        page.request.post(base + "/api/account/tokens/revoke", data={"id": made["record"]["id"]})
        for token in page.request.get(base + "/api/account/tokens").json()["tokens"]:
            if token["scope"] == "ai":
                page.request.post(base + "/api/account/tokens/revoke", data={"id": token["id"]})



def ai_proposal_smoke(page, base, plug, token, shots):
    """The AI proposes a scene (MCP propose_scene): its card asks for a review ("Review"), the scenes page shows the
    proposal with what it would do, the user saves it, and the scene carries the AI's mark."""
    def mcp(tool_name, /, **arguments):
        answer = page.request.post(base + "/api/v1/mcp", headers={"Authorization": "Bearer " + token}, data={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool_name, "arguments": arguments}})
        return answer.json()["result"]["structuredContent"]
    found = mcp("list_devices", query=plug.name)["devices"]
    report(bool(found), f"AI: finds the device by its name ({len(found)})")
    if not found:
        return
    name = "E2E AI scene"
    asked = mcp("propose_scene", name=name, actions=[{"type": "device", "device_id": found[0]["id"], "state": {"on": True}}])
    report(bool(asked.get("request_id")), f"AI: proposes a scene, it waits for approval ({asked.get('status') or asked.get('error')})")
    approval = page.get_by_test_id("ai-approval").filter(has_text=name)
    try:
        expect(approval).to_be_visible(timeout=TIMEOUT_MS)
    except AssertionError:
        report(False, "AI proposal: there is no card about it")
        return
    report("new scene" in approval.inner_text(), "AI proposal: a new scene, says the card")
    approval.get_by_role("button", name="Review", exact=True).click()
    proposal = page.get_by_test_id("ai-proposal").filter(has_text=name)
    try:
        expect(proposal).to_be_visible(timeout=TIMEOUT_MS)
        report(plug.name in proposal.inner_text(), "“Review”: the proposal on the scenes page, with the device in it")
        if shots:
            page.screenshot(path=os.path.join(shots, "ai-proposal.png"))
        report(page.get_by_test_id("ai-approval").filter(has_text=name).count() == 0,
               "on its own page the pop-up card does not repeat the proposal")
        proposal.get_by_role("button", name="Save", exact=True).click()
        expect(proposal).to_have_count(0, timeout=TIMEOUT_MS)
        expect(page.get_by_text("Proposed by AI: E2E AI", exact=False).first).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "saved: the scene with the AI's mark (“Proposed by AI: E2E AI”)")
    except AssertionError as error:
        report(False, f"AI proposal on the scenes page: {str(error).splitlines()[0]}")
    scenes = page.request.get(base + "/api/automations").json().get("scenes") or []
    made = next((scene for scene in scenes if scene["name"] == name), None)
    report(made is not None and made.get("ai_source"), f"the scene is saved, with its AI source ({(made or {}).get('ai_source')})")
    if made:
        page.request.post(base + "/api/scenes/delete", data={"id": made["id"]})
    page.goto(base + "/")


def ai_connect_wizard(page, base, shots):
    """M5: Settings → Your own AI → the wizard: where (this computer), rights, connect (the two-step code, the token,
    the extension's download), try (a simulated MCP request with the new token: "✓ Got it"); the connection listed."""
    page.goto(base + "/#/settings")
    page.get_by_test_id("ai-connect").click()
    dialog = page.get_by_role("dialog", name="Your own AI")
    expect(dialog).to_be_visible(timeout=TIMEOUT_MS)
    dialog.get_by_role("checkbox", name="I understand").check()
    dialog.get_by_role("button", name="Next", exact=True).click()
    dialog.get_by_role("radio", name="Ask only").check()
    dialog.get_by_role("radio", name="Ask and switch").check()
    dialog.get_by_role("textbox", name="The connection’s name").fill("E2E Claude")
    dialog.get_by_role("button", name="Next", exact=True).click()
    report(dialog.get_by_test_id("ai-token-warning").is_visible()
           and dialog.get_by_role("button", name="Create the connection", exact=True).is_disabled(),
           "Own AI wizard: a warning about the token's danger, it cannot be made without accepting it")
    dialog.get_by_role("checkbox", name="I understand, I will keep it safe").check()
    dialog.get_by_role("button", name="Create the connection", exact=True).click()
    token_box = dialog.get_by_test_id("ai-token")
    expect(token_box).to_be_visible(timeout=TIMEOUT_MS)
    token = token_box.inner_text().strip()
    report(token.startswith("gh_"), "Own AI wizard: connection made, the token shows once")
    bundle = page.request.get(base + "/api/ai/bridge.mcpb")
    report(bundle.ok and bundle.body()[:2] == b"PK", f"the Claude Desktop extension can be downloaded ({bundle.status}, zip)")
    dialog.get_by_role("button", name="Next", exact=True).click()
    asked = dialog.get_by_test_id("ai-try-question")
    try:
        expect(asked).to_have_text(re.compile(r"“.{5,}”"), timeout=TIMEOUT_MS)
        report(True, f"trial step: a suggested question from the home ({asked.inner_text()})")
    except AssertionError:
        report(False, "trial step: there is no suggested question")
    answer = page.request.post(base + "/api/v1/mcp", headers={"Authorization": "Bearer " + token},
                               data={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": "list_devices", "arguments": {}}})
    report(answer.ok and answer.json()["result"]["structuredContent"]["total"] > 0,
           "a (simulated) MCP request with the new token: the device list comes")
    try:
        expect(dialog.get_by_test_id("ai-connected")).to_be_visible(timeout=12000)
        report(True, "trial step: “Got it” at the first request")
    except AssertionError:
        report(False, "trial step: “Got it” did not show")
    if shots:
        page.screenshot(path=os.path.join(shots, "ai-connect.png"))
    dialog.get_by_role("button", name="Done", exact=True).click()
    connection = page.get_by_test_id("ai-connection").filter(has_text="E2E Claude")
    try:
        expect(connection).to_be_visible(timeout=TIMEOUT_MS)
        report("At home only, on this computer" in connection.inner_text(), "in the list of connections: “Only at home, on this computer”")
    except AssertionError:
        report(False, "the connection is not in the list")


def ai_chat_smoke(page, base, plug, shots):
    """M7: the assistant's "AI" button: set up with a simulated local model (OpenAI-compatible, here in the test), the
    connection checked, "only when the assistant does not understand" (the AI's answer marked, its action listed under
    the AI rules; an understood one marked as the assistant's), "every message", and a Claude app's step shown as an
    event in the chat; the chat's connection listed in Your own AI."""
    import threading
    from http.server import ThreadingHTTPServer

    from test_ai_chat import FakeModel

    model = ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    try:
        page.goto(base + "/")
        page.get_by_test_id("assistant-open").click()
        window = page.get_by_test_id("assistant-window")
        expect(window).to_be_visible(timeout=TIMEOUT_MS)
        window.get_by_role("button", name="Assistant menu", exact=True).click()
        page.get_by_role("menuitem", name="Clear the history", exact=True).click()
        report(window.get_by_test_id("assistant-starters").count() == 1, "the suggested first sentences show in an empty chat")
        window.get_by_test_id("assistant-ai-button").click()
        setup = page.get_by_test_id("ai-chat-setup")
        expect(setup).to_be_visible(timeout=TIMEOUT_MS)
        report(setup.get_by_test_id("ai-chat-outgoing").is_visible(), "AI in the chat: the settings tell what goes out to the provider")
        # GitHub Copilot is offered first: how to get its token, step by step; its runtime comes when saved.
        report(setup.get_by_test_id("ai-chat-provider").inner_text().startswith("GitHub Copilot")
               and setup.get_by_test_id("ai-copilot-runtime").count() == 1,
               "AI in the chat: GitHub Copilot by default, with its runtime's state")
        setup.get_by_test_id("ai-key-how").click()
        guide = page.get_by_test_id("ai-key-guide")
        try:
            expect(guide).to_be_visible(timeout=TIMEOUT_MS)
            text = guide.inner_text()
            report("Copilot Requests" in text and "Resource owner" in text
                   and guide.get_by_role("link", name="New token on GitHub").get_attribute("href")
                   == "https://github.com/settings/personal-access-tokens/new",
                   "the Copilot token's guide: fine-grained token, Copilot Requests, the own account, the link")
        except AssertionError:
            report(False, "the Copilot token's guide did not open")
        if shots:
            page.wait_for_timeout(400)  # the dialog's fade-in done
            page.screenshot(path=os.path.join(shots, "ai-copilot-guide.png"))
        page.get_by_role("dialog", name="How do I get a token for GitHub Copilot?").get_by_role("button", name="Close").click()
        expect(guide).to_have_count(0, timeout=TIMEOUT_MS)
        page.get_by_test_id("ai-chat-provider").click()
        page.get_by_role("option", name="Claude", exact=True).click()
        setup.get_by_test_id("ai-key-how").click()  # Claude: how to get its key, step by step
        try:
            expect(guide).to_be_visible(timeout=TIMEOUT_MS)
            text = guide.inner_text()
            report("Claude Console" in text and "Create key" in text and "workspace" in text
                   and guide.get_by_role("link", name="Open API keys").get_attribute("href") == "https://platform.claude.com/keys/api-keys",
                   "the Claude API key's guide: the Console, asking for the key, the workspace, the links")
        except AssertionError:
            report(False, "the Claude API key's guide did not open")
        if shots:
            page.wait_for_timeout(400)  # the dialog's fade-in done
            page.screenshot(path=os.path.join(shots, "ai-key-guide.png"))
        page.get_by_role("dialog", name="How do I get an API key for Claude?").get_by_role("button", name="Close").click()
        expect(guide).to_have_count(0, timeout=TIMEOUT_MS)
        page.get_by_test_id("ai-chat-provider").click()
        page.get_by_role("option", name="Ollama", exact=True).click()
        address = setup.get_by_test_id("ai-chat-address")
        address.fill("http://127.0.0.1:%d/v1" % model.server_address[1])
        setup.get_by_test_id("ai-chat-model").fill("")
        page.get_by_role("button", name="Check the connection").click()
        try:
            expect(page.get_by_text("All right: 1 models available.")).to_be_visible(timeout=TIMEOUT_MS)
            report(True, "AI in the chat: the local model is available, the list of models came")
        except AssertionError:
            report(False, "AI in the chat: checking the connection failed")
        save = page.get_by_test_id("ai-chat-save")
        report(save.is_enabled(), "AI in the chat: the settings can be saved (for the local model without a key too)")
        if shots:
            page.wait_for_timeout(400)  # the dialog's fade-in done
            page.screenshot(path=os.path.join(shots, "ai-chat-setup.png"))
        save.click()
        expect(setup).to_have_count(0, timeout=TIMEOUT_MS)

        box = page.get_by_test_id("assistant-input")
        box.fill("what is new at home, is everything all right?")
        box.press("Enter")
        ai_reply = window.get_by_test_id("assistant-ai-reply")
        try:
            expect(ai_reply).to_have_count(1, timeout=20000)
            expect(ai_reply.last).to_have_text("Asked.")
            actions = window.get_by_test_id("assistant-ai-action")
            expect(actions.first).to_be_visible(timeout=TIMEOUT_MS)
            report("Ollama answered" in window.inner_text() and actions.count() >= 1,
                   f"“only when it does not understand”: the AI answered, marked, its action listed ({actions.first.inner_text()})")
            # The e2e stack has simulated devices only: the action says so.
            report(window.get_by_test_id("assistant-ai-simulated").count() >= 1, "the AI's action on a simulated device: with the “simulated” mark")
        except AssertionError:
            report(False, "“only when it does not understand”: no AI answer came")
        report(window.get_by_test_id("assistant-starters").count() == 0, "no row of first sentences during a conversation and with an AI connected")
        replies = window.get_by_test_id("assistant-reply")
        before = replies.count()
        box.fill(f"is the {plug.name} on?")
        box.press("Enter")
        try:
            expect(replies).to_have_count(before + 1, timeout=TIMEOUT_MS)
            report(window.get_by_test_id("assistant-local").count() >= 1, "what the assistant understood it answered itself, marked (without AI)")
        except AssertionError:
            report(False, "the assistant did not answer the question it understands")
        window.get_by_test_id("assistant-ai-button").click()
        # The next message counts by the saved choice: wait for the central's answer to it.
        with page.expect_response(lambda response: "/api/" in response.url and response.request.method == "POST"):
            page.get_by_role("menuitem", name="Every message goes to the AI").click()
        box.fill(f"turn on the {plug.name}")
        box.press("Enter")
        try:
            expect(ai_reply).to_have_count(2, timeout=20000)
            report(True, "“every message”: the AI got the understood command too")
        except AssertionError:
            report(False, "“every message”: it was not the AI that answered")

        # A step of another AI connection (the Claude app): shown in the chat as an event.
        made = page.request.post(base + "/api/account/tokens/create", data={"name": "E2E Claude app", "scope": "ai"}).json()
        device = page.request.get(base + "/api/v1/devices", headers={"Authorization": "Bearer " + made["token"]}).json()
        plug_id = next(item["id"] for item in device["devices"] if item["name"] == plug.name)
        page.request.post(base + "/api/v1/mcp", headers={"Authorization": "Bearer " + made["token"]}, data={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "control_device", "arguments": {
                "device_id": plug_id, "capability": "switch", "set": {"on": False}}}})
        event = window.get_by_test_id("assistant-event").filter(has_text="E2E Claude app")
        try:
            expect(event.first).to_be_visible(timeout=15000)
            report(True, f"the Claude app's step as an event in the chat: “{event.first.inner_text()}”")
        except AssertionError:
            report(False, "the Claude app's step did not show in the chat")
        if shots:
            page.screenshot(path=os.path.join(shots, "ai-chat.png"))
        page.get_by_test_id("assistant-close").click()
        page.goto(base + "/#/settings")
        listed = page.get_by_test_id("ai-connection").filter(has_text="In the assistant’s chat")
        try:
            expect(listed).to_be_visible(timeout=TIMEOUT_MS)
            report("Ollama" in listed.inner_text(), "the chat's AI connection in the Own AI list: “In the assistant’s chat · Ollama”")
        except AssertionError:
            report(False, "the chat's AI connection is not in the list")
    finally:
        model.shutdown()
        model.server_close()


def ai_phone_way(page, base, shots):
    """M6: the wizard's phone ways (remote access off: why it is needed and the admin's button; on: the address and
    the steps), and an AI app signing in (OAuth): registered with a known return address, the consent page, the code,
    the tokens, an MCP request; the wizard's try step sees it and the connection is listed as the phone's."""
    import base64 as b64
    import hashlib
    import secrets
    from urllib.parse import parse_qs, urlsplit

    page.goto(base + "/#/settings")
    page.get_by_test_id("ai-connect").click()
    dialog = page.get_by_role("dialog", name="Your own AI")
    expect(dialog).to_be_visible(timeout=TIMEOUT_MS)
    dialog.get_by_test_id("ai-where-phone").click()
    dialog.get_by_role("checkbox", name="I understand").check()
    dialog.get_by_role("button", name="Next", exact=True).click()
    report(dialog.get_by_role("textbox", name="The connection’s name").input_value() == "Claude (phone)",
           "Own AI, phone: the connection's name is “Claude (phone)”")
    dialog.get_by_role("button", name="Next", exact=True).click()
    try:
        expect(dialog.get_by_test_id("ai-remote-off")).to_be_visible(timeout=TIMEOUT_MS)
        offered = dialog.get_by_role("link", name="Turn on remote access").is_visible() \
            or "has no remote access" in dialog.inner_text()  # an installation without remote access at all
        report(offered and dialog.get_by_role("button", name="Next", exact=True).is_disabled(),
               "the phone way without remote access: why it is needed, turning it on (or that there is none here), no way further")
    except AssertionError:
        report(False, "the phone way without remote access: there is no explanation")
    if shots:
        page.screenshot(path=os.path.join(shots, "ai-phone-remote-off.png"))
    dialog.get_by_role("button", name="On this computer instead").click()
    report(dialog.get_by_test_id("ai-where-here").locator("input").is_checked(), "“Rather on this computer”: back, this computer chosen")
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    expect(dialog).to_have_count(0, timeout=TIMEOUT_MS)

    # Remote access on (here answered for the page: the e2e stack has no relay), but its server not reached now.
    page.route("**/api/ai/remote", lambda route: route.fulfill(json={
        "available": True, "enabled": True, "connected": False, "mcp_url": "https://home.example/api/v1/mcp", "admin": True}))
    try:
        page.get_by_test_id("ai-connect").click()
        expect(dialog).to_be_visible(timeout=TIMEOUT_MS)
        dialog.get_by_test_id("ai-where-anywhere").click()
        dialog.get_by_role("checkbox", name="I understand").check()
        dialog.get_by_role("button", name="Next", exact=True).click()
        dialog.get_by_role("radio", name="Ask only").check()
        dialog.get_by_role("button", name="Next", exact=True).click()
        url = dialog.get_by_test_id("ai-remote-url")
        expect(url).to_have_text("https://home.example/api/v1/mcp", timeout=TIMEOUT_MS)
        report("no internet" in dialog.inner_text() and "Add custom connector" in dialog.inner_text(),
               "the anywhere way: the address, the steps, and that there is no link to the remote access server now")
        if shots:
            page.screenshot(path=os.path.join(shots, "ai-phone-remote-on.png"))
        dialog.get_by_role("button", name="Next", exact=True).click()

        # The app signs in (as Claude does, here with a loopback return address: a program on this computer).
        callback = "http://127.0.0.1:9/callback"
        registered = page.request.post(base + "/oauth/register", data={"redirect_uris": [callback], "client_name": "E2E app"})
        report(registered.status == 201, f"OAuth: the app registers ({registered.status})")
        refused = page.request.post(base + "/oauth/register", data={"redirect_uris": ["https://evil.example/cb"]})
        report(refused.status == 400, "OAuth: an unknown return address refused")
        client = registered.json()["client_id"]
        verifier = secrets.token_urlsafe(48)
        challenge = b64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        # Another tab of the same signed-in user (the page's own context cannot open one: a new one with its cookies).
        consent_context = page.context.browser.new_context(storage_state=page.context.storage_state(),
                                                           viewport=page.viewport_size, locale="en-GB")
        consent = consent_context.new_page()
        caught = {}
        consent.route("http://127.0.0.1:9/**", lambda route: (caught.update(url=route.request.url), route.fulfill(body="ok")))
        consent.goto(base + "/oauth/authorize?" + urlencode({
            "client_id": client, "redirect_uri": callback, "response_type": "code", "state": "e2e",
            "code_challenge": challenge, "code_challenge_method": "S256", "resource": base + "/api/v1/mcp"}))
        page_box = consent.get_by_test_id("ai-sign-in")
        expect(page_box).to_be_visible(timeout=TIMEOUT_MS)
        try:  # the wizard's choices are read after the page shows
            expect(consent.get_by_role("textbox", name="The connection’s name")).to_have_value("Claude (anywhere)", timeout=TIMEOUT_MS)
        except AssertionError:
            pass  # told by the check below
        text = page_box.inner_text()
        report("E2E app" in text and "A program on this computer" in text
               and consent.get_by_role("radio", name="Ask only").is_checked()
               and consent.get_by_role("textbox", name="The connection’s name").input_value() == "Claude (anywhere)",
               "consent page: the app, the warning, the wizard's rights and name")
        if shots:
            consent.screenshot(path=os.path.join(shots, "ai-sign-in.png"))
        consent.get_by_test_id("ai-sign-in-allow").click()
        consent.wait_for_url(re.compile(r"^http://127\.0\.0\.1:9/callback"), timeout=TIMEOUT_MS)
        back = parse_qs(urlsplit(caught.get("url") or consent.url).query)
        consent_context.close()
        report(back.get("state") == ["e2e"] and "code" in back, "after the consent back to the app with the code")
        made = page.request.post(base + "/oauth/token", form={
            "grant_type": "authorization_code", "code": back["code"][0], "client_id": client,
            "redirect_uri": callback, "code_verifier": verifier})
        report(made.ok and made.json().get("token_type") == "Bearer", f"OAuth: the code exchanged for a token ({made.status})")
        answer = page.request.post(base + "/api/v1/mcp", headers={"Authorization": "Bearer " + made.json()["access_token"]},
                                   data={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "list_devices", "arguments": {}}})
        report(answer.ok and answer.json()["result"]["structuredContent"]["total"] > 0, "MCP with the app's token: the device list comes")
        try:
            expect(dialog.get_by_test_id("ai-connected")).to_be_visible(timeout=12000)
            report(True, "the anywhere way's trial: “Got it” at the first request")
        except AssertionError:
            report(False, "the anywhere way's trial: “Got it” did not show")
        dialog.get_by_role("button", name="Done", exact=True).click()
        connection = page.get_by_test_id("ai-connection").filter(has_text="Claude (anywhere)")
        expect(connection).to_be_visible(timeout=TIMEOUT_MS)
        listed = connection.inner_text()
        report("On the phone and anywhere · E2E app" in listed and "no internet" in listed,
               "the connection in the list: “On the phone and anywhere”, and that it does not work now")
    finally:
        page.unroute("**/api/ai/remote")


def flip(device, channel, capability, instance, what):
    """A switch-like setting (a binary) in the full view, there and back."""
    device.app.open_full_view(device.widget)
    address = f"{channel}/{capability}" + (f"#{instance}" if instance != 1 else "")
    box = device.widget.full.locator(f'[data-address$="/{address}"]').get_by_role("checkbox")
    if not box.count():
        report(False, f"{device.name}: no {what} in the full view")
        return
    before = device.item(channel, capability, instance).get("value")
    for target in (not before, before):
        # Clickable again only once the last command is confirmed and the page shows the state it starts from.
        expect(box.first).to_be_enabled(timeout=TIMEOUT_MS)
        expect(box.first).to_be_checked(checked=not target, timeout=TIMEOUT_MS)
        box.first.click()
        device.expect_item(f"{what} {'switched over' if target is not before else 'back'}",
                           lambda state, t=target: state.get("value") is t, channel, capability, instance)


# A simulated Tuya sensor's Simulation and what it changes: (action, capability, the value it is then).
TUYA_SENSORS = {"sensor:contact": ("door", True), "sensor:motion": ("motion", True), "sensor:smoke": ("smoke", True),
                "sensor:leak": ("leak", True), "sensor:temperature": ("warmer", 22.5)}


def tuya_sensor(sensor):
    """A Tuya sensor (TUYA-13): its reading and battery on the widget; what a person does (Simulation) shows."""
    types = [item["type"] for channel in (sensor.api() or {}).get("channels") or [] for item in channel["capabilities"]]
    kind = next((name for name in TUYA_SENSORS if name in types), None)
    report(kind is not None and "sensor:battery" in types, f"{sensor.name}: its reading and its battery in the heartbeat ({types})")
    if kind and simulate(sensor, TUYA_SENSORS[kind][0]):
        sensor.expect_item(f"Simulation: {TUYA_SENSORS[kind][0]} – the value of {kind} is {TUYA_SENSORS[kind][1]}",
                           lambda state, v=TUYA_SENSORS[kind][1]: state.get("value") == v, 1, kind, log=False)
    # TUYA-17: a battery sensor sleeps off the network; it is read when it wakes (its daily report: one percent less).
    battery = sensor.item(1, "sensor:battery").get("value")
    if type(battery) is int and simulate(sensor, "wake"):
        sensor.expect_item(f"Simulation: it wakes up and reports – its battery is {battery - 1}%",
                           lambda state, b=battery: state.get("value") == b - 1, 1, "sensor:battery", log=False)
    if kind == "sensor:smoke" and not QUICK:  # it waits 16 s for the sensor to fall asleep: the full run only
        tuya_smoke_mute(sensor)
    if kind != "sensor:smoke" and simulate(sensor, "tamper"):  # TUYA-26: its tamper alarm, by its DP map
        sensor.expect_item("Simulation: taken off its holder – tamper alert", lambda state: state.get("value") is True,
                           1, "binary", 1, log=False)
        simulate(sensor, "tamper")
    if kind == "sensor:temperature":  # TUYA-25: its probe and its illuminance
        report(isinstance(sensor.item(1, "number", 1).get("value"), (int, float))
               and isinstance(sensor.item(1, "sensor:illuminance").get("value"), (int, float)),
               f"{sensor.name}: the external probe and the light level too")
    # Its log (the Analytics tab): what it reported, as the maker's app lists it.
    page = sensor.widget.full.page
    page.get_by_role("tab", name="Analytics").click()
    log = page.get_by_test_id("device-log")
    try:
        expect(log).to_be_visible(timeout=TIMEOUT_MS)
        first = log.get_by_test_id("device-log-event").first
        expect(first).to_be_visible(timeout=TIMEOUT_MS)
        report("Battery" in log.inner_text() and "%" in log.inner_text(),
               f"{sensor.name}: a log on the Analytics tab ({' '.join(first.inner_text().split())[:80]})")
    except AssertionError as error:
        report(False, f"{sensor.name}: no log on the Analytics tab ({str(error).splitlines()[0]})")
    sensor.app.close_full_view()


def tuya_smoke_mute(smoke):
    """TUYA-18: muted while it sleeps: the write waits (shown under the button), and goes out when it wakes."""
    # It falls asleep: the mock announces itself for 10 s after a wake, the controller counts it awake 15 s after its
    # last announcement (25 s at most; 16 s was too little when the machine was busy).
    time.sleep(27)
    smoke.widget.full.get_by_role("button", name="Mute the alarm", exact=True).click()
    expected_edge.append((MOCK_TARGET, smoke.device_id, "button"))
    waiting = wait_for(lambda: (smoke.api() or {}).get("queued") == ["1/button"], 10)
    hint = smoke.widget.full.get_by_test_id("queued-until-wake")
    shown = hint.count() if not waiting else (1 if wait_for(lambda: hint.count() == 1, 10) else hint.count())  # the page follows
    report(waiting and shown == 1, f"{smoke.name}: muted while it sleeps: it waits (“Asleep: sent when it wakes”)"
           + ("" if waiting and shown == 1 else f" (waits: {(smoke.api() or {}).get('queued')}, on the UI: {shown})"))
    if simulate(smoke, "wake"):
        report(wait_for(lambda: not (smoke.api() or {}).get("queued") and smoke.item(1, "binary").get("value") is True, 10),
               f"{smoke.name}: sent when it woke: alarm muted")


def switched(device, capability="switch"):
    """A device's own switch on its widget, there and back."""
    switch = device.tile.get_by_role("checkbox", name=f"{device.name} switch", exact=True)
    before = device.state(capability=capability).get("on")
    for target in (not before, before):
        # Clickable again only once the last command is confirmed and the widget shows the state it starts from.
        expect(switch).to_be_enabled(timeout=TIMEOUT_MS)
        expect(switch).to_be_checked(checked=not target, timeout=TIMEOUT_MS)
        switch.click()
        device.expect_state(f"{'ON' if target else 'OFF'} from the widget", lambda state, t=target: state.get("on") is t, capability)


def tuya_thermostat(thermostat):
    """A Tuya thermostat (TUYA-14): warmer from its widget; its mode in the full view."""
    report(click(thermostat.tile, "Warmer"), f"{thermostat.name}: target temperature + on the widget")
    thermostat.expect_state("set warmer (21.5 °C)", lambda state: state.get("target_temperature") == 21.5, "climate")
    thermostat.app.open_full_view(thermostat.widget)
    group = thermostat.widget.full.get_by_role("group", name="Mode", exact=True)
    buttons = [text for text in group.get_by_role("button").all_inner_texts()] if group.count() else []
    report(len(buttons) >= 2, f"{thermostat.name}: modes in the full view ({', '.join(buttons)})")
    if len(buttons) >= 2:
        group.get_by_role("button").nth(1).click()
        thermostat.expect_state("mode: automatic (programme)", lambda state: state.get("mode") == "auto", "climate")
    flip(thermostat, 1, "binary", 2, "frost protection")  # TUYA-28, by its DP map
    report("Temperature correction" in thermostat.widget.full.inner_text() and "Valve open" in thermostat.widget.full.inner_text(),
           f"{thermostat.name}: temperature correction and the valve's state")
    thermostat.app.close_full_view()


def tuya_fan(fan):
    """A Tuya fan (TUYA-14): on from its widget; its speed in the full view."""
    switched(fan)
    fan.app.open_full_view(fan.widget)
    group = fan.widget.full.get_by_role("group", name="Speed", exact=True)
    choice = fan.widget.full.get_by_role("combobox", name=re.compile("^Speed"))
    if group.count():
        group.get_by_role("button", name="5", exact=True).click()
    elif choice.count():
        choice.first.click()
        fan.page.get_by_role("option", name="5", exact=True).click()
    else:
        report(False, f"{fan.name}: no speed picker in the full view")
    if group.count() or choice.count():
        fan.expect_item("speed: 5", lambda state: state.get("value") == "level_5", 1, "enum", 1)
    flip(fan, 1, "binary", 1, "swing")  # TUYA-29, by its DP map
    report(fan.state(2, "switch").get("on") is not None, f"{fan.name}: its light on a channel of its own")
    fan.app.close_full_view()


def tuya_humidifier(humidifier):
    """A Tuya humidifier (TUYA-14): on from its widget; its target humidity and the room's in the full view."""
    switched(humidifier)
    humidifier.app.open_full_view(humidifier.widget)
    text = humidifier.widget.full.inner_text()
    report("target humidity" in text.lower() and text.lower().count("humidity") >= 2,  # the measured one as a heading
           f"{humidifier.name}: target and measured humidity in the full view")
    slider = humidifier.widget.full.get_by_role("slider", name=re.compile("Target humidity"))
    if slider.count():
        slider.first.focus()
        humidifier.page.keyboard.press("ArrowRight")
        humidifier.expect_item("target humidity 50% -> 55%", lambda state: state.get("value") == 55, 1, "number", 1)
    choose(humidifier, "Spray mode", "Sleep")  # TUYA-29, by its DP map
    humidifier.expect_item("humidifying mode: sleep", lambda state: state.get("value") == "sleep", 1, "enum", 1)
    flip(humidifier, 1, "binary", 2, "sterilizing")
    humidifier.app.close_full_view()


def tuya_scenes(scenes):
    """The Tuya app's scenes (TUYA-16): a button each in the full view; one pressed runs it (the controller's log)."""
    names = [(item.get("options") or {}).get("label") for channel in (scenes.api() or {}).get("channels") or []
             for item in channel["capabilities"] if item["type"] == "button"]
    report(len(names) == 3, f"{scenes.name}: the app's scenes as buttons ({', '.join(map(str, names))})")
    scenes.app.open_full_view(scenes.widget)
    full = scenes.widget.full
    report("Movie night" in full.inner_text(), f"{scenes.name}: the scenes' names in the full view")
    button = full.get_by_role("button", name=re.compile("^Movie night"))
    if button.count():
        button.first.click()
        expected_edge.append((MOCK_TARGET, scenes.device_id, "button"))
        report(True, f"{scenes.name}: the “Movie night” scene's button pressed")
    else:
        report(False, f"{scenes.name}: no “Movie night” button ({[text for text in full.get_by_role('button').all_inner_texts()][:8]})")
    scenes.app.close_full_view()


def tuya_strip(strip):
    """Tuya power strip (TUYA-11): its sockets from the widget, its USB port and its one meter for the whole strip."""
    mock_relays(strip)
    report(strip.state(5, "switch").get("on") is not None, f"{strip.name}: the USB port on a channel of its own")
    meter = strip.state(99, "power_meter")
    report(isinstance(meter.get("power"), (int, float)), f"{strip.name}: the whole strip's meter ({meter.get('power')} W)")
    # TUYA-22: a six-socket strip (its 5th and 6th by their codes); TUYA-20: its backlight.
    report(strip.state(6, "switch").get("on") is not None and strip.state(7, "switch").get("on") is not None,
           f"{strip.name}: the 5th and the 6th socket too")
    flip(strip, 99, "binary", 9, "backlight")
    strip.app.close_full_view()


def tuya_wall_switch(wall):
    """TUYA-22: an eight-gang wall switch (category kg, by its DP map): every gang a channel; the 8th switched."""
    channels = [channel["index"] for channel in (wall.api() or {}).get("channels") or []]
    report(set(range(1, 9)) <= set(channels), f"{wall.name}: 8 switches on channels of their own ({channels})")
    wall.app.open_full_view(wall.widget)
    box = wall.widget.full.locator('[data-address$="/8/switch"]').get_by_role("checkbox")
    before = wall.state(8, "switch").get("on")
    if box.count():
        box.first.click()
        wall.expect_state("the 8th switch switched over", lambda state: state.get("on") is (not before), "switch", channel=8)
    else:
        report(False, f"{wall.name}: no 8th switch in the full view")
    wall.app.close_full_view()


def tuya_solar(light):
    """TUYA-24: a solar light (tyndj): its battery, its energy saving switched."""
    report(isinstance(light.item(1, "sensor:battery").get("value"), (int, float)), f"{light.name}: its battery")
    flip(light, 1, "binary", 2, "energy saving mode")
    light.app.close_full_view()


def tuya_valve(valve):
    """TUYA-28: a radiator valve (wkf): its target warmer; its temperature correction; the window opened (Simulation)."""
    before = valve.item(1, "climate").get("target_temperature")
    valve.app.open_full_view(valve.widget)
    flip(valve, 1, "binary", 2, "open window detection")
    if simulate(valve, "window"):
        valve.expect_item("Simulation: the window is opened – “Window open”", lambda state: state.get("value") is True,
                          1, "binary", 3, log=False)
        simulate(valve, "window")
    report("Temperature correction" in valve.widget.full.inner_text() and isinstance(before, (int, float)),
           f"{valve.name}: target temperature and temperature correction in the full view")
    valve.app.close_full_view()


def mock_relays(shelly):
    """A Shelly with relays (one or more), small widget: the last relay's switch there and back; a metering one
    shows its power."""
    switches = shelly.tile.get_by_role("checkbox", name=re.compile(" switch$"))
    count = switches.count()
    report(count >= 1, f"{shelly.name}: {count} relay switches on the widget")
    if not count:
        return
    channel = count  # the switches are the relays in order
    before = shelly.state(channel, "switch").get("on")
    for target in (not before, before):
        # Clickable again only once the last command is confirmed and the widget shows the state it starts from.
        expect(switches.nth(count - 1)).to_be_enabled(timeout=TIMEOUT_MS)
        expect(switches.nth(count - 1)).to_be_checked(checked=not target, timeout=TIMEOUT_MS)
        switches.nth(count - 1).click()
        shelly.expect_state(f"relay {channel} {'ON' if target else 'OFF'} from the widget", lambda state, t=target: state.get("on") is t,
                            "switch", channel=channel)
    meter = shelly.state(1, "power_meter")
    if meter:
        report(isinstance(meter.get("power"), (int, float)), f"{shelly.name}: the measured power comes ({meter.get('power')} W)")


def mock_speaker(speaker):
    """A Cast device (speaker, Chromecast, Nest Hub, group), large widget: what plays, the doorbell from the full view."""
    media = speaker.state(capability="media")
    report(bool(media), f"{speaker.name}: playback state in the heartbeat ({media.get('title') or media.get('state')})")
    speaker.app.open_full_view(speaker.widget)
    bell = speaker.widget.full.get_by_role("button", name="Doorbell", exact=True)
    if bell.count():
        bell.click()
        speaker.expect_state("the Chime button plays the controller's own sound", lambda state: state.get("title") == "Doorbell", "media")
    else:
        report(False, f"{speaker.name}: no Chime button in the full view")
    # CAST-16: an address with its own title and picture, from the full view's play panel.
    full = speaker.widget.full
    full.get_by_role("textbox", name="Web address (radio, file)", exact=True).fill("http://radio.invalid/e2e")
    full.get_by_role("textbox", name="Name", exact=True).fill("E2E radio")
    full.get_by_role("textbox", name="Picture (web address, optional)", exact=True).fill("https://radio.invalid/logo.png")
    full.get_by_role("button", name="Play", exact=True).last.click()
    speaker.expect_state("an address, with its own name and picture (CAST-16)", lambda state: state.get("title") == "E2E radio"
                         and state.get("image") == "https://radio.invalid/logo.png", "media")
    # CAST-13: an announcement in the central's voice (here the Mac's own: no Piper in the throwaway stack).
    full.get_by_role("textbox", name="What should it say?", exact=True).fill("E2E announcement")
    full.get_by_role("button", name="Announce", exact=True).click()
    if sys.platform == "darwin":
        speaker.expect_state("an announcement in the central's voice (CAST-13)", lambda state: state.get("title") == "E2E announcement", "media")
    else:  # no voice on this central: the UI says what to turn on
        expect(speaker.app.page.get_by_text("no voice on the central", exact=False).first).to_be_visible(timeout=10000)
        report(True, f"{speaker.name}: an announcement without a voice: the UI tells what to turn on")
    kind = next((item.get("device_class") for channel in (speaker.api() or {}).get("channels") or []
                 for item in channel["capabilities"] if item["type"] == "media"), None)
    if kind == "tv":
        cast_cec(speaker)
    speaker.app.close_full_view()
    if kind == "speaker":
        cast_group_member(speaker)


def cast_cec(tv):
    """CAST-17: a Chromecast the TV does not show (another input, HDMI-CEC) is off; "ignore the TV's input" on, it is
    on while something runs; back."""
    full = tv.widget.full
    if not simulate(tv, "other_input"):
        return
    tv.expect_state("Simulation: the TV is on another input – the Chromecast is OFF", lambda state: state.get("on") is False, "media", log=False)
    setting = full.get_by_role("checkbox", name="Ignore the TV's input (HDMI-CEC)", exact=True)
    if not setting.count():
        report(False, f"{tv.name}: no “Ignore the TV's input signal” setting in the full view")
        return
    setting.click()
    tv.expect_state("the TV's input signal is ignored – the Chromecast is ON (CAST-17)", lambda state: state.get("on") is True, "media")
    if os.environ.get("E2E_SHOTS"):  # the player with its picture field and the TV's setting
        tv.page.screenshot(path=os.path.join(os.environ["E2E_SHOTS"], "cast-tv.png"), full_page=True)
    expect(setting).to_be_enabled(timeout=TIMEOUT_MS)
    expect(setting).to_be_checked(timeout=TIMEOUT_MS)  # the first change shown, before the click back
    setting.click()
    tv.expect_state("the TV's input signal counts again – OFF", lambda state: state.get("on") is False, "media")
    simulate(tv, "other_input")
    tv.expect_state("Simulation: the TV back to the Chromecast's input – ON", lambda state: state.get("on") is True, "media", log=False)


def cast_group_member(speaker):
    """CAST-18: a speaker that plays nothing shows what its (simulated) group plays, the group added for it."""
    base = speaker.app.url.rstrip("/")
    added = speaker.page.request.post(base + "/api/devices/simulate", data={
        "target": MOCK_TARGET, "driver": "cast", "model": "Speaker group", "name": "E2E group of the member"})
    group_id = added.json()["device"]["id"] if added.status == 201 else None
    try:
        speaker.page.request.post(base + "/api/command", data={
            "target": MOCK_TARGET, "device_id": speaker.device_id, "action": "capability",
            "params": {"channel": 1, "capability": "media", "set": {"on": False}}})
        report(wait_for(lambda: speaker.state(capability="media").get("title") == "Evening jazz"
                        and speaker.state(capability="media").get("playback") == "playing", 10),
               f"{speaker.name}: with its own playback stopped it shows its group's (CAST-18: "
               f"{speaker.state(capability='media').get('title')})")
        report("Evening jazz" in speaker.tile.inner_text(), f"{speaker.name}: the group's track on the tile too")
    finally:
        if group_id:
            speaker.page.request.post(base + "/api/devices/delete", data={"target": MOCK_TARGET, "device_id": group_id})


def esphome_proxy(proxy):
    """ESPHome Bluetooth proxy (LEDBLE-14): what it reaches in its full view; the LED strip it hears is on the
    simulated network "through the proxy", is added from there and switched; the strip out of its range
    (Simulation): it hears nothing then."""
    def readings():
        return {item["options"].get("label"): item["state"].get("value") for channel in (proxy.api() or {}).get("channels") or []
                for item in channel["capabilities"]}
    report(wait_for(lambda: readings().get("Bluetooth devices heard") == 1 and readings().get("Free Bluetooth connections") == 3, 10),
           f"{proxy.name}: the proxy's state (free connections, devices heard: {readings()})")
    proxy.app.open_full_view(proxy.widget)
    text = proxy.widget.full.inner_text()
    report(all(label in text for label in ("Free Bluetooth connections", "Bluetooth devices heard", "ESPHome version")),
           f"{proxy.name}: its readings' names in the full view")
    proxy.app.close_full_view()
    heard = lambda: [item for item in placed_devices(proxy.app) if item["driver"] == "triones" and item.get("via")]  # noqa: E731
    report(wait_for(lambda: heard(), 10), f"{proxy.name}: the LED strip it hears is on the simulated network, “through the proxy” ({[item.get('via') for item in heard()]})")
    base = proxy.app.url.rstrip("/")
    strip_id = None
    if heard():
        added = proxy.page.request.post(base + "/api/devices/add", data={"target": MOCK_TARGET, "address": heard()[0]["address"],
                                                                         "name": "E2E strip through the proxy"})
        strip_id = added.json()["device"]["id"] if added.status == 201 else None
        report(strip_id is not None, f"{proxy.name}: the strip added ({added.status})")
    if strip_id:
        try:
            shown = lambda: next((device for device in next(e for e in proxy.app.api_state()["edges"]  # noqa: E731
                                                            if e["id"] == MOCK_TARGET)["devices"] if device["id"] == strip_id), {})
            wait_for(lambda: shown().get("online"), 10)  # the central knows it (its controller's next report)
            answer = proxy.page.request.post(base + "/api/command", data={
                "target": MOCK_TARGET, "device_id": strip_id, "action": "capability",
                "params": {"channel": 1, "capability": "light", "instance": 1, "set": {"on": True}}})
            lit = lambda: any(item["type"] == "light" and item["state"].get("on") is True  # noqa: E731
                              for device in next(e for e in proxy.app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"]
                              if device["id"] == strip_id for channel in device.get("channels") or [] for item in channel["capabilities"])
            report(wait_for(lit, 10), f"{proxy.name}: the strip heard through the proxy switched on ({answer.status})")
        finally:
            proxy.page.request.post(base + "/api/devices/delete", data={"target": MOCK_TARGET, "device_id": strip_id})
    if simulate(proxy, "strip_away"):
        report(wait_for(lambda: readings().get("Bluetooth devices heard") == 0, 10), f"{proxy.name}: Simulation: the strip went out of range")
        simulate(proxy, "strip_away")
    proxy.app.close_full_view()


def mock_weather_station(station):
    """An Ecowitt gateway added from the UI, large widget: readings only, no controls; every reading in the full view."""
    readings = (station.api() or {}).get("readings") or {}
    report(isinstance(readings.get("temperature_c"), (int, float)), f"{station.name}: readings in the heartbeat ({readings.get('temperature_c')} °C)")
    controls = station.tile.get_by_role("checkbox").count() + station.tile.get_by_role("slider").count()
    report(controls == 0 and "°C" in station.tile.inner_text(), f"{station.name}: its widget has the temperature, no control")
    station.app.open_full_view(station.widget)
    text = station.widget.full.inner_text()
    report(all(word in text for word in ("Pressure", "Wind direction")), f"{station.name}: its full view shows every reading")
    # ECO-05…26: Home Assistant's other readings, by name.
    wanted = ("Dew point", "Feels like", "Vapour pressure deficit", "Strongest gust today", "Rain this year", "Absolute pressure",
              "Piezo", "Raining now", "Leaf wetness", "PM2.5 24-hour average", "PM1", "Last lightning")
    missing = [word for word in wanted if word not in text]
    report(not missing, f"{station.name}: HA's further readings in the full view" + (f" (missing: {missing})" if missing else ""))
    station.app.close_full_view()


def mock_strip(strip):
    """Triones strip, medium widget: on, a quick colour, the brightness, off."""
    tile = strip.tile
    switch = tile.get_by_role("checkbox", name=f"{strip.name} switch", exact=True)
    if strip.state(capability="light").get("on") is not True:
        switch.click()
        strip.expect_state("switched on from the widget", lambda state: state.get("on") is True, "light")
    swatch = tile.get_by_role("button", name="Colour: #ff0000", exact=True)
    report(swatch.count() == 1, f"{strip.name}: the colour buttons are on the medium widget")
    if swatch.count():
        t0 = time.monotonic()
        swatch.click()
        strip.expect_state("red from the colour button", lambda state: state.get("color") == "#ff0000", "light", seconds=6)
        step(f"{strip.name}: colour from the click to the confirmation {time.monotonic() - t0:.1f}s (live value + confirmation after 2 s)")
    report(tile.get_by_role("slider").count() == 0, f"{strip.name}: no brightness slider on the medium widget")
    strip.app.open_full_view(strip.widget)
    slider = strip.widget.full.get_by_role("slider", name=f"{strip.name}: Brightness", exact=True)
    if slider.count():
        current = int(slider.get_attribute("aria-valuenow"))
        slider.focus()
        strip.page.keyboard.press("PageDown" if current > 20 else "PageUp")
        target = current - 10 if current > 20 else current + 10
        strip.expect_state(f"brightness {current}% -> {target}% in the full view", lambda state: state.get("brightness") == target, "light")
    else:
        report(False, f"{strip.name}: no brightness slider in the full view")
    strip.app.close_full_view()
    switch.click()
    strip.expect_state("switched off from the widget", lambda state: state.get("on") is False, "light")


def mock_shelly(shelly):
    """Shelly 2PM, small widget: both relays have their own switch; the second is switched there and back."""
    relays = [shelly.tile.get_by_role("checkbox", name=f"Relay {n} switch", exact=True) for n in (1, 2)]
    report(all(item.count() == 1 for item in relays), f"{shelly.name}: both relays' switches are on the small widget")
    if not all(item.count() == 1 for item in relays):
        return
    first, before = shelly.state(1, "switch").get("on"), shelly.state(2, "switch").get("on")
    for target in (not before, before):
        relays[1].click()
        shelly.expect_state(f"relay 2 {'ON' if target else 'OFF'} from the widget", lambda state, t=target: state.get("on") is t, "switch", channel=2)
    report(shelly.state(1, "switch").get("on") is first, f"{shelly.name}: relay 1 did not change meanwhile")
    shelly.app.open_full_view(shelly.widget)
    report("Switch-ons" in shelly.widget.full.inner_text(), f"{shelly.name}: switching counter in the full view")
    # Simulation: a Shelly joins it as a Range Extender: it shows on the simulated network at its port.
    if simulate(shelly, "extender_join"):
        base = shelly.app.url.rstrip("/")
        behind = lambda: [item for item in placed_devices(shelly.app) if item["address"].endswith(":8001")]
        report(wait_for(lambda: bool(behind()), 8), f"{shelly.name}: Simulation: the Shelly behind the Range Extender is in the “Visible now” list")
        for item in behind():
            shelly.page.request.post(base + "/api/devices/simulate-unplace", data={"target": MOCK_TARGET, "address": item["address"]})
    # Simulation: the 1st relay switched at the wall: the device pushes it, the state follows.
    if simulate(shelly, "toggle:0"):
        shelly.expect_state("Simulation: relay 1 switched over with the wall switch (push)",
                            lambda state: state.get("on") is (not first), "switch", channel=1, log=False)
        simulate(shelly, "toggle:0")
        shelly.expect_state("Simulation: back", lambda state: state.get("on") is first, "switch", channel=1, log=False)
    shelly.app.close_full_view()
    report(len(re.findall(r"\d W", shelly.tile.inner_text())) == 2, f"{shelly.name}: each relay's power on the widget")
    named = shelly.page.request.post(shelly.app.url.rstrip("/") + "/api/devices/labels", data={
        "target": MOCK_TARGET, "device_id": shelly.device_id,
        "channels": [{"channel": 1, "name": "Kitchen lamp", "tags": []}, {"channel": 2, "name": "Cooker hood", "tags": ["Konyha"]}]})
    try:
        expect(shelly.tile.get_by_role("checkbox", name="Cooker hood switch", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        report(named.ok and shelly.tile.get_by_role("checkbox", name="Kitchen lamp switch", exact=True).count() == 1,
               f"{shelly.name}: the relays got their own names, the widget shows them by those")
    except AssertionError:
        report(False, f"{shelly.name}: the channels' names did not show ({named.status})")
    # Channels on tiles of their own: two tiles, each switching its own relay of the same device.
    split = shelly.page.request.post(shelly.app.url.rstrip("/") + "/api/devices/labels", data={
        "target": MOCK_TARGET, "device_id": shelly.device_id, "split": True,
        "channels": [{"channel": 1, "name": "Kitchen lamp", "tags": []}, {"channel": 2, "name": "Cooker hood", "tags": ["Konyha"]}]})
    fan = region(shelly.page, MOCK_LOCATION).get_by_role("group", name="Cooker hood", exact=True)
    try:
        expect(fan).to_be_visible(timeout=TIMEOUT_MS)
        both = region(shelly.page, MOCK_LOCATION).get_by_role("group", name="Kitchen lamp", exact=True).count() == 1
        before = shelly.state(2, "switch").get("on")
        fan.get_by_role("checkbox", name="Cooker hood switch", exact=True).click()
        shelly.expect_state("a tile of its own: the cooker hood's tile switches relay 2",
                            lambda state: state.get("on") is (not before), "switch", channel=2)
        report(split.ok and both, "channels on tiles of their own: the two relays on two tiles, with their own names")
    except AssertionError as error:
        report(False, f"{shelly.name}: the channels did not show on tiles of their own ({split.status}, {str(error).splitlines()[0]})")
    shelly.page.request.post(shelly.app.url.rstrip("/") + "/api/devices/labels", data={
        "target": MOCK_TARGET, "device_id": shelly.device_id, "split": False, "channels": [{"channel": 1, "tags": []}]})


def mock_tv(tv):
    """Android TV, large widget: power, an app chip, the volume."""
    tile = tv.tile
    switch = tile.get_by_role("checkbox", name=f"{tv.name} switch", exact=True)
    if tv.state(capability="media").get("on") is not True:
        switch.click()
        tv.expect_state("switched on from the widget", lambda state: state.get("on") is True, "media")
    chip = tile.get_by_role("button", name="Netflix", exact=True)
    report(chip.count() == 1, f"{tv.name}: app buttons on the large widget")
    if chip.count():
        chip.click()
        tv.expect_state("Netflix started from the widget", lambda state: state.get("app") == "Netflix", "media")
    slider = tile.get_by_role("slider", name=f"{tv.name}: Volume", exact=True)
    if slider.count():
        current = int(slider.get_attribute("aria-valuenow"))
        slider.focus()
        tv.page.keyboard.press("ArrowUp")
        tv.expect_state(f"volume {current} -> {current + 1}", lambda state: state.get("volume") == current + 1, "media")
    else:
        report(False, f"{tv.name}: no volume slider on the large widget")
    # ATV-17: what the TV tells of itself (its maker, model) among its diagnostics.
    texts = {item["options"].get("label"): item["state"].get("value") for channel in (tv.api() or {}).get("channels") or []
             for item in channel["capabilities"] if item["type"] == "text"}
    report(texts.get("Manufacturer") == "Sony" and texts.get("Model"), f"{tv.name}: the maker and the model the TV tells ({texts})")
    # ATV-18: a key pressed again and again (as an automation's "Key several times" sends it).
    volume = tv.state(capability="media").get("volume")
    page = tv.page
    page.request.post(tv.app.url.rstrip("/") + "/api/command", data={
        "target": MOCK_TARGET, "device_id": tv.device_id, "action": "capability",
        "params": {"channel": 1, "capability": "media", "action": "repeat", "args": {"key": "vol_up", "times": 3, "delay": 0.2}}})
    tv.expect_state(f"volume up three times: {volume} -> {volume + 3}", lambda state: state.get("volume") == volume + 3, "media", log=False)
    tv_app_automation(tv)
    switch.click()
    tv.expect_state("put into standby from the widget", lambda state: state.get("on") is False, "media")
    # Deep standby (Simulation): the remote link is down, the TV looks offline; switched on, it is woken over Cast.
    if simulate(tv, "deep_standby"):
        report(wait_for(lambda: (tv.api() or {}).get("online") is False, 8), f"{tv.name}: Simulation: deep standby, offline")
        tv.app.close_full_view()
        expect(switch).to_be_enabled(timeout=TIMEOUT_MS)
        switch.click()
        tv.expect_state("woken from deep standby (over Cast) from the widget", lambda state: state.get("on") is True, "media")
        report(wait_for(lambda: (tv.api() or {}).get("online") is True, 8), f"{tv.name}: online again (the remote control link is back)")
        expect(switch).to_be_checked(timeout=TIMEOUT_MS)  # clickable again once the widget shows it on
        expect(switch).to_be_enabled(timeout=TIMEOUT_MS)
        switch.click()
        tv.expect_state("in standby again", lambda state: state.get("on") is False, "media", log=False)
    tv_pair_again(tv)


def tv_pair_again(tv):
    """ATV-19: the TV forgets the controller (Simulation); its warning leads to the settings, where it is paired again
    with the code its screen shows: the same device is online again."""
    if not simulate(tv, "forget_controller"):
        return
    page = tv.page
    report(wait_for(lambda: (tv.api() or {}).get("problem") == "not_paired", 10), f"{tv.name}: the TV forgot the controller (not_paired)")
    button = tv.widget.full.get_by_test_id("problem-open-settings")
    expect(button).to_be_visible(timeout=TIMEOUT_MS)
    button.click()
    card = page.get_by_test_id("tv-pair-card")
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    report(card.get_by_text("does not take this controller", exact=False).count() == 1, f"{tv.name}: the Pair again card in the settings tells it")
    card.get_by_role("button", name="Ask the TV for a code", exact=True).click()
    shown = card.get_by_test_id("simulated-tv-code")
    expect(shown).to_be_visible(timeout=TIMEOUT_MS)
    code = shown.locator("strong").inner_text()
    card.get_by_test_id("tv-pair-code").fill(code)
    card.get_by_role("button", name="Pair", exact=True).click()
    expect(card.get_by_text("The TV is paired again", exact=False)).to_be_visible(timeout=TIMEOUT_MS)
    report(wait_for(lambda: (tv.api() or {}).get("online") is True and not (tv.api() or {}).get("problem"), 10),
           f"{tv.name}: paired again on the same device, online again")
    tv.app.close_full_view()


def tv_app_automation(tv):
    """AUT-H3: an automation's action with an argument, made in the editor: launch an app on the TV (YouTube)."""
    page, base = tv.page, tv.app.url.rstrip("/")
    step(f"{tv.name}: the “Launch an app” action in the automation editor")
    page.goto(base + "/#/automations")
    page.get_by_role("button", name="New automation").click()
    page.get_by_role("menuitem", name=re.compile("^Schedule")).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("textbox", name="Name").fill("e2e tv app")
    dialog.get_by_role("combobox", name=re.compile("^Action ")).click()
    page.get_by_role("option", name="A setting or a button", exact=True).click()
    dialog.get_by_role("combobox", name=re.compile("^Device ")).click()
    page.get_by_role("option", name=re.compile("^" + re.escape(tv.name))).first.click()
    dialog.get_by_role("combobox", name=re.compile("^Setting ")).click()
    offered = page.get_by_role("option").all_inner_texts()
    wanted = {"Remote key", "Launch an app", "Type a text", "Change channel"}
    report(wanted <= set(offered), f"{tv.name}: actions with an argument in the list ({', '.join(sorted(wanted & set(offered)))})")
    page.get_by_role("option", name="Launch an app", exact=True).click()
    dialog.get_by_test_id("setting-arg-app").get_by_role("combobox").click()
    page.get_by_role("option", name=re.compile("^youtube$", re.I)).click()
    dialog.get_by_role("button", name="Save").click()
    card = page.get_by_role("region", name="e2e tv app", exact=True)
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    report(re.search("Launch an app → youtube", card.inner_text(), re.I) is not None,
           f"{tv.name}: on the card: “{next((line for line in card.inner_text().splitlines() if '→' in line), '')}”")
    card.get_by_role("button", name="Run now").click()
    tv.expect_state("the automation started YouTube", lambda state: str(state.get("app") or "").lower() == "youtube", "media",
                    log=False)
    saved = next((item for item in page.request.get(base + "/api/automations").json()["automations"]
                  if item["name"] == "e2e tv app"), None)
    if saved:
        page.request.post(base + "/api/automations/delete", data={"id": saved["id"]})

    step(f"{tv.name}: the same in a scene (AUT-H4): starting Netflix")
    page.goto(base + "/#/scenes")
    page.get_by_role("button", name="New scene").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("textbox", name="Name").fill("e2e tv scene")
    dialog.get_by_role("button", name="Setting or button").click()
    dialog.get_by_role("button", name="Remove row").first.click()  # the empty device row it starts with
    row = dialog.get_by_test_id("setting-action")
    row.get_by_role("combobox", name=re.compile("^Device ")).click()
    page.get_by_role("option", name=re.compile("^" + re.escape(tv.name))).first.click()
    row.get_by_role("combobox", name=re.compile("^Setting ")).click()
    page.get_by_role("option", name="Launch an app", exact=True).click()
    row.get_by_test_id("setting-arg-app").get_by_role("combobox").click()
    page.get_by_role("option", name=re.compile("^netflix$", re.I)).click()
    dialog.get_by_role("button", name="Save").click()
    card = page.get_by_role("region", name="e2e tv scene", exact=True)
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    report("Launch an app → Netflix" in card.inner_text(), f"{tv.name}: the action reads well on the scene's card")
    card.get_by_role("button", name="Run", exact=True).click()
    tv.expect_state("the scene started Netflix", lambda state: str(state.get("app") or "").lower() == "netflix", "media",
                    log=False)
    data = page.request.get(base + "/api/automations").json()
    for scene in data["scenes"]:
        if scene["name"] == "e2e tv scene":
            page.request.post(base + "/api/scenes/delete", data={"id": scene["id"]})
    page.goto(base + "/#/")


def click(scope, name):
    """Clicks the (first) button of that accessible name in a widget or a full view; False when there is none."""
    button = scope.get_by_role("button", name=name, exact=True)
    if not button.count():
        return False
    button.first.click()
    return True


def mock_climate(ac):
    """Gree air conditioner, large widget and full view: power, a mode, the fan, the louvres, a preset, a switch."""
    tile = ac.tile
    if ac.state(capability="climate").get("on") is not True:
        report(click(tile, f"{ac.name} on/off"), f"{ac.name}: power button on the widget")
        ac.expect_state("switched on from the widget", lambda state: state.get("on") is True, "climate")
    report(click(tile, "Cool"), f"{ac.name}: mode icons on the widget")
    ac.expect_state("cooling from the icon", lambda state: state.get("mode") == "cool", "climate")
    report(click(tile, "Warmer"), f"{ac.name}: target temperature + on the widget")
    ac.expect_state("set warmer", lambda state: isinstance(state.get("target_temperature"), (int, float)), "climate")
    ac.app.open_full_view(ac.widget)
    full = ac.widget.full
    report(click(full, "4"), f"{ac.name}: fan speeds in the full view")
    ac.expect_state("fan speed 4", lambda state: state.get("fan_mode") == "medium_high", "climate")
    report(click(full, "Full swing"), f"{ac.name}: louvre icons in the full view")
    ac.expect_state("vertical louvre: full swing", lambda state: state.get("swing_mode") == "full_swing", "climate")
    report(click(full, "Eco"), f"{ac.name}: programmes in the full view")
    ac.expect_state("Eco program", lambda state: state.get("preset_mode") == "eco", "climate")
    report(click(full, "Quiet"), f"{ac.name}: functions in the full view")
    ac.expect_state("quiet mode", lambda state: state.get("quiet") is True, "climate")
    if ac.item(1, "enum", 1):  # GREE-18: the unit's own display in °F, kept when the target changes
        choose(ac, "Temperature unit on the unit", "°F")
        ac.expect_item("its display changes to °F", lambda state: state.get("value") == "fahrenheit", 1, "enum", 1)
        report(click(full, "Warmer"), f"{ac.name}: target temperature + with the °F display too")
        ac.expect_item("its display stays °F", lambda state: state.get("value") == "fahrenheit", 1, "enum", 1, log=False)
        choose(ac, "Temperature unit on the unit", "°C")
        ac.expect_item("back to °C", lambda state: state.get("value") == "celsius", 1, "enum", 1)
    ac.app.close_full_view()
    click(tile, f"{ac.name} on/off")
    ac.expect_state("switched off from the widget", lambda state: state.get("on") is False, "climate")
    # It gets a new IP address from the router (Simulation): unreachable at the old one, then followed to the new.
    if simulate(ac, "new_ip"):
        report(wait_for(lambda: (ac.api() or {}).get("online") is False, 8), f"{ac.name}: Simulation: a new IP address, unreachable at the old one")
        report(wait_for(lambda: (ac.api() or {}).get("online") is True, 12), f"{ac.name}: the controller found it at its new address, online again")
    ac.app.close_full_view()


def tuya_ac(ac):
    """A1: a Tuya air conditioner (category kt) numbering its DPs its own way, read by its DP map: the climate panel
    (as a Gree's): power, a mode, the fan, the louvres, the display; what it does now; its timer; its remote (Simulation)."""
    tile = ac.tile
    if ac.state(capability="climate").get("on") is not True:
        report(click(tile, f"{ac.name} on/off"), f"{ac.name}: power button on the widget")
        ac.expect_state("switched on from the widget", lambda state: state.get("on") is True, "climate")
    report(click(tile, "Heat"), f"{ac.name}: mode icons on the widget")
    ac.expect_state("heating from the icon", lambda state: state.get("mode") == "heat", "climate")
    report(click(tile, "Warmer"), f"{ac.name}: target temperature + on the widget")
    ac.expect_state("set warmer (24.5 °C, by half degrees as its map says)",
                    lambda state: state.get("target_temperature") == 24.5, "climate")
    ac.app.open_full_view(ac.widget)
    full = ac.widget.full
    report(click(full, "Turbo"), f"{ac.name}: fan speeds in the full view (its own words: turbo too)")
    ac.expect_state("turbo fan", lambda state: state.get("fan_mode") == "turbo", "climate")
    report(click(full, "Full swing"), f"{ac.name}: louvre icons in the full view")
    ac.expect_state("vertical louvre: full swing", lambda state: state.get("swing_mode") == "full_swing", "climate")
    report(click(full, "Display"), f"{ac.name}: functions in the full view (display)")
    ac.expect_state("the display switched off", lambda state: state.get("display_light") is False, "climate")
    ac.expect_item("“Right now”: heating", lambda state: state.get("value") == "heating", 1, "enum", 2, log=False)
    report("Doing now" in full.inner_text(), f"{ac.name}: “Right now” in the full view")
    timer = full.get_by_role("combobox", name=re.compile("^(Turns|Switch) off in"))
    group = full.get_by_role("group", name=re.compile("^(Turns|Switch) off in"))
    if group.count():
        group.get_by_role("button", name="2 h", exact=True).click()
    elif timer.count():
        timer.first.click()
        ac.page.get_by_role("option", name="2 h", exact=True).click()
    report(group.count() + timer.count() > 0, f"{ac.name}: timer with its own steps")
    ac.expect_item("turns off in 2 hours", lambda state: state.get("value") == "2h", 1, "enum", 1)
    if simulate(ac, "ac_fault"):
        ac.expect_item("Simulation: compressor fault – named", lambda state: state.get("value") == "compressor_fault",
                       1, "text", 1, log=False)
        simulate(ac, "ac_fault")
    ac.app.close_full_view()
    click(tile, f"{ac.name} on/off")
    ac.expect_state("switched off from the widget", lambda state: state.get("on") is False, "climate")
    if simulate(ac, "ac_remote"):
        ac.expect_state("Simulation: switched to heating, 23.5 °C with the remote",
                        lambda state: state.get("on") is True and state.get("target_temperature") == 23.5, "climate")
    ac.app.close_full_view()


def tuya_heater(heater):
    """A2: a Tuya heater (qn) by its DP map, on the climate panel: power, warmer, its heat level in its own steps; it
    heats and draws power; tipped over (Simulation) it goes off and says why."""
    tile = heater.tile
    if heater.state(capability="climate").get("on") is not True:
        report(click(tile, f"{heater.name} on/off"), f"{heater.name}: power button on the widget")
        heater.expect_state("switched on from the widget", lambda state: state.get("on") is True, "climate")
    report(click(tile, "Warmer"), f"{heater.name}: target temperature + on the widget")
    heater.expect_state("set warmer (23 °C, by whole degrees)", lambda state: state.get("target_temperature") == 23, "climate")
    heater.app.open_full_view(heater.widget)
    choose(heater, "Heat level", "3")
    heater.expect_item("heat level 3", lambda state: state.get("value") == "level_3", 1, "enum", 1)
    heater.expect_item("it heats (the room is colder than its target)", lambda state: state.get("value") == "heating", 1, "enum", 4, log=False)
    heater.expect_item("it draws 2000 W", lambda state: state.get("power") == 2000, 1, "power_meter", log=False)
    if simulate(heater, "tip_over"):
        heater.expect_state("Simulation: it tips over – goes off", lambda state: state.get("on") is False, "climate")
        heater.expect_item("the fault's name: tipped over", lambda state: state.get("value") == "tip_over", 1, "text", 1, log=False)
        report(wait_for(lambda: "Tip over" in heater.widget.full.inner_text(), 10), f"{heater.name}: the fault in words in the full view")
        simulate(heater, "tip_over")
    heater.app.close_full_view()


def tuya_dehumidifier(dehumidifier):
    """A3: a Tuya dehumidifier (cs) by its DP map: on from its widget; its target humidity in its own steps (fives),
    its fan in its own words; its full tank (Simulation) shown as such."""
    switched(dehumidifier)
    dehumidifier.app.open_full_view(dehumidifier.widget)
    slider = dehumidifier.widget.full.get_by_role("slider", name=re.compile("Target humidity"))
    if slider.count():
        slider.first.focus()
        dehumidifier.page.keyboard.press("ArrowRight")
        dehumidifier.expect_item("target humidity 50% -> 55% (by fives)", lambda state: state.get("value") == 55, 1, "number", 1)
    else:
        report(False, f"{dehumidifier.name}: no “Target humidity” slider")
    choose(dehumidifier, "Fan speed", "High")
    dehumidifier.expect_item("fan: high", lambda state: state.get("value") == "high", 1, "enum", 3)
    if simulate(dehumidifier, "tank_full"):
        dehumidifier.expect_item("Simulation: the water tank fills up", lambda state: state.get("value") is True, 1, "binary", 1, log=False)
        report("Water tank full" in dehumidifier.widget.full.inner_text(), f"{dehumidifier.name}: “The water tank is full” shows")
        simulate(dehumidifier, "tank_full")
    dehumidifier.app.close_full_view()


def tuya_purifier(purifier):
    """A4: a Tuya air purifier (kj) by its DP map: on from its widget; its mode and speed in its own words; smoke
    (Simulation) makes the air quality very poor; its filter reset after a question."""
    switched(purifier)
    purifier.app.open_full_view(purifier.widget)
    choose(purifier, "Mode", "Sleep")
    purifier.expect_item("mode: sleep", lambda state: state.get("value") == "sleep", 1, "enum", 1)
    choose(purifier, "Fan speed", "3")
    purifier.expect_item("level 3", lambda state: state.get("value") == "level_3", 1, "enum", 2)
    if simulate(purifier, "smoke"):
        purifier.expect_item("Simulation: smoke – the air quality is very poor", lambda state: state.get("value") == "severe",
                             1, "enum", 3, log=False)
    reset = purifier.widget.full.get_by_role("button", name=re.compile("^Filter changed"))
    if reset.count():
        reset.first.click()
        dialog = purifier.page.get_by_role("dialog")
        if dialog.count():
            dialog.get_by_role("button").last.click()
        purifier.expect_item("the filter reset (100%)", lambda state: state.get("value") == 100, 1, "number", 2, log=False)
    else:
        report(False, f"{purifier.name}: no “Filter changed” button")
    purifier.app.close_full_view()


def p1_meter(meter):
    """A P1 smart meter, large widget: the meter view (its power); the oven goes on (Simulation) and the power
    drawn grows; the full view shows the meter's readings by name, and a message from the network operator
    where the variant can send one."""
    report(re.search(r"\d W", meter.tile.inner_text()) is not None, f"{meter.name}: the power on the widget")
    before = meter.item(1, "power_meter").get("power") or 0
    if simulate(meter, "oven_on"):
        meter.expect_item("Simulation: the oven goes on – the power drawn grows",
                          lambda state: (state.get("power") or 0) > before + 1500, 1, "power_meter", log=False)
    texts = lambda: [item["state"].get("value") for channel in (meter.api() or {}).get("channels") or []  # noqa: E731
                     for item in channel["capabilities"] if item["type"] == "text"]
    models = json.loads((ROOT / "drivers" / "p1" / "models.json").read_text(encoding="utf-8"))["models"]
    model = next(item for item in models if item["match"]["version"] == meter.name.split()[-1])  # "E2E P1 <variant>"
    shown = meter.widget.full.inner_text()
    report("Power drawn" in shown, f"{meter.name}: the readings' names in the full view")
    if any(channel["channel"] == 2 for channel in model["channels"]):  # several channels: each with a heading
        report("Electricity meter" in shown.split("\n"), f"{meter.name}: the meter's channel by its own name (“Electricity meter”)")
        report("L1" in shown.split(), f"{meter.name}: the phases with headings of their own (L1)")
    if any(item.get("label") == "Message" for channel in model["channels"] for item in channel["capabilities"]) \
            and simulate(meter, "message"):
        report(wait_for(lambda: "Planned maintenance tomorrow 9-11h" in texts(), TIMEOUT_MS / 1000),
               f"{meter.name}: Simulation: a message from the network operator – it shows")
    meter.app.close_full_view()
    if model["match"]["version"] == "5":
        p1_address(meter, model["name"])


def p1_address(meter, model):
    """A meter added by its address moves (another port, a reader's new IP address): a new address given in its
    settings ("Change the address") is tried there first: where nothing answers it says so and keeps the old one; at a meter
    of the same kind (one put on the simulated network) it switches, and the meter reads on."""
    base = meter.app.url.rstrip("/")
    page = meter.page
    placed = page.request.post(base + "/api/devices/simulate-place", data={"target": MOCK_TARGET, "driver": "p1", "model": model})
    report(placed.status == 201, f"{meter.name}: another meter on the simulated network ({placed.status})")
    if placed.status != 201:
        return
    address = placed.json()["address"]
    try:
        meter.tile.get_by_role("button", name=f"Actions: {meter.widget.device_name}").click()
        page.get_by_role("menuitem", name="Settings").click()
        meter.app.open_view = meter.widget
        card = page.get_by_test_id("address-card")
        expect(card).to_be_visible(timeout=TIMEOUT_MS)
        report(address in card.get_by_test_id("simulated-address").inner_text(),
               f"{meter.name}: the Address card in the settings shows the simulated network's address too")
        field = card.get_by_role("textbox", name="New address")
        field.fill("sim-000000")
        refusals.append((409, "/api/device-action"))  # refused: no meter there
        card.get_by_role("button", name="Change the address", exact=True).click()
        expect(page.get_by_text("the device cannot be reached", exact=False).first).to_be_visible(timeout=TIMEOUT_MS)
        report(True, f"{meter.name}: where there is no meter it does not switch (“cannot be reached”)")
        field.fill(address)
        card.get_by_role("button", name="Change the address", exact=True).click()
        expect(card.get_by_text("The device answered at its new address", exact=False)).to_be_visible(timeout=TIMEOUT_MS)
        report(address in card.inner_text(), f"{meter.name}: the address changed ({address})")
        report(wait_for(lambda: (meter.api() or {}).get("online") and not (meter.api() or {}).get("problem"), 15),
               f"{meter.name}: it reads on at its new address (settings → Change the address)")
        meter.app.close_full_view()
    finally:
        page.request.post(base + "/api/devices/simulate-unplace", data={"target": MOCK_TARGET, "address": address})


def choose(device, label, title):
    """An enum's value in the full view: a row of buttons (a few values) or a drop-down list (many). A button waits
    until the page shows it chosen: one shown chosen (the page not yet caught up with the last value) sends nothing."""
    full = device.widget.full
    group = full.get_by_role("group", name=label, exact=True)
    listed = full.get_by_role("combobox", name=re.compile("^" + re.escape(label)))
    wait_for(lambda: group.count() > 0 or listed.count() > 0, TIMEOUT_MS / 1000)  # the view may be still drawing
    if group.count():
        button = group.first.get_by_role("button", name=title, exact=True)
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true", timeout=TIMEOUT_MS)
    else:
        full.get_by_role("combobox", name=re.compile("^" + re.escape(label))).first.click()
        device.page.get_by_role("option", name=title, exact=True).click()


def midea_climate(ac):
    """Midea air conditioner, large widget and full view: power, a mode, the target, the fan, a fixed louvre position,
    the comfort programme, the display; its own settings (breeze, the outdoor unit's silent mode); a dirty filter
    (Simulation) shows."""
    tile = ac.tile
    if ac.state(capability="climate").get("on") is not True:
        report(click(tile, f"{ac.name} on/off"), f"{ac.name}: power button on the widget")
        ac.expect_state("switched on from the widget", lambda state: state.get("on") is True, "climate")
    report(click(tile, "Cool"), f"{ac.name}: mode icons on the widget")
    ac.expect_state("cooling from the icon", lambda state: state.get("mode") == "cool", "climate")
    report(click(tile, "Warmer"), f"{ac.name}: target temperature + on the widget (by half a degree)")
    ac.expect_state("half a degree warmer", lambda state: state.get("target_temperature") == 24.5, "climate")
    ac.app.open_full_view(ac.widget)
    full = ac.widget.full
    report(click(full, "4"), f"{ac.name}: fan speeds in the full view")
    ac.expect_state("fan speed 4", lambda state: state.get("fan_mode") == "medium_high", "climate")
    report(click(full, "Bottom"), f"{ac.name}: the vertical louvre's fixed position")
    ac.expect_state("louvre fixed at the bottom", lambda state: state.get("swing_mode") == "fixed_lower", "climate")
    report(click(full, "Comfort"), f"{ac.name}: the Comfort programme")
    ac.expect_state("Comfort programme", lambda state: state.get("preset_mode") == "comfort", "climate")
    report(click(full, "Display"), f"{ac.name}: the display's switch")
    ac.expect_state("display switched off", lambda state: state.get("display_light") is False, "climate")
    choose(ac, "Breeze", "Breezeless")
    ac.expect_item("airflow: breezeless", lambda state: state.get("value") == "breezeless", 1, "enum", 2)
    full.get_by_role("checkbox", name="Outdoor unit silent", exact=True).click()
    ac.expect_item("silent outdoor unit", lambda state: state.get("value") is True, 1, "binary", 2)
    if simulate(ac, "filter_dirty"):
        ac.expect_item("Simulation: dirty filter – “The filter needs cleaning”", lambda state: state.get("value") is True, 1,
                       "binary", 8, log=False)
    ac.app.close_full_view()
    click(tile, f"{ac.name} on/off")
    ac.expect_state("switched off from the widget", lambda state: state.get("on") is False, "climate")


def midea_dehumidifier(unit):
    """Midea dehumidifier, medium widget and full view: switched on, a mode, the child lock; a full tank (Simulation)
    shows."""
    switched(unit)
    unit.app.open_full_view(unit.widget)
    full = unit.widget.full
    choose(unit, "Mode", "Clothes drying")
    unit.expect_item("mode: clothes drying", lambda state: state.get("value") == "clothes_dry", 1, "enum", 1)
    full.get_by_role("checkbox", name="Child lock", exact=True).click()
    unit.expect_item("child lock switched on", lambda state: state.get("value") is True, 1, "binary", 2)
    if simulate(unit, "tank_full"):
        unit.expect_item("Simulation: the water tank is full", lambda state: state.get("value") is True, 1, "binary", 1, log=False)
    unit.app.close_full_view()


def fronius_where(model, label, channel=None):
    """(channel, capability type, instance) of a Fronius capability by its English label, from models.json."""
    return driver_where("fronius", model, label, channel)


def driver_where(driver, model, label, channel=None):
    """(channel, capability type, instance) of a driver's capability by its English label, from models.json."""
    sys.path.insert(0, str(ROOT))
    from drivers._core.schema import capability_from
    models = json.loads((ROOT / "drivers" / driver / "models.json").read_text(encoding="utf-8"))
    entry = next(item for item in models["models"] if item["name"] == model)
    for spec in models["templates"][entry["uses"]] if "uses" in entry else entry["channels"]:
        for raw in spec["capabilities"]:
            if raw.get("label") == label and channel in (None, spec["channel"]):
                item = capability_from({key: value for key, value in raw.items() if key != "driver"}, "models.json")
                return spec["channel"], item.type, item.instance
    raise KeyError(label)


def fronius_inverter(inverter):
    """A Fronius system, large widget and full view: the production on the tile; the AC power limit switched on and
    set to 50% in the full view (the production drops to it); a Gen24 Plus's charge limit; a Datamanager's second
    inverter and its Ohmpilot's boost; night falls (the inverter sleeps, it is not offline)."""
    model = next(entry[1] for entry in MOCK_DEVICES if entry[2] == inverter.name)
    report(re.search(r"\d W", inverter.tile.inner_text()) is not None, f"{inverter.name}: the production on the widget")
    inverter.app.open_full_view(inverter.widget)
    full = inverter.widget.full
    shown = full.inner_text()
    report("House consumption" in shown and "Smart Meter" in shown, f"{inverter.name}: the full view by names, with the meter's channel")
    channel, kind, instance = fronius_where(model, "AC power limiting")
    full.get_by_role("checkbox", name="AC power limiting", exact=True).first.click()
    inverter.expect_item("AC power limit switched on", lambda state: state.get("value") is True, channel, kind, instance)
    slider = full.get_by_role("slider", name=re.compile("^AC power limit")).first
    slider.focus()
    for _ in range(5):  # PageDown: 10% each
        slider.press("PageDown")
    channel, kind, instance = fronius_where(model, "AC power limit")
    inverter.expect_item("AC limit to 50% with the slider", lambda state: state.get("value") == 50, channel, kind, instance)
    inverter.expect_state("the production falls to the limit (4000 W)", lambda state: (state.get("power") or 1e9) <= 4000.5,
                          "power_meter", log=False)
    full.get_by_role("checkbox", name="AC power limiting", exact=True).first.click()
    if model.startswith("Fronius Gen24 Plus"):
        channel, kind, instance = fronius_where(model, "Charge power limiting")
        full.get_by_role("checkbox", name="Charge power limiting", exact=True).click()
        inverter.expect_item("the battery's charge limit switched on", lambda state: state.get("value") is True, channel, kind, instance)
        if simulate(inverter, "outage"):
            channel, kind, instance = fronius_where(model, "Backup mode")
            inverter.expect_item("Simulation: power cut – island mode", lambda state: state.get("value") is True,
                                 channel, kind, instance, log=False)
            simulate(inverter, "grid_back")
    if "Datamanager" in model:
        report("Inverter 2" in inverter.widget.full.inner_text(), f"{inverter.name}: the second inverter with a channel of its own")
        channel, kind, instance = fronius_where(model, "Ohmpilot state")
        if simulate(inverter, "boost"):
            inverter.expect_item("Simulation: Ohmpilot boost", lambda state: state.get("value") == "boost_mode",
                                 channel, kind, instance, log=False)
    if simulate(inverter, "night"):
        channel, kind, instance = fronius_where(model, "Status", 5)
        inverter.expect_item("Simulation: night – the inverter sleeps", lambda state: state.get("value") == "sleeping",
                             channel, kind, instance, log=False)
        report((inverter.api() or {}).get("online") is True, f"{inverter.name}: not offline at night either")
        simulate(inverter, "day")
    inverter.app.close_full_view()


def goodwe_inverter(inverter):
    """A GoodWe inverter, large widget and full view: the production on the tile; the export limit switched on and
    lowered with its slider; a hybrid's operation mode (eco charge: the battery charges) and depth of discharge; the
    clock synchronised; a grid voltage failure shows; a power cut moves a hybrid off the grid."""
    model = next(entry[1] for entry in MOCK_DEVICES if entry[2] == inverter.name)
    hybrid = "hybrid" in model
    report(re.search(r"\d W", inverter.tile.inner_text()) is not None, f"{inverter.name}: the production on the widget")
    inverter.app.open_full_view(inverter.widget)
    full = inverter.widget.full
    shown = full.inner_text()
    report("House consumption" in shown and "Smart Meter" in shown, f"{inverter.name}: the full view by names, with the meter's channel")
    if model.startswith("GoodWe ET"):  # GW-21…23: its second battery, more strings and MPPTs, its second meter
        report(inverter.state(6, "number").get("value") is not None and "Battery 2" in shown and "PV5 voltage" in shown
               and "MPPT3 power" in shown and "Meter 2 power" in shown,
               f"{inverter.name}: battery 2, PV5, the MPPTs and meter 2 in the full view")
    if model.startswith("GoodWe DT"):  # GW-24
        report("Leakage current" in shown, f"{inverter.name}: the leakage current in the full view")
    if not model.startswith("GoodWe ES"):
        channel, kind, instance = driver_where("goodwe", model, "Export limiting")
        full.get_by_role("checkbox", name="Export limiting", exact=True).first.click()
        inverter.expect_item("export limit switched on", lambda state: state.get("value") is True, channel, kind, instance)
    channel, kind, instance = driver_where("goodwe", model, "Export limit")
    before = inverter.item(channel, kind, instance).get("value")
    slider = full.get_by_role("slider", name=re.compile("^Export limit")).first
    slider.focus()
    for _ in range(3):
        slider.press("PageDown")
    inverter.expect_item("the export limit lower with the slider",
                         lambda state: before is not None and (state.get("value") or 1e9) < before, channel, kind, instance)
    if hybrid:
        channel, kind, instance = driver_where("goodwe", model, "Operation mode")
        choose(inverter, "Operation mode", "Eco charge")
        inverter.expect_item("mode: eco charge", lambda state: state.get("value") == "eco_charge", channel, kind, instance)
        choose(inverter, "Operation mode", "General")
        inverter.expect_item("mode: general", lambda state: state.get("value") == "general", channel, kind, instance)
        channel, kind, instance = driver_where("goodwe", model, "Depth of discharge (on the grid)")
        before = inverter.item(channel, kind, instance).get("value")
        slider = full.get_by_role("slider", name=re.compile("^Depth of discharge")).first
        slider.focus()
        slider.press("PageDown")
        inverter.expect_item("the depth of discharge with the slider", lambda state: before is not None and
                             (state.get("value") or 1e9) < before, channel, kind, instance)
    if not model.startswith("GoodWe ES"):
        report(click(full, "Synchronise the clock"), f"{inverter.name}: the clock synchronisation button")
    channel, kind, instance = driver_where("goodwe", model, "Error")
    if simulate(inverter, "fault"):
        inverter.expect_item("Simulation: grid voltage fault", lambda state: state.get("value") not in (None, "no_error"),
                             channel, kind, instance, log=False)
        simulate(inverter, "fault_cleared")
    if hybrid and simulate(inverter, "outage"):
        channel, kind, instance = driver_where("goodwe", model, "Grid mode")
        inverter.expect_item("Simulation: power cut – it leaves the grid", lambda state: state.get("value") == "disconnected",
                             channel, kind, instance, log=False)
        simulate(inverter, "grid_back")
    inverter.app.close_full_view()


def huawei_inverter(inverter):
    """A Huawei SUN2000, large widget and full view: the production on the tile; the export control to zero export (the
    grid gets nothing); the inverter stopped and started again; a hybrid's working mode, a time-of-use period typed in,
    a forced charge (power, duration, the button) and its stop; an alarm shows; a power cut takes it off the grid."""
    model = next(entry[1] for entry in MOCK_DEVICES if entry[2] == inverter.name)
    hybrid = "LUNA2000" in model
    report(re.search(r"\d W", inverter.tile.inner_text()) is not None, f"{inverter.name}: the production on the widget")
    inverter.app.open_full_view(inverter.widget)
    full = inverter.widget.full
    shown = full.inner_text()
    report("House consumption" in shown and "power meter" in shown.lower(), f"{inverter.name}: the full view by names, with the meter's channel")
    channel, kind, instance = driver_where("huawei", model, "Export control")
    choose(inverter, "Export control", "Zero export")
    inverter.expect_item("export: zero", lambda state: state.get("value") == "zero_export", channel, kind, instance)
    choose(inverter, "Export control", "Unlimited")
    inverter.expect_item("export: unlimited", lambda state: state.get("value") == "unlimited", channel, kind, instance)
    channel, kind, instance = driver_where("huawei", model, "Inverter running")
    running = full.get_by_role("checkbox", name="Inverter running", exact=True).first
    running.click()
    inverter.expect_item("the inverter stopped", lambda state: state.get("value") is False, channel, kind, instance)
    expect(running).not_to_be_checked(timeout=TIMEOUT_MS)  # the switch shows it before it is switched back
    running.click()
    inverter.expect_item("the inverter started again", lambda state: state.get("value") is True, channel, kind, instance)
    if hybrid:
        channel, kind, instance = driver_where("huawei", model, "Battery working mode")
        choose(inverter, "Battery working mode", "Time of use")
        inverter.expect_item("battery mode: time-of-use", lambda state: state.get("value") == "time_of_use_luna2000",
                             channel, kind, instance)
        channel, kind, instance = driver_where("huawei", model, "Time-of-use periods")
        field = full.get_by_role("textbox", name="Time-of-use periods", exact=True).first
        field.fill("01:00-05:00/12345/+")
        field.press("Tab")
        inverter.expect_item("a time-of-use period typed in", lambda state: state.get("value") == "01:00-05:00/12345/+",
                             channel, kind, instance)
        channel, kind, instance = driver_where("huawei", model, "Forced charge power")
        slider = full.get_by_role("slider", name=re.compile("^Forced charge power")).first
        slider.focus()
        slider.press("PageUp")
        inverter.expect_item("forced charge power with the slider", lambda state: (state.get("value") or 0) > 0,
                             channel, kind, instance)
        channel, kind, instance = driver_where("huawei", model, "Forced duration")
        slider = full.get_by_role("slider", name=re.compile("^Forced duration")).first
        slider.focus()
        slider.press("PageUp")
        inverter.expect_item("the forced charge's duration with the slider", lambda state: (state.get("value") or 0) > 0,
                             channel, kind, instance)
        channel, kind, instance = driver_where("huawei", model, "Forced charge / discharge")
        report(click(full, "Charge for the duration"), f"{inverter.name}: the forced charge's button")
        inverter.expect_item("forced charging runs", lambda state: state.get("value") == "charging", channel, kind, instance)
        report(click(full, "Stop forced charge / discharge"), f"{inverter.name}: the forced charge's stop button")
        inverter.expect_item("forced charging stopped", lambda state: state.get("value") == "stopped", channel, kind, instance)
    channel, kind, instance = driver_where("huawei", model, "Alarm")
    if simulate(inverter, "alarm"):
        inverter.expect_item("Simulation: grid overvoltage alarm", lambda state: state.get("value") == "grid_overvoltage",
                             channel, kind, instance, log=False)
        simulate(inverter, "alarm_cleared")
    if hybrid and simulate(inverter, "outage"):
        channel, kind, instance = driver_where("huawei", model, "Grid connection")
        inverter.expect_item("Simulation: power cut – island mode", lambda state: state.get("value") == "off_grid",
                             channel, kind, instance, log=False)
        simulate(inverter, "grid_back")
    if hybrid:
        # (0.95.0) the packs on their own channels; a setting Home Assistant adds; an LG RESU's prices; the
        # optimizers (one channel each, from the inverter's files) and one of them overheating.
        shown = full.inner_text()
        report("Unit 1, pack 1" in shown, f"{inverter.name}: the battery packs' own channel")
        report("Optimizer 2" in shown, f"{inverter.name}: the optimizers' own channel")
        if "three-phase" in model:
            report("Smart Dongle" in shown, f"{inverter.name}: the Smart Dongle's channel")
        channel, kind, instance = driver_where("huawei", model, "Adjustment deadband")
        slider = full.get_by_role("slider", name=re.compile("^Adjustment deadband")).first
        slider.focus()
        slider.press("PageUp")
        inverter.expect_item("adjustment deadband with the slider", lambda state: (state.get("value") or 0) > 50,
                             channel, kind, instance)
        _, kind, instance = driver_where("huawei", model, "Running status", 101)
        if simulate(inverter, "optimizer_fault"):
            inverter.expect_item("Simulation: optimizer 2 is faulty", lambda state: state.get("value") == "faulty",
                                 102, kind, instance, log=False)
            simulate(inverter, "optimizer_fault")
        channel, kind, instance = driver_where("huawei", model, "LG RESU time-of-use prices (HH:MM-HH:MM/price; …)")
        if simulate(inverter, "lg_resu"):
            field = full.get_by_role("textbox", name=re.compile("^LG RESU time-of-use prices")).first
            field.fill("00:00-06:00/0.12; 06:00-24:00/0.31")
            field.press("Tab")
            inverter.expect_item("LG RESU prices typed in", lambda state: state.get("value") == "00:00-06:00/0.12; 06:00-24:00/0.31",
                                 channel, kind, instance)
            simulate(inverter, "lg_resu")
    inverter.app.close_full_view()


def huawei_emma(manager):
    """A Huawei EMMA, large widget and full view: the plant's power on the tile; its meters and the devices it found;
    the export control and the battery's working mode chosen, a time-of-use period typed in; night falls."""
    model = "Huawei EMMA energy manager"
    report(re.search(r"\d W", manager.tile.inner_text()) is not None, f"{manager.name}: the power on the widget")
    manager.app.open_full_view(manager.widget)
    full = manager.widget.full
    shown = full.inner_text()
    report("Built-in meter" in shown and "External meter" in shown and "FusionCharge" in shown,
           f"{manager.name}: the full view by names, with its meters and the devices it found")
    channel, kind, instance = driver_where("huawei", model, "Export control")
    choose(manager, "Export control", "Zero export")
    manager.expect_item("export: zero", lambda state: state.get("value") == "zero_export", channel, kind, instance)
    channel, kind, instance = driver_where("huawei", model, "Battery working mode")
    choose(manager, "Battery working mode", "Time of use")
    manager.expect_item("battery mode: time-of-use", lambda state: state.get("value") == "time_of_use", channel, kind, instance)
    channel, kind, instance = driver_where("huawei", model, "Time-of-use periods")
    field = full.get_by_role("textbox", name="Time-of-use periods", exact=True).first
    field.fill("01:00-05:00/12345/+")
    field.press("Tab")
    manager.expect_item("a time-of-use period typed in", lambda state: state.get("value") == "01:00-05:00/12345/+",
                        channel, kind, instance)
    channel, kind, instance = driver_where("huawei", model, "PV power")
    if simulate(manager, "night"):
        manager.expect_item("Simulation: night", lambda state: state.get("value") == 0, channel, kind, instance, log=False)
        simulate(manager, "day")
    manager.app.close_full_view()


def huawei_charger(charger):
    """A Huawei SCharger, large widget and full view: a car plugged in charges; the charging mode, the highest current
    (slider) and three-phase charging set; unplugged it stops."""
    model = "Huawei SCharger EV charger"
    charger.app.open_full_view(charger.widget)
    full = charger.widget.full
    channel, kind, instance = driver_where("huawei", model, "Status")
    if simulate(charger, "plug_in"):
        charger.expect_item("Simulation: the car is charging", lambda state: state.get("value") == "charging", channel, kind,
                            instance, log=False)
    channel, kind, instance = driver_where("huawei", model, "Charging mode")
    choose(charger, "Charging mode", "Green power")
    charger.expect_item("charging mode: green energy", lambda state: state.get("value") == "green", channel, kind, instance)
    channel, kind, instance = driver_where("huawei", model, "Highest charging current")
    slider = full.get_by_role("slider", name=re.compile("^Highest charging current")).first
    slider.focus()
    slider.press("PageDown")
    charger.expect_item("highest charging current with the slider", lambda state: (state.get("value") or 16) < 16,
                        channel, kind, instance)
    channel, kind, instance = driver_where("huawei", model, "Three-phase charging")
    full.get_by_role("checkbox", name="Three-phase charging", exact=True).first.click()
    charger.expect_item("single-phase charging", lambda state: state.get("value") is False, channel, kind, instance)
    channel, kind, instance = driver_where("huawei", model, "Status")
    if simulate(charger, "unplug"):
        charger.expect_item("Simulation: the car was unplugged", lambda state: state.get("value") == "standby", channel,
                            kind, instance, log=False)
    charger.app.close_full_view()


def deye_inverter(inverter):
    """A Deye inverter, large widget and full view: the production on the tile; switched off and on again; a hybrid's
    work mode, solar sell, the battery's charge current with the slider and a time-of-use program line typed in; a
    microinverter's output limit; a fault code shows."""
    model = next(entry[1] for entry in MOCK_DEVICES if entry[2] == inverter.name)
    hybrid = "hybrid" in model
    report(re.search(r"\d W", inverter.tile.inner_text()) is not None, f"{inverter.name}: the production on the widget")
    inverter.app.open_full_view(inverter.widget)
    full = inverter.widget.full
    shown = full.inner_text()
    report("PV power" in shown and (not hybrid or "grid" in shown.lower()),
           f"{inverter.name}: the full view by names" + (", with the grid's channel" if hybrid else ""))
    if hybrid:  # a home battery is charged: "Battery", never a sensor cell's "Battery (cell)"
        report("Battery" in shown and re.search(r"\bElem\b", shown) is None,
               f"{inverter.name}: the battery's charge is a home battery's, not a cell's")
    channel, kind, instance = driver_where("deye", model, "Inverter running")
    running = full.get_by_role("checkbox", name="Inverter running", exact=True).first
    running.click()
    inverter.expect_item("the inverter switched off", lambda state: state.get("value") is False, channel, kind, instance)
    expect(running).not_to_be_checked(timeout=TIMEOUT_MS)  # the switch shows it before it is switched back
    running.click()
    inverter.expect_item("the inverter switched on again", lambda state: state.get("value") is True, channel, kind, instance)
    if hybrid:
        channel, kind, instance = driver_where("deye", model, "Work mode")
        choose(inverter, "Work mode", "Selling first")
        inverter.expect_item("mode: selling first", lambda state: state.get("value") == "selling_first",
                             channel, kind, instance)
        channel, kind, instance = driver_where("deye", model, "Solar sell")
        sell = full.get_by_role("checkbox", name="Solar sell", exact=True).first
        sell.click()
        inverter.expect_item("selling solar power switched off", lambda state: state.get("value") is False,
                             channel, kind, instance)
        channel, kind, instance = driver_where("deye", model, "Maximum charge current")
        slider = full.get_by_role("slider", name=re.compile("^Maximum charge current")).first
        slider.focus()
        slider.press("PageDown")
        inverter.expect_item("highest charging current with the slider", lambda state: (state.get("value") or 100) < 100,
                             channel, kind, instance)
        channel, kind, instance = driver_where("deye", model, "Time-of-use programs (HH:MM/W/SoC %/charge; …)")
        programs = "00:00/3000/90/grid; 06:00/3000/30/-; 09:00/5000/20/-; 17:00/5000/30/-; 21:00/5000/40/-; 23:00/3000/80/grid"
        field = full.get_by_role("textbox", name=re.compile("^Time-of-use programs")).first
        field.fill(programs)
        field.press("Tab")
        inverter.expect_item("time-of-use programs typed in", lambda state: state.get("value") == programs,
                             channel, kind, instance)
        # A setting the controller keeps for the driver (the inverter does not know it): kept, and read back.
        channel, kind, instance = driver_where("deye", model, "Battery nominal voltage")
        slider = full.get_by_role("slider", name=re.compile("^Battery nominal voltage")).first
        slider.focus()
        slider.press("PageDown")
        inverter.expect_item("the battery's nominal voltage (kept by the controller)", lambda state: (state.get("value") or 48) < 48,
                             channel, kind, instance)
        channel, kind, instance = driver_where("deye", model, "Generator running")
        if simulate(inverter, "generator_on"):
            inverter.expect_item("Simulation: the generator runs (GEN input)", lambda state: state.get("value") is True,
                                 channel, kind, instance, log=False)
            simulate(inverter, "generator_off")
    if "three-phase" in model:
        report("Battery pack 1" in full.inner_text() and "Battery pack 2" in full.inner_text(),
               f"{inverter.name}: the battery packs' channels (two, says the BMS)")
    if hybrid or "microinverter" in model:
        installer_setting(inverter, model)
    if "microinverter" in model:
        channel, kind, instance = driver_where("deye", model, "Output power limit")
        slider = full.get_by_role("slider", name=re.compile("^Output power limit")).first
        slider.focus()
        slider.press("PageDown")
        inverter.expect_item("the output limit with the slider", lambda state: (state.get("value") or 100) < 100,
                             channel, kind, instance)
    channel, kind, instance = driver_where("deye", model, "Faults")
    if simulate(inverter, "fault"):
        inverter.expect_item("Simulation: fault F13", lambda state: state.get("value") == "F13",
                             channel, kind, instance, log=False)
        simulate(inverter, "fault_cleared")
    inverter.app.close_full_view()


def installer_setting(inverter, model):
    """DY-21: the grid protection limits in their own panel with its warning; changed by an admin only after a
    question (Cancel: nothing is sent; Yes: set)."""
    full = inverter.widget.full
    panel = full.get_by_test_id("installer-settings")
    expect(panel).to_be_visible(timeout=TIMEOUT_MS)
    text = panel.inner_text()
    report("Installer's settings" in text and "Grid voltage protection: high" in text and "protection" in text,
           f"{inverter.name}: the installer settings apart, with a warning")
    channel, kind, instance = driver_where("deye", model, "Grid voltage protection: high")
    slider = panel.get_by_role("slider", name=re.compile("^Grid voltage protection: high")).first
    question = inverter.page.get_by_role("dialog").filter(has_text="Change an installer's setting")
    slider.focus()
    slider.press("PageDown")
    expect(question).to_be_visible(timeout=TIMEOUT_MS)
    question.get_by_role("button", name="Cancel", exact=True).click()
    expect(question).to_be_hidden(timeout=TIMEOUT_MS)
    inverter.expect_item("installer setting: Cancel – it does not change", lambda state: state.get("value") == 264.5,
                         channel, kind, instance)
    slider.focus()
    slider.press("PageDown")
    expect(question).to_be_visible(timeout=TIMEOUT_MS)
    question.get_by_role("button", name="Yes", exact=True).click()
    inverter.expect_item("installer setting: Yes – set", lambda state: (state.get("value") or 264.5) < 264.5,
                         channel, kind, instance)


def mock_swing(swing):
    """4moms mamaRoo, large widget and full view: start (two taps), a pattern, the speed, a track, stop, the note."""
    tile = swing.tile
    report(click(tile, "Start"), f"{swing.name}: start button on the widget")
    report(click(tile, "Tap again to start"), f"{swing.name}: starting asks for a second tap")
    swing.expect_state("started with two taps", lambda state: state.get("moving") is True and state.get("on") is True, "swing")
    report(click(tile, "Motion 5"), f"{swing.name}: motion icons on the widget (by number)")
    swing.expect_state("motion_5", lambda state: state.get("pattern") == "motion_5", "swing")
    report(click(tile, "3"), f"{swing.name}: speed icons on the widget")
    swing.expect_state("speed 3", lambda state: state.get("speed") == 3, "swing")
    swing.app.open_full_view(swing.widget)
    full = swing.widget.full
    report(full.get_by_text("For safety", exact=False).count() >= 1, f"{swing.name}: the safety note in the full view")
    report(click(full, "Sound 4"), f"{swing.name}: sound icons in the full view (by number)")
    swing.expect_state("sound 4 plays", lambda state: state.get("sound") is True and state.get("track") == "track_4", "swing")
    swing.app.close_full_view()
    report(click(tile, "Stop"), f"{swing.name}: stop button on the widget")
    swing.expect_state("stopped with one tap", lambda state: state.get("moving") is False, "swing")
    click(tile, f"{swing.name} on/off")
    swing.expect_state("switched off", lambda state: state.get("on") is False, "swing")
    # Simulation: the swing's own panel (a person at the swing): switched on there, it shows at once.
    if simulate(swing, "power"):
        swing.expect_state("Simulation: switched on at the swing's panel", lambda state: state.get("on") is True, "swing", log=False)
        simulate(swing, "power")
        swing.expect_state("Simulation: and switched off at its panel", lambda state: state.get("on") is False, "swing", log=False)
    swing.app.close_full_view()


def mock_cover(cover):
    """Shelly 2PM in the cover profile, medium widget: close and open with the round icons."""
    report(click(cover.tile, "Close"), f"{cover.name}: up / stop / down icons on the widget")
    cover.expect_state("closed", lambda state: state.get("position") == 0, "cover")
    click(cover.tile, "Open")
    cover.expect_state("opened", lambda state: state.get("position") == 100, "cover")


def mock_slats(cover):
    """Shelly 2PM Gen3 cover with slats, full view: the position and the slats with their sliders."""
    cover.app.open_full_view(cover.widget)
    for name, prop in (("Position", "position"), ("Slats", "tilt")):
        slider = cover.widget.full.get_by_role("slider", name=re.compile(f": {name}$"))
        if not slider.count():
            report(False, f"{cover.name}: no {name.lower()} slider in the full view")
            continue
        current = int(slider.first.get_attribute("aria-valuenow"))
        slider.first.focus()
        cover.page.keyboard.press("PageDown")
        target = max(0, current - 10)
        cover.expect_state(f"{name.lower()} {current}% -> {target}%", lambda state, p=prop, v=target: state.get(p) == v, "cover")
    if "Tuya" in cover.name:  # TUYA-27, by its DP map: its morning / night mode, its second curtain
        choose(cover, "Mode", "Night")
        cover.expect_item("mode: night", lambda state: state.get("value") == "night", 1, "enum", 2)
        report(cover.state(2, "cover").get("position") is not None, f"{cover.name}: the 2nd curtain on a channel of its own")
    cover.app.close_full_view()


def mock_dimmer(dimmer):
    """Shelly dimmer, medium widget: switched off and on."""
    switch = dimmer.tile.get_by_role("checkbox", name=re.compile(" switch$"))
    report(switch.count() >= 1, f"{dimmer.name}: a switch on the widget")
    before = dimmer.state(capability="light").get("on")
    for target in (not before, before):
        # The switch is clickable again only once the last command is confirmed (it shows the new state then).
        expect(switch.first).to_be_enabled(timeout=TIMEOUT_MS)
        expect(switch.first).to_be_checked(checked=not target, timeout=TIMEOUT_MS)
        switch.first.click()
        dimmer.expect_state(f"dimmer {'on' if target else 'off'}", lambda state, t=target: state.get("on") is t, "light")


def mock_rgbw(rgbw):
    """Shelly RGBW, medium widget: a quick colour."""
    swatch = rgbw.tile.get_by_role("button", name="Colour: #0000ff", exact=True)
    report(swatch.count() == 1, f"{rgbw.name}: colour buttons on the widget")
    if swatch.count():
        swatch.click()
        rgbw.expect_state("blue from the colour button", lambda state: state.get("color") == "#0000ff", "light", seconds=8)


def mock_meter(meter):
    """Shelly Pro 3EM, large widget: the total big and the three phases (read only)."""
    text = meter.tile.inner_text()
    report(len(re.findall(r"\d W", text)) >= 4 and "Phase A" in text, f"{meter.name}: the total power and the three phases on the widget")
    meter.app.open_full_view(meter.widget)
    report("Power factor" in meter.widget.full.inner_text(), f"{meter.name}: the power factor for each phase too")
    meter.app.close_full_view()


def mock_ht(sensor):
    """Shelly H&T (a battery device that sleeps), medium widget: the temperature; it wakes up and reports."""
    report("°C" in sensor.tile.inner_text(), f"{sensor.name}: temperature on the widget")
    report(sensor.tile.locator("[data-fresh]").count() == 1, f"{sensor.name}: a device that only measures: how fresh it is, in the header")
    if simulate(sensor, "wake"):
        report(wait_for(lambda: (sensor.api() or {}).get("online") is True, 5), f"{sensor.name}: Simulation: it wakes up and reports, stays online")
    sensor.app.close_full_view()


def mock_smoke(smoke):
    """Shelly Plus Smoke (sleeps): the alarm (Simulation) shows, and is muted from the full view."""
    if simulate(smoke, "smoke_alarm:0"):
        smoke.expect_item("Simulation: the smoke alarm comes (it wakes up and reports)", lambda state: state.get("value") is True, 1, "sensor:smoke", log=False)
    smoke.widget.full.get_by_role("button", name="Mute the alarm", exact=True).click()
    expected_edge.append((MOCK_TARGET, smoke.device_id, "button"))
    report(True, f"{smoke.name}: alarm muted from the full view")
    smoke.app.close_full_view()


def mock_thermostat(display):
    """Shelly Wall Display: its thermostat switched off and back to heating (the mode buttons of its full view)."""
    display.app.open_full_view(display.widget)
    modes = display.widget.full.get_by_role("group", name="Mode", exact=True)
    modes.get_by_role("button", name="Off", exact=True).click()
    display.expect_item("thermostat switched off", lambda state: state.get("mode") == "off", 2, "climate")
    # Clickable again only once the full view shows "off" confirmed (the buttons wait for the last command).
    expect(modes.get_by_role("button", name="Off", exact=True)).to_have_attribute("aria-pressed", "true", timeout=TIMEOUT_MS)
    expect(modes.get_by_role("button", name="Heat", exact=True)).to_be_enabled(timeout=TIMEOUT_MS)
    modes.get_by_role("button", name="Heat", exact=True).click()
    display.expect_item("thermostat: heating", lambda state: state.get("mode") == "heat", 2, "climate")
    if simulate(display, "thermostat_up:0"):
        display.expect_item("Simulation: +0.5 °C at the display", lambda state: state.get("target_temperature") == 22.0, 2, "climate", log=False)
    display.app.close_full_view()


def mock_blu(gateway):
    """Shelly BLU Gateway: a BLU H&T's readings, a BLU Button's press (an event), a BLU door sensor, a BLU TRV."""
    gateway.app.open_full_view(gateway.widget)
    text = gateway.widget.full.inner_text()
    report(all(name in text for name in ("Bedroom H&T", "BLU button", "Front door", "Living room radiator")),
           f"{gateway.name}: the BLU devices as channels in the full view")
    if simulate(gateway, "blu_press:201:double_push"):
        gateway.expect_item("Simulation: the BLU button's double press comes as an event",
                            lambda state: state.get("event") == "double_push", 2, "event", log=False)
    if simulate(gateway, "blu_flip:203"):
        gateway.expect_item("Simulation: the BLU door opens", lambda state: state.get("value") is True, 3, "sensor:contact", log=False)
    report(gateway.item(4, "climate").get("target_temperature") == 21.0, f"{gateway.name}: the BLU TRV's target temperature shows")
    gateway.app.close_full_view()


def mock_gen1_relay(relay):
    """Shelly 2.5 (Gen1), small widget: the second relay switched from its widget; the first at the wall (CoIoT)."""
    switches = relay.tile.get_by_role("checkbox")
    report(switches.count() == 2, f"{relay.name}: both relays' switches are on the small widget ({switches.count()})")
    before = relay.state(2, "switch").get("on")
    switches.nth(1).click()
    relay.expect_state("relay 2 switched over from the widget (Gen1 HTTP)", lambda state: state.get("on") is (not before), "switch", channel=2)
    first = relay.state(1, "switch").get("on")
    if simulate(relay, "g1toggle:0"):
        relay.expect_state("Simulation: relay 1 with the wall switch (CoIoT)", lambda state: state.get("on") is (not first), "switch", channel=1, log=False)
    relay.app.close_full_view()


def mock_gas(gas):
    """Shelly Gas (Gen1): the valve closed from the full view; a leak (Simulation) shows with its concentration."""
    gas.app.open_full_view(gas.widget)
    gas.widget.full.get_by_role("checkbox", name="Valve open", exact=True).click()
    gas.expect_item("gas valve closed", lambda state: state.get("value") is False, 2, "binary")
    if simulate(gas, "gas_alarm"):
        gas.expect_item("Simulation: a gas leak raises the alarm", lambda state: state.get("value") is True, 1, "sensor:gas", log=False)
        gas.expect_item("the concentration in ppm", lambda state: state.get("value") == 2400, 1, "sensor:gas_concentration", log=False)
    gas.app.close_full_view()


def mock_door(door):
    """Shelly Door/Window 2 (Gen1, sleeps): opened (Simulation: it wakes up to tell it), online by what it told."""
    if simulate(door, "door"):
        door.expect_item("Simulation: the door opens", lambda state: state.get("value") is True, 1, "sensor:contact", log=False)
    report((door.api() or {}).get("online") is True, f"{door.name}: online while it sleeps too (by its last report)")
    door.app.close_full_view()


def mock_vacuum(vacuum):
    """AENO RC2S (Tuya robot vacuum), medium widget: start, pause, resume, stop, to the dock; a fault."""
    tile = vacuum.tile
    report(tile.get_by_test_id("vacuum-tile").count() == 1 and tile.get_by_role("img", name=re.compile(r"^Battery: \d+%$")).count() == 1,
           f"{vacuum.name}: compact vacuum card, the battery with its icon")
    activity = lambda state, want: state.get("activity") == want
    report(click(tile, "Spot clean") is False, f"{vacuum.name}: no spot cleaning (the RC2S cannot do it)")
    for label, want in (("Start", "cleaning"), ("Pause", "paused"), ("Resume", "cleaning"), ("Stop", "idle"),
                        ("Start", "cleaning"), ("To the dock", "returning")):
        try:  # the tile shows the next button once its new state arrived (e.g. "Pause" while it cleans)
            expect(tile.get_by_role("button", name=label, exact=True).first).to_be_visible(timeout=TIMEOUT_MS)
        except AssertionError:
            pass
        report(click(tile, label), f"{vacuum.name}: “{label}” button on the widget")
        vacuum.expect_state(f"{label} → {want}", lambda state, w=want: activity(state, w), "vacuum")
    vacuum.expect_state("back at the dock", lambda state: activity(state, "docked"), "vacuum", seconds=12, log=False)
    if simulate(vacuum, "vacuum_stuck"):
        vacuum.expect_state("Simulation: it gets stuck, reports a fault", lambda state: activity(state, "error") and state.get("error"),
                            "vacuum", log=False)
    # The full view: mopping, the settings, the consumables and the remote control (the device's own data points).
    vacuum.app.open_full_view(vacuum.widget)
    full = vacuum.widget.full
    report("Smart Life" in (full.get_by_test_id("vacuum-note").inner_text() if full.get_by_test_id("vacuum-note").count() else ""),
           f"{vacuum.name}: the full view tells the local control's limits (map, rooms: in the maker's cloud)")
    full.get_by_role("group", name="Water level", exact=True).get_by_role("button", name="High", exact=True).click()
    vacuum.expect_item("water amount: high", lambda state: state.get("value") == "high", 1, "enum", 2)
    full.get_by_role("checkbox", name="Do not disturb", exact=True).click()
    vacuum.expect_item("do not disturb: on", lambda state: state.get("value") is True, 1, "binary", 4)
    report(vacuum.item(1, "number", 14).get("value") == 94, f"{vacuum.name}: the filter is at 94% (worked out from the minutes used)")
    full.get_by_role("button", name="Reset: Filter", exact=True).click()
    confirm = vacuum.page.get_by_role("dialog").filter(has_text="Are you sure?")
    expect(confirm).to_be_visible(timeout=TIMEOUT_MS)
    report(vacuum.item(1, "number", 14).get("value") == 94, f"{vacuum.name}: the reset asks for a confirmation first")
    confirm.get_by_role("button", name="Yes", exact=True).click()
    vacuum.expect_item("filter reset: 100%", lambda state: state.get("value") == 100, 1, "number", 14, log=False)
    expected_edge.append((MOCK_TARGET, vacuum.device_id, "button"))
    full.get_by_role("button", name="Forward", exact=True).click()
    report(True, f"{vacuum.name}: remote control: “Forward” button")
    report("1.5.29" in full.inner_text(), f"{vacuum.name}: the firmware in the full view")
    flip(vacuum, 1, "binary", 10, "sound muted")  # TUYA-30, by its DP map
    report(full.get_by_role("button", name="Reset the map").count() > 0, f"{vacuum.name}: “Delete the map” button")
    vacuum.app.close_full_view()


def tapo_vacuum(vacuum):
    """Tapo RV30 / RV20 robot vacuum (TAPO-42..): start, pause, go on, to the dock, done; stuck; the full view's water
    level, auto-empty and dust bin (RV20), a part's reset (confirmed), the firmware."""
    tile = vacuum.tile
    report(tile.get_by_test_id("vacuum-tile").count() == 1, f"{vacuum.name}: vacuum card")
    for label, want in (("Start", "cleaning"), ("Pause", "paused"), ("Resume", "cleaning"), ("To the dock", "returning")):
        try:
            expect(tile.get_by_role("button", name=label, exact=True).first).to_be_visible(timeout=TIMEOUT_MS)
        except AssertionError:
            pass
        report(click(tile, label), f"{vacuum.name}: “{label}” button on the widget")
        vacuum.expect_state(f"{label} → {want}", lambda state, w=want: state.get("activity") == w, "vacuum")
    if simulate(vacuum, "vac_done"):
        vacuum.expect_state("Simulation: it finishes, at the dock", lambda state: state.get("activity") == "docked", "vacuum", log=False)
    if simulate(vacuum, "vac_stuck"):
        vacuum.expect_state("Simulation: the side brush gets stuck", lambda state: state.get("activity") == "error"
                            and state.get("error") == "side_brush_stuck", "vacuum", log=False)
        simulate(vacuum, "vac_stuck")
    vacuum.app.open_full_view(vacuum.widget)
    full = vacuum.widget.full
    report("Tapo app" in (full.get_by_test_id("vacuum-note").inner_text() if full.get_by_test_id("vacuum-note").count() else ""),
           f"{vacuum.name}: the full view tells that the map is in the Tapo app")
    full.get_by_role("group", name="Water level", exact=True).get_by_role("button", name="Heavy", exact=True).click()
    vacuum.expect_item("water amount: high", lambda state: state.get("value") == "high", 1, "enum", 1)
    if "Plus" in vacuum.name or "RV20" in vacuum.name:
        full.get_by_role("combobox", name=re.compile("^Auto-empty")).first.click()
        vacuum.page.get_by_role("option", name="Maximum", exact=True).click()
        vacuum.expect_item("automatic emptying: maximum", lambda state: state.get("value") == "max", 1, "enum", 2)
        report(click(full, "Empty the dust bin"), f"{vacuum.name}: “Empty the dust bin” button")
    report(vacuum.item(1, "number", 26).get("value") == 98, f"{vacuum.name}: the filter is at 98% (from the minutes used)")
    full.get_by_role("button", name="Reset: Filter", exact=True).click()
    confirm = vacuum.page.get_by_role("dialog").filter(has_text="Are you sure?")
    expect(confirm).to_be_visible(timeout=TIMEOUT_MS)
    confirm.get_by_role("button", name="Yes", exact=True).click()
    vacuum.expect_item("filter reset: 100%", lambda state: state.get("value") == 100, 1, "number", 26, log=False)
    report("1.2.0" in full.inner_text(), f"{vacuum.name}: the firmware in the full view")
    vacuum.app.close_full_view()


def mock_hue(hue):
    """Philips Hue Bridge, full view: a lamp's effect, a room's scene, a motion sensor switched off and on, a gradient
    light's mode; at the devices (Simulation): motion (the room's too), MotionAware, a switch's button, the door."""
    hue.app.open_full_view(hue.widget)
    full = hue.widget.full
    full.get_by_role("button", name="Candle", exact=True).first.click()
    hue.expect_item("the lamp's effect: Candle", lambda state: state.get("effect") == "candle", 1, "light")
    scene = next(item for channel in hue.api()["channels"] if channel["index"] == 1001
                 for item in channel["capabilities"] if item["type"] == "enum")
    reading = next(value for value, title in scene["options"]["titles"].items() if title == "Reading")
    full.get_by_role("group", name="Scene", exact=True).first.get_by_role("button", name="Reading", exact=True).click()
    hue.expect_item("the room's scene: Reading", lambda state: state.get("value") == reading, 1001, "enum")
    hue.expect_item("the scene sets the room's lamps", lambda state: state.get("color_temp") == 4300, 1, "light", log=False)
    toggle = full.get_by_role("checkbox", name="Motion detection on", exact=True)
    for target in (False, True):
        expect(toggle).to_be_enabled(timeout=TIMEOUT_MS)  # clickable again once the last change is confirmed
        expect(toggle).to_be_checked(checked=not target, timeout=TIMEOUT_MS)
        toggle.click()
        hue.expect_item(f"motion detection {'ON' if target else 'OFF'}", lambda state, t=target: state.get("value") is t, 2005, "binary")
    if simulate(hue, "motion"):
        hue.expect_item("Simulation: motion at the sensor", lambda state: state.get("value") is True, 2005, "sensor:motion", log=False)
        hue.expect_item("the room's motion tells it too (HUE-22)", lambda state: state.get("value") is True, 1001, "sensor:motion", log=False)
    # HUE-21: a gradient light's mode in the full view.
    choose(hue, "Gradient mode", "Random pixels")
    hue.expect_item("gradient mode: Random points", lambda state: state.get("value") == "random_pixelated", 2, "enum", 2)
    area = next((channel["index"] for channel in hue.api()["channels"] if channel.get("label") == "MotionAware"), None)
    report(area is not None, f"{hue.name}: MotionAware area among the channels (HUE-23)")
    if area is not None and simulate(hue, "motion_aware"):
        hue.expect_item("Simulation: MotionAware motion", lambda state: state.get("value") is True, area, "sensor:motion", log=False)
    before = hue.item(2008, "event").get("count") or 0
    if simulate(hue, "button:1:short_release"):
        hue.expect_item("Simulation: the switch's button 1 short press as an event",
                        lambda state: state.get("event") == "short_release" and (state.get("count") or 0) > before, 2008, "event", log=False)
    door = next(channel["index"] for channel in hue.api()["channels"] if channel.get("label") == "Contact sensor")
    if simulate(hue, "door"):
        hue.expect_item("Simulation: the door opens (contact sensor)", lambda state: state.get("value") is True, door, "sensor:contact", log=False)
    hue.app.close_full_view()


def mock_gen1_buttons(i3):
    """Shelly i3 (Gen1): an input's double press (Simulation) becomes its channel's event."""
    if simulate(i3, "g1press:1:SS"):
        i3.expect_item("Simulation: input 2's double press as an event", lambda state: state.get("event") == "double_push", 2, "event", log=False)
    i3.app.close_full_view()


def mock_buttons(buttons):
    """Shelly i4: its inputs on the widget, and a "button press" automation saved for one of its buttons."""
    report("Door" in buttons.tile.inner_text(), f"{buttons.name}: the inputs on the widget")
    base = buttons.app.url.rstrip("/")
    saved = buttons.page.request.post(base + "/api/automations", data={"name": "e2e button press", "trigger": {
        "type": "event", "target": MOCK_TARGET, "device_id": buttons.device_id, "channel": 3, "event": "double_push"},
        "actions": [{"type": "notify", "recipients": "admins", "message": "Double press"}]})
    report(saved.ok, f"{buttons.name}: a “Button press” automation can be saved for input 3's double press ({saved.status})")
    # Simulation: the 3rd input's double press, done at the (simulated) device itself, becomes its channel's event.
    before = buttons.state(3, "event").get("count") or 0
    if simulate(buttons, "press:2:double_push"):
        buttons.expect_state("Simulation: input 3's double press comes as an event",
                             lambda state: state.get("event") == "double_push" and (state.get("count") or 0) > before,
                             "event", channel=3, log=False)
    buttons.app.close_full_view()  # the simulation opened it: the next device's tile must be reachable


def mock_tag(tag):
    """iTag key finder: its button (Simulation) becomes an event, it beeps from the full view, the out-of-range beep
    is set, and carried out of range it says so (still online)."""
    before = tag.item(3, "event").get("count") or 0
    if simulate(tag, "press"):
        tag.expect_item("Simulation: the button's press comes as an event",
                        lambda state: state.get("event") == "single_push" and (state.get("count") or 0) > before, 3, "event", log=False)
    full = tag.widget.full
    full.get_by_role("checkbox", name="Beeping (find it)", exact=True).click()
    tag.expect_item("beeping switched on from the full view", lambda state: state.get("value") is True, 2, "binary")
    full.get_by_role("group", name="Beep when carried out of range", exact=True) \
        .get_by_role("button", name="Loud beep", exact=True).click()
    tag.expect_item("out of range: loud beeping", lambda state: state.get("value") == "high", 1, "enum")
    if simulate(tag, "walk_away"):
        # ITAG-08: a lost link counts as in range for the wait (HA's consider_home, 180 s); with no wait, at once.
        time.sleep(1)
        report(tag.item(1, "binary").get("value") is True and tag.item(1, "number").get("value") == 180,
               f"{tag.name}: carried away, but still in range during the 180 s wait")
        slider = full.get_by_role("slider", name=re.compile("Wait before out of range"))
        slider.focus()
        tag.page.keyboard.press("Home")
        tag.expect_item("wait set to 0 s", lambda state: state.get("value") == 0, 1, "number")
        tag.expect_item("Simulation: carried out of range (not a fault, only a state)",
                        lambda state: state.get("value") is False, 1, "binary", log=False)
        simulate(tag, "come_back")
    tag.app.close_full_view()


def mock_virtual(pro):
    """Shelly Pro 1PM, full view: a virtual switch, list and button, a script started, the power-cut setting, and a
    virtual switch a script flips (Simulation)."""
    pro.app.open_full_view(pro.widget)
    full = pro.widget.full
    full.get_by_role("checkbox", name="Guest mode", exact=True).click()
    pro.expect_item("virtual switch (Guest mode) ON", lambda state: state.get("value") is True, 2, "binary")
    full.get_by_role("group", name="Mode", exact=True).get_by_role("button", name="Comfort", exact=True).click()
    pro.expect_item("virtual list (Mode): Comfort", lambda state: state.get("value") == "comfort", 2, "enum")
    full.get_by_role("button", name="Doorbell", exact=True).click()
    expected_edge.append((MOCK_TARGET, pro.device_id, "button"))
    report(True, f"{pro.name}: virtual button (Doorbell) pressed")
    full.get_by_role("checkbox", name="Running: Ventilating", exact=True).click()
    pro.expect_item("script (Ventilating) started", lambda state: state.get("value") is True, 3, "binary", 2)
    full.get_by_role("group", name="After a power cut", exact=True).get_by_role("button", name="Restore last", exact=True).click()
    pro.expect_item("after a power cut: the previous state", lambda state: state.get("value") == "restore_last", 1, "enum")
    full.get_by_role("checkbox", name="Valve open", exact=True).click()
    pro.expect_item("water valve (a virtual switch with a role) open", lambda state: state.get("value") is True, 2, "binary", 3)
    before = pro.item(2, "binary", 2).get("value")
    if simulate(pro, "script_flip:201"):
        pro.expect_item("Simulation: a script flips the virtual switch (Door open)",
                        lambda state: state.get("value") is (not before), 2, "binary", 2, log=False)
    pro.app.close_full_view()


def mock_plug_settings(plug):
    """Shelly Plus Plug S: switched from its widget, then its LED ring and its button lock in the full view."""
    switch = plug.tile.get_by_role("checkbox", name=f"{plug.name} switch", exact=True)
    before = plug.state(capability="switch").get("on")
    switch.click()
    plug.expect_state(f"switch {'OFF' if before else 'ON'} from the widget", lambda state: state.get("on") is (not before), "switch")
    plug.app.open_full_view(plug.widget)
    full = plug.widget.full
    full.get_by_role("group", name="LED ring", exact=True).get_by_role("button", name="Off", exact=True).click()
    plug.expect_item("LED ring switched off", lambda state: state.get("value") == "off", 99, "enum")
    full.get_by_role("checkbox", name="Button locked (the plug's button does not switch)", exact=True).click()
    plug.expect_item("the socket's button locked", lambda state: state.get("value") is True, 99, "binary", 3)
    plug.app.close_full_view()


def mock_power_strip(strip):
    """Shelly Power Strip: its last socket from the widget, then one socket's button lock and who switched it."""
    mock_relays(strip)
    strip.app.open_full_view(strip.widget)
    full = strip.widget.full
    full.get_by_role("checkbox", name="Button 3 locked", exact=True).click()
    strip.expect_item("the 3rd socket's button locked", lambda state: state.get("value") is True, 99, "binary", 5)
    report("Remote command" in full.inner_text(), f"{strip.name}: the source of the last switching in words")
    strip.app.close_full_view()


def mock_led_effects(strip):
    """Shelly LED strip: an effect, its palette and the next one from the full view; a colour ends the animation."""
    strip.app.open_full_view(strip.widget)
    full = strip.widget.full
    full.get_by_role("button", name="Aurora", exact=True).click()
    strip.expect_state("animation: Aurora", lambda state: state.get("effect") == "aurora", "light")
    palette = full.get_by_role("group", name="Animation palette", exact=True)
    expect(palette.get_by_role("button", name="Ocean", exact=True)).to_be_enabled(timeout=TIMEOUT_MS)
    palette.get_by_role("button", name="Ocean", exact=True).click()
    strip.expect_item("the animation's palette: Ocean", lambda state: state.get("value") == "ocean", 1, "enum")
    report(full.get_by_text("Animation background", exact=True).count() >= 1, f"{strip.name}: the background colour can be set too")
    full.get_by_role("button", name="Next animation", exact=True).click()
    expected_edge.append((MOCK_TARGET, strip.device_id, "button"))
    strip.expect_state("next animation (after the last one the plain colour)", lambda state: state.get("effect") is None, "light")
    strip.app.close_full_view()
    mock_rgbw(strip)


def mock_uni(uni):
    """Shelly Plus Uni: the scaled inputs in the user's own units; pulses (Simulation) are counted."""
    uni.app.open_full_view(uni.widget)
    text = uni.widget.full.inner_text()
    report("420 l" in text and "bar" in text and "m³" in text, f"{uni.name}: converted values with their own units")
    channel = next(c["index"] for c in uni.api()["channels"] if c.get("label") == "input:2")
    before = uni.item(channel, "number").get("value")
    if simulate(uni, "pulses:2"):
        uni.expect_item("Simulation: 10 pulses on the counter", lambda state: state.get("value") == before + 10, channel, "number", log=False)
    uni.app.close_full_view()


def mock_flood(flood):
    """Shelly Flood Gen4 (sleeps): water, then the sensor cable pulled out (Simulation)."""
    if simulate(flood, "water:0"):
        flood.expect_item("Simulation: water at the sensor", lambda state: state.get("value") is True, 1, "sensor:leak", log=False)
    if simulate(flood, "cable:0"):
        flood.expect_item("Simulation: the sensor cable pulled out", lambda state: state.get("value") is True, 1, "binary", log=False)
    flood.app.close_full_view()


def mock_presence(sensor):
    """Shelly Presence Gen4: someone comes into the second zone, everyone leaves the first (Simulation); the light level."""
    if simulate(sensor, "enter:201"):
        sensor.expect_item("Simulation: somebody in zone 2", lambda state: state.get("value") is True, 2, "sensor:occupancy", log=False)
        sensor.expect_item("one person in zone 2", lambda state: state.get("value") == 1, 2, "number", log=False)
    if simulate(sensor, "leave:200"):
        sensor.expect_item("Simulation: zone 1 empties", lambda state: state.get("value") is False, 1, "sensor:occupancy", log=False)
    report("Twilight" in sensor.widget.full.inner_text(), f"{sensor.name}: the light level in words")
    sensor.app.close_full_view()


def mock_em1(meter):
    """Shelly Pro EM: its contactor from the widget; both clamps' power and energy."""
    mock_relays(meter)
    clamps = [meter.state(channel, "power_meter") for channel in (2, 3)]
    report(all(isinstance(clamp.get("energy"), (int, float)) for clamp in clamps), f"{meter.name}: both meters' consumption comes")


def mock_role_thermostat(thermostat):
    """A LinkedGo thermostat (virtual components with roles): off and on, warmer, and its frost protection; where it has
    working modes, cooling and heating again."""
    tile, name = thermostat.tile, thermostat.name
    for on in (False, True):
        report(click(tile, f"{name} on/off"), f"{name}: power button on the widget")
        thermostat.expect_state("switched on" if on else "switched off", lambda state, on=on: state.get("on") is on, "climate")
    before = thermostat.item(1, "climate").get("target_temperature")
    report(click(tile, "Warmer"), f"{name}: target temperature + on the widget")
    thermostat.expect_state("set warmer", lambda state: (state.get("target_temperature") or 0) > before, "climate")
    if "ST802" in name:
        for label, mode in (("Cool", "cool"), ("Heat", "heat")):
            report(click(tile, label), f"{name}: {label} among the mode icons")
            thermostat.expect_state(label, lambda state, mode=mode: state.get("mode") == mode, "climate")
    thermostat.app.open_full_view(thermostat.widget)
    thermostat.widget.full.get_by_role("checkbox", name="Frost protection", exact=True).click()
    thermostat.expect_item("frost protection switched on", lambda state: state.get("value") is True, 1, "binary")
    thermostat.app.close_full_view()


def mock_charger(charger):
    """A car charger: the car plugged in (Simulation), then the charging started."""
    if simulate(charger, "car:0"):
        charger.expect_item("Simulation: the car plugged in", lambda state: state.get("value") == "charger_insert", 1, "enum", log=False)
    expect(charger.widget.full.get_by_text("Charger insert", exact=True).first).to_be_visible(timeout=TIMEOUT_MS)
    report(True, f"{charger.name}: the charger's state in words")
    charger.widget.full.get_by_role("checkbox", name="Charging", exact=True).click()
    charger.expect_item("charging started", lambda state: state.get("value") is True, 1, "binary")
    charger.app.close_full_view()


def mock_water_valve(valve):
    """A water valve with a meter: closed from the full view; its readings with their units."""
    valve.app.open_full_view(valve.widget)
    full = valve.widget.full
    report("310 kPa" in full.inner_text() and "m³" in full.inner_text(), f"{valve.name}: water pressure and consumption with their units")
    full.get_by_role("checkbox", name="Valve open", exact=True).click()
    valve.expect_item("water valve closed", lambda state: state.get("value") is False, 2, "binary")
    valve.app.close_full_view()


def mock_irrigation(controller):
    """An irrigation controller: one zone opened, and the watering sequence chosen."""
    controller.app.open_full_view(controller.widget)
    full = controller.widget.full
    full.get_by_role("checkbox", name="Irrigation zone 2", exact=True).click()
    controller.expect_item("irrigation zone 2 open", lambda state: state.get("value") is True, 1, "binary", 2)
    full.get_by_role("group", name="Watering sequence", exact=True).get_by_role("button", name="All", exact=True).click()
    controller.expect_item("irrigation sequence: all", lambda state: state.get("value") == "seq_0", 1, "enum")
    controller.app.close_full_view()


def mock_fan(fan):
    """The Shelly fan: a boost in its automatic mode, then the manual mode; the damper room (Simulation)."""
    fan.app.open_full_view(fan.widget)
    full = fan.widget.full
    full.get_by_role("checkbox", name="Boost", exact=True).click()
    fan.expect_item("fan boosted", lambda state: state.get("value") is True, 1, "binary")
    full.get_by_role("group", name="Fan mode", exact=True).get_by_role("button", name="Manual", exact=True).click()
    fan.expect_item("fan: manual mode", lambda state: state.get("value") == "manual", 1, "enum")
    if simulate(fan, "damp:0"):
        fan.expect_item("Simulation: a damper room", lambda state: state.get("value") == "high", 1, "enum", 3, log=False)
    fan.app.close_full_view()


def mock_scent(cury):
    """Shelly Cury: the left scent switched on, the away mode, the left vial taken out (Simulation)."""
    cury.app.open_full_view(cury.widget)
    full = cury.widget.full
    full.get_by_role("checkbox", name=re.compile("Left scent")).first.click()
    cury.expect_state("left scent switched on", lambda state: state.get("on") is True, "switch")
    full.get_by_role("checkbox", name="Away mode", exact=True).click()
    cury.expect_item("away mode switched on", lambda state: state.get("value") is True, 3, "binary")
    if simulate(cury, "vial:0"):
        cury.expect_item("Simulation: the left vial taken out", lambda state: state.get("value") is None, 1, "number", 2, log=False)
    cury.app.close_full_view()


def mock_infrared(remote):
    """Shelly IR: a saved code sent; a remote control heard (Simulation) and its code sent again."""
    remote.app.open_full_view(remote.widget)
    full = remote.widget.full
    full.get_by_role("button", name="TV on / off", exact=True).click()
    expected_edge.append((MOCK_TARGET, remote.device_id, "button"))
    report(True, f"{remote.name}: a saved code sent")
    if simulate(remote, "remote:0"):
        remote.expect_item("Simulation: a remote control's signal", lambda state: state.get("count") == 1, 1, "event", log=False)
    again = full.get_by_role("button", name="Send the last heard code again", exact=True)
    expect(again).to_be_enabled(timeout=TIMEOUT_MS)
    again.click()
    expected_edge.append((MOCK_TARGET, remote.device_id, "button"))
    report(True, f"{remote.name}: the heard code sent again")
    remote.app.close_full_view()


def mock_breaker(breaker):
    """Shelly Pro CB, medium widget: the breaker switched off and on; its safety lock (Simulation) shows."""
    switch = breaker.tile.get_by_role("checkbox", name="Circuit breaker switch", exact=True)
    for target in (False, True):
        # Clickable again only once the last command is confirmed (it shows the new state then).
        expect(switch).to_be_enabled(timeout=TIMEOUT_MS)
        expect(switch).to_be_checked(checked=not target, timeout=TIMEOUT_MS)
        switch.click()
        breaker.expect_state(f"breaker {'ON' if target else 'OFF'} from the widget", lambda state, t=target: state.get("on") is t, "switch")
    if simulate(breaker, "safety:0"):
        breaker.expect_item("Simulation: the safety lock on, the full view tells it",
                            lambda state: state.get("value") is True, 1, "binary", log=False)
        simulate(breaker, "safety:0")
        breaker.expect_item("Simulation: the safety lock off", lambda state: state.get("value") is False, 1, "binary", log=False)
    breaker.app.close_full_view()


TAPO_DEVICE = 99  # the Tapo driver's device channel (signal, LED, firmware, restart)


def tapo_plug(plug):
    """A Tapo or Kasa plug or wall switch, small widget: switched there and back (a metering one shows its power);
    its LED indicator off and on again in the full view."""
    mock_relays(plug)
    plug.app.open_full_view(plug.widget)
    led = plug.widget.full.get_by_role("checkbox", name="LED indicator", exact=True)
    if led.count():
        before = plug.item(TAPO_DEVICE, "binary", 3).get("value")
        for target in (not before, before):
            expect(led).to_be_checked(checked=not target, timeout=TIMEOUT_MS)
            led.click()
            plug.expect_item(f"indicator light {'ON' if target else 'OFF'} in the full view",
                             lambda state, t=target: state.get("value") is t, TAPO_DEVICE, "binary", 3)
    else:
        report(False, f"{plug.name}: no indicator light switch in the full view")
    plug.app.close_full_view()


def tapo_protection(plug):
    """Tapo P110M: switched from its widget; the overload protection's limit and auto-off in the full view; an
    overload (Simulation) switches it off and shows."""
    mock_relays(plug)
    plug.app.open_full_view(plug.widget)
    full = plug.widget.full
    auto = full.get_by_role("checkbox", name="Auto-off", exact=True)
    if auto.count():
        before = plug.item(1, "binary", 1).get("value")
        auto.click()
        plug.expect_item("automatic switch-off switched over", lambda state: state.get("value") is (not before), 1, "binary", 1)
    else:
        report(False, f"{plug.name}: no automatic switch-off in the full view")
    report("Overload limit" in full.inner_text(), f"{plug.name}: the overload limit in the full view")
    if plug.state(1, "switch").get("on") is not True:
        plug.tile.get_by_role("checkbox", name=re.compile(" switch$")).first.click()
        plug.expect_state("switched on before the overload", lambda state: state.get("on") is True, "switch", log=False)
    if simulate(plug, "overload"):
        plug.expect_item("Simulation: overload – “Overloaded”, the protection switched it off",
                         lambda state: state.get("value") is True, 1, "binary", 2, log=False)
        report(plug.state(1, "switch").get("on") is False, f"{plug.name}: it is off after the overload")
    plug.app.close_full_view()
    # An automation sets one of its settings (AUT-H1): its LED off, and its overload limit.
    base = plug.app.url.rstrip("/")
    catalog = plug.page.request.get(base + "/api/catalog").json()["controllers"]
    entry = next((device for controller in catalog if controller["target"] == MOCK_TARGET for device in controller["devices"]
                  if device["id"] == plug.device_id), {})
    labels = {feature.get("label") for feature in entry.get("features") or []}
    report({"LED indicator", "Overload limit", "Restart"} <= labels, f"{plug.name}: its settings can be picked in an automation ({len(labels)})")
    saved = plug.page.request.post(base + "/api/automations", data={
        "name": "E2E Tapo setting", "enabled": False, "trigger": {"type": "time", "at": "03:00", "days": [0]},
        "actions": [{"type": "setting", "target": MOCK_TARGET, "device_id": plug.device_id, "channel": TAPO_DEVICE,
                     "capability": "binary", "instance": 3, "property": "value", "value": False},
                    {"type": "setting", "target": MOCK_TARGET, "device_id": plug.device_id, "channel": 1,
                     "capability": "number", "instance": 5, "property": "value", "value": 1500}]})
    report(saved.ok, f"{plug.name}: an automation with a “setting” action can be saved ({saved.status})")
    if saved.ok:
        rule = next(item["id"] for item in plug.page.request.get(base + "/api/automations").json()["automations"]
                    if item["name"] == "E2E Tapo setting")
        ran = plug.page.request.post(base + "/api/automations/run", data={"id": rule}).json()
        report(ran.get("ok") is True, f"{plug.name}: the automation ran ({ran.get('results')})")
        plug.expect_item("from an automation: indicator light OFF", lambda state: state.get("value") is False, TAPO_DEVICE, "binary", 3, log=False)
        plug.expect_item("from an automation: overload limit 1500 W", lambda state: state.get("value") == 1500, 1, "number", 5, log=False)
        plug.page.request.post(base + "/api/automations/delete", data={"id": rule})


def tapo_strip(strip):
    """Tapo P300: its sockets from the widget; then a condition on its second socket made in the automation editor
    (AUT-H2: any channel's state), which notifies when that socket is switched on."""
    mock_relays(strip)
    page, base = strip.page, strip.app.url.rstrip("/")
    switches = strip.tile.get_by_role("checkbox", name=re.compile(" switch$"))
    original = strip.state(2, "switch").get("on")
    if original:  # the condition must become true after it is saved (a true one at saving is not news)
        expect(switches.nth(1)).to_be_enabled(timeout=TIMEOUT_MS)
        switches.nth(1).click()
        strip.expect_state("socket 2 OFF before the trial", lambda state: state.get("on") is False, "switch", channel=2, log=False)
    step(f"{strip.name}: a condition on socket 2 in the automation editor")
    page.goto(base + "/#/automations")
    page.get_by_role("button", name="New automation").click()
    page.get_by_role("menuitem", name=re.compile("^Device value")).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("textbox", name="Name").fill("e2e socket 2")
    step("choosing the device")
    dialog.get_by_role("combobox", name=re.compile("^Device ")).first.click()
    page.get_by_role("option", name=strip.name, exact=True).click()
    step("choosing the value")
    dialog.get_by_role("combobox", name=re.compile("^Value ")).click()
    offered = page.get_by_role("option").all_inner_texts()
    # The first socket is the device's usual "On/Off state" at the top; the others are under the channels.
    sockets = [text for text in offered if text.endswith("· On/off state")]
    second = next((text for text in sockets if text.startswith("Socket 2")), None)
    report(second is not None and "On/off state" in offered and "Channels, readings, states" in offered,
           f"{strip.name}: every socket's on/off state can be picked for the condition ({', '.join(sockets)})")
    if second is None:
        page.keyboard.press("Escape")
        dialog.get_by_role("button", name="Cancel").click()
        return
    page.get_by_role("option", name=second, exact=True).click()
    dialog.get_by_role("combobox", name=re.compile("^State ")).click()
    page.get_by_role("option", name="Turns on", exact=True).click()
    dialog.get_by_role("spinbutton", name="For at least (minutes)").fill("0")
    dialog.get_by_role("textbox", name="Message").fill("e2e socket")
    dialog.get_by_role("button", name="Save").click()
    card = page.get_by_role("region", name="e2e socket 2", exact=True)
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    saved = next((item for item in page.request.get(base + "/api/automations").json()["automations"]
                  if item["name"] == "e2e socket 2"), {})
    trigger = saved.get("trigger") or {}
    report(trigger.get("type") == "reading" and trigger.get("channel") == 2 and trigger.get("value") is True
           and trigger.get("for_minutes") == 0 and f"{second}: On" in card.inner_text(),
           f"{strip.name}: a condition on socket 2 saved, on the card: “{next((line for line in card.inner_text().splitlines() if second in line), '')}”")

    def alert():
        items = strip.app.api_state()["notifications"]["items"]
        return next((n for n in items if n["kind"] == "automation" and n["data"].get("name") == "e2e socket 2"), None)
    time.sleep(3)  # the central's first look notes the socket off
    socket = lambda on: page.request.post(base + "/api/command", data={  # noqa: E731
        "target": MOCK_TARGET, "device_id": strip.device_id, "action": "capability",
        "params": {"channel": 2, "capability": "switch", "instance": 1, "set": {"on": on}}})
    socket(True)
    strip.expect_state("socket 2 ON", lambda state: state.get("on") is True, "switch", channel=2, log=False)
    report(wait_for(lambda: alert() is not None, 10), f"{strip.name}: switching socket 2 on started it (a notification came)")
    if alert():
        page.request.post(base + "/api/notifications/read", data={"ids": [alert()["id"]]})
    if saved.get("id"):
        page.request.post(base + "/api/automations/delete", data={"id": saved["id"]})
    socket(bool(original))
    page.goto(base + "/#/")


def tapo_hub(hub):
    """Tapo H100 hub (TAPO-28..35): its sensors as channels by name; the siren from the full view, its volume;
    at the sensors (Simulation): the door, motion, a leak (the hub sounds), the thermometer, the button's presses."""
    channels = {channel.get("label"): channel for channel in (hub.api() or {}).get("channels") or []}
    report({"contact", "motion", "leak", "climate", "button", "trv"} <= set(channels), f"{hub.name}: the six child devices as channels ({sorted(k for k in channels if k)})")
    hub.app.open_full_view(hub.widget)
    full = hub.widget.full
    text = full.inner_text()
    report(all(name in text for name in ("Front door", "Hallway motion", "Bathroom leak", "Living room climate", "Smart button", "Living room radiator")),
           f"{hub.name}: the sensors' names in the full view")
    siren = full.get_by_role("checkbox", name="Siren", exact=True)
    if siren.count():
        siren.first.click()
        hub.expect_item("siren ON from the full view", lambda state: state.get("value") is True, 1, "binary", 1)
        expect(siren.first).to_be_enabled(timeout=TIMEOUT_MS)
        expect(siren.first).to_be_checked(timeout=TIMEOUT_MS)  # it shows it on (confirmed) before it is switched back
        siren.first.click()
        hub.expect_item("siren OFF", lambda state: state.get("value") is False, 1, "binary", 1)
    else:
        report(False, f"{hub.name}: no Siren switch in the full view")
    volume = full.get_by_role("group", name="Siren volume", exact=True)
    if volume.count():
        volume.get_by_role("button", name="High", exact=True).click()
        hub.expect_item("the siren's volume: loud", lambda state: state.get("value") == "high", 1, "enum", 2)
    else:
        report(False, f"{hub.name}: no volume picker at the siren")
    door = channels.get("contact", {}).get("index")
    if simulate(hub, "door"):
        hub.expect_item("Simulation: the door is opened (T110)", lambda state: state.get("value") is True, door, "sensor:contact", log=False)
    if simulate(hub, "leak"):
        hub.expect_item("Simulation: water under the T300", lambda state: state.get("value") is True, channels["leak"]["index"], "sensor:leak", log=False)
        hub.expect_item("the hub's siren sounds at the leak", lambda state: state.get("value") is True, 1, "binary", 1, log=False)
    if simulate(hub, "warmer"):
        hub.expect_item("Simulation: warmer (T315: 23.4 °C)", lambda state: state.get("value") == 23.4,
                        channels["climate"]["index"], "sensor:temperature", log=False)
    if simulate(hub, "press:double"):
        hub.expect_item("Simulation: the S200B's double press comes as an event",
                        lambda state: state.get("event") == "double_push" and state.get("count", 0) >= 1,
                        channels["button"]["index"], "event", log=False)
    # TAPO-H4: the KE100 radiator valve: off (frost protection) and heating again, warmer, what it does.
    valve = channels.get("trv", {}).get("index")
    full = hub.widget.full
    modes = full.get_by_role("group", name="Mode", exact=True)
    if valve and modes.count():
        modes.get_by_role("button", name="Off", exact=True).click()
        hub.expect_item("KE100 switched off (frost protection only)", lambda state: state.get("mode") == "off", valve, "climate")
        expect(modes.get_by_role("button", name="Off", exact=True)).to_have_attribute("aria-pressed", "true", timeout=TIMEOUT_MS)
        expect(modes.get_by_role("button", name="Heat", exact=True)).to_be_enabled(timeout=TIMEOUT_MS)
        modes.get_by_role("button", name="Heat", exact=True).click()
        hub.expect_item("KE100: heating", lambda state: state.get("mode") == "heat", valve, "climate")
        target = full.get_by_role("slider", name="Target temperature", exact=True)
        expect(target).to_be_enabled(timeout=TIMEOUT_MS)
        target.focus()
        target.press("ArrowRight")  # one step: +0,5 °C
        hub.expect_item("KE100 set warmer (21.5 °C)", lambda state: state.get("target_temperature") == 21.5, valve, "climate")
        if simulate(hub, "calibrate"):
            hub.expect_item("Simulation: the KE100 calibrates", lambda state: state.get("value") == "calibrating", valve, "enum", 1, log=False)
            simulate(hub, "calibrate")
    else:
        report(False, f"{hub.name}: no KE100 thermostat (Mode) in the full view")
    tapo_hub_pairing(hub, channels)
    hub.app.close_full_view()


def tapo_hub_pairing(hub, channels):
    """TAPO-60: the T300's last leak; TAPO-58: a new sensor in pairing mode (Simulation) paired with the hub's
    button, then taken off with its own one (after a yes)."""
    full = hub.widget.full
    leak = channels.get("leak", {}).get("index")
    hub.expect_item("the time of the last leak (TAPO-60)", lambda state: bool(state.get("value")), leak, "text", 1, log=False)
    report(full.get_by_text("Last leak", exact=True).count() > 0, f"{hub.name}: “Last leak” in the full view")
    before = len((hub.api() or {}).get("channels") or [])
    if not simulate(hub, "new_sensor"):
        return
    full = hub.widget.full
    pair = full.get_by_role("button", name="Pair new sensors", exact=True)
    if not pair.count():
        report(False, f"{hub.name}: no “Pair new sensors” button in the full view")
        return
    pair.click()
    report(wait_for(lambda: len((hub.api() or {}).get("channels") or []) == before + 1, 20),
           f"{hub.name}: the T110 in pairing mode added, with a channel of its own (TAPO-58)")
    report(wait_for(lambda: full.get_by_text("Sensor added", exact=True).count() > 0, 10),
           f"{hub.name}: “Sensor added” as the pairing's state")
    if os.environ.get("E2E_SHOTS"):  # the hub's pairing and the new sensor
        hub.page.screenshot(path=os.path.join(os.environ["E2E_SHOTS"], "tapo-hub-pairing.png"), full_page=True)
    remove = full.locator('section[aria-label*="Back door"]').get_by_role("button", name="Remove from the hub", exact=True)
    if not wait_for(lambda: remove.count() > 0, 10):
        report(False, f"{hub.name}: no “Remove from the hub” button at the Back door")
        return
    remove.first.click()
    hub.page.get_by_role("dialog").get_by_role("button", name="Yes", exact=True).click()
    report(wait_for(lambda: len((hub.api() or {}).get("channels") or []) == before, 20),
           f"{hub.name}: the Back door taken off the hub (after a confirmation)")


def tapo_account(plug):
    """Tapo P110: switched, its power shown; then its TP-Link ID's password changes (Simulation): the device says
    so, and the new password given in its settings ("Replace the account") brings it back."""
    tapo_plug(plug)
    if not simulate(plug, "password_changed"):
        return
    plug.app.close_full_view()
    report(wait_for(lambda: (plug.api() or {}).get("problem") == "auth_failed", 15),
           f"{plug.name}: Simulation: the account's password changed – the card tells it ({(plug.api() or {}).get('problem')})")
    page = plug.page
    plug.tile.get_by_role("button", name=f"Actions: {plug.widget.device_name}").click()
    page.get_by_role("menuitem", name="Settings").click()
    plug.app.open_view = plug.widget
    card = page.get_by_test_id("account-card")
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    hint = card.get_by_test_id("simulated-account").locator("strong")
    email, password = hint.nth(0).inner_text().strip(), hint.nth(1).inner_text().strip()
    card.get_by_role("textbox", name="TP-Link ID: e-mail address").fill(email)
    card.get_by_role("textbox", name="TP-Link ID: password").fill(password)
    card.get_by_role("button", name="Replace the account", exact=True).click()
    expect(card.get_by_text("The device took the new account.")).to_be_visible(timeout=TIMEOUT_MS)
    report(wait_for(lambda: (plug.api() or {}).get("online") and not (plug.api() or {}).get("problem"), 15),
           f"{plug.name}: reachable again with the new password (settings → Replace the account)")
    plug.app.close_full_view()


def tapo_camera(cam):
    """Tapo camera (TAPO-50..): without its camera account no picture; the account given in its settings (the
    simulated one's shown there) brings the picture cut from its video; privacy mode (its lens mask) from the tile
    and back; a motion (Simulation) is its event with a kept picture; a detection switched in the full view; a PTZ
    one steps right and goes to a preset from the tile, a preset saved and deleted in the full view."""
    page = cam.page
    cam.tile.get_by_role("button", name=f"Actions: {cam.widget.device_name}").click()
    page.get_by_role("menuitem", name="Settings").click()
    cam.app.open_view = cam.widget
    card = page.get_by_test_id("camera-account-card")
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    hint = card.get_by_test_id("simulated-camera-account").locator("strong")
    username, password = hint.nth(0).inner_text().strip(), hint.nth(1).inner_text().strip()
    card.get_by_role("textbox", name="Camera account: user name").fill(username)
    card.get_by_role("textbox", name="Camera account: password").fill(password)
    card.get_by_role("button", name="Save the camera account", exact=True).click()
    expect(card.get_by_text("The camera took the camera account.")).to_be_visible(timeout=TIMEOUT_MS)
    report(True, f"{cam.name}: camera account given in the settings (tried on the camera's video)")
    cam.app.close_full_view()
    query = urlencode({"target": MOCK_TARGET, "device_id": cam.device_id, "width": 320})
    answer = page.request.get(cam.app.url.rstrip("/") + "/api/camera/snapshot?" + query)
    report(answer.ok and answer.body()[:2].hex() == "ffd8",
           f"{cam.name}: a JPEG cut from its video (PyAV) ({answer.status})")
    camera_picture(cam, cam.tile, "on the tile")
    chip = cam.tile.get_by_test_id("camera-privacy")
    chip.click()
    if cam.expect_state("privacy mode (lens mask) ON from the tile", lambda state: state.get("privacy") is True, "camera"):
        expect(cam.tile.get_by_test_id("camera-picture-privacy")).to_be_visible(timeout=TIMEOUT_MS)
    chip.click()
    cam.expect_state("privacy mode OFF", lambda state: state.get("privacy") is False, "camera")
    if simulate(cam, "cam_motion"):
        cam.app.close_full_view()
        cam.expect_state("Simulation: motion – a “Motion” event", lambda state: state.get("event") == "motion", "event", log=False)
    ptz = cam.tile.get_by_test_id("ptz-right")
    if ptz.count():
        ptz.click()
        cam.tile.get_by_test_id("ptz-preset-2").click()
        report(page.get_by_role("alert").filter(has_text="did not work").count() == 0,
               f"{cam.name}: a step to the right and the “Garden” position from the tile")
        tapo_ptz_step(cam)
    cam.app.open_full_view(cam.widget)
    full = cam.widget.full
    thumbs = full.locator('[data-testid="camera-event-thumb"], [data-testid="camera-event-card"]')
    report(wait_for(lambda: thumbs.count() > 0, 10), f"{cam.name}: the motion's picture in the full view (event pictures)")
    person = full.get_by_role("checkbox", name="Person detection", exact=True)
    if person.count():
        before = cam.item(1, "binary", 1).get("value")
        person.click()
        cam.expect_item("person detection switched over", lambda state: state.get("value") is (not before), 1, "binary", 1)
    else:
        report(False, f"{cam.name}: no “Person detection” in the full view")
    if full.get_by_test_id("ptz-save").count():
        full.get_by_test_id("ptz-save").click()
        page.get_by_test_id("ptz-save-name").fill("E2E position")
        page.get_by_test_id("ptz-save-ok").click()

        def presets():
            found = next((item for channel in (cam.api() or {}).get("channels") or [] for item in channel["capabilities"]
                          if item["type"] == "ptz"), {})
            return (found.get("options") or {}).get("preset_titles") or {}
        saved = wait_for(lambda: "E2E position" in presets().values(), 15)
        report(saved, f"{cam.name}: a new position saved from the full view")
        if saved:
            token = next(key for key, value in presets().items() if value == "E2E position")
            full.get_by_test_id(f"ptz-preset-{token}").locator(".MuiChip-deleteIcon").click()
            page.get_by_role("dialog").get_by_role("button", name="Yes", exact=True).click()
            report(wait_for(lambda: "E2E position" not in presets().values(), 15), f"{cam.name}: the position deleted")
    cam.app.close_full_view()


def tapo_ptz_step(cam):
    """TAPO-59: the pan step set in the full view (45°) is the ptz's step the arrows send."""
    cam.app.open_full_view(cam.widget)
    full = cam.widget.full
    field = full.get_by_role("spinbutton", name="Pan step", exact=True)
    slider = full.get_by_role("slider", name="Pan step", exact=True)
    if field.count():
        field.fill("45")
        field.press("Enter")
    elif slider.count():
        slider.focus()
        for _ in range(15):
            slider.press("ArrowRight")
    else:
        report(False, f"{cam.name}: no “Turning step” in the full view")
        cam.app.close_full_view()
        return

    def steps():
        found = next((item for channel in (cam.api() or {}).get("channels") or [] for item in channel["capabilities"]
                      if item["type"] == "ptz"), {})
        return (found.get("options") or {}).get("steps") or {}
    report(wait_for(lambda: steps().get("pan") == 0.25, 10), f"{cam.name}: turning step 45° – the arrows turn it that much ({steps()})")
    cam.app.close_full_view()


def tapo_light(light):
    """A Tapo or Kasa light (dimmer switch, bulb, light strip), medium widget: off and on; a colour light's colour
    from its swatches, a white one's brightness in the full view; a light strip's effect."""
    mock_dimmer(light)
    if light.name == "E2E Tuya old bulb":  # TUYA-24, a ceiling light by its DP map: do not disturb, its night light
        flip(light, 1, "binary", 1, "ne zavarj")
        report(light.state(2, "switch").get("on") is not None, f"{light.name}: its night light on a channel of its own")
        light.app.close_full_view()
    if light.name == "E2E Tuya bulb":  # TUYA-24: its second light (switch_1, bright_value_1)
        report(light.state(3, "switch").get("on") is not None, f"{light.name}: its second light on a channel of its own")
    item = next((capability for channel in (light.api() or {}).get("channels") or [] if channel["index"] == 1
                 for capability in channel["capabilities"] if capability["type"] == "light"), {})
    modes = (item.get("options") or {}).get("color_modes") or []
    if light.state(capability="light").get("on") is not True:
        light.tile.get_by_role("checkbox", name=re.compile(" switch$")).first.click()
        light.expect_state("switched on", lambda state: state.get("on") is True, "light", log=False)
    if "rgb" in modes:
        mock_rgbw(light)
    else:
        light.app.open_full_view(light.widget)
        brightness = light.widget.full.get_by_role("slider", name=f"{light.widget.device_name} brightness", exact=True)
        slider = brightness.first  # its channel's light (the device's name: one light)
        if brightness.count():
            current = int(slider.get_attribute("aria-valuenow"))
            slider.focus()
            light.page.keyboard.press("PageDown" if current > 20 else "PageUp")
            target = current - 10 if current > 20 else current + 10
            light.expect_state(f"brightness {current}% -> {target}% in the full view", lambda state: state.get("brightness") == target, "light")
        else:
            labels = [slider.get_attribute("aria-label") for slider in light.widget.full.get_by_role("slider").all()]
            report(False, f"{light.name}: no brightness slider in the full view (sliders: {labels})")
        light.app.close_full_view()
    if (item.get("options") or {}).get("effects"):
        light.app.open_full_view(light.widget)
        light.widget.full.get_by_role("button", name="Ocean", exact=True).click()
        light.expect_state("the “Ocean” effect from the full view", lambda state: state.get("effect") == "ocean", "light", seconds=8)
        light.app.close_full_view()


def simulate(device, action):
    """Clicks one button of the simulated device's "Simulation" (its full view); the view stays open after."""
    device.app.open_full_view(device.widget)
    button = device.widget.full.page.get_by_test_id("simulation-panel").locator(f'[data-simulation="{action}"]')
    try:
        expect(button).to_be_visible(timeout=TIMEOUT_MS)
    except AssertionError:
        report(False, f"{device.name}: no “Simulation” button for this: {action}")
        return False
    button.click()
    return True


# The simulated network (--models "Simulated network" in the quick smoke): devices put there from the add-device
# dialog are found and paired through their driver's own pairing.
SIMNET = "Simulated network"
API_PAGE = "API"  # --quick --models API: the API page (Scalar) only
PAIR_MACHINE = "Real controller"  # --quick --models "Real controller": a real machine's pairing (Windows and macOS/Linux)
ASSISTANT = "Assistant and AI"  # --quick --models "Assistant and AI": the assistant, AI access and own-AI wizard
VOICE = "Assistant's voice"  # --quick --models "Assistant's voice": speech in and out (the browser's speech simulated)
SATELLITE = "Voice satellite"  # --quick --models "Voice satellite": the voice satellites (two simulated ones)
AI_CHAT = "AI in the chat"  # --quick --models "AI in the chat": the user's own AI in the assistant's chat (a simulated model)
AI_PHONE = "Own AI on the phone"  # --quick --models "Own AI on the phone": the wizard's phone ways and an app's sign-in


HOME_UPDATE = "Home update"  # --quick --models "Home update": Admin -> Update of an installed home


def check_home_update(app):
    """Admin → Update, as an installed home shows it. The updater needs a real machine (python -m tools.boot_env update),
    so here its answers are given to the page: found, installed after a question, gone back, from a USB stick."""
    page, shots = app.page, os.environ.get("E2E_SHOTS")
    state = {"installed": True, "version": "1.0.0", "signed": True, "daily": True, "available": None, "failed_before": False,
             "looked": None, "download": None, "failure": None, "phase": None, "to": None, "stick": None, "result": None}
    after = {"look": {"looked": "ok", "available": {"version": "1.1.0", "size": 46098357}}, "install": {"phase": "installing", "to": "1.1.0"},
             "stick": {"stick": {"state": "found", "version": "1.2.0"}}, "stick/install": {"phase": "trying", "to": "1.2.0"},
             "seen": {"result": None}, "daily": {"daily": False}}
    asked = []

    def answer(route):
        action = route.request.url.split("/api/admin/update")[1].strip("/")
        if action:
            asked.append(action)
            state.update(after[action])
        route.fulfill(json=state)

    def shot(name):
        if shots:
            page.screenshot(path=os.path.join(shots, "home-update-%s.png" % name))

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    page.route("**/api/admin/update**", answer)
    try:
        page.evaluate("location.hash = '#/admin'")
        page.get_by_role("tab", name="Update", exact=True).click()
        expect(page.get_by_text("This machine runs Perecix Home 1.0.0.")).to_be_visible(timeout=TIMEOUT_MS)
        button("Look for a new version").click()
        expect(page.get_by_text("There is a new version: 1.1.0")).to_be_visible(timeout=TIMEOUT_MS)
        shot("found")
        button("Update").click()
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_text("Start the update?")).to_be_visible(timeout=TIMEOUT_MS)
        report("install" not in asked, "home update: it asks before it starts")
        dialog.get_by_role("button", name="Update", exact=True).click()
        expect(page.get_by_text("Preparing the new version.")).to_be_visible(timeout=TIMEOUT_MS)
        expect(dialog).to_have_count(0, timeout=TIMEOUT_MS)
        report(button("Update").is_disabled() and asked == ["look", "install"], "home update: found, started, no second one meanwhile")
        shot("installing")
        state.update(phase=None, available=None, result={"state": "went_back", "version": "1.1.0", "previous": "1.0.0", "code": "crashed"})
        expect(page.get_by_text("Version 1.1.0 did not work on this machine")).to_be_visible(timeout=TIMEOUT_MS)
        shot("went-back")
        button("OK").click()
        expect(page.get_by_text("Version 1.1.0 did not work on this machine")).to_have_count(0, timeout=TIMEOUT_MS)
        report(True, "home update: a version that did not work is told, until it is read")
        button("Look on the USB stick").click()
        expect(page.get_by_text("Version 1.2.0 is on the stick.")).to_be_visible(timeout=TIMEOUT_MS)
        shot("stick")
        button("Install from the stick").click()
        page.get_by_role("dialog").get_by_role("button", name="Update", exact=True).click()
        expect(page.get_by_text("The new version has started.")).to_be_visible(timeout=TIMEOUT_MS)
        state.update(phase=None, stick=None, version="1.2.0", result={"state": "updated", "version": "1.2.0", "previous": "1.0.0"})
        expect(page.get_by_text("Updated to 1.2.0.")).to_be_visible(timeout=TIMEOUT_MS)
        page.get_by_role("switch").or_(page.get_by_role("checkbox")).first.click()
        report(wait_for(lambda: asked[-1:] == ["daily"]) and "stick/install" in asked, "home update: installed from a USB stick, the daily look turned off")
    except AssertionError as error:
        report(False, f"home update: {why(error)}")
    finally:
        page.unroute("**/api/admin/update**")
        page.evaluate("location.hash = '#/'")


def check_satellites(app):
    """Admin → Voice satellites: two simulated satellites; a sentence beside one switches its own room's lamp and only
    that one answers; muting, a broken connection, removal."""
    page, base = app.page, app.url.rstrip("/")
    rooms = {"E2E kitchen": "E2E Konyha", "E2E hall one": "E2E Hall"}
    lamps = [(edge["id"], device["id"], device.get("tags") or []) for edge in app.api_state()["edges"]
             for device in edge["devices"] if device["name"] == "Lamp"][:2]

    def label(target, device_id, tags):
        page.request.post(base + "/api/devices/labels", data={
            "target": target, "device_id": device_id, "channels": [{"channel": 1, "name": None, "tags": tags}]})

    def lamp_on(index):
        return next(device["on"] for edge in app.api_state()["edges"] if edge["id"] == lamps[index][0]
                    for device in edge["devices"] if device["id"] == lamps[index][1])

    def card(name):
        return page.get_by_test_id("satellite-card").filter(has_text=name)

    before = [lamp_on(0), lamp_on(1)]
    started = time.time()
    for (target, device_id, _), room in zip(lamps, rooms.values()):
        label(target, device_id, [room])
    page.evaluate("location.hash = '#/admin/voice-satellites'")
    for name, room in rooms.items():
        page.get_by_role("button", name="Simulated satellite", exact=True).click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_label("Name").fill(name)
        dialog.get_by_label("Room").fill(room)
        dialog.get_by_role("button", name="Save", exact=True).click()
        expect(card(name).get_by_test_id("satellite-state")).to_have_text("Listening", timeout=TIMEOUT_MS)
    report(True, "voice satellite: two simulated satellites added, they listen")
    word = "le" if before[0] else "fel"
    card("E2E kitchen").get_by_label("What do you say beside it?").fill(f"Hé, Perec, kapcsold {word} a lámpát")
    card("E2E kitchen").get_by_role("button", name="Say it", exact=True).click()
    report(wait_for(lambda: lamp_on(0) != before[0], 15), "voice satellite: a command without a room switched its own room's lamp")

    def turns():
        found = page.request.get(base + f"/api/voice/turns?since={started}").json()["turns"]
        return [turn for turn in found if not turn.get("pending")]
    wait_for(turns, 10)
    time.sleep(1)  # the other one would have answered by now
    report([turn["satellite"]["name"] for turn in turns()] == ["E2E kitchen"] and lamp_on(1) == before[1],
           "voice satellite: both heard the sentence, only the nearer one answered")
    card("E2E hall one").get_by_role("button", name="Break the connection", exact=True).click()
    report(wait_for(lambda: card("E2E hall one").get_by_test_id("satellite-state").inner_text() == "Not reachable", 8)
           and wait_for(lambda: card("E2E hall one").get_by_test_id("satellite-state").inner_text() == "Listening", 15),
           "voice satellite: the broken link came back by itself")
    page.get_by_test_id("satellite-indicator").click()
    page.get_by_test_id("satellites-mute-all").click()
    page.keyboard.press("Escape")
    expect(card("E2E kitchen").get_by_test_id("satellite-state")).to_have_text("Muted", timeout=TIMEOUT_MS)
    expect(card("E2E kitchen").get_by_role("button", name="Say it", exact=True)).to_be_disabled(timeout=TIMEOUT_MS)
    page.get_by_role("button", name="Turn all back on", exact=True).click()
    expect(card("E2E kitchen").get_by_test_id("satellite-state")).to_have_text("Listening", timeout=TIMEOUT_MS)
    report(True, "voice satellite: all muted in the header, then on again")
    for name in rooms:
        card(name).get_by_role("button", name="Remove", exact=True).click()
        page.get_by_role("dialog").get_by_role("button", name="Remove", exact=True).click()
        expect(card(name)).to_have_count(0, timeout=TIMEOUT_MS)
    report(not app.api_state()["satellites"]["items"], "voice satellite: both deleted")
    for index, (target, device_id, tags) in enumerate(lamps):
        if lamp_on(index) != before[index]:
            page.request.post(base + "/api/command", data={"target": target, "device_id": device_id, "on": before[index]})
        label(target, device_id, tags)
    page.evaluate("location.hash = '#/'")


def check_pair_machine(app):
    """Add a controller → a real machine: the pairing code, the macOS/Linux and the Windows command, and the Windows
    installer the central hands out for that code (no machine is installed: the controller is removed after)."""
    page, base = app.page, app.url.rstrip("/")
    page.get_by_role("button", name="New controller", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("radio", name=re.compile("^A real machine")).check()
    dialog.get_by_role("textbox", name="Name", exact=True).fill("E2E PC")
    dialog.get_by_role("button", name="Next", exact=True).click()
    command = dialog.locator("[data-copy] code")
    expect(command).to_contain_text("install.sh | sh -s", timeout=TIMEOUT_MS)
    report(True, f"real machine: pairing code and macOS/Linux command ({command.inner_text()[:40]}…)")
    dialog.get_by_test_id("system-windows").click()
    expect(command).to_contain_text("/install.ps1?code=", timeout=TIMEOUT_MS)
    windows = command.inner_text()
    report(windows.startswith('irm "') and windows.endswith('" | iex'), f"real machine: Windows (PowerShell) command: {windows}")
    url = windows.split('"')[1]
    script = page.request.get(base + "/install.ps1?" + url.split("?", 1)[1])
    report(script.ok and "Register-ScheduledTask" in script.text() and url.rsplit("=", 1)[1] in script.text(),
           f"real machine: the central hands out the Windows installer with the code ({script.status})")
    report(page.request.get(base + "/install.ps1?code=WRONG'CODE").status == 400, "real machine: no installer for a wrong code")
    dialog.get_by_role("button", name="Close", exact=True).click()
    added = [edge["id"] for edge in app.api_state()["edges"] if edge.get("name") == "E2E PC"]
    for controller_id in added:
        page.request.post(base + "/api/controllers/delete", data={"id": controller_id})
    report(not [edge for edge in app.api_state()["edges"] if edge.get("name") == "E2E PC"], "real machine: the trial controller deleted")


def camera_picture(cam, scope, where):
    """The camera's picture is on the screen: an image from its controller, loaded; or its live video playing (a
    large tile plays it)."""
    scope.get_by_test_id("camera-view").first.scroll_into_view_if_needed()  # pictures load only on the screen
    image = scope.get_by_test_id("camera-picture-image").first
    video = scope.get_by_test_id("camera-video").first
    loaded = wait_for(lambda: image.count() > 0 and image.evaluate("img => img.complete && img.naturalWidth > 0")
                      or video.count() > 0 and video.get_attribute("data-playing") == "true", 30)  # the full run: many cameras at once
    report(loaded, f"{cam.name}: the camera's picture {where} (from the controller)")
    return image if loaded else None


# Chrome's default fake microphone opens the machine's real audio input too: on a Mac where the program running the
# tests has no answer yet about the microphone, that never comes back, and no sound or video plays in the browser from
# then on. Its second fake microphone is only made up, so a page asking for any microphone gets that one.
FAKE_MICROPHONE = """(() => {
  const media = navigator.mediaDevices;
  if (!media) return;
  const ask = media.getUserMedia.bind(media);
  media.getUserMedia = async wanted => {
    if (wanted?.audio !== true) return ask(wanted);
    const made = (await media.enumerateDevices()).find(device => device.label === 'Fake Audio Input 1');
    return ask(made ? { ...wanted, audio: { deviceId: { exact: made.deviceId } } } : wanted);
  };
})()"""


QUICK = False  # the quick smoke: long waits (a recording's end) only in the full run


def png_width(data):
    return int.from_bytes(data[16:20], "big") if data[:8] == b"\x89PNG\r\n\x1a\n" else None


def camera_diagnostics(cam):
    base = cam.app.url.rstrip("/")
    report_data = cam.page.request.get(base + "/api/devices/diagnostics?" + urlencode({"target": MOCK_TARGET, "device_id": cam.device_id}))
    return (report_data.json() if report_data.ok else {}).get("camera_stream") or {}


def camera_notification(cam):
    """ONVIF-24: an automation's notification with the camera's picture (taken when it runs), shown in the bell."""
    page, base = cam.page, cam.app.url.rstrip("/")
    saved = page.request.post(base + "/api/automations", data={
        "name": "e2e camera picture", "trigger": {"type": "time", "at": "03:33"},
        "actions": [{"type": "notify", "recipients": "self", "message": "Motion at the gate",
                     "camera": {"target": MOCK_TARGET, "device_id": cam.device_id}}]})
    automation_id = (saved.json() if saved.ok else {}).get("id")
    if not automation_id:
        report(False, f"{cam.name}: saving a notification with a camera picture ({saved.status} {saved.text()[:200]})")
        return
    page.request.post(base + "/api/automations/run", data={"id": automation_id})

    def alert():
        items = cam.app.api_state()["notifications"]["items"]
        return next((n for n in items if n["kind"] == "automation" and n["data"].get("name") == "e2e camera picture"), None)
    report(wait_for(lambda: alert() is not None and alert()["data"].get("camera_picture"), 15),
           f"{cam.name}: the camera's picture at the run in the automation's notification")
    page.get_by_role("button", name=re.compile(r"^Notifications")).first.click()
    picture = page.get_by_test_id("notification-picture").first
    report(wait_for(lambda: picture.count() > 0 and picture.evaluate("i => i.complete && i.naturalWidth > 0"), 10),
           f"{cam.name}: the picture shows among the notifications (at the bell)")
    page.keyboard.press("Escape")
    if alert():
        page.request.post(base + "/api/notifications/read", data={"ids": [alert()["id"]]})
    page.request.post(base + "/api/automations/delete", data={"id": automation_id})


def onvif_camera(cam):
    """ONVIF camera (ONVIF-04..08, 16, 18, 19, 22, ONVIF-S1): its picture on the tile, a smaller one for a small
    request; privacy mode from the tile hides it and back; in the full view its live video plays, a recording is
    made (with the seconds before) and played back, its rotation set and back, and a visitor (Simulation) is a
    person event with its kept picture."""
    camera_picture(cam, cam.tile, "on the tile")
    base = cam.app.url.rstrip("/")
    query = {"target": MOCK_TARGET, "device_id": cam.device_id}
    big = cam.page.request.get(base + "/api/camera/snapshot?" + urlencode(query)).body()
    small = cam.page.request.get(base + "/api/camera/snapshot?" + urlencode(dict(query, width=200))).body()
    report((png_width(small) or 0) < (png_width(big) or 0), f"{cam.name}: a smaller picture for the small request ({png_width(small)} < {png_width(big)} px)")
    camera_notification(cam)
    chip = cam.tile.get_by_test_id("camera-privacy")
    chip.click()
    if cam.expect_state("privacy mode ON from the tile", lambda state: state.get("privacy") is True, "camera"):
        expect(cam.tile.get_by_test_id("camera-picture-privacy")).to_be_visible(timeout=TIMEOUT_MS)
        report(True, f"{cam.name}: no picture in privacy mode, a crossed-out eye")
    chip.click()
    cam.expect_state("privacy mode OFF", lambda state: state.get("privacy") is False, "camera")
    cam.app.open_full_view(cam.widget)
    full = cam.widget.full
    video = full.get_by_test_id("camera-video")
    playing = wait_for(lambda: video.count() > 0 and video.get_attribute("data-playing") == "true"
                       and full.get_by_test_id("camera-video-element").evaluate("v => v.videoWidth > 0 && v.currentTime > 0"), 20)
    report(playing, f"{cam.name}: live video in the full view (H.264 with MSE, through the controller's gateway)")
    if os.environ.get("E2E_SHOTS"):  # a picture of it for a person (the folder given)
        cam.page.screenshot(path=os.path.join(os.environ["E2E_SHOTS"], "camera-live.png"))
    full.get_by_test_id("camera-record").click()
    cam.expect_state("a recording starts from the full view", lambda state: state.get("state") == "recording", "camera")
    rotation = full.get_by_role("group", name="Picture rotation", exact=True)
    if rotation.count():
        rotation.get_by_role("button", name="180°", exact=True).click()
        cam.expect_state("picture rotated to 180°", lambda state: state.get("rotation") == "180", "camera")
        # The view shows the confirmed value (and is not waiting on it) before the next click.
        expect(rotation.get_by_role("button", name="180°", exact=True)).to_have_attribute("aria-pressed", "true", timeout=TIMEOUT_MS)
        expect(rotation.get_by_role("button", name="0°", exact=True)).to_be_enabled(timeout=TIMEOUT_MS)
        rotation.get_by_role("button", name="0°", exact=True).click()
        cam.expect_state("picture rotated back to 0°", lambda state: state.get("rotation") == "0", "camera")
    else:
        report(False, f"{cam.name}: no “Rotate the picture” in the full view")
    mode = full.get_by_role("group", name="Recording on the controller", exact=True)
    has_mode = mode.count() > 0
    if has_mode:
        mode.get_by_role("button", name="At events", exact=True).click()
        cam.expect_state("recording at an event (CAM-H5)", lambda state: state.get("recording") == "events", "camera")
    else:
        report(False, f"{cam.name}: no “Recording on the controller” in the full view")
    if simulate(cam, "visitor"):
        cam.expect_state("Simulation: a visitor – a “Person” event", lambda state: state.get("event") == "person", "event", log=False)
        thumbs = full.locator('[data-testid="camera-event-thumb"], [data-testid="camera-event-card"]')
        report(wait_for(lambda: thumbs.count() > 0, 10), f"{cam.name}: the event's picture in the full view (event pictures)")
    report(full.get_by_test_id("camera-no-events").count() == 0, f"{cam.name}: it reports events: no “reports no events” note")
    # The recordings: one player (the picture itself switches to the recording), the timeline under it, the events.
    bar = full.get_by_test_id("playback-bar")
    timeline = full.get_by_test_id("playback-timeline")
    report(wait_for(lambda: timeline.count() > 0 and full.get_by_test_id("playback-event").count() > 0, 10),
           f"{cam.name}: a timeline with the events under the picture")
    # CAM-H5: the camera's own SD card (ONVIF Profile G) on the timeline; played back from it in the picture.
    full.get_by_test_id("playback-zoom-86400").click()
    storage = full.get_by_test_id("playback-storage")
    if wait_for(lambda: storage.count() > 0, 10):
        band, line = storage.bounding_box(), timeline.bounding_box()
        timeline.click(position={"x": band["x"] - line["x"] + band["width"] / 3, "y": line["height"] - 4})
        replay = full.get_by_test_id("camera-video")
        report(wait_for(lambda: bar.get_attribute("data-mode") == "play" and replay.count() > 0
                        and replay.first.get_attribute("data-playing") == "true", 15),
               f"{cam.name}: the camera's own recording (SD card) played back on the picture")
        full.get_by_test_id("playback-live").click()
        expect(bar).to_have_attribute("data-mode", "live", timeout=TIMEOUT_MS)
    else:
        report(False, f"{cam.name}: the camera's own storage does not show on the timeline")
    cards = full.get_by_test_id("camera-event-card")
    manuals = full.locator('[data-testid="camera-event-card"][data-kind="manual"]')
    if QUICK:
        step(f"{cam.name}: only the full run waits for the recordings' end (15 s)")
    elif wait_for(lambda: manuals.count() > 0, 30):
        manual = manuals.first
        report(True, f"{cam.name}: the recording is made, among the events ({manual.inner_text().strip()})")
        event_cards = full.locator('[data-testid="camera-event-card"][data-kind="event"]')
        if wait_for(lambda: event_cards.count() > 0, 30):
            report("Person" in event_cards.first.inner_text() and full.locator('[data-testid="playback-segment"][data-kind="event"]').count() > 0,
                   f"{cam.name}: an event clip in the list and on the timeline ({event_cards.first.inner_text().strip()})")
            event_cards.first.get_by_test_id("camera-event-card-keep").click()
            kept = full.locator('[data-testid="camera-event-card"][data-kind="event"] [data-testid="camera-event-card-keep"][aria-pressed="true"]')
            report(wait_for(lambda: kept.count() > 0, 10), f"{cam.name}: the event clip kept (the limits do not delete it)")
            full.get_by_test_id("events-filter-kept").click()
            report(wait_for(lambda: cards.count() == 1, 5), f"{cam.name}: the “Kept” filter shows only that")
            full.get_by_test_id("events-filter-all").click()
            # CAM-H5: the clip is copied to another controller (by default the central's own) and marked so.
            mirrored = full.locator('[data-testid="camera-event-card"][data-kind="event"] [data-testid="camera-recording-mirrored"]')
            report(full.get_by_test_id("camera-mirror").count() > 0 and wait_for(lambda: mirrored.count() > 0, 25),
                   f"{cam.name}: the event clip's copy on another controller (mirroring)")
            if os.environ.get("E2E_SHOTS"):  # the events: small pictures, kept, copies
                full.get_by_test_id("camera-events").scroll_into_view_if_needed()
                full.get_by_test_id("camera-events").screenshot(path=os.path.join(os.environ["E2E_SHOTS"], "camera-events.png"))
        else:
            report(False, f"{cam.name}: no event clip was made")
        manual.locator("button").first.click()
        played = full.get_by_test_id("playback-video-element")
        report(wait_for(lambda: bar.get_attribute("data-mode") == "play" and played.count() > 0
                        and played.first.evaluate("v => v.readyState >= 2 && v.videoWidth > 0 && v.currentTime > 0"), 15),
               f"{cam.name}: the recording played back on the picture (MP4 in parts, with the seconds before)")
        full.get_by_test_id("playback-live").click()
    else:
        report(False, f"{cam.name}: the recording did not show among the events")
    expect(full.get_by_test_id("playback-video")).to_have_count(0, timeout=TIMEOUT_MS)  # live again
    if has_mode:
        expect(mode.get_by_role("button", name="Off", exact=True)).to_be_enabled(timeout=TIMEOUT_MS)
        mode.get_by_role("button", name="Off", exact=True).click()
        cam.expect_state("recording OFF", lambda state: state.get("recording") == "off", "camera")
    # CAM-H4: the camera set to send H.265 only: its video plays where the browser decodes H.265; elsewhere (as in
    # Playwright's own Chromium) the picture each second, with a note saying why.
    if simulate(cam, "h265"):
        cam.app.close_full_view()
        cam.app.open_full_view(cam.widget)
        full = cam.widget.full
        decodes = cam.page.evaluate("() => MediaSource.isTypeSupported('video/mp4; codecs=\"hvc1.1.6.L93.90\"')")
        if decodes:
            video = full.get_by_test_id("camera-video")
            played = wait_for(lambda: video.count() > 0 and video.get_attribute("data-playing") == "true", 25)
            report(played, f"{cam.name}: it sends H.265 only – the live video goes in H.265 (the browser can play it)")
            # A browser without H.265 (most Firefoxes, Chrome on some machines), played here by hiding it.
            cam.app.close_full_view()
            cam.page.evaluate("""() => { const own = MediaSource.isTypeSupported.bind(MediaSource);
                window.__isTypeSupported = own; MediaSource.isTypeSupported = type => !type.includes('hvc1') && own(type); }""")
            cam.app.open_full_view(cam.widget)
            full = cam.widget.full
        report(wait_for(lambda: full.get_by_test_id("camera-codec-note").count() > 0
                        and full.get_by_test_id("camera-picture-image").count() > 0, 25),
               f"{cam.name}: it sends H.265 only – a browser that cannot play it: a picture each second and an explanation")
        cam.page.evaluate("() => { if (window.__isTypeSupported) MediaSource.isTypeSupported = window.__isTypeSupported; }")
        simulate(cam, "h265")  # back to H.264
    onvif_status(cam)
    cam.app.close_full_view()


def onvif_status(cam):
    """ONVIF-28: the camera's own state among its diagnostics (relay output, own recording, processor load, the
    last restart / reset / clock synchronisation / backup), shown in the full view; the relay switched and the
    processor loaded (Simulation) are seen at once."""
    def told():
        return {item["options"].get("label"): item["state"].get("value") for channel in (cam.api() or {}).get("channels") or []
                for item in channel["capabilities"] if item.get("category") == "diagnostic"}
    report(wait_for(lambda: told().get("Processor load") == 18 and told().get("Relay output") is False
                    and told().get("Recording job running") is True and told().get("Last restart"), 10),
           f"{cam.name}: the camera's state in the diagnostics ({told()})")
    cam.app.open_full_view(cam.widget)
    full = cam.widget.full
    for label in ("Processor load", "Relay output", "Last restart", "Last clock synchronisation"):
        shown = full.get_by_text(label, exact=True)
        report(wait_for(lambda shown=shown: shown.count() > 0, 10), f"{cam.name}: “{label}” in the full view")
    if os.environ.get("E2E_SHOTS"):  # the camera's own state among its diagnostics
        cam.page.screenshot(path=os.path.join(os.environ["E2E_SHOTS"], "onvif-status.png"), full_page=True)
    if simulate(cam, "relay") and simulate(cam, "busy"):
        report(wait_for(lambda: told().get("Relay output") is True and told().get("Processor load") == 87, 10),
               f"{cam.name}: Simulation: the relay output ON, the processor at 87%")
        simulate(cam, "relay")
        simulate(cam, "busy")


def onvif_ptz(cam):
    """ONVIF PTZ camera (ONVIF-10..14, 17, 20): its picture; a step right from the large tile moves it; a preset
    chip takes it there; in the full view a preset is saved from the view now, then deleted; autofocus and
    preloading switched; its live video sent to a (simulated) Cast speaker, whose HLS answers."""
    base = cam.app.url.rstrip("/")
    speaker = cam.page.request.post(base + "/api/devices/simulate", data={"target": MOCK_TARGET, "driver": "cast",
                                                                       "model": "Google Cast speaker", "name": "E2E camera Cast"})
    speaker_id = speaker.json()["device"]["id"] if speaker.status == 201 else None
    wait_for(lambda: speaker_id and any(d["id"] == speaker_id and d.get("online") for d in next(
        e for e in cam.app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"]), 10)
    camera_picture(cam, cam.tile, "on the tile")
    before = cam.state(capability="ptz").get("pan") or 0
    cam.tile.get_by_test_id("ptz-right").click()
    cam.expect_state("turning right from the tile", lambda state: (state.get("pan") or 0) > before, "ptz")
    cam.tile.get_by_test_id("ptz-preset-2").click()
    cam.expect_state("the “Garden” preset from the tile", lambda state: state.get("preset") == "2" and state.get("pan") == 0.7, "ptz")
    cam.app.open_full_view(cam.widget)
    full = cam.widget.full
    full.get_by_test_id("ptz-save").click()
    cam.page.get_by_test_id("ptz-save-name").fill("E2E preset")
    cam.page.get_by_test_id("ptz-save-ok").click()

    def presets():
        found = next((item for channel in (cam.api() or {}).get("channels") or [] for item in channel["capabilities"]
                      if item["type"] == "ptz"), {})
        return (found.get("options") or {}).get("preset_titles") or {}
    saved = wait_for(lambda: "E2E preset" in presets().values(), 15)
    report(saved, f"{cam.name}: a new preset saved from the full view ({presets()})")
    if saved:
        token = next(key for key, value in presets().items() if value == "E2E preset")
        full.get_by_test_id(f"ptz-preset-{token}").locator(".MuiChip-deleteIcon").click()
        cam.page.get_by_role("dialog").get_by_role("button", name="Yes", exact=True).click()
        report(wait_for(lambda: "E2E preset" not in presets().values(), 15), f"{cam.name}: the preset deleted")
    full.get_by_test_id("ptz-home").click()
    cam.expect_state("back to the middle", lambda state: state.get("pan") == 0 and state.get("tilt") == 0, "ptz")
    focus = full.get_by_role("checkbox", name="Autofocus", exact=True)
    if focus.count():
        before = cam.item(1, "binary", 2).get("value")
        focus.click()
        cam.expect_item("autofocus switched over", lambda state: state.get("value") is (not before), 1, "binary", 2)
    else:
        report(False, f"{cam.name}: no “Autofocus” in the full view")
    preload = full.get_by_role("checkbox", name="Preload (the live video starts at once)", exact=True)
    preload.click()
    if cam.expect_state("preloading ON", lambda state: state.get("preload") is True, "camera"):
        report(wait_for(lambda: camera_diagnostics(cam).get("preloaded") is True, 15), f"{cam.name}: the controller keeps the stream open")
    # The view shows the confirmed value (and waits on nothing) before the next click.
    expect(preload).to_be_checked(timeout=TIMEOUT_MS)
    expect(preload).to_be_enabled(timeout=TIMEOUT_MS)
    preload.click()
    cam.expect_state("preloading OFF", lambda state: state.get("preload") is False, "camera")
    if speaker_id:
        cam.page.reload()
        cam.app.open_full_view(cam.widget)
        full = cam.widget.full
        full.get_by_test_id("camera-cast").click()
        cam.page.get_by_test_id("camera-cast-player").filter(has_text="E2E camera Cast").click()
        expect(full.get_by_test_id("camera-cast-done")).to_be_visible(timeout=TIMEOUT_MS)

        def playing():
            device = next((d for d in next(e for e in cam.app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"]
                           if d["id"] == speaker_id), {})
            media = next((item["state"] for channel in device.get("channels") or [] for item in channel["capabilities"]
                          if item["type"] == "media"), {})
            return media.get("title") == cam.name and media.get("playback") == "playing"
        report(wait_for(playing, 15), f"{cam.name}: live picture on the Cast speaker (play_media with the camera's HLS)")
        answer = cam.page.request.post(base + "/api/camera/cast", data={"target": MOCK_TARGET, "device_id": cam.device_id,
                                                                         "player_target": MOCK_TARGET, "player_device_id": speaker_id, "player_channel": 1})
        url = (answer.json() if answer.ok else {}).get("url") or ""
        playlist = cam.page.request.get(base + url[url.index("/api/"):]) if "/api/" in url else None
        report(bool(playlist) and playlist.ok and playlist.text().startswith("#EXTM3U"),
               f"{cam.name}: the HLS address given to the player answers without signing in (#EXTM3U)")
        cam.page.request.post(base + "/api/devices/delete", data={"target": MOCK_TARGET, "device_id": speaker_id})
    cam.app.close_full_view()


def onvif_doorbell(cam):
    """ONVIF video doorbell (ONVIF-09, 21): its picture; the doorbell pressed (Simulation) is its "Doorbell" event;
    talking back (hold "Talk", a fake microphone) reaches its speaker over the backchannel."""
    camera_picture(cam, cam.tile, "on the tile")
    cam.app.open_full_view(cam.widget)
    talk = cam.widget.full.get_by_test_id("camera-talk")
    talk.hover()
    cam.page.mouse.down()
    cam.page.wait_for_timeout(1500)
    cam.page.mouse.up()
    report(wait_for(lambda: camera_diagnostics(cam).get("talk_sent", 0) > 0, 10),
           f"{cam.name}: talking through the camera's speaker (sound on the backchannel: {camera_diagnostics(cam).get('talk_sent')} bytes)")
    cam.app.close_full_view()
    if simulate(cam, "doorbell"):
        cam.expect_state("Simulation: the doorbell – a “Doorbell” event", lambda state: state.get("event") == "doorbell", "event", log=False)
        report(wait_for(lambda: cam.widget.full.get_by_text("Doorbell", exact=False).count() > 0, 10),
               f"{cam.name}: the full view shows it in words (“Doorbell”)")
    cam.app.close_full_view()


def xiaomi_camera(cam):
    """Xiaomi camera (XMC-03..09, 19, 23, 30): its picture from its video (MISS/CS2, H.265) on the tile and as a JPEG;
    a step right from a C200's tile; night vision set in the full view; a CW100's second lens a camera of its own
    (its picture, its own JPEG) and its white light switched; sound sent to its speaker."""
    page, base = cam.page, cam.app.url.rstrip("/")
    camera_picture(cam, cam.tile, "on the tile")
    if "CW100" in cam.name:  # the whole camera's tile: every lens, side by side
        lenses = cam.tile.get_by_test_id("camera-tile-lenses")
        report(lenses.count() == 1 and lenses.get_by_test_id("camera-view").count() == 2,
               f"{cam.name}: its tile (the whole camera) shows both lenses' pictures")
    answer = page.request.get(base + "/api/camera/snapshot?" + urlencode({"target": MOCK_TARGET, "device_id": cam.device_id, "width": 320}))
    report(answer.ok and answer.body()[:2].hex() == "ffd8", f"{cam.name}: a JPEG from its video ({answer.status})")
    ptz = cam.tile.get_by_test_id("ptz-right")
    turns = ptz.count() > 0
    if turns:
        ptz.click()
        page.wait_for_timeout(1500)
        report(page.get_by_role("alert").filter(has_text="did not work").count() == 0, f"{cam.name}: a step to the right from the tile")
    piece = {"target": MOCK_TARGET, "device_id": cam.device_id, "session": "e2e-xiaomi"}
    talk = page.request.post(base + "/api/camera/talk", data={**piece, "data": base64.b64encode(b"\xff" * 1600).decode()})
    page.request.post(base + "/api/camera/talk", data={**piece, "end": True})
    report(talk.ok and talk.json().get("sent", 0) > 0, f"{cam.name}: sound to its speaker ({talk.status}, {talk.text()[:60]})")
    # A Screen with the camera's live tile (the admin's limit read and kept), played in the kiosk view.
    limit = page.request.get(base + "/api/admin/screens")
    report(limit.ok and limit.json().get("live_limit", 0) >= 1, f"{cam.name}: the limit of live videos can be read ({limit.status})")
    made = None if QUICK else page.request.post(base + "/api/screens", data={"name": "E2E camera", "type": "tablet_landscape",
                                                                           "background": "builtin:aurora"})
    if made is not None and made.ok:  # the full run only (the quick one stays under 30 s)
        screen_id = made.json()["id"]
        try:
            saved = page.request.post(base + "/api/screens/tiles", data={"id": screen_id, "tiles": [
                {"target": MOCK_TARGET, "device_id": cam.device_id, "col": 0, "row": 0, "size": "large", "live": True}]})
            report(saved.ok, f"{cam.name}: a live tile on the screen ({saved.status})")
            page.goto(base + "/#/screen/" + screen_id)
            tile_video = page.locator('[data-live="true"] [data-testid="camera-video"]').first
            report(wait_for(lambda: tile_video.count() > 0 and tile_video.get_attribute("data-playing") == "true", 25),
                   f"{cam.name}: live video plays on the screen's tile")
        finally:
            page.request.post(base + "/api/screens/delete", data={"id": screen_id})
            page.goto(base + "/")
    cam.app.open_full_view(cam.widget)
    full = cam.widget.full
    video = full.get_by_test_id("camera-video").first
    playing = wait_for(lambda: video.count() > 0 and video.get_attribute("data-playing") == "true", 20)
    if turns and not QUICK:  # the arrows on the full view's picture, each way it turns (the full run only)
        arrows = full.get_by_test_id("camera-view").first.get_by_test_id("ptz-view")
        report(arrows.count() == 1 and arrows.get_attribute("data-pan") == "true" and arrows.get_attribute("data-tilt") == "true"
               and arrows.get_by_test_id("ptz-left").is_visible(), f"{cam.name}: the turning arrows on the picture")
        arrows.get_by_test_id("ptz-up").click()
        page.wait_for_timeout(1000)
        report(page.get_by_role("alert").filter(has_text="did not work").count() == 0, f"{cam.name}: a step up from the picture")
        # Full screen: the picture's whole block (its arrows too), its buttons on its bottom left corner.
        stage = full.get_by_test_id("camera-stage").first
        full.get_by_test_id("camera-fullscreen").first.click()
        report(wait_for(lambda: stage.get_attribute("data-fullscreen") == "true", 5)
               and stage.get_by_test_id("camera-buttons").count() == 1 and stage.get_by_test_id("ptz-left").count() == 1,
               f"{cam.name}: the picture in full screen with its arrows, the buttons on it")
        turned = []
        page.on("request", lambda request: turned.append(1) if request.method == "POST" and "/move" in request.url
                or request.method == "POST" and request.post_data and '"move"' in request.post_data else None)
        page.keyboard.press("ArrowLeft")
        report(wait_for(lambda: len(turned) > 0, 5), f"{cam.name}: the keyboard's arrow turns it in full screen")
        stage.get_by_test_id("camera-fullscreen").click()
        report(wait_for(lambda: stage.get_attribute("data-fullscreen") == "false", 5), f"{cam.name}: leaving full screen")
    opened = []
    # The first lens's video again (the second one opens when the page scrolls to the settings below it: no flicker).
    count = lambda request: opened.append(1) if "/api/camera/live?" in request.url and "%7E" not in request.url else None  # noqa: E731
    page.on("request", count)
    if cam.item(1, "enum", 1):
        before = cam.item(1, "enum", 1).get("value")
        wanted = "off" if before != "off" else "black_white" if "CW100" in cam.name else "auto"
        labels = {"off": "Off", "auto": "Automatic", "black_white": "Black and white"}
        full.get_by_role("group", name="Night vision", exact=True).get_by_role("button", name=labels[wanted], exact=True).click()
        cam.expect_item(f"night vision: {wanted}", lambda state: state.get("value") == wanted, 1, "enum", 1)
    if QUICK:  # whether it flickers (watched for 3 s): the full run only
        page.remove_listener("request", count)
        report(playing, f"{cam.name}: live video in the full view")
    else:
        page.wait_for_timeout(3000)
        page.remove_listener("request", count)
        report(playing and not opened, f"{cam.name}: live video in the full view, and it does not open again when the state changes "
               f"(no flicker; {len(opened)} new)")
    # XMC-29: the camera's sound beside the picture (the simulated one beeps softly), off until clicked.
    sound = full.get_by_test_id("camera-sound").first
    full.locator('[data-address$="/1/camera"]').first.scroll_into_view_if_needed()  # a video plays on the screen only
    if wait_for(lambda: sound.count() > 0, 15):
        element = full.get_by_test_id("camera-video-element").first
        sound.click()
        report(wait_for(lambda: sound.get_attribute("data-on") == "true" and element.evaluate(
            "v => !v.muted && (v.webkitAudioDecodedByteCount || 0) > 0"), 10), f"{cam.name}: the camera's sound in the live video (it plays when turned on)")
        sound.click()
        report(wait_for(lambda: element.evaluate("v => v.muted"), 5), f"{cam.name}: the camera's sound turned off")
    else:
        report(False, f"{cam.name}: no sound in the live video (speaker button)")
    if cam.item(2, "camera", 1):
        lens = full.locator('[data-address$="/2/camera"]')
        lens.scroll_into_view_if_needed()  # a picture loads only on the screen
        shown = lens.locator('[data-testid="camera-picture-image"], video')
        report(wait_for(lambda: shown.count() > 0 and shown.first.evaluate(
            "el => el.tagName === 'VIDEO' ? el.readyState >= 2 : el.complete && el.naturalWidth > 0"), 15),
               f"{cam.name}: lens 2's picture in the full view (on its own channel)")
        second = page.request.get(base + "/api/camera/snapshot?" + urlencode({"target": MOCK_TARGET, "device_id": cam.device_id + "~2"}))
        report(second.ok and second.body()[:2].hex() == "ffd8", f"{cam.name}: lens 2's own JPEG ({second.status})")
        full = xiaomi_lenses(cam, full)
        if not QUICK:  # the made-up recordings take ~14 s: the full run's (owner, 2026-12-10)
            full = lens_recordings(cam)
    if cam.item(1, "light", 1):
        before = cam.item(1, "light", 1).get("on")
        full.locator('[data-address$="/1/light"]').get_by_role("checkbox").first.click()
        cam.expect_item("white light switched over", lambda state: state.get("on") is (not before), 1, "light", 1)
    report(full.get_by_test_id("camera-no-events").count() == 0,
           f"{cam.name}: it reports events (from the cloud's event list): no “reports no events” note")
    full = xiaomi_events(cam)
    if cam.item(1, "text", 1):  # a model with the camera's own settings (a button's state is empty)
        xiaomi_settings(cam, full)
    cam.app.close_full_view()
    if "CW100" in cam.name:
        xiaomi_unplugged(cam)
    if "C200" in cam.name:
        if not QUICK:  # the quick smoke gives the account once, in the logout's check
            xiaomi_account(cam)
        xiaomi_logout(cam)


def xiaomi_unplugged(cam):
    """A camera unplugged (Simulation): the Xiaomi cloud still tells its last values, its account's list says offline:
    shown offline, not "on"; plugged in again, online."""
    refused_paths.append((409, "/api/camera/event?"))  # its event pictures are not to be had while it is off
    if not simulate(cam, "unplugged"):
        refused_paths.remove((409, "/api/camera/event?"))
        return
    report(wait_for(lambda: (cam.api() or {}).get("online") is False, 20), f"{cam.name}: Simulation: unplugged – offline (not “on”)")
    simulate(cam, "unplugged")
    report(wait_for(lambda: (cam.api() or {}).get("online") is True, 90), f"{cam.name}: plugged in again – online again")
    time.sleep(2)  # a picture asked just before it came back
    refused_paths.remove((409, "/api/camera/event?"))
    cam.app.close_full_view()


def xiaomi_lenses(cam, full):
    """A camera with two lenses: both pictures in one box (side by side at first), the speaker's button once over
    them; arranged as on the device (the second lens to the left, then under the first) by an admin, for everyone,
    kept when opened again; back to the default; each lens's own settings on its tab (the second lens mirrored from there)."""
    box = full.get_by_test_id("camera-lenses")
    place = lambda channel: tuple(int(box.get_by_test_id(f"lens-cell-{channel}").get_attribute(f"data-{name}") or -1) for name in "xy")  # noqa: E731
    report(box.count() == 1 and place(1) == (0, 0) and place(2) == (1, 0), f"{cam.name}: the two lenses' pictures in one box, side by side")
    report(box.get_by_test_id("camera-talk").count() == 1, f"{cam.name}: the talk button once, above the box")
    box.get_by_test_id("lenses-arrange").click()
    box.get_by_test_id("lens-2-left").click()
    report(place(2) == (0, 0) and place(1) == (1, 0), f"{cam.name}: lens 2 to the left (they changed places)")
    box.get_by_test_id("lens-1-down").click()
    box.get_by_test_id("lenses-save").click()
    report(wait_for(lambda: box.get_by_test_id("lenses-arrange").count() == 1, 5), f"{cam.name}: the layout saved (an admin's: everybody's)")
    cam.app.close_full_view()  # opened again: the layout comes from the central's state
    cam.app.open_full_view(cam.widget)
    full = cam.widget.full
    box = full.get_by_test_id("camera-lenses")
    report(wait_for(lambda: box.count() == 1 and place(2) == (0, 0) and place(1)[1] == 1, 15),
           f"{cam.name}: it stays when opened again (lens 2 on top, lens 1 below)")
    box.get_by_test_id("lenses-arrange").click()
    box.get_by_test_id("lenses-reset").click()
    report(wait_for(lambda: box.get_by_test_id("lenses-arrange").count() == 1 and place(1) == (0, 0) and place(2) == (1, 0), 5),
           f"{cam.name}: back to the default")
    full.get_by_test_id("lens-tab-2").click()
    settings = full.get_by_test_id("lens-settings")
    report(wait_for(lambda: settings.get_attribute("data-channel") == "2", 5), f"{cam.name}: lens 2's own settings on its tab")
    common = full.get_by_test_id("camera-common-settings")
    panel = full.get_by_test_id("camera-lens-settings")
    report(common.get_by_role("group", name="Recording on the controller", exact=True).count() == 1
           and panel.get_by_role("group", name="Recording on the controller", exact=True).count() == 1
           and panel.get_by_role("checkbox", name="Preload (the live video starts at once)", exact=True).count() == 1
           and settings.get_by_role("checkbox", name="On", exact=True).count() == 0,
           f"{cam.name}: the camera's common settings (on/off, recording, preloading) once, not for each lens; only its own on lens 2's tab")
    report(cam.item(2, "camera", 1).get("on") == cam.item(1, "camera", 1).get("on"),
           f"{cam.name}: lens 2's on/off state is the camera's")
    before = cam.item(2, "camera", 1).get("mirror")
    if before is not None:
        settings.get_by_role("checkbox", name="Mirrored", exact=True).click()
        cam.expect_item("lens 2 mirrored on its tab", lambda state: state.get("mirror") is (not before), 2, "camera", 1)
    full.get_by_test_id("lens-tab-1").click()
    return full


def xiaomi_events(cam):
    """XMC-18: the camera's events from the cloud's event list (simulated: "A person in front of the camera"): counted on the
    lens, an automation's trigger; recording at events, started only by a person when so set (a tree in the wind:
    "motion" alone starts none). The recording modes and the clips (10 s after the event) only in the full run."""
    if not simulate(cam, "person"):
        return cam.widget.full
    cam.expect_item("Simulation: a person in front of the camera – a “Person” event from the cloud's event list",
                    lambda state: state.get("event") == "person" and (state.get("count") or 0) >= 1, 1, "event", 1, log=False)
    # Recording off: the event's picture only, a card of its own among the events (it opens big).
    picture = cam.widget.full.locator('[data-testid="camera-event-card"][data-kind="picture"]')
    if wait_for(lambda: picture.count() > 0, 15):
        picture.first.locator("button").first.click()
        shown = cam.page.get_by_role("dialog").filter(has_text="picture only")
        report(wait_for(lambda: shown.count() > 0 and shown.locator("img").count() > 0, 10),
               f"{cam.name}: an event without a recording: its picture is a card among the events, it opens large")
        shown.get_by_role("button", name="Close", exact=True).click()
        expect(shown).to_have_count(0, timeout=TIMEOUT_MS)
    else:
        report(False, f"{cam.name}: the picture of the event without a recording is not among the events")
    if QUICK:  # the recording modes (when, on what, how long after): the full run only
        return cam.widget.full
    choose(cam, "Recording on the controller", "At events")
    cam.expect_item("recording at an event", lambda state: state.get("recording") == "events", 1, "camera", 1)
    expect(cam.widget.full.get_by_role("group", name="What starts a recording", exact=True).first).to_be_visible(timeout=TIMEOUT_MS)
    choose(cam, "What starts a recording", "Only a person")
    cam.expect_item("the recording starts for a person only", lambda state: state.get("recording_trigger") == "person", 1, "camera", 1)
    # How long a clip goes on after the last motion: a minute at first (the camera tells a motion once per its alarm
    # interval); its slider down to the least, then one step (5 s) up: 10 s (the clip below ends in time).
    report(cam.item(1, "camera", 1).get("record_after") == 60, f"{cam.name}: by default the recording lasts 1 minute after the motion")
    after = cam.widget.full.get_by_role("slider", name="Recording after the last motion").first
    after.focus()
    after.press("Home")
    cam.expect_item("the recording lasts 5 s after the motion (the least)", lambda state: state.get("record_after") == 5, 1, "camera", 1)
    after.press("ArrowRight")
    cam.expect_item("the recording lasts 10 s after the motion", lambda state: state.get("record_after") == 10, 1, "camera", 1)
    events = cam.widget.full.locator('[data-testid="camera-event-card"][data-kind="event"]')
    before = events.count()
    simulate(cam, "motion")
    time.sleep(15)
    report(events.count() == before, f"{cam.name}: motion alone (wind in the tree) started no recording")
    simulate(cam, "person")
    report(wait_for(lambda: events.count() > before and "Person" in events.first.inner_text(), 40),
           f"{cam.name}: an event clip for a person (with the seconds before the event)")
    # The events under the picture: the clip's card plays it there.
    playable = cam.widget.full.locator('[data-testid="camera-event-card"][data-kind="event"] button').first
    bar = cam.widget.full.get_by_test_id("playback-bar").first
    if wait_for(lambda: playable.count() > 0, 30):
        playable.click()
        report(wait_for(lambda: bar.get_attribute("data-mode") == "play", 10),
               f"{cam.name}: a click on the event's card plays its recording on the picture")
        # XMC-29: the clip has the camera's sound (the simulated one beeps), turned on with its button.
        sound = cam.widget.full.get_by_test_id("playback-sound").first
        if wait_for(lambda: sound.count() > 0, 10):
            sound.click()
            played = cam.widget.full.get_by_test_id("playback-video-element").first
            report(wait_for(lambda: sound.get_attribute("data-on") == "true" and played.evaluate("v => !v.muted"), 5),
                   f"{cam.name}: the event clip's sound (it plays when turned on)")
            sound.click()
        else:
            report(False, f"{cam.name}: the event clip has no sound")
        cam.widget.full.get_by_test_id("playback-live").first.click()
    else:
        report(False, f"{cam.name}: no event to play under the picture")
    choose(cam, "What starts a recording", "Any motion")
    cam.expect_item("the recording starts at any motion", lambda state: state.get("recording_trigger") == "any", 1, "camera", 1)
    choose(cam, "Recording on the controller", "Off")
    cam.expect_item("recording OFF", lambda state: state.get("recording") == "off", 1, "camera", 1)
    return cam.widget.full


def lens_recordings(cam):
    """The made-up recordings of a simulated camera's lenses ("Demo recordings"): on the timeline under the pictures
    and in the event list (one card for the lenses' same event), one played on both lenses together, then live again."""
    if not simulate(cam, "demo_recordings"):
        return cam.widget.full
    full = cam.widget.full
    cards = full.get_by_test_id("camera-event-card")
    report(wait_for(lambda: cards.count() >= 8 and full.get_by_test_id("playback-segment").count() > 0, 60),
           f"{cam.name}: demo recordings on the timeline and among the events ({cards.count()} cards)")
    report(cards.filter(has_text="2 lenses").count() > 0, f"{cam.name}: the two lenses' same event is one card")
    cards.first.locator("button").first.click()
    bar = full.get_by_test_id("playback-bar")
    videos = full.get_by_test_id("playback-video-element")
    report(wait_for(lambda: bar.get_attribute("data-mode") == "play" and videos.count() == 2
                    and all(videos.nth(index).evaluate("v => v.readyState >= 2 && !v.paused && v.currentTime > 0") for index in range(2)), 20),
           f"{cam.name}: the recording plays on both lenses at once")
    full.get_by_test_id("playback-live").click()
    report(wait_for(lambda: bar.get_attribute("data-mode") == "live" and full.get_by_test_id("playback-video").count() == 0, 5),
           f"{cam.name}: back to live")
    return full


def xiaomi_settings(cam, full):
    """XMC-10, 12, 15, 16 (and a CW100's XMC-11, 20, 24): the camera's own settings in the full view, each once: the
    colour picture in low light, the card's recording mode, the card's size (GB, from its KB) and its formatting after
    a question, the motion alerts' interval, sensitivity and watched time of day; a CW100's distortion correction,
    sound and light alarm and restart."""
    model = next(entry[1] for entry in MOCK_DEVICES if entry[2] == cam.name)
    where = lambda label: driver_where("xiaomi", model, label)  # noqa: E731
    size, free = cam.item(*where("Memory card size")), cam.item(*where("Free space on the memory card"))
    card = not QUICK  # the memory card's checks (its size, recording to it, formatting, ejecting): the full run only
    if card:
        report(size.get("value") == 28.9 and free.get("value") == 24.6 and "28.9 GB" in full.inner_text(),
               f"{cam.name}: the memory card's size and free space in GB ({size.get('value')}, {free.get('value')})")
    before = cam.item(*where("Colour picture in low light")).get("value")
    full.get_by_role("checkbox", name="Colour picture in low light", exact=True).click()
    cam.expect_item("colour picture in low light switched over", lambda state: state.get("value") is (not before),
                    *where("Colour picture in low light"))
    if card:
        full.get_by_role("group", name="Recording to the memory card", exact=True).get_by_role("button", name="Never", exact=True).click()
        cam.expect_item("recording to the card: never", lambda state: state.get("value") == "never", *where("Recording to the memory card"))
    interval = cam.item(*where("Time between motion alerts")).get("value")
    slider = full.get_by_role("slider", name="Time between motion alerts", exact=True)
    for _ in range(3):  # three steps quickly: an answer to the first must not take the later ones back
        slider.press("ArrowRight")
    cam.expect_item(f"time between motion alerts: {interval + 3} minutes (three quick steps)", lambda state: state.get("value") == interval + 3,
                    *where("Time between motion alerts"))
    report(all(full.get_by_text(title, exact=True).count() > 0 for title in ("Picture", "Motion detection", "Memory card")),
           f"{cam.name}: the settings on panels of their own (Picture, Motion detection, Memory card)")
    full.get_by_role("group", name="Motion sensitivity", exact=True).get_by_role("button", name="High", exact=True).click()
    cam.expect_item("motion sensitivity: high", lambda state: state.get("value") == "high", *where("Motion sensitivity"))
    start = full.get_by_label("Motion detection from", exact=True)
    start.click()
    start.press_sequentially("0830", delay=60)  # typed as a person types: no answer overwrites it meanwhile
    report(cam.item(*where("Motion detection from")).get("value") == "00:00", f"{cam.name}: it does not send the time while it is being typed")
    start.press("Enter")
    cam.expect_item("motion watch from 08:30", lambda state: state.get("value") == "08:30", *where("Motion detection from"))
    if "CW100" in cam.name:
        full.get_by_role("checkbox", name="Alarm on motion (light and/or sound)", exact=True).click()
        cam.expect_item("alarm at motion: on", lambda state: state.get("value") is True,
                        *where("Alarm on motion (light and/or sound)"))
        # Motion turns its light on: the alarm with the light only (no sound), steady.
        report(cam.item(*where("Light in the alarm")).get("value") is True,
               f"{cam.name}: light in the alarm: on (by default)")
        full.get_by_role("checkbox", name="Sound in the alarm", exact=True).click()
        cam.expect_item("sound in the alarm: off", lambda state: state.get("value") is False, *where("Sound in the alarm"))
        choose(cam, "The alarm's light", "Steady")
        cam.expect_item("the alarm's light: steady", lambda state: state.get("value") == "steady", *where("The alarm's light"))
        if cam.item(1, "light", 1).get("on"):  # (switched on above): off first
            full.locator('[data-address$="/1/light"]').get_by_role("checkbox").first.click()
            cam.expect_item("white light off", lambda state: state.get("on") is False, 1, "light", 1, log=False)
        if simulate(cam, "motion"):
            cam.expect_item("Simulation: motion – the camera's light goes on", lambda state: state.get("on") is True, 1, "light", 1,
                            log=False)
    if os.environ.get("E2E_SHOTS"):  # the camera's own settings, for a look
        full.screenshot(path=os.path.join(os.environ["E2E_SHOTS"], "xiaomi-settings-%s.png" % cam.device_id))
    if not card:
        return
    full.get_by_role("button", name="Format the memory card", exact=True).click()
    confirm = cam.page.get_by_role("dialog").filter(has_text="Are you sure?")
    expect(confirm).to_be_visible(timeout=TIMEOUT_MS)
    confirm.get_by_role("button", name="Yes", exact=True).click()
    cam.expect_item("the card formatted (after a confirmation): empty", lambda state: state.get("value") == 0.0,
                    *where("Used space on the memory card"), log=False)
    expected_edge.append((MOCK_TARGET, cam.device_id, "button"))
    full.get_by_role("button", name="Eject the memory card", exact=True).click()
    confirm = cam.page.get_by_role("dialog").filter(has_text="Are you sure?")
    expect(confirm).to_be_visible(timeout=TIMEOUT_MS)
    confirm.get_by_role("button", name="Yes", exact=True).click()
    cam.expect_item("the card ejected", lambda state: state.get("value") == "ejected", *where("Memory card"), log=False)
    fmt = full.get_by_role("button", name="Format the memory card", exact=True)
    report(wait_for(lambda: fmt.is_disabled() and "28.9 GB" not in full.inner_text(), 10),
           f"{cam.name}: formatting is disabled without a card, the card's empty data does not show")
    expected_edge.append((MOCK_TARGET, cam.device_id, "button"))


def xiaomi_account(cam):
    """XMC-01: the account given anew in the settings ("Replace the account") while Xiaomi asks for a captcha and then a code
    (Simulation): the captcha's picture is shown and its text typed, then where the code went is shown and the code
    typed; the device takes the account."""
    if not simulate(cam, "ask_captcha") or not simulate(cam, "ask_code"):
        return
    cam.app.close_full_view()
    page = cam.page
    cam.tile.get_by_role("button", name=f"Actions: {cam.widget.device_name}").click()
    page.get_by_role("menuitem", name="Settings").click()
    cam.app.open_view = cam.widget
    card = page.get_by_test_id("account-card")
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    shown = card.get_by_test_id("simulated-account").locator("strong")
    card.get_by_role("textbox", name="Xiaomi account: e-mail address").fill(shown.nth(0).inner_text().strip())
    card.get_by_role("textbox", name="Xiaomi account: password").fill(shown.nth(1).inner_text().strip())
    save = card.get_by_role("button", name="Replace the account", exact=True)
    refusals.extend([(409, "/api/device-action")] * 2)  # refused twice: the captcha first, then the code
    save.click()
    picture = card.get_by_test_id("account-captcha-picture")
    try:
        expect(picture).to_be_visible(timeout=TIMEOUT_MS)
    except AssertionError:
        report(False, f"{cam.name}: Xiaomi asks for a captcha, but the settings do not show its picture")
        return
    source = picture.get_attribute("src") or ""
    text = re.search(r">([A-Z0-9]+)</text>", base64.b64decode(source.partition(",")[2]).decode("ascii", "replace"))
    report(source.startswith("data:image/") and text is not None and picture.evaluate("el => el.naturalWidth > 0"),
           f"{cam.name}: the captcha's picture in the settings")
    card.get_by_test_id("account-captcha").fill(text.group(1) if text else "")
    save.click()
    code = card.get_by_test_id("account-code")
    expect(code).to_be_visible(timeout=TIMEOUT_MS)
    report(card.get_by_text("ca****@example.com").count() > 0, f"{cam.name}: where the code went shows under the code field")
    code.fill("246810")  # the simulated account's code (drivers/xiaomi/mock.py CODE)
    save.click()
    expect(card.get_by_text("The device took the new account.")).to_be_visible(timeout=TIMEOUT_MS)
    report(True, f"{cam.name}: after the captcha and the code the new account is accepted (settings → Replace the account)")
    cam.app.close_full_view()


XIAOMI_NAMES = {spec[2] for spec in MOCK_DEVICES if spec[0] == "xiaomi"}


def xiaomi_logout(cam):
    """XMC-32, XMC-33: "Log out" in the settings: the confirmation names every camera here on the same Xiaomi
    account, and all of them lose it; the settings then offer "Give the account" with the "No account yet?" help (the
    sign-up page's and the app's links); the account given again on this camera: the others logged out with it take it
    back by themselves."""
    page = cam.page
    cam.tile.get_by_role("button", name=f"Actions: {cam.widget.device_name}").click()
    page.get_by_role("menuitem", name="Settings").click()
    cam.app.open_view = cam.widget
    card = page.get_by_test_id("account-card")
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    hints = card.get_by_test_id("simulated-account").locator("strong")
    email, password = hints.nth(0).inner_text().strip(), hints.nth(1).inner_text().strip()
    card.get_by_test_id("account-logout").click()
    asked = page.get_by_test_id("account-logout-dialog")
    expect(asked).to_be_visible(timeout=TIMEOUT_MS)
    others = [d for d in next(e for e in cam.app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"]
              if d["name"] in XIAOMI_NAMES and d["id"] != cam.device_id]
    text = asked.inner_text()
    named = not others or cam.name in text and all(d["name"] in text for d in others)  # one alone: no list
    report(named and (f"{len(others) + 1} devices" in text if others else "logged out" in text),
           f"{cam.name}: the sign-out's confirmation tells how many and which devices are on the account ({len(others) + 1})")
    page.get_by_test_id("account-logout-confirm").click()
    expect(card.get_by_test_id("account-logged-out")).to_be_visible(timeout=TIMEOUT_MS)
    give = card.get_by_role("button", name="Give the account", exact=True)
    expect(give).to_be_visible(timeout=TIMEOUT_MS)
    out = wait_for(lambda: all((d.get("problem") == "auth_failed") for d in next(
        e for e in cam.app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"]
        if d["name"] in XIAOMI_NAMES), 15)
    report(out, f"{cam.name}: signed out, every camera of the account asks for an account (auth_failed)")
    # The warning above the camera's view takes the admin to the account in its settings. Its events' pictures come
    # from the Xiaomi cloud: without the account they are refused until it is given again.
    refused_paths.append((409, "/api/camera/event?"))
    page.get_by_role("tab", name="Control").click()
    fix = page.get_by_test_id("problem-open-settings")
    expect(fix).to_be_visible(timeout=TIMEOUT_MS)
    label = fix.inner_text().strip()
    fix.click()
    expect(page.get_by_role("tab", name="Settings", selected=True)).to_be_visible(timeout=TIMEOUT_MS)
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    report(label == "Give the account", f"{cam.name}: the warning's “Give the account” button leads to the settings' account card")
    card.get_by_test_id("account-help-toggle").click()
    links = [card.get_by_test_id("account-help").get_by_role("link").nth(index).get_attribute("href") for index in range(3)]
    report(links[0] == "https://account.xiaomi.com/pass/register" and "play.google.com" in (links[1] or "")
           and "apps.apple.com" in (links[2] or ""),
           f"{cam.name}: “No account yet?”: links to the registration and to Xiaomi Home's download")
    card.get_by_role("textbox", name="Xiaomi account: e-mail address").fill(email)
    card.get_by_role("textbox", name="Xiaomi account: password").fill(password)
    give.click()
    expect(card.get_by_text("The device took the new account.")).to_be_visible(timeout=TIMEOUT_MS)
    # The other cameras logged out with it take the account back by themselves.
    back = wait_for(lambda: all(d.get("online") and not d.get("problem") for d in next(
        e for e in cam.app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"] if d["name"] in XIAOMI_NAMES), 20)
    report(back, f"{cam.name}: the account given again on one camera, those signed out with it got it back too, all online")
    refused_paths.remove((409, "/api/camera/event?"))
    cam.app.close_full_view()


SIMNET_DEVICES = (  # (driver's name in the dialog, model, the name it gets, how it is paired)
    ("Tuya Wi-Fi", "Tuya Wi-Fi smart plug (generic)", "E2E found socket", "key"),
    ("Tuya Wi-Fi", "Tuya Wi-Fi smart plug (generic)", "E2E cloud socket", "cloud"),
    ("Tuya Wi-Fi", "Tuya Wi-Fi smart plug (generic)", "E2E 3.5 socket", "key35"),
    ("Shelly (Gen1", "Shelly Plus 2PM", "E2E found Shelly", "password"),
    ("Philips Hue", "Philips Hue Bridge", "E2E found Hue", "button"),
    ("Android TV", "Android TV / Google TV", "E2E found TV", "code"),
    ("TP-Link Tapo", "Tapo P110/P115 smart plug (energy monitoring)", "E2E found Tapo", "account"),
    ("ONVIF camera", "ONVIF camera", "E2E found camera", "account"),
    ("P1 smart meter", "Sagemcom T210-D-R (encrypted)", "E2E found P1", "account"),
    ("Xiaomi cameras", "Xiaomi Smart Camera C200", "E2E found Xiaomi", "account"),
)


def placed_devices(app):
    base = app.url.rstrip("/")
    found = app.page.request.get(base + "/api/devices/discover?" + urlencode({"target": MOCK_TARGET, "listen": 0})).json()
    return [item for item in found.get("devices", []) if item.get("simulated") and not item.get("device_id")]


def pick(scope, label, option, exact=False):
    scope.get_by_role("combobox", name=label).first.click()  # its name has its value after the label
    scope.page.get_by_role("option", name=option, exact=exact).first.click()


def check_simulated_network(app):
    """The admin puts a Tuya plug, a protected Shelly, a Hue Bridge and an Android TV on the simulated network from
    the add-device dialog; each shows in "Visible now" and is added through its own pairing (the key it shows, the
    password, the bridge's button, the code on the TV's "screen"); then each is removed."""
    base = app.url.rstrip("/")
    page = app.page
    for item in placed_devices(app):  # leftovers of an aborted run
        page.request.post(base + "/api/devices/simulate-unplace", data={"target": MOCK_TARGET, "address": item["address"]})
    names = {spec[2] for spec in SIMNET_DEVICES}
    edge = next(e for e in app.api_state()["edges"] if e["id"] == MOCK_TARGET)
    for leftover in [d for d in edge["devices"] if d["name"] in names]:
        page.request.post(base + "/api/devices/delete", data={"target": MOCK_TARGET, "device_id": leftover["id"]})
    page.goto(app.url)
    expect(region(page, MOCK_LOCATION)).to_be_visible(timeout=TIMEOUT_MS)
    page.get_by_role("button", name=f"Connect a device: {MOCK_LOCATION}", exact=True).click()
    dialog = page.get_by_role("dialog")
    try:
        for driver_name, model, name, how in SIMNET_DEVICES:
            try:
                simnet_one(app, dialog, driver_name, model, name, how)
            except (AssertionError, Error) as error:
                report(False, f"{name}: adding from the simulated network broke off: {why(error)}")
                if dialog.get_by_role("button", name="Back to the list").count():
                    dialog.get_by_role("button", name="Back to the list").first.click()
    finally:
        # The dialog is closed for good (the next checks only change the address's #part: it would stay open).
        if dialog.get_by_role("button", name="Back to the list").count():
            dialog.get_by_role("button", name="Back to the list").first.click()
        if dialog.get_by_role("button", name="Close", exact=True).count():
            dialog.get_by_role("button", name="Close", exact=True).last.click()  # a notice in it has its own "Close"
        try:
            expect(dialog).to_be_hidden(timeout=TIMEOUT_MS)
        except AssertionError:
            report(False, "simulated network: the window did not close")
        added = [d for d in next(e for e in app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"] if d["name"] in names]
        for device in added:
            page.request.post(base + "/api/devices/delete", data={"target": MOCK_TARGET, "device_id": device["id"]})
        for item in placed_devices(app):
            page.request.post(base + "/api/devices/simulate-unplace", data={"target": MOCK_TARGET, "address": item["address"]})
        report(len(added) == len(SIMNET_DEVICES), f"simulated network: {len(added)}/{len(SIMNET_DEVICES)} devices added, then deleted")


def simnet_one(app, dialog, driver_name, model, name, how):
    page = app.page
    panel = dialog.get_by_test_id("simulate-device")
    if not panel.get_by_role("button", name="Onto the simulated network", exact=True).is_visible():
        panel.get_by_text("Simulated device", exact=True).click()
    panel.get_by_role("button", name="Onto the simulated network", exact=True).click()
    before = {item["address"] for item in placed_devices(app)}
    pick(panel, "Driver", driver_name)
    driver_id = {"Tuya Wi-Fi": "tuya", "Shelly (Gen1": "shelly", "Philips Hue": "hue", "Android TV": "androidtv",
                 "TP-Link Tapo": "tapo", "ONVIF camera": "onvif", "P1 smart meter": "p1",
                 "Xiaomi cameras": "xiaomi"}[driver_name]
    pick(panel, "Model", model, exact=True)
    if how == "password":
        panel.get_by_role("textbox", name="Password (optional)").fill("e2e-secret")
    if how == "key35":  # it speaks protocol 3.5 over the real local link (encryption, session key)
        pick(panel, "Protocol", "3.5", exact=True)
        how = "key"
    panel.get_by_role("button", name="Put on the network", exact=True).click()
    wait_for(lambda: {item["address"] for item in placed_devices(app)} - before, 8)
    new = [item for item in placed_devices(app) if item["address"] not in before]
    report(len(new) == 1, f"{name}: put on the simulated network ({model})")
    if not new:
        return
    found = new[0]
    row = dialog.locator(f'[data-address="{found["address"]}"]')
    expect(row).to_be_visible(timeout=TIMEOUT_MS)
    report(row.get_by_text("Simulated", exact=True).count() == 1, f"{name}: in the “Visible now” list, with the “Simulated” mark")
    level = {"tuya": "medium", "tapo": "medium", "p1": "medium", "xiaomi": "medium"}.get(driver_id, "easy")
    report(row.locator(f'[data-difficulty="{level}"]').count() == 1, f"{name}: it tells in advance how hard it is to connect ({level})")
    row.get_by_role("button").first.click()
    if level != "easy":
        expect(dialog.get_by_test_id("difficulty-notice")).to_be_visible(timeout=TIMEOUT_MS)
        report(True, f"{name}: at the start it warns what to expect")
    if how == "code":
        dialog.get_by_role("textbox", name="Name", exact=True).fill(name)
        dialog.get_by_role("button", name="Start pairing", exact=True).click()
        shown = dialog.get_by_test_id("simulated-code")
        expect(shown).to_be_visible(timeout=TIMEOUT_MS)
        code = shown.locator("strong").inner_text().strip()
        report(len(code) == 6, f"{name}: the code on the TV's “screen”: {code}")
        dialog.get_by_role("textbox", name="Pairing code, character 1").click()
        page.keyboard.type(code)
        dialog.get_by_role("button", name="Pair", exact=True).click()
    else:
        if how == "key":
            dialog.get_by_role("textbox", name="Local key", exact=True).fill(found["hints"]["key"])
            dialog.get_by_role("button", name="Next", exact=True).click()
        elif how == "cloud":  # the key from the (simulated) Tuya cloud, not typed
            cloud = dialog.get_by_test_id("simulated-cloud")
            cloud.get_by_role("textbox", name="Access ID (Client ID)", exact=True).fill(found["hints"]["cloud_access_id"])
            cloud.get_by_role("textbox", name="Access Secret (Client Secret)", exact=True).fill(found["hints"]["cloud_secret"])
            cloud.get_by_role("button", name="Fetch the keys", exact=True).click()
            expect(cloud.get_by_text("this one", exact=False)).to_be_visible(timeout=TIMEOUT_MS)
            report(True, f"{name}: its key came from the simulated Tuya cloud (nothing to type)")
            dialog.get_by_role("button", name="Next", exact=True).click()
        dialog.get_by_role("textbox", name="Name", exact=True).fill(name)
        dialog.get_by_role("button", name="Next", exact=True).click()
        if how in ("button", "password", "account"):
            refusals.append((409, "/api/devices/add"))  # refused first: the button, the password, the account
        if how == "button":
            dialog.get_by_role("button", name="Try and connect", exact=True).click()
            expect(dialog.get_by_text("was not pressed", exact=False)).to_be_visible(timeout=TIMEOUT_MS)
            report(True, f"{name}: the bridge lets nobody in without its button pressed")
            dialog.get_by_role("button", name="Press the bridge’s button (simulated)", exact=True).click()
            expect(dialog.get_by_text("The button is pressed", exact=False)).to_be_visible(timeout=TIMEOUT_MS)
            dialog.get_by_role("button", name="Try again", exact=True).click()
        elif how == "password":
            dialog.get_by_role("button", name="Try and connect", exact=True).click()
            expect(dialog.get_by_role("textbox", name="The device’s password")).to_be_visible(timeout=TIMEOUT_MS)
            report(True, f"{name}: the protected device asks for its password")
            dialog.get_by_role("textbox", name="The device’s password").fill("e2e-secret")
            dialog.get_by_role("button", name="Try again", exact=True).click()
        elif how == "account":  # a Tapo device bound to its TP-Link ID: the account is asked, as the app's
            dialog.get_by_role("button", name="Try and connect", exact=True).click()
            fields = dialog.get_by_test_id("account-fields")
            expect(fields).to_be_visible(timeout=TIMEOUT_MS)
            # The account's first field: the maker's e-mail address (TP-Link ID), the camera's own user name, or a
            # meter's key alone (account_login "key": one field).
            first = {"onvif": "Camera account: user name", "p1": "Decryption key",
                     "xiaomi": "Xiaomi account: e-mail address"}.get(driver_id, "TP-Link ID: e-mail address")
            report(fields.get_by_role("textbox", name=first, exact=True).count() == 1,
                   f"{name}: the device bound to an account asks for its account (“{first}”)")
            if driver_id == "xiaomi":  # XMC-33: help for someone with no account yet, in the dialog too
                report(fields.get_by_test_id("account-help-toggle").count() == 1,
                       f"{name}: “No account yet?” is in the add window too")
            if driver_id == "p1":
                fields.get_by_role("textbox").nth(0).fill(found["hints"]["account_password"])
            else:  # its first field: the account's e-mail address (a maker's cloud) or user name (a camera's own)
                fields.get_by_role("textbox").nth(0).fill(found["hints"]["account_email"])
                fields.get_by_role("textbox").nth(1).fill(found["hints"]["account_password"])
            if found["hints"].get("verify_code"):
                refusals.append((409, "/api/devices/add"))  # refused once more: the code first
            dialog.get_by_role("button", name="Try again", exact=True).click()
            if found["hints"].get("verify_code"):  # the maker's cloud e-mails a code at the first login (Xiaomi)
                code = dialog.get_by_test_id("account-code")
                expect(code).to_be_visible(timeout=TIMEOUT_MS)
                report(True, f"{name}: the maker sent a code, the add window shows the “Verification code” field")
                code.fill(found["hints"]["verify_code"])
                dialog.get_by_role("button", name="Try again", exact=True).click()
        else:
            dialog.get_by_role("button", name="Try and connect", exact=True).click()
    added = wait_for(lambda: any(d["name"] == name and d.get("online") and d.get("channels")
                                 for d in next(e for e in app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"]), 15)
    report(added, f"{name}: added after the pairing, online, with its channel model")
    another = dialog.get_by_role("button", name="Another device").first  # "(Connect) another device"
    expect(another).to_be_visible(timeout=TIMEOUT_MS)
    another.click()
    if how == "cloud" and added:
        simnet_new_key(app, dialog, name, found)


def simnet_new_key(app, dialog, name, found):
    """The device is paired again in the maker's app (Simulation): its key no longer fits, it says so; the keys
    fetched again from the list ("Keys from the Tuya cloud") reach it, it takes the new one by itself."""
    base = app.url.rstrip("/")
    device = lambda: next((d for d in next(e for e in app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"]  # noqa: E731
                           if d["name"] == name), {})
    app.page.request.post(base + "/api/devices/simulate-event", data={"target": MOCK_TARGET, "device_id": device()["id"],
                                                                      "action": "repair"})
    report(wait_for(lambda: device().get("problem") == "wrong_key", 10),
           f"{name}: Simulation: paired again, “the key does not fit” is told ({device().get('problem')})")
    dialog.get_by_role("button", name="Keys from the Tuya cloud", exact=True).click()
    form = dialog.get_by_test_id("cloud-keys-list")
    form.get_by_role("textbox", name="Access ID (Client ID)", exact=True).fill(found["hints"]["cloud_access_id"])
    form.get_by_role("textbox", name="Access Secret (Client Secret)", exact=True).fill(found["hints"]["cloud_secret"])
    form.get_by_role("checkbox", name=re.compile("^Keep it for cloud access")).check()  # TUYA-15: kept here
    form.get_by_role("button", name="Fetch the keys", exact=True).click()
    expect(dialog.get_by_text("took their new key", exact=False)).to_be_visible(timeout=TIMEOUT_MS)
    report(wait_for(lambda: device().get("online") and not device().get("problem"), 10),
           f"{name}: from the keys fetched for the list it took the new one by itself, online again")
    kept = dialog.get_by_test_id("cloud-kept")
    try:
        expect(kept).to_contain_text("keeps the simulated Tuya account", timeout=TIMEOUT_MS)
        report(True, f"the controller kept the (simulated) Tuya account, the add window tells it ({kept.inner_text()[:60]}…)")
        kept.get_by_role("button", name="Forget", exact=True).click()
        expect(kept).to_have_count(0, timeout=TIMEOUT_MS)
        report(dialog.get_by_text("forgot the Tuya account", exact=False).count() == 1, "“Forget”: the controller forgot the account")
    except AssertionError as error:
        report(False, f"the note about the kept Tuya account did not show ({str(error).splitlines()[0]})")


def remove_e2e_automations(app):
    """Deletes the automations and scenes this test makes (also leftovers of an aborted run)."""
    base = app.url.rstrip("/")
    data = app.page.request.get(base + "/api/automations").json()
    for automation in data["automations"]:
        if automation["name"].startswith("e2e "):
            app.page.request.post(base + "/api/automations/delete", data={"id": automation["id"]})
    for scene in data["scenes"]:
        if scene["name"].startswith("e2e "):
            app.page.request.post(base + "/api/scenes/delete", data={"id": scene["id"]})


def check_automations(app):
    page, base = app.page, app.url.rstrip("/")
    remove_e2e_automations(app)
    original = app.api_device("edge-holiday-home", "Switch")["on"]
    wanted = not original

    step("scene: made on the admin's UI")
    page.goto(base + "/#/scenes")
    page.get_by_role("button", name="New scene").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("textbox", name="Name").fill("e2e scene")
    dialog.get_by_role("combobox", name="Device").click()
    # Several controllers have a "Switch" (the Dev machine too): the one under the Holiday home's heading.
    options = page.get_by_role("option")
    texts = options.all_inner_texts()
    options.nth(texts.index("Switch", texts.index("Holiday home (mock)"))).click()
    report("Switch (Holiday home (mock))" in dialog.get_by_role("combobox", name="Device").inner_text(),
           "the chosen device shows with its location")
    dialog.get_by_role("button", name="On" if wanted else "Off", exact=True).click()
    dialog.get_by_role("button", name="Save").click()
    card = page.get_by_role("region", name="e2e scene", exact=True)
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    report(True, f"scene saved: Holiday home Switch -> {'ON' if wanted else 'OFF'}")

    step("the scene run with its card's Run button")
    card.get_by_role("button", name="Run", exact=True).click()
    expect(page.get_by_text("“e2e scene” done.")).to_be_visible(timeout=TIMEOUT_MS)
    report(wait_for(lambda: app.api_device("edge-holiday-home", "Switch")["on"] == wanted),
           "the scene set the switch (the controller confirmed it)")
    page.request.post(base + "/api/command", data={"target": "edge-holiday-home", "device_id": ids[("edge-holiday-home", "Switch")],
                                                   "on": original})
    report(wait_for(lambda: app.api_device("edge-holiday-home", "Switch")["on"] == original), "switch put back")

    step("alert: the switch's state, a notification to the admins")
    current = app.api_device("edge-holiday-home", "Switch")["on"]
    created = page.request.post(base + "/api/automations", data={
        "name": "e2e alert", "enabled": True,
        "trigger": {"type": "device", "target": "edge-holiday-home", "device_id": ids[("edge-holiday-home", "Switch")],
                    "property": "on", "operator": "eq", "value": current, "for_minutes": 0},
        "actions": [{"type": "notify", "recipients": "admins", "message": "e2e message"}]})
    report(created.ok, f"alert saved for the switch's state ({created.status})")
    page.goto(base + "/#/automations")
    card = page.get_by_role("region", name="e2e alert", exact=True)
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    report("Switch" in card.inner_text(), "the alert's condition reads as a sentence (with the device's name)")

    def alert():
        items = app.api_state()["notifications"]["items"]
        return next((n for n in items if n["kind"] == "automation" and n["data"].get("name") == "e2e alert"), None)
    report(wait_for(lambda: alert() is not None, 10), "the condition was met: the admin got a notification")
    expect(card).to_contain_text("Last run", timeout=TIMEOUT_MS)
    report(True, "the last run shows on the automation's card")
    if alert():
        page.request.post(base + "/api/notifications/read", data={"ids": [alert()["id"]]})
    remove_e2e_automations(app)
    data = page.request.get(base + "/api/automations").json()
    report(not any(item["name"].startswith("e2e ") for item in data["automations"] + data["scenes"]),
           "the test scene and alert deleted")


def check_accounts(app, browser):
    """Registration, access request, admin approval, view/control access, notifications, deletion."""
    admin = app.page
    base = app.url.rstrip("/")
    stamp = int(time.time())
    name, email, secret = f"E2E test {stamp}", f"e2e-{stamp}@example.com", f"e2e-jelszo-{stamp}"
    context = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-GB")
    user = context.new_page()
    user.on("pageerror", lambda e: report(False, f"an error on the user's page: {e}"))
    user_id = None
    try:
        step(f"registering as a new user ({email})")
        user.goto(base + "/#/register")
        user.get_by_label("Name (optional)").fill(name)
        user.get_by_role("textbox", name="Email", exact=True).fill(email)
        user.get_by_role("textbox", name="Password", exact=True).fill("rovid")
        user.get_by_role("textbox", name="Repeat password", exact=True).fill("rovid")
        user.get_by_role("button", name="Create account").click()
        short = user.get_by_text("The password must be at least 8 characters long.")
        expect(short).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "too short a password: an error at the field")
        user.get_by_role("textbox", name="Password", exact=True).fill(secret)
        user.get_by_role("textbox", name="Repeat password", exact=True).fill(secret + "x")
        report(user.get_by_text("The passwords do not match.").is_visible()
               and user.get_by_role("button", name="Create account").is_disabled(),
               "different passwords: told, the button is disabled")
        user.get_by_role("textbox", name="Repeat password", exact=True).fill(secret)
        user.get_by_role("button", name="Create account").click()
        empty = user.get_by_role("region", name="You have no access yet")
        expect(empty).to_be_visible(timeout=TIMEOUT_MS)
        state = user.request.get(base + "/api/state").json()
        user_id = state["account"]["id"]
        report(state["edges"] == [] and "cloud" not in state and state["account"]["role"] == "user",
               "new user: signed in, sees nothing (empty state)")
        forbidden = user.request.post(base + "/api/command", data={"target": "edge-home",
                                                                   "device_id": ids[("edge-home", "Lamp")], "on": True})
        report(forbidden.status == 403, f"the central refuses a command without a right ({forbidden.status})")

        step("asking for access: Home (mock) / Lamp, control")
        empty.get_by_role("button", name="Request access").click()
        dialog = user.get_by_role("dialog", name="Request access")
        dialog.get_by_role("combobox", name="Controller").click()
        user.get_by_role("option", name="Home (mock)", exact=True).click()
        dialog.get_by_role("radio", name="Selected devices").check()
        dialog.get_by_role("checkbox", name="Lamp", exact=True).check()
        dialog.get_by_role("button", name=re.compile("^Control")).click()
        dialog.get_by_label("Message to the admins (optional)").fill("e2e test request")
        dialog.get_by_role("button", name="Send request").click()
        expect(user.get_by_text("Sent. The admins were notified")).to_be_visible(timeout=TIMEOUT_MS)
        expect(empty.get_by_text("Open requests: 1.", exact=False)).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "request sent, the empty state shows the open request")

        step("admin: notification, and approval with the right to view")
        item = "Access request: Lamp (Home (mock))"
        bell = admin.get_by_role("button", name=re.compile(r"^Notifications, [1-9]\d* unread"))
        expect(bell).to_be_visible(timeout=TIMEOUT_MS)
        bell.click()
        entry = admin.get_by_role("list", name="Notifications").get_by_role("button").filter(has_text=item).filter(has_text=name)
        expect(entry.first).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "the admin's bell: an unread notification about the request")
        entry.first.click()
        card = admin.get_by_role("article", name=f"{name}: Lamp (Home (mock))")
        expect(card).to_be_visible(timeout=TIMEOUT_MS)
        report("e2e test request" in card.inner_text(), "the notification leads to the admin page's requests, the message shows")
        card.get_by_role("button", name="View", exact=True).click()
        card.get_by_role("button", name="Approve").click()
        expect(card).to_have_count(0, timeout=TIMEOUT_MS)
        report(True, "request approved (view instead of control)")

        step("user: view only")
        tile = region(user, "Home (mock)").get_by_role("group", name="Lamp", exact=True)
        expect(tile).to_be_visible(timeout=TIMEOUT_MS)
        switch = tile.get_by_role("checkbox", name="Lamp switch", exact=True)
        report(tile.get_by_label("View only").count() == 1 and switch.is_disabled(),
               "the Lamp shows, marked 'View only', its switch disabled")
        others = region(user, "Home (mock)").get_by_role("group").count()
        report(others == 1 and region(user, "Holiday home (mock)").count() == 0,
               f"only the given device shows ({others} widgets)")
        user.get_by_role("button", name=re.compile(r"^Notifications, 1 unread")).click()
        approved = user.get_by_role("list", name="Notifications").get_by_text("Approved: Lamp (Home (mock))")
        expect(approved).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "the user's notification: Approved")
        close_menu(user)
        report(wait_for(lambda: any(m["subject"] == "Approved: Lamp (Home (mock))"
                                    for m in user.request.get(base + "/api/mailbox").json()["messages"])),
               "email in the mock mailbox: 'Approved: Lamp (Home (mock))'")

        step("admin: the user's rights – Home (mock) whole controller, control")
        admin.goto(base + f"/#/admin/users/{user_id}")
        section = admin.get_by_role("region", name="Home (mock)", exact=True)
        expect(section).to_be_visible(timeout=TIMEOUT_MS)
        section.get_by_role("group", name="Home (mock): Whole controller").get_by_role("button", name="Control").click()
        bar = admin.get_by_role("region", name="Unsaved changes")
        expect(bar).to_be_visible(timeout=TIMEOUT_MS)
        bar.get_by_role("button", name="Save").click()
        expect(admin.get_by_text("Saved. The user was notified.")).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "rights saved with the save bar")
        expect(region(user, "Home (mock)").get_by_role("group", name="Living room TV", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        report(not switch.is_disabled() and tile.get_by_label("View only").count() == 0,
               "user: every device of the controller came live, the Lamp's switch works")
        report(region(user, "Holiday home (mock)").count() == 0, "the other controller still does not show")
        region(user, "Home (mock)").get_by_role("button", name="Full view: Home (mock)", exact=True).click()
        user_view = user.get_by_role("region", name="Home (mock) – full view", exact=True)
        expect(user_view.get_by_role("heading", name="Connection", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        report(user_view.get_by_text("Software version", exact=True).count() == 0,
               "user: no system data in the controller's full view (only an admin sees it)")
        user.get_by_role("button", name="Back", exact=True).click()
        expect(region(user, "Home (mock)")).to_be_visible(timeout=TIMEOUT_MS)

        step("user: an alert of their own from the header's Automations button")
        user.get_by_role("button", name="Automations", exact=True).click()
        user.get_by_role("tab", name="Automations").click()
        user.get_by_role("button", name="New automation").click()
        user.get_by_role("menuitem", name=re.compile("^Device value")).click()
        dialog = user.get_by_role("dialog")
        dialog.get_by_role("textbox", name="Name").fill("e2e own alert")
        dialog.get_by_role("textbox", name="Message").fill("e2e")
        report(dialog.get_by_text("You get the notification").count() == 1 and dialog.get_by_role("radio").count() == 0,
               "a plain user can notify only themselves (no recipient picker)")
        dialog.get_by_role("combobox", name="Action").click()
        user.get_by_role("option", name="Set a device").click()
        dialog.get_by_role("combobox", name="Device").last.click()
        options = user.get_by_role("option").all_inner_texts()
        devices_offered = [option for option in options if option != "Home (mock)"]  # the location heading
        # The devices of the user's own location (whatever was added there, a real device too) and nothing else.
        own = {device["name"] for device in next(e for e in app.api_state()["edges"] if e["id"] == MOCK_TARGET)["devices"]}
        report(devices_offered and all(option in own for option in devices_offered),
               f"only their own controllable devices can be picked for an action ({', '.join(options)})")
        user.keyboard.press("Escape")
        dialog.get_by_role("combobox", name="Action").click()
        user.get_by_role("option", name="Send a notification").click()
        dialog.get_by_role("textbox", name="Message").fill("e2e")
        dialog.get_by_role("button", name="Save").click()
        expect(user.get_by_role("region", name="e2e own alert", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        own = user.request.get(base + "/api/automations").json()["automations"]
        seen_by_admin = admin.request.get(base + "/api/automations").json()["automations"]
        report([item["name"] for item in own] == ["e2e own alert"]
               and any(item["name"] == "e2e own alert" and item["owner_name"] == name for item in seen_by_admin),
               "the user sees only their own; the admin sees it with its maker's name")
        refused = user.request.post(base + "/api/automations", data={
            "name": "e2e forbidden", "trigger": {"type": "time", "at": "07:00"},
            "actions": [{"type": "notify", "recipients": "admins", "message": "x"}]})
        report(refused.status == 400 and refused.json().get("code") == "invalid_recipients",
               f"the central refuses notifying another user ({refused.status})")
        refused = user.request.post(base + "/api/automations", data={
            "name": "e2e forbidden", "trigger": {"type": "time", "at": "07:00"},
            "actions": [{"type": "device", "target": "edge-holiday-home", "device_id": ids[("edge-holiday-home", "Switch")],
                         "state": {"on": True}}]})
        report(refused.status == 400 and refused.json().get("code") == "invalid_device",
               f"the central refuses a device that is not theirs ({refused.status})")
        for item in own:
            user.request.post(base + "/api/automations/delete", data={"id": item["id"]})
        user.goto(base + "/#/")

        step("a layout for each user: the user rearranges, the admin's does not change")
        before = admin.request.get(base + "/api/state").json()
        admin_order = before["preferences"].get("device_order", {}).get("edge-home")
        lamp_key = "edge-home/" + ids[("edge-home", "Lamp")]
        admin_size = before.get("layout", {}).get(lamp_key)
        own_order = [ids[("edge-home", "Switch")], ids[("edge-home", "Lamp")]]
        user.request.post(base + "/api/preferences", data={"device_order": {"edge-home": own_order}})
        user.request.post(base + "/api/layout", data={"target": "edge-home", "device_id": ids[("edge-home", "Lamp")],
                                                      "size": "large"})
        mine = user.request.get(base + "/api/state").json()
        after = admin.request.get(base + "/api/state").json()
        report(mine["preferences"].get("device_order", {}).get("edge-home") == own_order
               and mine.get("layout", {}).get(lamp_key) == "large",
               "the user's order and widget size are saved for them")
        report(after["preferences"].get("device_order", {}).get("edge-home") == admin_order
               and after.get("layout", {}).get(lamp_key) == admin_size,
               "the admin's order and widget size are unchanged")

        step("giving the admin role, then deleting")
        admin.get_by_role("checkbox", name="Admin rights").click()
        expect(admin.get_by_role("checkbox", name="Admin rights")).to_be_checked(timeout=TIMEOUT_MS)
        expect(user.get_by_role("button", name=re.compile("^Admin page"))).to_be_visible(timeout=TIMEOUT_MS)
        report(region(user, "Holiday home (mock)").count() == 1, "with the admin role the user sees everything, the Admin button appeared")
        admin.get_by_role("checkbox", name="Admin rights").click()
        expect(admin.get_by_role("checkbox", name="Admin rights")).not_to_be_checked(timeout=TIMEOUT_MS)
        expect(user.get_by_role("button", name=re.compile("^Admin page"))).to_have_count(0, timeout=TIMEOUT_MS)
        admin.get_by_role("region", name="Delete user").get_by_role("button", name="Delete user").click()
        admin.get_by_role("dialog").get_by_role("button", name="Delete").click()
        expect(admin.get_by_role("list", name="Users")).to_be_visible(timeout=TIMEOUT_MS)
        report(admin.get_by_role("button", name=f"Edit access: {name}").count() == 0, "user deleted")
        user_id = None
        report(user.request.get(base + "/api/state").status == 401, "the deleted user's session ended")
        admin.goto(base + "/")
        expect(region(admin, "Holiday home (mock)")).to_be_visible(timeout=TIMEOUT_MS)
    finally:
        if user_id:
            admin.request.post(base + "/api/admin/users/delete", data={"user_id": user_id})
        context.close()


def check_ui(app, devices):
    """Menus, widget click, sizes, rename and delete, ordering, language, settings."""
    page = app.page
    by_name = {d.name: d for d in devices}
    switch = by_name["Holiday home (mock) / Switch"]
    lamp = by_name["Holiday home (mock) / Lamp"]

    # Location header: only the reachability dot.
    header = region(page, "Home (mock)").get_by_role("heading", name="Home (mock)").locator("xpath=..")
    report(header.get_by_role("img", name="Online").count() == 1 and "°C" not in header.inner_text(),
           "the location's header: only the reachability dot (no temperature)")

    # Controller full view: opened like a device's (icon in the card header); admins see the system data.
    step("the controller's full view: Holiday home (mock)")
    region(page, "Holiday home (mock)").get_by_role("button", name="Full view: Holiday home (mock)", exact=True).click()
    view = page.get_by_role("region", name="Holiday home (mock) – full view", exact=True)
    try:
        expect(view).to_be_visible(timeout=TIMEOUT_MS)
        expect(view.get_by_text("Software version", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        report(view.get_by_role("heading", name=re.compile(r"^Devices \(\d+\)$")).count() == 1,
               "the controller's full view: connection, system data (software version), device list")
        view.get_by_role("button", name="Full view: Lamp", exact=True).click()
        expect(lamp.full).to_be_visible(timeout=TIMEOUT_MS)
        page.get_by_role("button", name="Back", exact=True).click()
        expect(view).to_be_visible(timeout=TIMEOUT_MS)
        page.get_by_role("button", name="Back", exact=True).click()
        expect(region(page, "Holiday home (mock)")).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "the device's full view from the device list; Back to the controller, then to the overview")
    except AssertionError as error:
        report(False, f"the controller's full view did not work as expected: {error}")
        page.goto(app.url)
        expect(region(page, "Holiday home (mock)")).to_be_visible(timeout=TIMEOUT_MS)

    # Network map: the Cards/Map switch, nodes lead to the same full views; the choice is stored per user.
    step("network map: switching, nodes, full views")
    page.get_by_role("button", name="Map", exact=True).click()
    graph = page.get_by_role("region", name="Network map", exact=True)
    try:
        expect(graph).to_be_visible(timeout=TIMEOUT_MS)
        # A simulated controller is shown without "(mock)" on the map (its node is a flask).
        expect(graph.get_by_role("button", name="Full view: Holiday home", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        state = app.api_state()
        expected = sum(len(edge["devices"]) for edge in state["edges"])
        nodes = graph.get_by_role("button", name=re.compile(r"^Full view: ")).count()
        groups = len(state["edges"])
        # The central is a controller like the others (with its own devices); it stands in the middle.
        central = next((edge["name"] for edge in state["edges"] if edge.get("central")), None)
        report(nodes == expected + groups and central is not None
               and graph.get_by_role("button", name=f"Full view: {central}", exact=True).count() == 1,
               f"map: the central ({central}) is a controller too, {groups} controllers/groups and {expected} devices as nodes ({nodes} buttons)")
        report(wait_for(lambda: app.api_state().get("preferences", {}).get("overview_view") == "map"),
               "the chosen view (map) saved to the account")
        graph.get_by_role("button", name="Full view: Lamp", exact=True).first.click()
        expect(page.get_by_role("region", name="Lamp – full view", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        page.get_by_role("button", name="Back", exact=True).click()
        expect(graph).to_be_visible(timeout=TIMEOUT_MS)
        graph.get_by_role("button", name="Full view: Holiday home", exact=True).click()
        expect(page.get_by_role("region", name="Holiday home (mock) – full view", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        page.get_by_role("button", name="Back", exact=True).click()
        expect(graph).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "a device's and a controller's node opens its full view; Back to the map")
    except AssertionError as error:
        report(False, f"the network map did not work as expected: {str(error).splitlines()[0]}")
    page.get_by_role("button", name="Cards", exact=True).click()
    expect(region(page, "Holiday home (mock)")).to_be_visible(timeout=TIMEOUT_MS)
    report(wait_for(lambda: "overview_view" not in app.api_state().get("preferences", {})),
           "back to cards; as it is the default, the stored choice is deleted")

    # A switch has only the small widget, so its menu offers no size choice.
    switch.tile.get_by_role("button", name="Actions: Switch").click()
    items = menu_items(page)
    close_menu(page)
    report(items == ["Full view", "Settings", "Rename", "Tags and channels…", "Hand over to another controller…", "Delete"],
           f"the switch's menu: {items}")

    # Clicking the widget's empty area neither opens anything nor acts on the device; its name opens the full view
    # (a bigger target than the small icon, on a phone above all: 0.77), still without acting on it.
    before = switch.state()
    box = switch.tile.bounding_box()
    page.mouse.click(box["x"] + 12, box["y"] + box["height"] - 12)
    page.wait_for_timeout(800)
    report(switch.full.count() == 0 and switch.state() == before,
           "a click on the widget's empty area: nothing opens, the device's state does not change")
    switch.tile.get_by_test_id("widget-name").click()
    try:
        expect(switch.full).to_be_visible(timeout=TIMEOUT_MS)
        report(switch.state() == before, "a click on the widget's name: the full view opens, the device's state does not change")
        page.get_by_role("button", name="Back", exact=True).click()
        expect(region(page, switch.location)).to_be_visible(timeout=TIMEOUT_MS)
    except AssertionError:
        report(False, "a click on the widget's name: the full view did not open")

    # Lamp (an LED strip): medium by default, with the switch and the quick colours (no brightness: that is in the
    # large tile and the full view); small drops the colours; the choice is stored by the central.
    key = "edge-holiday-home/" + ids[("edge-holiday-home", "Lamp")]
    slider = lamp.tile.get_by_role("button", name="Colour: #ff0000", exact=True)
    report(slider.count() == 1 and lamp.tile.get_by_role("slider").count() == 0,
           "the lamp's (LED strip) default size is medium: switch and colour buttons, no brightness")
    lamp.tile.get_by_role("button", name="Actions: Lamp").click()
    sizes = menu_items(page)
    page.get_by_role("menuitem", name=re.compile("^Small")).click()
    try:
        expect(slider).to_have_count(0, timeout=TIMEOUT_MS)
        report(wait_for(lambda: app.api_state().get("layout", {}).get(key) == "small"),
               f"the lamp's menu {sizes}; Small size: no colour buttons, the central stored it")
    except AssertionError:
        report(False, "the lamp's change to the Small size did not show")
    lamp.tile.get_by_role("button", name="Actions: Lamp").click()
    page.get_by_role("menuitem", name=re.compile("^Medium")).click()
    try:
        expect(slider).to_be_visible(timeout=TIMEOUT_MS)
        report(wait_for(lambda: key not in app.api_state().get("layout", {})),
               "back to the default (medium) size, the stored choice deleted")
    except AssertionError:
        report(False, "the lamp's change back to the medium size failed")
    expect(page.locator(".MuiModal-root")).to_have_count(0, timeout=TIMEOUT_MS)

    # Rename: a device of a fixed controller is an ordinary device; renamed and back. Delete: asked, then cancelled
    # (the starting devices are added only once).
    switch.tile.get_by_role("button", name="Actions: Switch").click()
    page.get_by_role("menuitem", name="Rename").click()
    page.get_by_role("dialog").get_by_role("textbox").fill("E2E switch")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    renamed = region(page, "Holiday home (mock)").get_by_role("group", name="E2E switch", exact=True)
    try:
        expect(renamed).to_be_visible(timeout=TIMEOUT_MS)
        renamed.get_by_role("button", name="Actions: E2E switch").click()
        page.get_by_role("menuitem", name="Rename").click()
        page.get_by_role("dialog").get_by_role("textbox").fill("Switch")
        page.get_by_role("dialog").get_by_role("button", name="Save").click()
        expect(switch.tile).to_be_visible(timeout=TIMEOUT_MS)
        report(app.api_device("edge-holiday-home", "Switch")["id"] == ids[("edge-holiday-home", "Switch")],
               "renaming: the name changes on the widget and in the central, then back")
    except AssertionError as error:
        report(False, f"renaming failed ({str(error).splitlines()[0]})")
        if page.get_by_role("dialog").count():
            page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    expect(page.locator(".MuiModal-root")).to_have_count(0, timeout=TIMEOUT_MS)
    switch.tile.get_by_role("button", name="Actions: Switch").click()
    page.get_by_role("menuitem", name="Delete").click()
    dialog = page.get_by_role("dialog")
    report(dialog.get_by_role("button", name="Delete").count() == 1, "deleting: it asks for a confirmation")
    dialog.get_by_role("button", name="Cancel").click()
    expect(page.locator(".MuiModal-root")).to_have_count(0, timeout=TIMEOUT_MS)
    report(switch.tile.count() == 1, "deleting cancelled: the device stayed")

    # Ordering with the keyboard (the same sortable also handles mouse and touch), then restored.
    prefs = app.api_state().get("preferences", {})
    # The checks start from the default order (online locations first, the Holiday home right before Home).
    post_preferences(app, {"device_order": None, "location_order": None})
    wait_for(lambda: not app.api_state().get("preferences", {}).get("location_order")
             and not app.api_state().get("preferences", {}).get("device_order"))
    # The editor starts from what the page shows: wait until the reset order has arrived there too.
    expect(region(page, "Holiday home (mock)").get_by_role("group").first).to_have_accessible_name("Lamp", timeout=TIMEOUT_MS)
    page.get_by_role("button", name="Edit layout").click()
    expect(page.get_by_role("button", name="Done")).to_be_visible(timeout=TIMEOUT_MS)
    # The switch (small) moves before the lamp (a medium LED strip).
    handle = region(page, "Holiday home (mock)").get_by_role("button", name="Move: Switch", exact=True)
    # The keyboard drag measures positions: let scrolling settle before it starts.
    handle.scroll_into_view_if_needed()
    page.wait_for_timeout(400)
    handle.focus()
    for key_name in ("Space", "ArrowLeft", "Space"):
        page.keyboard.press(key_name)
        page.wait_for_timeout(300)
    device_order = lambda: app.api_state().get("preferences", {}).get("device_order", {}).get("edge-holiday-home") or []
    report(wait_for(lambda: device_order()[:1] == [ids[("edge-holiday-home", "Switch")]]),
           f"widget moved with the keyboard: the Holiday home's order {device_order()}")
    page.get_by_role("button", name="Move location: Holiday home (mock)").focus()
    for key_name in ("Space", "ArrowDown", "Space"):
        page.keyboard.press(key_name)
        page.wait_for_timeout(300)
    location_order = lambda: app.api_state().get("preferences", {}).get("location_order") or []
    def moved_after_home():
        # Down past Home (the tallest location): right after it, or past the next one too where one follows it
        # (the throwaway stack has the central's location last; the drag lands by the measured positions).
        order = location_order()
        return "edge-home" in order and "edge-holiday-home" in order and order.index("edge-holiday-home") > order.index("edge-home")
    report(wait_for(moved_after_home),
           f"location moved with the keyboard: {location_order()}")
    page.get_by_role("button", name="Done").click()
    post_preferences(app, {"device_order": None, "location_order": prefs.get("location_order")})
    if prefs.get("device_order"):
        post_preferences(app, {"device_order": prefs["device_order"]})
    current = lambda: app.api_state().get("preferences", {})
    report(wait_for(lambda: current().get("device_order") == prefs.get("device_order")
                    and current().get("location_order") == prefs.get("location_order")), "the order put back to the first one")

    # Language: Hungarian and back; the account stores it.
    page.get_by_role("button", name=re.compile("^Account: ")).first.click()  # the dev account, or the own stack's
    page.get_by_role("menuitem", name="Magyar").click()
    try:
        expect(page.get_by_role("heading", name="Áttekintés", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        stored = wait_for(lambda: current().get("language") == "hu")
        report(stored and page.get_by_role("button", name="Műveletek: Switch").count() >= 1,
               "language switched to Hungarian: the UI is Hungarian, the account stored it")
    except AssertionError:
        report(False, "the switch to Hungarian did not show")
    page.get_by_role("button", name=re.compile("^Fiók: ")).first.click()
    page.get_by_role("menuitem", name="English").click()
    expect(page.get_by_role("heading", name="Overview", exact=True)).to_be_visible(timeout=TIMEOUT_MS)

    # Account settings page (no placeholder sections; the sun location for the admin).
    page.get_by_role("button", name=re.compile("^Account: ")).first.click()  # the dev account, or the own stack's
    page.get_by_role("menuitem", name="Settings").click()
    try:
        expect(page.get_by_role("heading", name="Account settings")).to_be_visible(timeout=TIMEOUT_MS)
        report(page.get_by_text("Coming soon").count() == 0, "account settings page: no section that does not work (“Coming soon”)")
        expect(page.get_by_role("region", name="Location for sunrise and sunset")).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "account settings page: the place for sunrise / sunset can be set here")
    except AssertionError:
        report(False, "the account settings page did not open")
    page.get_by_role("button", name="Back to the overview").click()
    expect(region(page, "Home (mock)")).to_be_visible(timeout=TIMEOUT_MS)


def check_tags(app):
    """Tags: an admin gives two devices on two controllers the same tag (one from the menu's dialog, one over the
    API); the tag bar filters the overview to them and switches them off and on together; the tags go again."""
    page, base = app.page, app.url.rstrip("/")
    tag = "E2E tag"
    lamp = region(page, "Holiday home (mock)").get_by_role("group", name="Lamp", exact=True)
    lamp.get_by_role("button", name="Actions: Lamp").click()
    page.get_by_role("menuitem", name="Tags and channels…").click()
    dialog = page.get_by_role("dialog")
    field = dialog.get_by_role("combobox", name="Tags")
    field.fill(tag)
    field.press("Enter")
    dialog.get_by_role("button", name="Save").click()
    expect(page.locator(".MuiModal-root")).to_have_count(0, timeout=TIMEOUT_MS)
    report(wait_for(lambda: app.api_device("edge-holiday-home", "Lamp").get("tags") == [tag]),
           "tag: the lamp got it from the menu's dialog, the central stored it")
    switch_id = ids[("edge-home", "Switch")]
    originals = {("edge-holiday-home", ids[("edge-holiday-home", "Lamp")]): app.api_device("edge-holiday-home", "Lamp")["on"],
                 ("edge-home", switch_id): app.api_device("edge-home", "Switch")["on"]}
    saved = page.request.post(base + "/api/devices/labels", data={"target": "edge-home", "device_id": switch_id,
                                                                 "channels": [{"channel": 1, "tags": ["e2e TAG"]}]})
    report(saved.ok, f"tag: the other controller's switch got it through the API (upper and lower case do not matter) ({saved.status})")
    bar = page.get_by_role("navigation", name="Tags")
    try:
        expect(bar.get_by_role("button", name=tag, exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        bar.get_by_role("button", name=tag, exact=True).click()
        expect(bar).to_contain_text("2 devices", timeout=TIMEOUT_MS)
        shown = region(page, "Holiday home (mock)").get_by_role("group").count() + region(page, "Home (mock)").get_by_role("group").count()
        report(shown == 2, f"tag filter: only the tag's 2 devices show, from two controllers ({shown})")
        for on in (False, True):
            bar.get_by_role("button", name="All on" if on else "All off").click()
            done = wait_for(lambda o=on: app.api_device("edge-holiday-home", "Lamp")["on"] is o
                            and app.api_device("edge-home", "Switch")["on"] is o, TIMEOUT_MS / 1000)
            report(done, f"tag: “All {'on' if on else 'off'}” switched both devices {'on' if on else 'off'}")
        # A scene by tag, then the public API by tag (with a personal token): both switch the tagged devices.
        scene = page.request.post(base + "/api/scenes", data={"name": "e2e tag scene", "shared": True, "actions": [
            {"type": "tag", "tag": tag, "state": {"on": False}}]}).json().get("id")
        ran = page.request.post(base + "/api/scenes/run", data={"id": scene}).json()
        report(ran.get("ok") and wait_for(lambda: app.api_device("edge-holiday-home", "Lamp")["on"] is False
                                          and app.api_device("edge-home", "Switch")["on"] is False, TIMEOUT_MS / 1000),
               f"scene for a tag: it switched off both of the tag's devices ({len(ran.get('results', []))} results)")
        page.request.post(base + "/api/scenes/delete", data={"id": scene})
        created = page.request.post(base + "/api/account/tokens/create", data={"name": "e2e tag", "scope": "control"}).json()
        headers = {"Authorization": "Bearer " + created["token"]}
        listed = page.request.get(base + "/api/v1/tags", headers=headers).json()
        entry = next((item for item in listed.get("tags", []) if item["tag"].casefold() == tag.casefold()), {})
        switched = page.request.post(base + "/api/v1/tags/" + tag.replace(" ", "%20"), headers=headers, data={"on": True}).json()
        report(len(entry.get("devices", [])) == 2 and switched.get("ok") and wait_for(
            lambda: app.api_device("edge-holiday-home", "Lamp")["on"] is True and app.api_device("edge-home", "Switch")["on"] is True,
            TIMEOUT_MS / 1000), "API v1: the tag's devices listed, and the tag switched on with one call")
        page.request.post(base + "/api/account/tokens/revoke", data={"id": created["record"]["id"]})
        bar.get_by_role("button", name="All", exact=True).click()
        expect(region(page, "Home (mock)").get_by_role("group", name="Living room TV", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
        report(True, "tag filter off: every device shows again")
    except AssertionError as error:
        report(False, f"the tag bar did not work as expected ({str(error).splitlines()[0]})")
    finally:
        for (target, device_id), on in originals.items():
            page.request.post(base + "/api/devices/labels", data={"target": target, "device_id": device_id,
                                                                 "channels": [{"channel": 1, "tags": []}]})
            page.request.post(base + "/api/command", data={"target": target, "device_id": device_id, "on": on})
        wait_for(lambda: app.api_device("edge-holiday-home", "Lamp")["on"] is originals[("edge-holiday-home", ids[("edge-holiday-home", "Lamp")])])
    report(wait_for(lambda: not app.api_device("edge-holiday-home", "Lamp").get("tags")), "tags removed")


def check_weather(app):
    """The weather station (an Ecowitt gateway's mock): readings only, no controls; the full view by channel; its
    history is weather data, kept by the controller."""
    page, base = app.page, app.url.rstrip("/")
    station = app.api_device("edge-home", "Weather station")
    readings = station.get("readings") or {}
    report(station.get("driver") == "ecowitt" and isinstance(readings.get("temperature_c"), (int, float)),
           f"weather station: Ecowitt mock, readings in the heartbeat ({readings.get('temperature_c')} °C)")
    tile = region(page, "Home (mock)").get_by_role("group", name="Weather station", exact=True)
    controls = tile.get_by_role("checkbox").count() + tile.get_by_role("slider").count()
    report(controls == 0 and "°C" in tile.inner_text(), "the weather station's widget: temperature, no control")
    tile.get_by_role("button", name="Full view: Weather station").click()
    full = page.get_by_role("region", name="Weather station – full view")
    try:
        expect(full).to_be_visible(timeout=TIMEOUT_MS)
        text = full.inner_text()
        missing = [word for word in ("Outdoor", "Indoor", "Pressure", "Wind direction") if word not in text]
        # Read only: nothing to press or set (since 0.86.0 the panels say it, no "read only" line).
        controls = full.get_by_role("checkbox").count() + full.get_by_role("slider").count() + full.get_by_role("switch").count()
        report(not missing and controls == 0,
               f"the weather's full view: outdoor and indoor, every reading, read-only (missing: {missing}, controls: {controls})")
    except AssertionError:
        report(False, "the weather's full view did not open")
    page.get_by_role("button", name="Back", exact=True).click()
    expect(region(page, "Home (mock)")).to_be_visible(timeout=TIMEOUT_MS)
    response = page.request.get(base + "/api/analytics?" + urlencode({"target": "edge-home", "device_id": station["id"],
                                                                     "range": "24h"}))
    body = response.json() if response.ok else {}
    report(body.get("kind") == "weather_station" and body.get("stats", {}).get("temperature_avg") is not None,
           f"weather analytics: the controller stores it ({body.get('stats', {}).get('temperature_avg')} °C on average)")


def check_api(app):
    """The API page: the whole API's description in Scalar, a simulated lamp's own description chosen from the list,
    and one of its examples sent from Scalar (the lamp's current brightness: nothing changes) and answered. The page
    reaches nothing but the central."""
    page, base = app.page, app.url.rstrip("/")
    hosts, answers = set(), []
    on_request = lambda request: hosts.add(request.url.split("/")[2])  # noqa: E731
    on_response = lambda response: "/api/v1/devices/" in response.url and response.request.method == "POST" \
        and answers.append(response.status)  # noqa: E731
    page.on("request", on_request)
    page.on("response", on_response)
    try:
        page.goto(base + "/#/api")
        frame = page.frame_locator("[data-testid=api-frame]")
        try:
            expect(frame.get_by_role("heading", name="Perecix Home API")).to_be_visible(timeout=TIMEOUT_MS)
            report(True, "API page: the whole API's description in Scalar")
        except AssertionError:
            report(False, "API page: the whole API's description did not show")
            return
        page.get_by_role("combobox", name="Description").click()
        page.get_by_role("option", name="Lamp · Home (mock)").first.click()
        try:
            expect(frame.get_by_role("heading", name="Lamp – Perecix Home API")).to_be_visible(timeout=TIMEOUT_MS)
            report("#/api/" in page.evaluate("location.hash"), "API page: the Lamp's own description")
        except AssertionError:
            report(False, "API page: the Lamp's own description did not show")
            return
        frame.get_by_text("Lamp: light", exact=True).first.click()
        frame.get_by_role("button", name="Test Request").last.click()
        frame.get_by_role("button", name="Send").first.click()
        for _ in range(25):  # the page's own wait: the answer event is delivered while Playwright runs
            if answers:
                break
            page.wait_for_timeout(200)
        report(bool(answers) and 200 <= answers[-1] < 300, f"API page: the answer to a request sent from Scalar {answers[-1] if answers else 'none'}")
        own = base.split("/")[2]
        report(hosts <= {own}, "API page: it called the central's address only" + ("" if hosts <= {own} else f" (others too: {sorted(hosts - {own})})"))
    finally:
        page.remove_listener("request", on_request)
        page.remove_listener("response", on_response)
        page.goto(base + "/")  # back to the overview for the next checks
        expect(region(page, "Home (mock)")).to_be_visible(timeout=TIMEOUT_MS)


def check_screens(app):
    """A Screen of the user's own: made, a device added in the editor, shown in kiosk mode, deleted."""
    page, base = app.page, app.url.rstrip("/")
    # What an earlier, broken run may have left.
    for item in page.request.get(base + "/api/screens").json()["screens"]:
        if item["name"] == "E2E panel":
            page.request.post(base + "/api/screens/delete", data={"id": item["id"]})
    page.goto(base + "/#/screens")
    page.get_by_role("button", name="New Screen").click()
    page.get_by_label("Name").fill("E2E panel")
    page.get_by_role("button", name="Save").click()
    try:
        # Every simulated controller has a "Lamp": Home's, from its own group in the device list.
        devices = page.locator("ul").filter(has=page.get_by_text("Home (mock)", exact=True))
        devices.get_by_role("button", name="Add Lamp").first.click(timeout=TIMEOUT_MS)
    except Exception:
        report(False, "screen editor: the Lamp cannot be added")
        return
    page.get_by_role("button", name="Save").click()  # nothing is saved before this
    wait_for(lambda: any(item["tiles"] for item in page.request.get(base + "/api/screens").json()["screens"]
                         if item["name"] == "E2E panel"), 5)
    listed = page.request.get(base + "/api/screens").json()["screens"]
    screen = next((item for item in listed if item["name"] == "E2E panel"), None)
    report(bool(screen and screen["tiles"] and screen["tiles"][0]["allowed"]), "screen: the Lamp's tile saved")
    page.get_by_role("button", name="Back").first.click()  # saved: no question
    page.get_by_role("button", name="Open E2E panel full screen").click()
    board = page.get_by_role("region", name="E2E panel Screen")
    try:
        expect(board.get_by_role("group", name="Lamp")).to_be_visible(timeout=TIMEOUT_MS)
        report(page.get_by_role("banner").count() == 0, "screen in kiosk mode: the Lamp's tile, without a header")
    except AssertionError:
        report(False, "the screen's kiosk view does not show the Lamp")
    page.keyboard.press("Escape")
    if screen:
        page.request.post(base + "/api/screens/delete", data={"id": screen["id"]})
    page.goto(base + "/")
    expect(region(page, "Home (mock)")).to_be_visible(timeout=TIMEOUT_MS)


def check_speaker(app):
    """The Cast speaker (the driver's TLS mock): what plays on its tile, the doorbell from the full view."""
    page = app.page
    speaker = app.api_device("edge-home", "Living room speaker")
    media = ((speaker.get("channels") or [{}])[0].get("capabilities") or [{}])[0].get("state") or {}
    report(speaker.get("driver") == "cast" and speaker.get("kind") == "media_player" and media.get("title"),
           f"speaker: Cast mock, what plays is in the heartbeat ({media.get('title')})")
    tile = region(page, "Home (mock)").get_by_role("group", name="Living room speaker", exact=True)
    tile.get_by_role("button", name="Full view: Living room speaker").click()
    full = page.get_by_role("region", name="Living room speaker – full view")
    try:
        expect(full).to_be_visible(timeout=TIMEOUT_MS)
        full.get_by_role("button", name="Doorbell", exact=True).click()
        rang = wait_for(lambda: (((app.api_device("edge-home", "Living room speaker").get("channels") or [{}])[0]
                                  .get("capabilities") or [{}])[0].get("state") or {}).get("title") == "Doorbell", 10)
        report(rang, "speaker: the Chime button plays the controller's own sound")
    except AssertionError:
        report(False, "the speaker's full view did not open")
    page.get_by_role("button", name="Back", exact=True).click()
    expect(region(page, "Home (mock)")).to_be_visible(timeout=TIMEOUT_MS)



def run_full(app, args, browser, original_language, original_view):
    """The full run: every device, every feature (only when the owner asks for it)."""
    devices = [Device(app, *spec) for spec in DEVICES]
    for device in devices:
        count = device.tile.count()
        if count != 1:
            report(False, f"{device.name}: {count} widgets found (there should be 1)")
    devices = [d for d in devices if d.tile.count() == 1]
    initial = {d.name: d.state() for d in devices}

    step("UI: sizes, menus, clicks, full views")
    check_ui(app, devices)
    check_analytics(app, devices)
    check_weather(app)
    check_speaker(app)
    check_screens(app)
    check_api(app)
    check_tags(app)
    step("device settings: local controller, saving, actions, TV")
    check_settings(app, devices)
    step("the drivers' mocks: Tuya socket, LED strip, Shelly 2PM, Android TV added as an admin, controlled, deleted")
    check_driver_mocks(app)
    check_simulated_network(app)
    check_pair_machine(app)
    check_satellites(app)
    check_home_update(app)
    step("accounts: registration, access request, approval, notifications, admin page")
    step("scenes and automations")
    check_automations(app)
    check_accounts(app, browser)
    run_devices(app, devices)

    step("comparing the final state with the first one (by the central's API)")
    for device in devices:
        now = device.state()
        report(now == initial[device.name],
               f"{device.name}: final state = first state "
               f"({'on' if now[0] else 'off'}{f', {now[1]}%' if now[1] is not None else ''})")
    post_preferences(app, {"language": original_language, "overview_view": original_view})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=None,
                        help="a running Perecix Home (the dev stack: http://127.0.0.1:8795/); without it, an own throwaway one")
    parser.add_argument("--keep", action="store_true", help="the own stack's folder stays (its logs, for a look)")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--slow", type=int, default=0, help="ms between the browser's steps (to watch it)")
    parser.add_argument("--quick", action="store_true",
                        help="the quick smoke (every change, at most 30 s): sign-in, the overview, one switched simulated "
                             "plug, and the simulated models of --models; the full run (no --quick) only when asked")
    parser.add_argument("--wait", action="store_true",
                        help="--quick: wait out the long steps too (a recording's end), as the full run does")
    parser.add_argument("--models", nargs="*", default=[],
                        help="--quick: the simulated models being worked on (their names, as MOCK_DEVICES has them)")
    args = parser.parse_args()
    global QUICK
    QUICK = args.quick and not args.wait
    if args.quick:
        unknown = [model for model in args.models if model not in {spec[1] for spec in MOCK_DEVICES} | {SIMNET, API_PAGE, PAIR_MACHINE, ASSISTANT, AI_PHONE, AI_CHAT, VOICE, SATELLITE, HOME_UPDATE}]
        if unknown:
            print("unknown model: %s (known: %s)" % (", ".join(unknown), "; ".join(spec[1] for spec in MOCK_DEVICES)))
            return 2
    if args.url is None:
        from e2e_stack import OwnStack
        with OwnStack(keep=args.keep, log=step) as stack:
            global LOGS, CENTRAL_LOG, LOG_NAMES
            LOGS, CENTRAL_LOG = stack.logs, "edge-dev"  # each controller's own log; edge-dev runs the central
            LOG_NAMES = (CENTRAL_LOG, "edge-holiday-home", "edge-home")
            args.url = stack.url
            global OWN_STACK
            OWN_STACK = stack.password
            return run(args, stack.user, stack.password)
    user = os.environ.get("GEORGE_HOME_USER", "dev@george-home.local")
    password = os.environ.get("GEORGE_HOME_PASSWORD") or getpass.getpass("Dev password: ")
    return run(args, user, password)


def run(args, user, password):

    missing = [n for n in LOG_NAMES if not (LOGS / f"{n}.log").exists()]
    report(not missing, "the log files are there" + (f" (missing: {', '.join(missing)})" if missing else ""))
    # On a UI build older than its sources the checks try yesterday's UI (a new text "missing", a fix that "works").
    from ui_build import stale
    old_build = stale()
    report(old_build is None, "the UI's build is fresh" if old_build is None else old_build)
    offsets = log_offsets()

    console_errors = []
    with sync_playwright() as pw:
        step(f"starting Chrome ({'headless' if args.headless else 'a visible window'})")
        # A fake microphone (a camera's talk-back is tried) that asks nobody for leave.
        browser = pw.chromium.launch(channel="chrome", headless=args.headless, slow_mo=args.slow,
                                     args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
        # English labels before signing in too, whatever the machine's own language is.
        page = browser.new_page(viewport={"width": 1280, "height": 900}, locale="en-GB")
        page.add_init_script(FAKE_MICROPHONE)
        SHOT_PAGES.append(page)
        # Failed requests are checked via responses (with URL), so the generic
        # "Failed to load resource" console line is skipped here.
        page.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource")
                and console_errors.append(m.text))
        page.on("pageerror", lambda e: console_errors.append(str(e)))
        logged_in = []

        def on_response(response):
            path = "/" + response.url.split("://", 1)[-1].split("/", 1)[-1]
            expected = (path == "/favicon.ico" and response.status == 404) or (
                path == "/api/state" and response.status == 401 and not logged_in) or (
                # Renaming/deleting a fixed mock is refused on purpose (checked in check_ui).
                path in ("/api/devices/settings", "/api/devices/delete") and response.status == 403)
            if not expected and any(response.status == status and path.startswith(prefix)
                                    for status, prefix in refused_paths):
                expected = True
            if not expected and (response.status, path) in refusals:
                refusals.remove((response.status, path))
                expected = True
            if response.status >= 400 and not expected:
                console_errors.append(f"HTTP {response.status} {path}")
            if path == "/api/login" and response.ok:
                logged_in.append(True)

        page.on("response", on_response)
        try:
            step(f"opening the page: {args.url}")
            page.goto(args.url)
            page.get_by_role("textbox", name="Email", exact=True).fill(user)
            page.get_by_role("textbox", name="Password", exact=True).fill(password)
            page.get_by_role("button", name="Sign in").click()
            try:
                expect(page.get_by_role("heading", name="Overview", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
                # The checks start from the card view; the account's own choice is restored at the end.
                original_view = page.request.get(args.url.rstrip("/") + "/api/state").json().get("preferences", {}).get("overview_view")
                if original_view == "map":
                    page.get_by_role("button", name="Cards", exact=True).click()
                expect(region(page, "Holiday home (mock)")).to_be_visible(timeout=TIMEOUT_MS)
                report(True, "signed in, the overview loaded")
            except AssertionError:
                report(False, "signing in failed or the overview did not load")
                return

            app = App(page, args.url)
            # Real email sending is paused while the test runs (the notifications go to the mock mailbox only).
            held = page.request.post(args.url.rstrip("/") + "/api/admin/mail/hold", data={"minutes": 20})
            report(held.ok and held.json().get("held_until"), f"sending real email paused for the test ({held.status})")
            if not held.ok:
                return
            # The checks use the English labels; the account's language is restored at the end.
            original_language = app.api_state().get("preferences", {}).get("language")
            post_preferences(app, {"language": "en"})
            expect(page.get_by_role("heading", name="Overview", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
            for edge in app.api_state()["edges"]:
                for item in edge["devices"]:
                    ids[(edge["id"], item["name"])] = item["id"]
            if args.quick:
                # The quick smoke: one simulated plug switched (the system works end to end), then the models being
                # worked on, each with its own smoke.
                wanted = ["Tuya Wi-Fi smart plug (generic)", *args.models]
                step("quick smoke: " + ", ".join(dict.fromkeys(wanted)))
                check_driver_mocks(app, [spec for spec in MOCK_DEVICES if spec[1] in wanted], assistant=ASSISTANT in wanted,
                                   phone=AI_PHONE in wanted, chat=AI_CHAT in wanted, voice=VOICE in wanted)
                if SIMNET in wanted:
                    check_simulated_network(app)
                if API_PAGE in wanted:
                    check_api(app)
                if PAIR_MACHINE in wanted:
                    check_pair_machine(app)
                if SATELLITE in wanted:
                    check_satellites(app)
                if HOME_UPDATE in wanted:
                    check_home_update(app)
                post_preferences(app, {"language": original_language, "overview_view": original_view})
            else:
                run_full(app, args, browser, original_language, original_view)
        except Error as error:
            report(False, f"browser error: {str(error).splitlines()[0]}")
        finally:
            if logged_in:
                try:
                    resumed = page.request.post(args.url.rstrip("/") + "/api/admin/mail/hold", data={"minutes": 0})
                    report(resumed.ok, f"sending real email turned on again ({resumed.status})")
                except Error as error:
                    report(False, f"turning real email on again failed: {error} (it comes back by itself after 20 minutes)")
            browser.close()

    report(not console_errors, "no errors in the browser's console and the HTTP answers"
           + (f" ({len(console_errors)} errors: {console_errors[:3]})" if console_errors else ""))

    step(f"checking the logs ({len(expected_edge)} edge steps)")
    deadline = time.monotonic() + 5
    while True:
        logs = new_log_text(offsets)
        missing = [(log, dev, action) for log, dev, action in expected_edge
                   if not re.search(rf"\] {re.escape(dev)} -> {re.escape(action)} \(\S+\) executed", logs[log])]
        if not missing or time.monotonic() > deadline:
            break
        time.sleep(0.3)
    report(not missing, f"edge logs: all {len(expected_edge)} steps 'executed'"
           + (f" (missing: {missing[:3]})" if missing else ""))
    failed = re.findall(r"\] (\S+) -> (.+?) \(\S+\) failed", logs["edge-holiday-home"] + logs["edge-home"])
    report(not failed, "edge logs: no 'failed' command" + (f" ({failed})" if failed else ""))
    bad = [n for n, text in logs.items() if "Traceback" in text]
    report(not bad, "no Traceback in the logs" + (f" (van: {', '.join(bad)})" if bad else ""))
    for name in bad:  # the first one, for whoever reads the run
        text = logs[name]
        start = text.index("Traceback")
        print("\n".join(text[max(0, start - 300):start + 2500].splitlines()[:40]))


if __name__ == "__main__":
    code = main()
    if code:  # it did not run (e.g. an unknown model name): never "OK"
        sys.exit(code)
    progress(last=True)
    print()
    if failures:
        print(f"RESULT: FAILED ({len(failures)} failed checks)")
        sys.exit(1)
    print(f"RESULT: OK ({time.monotonic() - started:.1f}s)")
