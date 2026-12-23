"""Xiaomi (Mi Home) cameras: the messages only, no network (see NOTES.md for the sources).

Four protocols meet here:

- **The Xiaomi cloud** (`api.io.mi.com`): the account's login (`account.xiaomi.com`, answers start with
  "&&&START&&&"), then signed and RC4-encrypted API calls (`signed_request` / `open_answer`): the device list, the
  MIoT properties and actions, and the keys of a camera's video session (`/v2/device/miss_get_vendor`).
- **miIO** on UDP 54321 (`miio_packet` / `miio_open`): a device's properties on the home network, AES-128-CBC with the
  device's own token (from the device list). Its "hello" finds the Xiaomi devices of the network.
- **CS2**, the P2P link of the camera's video (UDP 32108, or TCP on the same port): LAN search, punch, then data
  frames ("DRW") on channels: 0 commands, 2 media, 3 sound to the camera's speaker.
- **MISS** over CS2: the session's login (the app key the cloud signed), then commands and media encrypted with
  ChaCha20 under the NaCl box key of the app's and the camera's X25519 keys.

Pure Python (plus `cryptography` for X25519, ChaCha20 and AES, imported where needed): the Dev Tool's browser runs it.
"""

import base64
import hashlib
import json
import os
import struct
import time

# ---- the cloud ---------------------------------------------------------------------------------------------------

LOGIN_SID = "xiaomiio"
LOGIN_PREFIX = b"&&&START&&&"
# The regions of the Mi Home app (its server): the account is one, its devices live in the region of the app.
REGIONS = ("de", "cn", "us", "sg", "ru", "in", "i2", "tw")
CAMERA_KINDS = (".camera.", ".cateye.", ".feeder.")  # a pet feeder has a camera too


def api_base(region):
    """The API's address for a region (China: no prefix)."""
    return "https://api.io.mi.com/app" if region == "cn" else "https://%s.api.io.mi.com/app" % region


def password_hash(password):
    return hashlib.md5(password.encode("utf-8")).hexdigest().upper()


def login_answer(body):
    """A login page's JSON answer (after "&&&START&&&"); ValueError when it is not one."""
    if isinstance(body, str):
        body = body.encode("utf-8")
    if not body.startswith(LOGIN_PREFIX):
        raise ValueError("not a login answer")
    return json.loads(body[len(LOGIN_PREFIX):].decode("utf-8"))


def rc4(key, data):
    """RC4 with the first 1024 bytes of its stream dropped (the Xiaomi API's cipher)."""
    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + key[i % len(key)]) & 0xFF
        state[i], state[j] = state[j], state[i]
    i = j = 0
    out = bytearray()
    for index in range(1024 + len(data)):
        i = (i + 1) & 0xFF
        j = (j + state[i]) & 0xFF
        state[i], state[j] = state[j], state[i]
        if index >= 1024:
            out.append(data[index - 1024] ^ state[(state[i] + state[j]) & 0xFF])
    return bytes(out)


