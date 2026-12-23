"""Rules every driver and the catalogue keep (docs/driver-standard.md), checked in code."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drivers._core import quirks  # noqa: E402
from drivers._core.errors import ERROR_CODES  # noqa: E402

BASELINE = ROOT / "tests" / "fixtures" / "catalog_baseline.json"
SECRET = "S3CR3T-0123456789abcdef"


def drivers():
    from drivers.androidtv.driver import AndroidTvDriver
    from drivers.cast.driver import CastDriver
    from drivers.ecowitt.driver import EcowittDriver
    from drivers.gree.driver import GreeDriver
    from drivers.hue.driver import HueDriver
    from drivers.shelly.driver import ShellyDriver
    from drivers.triones.driver import TrionesDriver
    from drivers.tuya.driver import TuyaDriver
    return [TuyaDriver(), TrionesDriver(), AndroidTvDriver(), ShellyDriver(), EcowittDriver(), CastDriver(), HueDriver(), GreeDriver()]


class CatalogueOnlyGrowsTest(unittest.TestCase):
    """Nothing of an earlier catalogue may disappear or change meaning (controllers and integrations rely on it).
    After adding to catalog.json, copy it over tests/fixtures/catalog_baseline.json."""

    def test_every_earlier_capability_property_and_class_is_still_there(self):
        old = json.loads(BASELINE.read_text(encoding="utf-8"))["capabilities"]
        new = json.loads((ROOT / "drivers" / "_core" / "catalog.json").read_text(encoding="utf-8"))["capabilities"]
        for name, capability in old.items():
            with self.subTest(capability=name):
                self.assertIn(name, new, "a capability was removed")
                for key, spec in (capability.get("properties") or {}).items():
                    now = new[name]["properties"].get(key)
                    self.assertIsNotNone(now, "property %s.%s was removed" % (name, key))
                    self.assertEqual((now.get("type"), now.get("unit")), (spec.get("type"), spec.get("unit")),
                                     "property %s.%s changed its type or unit" % (name, key))
                    self.assertTrue(set(spec.get("values") or []) <= set(now.get("values") or spec.get("values") or []),
                                    "an enum value of %s.%s was removed" % (name, key))
                    self.assertTrue(set(spec.get("access") or []) <= set(now.get("access") or []),
                                    "%s.%s lost an access" % (name, key))
                for key, spec in (capability.get("classes") or {}).items():
                    self.assertEqual(new[name]["classes"].get(key), spec, "class %s:%s was removed or changed" % (name, key))
                for action in capability.get("actions") or {}:
                    self.assertIn(action, new[name].get("actions") or {}, "action %s.%s was removed" % (name, action))


class EveryDriverTest(unittest.TestCase):
    def test_names_and_error_texts(self):
        for folder in sorted(path for path in (ROOT / "drivers").iterdir() if path.is_dir() and not path.name.startswith("_")):
            with self.subTest(driver=folder.name):
                strings = json.loads((folder / "strings.hu.json").read_text(encoding="utf-8"))
                self.assertTrue(strings.get("name"), "strings.hu.json needs a name (the device kind shown in the UI)")
                for code in strings.get("errors") or {}:
                    self.assertIn(code, ERROR_CODES, "an error text for an unknown code")
                self.assertIn("unreachable", strings.get("errors") or {}, "every driver tells what 'unreachable' means")
                # Both languages (CLAUDE.md): a model's setup text (English) has its Hungarian in strings.hu.json.
                models = json.loads((folder / "models.json").read_text(encoding="utf-8")) if (folder / "models.json").exists() else {}
                for model in models.get("models", []):
                    if model.get("setup"):
                        self.assertIn(model["name"], strings.get("setup") or {}, "the Hungarian of %s's setup text" % model["name"])

    def test_a_drivers_own_texts_are_english_with_their_hungarian_in_strings(self):
        """Both languages (CLAUDE.md): a driver's manifest, model names and the labels its code makes are English;
        the Hungarian is in its strings.hu.json (title, description, models, labels, values…)."""
        import ast
        import re
        hungarian = re.compile(r"[áéíóöőúüűÁÉÍÓÖŐÚÜŰ]")
        for folder in sorted(path for path in (ROOT / "drivers").iterdir() if path.is_dir() and not path.name.startswith("_")):
            with self.subTest(driver=folder.name):
                manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
                for field in ("name", "description"):
                    self.assertFalse(hungarian.search(manifest.get(field) or ""), "manifest %s is in English" % field)
                strings = json.loads((folder / "strings.hu.json").read_text(encoding="utf-8")) if (folder / "strings.hu.json").exists() else {}
                self.assertEqual(sorted(manifest.get("errors") or {}), sorted(strings.get("errors") or {}),
                                 "every error text in both languages (manifest English, strings.hu.json Hungarian)")
                self.assertFalse(any(hungarian.search(text) for text in (manifest.get("errors") or {}).values()), "errors in English")
                # How hard connecting it is, told before (manifest; a model may differ), in both languages.
                listed = json.loads((folder / "models.json").read_text(encoding="utf-8")) if (folder / "models.json").exists() else {}
                notes = [manifest.get("difficulty")] + [model.get("difficulty") for model in listed.get("models", []) if model.get("difficulty")]
                self.assertTrue(manifest.get("difficulty"), "the manifest says how hard connecting it is (difficulty)")
                for difficulty in filter(None, notes):
                    self.assertFalse(hungarian.search(difficulty["note"]), "the difficulty note is in English")
                    self.assertIn(difficulty["note"], strings.get("labels") or {}, "its Hungarian is in strings.hu.json labels")
                models = json.loads((folder / "models.json").read_text(encoding="utf-8")) if (folder / "models.json").exists() else {}
                for model in models.get("models", []):
                    self.assertFalse(hungarian.search(model["name"]), "model name %r is in English" % model["name"])
                for path in sorted(folder.glob("*.py")):
                    if path.name in ("mock.py", "__main__.py"):
                        continue  # the simulations' labels are {hu, en} pairs; the command line is for developers
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                    skipped = set()
                    for node in ast.walk(tree):
                        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and node.body \
                                and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
                            skipped.add(id(node.body[0].value))  # a docstring
                        if isinstance(node, ast.Dict):
                            skipped.update(id(key) for key in node.keys if key is not None)  # input aliases (a colour's name)
                    texts = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
                             and id(node) not in skipped and hungarian.search(node.value)]
                    self.assertEqual(texts, [], "%s: user-facing texts in English (their Hungarian in strings.hu.json)" % path.name)

    def test_diagnostics_never_hold_a_secret(self):
        record = {"id": "d-000000000001", "name": "Triones-1", "address": "AA:BB", "ip": "127.0.0.1:1", "key": SECRET,
                  "token": SECRET, "password": SECRET, "product": "x", "app": "Plus1", "version": "3.3"}
        for driver in drivers():
            with self.subTest(driver=driver.id):
                self.assertNotIn(SECRET, json.dumps(driver.diagnostics(dict(record)), default=str))


def driver_ids():
    """Every driver folder of the repository (the standard layout: a manifest.json)."""
    return sorted(path.name for path in (ROOT / "drivers").iterdir() if (path / "manifest.json").exists())


def on_its_mock(driver_id):
    """The driver running on its own mock, as the editor, the Check and the simulated devices run it ->
    (driver, record, the links it was given)."""
    from drivers._core import registry
    from drivers._core.mock import link_for
    device_class, link_class = registry.mock_parts(driver_id)
    device, links = device_class(), []

    def factory(target):
        links.append(link_for(link_class, target, device))
        return links[-1]
    driver = registry.load(driver_id, connection_factory=factory, log=lambda *args: None)
    address = "sim-000000000001"
    return driver, dict(device.record_fields(), id="d-mock", name="mock", address=address, ip=address), links


class EveryDriverOnItsMockTest(unittest.TestCase):
    """docs/driver-standard.md: every driver brings a mock of one shape (drivers/_core/mock.py), and the general
    driver test runs every driver on it."""

    def test_every_driver_reads_its_state_from_its_own_mock(self):
        import threading
        for driver_id in driver_ids():
            with self.subTest(driver=driver_id):
                before = set(threading.enumerate())
                driver, record, links = on_its_mock(driver_id)
                model = driver.read_state(record)
                self.assertTrue(model.online, "the mock answers: %s" % model.problem)
                self.assertTrue(model.channels, "the driver reports its channels")
                from drivers._core import legacy
                from drivers._core.catalog import default_catalog
                for channel in legacy.describe(dict(model.to_dict(), id=record.get("id") or "d-1")).channels:
                    for item in channel.capabilities:  # as the central checks every heartbeat
                        default_catalog().check_instance(item)
                self.assertTrue(links, "the driver reached its device through the connection factory")
                started = [thread.name for thread in set(threading.enumerate()) - before if thread.is_alive()]
                self.assertEqual(started, [], "a mock link starts no thread (the browser has none)")
                self.assertNotIn(SECRET, json.dumps(driver.diagnostics(dict(record, key=SECRET)), default=str))

    def test_every_driver_runs_on_its_mock_without_third_party_packages(self):
        """The editor runs a driver in the browser (Pyodide), where no third-party package is loaded: what only the
        real link needs (e.g. cryptography for the encryption) is imported where it is used."""
        import subprocess
        script = ("import sys; sys.path.insert(0, %r); sys.path.insert(0, %r)\n"
                  "for name in ('cryptography', 'bleak', 'tinytuya'): sys.modules[name] = None\n"
                  "import test_driver_rules as rules\n"
                  "for driver_id in rules.driver_ids():\n"
                  "    driver, record, links = rules.on_its_mock(driver_id)\n"
                  "    assert driver.read_state(record).online, driver_id\n") % (str(ROOT), str(ROOT / "tests"))
        done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])

    def test_a_mock_link_has_the_methods_of_the_real_one(self):
        """MockXConnection stands for connection.py's XConnection: whatever the driver may call on the real link
        is there, with the same parameters (so the two cannot drift apart)."""
        import importlib
        import inspect
        for driver_id in driver_ids():
            driver, record, links = on_its_mock(driver_id)
            driver.read_state(record)
            link = links[0]
            if type(link).__name__ == "MockConnection":
                continue  # a request-only driver: the plain MockConnection serves it
            with self.subTest(driver=driver_id):
                name = type(link).__name__.replace("Flaky", "")
                self.assertTrue(name.startswith("Mock"), "a mock link is called Mock<the real link's name>")
                real = getattr(importlib.import_module("drivers.%s.connection" % driver_id), name[4:], None)
                self.assertIsNotNone(real, "connection.py has no %s" % name[4:])
                for attribute, value in vars(real).items():
                    if attribute.startswith("_") or isinstance(value, (classmethod, staticmethod)):
                        continue  # the controller's own ways of making a link are not the driver's business
                    self.assertTrue(hasattr(link, attribute), "%s lacks %s" % (name, attribute))
                    if inspect.isfunction(value):
                        self.assertEqual(list(inspect.signature(getattr(type(link), attribute)).parameters),
                                         list(inspect.signature(value).parameters), "%s.%s's parameters" % (name, attribute))


class QuirksTest(unittest.TestCase):
    def test_firmware_ranges(self):
        self.assertEqual(quirks.version("20240625-122251/1.3.3-gbdfd9b3"), (1, 3, 3))
        self.assertEqual(quirks.version("GW2000A_V3.1.4"), (3, 1, 4))
        self.assertTrue(quirks.in_range("1.3.3", "<1.4"))
        self.assertFalse(quirks.in_range("1.4", "<1.4"))
        self.assertTrue(quirks.in_range("1.4.0", ">=1.2,<1.5"))
        self.assertFalse(quirks.in_range(None, "<9"), "an unknown firmware is not assumed faulty")
        self.assertFalse(quirks.valid_range("about 1.4"))
        model = {"quirks": [{"id": "always"}, {"id": "old", "firmware": "<1.4"}]}
        self.assertEqual([item["id"] for item in quirks.active(model, "1.3")], ["always", "old"])
        self.assertEqual([item["id"] for item in quirks.active(model, "1.5")], ["always"])

    def test_the_shelly_cover_profile_comes_from_its_quirk(self):
        from drivers.shelly.driver import ShellyDriver
        driver = ShellyDriver()
        two = driver.model_for("Plus2PM")
        self.assertTrue(driver.quirk(two, "cover_profile"))
        self.assertFalse(driver.quirk(driver.model_for("Plus1"), "cover_profile"))
        self.assertEqual(driver.diagnostics({"id": "d-1", "app": "Plus2PM", "ip": "x"})["quirks"], ["cover_profile"])


if __name__ == "__main__":
    unittest.main()
