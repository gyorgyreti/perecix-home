"""The two classes a driver writes: a Driver (capability layer) and a Connection (connection layer).

Everything else in a driver folder is data (manifest.json, models.json, strings, fixtures) or the pure protocol
code (protocol.py). The DriverHost calls drivers by address; values are checked by the Catalog before they
arrive here, so a driver never re-checks types or ranges.
"""

import os
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from drivers._core.errors import DriverError
from drivers._core.schema import load_driver_folder


@dataclass
class PairStep:
    """The answer to one pairing step: go on with `step`, `done` (with the new device's record) or `error`."""
    kind: str                       # "next" | "done" | "error"
    step: str | None = None         # the next step from the manifest's pairing list
    data: dict = field(default_factory=dict)
    code: str | None = None         # an error code when kind == "error"

    def __post_init__(self):
        if self.kind not in ("next", "done", "error") or (self.kind == "error") != (self.code is not None):
            raise ValueError("Invalid pairing step result")


class Connection(ABC):
    """One live link to one device: connects, reports changes, closes. Its protocol is the driver's own."""

    def __init__(self):
        self._listeners = []
        self._lock = threading.Lock()

    @abstractmethod
    def connect(self):
        """Opens the link (may block up to the driver's timeout); raises DriverError on failure."""

    @abstractmethod
    def close(self):
        """Closes the link; safe to call twice."""

    @property
    @abstractmethod
    def available(self):
        """True while the device answers."""

    def on_change(self, callback):
        """`callback(state)` is called with the device's new state (driver-defined dict) whenever it changes."""
        with self._lock:
            self._listeners.append(callback)

    def notify(self, state):
        with self._lock:
            listeners = list(self._listeners)
        for callback in listeners:
            callback(state)


class Driver(ABC):
    """The capability layer of one driver. Subclasses set FOLDER (their own folder) and implement the methods."""

    FOLDER = None

    def __init__(self):
        if not self.FOLDER or not os.path.isdir(self.FOLDER):
            raise ValueError("A driver needs its folder")
        self.manifest, self.models = load_driver_folder(self.FOLDER)
        self.id = self.manifest["id"]

    @abstractmethod
    def setup(self, device):
        """The Connection for a stored device record."""

    @abstractmethod
    def read_state(self, device):
        """The device model (DeviceModel) with its channels, capabilities and current state."""

    @abstractmethod
    def execute(self, device, address, command):
        """Runs one checked command ({"set": {...}} or {"action": name, "args": {...}}); returns the new state."""

    def live_write(self, device, address, value):
        """Sends one live value at once without waiting for an answer (only for `live` properties)."""
        raise DriverError("unsupported", "%s has no live control" % self.id)

    def prepare(self, device):  # noqa: B027 (optional hook: nothing to do by default)
        """The user is about to control the device (e.g. the pointer is over its colours): open its link now if
        opening takes long (a Bluetooth connection), so the first value does not wait. Nothing is set."""

    def discover(self, match):
        """A discovery hit that fits the manifest -> a candidate dict for the add-device list, or None."""
        return None

    def pair_step(self, step, data):
        """One step of the manifest's pairing list with the user's input -> PairStep."""
        raise DriverError("unsupported", "%s has no pairing" % self.id)

    def forget(self, device_id):
        """Drops what the driver holds for a device (its link): it was removed, or paired again."""
        links = getattr(self, "_links", None)
        link = links.pop(device_id, None) if isinstance(links, dict) else None
        if link is not None:
            link.close()

    def forget_account(self, username, device_ids):
        """The controller logged out of a maker account (`username`, lower case; its last device removed, or the
        owner logged out): drop its login and what the account told of `device_ids` (e.g. their cloud ids)."""
        return None

    def snapshot(self, device):
        """A camera's picture now -> (bytes, content type), asked by the controller when one is to be shown (the
        `camera` capability's "snapshot"); never part of the device model."""
        raise DriverError("unsupported", "%s gives no picture" % self.id)

    def event_pictures(self, device):
        """The pictures kept at a camera's events: [{"id", "at", "event"}], newest first."""
        return []

    def event_picture(self, device, picture_id):
        """One kept event picture -> (bytes, content type)."""
        raise DriverError("unsupported", "%s keeps no pictures" % self.id)

    def diagnostics(self, device):
        """What helps to debug this device, without any secret (keys, tokens, certificates)."""
        return {"driver": self.id}

    @staticmethod
    def quirk(model, quirk_id, firmware=None):
        """Whether a known fault of the model (models.json "quirks") holds for this firmware."""
        from drivers._core.quirks import active
        return any(item["id"] == quirk_id for item in active(model, firmware))
