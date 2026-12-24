# ONVIF – comparison notes

[Magyar változat](NOTES.hu.md)

2026-12-04 · v1 ("Camera – starting feature set and the way to extend it", a claude.ai document; the background is in the "Camera device
brainstorming" document; both in Hungarian).

## Sources

1. **Maker (standard):** the WSDLs of ONVIF Core, Media (ver10), PTZ (ver20) and Event (ver10) and the description of
   Profile S/T. SOAP 1.2 over HTTP, WS-Security UsernameToken with a password digest (`Base64(SHA1(nonce + created + password))`),
   WS-Discovery on the 239.255.255.250:3702 group.
2. **Home Assistant `onvif` integration** (local clone, `components/onvif`, only as protocol knowledge): when adding, it
   accepts only an H.264 profile (`no_h264` error); one camera per profile; a single `onvif.ptz` service
   (`ContinuousMove`, `RelativeMove`, `AbsoluteMove`, `GotoPreset`, `Stop`; pan, tilt, zoom, distance, speed,
   duration); events with PullPoint, or with a webhook if the camera can do it; switches for the IR lamp, the wiper
   and autofocus; buttons for restarting and setting the time. The topic → event mapping is in the `onvif-parsers`
   package; we map the common topics with our own table (`protocol.TOPICS`).
3. **Home Assistant `camera` and `generic`:** the picture proxy with a token changed every 5 minutes, the MJPEG built from
   snapshots (`frame_interval`), the `orientation` and `preload_stream` settings; the `generic` camera accepts a separate snapshot
   and stream URL, Basic/Digest authentication and an RTSP transport mode.
4. **go2rtc, Frigate:** the pattern of real live video (WebRTC/MSE/HLS) and recording – for steps 3–4.

## Decisions

- **Our own SOAP code without a dependency** (`protocol.py`, `xml.etree`), not `onvif-zeep`: nothing has to be
  installed on the controller, and it runs in the browser's Python (Dev Tool) too.
- **The camera's clock:** the camera checks the WS-Security timestamp; if it refuses a request, the connection asks for the
  camera's time (`GetSystemDateAndTime`, without authentication) and signs the next ones with the difference (HA too
  handles cameras with a wrong clock this way).
- **Profiles:** the largest H.264 profile is the main, the smallest the sub stream. We add a camera with H.265 only too (the
  snapshot works anyway), but give a warning: the browsers' support for H.265 is incomplete.
- **Snapshot:** the address of `GetSnapshotUri`, the main profile's, if there is none, the sub profile's. The host of the address is replaced with the
  camera's address (its port stays): some cameras give a name that only their own network knows.
  Basic and Digest authentication with the camera's account.
- **Events:** PullPoint (`CreatePullPointSubscription` for 10 minutes, `Renew` before it expires). On the real connection
  a separate thread per camera keeps a `PullMessages` open (`Timeout` 50 s): the camera answers at the moment of the event,
  and the controller reads it again at once (`on_update`), like HA's long poll. Where there is no thread (the
  browser's Python, Dev Tool), and on the mock's connection, it asks at every reading without waiting; the simulated camera
  signals by itself (`report`). A `PropertyOperation="Initialized"` message (the property's state at subscribing) is not
  an event. There is no webhook: the camera would have to call in to the controller (incoming port, firewall rule). An event counts when its
  data turns true. Which events it offers is put together from the topics the camera knows (`GetEventProperties`).
- **The controller keeps** the state of on/off, privacy mode and motion detection (ONVIF has no common command
  for them): when off and in privacy mode there is no picture and no event picture, with motion detection off the detections
  (motion, person, vehicle, sound…) are left out, tamper, the input and a storage fault are not. Rotating and
  mirroring the picture is the controller's too (HA's `orientation` setting). File: `<data folder>/camera-settings.json`.
- **Event pictures:** at every new event (at most every 10 seconds per kind) a snapshot on the controller,
  the last 50 per camera, for at most 7 days and up to 20 MB (`<data folder>/camera-events/`), like the local event media
  store of HA's Nest integration.
- **PTZ step by step on the UI** (relative movement): a "Stop" command that got stuck would not stop a continuous
  movement. The driver knows all three modes (from an automation, from the API).
- **Where the camera stands:** the position from `GetStatus` in the properties of `ptz` (pan, tilt, zoom), and if it stands at a preset's
  place (within 0.02), the preset too.

