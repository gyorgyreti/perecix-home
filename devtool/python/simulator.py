"""The contributor tool's Python side, run in the browser by Pyodide (and by the tests in CPython).

The description files are checked by the very code the central and the controllers run (drivers/_core), and the
new driver itself runs: its folder is written next to the others, its Driver reads and commands its own mock
through the mock's own link (or a plain MockConnection; see drivers/_core/mock.py), so what the tiles show is what
the driver reports. Every function takes and returns
JSON text, so nothing depends on Pyodide's type conversion.
"""

import base64
import importlib
import inspect
import io
import json
import os
import shutil
import sys
import zipfile

import skeleton

import drivers
from drivers._core import schema
from drivers._core.address import Address
from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver
from drivers._core.errors import DriverError
from drivers._core.mock import link_for
from drivers._core.mock import parts as mock_parts

# Where the new driver's folder is written: a folder of the drivers package (Pyodide: next to the others).
WORK = os.path.dirname(os.path.abspath(drivers.__file__))
_session = {}


def validate(manifest_text, models_text):
    """None when both files meet the integration rules, otherwise the first problem (as schema.py words it)."""
    try:
        schema.check_manifest(json.loads(manifest_text))
        schema.check_models(json.loads(models_text), default_catalog())
    except schema.SchemaError as error:
        return str(error)
    return None


def make_folder(manifest_text, models_text, kind_label, extra_text=None):
    """The driver skeleton's files ({path: text}) for the two descriptions; extra: {"value_names", "example_channels"}."""
    extra = json.loads(extra_text) if extra_text else {}
    return json.dumps(skeleton.make_folder(json.loads(manifest_text), json.loads(models_text), kind_label,
                                           extra.get("value_names"), extra.get("example_channels")))


