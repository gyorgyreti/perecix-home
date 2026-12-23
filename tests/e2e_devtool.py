"""E2E of the Dev Tool (the contributors' web UI): the repository's drivers in its live preview (#/local/<id>), each
loaded in the browser's Python (Pyodide) and run on its own mock, as a contributor sees it; and the integration
editor (#/editor): a new integration from the wizard, editing and saving, a Python error, the zip both ways, a
repository driver passing the check.

    python tests/e2e_devtool.py [--headless] [--slow 400] [--drivers tuya,triones,...] [--only live|editor]

Starts the Dev Tool's dev server (npm run dev:devtool, port 5180) when it is not running, and stops it at the end.
A first try of the idea (CLAUDE.md: the full e2e covers the Dev Tool too, per model); one check per driver for now.
"""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:5180/"
PYTHON_LOAD_MS = 180_000  # the first Pyodide load (its files from the dev server)
TIMEOUT_MS = 20_000

# Every driver of the repository (a folder with a manifest), every model of its models.json: picked in the
# playground's model list, its tile shows it, and one of its features is tried on its mock (the first control that
# the driver accepts: a switch or a button on the tile, else one in the full view). Some drivers also show a
# Hungarian label of their own (from strings.hu.json).
HU_LABELS = {"itag": "Hatótávon belül"}
TRY_MS = 4_000  # how long a control's command may take to be "elfogadva" (accepted) before the next is tried
HEADER_BUTTONS = re.compile(r"^(Teljes nézet|Műveletek|Szimulált vezérlő|Vissza|Bezárás)")


def repository_drivers():
    return [folder.name for folder in sorted((ROOT / "drivers").iterdir()) if (folder / "manifest.json").exists()]


def models_of(driver_id):
    """[(model name, how the UI names it in Hungarian)] of a driver's models.json."""
    folder = ROOT / "drivers" / driver_id
    names = [model["name"] for model in json.loads((folder / "models.json").read_text(encoding="utf-8"))["models"]]
    strings = folder / "strings.hu.json"
    hungarian = (json.loads(strings.read_text(encoding="utf-8")).get("models") or {}) if strings.exists() else {}
    return [(name, hungarian.get(name) or name) for name in names]


results = []


def report(ok, text):
    results.append((ok, text))
    print(("  OK   " if ok else "  HIBA ") + text, flush=True)


