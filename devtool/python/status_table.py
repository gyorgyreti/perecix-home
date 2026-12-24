"""docs/meghajtok-allapota.md, made from the repository: one row per model of every driver (drivers/*/models.json),
its readiness (from docs/eszkozok-es-funkciok.md), whether its mock, app e2e (tests/e2e_smoke.py MOCK_DEVICES) and
Dev Tool e2e (tests/e2e_devtool.py: every model of every driver) exist, and its quality (manifest.json). What only a
person knows (tried on a real device, its footnotes, the app e2e checks not yet run) is in docs/meghajtok-allapota.json.

    python devtool/python/status_table.py            # prints it
    python devtool/python/status_table.py --write    # writes docs/meghajtok-allapota.md

tests/test_status_table.py fails when the file is not what this makes (so it never goes stale).
"""

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "docs" / "meghajtok-allapota.md"
MANUAL = ROOT / "docs" / "meghajtok-allapota.json"
FEATURES = ROOT / "docs" / "eszkozok-es-funkciok.md"
# A section of the feature list that is one model's, not its driver's.
MODEL_SECTIONS = {"Robotporszívók": ("tuya", "AENO RC2S robot vacuum")}
ROW = re.compile(r"^\| ([A-Z0-9]+-[A-Z]?\d+[a-z]?) \|")
IDEA = re.compile(r"[A-Z]+-S\d+")


def drivers():
    """{driver id: [model names]} of every driver folder with a manifest."""
    return {folder.name: [model["name"] for model in json.loads((folder / "models.json").read_text(encoding="utf-8"))["models"]]
            for folder in sorted((ROOT / "drivers").iterdir()) if (folder / "manifest.json").exists()}


def readiness():
    """{driver id or (driver, model): (done, total, [what is left: "ID name"])} from the feature list: its rows
    (Igen = done; "–" = not for this device, left out). Its own ideas do not count (not validated needs)."""
    text = FEATURES.read_text(encoding="utf-8")
    found = {}
    for section in re.split(r"\n## ", text)[1:]:
        title = section.split("\n", 1)[0]
        key = next((value for word, value in MODEL_SECTIONS.items() if title.startswith(tuple("%d. %s" % (n, word) for n in range(1, 40)))), None)
        driver = re.search(r"`drivers/([a-z0-9_]+)`", title)
        key = key or (driver.group(1) if driver else None)
        if key is None:
            continue
        done = total = 0
        left = []
        for line in section.split("\n"):
            match = ROW.match(line)
            if not match or IDEA.fullmatch(match.group(1)):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            status = cells[-1]
            if status.startswith("–"):
                continue
            total += 1
            if status.startswith("Igen"):
                done += 1
            else:
                left.append("%s %s" % (match.group(1), cells[1]))
        # Our own ideas are left out: they are not validated needs, so they count neither in the
        # readiness nor in what is left.
        if total:
            found[key] = (done, total, left)
    return found


def channel_models():
    """{(driver, model): (kind, channels)}: every model read through its driver from its own mock (as the Dev Tool
    and a controller's simulated device make it), so the scene and automation columns follow the real channel model."""
    for path in (str(ROOT), str(ROOT / "devtool" / "python")):
        if path not in sys.path:
            sys.path.insert(0, path)
    import importlib

    from simulator import model_fields

    from controller.simulated_devices import KINDS
    from drivers._core import registry
    from drivers._core.mock import link_for
    found = {}
    for driver_id, names in drivers().items():
        models = json.loads((ROOT / "drivers" / driver_id / "models.json").read_text(encoding="utf-8"))
        device_class, link_class = registry.mock_parts(driver_id)
        for name in names:
            fields = model_fields(models, name)
            device = device_class.for_record(dict(fields, address="simulated")) if fields else device_class()
            link = {}

            def factory(target, device=device, link=link, link_class=link_class):
                link.setdefault("link", link_for(link_class, target, device))
                return link["link"]
            driver = registry.load(driver_id, connection_factory=factory, log=lambda *args: None)
            record = dict(device.record_fields(), **fields, id="d-status", name=name, address="simulated", ip="simulated")
            model = driver.read_state(record)
            found[(driver_id, name)] = (KINDS[driver_id], model.to_dict()["channels"])
            importlib.invalidate_caches()
    return found


