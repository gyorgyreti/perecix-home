"""The plan's scenes and automations into this Home Assistant (boot/migration/rules.py made them).

Its own files for them (scenes.yaml, automations.yaml) are its user's: ours are written after what is there, nothing of
theirs is touched, and one of ours that Home Assistant does not take is taken out again. One whose device is not here
stays out as a whole, with the reason.
"""

import asyncio
from pathlib import Path

from homeassistant.components.automation.config import async_validate_config_item
from homeassistant.components.scene import PLATFORM_SCHEMA
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry, entity_registry, label_registry, restore_state
from homeassistant.util.file import write_utf8_file_atomic
from homeassistant.util.yaml import dump, load_yaml

WAIT = 30  # seconds: some entities appear only after their integration has reached the device
KINDS = {"scene": ("scenes.yaml", "homeassistant"), "automation": ("automations.yaml", "automation")}


class Stays(Exception):
    def __init__(self, reason, what=None):
        super().__init__(reason)
        self.reason, self.what = reason, what


async def bring(hass, rules, entries):
    """`entries`: the plan's entry number -> the id of its working entry here. {"ready": [{"kind", "name", "enabled",
    "notes"}], "missing": [{"kind", "name", "reason", "what"}]}"""
    result = {"ready": [], "missing": list(rules["left"])}
    if not rules["scenes"] and not rules["automations"]:
        return result
    found = await _entities(hass, rules["refs"], entries)
    scenes = await _add(hass, "scene", rules["scenes"], found, {}, {}, result)
    labels = _labels(hass, rules, found)
    await _add(hass, "automation", rules["automations"], found, scenes, labels, result)
    return result


# ---- the entities ----------------------------------------------------------------------------------------------------

async def _entities(hass, refs, entries):
    """Each ref's entity id, or a Stays that tells why there is none."""
    for left in range(WAIT, -1, -1):
        found = [_entity(hass, ref, entries) for ref in refs]
        if not left or not any(isinstance(item, Stays) and item.reason == "part" for item in found):
            return found
        await asyncio.sleep(1)


def _entity(hass, ref, entries):
    entry_id = entries.get(ref["entry"])
    if entry_id is None:
        return Stays("device", ref["device"])
    registry, devices = entity_registry.async_get(hass), device_registry.async_get(hass)
    items = [item for item in entity_registry.async_entries_for_config_entry(registry, entry_id) if item.domain in ref["domains"]]
    if ref["unique"] is not None:
        items = [item for item in items if item.unique_id == ref["unique"] or item.unique_id.partition("-")[2] == ref["unique"]]
    else:
        items = [item for item in items if item.entity_category is None]
    if ref["identifier"]:
        mark, own = _plain(ref["identifier"]), set()
        for device in device_registry.async_entries_for_config_entry(devices, entry_id):
            if mark in {_plain(value) for pair in device.identifiers | device.connections for value in pair}:
                own.add(device.id)
        items = [item for item in items if item.device_id in own]
    if len(items) != 1:
        return Stays("part", ref["device"])
    item = items[0]
    if item.disabled_by:
        return Stays("disabled", ref["device"])
    if ref["unit"]:
        state = hass.states.get(item.entity_id)
        unit = hass.config.units.temperature_unit if item.domain == "climate" else \
            state.attributes.get("unit_of_measurement") if state else item.unit_of_measurement
        if unit != ref["unit"]:
            return Stays("unit", ref["device"])
    return item.entity_id


def _plain(value):
    return str(value).lower().replace("-", "").replace(":", "")


def _labels(hass, rules, found):
    """The tags the automations switch, as labels on their entities: {tag: its label's id, or a Stays}."""
    labels, registry, made = label_registry.async_get(hass), entity_registry.async_get(hass), {}
    for tag, refs in rules["labels"].items():
        members = [found[int(ref[1:])] for ref in refs]
        wrong = next((item for item in members if isinstance(item, Stays)), None)
        if wrong:
            made[tag] = wrong
            continue
        label = labels.async_get_label_by_name(tag) or labels.async_create(tag)
        # One of this name that is on other things already would switch those too.
        others = [item.entity_id for item in entity_registry.async_entries_for_label(registry, label.label_id) if item.entity_id not in members]
        if others or device_registry.async_entries_for_label(device_registry.async_get(hass), label.label_id):
            made[tag] = Stays("label", tag)
            continue
        for entity_id in members:
            registry.async_update_entity(entity_id, labels=registry.async_get(entity_id).labels | {label.label_id})
        made[tag] = label.label_id
    return made


# ---- the files -------------------------------------------------------------------------------------------------------

