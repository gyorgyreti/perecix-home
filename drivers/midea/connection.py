"""Midea units: the link to one unit (TCP 6444; V2 packets, or V3 after a handshake with its token and key), the
discovery question to one address, and the maker's cloud, used once while adding a V3 unit (its token and key with
the user's own MSmartHome account)."""

import json
import secrets
import socket
import threading
import time
import urllib.request
import uuid

from drivers._core import tls
from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.midea import protocol

TIMEOUT = 4
SESSION_SECONDS = 11 * 3600  # a V3 session key lasts 12 hours: a new handshake before that


def split_address(ip, default):
    """"192.168.0.40" or "127.0.0.1:40123" (a local test server) -> (host, port)."""
    host, _, port = (ip or "").rpartition(":") if (ip or "").count(":") == 1 else (ip, "", "")
    return (host or ip), int(port) if port.isdigit() else default


def ask_discovery(ip, timeout=2):
    """Asks one address who it is (the discovery message, unicast) -> protocol.read_discovery's dict."""
    host, port = split_address(ip, None)
    ports = (port,) if port else protocol.DISCOVERY_PORTS
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        for target in ports:
            try:
                sock.sendto(protocol.DISCOVERY, (host, target))
                data, sender = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError as error:
                raise DriverError("unreachable", "%s: %s" % (ip, error))
            try:
                return protocol.read_discovery(data, ip=ip)
            except ValueError as error:
                raise DriverError("unsupported", "%s answered, but not as a Midea unit (%s)" % (ip, error))
        raise DriverError("unreachable", "no Midea unit answers at %s" % ip)
    finally:
        sock.close()


class MideaCloud:
    """The maker's cloud (MSmartHome), only for a V3 unit's token and key, with the user's own account."""

    def __init__(self, url=protocol.CLOUD_URL, timeout=10):
        self.url, self.timeout = url, timeout
        self.device = secrets.token_hex(8)
        self.access_token = None

    def _base(self):
        return {"appId": protocol.CLOUD_APP_ID, "src": protocol.CLOUD_APP_ID, "format": 2, "clientType": 1,
                "language": "en_US", "deviceId": self.device, "stamp": time.strftime("%Y%m%d%H%M%S", time.gmtime()),
                "reqId": uuid.uuid4().hex}

    def _post(self, endpoint, body):
        text = json.dumps(body, separators=(",", ":"))
        random = secrets.token_hex(16)
        headers = {"Content-Type": "application/json", "secretVersion": "1", "sign": protocol.cloud_sign(text, random),
                   "random": random}
        if self.access_token:
            headers["accessToken"] = self.access_token
        request = urllib.request.Request("%s/mas/v5/app/proxy?alias=%s" % (self.url, endpoint), data=text.encode("utf-8"),
                                         headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout, context=tls.public_context()) as answer:
                reply = json.loads(answer.read().decode("utf-8"))
        except OSError as error:
            raise DriverError("unreachable", "the Midea cloud does not answer (%s)" % error)
        except ValueError:
            raise DriverError("protocol_error", "the Midea cloud answered something unexpected")
        if str(reply.get("code")) != "0":
            code = str(reply.get("code"))
            raise DriverError("auth_failed" if endpoint.startswith(("/v1/user", "/mj/user")) else "protocol_error",
                              "the Midea cloud refused %s (%s)" % (endpoint, code))
        return reply.get("data") or {}

    def login(self, account, password):
        login_id = self._post("/v1/user/login/id/get", dict(self._base(), loginAccount=account)).get("loginId")
        if not login_id:
            raise DriverError("auth_failed", "the Midea cloud does not know this account")
        base = self._base()
        data = self._post("/mj/user/login", {
            "data": {"platform": 2, "deviceId": self.device},
            "iotData": {"appId": protocol.CLOUD_APP_ID, "src": protocol.CLOUD_APP_ID, "clientType": 1,
                        "loginAccount": account, "iampwd": protocol.cloud_iam_password(login_id, password),
                        "password": protocol.cloud_password(login_id, password),
                        "pushToken": secrets.token_urlsafe(120), "stamp": base["stamp"], "reqId": base["reqId"]}})
        self.access_token = (data.get("mdata") or {}).get("accessToken")
        if not self.access_token:
            raise DriverError("auth_failed", "the Midea cloud did not let the account in")

    def token(self, device_id):
        """The unit's (token, key) as bytes; DriverError("auth_failed") when the account does not have it."""
        for order in ("little", "big"):
            wanted = protocol.udpid(device_id, order)
            data = self._post("/v1/iot/secure/getToken", dict(self._base(), udpid=wanted, applianceCodes=str(device_id)))
            for entry in data.get("tokenlist") or []:
                if entry.get("udpId") == wanted and entry.get("token") and entry.get("key"):
                    return bytes.fromhex(entry["token"]), bytes.fromhex(entry["key"])
        raise DriverError("auth_failed", "this unit is not in the account")


