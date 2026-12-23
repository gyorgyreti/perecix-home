"""Xiaomi cameras: the link to one camera's two non-video paths. The video's own link is camera.py.

- **The Xiaomi cloud**, over HTTPS:
  - the account's login (with the e-mail or SMS code, and the captcha, Xiaomi may ask for);
  - the signed API calls: the device list, MIoT properties and actions when the camera does not answer locally,
    and the camera session's keys.
- **miIO** on the home network (UDP 54321): the camera's MIoT properties with its token, without the cloud.

`request(message)` answers what driver.py asks:

| message | answer |
|---|---|
| `{"login": {"username", "password", "code"?, "captcha"?, "pending"?}}` | `{"session": {...}}`, `{"verify": {"masked", "pending"}}` when Xiaomi sent a code, or `{"captcha": {"image", "pending"}}` when it wants a captcha's text first |
| `{"token_login": session}` | `{"session": {...}}` (from the kept pass token) |
| `{"cloud": path, "params", "session", "region", "host"?}` | `{"result": ...}` (`"host": "camera"`: the camera service, its event list: a signed GET, its "data") |
| `{"miio": method, "params", "token", "did"?}` | `{"result": ...}` |

`camera_address()` gives where the camera's CS2 link is, `(host, port)`.
"""

import base64
import hashlib
import json
import os
import random
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from drivers._core import tls
from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.xiaomi import protocol

TIMEOUT = 8
MIIO_TIMEOUT = 2.5
ACCOUNT = "https://account.xiaomi.com"
AGENT = "Android-7.1.1-1.0.0-ONEPLUS A3010-136-%s APP/xiaomi.smarthome APPV/62830"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _opener():
    return urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=tls.public_context()))


def _cookies(response):
    """{name: value} of a response's Set-Cookie headers; one it deletes (Max-Age 0 or less, e.g. an old passToken
    "EXPIRED") is left out, so it does not overwrite the good one a hop before gave."""
    found = {}
    for header in response.headers.get_all("Set-Cookie") or []:
        name, _, rest = header.partition("=")
        value, *attributes = [part.strip() for part in rest.split(";")]
        ages = [item.partition("=")[2].strip() for item in attributes if item.lower().startswith("max-age=")]
        if any(age.lstrip("-").isdigit() and int(age) <= 0 for age in ages):
            continue
        found[name.strip()] = value
    return found


