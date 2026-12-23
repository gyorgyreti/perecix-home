"""A simulated ONVIF camera.

MockOnvifCamera is the camera in memory: it answers the SOAP requests of the device, media, PTZ and events services
(checking the WS-Security password digest of its account), keeps its pan/tilt/zoom, presets and pull point, and
gives a drawn picture (drivers/_core/camera.py) that follows its PTZ position, the night and the simulated visitor.
Three kinds (models.json): a fixed camera, a PTZ camera and a video doorbell.
MockOnvifConnection has OnvifConnection's methods, so the driver runs on it unchanged.
"""

import base64
import hashlib
import json
import re
import threading
import time

from drivers._core import camera
from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice
from drivers.onvif import protocol

ACCOUNT = ("admin", "camera-1234")
KINDS = {"ONVIF camera": "fixed", "ONVIF PTZ camera": "ptz", "ONVIF video doorbell": "doorbell"}
NAMES = {"fixed": ("George", "Sim Cam 100"), "ptz": ("George", "Sim PTZ 200"), "doorbell": ("George", "Sim Bell 10")}
VISIT_SECONDS = 8.0
SD_DAYS = 3  # the simulated cameras' SD card: the last three days, all the time
LABEL = lambda hu, en: {"hu": hu, "en": en}  # noqa: E731


def _answer(body):
    return ('<?xml version="1.0" encoding="UTF-8"?><s:Envelope xmlns:s="%s" xmlns:tt="%s" xmlns:tds="%s" xmlns:trt="%s" '
            'xmlns:tptz="%s" xmlns:tev="%s" xmlns:wsnt="%s" xmlns:wsa="%s" xmlns:wstop="http://docs.oasis-open.org/wsn/t-1" '
            'xmlns:tns1="http://www.onvif.org/ver10/topics"><s:Body>%s</s:Body></s:Envelope>') % (
        protocol.NS["s"], protocol.NS["tt"], protocol.NS["tds"], protocol.NS["trt"], protocol.NS["tptz"],
        protocol.NS["tev"], protocol.NS["wsnt"], protocol.NS["wsa"], body)


def _fault(reason, code="ter:NotAuthorized"):
    return ('<s:Fault><s:Code><s:Value>s:Sender</s:Value><s:Subcode><s:Value>%s</s:Value></s:Subcode></s:Code>'
            '<s:Reason><s:Text xml:lang="en">%s</s:Text></s:Reason></s:Fault>') % (code, reason)


