# TP-Link Tapo / Kasa – comparison notes

[Magyar változat](NOTES.hu.md)

2026-12-03. Sources (as protocol knowledge, without copying code): Home Assistant's `tplink` integration (entities,
setup flow, services; the protocol is given by the `python-kasa` package, which is not among the local clones),
openHAB's `tapocontrol` binding (KLAP, AES passthrough, XOR, the discovery packet) and `tplinksmarthome` binding (the
old Kasa XOR protocol). There is no public description from the maker.

## Two JSON families, three transports

| | "smart" (Tapo, newer Kasa) | "iot" (old Kasa: HS, KP, KL) |
|---|---|---|
| Request | `{"method", "params"}`, several at once: `multipleRequest` | `{"system": {"get_sysinfo": {}}}` by module |
| What it can do | the list of `component_nego` (e.g. `energy_monitoring`, `auto_off`, `led`) | the fields of `get_sysinfo` (`feature: "TIM:ENE"`, `children`, `light_state`) |
| A power strip's outlet | `control_child` + `get_child_device_list` | `"context": {"child_ids": [...]}` |
| Transport | KLAP (v2), on older firmware AES passthrough | XOR on TCP port 9999; on newer firmware KLAP (v1) |

- **KLAP v2:** hash = sha256(sha1(email) + sha1(password)); handshake1: 16 random bytes → the device's 16 bytes +
  sha256(own + the device's + hash); handshake2: sha256(the device's + own + hash). Then AES-128-CBC: key, IV (12 bytes +
  a signed 32-bit sequence number) and signature from the seeds; the sequence number is +1 per request (`/app/request?seq=N`).
- **KLAP v1** (old Kasa with KLAP): hash = md5(md5(email) + md5(password)); the two proofs are sha256(own + hash) and
  sha256(the device's + hash). openHAB knows only v2; v1 is from python-kasa's known description.
- **AES passthrough:** our RSA key in the `handshake`, the answer is the 32-byte AES key and IV with PKCS#1 v1.5;
  `login_device` (base64(sha1-hex(email)), base64(password)) → token; every request wrapped into `securePassthrough`.
- **XOR:** every byte with the previous encrypted byte (the first with 171); over TCP a 4-byte length before it.
- **Factory accounts:** a device not yet bound to an account lets one in with an empty, a `kasa@tp-link.net`/`kasaSetup` or a `test@tp-link.net`/`test`
  account (python-kasa and the maker's apps try it this way too).

**Discovery:** broadcast on UDP 20002, a 16-byte header (version 2, length, flags 0x11, sequence number, CRC32 – the CRC is
computed with 0x5A6B7C8D in its place) and `{"params": {"rsa_key": <PEM>}}`; the answer is a header + JSON (`device_model`, `mac`,
`device_type`, `mgt_encrypt_schm`). Old Kasa answers a `get_sysinfo` with XOR sent to UDP 9999. The shared
discovery asks for this by the manifest's `"query": "driver"` rule (the driver's `scan_query(port)` gives the binary
question).

## Decisions

- **One driver for both families.** HA too handles them with one integration; for the user it is a "TP-Link" device. The
  connection itself decides how the device speaks (KLAP → AES → XOR), and the driver makes a shared
  view of the two JSONs (`protocol.normalise_smart` / `normalise_iot`), and from that the channels (`protocol.channels`).
- **The capabilities come from the component list**, not from the model table (as with Shelly): an unknown Tapo too shows
  what it can do. `models.json` gives the product name; its last row (`*`) catches every other Tapo/Kasa.
- **The account is the record's key** (JSON: username, password), only on the controller; never in the diagnostics. The driver
  remembers the account that works: the next device goes in without a question (TAPO-S1); if a device's account changes,
  and the new one is given at another, the first takes it over too (TAPO-S2). "Replace the account" in the device's settings (HA's
  reauth).
- **The strip's effects are effects of our own** (sequence and random, as HA's `sequence_effect` / `random_effect`
  services): the full description of the maker's built-in effects is only in python-kasa, which we don't have; ours
  go as the strip's "custom" effect, the speed is the time of the changes.
