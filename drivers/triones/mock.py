"""A simulated Triones strip: it understands the same bytes (protocol.py) and answers state requests like the
real one. MockTrionesConnection has TrionesConnection's interface, so the driver runs unchanged on it."""

from drivers._core.mock import MockConnection, MockDevice
from drivers.triones import protocol


class MockStrip(MockDevice):
    def __init__(self, on=False, rgb=(255, 255, 255), mode=0x41, speed=10, answers_status=True, model=0x15):
        super().__init__()
        self.on, self.rgb, self.mode, self.speed, self.white = on, tuple(rgb), mode, speed, 0
        self.answers_status = answers_status  # some variants never report their state
        self.dream, self.model, self.version = 0x20, model, 0x0A

    def simulations(self):
        return [{"id": "remote_power", "label": {"hu": "Saját távirányító: be / ki", "en": "Its own remote: on / off"}}]

    def simulate(self, action):
        if action != "remote_power":
            return super().simulate(action)
        self.on = not self.on

    def respond(self, request):
        data = bytes(request)
        if data == protocol.STATUS_COMMAND:
            if not self.answers_status:
                return None
            return protocol.status_reply(self.on, self.mode, self.speed, self.rgb, self.white, self.model, self.version,
                                         self.dream)
        if data in (protocol.power_command(True), protocol.power_command(False)):
            self.on = data == protocol.power_command(True)
        elif len(data) == 7 and data[0] == 0x56 and data[-1] == 0xAA:
            if data[5] == 0xF0:
                self.rgb, self.mode = tuple(data[1:4]), 0x41  # a steady colour ends any animation
            else:
                self.white = data[4]
        elif len(data) == 4 and data[0] == 0xBB and data[-1] == 0x44:
            self.mode, self.speed = data[1], data[2]
        elif len(data) == 7 and data[0] == 0x9E and data[-1] == 0xE9:
            self.mode, self.dream, self.speed = 0, data[2], data[3]  # a Dream effect: mode 0, its number apart
        else:
            return None
        self.report({"on": self.on, "rgb": self.rgb, "mode": self.mode, "speed": self.speed, "white": self.white})
        return None


class MockTrionesConnection(MockConnection):
    """Drop-in for TrionesConnection: the same `status()` / `send()`, but bytes go to a MockStrip."""

    def __init__(self, address, device=None, **behaviour):
        super().__init__(device or MockStrip(), **behaviour)
        self.address = address

    def status(self, timeout=30):
        reply = self.request(protocol.STATUS_COMMAND)
        return protocol.parse_status(reply) if reply else None

    def send(self, on=None, rgb=None, effect=None, speed=50, timeout=30, priority=True, white=None, dream=None):
        # The same order as connection.apply: white, colour, animation, Dream effect, then power.
        if white is not None:
            self.request(protocol.white_command(white))
        if dream is not None:
            self.request(protocol.dream_command(*dream))
        if rgb is not None:
            self.request(protocol.color_command(*rgb))
        if effect is not None:
            self.request(protocol.mode_command(protocol.EFFECTS[effect], protocol.effect_speed(speed)))
        if on is not None:
            self.request(protocol.power_command(on))
