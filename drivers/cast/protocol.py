"""Google Cast (CASTV2): the messages and their meaning only (no network; tested on its own).

TLS on the device's port (8009; a group led by a speaker has its own port), the device's certificate is
self-signed and a sender is never authenticated. Each message: a 4-byte big-endian length, then a protobuf
CastMessage {1 protocol_version: 0, 2 source_id, 3 destination_id, 4 namespace, 5 payload_type: 0 (string),
6 payload_utf8: JSON}. Namespaces (urn:x-cast:com.google.cast.*):
    tp.connection   CONNECT / CLOSE (to "receiver-0", then to an app's transportId)
    tp.heartbeat    PING / PONG, every few seconds both ways
    receiver        GET_STATUS, LAUNCH {appId}, STOP {sessionId}, SET_VOLUME {volume: {level 0-1 | muted}}
                    -> RECEIVER_STATUS {status: {volume, applications: [{appId, displayName, sessionId,
                       transportId, statusText, namespaces}], isStandBy}}
    media           (to the app's transportId) GET_STATUS, LOAD {media}, PLAY, PAUSE, STOP, SEEK {currentTime},
                    QUEUE_NEXT, QUEUE_PREV (all with mediaSessionId) -> MEDIA_STATUS {status: [{playerState,
                    currentTime, media: {duration, metadata}, supportedMediaCommands, mediaSessionId}]}
    multizone       (a group) GET_STATUS -> MULTIZONE_STATUS {status: {devices: [{deviceId, name, volume}]}},
                    SET_DEVICE_VOLUME {deviceId, volume}
Devices announce "_googlecast._tcp" over mDNS; TXT: id, fn (name), md (model), ca (capabilities), rs (what runs).
"""

import json
import re
import struct

from drivers._core import protobuf

SERVICE = "_googlecast._tcp.local"
SERVICE_TV_REMOTE = "_androidtvremote2._tcp.local"
PORT = 8009
NS = {name: "urn:x-cast:com.google.cast." + name for name in
      ("tp.connection", "tp.heartbeat", "receiver", "media", "multizone")}
RECEIVER = "receiver-0"
SENDER = "sender-gh"
DEFAULT_RECEIVER = "CC1AD845"   # the Default Media Receiver: plays a URL
IDLE_APPS = {"E8C28D3C"}        # Backdrop (the idle screen): nothing runs
APP_NAMES = {"CC1AD845": "Media player", "233637DE": "YouTube", "CC32E753": "Spotify", "CA5E8412": "Netflix",
             "2DB7CC49": "YouTube Music"}
# supportedMediaCommands bits -> our action names.
SUPPORTED_BITS = ((1, "pause"), (2, "seek"), (4, "volume"), (8, "mute"), (64, "next"), (128, "previous"))
DEVICE_ID = re.compile(r"[0-9a-f]{32}")
PLAYER_STATES = {"PLAYING": "playing", "PAUSED": "paused", "BUFFERING": "buffering", "IDLE": "idle"}


def frame(namespace, payload, destination=RECEIVER, source=SENDER):
    body = protobuf.encode({1: 0, 2: source, 3: destination, 4: namespace, 5: 0, 6: json.dumps(payload)})
    return struct.pack(">I", len(body)) + body


def read_frames(buffer):
    """Bytes received so far -> ([(source, destination, namespace, payload dict)], the rest not yet complete)."""
    messages = []
    while len(buffer) >= 4:
        length = struct.unpack(">I", buffer[:4])[0]
        if len(buffer) < 4 + length:
            break
        fields, buffer = protobuf.decode(buffer[4:4 + length]), buffer[4 + length:]
        try:
            payload = json.loads(protobuf.text(protobuf.first(fields, 6, b"")) or "{}")
        except ValueError:
            continue
        messages.append((protobuf.text(protobuf.first(fields, 2, b"")), protobuf.text(protobuf.first(fields, 3, b"")),
                         protobuf.text(protobuf.first(fields, 4, b"")), payload))
    return messages, buffer


def device_class(model, capabilities):
    """What kind of Cast device: "group", "display" (Nest Hub), "tv" (video out: Chromecast, a TV) or "speaker"."""
    model = model or ""
    if "group" in model.lower():
        return "group"
    if "hub" in model.lower() or "display" in model.lower():
        return "display"
    if "chromecast" in model.lower() and "audio" not in model.lower():
        return "tv"  # a Chromecast dongle: video out
    try:
        bits = int(capabilities or 0)
    except ValueError:
        bits = 0
    return "tv" if bits & 1 else "speaker"


