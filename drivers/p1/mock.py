"""A simulated P1 smart meter: it makes the telegram its variant (models.json "match" version) sends, from a
household's readings in memory that move on with every telegram, and encrypts it when its variant does (with its
own key, the one the user would get from the network operator). `respond()` answers the driver's "what did the
meter send last" with that telegram, so the driver runs unchanged in the tests, the Dev Tool and on simulated
controllers. MockP1Server streams the same telegrams over TCP, as a ser2net / Wi-Fi P1 reader does, for the tests
of the real connection.
"""

import copy
import hashlib
import json
import re
from pathlib import Path

from drivers._core.mock import MockDevice
from drivers.p1 import protocol

FOLDER = Path(__file__).parent
FIXTURE = json.loads((FOLDER / "fixtures" / "state.json").read_text(encoding="utf-8"))
MODELS = json.loads((FOLDER / "models.json").read_text(encoding="utf-8"))
# What a simulated meter's network operator would give (made up): its decryption key and the meter's system title.
DEFAULT_KEY = "0123456789ABCDEF0123456789ABCDEF"
TITLE = bytes.fromhex("4D4D4D0000BC614E")


def version_of(model_name: str | None) -> str:
    model = next((item for item in MODELS["models"] if item["name"] == model_name), MODELS["models"][0])
    return model["match"]["version"]


def _kw(watts: float) -> str:
    return "%06.3f*kW" % (max(watts, 0.0) / 1000)


def _kwh(value: float) -> str:
    return "%010.3f*kWh" % value


def _hex(text: str) -> str:
    return text.encode("ascii").hex().upper()


