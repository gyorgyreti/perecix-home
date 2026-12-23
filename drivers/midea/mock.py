"""A simulated Midea air conditioner or dehumidifier.

MockMideaDevice is the unit in memory (fixtures/state.json): it answers the frames of protocol.py as a unit does
(an air conditioner: state, capabilities, properties, the groups, sets, the display toggle and follow me; a
dehumidifier: state and sets), and while adding it says who it is and gives its token and key to its own account
(the maker's cloud, simulated). MockMideaConnection has MideaConnection's methods, so the driver runs on it
unchanged (the editor, the Check, the simulated devices). MockMideaServer is a local TCP and UDP server around the
same unit that speaks the real packets (V2, or V3 with the handshake and the encryption) and answers discovery, and
MockMideaCloud a local HTTP server that answers like the maker's cloud: for the tests of the real link.
"""

import copy
import json
import os
import threading
import time
from pathlib import Path

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice
from drivers.midea import protocol

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "state.json").read_text(encoding="utf-8"))
DEVICE_ID = 0x0000A1B2C3D4
TOKEN, KEY = bytes(range(64)), bytes(range(100, 132))
ACCOUNT = {"username": "user@example.com", "password": "simulated"}


class MockMideaDevice(MockDevice):
    def __init__(self, kind="ac", version=3, device_id=DEVICE_ID, token=TOKEN, key=KEY, account=None, ip="192.0.2.40"):
        super().__init__()
        self.kind, self.version, self.device_id, self.ip = kind, version, device_id, ip
        self.token, self.key = token, key
        self.account = account or dict(ACCOUNT)
        fixture = copy.deepcopy(FIXTURE[kind])
        self.properties = fixture.pop("properties", {})
        self.groups = fixture.pop("groups", {})
        self.caps = fixture.pop("capabilities", {})
        self.state = fixture
        self.since = time.time()
        self.sets = []

    @classmethod
    def for_record(cls, record):
        """A stored unit: its kind by its model, its id by its simulated address, its token and key by its record
        (an added one) or made for it, its account by the record (a placed one: the account the dialog asks for)."""
        name = (record.get("product") or record.get("model") or "").lower()
        kind = "a1" if "dehumidifier" in name else "ac"
        address = str(record.get("address") or "")
        tail = address[len("sim-"):][:12] if address.startswith("sim-") else ""
        device_id = int(tail, 16) & 0xFFFFFFFFFFFF if tail and all(c in "0123456789abcdef" for c in tail) else DEVICE_ID
        token, key, account = os.urandom(64), os.urandom(32), None
        parsed = protocol.read_key(record.get("key"))
        if parsed:
            kind, device_id = parsed[1], parsed[2]
            token, key = (parsed[3], parsed[4]) if parsed[0] == 3 else (token, key)
        elif isinstance(record.get("key"), str) and record["key"].startswith("{"):
            try:
                given = json.loads(record["key"])
                account = {"username": given["username"], "password": given["password"]}
            except (ValueError, KeyError, TypeError):
                pass
        return cls(kind=kind, device_id=device_id, token=token, key=key, account=account)

    def pairing_hints(self):
        return {"account_email": self.account["username"], "account_password": self.account["password"]}

    # ---- adding: who it is, and its token and key from its account ---------------------------------------------

    def identify(self):
        return {"id": self.device_id, "ip": self.ip, "port": protocol.PORT, "sn": "SIMULATED", "type": protocol.TYPES[self.kind],
                "kind": self.kind, "version": self.version, "name": "net_%s_SIM" % self.kind}

    def cloud_token(self, account, device_id):
        if not isinstance(account, dict) or account.get("username") != self.account["username"] \
                or account.get("password") != self.account["password"]:
            raise DriverError("auth_failed", "the simulated cloud does not know this account")
        if device_id != self.device_id:
            raise DriverError("auth_failed", "this unit is not in the account")
        return self.token, self.key

    # ---- what a person does at the unit ----------------------------------------------------------------------

    def simulations(self):
        label = lambda hu, en: {"hu": hu, "en": en}  # noqa: E731
        common = [{"id": "remote_power", "label": label("Távirányító: be / ki", "Remote control: on / off")},
                  {"id": "filter_dirty", "label": label("Elkoszolódik a szűrő", "The filter gets dirty")},
                  {"id": "error", "label": label("Hibakódot jelez (E5)", "It shows an error code (E5)")}]
        if self.kind == "ac":
            return common + [{"id": "remote_warmer", "label": label("Távirányító: +1 °C", "Remote control: +1 °C")}]
        return common + [{"id": "tank_full", "label": label("Megtelik a víztartály", "The water tank fills up")},
                         {"id": "tank_emptied", "label": label("Kiöntik a víztartályt", "The water tank is emptied")}]

    def simulate(self, action):
        if action == "remote_power":
            self.state["power"] = not self.state["power"]
        elif action == "filter_dirty":
            self.state["filter_alert"] = True
        elif action == "error":
            self.state["error_code"] = 5
        elif action == "remote_warmer" and self.kind == "ac":
            self.state["target_temperature"] = min(30.0, self.state["target_temperature"] + 1)
        elif action == "tank_full" and self.kind == "a1":
            self.state.update(tank=100, power=False)
        elif action == "tank_emptied" and self.kind == "a1":
            self.state["tank"] = 0
        else:
            return super().simulate(action)
        self.report(dict(self.state))

    def _drift(self):
        """While it runs, the room moves half a degree a minute toward the target (cooling or heating); a running
        dehumidifier takes the humidity down and fills its tank."""
        now = time.time()
        minutes, self.since = (now - self.since) / 60, now
        if not self.state.get("power"):
            return
        if self.kind == "ac" and self.state.get("mode") in ("cool", "heat", "auto"):
            target, room = self.state["target_temperature"], self.state["indoor_temperature"]
            step = min(abs(target - room), 0.5 * minutes)
            self.state["indoor_temperature"] = round(room + (step if target > room else -step), 1)
            self.groups["current_energy"] = round(self.groups.get("current_energy", 0) + 0.02 * minutes, 2)
            self.groups["total_energy"] = round(self.groups.get("total_energy", 0) + 0.02 * minutes, 2)
            self.groups["realtime_power"] = 850.0
        elif self.kind == "a1":
            self.state["current_humidity"] = max(self.state["target_humidity"],
                                                 round(self.state["current_humidity"] - minutes))
            self.state["tank"] = min(100, round(self.state["tank"] + minutes))

    # ---- the frames ------------------------------------------------------------------------------------------

    def _answer(self, frame_type, body):
        return protocol.frame(protocol.TYPES[self.kind], frame_type, body)

    def respond(self, request):
        """One frame (bytes) -> the frames the unit answers."""
        device_type, frame_type, body = protocol.read_frame(request)
        if device_type != protocol.TYPES[self.kind]:
            return []
        self._drift()
        if self.kind == "a1":
            if body[0] == 0x48:
                wanted = protocol.read_a1_set(body)
                if wanted.pop("reset_filter"):
                    self.state["filter_alert"] = False
                wanted.pop("beep")
                self.state.update(wanted)
                self.sets.append(wanted)
            return [self._answer(frame_type, protocol.a1_state_answer(self.state))]
        if body[0] == 0x40:
            wanted = protocol.read_ac_set(body)
            if wanted.pop("reset_filter"):
                self.state["filter_alert"] = False
            wanted.pop("beep")
            self.state.update(wanted)
            self.sets.append(wanted)
            return [self._answer(frame_type, protocol.ac_state_answer(self.state))]
        if body[0] == 0xB5:
            return [self._answer(frame_type, protocol.capabilities_answer(self.caps))]
        if body[0] == 0xB1:
            ids = [int.from_bytes(body[2 + 2 * i:4 + 2 * i], "little") for i in range(body[1])]
            names = [protocol.PROPERTIES[pid] for pid in ids if protocol.PROPERTIES.get(pid) in self.properties]
            return [self._answer(frame_type, protocol.properties_answer({name: self.properties[name] for name in names}))]
        if body[0] == 0xB0:
            changed = protocol.parse_properties(bytes([0xB0, body[1]]) + self._property_entries(body))
            for name, value in changed.items():
                if name in self.properties:
                    self.properties[name] = value
            self.sets.append(changed)
            return [self._answer(frame_type, protocol.properties_answer(
                {name: self.properties[name] for name in changed if name in self.properties}, 0xB0))]
        if body[0] == 0x41 and body[1] == 0x21:
            group = body[3] & 0x0F
            data = dict(self.groups, **{key: self.state.get(key) for key in ("indoor_humidity",) if key in self.state})
            return [self._answer(frame_type, protocol.group_answer(group, data))] if group in (1, 2, 4, 5, 7, 11) else []
        if body[0] == 0x41 and body[1] & 0x21 == 0x21 and body[4] == 0x01:
            self.state["follow_me_temperature"] = None if body[5] == 0xFF else (body[5] - 50) / 2
            return [self._answer(frame_type, protocol.ac_state_answer(self.state))]
        if body[0] == 0x41 and body[4] == 0x02 and body[6] == 0x02:
            self.state["display"] = not self.state.get("display", True)
            return [self._answer(frame_type, protocol.ac_state_answer(self.state))]
        if body[0] == 0x41:
            return [self._answer(frame_type, protocol.ac_state_answer(self.state))]
        return []

    @staticmethod
    def _property_entries(body):
        """A B0 set's entries (id, size, value) -> the B0/B1 answer layout (id, flags, size, value), to parse them."""
        rest, entries = body[2:], b""
        for _ in range(body[1]):
            if len(rest) < 3:
                break
            size = rest[2]
            entries += rest[:2] + bytes([0, size]) + rest[3:3 + size]
            rest = rest[3 + size:]
        return entries


