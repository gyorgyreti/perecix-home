"""TP-Link Tapo and Kasa: the protocol only (bytes, messages, encodings, the devices' own JSON), pure and testable.

Two families of devices speak two kinds of JSON:

- "smart" (every Tapo device and the newer Kasa models): {"method": ..., "params": ...} -> {"error_code": 0,
  "result": ...}; several at once in a "multipleRequest". A power strip reaches its sockets with "control_child".
  What a device can do is in its "component_nego" list (energy_monitoring, auto_off, led, power_protection...).
- "iot" (the older Kasa models: HS, KP, KL): {"system": {"get_sysinfo": {}}} -> the same shape back with the answers;
  a power strip's outlet is addressed with "context": {"child_ids": [...]}.

Three ways the JSON travels (connection.py speaks them, the pieces are here):

- XOR (iot, TCP 9999): every byte XOR-ed with the previous encrypted byte (the first with 171), a 4-byte length
  first. The discovery on UDP 9999 the same without the length.
- KLAP (smart, and iot on newer Kasa firmware; HTTP POST /app/...): a two-step handshake proves that both sides know
  the account's hash. handshake1 sends 16 random bytes, the device answers with its own 16 and a proof; handshake2
  sends ours. v2 (Tapo): hash = sha256(sha1(user) + sha1(password)), the device's proof sha256(local + remote + hash),
  ours sha256(remote + local + hash). v1 (older Kasa KLAP): hash = md5(md5(user) + md5(password)), proofs
  sha256(local + hash) and sha256(remote + hash). Then AES-128-CBC with keys from the seeds (KlapCipher), a signed
  32-bit sequence number per request (POST /app/request?seq=N), the body signed with sha256.
- AES "securePassthrough" (older Tapo firmware; HTTP POST /app): our RSA public key in "handshake", the answer is a
  32-byte AES key and IV encrypted with it; "login_device" with the account gives a token (?token=...); every
  request is {"method": "securePassthrough", "params": {"request": base64(AES-CBC(json))}}.
- "cam" over HTTPS (the H200 hub, the cameras and doorbells; port 443, the device's own certificate): a login in two
  steps with our nonce (cnonce) and the account's password hash (sha256, on older firmware md5, in upper-case hex):
  the device's nonce and its proof first (error -40413), then our proof (digest_passwd) gives a session (stok) and a
  sequence number; the keys come from both nonces and the hash (cam_key). Every request then goes to
  /stok=<stok>/ds as a securePassthrough with a Seq and a Tapo_tag header (cam_tag). The JSON is the "cam" kind:
  {"method": "getDeviceInfo", "params": {"device_info": {"name": [...]}}} inside a multipleRequest; a hub's sensor
  is reached with controlChild and answers in the smart kind.

The account is the maker's (TP-Link ID): the e-mail address and password of the Tapo or Kasa app. A device never
bound to an account answers to a default one (DEFAULT_ACCOUNTS).

normalise_smart / normalise_iot turn a device's answers into one view; channels() makes the channels from it and
calls_for() the requests of a command, so the driver does the same for both families.
"""

import base64
import colorsys
import hashlib
import json
import re
import struct
import time
import zlib

from drivers._core.errors import DriverError

KASA_PORT = 9999
TAPO_DISCOVERY_PORT = 20002
DEVICE_CHANNEL = 99  # the device's own diagnostics and settings (signal, cloud, LED, firmware, restart)
XOR_START = 171
# Unbound devices (never added to an account, or set up offline) answer to one of these (as the makers' apps try them).
DEFAULT_ACCOUNTS = (("", ""), ("kasa@tp-link.net", "kasaSetup"), ("test@tp-link.net", "test"))
MAX_ACCOUNT = 200  # the stored account (JSON) at most, as a device record's key

# ---- the account ---------------------------------------------------------------------------------------------


def account_from(key):
    """A stored key -> (username, password), or None when there is none. The key is the JSON the add-device dialog
    sends ({"username", "password"}), kept on the controller only."""
    if not isinstance(key, str) or not key:
        return None
    try:
        value = json.loads(key)
    except ValueError:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("username"), str) or not isinstance(value.get("password"), str):
        return None
    return value["username"], value["password"]


def account_key(username, password):
    """(username, password) -> the key stored with a device (JSON); ValueError when too long."""
    key = json.dumps({"username": username, "password": password}, separators=(",", ":"))
    if len(key) > MAX_ACCOUNT:
        raise ValueError("the account is too long")
    return key


# ---- XOR (iot) -----------------------------------------------------------------------------------------------


def xor_encrypt(text):
    key, out = XOR_START, bytearray()
    for char in text.encode("utf-8"):
        key ^= char
        out.append(key)
    return bytes(out)


def xor_decrypt(data):
    key, out = XOR_START, bytearray()
    for byte in data:
        out.append(key ^ byte)
        key = byte
    return out.decode("utf-8", "replace")


def iot_frame(payload):
    """An iot request for TCP 9999: its length (4 bytes, big-endian), then the XOR-ed JSON."""
    data = xor_encrypt(json.dumps(payload, separators=(",", ":")))
    return struct.pack(">I", len(data)) + data


def iot_unframe(data):
    """A whole TCP 9999 answer (length + XOR-ed JSON) -> its JSON."""
    if len(data) < 4 or struct.unpack(">I", data[:4])[0] != len(data) - 4:
        raise DriverError("protocol_error", "not a whole answer")
    return _json(xor_decrypt(data[4:]))


def _json(text):
    try:
        value = json.loads(text)
    except ValueError:
        raise DriverError("protocol_error", "not JSON")
    if not isinstance(value, dict):
        raise DriverError("protocol_error", "not a JSON object")
    return value


# ---- KLAP ----------------------------------------------------------------------------------------------------


def _sha256(*parts):
    return hashlib.sha256(b"".join(parts)).digest()


def klap_hash(username, password, version):
    """The account's hash both sides prove they know (v2: Tapo, v1: the older Kasa KLAP firmware)."""
    user, secret = username.encode("utf-8"), password.encode("utf-8")
    if version == 1:
        return hashlib.md5(hashlib.md5(user).digest() + hashlib.md5(secret).digest()).digest()
    return _sha256(hashlib.sha1(user).digest(), hashlib.sha1(secret).digest())


def klap_device_proof(local, remote, auth, version):
    """What handshake1's answer carries after the device's seed (it knows the same account)."""
    return _sha256(local, auth) if version == 1 else _sha256(local, remote, auth)


def klap_our_proof(local, remote, auth, version):
    """What handshake2 sends (we know the account too)."""
    return _sha256(remote, auth) if version == 1 else _sha256(remote, local, auth)


def _aes():
    # Imported where it is used: the editor runs the driver in the browser, without the package.
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    return padding, Cipher, algorithms, modes


def aes_cbc_encrypt(key, iv, data):
    padding, Cipher, algorithms, modes = _aes()
    padder = padding.PKCS7(128).padder()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return encryptor.update(padder.update(data) + padder.finalize()) + encryptor.finalize()


def aes_cbc_decrypt(key, iv, data):
    padding, Cipher, algorithms, modes = _aes()
    if not data or len(data) % 16:
        raise DriverError("protocol_error", "not whole AES blocks")
    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    unpadder = padding.PKCS7(128).unpadder()
    try:
        return unpadder.update(decryptor.update(data) + decryptor.finalize()) + unpadder.finalize()
    except ValueError:
        raise DriverError("protocol_error", "bad padding (a wrong key?)")


class KlapCipher:
    """The session after a KLAP handshake: AES-128-CBC, the IV ending in the request's sequence number."""

    def __init__(self, local, remote, auth):
        self.key = _sha256(b"lsk", local, remote, auth)[:16]
        full = _sha256(b"iv", local, remote, auth)
        self.iv = full[:12]
        self.seq = struct.unpack(">i", full[-4:])[0]
        self.sig = _sha256(b"ldk", local, remote, auth)[:28]

    def _iv(self, seq):
        return self.iv + struct.pack(">i", seq)

    def encrypt(self, data):
        """-> (sequence number, body: signature + ciphertext) of the next request."""
        self.seq = self.seq + 1 if self.seq < 2 ** 31 - 1 else -2 ** 31
        sealed = aes_cbc_encrypt(self.key, self._iv(self.seq), data)
        return self.seq, _sha256(self.sig, struct.pack(">i", self.seq), sealed) + sealed

    def decrypt(self, seq, body):
        if len(body) < 48:
            raise DriverError("protocol_error", "a short KLAP answer")
        if _sha256(self.sig, struct.pack(">i", seq), body[32:]) != body[:32]:
            raise DriverError("protocol_error", "the answer's signature does not fit")
        return aes_cbc_decrypt(self.key, self._iv(seq), body[32:])

    def seal_answer(self, seq, data):
        """The device's side (the mock server): its answer to request `seq`."""
        sealed = aes_cbc_encrypt(self.key, self._iv(seq), data)
        return _sha256(self.sig, struct.pack(">i", seq), sealed) + sealed

    def open_request(self, seq, body):
        """The device's side: a request's JSON (its signature checked)."""
        return self.decrypt(seq, body)


# ---- securePassthrough (older Tapo firmware) ----------------------------------------------------------------


def passthrough_login(username, password):
    """login_device's params: the user as base64 of its sha1 in hex, the password as base64."""
    return {"username": base64.b64encode(hashlib.sha1(username.encode("utf-8")).hexdigest().encode()).decode(),
            "password": base64.b64encode(password.encode("utf-8")).decode()}


def passthrough_seal(key, iv, payload):
    return base64.b64encode(aes_cbc_encrypt(key, iv, json.dumps(payload, separators=(",", ":")).encode("utf-8"))).decode()


def passthrough_open(key, iv, text):
    try:
        data = base64.b64decode(text)
    except (ValueError, TypeError):
        raise DriverError("protocol_error", "not base64")
    return _json(aes_cbc_decrypt(key, iv, data).decode("utf-8", "replace"))


# ---- the cam family over HTTPS (the H200 hub, cameras, doorbells) -------------------------------------------

CAM_PORT = 443
VACUUM_PORT = 4433  # the robot vacuums: KLAP or their older login, over HTTPS


def vacuum_login(username, password):
    """The robot vacuums' older login: the e-mail as it is, the password's md5 (upper-case hex)."""
    return {"username": username, "password": hashlib.md5(password.encode("utf-8")).hexdigest().upper()}

CAM_USER = "admin"  # the cam family's user on the device; the password is the TP-Link ID's
CAM_INVALID_NONCE = -40413   # the first login step's answer: the device's nonce and proof in it
CAM_SESSION_EXPIRED = -40401


def _hex(*parts):
    return hashlib.sha256(b"".join(parts)).hexdigest().upper()


def cam_password_hashes(password):
    """The password's hashes a device may use: sha256 (newer firmware), md5 (older); upper-case hex."""
    return [_hex(password.encode("utf-8")), hashlib.md5(password.encode("utf-8")).hexdigest().upper()]


def cam_login_first(cnonce, username=CAM_USER):
    return {"method": "login", "params": {"cnonce": cnonce, "encrypt_type": "3", "username": username}}


def cam_device_proof(cnonce, nonce, pwd_hash):
    """What the device answers the first step with when it knows the same password."""
    return _hex(cnonce.encode(), pwd_hash.encode(), nonce.encode()) + nonce + cnonce


def cam_login_second(cnonce, nonce, pwd_hash, username=CAM_USER):
    digest = _hex(pwd_hash.encode(), cnonce.encode(), nonce.encode()) + cnonce + nonce
    return {"method": "login", "params": {"cnonce": cnonce, "encrypt_type": "3", "digest_passwd": digest,
                                          "username": username}}


def cam_key(kind, cnonce, nonce, pwd_hash):
    """The session's AES key ("lsk") or IV ("ivb"): 16 bytes."""
    inner = _hex(cnonce.encode(), pwd_hash.encode(), nonce.encode())
    return hashlib.sha256(kind.encode() + cnonce.encode() + nonce.encode() + inner.encode()).digest()[:16]


def cam_tag(body, cnonce, pwd_hash, seq):
    """The Tapo_tag header of one request (its body as sent, and its sequence number)."""
    return _hex(_hex(pwd_hash.encode(), cnonce.encode()).encode(), body.encode(), str(seq).encode())


def cam_multi(requests):
    """[(method, params)] -> one cam multipleRequest."""
    return {"method": "multipleRequest", "params": {"requests": [{"method": method, "params": params or {}}
                                                                 for method, params in requests]}}


def cam_child(child, method, params=None):
    """A request to a hub's child (a sensor) through the cam family's controlChild (its inner request is smart)."""
    return ("controlChild", {"childControl": {"device_id": child, "request_data": {
        "method": method, **({"params": params} if params is not None else {})}}})


def cam_child_result(result):
    inner = (result or {}).get("response_data")
    if isinstance(inner, dict) and "error_code" in inner:
        return smart_result(inner, "controlChild")
    return inner if isinstance(inner, dict) else {}


