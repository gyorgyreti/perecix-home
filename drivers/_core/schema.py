"""Checks a driver folder's manifest.json and models.json (no third-party schema library on the controllers)."""

import json
import os
import re

from drivers._core.errors import DriverError
from drivers._core.model import CATEGORIES, CapabilityInstance
from drivers._core.quirks import valid_range

DRIVER_ID = re.compile(r"[a-z][a-z0-9_]{1,31}")
REQUIREMENT = re.compile(r"[A-Za-z0-9_.-]+==[A-Za-z0-9_.+-]+( *;[ A-Za-z0-9_.=<>!'\"-]+)?")
TRANSPORTS = ("lan", "wifi", "ble", "zigbee", "thread", "zwave", "cloud", "bridge", "serial")
IOT_CLASSES = ("local_push", "local_polling", "cloud_push", "cloud_polling", "assumed")
PLATFORMS = ("darwin", "linux", "win32")
MAC_PATTERN = re.compile(r"([0-9A-F]{2}:){1,5}[0-9A-F]{0,2}\*")
DISCOVERY = {"mdns": str, "ble": dict, "udp": dict, "udp_scan": dict, "dhcp": dict, "ssdp": dict, "zigbee": dict}
PAIRING_STEPS = ("confirm_device", "code", "credentials", "press_button", "choose_channels", "address")
QUALITY = ("draft", "bronze", "silver", "gold")
MANIFEST_KEYS = {"id", "name", "version", "transport", "iot_class", "platforms", "requirements", "discovery",
                 "pairing", "quality", "ui", "description", "errors", "difficulty", "account", "account_login",
                 "address_hint", "account_help", "channels"}
REPORT_INTERVAL = (10, 7 * 86400)  # a model's report_interval: how often it reports (a sensor's freshness), seconds
DEFAULT_REPORT_INTERVAL = 600     # without one: every 10 minutes at least
MULTICAST = re.compile(r"2(2[4-9]|3[0-9])\.\d{1,3}\.\d{1,3}\.\d{1,3}")
DIFFICULTY = ("easy", "medium", "hard")  # how hard connecting it is for a user: one click, some fiddling, technical
# "driver": the driver's own mapping for this capability (e.g. Tuya DP numbers); never seen by the central.
# "needs", "spec_options", "spec_range": a driver's own rules for making it per device from the device's own map (a
# Tuya device's DP codes: what it must have, which options and range come from it); not options either.
CAPABILITY_KEYS = {"type", "instance", "device_class", "category", "assumed", "driver"}
DRIVER_KEYS = {"needs", "spec_options", "spec_range"}


class SchemaError(ValueError):
    pass


def _fail(where, message):
    raise SchemaError("%s: %s" % (where, message))


def _text(value, limit=120):
    return isinstance(value, str) and 0 < len(value) <= limit


