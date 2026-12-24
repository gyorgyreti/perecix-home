"""A simulated Gree air conditioner.

MockGreeDevice is the unit in memory: its columns (power, mode, target, fan, the room temperature that moves slowly
toward the target while it runs), answering the decrypted status and cmd messages as the unit does. MockGreeConnection
has GreeConnection's `ask`, so the driver runs on it unchanged (the editor, the Check, the simulated devices), without
any encryption. MockGreeServer is a local UDP server around the same unit that speaks the real envelopes (scan, bind,
the unit's key, ECB or GCM), for the tests of the real link (connection.py) and of pairing.
"""

import json
import threading
import time

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice
from drivers.gree import protocol

MAC = "c8f7426a1b2c"
KEY = "Q7xLm2Pa9Rt4Vw6Z"  # the unit's own key, as bind gives it


class MockGreeDevice(MockDevice):
    def __init__(self, on=False, mode=1, target=24, fan=0, room=27.0, gcm=False, mac=MAC, key=KEY, name="Living room AC",
                 model="Pular", firmware="V1.2.1"):
        super().__init__()
        self.columns = {"Pow": 1 if on else 0, "Mod": mode, "SetTem": target, "WdSpd": fan, "TemUn": 0, "Tur": 0,
                        "Quiet": 0, "SwUpDn": 0, "SwingLfRig": 0, "SvSt": 0, "StHt": 0, "SwhSlp": 0, "SlpMod": 0, "Lig": 1,
                        "Air": 0, "Blo": 0, "Health": 0}
        self.room, self.gcm, self.mac, self.key = float(room), gcm, mac, key
        self.name, self.model, self.firmware = name, model, firmware
        self.since = time.time()
        self.commands = []

    @classmethod
    def for_record(cls, record):
        """A stored unit: the key it was bound with (a simulated one found on the simulated network got its own)."""
        return cls(key=record.get("key") or KEY, gcm=bool(record.get("gcm")))

    def record_fields(self):
        return {"key": self.key, "gcm": self.gcm, "mac": self.mac}

    # ---- pairing, as connection.identify() / bind() answer (the driver's hooks on a simulated network) ------

    def identify(self):
        return {"mac": self.mac, "name": self.name, "model": self.model, "firmware": self.firmware, "gcm": self.gcm}

    def bind(self, mac, gcm):
        if mac != self.mac:
            raise DriverError("protocol_error", "the unit did not bind")
        return self.key

    # ---- what a person does at the unit (simulated devices' "Simulation") -------------------------------

    def simulations(self):
        return [{"id": "remote_power", "label": {"hu": "Távirányító: be / ki", "en": "Remote control: on / off"}},
                {"id": "remote_warmer", "label": {"hu": "Távirányító: +1 °C", "en": "Remote control: +1 °C"}}]

    def simulate(self, action):
        if action == "remote_power":
            self.columns["Pow"] = 0 if self.columns["Pow"] else 1
        elif action == "remote_warmer":
            self.columns["SetTem"] = min(30, self.columns["SetTem"] + 1)
        else:
            return super().simulate(action)
        self.report(dict(self.columns))

    def _drift(self):
        """While it runs in cooling or heating, the room moves half a degree a minute toward the target."""
        now = time.time()
        minutes, self.since = (now - self.since) / 60, now
        if self.columns["Pow"] == 1 and self.columns["Mod"] in (1, 4):
            target = self.columns["SetTem"]
            step = min(abs(target - self.room), 0.5 * minutes)
            self.room += step if target > self.room else -step

    def respond(self, request):
        """("ask", decrypted message) -> the decrypted answer."""
        _, message = request
        self._drift()
        if message.get("t") == "status":
            columns = dict(self.columns, TemSen=round(self.room) + 40)
            wanted = [name for name in message.get("cols") or [] if name in columns]
            return {"t": "dat", "mac": self.mac, "r": 200, "cols": wanted, "dat": [columns[name] for name in wanted]}
        if message.get("t") == "cmd":
            taken = {}
            for name, value in zip(message.get("opt") or [], message.get("p") or []):
                if name in self.columns and isinstance(value, int):
                    self.columns[name] = value
                    taken[name] = value
            self.commands.append(taken)
            self.report(dict(self.columns))
            return {"t": "res", "mac": self.mac, "r": 200, "opt": list(taken), "p": list(taken.values())}
        return {"t": "res", "r": 400}


class MockGreeConnection(MockConnection):
    """Drop-in for GreeConnection: the same `ask`, answered by a MockGreeDevice (no encryption)."""

    def __init__(self, record, device=None, **behaviour):
        super().__init__(device or MockGreeDevice(), **behaviour)
        self.ip, self.mac, self.key = record.get("ip"), record.get("mac") or record.get("address"), record.get("key")
        self.gcm = bool(record.get("gcm"))

    def ask(self, message):
        if self.key != self.device.key:
            raise DriverError("protocol_error", "the unit's answer cannot be read with its key")
        return self.request(("ask", message))


class MockGreeServer:
    """A MockGreeDevice on a local UDP port with the real envelopes; `address` is what pairing takes as the "ip"."""

    def __init__(self, device=None, **options):
        import socket
        self.device = device or MockGreeDevice(**options)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.closed = False
        self.binds = 0
        threading.Thread(target=self._serve, daemon=True).start()

    @property
    def address(self):
        return "127.0.0.1:%d" % self.port

    def _answer(self, request):
        unit, gcm = self.device, self.device.gcm
        if request.get("t") == "scan":
            return protocol.wrap("", protocol.generic_key(gcm), {
                "t": "dev", "cid": unit.mac, "mac": unit.mac, "name": unit.name, "model": unit.model,
                "ver": unit.firmware, "brand": "gree"}, gcm)
        if request.get("i") == 1:  # binding: the generic key
            message = protocol.unwrap(protocol.generic_key(gcm), request)
            if message.get("t") != "bind" or message.get("mac") != unit.mac:
                return None
            self.binds += 1
            return protocol.wrap(unit.mac, protocol.generic_key(gcm), {"t": "bindok", "mac": unit.mac, "key": unit.key}, gcm)
        message = protocol.unwrap(unit.key, request)  # a wrong key: ValueError, no answer (as the unit)
        return protocol.wrap(unit.mac, unit.key, unit.respond(("ask", message)), gcm)

    def _serve(self):
        while not self.closed:
            try:
                data, sender = self.sock.recvfrom(65536)
            except OSError:
                return
            try:
                answer = self._answer(json.loads(data.decode("utf-8")))
            except (ValueError, KeyError):
                answer = None
            if answer is not None:
                try:
                    self.sock.sendto(json.dumps(answer).encode("utf-8"), sender)
                except OSError:
                    return

    def close(self):
        self.closed = True
        self.sock.close()