def _filled(value, found, scenes, labels, key=None):
    """A configuration with the real names in the place of the plan's marks; a text of the user's is never taken for one."""
    if isinstance(value, dict):
        return {(_name(name, found, scenes, labels) if key == "entities" else name): _filled(item, found, scenes, labels, name)
                for name, item in value.items()}
    if isinstance(value, list):
        return [_filled(item, found, scenes, labels) for item in value]
    return _name(value, found, scenes, labels) if key in ("entity_id", "label_id", "action") else value


def _name(mark, found, scenes, labels):
    if not isinstance(mark, str) or not mark.startswith("@"):
        return mark
    kind, _, rest = mark[1:].partition(":")
    if kind in ("scene", "label"):
        known = (scenes if kind == "scene" else labels).get(rest)
        if known is None:
            raise Stays("scene")
    else:
        number, _, service = mark[1:].partition("!")
        known = found[int(number)]
        if service and isinstance(known, str):
            return "%s.%s" % (known.partition(".")[0], service)
    if isinstance(known, Stays):
        raise Stays(known.reason, known.what)
    return known


async def _add(hass, kind, items, found, scenes, labels, result):
    """Writes the items that can be made, and gives {our id: entity id} of those Home Assistant took."""
    file, platform = KINDS[kind]
    path = Path(hass.config.path(file))
    before, there = await hass.async_add_executor_job(_read, path)
    ready, new = {}, []

    def stays(item, reason, what=None):
        result["missing"].append({"kind": kind, "name": item["name"], "reason": reason, "what": what})

    def moved(item, entity_id):
        ready[item["id"]] = entity_id
        result["ready"].append({"kind": kind, "name": item["name"], "enabled": item.get("enabled", True), "notes": item["notes"]})

    for item in items:
        try:
            config = {"id": item["id"], **_filled(item["config"], found, scenes, labels)}
            own = next((one for one in there or [] if isinstance(one, dict) and str(one.get("id")) == item["id"]), None)
            if own is not None:
                if own != config:
                    raise Stays("own_version")
                moved(item, _entity_id(hass, kind, platform, item["id"]))
                continue
            if there is None:
                raise Stays("not_loaded")
            if kind == "automation":
                await async_validate_config_item(hass, item["id"], _copy(config))
            else:
                PLATFORM_SCHEMA({"platform": "homeassistant", "states": [_copy(config)]})
            new.append((item, config))
        except Stays as why:
            stays(item, why.reason, why.what)
        except Exception as error:  # what its checks refuse has many types
            stays(item, "not_loaded", str(error)[:200])
    if not new:
        return ready
    taken = await _written(hass, kind, platform, path, before, there, new)
    if len(taken) < len(new):  # the ones it did not take go out of the file again
        taken = await _written(hass, kind, platform, path, before, there, [pair for pair in new if pair[0]["id"] in taken])
    off = []
    for item, _ in new:
        if item["id"] not in taken:
            stays(item, "not_loaded")
            continue
        moved(item, taken[item["id"]])
        if not item.get("enabled", True):
            off.append(taken[item["id"]])
    if off:
        await hass.services.async_call("automation", "turn_off", {"entity_id": off}, blocking=True)
        await restore_state.async_get(hass).async_dump_states()  # its own save is minutes away: a power cut must not start them
    return ready


async def _written(hass, kind, platform, path, before, there, pairs):
    """The file with these at its end, loaded: {id: entity id} of those that work."""
    if not await hass.async_add_executor_job(_write, path, before, there, [config for _, config in pairs]):
        return {}
    try:
        await hass.services.async_call(kind, "reload", {}, blocking=True)
    except HomeAssistantError:
        return {}
    await hass.async_block_till_done()
    found = {item["id"]: _entity_id(hass, kind, platform, item["id"]) for item, _ in pairs}
    return {key: entity_id for key, entity_id in found.items()
            if entity_id and (state := hass.states.get(entity_id)) and (kind == "scene" or state.state != "unavailable")}


def _entity_id(hass, kind, platform, item_id):
    return entity_registry.async_get(hass).async_get_entity_id(kind, platform, item_id)


def _copy(value):
    return {key: _copy(item) for key, item in value.items()} if isinstance(value, dict) else \
        [_copy(item) for item in value] if isinstance(value, list) else value


def _read(path):
    """The file's text and what it says: a list, or None for one that is made in another way."""
    try:
        text = path.read_text("utf-8")
        said = load_yaml(str(path))
    except FileNotFoundError:
        return "", []
    except (OSError, UnicodeError, HomeAssistantError):
        return "", None
    return text, said if isinstance(said, list) else [] if not said else None


def _write(path, before, there, configs):
    """The file as it was, with ours after it; put back when it would not say the same as before and ours."""
    text = (before.rstrip("\n") + "\n\n" if there else "") + (dump(configs) if configs else "" if there else "[]\n")
    write_utf8_file_atomic(str(path), text)
    try:
        if load_yaml(str(path)) == there + configs:
            return True
    except HomeAssistantError:
        pass
    write_utf8_file_atomic(str(path), before or "[]\n")
    return False