def nonce(now=None, random=None):
    """12 bytes: 8 random, then the minute (big-endian)."""
    minute = int((time.time() if now is None else now) // 60)
    return (random if random is not None else os.urandom(8)) + struct.pack(">I", minute & 0xFFFFFFFF)


def signed_nonce(ssecurity, nonce_bytes):
    return hashlib.sha256(ssecurity + nonce_bytes).digest()


def _signature(method, path, fields, key):
    text = "%s&%s&data=%s" % (method, path, fields["data"])
    if "rc4_hash__" in fields:
        text += "&rc4_hash__=" + fields["rc4_hash__"]
    text += "&" + base64.b64encode(key).decode("ascii")
    return base64.b64encode(hashlib.sha1(text.encode("utf-8")).digest()).decode("ascii")


def signed_request(path, params, ssecurity, nonce_bytes=None, method="POST"):
    """The form of an API call (`path` e.g. "/v2/home/device_list_page", `params` its JSON object) ->
    (form fields, the key that opens its answer). A GET (the camera service's) sends the same fields in its query."""
    nonce_bytes = nonce_bytes or nonce()
    key = signed_nonce(ssecurity, nonce_bytes)
    fields = {"data": json.dumps(params, separators=(",", ":"))}
    fields["rc4_hash__"] = _signature(method, path, fields, key)
    fields = {name: base64.b64encode(rc4(key, value.encode("utf-8"))).decode("ascii") for name, value in fields.items()}
    fields["signature"] = _signature(method, path, fields, key)
    fields["_nonce"] = base64.b64encode(nonce_bytes).decode("ascii")
    return fields, key


def open_answer(body, key, field="result"):
    """An API call's answer -> its "result" (the camera service's: its "data"); ValueError when it cannot be read,
    CloudRefused when it says no."""
    plain = rc4(key, base64.b64decode(body))
    answer = json.loads(plain.decode("utf-8"))
    if answer.get("code") != 0:
        raise CloudRefused(answer.get("code"), answer.get("message") or answer.get("description") or "")
    return answer.get(field)


# ---- the camera's events (Mi Home's event list) ---------------------------------------------------------------

EVENT_LIST = "/common/app/get/eventlist"
# Mi Home's words in an event's type -> the catalogue's events (first match). "IgnoreEvent" is a movement the
# camera itself did not alert on: left out. Seen on real cameras (2026-12-09): ObjectMotion, PeopleMotion,
# IgnoreEvent; the others are from the cameras' specs (car, pet, baby cry, fence), not yet seen.
EVENT_WORDS = (("ignore", None), ("people", "person"), ("person", "person"), ("human", "person"), ("face", "face"),
               ("car", "vehicle"), ("vehicle", "vehicle"), ("pet", "animal"), ("cry", "cry"), ("fence", "intrusion"),
               ("motion", "motion"))


def camera_api_base(region):
    """The camera service's address (its event list): its own host, a GET signed as the API's calls."""
    return "https://business.smartcamera.api.io.mi.com" if region == "cn" \
        else "https://%s.business.smartcamera.api.io.mi.com" % region


def event_list_params(did, miot_model, region, since, until, limit=20):
    """The event list's question: a camera's events from `since` until `until` (Unix seconds), newest first."""
    return {"did": did, "model": miot_model, "doorBell": False, "eventType": "Default", "needMerge": True,
            "sortType": "DESC", "region": region.upper(), "language": "en_US", "beginTime": int(since * 1000),
            "endTime": int(until * 1000), "limit": limit}


def event_name(word):
    lower = word.lower()
    return next((name for part, name in EVENT_WORDS if part in lower), "motion")


def camera_events(data):
    """The event list's answer (its "data") -> [{"id", "at" (s), "lens", "events" (catalogue names), "seconds"}],
    as it came (newest first). A lens is the event's channel: none or "0" the first, "10" the second."""
    found = []
    for item in (data or {}).get("thirdPartPlayUnits") or []:
        try:
            at = int(item["createTime"]) / 1000
        except (KeyError, TypeError, ValueError):
            continue
        channel = item.get("channel")
        lens = int(channel) // 10 + 1 if isinstance(channel, str) and channel.isdigit() else 1
        events = []
        for word in str(item.get("eventType") or "").split(":"):
            name = event_name(word) if word else None
            if name and name not in events:
                events.append(name)
        if not events:
            continue
        seconds = item.get("duration")
        found.append({"id": "%s/%s/%s" % (item["createTime"], channel or "", item.get("eventType")), "at": at, "lens": lens, "events": events,
                      "seconds": seconds if isinstance(seconds, (int, float)) else None})
    return found


def seal_answer(result, key, code=0, message="ok"):
    """What the cloud sends back (the mock's side of open_answer)."""
    plain = json.dumps({"code": code, "message": message, "result": result}).encode("utf-8")
    return base64.b64encode(rc4(key, plain)).decode("ascii")


def open_request(fields, path, ssecurity):
    """The cloud's side of signed_request (the mock's): -> (params, key); ValueError on a wrong signature."""
    nonce_bytes = base64.b64decode(fields["_nonce"])
    key = signed_nonce(ssecurity, nonce_bytes)
    if _signature("POST", path, fields, key) != fields.get("signature"):
        raise ValueError("wrong signature")
    data = rc4(key, base64.b64decode(fields["data"])).decode("utf-8")
    return json.loads(data), key


class CloudRefused(Exception):
    def __init__(self, code, message):
        super().__init__("%s: %s" % (code, message))
        self.code, self.message = code, message


def is_camera(model):
    return isinstance(model, str) and any(kind in model for kind in CAMERA_KINDS)


def listed(result):
    """The device list's answer -> every device in it: [{"did", "model", "ip"}] (cameras or not)."""
    return [{"did": str(item.get("did") or ""), "model": str(item.get("model") or ""), "ip": item.get("localip") or ""}
            for item in (result or {}).get("list") or [] if isinstance(item, dict)]


def devices_of(result):
    """The device list's answer -> [{"did", "model", "name", "ip", "token", "online"}] of its cameras."""
    found = []
    for item in (result or {}).get("list") or []:
        if not isinstance(item, dict) or not is_camera(item.get("model")):
            continue
        found.append({"did": str(item.get("did") or ""), "model": item.get("model"), "name": item.get("name") or "",
                      "ip": item.get("localip") or "", "token": item.get("token") or "",
                      "online": item.get("isOnline") is not False})
    return found


def prop_get(did, wanted):
    """The cloud call reading MIoT properties: wanted [(siid, piid)]."""
    return {"params": [{"did": did, "siid": siid, "piid": piid} for siid, piid in wanted]}


def prop_set(did, siid, piid, value):
    return {"params": [{"did": did, "siid": siid, "piid": piid, "value": value}]}


def action(did, siid, aiid, arguments=()):
    return {"params": {"did": did, "siid": siid, "aiid": aiid, "in": list(arguments)}}


def values_of(result):
    """{(siid, piid): value} of a property answer (cloud or miIO); a property that failed is left out."""
    found = {}
    for item in result or []:
        if isinstance(item, dict) and item.get("code", 0) == 0 and "value" in item:
            found[(item.get("siid"), item.get("piid"))] = item["value"]
    return found


def vendor_request(did, app_public):
    return {"app_pubkey": app_public.hex(), "did": did, "support_vendors": "TUTK_CS2_MTP"}


VENDORS = {1: "tutk", 3: "agora", 4: "cs2", 6: "mtp"}


def vendor_of(result):
    """The session keys' answer -> {"vendor", "device_public" (bytes), "sign"}."""
    vendor = (result or {}).get("vendor") or {}
    return {"vendor": VENDORS.get(vendor.get("vendor"), str(vendor.get("vendor"))),
            "device_public": bytes.fromhex(result["public_key"]), "sign": result["sign"]}


# ---- MISS encryption ---------------------------------------------------------------------------------------------

def _rotl(value, count):
    return ((value << count) | (value >> (32 - count))) & 0xFFFFFFFF


def hsalsa20(key, nonce16):
    """The HSalsa20 core (what NaCl's box uses to make its key from the X25519 secret)."""
    constants = struct.unpack("<4I", b"expand 32-byte k")
    k = struct.unpack("<8I", key)
    n = struct.unpack("<4I", nonce16)
    x = [constants[0], k[0], k[1], k[2], k[3], constants[1], n[0], n[1], n[2], n[3], constants[2],
         k[4], k[5], k[6], k[7], constants[3]]
    for _ in range(10):
        for a, b, c, d in ((0, 4, 8, 12), (5, 9, 13, 1), (10, 14, 2, 6), (15, 3, 7, 11),
                           (0, 1, 2, 3), (5, 6, 7, 4), (10, 11, 8, 9), (15, 12, 13, 14)):
            x[b] ^= _rotl((x[a] + x[d]) & 0xFFFFFFFF, 7)
            x[c] ^= _rotl((x[b] + x[a]) & 0xFFFFFFFF, 9)
            x[d] ^= _rotl((x[c] + x[b]) & 0xFFFFFFFF, 13)
            x[a] ^= _rotl((x[d] + x[c]) & 0xFFFFFFFF, 18)
    return struct.pack("<8I", x[0], x[5], x[10], x[15], x[6], x[7], x[8], x[9])


def new_keys():
    """An app key pair for one camera session -> (public, private), 32 bytes each."""
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
    private = X25519PrivateKey.generate()
    return (private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
            private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()))


