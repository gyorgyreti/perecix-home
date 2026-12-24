"""JSON Schemas of a driver folder's description files, for code completion in the editor (VSCode reads them through
.vscode/settings.json): manifest.json, models.json, strings.hu.json.

They are made from the sources the controllers check with (drivers/_core/catalog.json and schema.py's lists), and
the names of the features from the app's own texts, so they cannot drift: tests/test_devtool.py fails when the
committed files differ from what this makes. After changing the catalogue or schema.py:

    python devtool/python/schemas.py
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from drivers._core import schema  # noqa: E402
from drivers._core.catalog import ENUM_VALUE, default_catalog  # noqa: E402
from drivers._core.errors import ERROR_CODES  # noqa: E402
from drivers._core.model import CATEGORIES  # noqa: E402

OUT = ROOT / "devtool" / "schemas"
MESSAGES = ROOT / "shared" / "ui" / "src" / "capabilities" / "messages.ts"
ID = ENUM_VALUE.pattern

TRANSPORT_TEXT = {"lan": "Local network, cable", "wifi": "Wi-Fi on the local network", "ble": "Bluetooth LE",
                  "zigbee": "Zigbee, through a coordinator", "thread": "Thread / Matter", "zwave": "Z-Wave, through a controller",
                  "cloud": "The maker's cloud", "bridge": "The maker's bridge or gateway",
                  "serial": "Serial port (a USB cable on the controller, or a network converter)"}
IOT_TEXT = {"local_push": "Local, the device reports its changes itself", "local_polling": "Local, polled by the controller",
            "cloud_push": "Cloud, the cloud reports the changes", "cloud_polling": "Cloud, polled by the controller",
            "assumed": "The device does not report back: its state is assumed"}
PAIRING_TEXT = {"confirm_device": "The user confirms the device found", "code": "A code is to be typed in (e.g. the one shown on the TV)",
                "credentials": "User name and password, or a key", "press_button": "A button is to be pressed on the device",
                "choose_channels": "Naming the channels", "address": "The device's address is to be given"}
QUALITY_TEXT = {"draft": "Experimental: made from the documentation, not yet run on a real device",
                "bronze": "The basic feature works on a real device", "silver": "Recovers by itself, every error code covered, diagnostics",
                "gold": "Discovery, full pairing, live control, every known model"}


def labels():
    """{"cap.light": "Light", "sensor.temperature": ..., "prop.on": ...} from the app's own (English) texts."""
    text = MESSAGES.read_text(encoding="utf-8")
    found = {}
    for key, value in re.findall(r"'((?:cap|sensor|prop)\.[a-z0-9_]+)': '([^']*)'", text):
        found.setdefault(key, []).append(value)
    return {key: values[-1] for key, values in found.items()}  # the English set comes after the Hungarian one


def _one_of(texts):
    return [{"const": key, "description": text} for key, text in texts.items()]