def from_mdns(records):
    """The mDNS answers of one machine -> its Cast devices [{"id", "ip", "port", "name", "model", "class"}] (a
    speaker may also announce the groups it leads), and whether the machine is an Android TV (its own driver)."""
    instances, ports, txts, ip, tv = set(), {}, {}, None, False
    for host, name, kind, value in records:
        ip = ip or host
        if kind == "PTR" and name == SERVICE:
            instances.add(value)
        elif kind == "PTR" and name == SERVICE_TV_REMOTE:
            tv = True
        elif kind == "SRV" and name.endswith("." + SERVICE):
            ports[name] = value[0]
            instances.add(name)
        elif kind == "TXT" and name.endswith("." + SERVICE) and isinstance(value, dict):
            txts.setdefault(name, {}).update(value)
            instances.add(name)
    devices = []
    for instance in sorted(instances):
        txt = txts.get(instance, {})
        device_id = (txt.get("id") or "").lower().replace("-", "")
        if not DEVICE_ID.fullmatch(device_id):
            continue
        devices.append({"id": device_id, "ip": ip, "port": ports.get(instance, PORT), "name": txt.get("fn") or None,
                        "model": txt.get("md") or None, "class": device_class(txt.get("md"), txt.get("ca"))})
    devices.sort(key=lambda item: (item["class"] == "group", item["id"]))  # the machine itself first
    return devices, tv


def receiver_status(payload):
    """RECEIVER_STATUS -> {"volume" 0-100, "muted", "standby", "active_input", "app", "app_id", "session_id",
    "transport_id", "media": whether the app speaks the media namespace}."""
    status = payload.get("status") or {}
    volume = status.get("volume") or {}
    apps = [app for app in status.get("applications") or [] if app.get("appId") not in IDLE_APPS]
    app = apps[0] if apps else {}
    level = volume.get("level")
    return {
        "volume": round(level * 100) if isinstance(level, (int, float)) else None,
        "muted": volume.get("muted") if isinstance(volume.get("muted"), bool) else None,
        "standby": status.get("isStandBy"),
        # HDMI-CEC: whether the TV shows the Chromecast's input now (False: switched off or to another input)
        "active_input": status.get("isActiveInput") if isinstance(status.get("isActiveInput"), bool) else None,
        "app": app.get("displayName") or APP_NAMES.get(app.get("appId")) if app else None,
        "app_id": app.get("appId"), "session_id": app.get("sessionId"), "transport_id": app.get("transportId"),
        "media": any(item.get("name") == NS["media"] for item in app.get("namespaces") or []),
    }


def media_status(payload):
    """MEDIA_STATUS -> {"playback", "title", "artist", "album", "image", "position", "duration", "supported",
    "media_session_id"} (playback "idle" and nothing else when nothing plays)."""
    items = payload.get("status") or []
    item = items[0] if items else {}
    if not item:
        return {"playback": "idle", "title": None, "artist": None, "album": None, "image": None, "position": None,
                "duration": None, "supported": [], "media_session_id": None}
    media = item.get("media") or {}
    metadata = media.get("metadata") or {}
    images = metadata.get("images") or []
    commands = item.get("supportedMediaCommands") or 0
    position, duration = item.get("currentTime"), media.get("duration")
    return {
        "playback": PLAYER_STATES.get(item.get("playerState"), "idle"),
        "title": metadata.get("title") or None,
        "artist": metadata.get("artist") or metadata.get("albumArtist") or metadata.get("subtitle") or None,
        "album": metadata.get("albumName") or None,
        "image": images[0].get("url") if images and isinstance(images[0], dict) else None,
        "position": round(position, 1) if isinstance(position, (int, float)) else None,
        "duration": round(duration, 1) if isinstance(duration, (int, float)) and duration > 0 else None,
        "supported": [name for bit, name in SUPPORTED_BITS if commands & bit] + ["play", "stop"],
        "media_session_id": item.get("mediaSessionId"),
    }


def multizone_status(payload):
    """MULTIZONE_STATUS -> the group's members [{"id", "name", "volume" 0-100, "muted"}]."""
    status = payload.get("status") or {}
    members = []
    for device in status.get("devices") or []:
        volume = device.get("volume") or {}
        level = volume.get("level")
        members.append({"id": device.get("deviceId"), "name": device.get("name"),
                        "volume": round(level * 100) if isinstance(level, (int, float)) else None,
                        "muted": volume.get("muted")})
    return members


FILES = re.compile(r"\.(mp3|mp4|m4a|aac|wav|ogg|flac)(\?|$)")


def load_request(url, title=None, content_type=None, image=None):
    """A LOAD for the Default Media Receiver: a stream (internet radio: LIVE) or a file (BUFFERED), with its title
    and a picture (its address) when given."""
    lower = url.lower().split("?")[0]
    if not content_type:
        content_type = next((kind for ending, kind in ((".mp3", "audio/mpeg"), (".wav", "audio/wav"), (".aac", "audio/aac"),
                                                        (".m4a", "audio/mp4"), (".ogg", "audio/ogg"), (".flac", "audio/flac"),
                                                        (".mp4", "video/mp4"), (".m3u8", "application/x-mpegurl"))
                             if lower.endswith(ending)), "audio/mpeg")
    metadata = {"metadataType": 3, "title": title or url.rstrip("/").rsplit("/", 1)[-1] or url}
    if image:
        metadata["images"] = [{"url": image}]
    return {"type": "LOAD", "autoplay": True, "currentTime": 0, "media": {
        "contentId": url, "contentType": content_type, "streamType": "BUFFERED" if FILES.search(url.lower()) else "LIVE",
        "metadata": metadata}}