def shared_key(their_public, my_private):
    """NaCl box's precomputed key: HSalsa20 of the X25519 secret."""
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    secret = X25519PrivateKey.from_private_bytes(my_private).exchange(X25519PublicKey.from_public_bytes(their_public))
    return hsalsa20(secret, bytes(16))


def _chacha(key, nonce8, data):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
    # cryptography's ChaCha20 nonce: a 4-byte block counter, then the 12-byte nonce (4 zero bytes and the 8 sent).
    return Cipher(algorithms.ChaCha20(key, bytes(8) + nonce8), mode=None).encryptor().update(data)


def seal(key, data, nonce8=None):
    """MISS encryption: 8 random bytes, then ChaCha20 of the data under them."""
    nonce8 = nonce8 or os.urandom(8)
    return nonce8 + _chacha(key, nonce8, data)


def unseal(key, data):
    if len(data) < 8:
        raise ValueError("too short")
    return _chacha(key, data[:8], data[8:])


# ---- CS2 ----------------------------------------------------------------------------------------------------------

CS2_PORT = 32108
MAGIC, MAGIC_DRW, MAGIC_TCP = 0xF1, 0xD1, 0x68
LAN_SEARCH, PUNCH, READY_UDP, READY_TCP = 0x30, 0x41, 0x42, 0x43
DRW, DRW_ACK, PING, PONG, CLOSE, CLOSE_ACK = 0xD0, 0xD1, 0xE0, 0xE1, 0xF0, 0xF1
CH_COMMAND, CH_MEDIA, CH_SPEAKER = 0, 2, 3


