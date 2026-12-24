"""A simulated mamaRoo: it understands the same commands (protocol.py) and reports like the real one (the speed
reads 0 while it stands, the track 0 while it is silent, a value it does not know is ignored without an error).
MockMamarooConnection has MamarooConnection's interface, so the driver runs unchanged on it."""

from drivers._core.mock import MockConnection, MockDevice
from drivers.mamaroo import protocol


class MockSwing(MockDevice):
    def __init__(self, power=False, motion=False, sound=False, pattern=3, speed=1, track=1, volume=1):
        super().__init__()
        self.power, self.motion, self.sound = power, motion, sound
        self.pattern, self.speed, self.track, self.volume = pattern, speed, track, volume
        self.timer = 0
        self.writes = []

    # ---- the swing's own panel (simulated devices' "Simulation") -----------------------------------------

    def simulations(self):
        label = lambda hu, en: {"hu": "Panel: " + hu, "en": "Panel: " + en}
        return [{"id": "power", "label": label("bekapcsológomb", "power button")},
                {"id": "motion", "label": label("mozgás indítása / megállítása", "start / stop the motion")},
                {"id": "speed_up", "label": label("gyorsabban", "faster")},
                {"id": "pattern_next", "label": label("következő mozgás", "next motion")},
                {"id": "sound", "label": label("hang be / ki", "sound on / off")}]

    def simulate(self, action):
        """A button on the swing itself: the same as its command (the swing reports it within a second)."""
        commands = {"power": (protocol.POWER, 0 if self.power else 1),
                    "motion": (protocol.MOTION, 0 if self.motion and self.power else 1),
                    "speed_up": (protocol.SPEED, min(5, self.speed + 1)),
                    "pattern_next": (protocol.PATTERN, self.pattern % len(protocol.PATTERNS) + 1),
                    "sound": (protocol.SOUND, 0 if self.sound and self.power else 1)}
        if action not in commands:
            return super().simulate(action)
        if action in ("speed_up", "pattern_next", "sound") and not self.power:
            return None  # an unpowered swing's panel does nothing but power
        self.respond(protocol.command(*commands[action]))

    def report_bytes(self):
        auto_off = self.timer * 60 if self.timer else protocol.AUTO_OFF_SECONDS
        return protocol.report(self.pattern, self.speed, self.track, self.volume, self.power, self.motion and self.power,
                               self.sound and self.power, auto_off)

    def respond(self, request):
        data = bytes(request)
        if data == b"report":
            return self.report_bytes()
        if len(data) != 3 or data[0] != protocol.WRITE:
            return None
        field, value = data[1], data[2]
        self.writes.append((field, value))
        if field == protocol.POWER and value in (0, 1):
            self.power = value == 1
            if not self.power:
                self.motion = self.sound = False
                self.timer = 0
        elif field == protocol.MOTION and value in (0, 1):
            self.motion = value == 1
            self.power = self.power or self.motion
            self.timer = 0  # every start (and stop) begins with the factory 4 hours
        elif field == protocol.SOUND and value in (0, 1):
            self.sound = value == 1
        elif field == protocol.PATTERN and 1 <= value <= len(protocol.PATTERNS):
            self.pattern = value
        elif field == protocol.TRACK and 1 <= value <= len(protocol.TRACKS):
            self.track = value
        elif field == protocol.SPEED and 1 <= value <= 5:
            self.speed = value
        elif field == protocol.VOLUME and 1 <= value <= 5:
            self.volume = value
        elif field == protocol.TIMER and 1 <= value <= protocol.MAX_TIMER_MINUTES:
            self.timer = 0 if value == protocol.MAX_TIMER_MINUTES or not self.motion else value  # for this run
        else:
            return None  # ignored, as the real swing does
        self.report(protocol.parse_report(self.report_bytes()))
        return None


class MockMamarooConnection(MockConnection):
    """Drop-in for MamarooConnection: the same `status()` / `send(commands)`, answered by a MockSwing."""

    def __init__(self, address, device=None, **behaviour):
        super().__init__(device or MockSwing(), **behaviour)
        self.address = address

    def status(self, timeout=30):
        return protocol.parse_report(self.request(b"report"))

    def send(self, commands, timeout=30):
        for field, value in commands:
            self.request(protocol.command(field, value))
        return self.status()