def manifest_schema():
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "Perecix Home driver: manifest.json",
        "description": "The driver's description (docs/driver-standard.md). The controllers check it by drivers/_core/schema.py.",
        "type": "object",
        "additionalProperties": False,
        "required": ["id", "name", "version", "transport", "iot_class", "platforms", "pairing", "quality"],
        "properties": {
            "id": {"type": "string", "pattern": "^%s$" % schema.DRIVER_ID.pattern,
                   "description": "The driver's id and its folder's name: lower-case letters, digits and _, from a letter."},
            "name": {"type": "string", "minLength": 1, "maxLength": 120, "description": "The driver's name, as the UI shows it."},
            "description": {"type": "string", "minLength": 1, "description": "A sentence or two on what it connects and how."},
            "version": {"type": "integer", "minimum": 1, "description": "The driver's own version number (from 1)."},
            "transport": {"oneOf": _one_of({key: TRANSPORT_TEXT.get(key, key) for key in schema.TRANSPORTS}),
                          "description": "What the controller talks to the device over."},
            "iot_class": {"oneOf": _one_of({key: IOT_TEXT.get(key, key) for key in schema.IOT_CLASSES}),
                          "description": "How the controller knows the device's state."},
            "platforms": {"type": "array", "minItems": 1, "uniqueItems": True, "items": {"enum": list(schema.PLATFORMS)},
                          "description": "The machines the driver runs on (macOS, Linux, Windows).", "default": list(schema.PLATFORMS)},
            "requirements": {"type": "array", "items": {"type": "string", "pattern": "^%s$" % schema.REQUIREMENT.pattern},
                             "description": "Python packages at a pinned version (name==version). They get to the controllers with the update, with no manual step."},
            "discovery": {"type": "array", "description": "What the shared discovery watches for (one item = one source).",
                          "items": {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": False, "properties": {
                              "mdns": {"type": "string", "minLength": 1, "description": "mDNS service, e.g. _shelly._tcp"},
                              "ble": {"type": "object", "minProperties": 1, "description": "BLE advertisement, e.g. {\"local_name\": \"Triones*\"}"},
                              "udp": {"type": "object", "minProperties": 1, "description": "UDP broadcast, e.g. {\"port\": 6667}"},
                              "udp_scan": {"type": "object", "required": ["port"], "additionalProperties": False,
                                           "oneOf": [{"required": ["message"]}, {"required": ["query"]}],
                                           "description": "A question sent by broadcast (the devices that answer), e.g. {\"port\": 7000, \"message\": \"{\\\"t\\\":\\\"scan\\\"}\"}; for a binary question {\"port\": 20002, \"query\": \"driver\"} (the driver's scan_query(port) gives it)",
                                           "properties": {"port": {"type": "integer", "minimum": 1, "maximum": 65535},
                                                          "message": {"type": "string", "minLength": 1, "maxLength": 200},
                                                          "query": {"const": "driver"},
                                                          "address": {"type": "string", "pattern": r"^2(2[4-9]|3[0-9])\.\d{1,3}\.\d{1,3}\.\d{1,3}$",
                                                                      "description": "A multicast group instead of the broadcast, e.g. WS-Discovery's 239.255.255.250 (ONVIF cameras)"}}},
                              "dhcp": {"type": "object", "minProperties": 1, "description": "DHCP / ARP, pl. {\"hostname\": \"shelly*\"}"},
                              "ssdp": {"type": "object", "minProperties": 1, "description": "SSDP, pl. {\"st\": \"urn:…\"}"},
                              "zigbee": {"type": "object", "minProperties": 1, "description": "The Zigbee coordinator's report"}}},
                          "defaultSnippets": [{"label": "mDNS", "body": [{"mdns": "${1:_example._tcp}"}]}]},
            "pairing": {"type": "array", "items": {"oneOf": _one_of({key: PAIRING_TEXT.get(key, key) for key in schema.PAIRING_STEPS})},
                        "description": "The steps of pairing, in order; their Hungarian texts are in strings.hu.json."},
            "quality": {"oneOf": _one_of({key: QUALITY_TEXT.get(key, key) for key in schema.QUALITY}),
                        "description": "Quality level (docs/driver-standard.md)."},
            "errors": {"type": "object", "description": "What the UI says for an error code, in English (the Hungarian is in strings.hu.json \"errors\").",
                       "propertyNames": {"pattern": "^[a-z_]{1,32}$"},
                       "additionalProperties": {"type": "string", "minLength": 1, "maxLength": 400}},
            "difficulty": {"type": "object", "required": ["level", "note"], "additionalProperties": False,
                       "description": "How hard it is for the user to connect: easy (found by itself, one click), medium (takes some doing, e.g. getting a key), hard (technical knowledge, pairing troubles). The note is in English, its Hungarian in strings.hu.json \"labels\".",
                       "properties": {"level": {"enum": ["easy", "medium", "hard"]}, "note": {"type": "string", "minLength": 1, "maxLength": 400}}},
            "account": {"type": "string", "minLength": 1, "maxLength": 40,
                        "description": "The maker's account (e.g. \"TP-Link ID\") when the device lets in only with that: the UI asks for its email address and password when adding, and the driver gets them in the record's key (JSON: username, password)."},
            "account_login": {"enum": ["email", "username", "key"],
                              "description": "What the account signs in with: an email address (the maker's cloud account, the default), a user name (the device's own account, e.g. a camera's), or key: one secret key with no user name (e.g. a meter's decryption key)."},
            "address_hint": {"type": "string", "minLength": 1, "maxLength": 240,
                             "description": "In English: what to type as the address when the device is added by address (the add dialog shows it under the field; the Hungarian is strings.hu.json \"address_hint\")."},
            "channels": dict(NAMES, description="The channels' English names by their label (e.g. \"th\": \"Thermo-hygrometer {n}\" for \"th:2\"); the Hungarian is strings.hu.json \"channels\"."),
            "account_help": {"type": "object", "required": ["text"], "additionalProperties": False,
                             "description": "For those with no account yet: how to make one (the add dialog shows it under the account's fields). In English; the text's Hungarian is strings.hu.json \"account_help\", the links' labels' is in \"labels\".",
                             "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 400},
                                            "links": {"type": "array", "maxItems": 4, "items": {
                                                "type": "object", "required": ["label", "url"], "additionalProperties": False,
                                                "properties": {"label": {"type": "string", "minLength": 1, "maxLength": 40},
                                                               "url": {"type": "string", "pattern": "^https://"}}}}}},
            "ui": {"type": "object", "additionalProperties": False, "description": "Additions to the UI.",
                   "properties": {"extras": {"type": "array", "items": {"type": "string"}, "description": "Ids of its own UI elements."}}},
        },
    }


