"""The contributor tool's driver skeleton: a whole driver folder in the standard layout (docs/driver-standard.md),
made from the manifest and models the editor built.

The skeleton runs as it is: its protocol is a placeholder JSON one, which its own mock speaks, so the driver can be
tried (in the browser with Pyodide, on a controller, in the tests) before a line of the real protocol is written.
The contributor then replaces protocol.py and connection.py with the device's own; driver.py and mock.py only
speak through protocol.py, so they keep working.

make_folder() is pure: it takes the two descriptions and returns {relative path: text}.
"""

import json
from string import Template

from drivers._core.mock import sample_state
from drivers._core.schema import capability_from

TRANSPORT_WORDS = {"wifi": "Wi-Fi (HTTP, TCP or UDP on the home network)", "lan": "the local network (HTTP, TCP or UDP)",
                   "ble": "Bluetooth LE", "zigbee": "Zigbee (through a coordinator)", "thread": "Thread / Matter",
                   "zwave": "Z-Wave (through a controller)", "cloud": "the maker's cloud API (HTTPS)",
                   "bridge": "the maker's bridge or gateway"}


def class_name(driver_id):
    return "".join(part.capitalize() for part in driver_id.split("_") if part) or "Device"


# Alike channels (the outlets of a strip) read differently, as real ones would: their load is scaled by these.
LOADS = (1, 0.37, 2.1, 0.08, 1.5)


def _initial_state(models, example_channels=None):
    """The mock's starting state; example_channels: as many channels as the device would report (the ones models.json
    does not list are like its last channel: a strip whose length the device tells)."""
    model = models["models"][0]
    layout = list(models["templates"][model["uses"]] if "uses" in model else model["channels"])
    for number in range(max(item["channel"] for item in layout) + 1, (example_channels or 0) + 1):
        layout.append(dict(layout[-1], channel=number))
    state = {}
    for position, channel in enumerate(layout):
        load = LOADS[position % len(LOADS)]
        for raw in channel["capabilities"]:
            item = capability_from(raw, "models.json")
            values = sample_state(item)
            for name in ("power", "energy", "current"):
                if isinstance(values.get(name), float):
                    values[name] = round(values[name] * load, 3 if name == "current" else 2)
            state["%d/%s/%d" % (channel["channel"], item.type, item.instance)] = values
    return state


def make_folder(manifest, models, kind_label="Eszköz", value_names=None, example_channels=None):
    """{path inside drivers/<id>/: text} of a driver that runs on its mock as it is. value_names: the Hungarian names
    of choice values (strings.hu.json "values"); example_channels: the mock's channel count when the device tells how
    many it has (models.json then describes the pattern: its last channel stands for every further one)."""
    driver_id = manifest["id"]
    words = {"id": driver_id, "Name": class_name(driver_id), "name": manifest["name"],
             "transport": manifest["transport"], "transport_words": TRANSPORT_WORDS.get(manifest["transport"], manifest["transport"])}
    fill = lambda text: Template(text).substitute(words)
    strings = {
        "name": kind_label,
        "pairing": {"confirm_device": "Add meg az eszköz címét, és ellenőrizzük, hogy válaszol-e."},
        "errors": {
            "unreachable": "Az eszköz nem válaszol. Be van kapcsolva, és elérhető a vezérlőről?",
            "protocol_error": "Az eszköz érthetetlen választ adott. Lehet, hogy más firmware fut rajta.",
            "unsupported": "Ezt az eszközt vagy funkciót a bekötés még nem ismeri.",
        },
    }
    if value_names:
        strings["values"] = dict(value_names)
    manifest = dict(manifest)
    manifest.setdefault("difficulty", {"level": "medium", "note": "Added by its address; check it answers first."})
    strings.setdefault("labels", {})["Added by its address; check it answers first."] = \
        "A címével kell felvenni; előbb nézd meg, hogy válaszol-e."
    manifest.setdefault("errors", {  # the English of strings["errors"] (both languages)
        "unreachable": "The device does not answer. Is it on, and can the controller reach it?",
        "protocol_error": "The device gave an answer we do not understand. It may run another firmware.",
        "unsupported": "The driver does not know this device or feature yet.",
    })
    return {
        "__init__.py": fill(INIT),
        "manifest.json": json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        "models.json": json.dumps(models, indent=2, ensure_ascii=False) + "\n",
        "protocol.py": fill(PROTOCOL),
        "connection.py": fill(CONNECTION),
        "driver.py": fill(DRIVER),
        "mock.py": fill(MOCK),
        "diagnostics.py": fill(DIAGNOSTICS),
        "__main__.py": fill(MAIN),
        "strings.hu.json": json.dumps(strings, indent=2, ensure_ascii=False) + "\n",
        "fixtures/state.json": json.dumps(_initial_state(models, example_channels), indent=2, ensure_ascii=False) + "\n",
        "NOTES.md": fill(NOTES),
    }


