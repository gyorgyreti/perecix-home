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
        # Our own ideas ("Saját ötletek") are left out: they are not validated needs, so they count neither in the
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
            app = "van (még nem futott)" if (driver, name) in tested and key in not_run else "van" if (driver, name) in tested else "nincs"
            real = manual["real"].get(key) or manual["real"].get(driver) or "nem"
            counts["mock"] += mock
            counts["app"] += (driver, name) in tested
            counts["app_run"] += (driver, name) in tested and key not in not_run
            counts["devtool"] += mock  # tests/e2e_devtool.py picks every model of every driver in the playground
            counts["real"] += real.startswith(("igen", "részben", "folyamatban"))
            kind, layout = channels[(driver, name)]
            scene = automations.scene_support(kind, layout)
            auto, missing = automations.automation_support(kind, layout)
            shown_scene = "nem értelmezhető (%s)" % automations.scene_reason(layout) if scene == "nem értelmezhető" else scene
            shown_auto = "nem értelmezhető (nincs se állítható funkciója, se mérése, se eseménye)" if auto == "nem értelmezhető" else auto
            support["scene"][scene] = support["scene"].get(scene, 0) + 1
            support["auto"][auto] = support["auto"].get(auto, 0) + 1
            for item in missing:
                gaps.setdefault(driver, {}).setdefault(item, []).append(name)
            # What is left (below 100%): the feature list's rows not done yet and its ideas not made yet.
            todo = "; ".join(left) if done < total else "–" if total else "nincs funkciólistája"
            rows.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                driver, name, percent, "van" if mock else "nincs", app, "van" if mock else "nincs", shown_scene, shown_auto, real,
                manifest.get("quality", "–"), todo.replace("|", "/")))
    total = len(rows)
    lines = [
        "# Meghajtók és modellek állapota",
        "",
        "Ezt a fájlt a `devtool/python/status_table.py --write` készíti (kézzel ne írd át): a modellek, a tesztek és a",
        "minőségi szintek a repóból, a funkciókból számolt készültség a `docs/eszkozok-es-funkciok.md`-ből; amit csak ember",
        "tud (valódi eszközön kipróbálva, lábjegyzetek, a még nem futott e2e-k), a `docs/meghajtok-allapota.json`-ból. A",
        "`tests/test_status_table.py` elbukik, ha elavult. Mikor kész egy eszköz: a KÉSZ-lista (`docs/driver-standard.md`).",
        "",
        "## Oszlopok",
        "",
        "- **Készültség:** a funkciólista sorai alapján, kész funkció / összes funkció. A saját ötletek nem számítanak bele",
        "  (nem validált igények). A funkciólista meghajtónként (a porszívónál külön) vezeti a funkciókat, ezért egy meghajtó modelljei",
        "  ugyanazt a számot kapják. A „kész” a funkciólista *Igen*-je.",
        "- **Mock:** a meghajtó `mock.py`-ja ezt a modellt is szimulálja („Szimulált eszköz hozzáadása”).",
        "- **APP e2e:** a `tests/e2e_smoke.py` a felületről szimulált eszközként felveszi és kipróbálja (*még nem futott*:",
        "  megírva, de a helyi alkalmazással még nem futtattuk).",
        "- **DevTool e2e:** a `tests/e2e_devtool.py` a Dev Tool élő előnézetében (`#/local/<id>`) kiválasztja a modellt, és",
        "  egy funkciójára a meghajtó válaszol a mockon (ahol nincs állítható funkció, ott a méréseit mutatja).",
        "- **Jelenet:** *van* – egy jelenet beállítja a fő állapotát (be/ki, fényerő; a klímáét, a hintáét, a kulcskereső",
        "  csipogását), vagy bármely fő beállítását, gombját egy „Beállítás vagy gomb” sorral (pl. redőny pozíciója,",
        "  porszívó indítása); *nincs* – van mit állítani rajta, de jelenetből nem; *nem értelmezhető* –",
        "  nincs rajta mit állítani (érzékelő, gombsor, időjárás-állomás). A modell mockjának csatornáiból számolva",
        "  (`automations.scene_support`).",
        "- **Automatizmus:** *van* – minden állítható funkciója automatizmus-művelet (eszköz- vagy „Egy beállítás vagy gomb”",
        "  művelet), minden eseménye indító, és minden fő mérése, csatornánkénti állapota feltétel lehet (a KÉSZ-lista 4.",
        "  pontja); *nincs* – valami ebből hiányzik (lásd lent: „Ami automatizmusból hiányzik”); *nem értelmezhető* –",
        "  nincs se állítható funkciója, se mérése, se eseménye (`automations.automation_support`).",
        "- **Valós eszközön:** a felületről, valódi vezérlőn, valódi eszközzel kipróbálva (státusz, nem feltétel):",
        "  *igen*, *részben* (egy része), *folyamatban* (a kipróbálás most zajlik), *nem*.",
        "- **Minőség:** a `manifest.json` `quality` szintje (meghajtónként).",
        "- **Hátra van:** ahol a készültség nem 100%, a funkciólista (`docs/eszkozok-es-funkciok.md`) még nem kész sorai",
        "  (azonosító és név: arra lehet hivatkozni). A saját ötletek itt sincsenek.",
        "",
        "## Táblázat",
        "",
        "| Meghajtó | Modell | Készültség | Mock | APP e2e | DevTool e2e | Jelenet | Automatizmus | Valós eszközön | Minőség | Hátra van |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
        *rows,
        "",
        *[note + "  " if index < len(manual.get("footnotes") or []) - 1 else note for index, note in enumerate(manual.get("footnotes") or [])],
        "",
        "## Összesítés",
        "",
        "| | Modell | Van | Nincs |",
        "|---|---|---|---|",
        "| Mock | %d | %d | %d |" % (total, counts["mock"], total - counts["mock"]),
        "| APP e2e (a felületről felvéve) | %d | %d (ebből lefutott: %d) | %d |" % (total, counts["app"], counts["app_run"], total - counts["app"]),
        "| DevTool e2e | %d | %d | %d |" % (total, counts["devtool"], total - counts["devtool"]),
        "| Valós eszközön (igen, részben vagy folyamatban) | %d | %d | %d (nem, vagy nincs feljegyezve melyik modell) |" % (total, counts["real"], total - counts["real"]),
        "",
        "| | Modell | Van | Nincs | Nem értelmezhető |",
        "|---|---|---|---|---|",
        *["| %s | %d | %d | %d | %d |" % (label, total, support[key].get("van", 0), support[key].get("nincs", 0),
                                         support[key].get("nem értelmezhető", 0))
          for label, key in (("Jelenet", "scene"), ("Automatizmus", "auto"))],
        "",
        "## Ami automatizmusból hiányzik",
        "",
        "Meghajtónként: mi nem érhető el automatizmusból (`képesség.tulajdonság` vagy `képesség.művelet`: művelet;",
        "„(feltétel)”: mérés vagy állapot, ami nem lehet feltétel; „n:” a csatorna száma), és melyik modellnél.",
        "",
        *(["| Meghajtó | Hiányzik | Modellek |", "|---|---|---|"] + [
            "| %s | %s | %s |" % (driver, item, "mind (%d)" % len(models[driver]) if len(names) == len(models[driver])
                                  else ", ".join(names))
            for driver in sorted(gaps) for item, names in sorted(gaps[driver].items())] if gaps else ["Nincs hiány."]),
        "",
        "## Tervezett eszközök (még nincs meghajtójuk)",
        "",
        "Minden eszközt követünk ebben a dokumentumban: a tervezetteket is, a támogatási sorrendben (a",
        "`docs/eszkozok-es-funkciok.md` „A következő eszközök” listájából). Amikor egy elkészül, a fenti táblába kerül a",
        "modelljeivel.",
        "",
        "| Sorrend | Eszköz | Készültség | Állapot |",
        "|---|---|---|---|",
        *["| %d | %s | 0%% | tervezett |" % (number, name) for number, name in enumerate(planned(), 1)],
        "",
        "## A Dev Tool modellhez nem kötött e2e-je (`tests/e2e_devtool.py`)",
        "",
        "| Rész | Teszt |",
        "|---|---|",
        "| Élő előnézet (`#/local`) | a fejléc „Saját gépen” gombja, a meghajtók listája, betöltés a böngésző Pythonjában, a bekötési szabályok |",
        "| Szerkesztő (`#/editor`) | ED-A1…D15: varázsló, saját funkció, Ellenőrzés, űrlap ↔ JSON, Python- és sémahiba, mentés és állapot, mentetlen változás, zip oda-vissza, hibás zip, folytatás, telefon, nyelv |",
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