def _summary(spec, names):
    lines = []
    for name, raw in spec.get("properties", {}).items():
        label = names.get("prop." + name, name)
        bits = [raw["type"] if raw["type"] != "from_class" else "value"]
        if "min" in raw or "max" in raw:
            bits.append("%s…%s" % (raw.get("min", ""), raw.get("max", "")))
        if raw.get("unit"):
            bits.append(raw["unit"])
        writable = isinstance(raw.get("access"), list) and "write" in raw["access"]
        lines.append("- `%s` %s: %s%s" % (name, label, " ".join(map(str, bits)), " ✎" if writable else ""))
    for action in spec.get("actions", {}):
        lines.append("- action: `%s`" % action)
    return "\n".join(lines)


def _capability_variants(names):
    catalog = default_catalog()
    base = {
        "instance": {"type": "integer", "minimum": 1, "maximum": 1024,  # as drivers/_core/address.py MAX_INSTANCE
                     "description": "When the same feature is on the channel twice: 1, 2, …"},
        "category": {"enum": list(CATEGORIES), "description": "main: on the tile; config: a setting; diagnostic: for troubleshooting."},
        "assumed": {"type": "boolean", "description": "The device does not report this state back (e.g. infrared, some BLE devices)."},
        "driver": {"type": "object", "description": "The driver's own mapping (e.g. Tuya data points); the central does not see it."},
        # A driver's own rules for making it per device from the device's own map (a Tuya device's DP codes).
        "needs": {"type": "array", "items": {"type": "string", "pattern": "^%s$" % ID}, "uniqueItems": True,
                  "description": "By the device's own map: these properties are needed, otherwise the feature is left out."},
        "spec_options": {"type": "object", "additionalProperties": {"type": "string", "pattern": "^%s$" % ID},
                         "description": "An option made of the device's own values, e.g. {\"modes\": \"mode\"}."},
        "spec_range": {"type": "string", "pattern": "^%s$" % ID,
                       "description": "This property's range and step come from the device's specification."},
        # What an AI may do with it, over the catalogue's default (drivers/_core/catalog.py check_ai).
        "ai": {"type": "object", "additionalProperties": False, "minProperties": 1,
               "properties": {"read": {"enum": ["allow", "confirm", "deny"]}, "write": {"enum": ["allow", "confirm", "deny"]},
                              "off": {"enum": ["allow", "confirm", "deny"]}, "picture": {"enum": ["allow", "confirm", "deny"]},
                              "reason": {"type": "string", "minLength": 1, "maxLength": 40}},
               "description": "What an AI may do with it (instead of the catalogue's default), with the reason: e.g. "
                              "{\"write\": \"deny\", \"off\": \"allow\", \"reason\": \"safety\"}."},
    }
    id_list = {"type": "array", "items": {"type": "string", "pattern": "^%s$" % ID}, "uniqueItems": True}
    variants = []
    for type_name, spec in catalog.capabilities.items():
        title = names.get("cap." + type_name, type_name)
        properties = {"type": None, **base}
        for option, kind in spec.get("options", {}).items():
            properties[option] = dict(id_list, description="List: %s" % option) if kind == "list" else {"description": option}
        if type_name == "light":
            properties["color_modes"] = {"type": "array", "uniqueItems": True, "minItems": 1,
                                         "items": {"enum": spec["properties"]["color_mode"]["values"]},
                                         "description": "What the light can do: onoff, brightness, rgb, color_temp, rgbw, rgbww."}
        if spec.get("device_classes"):
            properties["device_class"] = {"enum": spec["device_classes"], "description": "What kind of device it is (the UI's icon and text come from it)."}
        if spec.get("generic"):
            properties.update({
                "label": {"type": "string", "minLength": 1, "description": "The feature's name as the user sees it (e.g. \"Child lock\")."},
                "access": {"type": "array", "uniqueItems": True, "items": {"enum": ["read", "write", "poll"]},
                           "description": "read: readable; write: the user can set it; poll: refreshed only when asked."},
                "min": {"type": "number"}, "max": {"type": "number"}, "step": {"type": "number", "exclusiveMinimum": 0},
                "unit": {"type": "string", "maxLength": 16}, "live": {"type": "boolean", "description": "Sent while dragging too (a slider)."},
                "tile": {"type": "boolean", "description": "Shown on the card (widget) too when the device's card asks for one (e.g. a vacuum's volume)."},
                "group": {"type": "string", "minLength": 1, "maxLength": 80,
                          "description": "The full view's own panel the setting is shown in (e.g. \"Motion detection\"); its Hungarian is in the strings' \"labels\"."},
            })
        if spec.get("classes"):
            classes = {"%s:%s" % (type_name, key): names.get("sensor." + key, key) + (" (%s)" % value["unit"] if value.get("unit") else "")
                       for key, value in spec["classes"].items()}
            properties["type"] = {"oneOf": _one_of(classes), "description": "%s: what is measured" % title}
            snippet = {"type": "%s:${1|%s|}" % (type_name, ",".join(spec["classes"]))}
        else:
            properties["type"] = {"const": type_name, "description": title}
            snippet = {"type": type_name}
            if type_name == "light":
                snippet["color_modes"] = ["${1|brightness,onoff,rgb,color_temp,rgbw,rgbww|}"]
            elif spec.get("device_classes"):
                snippet["device_class"] = "${1|%s|}" % ",".join(spec["device_classes"])
            elif spec.get("generic"):
                snippet["label"] = "${1:Name}"
                if type_name != "button":
                    snippet["access"] = ["read", "write"]
                if type_name == "number":
                    snippet.update(min="^${2:0}", max="^${3:100}", step="^${4:1}", unit="${5:%}")
                if type_name == "enum":
                    snippet["values"] = ["${2:low}", "${3:high}"]
        variants.append({
            "title": "%s (%s)" % (title, type_name),
            "markdownDescription": "**%s** (`%s`)\n\n%s" % (title, type_name, _summary(spec, names)),
            "type": "object", "required": ["type"], "additionalProperties": False, "properties": properties,
            "defaultSnippets": [{"label": "%s (%s)" % (title, type_name), "body": snippet}],
        })
    return variants