INIT = '''"""$name: made with the Perecix Home contributor tool.

Folder layout per docs/driver-standard.md. Quality: draft (runs on its mock; the device's own protocol is still to
be written in protocol.py and connection.py).
"""

DRIVER = "$id"
'''

PROTOCOL = '''"""$name: the messages and their meaning only (no network; tested on its own).

Made by the contributor tool as a starting point: the messages below are a placeholder JSON protocol that the mock
(mock.py) speaks. Replace them with the device's own (the maker's documentation, NOTES.md), keeping what each
function means; driver.py and mock.py only speak through these functions.

    read_request()                         -> {"method": "get_state"}
    answer                                 <- {"state": {"<channel>/<capability>/<instance>": {property: value}}}
    set_request(1, "switch", 1, {"on": True})
                                           -> {"method": "set", "target": "1/switch/1", "values": {"on": true}}
    action_request(1, "cover", 1, "open", {})
                                           -> {"method": "action", "target": "1/cover/1", "action": "open", "args": {}}
"""


def key(channel: int, capability: str, instance: int = 1) -> str:
    """Where one capability's state is in the device's answer."""
    return "%d/%s/%d" % (channel, capability, instance)


def read_request() -> dict:
    return {"method": "get_state"}


def set_request(channel: int, capability: str, instance: int, values: dict) -> dict:
    return {"method": "set", "target": key(channel, capability, instance), "values": dict(values)}


def action_request(channel: int, capability: str, instance: int, action: str, args: dict) -> dict:
    return {"method": "action", "target": key(channel, capability, instance), "action": action, "args": dict(args)}


def state_of(answer: dict) -> dict[str, dict]:
    """The answer to read_request -> {key: {property: value}}; ValueError when it is not one."""
    state = answer.get("state") if isinstance(answer, dict) else None
    if not isinstance(state, dict) or not all(isinstance(value, dict) for value in state.values()):
        raise ValueError("no state in the answer")
    return state


def refused(answer: object) -> bool:
    """The device said no (an error in its answer)."""
    return not isinstance(answer, dict) or "error" in answer
'''

CONNECTION = '''"""$name: the link to one device over $transport_words.

Made by the contributor tool: it does not talk to a real device yet. Write request() for the device's transport:
send one message of protocol.py, return the device's answer, and raise DriverError when it fails
("unreachable", "timeout", "auth_failed", "protocol_error"). Until then the driver runs on its mock (mock.py).
"""

from drivers._core.driver import Connection
from drivers._core.errors import DriverError

TIMEOUT = 4


class ${Name}Connection(Connection):
    def __init__(self, address: str, timeout: float = TIMEOUT):
        super().__init__()
        self.address = address
        self.timeout = timeout
        self._available = False

    def connect(self) -> None:
        from drivers.$id import protocol
        self.request(protocol.read_request())

    def close(self) -> None:
        self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def request(self, message: dict) -> dict:
        """One message of protocol.py -> the device's answer."""
        raise DriverError("unreachable", "the $transport link of $id is not written yet")
'''

