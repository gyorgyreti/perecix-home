"""A simulated iTag key finder: its button, its beeper, its link-loss setting, its battery, walking out of range and
back. MockItagConnection has ItagConnection's interface, so the driver runs unchanged on it."""

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice
from drivers.itag import protocol


class MockTag(MockDevice):
    def __init__(self, battery=87, rssi=-62, in_range=True, link_loss_service=True):
        super().__init__()
        self.link_loss_service = link_loss_service  # some tags (the Blow KL01) have no Link Loss service
        self.battery, self.rssi, self.in_range = battery, rssi, in_range
        self.alert = "off"      # Immediate Alert now (beeping unless "off")
        self.link_loss = "off"
        self.writes = []

    # ---- the tag itself (simulated devices' "Szimuláció") ---------------------------------------------------

    def simulations(self):
        return [{"id": "press", "label": {"hu": "A gomb megnyomása", "en": "Press its button"}},
                {"id": "double_press", "label": {"hu": "A gomb dupla megnyomása", "en": "Press its button twice"}},
                {"id": "walk_away", "label": {"hu": "Kiviszik a hatótávból", "en": "Carried out of range"}},
                {"id": "come_back", "label": {"hu": "Visszahozzák", "en": "Brought back"}},
                {"id": "battery_low", "label": {"hu": "Az elem lemerülőben (12%)", "en": "Battery running low (12%)"}}]

    def simulate(self, action):
        if action in ("press", "double_press"):
            if not self.in_range:
                return None  # nobody hears it out of range
            for _ in range(2 if action == "double_press" else 1):
                self.report({"press": "01"})
            return None
        if action == "walk_away":
            self.in_range, self.alert = False, "off"
        elif action == "come_back":
            self.in_range = True
        elif action == "battery_low":
            self.battery = 12
        else:
            return super().simulate(action)
        self.report({"changed": action})
        return None

    def respond(self, request):
        kind, *args = request
        if kind == "status":
            return {"connected": self.in_range, "battery": self.battery if self.in_range else None,
                    "rssi": self.rssi, "link_loss": self.link_loss if self.link_loss_service else None}
        if not self.in_range:
            raise DriverError("unreachable", "the tag is not in range")
        level = args[0] if args and args[0] in protocol.LEVELS else None
        if level is None:
            raise DriverError("invalid_value", "an alert level is off, mild or high")
        self.writes.append((kind, level))
        if kind == "link_loss" and not self.link_loss_service:
            raise DriverError("unsupported", "this tag has no Link Loss service")
        if kind == "beep":
            self.alert = level
        elif kind == "link_loss":
            self.link_loss = level
        return None


class MockItagConnection(MockConnection):
    """Drop-in for ItagConnection: the same `status()` / `beep(level)` / `set_link_loss(level)`, answered by a
    MockTag."""

    def __init__(self, address, device=None, **behaviour):
        super().__init__(device or MockTag(), **behaviour)
        self.address = address

    @property
    def has_link_loss(self):
        return self.device.link_loss_service

    def status(self, timeout=30):
        return self.request(("status",))

    def beep(self, level, timeout=30):
        self.request(("beep", level))

    def set_link_loss(self, level, timeout=30):
        self.request(("link_loss", level))
