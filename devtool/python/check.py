"""The contributor tool's "Check" button: what a driver folder has to pass before it goes to the repository, run in
the browser (Pyodide) on the folder the editor holds. The same rules as the repository applies:

- files: package.collect (the files a publish takes, the required ones, size, secrets) and through it the
  integration rules of the controllers (schema.load_driver_folder, the id is the folder's name);
- strings: strings.hu.json names the device kind and says what "unreachable" means, with known error codes only
  (tests/test_driver_rules.py EveryDriverTest keeps the repository's drivers to the same);
- imports: every module of the driver imports (publish.importable does the same in a fresh Python);
- mock: the driver reads its own mock, and its diagnostics hold no secret of the device record;
- link: the real link is written: protocol.py and connection.py are no longer the skeleton's placeholders (a driver
  that only talks to its mock is not even "draft": that level asks for the protocol from the maker's description).

check() takes the folder as JSON text ({path: text}) and returns JSON: [{"id", "ok", "problems": [...]}, ...]. The
folder is written to <base>/drivers/<id>: in the browser base is Pyodide's home (next to the drivers package); the
tests give a temporary one, so the repository's own drivers/ folder is never written.
"""

import importlib
import json
import os
import re
import sys

import package
import simulator

import drivers
from drivers._core.errors import ERROR_CODES

SECRET = "S3CR3T-0123456789abcdef"
SECRET_RECORD = {"id": "sim-check", "name": "check", "address": "simulated", "ip": "127.0.0.1:1", "key": SECRET,
                 "token": SECRET, "password": SECRET}


def _strings(files):
    try:
        strings = json.loads(files.get("strings.hu.json", ""))
    except ValueError as error:
        return ["strings.hu.json: not JSON (%s)" % error]
    problems = []
    if not strings.get("name"):
        problems.append("strings.hu.json: needs a name (the device kind shown in the UI)")
    errors = strings.get("errors") or {}
    problems += ["strings.hu.json: an error text for an unknown code: %s" % code for code in errors if code not in ERROR_CODES]
    if "unreachable" not in errors:
        problems.append("strings.hu.json: errors.unreachable is missing (what 'unreachable' means for this device)")
    try:
        english = json.loads(files.get("manifest.json", "{}")).get("errors") or {}
    except (ValueError, AttributeError):
        english = {}
    # Both languages: the English of each error text in the manifest, its Hungarian here.
    problems += ["manifest.json: errors.%s (English) is missing; its Hungarian is in strings.hu.json" % code
                 for code in sorted(set(errors) - set(english))]
    problems += ["strings.hu.json: errors.%s (Hungarian) is missing; its English is in manifest.json" % code
                 for code in sorted(set(english) - set(errors))]
    # An enum's English titles (models.json) are shown by their Hungarian in "labels".
    try:
        models = json.loads(files.get("models.json", "{}"))
    except ValueError:
        models = {}
    labels = strings.get("labels") or {}
    problems += ["strings.hu.json: labels has no Hungarian for the enum title %r" % title
                 for title in sorted(_titles(models)) if title not in labels and re.search(r"[A-Za-z]", title)]
    try:
        manifest = json.loads(files.get("manifest.json", "{}"))
    except ValueError:
        manifest = {}
    return problems + _hungarian(strings, manifest if isinstance(manifest, dict) else {},
                                 models if isinstance(models, dict) else {})


# What the UI reads from a strings.hu.json (shared/ui/src/capabilities/driverData.ts StringsFile), and the driver's own
# words kept with it ("pairing": a step's text; "classes": a sensor class's name).
STRINGS_KEYS = {"name", "title", "description", "pairing", "errors", "labels", "models", "values", "setup", "account",
                "address_hint", "account_help", "effects", "apps", "channels", "classes"}


def _translated(text, labels):
    """Whether the UI finds a Hungarian for a driver's English text in "labels": exactly, or by a {placeholder}
    template ("Input {n}" -> "Bemenet {n}"), as driverLabel() does."""
    if text in labels:
        return True
    for english in labels:
        if "{" in english:
            pattern = re.sub(r"\\\{\w+\\\}", "(.+?)", re.escape(english))
            if re.fullmatch(pattern, text):
                return True
    return False