DRIVER = '''"""$name: the capability layer. Every capability's state is in the device's answer under its key (protocol.key);
which capabilities there are comes from models.json."""

import os
import threading
from typing import Callable, Protocol

from drivers._core.address import Address
from drivers._core.catalog import Catalog, default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import CapabilityInstance, Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.$id import diagnostics, protocol


class Link(Protocol):
    """What the driver needs of a connection: connection.py's, or the mock's MockConnection."""
    available: bool

    def connect(self) -> None: ...

    def request(self, message: dict) -> dict: ...


class ${Name}Driver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory: Callable[[str], Link] | None = None, catalog: Catalog | None = None):
        """connection_factory(address) -> a connection with request(message) (the mock's in tests)."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._links: dict[str, Link] = {}
        self._raw: dict[str, dict] = {}
        self._lock = threading.Lock()

    def model_for(self, device: dict) -> dict:
        """The models.json entry of a stored device: its model's name is the record's "product" (as a controller
        stores it, from pairing or the simulator) or "model" (as the Dev Tool passes it); else the first model."""
        name = (device.get("product") or device.get("model")) if isinstance(device, dict) else None
        return next((model for model in self.models["models"] if model["name"] == name), self.models["models"][0])

    def _layout(self, model: dict, state: dict | None = None) -> list[tuple[int, str | None, list[CapabilityInstance]]]:
        """The channels: those of models.json, and every further one the device reports (in its state), each like the
        last channel of models.json: a strip or a row whose length the device tells, not the model."""
        layout = list(self.models["templates"][model["uses"]] if "uses" in model else model["channels"])
        listed = {item["channel"] for item in layout}
        reported = sorted({int(key.split("/")[0]) for key in state or {} if key.split("/")[0].isdigit()} - listed)
        layout += [dict(layout[-1], channel=number, label=None) for number in reported]
        return [(item["channel"], item.get("label"), [capability_from(spec, "models.json") for spec in item["capabilities"]])
                for item in layout]

    def _link(self, address: str) -> Link:
        if self._factory:
            return self._factory(address)
        from drivers.$id.connection import ${Name}Connection
        return ${Name}Connection(address)

    def setup(self, device: dict) -> Link:
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                link = self._links[device["id"]] = self._link(device["address"])
            return link

    def _ask(self, device: dict, message: dict) -> dict:
        answer = self.setup(device).request(message)
        if protocol.refused(answer):
            raise DriverError("protocol_error", "the device refused %s" % message.get("method"))
        return answer

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device: dict) -> DeviceModel:
        model = self.model_for(device)
        try:
            state = protocol.state_of(self._ask(device, protocol.read_request()))
        except ValueError as error:
            state, problem = {}, DriverError("protocol_error", str(error))
        except DriverError as error:
            state, problem = {}, error
        else:
            problem = None
        self._raw[device["id"]] = state
        result = self._build(device, model, state)
        if problem is not None:
            result.online, result.problem = False, problem.code
        return result

    def _build(self, device: dict, model: dict, state: dict) -> DeviceModel:
        names = device.get("channel_names") or {}
        channels = []
        for index, label, items in self._layout(model, state):
            for item in items:
                item.state = dict(state.get(protocol.key(index, item.type, item.instance)) or {})
            channels.append(Channel(index, items, name=names.get(str(index)), label=label))
        return DeviceModel(device["id"], self.id, channels, model=model["name"], online=True)

    # ---- commands -------------------------------------------------------------------------------------------

    def execute(self, device: dict, address: Address, command: dict) -> dict:
        target = None
        for index, _, items in self._layout(self.model_for(device), self._raw.get(device["id"])):
            for item in items:
                if index == address.channel and item.type == address.capability and item.instance == address.instance:
                    target = item
        if target is None:
            raise DriverError("unsupported", "%s has no %s" % (device["id"], address.capability))
        if "set" in command:
            values = self.catalog.check_set(target, command["set"])
            self._ask(device, protocol.set_request(address.channel, target.type, target.instance, values))
            return dict(values)
        if "action" in command:
            args = self.catalog.check_action(target, command["action"], command.get("args") or {})
            self._ask(device, protocol.action_request(address.channel, target.type, target.instance, command["action"], args))
            return {}
        raise DriverError("unsupported", "a command sets values or runs an action")

    # ---- adding ---------------------------------------------------------------------------------------------

    def pair_step(self, step: str, data: dict) -> PairStep:
        """confirm_device: the device answers at the address the user gave."""
        address = data.get("address") if isinstance(data, dict) else None
        if step != "confirm_device":
            return PairStep("error", code="unsupported")
        if not isinstance(address, str) or not address.strip():
            return PairStep("error", code="invalid_value")
        try:
            self._link(address.strip()).connect()
        except DriverError as error:
            return PairStep("error", code=error.code)
        return PairStep("done", data={"driver": self.id, "address": address.strip(), "model": self.model_for(data)["name"]})

    def diagnostics(self, device: dict) -> dict:
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), self._raw.get(device["id"]))
'''