# What an H200 hub is read for (a multipleRequest).
HUB_CAM_READS = (("getDeviceInfo", {"device_info": {"name": ["basic_info"]}}), ("getSirenConfig", {"siren": {}}),
                 ("getSirenStatus", {"siren": {}}), ("getSirenTypeList", {"siren": {}}), ("getLedStatus", {"led": {"name": ["config"]}}),
                 ("getChildDeviceList", {"childControl": {"start_index": 0}}),
                 ("getChildDeviceComponentList", {"childControl": {"start_index": 0}}))
# A cam hub's siren volume is 1-10; ours mute/low/normal/high (mute it has not).
CAM_VOLUMES = {"low": "3", "normal": "6", "high": "10"}


def cam_volume(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return "low" if number <= 3 else "normal" if number <= 7 else "high"


def cam_hub_reads(answers):
    """An H200's cam answers -> the smart reads normalise_smart takes (one hub code for both)."""
    def part(method, key):
        answer = answers.get(method)
        return answer.get(key) if isinstance(answer, dict) and isinstance(answer.get(key), dict) else {}

    basic = (part("getDeviceInfo", "device_info") or {}).get("basic_info") or {}
    siren = part("getSirenConfig", "siren")
    status = answers.get("getSirenStatus") if isinstance(answers.get("getSirenStatus"), dict) else {}
    led = (part("getLedStatus", "led") or {}).get("config") or {}
    info = {"type": basic.get("device_type") or "SMART.TAPOHUB", "model": basic.get("device_model"),
            "fw_ver": basic.get("sw_version"), "hw_ver": basic.get("hw_version"), "mac": basic.get("mac"),
            "nickname": base64.b64encode(str(basic.get("device_alias") or "").encode("utf-8")).decode() or None,
            "in_alarm": (status.get("siren") or status).get("status") not in (None, "off")}
    reads = {"get_device_info": info,
             "get_alarm_configure": {"type": siren.get("siren_type"), "volume": cam_volume(siren.get("volume")),
                                     "volumes": list(CAM_VOLUMES), "duration": siren.get("duration")},
             "get_support_alarm_type_list": {"alarm_type_list": (answers.get("getSirenTypeList") or {}).get("siren_type_list") or []}}
    if led.get("enabled") in ("on", "off"):
        reads["get_led_info"] = {"led_rule": "always" if led["enabled"] == "on" else "never"}
    children = answers.get("getChildDeviceList")
    if isinstance(children, dict):
        reads["get_child_device_list"] = children
    listed = answers.get("getChildDeviceComponentList")
    if isinstance(listed, dict):
        reads["get_child_device_component_list"] = listed
    return reads


def cam_calls(method, params):
    """A hub's smart call (calls_for) -> the cam family's: (method, params), or None when it has none."""
    params = params or {}
    if method == "play_alarm":
        return "setSirenStatus", {"siren": {"status": "on"}}
    if method == "stop_alarm":
        return "setSirenStatus", {"siren": {"status": "off"}}
    if method == "set_alarm_configure":
        if params.get("volume") not in CAM_VOLUMES:
            return None
        return "setSirenConfig", {"siren": {"siren_type": params.get("type"), "volume": CAM_VOLUMES[params["volume"]],
                                            "duration": params.get("duration")}}
    if method == "device_reboot":
        return "rebootDevice", {"system": {"reboot": "null"}}
    if method == "set_detection":
        return detection_call(params.get("index", 0), bool(params.get("on")))
    if method == "set_led_info":
        return "setLedStatus", {"led": {"config": {"enabled": "on" if params.get("led_rule") != "never" else "off"}}}
    return None


# ---- a Tapo camera (the cam family) ----------------------------------------------------------------------------

# Read first (and again every COMPONENTS_SECONDS): what it is and what it can do.
CAM_FIRST_READS = (("getDeviceInfo", {"device_info": {"name": ["basic_info"]}}),
                   ("getAppComponentList", {"app_component": {"name": "app_component_list"}}))
# Its detections besides motion: (component, getter's middle, module, section, label, our event).
DETECTIONS = (("personDetection", "PersonDetection", "people_detection", "detection", "Person detection", "person"),
              ("petDetection", "PetDetection", "pet_detection", "detection", "Pet detection", "animal"),
              ("vehicleDetection", "VehicleDetection", "vehicle_detection", "detection", "Vehicle detection", "vehicle"),
              ("barkDetection", "BarkDetection", "bark_detection", "detection", "Bark detection", "bark"),
              ("meowDetection", "MeowDetection", "meow_detection", "detection", "Meow detection", "animal"),
              ("glassDetection", "GlassDetection", "glass_detection", "detection", "Glass break detection", "glass_break"),
              ("babyCryDetection", "BCD", "sound_detection", "bcd", "Baby cry detection", "cry"),
              ("tamperDetection", "TamperDetection", "tamper_detection", "tamper_det", "Tamper detection", "tamper"),
              ("linecrossingDetection", "LinecrossingDetection", "linecrossing_detection", "detection",
               "Line crossing detection", "line_cross"))
# last_alarm_type -> our event (only "motion" is seen so far; the others as their detections are named).
ALARM_EVENTS = {"motion": "motion", "people": "person", "person": "person", "pet": "animal", "vehicle": "vehicle",
                "bark": "bark", "meow": "animal", "glass": "glass_break", "babycry": "cry", "bcd": "cry",
                "tamper": "tamper", "linecrossing": "line_cross", "ring": "doorbell", "doorbell": "doorbell"}
CAMERA_STEP = 180   # a relative move of 1.0 (the whole span) in the camera's motor steps
# One arrow's turn in degrees (TAPO-59): kept by the controller (the camera knows none; python-kasa's defaults).
PAN_STEP, TILT_STEP, MAX_PAN_STEP, MAX_TILT_STEP = 30, 10, 180, 90
RTSP_PORT = 554     # its video: stream1 (HD), stream2 (SD), with the camera account (not the TP-Link ID)
MAX_PRESET_NAME = 30


def cam_components(answers):
    """The first reads -> {component: version, "_type": its device type}."""
    basic = ((answers.get("getDeviceInfo") or {}).get("device_info") or {}).get("basic_info") or {} \
        if isinstance(answers.get("getDeviceInfo"), dict) else {}
    listed = ((answers.get("getAppComponentList") or {}).get("app_component") or {}).get("app_component_list") \
        if isinstance(answers.get("getAppComponentList"), dict) else None
    found = {item["name"]: item.get("version", 1) for item in listed or []
             if isinstance(item, dict) and isinstance(item.get("name"), str)}
    found["_type"] = str(basic.get("device_type") or "")
    return found


def cam_is_camera(found):
    """A camera or doorbell (not the H200 hub)."""
    return bool(found.get("_type")) and not found["_type"].endswith("HUB")


def camera_reads(found):
    """What a camera is read for (one multipleRequest)."""
    reads = [("getDeviceInfo", {"device_info": {"name": ["basic_info"]}})]
    if "lensMask" in found:
        reads.append(("getLensMaskConfig", {"lens_mask": {"name": ["lens_mask_info"]}}))
    if "detection" in found:
        reads += [("getDetectionConfig", {"motion_detection": {"name": ["motion_det"]}}),
                  ("getLastAlarmInfo", {"system": {"name": ["last_alarm_info"]}})]
    for component, getter, module, section, _, _ in DETECTIONS:
        if component in found:
            reads.append(("get%sConfig" % getter, {module: {"name": [section]}}))
    if "ptz" in found:
        reads.append(("getPresetConfig", {"preset": {"name": ["preset"]}}))
    if "led" in found:
        reads.append(("getLedStatus", {"led": {"name": ["config"]}}))
    if "siren" in found:
        reads += [("getSirenConfig", {"siren": {}}), ("getSirenStatus", {"siren": {}}), ("getSirenTypeList", {"siren": {}})]
    return tuple(reads)


def _part(answers, method, module, section):
    answer = answers.get(method)
    value = ((answer.get(module) or {}).get(section)) if isinstance(answer, dict) and isinstance(answer.get(module), dict) else None
    return value if isinstance(value, dict) else {}


def _on(value):
    return value == "on" if value in ("on", "off") else None


def normalise_camera(answers, found):
    """A camera's cam answers -> its view (the smart view's fields, and "camera"; "alarm" with a siren)."""
    reads = cam_hub_reads(answers)
    if "led" not in found:
        reads.pop("get_led_info", None)
    view = normalise_smart(reads, {})
    basic = _part(answers, "getDeviceInfo", "device_info", "basic_info")
    detections = []
    for index, (component, getter, module, section, label, event) in enumerate(DETECTIONS, 1):
        if component in found:
            detections.append({"index": index, "label": label, "event": event,
                               "on": _on(_part(answers, "get%sConfig" % getter, module, section).get("enabled"))})
    last = _part(answers, "getLastAlarmInfo", "system", "last_alarm_info")
    try:
        alarm_at = int(last.get("last_alarm_time")) or None
    except (TypeError, ValueError):
        alarm_at = None
    preset = _part(answers, "getPresetConfig", "preset", "preset")
    ids, names = preset.get("id"), preset.get("name")
    presets = [(str(ident), str(name)[:80]) for ident, name in zip(ids, names)] \
        if isinstance(ids, list) and isinstance(names, list) else []
    doorbell = "DOORBELL" in found.get("_type", "")
    events = ["motion"] + [item["event"] for item in detections]
    if doorbell:
        events.append("doorbell")
    battery = basic.get("battery_percent") if "battery" in found else None
    view.update(kind="camera", cam=True, doorbell=doorbell, alias=view.get("alias"), camera={
        "privacy": _on(_part(answers, "getLensMaskConfig", "lens_mask", "lens_mask_info").get("enabled"))
        if "lensMask" in found else None,
        "motion": _on(_part(answers, "getDetectionConfig", "motion_detection", "motion_det").get("enabled"))
        if "detection" in found else None,
        "detections": detections, "alarm_at": alarm_at,
        "alarm_event": ALARM_EVENTS.get(str(last.get("last_alarm_type") or "").lower(), "motion"),
        "ptz": "ptz" in found, "presets": presets,
        "battery": int(battery) if type(battery) in (int, float) or isinstance(battery, str) and battery.isdigit() else None,
        "events": list(dict.fromkeys(events))})
    if "siren" in found:
        view["alarm"] = _alarm(reads["get_device_info"], reads)
    return view


def detection_call(index, on):
    """A detection switched (DETECTIONS[index - 1]; 0: motion) -> (method, params)."""
    if index == 0:
        return "setDetectionConfig", {"motion_detection": {"motion_det": {"enabled": "on" if on else "off"}}}
    _, getter, module, section, _, _ = DETECTIONS[index - 1]
    return "set%sConfig" % getter, {module: {section: {"enabled": "on" if on else "off"}}}


def lens_mask_call(on):
    return "setLensMaskConfig", {"lens_mask": {"lens_mask_info": {"enabled": "on" if on else "off"}}}


def ptz_move(pan, tilt):
    """A relative step (-1..1 each way) -> the single "do" request that moves the motor."""
    return {"method": "do", "motor": {"move": {"x_coord": str(int(round(pan * CAMERA_STEP))),
                                               "y_coord": str(int(round(tilt * CAMERA_STEP)))}}}


def preset_call(action, value):
    if action == "goto_preset":
        return "motorMoveToPreset", {"preset": {"goto_preset": {"id": str(value)}}}
    if action == "save_preset":
        return "addMotorPostion", {"preset": {"set_preset": {"name": str(value)[:MAX_PRESET_NAME], "save_ptz": "1"}}}
    return "deletePreset", {"preset": {"remove_preset": {"id": [str(value)]}}}


def rtsp_url(ip, sub=False):
    return "rtsp://%s:%d/%s" % (ip, RTSP_PORT, "stream2" if sub else "stream1")


def _camera_items(view, camera):
    """Its channel: the camera (its state filled by the driver: `camera` = {"supported", "state", "events"}), its
    events, pan/tilt with presets, the battery, the detections (motion is the camera's own switch)."""
    own = view["camera"]
    items = [({"type": "camera", "device_class": "doorbell" if view.get("doorbell") else "camera",
               "supported": camera["supported"], "streams": {"main": "HD", "sub": "SD"}, "mode": "video",
               "events": own["events"], **({"note": camera["note"]} if camera.get("note") else {})},
              camera["state"], {"op": "camera"}),
             ({"type": "event", "label": "Camera events", "events": own["events"]}, camera["events"], {"op": None})]
    if own["ptz"]:
        ids = [ident for ident, _ in own["presets"]]
        steps = camera.get("steps") or {"pan": PAN_STEP, "tilt": TILT_STEP}
        items.append(({"type": "ptz", "supported": ["relative", "pan", "tilt", "presets"], "presets": ids,
                       "preset_titles": {ident: name or ident for ident, name in own["presets"]},
                       # one arrow's step (TAPO-59): its degrees as a relative move (1.0 = CAMERA_STEP)
                       "steps": {axis: round(degrees / CAMERA_STEP, 4) for axis, degrees in steps.items()}},
                      {"preset": None, "pan": None, "tilt": None, "zoom": None, "patrol": None, "tracking": None}, {"op": "ptz"}))
        for instance, axis, label, top in ((20, "pan", "Pan step", MAX_PAN_STEP), (21, "tilt", "Tilt step", MAX_TILT_STEP)):
            items.append(({"type": "number", "instance": instance, "category": "config", "label": label, "unit": "°",
                           "min": 1, "max": top, "step": 1, "access": ["read", "write"]},
                          {"value": steps[axis]}, {"op": "ptz_step", "axis": axis}))
    if own["battery"] is not None:
        items.append(({"type": "sensor:battery"}, {"value": own["battery"]}, {"op": None}))
    for detection in own["detections"]:
        items.append(({"type": "binary", "instance": detection["index"], "category": "config", "label": detection["label"],
                       "access": ["read", "write"]}, {"value": detection["on"]},
                      {"op": "detection", "index": detection["index"]}))
    return items


# ---- discovery -----------------------------------------------------------------------------------------------

# Any RSA public key: a Tapo device answers the discovery only when the question carries one (made once for this
# driver; nothing is ever encrypted to it that we would need to read).
DISCOVERY_PUBLIC_KEY = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA93n6lBTTZ2mhB2hjudHT\n"
    "tKxw07XmHIV4KhkHun9+uzC9s8XVo6KbolZ9CnQJUxwuUQz5/Dg++uR9OE69YJ0M\n"
    "TdkGrnRTuCqzALHtQFq9/EaZ/KqjrrRVKt9Tbk9cp9koTK3cyw5JYCn2W2XnxJoa\n"
    "h0XKDJ/FXeQFrb/tNgB69A3oOEWkuNZtnHw5Kl4CXRVKfs/4thulPQKCTbZmYiPK\n"
    "Nej8JsWmEyxQUjiZdJSUcA8WCU56FqZHHzyj6nCYRXTfEceFKtbKSmIQS1dhDDa0\n"
    "B9RPAnCo3ycgS9UeE413s9HuZ9kZxcawvOo/zEPD9Uo3yz/Wlk4UNKyY3uwHlBjN\n"
    "4wIDAQAB\n"
    "-----END PUBLIC KEY-----\n")