class MockOnvifCamera(MockDevice):
    def __init__(self, kind="ptz"):
        super().__init__()
        self.kind = kind if kind in NAMES else "ptz"
        self.account = ACCOUNT
        self.serial = "SIM%s%04d" % (self.kind.upper()[:3], sum(map(ord, self.kind)) % 10000)
        self.pan, self.tilt, self.zoom = 0.0, 0.0, 0.0
        self.velocity, self.moving_since = None, None
        self.presets = [{"token": "1", "name": "Gate", "position": (-0.6, -0.1, 0.2)},
                        {"token": "2", "name": "Garden", "position": (0.7, 0.0, 0.0)}] if self.kind == "ptz" else []
        self.next_preset = 3
        self.ir_lamp, self.wipes, self.reboots, self.clock_set = False, 0, 0, None
        self.night, self.covered, self.car = False, False, False
        self.visit_started = None
        self.pending = []         # (topic, item name, value, operation[, (source name, source value)]) not pulled yet
        # its own state, told as properties (ONVIF-28): relay output, recording job, processor load, moments
        self.relay, self.recording_job, self.processor = False, True, 0.18
        self.started = time.time() - 3 * 86400
        self.synced, self.reset_at, self.backup_at = self.started + 60, time.time() - 200 * 86400, time.time() - 7 * 86400
        self.base = "http://camera"  # where it says its services and pictures are (a test server: its own address)
        self.autofocus = True
        self.h265_only = False      # its streams set to H.265 (a simulation: the H.265 live video path)
        self.server = None          # its RTSP server (video, backchannel), made when its video is first wanted
        self.recorded_since = time.time() - SD_DAYS * 86400  # its SD card holds what it saw since then
        self.pull = None
        self.renewals = 0
        self.waits = []                    # how long each PullMessages was allowed to wait
        self.news = threading.Condition()  # a waiting PullMessages is woken by an event
        self.calls = []

    @classmethod
    def for_record(cls, record):
        kind = KINDS.get(record.get("product")) or KINDS.get(record.get("model")) or "ptz"
        device = cls(kind)
        try:
            own = json.loads(record.get("key") or "{}")
        except ValueError:
            own = {}
        if isinstance(own, dict) and own.get("username"):
            device.account = (own["username"], own.get("password") or "")
        return device

    def record_fields(self):
        return {"key": json.dumps({"username": self.account[0], "password": self.account[1]})}

    def pairing_hints(self):
        return {"account_email": self.account[0], "account_password": self.account[1]}

    # ---- what a person can do at the camera --------------------------------------------------------------------

    def simulations(self):
        found = [{"id": "visitor", "label": LABEL("Valaki jön a kapuhoz (mozgás és ember)", "Someone comes to the gate (motion and person)")},
                 {"id": "car", "label": LABEL("Autó áll be / kiáll", "A car pulls in / leaves")},
                 {"id": "sound", "label": LABEL("Hang a kamera előtt", "A sound in front of the camera")},
                 {"id": "tamper", "label": LABEL("Letakarják a kamerát / szabad", "The camera is covered / uncovered")},
                 {"id": "night", "label": LABEL("Éjszaka / nappal (infra)", "Night / day (infrared)")},
                 {"id": "input", "label": LABEL("A kamera bemenete jelez (pl. kapukontaktus)", "The camera's input fires (e.g. a gate contact)")},
                 {"id": "storage", "label": LABEL("A kamera tárolója meghibásodik", "The camera's storage fails")},
                 {"id": "relay", "label": LABEL("A kamera relékimenete be / ki", "The camera's relay output on / off")},
                 {"id": "busy", "label": LABEL("A kamera processzora leterhelt / szabad", "The camera's processor busy / idle")},
                 {"id": "recording_job", "label": LABEL("A kamera saját felvétele leáll / elindul",
                                                        "The camera's own recording stops / starts")},
                 {"id": "backup", "label": LABEL("A kamera beállításait elmentik", "The camera's settings are backed up")},
                 {"id": "password_changed", "label": LABEL("A kamera jelszavát megváltoztatták", "The camera's password is changed")},
                 {"id": "h265", "label": LABEL("A kamera csak H.265-öt küld / H.264-et is", "The camera sends H.265 only / H.264 too")}]
        if self.kind == "doorbell":
            found.insert(1, {"id": "doorbell", "label": LABEL("Megnyomják a csengőt", "The doorbell is pressed")})
        return found

    def simulate(self, action):
        now = time.time()
        if action == "visitor":
            self.visit_started = now
            self._fire("tns1:RuleEngine/CellMotionDetector/Motion", "IsMotion")
            self._fire("tns1:RuleEngine/MyRuleDetector/PeopleDetect", "State")
        elif action == "car":
            self.car = not self.car
            self._fire("tns1:RuleEngine/CellMotionDetector/Motion", "IsMotion")
            if self.car:
                self._fire("tns1:RuleEngine/MyRuleDetector/VehicleDetect", "State")
        elif action == "doorbell" and self.kind == "doorbell":
            self.visit_started = now - VISIT_SECONDS / 2
            self._fire("tns1:RuleEngine/MyRuleDetector/Visitor", "State")
        elif action == "sound":
            self._fire("tns1:AudioAnalytics/Audio/DetectedSound", "IsSoundDetected")
        elif action == "tamper":
            self.covered = not self.covered
            if self.covered:
                self._fire("tns1:RuleEngine/TamperDetector/Tamper", "IsTamper")
        elif action == "night":
            self.night = not self.night
        elif action == "input":
            self._fire("tns1:Device/Trigger/DigitalInput", "LogicalState")
        elif action == "storage":
            self._fire("tns1:Device/HardwareFailure/StorageFailure", "Failed")
        elif action == "relay":
            self.relay = not self.relay
            self._tell("relay", "Changed")
        elif action == "busy":
            self.processor = 0.18 if self.processor > 0.5 else 0.87
            self._tell("processor", "Changed")
        elif action == "recording_job":
            self.recording_job = not self.recording_job
            self._tell("recording_job", "Changed")
        elif action == "backup":
            self.backup_at = now
            self._tell("last_backup", "Changed")
        elif action == "h265":
            self.h265_only = not self.h265_only
            if self.server is not None:  # its video is served anew in the other codec (its readers start again)
                self.server.close()
                self.server = None
            self.report({"simulated": action, "reconfigured": True})
            return
        elif action == "password_changed":
            self.account = (self.account[0], self.account[1] + "!")
            if self.server is not None:
                self.server.account = self.account
        else:
            raise DriverError("unsupported", "no such simulated event: %r" % (action,))
        self.report({"simulated": action})

    def _fire(self, topic, item):
        with self.news:
            self.pending.append((topic, item, "true", "Changed"))
            self.news.notify_all()

    def _status(self, key):
        """A status property as a message: (topic, data item, value, source or None)."""
        moment = lambda when: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(when))  # noqa: E731
        return {"relay": ("tns1:Device/Trigger/Relay", "LogicalState", "active" if self.relay else "inactive",
                          ("RelayToken", "R1")),
                "processor": ("tns1:Monitoring/ProcessorUsage", "Value", "%.2f" % self.processor, None),
                "last_reboot": ("tns1:Monitoring/OperatingTime/LastReboot", "Status", moment(self.started), None),
                "last_reset": ("tns1:Monitoring/OperatingTime/LastReset", "Status", moment(self.reset_at), None),
                "last_clock_sync": ("tns1:Monitoring/OperatingTime/LastClockSynchronization", "Status",
                                    moment(self.synced), None),
                "last_backup": ("tns1:Monitoring/Backup/Last", "Status", moment(self.backup_at), None),
                "recording_job": ("tns1:RecordingConfig/JobState", "State", "Active" if self.recording_job else "Idle",
                                  ("RecordingJobToken", "Job1"))}[key]

    def _tell(self, key, operation):
        topic, item, value, source = self._status(key)
        with self.news:
            self.pending.append((topic, item, value, operation, source))
            self.news.notify_all()

    # ---- the picture -------------------------------------------------------------------------------------------

    def position(self):
        """The pan/tilt/zoom now (a continuous move goes on until Stop)."""
        if self.velocity and self.moving_since is not None:
            seconds = time.time() - self.moving_since
            pan, tilt, zoom = self.velocity
            return (max(-1.0, min(1.0, self.pan + pan * seconds * 0.5)), max(-1.0, min(1.0, self.tilt + tilt * seconds * 0.5)),
                    max(0.0, min(1.0, self.zoom + zoom * seconds * 0.5)))
        return self.pan, self.tilt, self.zoom

    def _scene(self):
        pan, tilt, zoom = self.position()
        visitor = None
        if self.visit_started is not None:
            progress = (time.time() - self.visit_started) / VISIT_SECONDS
            visitor = progress if progress <= 1 else None
        return dict(pan=pan, tilt=tilt, zoom=zoom, night=self.night, covered=self.covered, car=self.car,
                    visitor=visitor, name=NAMES[self.kind][1])

    def video_frame(self, when=None):
        """One picture of its video: H.264 (I_PCM) of the same scene, 320 x 180 (H.265 PCM when it sends H.265
        only); `when`: as its SD card has it then (a replay: the clock of then on it)."""
        from drivers._core import hevc, video
        scene = self._scene()
        if when is not None:
            scene.update(when=when, visitor=None)
        canvas = camera.scene_canvas(320, 180, **scene)
        luma, cb, cr = video.planes_from_palette(320, 180, camera.PALETTE, canvas.pixels)
        if self.h265_only:
            return [hevc.encode_idr(320, 180, luma, cb, cr)]
        return [video.encode_idr(320, 180, luma, cb, cr)]

    def rtsp_server(self):
        """Its video and speaker over RTSP (a local port), made the first time (a thread: never in the browser)."""
        if self.server is None:
            from drivers._core import rtsp
            self.server = rtsp.RtspServer(self.video_frame, self.account, fps=4, backchannel=self.kind != "fixed",
                                          codec="H265" if self.h265_only else "H264")
        return self.server

    @property
    def heard(self):
        """mu-law bytes its speaker got (the backchannel)."""
        return self.server.heard if self.server is not None else 0

    def picture(self, size=(640, 360)):
        pan, tilt, zoom = self.position()
        visitor = None
        if self.visit_started is not None:
            progress = (time.time() - self.visit_started) / VISIT_SECONDS
            visitor = progress if progress <= 1 else None
            if progress > 1:
                self.visit_started = None
        brand, model = NAMES[self.kind]
        return camera.draw_scene(size[0], size[1], pan=pan, tilt=tilt, zoom=zoom, night=self.night, covered=self.covered,
                                 car=self.car, visitor=visitor, name=model)

    # ---- the protocol --------------------------------------------------------------------------------------------

    def _authorised(self, envelope):
        """The WS-Security digest checked against the camera's account (as a real camera does)."""
        found = re.search(rb"<wsse:Username>(.*?)</wsse:Username>.*?<wsse:Password[^>]*>(.*?)</wsse:Password>.*?"
                          rb"<wsse:Nonce[^>]*>(.*?)</wsse:Nonce>.*?<wsu:Created>(.*?)</wsu:Created>", envelope, re.S)
        if not found:
            return False
        username, digest, nonce, created = (part.decode() for part in found.groups())
        expected = base64.b64encode(hashlib.sha1(base64.b64decode(nonce) + created.encode()
                                                 + self.account[1].encode()).digest()).decode()
        return username == self.account[0] and digest == expected

    def respond(self, request):
        if request[0] == "get":
            self.calls.append("snapshot")
            if not request[2]:
                return 401, b"", "text/plain"
            return 200, self.picture((320, 180) if "profile=sub" in request[1] else (640, 360)), "image/png"
        _, service, envelope = request
        name = re.search(rb"<s:Body><\w+:(\w+)", envelope)
        name = name.group(1).decode() if name else ""
        self.calls.append(name)
        if name == "GetSystemDateAndTime":
            now = time.gmtime()
            return _answer("<tds:GetSystemDateAndTimeResponse><tds:SystemDateAndTime><tt:UTCDateTime><tt:Time>"
                           "<tt:Hour>%d</tt:Hour><tt:Minute>%d</tt:Minute><tt:Second>%d</tt:Second></tt:Time><tt:Date>"
                           "<tt:Year>%d</tt:Year><tt:Month>%d</tt:Month><tt:Day>%d</tt:Day></tt:Date></tt:UTCDateTime>"
                           "</tds:SystemDateAndTime></tds:GetSystemDateAndTimeResponse>"
                           % (now.tm_hour, now.tm_min, now.tm_sec, now.tm_year, now.tm_mon, now.tm_mday)).encode()
        if not self._authorised(envelope):
            return _answer(_fault("Sender not Authorized")).encode()
        handler = getattr(self, "_" + name, None)
        if handler is None:
            return _answer(_fault("Action not supported", "ter:ActionNotSupported")).encode()
        return _answer(handler(envelope)).encode()

    @staticmethod
    def _value(envelope, tag):
        found = re.search(rb"<\w+:%s[^>]*>(.*?)</\w+:%s>" % (tag.encode(), tag.encode()), envelope, re.S)
        return found.group(1).decode() if found else None

    @staticmethod
    def _vector(envelope, tag):
        found = re.search(rb"<\w+:%s>(.*?)</\w+:%s>" % (tag.encode(), tag.encode()), envelope, re.S)
        if not found:
            return None, None, None
        inner = found.group(1)
        pan_tilt = re.search(rb'PanTilt x="([-0-9.]+)" y="([-0-9.]+)"', inner)
        zoom = re.search(rb'Zoom x="([-0-9.]+)"', inner)
        return (float(pan_tilt.group(1)) if pan_tilt else None, float(pan_tilt.group(2)) if pan_tilt else None,
                float(zoom.group(1)) if zoom else None)

    def _GetDeviceInformation(self, envelope):
        brand, model = NAMES[self.kind]
        return ("<tds:GetDeviceInformationResponse><tds:Manufacturer>%s</tds:Manufacturer><tds:Model>%s</tds:Model>"
                "<tds:FirmwareVersion>1.2.3</tds:FirmwareVersion><tds:SerialNumber>%s</tds:SerialNumber>"
                "<tds:HardwareId>SIM-1</tds:HardwareId></tds:GetDeviceInformationResponse>") % (brand, model, self.serial)

    def _GetCapabilities(self, envelope):
        ptz = "<tt:PTZ><tt:XAddr>%s/onvif/ptz_service</tt:XAddr></tt:PTZ>" % self.base if self.kind == "ptz" else ""
        return ("<tds:GetCapabilitiesResponse><tds:Capabilities><tt:Device><tt:XAddr>%s/onvif/device_service"
                "</tt:XAddr></tt:Device><tt:Events><tt:XAddr>%s/onvif/events_service</tt:XAddr></tt:Events>"
                "<tt:Imaging><tt:XAddr>%s/onvif/imaging_service</tt:XAddr></tt:Imaging>"
                "<tt:Media><tt:XAddr>%s/onvif/media_service</tt:XAddr></tt:Media>%s<tt:Extension>"
                "<tt:Recording><tt:XAddr>%s/onvif/recording_service</tt:XAddr></tt:Recording>"
                "<tt:Search><tt:XAddr>%s/onvif/search_service</tt:XAddr></tt:Search>"
                "<tt:Replay><tt:XAddr>%s/onvif/replay_service</tt:XAddr></tt:Replay></tt:Extension></tds:Capabilities>"
                "</tds:GetCapabilitiesResponse>") % (self.base, self.base, self.base, self.base, ptz, self.base, self.base, self.base)

    @staticmethod
    def _iso(moment):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(moment))

    def _GetRecordingSummary(self, envelope):
        return ("<tse:GetRecordingSummaryResponse xmlns:tse=\"http://www.onvif.org/ver10/search/wsdl\"><tse:Summary>"
                "<tt:DataFrom>%s</tt:DataFrom><tt:DataUntil>%s</tt:DataUntil><tt:NumberRecordings>1</tt:NumberRecordings>"
                "</tse:Summary></tse:GetRecordingSummaryResponse>") % (self._iso(self.recorded_since), self._iso(time.time()))

    def _GetRecordings(self, envelope):
        return ("<trc:GetRecordingsResponse xmlns:trc=\"http://www.onvif.org/ver10/recording/wsdl\"><trc:RecordingItem>"
                "<tt:RecordingToken>SD_DISK_20200101</tt:RecordingToken></trc:RecordingItem></trc:GetRecordingsResponse>")

    def _GetReplayUri(self, envelope):
        if self._value(envelope, "RecordingToken") != "SD_DISK_20200101":
            return _fault("No such recording", "ter:InvalidArgVal")
        return ("<trp:GetReplayUriResponse xmlns:trp=\"http://www.onvif.org/ver10/replay/wsdl\"><trp:Uri>rtsp://camera-sim/replay"
                "</trp:Uri></trp:GetReplayUriResponse>")

    def _GetProfiles(self, envelope):
        ptz = "<tt:PTZConfiguration token=\"ptz0\"><tt:Name>PTZ</tt:Name></tt:PTZConfiguration>" if self.kind == "ptz" else ""
        if self.kind != "fixed":  # a speaker: the doorbell and the PTZ camera
            ptz += '<tt:AudioOutputConfiguration token="ao0"><tt:Name>Speaker</tt:Name></tt:AudioOutputConfiguration>'
        profile = ('<trt:Profiles token="%s" fixed="true"><tt:Name>%s</tt:Name>'
                   '<tt:VideoSourceConfiguration token="vsc0"><tt:Name>Source</tt:Name><tt:SourceToken>vs0</tt:SourceToken>'
                   '</tt:VideoSourceConfiguration><tt:VideoEncoderConfiguration token="v%s">'
                   "<tt:Name>v</tt:Name><tt:Encoding>%s</tt:Encoding><tt:Resolution><tt:Width>%d</tt:Width><tt:Height>%d"
                   "</tt:Height></tt:Resolution><tt:RateControl><tt:FrameRateLimit>%d</tt:FrameRateLimit></tt:RateControl>"
                   "</tt:VideoEncoderConfiguration>%s</trt:Profiles>")
        return "<trt:GetProfilesResponse>%s%s%s</trt:GetProfilesResponse>" % (
            profile % ("main", "Main", "1", "H265" if self.h265_only else "H264", 640, 360, 4, ptz),
            profile % ("sub", "Sub", "2", "H265" if self.h265_only else "H264", 320, 180, 4, ptz),
            profile % ("hevc", "H265", "3", "H265", 2560, 1440, 20, ""))

    def _GetSnapshotUri(self, envelope):
        return ("<trt:GetSnapshotUriResponse><trt:MediaUri><tt:Uri>%s/snapshot.png?profile=%s</tt:Uri>"
                "</trt:MediaUri></trt:GetSnapshotUriResponse>") % (self.base, self._value(envelope, "ProfileToken"))

    def _GetStreamUri(self, envelope):
        return ("<trt:GetStreamUriResponse><trt:MediaUri><tt:Uri>rtsp://camera-sim/%s</tt:Uri></trt:MediaUri>"
                "</trt:GetStreamUriResponse>") % self._value(envelope, "ProfileToken")

    def _GetImagingSettings(self, envelope):
        return ("<timg:GetImagingSettingsResponse xmlns:timg=\"http://www.onvif.org/ver20/imaging/wsdl\"><timg:ImagingSettings>"
                "<tt:Focus><tt:AutoFocusMode>%s</tt:AutoFocusMode></tt:Focus></timg:ImagingSettings>"
                "</timg:GetImagingSettingsResponse>") % ("AUTO" if self.autofocus else "MANUAL")

    def _SetImagingSettings(self, envelope):
        mode = self._value(envelope, "AutoFocusMode")
        if mode:
            self.autofocus = mode.upper() == "AUTO"
        return "<timg:SetImagingSettingsResponse xmlns:timg=\"http://www.onvif.org/ver20/imaging/wsdl\"/>"

    def _GetNodes(self, envelope):
        return ('<tptz:GetNodesResponse><tptz:PTZNode token="node0"><tt:Name>Node</tt:Name>'
                "<tt:HomeSupported>true</tt:HomeSupported><tt:AuxiliaryCommands>tt:IRLamp|On</tt:AuxiliaryCommands>"
                "<tt:AuxiliaryCommands>tt:IRLamp|Off</tt:AuxiliaryCommands><tt:AuxiliaryCommands>tt:Wiper|On"
                "</tt:AuxiliaryCommands></tptz:PTZNode></tptz:GetNodesResponse>")

    def _freeze(self):
        self.pan, self.tilt, self.zoom = self.position()
        self.velocity = self.moving_since = None

    def _ContinuousMove(self, envelope):
        self._freeze()
        pan, tilt, zoom = self._vector(envelope, "Velocity")
        self.velocity, self.moving_since = (pan or 0.0, tilt or 0.0, zoom or 0.0), time.time()
        return "<tptz:ContinuousMoveResponse/>"

    def _RelativeMove(self, envelope):
        self._freeze()
        pan, tilt, zoom = self._vector(envelope, "Translation")
        self.pan = max(-1.0, min(1.0, self.pan + (pan or 0)))
        self.tilt = max(-1.0, min(1.0, self.tilt + (tilt or 0)))
        self.zoom = max(0.0, min(1.0, self.zoom + (zoom or 0)))
        return "<tptz:RelativeMoveResponse/>"

    def _AbsoluteMove(self, envelope):
        self._freeze()
        pan, tilt, zoom = self._vector(envelope, "Position")
        self.pan, self.tilt = max(-1.0, min(1.0, pan or 0)), max(-1.0, min(1.0, tilt or 0))
        self.zoom = max(0.0, min(1.0, zoom or 0))
        return "<tptz:AbsoluteMoveResponse/>"

    def _Stop(self, envelope):
        self._freeze()
        return "<tptz:StopResponse/>"

    def _GotoHomePosition(self, envelope):
        self._freeze()
        self.pan = self.tilt = self.zoom = 0.0
        return "<tptz:GotoHomePositionResponse/>"

    def _GetPresets(self, envelope):
        return "<tptz:GetPresetsResponse>%s</tptz:GetPresetsResponse>" % "".join(
            ('<tptz:Preset token="%s"><tt:Name>%s</tt:Name><tt:PTZPosition><tt:PanTilt x="%s" y="%s"/><tt:Zoom x="%s"/>'
             "</tt:PTZPosition></tptz:Preset>") % ((item["token"], item["name"]) + tuple(item["position"])) for item in self.presets)

    def _GetStatus(self, envelope):
        pan, tilt, zoom = self.position()
        return ('<tptz:GetStatusResponse><tptz:PTZStatus><tt:Position><tt:PanTilt x="%s" y="%s"/><tt:Zoom x="%s"/>'
                "</tt:Position><tt:MoveStatus><tt:PanTilt>%s</tt:PanTilt></tt:MoveStatus></tptz:PTZStatus>"
                "</tptz:GetStatusResponse>") % (pan, tilt, zoom, "MOVING" if self.velocity else "IDLE")

    def _SetPreset(self, envelope):
        self._freeze()
        token = str(self.next_preset)
        self.next_preset += 1
        self.presets.append({"token": token, "name": self._value(envelope, "PresetName") or token,
                             "position": (self.pan, self.tilt, self.zoom)})
        return "<tptz:SetPresetResponse><tptz:PresetToken>%s</tptz:PresetToken></tptz:SetPresetResponse>" % token

    def _RemovePreset(self, envelope):
        token = self._value(envelope, "PresetToken")
        self.presets = [item for item in self.presets if item["token"] != token]
        return "<tptz:RemovePresetResponse/>"

    def _GotoPreset(self, envelope):
        token = self._value(envelope, "PresetToken")
        preset = next((item for item in self.presets if item["token"] == token), None)
        if preset is None:
            return _fault("No such preset", "ter:NoToken")
        self._freeze()
        self.pan, self.tilt, self.zoom = preset["position"]
        return "<tptz:GotoPresetResponse/>"

    def _SendAuxiliaryCommand(self, envelope):
        data = self._value(envelope, "AuxiliaryData") or ""
        if data.startswith("tt:IRLamp"):
            self.ir_lamp = data.endswith("On")
        elif data.startswith("tt:Wiper"):
            self.wipes += 1
        return "<tptz:SendAuxiliaryCommandResponse><tptz:AuxiliaryResponse>OK</tptz:AuxiliaryResponse></tptz:SendAuxiliaryCommandResponse>"

    def _SystemReboot(self, envelope):
        self.reboots += 1
        self.started = self.synced = time.time()
        self._tell("last_reboot", "Changed")
        self._tell("last_clock_sync", "Changed")
        return "<tds:SystemRebootResponse><tds:Message>Rebooting</tds:Message></tds:SystemRebootResponse>"

    def _SetSystemDateAndTime(self, envelope):
        self.clock_set = self.synced = time.time()
        self._tell("last_clock_sync", "Changed")
        return "<tds:SetSystemDateAndTimeResponse/>"

    def _GetEventProperties(self, envelope):
        topics = ['<RuleEngine><CellMotionDetector><Motion wstop:topic="true"/></CellMotionDetector>'
                  '<MyRuleDetector><PeopleDetect wstop:topic="true"/><VehicleDetect wstop:topic="true"/>%s</MyRuleDetector>'
                  '<TamperDetector><Tamper wstop:topic="true"/></TamperDetector></RuleEngine>'
                  % ('<Visitor wstop:topic="true"/>' if self.kind == "doorbell" else ""),
                  '<AudioAnalytics><Audio><DetectedSound wstop:topic="true"/></Audio></AudioAnalytics>',
                  '<Device><Trigger><DigitalInput wstop:topic="true"/><Relay wstop:topic="true"/></Trigger><HardwareFailure>'
                  '<StorageFailure wstop:topic="true"/></HardwareFailure></Device>',
                  '<Monitoring><ProcessorUsage wstop:topic="true"/><OperatingTime><LastReboot wstop:topic="true"/>'
                  '<LastReset wstop:topic="true"/><LastClockSynchronization wstop:topic="true"/></OperatingTime>'
                  '<Backup><Last wstop:topic="true"/></Backup></Monitoring>',
                  '<RecordingConfig><JobState wstop:topic="true"/></RecordingConfig>']
        return "<tev:GetEventPropertiesResponse><wstop:TopicSet>%s</wstop:TopicSet></tev:GetEventPropertiesResponse>" % "".join(topics)

    def _CreatePullPointSubscription(self, envelope):
        self.pull = "%s/onvif/pull/%d" % (self.base, len(self.calls))
        # As the standard has it: the state of a property first ("Initialized"), which is not an event.
        with self.news:
            self.pending[0:0] = [("tns1:Device/Trigger/DigitalInput", "LogicalState", "true", "Initialized")] + [
                self._status(key)[:3] + ("Initialized", self._status(key)[3])
                for key in ("relay", "processor", "last_reboot", "last_reset", "last_clock_sync", "last_backup",
                            "recording_job")]
        return ("<tev:CreatePullPointSubscriptionResponse><tev:SubscriptionReference><wsa:Address>%s</wsa:Address>"
                "</tev:SubscriptionReference><wsnt:CurrentTime>now</wsnt:CurrentTime><wsnt:TerminationTime>later"
                "</wsnt:TerminationTime></tev:CreatePullPointSubscriptionResponse>") % self.pull

    def _PullMessages(self, envelope):
        """The news since the last pull; with none, it waits up to the asked Timeout (at most 60 s) for some."""
        wait = re.search(rb"<\w+:Timeout>PT(\d+)S</\w+:Timeout>", envelope)
        seconds = min(60, int(wait.group(1))) if wait else 0
        self.waits.append("PT%dS" % seconds)
        with self.news:
            if not self.pending and seconds:
                self.news.wait_for(lambda: self.pending, timeout=seconds)
            messages, self.pending = self.pending, []
        def told(topic, item, value, operation, source=None):
            source = '<tt:Source><tt:SimpleItem Name="%s" Value="%s"/></tt:Source>' % source if source else ""
            return ('<wsnt:NotificationMessage><wsnt:Topic Dialect="http://www.onvif.org/ver10/tev/topicExpression/'
                    'ConcreteSet">%s</wsnt:Topic><wsnt:Message><tt:Message PropertyOperation="%s">%s<tt:Data>'
                    '<tt:SimpleItem Name="%s" Value="%s"/></tt:Data></tt:Message></wsnt:Message></wsnt:NotificationMessage>'
                    ) % (topic, operation, source, item, value)
        return "<tev:PullMessagesResponse>%s</tev:PullMessagesResponse>" % "".join(told(*message) for message in messages)

    def _GetRelayOutputs(self, envelope):
        return ('<tds:GetRelayOutputsResponse><tds:RelayOutputs token="R1"><tt:Properties><tt:Mode>Bistable</tt:Mode>'
                '<tt:DelayTime>PT0S</tt:DelayTime><tt:IdleState>open</tt:IdleState></tt:Properties></tds:RelayOutputs>'
                '</tds:GetRelayOutputsResponse>')

    def _Renew(self, envelope):
        self.renewals += 1
        return "<wsnt:RenewResponse><wsnt:TerminationTime>later</wsnt:TerminationTime></wsnt:RenewResponse>"