class MockP1(MockDevice):
    def __init__(self, model: str | None = None, key: str | None = None, state: dict | None = None):
        """model: the models.json model it is (its name; the first one by default); key: an encrypted variant's
        decryption key (32 hexadecimal digits)."""
        super().__init__()
        self.model = model
        self.version = version_of(model)
        self.key = protocol.read_key(key) or bytes.fromhex(DEFAULT_KEY)
        self.state = copy.deepcopy(state or FIXTURE)
        self.counter = 1
        self.text = None

    @classmethod
    def for_record(cls, record: dict) -> "MockP1":
        """The simulated meter a stored record stands for: its model (the record's "product" or "model") and, for an
        encrypted one, the key in the record (the simulated controller's own: the add dialog shows it)."""
        return cls(model=record.get("product") or record.get("model"), key=key_from_record(record.get("key")))

    def record_fields(self) -> dict:
        """What pairing stores for an encrypted meter: its key (as the driver's record key)."""
        if self.version not in protocol.ENCRYPTED:
            return {}
        return {"key": json.dumps({"line": protocol.LINES[0], "key": self.key.hex().upper()}, separators=(",", ":"))}

    def pairing_hints(self) -> dict:
        """What the user would read off the meter's papers: an encrypted meter's decryption key."""
        return {"account_password": self.key.hex().upper()} if self.version in protocol.ENCRYPTED else {}

    # ---- what a person does at home -------------------------------------------------------------------------

    def simulations(self) -> list[dict]:
        found = [
            {"id": "oven_on", "label": {"hu": "Bekapcsol a sütő (+2 kW az L1-en)", "en": "The oven goes on (+2 kW on L1)"}},
            {"id": "sunny", "label": {"hu": "Kisüt a nap (3 kW-ot ad vissza a napelem)", "en": "The sun comes out (the panels return 3 kW)"}},
            {"id": "night", "label": {"hu": "Tarifaváltás (nappali / éjszakai)", "en": "The tariff changes (day / night)"}},
            {"id": "outage", "label": {"hu": "Áramszünet volt", "en": "There was a power cut"}},
            {"id": "sag", "label": {"hu": "Feszültségletörés az L1-en", "en": "A voltage sag on L1"}},
            {"id": "message", "label": {"hu": "Üzenet a szolgáltatótól", "en": "A message from the network operator"}},
        ]
        return found

    def simulate(self, action: str) -> None:
        phases = self.state["phases"]
        if action == "oven_on":
            phases[0]["drawn"] = 2000.0 if phases[0]["drawn"] < 2000 else 230.0
        elif action == "sunny":
            sunny = phases[1]["returned"] == 0
            phases[1]["returned"] = 3000.0 if sunny else 0.0
            phases[1]["drawn"] = 0.0 if sunny else 180.0
        elif action == "night":
            self.state["tariff"] = 2 if self.state["tariff"] == 1 else 1
        elif action == "outage":
            self.state["short_failures"] += 1
            self.state["long_failures"] += 1
        elif action == "sag":
            phases[0]["sags"] += 1
        elif action == "message":
            self.text = "Planned maintenance tomorrow 9-11h"
        else:
            raise ValueError("unknown simulation: %s" % action)

    # ---- the telegram ----------------------------------------------------------------------------------------

    def _tick(self) -> None:
        """Time goes on: the energy counters grow by what the house drew (or returned) since the last telegram."""
        state = self.state
        drawn = sum(phase["drawn"] for phase in state["phases"])
        returned = sum(phase["returned"] for phase in state["phases"])
        tariff = "used_%d" % state["tariff"]
        state[tariff] = round(state[tariff] + drawn / 3600000 * 10, 3)
        state["delivered_%d" % state["tariff"]] = round(state["delivered_%d" % state["tariff"]] + returned / 3600000 * 10, 3)
        state["gas"] = round(state["gas"] + 0.001, 3)
        state["seconds"] += 10

    def _time(self, offset: int = 0) -> str:
        seconds = self.state["seconds"] + offset
        return "%s%02d%02d%02dW" % (self.state["date"], seconds // 3600 % 24, seconds // 60 % 60, seconds % 60)

    def lines(self) -> tuple[str, list[str], bool]:
        """(identification, object lines, whether it has a CRC) of the telegram its variant sends now."""
        s, v = self.state, self.version
        phases = s["phases"]
        drawn = sum(phase["drawn"] for phase in phases)
        returned = sum(phase["returned"] for phase in phases)
        used = [s["used_%d" % tariff] for tariff in (1, 2, 3, 4)]
        delivered = [s["delivered_%d" % tariff] for tariff in (1, 2, 3, 4)]
        swapped = v in protocol.SWAPPED_TARIFFS
        tariff = "%04d" % ((3 - s["tariff"]) if swapped else s["tariff"])
        text = _hex(self.text) if self.text else ""
        stamp = "0-0:1.0.0(%s)" % self._time()
        totals = ["1-0:1.8.0(%s)" % _kwh(sum(used)), "1-0:2.8.0(%s)" % _kwh(sum(delivered))]
        tariffs2 = ["1-0:1.8.1(%s)" % _kwh(used[0]), "1-0:1.8.2(%s)" % _kwh(used[1]),
                    "1-0:2.8.1(%s)" % _kwh(delivered[0]), "1-0:2.8.2(%s)" % _kwh(delivered[1])]
        power = ["1-0:1.7.0(%s)" % _kw(drawn), "1-0:2.7.0(%s)" % _kw(returned)]
        per_phase = (["1-0:%d.7.0(%s)" % (21 + 20 * index, _kw(phase["drawn"])) for index, phase in enumerate(phases)]
                     + ["1-0:%d.7.0(%s)" % (22 + 20 * index, _kw(phase["returned"])) for index, phase in enumerate(phases)])
        voltages = ["1-0:%d.7.0(%05.1f*V)" % (32 + 20 * index, phase["voltage"]) for index, phase in enumerate(phases)]
        currents = ["1-0:%d.7.0(%03d*A)" % (31 + 20 * index, round(max(phase["drawn"], phase["returned"]) / phase["voltage"]))
                    for index, phase in enumerate(phases)]
        failures = ["0-0:96.7.21(%05d)" % s["short_failures"], "0-0:96.7.9(%05d)" % s["long_failures"],
                    "1-0:99.97.0(1)(0-0:96.7.19)(%s)(0000000240*s)" % self._time(-86400)]
        sags = (["1-0:%d.32.0(%05d)" % (32 + 20 * index, phase["sags"]) for index, phase in enumerate(phases)]
                + ["1-0:%d.36.0(%05d)" % (32 + 20 * index, phase["swells"]) for index, phase in enumerate(phases)])
        gas = ["0-1:24.1.0(003)", "0-1:96.1.0(%s)" % _hex(s["gas_id"]), "0-1:24.2.1(%s)(%09.3f*m3)" % (self._time(-10), s["gas"])]
        water = ["0-2:24.1.0(007)", "0-2:96.1.0(%s)" % _hex(s["water_id"]), "0-2:24.2.1(%s)(%09.3f*m3)" % (self._time(-10), s["water"])]
        heat = ["0-3:24.1.0(004)", "0-3:96.1.0(%s)" % _hex(s["heat_id"]), "0-3:24.2.1(%s)(%08.3f*GJ)" % (self._time(-10), s["heat"])]
        equipment = "0-0:96.1.1(%s)" % _hex(s["meter_id"])
        if v == "2.2":
            return "ISk5\\2MT382-1004", [
                equipment, *tariffs2, "0-0:96.14.0(%s)" % tariff,
                "1-0:1.7.0(%07.2f*kW)" % (drawn / 1000), "1-0:2.7.0(%07.2f*kW)" % (returned / 1000),
                "0-0:17.0.0(999*A)", "0-0:96.3.10(1)", "0-0:96.13.1()", "0-0:96.13.0(%s)" % text,
                "0-1:24.1.0(3)", "0-1:96.1.0(%s)" % _hex(s["gas_id"]),
                "0-1:24.3.0(%s)(00)(60)(1)(0-1:24.2.1)(m3)\r\n(%09.3f)" % (self._time(-10)[:12], s["gas"]),
                "0-1:24.4.0(1)"], False
        if v == "4":
            return "KFM5KAIFA-METER", ["1-3:0.2.8(42)", stamp, equipment, *tariffs2, "0-0:96.14.0(%s)" % tariff, *power,
                                       *failures, *sags, "0-0:96.13.1()", "0-0:96.13.0(%s)" % text, *currents, *per_phase,
                                       *gas], True
        if v == "5":
            return "Ene5\\T210-D ESMR5.0", ["1-3:0.2.8(50)", stamp, equipment, *tariffs2, "0-0:96.14.0(%s)" % tariff,
                                            *power, *failures, *sags, "0-0:96.13.0(%s)" % text, *voltages, *currents,
                                            *per_phase, *gas, *water, *heat], True
        if v == "5B":
            return "FLU5\\253769484_A", [
                "0-0:96.1.4(50217)", equipment, stamp, *tariffs2, "0-0:96.14.0(%s)" % tariff,
                "1-0:1.4.0(%s)" % _kw(drawn * 0.9), "1-0:1.6.0(%s)(%s)" % (self._time(-3600), _kw(drawn * 1.5)),
                "0-0:98.1.0(2)(1-0:1.6.0)(1-0:1.6.0)(%s01000000W)(%s12183000W)(02.700*kW)(%s01000000W)(%s15191500W)(03.100*kW)"
                % ((s["date"][:4],) * 4), *power, *per_phase, *voltages, *currents, "0-0:96.3.10(1)",
                "0-0:17.0.0(999.9*kW)", "1-0:31.4.0(999*A)", "0-0:96.13.0(%s)" % text,
                "0-1:24.1.0(003)", "0-1:96.1.1(%s)" % _hex(s["gas_id"]), "0-1:24.4.0(1)",
                "0-1:24.2.3(%s)(%09.3f*m3)" % (self._time(-10), s["gas"])], True
        if v in ("5L", "MSn"):
            lines = ["1-3:0.2.8(42)", stamp, "0-0:42.0.0(%s)" % _hex(s["meter_id"]), *totals,
                     "1-0:3.8.0(00000001.024*kvarh)", "1-0:4.8.0(00000020.096*kvarh)", *power, *voltages, *currents,
                     *failures, *sags, "0-0:96.13.0(%s)" % text, *per_phase, *gas]
            if v == "MSn":
                lines += ["0-0:17.0.0(999.9*kVA)", "0-0:96.3.10(1)", "1-1:31.4.0(200)(200)"]
            return "Lux5\\SMARTY-T210", lines, True
        if v == "5S":
            return "ELL5\\253833635_A", ["0-0:1.0.0(%s)" % self._time(), *totals, "1-0:3.8.0(00000001.024*kvarh)",
                                         "1-0:4.8.0(00000020.096*kvarh)", *power, "1-0:3.7.0(0000.000*kvar)",
                                         "1-0:4.7.0(0000.123*kvar)", *per_phase, *voltages,
                                         *["1-0:%d.7.0(%05.1f*A)" % (31 + 20 * index, max(phase["drawn"], phase["returned"]) / phase["voltage"])
                                           for index, phase in enumerate(phases)]], True
        if v == "Q3D":
            return "ESY5Q3DA1004 V3.04", ["1-0:0.0.0(%s)" % s["meter_id"], "1-0:1.8.0(%s)" % _kwh(sum(used)),
                                          "1-0:2.8.0(%s)" % _kwh(sum(delivered)),
                                          *["1-0:%d.7.0(%08.2f*W)" % (21 + 20 * index, phase["drawn"]) for index, phase in enumerate(phases)],
                                          "1-0:1.7.0(%08.2f*W)" % drawn, "1-0:2.7.0(%08.2f*W)" % returned,
                                          "1-0:96.5.5(82)", "0-0:96.1.255(%s)" % s["meter_id"]], False
        if v == "5EONHU":
            used4 = ["1-0:1.8.%d(%s)" % (tariff_no, _kwh(used[tariff_no - 1])) for tariff_no in (1, 2, 3, 4)]
            delivered4 = ["1-0:2.8.%d(%s)" % (tariff_no, _kwh(delivered[tariff_no - 1])) for tariff_no in (1, 2, 3, 4)]
            factors = ["1-0:%d.7.0(%05.3f)" % (33 + 20 * index, phase["factor"]) for index, phase in enumerate(phases)]
            return "SLB5\\EONHU-P1", [
                stamp, "0-0:42.0.0(%s)" % _hex(s["meter_id"]), "0-0:96.1.0(%s)" % _hex(s["meter_id"]),
                "0-0:96.14.0(%s)" % tariff, "0-0:96.3.10(1)", "0-0:17.0.0(90.000*kW)",
                "1-0:1.8.0(%s)" % _kwh(sum(used)), *used4, "1-0:2.8.0(%s)" % _kwh(sum(delivered)), *delivered4,
                "1-0:3.8.0(000000001.024*kvarh)", "1-0:4.8.0(000000020.096*kvarh)",
                "1-0:15.8.0(%s)" % _kwh(sum(used) + sum(delivered)), *voltages,
                *["1-0:%d.7.0(%03d*A)" % (31 + 20 * index, round(max(phase["drawn"], phase["returned"]) / phase["voltage"]))
                  for index, phase in enumerate(phases)],
                "1-0:13.7.0(%05.3f)" % (sum(phase["factor"] for phase in phases) / 3), *factors, "1-0:14.7.0(50.00*Hz)",
                *power, "1-0:31.4.0(032.00*A)", "1-0:51.4.0(032.00*A)", "1-0:71.4.0(032.00*A)",
                "0-0:96.13.0(%s)" % text], True
        # SAGEMCOM_T210_D_R (Austria): energies and power only.
        return "SAG5\\T210-D-R", ["1-3:0.2.8(50)", stamp, "1-0:1.8.0(%s)" % _kwh(sum(used)),
                                  "1-0:1.8.1(%s)" % _kwh(used[0]), "1-0:1.8.2(%s)" % _kwh(used[1]),
                                  "1-0:1.7.0(%s)" % _kw(drawn), "1-0:4.8.0(00000020.096*kvarh)",
                                  "1-0:2.8.0(%s)" % _kwh(sum(delivered)), "1-0:2.8.1(%s)" % _kwh(delivered[0]),
                                  "1-0:2.8.2(%s)" % _kwh(delivered[1]), "1-0:2.7.0(%s)" % _kw(returned),
                                  "1-0:3.8.0(00000001.024*kvarh)"], True

    def telegram(self) -> bytes:
        """What the meter sends now (encrypted when its variant is)."""
        header, lines, checksum = self.lines()
        raw = protocol.telegram(header, lines, checksum)
        if self.version in protocol.ENCRYPTED:
            self.counter += 1
            return protocol.encrypt(raw, self.key, TITLE, self.counter)
        return raw

    def respond(self, request) -> bytes:
        """The driver asks what the meter sent last: the next telegram."""
        if request not in (b"telegram", "telegram"):
            raise ValueError("a P1 meter only sends telegrams")
        self._tick()
        return self.telegram()


def key_from_record(key) -> str | None:
    """The decryption key in a stored record's key (the driver's JSON, or an account JSON the simulator made)."""
    if not isinstance(key, str) or not key:
        return None
    try:
        data = json.loads(key)
    except ValueError:
        return key
    secret = (data.get("key") or data.get("password")) if isinstance(data, dict) else None
    if not isinstance(secret, str):
        return None
    # The simulator's account password is no hex key: the meter's key is made from it (the same each time).
    return secret if protocol.read_key(secret) else hashlib.md5(secret.encode("utf-8")).hexdigest().upper()


class MockP1Server:
    """A P1 reader on the network (ser2net, a Wi-Fi P1 dongle): streams the meter's telegrams over TCP, one every
    `every` seconds, to each client. For the tests of connection.py; it imports its network modules when made."""

    def __init__(self, device: MockP1, every: float = 0.2, chunk: int = 37):
        import socket
        import threading
        self.device, self.every, self.chunk = device, every, chunk
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.address = "127.0.0.1:%d" % self.port
        self.silent = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        import threading
        self.server.settimeout(0.1)
        while not self._stop.is_set():
            try:
                client, _ = self.server.accept()
            except OSError:
                continue
            threading.Thread(target=self._stream, args=(client,), daemon=True).start()

    def _stream(self, client):
        try:
            client.sendall(b"!1234\r\n0-0:96.1.1(half)\r\n")  # the end of a telegram from before we listened
            while not self._stop.is_set():
                if not self.silent:
                    data = self.device.respond(b"telegram")
                    for start in range(0, len(data), self.chunk):  # as a serial line delivers it: in pieces
                        client.sendall(data[start:start + self.chunk])
                self._stop.wait(self.every)
        except OSError:
            pass
        finally:
            client.close()

    def close(self):
        self._stop.set()
        self.server.close()


def readable(text: str) -> str:
    """A telegram for a person (the __main__ tool): the lines, without the CRC's line end."""
    return re.sub(r"\r\n", "\n", text)