TDP_CRC_SEED = 0x5A6B7C8D  # the checksum field holds this while the checksum is computed


def tapo_discovery_query(serial=0x0C0FFEE0, public_key=DISCOVERY_PUBLIC_KEY):
    """The question broadcast to UDP 20002 (TP-Link's "TDP"): a 16-byte header (version 2, query, length, flags,
    a serial, a CRC32) and {"params": {"rsa_key": <PEM>}}."""
    body = json.dumps({"params": {"rsa_key": public_key}}, separators=(",", ":")).encode("utf-8")
    header = struct.pack(">BBHHBBII", 2, 0, 1, len(body), 0x11, 0, serial, TDP_CRC_SEED)
    crc = zlib.crc32(header + body) & 0xFFFFFFFF
    return header[:12] + struct.pack(">I", crc) + body


def kasa_discovery_query():
    """The question broadcast to UDP 9999: get_sysinfo, XOR-ed, without a length."""
    return xor_encrypt('{"system":{"get_sysinfo":{}}}')


def _mac(value):
    text = re.sub(r"[^0-9A-Fa-f]", "", str(value or ""))
    return text.lower() if len(text) == 12 else None


def parse_discovery(port, data):
    """A discovery answer -> {"family", "mac", "model", "type", "encrypt", "alias"} or None (not a TP-Link device)."""
    if not isinstance(data, (bytes, bytearray)):
        return None
    if port == KASA_PORT:
        try:
            answer = json.loads(xor_decrypt(data))
        except ValueError:
            return None
        info = ((answer.get("system") or {}).get("get_sysinfo") or {}) if isinstance(answer, dict) else {}
        mac = _mac(info.get("mac") or info.get("mic_mac") or info.get("ethernet_mac"))
        if not mac or not isinstance(info.get("model"), str):
            return None
        return {"family": "iot", "mac": mac, "model": info["model"], "type": info.get("type") or info.get("mic_type"),
                "encrypt": "xor", "alias": info.get("alias") if isinstance(info.get("alias"), str) else None}
    if len(data) <= 16:
        return None
    try:
        answer = json.loads(bytes(data[16:]).decode("utf-8"))
    except ValueError:
        return None
    result = answer.get("result") if isinstance(answer, dict) else None
    if not isinstance(result, dict):
        return None
    mac = _mac(result.get("mac") or result.get("deviceMac"))
    model = result.get("device_model") or result.get("deviceModel")
    if not mac or not isinstance(model, str):
        return None
    scheme = result.get("mgt_encrypt_schm") or {}
    kind = str(result.get("device_type") or result.get("deviceType") or "")
    return {"family": "iot" if kind.startswith("IOT.") else "smart", "mac": mac, "model": model, "type": kind,
            "encrypt": str(scheme.get("encrypt_type") or "KLAP").lower(), "alias": None,
            "lv": scheme.get("lv") if type(scheme.get("lv")) is int else None}


# ---- the smart JSON ------------------------------------------------------------------------------------------

TERMINAL = base64.b64encode(b"george-home-tapo").decode()
# The devices' own error codes (as other projects recorded them) -> ours. The rest: protocol_error.
SMART_ERRORS = {-1501: "auth_failed", -1012: "auth_failed", -1002: "unsupported", -1003: "protocol_error",
                -1008: "invalid_value", -1010: "protocol_error", -40401: "auth_failed", 9999: "unreachable",
                -40106: "unsupported", -40209: "invalid_value", -40210: "protocol_error", -40404: "auth_failed",
                -40411: "auth_failed", -40413: "auth_failed"}


def smart_request(method, params=None):
    request = {"method": method, "request_time_milis": int(time.time() * 1000), "terminal_uuid": TERMINAL}
    if params is not None:
        request["params"] = params
    return request


def smart_multi(requests):
    """[(method, params)] -> one multipleRequest."""
    return smart_request("multipleRequest", {"requests": [{"method": method, **({"params": params} if params is not None else {})}
                                                          for method, params in requests]})


def smart_result(answer, method=""):
    """A smart answer -> its result; DriverError for the device's own error."""
    if not isinstance(answer, dict) or type(answer.get("error_code")) is not int:
        raise DriverError("protocol_error", "not an answer to %s" % method)
    code = answer["error_code"]
    if code != 0:
        raise DriverError(SMART_ERRORS.get(code, "protocol_error"), "%s: error %d" % (method, code))
    result = answer.get("result")
    return result if isinstance(result, dict) else {}


def multi_results(answer):
    """A multipleRequest's answer -> {method: result or DriverError}."""
    found = {}
    for item in (smart_result(answer, "multipleRequest").get("responses") or []):
        if isinstance(item, dict) and isinstance(item.get("method"), str):
            try:
                found[item["method"]] = smart_result(item, item["method"])
            except DriverError as error:
                found[item["method"]] = error
    return found


def child_request(child, method, params=None):
    """A request to a strip's socket (or a hub's child): wrapped in control_child."""
    inner = {"method": method, **({"params": params} if params is not None else {})}
    return "control_child", {"device_id": child, "requestData": inner}


def child_result(result):
    """control_child's answer -> the child's own result."""
    inner = (result or {}).get("responseData")
    if isinstance(inner, dict) and "error_code" in inner:
        return smart_result(inner, "control_child")
    return inner if isinstance(inner, dict) else {}


def text_of(value):
    """A smart device's nickname or SSID: base64 of UTF-8 (anything else as it is)."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return base64.b64decode(value, validate=True).decode("utf-8")[:80] or None
    except (ValueError, UnicodeDecodeError):
        return value[:80]


def components(answer):
    """component_nego's result -> {component id: version}."""
    return {item["id"]: item.get("ver_code", 1) for item in (answer or {}).get("component_list") or []
            if isinstance(item, dict) and isinstance(item.get("id"), str)}


# The reads of one smart device, by what its component list says it has: (method, params, component it needs).
SMART_READS = (("get_device_info", None, None), ("get_device_time", None, "time"),
               ("get_energy_usage", None, "energy_monitoring"), ("get_emeter_data", None, "energy_monitoring"),
               ("get_auto_off_config", None, "auto_off"), ("get_led_info", None, "led"),
               ("get_auto_update_info", None, "firmware"), ("get_connect_cloud_state", None, "cloud_connect"),
               ("get_on_off_gradually_info", None, "on_off_gradually"), ("get_protection_power", None, "power_protection"),
               ("get_child_protection", None, "child_protection"), ("get_preset_rules", None, "preset"),
               ("get_child_device_list", {"start_index": 0}, "control_child"),
               ("get_child_device_component_list", None, "control_child"),
               ("get_alarm_configure", None, "alarm"), ("get_support_alarm_type_list", None, "alarm"),
               # A robot vacuum (its own methods, in the same smart JSON).
               ("getVacStatus", None, "clean"), ("getCleanInfo", None, "clean"), ("getCleanAttr", {"type": "global"}, "clean"),
               ("getCarpetClean", None, "clean"), ("getAreaUnit", None, "clean"), ("getBatteryInfo", None, "battery"),
               ("getConsumablesInfo", None, "consumables"), ("getMopState", None, "mop"), ("getVolume", None, "speaker"),
               ("getCleanRecords", None, "clean_percent"), ("getDustCollectionInfo", None, "dust_bucket"),
               ("getChildLockInfo", None, "button_and_led"))
# What a strip's socket (or a hub's sensor) is read for besides its own entry in the child list (through control_child).
CHILD_READS = (("get_energy_usage", "energy_monitoring"), ("get_emeter_data", "energy_monitoring"),
               ("get_auto_off_config", "auto_off"), ("get_protection_power", "power_protection"),
               ("get_trigger_logs", "trigger_log"))
CHILD_PARAMS = {"get_trigger_logs": {"page_size": 5, "start_id": 0}}  # a button's latest presses, newest first


def child_components(answer):
    """get_child_device_component_list's result -> {child id: {component: version}}."""
    return {item["device_id"]: components(item) for item in (answer or {}).get("child_component_list") or []
            if isinstance(item, dict) and isinstance(item.get("device_id"), str)}


def child_reads(found):
    """The control_child reads of one socket with these components."""
    return [method for method, needs in CHILD_READS if needs in found and (method != "get_emeter_data" or found[needs] >= 2)]


def smart_reads(found):
    """The requests that read a smart device with these components (a multipleRequest)."""
    return [(method, params) for method, params, needs in SMART_READS if needs is None or needs in found
            and (method != "get_emeter_data" or found[needs] >= 2)]


def _number(value, scale=1, digits=3):
    return round(value / scale, digits) if type(value) in (int, float) else None


def _kwh(wh):
    return round(wh / 1000, 3) if type(wh) in (int, float) else None


SMART_KINDS = {"SMART.TAPOPLUG": "plug", "SMART.KASAPLUG": "plug", "SMART.TAPOSWITCH": "switch",
               "SMART.KASASWITCH": "switch", "SMART.TAPOBULB": "bulb", "SMART.KASABULB": "bulb",
               "SMART.TAPOHUB": "hub", "SMART.KASAHUB": "hub", "SMART.TAPOROBOVAC": "vacuum",
               "SMART.IPCAMERA": "camera", "SMART.TAPODOORBELL": "camera"}
# A hub's sensors by their category (the child list's "category"), as our kinds.
SENSOR_KINDS = {"subg.trigger.contact-sensor": "contact", "subg.trigger.water-leak-sensor": "leak",
                "subg.trigger.motion-sensor": "motion", "subg.trigger.temp-hmdt-sensor": "climate",
                "subg.trigger.button": "button", "subg.trigger.smoke-sensor": "smoke", "subg.trv": "trv"}
# A radiator valve's (KE100) trv_states -> what it does now (as Home Assistant's thermostat states).
TRV_ACTIONS = ("idle", "heating", "calibrating", "off")
TEMP_OFFSET = 10  # a radiator valve's own temperature corrected by at most this much (°C), either way
# A button's presses in the trigger log -> the common event names (a rotation by its direction).
BUTTON_EVENTS = {"singleClick": "single_push", "doubleClick": "double_push"}
ALARM_VOLUMES = ("mute", "low", "normal", "high")
MAX_ALARM_SECONDS = 300


def _hhmm(timestamp, offset_minutes=0):
    if type(timestamp) not in (int, float):
        return None
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(timestamp + 60 * (offset_minutes or 0)))