class MockMideaConnection(MockConnection):
    """Drop-in for MideaConnection: the same methods, answered by a MockMideaDevice (no encryption, no network)."""

    def __init__(self, target, device=None, **behaviour):
        super().__init__(device or MockMideaDevice(), **behaviour)
        target = target if isinstance(target, dict) else {"ip": target}
        self.ip = target.get("ip")
        parsed = protocol.read_key(target.get("key"))
        self.token = parsed[3] if parsed else None
        self.version = parsed[0] if parsed else None

    def identify(self):
        if self.offline:
            raise DriverError("unreachable", "no simulated unit answers")
        return self.device.identify()

    def fetch_token(self, account, device_id):
        return self.device.cloud_token(account, device_id)

    def request(self, frame):
        if self.version == 3 and self.token != self.device.token:
            raise DriverError("auth_failed", "the unit did not take its token and key")
        return super().request(frame)


class MockMideaServer:
    """A MockMideaDevice on local TCP and UDP ports with the real packets (V2 or V3); `address` is "127.0.0.1:port"
    (the TCP link and the discovery question both go to that port)."""

    def __init__(self, device=None, **options):
        import socket
        self.device = device or MockMideaDevice(**options)
        self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp.bind(("127.0.0.1", 0))
        self.port = self.tcp.getsockname()[1]
        self.tcp.listen(4)
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", self.port))
        self.closed = False
        self.handshakes = 0
        threading.Thread(target=self._accept, daemon=True).start()
        threading.Thread(target=self._discovery, daemon=True).start()

    @property
    def address(self):
        return "127.0.0.1:%d" % self.port

    def _discovery(self):
        while not self.closed:
            try:
                data, sender = self.udp.recvfrom(4096)
            except OSError:
                return
            if data == protocol.DISCOVERY:
                unit = self.device
                try:
                    self.udp.sendto(protocol.discovery_answer(unit.device_id, "127.0.0.1", protocol.TYPES[unit.kind],
                                                              unit.version, port=self.port), sender)
                except OSError:
                    return

    def _accept(self):
        while not self.closed:
            try:
                client, _ = self.tcp.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    @staticmethod
    def _read(client):
        head = b""
        while len(head) < 6:
            chunk = client.recv(6 - len(head))
            if not chunk:
                return None
            head += chunk
        length = protocol.packet_length(head)
        data = head
        while length and len(data) < length:
            chunk = client.recv(length - len(data))
            if not chunk:
                return None
            data += chunk
        return data

    def _serve(self, client):
        unit, session = self.device, None
        with client:
            while not self.closed:
                try:
                    data = self._read(client)
                except OSError:
                    return
                if data is None:
                    return
                try:
                    if unit.version == 3:
                        kind = data[5] & 0x0F
                        if kind == protocol.HANDSHAKE:
                            if data[8:] != unit.token:
                                client.sendall(b"\x83\x70\x00\x00\x20\x0f\x00\x00")  # a wrong token: an error packet
                                continue
                            seed = os.urandom(32)
                            session = bytes(a ^ b for a, b in zip(seed, unit.key))
                            answer = protocol.make_handshake_answer(unit.key, session)
                            client.sendall(b"\x83\x70" + len(answer).to_bytes(2, "big") + bytes([0x20, protocol.HANDSHAKE_ANSWER])
                                           + data[6:8] + answer)
                            self.handshakes += 1
                            continue
                        _, data = protocol.open_envelope(session, data)
                    frames = unit.respond(protocol.read_packet(data))
                    for frame in frames:
                        reply = protocol.packet(unit.device_id, frame)
                        if unit.version == 3:
                            reply = protocol.envelope(session, reply, kind=protocol.ENCRYPTED_ANSWER)
                        client.sendall(reply)
                except (ValueError, OSError, TypeError):
                    return

    def close(self):
        self.closed = True
        for sock in (self.tcp, self.udp):
            try:
                sock.close()
            except OSError:
                pass