def planned():
    """The devices that have no driver yet, in their order: the numbered list of the feature list's "A következő
    eszközök" section (every device is followed in the table from when it is planned)."""
    text = FEATURES.read_text(encoding="utf-8")
    for section in re.split(r"\n## ", text)[1:]:
        title, _, body = section.partition("\n")
        if "A következő eszközök" in title:
            return [match.group(1).strip() for match in re.finditer(r"^\d+\. (.+)$", body, re.M)]
    return []


def app_e2e():
    tree = ast.parse((ROOT / "tests" / "e2e_smoke.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "MOCK_DEVICES":
            return {(entry.elts[0].value, entry.elts[1].value) for entry in node.value.elts}
    return set()


def make():
    manual = json.loads(MANUAL.read_text(encoding="utf-8"))
    ready, tested, not_run = readiness(), app_e2e(), set(manual.get("app_e2e_not_run") or [])
    models = drivers()
    channels = channel_models()  # puts the repository on the path first
    from server import automations
    rows, counts = [], {"mock": 0, "app": 0, "app_run": 0, "devtool": 0, "real": 0}
    support = {"scene": {}, "auto": {}}
    gaps = {}  # driver -> {what is missing: [models]}
    for driver, names in models.items():
        manifest = json.loads((ROOT / "drivers" / driver / "manifest.json").read_text(encoding="utf-8"))
        mock = (ROOT / "drivers" / driver / "mock.py").exists()
        for name in names:
            key = "%s/%s" % (driver, name)
            done, total, left = ready.get((driver, name)) or ready.get(driver) or (0, 0, [])
            percent = "%d%%" % round(100 * done / total) if total else "–"
            app = "yes (not run yet)" if (driver, name) in tested and key in not_run else "yes" if (driver, name) in tested else "no"
            real = manual["real"].get(key) or manual["real"].get(driver) or "no"
            counts["mock"] += mock
            counts["app"] += (driver, name) in tested
            counts["app_run"] += (driver, name) in tested and key not in not_run
            counts["devtool"] += mock  # tests/e2e_devtool.py picks every model of every driver in the playground
            counts["real"] += real.startswith(("yes", "partly", "in progress"))
            kind, layout = channels[(driver, name)]
            scene = automations.scene_support(kind, layout)
            auto, missing = automations.automation_support(kind, layout)
            shown_scene = "not applicable (%s)" % automations.scene_reason(layout) if scene == "not applicable" else scene
            shown_auto = "not applicable (it has no settable feature, no reading and no event)" if auto == "not applicable" else auto
            support["scene"][scene] = support["scene"].get(scene, 0) + 1
            support["auto"][auto] = support["auto"].get(auto, 0) + 1
            for item in missing:
                gaps.setdefault(driver, {}).setdefault(item, []).append(name)
            # What is left (below 100%): the feature list's rows not done yet and its ideas not made yet.
            todo = "; ".join(left) if done < total else "–" if total else "no feature list"
            rows.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                driver, name, percent, "yes" if mock else "no", app, "yes" if mock else "no", shown_scene, shown_auto, real,
                manifest.get("quality", "–"), todo.replace("|", "/")))
    total = len(rows)
    lines = [
        "# Drivers and models: where they stand",
        "",
        "This file is made by `devtool/python/status_table.py --write` (do not edit it by hand): the models, the tests and",
        "the quality levels come from the repository, the readiness from the features in `docs/eszkozok-es-funkciok.md`; what",
        "only a person knows (tried on a real device, footnotes, e2e checks not run yet) from",
        "`docs/meghajtok-allapota.json`. `tests/test_status_table.py` fails when it is stale. When a device is done: the",
        "KÉSZ list in `docs/driver-standard.md`.",
        "",
        "## Columns",
        "",
        "- **Readiness:** from the rows of the feature list, features done / all features. Our own ideas do not count (not",
        "  validated needs). The feature list keeps the features by driver (the vacuum's on their own), so a driver's models",
        "  get the same number. \"Done\" is the feature list's *Igen* (yes).",
        "- **Mock:** the driver's `mock.py` simulates this model too (\"Add a simulated device\").",
        "- **App e2e:** `tests/e2e_smoke.py` adds it from the UI as a simulated device and tries it (*not run yet*: written,",
        "  but not run with the local app).",
        "- **DevTool e2e:** `tests/e2e_devtool.py` picks the model in the Dev Tool's live preview (`#/local/<id>`), and the",
        "  driver answers to one of its features on the mock (where nothing can be set, it shows its readings).",
        "- **Scene:** *yes*: a scene sets its main state (on/off, brightness; an air conditioner's, a swing's, a key finder's",
        "  beep), or any of its main settings and buttons with a \"Setting or button\" row (e.g. a cover's position, starting",
        "  a vacuum); *no*: it has something to set, but not from a scene; *not applicable*: it has nothing to set (a",
        "  sensor, a set of buttons, a weather station). Worked out from the channels of the model's mock",
        "  (`automations.scene_support`).",
        "- **Automation:** *yes*: every settable feature is an automation action (a device's or a \"One setting or button\"",
        "  action), every event is a trigger, and every main reading and channel state can be a condition (point 4 of the",
        "  KÉSZ list); *no*: some of it is missing (see \"What automations miss\" below); *not applicable*: it has no settable",
        "  feature, no reading and no event (`automations.automation_support`).",
        "- **Real device:** tried from the UI, on a real controller, with a real device (a status, not a condition): *yes*,",
        "  *partly*, *in progress* (being tried now), *no*.",
        "- **Quality:** the `quality` level of `manifest.json` (by driver).",
        "- **What is left:** where the readiness is not 100%, the rows of the feature list (`docs/eszkozok-es-funkciok.md`) not",
        "  done yet (id and name, to refer to). Our own ideas are not here either.",
        "",
        "## Table",
        "",
        "| Driver | Model | Readiness | Mock | App e2e | DevTool e2e | Scene | Automation | Real device | Quality | What is left |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
        *rows,
        "",
        *[note + "  " if index < len(manual.get("footnotes") or []) - 1 else note for index, note in enumerate(manual.get("footnotes") or [])],
        "",
        "## Summary",
        "",
        "| | Models | Yes | No |",
        "|---|---|---|---|",
        "| Mock | %d | %d | %d |" % (total, counts["mock"], total - counts["mock"]),
        "| App e2e (added from the UI) | %d | %d (run: %d) | %d |" % (total, counts["app"], counts["app_run"], total - counts["app"]),
        "| DevTool e2e | %d | %d | %d |" % (total, counts["devtool"], total - counts["devtool"]),
        "| On a real device (yes, partly or in progress) | %d | %d | %d (no, or which model was not noted) |" % (total, counts["real"], total - counts["real"]),
        "",
        "| | Models | Yes | No | Not applicable |",
        "|---|---|---|---|---|",
        *["| %s | %d | %d | %d | %d |" % (label, total, support[key].get("yes", 0), support[key].get("no", 0),
                                         support[key].get("not applicable", 0))
          for label, key in (("Scene", "scene"), ("Automation", "auto"))],
        "",
        "## What automations miss",
        "",
        "By driver: what automations cannot reach (`capability.property` or `capability.action`: an action;",
        "\"(condition)\": a reading or state that cannot be a condition; \"n:\" is the channel's number), and for which model.",
        "",
        *(["| Driver | Missing | Models |", "|---|---|---|"] + [
            "| %s | %s | %s |" % (driver, item, "all (%d)" % len(models[driver]) if len(names) == len(models[driver])
                                  else ", ".join(names))
            for driver in sorted(gaps) for item, names in sorted(gaps[driver].items())] if gaps else ["Nothing is missing."]),
        "",
        "## Planned devices (no driver yet)",
        "",
        "Every device is followed in this document, the planned ones too, in the order they will be supported (from the",
        "\"A következő eszközök\" list of `docs/eszkozok-es-funkciok.md`). When one is done, it moves into the table above",
        "with its models.",
        "",
        "| Order | Device | Readiness | State |",
        "|---|---|---|---|",
        *["| %d | %s | 0%% | planned |" % (number, name) for number, name in enumerate(planned(), 1)],
        "",
        "## The Dev Tool's e2e not tied to a model (`tests/e2e_devtool.py`)",
        "",
        "| Part | Test |",
        "|---|---|",
        "| Live preview (`#/local`) | the header's \"On my machine\" button, the list of drivers, loading in the browser's Python, the driver rules |",
        "| Editor (`#/editor`) | ED-A1…D15: the wizard, a custom feature, the Check, form ↔ JSON, Python and schema errors, saving and state, unsaved changes, zip there and back, a faulty zip, going on, phone, language |",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    text = make()
    if "--write" in sys.argv:
        TARGET.write_text(text, encoding="utf-8", newline="\n")
        print("written:", TARGET)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)