def _hungarian(strings, manifest, models):
    """Every English text the UI shows from the driver's files has its Hungarian where the UI looks for it."""
    problems = ["strings.hu.json: %r is not read by the UI (a difficulty note, a label or a name goes into \"labels\")"
                % key for key in sorted(set(strings) - STRINGS_KEYS)]
    labels = strings.get("labels") or {}
    for key, english in (("title", manifest.get("name")), ("description", manifest.get("description")),
                         ("account", manifest.get("account")), ("address_hint", manifest.get("address_hint")),
                         ("account_help", (manifest.get("account_help") or {}).get("text"))):
        bare_name = key == "title" and english and not re.search(r"\b[a-z]{3,}\b", english)  # "Shelly": the same in Hungarian
        if english and not strings.get(key) and not bare_name:
            problems.append("strings.hu.json: %s is missing (the Hungarian of the manifest's %s)"
                            % (key, "name" if key == "title" else key))
    for label in sorted(set(manifest.get("channels") or {}) ^ set(strings.get("channels") or {})):
        problems.append("channels: %r needs its name both in the manifest (English) and in strings.hu.json (Hungarian)" % label)
    notes = [(manifest.get("difficulty") or {}).get("note")]
    layouts = list((models.get("templates") or {}).values())
    for model in models.get("models") or []:
        if not isinstance(model, dict):
            continue
        name = model.get("name")
        # A name with a describing English word ("single-phase inverter") needs its Hungarian; a bare product name
        # ("Shelly Plus 1", "4moms mamaRoo") is the same in both languages.
        if name and re.search(r"\b[a-z]{3,}\b", name) and name not in (strings.get("models") or {}):
            problems.append("strings.hu.json: models has no Hungarian for the model %r" % name)
        if name and model.get("setup") and name not in (strings.get("setup") or {}):
            problems.append("strings.hu.json: setup has no Hungarian for the model %r" % name)
        notes.append((model.get("difficulty") or {}).get("note"))
        layouts.append(model.get("channels") or [])
    problems += ["strings.hu.json: labels has no Hungarian for the difficulty note %r" % note
                 for note in sorted({note for note in notes if isinstance(note, str) and note})
                 if not _translated(note, labels)]
    links = ((manifest.get("account_help") or {}).get("links") or []) if isinstance(manifest.get("account_help"), dict) else []
    problems += ["strings.hu.json: labels has no Hungarian for the account help's link %r" % link["label"]
                 for link in links if isinstance(link, dict) and isinstance(link.get("label"), str)
                 and re.search(r"\b[a-z]{3,}\b", link["label"]) and not _translated(link["label"], labels)]
    missing = set()
    for layout in layouts:
        for channel in layout if isinstance(layout, list) else []:
            if not isinstance(channel, dict):
                continue
            for item in channel.get("capabilities") or []:
                for key in ("label", "group"):  # its name and its panel's name
                    text = item.get(key) if isinstance(item, dict) else None
                    if isinstance(text, str) and re.search(r"[A-Za-z]", text) and not _translated(text, labels):
                        missing.add(text)
    problems += ["strings.hu.json: labels has no Hungarian for the label %r" % text for text in sorted(missing)]
    return problems


def _titles(node):
    """Every enum title (options "titles") in a models.json."""
    found = set()
    if isinstance(node, dict):
        if isinstance(node.get("titles"), dict):
            found.update(title for title in node["titles"].values() if isinstance(title, str))
        for value in node.values():
            found |= _titles(value)
    elif isinstance(node, list):
        for value in node:
            found |= _titles(value)
    return found


def _imports(driver_id, files):
    problems = []
    for path in sorted(files):
        if not path.endswith(".py") or path == "__main__.py":
            continue
        name = "drivers.%s.%s" % (driver_id, path[:-3].replace("/", ".")) if path != "__init__.py" else "drivers." + driver_id
        try:
            importlib.import_module(name)
        except Exception as error:  # noqa: BLE001 - any error of the contributor's code is the finding
            problems.append("%s: %s: %s" % (path, type(error).__name__, error))
    if "__main__.py" in files:
        try:
            compile(files["__main__.py"], "__main__.py", "exec")
        except SyntaxError as error:
            problems.append("__main__.py: SyntaxError: %s (line %s)" % (error.msg, error.lineno))
    return problems


