"""The contributor tool's Python side (devtool/python): the driver skeleton it makes is a valid driver that runs
on its own mock, and the browser session drives it the way the tiles do. Runs in CPython 3.11 like a controller,
so a skeleton that works in the browser's Pyodide also works on a real controller."""

import base64
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "devtool" / "python"))

import check  # noqa: E402
import package  # noqa: E402
import simulator  # noqa: E402
import skeleton  # noqa: E402

from drivers._core import schema  # noqa: E402
from drivers._core.catalog import default_catalog  # noqa: E402


def descriptions(driver_id, capabilities, transport="wifi"):
    manifest = {"id": driver_id, "name": "Example Ltd " + driver_id, "version": 1, "transport": transport,
                "iot_class": "local_polling", "platforms": ["darwin", "linux", "win32"], "requirements": [],
                "discovery": [], "pairing": ["confirm_device"], "quality": "draft"}
    models = {"models": [{"match": {"model": driver_id}, "name": driver_id, "channels": [{"channel": 1, "capabilities": capabilities}]}]}
    return manifest, models


PLUG = [{"type": "switch", "device_class": "outlet"}, {"type": "power_meter"}]
HUMIDIFIER = [
    {"type": "binary", "label": "Child lock", "access": ["read", "write"]},
    {"type": "number", "label": "Target humidity", "access": ["read", "write"], "min": 30, "max": 70, "step": 5, "unit": "%"},
    {"type": "enum", "label": "Fokozat", "access": ["read", "write"], "values": ["low", "medium", "high"]},
    {"type": "button", "label": "Reset the filter"},
    {"type": "button", "label": "Cleaning", "instance": 2},
    {"type": "sensor:humidity"},
]
EVERYTHING = [
    {"type": "light", "color_modes": ["brightness", "rgb"]},
    {"type": "climate", "modes": ["off", "heat", "cool", "auto"], "fan_modes": ["auto", "low", "high"]},
    {"type": "cover", "device_class": "shutter"},
    {"type": "media", "device_class": "tv"},
    {"type": "appliance", "device_class": "washer"},
    {"type": "text", "label": "Program neve", "access": ["read"]},
]


class BrowserCoreTest(unittest.TestCase):
    def test_every_driver_loads_with_the_core_modules_the_browser_has(self):
        """The Dev Tool's browser gets only the drivers/_core modules listed in devtool/src/python.ts: a driver (or its
        mock) importing another one at its start would not load there."""
        listed = re.search(r"_core/\{([^}]*)\}\.py", (ROOT / "devtool" / "src" / "python.ts").read_text(encoding="utf-8")).group(1)
        script = (
            "import importlib, sys\n"
            "listed = sys.argv[1].split(',')\n"
            "class Browser:\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name.startswith('drivers._core.') and name.split('.')[2] not in listed:\n"
            "            raise ModuleNotFoundError('not in python.ts: ' + name)\n"
            "sys.meta_path.insert(0, Browser())\n"
            "for driver in sys.argv[2:]:\n"
            "    for part in ('driver', 'mock'):\n"
            "        try:\n"
            "            importlib.import_module('drivers.%s.%s' % (driver, part))\n"
            "        except ModuleNotFoundError as error:\n"
            "            print(driver, part, error)\n")
        drivers = sorted(path.parent.name for path in (ROOT / "drivers").glob("*/manifest.json"))
        done = subprocess.run([sys.executable, "-c", script, listed, *drivers], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))


class SkeletonTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def run_driver(self, driver_id, capabilities):
        manifest, models = descriptions(driver_id, capabilities)
        self.assertIsNone(simulator.validate(json.dumps(manifest), json.dumps(models)))
        files = simulator.make_folder(json.dumps(manifest), json.dumps(models), "Párásító")
        return json.loads(files), json.loads(simulator.start(driver_id, files, root=self.temp.name))

    def test_every_capability_starts_with_a_state_the_catalogue_accepts(self):
        for name, capabilities in (("dt_plug", PLUG), ("dt_humid", HUMIDIFIER), ("dt_all", EVERYTHING)):
            with self.subTest(name):
                _, report = self.run_driver(name, capabilities)
                device = report["device"]
                self.assertTrue(device["online"])
                catalog = default_catalog()
                for raw, item in zip(capabilities, device["channels"][0]["capabilities"]):
                    instance = schema.capability_from(raw, "test")
                    for prop, value in item["state"].items():
                        catalog.check_value(instance, prop, value)
                    self.assertEqual(set(item["state"]), set(catalog.spec(instance.type)["properties"]))

    def test_commands_go_through_the_driver_and_its_protocol(self):
        _, report = self.run_driver("dt_plug", PLUG)
        answer = json.loads(simulator.command(1, "switch", 1, json.dumps({"set": {"on": False}})))
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["messages"], [{"method": "set", "target": "1/switch/1", "values": {"on": False}}])
        switch, meter = answer["device"]["channels"][0]["capabilities"]
        self.assertEqual(switch["state"], {"on": False})
        self.assertEqual(meter["state"]["power"], 0.0, "the mock's switched-off plug draws no power")
        answer = json.loads(simulator.command(1, "switch", 1, json.dumps({"set": {"on": True}})))
        self.assertEqual(answer["device"]["channels"][0]["capabilities"][1]["state"]["power"], 45.2, "switched on, it draws again")

    def test_a_value_the_catalogue_refuses_never_reaches_the_device(self):
        self.run_driver("dt_humid", HUMIDIFIER)
        for capability, value in (("number", 72), ("number", 33), ("enum", "turbo"), ("binary", "yes")):
            with self.subTest(capability=capability, value=value):
                answer = json.loads(simulator.command(1, capability, 1, json.dumps({"set": {"value": value}})))
                self.assertFalse(answer["ok"])
                self.assertEqual(answer["error"], "invalid_value")
                self.assertEqual(answer["messages"], [])

    def test_a_saved_file_keeps_the_state_unless_reset(self):
        files, _ = self.run_driver("dt_plug", PLUG)
        simulator.command(1, "switch", 1, json.dumps({"set": {"on": False}}))
        files["driver.py"] += "\n# saved again\n"
        kept = json.loads(simulator.start("dt_plug", json.dumps(files), root=self.temp.name, keep_state=True))
        self.assertFalse(kept["device"]["channels"][0]["capabilities"][0]["state"]["on"])
        fresh = json.loads(simulator.start("dt_plug", json.dumps(files), root=self.temp.name))
        self.assertTrue(fresh["device"]["channels"][0]["capabilities"][0]["state"]["on"])

    def test_a_feature_added_to_models_json_starts_plausible(self):
        files, _ = self.run_driver("dt_plug", PLUG)
        simulator.command(1, "switch", 1, json.dumps({"set": {"on": False}}))
        models = json.loads(files["models.json"])
        models["models"][0]["channels"][0]["capabilities"].append({"type": "sensor:temperature"})
        files["models.json"] = json.dumps(models)
        report = json.loads(simulator.start("dt_plug", json.dumps(files), root=self.temp.name, keep_state=True))
        switch, _, sensor = report["device"]["channels"][0]["capabilities"]
        self.assertFalse(switch["state"]["on"])
        self.assertEqual(sensor["state"], {"value": 21.5})

    def test_actions_and_two_buttons(self):
        self.run_driver("dt_humid", HUMIDIFIER)
        answer = json.loads(simulator.command(1, "button", 2, json.dumps({"action": "press", "args": {}})))
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["messages"][0]["target"], "1/button/2")
        self.run_driver("dt_all", EVERYTHING)
        answer = json.loads(simulator.command(1, "cover", 1, json.dumps({"action": "open", "args": {}})))
        cover = [item for item in answer["device"]["channels"][0]["capabilities"] if item["type"] == "cover"][0]
        self.assertEqual(cover["state"]["position"], 100)

    def test_the_folder_is_complete_and_its_command_line_runs(self):
        files, _ = self.run_driver("dt_plug", PLUG)
        for name in ("__init__.py", "protocol.py", "connection.py", "driver.py", "mock.py", "diagnostics.py", "__main__.py",
                     "manifest.json", "models.json", "strings.hu.json", "NOTES.md", "fixtures/state.json"):
            self.assertIn(name, files)
        strings = json.loads(files["strings.hu.json"])
        self.assertEqual(strings["name"], "Párásító")
        self.assertIn("unreachable", strings["errors"])
        package = Path(self.temp.name) / "pkg"
        (package / "drivers").mkdir(parents=True)
        (package / "drivers" / "__init__.py").write_text("")
        try:
            (package / "drivers" / "_core").symlink_to(ROOT / "drivers" / "_core")
        except OSError:  # Windows without the right to make links: a copy does the same here
            shutil.copytree(ROOT / "drivers" / "_core", package / "drivers" / "_core",
                            ignore=shutil.ignore_patterns("__pycache__"))
        for path, text in files.items():
            target = package / "drivers" / "dt_plug" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        run = subprocess.run([sys.executable, "-m", "drivers.dt_plug", "mock"], cwd=package, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["driver"], "dt_plug")
        run = subprocess.run([sys.executable, "-m", "drivers.dt_plug", "state", "10.0.0.9"], cwd=package, capture_output=True, text=True)
        self.assertEqual(run.returncode, 1, "the real link is not written yet: the device reads as offline")

    def test_the_zip_holds_the_folder(self):
        files, _ = self.run_driver("dt_plug", PLUG)
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(simulator.zip_folder("dt_plug", json.dumps(files)))))
        self.assertEqual(sorted(archive.namelist()), sorted("drivers/dt_plug/" + path for path in files))

    def test_a_zip_opens_again_in_the_editor(self):
        files, _ = self.run_driver("dt_plug", PLUG)
        opened = json.loads(simulator.unzip_folder(simulator.zip_folder("dt_plug", json.dumps(files))))
        self.assertEqual(opened, {"id": "dt_plug", "files": files})

        # A hand-made archive: the folder at any depth, caches and other files left out.
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("dt_plug/manifest.json", files["manifest.json"])
            archive.writestr("dt_plug/driver.py", files["driver.py"])
            archive.writestr("dt_plug/__pycache__/driver.cpython-311.pyc", "x")
            archive.writestr("dt_plug/photo.png", "x")
            archive.writestr("README.md", "outside the folder")
        opened = json.loads(simulator.unzip_folder(base64.b64encode(data.getvalue()).decode("ascii")))
        self.assertEqual(sorted(opened["files"]), ["driver.py", "manifest.json"])

        self.assertEqual(json.loads(simulator.unzip_folder(base64.b64encode(b"no zip").decode("ascii"))), {"error": "not_zip"})
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("driver.py", "")
        self.assertEqual(json.loads(simulator.unzip_folder(base64.b64encode(data.getvalue()).decode("ascii"))), {"error": "no_manifest"})

    def test_the_device_tells_how_many_channels(self):
        """A row whose length the device tells: models.json describes one channel, the device reports six; every one
        shows, like the pattern, and takes commands; the choice's values keep their Hungarian names."""
        pattern = [{"type": "switch", "device_class": "generic"},
                   {"type": "enum", "label": "Fault code", "access": ["read"], "values": ["rendben", "alacsony_nyomas"]}]
        manifest, models = descriptions("dt_row", pattern)
        self.assertIsNone(simulator.validate(json.dumps(manifest), json.dumps(models)))
        files = json.loads(simulator.make_folder(json.dumps(manifest), json.dumps(models), "Szelepsor",
                                                 json.dumps({"value_names": {"alacsony_nyomas": "Alacsony nyomás"}, "example_channels": 6})))
        self.assertEqual(json.loads(files["strings.hu.json"])["values"], {"alacsony_nyomas": "Alacsony nyomás"})
        report = json.loads(simulator.start("dt_row", json.dumps(files), root=self.temp.name))
        channels = report["device"]["channels"]
        self.assertEqual([channel["index"] for channel in channels], [1, 2, 3, 4, 5, 6])
        self.assertTrue(all([item["type"] for item in channel["capabilities"]] == ["switch", "enum"] for channel in channels))
        answer = json.loads(simulator.command(6, "switch", 1, json.dumps({"set": {"on": False}})))
        self.assertTrue(answer["ok"], answer)
        sixth = next(channel for channel in answer["device"]["channels"] if channel["index"] == 6)
        self.assertIs(sixth["capabilities"][0]["state"]["on"], False)
        refused = json.loads(simulator.command(7, "switch", 1, json.dumps({"set": {"on": True}})))
        self.assertEqual(refused.get("error"), "unsupported", "a channel the device does not report is not there")

    def test_alike_channels_read_differently(self):
        manifest, models = descriptions("dt_strip", PLUG)
        models["models"][0]["channels"] = [{"channel": n, "capabilities": PLUG} for n in range(1, 6)]
        files = json.loads(simulator.make_folder(json.dumps(manifest), json.dumps(models), "Power strip"))
        state = json.loads(files["fixtures/state.json"])
        powers = [state["%d/power_meter/1" % n]["power"] for n in range(1, 6)]
        self.assertEqual(len(set(powers)), 5, powers)
        self.assertTrue(all(power >= 0 for power in powers))

    def test_class_names(self):
        self.assertEqual(skeleton.class_name("pelda_kft_smart_plug"), "PeldaKftSmartPlug")