MOCK = '''"""A simulated $name: answers the messages of protocol.py from a state in memory (fixtures/state.json), so the
driver runs unchanged without the device: in the tests, in the contributor tool and on simulated controllers."""

import copy
import json
from pathlib import Path

from drivers._core.mock import MockDevice, sample_state
from drivers._core.schema import capability_from
from drivers.$id import protocol

FOLDER = Path(__file__).parent
FIXTURE = json.loads((FOLDER / "fixtures" / "state.json").read_text(encoding="utf-8"))


def starting_state(model_name: str | None = None) -> dict[str, dict]:
    """fixtures/state.json, and a plausible state for a capability of the model (models.json; the first one by
    default) that the fixture does not have (yet)."""
    state = copy.deepcopy(FIXTURE)
    models = json.loads((FOLDER / "models.json").read_text(encoding="utf-8"))
    model = next((item for item in models["models"] if item["name"] == model_name), models["models"][0])
    for channel in models["templates"][model["uses"]] if "uses" in model else model["channels"]:
        for raw in channel["capabilities"]:
            item = capability_from(raw, "models.json")
            state.setdefault(protocol.key(channel["channel"], item.type, item.instance), sample_state(item))
    return state

# What the device does on an action: (capability, action) -> the properties it changes.
ACTIONS = {
    ("cover", "open"): {"position": 100, "state": "open"},
    ("cover", "close"): {"position": 0, "state": "closed"},
    ("cover", "stop"): {"state": "stopped"},
    ("appliance", "start"): {"state": "running"},
    ("appliance", "pause"): {"state": "paused"},
}


class Mock${Name}(MockDevice):
    def __init__(self, state: dict | None = None, model: str | None = None):
        """state: carry on from an earlier state (what models.json still has; anything new starts plausible);
        model: the models.json model it is (its name; the first one by default)."""
        super().__init__()
        self.model = model
        self.state = starting_state(model)
        for key, part in (state or {}).items():
            if key in self.state:
                self.state[key] = copy.deepcopy(part)

    @classmethod
    def for_record(cls, record: dict) -> "Mock${Name}":
        """The simulated device a stored record stands for: its model's name is the record's "product" (a
        controller's simulated device) or "model" (the Dev Tool's)."""
        return cls(model=record.get("product") or record.get("model"))

    def respond(self, request: dict) -> dict:
        method = request.get("method") if isinstance(request, dict) else None
        if method == "get_state":
            return {"state": copy.deepcopy(self.state)}
        part = self.state.get(request.get("target")) if method in ("set", "action") else None
        if part is None:
            return {"error": "unknown request"}
        if method == "set":
            part.update(request.get("values") or {})
            if "on" in (request.get("values") or {}):
                self._power(request["target"], part["on"])
        else:
            part.update(ACTIONS.get((request["target"].split("/")[1], request.get("action")), {}))
        return {"ok": True}

    def _power(self, target: str, on: bool) -> None:
        """A switched-off channel draws no power; switched on, it draws what it did at the start (its meter shows it)."""
        channel = target.split("/")[0]
        for key, part in self.state.items():
            if key.startswith(channel + "/power_meter/"):
                start = starting_state(self.model).get(key) or {}
                part.update(power=start.get("power") if on else 0.0, current=start.get("current") if on else 0.0)
'''

DIAGNOSTICS = '''"""What helps to debug one $name, without any secret (keys, tokens, passwords are never added)."""


def collect(driver_id: str, device: dict, link: object, raw_state: dict | None) -> dict:
    return {
        "driver": driver_id,
        "address": device.get("address"),
        "available": bool(link and getattr(link, "available", False)),
        "capabilities": sorted(raw_state or {}),
    }
'''

MAIN = '''"""Try the $name driver from the command line:
    python -m drivers.$id mock              the simulated device's state, read by the driver (no device needed)
    python -m drivers.$id state <address>   the real device's state (once connection.py is written)
"""

import json
import sys

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection
from drivers.$id.driver import ${Name}Driver
from drivers.$id.mock import Mock${Name}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["mock"] and len(args) == 1:
        mock = Mock${Name}()
        driver = ${Name}Driver(connection_factory=lambda address: MockConnection(mock))
        device = {"id": "d-mock", "address": "mock"}
    elif args[:1] == ["state"] and len(args) == 2:
        driver = ${Name}Driver()
        device = {"id": "d-cli", "address": args[1]}
    else:
        print(__doc__)
        return 2
    try:
        model = driver.read_state(device)
    except DriverError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    print(json.dumps(model.to_dict(), indent=2, ensure_ascii=False))
    return 0 if model.online else 1


if __name__ == "__main__":
    sys.exit(main())
'''

NOTES = '''# $name – comparison notes

A skeleton made with the Perecix Home contributor tool. The driver runs on its own mock already; the real protocol
(`protocol.py`, `connection.py`) is still missing.

## Sources

1. **The maker:** the maker's description of the protocol (where it is, which version).
2. **How others solve it:** how other projects connect the same device (Home Assistant, openHAB, Zigbee2MQTT,
   Z-Wave JS, ESPHome). For ideas and protocol knowledge only; no code is taken over and nothing depends on them.
3. **Issues:** what others ran into with this device.

## Quirks

- (Firmware differences, slow answers, a state not reported. What belongs to a model goes into the `quirks` list of
  `models.json`.)

## Open questions

- **The real link:** `connection.py` does not talk to the device yet ($transport).
- **Discovery:** the `discovery` list of `manifest.json` is empty; if the device announces itself (mDNS, BLE, UDP), it goes here.
'''
