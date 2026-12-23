"""TP-Link Tapo and Kasa: the link to one device (protocol.py has the pieces).

On the first request the link finds out how the device speaks, as the makers' apps do: KLAP (handshake1 on
/app/handshake1; the account's hash v2, then v1, the given account first, then the default ones), else the older
AES "securePassthrough" (an RSA handshake on /app, then login_device), else the "cam" family over HTTPS (the H200
hub, cameras: a two-step login, port 443), else KLAP over HTTPS on port 4433 (the robot vacuums), else the vacuums'
older login over HTTPS (the password's md5, a token), else the legacy XOR on TCP 9999. Then whether the JSON is the smart kind
(Tapo) or the iot kind (legacy Kasa over KLAP). A session that expired (HTTP 403, an answer it cannot open) is opened
again once, transparently.

HTTPS to a device is not checked against a certificate authority: every Tapo device has its own self-made
certificate (as the makers' apps and the other projects, the link trusts it on the local network).

The account is only on the controller (the device record's key); nothing of it is logged or shown.
"""

import base64
import http.client
import json
import os
import socket
import struct
import threading
import urllib.parse

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.tapo import protocol

TIMEOUT = 5
# Ciphers some older Tapo firmware still needs on HTTPS, added to the defaults (as the other projects found).
LEGACY_CIPHERS = ("AES256-GCM-SHA384", "AES256-SHA256", "AES128-GCM-SHA256", "AES128-SHA256", "AES256-SHA", "AES128-SHA",
                  "ECDHE-RSA-AES128-SHA", "ECDHE-RSA-AES256-SHA")
CAM_HEADERS = {"requestByApp": "true", "Accept": "application/json", "User-Agent": "Tapo CameraClient Android"}
CAM_PASSWORDS = ("admin", "TPL075526460603")  # what an unbound cam-family device takes (other projects recorded them)
_context = None


def _ssl_context():
    global _context
    import ssl  # here: the editor runs the driver in the browser, where it may be missing
    if _context is None:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        try:
            context.set_ciphers(":".join([item["name"] for item in context.get_ciphers()] + list(LEGACY_CIPHERS)))
        except ssl.SSLError:
            pass
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # the device's own certificate (see above)
        _context = context
    return _context


def _split(ip, default_port):
    """"192.168.1.40" or "192.168.1.40:8080" (a test's mock server) -> (host, port)."""
    host, _, port = str(ip).rpartition(":") if str(ip).count(":") == 1 else (str(ip), "", "")
    return (host, int(port)) if port.isdigit() else (str(ip), default_port)


def cam_smart(link, method, params=None, child=None):
    """A smart call on a cam-family hub (link.cam_multi): a sensor's through controlChild, the hub's own as its
    cam call."""
    if child:
        answer = link.cam_multi([protocol.cam_child(child, method, params)]).get("controlChild")
        if isinstance(answer, DriverError):
            raise answer
        return protocol.cam_child_result(answer)
    call = protocol.cam_calls(method, params)
    if call is None:
        raise DriverError("unsupported", "%s has no cam call" % method)
    answer = link.cam_multi([call]).get(call[0])
    if isinstance(answer, DriverError):
        raise answer
    return answer or {}