class MockOnvifConnection(MockConnection):
    """Drop-in for OnvifConnection: the same calls, answered by a MockOnvifCamera (a wrong account refused)."""

    waits = False  # no thread waits on it (the browser has none): the camera tells its events itself (report)

    def __init__(self, target, device=None, **behaviour):
        super().__init__(device or MockOnvifCamera(), **behaviour)
        target = target if isinstance(target, dict) else {"ip": target, "key": ""}
        from drivers.onvif.connection import credentials
        self.ip = target.get("ip")
        self.username, self.password = credentials(target.get("key"))
        self.services = {"device": "http://%s%s" % (self.ip, protocol.DEVICE_PATH)}

    def connect(self):
        super().connect()

    def set_services(self, services):
        self.services.update(services)

    def request(self, service, body, to=None, timeout=None):
        header = protocol.pull_header(to) if to else ""
        data = protocol.envelope(service, body, header_extra=header)
        if self.username:
            security = protocol.security_header(self.username, self.password)
            inner = security[len("<s:Header>"):-len("</s:Header>")]
            data = data.replace(b"<s:Header>", b"<s:Header>" + inner.encode(), 1) if b"<s:Header>" in data \
                else data.replace(b"<s:Body>", security.encode() + b"<s:Body>", 1)
        answer = super().request(("soap", service, data))
        try:
            protocol.parse(answer)
        except protocol.OnvifError as error:
            raise DriverError(error.code, str(error))
        return answer

    def stream_url(self, uri):
        """The simulated camera's video: its own RTSP server on this machine (made now)."""
        return self.device.rtsp_server().url

    def fetch(self, url):
        status, data, kind = super().request(("get", url, bool(self.username)))
        if status != 200:
            raise DriverError("auth_failed" if status == 401 else "protocol_error", "HTTP %s" % status)
        return data, kind


class MockOnvif:
    """A MockOnvifCamera on a local port (HTTP), for the real link (connection.py): SOAP posts, and its picture
    behind Basic authentication with the camera's account. `address` is what the link takes as the "ip"."""

    def __init__(self, device=None, kind="ptz"):
        import base64 as b64
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        self.device = device or MockOnvifCamera(kind)
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, data, kind, headers=()):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                for name, value in headers:
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                answer = mock.device.respond(("soap", "any", body))
                self._send(400 if b"Fault" in answer else 200, answer, "application/soap+xml; charset=utf-8")

            def do_GET(self):
                given = self.headers.get("Authorization") or ""
                wanted = "Basic " + b64.b64encode(("%s:%s" % mock.device.account).encode()).decode()
                if given != wanted:
                    return self._send(401, b"", "text/plain", [("WWW-Authenticate", 'Basic realm="camera"')])
                status, data, kind = mock.device.respond(("get", self.path, True))
                self._send(status, data, kind)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.device.base = "http://127.0.0.1:%d" % self.port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def address(self):
        return "127.0.0.1:%d" % self.port

    def close(self):
        self.server.shutdown()
        self.server.server_close()
