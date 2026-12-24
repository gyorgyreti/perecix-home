# Xiaomi cameras – comparison notes

[Magyar változat](NOTES.hu.md)

Connecting the Xiaomi (Mi Home) Wi-Fi cameras: the Xiaomi account, the MIoT settings (miIO on the local network, the cloud
as a fallback), and the video directly from the camera (MISS over the CS2 transport). The feature list and the scope:
`docs/devices-and-features.md` point 19 (XMC-01…30).

## Sources

1. **Maker:** there is no public protocol description. The settings are from the MIoT specification (miot-spec.org, the two cameras'
   specs on 2026-12-08: `chuangmi.camera.046c04`, `chuangmi.camera.075ae1`): siid/piid, values, whether they can be written.
2. **How others solve it (protocol knowledge only, no code taken over):**
   - Home Assistant's official `ha_xiaomi_home`: an OAuth account, entities from the spec; there is no live picture ("by design").
   - `hass-xiaomi-miot` (HACS): signing in with the account's password (serviceLogin → serviceLoginAuth2, the code by email / SMS,
     `identity/list`), the signed API calls (RC4, SHA-1 signature, `_nonce`), the cloud's motion clips; live picture only in an
     open PR, with go2rtc.
   - go2rtc's `xiaomi` source: this is the most exact description of MISS and CS2 (the `miss_get_vendor` call, the X25519 +
     NaCl box key, the ChaCha20 nonce, CS2's LAN_SEARCH / PUNCH / READY / DRW / DRW_ACK frames, MISS's command codes,
     the 32-byte media header, the motor command, the speaker).
   - python-miio: the miIO packet (Hello, AES-128-CBC with the token's MD5, md5 checksum).
3. **Issues:** captcha at the password sign-in (more frequent from a cloud IP); the code is needed only at the first sign-in, not after the
   pass token; the old (2017–2019) cameras speak TUTK, not CS2; some cameras answer only on CS2 TCP;
   the speaker's codec differs by model (PCMA or Opus).

## Comparison and decisions

| Question | Others | Ours |
|---|---|---|
| Live picture | HA: none; go2rtc: its own MISS client | Our own MISS/CS2 client (`camera.py`), without go2rtc: the camera gate (`drivers/_core/streams.py`) reads it directly (a `{"reader"}` source), there is no separate process and no detour by RTSP. |
| Account | HA: OAuth (the official one), password (miot) | Password + code: OAuth would need the registration of a Xiaomi application. We don't store the code; with the pass token the next sign-in goes without a code. |
| Region | HA: the user chooses | All of them (de, cn, us, sg, ru, in, i2, tw) in turn, starting with the EU; we remember the region found for the camera. |
| Video key | go2rtc: asks for it at every connection | From the cloud, kept for 6 hours (KEYS_FOR); if the camera does not accept it, it asks for a new one once. |
| Settings | HA: through the cloud (the official one), local miIO (miot) | miIO on the local network with the token, if it does not answer: through the cloud. |
| Two lenses | go2rtc: `?channel=2` | The 2nd lens is channel 2's camera; its key is `<device>~2` (`drivers/_core/camera.camera_key`), the camera gate, the recordings and the pre-roll go with this; general, not only for Xiaomi. |
| Rotating | HA: none | MISS motor command (`0x112`, left / right / up / down), one click is 1–3 steps every 0.4 s, on the video's connection. |
| Talking | go2rtc: with the codec of the camera's sound | Opus (PyAV libopus, 8 kHz mono, 20 ms) if the camera sends Opus, otherwise A-law. |

## Quirks

- The HD quality of the C200 and the C300 is `videoquality` 3, the others' is 2 (`protocol.HD_THREE`).
- Starting the 2nd lens: `{"videoquality": -1, "videoquality2": q}`.
- The length in a CS2 frame is 2 bytes: big key pictures come in several DRW frames (the mock sends them this way too on UDP and TCP).
- On UDP every DRW frame has to be acknowledged, the commands sent again until acknowledged, the media put in order.

## Comparison with go2rtc's source (2026-12-08, `../reference/go2rtc`, 41e43dc)

Read through line by line: `pkg/xiaomi/cloud.go`, `crypto/`, `miss/client.go`, `miss/producer.go`, `miss/backchannel.go`,
`miss/cs2/conn.go`, `internal/xiaomi/xiaomi.go`, `DEVICES.md`. What was missing or different with us, and is fixed:

- **The code of the camera's answers is little-endian** (ours was big-endian): we would not have recognised a real camera's
  sign-in answer. Now `parse_command` is little-endian; at the sign-in (as in go2rtc) the text of the result decides.
- **A UDP acknowledgement only for a frame we keep:** if the ordering buffer is full, the frame stays unacknowledged, and the camera
  sends it again (with us it would have been lost, and the picture would fall apart).
- **The speaker:** A-law in 40 ms (320-byte) pieces; a different codec by model (`isa.camera.hlc6`, `df3`,
  `isc5c1`: 16-bit PCM; `chuangmi.camera.72ac1`: Opus); talking starts with the codec of the camera's sound (if
  no sound has come yet, it waits for it at most 2 s); after opening the speaker a wait of at most 1 s (go2rtc
  sleeps 1 s); `SPEAKER_START` goes with an empty body.