def normalise_smart(reads, found):
    """A smart device's answers (method -> result) and its components -> the one view of a device (see channels)."""
    info = reads.get("get_device_info") if isinstance(reads.get("get_device_info"), dict) else {}
    kind = SMART_KINDS.get(str(info.get("type")), "plug")
    if kind != "hub" and ("control_child" in found or info.get("type") == "SMART.TAPOPLUG" and reads.get("get_child_device_list")):
        kind = "strip"
    if "light_strip" in found or "light_strip_lighting_effect" in found:
        kind = "lightstrip"
    if kind == "switch" and "brightness" in found:
        kind = "dimmer"
    view = {"family": "smart", "kind": kind, "model": str(info.get("model") or "")[:40] or None,
            "firmware": str(info.get("fw_ver") or "")[:60] or None, "hardware": str(info.get("hw_ver") or "")[:20] or None,
            "mac": _mac(info.get("mac")), "alias": text_of(info.get("nickname")),
            "rssi": info.get("rssi") if type(info.get("rssi")) is int else None,
            "signal_level": info.get("signal_level") if type(info.get("signal_level")) is int else None,
            "ssid": text_of(info.get("ssid")),
            "overheated": bool(info.get("overheated")) or info.get("overheat_status") == "overheated"
            if "overheated" in info or "overheat_status" in info else None,
            "light": None, "outlets": []}
    clock = reads.get("get_device_time")
    view["time"] = _hhmm(clock.get("timestamp"), clock.get("time_diff")) if isinstance(clock, dict) else None
    cloud = reads.get("get_connect_cloud_state")
    view["cloud"] = cloud.get("status") == 0 if isinstance(cloud, dict) and "status" in cloud else None
    update = reads.get("get_auto_update_info")
    view["auto_update"] = bool(update.get("enable")) if isinstance(update, dict) and "enable" in update else None
    led = reads.get("get_led_info")
    view["led"] = led.get("led_rule") != "never" if isinstance(led, dict) and "led_rule" in led else None
    lock = reads.get("get_child_protection")
    view["child_lock"] = bool(lock.get("child_protection")) if isinstance(lock, dict) and "child_protection" in lock else None
    if kind == "hub":
        view["alarm"] = _alarm(info, reads)
        children = (reads.get("get_child_device_list") or {}).get("child_device_list") or []
        view["sensors"] = [_hub_child(child) for child in children if isinstance(child, dict) and isinstance(child.get("device_id"), str)]
    if kind == "strip":
        children = (reads.get("get_child_device_list") or {}).get("child_device_list") or []
        for child in sorted((item for item in children if isinstance(item, dict)), key=lambda item: item.get("position") or 0):
            view["outlets"].append(_smart_outlet(child, child.get("device_id"), child.get("_reads") or {}))
    elif kind in ("plug", "switch"):
        view["outlets"].append(_smart_outlet(info, None, reads))
    if kind == "vacuum":
        view["vacuum"] = _vacuum(reads, found)
    if kind in ("bulb", "lightstrip", "dimmer"):
        view["light"] = _smart_light(info, reads, found, kind)
        view["light"]["on_time"] = info.get("on_time") if type(info.get("on_time")) is int else None
    return view


# ---- robot vacuums --------------------------------------------------------------------------------------------

# getVacStatus "status" -> the catalogue's activity (as Home Assistant maps python-kasa's states).
VACUUM_ACTIVITY = {0: "idle", 1: "cleaning", 2: "cleaning", 4: "returning", 5: "docked", 6: "docked", 7: "paused",
                   8: "idle", 100: "error"}
FAN_SPEEDS = ("quiet", "standard", "turbo", "max", "ultra")  # suction 1-5
WATER_LEVELS = ("off", "low", "medium", "high")              # cistern 0-3
DUST_MODES = ("off", "smart", "light", "balanced", "max")    # off: no auto-empty; else dust_collection_mode 0-3
# The vacuums' error codes (err_status) -> ids the card shows (in words; strings.hu.json "values" has the Hungarian).
VACUUM_ERRORS = {2: "side_brush_stuck", 3: "main_brush_stuck", 4: "wheel_blocked", 6: "trapped", 7: "trapped_at_a_cliff",
                 14: "dust_bin_removed", 15: "unable_to_move", 16: "lidar_blocked", 21: "unable_to_find_the_dock",
                 22: "battery_low"}
# The parts that wear: (key, getConsumablesInfo field, its life in hours, label) - the lives as python-kasa recorded them.
CONSUMABLES = (("main_brush", "roll_brush_time", 400, "Main brush"), ("side_brush", "edge_brush_time", 200, "Side brush"),
               ("filter", "filter_time", 200, "Filter"), ("sensor", "sensor_time", 30, "Sensors"),
               ("charging_contacts", "charge_contact_time", 30, "Charging contacts"))
AREA_TO_M2 = {0: 1.0, 1: 0.09290304, 2: 3.305785}  # getAreaUnit: m², ft², ping


def _vacuum(reads, found):
    """A robot vacuum's state: what it does, its settings, its parts and its records."""
    def read(method):
        answer = reads.get(method)
        return answer if isinstance(answer, dict) else {}

    def whole(value, low=0, high=10 ** 7):
        return value if type(value) is int and low <= value <= high else None

    status = read("getVacStatus")
    errors = [item for item in status.get("err_status") or [] if type(item) is int and item]
    attr, info, records = read("getCleanAttr"), read("getCleanInfo"), read("getCleanRecords")
    unit = AREA_TO_M2.get(read("getAreaUnit").get("area_unit"), 1.0)

    def area(value):
        return round(value * unit, 1) if type(value) in (int, float) and value >= 0 else None

    code = status.get("status")
    activity = "error" if errors else VACUUM_ACTIVITY.get(code) if type(code) is int else None
    suction, cistern = whole(attr.get("suction"), 1, 5), whole(attr.get("cistern"), 0, 3)
    dust = read("getDustCollectionInfo")
    dust_mode = None
    if type(dust.get("auto_dust_collection")) is bool:
        mode = whole(dust.get("dust_collection_mode"), 0, 3)
        dust_mode = "off" if not dust["auto_dust_collection"] else DUST_MODES[mode + 1] if mode is not None else None
    last = records.get("lastest_day_record") if isinstance(records.get("lastest_day_record"), list) else []
    worn = read("getConsumablesInfo")
    carpet = read("getCarpetClean").get("carpet_clean_prefer")
    return {
        "activity": activity, "paused": code == 7, "returning": code == 4,
        "error": VACUUM_ERRORS.get(errors[0], "error_%d" % errors[0]) if errors else None,
        "battery": whole(read("getBatteryInfo").get("battery_percentage"), 0, 100),
        "fan_speed": FAN_SPEEDS[suction - 1] if suction else None,
        "passes": whole(attr.get("clean_number"), 1, 3),
        "water": WATER_LEVELS[cistern] if cistern is not None and "mop" in found else None,
        "mop": read("getMopState").get("mop_state") if type(read("getMopState").get("mop_state")) is bool else None,
        "carpet_boost": carpet == "boost" if carpet in ("boost", "normal") else None,
        "volume": whole(read("getVolume").get("volume"), 0, 100), "locate": "speaker" in found,
        "dust": dust_mode, "dust_bin": "dust_bucket" in found,
        "child_lock": read("getChildLockInfo").get("child_lock_status")
        if type(read("getChildLockInfo").get("child_lock_status")) is bool else None,
        "area": area(info.get("clean_area")), "time": whole(info.get("clean_time")),
        "progress": whole(info.get("clean_percent"), 0, 100),
        "last_time": whole(last[1]) if len(last) > 2 else None, "last_area": area(last[2]) if len(last) > 2 else None,
        "last_at": last[0] if last and type(last[0]) is int and last[0] > 0 else None,
        "total_area": area(records.get("total_area")), "total_time": whole(records.get("total_time")),
        "total_count": whole(records.get("total_number")),
        "parts": [(key, label, hours, whole(worn.get(field))) for key, field, hours, label in CONSUMABLES
                  if whole(worn.get(field)) is not None],
    }


def _vacuum_items(vacuum):
    """A robot vacuum's channel: the vacuum, its battery, its settings, its parts and what it has cleaned."""
    supported = ["start", "pause", "return_home"] + (["locate"] if vacuum.get("locate") else [])
    items = [({"type": "vacuum", "fan_speeds": list(FAN_SPEEDS), "modes": ["standard"], "supported": supported,
               "note": "Local control on the home network. The map, rooms and no-go zones are in the Tapo app."},
              {"activity": vacuum.get("activity"), "fan_speed": vacuum.get("fan_speed"), "mode": "standard",
               "error": vacuum.get("error")}, {"op": "vacuum"})]
    if vacuum.get("battery") is not None:
        items.append(({"type": "sensor:battery"}, {"value": vacuum["battery"]}, {"op": None}))
    if vacuum.get("water") is not None:
        items.append(({"type": "enum", "instance": 1, "category": "main", "label": "Water level", "tile": True,
                       "access": ["read", "write"], "values": list(WATER_LEVELS),
                       "titles": {"off": "Off", "low": "Light", "medium": "Moderate", "high": "Heavy"}},
                      {"value": vacuum["water"]}, {"op": "water"}))
    if vacuum.get("mop") is not None:
        items.append(({"type": "binary", "instance": 1, "category": "diagnostic", "label": "Mop attached", "access": ["read"]},
                      {"value": vacuum["mop"]}, {"op": None}))
    if vacuum.get("dust_bin"):
        items.append(({"type": "button", "instance": 1, "category": "main", "label": "Empty the dust bin"}, {}, {"op": "empty"}))
    if vacuum.get("dust") is not None:
        items.append(({"type": "enum", "instance": 2, "category": "config", "label": "Auto-empty", "access": ["read", "write"],
                       "values": list(DUST_MODES), "titles": {"off": "Off", "smart": "Smart", "light": "Gentle",
                                                              "balanced": "Balanced", "max": "Maximum"}},
                      {"value": vacuum["dust"]}, {"op": "dust"}))
    if vacuum.get("passes") is not None:
        items.append(({"type": "number", "instance": 1, "category": "config", "label": "Cleaning passes", "min": 1, "max": 3,
                       "step": 1, "access": ["read", "write"]}, {"value": vacuum["passes"]}, {"op": "passes"}))
    if vacuum.get("carpet_boost") is not None:
        items.append(({"type": "binary", "instance": 2, "category": "config", "label": "Carpet boost", "access": ["read", "write"]},
                      {"value": vacuum["carpet_boost"]}, {"op": "carpet"}))
    if vacuum.get("child_lock") is not None:
        items.append(({"type": "binary", "instance": 3, "category": "config", "label": "Child lock", "access": ["read", "write"]},
                      {"value": vacuum["child_lock"]}, {"op": "vacuum_lock"}))
    if vacuum.get("volume") is not None:
        items.append(({"type": "number", "instance": 2, "category": "config", "label": "Volume", "min": 0, "max": 100, "step": 1,
                       "unit": "%", "access": ["read", "write"]}, {"value": vacuum["volume"]}, {"op": "volume"}))
    figures = (("area", "Current cleaning: area", "m²", 99999), ("time", "Current cleaning: time", "min", 99999),
               ("progress", "Current cleaning: progress", "%", 100), ("last_area", "Last cleaning: area", "m²", 99999),
               ("last_time", "Last cleaning: time", "min", 99999), ("total_area", "Total cleaned area", "m²", 9999999),
               ("total_time", "Total cleaning time", "min", 9999999), ("total_count", "Cleanings", None, 9999999))
    instance = 3
    for key, label, unit, high in figures:
        if vacuum.get(key) is not None:
            spec = {"type": "number", "instance": instance, "category": "diagnostic", "label": label, "min": 0, "max": high,
                    "access": ["read"]}
            if unit:
                spec["unit"] = unit
            items.append((spec, {"value": min(high, vacuum[key])}, {"op": None}))
        instance += 1
    if vacuum.get("last_at"):
        items.append(({"type": "text", "instance": 1, "category": "diagnostic", "label": "Last cleaning", "access": ["read"]},
                      {"value": time.strftime("%Y-%m-%d %H:%M", time.localtime(vacuum["last_at"]))}, {"op": None}))
    for number, (key, label, hours, minutes) in enumerate(vacuum.get("parts") or [], 1):
        left = max(0, hours * 60 - minutes)
        items.append(({"type": "number", "instance": 20 + 2 * number, "category": "diagnostic", "label": label, "min": 0,
                       "max": 100, "unit": "%", "access": ["read"]}, {"value": round(left * 100 / (hours * 60))}, {"op": None}))
        items.append(({"type": "number", "instance": 21 + 2 * number, "category": "diagnostic", "label": label + ": hours left",
                       "min": 0, "max": hours, "unit": "h", "access": ["read"]}, {"value": round(left / 60)}, {"op": None}))
        items.append(({"type": "button", "instance": 1 + number, "category": "config", "label": "Reset: " + label,
                       "confirm": True}, {}, {"op": "reset_part", "part": key}))
    return items