def models_schema():
    names = labels()
    channels = {
        "type": "array", "minItems": 1, "description": "The device's channels (a relay, a lamp…); one item for a one-channel device.",
        "items": {"type": "object", "required": ["channel", "capabilities"], "additionalProperties": False, "properties": {
            "channel": {"type": "integer", "minimum": 1, "description": "The channel's number, from 1, unique."},
            "label": {"type": "string", "description": "The maker's name for the channel (e.g. \"L1\")."},
            "capabilities": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/capability"},
                             "description": "The channel's features from the feature catalogue (drivers/_core/catalog.json)."}}},
        "defaultSnippets": [{"label": "One channel", "body": [{"channel": 1, "capabilities": [{"type": "${1:switch}"}]}]}],
    }
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "Perecix Home driver: models.json",
        "description": "Model table: which model gives which channels and features (docs/driver-standard.md).",
        "type": "object", "additionalProperties": False, "required": ["models"],
        "definitions": {"capability": {"oneOf": _capability_variants(names)}, "channels": channels},
        "properties": {
            "description": {"type": "string"},
            "templates": {"type": "object", "description": "Shared channel layouts; a model refers to one with \"uses\".",
                          "additionalProperties": {"$ref": "#/definitions/channels"}},
            "models": {"type": "array", "minItems": 1, "description": "The supported models.", "items": {
                "type": "object", "required": ["match", "name"], "additionalProperties": False,
                "oneOf": [{"required": ["uses"]}, {"required": ["channels"]}],
                "properties": {
                    "match": {"type": "object", "minProperties": 1, "description": "What it is recognised by (e.g. {\"model\": \"…\"}, {\"product\": \"…\"})."},
                    "name": {"type": "string", "minLength": 1, "maxLength": 120, "description": "The model's name in the UI."},
                    "uses": {"type": "string", "description": "A template's name, one of \"templates\"."},
                    "difficulty": {"type": "object", "required": ["level", "note"], "additionalProperties": False,
                       "description": "How hard it is for the user to connect: easy (found by itself, one click), medium (takes some doing, e.g. getting a key), hard (technical knowledge, pairing troubles). The note is in English, its Hungarian in strings.hu.json \"labels\".",
                       "properties": {"level": {"enum": ["easy", "medium", "hard"]}, "note": {"type": "string", "minLength": 1, "maxLength": 400}}},
                    "report_interval": {"type": "integer", "minimum": 10, "maximum": 604800,
                                        "description": "How often the model reports (seconds). A sensor-only device's card tells from it whether its reading is fresh: it warns when the last report is older than three times this. When not given: 600 (10 minutes). For a sleeping, battery device (e.g. H&T) the time between its wake-ups."},
                    "setup": {"type": "string", "minLength": 1, "maxLength": 600,
                              "description": "What to do when adding this model, in English (the add dialog shows it; the Hungarian goes into strings.hu.json \"setup\", by model name)."},
                    "channels": {"$ref": "#/definitions/channels"},
                    "quirks": {"type": "array", "description": "Known faults, with a firmware range.", "items": {
                        "type": "object", "required": ["id"], "additionalProperties": False, "properties": {
                            "id": {"type": "string", "minLength": 1, "maxLength": 64},
                            "firmware": {"type": "string", "description": "A range, e.g. \"<1.4\" or \">=1.2,<1.5\"."},
                            "assumed": {"type": "boolean", "description": "With this firmware the state is assumed."},
                            "description": {"type": "string"}}}},
                },
                "defaultSnippets": [{"label": "New model", "body": {"match": {"model": "${1:model}"}, "name": "${2:Name}",
                                                                    "channels": [{"channel": 1, "capabilities": [{"type": "${3:switch}"}]}]}}],
            }},
        },
    }