class TapoConnection(Connection):
    def __init__(self, ip, account=None, timeout=TIMEOUT, kasa_port=protocol.KASA_PORT):
        """account: (username, password) of the TP-Link ID, or None (only an unbound or legacy device answers)."""
        super().__init__()
        self.ip, self.account, self.timeout, self.kasa_port = ip, account, timeout, kasa_port
        self.family = None      # "smart" | "iot" | "cam", once known
        self.transport = None   # "klap" | "aes" | "cam" | "klaps" (KLAP on HTTPS) | "ssl" | "xor", once known
        self.used_account = None  # the account the device took (the given one, or a default one)
        self._available = False
        self._klap = None       # (cipher, cookie)
        self._aes = None        # (key, iv, token, cookie)
        self._cam = None        # {"stok", "seq", "cnonce", "hash", "key", "iv"} (key None: an unencrypted session)
        self._token = None      # the vacuums' older login: its token
        self._lock = threading.RLock()

    # ---- the Connection --------------------------------------------------------------------------------------

    def connect(self):
        with self._lock:
            if self.transport is None or (self.transport == "klap" and self._klap is None) \
                    or (self.transport == "aes" and self._aes is None) or (self.transport == "cam" and self._cam is None) \
                    or (self.transport == "klaps" and self._klap is None) or (self.transport == "ssl" and self._token is None):
                self._open()

    def close(self):
        with self._lock:
            self._klap = self._aes = self._cam = self._token = None
            self._available = False

    @property
    def available(self):
        return self._available

    # ---- requests --------------------------------------------------------------------------------------------

    def smart(self, method, params=None, child=None):
        """One smart request (to a strip's socket through control_child when `child` is given) -> its result. On a
        cam-family hub: a sensor's through controlChild, the hub's own as its cam call."""
        if self.family is None:
            self.connect()
        if self.family == "cam":
            return cam_smart(self, method, params, child)
        if child:
            method, params = protocol.child_request(child, method, params)
            return protocol.child_result(protocol.smart_result(self._send(protocol.smart_request(method, params)), method))
        return protocol.smart_result(self._send(protocol.smart_request(method, params)), method)

    def multi(self, requests):
        """Several smart reads at once -> {method: result or DriverError}."""
        return protocol.multi_results(self._send(protocol.smart_multi(requests)))

    def iot(self, payload):
        """One iot request (a dict of modules) -> the device's answer."""
        return self._send(payload)

    def cam_multi(self, requests):
        """Several cam-family requests at once -> {method: result or DriverError}."""
        return protocol.multi_results(self._send(protocol.cam_multi(requests)))

    def cam_do(self, payload):
        """One cam-family "do" request on its own (a camera's motor step): -> its answer."""
        return protocol.smart_result(self._send(payload), "do")

    def _send(self, payload):
        with self._lock:
            self.connect()
            for attempt in range(2):
                try:
                    if self.transport == "xor":
                        answer = self._xor(payload)
                    else:
                        answer = self._raw(payload)
                    self._available = True
                    return answer
                except _Expired:
                    if attempt:
                        raise DriverError("protocol_error", "the session could not be opened again")
                    self._open()  # an expired session (or the device restarted): once more
            raise DriverError("protocol_error", "no answer")

    # ---- finding out how it speaks -------------------------------------------------------------------------

    def _accounts(self):
        given = [self.account] if self.account else []
        return given + [account for account in protocol.DEFAULT_ACCOUNTS if account not in given]

    def _raw(self, payload):
        """One request over the open session (not XOR)."""
        if self.transport == "cam":
            return self._cam_request(payload)
        if self.transport in ("klap", "klaps"):
            return self._klap_request(payload)
        if self.transport == "ssl":
            return self._ssl_request(payload)
        return self._aes_request(payload)

    def _open(self):
        self._klap = self._aes = self._cam = self._token = None
        refused = None
        try:
            if self._klap_login():
                self.transport = "klap"
            elif self._aes_login():
                self.transport = "aes"
            else:
                raise DriverError("unsupported", "no TP-Link protocol answered over HTTP")
        except DriverError as error:
            if error.code == "auth_failed":
                self._available = True  # it answers: only the account does not fit
                raise
            refused = error
        if refused is not None:
            try:  # the H200 hub, a camera: the cam family over HTTPS
                if self._cam_login():
                    self.transport, self.family = "cam", "cam"
                    self._available = True
                    return
            except DriverError as error:
                if error.code == "auth_failed":
                    self._available = True
                    raise
            try:  # a robot vacuum: KLAP over HTTPS on 4433, else its older login there
                if self._klap_login(https=True):
                    self.transport = "klaps"
                elif self._ssl_login():
                    self.transport = "ssl"
                if self.transport in ("klaps", "ssl"):
                    self.family = self._family()
                    self._available = True
                    return
            except DriverError as error:
                if error.code == "auth_failed":
                    self._available = True
                    raise
        if refused is not None:
            try:  # a legacy Kasa device: XOR on TCP 9999, no account
                self.transport = "xor"
                self._xor({"system": {"get_sysinfo": {}}})
                self.family, self.used_account = "iot", None
                self._available = True
                return
            except DriverError:
                self.transport = None
                self._available = False
                raise refused if refused.code != "unsupported" else DriverError("unreachable", "no answer from %s" % self.ip)
        if self.family is None:
            self.family = self._family()
        self._available = True

    def _family(self):
        """Smart JSON or iot JSON over the open session."""
        sender = self._raw
        answer = sender(protocol.smart_request("get_device_info"))
        if isinstance(answer, dict) and answer.get("error_code") == 0:
            return "smart"
        answer = sender({"system": {"get_sysinfo": {}}})
        if isinstance(answer, dict) and isinstance(answer.get("system"), dict):
            return "iot"
        raise DriverError("protocol_error", "neither Tapo nor Kasa JSON")

    # ---- HTTP ------------------------------------------------------------------------------------------------

    def _post(self, path, body, cookie=None, content_type="application/octet-stream", https=False, extra=None, port=None):
        host, port = _split(self.ip, port or (protocol.CAM_PORT if https else 80))
        if https:
            connection = http.client.HTTPSConnection(host, port, timeout=self.timeout, context=_ssl_context())
        else:
            connection = http.client.HTTPConnection(host, port, timeout=self.timeout)
        headers = {"Content-Type": content_type, "Accept": "*/*"}
        if cookie:
            headers["Cookie"] = cookie
        headers.update(extra or {})
        try:
            connection.request("POST", path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.read(), response.getheader("Set-Cookie")
        except (OSError, http.client.HTTPException) as error:
            self._available = False
            raise DriverError("unreachable", str(error))
        finally:
            connection.close()

    @staticmethod
    def _cookie(header):
        if not header:
            return None
        part = header.split(";")[0].strip()
        return part if part.startswith("TP_SESSIONID=") else None

    # ---- KLAP ------------------------------------------------------------------------------------------------

    def _klap_login(self, https=False):
        """True when the device speaks KLAP and took one of the accounts; False when it does not speak KLAP. `https`:
        on port 4433 (the robot vacuums)."""
        local = os.urandom(16)
        secure = {"https": True, "port": protocol.VACUUM_PORT} if https else {}
        status, body, header = self._post("/app/handshake1", local, **secure)
        if status != 200 or len(body) != 48:
            return False
        remote, proof = body[:16], body[16:]
        cookie = self._cookie(header)
        for account in self._accounts():
            for version in (2, 1):
                auth = protocol.klap_hash(account[0], account[1], version)
                if protocol.klap_device_proof(local, remote, auth, version) != proof:
                    continue
                status, _, _ = self._post("/app/handshake2", protocol.klap_our_proof(local, remote, auth, version), cookie,
                                          **secure)
                if status != 200:
                    raise DriverError("auth_failed", "handshake2 refused")
                self._klap = (protocol.KlapCipher(local, remote, auth), cookie, secure)
                self.used_account = account
                return True
        raise DriverError("auth_failed", "the device is bound to another account")

    def _klap_request(self, payload):
        if self._klap is None:
            raise _Expired()
        cipher, cookie, secure = self._klap
        seq, body = cipher.encrypt(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        status, answer, _ = self._post("/app/request?seq=%d" % seq, body, cookie, **secure)
        if status == 403:
            raise _Expired()
        if status != 200:
            raise DriverError("protocol_error", "HTTP %s" % status)
        try:
            return protocol._json(cipher.decrypt(seq, answer).decode("utf-8", "replace"))
        except DriverError:
            raise _Expired()

    # ---- securePassthrough ---------------------------------------------------------------------------------

    def _aes_login(self):
        """True when the device speaks the older AES passthrough and took an account; False when it does not."""
        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import padding, rsa
        except ImportError:
            return False
        private = rsa.generate_private_key(public_exponent=65537, key_size=1024)
        pem = private.public_key().public_bytes(serialization.Encoding.PEM,
                                                serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        request = json.dumps(protocol.smart_request("handshake", {"key": pem})).encode("utf-8")
        status, body, header = self._post("/app", request, content_type="application/json")
        try:
            answer = json.loads(body)
        except ValueError:
            return False
        if status != 200 or not isinstance(answer, dict) or answer.get("error_code") != 0:
            return False
        try:
            secret = private.decrypt(base64.b64decode((answer.get("result") or {}).get("key") or ""), padding.PKCS1v15())
        except ValueError:
            raise DriverError("protocol_error", "the handshake's key cannot be read")
        if len(secret) != 32:
            raise DriverError("protocol_error", "the handshake's key is not 32 bytes")
        key, iv, cookie = secret[:16], secret[16:], self._cookie(header)
        for account in self._accounts():
            login = protocol.smart_request("login_device", protocol.passthrough_login(*account))
            wrapped = {"method": "securePassthrough", "params": {"request": protocol.passthrough_seal(key, iv, login)}}
            status, body, _ = self._post("/app", json.dumps(wrapped).encode("utf-8"), cookie, "application/json")
            try:
                outer = protocol.smart_result(json.loads(body), "securePassthrough")
                result = protocol.smart_result(protocol.passthrough_open(key, iv, outer.get("response") or ""), "login_device")
            except (ValueError, DriverError):
                continue
            if isinstance(result.get("token"), str):
                self._aes = (key, iv, result["token"], cookie)
                self.used_account = account
                return True
        raise DriverError("auth_failed", "the device is bound to another account")

    def _aes_request(self, payload):
        if self._aes is None:
            raise _Expired()
        key, iv, token, cookie = self._aes
        wrapped = {"method": "securePassthrough", "params": {"request": protocol.passthrough_seal(key, iv, payload)}}
        status, body, _ = self._post("/app?token=%s" % urllib.parse.quote(token), json.dumps(wrapped).encode("utf-8"),
                                     cookie, "application/json")
        if status != 200:
            raise _Expired() if status == 403 else DriverError("protocol_error", "HTTP %s" % status)
        try:
            outer = json.loads(body)
        except ValueError:
            raise DriverError("protocol_error", "not JSON")
        if not isinstance(outer, dict) or outer.get("error_code") in (9999, -1301):  # the session ran out
            raise _Expired()
        return protocol.passthrough_open(key, iv, protocol.smart_result(outer, "securePassthrough").get("response") or "")

    # ---- the robot vacuums' older login (HTTPS on 4433) ---------------------------------------------------

    def _ssl_post(self, path, payload):
        status, body, _ = self._post(path, json.dumps(payload).encode("utf-8"), content_type="application/json",
                                     https=True, port=protocol.VACUUM_PORT)
        try:
            answer = json.loads(body)
        except ValueError:
            return status, None
        return status, answer if isinstance(answer, dict) else None

    def _ssl_login(self):
        """True when the device takes the older login (the account's e-mail and its password's md5) and gives a
        token; False when it does not speak it."""
        spoke = False
        for account in self._accounts():
            status, answer = self._ssl_post("/app", {"method": "login", "params": protocol.vacuum_login(*account)})
            if status != 200 or answer is None or type(answer.get("error_code")) is not int:
                return spoke
            spoke = True
            token = (answer.get("result") or {}).get("token") if answer["error_code"] == 0 else None
            if isinstance(token, str):
                self._token = token
                self.used_account = account
                return True
        raise DriverError("auth_failed", "the device is bound to another account")

    def _ssl_request(self, payload):
        if self._token is None:
            raise _Expired()
        status, answer = self._ssl_post("/app?token=%s" % urllib.parse.quote(self._token), payload)
        if status in (401, 403) or (answer or {}).get("error_code") in (9999, -1501, protocol.CAM_SESSION_EXPIRED):
            raise _Expired()
        if status != 200 or answer is None:
            raise DriverError("protocol_error", "HTTP %s" % status)
        return answer

    # ---- the cam family over HTTPS (H200 hub, cameras) ------------------------------------------------------

    def _cam_post(self, path, payload, extra=None):
        """-> (HTTP status, the JSON answer or None)."""
        body = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
        status, answer, _ = self._post(path, body.encode("utf-8"), content_type="application/json; charset=UTF-8",
                                       https=True, extra=dict(CAM_HEADERS, **(extra or {})))
        try:
            found = json.loads(answer)
        except ValueError:
            return status, None
        return status, found if isinstance(found, dict) else None

    def _cam_login(self):
        """True when the device speaks the cam family and took a password; False when it does not speak it."""
        passwords = ([self.account[1]] if self.account and self.account[1] else []) \
            + [item for item in CAM_PASSWORDS if not self.account or item != self.account[1]]
        spoke = False
        for password in passwords:
            cnonce = os.urandom(8).hex().upper()
            status, first = self._cam_post("/", protocol.cam_login_first(cnonce))
            if status != 200 or first is None or type(first.get("error_code")) is not int:
                return spoke
            spoke = True
            data = ((first.get("result") or {}).get("data") or {}) if isinstance(first.get("result"), dict) else {}
            if first["error_code"] == protocol.CAM_SESSION_EXPIRED and data.get("encrypt_type") not in (None, ["3"]):
                # Older firmware: the password's md5, an unencrypted session.
                status, answer = self._cam_post("/", {"method": "login", "params": {
                    "hashed": True, "password": protocol.cam_password_hashes(password)[1], "username": protocol.CAM_USER}})
                stok = ((answer or {}).get("result") or {}).get("stok") if (answer or {}).get("error_code") == 0 else None
                if isinstance(stok, str):
                    self._cam = {"stok": stok, "key": None}
                    self.used_account = self.account if self.account and self.account[1] == password else None
                    return True
                continue
            if -40404 in (first["error_code"], data.get("code")):
                raise DriverError("auth_failed", "the device blocks logins for a while (too many tries)")
            if first["error_code"] != protocol.CAM_INVALID_NONCE or not isinstance(data.get("nonce"), str):
                continue
            nonce, proof = data["nonce"], data.get("device_confirm")
            for pwd_hash in protocol.cam_password_hashes(password):
                if proof != protocol.cam_device_proof(cnonce, nonce, pwd_hash):
                    continue
                status, second = self._cam_post("/", protocol.cam_login_second(cnonce, nonce, pwd_hash))
                result = (second or {}).get("result") or {}
                if (second or {}).get("error_code") != 0 or not isinstance(result.get("stok"), str):
                    raise DriverError("auth_failed", "the second login step was refused")
                self._cam = {"stok": result["stok"], "seq": int(result.get("start_seq") or 1), "cnonce": cnonce,
                             "hash": pwd_hash, "key": protocol.cam_key("lsk", cnonce, nonce, pwd_hash),
                             "iv": protocol.cam_key("ivb", cnonce, nonce, pwd_hash)}
                self.used_account = self.account if self.account and self.account[1] == password else None
                return True
        if spoke:
            raise DriverError("auth_failed", "the device is bound to another account")
        return False

    def _cam_request(self, payload):
        session = self._cam
        if session is None:
            raise _Expired()
        path = "/stok=%s/ds" % session["stok"]
        if session["key"] is None:
            status, answer = self._cam_post(path, payload)
        else:
            sealed = base64.b64encode(protocol.aes_cbc_encrypt(session["key"], session["iv"], json.dumps(
                payload, separators=(",", ":")).encode("utf-8"))).decode()
            body = json.dumps({"method": "securePassthrough", "params": {"request": sealed}}, separators=(",", ":"))
            seq = session["seq"]
            session["seq"] += 1
            status, outer = self._cam_post(path, body, {"Seq": str(seq), "Tapo_tag": protocol.cam_tag(
                body, session["cnonce"], session["hash"], seq)})
            if status == 401 or (outer or {}).get("error_code") == protocol.CAM_SESSION_EXPIRED:
                raise _Expired()
            if status != 200 or outer is None:
                raise DriverError("protocol_error", "HTTP %s" % status)
            response = ((outer.get("result") or {}).get("response")) if isinstance(outer.get("result"), dict) else None
            if not isinstance(response, str):
                return outer  # an error the device gave unencrypted
            try:
                answer = protocol._json(protocol.aes_cbc_decrypt(session["key"], session["iv"], base64.b64decode(response))
                                        .decode("utf-8", "replace"))
            except (ValueError, TypeError):
                raise DriverError("protocol_error", "the answer cannot be opened")
            return answer
        if status == 401 or (answer or {}).get("error_code") == protocol.CAM_SESSION_EXPIRED:
            raise _Expired()
        if status != 200 or answer is None:
            raise DriverError("protocol_error", "HTTP %s" % status)
        return answer

    # ---- XOR (legacy Kasa) ---------------------------------------------------------------------------------

    def _xor(self, payload):
        host = _split(self.ip, 80)[0]  # its own port (9999; a test's mock server another)
        try:
            with socket.create_connection((host, self.kasa_port), timeout=self.timeout) as sock:
                sock.sendall(protocol.iot_frame(payload))
                head = self._read(sock, 4)
                length = struct.unpack(">I", head)[0]
                if length > 1 << 20:
                    raise DriverError("protocol_error", "an answer too long")
                return protocol.iot_unframe(head + self._read(sock, length))
        except OSError as error:
            self._available = False
            raise DriverError("unreachable", str(error))

    @staticmethod
    def _read(sock, count):
        data = b""
        while len(data) < count:
            chunk = sock.recv(count - len(data))
            if not chunk:
                raise DriverError("unreachable", "the device closed the link")
            data += chunk
        return data


class _Expired(Exception):
    """The session is no longer taken: it is opened again once."""