def slug(text):
    """An alarm sound's name ("Doorbell Ring 1") -> an id ("doorbell_ring_1")."""
    import re
    return (re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_") or "sound")[:40]


def _alarm(info, reads):
    """A hub's siren: sounding now, and what it plays (its sound, volume, how long)."""
    conf = reads.get("get_alarm_configure") if isinstance(reads.get("get_alarm_configure"), dict) else {}
    sounds = [str(item) for item in ((reads.get("get_support_alarm_type_list") or {}).get("alarm_type_list") or [])
              if isinstance(item, str)][:40]
    duration = conf.get("duration")
    return {"on": bool(info.get("in_alarm")), "source": text_of(info.get("in_alarm_source")),
            "sound": conf.get("type") if isinstance(conf.get("type"), str) else None, "sounds": sounds,
            "volume": conf.get("volume") if conf.get("volume") in ALARM_VOLUMES else None,
            "volumes": [item for item in conf.get("volumes") or ALARM_VOLUMES if item in ALARM_VOLUMES],
            "duration": duration if type(duration) is int else None}


def _hub_child(child):
    """One sensor of a hub (its entry in the child list, and its own reads): what it is and what it tells."""
    kind = SENSOR_KINDS.get(str(child.get("category") or ""), "other")
    number = lambda key: child.get(key) if type(child.get(key)) in (int, float) else None  # noqa: E731
    sensor = {"child": child["device_id"], "kind": kind, "name": text_of(child.get("nickname")),
              "model": str(child.get("model") or "")[:20] or None, "online": child.get("status") != "offline",
              "low_battery": child.get("at_low_battery") if type(child.get("at_low_battery")) is bool else None,
              "rssi": number("rssi"), "report_interval": number("report_interval"),
              "firmware": str(child.get("fw_ver") or "")[:60] or None}
    if kind == "contact":
        sensor["open"] = child.get("open") if type(child.get("open")) is bool else None
    elif kind == "motion":
        sensor["detected"] = child.get("detected") if type(child.get("detected")) is bool else None
    elif kind == "leak":
        status = child.get("water_leak_status")
        sensor["leak"] = status == "water_leak" if isinstance(status, str) else None
        sensor["leak_status"] = status if status in ("normal", "water_leak", "drying") else None
        sensor["alarm"] = child.get("in_alarm") if type(child.get("in_alarm")) is bool else None
        at = child.get("trigger_timestamp")  # the last leak (Unix seconds); none before its first one
        sensor["leak_at"] = at if type(at) is int and at > 0 else None
    elif kind == "smoke":
        sensor["smoke"] = child.get("smoke_alarm") if type(child.get("smoke_alarm")) is bool else None
    elif kind == "climate":
        fahrenheit = child.get("temp_unit") == "fahrenheit"
        temp = number("current_temp")
        sensor["temperature"] = round((temp - 32) * 5 / 9, 1) if fahrenheit and temp is not None else temp
        sensor["humidity"] = number("current_humidity")
        sensor["unit"] = "fahrenheit" if fahrenheit else "celsius"
        sensor["temp_warning"] = number("current_temp_exception")
        sensor["humidity_warning"] = number("current_humidity_exception")
    elif kind == "trv":  # a radiator valve: heats to its target; "off" is its frost protection (it only keeps 5 °C)
        frost = child.get("frost_protection_on") if type(child.get("frost_protection_on")) is bool else None
        states = [item for item in child.get("trv_states") or [] if isinstance(item, str)]
        sensor.update(temperature=number("current_temp"), target=number("target_temp"),
                      min=number("min_control_temp") if number("min_control_temp") is not None else 5,
                      max=number("max_control_temp") if number("max_control_temp") is not None else 30,
                      on=None if frost is None else not frost,
                      action="off" if frost or "shutdown" in states else "calibrating" if "progress_calibration" in states
                      else "heating" if "heating" in states else "idle",
                      offset=number("temp_offset"), battery=number("battery_percentage"),
                      child_lock=child.get("child_protection") if type(child.get("child_protection")) is bool else None)
    elif kind == "button":
        logs = ((child.get("_reads") or {}).get("get_trigger_logs") or {}).get("logs") or []
        sensor["logs"] = [item for item in logs if isinstance(item, dict) and type(item.get("id")) is int]
    return sensor


def button_event(log):
    """One trigger-log entry -> its event name ("single_push", "rotate_left"…), or None."""
    if log.get("event") == "rotation":
        degrees = (log.get("params") or {}).get("rotate_deg")
        return "rotate_right" if type(degrees) in (int, float) and degrees >= 0 else "rotate_left"
    return BUTTON_EVENTS.get(log.get("event"))


# ---- a hub's sensors paired and removed (TAPO-58; as python-kasa's ChildSetup has the calls) -------------------

PAIR_SECONDS = 10  # how long the hub looks for sensors in pairing mode (python-kasa waits as long)
PAIR_STATES = ("searching", "added", "none_found", "failed")
_PAIR_CALLS = {False: {"categories": "get_support_child_device_category", "begin": "begin_scanning_child_device",
                       "list": "get_scan_child_device_list", "add": "add_child_device_list",
                       "remove": "remove_child_device_list"},
               True: {"categories": "getSupportChildDeviceCategory", "begin": "startScanChildDevice",
                      "list": "getScanChildDeviceList", "add": "addScanChildDeviceList", "remove": "removeChildDeviceList"}}


def pair_call(step, cam, categories=None, found=None, child=None):
    """(method, params) of one pairing step on an H100 (smart) or an H200 (cam, `cam` true): "categories" (what it
    can pair), "begin" (it looks for sensors in pairing mode), "list" (what it found), "add" (those taken), "remove"
    (one sensor off the hub). `categories` is categories_of's answer."""
    method = _PAIR_CALLS[bool(cam)][step]
    if step == "categories":
        return method, {"childControl": {}} if cam else None
    if step in ("begin", "list"):
        if cam:  # the H200 is told the names (its "ipcamera" one as "camera", as python-kasa does)
            return method, {"childControl": {"category": [item["category"].replace("ipcamera", "camera")
                                                          for item in categories or []]}}
        return method, None if step == "begin" else {"scan_list": list(categories or [])}
    if step == "add":
        return method, {"childControl": {"child_device_list": found}} if cam else {"child_device_list": found}
    listed = [{"device_id": child}]
    return method, {"childControl": {"child_device_list": listed}} if cam else {"child_device_list": listed}


def _under_control(answer):
    """Some cam answers hold their data under "childControl", others not."""
    answer = answer if isinstance(answer, dict) else {}
    return answer.get("childControl") if isinstance(answer.get("childControl"), dict) else answer


def categories_of(answer):
    """The categories a hub can pair: [{"category": ...}] as it told them."""
    return [item for item in _under_control(answer).get("device_category_list") or []
            if isinstance(item, dict) and isinstance(item.get("category"), str)][:20]


def scanned(answer):
    """The sensors a hub found in pairing mode: [{"device_id", "category", "device_model", ...}] as it told them."""
    return [item for item in _under_control(answer).get("child_device_list") or []
            if isinstance(item, dict) and isinstance(item.get("device_id"), str)][:16]


def sensor_channel(child_id):
    """A hub sensor's channel: the same number for the same sensor every time (100-4095, never the device's own)."""
    import hashlib
    return int(hashlib.sha1(str(child_id).encode()).hexdigest()[:6], 16) % 3996 + 100


def _smart_outlet(info, child, reads):
    outlet = {"child": child, "position": info.get("position") if type(info.get("position")) is int else None,
              "name": text_of(info.get("nickname")) if child else None, "on": info.get("device_on") if type(info.get("device_on")) is bool else None,
              "on_time": info.get("on_time") if type(info.get("on_time")) is int else None}
    energy = reads.get("get_energy_usage")
    if isinstance(energy, dict):
        outlet["power"] = _number(energy.get("current_power"), 1000, 1)
        outlet["today"], outlet["month"] = _kwh(energy.get("today_energy")), _kwh(energy.get("month_energy"))
    meter = reads.get("get_emeter_data")
    if isinstance(meter, dict):
        outlet["voltage"] = _number(meter.get("voltage_mv"), 1000, 1)
        outlet["current"] = _number(meter.get("current_ma"), 1000, 3)
        if outlet.get("power") is None:
            outlet["power"] = _number(meter.get("power_mw"), 1000, 1)
        outlet["energy"] = _kwh(meter.get("energy_wh"))
    auto = _auto_off(info, reads)
    if auto:
        outlet["auto_off"] = auto
    protection = reads.get("get_protection_power")
    if isinstance(protection, dict) and "enabled" in protection:
        outlet["protection"] = {"enable": bool(protection["enabled"]),
                                "watts": protection.get("protection_power") if type(protection.get("protection_power")) is int else 0}
        outlet["overloaded"] = info.get("power_protection_status") == "overloaded"
    elif "power_protection_status" in info:
        outlet["overloaded"] = info.get("power_protection_status") == "overloaded"
    return outlet


def _auto_off(info, reads):
    """Its auto-off timer (switched off this long after it was switched on), or None when it has none."""
    off = reads.get("get_auto_off_config")
    if not isinstance(off, dict) or "enable" not in off:
        return None
    remain = info.get("auto_off_remain_time")
    return {"enable": bool(off.get("enable")), "minutes": off.get("delay_min") if type(off.get("delay_min")) is int else 120,
            "remain": remain if type(remain) is int and info.get("auto_off_status") == "on" else None}


def _smart_light(info, reads, found, kind):
    modes = []
    if "color" in found:
        modes.append("rgb")
    if "color_temperature" in found:
        modes.append("color_temp")
    if not modes:
        modes = ["brightness"] if "brightness" in found or kind != "dimmer" else ["onoff"]
    light = {"on": info.get("device_on") if type(info.get("device_on")) is bool else None,
             "brightness": info.get("brightness") if type(info.get("brightness")) is int else None,
             "hue": info.get("hue") if type(info.get("hue")) is int else 0,
             "saturation": info.get("saturation") if type(info.get("saturation")) is int else 0,
             "color_temp": info.get("color_temp") if type(info.get("color_temp")) is int else 0,
             "ct_range": tuple(info["color_temp_range"]) if isinstance(info.get("color_temp_range"), list)
             and len(info["color_temp_range"]) == 2 else (2500, 6500), "modes": modes, "effect": None, "effects": None,
             "presets": None, "gradual": None, "fade": None, "auto_off": _auto_off(info, reads)}
    if "light_strip_lighting_effect" in found:
        effect = info.get("lighting_effect") if isinstance(info.get("lighting_effect"), dict) else {}
        light["effects"] = list(EFFECTS)
        own = effect.get("id")
        light["effect"] = next((name for name, item in EFFECTS.items() if item["id"] == own), None) if effect.get("enable") else None
        if effect.get("enable") and light["effect"] is None and own:
            # One of the app's own effects runs (not ours): shown by its name, and it can be stopped from here.
            light["app_effect"] = {"id": str(own)[:64], "name": str(effect.get("name") or own)[:80]}
    presets = reads.get("get_preset_rules")
    if isinstance(presets, dict) and isinstance(presets.get("states"), list):
        light["presets"] = [item for item in presets["states"] if isinstance(item, dict)][:16]
    gradual = reads.get("get_on_off_gradually_info")
    if isinstance(gradual, dict):
        on, off = gradual.get("on_state") or {}, gradual.get("off_state") or {}
        light["gradual"] = {"on": on.get("duration") if on.get("enable") and type(on.get("duration")) is int else 0,
                            "off": off.get("duration") if off.get("enable") and type(off.get("duration")) is int else 0}
    return light


# ---- the iot JSON --------------------------------------------------------------------------------------------

BULB_SERVICE = "smartlife.iot.smartbulb.lightingservice"
DIMMER_SERVICE = "smartlife.iot.dimmer"


def iot_modules(sysinfo):
    """The module names a legacy device answers to: a bulb's are its own (smartlife.iot.common.*)."""
    bulb = "light_state" in sysinfo or str(sysinfo.get("mic_type") or "").endswith("SMARTBULB")
    return {"system": "smartlife.iot.common.system" if bulb else "system",
            "emeter": "smartlife.iot.common.emeter" if bulb else "emeter",
            "cloud": "smartlife.iot.common.cloud" if bulb else "cnCloud",
            "time": "smartlife.iot.common.timesetting" if bulb else "time", "bulb": bulb}


def iot_reads(sysinfo, year, month):
    """The second read of a legacy device (after get_sysinfo): its meter, cloud, clock, a dimmer's fade times."""
    modules = iot_modules(sysinfo)
    payload = {modules["cloud"]: {"get_info": {}}, modules["time"]: {"get_time": {}}}
    if "ENE" in str(sysinfo.get("feature") or "") or modules["bulb"]:  # a bulb without a meter answers with an error
        payload[modules["emeter"]] = {"get_realtime": {}, "get_daystat": {"year": year, "month": month},
                                      "get_monthstat": {"year": year}}
    if "brightness" in sysinfo and not modules["bulb"]:
        payload[DIMMER_SERVICE] = {"get_dimmer_parameters": {}}
    return payload


def iot_answer(answer, module, method):
    """One module's answer from an iot reply, or None (missing, or the device's error)."""
    part = ((answer or {}).get(module) or {}).get(method)
    if not isinstance(part, dict) or part.get("err_code", 0) != 0:
        return None
    return part


def _iot_meter(realtime):
    if not isinstance(realtime, dict):
        return {}
    power = realtime.get("power_mw")
    return {"power": _number(power, 1000, 1) if power is not None else _number(realtime.get("power"), 1, 1),
            "voltage": _number(realtime.get("voltage_mv"), 1000, 1) if "voltage_mv" in realtime else _number(realtime.get("voltage"), 1, 1),
            "current": _number(realtime.get("current_ma"), 1000, 3) if "current_ma" in realtime else _number(realtime.get("current"), 1, 3),
            "energy": _kwh(realtime.get("total_wh")) if "total_wh" in realtime else _number(realtime.get("total"), 1, 3)}


def _iot_period(stat, key, day=None, month=None):
    rows = (stat or {}).get(key) or []
    for row in rows:
        if isinstance(row, dict) and (day is None or row.get("day") == day) and (month is None or row.get("month") == month):
            value = row.get("energy_wh")
            return _kwh(value) if value is not None else _number(row.get("energy"), 1, 3)
    return 0.0 if isinstance(stat, dict) else None


def normalise_iot(sysinfo, extra=None, children=None, today=None):
    """A legacy device's get_sysinfo (and the second read, `extra`; a strip's outlets' meters `children`: child id ->
    answer) -> the one view of a device."""
    extra, children = extra or {}, children or {}
    today = today or time.localtime()
    modules = iot_modules(sysinfo)
    view = {"family": "iot", "model": str(sysinfo.get("model") or "")[:40] or None,
            "firmware": str(sysinfo.get("sw_ver") or "")[:60] or None, "hardware": str(sysinfo.get("hw_ver") or "")[:20] or None,
            "mac": _mac(sysinfo.get("mac") or sysinfo.get("mic_mac")), "alias": sysinfo.get("alias") if isinstance(sysinfo.get("alias"), str) else None,
            "rssi": sysinfo.get("rssi") if type(sysinfo.get("rssi")) is int else None, "signal_level": None, "ssid": None,
            "overheated": None, "auto_update": None, "child_lock": None, "light": None, "outlets": [],
            "led": not sysinfo.get("led_off") if "led_off" in sysinfo else None}
    cloud = iot_answer(extra, modules["cloud"], "get_info")
    view["cloud"] = bool(cloud.get("cld_connection")) if cloud and "cld_connection" in cloud else None
    clock = iot_answer(extra, modules["time"], "get_time")
    view["time"] = "%04d-%02d-%02d %02d:%02d" % tuple(clock.get(key, 0) for key in ("year", "month", "mday", "hour", "min")) \
        if clock and all(type(clock.get(key)) is int for key in ("year", "month", "mday", "hour", "min")) else None

    def meter(answer):
        realtime = iot_answer(answer, modules["emeter"], "get_realtime")
        if realtime is None:
            return {}
        found = _iot_meter(realtime)
        found["today"] = _iot_period(iot_answer(answer, modules["emeter"], "get_daystat"), "day_list", day=today.tm_mday)
        found["month"] = _iot_period(iot_answer(answer, modules["emeter"], "get_monthstat"), "month_list", month=today.tm_mon)
        return found
    if modules["bulb"]:
        state = sysinfo.get("light_state") if isinstance(sysinfo.get("light_state"), dict) else {}
        shown = state if state.get("on_off") else (state.get("dft_on_state") or state)
        modes = (["rgb"] if sysinfo.get("is_color") else []) + (["color_temp"] if sysinfo.get("is_variable_color_temp") else [])
        view["kind"] = "bulb"
        view["light"] = {"on": bool(state.get("on_off")), "brightness": shown.get("brightness") if type(shown.get("brightness")) is int else None,
                         "hue": shown.get("hue") or 0, "saturation": shown.get("saturation") or 0,
                         "color_temp": shown.get("color_temp") or 0, "ct_range": (2500, 9000),
                         "modes": modes or (["brightness"] if sysinfo.get("is_dimmable") else ["onoff"]), "effect": None,
                         "effects": None, "presets": [item for item in sysinfo.get("preferred_state") or [] if isinstance(item, dict)][:16] or None,
                         "gradual": None, "fade": None, "on_time": None}
        view["meter"] = meter(extra)
        return view
    if isinstance(sysinfo.get("children"), list) and sysinfo["children"]:
        view["kind"] = "strip"
        for position, child in enumerate(sysinfo["children"], 1):
            if not isinstance(child, dict):
                continue
            own = str(child.get("id") or "")
            full = own if len(own) > 2 else str(sysinfo.get("deviceId") or "") + own
            outlet = {"child": full, "position": position, "name": child.get("alias") if isinstance(child.get("alias"), str) else None,
                      "on": bool(child.get("state")), "on_time": child.get("on_time") if type(child.get("on_time")) is int else None}
            outlet.update(meter(children.get(full) or {}))
            view["outlets"].append(outlet)
        return view
    outlet = {"child": None, "position": None, "name": None, "on": bool(sysinfo.get("relay_state")),
              "on_time": sysinfo.get("on_time") if type(sysinfo.get("on_time")) is int else None}
    outlet.update(meter(extra))
    if "brightness" in sysinfo:
        view["kind"] = "dimmer"
        fade = iot_answer(extra, DIMMER_SERVICE, "get_dimmer_parameters") or {}
        view["light"] = {"on": outlet["on"], "brightness": sysinfo.get("brightness") if type(sysinfo.get("brightness")) is int else None,
                         "hue": 0, "saturation": 0, "color_temp": 0, "ct_range": (2500, 6500), "modes": ["brightness"],
                         "effect": None, "effects": None, "presets": None, "gradual": None, "on_time": outlet["on_time"],
                         "fade": {"on": fade.get("fadeOnTime"), "off": fade.get("fadeOffTime")}
                         if type(fade.get("fadeOnTime")) is int and type(fade.get("fadeOffTime")) is int else None}
        return view
    view["kind"] = "switch" if str(sysinfo.get("mic_type") or sysinfo.get("type") or "").endswith("SWITCH") \
        and str(view["model"] or "").startswith("HS2") else "plug"
    view["outlets"].append(outlet)
    return view


# ---- colours -------------------------------------------------------------------------------------------------


def color_of(hue, saturation):
    """A hue (0-360) and saturation (0-100) -> #rrggbb at full brightness (the brightness is its own property)."""
    red, green, blue = colorsys.hsv_to_rgb((hue or 0) % 360 / 360, max(0, min(100, saturation or 0)) / 100, 1)
    return "#%02x%02x%02x" % (round(red * 255), round(green * 255), round(blue * 255))


def hue_of(color):
    """#rrggbb -> (hue 0-360, saturation 1-100)."""
    red, green, blue = (int(color[index:index + 2], 16) / 255 for index in (1, 3, 5))
    hue, saturation, _ = colorsys.rgb_to_hsv(red, green, blue)
    return round(hue * 360) % 360, max(1, round(saturation * 100))


# Our own lighting effects for the colour light strips (sent as their custom effects; the app's own can be chosen
# in the app). Each: a sequence the strip runs through or a random play of colours (as Home Assistant's
# tplink.sequence_effect and random_effect), at the speed the effect_speed property gives.
EFFECTS = {
    "rainbow": {"id": "georgehome_rainbow", "type": "sequence", "colors": [[0, 100, 100], [60, 100, 100], [120, 100, 100],
                                                                           [180, 100, 100], [240, 100, 100], [300, 100, 100]]},
    "ocean": {"id": "georgehome_ocean", "type": "sequence", "colors": [[198, 84, 100], [218, 90, 100], [190, 100, 100]]},
    "sunset": {"id": "georgehome_sunset", "type": "sequence", "colors": [[10, 100, 100], [30, 100, 100], [340, 80, 100]]},
    "forest": {"id": "georgehome_forest", "type": "sequence", "colors": [[110, 80, 100], [90, 70, 100], [140, 90, 100]]},
    "christmas": {"id": "georgehome_christmas", "type": "sequence", "colors": [[0, 100, 100], [120, 100, 100], [0, 0, 100]]},
    "candle": {"id": "georgehome_candle", "type": "random", "hue_range": [20, 35], "saturation_range": [70, 95],
               "brightness_range": [50, 100]},
    "party": {"id": "georgehome_party", "type": "random", "hue_range": [0, 359], "saturation_range": [80, 100],
              "brightness_range": [80, 100]},
    "aurora": {"id": "georgehome_aurora", "type": "random", "hue_range": [120, 280], "saturation_range": [60, 100],
               "brightness_range": [40, 100]},
}


def effect_rule(name, brightness, speed):
    """The set_lighting_effect params of one of EFFECTS (speed 1-100: 100 the fastest)."""
    item = EFFECTS[name]
    pace = int(round(6000 - (max(1, min(100, speed or 50)) - 1) * (5800 / 99)))  # 6 s .. 0.2 s per change
    rule = {"custom": 1, "id": item["id"], "name": name, "enable": 1, "brightness": max(1, min(100, brightness or 100)),
            "segments": [0], "expansion_strategy": 1, "duration": 0, "transition": pace}
    if item["type"] == "sequence":
        rule.update(type="sequence", sequence=item["colors"], repeat_times=0, direction=4, spread=1)
    else:
        rule.update(type="random", init_states=[[item["hue_range"][0], item["saturation_range"][1], 100]],
                    hue_range=item["hue_range"], saturation_range=item["saturation_range"],
                    brightness_range=item["brightness_range"], transition_range=[pace, pace * 2], fadeoff=pace,
                    random_seed=100, backgrounds=[])
    return rule


def speed_of(transition):
    """A running effect's transition (ms) -> effect_speed 1-100."""
    if type(transition) not in (int, float):
        return 50
    return max(1, min(100, round(1 + (6000 - transition) * 99 / 5800)))


# ---- the channels --------------------------------------------------------------------------------------------

MAX_AUTO_OFF = 1440   # minutes
MAX_PROTECTION = 3680  # watts (a 16 A socket at 230 V)
MAX_GRADUAL = 60      # seconds


def _light_state(light):
    modes = light["modes"]
    if light.get("color_temp") and "color_temp" in modes:
        mode = "color_temp"
    elif "rgb" in modes:
        mode = "rgb"
    else:
        mode = modes[0]
    state = {"on": light["on"], "color_mode": mode}
    if modes != ["onoff"]:
        state["brightness"] = max(1, min(100, light["brightness"])) if type(light.get("brightness")) is int else 100
    if "rgb" in modes:
        state["color"] = color_of(light.get("hue"), light.get("saturation"))
    if "color_temp" in modes:
        low, high = light["ct_range"]
        value = light.get("color_temp") or 0
        state["color_temp"] = int(round(max(1500, min(9000, value)) / 50) * 50) if value else int(round(max(low, 1500) / 50) * 50)
    if light.get("effects"):
        state["effect"] = light.get("effect")
        state["effect_speed"] = light.get("effect_speed") or 50
    return state


def _auto_off_items(auto, own):
    if not auto:
        return []
    return [({"type": "binary", "instance": 1, "category": "config", "label": "Auto-off", "access": ["read", "write"]},
             {"value": auto["enable"]}, dict(own, op="auto_off_enable")),
            ({"type": "number", "instance": 3, "category": "config", "label": "Auto-off after", "min": 1,
              "max": MAX_AUTO_OFF, "step": 1, "unit": "min", "access": ["read", "write"]},
             {"value": max(1, min(MAX_AUTO_OFF, auto["minutes"]))}, dict(own, op="auto_off_minutes")),
            ({"type": "number", "instance": 4, "category": "diagnostic", "label": "Turns off in", "unit": "min",
              "access": ["read"]}, {"value": round(auto["remain"] / 60) if auto.get("remain") is not None else None},
             dict(own, op=None))]


def _outlet_items(outlet, kind, own):
    """One socket's (or a single plug's) capabilities: its switch, meter, timers and protection."""
    items = [({"type": "switch", "device_class": "light" if kind == "switch" else "outlet"}, {"on": outlet["on"]},
              dict(own, op="on"))]
    if any(outlet.get(key) is not None for key in ("power", "voltage", "current", "energy")):
        items.append(({"type": "power_meter"}, {"power": outlet.get("power"), "energy": outlet.get("energy"),
                                                "voltage": outlet.get("voltage"), "current": outlet.get("current")}, dict(own, op=None)))
    if outlet.get("today") is not None or outlet.get("month") is not None:
        items.append(({"type": "number", "instance": 1, "category": "diagnostic", "label": "Energy today", "unit": "kWh",
                       "access": ["read"]}, {"value": outlet.get("today")}, dict(own, op=None)))
        items.append(({"type": "number", "instance": 2, "category": "diagnostic", "label": "Energy this month", "unit": "kWh",
                       "access": ["read"]}, {"value": outlet.get("month")}, dict(own, op=None)))
    if outlet.get("on_time") is not None:
        items.append(({"type": "sensor:uptime", "category": "diagnostic"}, {"value": outlet["on_time"] if outlet["on"] else 0},
                      dict(own, op=None)))
    items += _auto_off_items(outlet.get("auto_off"), own)
    if "overloaded" in outlet:
        items.append(({"type": "binary", "instance": 2, "category": "diagnostic", "label": "Overloaded", "access": ["read"]},
                      {"value": bool(outlet["overloaded"])}, dict(own, op=None)))
    protection = outlet.get("protection")
    if protection:
        items.append(({"type": "binary", "instance": 3, "category": "config", "label": "Overload protection",
                       "access": ["read", "write"]}, {"value": protection["enable"]}, dict(own, op="protection_enable")))
        items.append(({"type": "number", "instance": 5, "category": "config", "label": "Overload limit", "min": 0,
                       "max": MAX_PROTECTION, "step": 1, "unit": "W", "access": ["read", "write"]},
                      {"value": max(0, min(MAX_PROTECTION, protection["watts"]))}, dict(own, op="protection_watts")))
    return items


def _light_items(light, family, kind):
    spec = {"type": "light", "color_modes": light["modes"]}
    if light.get("effects"):
        spec["effects"] = light["effects"]
    items = [(spec, _light_state(light), {"op": "light"})]
    if light.get("effects"):
        app = light.get("app_effect")
        items.append(({"type": "text", "instance": 1, "category": "diagnostic", "label": "Effect from the app", "access": ["read"]},
                      {"value": app["name"] if app else None}, {"op": None}))
    if light.get("on_time") is not None:
        items.append(({"type": "sensor:uptime", "category": "diagnostic"}, {"value": light["on_time"] if light["on"] else 0}, {"op": None}))
    if light.get("presets"):
        values = [str(index) for index in range(1, len(light["presets"]) + 1)]
        items.append(({"type": "enum", "category": "config", "label": "Light preset", "access": ["read", "write"],
                       "values": values, "titles": {value: "Preset %s" % value for value in values}},
                      {"value": _preset_now(light)}, {"op": "preset"}))
    items += _auto_off_items(light.get("auto_off"), {"child": None})
    gradual = light.get("gradual")
    if gradual is not None:
        items.append(({"type": "number", "instance": 1, "category": "config", "label": "Fade-in time", "min": 0, "max": MAX_GRADUAL,
                       "step": 1, "unit": "s", "access": ["read", "write"]}, {"value": min(MAX_GRADUAL, gradual["on"])}, {"op": "gradual_on"}))
        items.append(({"type": "number", "instance": 2, "category": "config", "label": "Fade-out time", "min": 0, "max": MAX_GRADUAL,
                       "step": 1, "unit": "s", "access": ["read", "write"]}, {"value": min(MAX_GRADUAL, gradual["off"])}, {"op": "gradual_off"}))
    fade = light.get("fade")
    if fade is not None:
        items.append(({"type": "number", "instance": 1, "category": "config", "label": "Fade-in time", "min": 0, "max": 10,
                       "step": 0.5, "unit": "s", "access": ["read", "write"]}, {"value": min(10, round(fade["on"] / 500) / 2)}, {"op": "fade_on"}))
        items.append(({"type": "number", "instance": 2, "category": "config", "label": "Fade-out time", "min": 0, "max": 10,
                       "step": 0.5, "unit": "s", "access": ["read", "write"]}, {"value": min(10, round(fade["off"] / 500) / 2)}, {"op": "fade_off"}))
    if family == "iot" and kind == "bulb":  # a legacy bulb takes a transition with each change (kept by the driver)
        items.append(({"type": "number", "instance": 3, "category": "config", "label": "Transition", "min": 0, "max": 10,
                       "step": 0.5, "unit": "s", "access": ["read", "write"]}, {"value": light.get("transition", 0)}, {"op": "transition"}))
    return items


def _preset_now(light):
    """The preset the light shows now (its brightness and colour match one), else None."""
    white = light["modes"] in (["brightness"], ["onoff"])
    for index, preset in enumerate(light.get("presets") or [], 1):
        if preset.get("brightness") != light.get("brightness"):
            continue
        if white or preset.get("color_temp") and preset["color_temp"] == light.get("color_temp") \
                or not preset.get("color_temp") and not light.get("color_temp") \
                and preset.get("hue", 0) == light.get("hue", 0) and preset.get("saturation", 0) == light.get("saturation", 0):
            return str(index)
    return None


def _device_items(view):
    items = []
    if view.get("rssi") is not None:
        items.append(({"type": "sensor:signal", "category": "diagnostic"}, {"value": view["rssi"]}, {"op": None}))
    if view.get("signal_level") is not None:
        items.append(({"type": "number", "instance": 1, "category": "diagnostic", "label": "Signal level", "min": 0, "max": 3,
                       "access": ["read"]}, {"value": view["signal_level"]}, {"op": None}))
    if view.get("ssid"):
        items.append(({"type": "text", "instance": 1, "category": "diagnostic", "label": "Wi-Fi network", "access": ["read"]},
                      {"value": view["ssid"]}, {"op": None}))
    if view.get("time"):
        items.append(({"type": "text", "instance": 2, "category": "diagnostic", "label": "Device time", "access": ["read"]},
                      {"value": view["time"]}, {"op": None}))
    if view.get("cloud") is not None:
        items.append(({"type": "binary", "instance": 1, "category": "diagnostic", "label": "Cloud connection", "access": ["read"]},
                      {"value": view["cloud"]}, {"op": None}))
    if view.get("overheated") is not None:
        items.append(({"type": "binary", "instance": 2, "category": "diagnostic", "label": "Overheated", "access": ["read"]},
                      {"value": view["overheated"]}, {"op": None}))
    if view.get("led") is not None:
        items.append(({"type": "binary", "instance": 3, "category": "config", "label": "LED indicator", "access": ["read", "write"]},
                      {"value": view["led"]}, {"op": "led"}))
    if view.get("child_lock") is not None:
        items.append(({"type": "binary", "instance": 4, "category": "config", "label": "Child lock (its button does not switch)",
                       "access": ["read", "write"]}, {"value": view["child_lock"]}, {"op": "child_lock"}))
    if view.get("auto_update") is not None:
        items.append(({"type": "binary", "instance": 5, "category": "config", "label": "Automatic firmware updates",
                       "access": ["read", "write"]}, {"value": view["auto_update"]}, {"op": "auto_update"}))
    if view.get("firmware"):
        items.append(({"type": "text", "instance": 3, "category": "diagnostic", "label": "Firmware", "access": ["read"]},
                      {"value": view["firmware"] + (", HW %s" % view["hardware"] if view.get("hardware") else "")}, {"op": None}))
    if not view.get("cam") or view["kind"] == "camera":  # the H200 hub has no restart call we know of
        items.append(({"type": "button", "category": "config", "label": "Restart", "confirm": True}, {}, {"op": "reboot"}))
    if view["kind"] == "hub":  # new sensors paired from here (TAPO-58): the hub looks for them, then takes them
        items.append(({"type": "button", "instance": 2, "category": "config", "label": "Pair new sensors"}, {}, {"op": "pair"}))
        items.append(({"type": "enum", "instance": 2, "category": "config", "label": "Sensor pairing", "access": ["read"],
                       "values": list(PAIR_STATES),
                       "titles": {"searching": "Searching (put the sensor into pairing mode)", "added": "Sensor added",
                                  "none_found": "No sensor found in pairing mode", "failed": "The hub refused it"}},
                      {"value": view.get("pairing")}, {"op": None}))
    return items


def _alarm_items(alarm):
    """A hub's siren: sounding (switched from here), its sound, volume and how long it sounds."""
    items = [({"type": "binary", "instance": 1, "category": "main", "label": "Siren", "tile": True, "access": ["read", "write"]},
              {"value": alarm.get("on")}, {"op": "alarm"})]
    sounds = alarm.get("sounds") or ([alarm["sound"]] if alarm.get("sound") else [])
    if sounds:
        items.append(({"type": "enum", "instance": 1, "category": "config", "label": "Siren sound", "access": ["read", "write"],
                       "values": [slug(item) for item in sounds], "titles": {slug(item): item for item in sounds}},
                      {"value": slug(alarm["sound"]) if alarm.get("sound") else None}, {"op": "alarm_sound", "sounds": sounds}))
    if alarm.get("volume") is not None:
        items.append(({"type": "enum", "instance": 2, "category": "config", "label": "Siren volume", "access": ["read", "write"],
                       "values": list(alarm.get("volumes") or ALARM_VOLUMES),
                       "titles": {key: title for key, title in (("mute", "Mute"), ("low", "Low"), ("normal", "Normal"),
                                                                ("high", "High")) if key in (alarm.get("volumes") or ALARM_VOLUMES)}},
                      {"value": alarm["volume"]}, {"op": "alarm_volume"}))
    if alarm.get("duration") is not None:
        items.append(({"type": "number", "instance": 1, "category": "config", "label": "Siren sounds for", "min": 1,
                       "max": MAX_ALARM_SECONDS, "step": 1, "unit": "s", "access": ["read", "write"]},
                      {"value": max(1, min(MAX_ALARM_SECONDS, alarm["duration"]))}, {"op": "alarm_duration"}))
    if alarm.get("source"):
        items.append(({"type": "text", "instance": 1, "category": "diagnostic", "label": "Siren started by", "access": ["read"]},
                      {"value": alarm["source"]}, {"op": None}))
    return items


def _sensor_items(sensor):
    """One hub sensor's capabilities: what it senses, then its battery, signal and report interval."""
    own, kind = {"child": sensor["child"]}, sensor["kind"]
    items = []
    if kind == "contact":
        items.append(({"type": "sensor:contact"}, {"value": sensor.get("open")}, dict(own, op=None)))
    elif kind == "motion":
        items.append(({"type": "sensor:motion"}, {"value": sensor.get("detected")}, dict(own, op=None)))
    elif kind == "smoke":
        items.append(({"type": "sensor:smoke"}, {"value": sensor.get("smoke")}, dict(own, op=None)))
    elif kind == "leak":
        items.append(({"type": "sensor:leak"}, {"value": sensor.get("leak")}, dict(own, op=None)))
        items.append(({"type": "enum", "instance": 1, "category": "diagnostic", "label": "Leak state", "access": ["read"],
                       "values": ["normal", "water_leak", "drying"],
                       "titles": {"normal": "Dry", "water_leak": "Water leak", "drying": "Drying"}},
                      {"value": sensor.get("leak_status")}, dict(own, op=None)))
        if sensor.get("alarm") is not None:
            items.append(({"type": "binary", "instance": 1, "category": "diagnostic", "label": "Sounding its alarm",
                           "access": ["read"]}, {"value": sensor["alarm"]}, dict(own, op=None)))
        items.append(({"type": "text", "instance": 1, "category": "diagnostic", "label": "Last leak", "access": ["read"]},
                      {"value": time.strftime("%Y-%m-%d %H:%M", time.localtime(sensor["leak_at"]))
                       if sensor.get("leak_at") else None}, dict(own, op=None)))
    elif kind == "climate":
        items.append(({"type": "sensor:temperature"}, {"value": sensor.get("temperature")}, dict(own, op=None)))
        items.append(({"type": "sensor:humidity"}, {"value": sensor.get("humidity")}, dict(own, op=None)))
        items.append(({"type": "enum", "instance": 1, "category": "config", "label": "Display unit", "access": ["read", "write"],
                       "values": ["celsius", "fahrenheit"], "titles": {"celsius": "°C", "fahrenheit": "°F"}},
                      {"value": sensor.get("unit")}, dict(own, op="temp_unit")))
        for instance, key, label, unit in ((1, "temp_warning", "Out of the comfort temperature by", "°C"),
                                           (2, "humidity_warning", "Out of the comfort humidity by", "%")):
            items.append(({"type": "number", "instance": instance, "category": "diagnostic", "label": label, "unit": unit,
                           "access": ["read"]}, {"value": sensor.get(key)}, dict(own, op=None)))
    elif kind == "trv":
        items.append(({"type": "climate", "modes": ["off", "heat"], "min": sensor["min"], "max": sensor["max"], "step": 0.5},
                      {"on": sensor.get("on"), "mode": None if sensor.get("on") is None else "heat" if sensor["on"] else "off",
                       "target_temperature": sensor.get("target"), "current_temperature": sensor.get("temperature")},
                      dict(own, op="trv")))
        items.append(({"type": "enum", "instance": 1, "category": "diagnostic", "label": "Valve", "access": ["read"],
                       "values": list(TRV_ACTIONS), "titles": {"idle": "Idle", "heating": "Heating", "calibrating": "Calibrating",
                                                               "off": "Frost protection only"}},
                      {"value": sensor.get("action")}, dict(own, op=None)))
        if sensor.get("offset") is not None:
            items.append(({"type": "number", "instance": 1, "category": "config", "label": "Temperature correction",
                           "min": -TEMP_OFFSET, "max": TEMP_OFFSET, "step": 1, "unit": "°C", "access": ["read", "write"]},
                          {"value": sensor["offset"]}, dict(own, op="temp_offset")))
        if sensor.get("child_lock") is not None:
            items.append(({"type": "binary", "instance": 1, "category": "config", "label": "Child lock (the valve's own buttons do nothing)",
                           "access": ["read", "write"]}, {"value": sensor["child_lock"]}, dict(own, op="child_protection")))
        if sensor.get("battery") is not None:
            items.append(({"type": "sensor:battery", "category": "diagnostic"}, {"value": sensor["battery"]}, dict(own, op=None)))
    elif kind == "button":
        items.append(({"type": "event", "events": ["single_push", "double_push", "rotate_left", "rotate_right"]},
                      sensor.get("presses") or {"event": None, "count": 0, "at": None}, dict(own, op=None)))
    if sensor.get("low_battery") is not None:
        items.append(({"type": "sensor:battery_low", "category": "diagnostic"}, {"value": sensor["low_battery"]}, dict(own, op=None)))
    if sensor.get("rssi") is not None:
        items.append(({"type": "sensor:signal", "category": "diagnostic"}, {"value": sensor["rssi"]}, dict(own, op=None)))
    if sensor.get("report_interval") is not None:
        items.append(({"type": "number", "instance": 9, "category": "diagnostic", "label": "Reports every", "unit": "s",
                       "access": ["read"]}, {"value": sensor["report_interval"]}, dict(own, op=None)))
    items.append(({"type": "binary", "instance": 9, "category": "diagnostic", "label": "Reachable by the hub", "access": ["read"]},
                  {"value": sensor.get("online")}, dict(own, op=None)))
    items.append(({"type": "button", "instance": 9, "category": "config", "label": "Remove from the hub", "confirm": True},
                  {}, dict(own, op="unpair")))
    if sensor.get("firmware"):
        items.append(({"type": "text", "instance": 9, "category": "diagnostic", "label": "Firmware", "access": ["read"]},
                      {"value": sensor["firmware"] + (" (%s)" % sensor["model"] if sensor.get("model") else "")}, dict(own, op=None)))
    return items


def channels(view, transition=0, effect_speed=None, camera=None):
    """The one view of a device -> [(channel index, label, name, [(capability spec, state, mapping)])]: the socket(s)
    or the light from 1, the device's own channel last (DEVICE_CHANNEL). The mapping tells calls_for what to send."""
    layout = []
    family = view["family"]
    if view.get("light"):
        light = dict(view["light"], transition=transition, effect_speed=effect_speed)
        items = _light_items(light, family, view["kind"])
        meter = view.get("meter") or {}
        if any(meter.get(key) is not None for key in ("power", "voltage", "current", "energy")):
            items.insert(1, ({"type": "power_meter"}, {key: meter.get(key) for key in ("power", "energy", "voltage", "current")}, {"op": None}))
        layout.append((1, None, None, items))
    elif view["kind"] == "hub":
        layout.append((1, None, "Siren", _alarm_items(view.get("alarm") or {})))
        for sensor in view.get("sensors") or []:
            layout.append((sensor_channel(sensor["child"]), sensor["kind"], sensor.get("name"), _sensor_items(sensor)))
    elif view["kind"] == "vacuum":
        layout.append((1, None, None, _vacuum_items(view.get("vacuum") or {})))
    elif view["kind"] == "camera":
        layout.append((1, None, None, _camera_items(view, camera or {"supported": [], "state": {}, "events": {}})))
        if view.get("alarm"):
            layout.append((2, None, "Siren", _alarm_items(view["alarm"])))
    elif view["kind"] == "strip":
        for number, outlet in enumerate(view["outlets"], 1):
            layout.append((number, "Socket %d" % number, outlet.get("name"),
                           _outlet_items(outlet, "plug", {"child": outlet["child"]})))
    else:
        for outlet in view["outlets"][:1]:
            layout.append((1, None, None, _outlet_items(outlet, view["kind"], {"child": None})))
    layout.append((DEVICE_CHANNEL, None, "Device", _device_items(view)))
    return layout


# ---- commands ------------------------------------------------------------------------------------------------


def _set_light_smart(values, light):
    params = {}
    if "on" in values:
        params["device_on"] = values["on"]
    if "brightness" in values:
        params["brightness"] = values["brightness"]
    if "color" in values:
        params["hue"], params["saturation"] = hue_of(values["color"])
        params["color_temp"] = 0
    if "color_temp" in values:
        low, high = light["ct_range"]
        params["color_temp"] = max(low, min(high, values["color_temp"]))
    if any(key in params for key in ("brightness", "hue", "color_temp")) and "device_on" not in params and not light.get("on"):
        params["device_on"] = True  # a colour or brightness switches a light that is off on (as the app does)
    return params


def _set_light_iot(values, light, transition_ms):
    state = {"ignore_default": 1, "transition_period": int(transition_ms or 0)}
    if "on" in values:
        state["on_off"] = 1 if values["on"] else 0
    if "brightness" in values:
        state["brightness"] = values["brightness"]
    if "color" in values:
        state["hue"], state["saturation"] = hue_of(values["color"])
        state["color_temp"] = 0
    if "color_temp" in values:
        state["color_temp"] = max(2500, min(9000, values["color_temp"]))
    if "on_off" not in state:
        state["on_off"] = 1
    return state


def calls_for(view, mapping, values=None, action=None, transition_ms=0, effect_speed=None):
    """A checked command on one capability -> the requests that do it: [("smart", method, params, child)] or
    [("iot", payload)]; None when it cannot be done this way."""
    op, values = mapping.get("op"), values or {}
    child = mapping.get("child")
    value = values.get("value")
    smart = view["family"] == "smart"
    light = view.get("light") or {}
    if op == "reboot" and action == "press":
        if smart:
            return [("smart", "device_reboot", {"delay": 1}, None)]
        return [("iot", {iot_modules({"light_state": 1} if view["kind"] == "bulb" else {})["system"]: {"reboot": {"delay": 1}}})]
    vacuum = view.get("vacuum") or {}
    if op == "vacuum" and smart and vacuum:
        if action == "start":
            if vacuum.get("paused"):
                return [("smart", "setRobotPause", {"pause": False}, None)]
            return [("smart", "setSwitchClean", {"clean_mode": 0, "clean_on": True, "clean_order": True, "force_clean": False}, None)]
        if action == "pause":
            if vacuum.get("returning"):
                return [("smart", "setSwitchCharge", {"switch_charge": False}, None)]
            return [("smart", "setRobotPause", {"pause": True}, None)]
        if action == "return_home":
            return [("smart", "setSwitchCharge", {"switch_charge": True}, None)]
        if action == "locate" and vacuum.get("locate"):
            return [("smart", "playSelectAudio", {"audio_type": "seek_me"}, None)]
        if action is None and values.get("fan_speed") in FAN_SPEEDS:
            return [("smart", "setCleanAttr", {"suction": FAN_SPEEDS.index(values["fan_speed"]) + 1, "type": "global"}, None)]
        if action is None and set(values) <= {"mode"}:
            return []  # one cleaning mode ("standard"): nothing to change
        return None
    if op == "detection" and view.get("cam") and type(value) is bool:
        return [("smart", "set_detection", {"index": mapping["index"], "on": value}, None)]
    if op == "water" and smart and value in WATER_LEVELS:
        return [("smart", "setCleanAttr", {"cistern": WATER_LEVELS.index(value), "type": "global"}, None)]
    if op == "passes" and smart and type(value) in (int, float) and 1 <= value <= 3:
        return [("smart", "setCleanAttr", {"clean_number": int(value), "type": "global"}, None)]
    if op == "carpet" and smart and type(value) is bool:
        return [("smart", "setCarpetClean", {"carpet_clean_prefer": "boost" if value else "normal"}, None)]
    if op == "vacuum_lock" and smart and type(value) is bool:
        return [("smart", "setChildLockInfo", {"child_lock_status": value}, None)]
    if op == "volume" and smart and type(value) in (int, float) and 0 <= value <= 100:
        return [("smart", "setVolume", {"volume": int(value)}, None)]
    if op == "empty" and smart and action == "press":
        return [("smart", "setSwitchDustCollection", {"switch_dust_collection": True}, None)]
    if op == "dust" and smart and value in DUST_MODES:
        if value == "off":
            return [("smart", "setDustCollectionInfo", {"auto_dust_collection": False, "dust_collection_mode": 0}, None)]
        return [("smart", "setDustCollectionInfo", {"auto_dust_collection": True, "dust_collection_mode": DUST_MODES.index(value) - 1}, None)]
    if op == "reset_part" and smart and action == "press":
        field = next((field for key, field, _, _ in CONSUMABLES if key == mapping.get("part")), None)
        return [("smart", "resetConsumablesTime", {"reset_list": [field[:-len("_time")]]}, None)] if field else None
    if action is not None:
        return None
    if op == "on":
        if smart:
            return [("smart", "set_device_info", {"device_on": values["on"]}, child)]
        payload = {"system": {"set_relay_state": {"state": 1 if values["on"] else 0}}}
        if child:
            payload["context"] = {"child_ids": [child]}
        return [("iot", payload)]
    if op == "light":
        if "effect" in values or ("effect_speed" in values and light.get("effect")):
            name = values.get("effect", light.get("effect"))
            if name is None:  # steady: our effect, or the one started in the app, stops
                running = EFFECTS[light["effect"]]["id"] if light.get("effect") else (light.get("app_effect") or {}).get("id", "")
                rule = {"custom": 1, "id": running, "enable": 0}
                calls = [("smart", "set_lighting_effect", rule, None)]
            else:
                if name not in EFFECTS:
                    return None
                calls = [("smart", "set_lighting_effect", effect_rule(name, values.get("brightness", light.get("brightness")),
                                                                     values.get("effect_speed", effect_speed)), None)]
            rest = {key: item for key, item in values.items() if key not in ("effect", "effect_speed", "brightness")}
            if rest:
                calls.append(("smart", "set_device_info", _set_light_smart(rest, light), None))
            elif not light.get("on") and name is not None:
                calls.append(("smart", "set_device_info", {"device_on": True}, None))
            return calls
        if smart:
            return [("smart", "set_device_info", _set_light_smart(values, light), None)]
        if view["kind"] == "dimmer":  # a legacy dimmer switch: its relay and its own brightness call
            calls = []
            if "brightness" in values:
                calls.append(("iot", {DIMMER_SERVICE: {"set_brightness": {"brightness": values["brightness"]}}}))
            if "on" in values or not light.get("on"):
                calls.append(("iot", {"system": {"set_relay_state": {"state": 1 if values.get("on", True) else 0}}}))
            return calls
        return [("iot", {BULB_SERVICE: {"transition_light_state": _set_light_iot(values, light, transition_ms)}})]
    if op == "preset":
        presets = light.get("presets") or []
        if not value or not value.isdigit() or not 1 <= int(value) <= len(presets):
            return None
        preset = presets[int(value) - 1]
        if smart:
            params = {key: preset[key] for key in ("brightness", "hue", "saturation", "color_temp") if key in preset}
            return [("smart", "set_device_info", dict(params, device_on=True), None)]
        state = {key: preset[key] for key in ("brightness", "hue", "saturation", "color_temp") if key in preset}
        return [("iot", {BULB_SERVICE: {"transition_light_state": dict(state, on_off=1, ignore_default=1,
                                                                           transition_period=int(transition_ms or 0))}})]
    if op == "led":
        if smart:
            return [("smart", "set_led_info", {"led_rule": "always" if value else "never"}, None)]
        return [("iot", {"system": {"set_led_off": {"off": 0 if value else 1}}})]
    alarm = view.get("alarm") or {}
    if op == "alarm" and smart:
        return [("smart", "play_alarm" if value else "stop_alarm", {}, None)]
    if op in ("alarm_sound", "alarm_volume", "alarm_duration") and smart and alarm:
        sounds = mapping.get("sounds") or alarm.get("sounds") or []
        params = {"type": alarm.get("sound"), "volume": alarm.get("volume") or "normal", "duration": alarm.get("duration") or 30}
        if op == "alarm_sound":
            params["type"] = next((item for item in sounds if slug(item) == value), None)
            if params["type"] is None:
                return None
        elif op == "alarm_volume":
            params["volume"] = value
        else:
            params["duration"] = int(value)
        return [("smart", "set_alarm_configure", params, None)]
    if op == "temp_unit" and smart and child:
        return [("smart", "set_device_info", {"temp_unit": value}, child)]
    if op == "trv" and smart and child:  # a radiator valve: on is heating to its target, off its frost protection
        params = {}
        on = values.get("on")
        if values.get("mode") in ("off", "heat"):
            on = values["mode"] == "heat"
        if on is not None:
            params["frost_protection_on"] = not on
        if values.get("target_temperature") is not None:
            params["target_temp"] = values["target_temperature"]
            params.setdefault("frost_protection_on", False)  # a new target heats (as in the app)
        return [("smart", "set_device_info", params, child)] if params else None
    if op == "temp_offset" and smart and child and type(value) in (int, float) and abs(value) <= TEMP_OFFSET:
        return [("smart", "set_device_info", {"temp_offset": int(value)}, child)]
    if op == "child_protection" and smart and child and type(value) is bool:
        return [("smart", "set_device_info", {"child_protection": value}, child)]
    if op == "auto_update" and smart:
        return [("smart", "set_auto_update_info", {"enable": bool(value)}, None)]
    if op == "child_lock" and smart:
        return [("smart", "set_child_protection", {"enable": bool(value)}, None)]
    outlet = next((item for item in view.get("outlets") or [] if item.get("child") == child), {})
    auto = outlet.get("auto_off") or (light.get("auto_off") if child is None else None)
    if op in ("auto_off_enable", "auto_off_minutes") and smart and auto:
        params = {"enable": bool(value) if op == "auto_off_enable" else auto["enable"],
                  "delay_min": int(value) if op == "auto_off_minutes" else auto["minutes"]}
        return [("smart", "set_auto_off_config", params, child)]
    if op in ("protection_enable", "protection_watts") and smart and outlet.get("protection"):
        protection = outlet["protection"]
        params = {"enabled": bool(value) if op == "protection_enable" else protection["enable"],
                  "protection_power": int(value) if op == "protection_watts" else protection["watts"]}
        return [("smart", "set_protection_power", params, child)]
    if op in ("gradual_on", "gradual_off") and smart and light.get("gradual") is not None:
        key = "on_state" if op == "gradual_on" else "off_state"
        return [("smart", "set_on_off_gradually_info", {key: {"enable": value > 0, "duration": int(value) if value > 0 else 1}}, None)]
    if op in ("fade_on", "fade_off") and not smart:
        method = "set_fade_on_time" if op == "fade_on" else "set_fade_off_time"
        return [("iot", {DIMMER_SERVICE: {method: {"fadeTime": int(round(value * 1000))}}})]
    return None