- **The old bulb's transition** lives in the driver (as with Hue), sent with every change (`transition_period`).
- **Polling**, not push (HA is `local_polling` too); the simulated device signals its button press (`report`).

## Known quirks (from the issues of other projects)

- The KLAP session expires, or the maker's app / a hub takes it: 403 → the connection signs in again once.
- After a power cut some devices accept the handshake only after a UDP discovery (openHAB sends one for this
  reason); with us the discovery asks every 30 s anyway.
- `nickname` and `ssid` come in base64.
- The power in the P110's `get_energy_usage` is in mW, the energy in Wh; voltage and current are given only by the newer ones
  (`energy_monitoring` v2: `get_emeter_data`).
- After many wrong sign-ins the device locks out for a time (-1012): the driver does not try many times.

## Fixtures

The answers in `fixtures/` were made from the mock, by the field names recorded by other projects; **there is none from a real device
yet** (needed for bronze).

## Hub and sensors, outdoor plug (0.80.0)

- **Comparison with HA (as protocol knowledge):** HA's `tplink` integration (python-kasa "smart" modules) adds the H100/H200
  hub and every sensor of it as separate devices: the hub's siren (`alarm`, sound, volume, duration), the
  sensors' `is_open` (T110), `motion_detected` (T100), `water_alert` (T300), `temperature` / `humidity` and the
  comfort warnings, the display's unit (T310/T315), and on each of them `battery_low`, `rssi`,
  `signal_level`, `report_interval`. HA does not give out the events of the S200B button; we do, from the button's event log
  (`get_trigger_logs`).
- **With us the hub is one device:** the siren is channel 1, every sensor a channel of its own. The channel number comes from the
  sensor's id (100–4095), so a sensor paired later does not shift the others, and the
  automations stay in their place.
- **Calls:** `get_child_device_list` (the sensors and their state), `get_child_device_component_list`,
  `control_child` → `get_trigger_logs` {`page_size`: 5, `start_id`: 0} for the button, `set_device_info` {`temp_unit`}
  for the thermometer; on the hub `get_alarm_configure`, `get_support_alarm_type_list`, `set_alarm_configure`
  {`type`, `volume`, `duration`}, `play_alarm`, `stop_alarm`; `in_alarm` / `in_alarm_source` in `get_device_info`.
- **The button's events:** `singleClick` → `single_push`, `doubleClick` → `double_push`, `rotation` by the sign of
  `rotate_deg` → `rotate_right` / `rotate_left`. The first reading only remembers where the log stands (a press from before the controller
  started does not start an automation), after that every new entry raises the counter.
- **°F display:** the T310/T315 sends the temperature in its unit; we always show it in °C.
- **Outdoor plug:** the P410M is one outlet, with a meter (the existing plug code); the P400M's two outlets by way of
  `control_child`, like the power strips'.
- **It has not run on a real device yet** (the form of the answers is by python-kasa's recorded answers).


## KE100 radiator thermostat head (0.82.0)

- **Comparison with HA (as protocol knowledge):** HA's `tplink` integration gives the KE100 (the hub's `subg.trv` child) as a climate
  entity: heating / off, target and measured temperature, the activity (heating / idle); beside it the temperature correction
  (number), the child lock (switch) and the battery (sensor). The same with us, and the calibration is seen too in the valve's
  state.
- **"Off" = frost protection:** the head has no real switching off; with `frost_protection_on` true it keeps only
  5 °C. The climate's "Off" mode switches this; giving a new target changes to heating (as in the Tapo app).
- **Calls:** `control_child` → `set_device_info` {`target_temp`, `frost_protection_on`, `temp_offset`
  (−10…+10, whole), `child_protection`}; the state from `get_child_device_list` (`current_temp`, `target_temp`,
  `min_control_temp`, `max_control_temp`, `trv_states`, `battery_percentage`).
- **Compared with python-kasa's recorded KE100 answers** (EU and UK, firmware 2.4.0–2.15.0): the fields and the
  values of `trv_states` (`heating`, `progress_calibration`; `shutdown` is shown with us as "frost protection only") agree,
  the correction is a whole −10…+10. The head has further components too (`window_open_detect`, `early_start`,
  `night_mode`, `shutdown_mode`), HA does not give these out; we don't have them either (good as ideas of our own).