class XiaomiConnection(Connection):
    def __init__(self, address, timeout=TIMEOUT, device_id=None):
        """address: the camera's IP (or "ip:port" of its CS2 link); device_id: the controller's own stable id
        towards Xiaomi (a device Xiaomi has seen asks for no new code)."""
        super().__init__()
        self.address = (address or "").strip()
        self.timeout = timeout
        self.device_id = device_id or "".join(random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(16))
        self._available = False
        self._miio_stamp = None   # (the camera's stamp, our clock then): miIO asks for its own clock
        self._miio_id = random.randint(1, 1000)

    # ---- the Connection --------------------------------------------------------------------------------------

    def connect(self):
        self._available = True

    def close(self):
        self._available = False

    @property
    def available(self):
        return self._available

    def camera_address(self):
        host, _, port = self.address.partition(":")
        return host, int(port) if port.isdigit() else protocol.CS2_PORT

    def request(self, message):
        try:
            if "login" in message:
                return self._login(**message["login"])
            if "token_login" in message:
                return {"session": self._token_login(message["token_login"])}
            if "cloud" in message:
                return {"result": self._cloud(message["cloud"], message.get("params") or {}, message["session"],
                                              message.get("region") or "de", message.get("host"))}
            if "miio" in message:
                return {"result": self._miio(message["miio"], message.get("params") or [], message["token"])}
            if "hello" in message:
                return {"did": self._hello()}
        except protocol.CloudRefused as refused:
            if refused.code in (2, 3, -6, 401):  # an expired or refused login
                raise DriverError("auth_failed", str(refused))
            if "no available vendor support" in refused.message:  # an old (legacy) camera: no MISS video keys
                raise DriverError("unsupported", "an old Xiaomi camera without MISS video (not supported yet)")
            raise DriverError("protocol_error", str(refused))
        except (ValueError, KeyError) as error:
            raise DriverError("protocol_error", str(error))
        raise DriverError("unsupported", "unknown request")

    # ---- HTTP ---------------------------------------------------------------------------------------------------

    def _http(self, url, form=None, cookies=None, headers=None):
        """-> (status, body bytes, {cookie: value}, response headers); no redirect is followed."""
        data = urllib.parse.urlencode(form).encode("ascii") if form is not None else None
        request = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
        request.add_header("User-Agent", AGENT % self.device_id)
        if data is not None:
            request.add_header("Content-Type", "application/x-www-form-urlencoded")
        if cookies:
            request.add_header("Cookie", "; ".join("%s=%s" % item for item in cookies.items()))
        for name, value in (headers or {}).items():
            request.add_header(name, value)
        try:
            response = _opener().open(request, timeout=self.timeout)
        except urllib.error.HTTPError as answer:  # a redirect (3xx, not followed) or an error page
            response = answer
        except (urllib.error.URLError, OSError) as error:
            raise DriverError("unreachable", "the Xiaomi cloud: %s" % error)
        with response:
            return response.status, response.read(), _cookies(response), response.headers

    # ---- the account ------------------------------------------------------------------------------------------

    def _login(self, username, password, code=None, pending=None, captcha=None):
        pending = pending or {}
        if captcha and pending.get("captcha_stage") == "verify":  # the code's sending wanted the captcha
            return self._send_ticket(pending, captcha)
        if code and pending.get("flag"):
            return self._verify(code, pending, username, password)
        _, body, _, _ = self._http("%s/pass/serviceLogin?_json=true&sid=%s" % (ACCOUNT, protocol.LOGIN_SID),
                                   cookies={"deviceId": self.device_id, "sdkVersion": "3.9"})
        first = protocol.login_answer(body)
        form = {"_json": "true", "hash": protocol.password_hash(password), "sid": first.get("sid") or protocol.LOGIN_SID,
                "callback": first.get("callback") or "", "_sign": first.get("_sign") or "", "qs": first.get("qs") or "",
                "user": username}
        cookies = {"deviceId": self.device_id, "sdkVersion": "3.9"}
        if captcha and pending.get("captcha_stage") == "login":  # the login again, with the captcha's text
            form["captCode"] = captcha
            cookies["ick"] = pending.get("ick", "")
        _, body, _, _ = self._http("%s/pass/serviceLoginAuth2" % ACCOUNT, form, cookies=cookies)
        answer = protocol.login_answer(body)
        if answer.get("captchaUrl") or answer.get("captchaURL"):
            return self._captcha(answer.get("captchaUrl") or answer.get("captchaURL"), {"captcha_stage": "login"})
        if answer.get("notificationUrl"):
            return self._ask_code(answer["notificationUrl"])
        if not answer.get("location") or answer.get("code", 0) not in (0, None):
            raise DriverError("auth_failed", "the account was not accepted (%s)" % answer.get("desc", answer.get("code")))
        session = {"user_id": str(answer.get("userId") or ""), "pass_token": answer.get("passToken") or "",
                   "ssecurity": answer.get("ssecurity") or ""}
        return {"session": self._finish(answer["location"], session)}

    def _ask_code(self, notification):
        """Xiaomi wants to check it is the owner: it sends a code by e-mail or SMS. -> {"verify": ...}"""
        listing = notification.replace("/fe/service/identity/authStart", "/identity/list")
        _, body, cookies, _ = self._http(listing, cookies={"deviceId": self.device_id})
        flag = protocol.login_answer(body).get("flag")
        if flag not in (4, 8):
            raise DriverError("auth_failed", "Xiaomi asks for a check this driver cannot do (%s)" % flag)
        return self._send_ticket({"flag": flag, "identity_session": cookies.get("identity_session", "")})

    def _send_ticket(self, pending, captcha=""):
        """Xiaomi sends the code (by e-mail or SMS); with the captcha's text when it asked for one first."""
        flag, session_cookie = pending["flag"], pending.get("identity_session", "")
        name = "Phone" if flag == 4 else "Email"
        _, body, _, _ = self._http("%s/identity/auth/verify%s?_flag=%d&_json=true" % (ACCOUNT, name, flag),
                                   cookies={"identity_session": session_cookie})
        masked = protocol.login_answer(body)
        masked = masked.get("maskedPhone") or masked.get("maskedEmail") or ""
        cookies = {"identity_session": session_cookie, **({"ick": pending.get("ick", "")} if captcha else {})}
        _, body, _, _ = self._http("%s/identity/auth/send%sTicket" % (ACCOUNT, name),
                                   {"_json": "true", "icode": captcha, "retry": "0"}, cookies=cookies)
        sent = protocol.login_answer(body)
        if sent.get("captchaUrl") or sent.get("captchaURL"):
            return self._captcha(sent.get("captchaUrl") or sent.get("captchaURL"),
                                 {"captcha_stage": "verify", "flag": flag, "identity_session": session_cookie})
        if sent.get("code", 0) != 0:
            raise DriverError("auth_failed", "Xiaomi did not send the code (%s)" % sent.get("code"))
        return {"verify": {"masked": masked, "pending": {"flag": flag, "identity_session": session_cookie}}}

    def _captcha(self, url, pending):
        """Xiaomi wants a captcha: its picture (and the cookie its answer goes with). -> {"captcha": ...}"""
        _, image, cookies, headers = self._http(urllib.parse.urljoin(ACCOUNT + "/", url))
        if not image or len(image) > 200_000:
            raise DriverError("captcha_needed", "Xiaomi asks for a captcha (no picture)")
        kind = (headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
        return {"captcha": {"image": "data:%s;base64,%s" % (kind, base64.b64encode(image).decode("ascii")),
                            "pending": {**pending, "ick": cookies.get("ick", "")}}}

    def _verify(self, code, pending, username, password):
        name = "Phone" if pending.get("flag") == 4 else "Email"
        query = urllib.parse.urlencode({"_flag": pending.get("flag"), "ticket": code, "trust": "true", "_json": "true"})
        _, body, _, _ = self._http("%s/identity/auth/verify%s?%s" % (ACCOUNT, name, query), {"_json": "true"},
                                   cookies={"identity_session": pending.get("identity_session", "")})
        answer = protocol.login_answer(body)
        if not answer.get("location"):
            raise DriverError("verify_code", "the code was not accepted")
        session = self._finish(answer["location"], {"user_id": "", "pass_token": "", "ssecurity": ""}, partial=True)
        if session.get("service_token") and session.get("ssecurity") and session.get("user_id"):
            return {"session": session}
        if session.get("pass_token") and session.get("user_id"):
            return {"session": self._token_login(session)}
        return self._login(username, password)  # trusted now: the password alone lets it in

    def _finish(self, location, session, partial=False):
        """Follows the login's redirects and collects what they set: the service token, the pass token, the user,
        ssecurity (a header). A confirmation page Xiaomi may stop on (its `skipUrl`) is followed once."""
        skipped = False
        for _ in range(10):
            status, _, cookies, headers = self._http(location)
            session["user_id"] = cookies.get("userId") or session.get("user_id", "")
            session["c_user_id"] = cookies.get("cUserId") or session.get("c_user_id", "")
            session["pass_token"] = cookies.get("passToken") or session.get("pass_token", "")
            session["service_token"] = cookies.get("serviceToken") or session.get("service_token", "")
            pragma = headers.get("Extension-Pragma")
            if pragma:
                try:
                    session["ssecurity"] = json.loads(pragma).get("ssecurity") or session.get("ssecurity", "")
                except ValueError:
                    pass
            next_location = headers.get("Location")
            if status in (301, 302, 303, 307, 308) and next_location:
                location = urllib.parse.urljoin(location, next_location)
                continue
            skip = urllib.parse.parse_qs(urllib.parse.urlparse(location).query).get("skipUrl")
            if skip and not skipped:
                skipped, location = True, urllib.parse.urljoin(location, skip[0])
                continue
            break
        if not partial and not (session.get("service_token") and session.get("ssecurity") and session.get("user_id")):
            raise DriverError("auth_failed", "the login gave no service token, ssecurity or user")
        return session

    def _token_login(self, session):
        _, body, _, _ = self._http("%s/pass/serviceLogin?_json=true&sid=%s" % (ACCOUNT, protocol.LOGIN_SID),
                                   cookies={"userId": session["user_id"], "passToken": session["pass_token"],
                                            "deviceId": self.device_id})
        answer = protocol.login_answer(body)
        if not answer.get("location"):
            raise DriverError("auth_failed", "the kept login is no longer accepted")
        # Its ssecurity may come only in a redirect's header (_finish takes it from there).
        fresh = {"user_id": session["user_id"], "pass_token": answer.get("passToken") or session["pass_token"],
                 "ssecurity": answer.get("ssecurity") or ""}
        return self._finish(answer["location"], fresh)

    def _cloud(self, path, params, session, region, host=None):
        ssecurity = base64.b64decode(session["ssecurity"])
        camera = host == "camera"  # the camera service (its event list): a GET with the fields in its query
        fields, key = protocol.signed_request(path, params, ssecurity, method="GET" if camera else "POST")
        cookies = {"userId": session["user_id"], "cUserId": session.get("c_user_id") or "",
                   "serviceToken": session["service_token"], "yetAnotherServiceToken": session["service_token"],
                   "locale": "en_GB", "channel": "MI_APP_STORE"}
        url = protocol.camera_api_base(region) + path + "?" + urllib.parse.urlencode(fields) if camera \
            else protocol.api_base(region) + path
        status, body, _, _ = self._http(url, None if camera else fields, cookies,
                                        {"x-xiaomi-protocal-flag-cli": "PROTOCAL-HTTP2", "MIOT-ENCRYPT-ALGORITHM": "ENCRYPT-RC4"})
        if status == 401:
            raise DriverError("auth_failed", "the Xiaomi cloud wants a new login")
        if status != 200:
            raise DriverError("protocol_error", "the Xiaomi cloud answered %d" % status)
        return protocol.open_answer(body, key, "data" if camera else "result")

    # ---- miIO ---------------------------------------------------------------------------------------------------

    def _hello(self):
        """The device id of what answers miIO's hello at the address (no token needed) -> its did as a string."""
        host, _ = self.camera_address()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.settimeout(MIIO_TIMEOUT)
            try:
                udp.sendto(protocol.HELLO, (host, protocol.MIIO_PORT))
                answer = udp.recvfrom(1024)[0]
            except socket.timeout:
                raise DriverError("timeout", "nothing answered miIO's hello")
            except OSError as error:
                raise DriverError("unreachable", str(error))
        if not protocol.is_hello_answer(answer):
            raise DriverError("protocol_error", "not a miIO hello answer")
        return str(protocol.hello_did(answer))

    def _miio(self, method, params, token_hex):
        token = bytes.fromhex(token_hex)
        host, _ = self.camera_address()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.settimeout(MIIO_TIMEOUT)
            try:
                if self._miio_stamp is None or time.monotonic() - self._miio_stamp[2] > 120:
                    udp.sendto(protocol.HELLO, (host, protocol.MIIO_PORT))
                    hello = udp.recvfrom(1024)[0]
                    self._miio_stamp = (protocol.hello_did(hello), protocol.hello_stamp(hello), time.monotonic())
                did, stamp, then = self._miio_stamp
                self._miio_id = self._miio_id % 9999 + 1
                udp.sendto(protocol.miio_packet(token, did, stamp + int(time.monotonic() - then) + 1,
                                                protocol.miio_call(self._miio_id, method, params)), (host, protocol.MIIO_PORT))
                answer = protocol.miio_open(token, udp.recvfrom(4096)[0])
            except socket.timeout:
                self._miio_stamp = None
                raise DriverError("timeout", "the camera did not answer on miIO")
            except OSError as error:
                raise DriverError("unreachable", str(error))
        if "error" in answer:
            raise DriverError("protocol_error", "miIO: %s" % answer["error"])
        return answer.get("result")


def controller_id(data_dir):
    """The controller's own id towards Xiaomi (kept, so a trusted login stays trusted)."""
    path = os.path.join(data_dir, "xiaomi-device-id") if data_dir else None
    if path and os.path.exists(path):
        with open(path, encoding="ascii") as source:
            value = source.read().strip()
            if len(value) == 16:
                return value
    value = hashlib.sha256(os.urandom(16)).hexdigest()[:16].upper()
    if path:
        with open(path, "w", encoding="ascii") as target:
            target.write(value)
    return value