class MockMideaCloud:
    """A local HTTP server answering like the maker's cloud (login, the unit's token): `url` goes to
    MideaConnection(cloud_url=...)."""

    def __init__(self, units, account=None):
        """units: [MockMideaDevice] in the account."""
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        cloud = self
        self.units, self.account = units, account or dict(ACCOUNT)
        self.requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                text = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
                endpoint = self.path.split("alias=", 1)[-1]
                signed = self.headers.get("sign") == protocol.cloud_sign(text, self.headers.get("random") or "")
                cloud.requests.append((endpoint, json.loads(text), {key.lower(): value for key, value in self.headers.items()}))
                reply = cloud.answer(endpoint, json.loads(text), self.headers) if signed else {"code": 1, "msg": "sign"}
                data = json.dumps(reply).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]

    def answer(self, endpoint, body, headers):
        if endpoint == "/v1/user/login/id/get":
            known = body.get("loginAccount") == self.account["username"]
            return {"code": 0, "data": {"loginId": "login-1234"}} if known else {"code": 3101, "msg": "no account"}
        if endpoint == "/mj/user/login":
            data = body.get("iotData") or {}
            good = data.get("password") == protocol.cloud_password("login-1234", self.account["password"]) \
                and data.get("iampwd") == protocol.cloud_iam_password("login-1234", self.account["password"])
            return {"code": 0, "data": {"mdata": {"accessToken": "access-1"}}} if good else {"code": 3102, "msg": "password"}
        if endpoint == "/v1/iot/secure/getToken":
            if headers.get("accessToken") != "access-1":
                return {"code": 3106, "msg": "not logged in"}
            tokens = [{"udpId": protocol.udpid(unit.device_id), "token": unit.token.hex(), "key": unit.key.hex()}
                      for unit in self.units if protocol.udpid(unit.device_id) == body.get("udpid")]
            return {"code": 0, "data": {"tokenlist": tokens}}
        return {"code": 1, "msg": "unknown"}

    def close(self):
        self.server.shutdown()
        self.server.server_close()