- **It has not run on a real device yet.**

## The H200 hub: the "cam" protocol (0.82.0)

- **There was a bug:** until now the H200 was caught by the H100's model row (`H100*|H200*`), but by python-kasa's recorded answers
  (H200 EU/US, firmware 1.3.2–1.3.6) the H200 speaks the cameras' protocol: `SMART.AES.HTTPS` in the discovery,
  HTTPS on port 443. It would not have worked with a real H200.
- **Signing in:** 1. `login` {`cnonce`, `encrypt_type`: "3", `username`: "admin"} → -40413, in it the device's
  `nonce` and `device_confirm` = SHA256(cnonce + password hash + nonce) + nonce + cnonce (the password's hash is SHA256,
  on older firmware MD5, in upper case hex); 2. `login` with the `digest_passwd` = SHA256(hash + cnonce + nonce) +
  cnonce + nonce → `stok`, `start_seq`. The key and the IV: SHA256("lsk"/"ivb" + cnonce + nonce + SHA256(cnonce + hash
  + nonce))[:16]. The requests go to the `/stok=<stok>/ds` address as `securePassthrough`, with `Seq` and `Tapo_tag` headers
  (SHA256(SHA256(hash + cnonce) + body + seq)). If the device does not ask for encryption "3": an MD5, unencrypted
  session. -40404: the device lets nobody in for a while (too many tries).
- **The user is "admin", the password is the TP-Link account's password;** for an unbound device the factory `admin` / the second default password
  recorded by python-kasa.
- **We don't check the certificate:** every Tapo device has a certificate of its own, signed by itself (the maker's app
  and the other projects connect this way too, on the local network). Some old firmware needs the old cipher suites too.
- **"cam" JSON:** `multipleRequest` {`requests`: [{`method`: "getDeviceInfo", `params`: {`device_info`: {`name`:
  ["basic_info"]}}}, …]}; the siren `getSirenConfig` / `setSirenConfig` {`siren`: {`siren_type`, `volume` ("1"–"10",
  as text), `duration`}}, `setSirenStatus` {`siren`: {`status`: "on"/"off"}}; the LED `getLedStatus` /
  `setLedStatus`; the sensors `getChildDeviceList` / `getChildDeviceComponentList` {`childControl`: {`start_index`}},
  and `controlChild` {`childControl`: {`device_id`, `request_data`: <smart request>}} → `response_data`. The sensors'
  answer is the same smart form as on the H100, so their code is shared (`cam_hub_reads` turns the hub's answers into the H100's
  form).
- **Not there:** restart (neither python-kasa nor HA knows a call for it), the hub's cloud state; cameras and doorbells paired with
  the H200 (part of CAM-H3).
- **It has not run on a real device yet.**

## Robot vacuums (0.82.0)

- **Comparison with HA (as protocol knowledge):** HA's `tplink` integration gives out python-kasa's vacuum modules:
  vacuum (start, pause, return home, locate, fan speed, state), battery, fault, the present cleaning's area /
  time / progress, the cleaning log (last and total), cleaning passes (number), carpet turbo (switch), mop and
  water level, dust collection (empty button, automatic emptying and its mode), volume, wearing parts (time left +
  reset button), child lock. The same with us; the map, the rooms and the zones stay in the Tapo app (they are not in HA either).
- **Transport:** HTTPS on port 4433. Newer firmware: KLAP (the same as on the plugs over HTTP, only within TLS);
  older (e.g. RV20 Max Plus 1.0.7, `AES` + `is_support_https` in the discovery): `login` {`username`: email,
  `password`: the password's md5 in upper case hex} → `token`, then plain smart JSON to the `/app?token=` address. The newest
  RV20 firmware (1.3.0) reports `TPAP`: python-kasa does not know this either, it can't be controlled locally (the model's help
  says so).
