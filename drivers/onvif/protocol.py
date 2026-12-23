"""ONVIF: only the protocol (SOAP envelopes, WS-Security, the answers, WS-Discovery, event topics). No network here.

The services used (ONVIF Profile S/T, the same ones Home Assistant's onvif integration uses):
  device  (ver10/device/wsdl)  GetDeviceInformation, GetCapabilities, SystemReboot, SetSystemDateAndTime
  media   (ver10/media/wsdl)   GetProfiles, GetSnapshotUri, GetStreamUri
  ptz     (ver20/ptz/wsdl)     GetNodes, ContinuousMove, RelativeMove, AbsoluteMove, Stop, GetPresets, SetPreset,
                               RemovePreset, GotoPreset, GotoHomePosition, SendAuxiliaryCommand
  events  (ver10/events/wsdl)  CreatePullPointSubscription, PullMessages, Renew, Unsubscribe
  Profile G (the camera's own recordings, SD card or NVR):
  recording (ver10/recording/wsdl) GetRecordings;  search (ver10/search/wsdl) GetRecordingSummary;
  replay    (ver10/replay/wsdl)    GetReplayUri
"""

import base64
import datetime
import hashlib
import os
import re
import uuid
import xml.etree.ElementTree as ElementTree
from xml.sax.saxutils import escape

NS = {
    "s": "http://www.w3.org/2003/05/soap-envelope",
    "tds": "http://www.onvif.org/ver10/device/wsdl",
    "trt": "http://www.onvif.org/ver10/media/wsdl",
    "tptz": "http://www.onvif.org/ver20/ptz/wsdl",
    "tev": "http://www.onvif.org/ver10/events/wsdl",
    "timg": "http://www.onvif.org/ver20/imaging/wsdl",
    "trc": "http://www.onvif.org/ver10/recording/wsdl",
    "tse": "http://www.onvif.org/ver10/search/wsdl",
    "trp": "http://www.onvif.org/ver10/replay/wsdl",
    "tt": "http://www.onvif.org/ver10/schema",
    "wsse": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd",
    "wsu": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd",
    "wsa": "http://www.w3.org/2005/08/addressing",
    "wsnt": "http://docs.oasis-open.org/wsn/b-2",
    "d": "http://schemas.xmlsoap.org/ws/2005/04/discovery",
    "wsa04": "http://schemas.xmlsoap.org/ws/2004/08/addressing",
    "dn": "http://www.onvif.org/ver10/network/wsdl",
}
SERVICES = {"device": "tds", "media": "trt", "ptz": "tptz", "events": "tev", "imaging": "timg", "recording": "trc",
            "search": "tse", "replay": "trp"}
DEVICE_PATH = "/onvif/device_service"
DISCOVERY_PORT = 3702
DISCOVERY_ADDRESS = "239.255.255.250"
PASSWORD_DIGEST = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest"
NONCE_ENCODING = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary"