def check_manifest(data, where="manifest.json"):
    if not isinstance(data, dict):
        _fail(where, "must be an object")
    unknown = set(data) - MANIFEST_KEYS
    if unknown:
        _fail(where, "unknown keys %s" % sorted(unknown))
    for key in ("id", "name", "version", "transport", "iot_class", "platforms", "pairing", "quality"):
        if key not in data:
            _fail(where, "missing %r" % key)
    if not isinstance(data["id"], str) or not DRIVER_ID.fullmatch(data["id"]):
        _fail(where, "id must be lower case letters, digits and _")
    if not _text(data["name"]) or type(data["version"]) is not int or data["version"] < 1:
        _fail(where, "name or version is invalid")
    if data["transport"] not in TRANSPORTS or data["iot_class"] not in IOT_CLASSES or data["quality"] not in QUALITY:
        _fail(where, "transport, iot_class or quality is not one of the known values")
    if not isinstance(data["platforms"], list) or not data["platforms"] or not set(data["platforms"]) <= set(PLATFORMS):
        _fail(where, "platforms must list some of %s" % (PLATFORMS,))
    requirements = data.get("requirements", [])
    if not isinstance(requirements, list) or not all(isinstance(item, str) and REQUIREMENT.fullmatch(item)
                                                     for item in requirements):
        _fail(where, "requirements must be pinned (name==version)")
    discovery = data.get("discovery", [])
    if not isinstance(discovery, list):
        _fail(where, "discovery must be a list")
    for rule in discovery:
        if not isinstance(rule, dict) or len(rule) != 1:
            _fail(where, "each discovery rule has exactly one source")
        (source, value), = rule.items()
        if source not in DISCOVERY or not isinstance(value, DISCOVERY[source]) or not value:
            _fail(where, "discovery source %r is unknown or empty" % source)
        # A scan's question: a message (text), or "query": "driver" when it is binary or made each time (the
        # driver's scan_query(port) gives it, e.g. a TP-Link discovery packet with its checksum).
        # "address": a multicast group to ask instead of the broadcast address (e.g. WS-Discovery's 239.255.255.250).
        question = {key: item for key, item in value.items() if key != "address"} if source == "udp_scan" else {}
        if source == "udp_scan" and not (type(value.get("port")) is int and 0 < value["port"] < 65536 and (
                set(question) == {"port", "message"} and isinstance(question.get("message"), str) and 0 < len(question["message"]) <= 200
                or set(question) == {"port", "query"} and question.get("query") == "driver") and (
                "address" not in value or isinstance(value["address"], str) and MULTICAST.fullmatch(value["address"]))):
            _fail(where, "udp_scan needs a port and a message (at most 200 characters), or \"query\": \"driver\"; "
                         "its address, if any, is a multicast group (224.0.0.0-239.255.255.255)")
        # A device known by its network card's maker (the first half of its MAC address, e.g. "00:03:AC*"): the
        # controller's neighbour (ARP) table is read, as Home Assistant's DHCP matcher does.
        if source == "dhcp" and not (set(value) == {"mac"} and isinstance(value["mac"], str)
                                     and MAC_PATTERN.fullmatch(value["mac"])):
            _fail(where, "dhcp needs a \"mac\" pattern: the first bytes of the MAC address and *, e.g. \"00:03:AC*\"")
    if not isinstance(data["pairing"], list) or not all(step in PAIRING_STEPS for step in data["pairing"]):
        _fail(where, "pairing steps must be some of %s" % (PAIRING_STEPS,))
    # The maker's account its devices are bound to (e.g. "TP-Link ID"): the add-device dialog asks for its e-mail
    # address and password when a device refuses to be added without it; the driver gets them as the record's key.
    if "account" in data and not _text(data["account"], 40):
        _fail(where, "account is the short name of the maker's account (e.g. \"TP-Link ID\")")
    # What the account's first field is: an e-mail address (a maker's cloud account, the default), a user name
    # (a device's own account, e.g. a camera's), or none: "key" is one secret alone (e.g. a meter's decryption key).
    if "account_login" in data and (data["account_login"] not in ("email", "username", "key") or "account" not in data):
        _fail(where, "account_login is \"email\", \"username\" or \"key\", next to an account")
    # What to type as the address when the device is added by its address (the dialog's hint under the field).
    if "address_hint" in data and not _text(data["address_hint"], 240):
        _fail(where, "address_hint is an English text of at most 240 characters")
    # Its channels' names by their label ("th:2" -> "th": "Thermo-hygrometer {n}"); the Hungarian: strings.hu.json channels.
    names = data.get("channels", {})
    if not isinstance(names, dict) or not all(_text(name, 60) for name in names.values()):
        _fail(where, "channels is {label: an English name of at most 60 characters}")
    # For someone with no account yet (the add-device dialog shows it under the account's fields): how to make one,
    # with links (the maker's sign-up page, its app's store pages). Its Hungarian: strings.hu.json account_help, the
    # links' labels in its labels.
    if "account_help" in data:
        helping = data["account_help"]
        links = helping.get("links", []) if isinstance(helping, dict) else None
        if not isinstance(helping, dict) or set(helping) - {"text", "links"} or "account" not in data \
                or not _text(helping.get("text"), 400) or not isinstance(links, list) or len(links) > 4 \
                or not all(isinstance(link, dict) and set(link) == {"label", "url"} and _text(link["label"], 40)
                           and isinstance(link["url"], str) and re.fullmatch(r"https://[^\s\"<>]{4,200}", link["url"])
                           for link in links):
            _fail(where, "account_help is {\"text\": English (at most 400), \"links\": [{\"label\", \"url\" (https)}] "
                         "(at most 4)}, next to an account")
    if "difficulty" in data:
        _check_difficulty(data["difficulty"], where)
    errors = data.get("errors", {})
    if not isinstance(errors, dict) or not all(isinstance(code, str) and re.fullmatch(r"[a-z_]{1,32}", code)
                                               and _text(text, 400) for code, text in errors.items()):
        _fail(where, "errors are {error code: an English text for the user} (their Hungarian in strings.hu.json)")
    ui = data.get("ui", {})
    if not isinstance(ui, dict) or set(ui) - {"extras"} or not all(
            isinstance(item, str) and DRIVER_ID.fullmatch(item.replace("-", "_")) for item in ui.get("extras", [])):
        _fail(where, "ui may only list extras (component ids)")
    return data


def _check_difficulty(value, where):
    """{"level": easy | medium | hard, "note": what makes it so, in English (its Hungarian in strings.hu.json)}."""
    if not isinstance(value, dict) or set(value) != {"level", "note"} or value["level"] not in DIFFICULTY \
            or not _text(value["note"], 400):
        _fail(where, "difficulty is {\"level\": one of %s, \"note\": a short English text}" % (DIFFICULTY,))