- **Calls:** reading `getVacStatus` (`status`: 0 idle, 1 cleaning, 2 mapping, 4 going home, 5 charging, 6 charged,
  7 paused, 8 taken off, 100 fault; `err_status` list), `getCleanInfo`, `getCleanAttr` {`type`: "global"} (`suction`,
  `cistern`, `clean_number`), `getCarpetClean`, `getAreaUnit` (0 m², 1 ft², 2 ping), `getBatteryInfo`,
  `getConsumablesInfo` (minutes), `getMopState`, `getVolume`, `getCleanRecords`, `getDustCollectionInfo`,
  `getChildLockInfo`; writing `setSwitchClean` {`clean_mode`: 0, `clean_on`, `clean_order`, `force_clean`},
  `setRobotPause`, `setSwitchCharge`, `playSelectAudio` {`audio_type`: "seek_me"}, `setCleanAttr`, `setCarpetClean`,
  `setVolume`, `setChildLockInfo`, `setSwitchDustCollection`, `setDustCollectionInfo`, `resetConsumablesTime`
  {`reset_list`: [`roll_brush`, …]}.
- **Pause on the way home:** the machine's way home is stopped by `setSwitchCharge` false (as in python-kasa); from a pause
  Start goes on (`setRobotPause` false), it does not begin a new one.
- **Life of the wearing parts** by python-kasa: roller brush 400 h, side brush 200 h, filter 200 h, sensors
  30 h, charging contacts 30 h.
- **It has not run on a real device yet;** the form of the answers is by python-kasa's recorded answers (RV30 Max US 1.2.0,
  RV20 Max Plus EU 1.0.7 / 1.3.0).

## Cameras (0.82.0)

- **Comparison with HA (as protocol knowledge):** HA's `tplink` gives out python-kasa's `smartcam` modules: camera
  (live picture with ffmpeg, with the camera account), privacy mode (lens mask), the detection switches (motion, person, pet,
  vehicle, bark, meow, glass, baby cry, tamper, line crossing), the time of the last alarm, pan/tilt step buttons and a
  preset selector, siren, LED, battery. The same with us, and saving / deleting a position and event pictures.
- **Transport:** the cam family shared with the H200 (HTTPS 443, two-step login, securePassthrough). The motor's step is sent alone
  as `{"method": "do", "motor": {"move": …}}`, everything else in a multipleRequest.
- **Picture:** the camera gives no picture address: PyAV (FFmpeg libraries in a wheel) cuts the first picture out of the RTSP video and
  makes it a JPEG (`drivers/_core/frames.py`, ~0.3 s locally). The camera account (Tapo app → Camera account) is in the controller's own
  file (`tapo-camera-settings.json`), not in the key (that is at most 200 characters): when moving to another controller
  it has to be given again.
- **Event:** the time from `getLastAlarmInfo` at every reading; it goes on growing during a motion, so a picture is made at most
  every 30 s. As the type only "motion" has been seen so far.
- **Missing:** the ring event of the doorbells (nobody reads it locally yet), the camera's position (it does not tell it),
  it has not run on a real camera yet.

## Capability survey (2026-12-09)

Measure: Home Assistant's `tplink` integration (python-kasa modules; entity keys: sensor, binary_sensor, switch,
number, select, button, light, fan, climate, camera, siren, vacuum). There is no real device at hand, only the protocol and
the mock. The ids of the rows are in part 11 of `docs/devices-and-features.md`.

