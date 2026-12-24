"""The capability catalogue (catalog.json) and the one place that checks values against it.

The central and the controllers validate every command and live value here, so drivers never write their own
range or type checks.
"""

import json
import math
import os
import re

from drivers._core.errors import DriverError
from drivers._core.model import CATEGORIES

CATALOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalog.json")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
ENUM_VALUE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
TIME_OF_DAY = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")  # a text capability with the "time" option: HH:MM
VALUE_TYPES = ("bool", "number", "enum", "color", "text")
ACCESS = ("read", "write", "poll")
MAX_TEXT = 200


class Catalog:
    def __init__(self, data=None):
        if data is None:
            with open(CATALOG_FILE, encoding="utf-8") as source:
                data = json.load(source)
        self.version = data["version"]
        self.capabilities = data["capabilities"]

    def spec(self, capability):
        """The catalogue entry of `light` or `sensor:temperature`; unknown -> DriverError("unsupported")."""
        base, _, sensor_class = capability.partition(":")
        spec = self.capabilities.get(base)
        if spec is None or bool(sensor_class) != ("classes" in spec) or sensor_class and sensor_class not in spec["classes"]:
            raise DriverError("unsupported", "unknown capability %r" % capability)
        return spec

    def check_instance(self, item):
        """A driver's capability instance is well formed (type, class, category, options)."""
        spec = self.spec(item.type)
        if item.device_class is not None and item.device_class not in spec.get("device_classes", ()):
            raise DriverError("unsupported", "device class %r for %s" % (item.device_class, item.type))
        if item.category not in CATEGORIES or type(item.instance) is not int or item.instance < 1 \
                or type(item.assumed) is not bool or not isinstance(item.options, dict):
            raise DriverError("invalid_value", "malformed capability instance %s" % item.type)
        if item.native is not None and not (isinstance(item.native, str) and 0 < len(item.native) <= 80):
            raise DriverError("invalid_value", "native of %s must be a short text" % item.type)
        allowed = set(spec.get("options", {}))
        if spec.get("generic"):
            allowed |= {"access", "min", "max", "step", "unit", "live", "label", "tile", "group"}
            if "tile" in item.options and type(item.options["tile"]) is not bool:
                raise DriverError("invalid_value", "option tile of %s must be true or false" % item.type)
            group = item.options.get("group")  # the settings' own panel in the full view ("Motion detection")
            if group is not None and not (isinstance(group, str) and 0 < len(group) <= 80):
                raise DriverError("invalid_value", "option group of %s must be a short text" % item.type)
        allowed.add("ai")  # what an AI may do with it, the driver's own (over the catalogue's "ai")
        if "ai" in item.options:
            check_ai(item.options["ai"], item.type)
        unknown = set(item.options) - allowed
        if unknown:
            raise DriverError("invalid_value", "unknown options %s for %s" % (sorted(unknown), item.type))
        for key, kind in spec.get("options", {}).items():
            if key in item.options and kind == "number" and type(item.options[key]) not in (int, float):
                raise DriverError("invalid_value", "option %s of %s must be a number" % (key, item.type))
            if key in item.options and kind == "text" and not (isinstance(item.options[key], str) and 0 < len(item.options[key]) <= 400):
                raise DriverError("invalid_value", "option %s of %s must be a text (at most 400 characters)" % (key, item.type))
            if key in item.options and kind == "flag" and type(item.options[key]) is not bool:
                raise DriverError("invalid_value", "option %s of %s must be true or false" % (key, item.type))
            if key in item.options and kind == "label" and not (isinstance(item.options[key], str) and 0 < len(item.options[key]) <= 80):
                raise DriverError("invalid_value", "option %s of %s must be a short text" % (key, item.type))
            if key in item.options and kind == "titles" and (not isinstance(item.options[key], dict) or not all(
                    isinstance(value, str) and ENUM_VALUE.fullmatch(value) and isinstance(title, str) and 0 < len(title) <= 80
                    for value, title in item.options[key].items())):
                raise DriverError("invalid_value", "option %s of %s must name values ({id: text})" % (key, item.type))
            if key in item.options and kind == "list" and (not isinstance(item.options[key], (list, tuple)) or not all(
                    isinstance(value, str) and ENUM_VALUE.fullmatch(value) for value in item.options[key])):
                raise DriverError("invalid_value", "option %s of %s must be a list of ids" % (key, item.type))
            if key in item.options and kind == "pan_tilt" and (not isinstance(item.options[key], dict) or not all(
                    axis in ("pan", "tilt") and type(value) in (int, float) and 0 < value <= 1
                    for axis, value in item.options[key].items())):
                raise DriverError("invalid_value", "option %s of %s must be {pan, tilt} in (0, 1]" % (key, item.type))
        for name in spec["properties"]:
            self.property(item, name)  # every property resolves (e.g. a generic number has its range)

    def property(self, item, name):
        """The resolved description of one property of a capability instance (type, range, values, access...)."""
        spec = self.spec(item.type)
        raw = spec["properties"].get(name)
        if raw is None:
            raise DriverError("unsupported", "%s has no property %r" % (item.type, name))
        resolved = {key: value for key, value in raw.items() if key not in ("values_from", "range_from_options")}
        if raw["type"] == "from_class":
            resolved.update(spec["classes"][item.type.partition(":")[2]])
        if "values_from" in raw:
            resolved["values"] = list(item.options.get(raw["values_from"]) or ())
            resolved["open"] = raw["values_from"] not in item.options  # list unknown: any well-formed id
        if raw.get("range_from_options"):
            for key in ("min", "max", "step", "unit"):
                if key in item.options:
                    resolved[key] = item.options[key]
        if raw.get("access") == "from_options":
            resolved["access"] = list(item.options.get("access", ["read"]))
        if resolved["type"] == "text" and item.options.get("time"):
            resolved["time"] = True
        if raw.get("live") is None and spec.get("generic") and item.options.get("live"):
            resolved["live"] = True
        if resolved["type"] not in VALUE_TYPES or not set(resolved["access"]) <= set(ACCESS):
            raise DriverError("invalid_value", "bad property description %s.%s" % (item.type, name))
        return resolved

    def check_value(self, item, name, value):
        """A value for one property, normalised (colour in lower case); raises DriverError("invalid_value")."""
        spec = self.property(item, name)
        if value is None:
            if spec.get("nullable"):
                return None
            raise DriverError("invalid_value", "%s.%s cannot be empty" % (item.type, name))
        kind = spec["type"]
        if kind == "bool" and type(value) is bool:
            return value
        if kind == "color" and isinstance(value, str) and COLOR.fullmatch(value):
            return value.lower()
        if kind == "text" and isinstance(value, str) and len(value) <= MAX_TEXT and (
                not spec.get("time") or TIME_OF_DAY.fullmatch(value)):
            return value
        if kind == "enum" and isinstance(value, str) and (
                value in spec["values"] or spec.get("open") and ENUM_VALUE.fullmatch(value)):
            return value
        if kind == "number" and type(value) in (int, float) and math.isfinite(value) and self._in_range(spec, value):
            return value
        raise DriverError("invalid_value", "%r is not a valid %s.%s" % (value, item.type, name))

    @staticmethod
    def _in_range(spec, value):
        low, high, step = spec.get("min"), spec.get("max"), spec.get("step")
        if low is not None and value < low or high is not None and value > high:
            return False
        if step is None:
            return True
        if float(step).is_integer() and (low is None or float(low).is_integer()):
            return type(value) is int and (value - (low or 0)) % int(step) == 0
        steps = (value - (low or 0)) / step
        return abs(steps - round(steps)) < 1e-9

    def check_set(self, item, values, live=False):
        """A command that sets properties ({"brightness": 40}); live values may only touch live properties."""
        if not isinstance(values, dict) or not values:
            raise DriverError("invalid_value", "nothing to set")
        clean = {}
        for name, value in values.items():
            spec = self.property(item, name)
            if "write" not in spec["access"]:
                raise DriverError("unsupported", "%s.%s cannot be set" % (item.type, name))
            if live and not spec.get("live"):
                raise DriverError("unsupported", "%s.%s cannot be set live" % (item.type, name))
            clean[name] = self.check_value(item, name, value)
        return clean

    def check_action(self, item, action, args):
        """An action with its arguments ({"key": "home"} for media.key)."""
        spec = self.spec(item.type).get("actions", {}).get(action)
        if spec is None:
            raise DriverError("unsupported", "%s has no action %r" % (item.type, action))
        # An argument marked "optional" (one added later: what was saved before stays valid) may be left out.
        required = {name for name, raw in spec["args"].items() if not raw.get("optional")}
        if not isinstance(args, dict) or not required <= set(args) <= set(spec["args"]):
            given = set(args) if isinstance(args, dict) else set()
            raise DriverError("invalid_value", "wrong arguments for %s.%s: it takes %s%s%s" % (
                item.type, action, ", ".join(spec["args"]) or "none",
                "; missing: " + ", ".join(sorted(required - given)) if required - given else "",
                "; unknown: " + ", ".join(sorted(given - set(spec["args"]))) if given - set(spec["args"]) else ""))
        clean = {}
        for name, raw in spec["args"].items():
            if name not in args:  # an optional one left out: empty, so a driver always finds it
                clean[name] = "" if raw["type"] == "text" else None
                continue
            argument = {key: raw[key] for key in ("type", "values", "min", "max") if key in raw}
            if "values_from" in raw:
                argument["values"] = list(item.options.get(raw["values_from"]) or ())
                argument["open"] = raw["values_from"] not in item.options
            clean[name] = self._check_argument(argument, args[name], "%s.%s.%s" % (item.type, action, name))
        return clean

    @staticmethod
    def _check_argument(spec, value, label):
        kind = spec["type"]
        if kind == "enum" and isinstance(value, str) and (
                value in spec["values"] or spec.get("open") and ENUM_VALUE.fullmatch(value)):
            return value
        if kind == "text" and isinstance(value, str) and len(value) <= MAX_TEXT:
            return value
        if kind == "number" and type(value) in (int, float) and math.isfinite(value) \
                and spec.get("min", value) <= value <= spec.get("max", value):
            return value
        raise DriverError("invalid_value", "%r is not a valid %s" % (value, label))


_default = None


AI_LEVELS = ("allow", "confirm", "deny")


def check_ai(spec, where):
    """An "ai" level spec: {"read", "write", "off", "picture": allow | confirm | deny, "reason": a short word}."""
    if not isinstance(spec, dict) or not spec or set(spec) - {"read", "write", "off", "picture", "reason"}:
        raise DriverError("invalid_value", "the ai option of %s is {read, write, off, picture, reason}" % where)
    for key in ("read", "write", "off", "picture"):
        if key in spec and spec[key] not in AI_LEVELS:
            raise DriverError("invalid_value", "ai %s of %s must be allow, confirm or deny" % (key, where))
    if "reason" in spec and not (isinstance(spec["reason"], str) and 0 < len(spec["reason"]) <= 40):
        raise DriverError("invalid_value", "ai reason of %s must be a short word" % where)


def default_catalog():
    """The catalogue shipped next to this file (loaded once)."""
    global _default
    if _default is None:
        _default = Catalog()
    return _default