def port_open(port):
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def start_server():
    """The Dev Tool's dev server, unless one already runs; returns the process to stop (or None)."""
    if port_open(5180):
        print("A Dev Tool szervere már fut (5180).", flush=True)
        return None
    print("A Dev Tool szerverének indítása (npm run dev:devtool)…", flush=True)
    process = subprocess.Popen("npm run dev:devtool", cwd=ROOT, shell=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        if port_open(5180):
            return process
        time.sleep(0.5)
    stop_server(process)
    raise SystemExit("A Dev Tool szervere nem indult el 60 s alatt.")


def stop_server(process):
    if process is None:
        return
    if os.name == "nt":  # npm -> node -> vite: the whole tree
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        process.terminate()


def check_list(page, ids):
    page.goto(URL + "#/docs/start")
    page.get_by_role("button", name="Saját gépen", exact=True).click()  # the header's way there (dev server only)
    expect(page).to_have_url(re.compile(r"#/local$"), timeout=TIMEOUT_MS)
    report(True, "fejléc: a „Saját gépen” gomb a #/local oldalra visz")
    for driver_id in ids:
        locator = page.get_by_text(f"drivers/{driver_id}/", exact=True)
        try:
            expect(locator).to_be_visible(timeout=TIMEOUT_MS)
            report(True, f"lista: drivers/{driver_id}/ látszik")
        except AssertionError:
            report(False, f"lista: drivers/{driver_id}/ nem látszik")


def first_switch(scope):
    switch = scope.get_by_role("switch").first
    return switch if switch.count() else scope.locator("input[type=checkbox]").first


def log_text(page):
    return page.locator("pre").first.inner_text()


def try_controls(page, scope, controls, where):
    """Clicks the controls one after the other until the driver answers one (accepted, or refused with its reason,
    e.g. a sleeping device); -> its answer, or None. The log keeps its newest 50 lines on top: a new answer is a
    changed log whose first verdict line is new."""
    for control in controls:
        before = log_text(page)
        try:
            control.click(timeout=2_000)
        except Exception:  # noqa: BLE001 - hidden or disabled: the next one
            continue
        deadline = time.monotonic() + TRY_MS / 1000
        while time.monotonic() < deadline:
            now = log_text(page)
            if now != before:
                verdict = next((text for text in now.splitlines() if "elfogadva" in text or "elutasítva" in text), None)
                if verdict:
                    return f"{where}: {verdict[:130]}"
            page.wait_for_timeout(150)
    return None


def candidates(scope, full):
    """The controls a person would try: switches, then the buttons of a choice not chosen yet and the sliders (full view), then
    the other enabled buttons, never the tile's or the view's own (full view, actions, back)."""
    found = list(scope.get_by_role("switch").all()) + list(scope.locator("input[type=checkbox]").all())
    if full:
        found += list(scope.locator("button[aria-pressed=false]:not([disabled])").all())
        # A number setting (an inverter's export limit): a click in the middle of its slider sets that value.
        found += list(scope.locator(".MuiSlider-root:not(.Mui-disabled)").all())
    for button in scope.locator("button:not([disabled])").all():
        name = (button.get_attribute("aria-label") or button.inner_text() or "").strip()
        if not HEADER_BUTTONS.match(name) and button.get_attribute("aria-pressed") is None:
            found.append(button)
    return found[:12]


def check_model(page, driver_id, model, shown_name, several):
    if several:
        picker = page.get_by_label("Modell", exact=True)
        picker.click()
        page.get_by_role("option", name=model, exact=True).click()
    card = page.locator("section").filter(has_text="Szimulált vezérlő").first
    try:
        expect(card.get_by_text(shown_name, exact=True).first).to_be_visible(timeout=TIMEOUT_MS)
    except AssertionError:
        failure = page.locator(".MuiAlert-colorError").first
        detail = failure.inner_text()[:200] if failure.count() else card.inner_text()[:120]
        report(False, f"{driver_id} / {model}: a csempén nem ez a modell ({detail})")
        return
    controls = candidates(card, False)
    tried = len(controls)
    done = try_controls(page, card, controls, "csempe")
    if done is None:
        card.get_by_role("button", name=re.compile("^Teljes nézet")).click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_be_visible(timeout=TIMEOUT_MS)
        controls = candidates(dialog, True)
        tried += len(controls)
        done = try_controls(page, dialog, controls, "teljes nézet")
        if dialog.is_visible():
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden(timeout=TIMEOUT_MS)
    if done is None:
        values = " ".join(card.inner_text().split())[:90]
        if not tried:  # nothing to set anywhere (a sensor, a weather station): what it measures is shown
            # A number with its unit, or a state in words (a door "Zárva", a smoke sensor "Rendben").
            shown = re.search(r"\d", values) or re.search(r"Zárva|Nyitva|mozgás|Mozgás|Rendben|Füst|Száraz|Szivárgás", values)
            report(shown is not None, f"{driver_id} / {model}: nincs állítható funkciója, a méréseit mutatja ({values})")
        else:
            report(False, f"{driver_id} / {model}: egy funkciójára sem válaszolt a meghajtó (a csempe: {values})")
    else:
        report(True, f"{driver_id} / {model}: {done}")


def check_driver(page, driver_id):
    page.goto(URL + f"#/local/{driver_id}")
    ready = page.get_by_text(re.compile(r"Python [\d.]+ a böngészőben"))
    try:
        expect(ready).to_be_visible(timeout=PYTHON_LOAD_MS)
    except AssertionError:
        error = page.locator(".MuiAlert-standardError, .MuiAlert-colorError").first
        detail = error.inner_text()[:300] if error.count() else "nincs hibaüzenet"
        report(False, f"{driver_id}: nem töltött be a böngésző Pythonjában ({detail})")
        return
    valid = page.get_by_text("Megfelel a bekötési szabályoknak", exact=True)
    report(valid.is_visible(), f"{driver_id}: betöltött a böngésző Pythonjában, megfelel a bekötési szabályoknak")
    if driver_id in HU_LABELS:
        card = page.locator("section").filter(has_text="Szimulált vezérlő").first
        card.get_by_role("button", name=re.compile("^Teljes nézet")).click()
        shown = page.get_by_role("dialog").get_by_text(HU_LABELS[driver_id], exact=True).first
        report(shown.count() > 0 and shown.is_visible(), f"{driver_id}: magyar felirat a strings.hu.json-ból („{HU_LABELS[driver_id]}”)")
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_be_hidden(timeout=TIMEOUT_MS)
    models = models_of(driver_id)
    for model, shown_name in models:
        try:
            check_model(page, driver_id, model, shown_name, len(models) > 1)
        except Exception as error:  # noqa: BLE001
            report(False, f"{driver_id} / {model}: {str(error).splitlines()[0][:160]}")
            page.keyboard.press("Escape")


# ---- the integration editor (#/editor) -------------------------------------------------------------------------
# The editor's checks: ED-A1, ED-B6, ED-B8, ED-C10, ED-C13 so far.

NEW_NAME = "E2E teszt lámpa"


def step(name, action):
    """One editor check: its failure is reported and the next one still runs."""
    try:
        action()
    except Exception as error:  # an assertion or a timeout: the message, not the trace
        report(False, f"{name}: {str(error).splitlines()[0][:200]}")


# Monaco's own keys differ on a Mac (Cmd instead of Ctrl, Cmd+Alt+F to replace); the Dev Tool's own Ctrl+S does not.
MAC = sys.platform == "darwin"
KEY_END = "Meta+ArrowDown" if MAC else "Control+End"
KEY_UNDO = "Meta+Z" if MAC else "Control+Z"
KEY_REPLACE = "Meta+Alt+F" if MAC else "Control+H"
KEY_REPLACE_ALL = "Meta+Alt+Enter" if MAC else "Control+Alt+Enter"


def status_chip(page, text):
    return page.locator(".MuiChip-root").filter(has_text=re.compile(f"^{text}$")).first


def tile_switch(page):
    card = page.locator("section").filter(has_text="Szimulált vezérlő").first
    return first_switch(card)


def open_in_editor(page, path):
    """The file from the folder tree, then the Monaco editor focused at the end of the text."""
    page.get_by_role("button", name=re.compile(f"^{re.escape(path)}")).first.click()
    editor = page.locator(".monaco-editor").filter(visible=True).first
    expect(editor).to_be_visible(timeout=TIMEOUT_MS)
    editor.locator(".view-lines").click()
    page.keyboard.press(KEY_END)


def save(page):
    page.keyboard.press("Control+S")
    expect(page.get_by_text(re.compile(r"^Nem mentett"))).to_have_count(0, timeout=TIMEOUT_MS)


def editor_new(page):
    """ED-A1: a new integration from the wizard: its folder, running on its mock, its tile switched."""
    page.goto(URL + "#/editor")
    page.get_by_text("Új bekötés").first.click(timeout=PYTHON_LOAD_MS)
    dialog = page.get_by_role("dialog")
    dialog.get_by_label(re.compile("^Eszköz neve")).fill(NEW_NAME)
    dialog.get_by_label(re.compile("^Kapcsolat")).click()
    page.get_by_role("option", name="Wi-Fi").click()
    dialog.get_by_label(re.compile("^Eszköz típusa")).click()
    page.get_by_role("option", name="Lámpa, LED-szalag").click()
    dialog.get_by_role("button", name="Következő").click()
    dialog.get_by_role("button", name="Létrehozás").click()
    expect(dialog).to_be_hidden(timeout=TIMEOUT_MS)  # while it closes, the page behind it is aria-hidden
    expect(page.get_by_text("drivers/e2e_teszt_lampa/", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
    expect(status_chip(page, "Fut")).to_be_visible(timeout=TIMEOUT_MS)
    files = [name for name in ("manifest.json", "models.json", "protocol.py", "connection.py", "driver.py", "mock.py",
                               "strings.hu.json", "diagnostics.py", "NOTES.md")
             if page.get_by_role("button", name=re.compile(f"^{re.escape(name)}")).count() == 0]
    report(not files, "szerkesztő (ED-A1): a varázsló a teljes mappát létrehozta" + (f" – hiányzik: {files}" if files else ""))
    switch = tile_switch(page)
    expect(switch).to_be_checked(timeout=TIMEOUT_MS)
    switch.click()
    expect(page.locator("pre").get_by_text("elfogadva", exact=False).first).to_be_visible(timeout=TIMEOUT_MS)
    expect(switch).not_to_be_checked(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-A1): az új bekötés fut a mockján, a csempe kapcsolója a meghajtón át kikapcsolta")


def editor_keeps_state(page):
    """ED-B8: a saved file reloads the driver and the simulated device keeps its state; "Kezdőállapot" resets it."""
    switch = tile_switch(page)
    expect(switch).not_to_be_checked(timeout=TIMEOUT_MS)  # switched off by ED-A1
    open_in_editor(page, "driver.py")
    page.keyboard.type("\n# e2e: a saved change\n")
    expect(page.get_by_text(re.compile(r"^Nem mentett"))).to_be_visible(timeout=TIMEOUT_MS)
    save(page)
    expect(status_chip(page, "Fut")).to_be_visible(timeout=TIMEOUT_MS)
    expect(tile_switch(page)).not_to_be_checked(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B8): mentés után újratöltött, a szimulált eszköz kikapcsolva maradt")
    page.get_by_role("button", name="Kezdőállapot").click()
    expect(tile_switch(page)).to_be_checked(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B8): a „Kezdőállapot” visszakapcsolta (a mock kezdőállapota)")


def editor_python_error(page):
    """ED-B6: a Python error is shown with its file and line, marked in the tree; fixed, it is gone."""
    open_in_editor(page, "driver.py")
    page.keyboard.type("\nbroken = = 1\n")
    save(page)
    expect(status_chip(page, "Hiba")).to_be_visible(timeout=TIMEOUT_MS)
    problems = page.get_by_role("tab", name=re.compile("^Problémák"))
    problems.click()
    where = page.get_by_text(re.compile(r"driver\.py.*\d+\. sor")).first
    expect(where).to_be_visible(timeout=TIMEOUT_MS)
    tree_mark = page.get_by_role("button", name=re.compile(r"^driver\.py")).filter(has_text="hiba")
    report(tree_mark.count() > 0, f"szerkesztő (ED-B6): a Python-hiba a Problémák fülön ({where.inner_text()[:80]}) és a fájlfán")
    open_in_editor(page, "driver.py")
    for _ in range(12):  # undone step by step (Monaco groups typing its own way) until the driver runs again
        page.keyboard.press(KEY_UNDO)
        save(page)
        if status_chip(page, "Fut").is_visible():
            break
        page.wait_for_timeout(300)
        if status_chip(page, "Fut").is_visible():
            break
        page.locator(".monaco-editor").filter(visible=True).first.locator(".view-lines").click()
    expect(status_chip(page, "Fut")).to_be_visible(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B6): a hiba visszavonva, a bekötés újra fut")


def editor_zip_round_trip(page, folder):
    """ED-C10: the integration downloaded as a zip opens again in the editor and runs."""
    with page.expect_download() as download:
        page.get_by_role("button", name=re.compile("^Bekötés letöltése")).click()
    path = Path(folder) / download.value.suggested_filename
    download.value.save_as(path)
    report(path.stat().st_size > 0, f"szerkesztő (ED-C10): a zip letöltve ({path.name}, {path.stat().st_size} bájt)")
    page.goto(URL + "#/editor")
    page.reload()
    with page.expect_file_chooser() as chooser:
        page.get_by_text("Zip megnyitása").first.click(timeout=PYTHON_LOAD_MS)
    chooser.value.set_files(path)
    expect(page.get_by_text("drivers/e2e_teszt_lampa/", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
    expect(status_chip(page, "Fut")).to_be_visible(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-C10): a letöltött zip újra megnyílt, és fut")


def editor_repository_driver(page, folder, driver_id="itag"):
    """ED-C13: a repository driver opened as a zip passes every step of the editor's check."""
    import zipfile
    path = Path(folder) / f"{driver_id}.zip"
    source = ROOT / "drivers" / driver_id
    with zipfile.ZipFile(path, "w") as archive:
        for item in source.rglob("*"):
            if item.is_file() and "__pycache__" not in item.parts and item.suffix in (".py", ".json", ".md"):
                archive.write(item, f"drivers/{driver_id}/{item.relative_to(source).as_posix()}")
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Zip megnyitása").click()
    chooser.value.set_files(path)
    expect(page.get_by_text(f"drivers/{driver_id}/", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
    expect(status_chip(page, "Fut")).to_be_visible(timeout=TIMEOUT_MS)
    page.get_by_role("button", name="Ellenőrzés", exact=True).click()
    passed = page.get_by_text(re.compile("^Minden ellenőrzés rendben"))
    failed = page.get_by_text(re.compile("^Nem minden ellenőrzés sikerült"))
    expect(passed.or_(failed)).to_be_visible(timeout=60_000)
    if passed.is_visible():
        report(True, f"szerkesztő (ED-C13): drivers/{driver_id} zipként megnyitva, az Ellenőrzés minden lépése zöld")
    else:
        detail = page.locator(".MuiAlert-root").filter(has_text="Nem minden").first.inner_text()[:200]
        report(False, f"szerkesztő (ED-C13): drivers/{driver_id}: az Ellenőrzés nem zöld ({detail})")


CUSTOM_NAME, CUSTOM_ID = "E2E saját eszköz", "e2e_sajat_eszkoz"
# The browser's confirm dialogs ("discard unsaved changes?"): accepted unless a check asks to dismiss them; each
# message is kept, so a check can see that it was asked.
DIALOGS = {"answer": "accept", "seen": []}


def on_dialog(dialog):
    DIALOGS["seen"].append(dialog.message)
    dialog.accept() if DIALOGS["answer"] == "accept" else dialog.dismiss()


def monaco_replace(page, find, replace):
    """Monaco's own find and replace (Ctrl+H) on the open file: every match."""
    page.locator(".monaco-editor").filter(visible=True).first.locator(".view-lines").click()
    page.keyboard.press(KEY_REPLACE)
    widget = page.locator(".find-widget").filter(visible=True).first
    expect(widget).to_be_visible(timeout=TIMEOUT_MS)
    widget.locator(".find-part textarea, .find-part input").first.fill(find)
    field = widget.locator(".replace-part textarea, .replace-part input").first
    field.fill(replace)
    field.press(KEY_REPLACE_ALL)
    page.keyboard.press("Escape")


def editor_text(page):
    return page.locator(".monaco-editor").filter(visible=True).first.locator(".view-lines").inner_text()


def preview_card(page):
    return page.locator("section").filter(has_text="Szimulált vezérlő").first


def editor_custom_feature(page):
    """ED-A2: a generic feature of its own (a number with its name, range and unit) from the wizard, on the tile."""
    page.get_by_text("Új bekötés", exact=True).first.click()  # the header's button, or the start screen's card
    dialog = page.get_by_role("dialog")
    dialog.get_by_label(re.compile("^Eszköz neve")).fill(CUSTOM_NAME)
    dialog.get_by_label(re.compile("^Kapcsolat")).click()
    page.get_by_role("option", name="Wi-Fi").click()
    dialog.get_by_label(re.compile("^Eszköz típusa")).click()
    page.get_by_role("option", name="Egyéb").click()
    dialog.get_by_role("button", name="Következő").click()
    dialog.get_by_role("button", name="Saját funkció").click()
    dialog.get_by_label(re.compile("^Fajta")).last.click()
    page.get_by_role("option", name="Szám").click()
    dialog.get_by_label(re.compile("^Név")).last.fill("Időzítő")
    dialog.get_by_label(re.compile("^Minimum")).last.fill("0")
    dialog.get_by_label(re.compile("^Maximum")).last.fill("120")
    dialog.get_by_label(re.compile("^Lépésköz")).last.fill("5")
    dialog.get_by_label(re.compile("^Mértékegység")).last.fill("perc")
    dialog.get_by_role("button", name="Létrehozás").click()
    expect(dialog).to_be_hidden(timeout=TIMEOUT_MS)
    expect(page.get_by_text(f"drivers/{CUSTOM_ID}/", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
    expect(status_chip(page, "Fut")).to_be_visible(timeout=TIMEOUT_MS)
    # One channel: its row on the tile says the feature's own name, not the device's (DT-H7), as in the app.
    card = preview_card(page)
    expect(card.get_by_text(re.compile(r"\d+ perc")).first).to_be_visible(timeout=TIMEOUT_MS)
    row = card.get_by_text("Időzítő", exact=True)
    report(row.count() >= 1, "szerkesztő (ED-A2, DT-H7): a saját funkció a csempén a saját nevével („Időzítő”, … perc)")
    full = full_view_text(page)
    report("Időzítő" in full, "szerkesztő (ED-A2): a saját funkció neve („Időzítő”) a teljes nézetben is")


def full_view_text(page):
    """The preview's full view: its text, closed again."""
    preview_card(page).get_by_role("button", name=re.compile("^Teljes nézet")).click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible(timeout=TIMEOUT_MS)
    page.wait_for_timeout(300)
    text = dialog.inner_text()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden(timeout=TIMEOUT_MS)
    return text


def editor_check_skeleton(page):
    """ED-A3: the editor's check on a new skeleton: its real link (protocol.py, connection.py) is not written yet."""
    page.get_by_role("button", name="Ellenőrzés", exact=True).click()
    expect(page.get_by_text(re.compile("^Nem minden ellenőrzés sikerült"))).to_be_visible(timeout=60_000)
    row = page.get_by_text("A valódi kapcsolat megírva", exact=False).first
    expect(row).to_be_visible(timeout=TIMEOUT_MS)
    others_ok = page.get_by_text("rendben", exact=True).count()
    report(True, f"szerkesztő (ED-A3): az Ellenőrzés jelzi, hogy a valódi kapcsolat még nincs megírva ({others_ok} lépés rendben)")


def editor_form_palette(page):
    """ED-B4: a feature from the palette in the models.json form: in the JSON view too, and on the tile once saved."""
    page.get_by_role("button", name=re.compile(r"^models\.json")).first.click()
    page.get_by_role("button", name="Űrlap", exact=True).click()
    page.get_by_role("button", name="Hozzáadás: sensor:temperature", exact=True).click()
    expect(page.get_by_text(re.compile(r"^Nem mentett"))).to_be_visible(timeout=TIMEOUT_MS)
    page.get_by_role("button", name="JSON", exact=True).click()
    expect(page.locator(".monaco-editor").filter(visible=True).first).to_contain_text("sensor:temperature", timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B4): a palettáról az űrlapra tett funkció a JSON-nézetben is ott van")
    page.get_by_role("button", name="Mentés", exact=True).click()
    expect(page.get_by_text(re.compile(r"^Nem mentett"))).to_have_count(0, timeout=TIMEOUT_MS)
    page.wait_for_timeout(500)  # the reload after saving
    full = full_view_text(page)
    # The label may be shown in capitals.
    report("hőmérséklet" in full.lower() and "°C" in full, "szerkesztő (ED-B4): mentés után a szimulált eszközön is (teljes nézet: Hőmérséklet, °C)")


def editor_json_to_form(page):
    """ED-B5: a name changed in the JSON view shows in the form at once, and on the tile once saved."""
    renamed = "E2E átnevezett"
    monaco_replace(page, CUSTOM_NAME, renamed)
    page.get_by_role("button", name="Űrlap", exact=True).click()
    expect(page.get_by_label(re.compile("^Modell neve"))).to_have_value(renamed, timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B5): a JSON-ban átírt név azonnal az űrlapon")
    page.get_by_role("button", name="Mentés", exact=True).click()  # every unsaved file (the form has no Ctrl+S)
    expect(preview_card(page).get_by_text(renamed).first).to_be_visible(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B5): mentés után a csempe neve is")


def editor_schema_error(page):
    """ED-B7: a value the manifest's schema refuses: marked while typing, "Hiba" once saved; put back, it runs."""
    page.get_by_role("button", name=re.compile(r"^manifest\.json")).first.click()
    monaco_replace(page, '"wifi"', '"wifo"')
    marker = page.locator(".monaco-editor").filter(visible=True).first.locator(".squiggly-error, .squiggly-warning")
    expect(marker.first).to_be_visible(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B7): a séma-hibát gépelés közben jelöli (mentés előtt)")
    page.keyboard.press("Control+S")
    expect(status_chip(page, "Hiba")).to_be_visible(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B7): mentés után a fejlécben „Hiba”")
    monaco_replace(page, '"wifo"', '"wifi"')
    page.keyboard.press("Control+S")
    expect(status_chip(page, "Fut")).to_be_visible(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B7): visszaírva újra fut")


def editor_unsaved_asks(page):
    """ED-B9: closing a file or starting anew with unsaved changes asks first; "no" keeps the work."""
    open_in_editor(page, "driver.py")
    page.keyboard.type("\n# e2e: not saved\n")
    expect(page.get_by_text(re.compile(r"^Nem mentett"))).to_be_visible(timeout=TIMEOUT_MS)
    DIALOGS.update(answer="dismiss", seen=[])
    try:
        tab = page.get_by_role("tab", name=re.compile(r"^driver\.py"))
        tab.get_by_role("button", name="Bezárás").click()
        page.get_by_role("button", name="Új bekötés", exact=True).click()
        page.wait_for_timeout(500)
    finally:
        DIALOGS["answer"] = "accept"
    asked = DIALOGS["seen"]
    report(len(asked) == 2 and "driver.py" in asked[0], f"szerkesztő (ED-B9): bezáráskor és új bekötéskor rákérdezett ({len(asked)}×)")
    expect(page.get_by_role("tab", name=re.compile(r"^driver\.py"))).to_be_visible(timeout=TIMEOUT_MS)
    expect(page.get_by_text(re.compile(r"^Nem mentett"))).to_be_visible(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-B9): „Mégse” után a fájl nyitva és a változás megvan")


def editor_continue(page):
    """ED-C12: after a reload the kept integrations are listed (with unsaved changes); one is forgotten."""
    page.reload()
    expect(page.get_by_text("Folytatás", exact=True)).to_be_visible(timeout=PYTHON_LOAD_MS)
    kept = page.locator(".MuiCard-root").filter(has_text=f"drivers/{CUSTOM_ID}/")
    expect(kept).to_be_visible(timeout=TIMEOUT_MS)
    report(kept.get_by_text("van nem mentett változás", exact=False).count() > 0,
           "szerkesztő (ED-C12): újratöltés után a „Folytatás” listában, a nem mentett változással")
    page.get_by_role("button", name=f"Törlés a böngészőből: {NEW_NAME}").click()
    expect(page.locator(".MuiCard-root").filter(has_text="drivers/e2e_teszt_lampa/")).to_have_count(0, timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-C12): a „Törlés a böngészőből” (megerősítés után) eltávolította")


def editor_bad_zips(page, folder):
    """ED-C11: a file that is not a zip, and a zip without manifest.json: told in Hungarian."""
    import zipfile
    not_zip = Path(folder) / "nem-zip.zip"
    not_zip.write_bytes(b"this is not a zip")
    no_manifest = Path(folder) / "manifest-nelkul.zip"
    with zipfile.ZipFile(no_manifest, "w") as archive:
        archive.writestr("drivers/valami/driver.py", "# nothing\n")
    for path, text in ((not_zip, "Ez a fájl nem zip."), (no_manifest, "A zipben nincs manifest.json")):
        with page.expect_file_chooser() as chooser:
            page.get_by_text("Zip megnyitása").first.click()
        chooser.value.set_files(path)
        expect(page.get_by_text(text, exact=False).first).to_be_visible(timeout=TIMEOUT_MS)
        report(True, f"szerkesztő (ED-C11): {path.name}: „{text}”")


def editor_phone(page):
    """ED-D14: on a phone the editor shows the integration but does not edit it."""
    phone = page.context.new_page()
    phone.set_viewport_size({"width": 390, "height": 844})
    try:
        phone.goto(URL + "#/editor")
        phone.locator(".MuiCard-root").filter(has_text=f"drivers/{CUSTOM_ID}/").click(timeout=PYTHON_LOAD_MS)
        expect(phone.get_by_text("Telefonon a bekötést csak megnézni lehet", exact=False)).to_be_visible(timeout=TIMEOUT_MS)
        editors = phone.locator(".monaco-editor").filter(visible=True).count()
        report(editors == 0, f"szerkesztő (ED-D14): telefon-méretben csak olvasható (kódszerkesztő: {editors})")
    finally:
        phone.close()


def editor_language(page):
    """ED-D15: in English the editor and the wizard speak English; back to Hungarian."""
    language = page.get_by_role("combobox").filter(has_text="Magyar").first
    language.click()
    page.get_by_role("option", name="English").click()
    expect(page.get_by_role("heading", name="Integration editor")).to_be_visible(timeout=TIMEOUT_MS)
    page.get_by_text("New integration", exact=True).first.click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label(re.compile("^Device name"))).to_be_visible(timeout=TIMEOUT_MS)
    expect(dialog.get_by_text("Device details", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
    report(True, "szerkesztő (ED-D15): angolul a szerkesztő és a varázsló is angol")
    dialog.get_by_role("button", name="Close").click()
    page.get_by_role("combobox").filter(has_text="English").first.click()
    page.get_by_role("option", name="Magyar").click()
    expect(page.get_by_role("heading", name="Bekötés-szerkesztő")).to_be_visible(timeout=TIMEOUT_MS)


def check_editor(page, folder):
    page.on("dialog", on_dialog)
    for name, action in (("ED-A1", lambda: editor_new(page)), ("ED-B8", lambda: editor_keeps_state(page)),
                         ("ED-B6", lambda: editor_python_error(page)), ("ED-C10", lambda: editor_zip_round_trip(page, folder)),
                         ("ED-C13", lambda: editor_repository_driver(page, folder)),
                         ("ED-A2", lambda: editor_custom_feature(page)), ("ED-A3", lambda: editor_check_skeleton(page)),
                         ("ED-B4", lambda: editor_form_palette(page)), ("ED-B5", lambda: editor_json_to_form(page)),
                         ("ED-B7", lambda: editor_schema_error(page)), ("ED-B9", lambda: editor_unsaved_asks(page)),
                         ("ED-C12", lambda: editor_continue(page)), ("ED-C11", lambda: editor_bad_zips(page, folder)),
                         ("ED-D14", lambda: editor_phone(page)), ("ED-D15", lambda: editor_language(page))):
        step(f"szerkesztő ({name})", action)


def main():
    if hasattr(sys.stdout, "reconfigure"):  # a Windows console's code page would break on a check mark
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--slow", type=int, default=400, help="ms between steps (to watch it)")
    parser.add_argument("--drivers", default="", help="comma-separated driver ids (default: every driver of the repository)")
    parser.add_argument("--only", choices=("live", "editor"), help="only the live preview (#/local) or the editor (#/editor)")
    args = parser.parse_args()
    wanted = [item for item in args.drivers.split(",") if item]
    drivers = [driver_id for driver_id in repository_drivers() if not wanted or driver_id in wanted]

    server = start_server()
    try:
        with sync_playwright() as playwright:
            browser = None
            # Playwright's own Chromium, else the machine's Chrome or Edge (no download needed).
            for channel in (None, "chrome", "msedge"):
                try:
                    browser = playwright.chromium.launch(headless=args.headless, slow_mo=0 if args.headless else args.slow,
                                                         **({"channel": channel} if channel else {}))
                    break
                except Exception as error:
                    if "Executable doesn't exist" not in str(error) and "is not found" not in str(error):
                        raise
            if browser is None:
                raise SystemExit("Nincs böngésző: sem a Playwright Chromiuma, sem Chrome, sem Edge.")
            context = browser.new_context(locale="hu-HU", viewport={"width": 1500, "height": 950}, accept_downloads=True)
            page = context.new_page()
            print("Dev Tool e2e:", URL, flush=True)
            if args.only != "editor":
                check_list(page, drivers)
                for driver_id in drivers:
                    check_driver(page, driver_id)
            if args.only != "live":
                with tempfile.TemporaryDirectory() as folder:
                    check_editor(page, folder)
            if not args.headless:
                page.wait_for_timeout(2000)
            browser.close()
    finally:
        stop_server(server)
    failed = [text for ok, text in results if not ok]
    print(f"\n{len(results) - len(failed)} / {len(results)} rendben" + (": HIBA" if failed else ""), flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
