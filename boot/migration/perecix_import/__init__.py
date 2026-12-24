"""Brings a Perecix Home into a new Home Assistant, then removes itself.

Home Assistant has no format for another system's data, and its own files (.storage) change with its versions. So
nothing is written into those: this one-time integration, put beside a new Home Assistant's configuration, asks Home
Assistant itself to make the rooms and to set the devices up, with the same calls its own pages use. A device that
cannot be set up is told about, never half made. The scenes and automations come after them (rules.py).

It reads perecix_import.json (made by boot/migration/to_ha.py), writes what happened to perecix_import_result.json
and shows it as a notification. Keys are in the first file, so it is deleted at the end.
"""

import asyncio
import json
import logging
import shutil
from pathlib import Path
from types import MappingProxyType

from homeassistant.components import persistent_notification
from homeassistant.config_entries import HANDLERS, SOURCE_IMPORT, SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry, device_registry
from homeassistant.helpers.start import async_at_started
from homeassistant.loader import async_get_integration

from . import rules

DOMAIN = "perecix_import"
PLAN, RESULT = "perecix_import.json", "perecix_import_result.json"
LINE = "perecix_import:"
LOG = logging.getLogger(__name__)
TRIES, PAUSE = 5, 20  # a device may still be starting after a power cut or a switch
MAX_STEPS = 6
APPEARS = 30  # seconds
TEXTS = {
    "hu": {"title": "Az otthonod átköltözött", "rooms": "Szobák: %d", "ready": "Működő eszközök:",
           "missing": "Ezeket neked kell felvenni:", "none": "nincs ilyen",
           "reasons": {"pair_again": "a képernyőjén megjelenő kóddal kell párosítani", "maker_account": "a gyártó fiókjával kell belépni",
                       "set_on_device": "a készülék saját oldalán kell beállítani", "simulated": "szimulált eszköz volt",
                       "add_by_address": "a címével kell felvenni", "found_by_ha": "a Home Assistant magától megtalálja",
                       "not_in_ha": "a Home Assistant alapból nem kezeli"},
           "failed": "most nem sikerült elérni",
           "rules": "Jelenetek és automatizmusok:", "left": "Ezek a jelenetek és automatizmusok nem jöttek át:",
           "off": "ki van kapcsolva, ahogy eddig is",
           "notes": {"notice_page": "az üzenete itt, az értesítések között jelenik meg, a telefonra nem megy ki"},
           "why": {"device": "%s nem működik itt", "device_gone": "olyan eszközt használ, ami már nem volt meg", "part": "%s használt része itt nem található",
                   "disabled": "%s figyelt értéke itt ki van kapcsolva", "unit": "%s értéke itt más mértékegységben van",
                   "tag_in_scene": "a „%s” címke minden eszközét kapcsolja, ezt itt egy jelenet nem tudja",
                   "scene_part": "%s beállítását itt egy jelenet nem tudja", "setting": "%s beállítását itt másképp kell megadni",
                   "light_unsaid": "%s fényerejét vagy színét bekapcsolás nélkül állítja, ez itt bekapcsolná",
                   "loop_limit": "percenkénti korlátja van, ilyen itt nincs", "scene": "a jelenete nem jött át", "wait_until": "egy adott napig vár, ilyen lépés itt nincs",
                   "template": "a szövegében kapcsos zárójel van, amit itt a rendszer kiszámolna", "recipients": "kiválasztott embereknek szól, itt mindenki látná",
                   "picture": "kameraképet küld", "controller": "a Perecix Home vezérlőjét figyeli", "trigger": "%s indító feltétele itt nem ugyanezt jelentené",
                   "label": "a „%s” címke itt máson is rajta van", "own_version": "itt már van belőle egy, az maradt",
                   "not_loaded": "a Home Assistant nem fogadta el"}},
    "en": {"title": "Your home has moved in", "rooms": "Rooms: %d", "ready": "Working devices:",
           "missing": "These need you to add them:", "none": "none",
           "reasons": {"pair_again": "pair it with the code on its screen", "maker_account": "sign in with its maker's account",
                       "set_on_device": "set it on the device's own page", "simulated": "it was a simulated device",
                       "add_by_address": "add it by its address", "found_by_ha": "Home Assistant finds it by itself",
                       "not_in_ha": "Home Assistant has no built-in support for it"},
           "failed": "it could not be reached now",
           "rules": "Scenes and automations:", "left": "These scenes and automations did not come over:",
           "off": "switched off, as it was",
           "notes": {"notice_page": "its message appears here among the notifications, it does not go to a phone"},
           "why": {"device": "%s does not work here", "device_gone": "it uses a device that was gone already", "part": "the part of %s it uses is not found here",
                   "disabled": "the value of %s it watches is disabled here", "unit": "the value of %s has another unit here",
                   "tag_in_scene": "it switches everything with the tag “%s”, which a scene cannot do here",
                   "scene_part": "a scene cannot set this on %s here", "setting": "this setting of %s has to be given in another way here",
                   "light_unsaid": "it sets the brightness or colour of %s without switching it on, which would switch it on here",
                   "loop_limit": "it has a limit per minute, which is not known here", "scene": "its scene did not come over", "wait_until": "it waits until a given day, there is no such step here",
                   "template": "its text has braces in it, which would be calculated here", "recipients": "it is for chosen people, everybody would see it here",
                   "picture": "it sends a camera's picture", "controller": "it watches a controller of Perecix Home", "trigger": "what starts it on %s would not mean the same here",
                   "label": "the label “%s” is on other things here too", "own_version": "there is one here already, that has stayed",
                   "not_loaded": "Home Assistant did not accept it"}},
}