def capability_from(item, where):
    """A capability description from models.json -> CapabilityInstance (its other keys are options)."""
    if not isinstance(item, dict) or "type" not in item:
        _fail(where, "a capability needs a type")
    if not isinstance(item.get("driver", {}), dict):
        _fail(where, "a capability's driver mapping must be an object")
    options = {key: value for key, value in item.items() if key not in CAPABILITY_KEYS | DRIVER_KEYS}
    capability = CapabilityInstance(item["type"], item.get("instance", 1), item.get("device_class"),
                                    item.get("category", "main"), item.get("assumed", False), options)
    if capability.category not in CATEGORIES:
        _fail(where, "unknown category %r" % capability.category)
    return capability


def check_channels(channels, catalog, where):
    if not isinstance(channels, list) or not channels:
        _fail(where, "needs at least one channel")
    seen = set()
    for channel in channels:
        if not isinstance(channel, dict) or set(channel) - {"channel", "capabilities", "label"} \
                or type(channel.get("channel")) is not int or channel["channel"] < 1 or channel["channel"] in seen:
            _fail(where, "each channel has a unique number from 1 and its capabilities")
        seen.add(channel["channel"])
        instances = set()
        for item in channel.get("capabilities") or _fail(where, "channel %d has no capabilities" % channel["channel"]):
            capability = capability_from(item, where)
            if (capability.type, capability.instance) in instances:
                _fail(where, "channel %d has %s #%d twice" % (channel["channel"], capability.type, capability.instance))
            instances.add((capability.type, capability.instance))
            try:
                catalog.check_instance(capability)
            except DriverError as error:
                _fail(where, error.detail or error.code)


def check_models(data, catalog, where="models.json"):
    if not isinstance(data, dict) or set(data) - {"templates", "models", "description"} or "models" not in data:
        _fail(where, "must be an object with models (and optional templates)")
    templates = data.get("templates", {})
    if not isinstance(templates, dict):
        _fail(where, "templates must be an object")
    for name, channels in templates.items():
        check_channels(channels, catalog, "%s template %s" % (where, name))
    if not isinstance(data["models"], list) or not data["models"]:
        _fail(where, "needs at least one model")
    for index, model in enumerate(data["models"]):
        label = "%s model %d" % (where, index + 1)
        if not isinstance(model, dict) or set(model) - {"match", "name", "uses", "channels", "quirks", "setup", "difficulty",
                                                         "report_interval"}:
            _fail(label, "unknown keys")
        if "report_interval" in model and not (type(model["report_interval"]) is int
                                               and REPORT_INTERVAL[0] <= model["report_interval"] <= REPORT_INTERVAL[1]):
            _fail(label, "report_interval is how often it reports, in seconds (%d-%d); without it %d" % (
                REPORT_INTERVAL + (DEFAULT_REPORT_INTERVAL,)))
        if "difficulty" in model:
            _check_difficulty(model["difficulty"], label)
        if "setup" in model and not _text(model["setup"], 600):
            _fail(label, "setup is a short English text (what to do when adding this model; its Hungarian goes into "
                         "strings.hu.json \"setup\")")
        if not isinstance(model.get("match"), dict) or not model["match"] or not _text(model.get("name")):
            _fail(label, "needs a match and a name")
        if ("uses" in model) == ("channels" in model):
            _fail(label, "needs either uses (a template) or its own channels")
        if "uses" in model and model["uses"] not in templates:
            _fail(label, "unknown template %r" % model["uses"])
        if "channels" in model:
            check_channels(model["channels"], catalog, label)
        for quirk in model.get("quirks", []):
            if not isinstance(quirk, dict) or not _text(quirk.get("id"), 64) \
                    or set(quirk) - {"id", "firmware", "assumed", "description"}:
                _fail(label, "each quirk needs an id (and may give firmware, assumed, description)")
            if "firmware" in quirk and not valid_range(quirk["firmware"]):
                _fail(label, "quirk %r: firmware is a range like \"<1.4\" or \">=1.2,<1.5\"" % quirk["id"])
    return data


def load_driver_folder(folder, catalog=None):
    """The checked (manifest, models) of a driver folder; raises SchemaError naming the file and the problem."""
    from drivers._core.catalog import default_catalog
    catalog = catalog or default_catalog()
    with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as source:
        manifest = check_manifest(json.load(source), os.path.join(os.path.basename(folder), "manifest.json"))
    if manifest["id"] != os.path.basename(os.path.normpath(folder)):
        _fail("manifest.json", "id %r must match the folder name" % manifest["id"])
    with open(os.path.join(folder, "models.json"), encoding="utf-8") as source:
        models = check_models(json.load(source), catalog, os.path.join(os.path.basename(folder), "models.json"))
    return manifest, models
