"""models.json made from the register tables (drivers/deye/registers.py): `python -m drivers.deye models` writes it,
tests/test_deye_driver.py checks it is up to date.

Every field becomes a capability on its channel (a number, a truth value, a choice or a text); a few are the driver's
own (the meters, the battery's charge, the fault codes, the time-of-use lines, the clock's button, values worked out
from others). A capability already in models.json keeps its instance (saved automations and scenes point at it, by
channel, type and instance): it is found again by what the driver reads for it; a new one gets the next free instance
of its type on its channel.
"""

import json
from pathlib import Path

from drivers.deye import registers as maps

FOLDER = Path(__file__).parent
MODELS = FOLDER / "models.json"
SETUP = {
    "hybrid1": "Put the inverter's Solarman data logger (the Wi-Fi or LAN stick) on the home network with the Solarman "
               "Smart app first. Add it by the logger's IP address: its serial number is asked from the logger itself. "
               "Settings are written as in the inverter's own menu: change them only as your installer agrees.",
    "hybrid3": "Put the inverter's Solarman data logger (the Wi-Fi or LAN stick) on the home network with the Solarman "
               "Smart app first. Add it by the logger's IP address: its serial number is asked from the logger itself. "
               "Low- (SG0xLP3) and high-voltage (SG01HP3) models are told apart by the inverter itself. Settings are "
               "written as in the inverter's own menu: change them only as your installer agrees.",
    "string": "Put the inverter's Solarman data logger (the Wi-Fi or LAN stick) on the home network with the Solarman "
              "Smart app first. Add it by the logger's IP address: its serial number is asked from the logger itself. "
              "At night the inverter sleeps and shows as offline; its counters stay.",
    "micro": "Put the microinverter on the home network with the Solarman Smart app first (its data logger is built "
             "in). Add it by its IP address: its serial number is asked from it. At night it sleeps and shows as "
             "offline; its counters stay.",
}
NAMES = {"hybrid1": "Deye single-phase hybrid inverter", "hybrid3": "Deye three-phase hybrid inverter",
         "string": "Deye string inverter", "micro": "Deye microinverter"}
# Fields shown through a capability of the driver's own (or not at all: the raw alarm and fault words).
OWN = {"battery_soc", "device_type", "alarm_1", "alarm_2", "fault_1", "fault_2", "fault_3", "fault_4"}
TEXTS = ("text", "text_swapped", "version", "clock")


def _number(spec: dict, unit: str | None) -> dict:
    return {**spec, **({"unit": unit} if unit else {})}


def capability(field) -> dict:
    """A field as a models.json capability."""
    access = ["read", "write"] if field.write else ["read"]
    spec = {"category": field.category, "label": field.label, "access": access}
    if field.kind in ("enum", "bits"):
        names = list(dict.fromkeys(name for name, _ in field.enum.values()))
        titles = dict(dict.fromkeys(name for name, _ in field.enum.values()))
        titles.update({name: title for name, title in field.enum.values()})
        if field.kind == "bits":
            names, titles = ["none", *names], {**maps.AC_COUPLING_TITLES, **titles}
        elif not field.write:
            names, titles = [*names, "unknown"], {**titles, "unknown": "Unknown"}
        spec = {"type": "enum", **spec, "values": names, "titles": titles}
    elif field.kind in ("flag", "bit"):
        spec = {"type": "binary", **spec}
    elif field.kind in TEXTS:
        spec = {"type": "text", **spec}
    else:
        spec = {"type": "number", **spec}
        if field.write:
            spec.update({"min": field.low, "max": field.high, "step": field.step})
        spec = _number(spec, field.unit)
    if field.installer:
        spec["installer"] = True
    spec["driver"] = {"reading": field.id, "write": field.id} if field.write else {"reading": field.id}
    return spec


def _read(label, reading, unit=None, category="diagnostic", kind="number", **more):
    spec = {"type": kind, "category": category, "label": label, "access": ["read"], **more}
    return {**(_number(spec, unit) if kind == "number" else spec), "driver": {"reading": reading}}