async def async_setup(hass, config):
    async_at_started(hass, _started)
    return True


async def _started(hass):
    hass.async_create_background_task(_run(hass), DOMAIN)


async def _run(hass):
    folder = Path(hass.config.config_dir)
    try:
        plan = json.loads(await hass.async_add_executor_job((folder / PLAN).read_text, "utf-8"))
    except (OSError, ValueError) as error:
        LOG.error("%s cannot be read: %s", PLAN, error)
        return
    settings = {key: plan[key] for key in ("location_name", "time_zone", "language") if plan.get(key)}
    if settings and not plan.get("returning"):
        place = {key: value for key, value in (plan.get("location") or {}).items() if key in ("latitude", "longitude")}
        await hass.config.async_update(**settings, **place)
    rooms = area_registry.async_get(hass)
    for name in plan.get("rooms", []):
        rooms.async_get_or_create(name)

    waiting, ready, missing = list(plan.get("entries", [])), [], list(plan.get("left_out", []))
    for attempt in range(TRIES):
        again = []
        for item in waiting:
            reason = await _entry(hass, item)
            if reason is None:
                ready += await _place(hass, item, plan.get("returning"))
            else:
                item["reason"] = reason
                again.append(item)
        waiting = again
        if not waiting or attempt == TRIES - 1:
            break
        await asyncio.sleep(PAUSE)
    for item in waiting:
        missing += [{"name": device["name"], "room": device.get("room"), "reason": item["reason"]} for device in item["devices"]]

    result = {"rooms": len(plan.get("rooms", [])), "ready": ready, "missing": missing}
    if plan.get("rules"):
        working = {number: item["entry_id"] for number, item in enumerate(plan["entries"]) if not any(item is one for one in waiting)}
        try:
            result["rules"] = await rules.bring(hass, plan["rules"], working)
        except Exception as error:  # the devices are in: what comes after them must not hide that
            LOG.exception("The scenes and automations could not be brought in")
            result["rules"] = {"ready": [], "missing": [*plan["rules"]["left"], *(
                {"kind": kind, "name": item["name"], "reason": "not_loaded", "what": type(error).__name__}
                for kind in ("scene", "automation") for item in plan["rules"][kind + "s"])]}
    await hass.async_add_executor_job(_finish, folder, result)
    persistent_notification.async_create(hass, _message(plan.get("language"), result), _texts(plan)["title"], DOMAIN)
    LOG.warning("Perecix Import is done: %d devices ready, %d left for the user", len(ready), len(missing))


async def _entry(hass, item):
    """Sets one integration up; None, or why it could not be done."""
    domain = item["domain"]
    try:
        if "data" in item:  # its key is known already: no page of Home Assistant can take it
            return await _direct(hass, item)
        result = await hass.config_entries.flow.async_init(domain, context={"source": SOURCE_USER})
        asked = []
        while result["type"] == FlowResultType.FORM and len(asked) < MAX_STEPS:
            step = result["step_id"]
            if step not in item["answers"] or step in asked:
                hass.config_entries.flow.async_abort(result["flow_id"])
                return next(iter((result.get("errors") or {}).values()), "needs_" + step)
            asked.append(step)
            result = await hass.config_entries.flow.async_configure(result["flow_id"], item["answers"][step])
        if result["type"] == FlowResultType.CREATE_ENTRY:
            item["entry_id"] = result["result"].entry_id
        elif result["type"] == FlowResultType.ABORT and result["reason"] in ("already_configured", "single_instance_allowed"):
            # Home Assistant found it by itself meanwhile.
            entry = _existing(hass, item)
            if entry is None:
                return result["reason"]
            item["entry_id"] = entry.entry_id
        else:
            return result.get("reason") or "unknown"
        return await _loaded(hass, item["entry_id"])
    except Exception as error:  # another integration's code: one failing device must not stop the others
        LOG.exception("%s could not be set up", domain)
        return type(error).__name__