- **Video with our own pure Python gateway** (0.82.0, the owner's decision: no go2rtc, no download). By the pattern of go2rtc
  and Frigate we read a camera once (RTSP, interleaved TCP: it works behind NAT and a firewall too,
  Digest/Basic), and pack the H.264 **without transcoding**: fragmented MP4 for the live picture (MSE in the browser),
  HLS (fMP4, segments of ~2 s) for Cast devices, an MP4 file for the recording. Transcoding (H.265 → H.264) is left out: it would need
  ffmpeg. The seconds before the start come from a ring buffer (the `lookback` of HA's `record` works this way too,
  if the stream runs preloaded).
- **Two-way sound over the ONVIF backchannel** (`Require: www.onvif.org/ver20/backchannel`, PCMU 8 kHz), as
  go2rtc speaks to the cameras too; the UI turns the sound of the browser's microphone into μ-law. No WebRTC is needed for it.
- **Reduced picture:** HA resizes the full picture (PIL); we ask for the snapshot of the camera's sub profile if the
  width asked for is small – so there is no image processing on the controller.
- **Autofocus:** `GetImagingSettings` / `SetImagingSettings` of the `imaging` service (`Focus/AutoFocusMode`),
  only if it is among the camera's picture settings.
- **Recording on the controller** (off / at an event / continuously): the event clip starts from the ring buffer 5 s before
  the event, and lasts until 10 s after the last event (at most 2 minutes) – like Frigate's "pre/post capture";
  the continuous recording consists of pieces of a minute, cut at a key frame (the next piece starts with the same frame,
  so there is no gap). The file name carries the kind, the events and the keeping (`<id>+<tenths of s>+<kind>+<events>
  [+keep].mp4`), there is no separate database; the old `<id>-<tenths of s>.mp4` counts as a manual recording.
- **The camera's own recordings (ONVIF Profile G):** `GetRecordingSummary` (search) gives the range,
  `GetRecordings` (recording) the recording's token, `GetReplayUri` (replay) the address; playback is over RTSP with the
  `Require: onvif-replay`, `Range: clock=…Z-` and `Rate-Control: yes` headers (ONVIF Streaming Spec). Only if
  all three services are in the `Extension` part of `GetCapabilities`. A separate reading per viewer (the replay
  is not shared as the live picture is), at the end of the recording we don't open it again. HA can't do this; Frigate/NVRs work from their
  own recordings.
- **Mirroring clips** (`camera_mirror.py`, in the central): every five seconds it compares the recordings of the controllers of the recording
  cameras with the copies of the mirror controller (`camera-mirror` folder, the same file names and limits), and
  copies the missing event and manual recordings (not the continuous ones: they are too large) and the mark of keeping. The
  central pulls, the controller does not push: after a controller was out it makes up for it by itself. By default the central's machine is the mirror; with
  one controller there is no mirror. A recording above 40 MB does not go (it travels in one message). The copy outlives the original
  (deleted by the controller's limits), deleting by hand deletes everywhere.

- **H.265 without transcoding** (0.82.0): go2rtc too gives it to the browser this way, if the browser can do it. RTP: RFC 7798 (single NAL,
  aggregation (48) and fragment (49) packet, without DONL, as the cameras send it); SDP: `sprop-vps/sps/pps`. In fMP4 an
  `hvc1` track with `hvcC` (the parameter sets only in that, not in the samples); the codec string by ISO/IEC 14496-15
  E.3. We choose the H.264 profiles first (every browser can play them), H.265 only for a camera with H.265 only.
  The browser decides with `MediaSource.isTypeSupported`; where it can't, a picture every second and an explanation. If the camera
  changes the stream during viewing, the viewers get the new init segment too, the browser follows it with
  `SourceBuffer.changeType`. The simulated cameras' H.265 comes from our own encoder (`drivers/_core/hevc.py`: every 16×16 block is PCM, with the
  few CABAC items it needs); that Chrome decodes it without a fault was checked by hand (the pixels are in
  their places), and the e2e plays it too with the installed Chrome.
- **No WebRTC** (by the owner's rules): the video would come to the controller directly over UDP, which would need an incoming
  firewall rule on the controller's machine (on Windows a pop-up question: a manual step, a security setting), and remotely
  it would not work without a TURN relay. The present way (fMP4 with MSE through the central) works everywhere, with a delay of ~1–2 s.

## Quirks (known, from the standard and HA's issues)

- Many cameras give an inner or another address of theirs for the services in `GetCapabilities`: we always rewrite the services' address
  to the camera's own address (the path stays).
- Some cameras (e.g. Reolink, Tapo) ask for a separate ONVIF user, or ONVIF has to be turned on in the app:
  the error text and the pairing text say this.
- The auxiliary commands of the PTZ node differ by maker (`tt:IRLamp|On`, `tt:Wiper|On`; in places `IRLampOn`):
  we offer only the `tt:` forms.
- Some cameras send the WS-Discovery answer to the sender's port, others to 3702; the shared discovery waits for it on the
  asking socket.

## Open

- **It has not run on a real camera yet** (`draft`). The first test with a cheap ONVIF PTZ camera (Tapo C2xx or
  Reolink) on the ONVIF rows of the feature list.
- `fixtures/` has no real answer yet; the mock is built from the standard's examples and the form of HA's tests.
- HA (`event_manager.py`) sends a `SetSynchronizationPoint` too at the start (the camera sends the states again):
  with us there is no event state (motion "in progress"), only an event, so it is not needed.

## Capability survey (2026-12-09)

Measure: HA's `onvif` integration (camera, PTZ service, the binary_sensor and sensor entities of the event parsers,
switch: autofocus, IR lamp, wiper; button: restart, setting the clock) and the go2rtc / stream that goes with it.
Models: camera, PTZ camera, video doorbell. It has not run on a real camera yet.

| Area (HA) | Ours | Row |
|---|---|---|
| discovery, adding with an account, reauth, profiles | Yes | ONVIF-01–03 |
| picture, reduced picture, live picture, preloading, orientation | Yes | ONVIF-04, 05, 16–18 |
| on/off, motion detection on/off | Yes | ONVIF-06, 07 |
| events: motion, person, vehicle, animal, face, package, doorbell, line crossing, intrusion, tamper, sound, digital input, storage fault | Yes | ONVIF-08, 09 |
| events: state of the relay output (`Device/Trigger/Relay`), processor load (`Monitoring/ProcessorUsage`), last restart / reset / clock sync / backup (`Monitoring/OperatingTime/*`, `Monitoring/Backup/Last`), state of the recording job (`RecordingConfig/JobState`) | Yes (2026-12-10, simulated) | ONVIF-28 |
| PTZ: continuous, relative, absolute, speed, preset, home position | Yes | ONVIF-10–12 |
| switch: IR lamp, wiper, autofocus | Yes | ONVIF-13, 14 |
| button: restart, setting the clock | Yes | ONVIF-15 |
| recording, playing on a media player, two-way sound | Yes | ONVIF-19–21 |
| diagnostics, automations | Yes | ONVIF-23, 24 |

Beyond HA: event pictures, continuous and event recording with a timeline, the camera's own recordings, mirroring clips
(ONVIF-22, 25–27).

### The camera's own state (ONVIF-28, 2026-12-10)

Source: HA's `onvif` integration today calls the parsers of the `onvif_parsers` library (`parsers/uncategorized.py`),
read only as knowledge. Every topic is a property: after subscribing its state comes with an "Initialized" message,
then a change with "Changed"; so (unlike the events) we take these from the "Initialized" message too.

| Topic | Data (first `Data` item) | Ours (diagnostics) |
|---|---|---|
| `Device/Trigger/Relay` | `LogicalState`: `active` / `inactive` (Source: `RelayToken`) | "Relay output" binary, per relay output (the tokens of `GetRelayOutputs`, at most 4; if it does not tell, one) |
| `RecordingConfig/JobState` | `State`: `Active` / `Idle` (Source: `RecordingJobToken`) | "Recording job running": any of the jobs is active |
| `Monitoring/ProcessorUsage` | `Value`: 0–1 (some cameras 0–100; HA handles it this way too: ≤ 1 → ×100) | "Processor load", %, a read-only number |
| `Monitoring/OperatingTime/LastReboot`, `LastReset`, `LastClockSynchronization`, `Monitoring/Backup/Last` | `Status`: xs:dateTime | text, in the controller's local time ("YYYY-MM-DD HH:MM"); invalid date: unknown |

Only the capability whose topic the camera lists in its `GetEventProperties` answer is shown. It has not run on a real camera
yet: whether the relay's token matches (Source ↔ `GetRelayOutputs`) is uncertain, so with one relay the value of any
token counts.