- **Opus to the speaker as the camera itself sends it** (read on the real CW100, 2026-12-09): the CW100's sound is Opus
  (1032), flags `0b10011000` (16 kHz), packets of ~305 bytes, TOC `0xba`: config 23 = CELT wideband 20 ms
  frames, two in a packet (40 ms). With the browser's (8 kHz, 20 ms, one frame) the CW100 stayed silent; now
  doubled to 16 kHz, libopus "lowdelay" (CELT), 40 ms packets (`sound.OpusEncoder`) for every Opus camera.
  go2rtc joins two 20 ms frames for the 72ac1, for the others it passes on the browser's packets.
- **The CW100 writes the encrypted answer (`0x1001`) in big-endian** (its other codes in little-endian): so
  `SPEAKER_STARTED` (0x107) was lost. `0x1001` is now accepted in both byte orders.
- **When closing, `VIDEO_STOP` first**, then CS2 `CLOSE` (this frees one of the camera's few stream places at once).
- **Media time by model:** `loock.cateye.v02` (and the TUTK `df3`, `isc5c1`) without time: the controller's clock;
  `yunlu.door.sd2106` in microseconds.
- **Peephole doorbell (`.cateye.`):** before connecting we wake it through the cloud (`/home/rpc/<did>`, `wakeup`).
- **The camera of feeders (`.feeder.`)** is a camera too.
- **The sign-in's `skipUrl` confirmation page:** we follow it once; the `ssecurity` of a sign-in with a pass token can come from the
  redirect's header too (until now we took it as an error if it was not in the first answer).
- **The mock** gives the C200 on TCP (by go2rtc's list the real one is `cs2+tcp`, H.265 + Opus); the CW100 `cs2`,
  H.265 + Opus.

Second round (the same day, with go2rtc's tests too), fixed:

- **The CS2 message's own length:** go2rtc does not trust it, it takes the size of the datagram / TCP frame received; we
  cut by the length field (a camera with a different field would have lost data). Now we take the received size too.
- **The end of the sign-in:** go2rtc requires the user id and the pass token too; we looked only at the service token and the
  `ssecurity`.
- **Always 1 s after opening the speaker** (go2rtc waits this long too, answer or not): what comes earlier can be lost.
- **The device list paged** (`has_more`, `max_did`): the camera is found in an account with more than 200 devices too.
- **HD = 3** on the `isa.camera.hlc9a` and `mxiang.camera.mod11` models too (the notes of go2rtc's device list).

Differences kept on purpose:

- On UDP we accept only packets from the camera's IP address (go2rtc from any address, if at least 8 bytes): a
  foreign machine must not disturb the stream. If a real camera answered from another address, the test will show it.
- At the end of talking we send `SPEAKER_STOP` (go2rtc sends nothing, the connection just closes).
- **The rotating command** (`0x112`, `{"operation": 1–4}`): go2rtc has only the code, its body is not there;
  ours is not from go2rtc, and it is not confirmed on a real camera yet: the first test on the C200.

The same: the account's steps (serviceLogin, serviceLoginAuth2, the code `identity/list` → `verify…` → `send…Ticket` →
`verify` with the ticket), the signed API call, `miss_get_vendor`, the NaCl box key and the ChaCha20 nonce, the CS2
handshake, DRW / DRW_ACK / PING / PONG, the TCP framing, the ordering (250 frames), the 2nd lens's command, the C200's /
C300's HD value (3), the motor command (not in go2rtc; ours is from the app's traffic).

Different on purpose: we keep the video key for 6 hours (go2rtc asks for it at every connection), when refused we ask for a
new one once; the code check is `trust=true` (the machine is trusted, it asks for a code less often; go2rtc `false`).

Taken over from the third comparison: the captcha's picture and typing it in (fetching the picture and the `ick` cookie, the text in the next
sign-in's `captCode`, or in `icode` when sending the code), and where Xiaomi sent the code (the masked email
or phone number under the "Verification code" field). While the code or the captcha is pending (for 10 minutes, with the same
password), the background does not sign in again: it would send a new code or give a new picture while the user is typing the previous one.

By the fourth comparison (go2rtc's tests: `cloud_test.go`, `cs2/conn_test.go`, and the CS2 worker again): an
unreadable message (a foreign datagram, a damaged item) is dropped, it does not break the connection; an unknown channel's frame is
acknowledged (UDP) but not stored; one command at a time (go2rtc's `cmdMu`), and only the command channel's acknowledgement
counts (the speaker's does not); on TCP whole frames from several threads too (a write lock); a deleting cookie (`Max-Age=0`) does not overwrite
the good one; "no available vendor support" (an old, legacy camera) is "not supported", not a protocol error. The steps of the sign-in
(the confirmation page once, the way with the pass token after the code, the captcha at the sign-in and at sending the code) are tested with fake Xiaomi
pages (`CloudLoginTest`).

In go2rtc but not with us (see the open questions): the TUTK and the old
(legacy, `devicepass`) cameras; battery cameras reached through the hub (`mxiang.camera.mwc10` + `subdid`); the camera's
sound with the picture (the sampling from the header's flag bits: 8 or 16 kHz; for Opus 48 kHz, 40 ms packets).

## Capability survey: Mi 360° Camera (1080p), `chuangmi.camera.026c02` (2026-12-09)

Product: Mi 360° Camera (1080p), MJSXJ10CM; in China „小米智能摄像机云台版SE+” (Smart Camera PTZ Version SE+), 2021.
1920×1080, 110° field of view, F2.1, microSD up to 32 GB, indoor, microphone and speaker, rotates in 360° (the maker does not give the
tilt angle). Sources: the datasheet and FAQ on mi.com (KA-06538), go2rtc's device list and its issue #1982
("PTZ Version SE+", cs2), the README of homebridge-xiaomi-go2rtc (MJSXJ10CM = 026c02; 16 kHz sound; the steps of the
PTZ), hass-xiaomi-miot #1676 (no live picture there), the MIoT spec (`urn:…:chuangmi-026c02:2`). A third project
calls it C300: that is wrong (the C300 is `xiaomi.camera.c01a01`).

The real camera, read only (local miIO), firmware 4.3.2_0436:

| Feature | MIoT | Values | On the real one | Ours |
|---|---|---|---|---|
| On/off (sleep) | 2.1 | bool | on | camera on/off |
| Picture by 180° | 2.2 | 0 / 180 | 0 | switch |
| Night vision | 2.3 | 0 on, 1 off, 2 automatic | 0 | selector |
| WDR | 2.5 | bool | off | switch |
| Colour picture in low light | 2.6 | bool | on | switch |
| Recording to the card | 2.7 | 0 always, 1 on motion, 2 never | 0 | selector |
| Motion tracking | 2.8 | bool | off | switch |
| Timestamp on the picture | 2.9 | bool | on | switch |
| Status light | 3.1 | bool | off | switch |
| Card state | 4.1 | 0–7 | 1 (no card) | diagnostics |
| The card's total / free / used space | 4.2–4.4 | KB (see below) | 2304 / 0 / 2304 without a card | GB, only if there is a card |
| Formatting, ejecting | 4 A1, A2 | action | – | button, with confirmation |
| Motion detection | 5.1 | bool | on | the camera's setting |
| Alarm interval | 5.2 | 0–30 minutes | 5 | slider |
| Sensitivity | 5.3 | 0 low, 1 high | 0 | selector |
| Start / end of watching | 5.4 / 5.5 | "HH:MM:SS" | 00:00:00 / 23:59:00 | time field (HH:MM) |
| Rotating, tilting | CS2 0x112 | operation 1–4 | not tried (it would move it) | arrows |
| Picture, talking | CS2 | H.265 20 fps, A-law 16 kHz | works | works |
| Maker's data | 1.1–1.4 | text | -4003 | the firmware from miIO.info |
| Google / Alexa stream | S7, S8 | cloud | 7.9 = 8.9 = 1 | not needed (there is a local picture) |
| Not documented | 9.1–17.1 | ? | they answer (e.g. 13.1 = 67) | we don't use them |

Quirks: without a card too it says 2304 for the total and the used space (so we show it only in states 0/2). The
size is in KB: the spec of the xiaovv camera writes it („存储总空间(KB)”), and a real chuangmi camera says 30294016 for a 32 GB
card (hass-xiaomi-miot #548). The sound is A-law at 16 kHz (640-byte pieces, 16000 bytes/s), the flag bits
(0b10011000) say this correctly: `protocol.sample_rate()` reads it well; for the camera's sound (XMC-29) it has to be taken from this.
One horizontal step of the PTZ is small (≈3 units), a vertical one bigger (≈9) by the homebridge plugin.

The C200 and the CW100 were surveyed the same way from their specs (not on the real ones yet): the C200's 2.9 is local storage, its alarm interval is
1–30, its night vision has values 3–5 too (infrared / colour / smart switching); the CW100's recording mode is in the reverse
order (0 never, 2 always), it has 12 card states, a three-level sensitivity, restart, distortion correction, an AI frame,
sound and light alarm; the form of the recording time left (3.6) and of the repetition (5.6) is unknown (XMC-31).

## Capability survey: Xiaomi Outdoor Camera CW100 Dual, `chuangmi.camera.075ae1` (2026-12-09)

Product: outdoor, two lenses, 2304×1296 per lens, H.265, microSD 16–256 GB, 2.4 GHz Wi-Fi, Bluetooth 5.2 (mi.com
datasheet; the pages of mi.com give 403 to an automatic reader). go2rtc: cs2, hevc + opus; in issue #2472 the CS2
command channel fills up ("pop buffer is full", "unknown msg f1f00000"), go2rtc PR #2489 fixes it; our
`camera.py` acknowledges and drops the unknown message, and keeps only the last 20 of the commands.
The real camera could not be reached on 2026-12-09: locally it is on another subnet, the cloud gave -704042011 (not reachable) for most
of the properties; what came is the cloud's stored value. Firmware: 5.3.1_0694 (1.4).

| Service | Feature | MIoT | Values | On the real one (cloud) | Ours |
|---|---|---|---|---|---|
| Camera | on/off | 2.1 | bool | ? | ✔ |
| Camera | whether it rotates (`ptz-camera`) | 2.2 | bool, read only | ? | ✗ (no PTZ in the model) |
| Camera | night vision | 2.3 | 0 off, 1 black and white, 2 smart colour | ? | ✔ |
| Camera | picture by 180°, timestamp, WDR, colour in low light | 2.4–2.7 | | ? | ✔ |
| Camera | recording mode | 2.11 | 0 never, 1 on motion, 2 always | ? | ✔ |
| Camera | distortion correction, AI frame | 2.14, 2.17 | bool | ? | ✔ |
| Camera | automatic / manual sound and light alarm | 2.15 / 2.16 | bool | ? / off | ✔ |
| Camera | restart | 2 A2 | action | | ✔ |
| Camera | infrared on / off event | 2 E1, E2 | event | | ✗ (cloud event, XMC-18) |
| Card | state | 3.1 | 0–11 | 1 (no card) | ✔ |
| Card | total / free / used space | 3.2–3.4 | KB | ? | ✔ |
| Card | recording time left | 3.6 | uint32, without a unit | ? | ✗ (XMC-31) |
| Card | flag of the "ejected" dialog | 3.5 | bool | ? | – (the app's internal flag) |
| Card | formatting, ejecting | 3 A1, A2 | action | | ✔ |
| Motion | on/off, interval, sensitivity, start, end | 5.1–5.5 | 1–30 minutes, 3 levels, "HH:MM:SS" | on, 10, medium, 00:00:00–23:59:00 | ✔ |
| Motion | repetition | 5.6 | text | ? | ✗ (XMC-31) |
| Light | status light | 4.1 | bool | off | ✔ |
| Speaker | volume, mute | 6.1, 6.2 | 0–100 | ? | ✔ |
| White light | on/off, brightness | 16.1, 16.2 | 1–100 | off, ? | ✔ |
| AI detection | face, person, motion, car, car mode, person approaching a car | 8.1, 8.6, 8.7, 8.21–8.23 | bool | ? | ✗ (by the scope –) |
| AI detection | showing the area, area on/off, sensitivity, area | 8.26–8.29 | bool, 3 levels, text | ? | ✗ |
| AI detection | motion, person, car, person approaching a car | 8 E4, E5, E8, E12 | event | | ✗ (cloud event) |
| Virtual fence | on/off, area, entering, leaving, showing; shape, number | 17.1–17.8 | bool, text | ? | ✗ |
| Virtual fence | entering / leaving | 17 E1, E2 | event | | ✗ |
| Privacy area | on/off, area | 18.1, 18.3 | bool, text | ? | ✗ (the full privacy mode is there) |
| Sound and light alarm | repetition, period, light, sound, setting, flashing (1 continuous, 2 fast, 3 slow), sound test, triggering event | 20.1–20.8 | text, bool, enum | ? | partly: light (20.3), sound (20.4), flashing (20.6) ✔ – together with 2.15 this is the "light coming on at motion"; the form of the text ones is unknown ✗ |
| Sound and light alarm | playing the alarm sound | 20 A1 | action | | ✗ |
| Video | codec, sound codec, bit depth, sampling, channels, codec and mode of talking, resolutions, centre of distortion | 9.1–9.10 | read only | ? | ✗ (belongs in the diagnostics) |
| Cloud | GOP, offsets | 14.1–14.3 | read only | ? | – (the cloud storage's) |
| Google / Alexa stream | | 19, 21 | cloud | ? | – (there is a local picture) |
| Other | `hl-camera-switch` | 22.1 | 0–3 | ? | ✗ (its meaning is unknown, XMC-26) |

## Events: the cloud's event list (XMC-18, 2026-12-09)

The camera sends its alarms (motion, person) only to Xiaomi's cloud; the controller gets nothing about them
on the local network (there is no event message on miIO or MISS either). Tried on a real account, on a real C200, CW100 and Mi 360°
(reading only):

- **What works:** `GET https://{region}.business.smartcamera.api.io.mi.com/common/app/get/eventlist`, signed like the
  other cloud requests (RC4; the path in the signature is the full `/common/app/get/eventlist`, the fields in the query). 405 to POST,
  401 when signed with a shorter path. The answer is `{"code": 0, "data": {"thirdPartPlayUnits": [...]}}` (in `data`, not in
  `result`). One item: `eventType` (several too, with a colon: `ObjectMotion:PeopleMotion`), `channel` (missing or
  `"0"` is the 1st lens, `"10"` the CW100's 2nd lens), `createTime` (ms), `duration`, `isAlarm`. No cloud subscription is
  needed; Mi Home's event list shows the same. Delay: about 5–10 s into the cloud, and the interval of the query (5 s).
- **What does not:** `/user/get_user_device_data` (always empty); Xiaomi's cloud MQTT (ha_xiaomi_home's way) goes with Home
  Assistant's own OAuth application, its licence allows it only within HA: it can't be used.
- Types seen: `ObjectMotion`, `PeopleMotion`, `IgnoreEvent` (we drop it). The other words (`Face`, `Pet`, `Car`,
  `Cry`, `Fence`) are taken by the cameras' settings (`protocol.EVENT_WORDS`); what is unknown counts as
  motion.
- The driver asks only for a camera that is seen (displayed), every 5 s, for the last 5 minutes; the first query only
  takes note (an old event makes no clip). If the cloud does not answer, it logs it once, and the camera does not go offline.
- The camera's motion detection and the interval of the alarms (Mi Home: 3–30 minutes) are decided in the camera: with continuous motion too
  an event comes only this often (on a real Mi 360°: 17:40:46, 17:45:04, 17:48:19). So the clip lasts as long as
  the picture moves: the controller sees this itself from the key pictures (`drivers/_core/motion.py`). Our own motion detection running on the controller (trees in the wind, zones) is separate work.

## Open questions (on a real camera)

- [Mi 360° 1080p] the steps of rotating on the real one (the horizontal and the vertical step differ); writing the settings.
- [C200] the meaning of the night vision values 3–5; [CW100] the unit of 3.6 and the form of 5.6 (XMC-31).

- The real answers of the C200 and the CW100: UDP or TCP, the codec of the sound (PCMA / Opus), the HD value, the 2nd lens's command.
- [C200] `lock-region-attr`, [CW100] `hl-camera-switch`: what they are for (XMC-26).
- The camera's sound (XMC-29): the controller turns it into AAC in the live picture and the recording; the real Mi 360°'s A-law 16 kHz
  sound arrives (2026-12-09), the CW100's Opus sound has not been tried on the real one yet.
- The captcha on a real account: the picture's type and size, and whether upper and lower case matter (the mock does not check).
- The Opus to the speaker is 8 kHz mono (go2rtc passes on the browser's 48 kHz Opus): it has to be
  tried on the C200 whether it sounds.
- Battery cameras with a hub (`subdid`) and the TUTK models: if the owner gets one.

## On real cameras (2026-12-09)

- **Mi 360° Camera (1080p)** (`chuangmi.camera.026c02`, firmware 4.3.2_0436, from the UI, on a Mac controller): live picture
  (H.265), its sound (A-law 16 kHz), rotating step by step, reading the settings. Its local miIO answer, only
  read and with made-up ids: `fixtures/mi360-real-properties.json` (every property asked comes with code 0; the
  test builds the state from this).
- **CW100 Dual** (`chuangmi.camera.075ae1`): added in the morning, the commands of the picture, the light and the settings carried out;
  at noon the camera became unreachable (the video stopped), and then it got stuck with the error "not in the account's device list",
  although the list of the de region showed the camera's address (XMC-H1). The cause: at a timeout the driver threw away what it knew
  of the camera (id, token, address), it allows searching again once in 5 minutes, and several regions of the Xiaomi cloud
  did not answer meanwhile (SSL timeout, DNS). Fixed: what the account said is kept; searching again takes over only a new address
  (first by its id), the error stays "timeout".
- **CW100 Dual, 2026-12-10** (from the UI, on a Mac controller, with the owner's permission, everything restored at the end):
  live picture and sound of both lenses (Opus 16 kHz), light on/off, night vision, the seven picture setting switches, status
  light, alarm interval, sensitivity, the start of watching, SD recording mode (accepted without a card too), volume,
  mute, automatic and manual sound and light alarm (the siren about 3 s, at 2% volume), manual recording on both
  lenses, snapshot on both lenses, event list and event picture from the cloud. Not tried: Talk (the browser's
  microphone), restart, formatting and ejecting (there is no card). XMC-H1: confirmed, the camera dropped out twice meanwhile (the cloud was unreachable too): "timeout", then the picture started again by itself.
  XMC-31 (only read): `5.6` = `"[1,1,1,1,1,1,1]"` (seven 0/1, the order of the days is unknown; it is not in the spec or the app either),
  `3.6` = 0 (no card; 3.1 = 1 "missing"). Observations: the 2nd lens's event picture is the same as the 1st's (the
  cloud gives one picture per event); the 1st lens's manual clip is mirrored to the other controller, the 2nd's is not, because the
  2nd lens's recording on the controller is turned off (the mirroring watches only a recording camera). It turned out meanwhile: the
  mirroring did not look at a multi-lens camera's further lenses (`<id>~2`) at all; fixed (`server/camera_mirror.py`).
- **How often motion is signalled (CW100, 2026-12-10):** the camera writes into the cloud's event list by its own alarm interval
  (`alarm-interval`, 5.2, 1–30 minutes). At 10 minutes an event came about every 10 minutes; set to 1 minute
  (with the owner's permission, afterwards back to 10) with continuous motion after 61, 63, 70, 72 s, the two lenses counted
  separately. The Xiaomi Home app offers longer values than this, the camera keeps to 1 minute too. So the controller's
  event clip lasts by default until 60 s after the last motion on Xiaomi cameras (`RECORD_AFTER`), and the settings of the
  recording (mode, what starts it, post-roll, mirroring) are the camera's, not per lens.

## Trying it on a real camera

From the command line (it asks for the password and, if needed, the code; it prints no secret): `python -m drivers.xiaomi state <ip>
<email>`. Then in the UI: "Add device" → the camera found → the Xiaomi account (and the code) → picture, rotating,
talking, night vision, on the CW100 the 2nd lens and the light.

### An unplugged camera, both lenses recording (2026-12-10)

- To `/miotspec/prop/get` the Xiaomi cloud gives the camera's last values with code 0 even if the camera has no
  power (tried on the real Mi 360 and CW100, only read: `updateTime` is old). So if it does not answer locally,
  the driver looks in the account's device list (`/v2/home/device_list_page`, `isOnline`) whether it is online (at most once
  a minute per region); an offline camera is offline, not "on".
- When one lens sees motion (the cloud's event list signals per lens) the event clip of every lens starts (the owner's
  request): the 2nd lens's picture is recorded too when the 1st sees motion, and the other way round.