| Area (HA key) | Our models | Ours | Row |
|---|---|---|---|
| `state`, `led`, `child_lock`, `auto_update_enabled` | every plug, switch, bulb | Yes | TAPO-01, 16–18 |
| `current_consumption`, `consumption_today/this_month/total`, `voltage`, `current` | P110/P110M/P304M/P400M/P410M, HS110/KP115/HS300 | Yes | TAPO-09–11 |
| `on_since`, `auto_off_enabled/minutes/at` | plug, switch, dimmer | Yes | TAPO-12, 13 |
| `power_protection_threshold`, `overloaded`, `overheated` | P110M, P304M | Yes | TAPO-14, 15 |
| `rssi`, `signal_level`, `ssid`, `cloud_connection`, `device_time`, `reboot` | all | Yes | TAPO-19–22 |
| light: brightness, `hs`, colour temperature, `effect`, `light_preset`, `smooth_transition_on/off` | L510/L530/L920, S500D, HS220, KL130 | Yes | TAPO-03–08 |
| hub: `alarm`, `alarm_sound/volume/duration`, `alarm_source` (siren) | H100, H200 | Yes | TAPO-30 |
| `is_open`, `motion_detected`, `water_alert`, `temperature`, `humidity`, `*_warning`, `battery_low`, `report_interval` | T110, T100, T300, T310/T315 | Yes | TAPO-31–36 |
| `water_alert_timestamp` (the time of the last leak) | T300 | Yes (2026-12-10, simulated) | TAPO-60 |
| S200B/S200D button events | S200B/S200D | Yes | TAPO-35 |
| climate (KE100): target and measured temperature, `frost_protection`, `temperature_offset`, `child_lock`, battery, HVAC action | KE100 | Yes | TAPO-37–40 |
| the hub's `pair` / `unpair` buttons (pairing and removing a new sensor) | H100, H200 | Yes (2026-12-10, simulated) | TAPO-58 |
| vacuum: start/pause/return/locate, `fan_speed`, `clean_count`, `carpet_boost`, mop, dust collection, wearing parts and their reset, cleaning data, `vacuum_error`, volume | RV30 Max, RV20 Max Plus | Yes | TAPO-42–48 |
| camera: live video, picture, `privacy`, `motion/person/tamper/baby_cry…_detection`, `last_alert`, pan/tilt buttons, positions | C210, C425 | Yes | TAPO-50–55 |
| `pan_step`, `tilt_step` (the size of the step as a number) | C210 | Yes (2026-12-10, simulated) | TAPO-59 |
| siren, LED, battery (camera) | C425 | Yes | TAPO-55 |
| fan (`Module.Fan`, speed 1–4), `fan_sleep_mode` | Kasa KS240 (fan + lamp wall switch) | **No** (no model) | TAPO-56 |
| `pir_enabled`, motion, ambient light (`ambient_light`) | Kasa ES20M, KS200M/KS220M | **No** (no model) | TAPO-57 |
| HA's further models (Tapo L900/L630, S505D, KP303/KP400/EP40, KS205/KS225, further cameras and the D230 doorbell) | – | **Partly** (the "other" model row understands the shared modules; there is no simulated model of their own) | TAPO-61 |

Our own idea beyond HA: the UI should lead through pairing with the hub step by step (in HA it is only a button).

### TAPO-58…60 (2026-12-10)

Source (only as knowledge): python-kasa's `smart/modules/childsetup.py`, `smartcam/modules/childsetup.py`,
`smartcam/modules/pantilt.py`, `smart/modules/waterleaksensor.py`, `smart/smartdevice.py` ("unpair" button); the rows of `number.py` and `button.py`
in HA's `tplink`.

- **TAPO-58, pairing:** H100 (smart): `get_support_child_device_category` → `begin_scanning_child_device` →
  `get_scan_child_device_list` (`{"scan_list": <the categories>}`) → `add_child_device_list` (the list found); removing:
  `remove_child_device_list` (`{"child_device_list": [{"device_id"}]}`). H200 (cam): the same with the
  `getSupportChildDeviceCategory`, `startScanChildDevice`, `getScanChildDeviceList`, `addScanChildDeviceList`,
  `removeChildDeviceList` calls, with `{"childControl": {...}}` parameters (the category names, "ipcamera" as
  "camera"). python-kasa waits 10 s between the search and the list. With us there is no waiting thread (there is no thread in the Dev Tool's
  browser Python): the button starts the search, and the hub's next readings ask what it
  found. A sensor found is added at once ("added"); if nothing is found in 10 s, the state is "none_found".
  Uncertain (it has not run on a real hub yet): a second sensor paired at the same time gets in together with the first only
  if it is on the hub's list by then; otherwise the button has to be pressed again.
- **TAPO-59, step:** the camera knows no step size: `pan_step` / `tilt_step` are the client's (30° and 10° by default), and go as the
  `x_coord` / `y_coord` values of `do.motor.move`. With us the controller keeps them, they reach the UI as the `steps` option of the `ptz`
  capability (relative step, 1.0 = 180°), and the arrows and the keys send this. Rotating by clicking on the picture
  is not a step: it rotates as much as the place of the click needs.
- **TAPO-60:** the T300's `trigger_timestamp` field (Unix seconds; there is none before the first leak); we show it in the controller's local
  time.