class MideaConnection(Connection):
    """One unit. `request(frame)` sends one frame and returns the frames it answers (usually one); V3 units get a
    handshake first. Reconnects by itself on the next request after a drop."""

    def __init__(self, ip, device_id, version=3, token=b"", key=b"", timeout=None, cloud_url=None):
        super().__init__()
        self.ip, self.device_id, self.version = ip, int(device_id or 0), version
        self.token, self.key = token, key
        self.timeout = TIMEOUT if timeout is None else timeout
        self.cloud_url = cloud_url or protocol.CLOUD_URL
        self._sock = None
        self._session = None
        self._since = 0
        self._ids = 0
        self._lock = threading.Lock()

    # ---- adding ----------------------------------------------------------------------------------------------

    def identify(self):
        """Who the unit at this address is: {"id", "type", "kind", "version", "sn", ...}."""
        return ask_discovery(self.ip)

    def fetch_token(self, account, device_id):
        """With the user's MSmartHome account ({"username", "password"}): the unit's (token, key)."""
        cloud = MideaCloud(self.cloud_url)
        cloud.login(account["username"], account["password"])
        return cloud.token(device_id)

    # ---- the link --------------------------------------------------------------------------------------------

    def connect(self):
        with self._lock:
            self._open()

    def _open(self):
        if self._sock is not None and (self.version != 3 or time.time() - self._since < SESSION_SECONDS):
            return
        self._drop()
        host, port = split_address(self.ip, protocol.PORT)
        try:
            self._sock = socket.create_connection((host, port), timeout=self.timeout)
        except OSError as error:
            raise DriverError("unreachable", "%s: %s" % (self.ip, error))
        self._since = time.time()
        if self.version == 3:
            try:
                self._sock.sendall(protocol.handshake_request(self.token))
                kind, payload = protocol.open_envelope(None, self._read())
                self._session = protocol.handshake_answer(self.key, payload)
            except (ValueError, DriverError) as error:
                self._drop()
                if isinstance(error, DriverError) and error.code in ("unreachable", "timeout"):
                    raise
                raise DriverError("auth_failed", "the unit did not take its token and key (%s)" % error)

    def _drop(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock, self._session = None, None

    def close(self):
        with self._lock:
            self._drop()

    @property
    def available(self):
        return self._sock is not None

    def _receive(self, size):
        data = b""
        while len(data) < size:
            try:
                chunk = self._sock.recv(size - len(data))
            except socket.timeout:
                raise DriverError("timeout", "%s did not answer" % self.ip)
            except OSError as error:
                raise DriverError("unreachable", "%s: %s" % (self.ip, error))
            if not chunk:
                raise DriverError("unreachable", "%s closed the connection" % self.ip)
            data += chunk
        return data

    def _read(self):
        head = self._receive(6)
        length = protocol.packet_length(head)
        if length is None or length < 6:
            raise DriverError("protocol_error", "%s sent something that is not a Midea packet" % self.ip)
        return head + self._receive(length - 6)

    def _frames(self, data):
        if self.version == 3:
            _, data = protocol.open_envelope(self._session, data)
        return protocol.read_packet(data)

    def request(self, frame):
        """One frame -> the frames the unit answers (the first, and any that came right after it)."""
        with self._lock:
            for attempt in (1, 2):
                try:
                    self._open()
                    data = protocol.packet(self.device_id, frame)
                    if self.version == 3:
                        self._ids = (self._ids + 1) & 0xFFF
                        data = protocol.envelope(self._session, data, request_id=self._ids)
                    self._sock.sendall(data)
                    answers = [self._frames(self._read())]
                    self._sock.settimeout(0.15)
                    try:
                        while True:
                            answers.append(self._frames(self._read()))
                    except DriverError:
                        pass
                    finally:
                        if self._sock is not None:
                            self._sock.settimeout(self.timeout)
                    return answers
                except ValueError as error:
                    self._drop()
                    raise DriverError("protocol_error", "%s: %s" % (self.ip, error))
                except DriverError as error:
                    self._drop()
                    if attempt == 2 or error.code == "auth_failed":
                        raise
                except OSError as error:
                    self._drop()
                    if attempt == 2:
                        raise DriverError("unreachable", "%s: %s" % (self.ip, error))
        return []
