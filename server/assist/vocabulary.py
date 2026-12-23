"""What the assistant can name in a home: the user's devices (channels), places, scenes and automations.

Made from the same per-user state the web UI shows (`snapshot(user)`: only what the user may see, each channel with
the user's access), so the assistant cannot know of a device the user cannot see. A place is a tag ("Nappali");
a name is a channel's own name, or its device's (a device's name also stands for all its channels).
"""

from dataclasses import dataclass, field

from drivers._core import legacy
from server.assist import hungarian

# The domain a channel belongs to, from its main capability (what "the lights", "the covers" mean).
DOMAINS = {"light": "light", "switch": "switch", "climate": "climate", "cover": "cover", "media": "media",
           "vacuum": "vacuum", "swing": "swing", "appliance": "appliance"}
CONTROLLABLE = ("light", "switch", "climate", "cover", "media", "vacuum", "swing")


@dataclass
class Target:
    """One channel the assistant can name: where it is, what it can do and what the user may do with it."""
    edge: str
    device_id: str
    channel: int
    name: str
    device_name: str
    device: dict = field(repr=False)
    items: list = field(repr=False)
    domain: str = "other"
    areas: list = field(default_factory=list)
    aliases: list = field(default_factory=list)
    access: str = "view"
    protected: bool = False
    online: bool = True

    @property
    def key(self):
        return "%s|%s|%s" % (self.edge, self.device_id, self.channel)

    def item(self, kind):
        """The channel's first capability of a type ("light", "sensor:temperature")."""
        return next((item for item in self.items if item.type == kind), None)

    def sensors(self, sensor_class):
        return [item for item in self.items if item.type == "sensor:" + sensor_class]


def _channel_access(device, index):
    """(the user's access, the channel's tags or None, its aliases)."""
    for channel in device.get("channels") or []:
        if isinstance(channel, dict) and channel.get("index") == index:
            aliases = channel.get("aliases") or (device.get("aliases") if len(device["channels"]) == 1 else None)
            return channel.get("access") or device.get("access") or "view", channel.get("tags"), list(aliases or [])
    return device.get("access") or "view", None, list(device.get("aliases") or [])


def targets(state):
    """Every channel of every device the user sees, as Targets."""
    found = []
    for edge in state.get("edges") or []:
        for device in edge.get("devices") or []:
            try:
                model = legacy.describe(device)
            except (KeyError, TypeError, ValueError):
                continue  # a device the model cannot read is left out, not the whole home
            single = len(model.channels) == 1
            for channel in model.channels:
                items = [item for item in channel.capabilities if getattr(item, "category", "main") == "main"]
                if not items:
                    continue
                access, tags, aliases = _channel_access(device, channel.index)
                main = next((DOMAINS[item.type] for item in items if item.type in DOMAINS), None)
                domain = main or ("sensor" if any(item.type.startswith("sensor:") for item in items) else "other")
                name = (device.get("name") if single else channel.name) or channel.name or device.get("name") or device["id"]
                found.append(Target(edge["id"], device["id"], channel.index, name.strip(), (device.get("name") or name).strip(),
                                    device, items, domain, list(tags if tags is not None else device.get("tags") or []),
                                    [alias.strip() for alias in aliases if isinstance(alias, str) and alias.strip()],
                                    access, bool(device.get("protected")), device.get("online", True) is not False))
    return found


def _norm(text):
    return " ".join(text.casefold().split())


@dataclass
class Vocabulary:
    targets: list
    scenes: list          # [{"id", "name"}]
    automations: list     # [{"id", "name"}]
    names: dict = field(default_factory=dict)   # normalised name -> [Target]
    areas: dict = field(default_factory=dict)   # normalised place -> the place as written

    def in_area(self, area):
        wanted = _norm(area)
        return [target for target in self.targets if any(_norm(tag) == wanted for tag in target.areas)]


def build(state, scenes=(), automations=()):
    """The home's vocabulary from the user's state, scenes and automations."""
    found = targets(state)
    names, areas = {}, {}
    for target in found:
        names.setdefault(_norm(target.name), []).append(target)
        if _norm(target.device_name) != _norm(target.name):
            names.setdefault(_norm(target.device_name), []).append(target)  # a device's name: all its channels
        for alias in target.aliases:  # "tévé", "TV": the admin's other names for it
            if target not in names.setdefault(_norm(alias), []):
                names[_norm(alias)].append(target)
        for tag in target.areas:
            areas.setdefault(_norm(tag), tag)
    return Vocabulary(found, list(scenes), list(automations), names, areas)


def slot_lists(vocabulary, language):
    """The lists the sentences refer to ({name}, {name_t}, {area_ban}, {scene}…) as hassil list values: each
    spoken form -> the normalised name it stands for."""

    def values(names, cases, article=True):
        result = []
        for key, written in names:
            forms = []
            for case in cases:
                forms += [written] if case is None else hungarian.phrase_forms(written, case)
            if article and language == "hu":
                forms = hungarian.with_article(forms)
            elif article:
                forms = forms + ["the " + form for form in forms]
            result += [{"in": form, "out": key} for form in dict.fromkeys(forms)]
        return {"values": result or [{"in": "␀", "out": ""}]}  # an empty list must still parse

    def written(key, targets):
        """The name as written (its case and spelling make the forms), whichever of the target's names it is."""
        for target in targets:
            for name in [target.name, target.device_name, *target.aliases]:
                if _norm(name) == key:
                    return name
        return key

    names = [(key, written(key, targets)) for key, targets in vocabulary.names.items()]
    areas = list(vocabulary.areas.items())
    scenes = [(_norm(item["name"]), item["name"]) for item in vocabulary.scenes]
    automations = [(_norm(item["name"]), item["name"]) for item in vocabulary.automations]
    if language != "hu":
        return {"name": values(names, [None]), "name_t": values(names, [None]),
                "area": values(areas, [None]), "area_ban": values(areas, [None]), "area_i": values(areas, [None], article=False),
                "scene": values(scenes, [None]), "scene_t": values(scenes, [None]),
                "automation": values(automations, [None]), "automation_t": values(automations, [None])}
    return {"name": values(names, [None]), "name_t": values(names, ["t"]),
            "area": values(areas, [None]), "area_ban": values(areas, ["ban"]), "area_i": values(areas, ["i"], article=False),
            "scene": values(scenes, [None]), "scene_t": values(scenes, ["t"]),
            "automation": values(automations, [None]), "automation_t": values(automations, ["t"])}