def _write(driver_id, files, root):
    folder = os.path.join(root, driver_id)
    shutil.rmtree(folder, ignore_errors=True)
    for path, text in files.items():
        target = os.path.join(folder, path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(text)


def _only(module, base):
    found = [value for _, value in inspect.getmembers(module, inspect.isclass)
             if issubclass(value, base) and value is not base and value.__module__ == module.__name__]
    if len(found) != 1:
        raise DriverError("unsupported", "%s needs exactly one %s" % (module.__name__, base.__name__))
    return found[0]


def model_fields(models, name):
    """What a stored device of this model would hold (as pairing saves it): its name, and the model's match fields
    that name one thing (a Tuya product, a Shelly app, a Cast class); {} for the first model or an unknown name."""
    model = next((item for item in (models or {}).get("models") or [] if item.get("name") == name), None)
    if model is None:
        return {}
    match = {key: value for key, value in (model.get("match") or {}).items() if isinstance(value, str) and "*" not in value}
    return dict(match, model=model["name"])


def start(driver_id, files_text, root=None, keep_state=False, model=None):
    """Writes the folder, (re)loads the driver and its mock and reads the state once -> {"device", "messages"}.
    keep_state: the simulated device keeps the state it had (a file was saved while trying it), when its mock
    takes a starting state (the skeleton's does). model: the models.json model to simulate (its name; the mock's
    own device by default), made the way a controller makes a simulated device of it (MockDevice.for_record)."""
    previous = _session.get("mock") if keep_state and _session.get("driver_id") == driver_id else None
    root = root or WORK
    if root != WORK and root not in drivers.__path__:
        drivers.__path__.append(root)  # the tests write the folder elsewhere, never into the repository
    files = json.loads(files_text)
    _write(driver_id, files, root)
    try:
        fields = model_fields(json.loads(files.get("models.json") or "{}"), model) if model else {}
    except ValueError:
        fields = {}
    for name in [name for name in sys.modules if name == "drivers." + driver_id or name.startswith("drivers.%s." % driver_id)]:
        del sys.modules[name]
    importlib.invalidate_caches()
    driver_class = _only(importlib.import_module("drivers.%s.driver" % driver_id), Driver)
    mock_class, link_class = mock_parts(importlib.import_module("drivers.%s.mock" % driver_id))
    mock = None
    if previous is not None and isinstance(getattr(previous, "state", None), dict):
        try:
            mock = mock_class(state=previous.state)
        except TypeError:
            mock = None
    mock = mock or (mock_class.for_record(dict(fields, address="simulated")) if fields else mock_class())
    _session.clear()

    def connection(target):
        # One simulated device, one link: made the first time the driver asks for it (with what it passes).
        if "link" not in _session:
            _session["link"] = link_for(link_class, target, mock)
        return _session["link"]
    accepted = inspect.signature(driver_class).parameters
    options = {key: value for key, value in (("connection_factory", connection), ("log", lambda *args: None)) if key in accepted}
    _session.update(driver=driver_class(**options), mock=mock, driver_id=driver_id,
                    record=dict(mock.record_fields(), **fields, id="sim-new", address="simulated", ip="simulated"))
    return _report()


def _shown(value):
    """A protocol message that is not JSON as the editor shows it (bytes as hex)."""
    return value.hex(" ") if isinstance(value, (bytes, bytearray)) else str(value)


def _sent():
    """What the driver sent to its simulated device so far (the protocol messages)."""
    return getattr(_session.get("link"), "requests", [])


def _report(extra=None, since=0):
    driver, record = _session["driver"], _session["record"]
    device = driver.read_state(record).to_dict()
    sent = _sent()
    value = {"device": device, "messages": sent[since:-1] if len(sent) > since else []}
    value.update(extra or {})
    return json.dumps(value, default=_shown)


def command(channel, capability, instance, command_text):
    """One command ({"set": {...}} or {"action", "args"}) through the driver -> the answer, the protocol messages
    it sent and the state read back."""
    since = len(_sent())
    try:
        address = Address(_session["record"]["id"], int(channel), capability, int(instance))
        applied = _session["driver"].execute(_session["record"], address, json.loads(command_text))
    except DriverError as error:
        return json.dumps({"ok": False, "error": error.code, "detail": error.detail, "messages": _sent()[since:]}, default=_shown)
    return _report({"ok": True, "applied": applied}, since)


def snapshot():
    """A camera driver's picture now (Driver.snapshot) -> {"type", "data": base64} or {"error": code}."""
    try:
        data, kind = _session["driver"].snapshot(_session["record"])
    except DriverError as error:
        return json.dumps({"error": error.code})
    return json.dumps({"type": kind, "data": base64.b64encode(data).decode("ascii")})


def event_pictures():
    """The pictures a camera driver kept at its events: [{"id", "at", "event"}], newest first."""
    return json.dumps(_session["driver"].event_pictures(_session["record"]))


def event_picture(picture_id):
    try:
        data, kind = _session["driver"].event_picture(_session["record"], picture_id)
    except DriverError as error:
        return json.dumps({"error": error.code})
    return json.dumps({"type": kind, "data": base64.b64encode(data).decode("ascii")})


def zip_folder(driver_id, files_text):
    """The folder as a zip (base64), drivers/<id>/... inside, ready to drop into the repository."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in sorted(json.loads(files_text).items()):
            archive.writestr("drivers/%s/%s" % (driver_id, path), text)
    return base64.b64encode(data.getvalue()).decode("ascii")


ALLOWED_SUFFIXES = (".py", ".json", ".md")
SKIPPED_PARTS = ("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".vscode", ".idea", ".git", ".DS_Store")


def unzip_folder(data_base64):
    """A driver folder from a zip (base64) -> {"id", "files"} or {"error"}. The folder is where its manifest.json is:
    drivers/<id>/..., <id>/... or the zip's root, as zip_folder or a hand-made archive has it. Only the files a publish
    takes too (code, data, notes; no caches)."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(data_base64)))
    except (ValueError, zipfile.BadZipFile):
        return json.dumps({"error": "not_zip"})
    names = [name for name in archive.namelist() if not name.endswith("/")]
    manifests = sorted((name for name in names if name.split("/")[-1] == "manifest.json"), key=lambda name: name.count("/"))
    if not manifests:
        return json.dumps({"error": "no_manifest"})
    prefix = manifests[0][:-len("manifest.json")]
    files = {}
    for name in names:
        if not name.startswith(prefix):
            continue
        path = name[len(prefix):]
        if any(part in SKIPPED_PARTS for part in path.split("/")) or not path.endswith(ALLOWED_SUFFIXES):
            continue
        try:
            files[path] = archive.read(name).decode("utf-8")
        except UnicodeDecodeError:
            return json.dumps({"error": "not_text", "file": path})
    try:
        driver_id = json.loads(files["manifest.json"]).get("id")
    except (ValueError, AttributeError):
        driver_id = None
    if not isinstance(driver_id, str) or not schema.DRIVER_ID.fullmatch(driver_id):
        return json.dumps({"error": "no_id"})
    return json.dumps({"id": driver_id, "files": files})