def message(kind, body=b""):
    return bytes([MAGIC, kind]) + struct.pack(">H", len(body)) + body


def lan_search():
    return message(LAN_SEARCH)


def drw(channel, sequence, payload):
    """A data frame: `payload` is one or more items, each its 4-byte big-endian length first."""
    return message(DRW, bytes([MAGIC_DRW, channel]) + struct.pack(">H", sequence & 0xFFFF) + payload)


def drw_ack(channel, sequence):
    return message(DRW_ACK, bytes([MAGIC_DRW, channel]) + struct.pack(">HH", 1, sequence & 0xFFFF))


def item(data):
    return struct.pack(">I", len(data)) + data


def parse_message(data):
    """A CS2 message (one UDP datagram or TCP frame) -> (kind, body); ValueError when it is not one. Its own length
    field is not trusted: the body is the rest of what came (as go2rtc reads it)."""
    if len(data) < 4 or data[0] != MAGIC:
        raise ValueError("not a CS2 message")
    return data[1], data[4:]


def parse_drw(body):
    """A data frame's body -> (channel, sequence, payload)."""
    if len(body) < 4 or body[0] != MAGIC_DRW:
        raise ValueError("not a data frame")
    return body[1], struct.unpack(">H", body[2:4])[0], body[4:]


def parse_ack(body):
    """An acknowledgement's body -> (channel, [sequence])."""
    count = struct.unpack(">H", body[2:4])[0]
    return body[1], [struct.unpack(">H", body[4 + 2 * index:6 + 2 * index])[0] for index in range(count)]


def tcp_frame(data):
    """A CS2 message over TCP: its length, the TCP magic, 5 bytes of nothing, the message."""
    return struct.pack(">H", len(data)) + bytes([MAGIC_TCP]) + bytes(5) + data


class Items:
    """A channel's byte stream -> its items (each sent with its length first), in order."""

    def __init__(self):
        self.buffer = b""

    def push(self, data):
        self.buffer += data
        found = []
        while len(self.buffer) >= 4:
            size = struct.unpack(">I", self.buffer[:4])[0]
            if len(self.buffer) < 4 + size:
                break
            found.append(self.buffer[4:4 + size])
            self.buffer = self.buffer[4 + size:]
        return found


