"""A simulated Android TV: it pairs with a code, takes remote keys and app links, reports power, volume and the
app in front like the real remote link, and answers Cast (standby, wake, volume). The TLS links themselves are
not simulated: the mock answers the same calls TvConnection and Pairing make."""

import threading

from drivers._core.mock import MockConnection, MockDevice
from drivers.androidtv import protocol
from drivers.androidtv.connection import TvError

APP_PACKAGES = {"youtube": "com.google.android.youtube.tv", "netflix": "com.netflix.ninja",
                "plex": "com.plexapp.android", "spotify": "com.spotify.tv.android"}
LINK_APPS = {link: APP_PACKAGES[name] for name, link in protocol.APPS.items()}


class MockTv(MockDevice):
    def __init__(self, on=False, volume=20, app_package="com.google.android.tvlauncher", code="8A3267",
                 trusts=True, cast=True):
        super().__init__()
        self.on, self.volume, self.muted, self.app_package = on, volume, False, app_package
        self.code = code        # what the screen shows while pairing
        self.trusts = trusts    # False: the TV forgot the certificate (not_paired)
        self.cast = cast        # False: Cast does not answer
        self.deep = False   # in deep standby: the remote link is down, only Cast answers (it wakes it)
        self.woken = 0      # how many times Cast woke it
        self.keys = []
        self.held = []      # keys pressed down and not released yet (a long press)
        self.typed = []     # text sent into the TV's text field
        # What its remote_configure tells of it (ATV-17).
        self.device_info = {"manufacturer": "Sony", "model": "BRAVIA 4K UR2", "sw_version": "5.2.473254133"}

    @classmethod
    def for_record(cls, record):
        """A simulated TV is on, with the sound low."""
        return cls(on=True, volume=20)

    def state(self):
        return {"on": self.on, "volume": self.volume, "muted": self.muted, "app_package": self.app_package,
                "device_info": dict(self.device_info)}

    def simulations(self):
        return [{"id": "power_button", "label": {"hu": "A TV bekapcsológombja", "en": "The TV's power button"}},
                {"id": "home", "label": {"hu": "Saját távirányító: Kezdőképernyő", "en": "Its own remote: Home"}},
                {"id": "deep_standby", "label": {"hu": "Mély készenlét (a távirányító-kapcsolat megszakad, csak Casttal ébreszthető)",
                                                 "en": "Deep standby (the remote link drops, only Cast wakes it)"}},
                {"id": "forget_controller", "label": {"hu": "A TV elfelejti a vezérlőt (pl. visszaállították: újrapárosítás kell)",
                                                      "en": "The TV forgets the controller (e.g. reset: it is to be paired again)"}}]

    def simulate(self, action):
        if action == "power_button":
            self.on = not self.on
        elif action == "home":
            self.app_package = "com.google.android.tvlauncher"
        elif action == "deep_standby":
            self.on, self.deep = False, True
        elif action == "forget_controller":
            self.trusts = False
        else:
            return super().simulate(action)
        self.report(self.state())

    def pairing_hints(self):
        return {"code": self.code} if not self.trusts else {}

    def respond(self, request):
        kind = request[0]
        if kind == "key":
            if not self.trusts:
                raise TvError("not_paired")
            code, direction = request[1], (request[2] if len(request) > 2 else protocol.DIRECTION_SHORT)
            if direction == protocol.DIRECTIONS["start_long"]:
                self.held.append(code)
                return True
            if direction == protocol.DIRECTIONS["end_long"]:
                if code in self.held:
                    self.held.remove(code)
                self.keys.append(("long", code))
                return True
            self.keys.append(code)
            if code == protocol.KEYCODES["power"]:
                self.on = not self.on
            elif code == protocol.KEYCODES["mute"]:
                self.muted = not self.muted
            elif code in (protocol.KEYCODES["vol_up"], protocol.KEYCODES["vol_down"]) and self.on:
                self.volume = max(0, min(100, self.volume + (1 if code == protocol.KEYCODES["vol_up"] else -1)))
            elif code == protocol.KEYCODES["home"]:
                self.app_package = "com.google.android.tvlauncher"
        elif kind == "link":
            link = request[1]
            if link.startswith("market://launch?id="):
                self.app_package = link.split("=", 1)[1]
            else:
                self.app_package = LINK_APPS.get(link, self.app_package)
            self.on = True
        elif kind == "text":
            if not self.trusts:
                raise TvError("not_paired")
            self.typed.append(request[1])
        elif kind == "standby":
            return None if not self.cast else not self.on
        elif kind == "wake":
            if not self.cast:
                return False
            self.on, self.deep = True, False
            self.woken += 1
        elif kind == "volume":
            if not self.cast:
                return False
            self.volume = request[1]
        self.report(self.state())
        return True


class MockTvConnection(MockConnection):
    """Drop-in for TvConnection."""

    def __init__(self, record, tv=None, **behaviour):
        super().__init__(tv or MockTv(), **behaviour)
        self.record = record
        self.connected = threading.Event()
        self._error = None

    @property
    def error(self):
        """"not_paired" while the TV no longer trusts the controller (it forgot it), else the last link error."""
        return "not_paired" if not self.device.trusts else self._error

    def connect(self):
        super().connect()
        if not self.device.trusts:
            return
        self.connected.set()
        self.notify(self.device.state())

    @property
    def available(self):
        return super().available and self.connected.is_set() and not self.device.deep and self.device.trusts

    def _ready(self):
        if not self.available:
            raise TvError(self.error or "unreachable")

    def key(self, code, direction=protocol.DIRECTION_SHORT):
        self._ready()
        self.request(("key", code, direction))

    def open_link(self, link):
        self._ready()
        self.request(("link", link))

    def launch(self, app):
        self.open_link(protocol.app_link(app))

    def text(self, value):
        self._ready()
        if not isinstance(value, str) or not value:
            raise TvError("invalid_value")
        self.request(("text", value))

    def channel(self, number):
        self._ready()
        for digit in str(number):
            self.request(("key", 7 + int(digit), protocol.DIRECTION_SHORT))

    def standby(self):
        return self.request(("standby",))

    def wake(self):
        return self.request(("wake",))

    def set_volume(self, level):
        return self.request(("volume", level))


class MockPairing:
    """Drop-in for Pairing: the code shown by the MockTv must be typed back."""

    def __init__(self, tv):
        self.tv = tv
        self.started = self.closed = False
        self.sock = None  # open while the pairing runs, like the real one

    def start(self):
        if not self.tv.cast and not self.tv.trusts:
            raise TvError("unreachable")
        self.started = True
        self.sock = object()

    def finish(self, code):
        if not self.started:
            raise TvError("pairing_failed")
        if code != self.tv.code:
            self.sock = None  # the TV refused the code and closed the connection
            raise TvError("bad_code")
        self.tv.trusts = True

    def close(self):
        self.closed = True