def _mock(driver_id, files, root):
    try:
        report = json.loads(simulator.start(driver_id, json.dumps(files), root=root))
    except Exception as error:  # noqa: BLE001
        return ["the driver does not run on its mock: %s: %s" % (type(error).__name__, error)]
    problems = []
    if not report["device"].get("channels"):
        problems.append("the driver reports no channel")
    driver = simulator._session["driver"]
    try:
        diagnostics = json.dumps(driver.diagnostics(dict(SECRET_RECORD)), default=str)
    except Exception as error:  # noqa: BLE001
        problems.append("diagnostics(): %s: %s" % (type(error).__name__, error))
    else:
        if SECRET in diagnostics:
            problems.append("diagnostics() gives back a secret of the device record (key, token or password)")
    return problems + _commands(report["device"])


def _writable_value(spec, options, state):
    """One property a user may set, and a value the catalogue accepts for it (a bool flipped, else the current
    value): {name: value}, or None."""
    for name, prop in (spec.get("properties") or {}).items():
        access = prop.get("access")
        if access == "from_options":
            access = (options or {}).get("access") or []
        if "write" not in (access or []):
            continue
        current = (state or {}).get(name)
        if prop.get("type") == "bool":
            return {name: not bool(current)}
        if current is not None and prop.get("type") in ("number", "enum", "text"):
            return {name: current}
    return None


def _commands(device):
    """Every capability a user may set gets one command on the mock, as the app's controls would send it: the
    driver may refuse it (a DriverError), but it must not break (e.g. a thread the browser's Python cannot start)."""
    from drivers._core.catalog import default_catalog
    catalog, problems = default_catalog(), []
    for channel in device.get("channels") or []:
        for item in channel.get("capabilities") or []:
            try:
                spec = catalog.spec(item["type"].partition(":")[0])
            except Exception:  # noqa: BLE001 - an unknown type is the files step's to tell
                continue
            values = _writable_value(spec, item.get("options"), item.get("state"))
            if values is None:
                continue
            try:
                simulator.command(channel["index"], item["type"], item.get("instance", 1), json.dumps({"set": values}))
            except Exception as error:  # noqa: BLE001
                problems.append("channel %s %s: setting %s breaks the driver: %s: %s"
                                % (channel["index"], item["type"], json.dumps(values), type(error).__name__, error))
    return problems


# The skeleton's own words for its placeholders (devtool/python/skeleton.py): gone once the real link is written.
PLACEHOLDERS = {
    "protocol.py": "Made by the contributor tool as a starting point",
    "connection.py": "Made by the contributor tool: it does not talk to a real device yet",
    "__init__.py": "made with the Perecix Home contributor tool",
}


def _link(files):
    what = {"protocol.py": "messages", "connection.py": "link", "__init__.py": "description (what the driver is, how it talks)"}
    return ["%s: still the skeleton's placeholder; write the device's own %s (see its first lines)"
            % (path, what[path]) for path, words in PLACEHOLDERS.items() if words in files.get(path, "")]


def check(driver_id, files_text, base=None):
    """Every check on the folder -> JSON [{"id", "ok", "problems"}]; a later check is skipped when an earlier one
    it needs failed (no import without valid files)."""
    files = json.loads(files_text)
    base = base or os.path.dirname(simulator.WORK)
    root = os.path.join(base, "drivers")
    if root != simulator.WORK and root not in drivers.__path__:
        drivers.__path__.append(root)
    simulator._write(driver_id, files, root)
    for name in [name for name in sys.modules if name == "drivers." + driver_id or name.startswith("drivers.%s." % driver_id)]:
        del sys.modules[name]
    importlib.invalidate_caches()
    collected = package.collect(base, driver_id)
    results = [{"id": "files", "problems": collected["problems"]}, {"id": "strings", "problems": _strings(files)}]
    if collected["problems"]:
        results += [{"id": "imports", "problems": [], "skipped": True}, {"id": "mock", "problems": [], "skipped": True}]
    else:
        imports = _imports(driver_id, files)
        results.append({"id": "imports", "problems": imports})
        # The editor's running device keeps going: its session is put back after the mock's own run.
        running = dict(simulator._session)
        try:
            results.append({"id": "mock", "problems": [], "skipped": True} if imports else {"id": "mock", "problems": _mock(driver_id, files, root)})
        finally:
            simulator._session.clear()
            simulator._session.update(running)
    results.append({"id": "link", "problems": _link(files)})
    for item in results:
        item["ok"] = not item["problems"] and not item.get("skipped")
    return json.dumps(results)