# ---- MISS ---------------------------------------------------------------------------------------------------------

AUTH_REQ, AUTH_RES = 0x100, 0x101
VIDEO_START, VIDEO_STOP, AUDIO_START, AUDIO_STOP = 0x102, 0x103, 0x104, 0x105
SPEAKER_START, SPEAKER_STARTED, SPEAKER_STOP = 0x106, 0x107, 0x108
MOTOR, MOTOR_RES = 0x112, 0x113
ENCODED = 0x1001
CODEC_H264, CODEC_H265, CODEC_PCM, CODEC_PCMU, CODEC_PCMA, CODEC_OPUS = 4, 5, 1024, 1026, 1027, 1032
VIDEO_CODECS = {CODEC_H264: "H264", CODEC_H265: "H265"}
AUDIO_CODECS = {CODEC_PCMA: "PCMA", CODEC_PCMU: "PCMU", CODEC_OPUS: "OPUS", CODEC_PCM: "PCM"}
MOTOR_STEPS = {"left": 1, "right": 2, "up": 3, "down": 4}
HEADER = 32
# The speaker's codec where it is not the sound the camera sends: 16-bit PCM, or Opus in 40 ms packets.
SPEAKER_CODECS = {"isa.camera.hlc6": "PCM", "isa.camera.df3": "PCM", "isa.camera.isc5c1": "PCM",
                  "chuangmi.camera.72ac1": "OPUS"}
# Media times that are not milliseconds: in seconds or none (the controller's clock is used), or microseconds.
CLOCK_TIME = ("isa.camera.df3", "isa.camera.isc5c1", "loock.cateye.v02")
MICROSECONDS = ("yunlu.door.sd2106",)


def media_ms(model, media):
    """A media item's time in milliseconds, as its model tells it."""
    if model in CLOCK_TIME:
        return int(time.time() * 1000)
    return media["ms"] // 1000 if model in MICROSECONDS else media["ms"]


def sample_rate(flags):
    """An audio item's sample rate from its flags (8 kHz unless bits 3-6 say 16 kHz)."""
    return 16000 if (flags >> 3) & 0b1111 else 8000


# The models whose HD picture is quality 3 (2 is their low one).
HD_THREE = ("chuangmi.camera.046c04", "chuangmi.camera.72ac1", "xiaomi.camera.c01a01", "chuangmi.camera.077ac1",
            "isa.camera.hlc9a", "mxiang.camera.mod11")


def command(code, data=b""):
    """A command item on channel 0 as the app sends it: its code big-endian, then its data."""
    return item(struct.pack(">I", code) + data)


def answer(code, data=b""):
    """A command item as the camera sends it: its code little-endian (the mock's side)."""
    return item(struct.pack("<I", code) + data)


def parse_command(data):
    """A command item the camera sent -> (code, data): the camera writes its code little-endian."""
    if len(data) < 4:
        raise ValueError("too short")
    return struct.unpack("<I", data[:4])[0], data[4:]


def parse_request(data):
    """A command item the app sent -> (code, data) (the mock's side)."""
    if len(data) < 4:
        raise ValueError("too short")
    return struct.unpack(">I", data[:4])[0], data[4:]


def same_code(code, wanted):
    """Whether an encrypted answer's code is `wanted`, read in either byte order (the cameras' differ)."""
    return code in (wanted, struct.unpack("<I", struct.pack(">I", wanted))[0])


def auth_request(app_public, sign):
    return json.dumps({"public_key": app_public.hex(), "sign": sign, "uuid": "", "support_encrypt": 0},
                      separators=(",", ":")).encode("utf-8")


def authorized(data):
    try:
        return json.loads(data.rstrip(b"\x00").decode("utf-8")).get("result") == "success"
    except (ValueError, AttributeError):
        return False


def quality(model, wanted="hd"):
    if wanted == "sd":
        return 1
    return 3 if model in HD_THREE else 2