if __name__ == "__main__":
    unittest.main()


class CheckTest(unittest.TestCase):
    """The editor's Check button (devtool/python/check.py) runs the repository's rules on the folder it holds."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def run_check(self, driver_id, files):
        # check() reloads the driver's modules; the other tests keep the ones they imported (and patch).
        mine = lambda name: name == "drivers." + driver_id or name.startswith("drivers.%s." % driver_id)
        before = {name: module for name, module in sys.modules.items() if mine(name)}
        try:
            return {item["id"]: item for item in json.loads(check.check(driver_id, json.dumps(files), base=self.temp.name))}
        finally:
            for name in [name for name in sys.modules if mine(name)]:
                del sys.modules[name]
            sys.modules.update(before)

    def folder(self, driver_id, capabilities):
        manifest, models = descriptions(driver_id, capabilities)
        return json.loads(simulator.make_folder(json.dumps(manifest), json.dumps(models), "Socket"))

    def test_a_new_skeleton_runs_but_waits_for_its_real_link(self):
        files = self.folder("dt_check_ok", PLUG)
        results = self.run_check("dt_check_ok", files)
        self.assertEqual({key: item["problems"] for key, item in results.items() if key != "link"},
                         {"files": [], "strings": [], "imports": [], "mock": []})
        self.assertEqual([problem.split(":")[0] for problem in results["link"]["problems"]],
                         ["protocol.py", "connection.py", "__init__.py"],
                         "the skeleton's placeholder protocol, link and description are not a driver to submit")
        # Once the contributor wrote them (the skeleton's words gone), every check passes.
        written = dict(files)
        for path, words in check.PLACEHOLDERS.items():
            written[path] = written[path].replace(words, "The device's own link, from the maker's documentation.")
        results = self.run_check("dt_check_ok", written)
        self.assertTrue(all(item["ok"] for item in results.values()), results)

    def test_the_repository_drivers_pass_it_too(self):
        for folder in sorted(path for path in (ROOT / "drivers").iterdir() if (path / "manifest.json").exists()):
            with self.subTest(driver=folder.name):
                files = {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8") for path in folder.rglob("*")
                         if path.is_file() and not package._skipped(path.relative_to(folder))}
                results = self.run_check(folder.name, files)
                for key in ("files", "strings", "imports", "mock", "link"):
                    self.assertEqual(results[key]["problems"], [], key)
                    self.assertTrue(results[key]["ok"], key)

    def test_each_rule_is_found(self):
        files = self.folder("dt_check_bad", PLUG)
        strings = json.loads(files["strings.hu.json"])
        strings["errors"] = {"no_such_code": "x"}
        manifest = json.loads(files["manifest.json"])
        manifest["errors"] = {"no_such_code": "x"}  # in both languages: only the code itself is wrong
        broken = dict(files, **{"strings.hu.json": json.dumps(strings), "manifest.json": json.dumps(manifest), "protocol.py": files["protocol.py"] + "\nimport no_such_module\n",
                                 "notes.py": 'API_KEY = "abcdef123456"\n'})
        results = self.run_check("dt_check_bad", broken)
        self.assertIn("seems to hold a password or token", " ".join(results["files"]["problems"]))
        self.assertTrue(results["imports"]["skipped"], "no import before the files are right")
        self.assertEqual(len(results["strings"]["problems"]), 2)

        del broken["notes.py"]
        results = self.run_check("dt_check_bad", broken)
        problems = results["imports"]["problems"]
        self.assertIn("protocol.py: ModuleNotFoundError: No module named 'no_such_module'", problems)
        self.assertTrue(all("no_such_module" in problem for problem in problems), problems)
        self.assertTrue(results["mock"]["skipped"])

        broken = dict(files, **{"driver.py": files["driver.py"].replace("def diagnostics(self, device: dict) -> dict:",
                                                                         "def diagnostics(self, device: dict) -> dict:\n        return dict(device)\n")})
        results = self.run_check("dt_check_bad", broken)
        self.assertEqual(results["mock"]["problems"], ["diagnostics() gives back a secret of the device record (key, token or password)"])

    def test_every_ui_text_needs_its_hungarian_where_the_ui_looks(self):
        """A label, a describing model name, the manifest's account, address hint and difficulty note: each has its
        Hungarian in strings.hu.json; a translation under a key the UI does not read is found too."""
        files = self.folder("dt_check_hu", PLUG)
        self.assertEqual(self.run_check("dt_check_hu", files)["strings"]["problems"], [])
        manifest, models = json.loads(files["manifest.json"]), json.loads(files["models.json"])
        strings = json.loads(files["strings.hu.json"])
        manifest.update(account="Device password", account_login="key", address_hint="Its IP address.",
                        difficulty={"level": "hard", "note": "A firmware update first."})
        models["models"][0]["name"] = "Example smart plug"
        models["models"][0]["channels"][0]["capabilities"][0]["label"] = "Relay state"
        strings["difficulty"] = {"A firmware update first.": "Előbb firmware-frissítés."}  # the wrong place
        results = self.run_check("dt_check_hu", dict(files, **{"manifest.json": json.dumps(manifest),
                                                                "models.json": json.dumps(models),
                                                                "strings.hu.json": json.dumps(strings)}))
        problems = results["strings"]["problems"]
        for words in ("'difficulty' is not read by the UI", "account is missing", "address_hint is missing",
                      "the model 'Example smart plug'", "the difficulty note 'A firmware update first.'",
                      "the label 'Relay state'"):
            self.assertTrue(any(words in problem for problem in problems), (words, problems))
        strings.pop("difficulty")
        strings.update(account="Az eszköz jelszava", address_hint="Az IP-címe.", models={"Example smart plug": "Példa konnektor"})
        strings["labels"].update({"A firmware update first.": "Előbb firmware-frissítés.", "Relay {n}": "Relé {n}",
                                  "Relay state": "Relé állapota"})
        results = self.run_check("dt_check_hu", dict(files, **{"manifest.json": json.dumps(manifest),
                                                                "models.json": json.dumps(models),
                                                                "strings.hu.json": json.dumps(strings)}))
        self.assertEqual(results["strings"]["problems"], [])

    def test_a_command_that_breaks_the_driver_is_found(self):
        """Each settable feature gets one command on the mock: a driver that breaks on it (as the iTag's beep did in
        the browser, where no thread can start) does not pass; a refusal (DriverError) does."""
        files = self.folder("dt_check_cmd", PLUG)
        code = files["driver.py"]
        start = code.index("def execute(")
        body = code.index(":\n", start) + 2
        broken = dict(files, **{"driver.py": code[:body] + '        raise RuntimeError("can\'t start new thread")\n' + code[body:]})
        problems = self.run_check("dt_check_cmd", broken)["mock"]["problems"]
        self.assertTrue(problems and all("breaks the driver: RuntimeError: can't start new thread" in item for item in problems), problems)
        refusing = dict(files, **{"driver.py": code[:body] + '        raise DriverError("unsupported", "no")\n' + code[body:]})
        if "DriverError" not in code[:start]:
            refusing["driver.py"] = "from drivers._core.errors import DriverError\n" + refusing["driver.py"]
        self.assertEqual(self.run_check("dt_check_cmd", refusing)["mock"]["problems"], [])

    def test_the_repository_folder_is_never_written(self):
        before = sorted(path.name for path in (ROOT / "drivers").iterdir())
        self.run_check("dt_check_ok", self.folder("dt_check_ok", PLUG))
        self.assertEqual(sorted(path.name for path in (ROOT / "drivers").iterdir()), before)


class PublishTest(unittest.TestCase):
    """Only the driver's own folder reaches its branch; the working copy is never touched."""

    def setUp(self):
        import shutil
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        (self.repo / "drivers").mkdir(parents=True)
        shutil.copytree(ROOT / "drivers" / "_core", self.repo / "drivers" / "_core", ignore=shutil.ignore_patterns("__pycache__"))
        (self.repo / "drivers" / "__init__.py").write_text("")
        (self.repo / "README.md").write_text("base\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "dev@example.invalid")
        self.git("config", "user.name", "Dev")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        manifest, models = descriptions("dt_pub", PLUG)
        for path, text in skeleton.make_folder(manifest, models, "Socket").items():
            target = self.repo / "drivers" / "dt_pub" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()

    def publish(self):
        import publish
        lines = []
        return publish.publish(self.repo, "dt_pub", base="main", fetch=False, out=lines.append), lines

    def test_only_the_folder_goes_on_the_branch(self):
        (self.repo / "README.md").write_text("changed by the contributor\n")
        (self.repo / "notes.txt").write_text("private\n")
        (self.repo / "drivers" / "dt_pub" / "__pycache__").mkdir()
        (self.repo / "drivers" / "dt_pub" / "__pycache__" / "driver.cpython-311.pyc").write_bytes(b"x")
        (self.repo / "drivers" / "dt_pub" / ".DS_Store").write_bytes(b"x")
        branch, lines = self.publish()
        self.assertEqual(branch, "driver/dt_pub")
        changed = self.git("diff", "--name-only", "main", branch).splitlines()
        self.assertTrue(changed and all(name.startswith("drivers/dt_pub/") for name in changed), changed)
        self.assertIn("drivers/dt_pub/driver.py", changed)
        self.assertFalse(any("__pycache__" in name or ".DS_Store" in name for name in changed))
        self.assertEqual(self.git("show", "%s:README.md" % branch), "base")
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD"), "main", "the working copy stays on its branch")
        self.assertEqual((self.repo / "README.md").read_text(), "changed by the contributor\n")
        self.assertTrue(any("left out" in line for line in lines))

    def test_a_second_publish_carries_on_the_branch_and_deletes_too(self):
        self.publish()
        (self.repo / "drivers" / "dt_pub" / "NOTES.md").unlink()
        (self.repo / "drivers" / "dt_pub" / "protocol.py").write_text(
            (self.repo / "drivers" / "dt_pub" / "protocol.py").read_text() + "\n# the real protocol, step 1\n")
        self.publish()
        log = self.git("log", "--format=%s", "driver/dt_pub").splitlines()
        self.assertEqual(log[:2], ["dt_pub: driver from the contributor tool"] * 2)
        files = self.git("ls-tree", "-r", "--name-only", "driver/dt_pub").splitlines()
        self.assertNotIn("drivers/dt_pub/NOTES.md", files)
        self.assertIn("the real protocol", self.git("show", "driver/dt_pub:drivers/dt_pub/protocol.py"))

    def test_a_broken_driver_or_a_secret_stops_it(self):
        import publish
        driver = self.repo / "drivers" / "dt_pub" / "connection.py"
        driver.write_text(driver.read_text() + '\nPASSWORD = "hunter2-very-secret"\n')
        with self.assertRaisesRegex(RuntimeError, "password or token"):
            self.publish()
        driver.write_text(driver.read_text().replace('PASSWORD = "hunter2-very-secret"', "def broken(:"))
        with self.assertRaisesRegex(RuntimeError, "SyntaxError"):
            self.publish()
        self.assertEqual(self.git("branch", "--list", "driver/*"), "")
        manifest = self.repo / "drivers" / "dt_pub" / "manifest.json"
        manifest.write_text(manifest.read_text().replace('"wifi"', '"carrier_pigeon"'))
        self.assertIn("transport", " ".join(publish.package.collect(self.repo, "dt_pub")["problems"]))


def schema_errors(value, rule, root, path="$"):
    """A small JSON Schema (draft-07) check covering the keywords devtool/schemas use; [] when valid."""
    if "$ref" in rule:
        target = root
        for part in rule["$ref"].lstrip("#/").split("/"):
            target = target[part]
        return schema_errors(value, target, root, path)
    errors = []
    kinds = {"object": dict, "array": list, "string": str, "boolean": bool}
    if "type" in rule:
        if rule["type"] == "integer":
            ok = type(value) is int
        elif rule["type"] == "number":
            ok = type(value) in (int, float)
        else:
            ok = isinstance(value, kinds[rule["type"]]) and not (rule["type"] != "boolean" and type(value) is bool)
        if not ok:
            return ["%s: not %s" % (path, rule["type"])]
    if "const" in rule and value != rule["const"]:
        errors.append("%s: not %r" % (path, rule["const"]))
    if "enum" in rule and value not in rule["enum"]:
        errors.append("%s: %r not in %s" % (path, value, rule["enum"]))
    if "oneOf" in rule:
        passing = [option for option in rule["oneOf"] if not schema_errors(value, option, root, path)]
        if len(passing) != 1:
            errors.append("%s: matches %d of oneOf" % (path, len(passing)))
    if isinstance(value, str):
        if "pattern" in rule and not re.search(rule["pattern"], value):
            errors.append("%s: %r does not match %s" % (path, value, rule["pattern"]))
        if len(value) < rule.get("minLength", 0) or len(value) > rule.get("maxLength", 10 ** 9):
            errors.append("%s: length" % path)
    if type(value) in (int, float):
        if value < rule.get("minimum", -10 ** 18) or value > rule.get("maximum", 10 ** 18):
            errors.append("%s: out of range" % path)
        if "exclusiveMinimum" in rule and value <= rule["exclusiveMinimum"]:
            errors.append("%s: out of range" % path)
    if isinstance(value, list):
        if len(value) < rule.get("minItems", 0):
            errors.append("%s: too few items" % path)
        if rule.get("uniqueItems") and len({json.dumps(item, sort_keys=True) for item in value}) != len(value):
            errors.append("%s: items repeat" % path)
        for index, item in enumerate(value):
            if "items" in rule:
                errors += schema_errors(item, rule["items"], root, "%s[%d]" % (path, index))
    if isinstance(value, dict):
        if not rule.get("minProperties", 0) <= len(value) <= rule.get("maxProperties", 10 ** 9):
            errors.append("%s: number of keys" % path)
        errors += ["%s: missing %s" % (path, key) for key in rule.get("required", []) if key not in value]
        known = rule.get("properties", {})
        for key, item in value.items():
            if "propertyNames" in rule:
                errors += schema_errors(key, rule["propertyNames"], root, "%s.<key>" % path)
            if key in known:
                errors += schema_errors(item, known[key], root, "%s.%s" % (path, key))
            elif rule.get("additionalProperties") is False:
                errors.append("%s: unknown key %s" % (path, key))
            elif isinstance(rule.get("additionalProperties"), dict):
                errors += schema_errors(item, rule["additionalProperties"], root, "%s.%s" % (path, key))
    return errors


class EditorSchemaTest(unittest.TestCase):
    """The schemas VSCode completes and checks with: made from the catalogue, valid for every driver, strict."""

    @classmethod
    def setUpClass(cls):
        import schemas
        cls.schemas = schemas
        cls.made = schemas.made()

    def test_the_committed_schemas_are_the_made_ones(self):
        for name, value in self.made.items():
            with self.subTest(name):
                committed = (ROOT / "devtool" / "schemas" / name).read_text(encoding="utf-8")
                self.assertEqual(committed, self.schemas.text(value),
                                 "the catalogue or schema.py changed: run python devtool/python/schemas.py")

    def test_every_driver_and_every_generated_skeleton_is_valid(self):
        files = {"manifest.json": "manifest.schema.json", "models.json": "models.schema.json", "strings.hu.json": "strings.schema.json"}
        for folder in sorted(path.parent for path in (ROOT / "drivers").glob("*/manifest.json")):
            for name, schema_name in files.items():
                with self.subTest(driver=folder.name, file=name):
                    rule = self.made[schema_name]
                    self.assertEqual(schema_errors(json.loads((folder / name).read_text(encoding="utf-8")), rule, rule), [])
        for driver_id, capabilities in (("dt_plug", PLUG), ("dt_humid", HUMIDIFIER), ("dt_all", EVERYTHING)):
            manifest, models = descriptions(driver_id, capabilities)
            made = skeleton.make_folder(manifest, models, "Párásító", {"alacsony_nyomas": "Alacsony nyomás"}, 3)
            for name, schema_name in files.items():
                with self.subTest(skeleton=driver_id, file=name):
                    rule = self.made[schema_name]
                    self.assertEqual(schema_errors(json.loads(made[name]), rule, rule), [])

    def test_mistakes_are_caught_while_typing(self):
        rule = self.made["models.schema.json"]
        _, models = descriptions("dt_x", PLUG)
        for capability in ({"type": "swich"}, {"type": "switch", "device_class": "toaster"}, {"type": "sensor:tempreature"},
                           {"type": "light", "color_modes": ["ultraviolet"]}, {"type": "enum", "values": ["naïve"]},
                           {"type": "switch", "brightness": 5}):
            with self.subTest(capability):
                models["models"][0]["channels"][0]["capabilities"] = [capability]
                self.assertNotEqual(schema_errors(models, rule, rule), [])
        manifest_rule = self.made["manifest.schema.json"]
        manifest, _ = descriptions("dt_x", PLUG)
        for change in ({"transport": "carrier_pigeon"}, {"id": "Bad-Id"}, {"quality": "platinum"}, {"extra": 1}):
            with self.subTest(change):
                self.assertNotEqual(schema_errors(dict(manifest, **change), manifest_rule, manifest_rule), [])

    def test_feature_names_come_from_the_app(self):
        names = self.schemas.labels()
        self.assertEqual(names["cap.light"], "Light")
        self.assertEqual(names["sensor.temperature"], "Temperature")
        titles = [variant["title"] for variant in self.made["models.schema.json"]["definitions"]["capability"]["oneOf"]]
        self.assertIn("Light (light)", titles)

    def test_vscode_uses_them(self):
        settings = json.loads((ROOT / ".vscode" / "settings.json").read_text(encoding="utf-8"))
        mapped = {item["url"]: item["fileMatch"] for item in settings["json.schemas"]}
        self.assertEqual(mapped["./devtool/schemas/models.schema.json"], ["drivers/*/models.json"])
        self.assertEqual(mapped["./devtool/schemas/manifest.schema.json"], ["drivers/*/manifest.json"])
