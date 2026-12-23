"""Writing a big models.json without numbering capabilities by hand.

A capability's address is (channel, type, instance): two of the same type on one channel need different instances,
and an instance once shipped must never change (saved automations and scenes point at it).

As a library, from a short Python script of the driver's tables:

    from tools.models_json import Channel, write
    inverter = Channel(1, "Inverter")
    inverter.add("number", label="PV1 voltage", unit="V", category="diagnostic", access=["read"],
                 driver={"reading": "pv1_voltage"})          # number #1
    inverter.add("number", label="PV1 current", unit="A", ...) # number #2, numbered by itself
    write("drivers/acme/models.json", {"models": [{"match": {...}, "name": "...", "channels": [inverter.spec()]}]})

As a command, on a models.json edited by hand:

    python -m tools.models_json number <driver id>

gives a capability that clashes with an earlier one of its type on its channel (the schema's "has number #1 twice")
the next free instance; every capability that is already right keeps its own.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Channel:
    """One channel of a model: its capabilities numbered by type in the order they are added."""

    def __init__(self, channel: int, label: str | None = None, **extra):
        self.channel, self.label, self.extra = channel, label, extra
        self.capabilities: list[dict] = []
        self.used: dict[str, set[int]] = {}

    def add(self, type: str, instance: int | None = None, **fields) -> dict:  # noqa: A002 - the catalogue's word
        """A capability of `type` with its fields (label, category, access, unit, driver…); its instance is the next
        free one of its type on this channel unless given. -> the capability (to change it further)."""
        used = self.used.setdefault(type, set())
        if instance is None:
            instance = next(number for number in range(1, len(used) + 2) if number not in used)
        elif instance in used:
            raise ValueError("channel %d has %s #%d twice" % (self.channel, type, instance))
        used.add(instance)
        item = {"type": type, **fields}
        earlier = [other for other in self.capabilities if other["type"] == type]
        for other in earlier:  # one of several: each says its number (the first was a lone one so far)
            other.setdefault("instance", 1)
        if instance != 1 or earlier:
            item["instance"] = instance
        self.capabilities.append(item)
        return item

    def spec(self) -> dict:
        """The channel as models.json writes it."""
        return {"channel": self.channel, **({"label": self.label} if self.label else {}), **self.extra,
                "capabilities": self.capabilities}


def write(path, data) -> None:
    """models.json as the repository keeps it: two-space indent, the Hungarian letters as they are, a last newline."""
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def number(data) -> list[str]:
    """Gives each clashing capability (a type and instance already used on its channel) the next free instance, in
    place. -> what it changed, one line each."""
    changes = []
    layouts = [("template %s" % name, layout) for name, layout in (data.get("templates") or {}).items()]
    layouts += [("model %s" % model.get("name"), model.get("channels") or []) for model in data.get("models") or []]
    for where, layout in layouts:
        for channel in layout:
            capabilities = channel.get("capabilities") or []
            seen, clashing = set(), []
            for item in capabilities:  # what is already right stays: the first of each (type, instance)
                key = (item["type"], item.get("instance", 1))
                if key in seen:
                    clashing.append(item)
                else:
                    seen.add(key)
            for item in clashing:
                used = {instance for type_, instance in seen if type_ == item["type"]}
                free = next(number for number in range(1, len(used) + 2) if number not in used)
                changes.append("%s, channel %s: %s %r: #%d -> #%d" % (where, channel.get("channel"), item["type"],
                                                                      item.get("label", ""), item.get("instance", 1), free))
                item["instance"] = free
                seen.add((item["type"], free))
    return changes


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.models_json", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    numbered = commands.add_parser("number", help="give clashing capabilities the next free instance")
    numbered.add_argument("id", help="the driver's folder name under drivers/")
    args = parser.parse_args(argv)
    path = ROOT / "drivers" / args.id / "models.json"
    if not path.exists():
        print("there is no %s" % path.relative_to(ROOT), file=sys.stderr)
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))
    changes = number(data)
    if changes:
        write(path, data)
    print("\n".join(changes) if changes else "every capability has its own instance already")
    return 0


if __name__ == "__main__":
    sys.exit(main())