def _existing(hass, item):
    entries = hass.config_entries.async_entries(item["domain"])
    if item.get("unique_id"):
        entries = [entry for entry in entries if entry.unique_id == item["unique_id"]]
    return entries[0] if entries else None


async def _direct(hass, item):
    entry = _existing(hass, item)
    made = entry is None
    if made:
        integration = await async_get_integration(hass, item["domain"])
        await integration.async_get_platform("config_flow")
        flow = HANDLERS[item["domain"]]
        if flow.VERSION != item["version"]:
            return "unknown_version"  # its data has another shape in this Home Assistant: not guessed
        entry = ConfigEntry(domain=item["domain"], title=item["title"], data=item["data"], options={}, source=SOURCE_IMPORT,
                            unique_id=item.get("unique_id"), version=flow.VERSION, minor_version=flow.MINOR_VERSION,
                            discovery_keys=MappingProxyType({}), subentries_data=None)
        await hass.config_entries.async_add(entry)
    item["entry_id"] = entry.entry_id
    reason = await _loaded(hass, entry.entry_id)
    if reason and made:  # one that was there before is its user's
        await hass.config_entries.async_remove(entry.entry_id)
    return reason


async def _loaded(hass, entry_id):
    await hass.async_block_till_done()
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None:
        return "unknown"
    return None if entry.state is ConfigEntryState.LOADED else entry.reason or entry.state.value


async def _place(hass, item, returning=False):
    """The devices of a working entry get their own name and room; one that was here before keeps a room it had, when none
    is told."""
    devices, rooms = device_registry.async_get(hass), area_registry.async_get(hass)
    placed = []
    for wanted in item["devices"]:
        mark = _plain(wanted.get("identifier") or "")
        for _ in range(APPEARS):  # some appear only when their integration has reached them (Cast)
            match = [device for device in device_registry.async_entries_for_config_entry(devices, item["entry_id"])
                     if not mark or mark in {_plain(value) for pair in device.identifiers | device.connections for value in pair}]
            if match:
                break
            await asyncio.sleep(1)
        room = rooms.async_get_area_by_name(wanted["room"]) if wanted.get("room") else None
        for device in match[:1]:
            keep = device.area_id if returning and room is None else None
            devices.async_update_device(device.id, name_by_user=wanted["name"], area_id=room.id if room else keep)
        placed.append({"name": wanted["name"], "room": wanted.get("room"), "placed": bool(match)})
    return placed


def _plain(value):
    """An id or a MAC the same way, however each system writes it."""
    return str(value).lower().replace("-", "").replace(":", "")


def _finish(folder, result):
    (folder / RESULT).write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")
    (folder / PLAN).unlink()
    configuration = folder / "configuration.yaml"
    lines = configuration.read_text("utf-8").splitlines(keepends=True)
    configuration.write_text("".join(line for line in lines if line.strip() != LINE), "utf-8")
    shutil.rmtree(folder / "custom_components" / DOMAIN, ignore_errors=True)


def _texts(plan):
    return TEXTS.get(plan.get("language"), TEXTS["en"])


def _message(language, result):
    texts = TEXTS.get(language, TEXTS["en"])

    def lines(devices):
        return "\n".join("- %s%s%s" % (
            device["name"], " (%s)" % device["room"] if device.get("room") else "",
            ": " + texts["reasons"].get(device["reason"], texts["failed"]) if "reason" in device else "")
            for device in devices) or texts["none"]
    def why(item):
        said = texts["why"].get(item["reason"], texts["why"]["not_loaded"])
        return said % (item.get("what") or "?") if "%s" in said else said
    said = result.get("rules") or {"ready": [], "missing": []}
    made = ["- %s%s" % (item["name"], "".join(
        ": " + text for text in ["; ".join([texts["notes"][note] for note in item["notes"]] + ([] if item["enabled"] else [texts["off"]]))] if text))
        for item in said["ready"]]
    left = ["- %s: %s" % (item["name"], why(item)) for item in said["missing"]]
    return "\n\n".join([texts["rooms"] % result["rooms"], texts["ready"] + "\n" + lines(result["ready"]),
                        texts["missing"] + "\n" + lines(result["missing"]),
                        *([texts["rules"] + "\n" + "\n".join(made)] if made else []), *([texts["left"] + "\n" + "\n".join(left)] if left else [])])