def _own(family: str) -> dict[int, list[dict]]:
    """The driver's own capabilities, by channel (first: before the fields; the rest after them)."""
    hybrid = family.startswith("hybrid")
    power = "inverter_power" if hybrid else "active_power"
    own = {maps.INVERTER: [
        {"type": "power_meter", "category": "main", "driver": {"power": power, "energy": "total_yield"}},
        _read("PV power", "pv_power", "W", "main"),
        _read("Faults", "faults", category="main", kind="text"),
        _read("Alarms", "alarms"),
        _read("Power losses", "power_losses", "W") if hybrid else None,
        _read("Losses today", "losses_day", "kWh") if hybrid else None,
        _read("Losses in total", "losses_total", "kWh") if hybrid else None,
        {"type": "button", "category": "config", "label": "Set the clock to now", "driver": {"action": "sync_clock"}},
        # a string inverter's or a microinverter's strings: their power worked out (voltage × current)
        *([] if hybrid else [_read("PV%d power" % n, "pv%d_power" % n, "W") for n in range(1, 5)]),
    ]}
    if family == "micro":
        own[maps.INVERTER] += [{"type": "button", "category": "config", "label": title, "confirm": True, "installer": True,
                                "driver": {"action": action}} for action, (_, title) in maps.EEPROM_ACTIONS.items()]
    if hybrid:
        own[maps.GRID] = [{"type": "power_meter", "category": "main", "driver": {
            "power": "grid_power", "energy": "grid_total_import", "returned_energy": "grid_total_export"}}]
        own[maps.BATTERY] = [
            {"type": "sensor:battery", "category": "main", "driver": {"reading": "battery_soc"}},
            _read("Battery state", "battery_state", category="main", kind="enum", values=list(maps.BATTERY_STATES),
                  titles=dict(maps.BATTERY_STATES)),
            _read("Usable capacity (estimated)", "battery_capacity_estimate", "kWh"),
            _read("Charge cycles today", "battery_cycles_day"),
            _read("Charge cycles in total", "battery_cycles_total"),
            _read("State of health (estimated)", "battery_soh", "%"),
            {"type": "number", "category": "config", "label": "Battery nominal voltage", "access": ["read", "write"],
             "min": 12, "max": 1000, "step": 0.1, "unit": "V",
             "driver": {"reading": "battery_nominal_voltage", "store": "battery_nominal_voltage"}},
            {"type": "number", "category": "config", "label": "Battery rated cycles", "access": ["read", "write"],
             "min": 100, "max": 20000, "step": 100,
             "driver": {"reading": "battery_cycle_rating", "store": "battery_cycle_rating"}},
            {"type": "binary", "category": "config", "label": "Time of use", "access": ["read", "write"],
             "driver": {"reading": "tou_enabled", "write": "tou_enabled"}},
            {"type": "text", "category": "config", "label": "Time-of-use days (1 = Monday … 7 = Sunday)",
             "access": ["read", "write"], "driver": {"reading": "tou_days", "write": "tou_days"}},
            {"type": "text", "category": "config", "label": "Time-of-use programs (HH:MM/W/SoC %/charge; …)",
             "access": ["read", "write"], "driver": {"reading": "tou_programs", "write": "tou_programs"}},
            {"type": "text", "category": "config", "label": "Time-of-use battery voltages (V; …)",
             "access": ["read", "write"], "driver": {"reading": "tou_voltages", "write": "tou_voltages"}},
        ]
        own[maps.GENERATOR] = [{"type": "power_meter", "category": "main", "driver": {
            "power": "generator_power", "energy": "generator_total_energy"}}]
    return {channel: [item for item in items if item] for channel, items in own.items()}


def _key(channel: int, item: dict) -> tuple:
    return channel, item["type"], json.dumps(item.get("driver"), sort_keys=True)


def build(old: dict | None = None) -> dict:
    """The whole models.json; `old` (the file as it is) gives the instances already shipped."""
    kept, used = {}, {}
    for model in (old or {}).get("models", []):
        for channel in model.get("channels", []):
            for item in channel["capabilities"]:
                key = (model["name"], *_key(channel["channel"], item))
                kept[key] = item.get("instance", 1)
                used.setdefault((model["name"], channel["channel"], item["type"]), set()).add(item.get("instance", 1))
    models = []
    for family, fields in maps.FIELDS.items():
        name = NAMES[family]
        fields = list(fields) + ([field for n in range(1, maps.PACKS + 1) for field in maps.pack_fields(n)]
                                 if family == "hybrid3" else [])
        by_channel: dict[int, list[dict]] = {}
        for field in fields:
            if field.id not in OWN:
                by_channel.setdefault(field.channel, []).append(capability(field))
        own = _own(family)
        channels = []
        for index in sorted(set(by_channel) | set(own)):
            items = own.get(index, [])[:1] + by_channel.get(index, []) + own.get(index, [])[1:]
            # what models.json already had stays first, in its order; the new ones follow
            order = {key: n for n, key in enumerate(key for key in kept if key[0] == name and key[1] == index)}
            items.sort(key=lambda item: order.get((name, *_key(index, item)), len(order)))
            numbered = []
            for item in items:
                key = (name, *_key(index, item))
                taken = used.setdefault((name, index, item["type"]), set())
                instance = kept.get(key)
                if instance is None:
                    instance = next(n for n in range(1, len(taken) + 2) if n not in taken)
                    taken.add(instance)
                ordered = {"type": item["type"], **({"instance": instance} if instance != 1 or len(
                    [other for other in items if other["type"] == item["type"]]) > 1 else {}),
                           **{key: value for key, value in item.items() if key != "type"}}
                numbered.append(ordered)
            label = maps.CHANNEL_LABELS.get(index) or "Battery pack %d" % (index - maps.PACK_CHANNEL)
            channels.append({"channel": index, "label": label, "capabilities": numbered})
        models.append({"match": {"family": family}, "name": name, "setup": SETUP[family], "channels": channels})
    return {"models": models}


def missing(old: dict, new: dict) -> list[str]:
    """Capabilities of the old file the new one lost (a shipped one must stay)."""
    keys = lambda data: {(model["name"], *_key(channel["channel"], item), item.get("instance", 1))  # noqa: E731
                         for model in data["models"] for channel in model["channels"] for item in channel["capabilities"]}
    return sorted("%s, channel %s: %s %s" % (key[0], key[1], key[2], key[3]) for key in keys(old) - keys(new))


def write() -> list[str]:
    old = json.loads(MODELS.read_text(encoding="utf-8"))
    new = build(old)
    lost = missing(old, new)
    if lost:
        return ["not written: these would be lost: " + "; ".join(lost)]
    MODELS.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return []
