"""The common base of every driver's mock: a Connection whose far end is a simulated device in memory.

A driver's mock.py has the same shape for every driver (docs/driver-standard.md), so the contributor tool's editor
and Check, the controllers' simulated devices and the general driver test all run it the same way:

- exactly one MockDevice subclass: the device in memory, speaking the driver's own protocol.py and answering with
  the fixtures. MockDevice() (no arguments) is a plausible device; `for_record(record)` the one a stored simulated
  device stands for (its model's fields), and `record_fields()` what pairing would have stored with it (e.g. an
  application key);
- at most one mock link, a Connection subclass made as `MockXConnection(target, device)`: `target` is what the
  driver's connection_factory gets (a record, an address, an ip), and it has the methods the driver calls on its
  real connection. A driver that only sends requests (`request(data)`) needs none: MockConnection serves it.

A mock link never starts a thread and never calls notify() from connect() (the driver holds its lock there): in
the browser (Pyodide) there are neither threads nor sockets. A network server around the same MockDevice (for the
tests of the real connection.py) may live in mock.py too; it imports its network modules when it is made.

The mock can be made slow, offline or flaky to try reconnects and error messages without a device.
"""

import inspect
import threading
import time
from abc import ABC, abstractmethod

from drivers._core.catalog import default_catalog
from drivers._core.driver import Connection
from drivers._core.errors import DriverError

# Typical readings by unit, so a simulated device starts plausible (the same idea as the UI's previews).
TYPICAL = {"W": 45.2, "kWh": 1.37, "V": 230.4, "A": 0.196, "°C": 21.5, "%": 46, "hPa": 1013, "lx": 320, "ppm": 640,
           "km/h": 12, "°": 225, "mm/h": 0, "mm": 0, "dBm": -61, "min": 42, "W/m²": 120, "µg/m³": 8}


def sample_state(item):
    """A plausible state of one capability instance (CapabilityInstance), every property within the catalogue's
    rules: for a mock's starting state when no recorded answer gives one."""
    catalog = default_catalog()
    state = {}
    for name in catalog.spec(item.type)["properties"]:
        spec = catalog.property(item, name)
        kind = spec["type"]
        if kind == "bool":
            state[name] = name in ("on", "available")  # a button can be pressed
        elif kind == "color":
            state[name] = "#ff8c28"
        elif kind == "enum":
            values = spec.get("values") or []
            state[name] = None if spec.get("nullable") or not values else values[0]
        elif kind == "text":
            state[name] = None
        elif kind == "number":
            low, high, step = spec.get("min"), spec.get("max"), spec.get("step")
            if high is None and spec.get("unit") in TYPICAL:
                value = TYPICAL[spec["unit"]]
            else:
                low = 0 if low is None else low
                high = low + 100 if high is None else high
                value = low + (high - low) * 0.6
                value = low + round((value - low) / step) * step if step else round(value, 1)
                if isinstance(step, int) and isinstance(low, int):
                    value = int(value)
            state[name] = value
    if item.type == "light":
        modes = item.options.get("color_modes") or ["onoff"]
        state["color_mode"] = modes[0]
    return state


class MockDevice(ABC):
    """The simulated device: answers requests in the driver's protocol and may report changes by itself."""

    def __init__(self):
        self.connection = None

    @classmethod
    def for_record(cls, record):
        """The simulated device a stored record stands for (its model's own fields, e.g. a product or a class)."""
        return cls()

    def record_fields(self):
        """What pairing would have stored with this device (merged under the record's own fields)."""
        return {}

    def simulations(self):
        """What a person could do at the device itself (a button pressed on it, a wall switch flipped, a knob
        turned): [{"id", "label": {"hu", "en"}}]. A simulated device's full view offers them ("Simulation"), and
        `simulate(id)` does one: the device changes and tells it (report) as the real one would."""
        return []

    def simulate(self, action):
        """Does one of simulations(); DriverError("unsupported") for an unknown one."""
        raise DriverError("unsupported", "no such simulated event: %r" % (action,))

    def pairing_hints(self):
        """What the person adding a simulated device would read off the real one or its app (a local key, the
        code on a TV's screen, the password they set): shown with it in the add-device dialog. {} when none."""
        return {}

    @abstractmethod
    def respond(self, request):
        """The device's answer (bytes or a protocol object) to one request, or None when it does not answer."""

    def report(self, state):
        """The device tells something by itself (a button pressed on it, a sensor reading)."""
        if self.connection is not None:
            self.connection.notify(state)


class MockConnection(Connection):
    """
    latency: seconds before each answer; offline: refuses to connect / answer;
    fail_every: every n-th request times out (0 = never). `requests` keeps what was sent, for tests.
    """

    def __init__(self, device, latency=0.0, offline=False, fail_every=0):
        super().__init__()
        self.device = device
        device.connection = self
        self.latency = latency
        self.offline = offline
        self.fail_every = fail_every
        self.requests = []
        self._connected = False
        self._count = 0
        self._request_lock = threading.Lock()

    def connect(self):
        if self.offline:
            raise DriverError("unreachable", "mock device is offline")
        self._connected = True

    def close(self):
        self._connected = False

    @property
    def available(self):
        return self._connected and not self.offline

    def request(self, data):
        """Sends one request to the simulated device and returns its answer (as the real link would)."""
        if not self._connected:
            self.connect()  # outside the lock: a mock link's connect() may itself ask the device something
        with self._request_lock:
            self._count += 1
            self.requests.append(data)
            failing = self.fail_every and self._count % self.fail_every == 0
        if self.latency:
            time.sleep(self.latency)
        if self.offline:
            self._connected = False
            raise DriverError("unreachable", "mock device went offline")
        if failing:
            raise DriverError("timeout", "mock request %d dropped" % self._count)
        return self.device.respond(data)


def parts(module):
    """A mock.py's (MockDevice class, mock link class or None); DriverError when it does not keep the shape."""
    def defined(base):
        return [value for _, value in inspect.getmembers(module, inspect.isclass)
                if issubclass(value, base) and value is not base and value.__module__ == module.__name__]
    devices = defined(MockDevice)
    if len(devices) != 1:
        raise DriverError("unsupported", "%s needs exactly one MockDevice" % module.__name__)
    links = [value for value in defined(Connection) if value is not MockConnection]
    if len(links) > 1:
        raise DriverError("unsupported", "%s has more than one mock link (%s)" % (
            module.__name__, ", ".join(sorted(value.__name__ for value in links))))
    return devices[0], links[0] if links else None


def link_for(link_class, target, device):
    """The connection a driver gets for its simulated device: its own mock link, or the plain MockConnection."""
    return link_class(target, device) if link_class is not None else MockConnection(device)