NAMES = {"type": "object", "additionalProperties": {"type": "string", "minLength": 1}}


def strings_schema():
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "Perecix Home driver: strings.hu.json",
        "description": "The driver's texts in the UI, in Hungarian.",
        "type": "object", "required": ["name"], "additionalProperties": False,
        "properties": {
            "name": {"type": "string", "minLength": 1, "description": "The kind of device in the UI (in Hungarian, as every text here)."},
            "pairing": {"type": "object", "description": "The texts of the pairing steps (of the manifest's pairing list).",
                        "propertyNames": {"enum": list(schema.PAIRING_STEPS)}, "additionalProperties": {"type": "string"}},
            "errors": {"type": "object", "description": "What the UI says for an error code. \"unreachable\" is required.",
                       "required": ["unreachable"], "propertyNames": {"enum": list(ERROR_CODES)}, "additionalProperties": {"type": "string"}},
            "effects": dict(NAMES, description="The animations' Hungarian names (by the ids of the light's effects list)."),
            "apps": dict(NAMES, description="The apps' Hungarian names (by the ids of the media's apps list)."),
            "values": dict(NAMES, description="The Hungarian names of the choices' (enum) values: id → name (e.g. for \"low_pressure\")."),
            "channels": dict(NAMES, description="The channels' names by the maker's label (e.g. for \"th:2\")."),
            "classes": dict(NAMES, description="The Hungarian names of the device classes (device_class)."),
            "setup": dict(NAMES, description="The Hungarian of models.json's \"setup\" text, by model name (what to do to add it)."),
            "title": {"type": "string", "minLength": 1, "description": "The Hungarian of the manifest's \"name\" (the driver's name in the UI)."},
            "description": {"type": "string", "minLength": 1, "description": "The Hungarian of the manifest's \"description\"."},
            "account": {"type": "string", "minLength": 1, "description": "The Hungarian of the manifest's \"account\" (the maker's account, e.g. a TP-Link ID)."},
            "address_hint": {"type": "string", "minLength": 1, "description": "The Hungarian of the manifest's \"address_hint\" (what to type as the address)."},
            "account_help": {"type": "string", "minLength": 1, "description": "The Hungarian of the manifest's \"account_help\" text (for those with no account yet); the links' labels are in \"labels\"."},
            "models": dict(NAMES, description="The Hungarian of models.json's model names: English name → Hungarian name."),
            "labels": dict(NAMES, description="The Hungarian of the driver's own English labels and channel names; with a {n} placeholder too (\"Input {n}\")."),
        },
    }


def made():
    return {"manifest.schema.json": manifest_schema(), "models.schema.json": models_schema(), "strings.schema.json": strings_schema()}


def text(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, value in made().items():
        (OUT / name).write_text(text(value), encoding="utf-8")
        print("wrote devtool/schemas/%s" % name)


if __name__ == "__main__":
    main()
