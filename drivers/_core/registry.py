"""The drivers a controller finds on its disk besides the ones wired by hand.

A contributed driver (a drivers/<id>/ folder in the standard layout, e.g. one made by the contributor tool) is
loaded, added by its address, simulated with its own mock and shown without a line anywhere else: its folder is
shipped to the controllers by itself (pairing.driver_files), and this module finds it there.
"""

import importlib
import inspect
import json
import os
import re

from drivers._core import mock
from drivers._core.driver import Driver
from drivers._core.schema import SchemaError, load_driver_folder

# Wired by hand in real_devices.py and simulated_devices.py (their own links, discovery and pairing).
BUILTIN = ("androidtv", "cast", "ecowitt", "gree", "hue", "itag", "mamaroo", "shelly", "triones", "tuya")
DRIVERS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# What a user may type as a device's address: an IP, a host name, host:port, a device id.
ADDRESS = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:\[\]-]{0,127}")
# ... or a Modbus link's (drivers/_core/modbus.py): modbus://host:port, rtu://host:port or serial:/dev/<port>, with its
# unit id and baud rate.
MODBUS_ADDRESS = re.compile(r"(?!.*\.\.)(?:(?:modbus|rtu)://[A-Za-z0-9_.:\[\]-]{1,100}|serial:/dev/[A-Za-z0-9_./-]{1,60})"
                            r"(?:\?(?:unit|baud)=\d{1,6}(?:&(?:unit|baud)=\d{1,6})?)?")


def valid_address(address) -> bool:
    """An address a user may type (ADDRESS or MODBUS_ADDRESS)."""
    return isinstance(address, str) and bool(ADDRESS.fullmatch(address) or MODBUS_ADDRESS.fullmatch(address))


def kind_of(models):
    """The kind a device gets in today's device list, from what its first model can do."""
    model = models["models"][0]
    layout = models.get("templates", {}).get(model["uses"]) if "uses" in model else model["channels"]
    types = {item["type"].split(":")[0] for channel in layout or [] for item in channel["capabilities"]}
    for capability, kind in (("camera", "camera"), ("light", "lamp"), ("media", "media_player"), ("climate", "climate"),
                             ("swing", "baby_swing"), ("switch", "switch")):
        if capability in types:
            return kind
    return "sensor" if types == {"sensor"} else "device"


def contributed(root=None):
    """{driver id: kind} of the valid driver folders that are not wired by hand (a folder breaking the rules of
    schema.py is left out: a controller never loads it)."""
    root = root or DRIVERS
    found = {}
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        if name in BUILTIN or name.startswith(("_", ".")) or not os.path.isfile(os.path.join(folder, "manifest.json")):
            continue
        try:
            _, models = load_driver_folder(folder)
        except (SchemaError, ValueError, OSError):
            continue
        found[name] = kind_of(models)
    return found


def _only(module, base):
    classes = [value for _, value in inspect.getmembers(module, inspect.isclass)
               if issubclass(value, base) and value is not base and value.__module__ == module.__name__]
    if len(classes) != 1:
        raise ImportError("%s needs exactly one %s" % (module.__name__, base.__name__))
    return classes[0]


def load(driver_id, **options):
    """The driver's Driver, made with the options its constructor takes (connection_factory, log, ...)."""
    cls = _only(importlib.import_module("drivers.%s.driver" % driver_id), Driver)
    accepted = inspect.signature(cls).parameters
    return cls(**{key: value for key, value in options.items() if key in accepted})


def mock_parts(driver_id):
    """The driver's simulated device class and its mock link class (or None), from its mock.py (see mock.parts)."""
    return mock.parts(importlib.import_module("drivers.%s.mock" % driver_id))


def mock_class(driver_id):
    """The driver's simulated device (its mock.py)."""
    return mock_parts(driver_id)[0]


def manifest(driver_id, root=None):
    with open(os.path.join(root or DRIVERS, driver_id, "manifest.json"), encoding="utf-8") as source:
        return json.load(source)