class OnvifError(Exception):
    """A SOAP fault: `code` is one of the common driver error codes."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# ---- envelopes ---------------------------------------------------------------------------------------------------

def security_header(username, password, created=None, nonce=None):
    """WS-Security UsernameToken with a password digest: Base64(SHA1(nonce + created + password))."""
    if not username:
        return ""
    created = created or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    nonce = nonce if nonce is not None else os.urandom(16)
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + password.encode()).digest()).decode()
    return ('<s:Header><wsse:Security s:mustUnderstand="1" xmlns:wsse="%s" xmlns:wsu="%s"><wsse:UsernameToken>'
            '<wsse:Username>%s</wsse:Username><wsse:Password Type="%s">%s</wsse:Password>'
            '<wsse:Nonce EncodingType="%s">%s</wsse:Nonce><wsu:Created>%s</wsu:Created>'
            '</wsse:UsernameToken></wsse:Security></s:Header>') % (
        NS["wsse"], NS["wsu"], escape(username), PASSWORD_DIGEST, digest, NONCE_ENCODING,
        base64.b64encode(nonce).decode(), created)


def envelope(service, body, username="", password="", header_extra=""):
    """A SOAP 1.2 request: `body` is the inner XML of the operation (written with the service's prefix)."""
    prefix = SERVICES[service]
    security = security_header(username, password)
    if header_extra:
        security = security.replace("</s:Header>", header_extra + "</s:Header>") if security else \
            "<s:Header>%s</s:Header>" % header_extra
    text = ('<?xml version="1.0" encoding="UTF-8"?><s:Envelope xmlns:s="%s" xmlns:%s="%s" xmlns:tt="%s" '
            'xmlns:wsnt="%s" xmlns:wsa="%s">%s<s:Body>%s</s:Body></s:Envelope>') % (
        NS["s"], prefix, NS[prefix], NS["tt"], NS["wsnt"], NS["wsa"], security, body)
    return text.encode("utf-8")


def operation(service, name, inner=""):
    prefix = SERVICES[service]
    return "<%s:%s>%s</%s:%s>" % (prefix, name, inner, prefix, name)


def vector(pan, tilt, zoom, tag_pan_tilt="PanTilt", tag_zoom="Zoom"):
    parts = []
    if pan is not None or tilt is not None:
        parts.append('<tt:%s x="%s" y="%s"/>' % (tag_pan_tilt, _number(pan or 0), _number(tilt or 0)))
    if zoom is not None:
        parts.append('<tt:%s x="%s"/>' % (tag_zoom, _number(zoom)))
    return "".join(parts)


def _number(value):
    return ("%.4f" % float(value)).rstrip("0").rstrip(".") or "0"


def ptz_move(profile, mode, pan, tilt, zoom, speed):
    """The body of one PTZ move: continuous (velocities), relative (steps) or absolute (a position)."""
    token = escape(profile)
    if mode == "continuous":
        return operation("ptz", "ContinuousMove", "<tptz:ProfileToken>%s</tptz:ProfileToken><tptz:Velocity>%s</tptz:Velocity>"
                         % (token, vector(pan * speed, tilt * speed, zoom * speed if zoom else None)))
    speeds = "<tptz:Speed>%s</tptz:Speed>" % vector(speed, speed, speed) if speed else ""
    if mode == "relative":
        return operation("ptz", "RelativeMove", "<tptz:ProfileToken>%s</tptz:ProfileToken><tptz:Translation>%s</tptz:Translation>%s"
                         % (token, vector(pan, tilt, zoom if zoom else None), speeds))
    return operation("ptz", "AbsoluteMove", "<tptz:ProfileToken>%s</tptz:ProfileToken><tptz:Position>%s</tptz:Position>%s"
                     % (token, vector(pan, tilt, max(0.0, zoom)), speeds))


def ptz_body(operation_name, profile, **fields):
    """The other PTZ operations by name (Stop, GotoHomePosition, GetPresets, SetPreset, RemovePreset, GotoPreset,
    SendAuxiliaryCommand) for one profile."""
    name = operation_name
    inner = "<tptz:ProfileToken>%s</tptz:ProfileToken>" % escape(profile)
    if name == "Stop":
        inner += "<tptz:PanTilt>true</tptz:PanTilt><tptz:Zoom>true</tptz:Zoom>"
    elif name == "SetPreset":
        inner += "<tptz:PresetName>%s</tptz:PresetName>" % escape(fields["name"])
    elif name in ("RemovePreset", "GotoPreset"):
        inner += "<tptz:PresetToken>%s</tptz:PresetToken>" % escape(fields["preset"])
    elif name == "SendAuxiliaryCommand":
        inner += "<tptz:AuxiliaryData>%s</tptz:AuxiliaryData>" % escape(fields["data"])
    return operation("ptz", name, inner)


def set_time_body(now=None):
    """SetSystemDateAndTime to the controller's clock (UTC), set by hand (no NTP)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return operation("device", "SetSystemDateAndTime", (
        "<tds:DateTimeType>Manual</tds:DateTimeType><tds:DaylightSavings>false</tds:DaylightSavings>"
        "<tds:UTCDateTime><tt:Time><tt:Hour>%d</tt:Hour><tt:Minute>%d</tt:Minute><tt:Second>%d</tt:Second></tt:Time>"
        "<tt:Date><tt:Year>%d</tt:Year><tt:Month>%d</tt:Month><tt:Day>%d</tt:Day></tt:Date></tds:UTCDateTime>")
        % (now.hour, now.minute, now.second, now.year, now.month, now.day))


def uri_body(kind, profile):
    if kind == "snapshot":
        return operation("media", "GetSnapshotUri", "<trt:ProfileToken>%s</trt:ProfileToken>" % escape(profile))
    return operation("media", "GetStreamUri", (
        "<trt:StreamSetup><tt:Stream>RTP-Unicast</tt:Stream><tt:Transport><tt:Protocol>RTSP</tt:Protocol></tt:Transport>"
        "</trt:StreamSetup><trt:ProfileToken>%s</trt:ProfileToken>") % escape(profile))


def pull_header(address):
    """A PullMessages request goes to the subscription's own address (WS-Addressing To)."""
    return '<wsa:To s:mustUnderstand="1">%s</wsa:To>' % escape(address)


# ---- answers -----------------------------------------------------------------------------------------------------

def _local(tag):
    return tag.rpartition("}")[2]


def parse(data):
    """The answer's Body element; OnvifError for a fault (auth_failed for a refused user) or unreadable XML."""
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        raise OnvifError("protocol_error", "not XML: %s" % error)
    body = next((child for child in root if _local(child.tag) == "Body"), None)
    if body is None:
        raise OnvifError("protocol_error", "no SOAP body")
    fault = next((child for child in body if _local(child.tag) == "Fault"), None)
    if fault is not None:
        text = " ".join(item.text.strip() for item in fault.iter() if item.text and item.text.strip())
        refused = re.search(r"NotAuthorized|FailedAuthentication|InvalidSecurity|Sender not Authorized|not authorized",
                            text, re.IGNORECASE)
        unsupported = re.search(r"ActionNotSupported|NoSuchService|NoProfile|NoPTZProfile|NotSupported", text, re.IGNORECASE)
        raise OnvifError("auth_failed" if refused else "unsupported" if unsupported else "protocol_error", text[:300])
    return body


def find(element, *path):
    """The first descendant along local names (namespaces ignored), or None."""
    current = [element]
    for name in path:
        current = [child for item in current for child in item.iter() if child is not item and _local(child.tag) == name]
        if not current:
            return None
    return current[0]


def find_all(element, name):
    return [child for child in element.iter() if child is not element and _local(child.tag) == name]


def text(element, *path):
    found = find(element, *path) if path else element
    return found.text.strip() if found is not None and found.text else None


def device_information(body):
    return {key: text(body, name) for key, name in (("manufacturer", "Manufacturer"), ("model", "Model"),
            ("firmware", "FirmwareVersion"), ("serial", "SerialNumber"), ("hardware", "HardwareId"))}


def capabilities(body):
    """The service addresses the camera gives (GetCapabilities): {"media", "ptz", "events", "imaging"} -> URL."""
    found = {}
    for key, name in (("media", "Media"), ("ptz", "PTZ"), ("events", "Events"), ("imaging", "Imaging"),
                      ("device", "Device")):
        element = find(body, "Capabilities", name)
        address = text(element, "XAddr") if element is not None else None
        if address:
            found[key] = address
    extension = find(body, "Capabilities", "Extension")
    for key, name in (("recording", "Recording"), ("search", "Search"), ("replay", "Replay")):  # Profile G
        element = find(extension, name) if extension is not None else None
        address = text(element, "XAddr") if element is not None else None
        if address:
            found[key] = address
    return found


def _moment(value):
    """An xs:dateTime ("2026-12-05T06:00:00Z", fractions and offsets too) -> Unix seconds, or None."""
    try:
        return datetime.datetime.fromisoformat((value or "").strip().replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def recording_summary(body):
    """GetRecordingSummary -> {"from", "until" (Unix seconds), "count"}, or None when the camera has recorded nothing."""
    summary = find(body, "Summary")
    if summary is None:
        return None
    start, until = _moment(text(summary, "DataFrom")), _moment(text(summary, "DataUntil"))
    count = _int(text(summary, "NumberRecordings")) or 0
    if start is None or until is None or until <= start or not count:
        return None
    return {"from": start, "until": until, "count": count}


def recording_tokens(body):
    """GetRecordings -> the recordings' tokens (a camera with an SD card has one, covering all of it)."""
    return [token for token in (text(item, "RecordingToken") for item in find_all(body, "RecordingItem")) if token]


def replay_uri_body(recording):
    return ("<trp:GetReplayUri><trp:StreamSetup><tt:Stream>RTP-Unicast</tt:Stream><tt:Transport><tt:Protocol>RTSP"
            "</tt:Protocol></tt:Transport></trp:StreamSetup><trp:RecordingToken>%s</trp:RecordingToken>"
            "</trp:GetReplayUri>") % escape(recording)


def profiles(body):
    """[{"token", "name", "encoding", "width", "height", "fps", "ptz"}] in the camera's order."""
    found = []
    for item in find_all(body, "Profiles"):
        encoder = find(item, "VideoEncoderConfiguration")
        resolution = find(encoder, "Resolution") if encoder is not None else None
        rate = find(encoder, "FrameRateLimit") if encoder is not None else None
        found.append({"token": item.get("token"), "name": text(item, "Name"),
                      "encoding": text(encoder, "Encoding") if encoder is not None else None,
                      "width": _int(text(resolution, "Width")) if resolution is not None else None,
                      "height": _int(text(resolution, "Height")) if resolution is not None else None,
                      "fps": _int(rate.text) if rate is not None and rate.text else None,
                      "ptz": find(item, "PTZConfiguration") is not None,
                      "source": text(item, "VideoSourceConfiguration", "SourceToken"),
                      "speaker": find(item, "AudioOutputConfiguration") is not None})
    return [item for item in found if item["token"]]


def _int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def choose_profiles(items):
    """(main, sub): the largest and the smallest H.264 profiles (every browser plays H.264; Home Assistant takes only
    H.264 ones); with no H.264 profile, the H.265 ones (a browser that decodes H.265 plays them); else its first."""
    by_codec = lambda name: [item for item in items if (item.get("encoding") or "").upper() == name]  # noqa: E731
    pool = by_codec("H264") or by_codec("H265") or items[:1]
    if not pool:
        return None, None
    by_size = sorted(pool, key=lambda item: (item.get("width") or 0) * (item.get("height") or 0))
    main = by_size[-1]
    sub = by_size[0] if len(by_size) > 1 else None
    return main, sub


def uri(body):
    return text(body, "Uri")


def presets(body):
    """[(token, name)] of GetPresets."""
    return [(item.get("token"), text(item, "Name") or item.get("token")) for item in find_all(body, "Preset") if item.get("token")]


def position(element):
    """(pan, tilt, zoom) of a PTZ position (a preset's PTZPosition, GetStatus' Position); None where not given."""
    if element is None:
        return None, None, None
    pan_tilt, zoom = find(element, "PanTilt"), find(element, "Zoom")
    number = lambda item, name: _float(item.get(name)) if item is not None else None  # noqa: E731
    return number(pan_tilt, "x"), number(pan_tilt, "y"), number(zoom, "x")


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def preset_positions(body):
    """{token: (pan, tilt, zoom)} of the presets that tell where they are."""
    return {item.get("token"): position(find(item, "PTZPosition")) for item in find_all(body, "Preset")
            if item.get("token") and find(item, "PTZPosition") is not None}


def ptz_status(body):
    """(pan, tilt, zoom) of GetStatus."""
    found = find(body, "PTZStatus", "Position")
    return position(found if found is not None else find(body, "Position"))


def preset_token(body):
    return text(body, "PresetToken")


def auxiliary_commands(body):
    """The auxiliary commands of the camera's PTZ nodes (GetNodes): e.g. "tt:IRLamp|On", "tt:Wiper|On"."""
    return sorted({item.text.strip() for item in find_all(body, "AuxiliaryCommands") if item.text and item.text.strip()})


def has_home(body):
    return any((item.text or "").strip().lower() == "true" for item in find_all(body, "HomeSupported"))


def subscription(body):
    """(the pull point's address, its termination time or None) of CreatePullPointSubscription."""
    reference = find(body, "SubscriptionReference")
    return (text(reference, "Address") if reference is not None else None), text(body, "TerminationTime")


# ---- events ------------------------------------------------------------------------------------------------------

# A topic (its local name, namespace prefix left out) and the data item that is true while it holds -> our event.
TOPICS = (
    ("VideoSource/MotionAlarm", ("State",), "motion"),
    ("RuleEngine/CellMotionDetector/Motion", ("IsMotion",), "motion"),
    ("RuleEngine/MotionRegionDetector/Motion", ("State", "IsMotion"), "motion"),
    ("RuleEngine/MyRuleDetector/Motion", ("State", "IsMotion"), "motion"),
    ("RuleEngine/MyRuleDetector/PeopleDetect", ("State",), "person"),
    ("RuleEngine/PeopleDetector/People", ("IsPeople",), "person"),
    ("RuleEngine/HumanDetector/Human", ("IsHuman", "State"), "person"),
    ("UserAlarm/IVA/HumanShapeDetect", ("State",), "person"),
    ("RuleEngine/MyRuleDetector/VehicleDetect", ("State",), "vehicle"),
    ("RuleEngine/MyRuleDetector/DogCatDetect", ("State",), "animal"),
    ("RuleEngine/MyRuleDetector/FaceDetect", ("State",), "face"),
    ("RuleEngine/MyRuleDetector/Package", ("State",), "package"),
    ("RuleEngine/MyRuleDetector/Visitor", ("State",), "doorbell"),
    ("RuleEngine/LineDetector/Crossed", ("ObjectId", "State"), "line_cross"),
    ("RuleEngine/FieldDetector/ObjectsInside", ("IsInside",), "intrusion"),
    ("RuleEngine/TamperDetector/Tamper", ("IsTamper",), "tamper"),
    ("VideoSource/GlobalSceneChange/ImagingService", ("State",), "tamper"),
    ("VideoSource/GlobalSceneChange/AnalyticsService", ("State",), "tamper"),
    ("AudioAnalytics/Audio/DetectedSound", ("IsSoundDetected",), "sound"),
    ("AudioSource/DetectedSound", ("IsSoundDetected", "State"), "sound"),
    ("Device/Trigger/DigitalInput", ("LogicalState",), "io_input"),
    ("Device/HardwareFailure/StorageFailure", ("Failed",), "storage_failure"),
)


ACTIVE_ITEMS = {name for _, names, _ in TOPICS for name in names} - {"ObjectId"}


def topic_event(topic):
    """Our event for an ONVIF topic ("tns1:RuleEngine/CellMotionDetector/Motion"), or None."""
    local = (topic or "").partition(":")[2] if ":" in (topic or "") else (topic or "")
    local = local.strip("/")
    for name, _, event in TOPICS:
        if local == name or local.startswith(name + "/"):
            return event
    return None


def topic_paths(body):
    """The topics a camera can report (GetEventProperties' TopicSet) as "tns1:A/B/C" paths."""
    topic_set = find(body, "TopicSet")
    if topic_set is None:
        return []
    found = []

    def walk(element, path):
        for child in element:
            name = _local(child.tag)
            if name in ("MessageDescription", "Documentation"):
                continue
            here = path + [name]
            if child.get("{http://docs.oasis-open.org/wsn/t-1}topic") == "true" or any(
                    _local(item.tag) == "MessageDescription" for item in child):
                found.append("tns1:" + "/".join(here))
            walk(child, here)
    walk(topic_set, [])
    return found


def pull_body(seconds, limit=50):
    """PullMessages waiting up to `seconds` for news (the camera answers as soon as something happens)."""
    return operation("events", "PullMessages", "<tev:Timeout>PT%dS</tev:Timeout><tev:MessageLimit>%d</tev:MessageLimit>"
                     % (max(0, int(seconds)), limit))


def renew_body(duration):
    """Renew of a pull point (WS-BaseNotification), sent to the subscription's own address."""
    return "<wsnt:Renew><wsnt:TerminationTime>%s</wsnt:TerminationTime></wsnt:Renew>" % duration


def notifications(body):
    """[(event, active, topic)] of a PullMessages answer: `active` is whether its data item is true now. A
    message marked PropertyOperation="Initialized" is a property's state when the subscription began (the
    standard sends them first), not something that happened: it is left out."""
    found = []
    for message in find_all(body, "NotificationMessage"):
        inner = find(message, "Message")
        inner = find(inner, "Message") if inner is not None and find(inner, "Message") is not None else inner
        if inner is not None and (inner.get("PropertyOperation") or "").lower() == "initialized":
            continue
        topic = text(message, "Topic")
        event = topic_event(topic)
        if event is None:
            continue
        active = None
        for item in find_all(message, "SimpleItem"):
            if item.get("Name") in ACTIVE_ITEMS:
                value = (item.get("Value") or "").strip().lower()
                active = value in ("true", "1", "active", "on")
                break
        found.append((event, True if active is None else active, topic))
    return found


# The camera's own state, told as properties (their first message, "Initialized", is the state when the
# subscription began; later ones "Changed"): a topic -> our key. Each holds one data item (its first one is read).
STATUS_TOPICS = (
    ("Device/Trigger/Relay", "relay"),                                       # LogicalState: active / inactive
    ("Monitoring/ProcessorUsage", "processor"),                              # Value: 0..1 (some cameras: 0..100)
    ("Monitoring/OperatingTime/LastReboot", "last_reboot"),                  # Status: xs:dateTime
    ("Monitoring/OperatingTime/LastReset", "last_reset"),
    ("Monitoring/OperatingTime/LastClockSynchronization", "last_clock_sync"),
    ("Monitoring/Backup/Last", "last_backup"),
    ("RecordingConfig/JobState", "recording_job"),                           # State: Active / Idle
)
STATUS_KEYS = tuple(key for _, key in STATUS_TOPICS)
MOMENTS = ("last_reboot", "last_reset", "last_clock_sync", "last_backup")


def status_key(topic):
    """Our key for a status topic ("tns1:Monitoring/ProcessorUsage"), or None."""
    local = ((topic or "").partition(":")[2] if ":" in (topic or "") else (topic or "")).strip("/")
    for name, key in STATUS_TOPICS:
        if local == name:
            return key
    return None


def _status_value(key, value):
    value = (value or "").strip()
    if key == "relay":
        return value.lower() in ("active", "true", "1", "on")
    if key == "recording_job":
        return value.lower() == "active"
    if key == "processor":
        try:
            usage = float(value)
        except ValueError:
            return None
        return round(min(100.0, max(0.0, usage * 100 if usage <= 1 else usage)))
    return _moment(value)  # a moment: Unix seconds, None when the camera's clock gives no valid one


def statuses(body):
    """[(key, source, value)] of a PullMessages answer's status messages, "Initialized" ones too (they are the
    state, not an event). `source` is the first Source item's value (a relay's or a recording job's token), or ""."""
    found = []
    for message in find_all(body, "NotificationMessage"):
        key = status_key(text(message, "Topic"))
        if key is None:
            continue
        where = find(message, "Source")
        first = find_all(where, "SimpleItem") if where is not None else []
        source = (first[0].get("Value") or "") if first else ""
        where = find(message, "Data")
        items = find_all(where, "SimpleItem") if where is not None else []
        if not items:
            continue
        data = items[0].get("Value")
        found.append((key, source, _status_value(key, data)))
    return found


def relay_tokens(body):
    """GetRelayOutputs -> the relay outputs' tokens, in the camera's order."""
    return [item.get("token") for item in find_all(body, "RelayOutputs") if item.get("token")]


# ---- WS-Discovery ------------------------------------------------------------------------------------------------

def probe(message_id=None):
    """The WS-Discovery Probe for network video transmitters, sent to 239.255.255.250:3702."""
    message_id = message_id or "uuid:%s" % uuid.uuid4()
    return ('<?xml version="1.0" encoding="UTF-8"?><e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
            'xmlns:w="%s" xmlns:d="%s" xmlns:dn="%s"><e:Header><w:MessageID>%s</w:MessageID>'
            '<w:To e:mustUnderstand="true">urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>'
            '<w:Action e:mustUnderstand="true">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action>'
            '</e:Header><e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>') % (
        NS["wsa04"], NS["d"], NS["dn"], message_id)


def probe_match(data):
    """A ProbeMatch answer -> {"address" (the device's endpoint id), "xaddrs" [URLs], "scopes" [...]}, or None."""
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError:
        return None
    match = find(root, "ProbeMatch")
    if match is None:
        return None
    endpoint = text(match, "EndpointReference", "Address")
    xaddrs = (text(match, "XAddrs") or "").split()
    scopes = (text(match, "Scopes") or "").split()
    if not endpoint or not xaddrs:
        return None
    return {"address": endpoint, "xaddrs": xaddrs, "scopes": scopes}


def scope_value(scopes, kind):
    """A scope's value ("onvif://www.onvif.org/name/Reolink" -> "Reolink" for kind "name"), URL-decoded."""
    from urllib.parse import unquote
    prefix = "onvif://www.onvif.org/%s/" % kind
    for scope in scopes:
        if scope.startswith(prefix):
            return unquote(scope[len(prefix):]).replace("_", " ")
    return None


def device_id(endpoint):
    """Our stable device address from the camera's endpoint id ("urn:uuid:..." -> the uuid, lower case)."""
    value = (endpoint or "").strip().lower()
    for prefix in ("urn:uuid:", "uuid:"):
        if value.startswith(prefix):
            value = value[len(prefix):]
    return re.sub(r"[^a-z0-9_.:-]", "", value)[:64] or None


def host_of(xaddr):
    """"http://192.168.0.20:8000/onvif/device_service" -> "192.168.0.20:8000" (port kept when not 80)."""
    from urllib.parse import urlsplit
    parts = urlsplit(xaddr)
    if not parts.hostname:
        return None
    return parts.hostname if parts.port in (None, 80) else "%s:%d" % (parts.hostname, parts.port)


# ---- imaging (focus) -----------------------------------------------------------------------------------------------

def imaging_settings_body(source):
    return operation("imaging", "GetImagingSettings", "<timg:VideoSourceToken>%s</timg:VideoSourceToken>" % escape(source))


def set_autofocus_body(source, on):
    return operation("imaging", "SetImagingSettings", (
        "<timg:VideoSourceToken>%s</timg:VideoSourceToken><timg:ImagingSettings><tt:Focus><tt:AutoFocusMode>%s"
        "</tt:AutoFocusMode></tt:Focus></timg:ImagingSettings>") % (escape(source), "AUTO" if on else "MANUAL"))


def autofocus(body):
    """True / False from GetImagingSettings' Focus, or None when the camera tells no focus."""
    mode = text(body, "Focus", "AutoFocusMode")
    return None if mode is None else mode.upper() == "AUTO"