def video_start(model, lens=1, wanted="hd", audio=True):
    """The (encrypted) command that starts the video: the first lens, or the second (`videoquality2`)."""
    level = quality(model, wanted)
    body = {"videoquality": level, "enableaudio": 1 if audio else 0} if lens == 1 else \
        {"videoquality": -1, "videoquality2": level, "enableaudio": 1 if audio else 0}
    return struct.pack(">I", VIDEO_START) + json.dumps(body, separators=(",", ":")).encode("utf-8")


def video_stop():
    return struct.pack(">I", VIDEO_STOP)


def motor(direction):
    """One pan or tilt step ("left", "right", "up", "down")."""
    return struct.pack(">I", MOTOR) + json.dumps({"operation": MOTOR_STEPS[direction]}).encode("utf-8")


def speaker_start():
    return struct.pack(">I", SPEAKER_START)


def speaker_stop():
    return struct.pack(">I", SPEAKER_STOP)


def parse_inner(data):
    """A decrypted command -> (code, its JSON data or bytes)."""
    if len(data) < 4:
        raise ValueError("too short")
    code, rest = struct.unpack(">I", data[:4])[0], data[4:].rstrip(b"\x00")
    try:
        return code, json.loads(rest.decode("utf-8")) if rest else {}
    except (ValueError, UnicodeDecodeError):
        return code, rest


def media_header(codec, sequence, flags, timestamp_ms, size):
    """A media item's 32-byte header (little-endian): size, codec, sequence, flags, time in ms."""
    return struct.pack("<IIIIQ8x", size, codec, sequence, flags, timestamp_ms)


def parse_media(data):
    """A media item -> {"codec", "sequence", "flags", "ms", "payload" (still sealed)}."""
    if len(data) < HEADER:
        raise ValueError("too short")
    _, codec, sequence, flags, ms = struct.unpack("<IIIIQ", data[:24])
    return {"codec": codec, "sequence": sequence, "flags": flags, "ms": ms, "payload": data[HEADER:]}


def key_frame(codec, nals):
    """Whether these NAL units start a picture of their own (an IDR / IRAP)."""
    for nal in nals:
        if not nal:
            continue
        if codec == CODEC_H264 and nal[0] & 0x1F == 5:
            return True
        if codec == CODEC_H265 and 16 <= (nal[0] >> 1) & 0x3F <= 21:
            return True
    return False


# ---- miIO ---------------------------------------------------------------------------------------------------------

MIIO_PORT = 54321
HELLO = bytes.fromhex("21310020" + "ff" * 28)


def is_hello_answer(data):
    return len(data) == 32 and data[:2] == b"\x21\x31"


def hello_did(data):
    """The device id in a hello answer (or any miIO header)."""
    return struct.unpack(">I", data[8:12])[0]


def hello_stamp(data):
    return struct.unpack(">I", data[12:16])[0]


def _miio_keys(token):
    key = hashlib.md5(token).digest()
    return key, hashlib.md5(key + token).digest()


def _aes(token, data, decrypt=False):
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    key, iv = _miio_keys(token)
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    if decrypt:
        unpadder = padding.PKCS7(128).unpadder()
        return unpadder.update(cipher.decryptor().update(data)) + unpadder.finalize()
    padder = padding.PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    return cipher.encryptor().update(padded)


def miio_packet(token, did, stamp, payload):
    """A miIO request: the header (its checksum: MD5 over the header with the token in it, and the data), then the
    AES-encrypted JSON."""
    body = _aes(token, payload)
    head = struct.pack(">HHIII", 0x2131, 32 + len(body), 0, did, stamp)
    return head + hashlib.md5(head + token + body).digest() + body


def miio_open(token, data):
    """A miIO answer -> its JSON object; ValueError when the checksum or the data does not fit."""
    if len(data) < 32 or data[:2] != b"\x21\x31":
        raise ValueError("not a miIO packet")
    if hashlib.md5(data[:16] + token + data[32:]).digest() != data[16:32]:
        raise ValueError("wrong checksum")
    if len(data) == 32:
        return {}
    return json.loads(_aes(token, data[32:], decrypt=True).rstrip(b"\x00").decode("utf-8"))


def miio_call(identifier, method, params):
    return json.dumps({"id": identifier, "method": method, "params": params}, separators=(",", ":")).encode("utf-8")
