# Tuya – comparison notes

[Magyar változat](NOTES.hu.md)

## Sources

1. **Maker:** the documentation of the Tuya IoT Platform describes the cloud API and the data point codes (DP code), not the local protocol.
2. **Home Assistant `tuya`** (`reference/home-assistant/homeassistant/components/tuya`). Only an idea, its code was not taken over.
   - **Cloud based.** It controls through Tuya's cloud, and works with the DPs' names (`switch_1`, `cur_power`, `add_ele`, `child_lock`), not their numbers.
   - It groups the products by category code (`cz` plug, `pc` power strip, `kg` switch, `dj` lamp…). Idea: when fetching the key from the cloud we get the category too, from which the model table can offer a template automatically.
   - DHCP discovery by MAC prefix (`105A17*`, `10D561*`, …). Idea: when the DHCP source comes, the same prefixes can recognise those Tuya devices too that send no UDP advertisement.
3. **tinytuya:** for now we talk to the devices through this (the encrypted framing of protocol versions 3.1–3.5). By the standard it has to be replaced with our own code (see below).

## Quirks

- **The DP numbers can differ by product.** The usual smart plug: 1 = switch, 9 = countdown (s), 18 = current (mA), 19 = power (W×10), 20 = voltage (V×10). So the mapping is in `models.json`, not in the code.
- **A plug without a meter:** it never sends DPs 18–20. The driver then leaves out the `power_meter` capability at run time.
- **Wrong key or version:** the device answers, but unreadably (tinytuya 904/914). The shared code is then `auth_failed`.
- **Not every device sends the advertisement**, and some systems (e.g. macOS's privacy setting) can block receiving it too.

## Open questions

- Further data points of the test plug: 21–26 (calibration, energy), 38 (`memory`: state after a power cut), 39/41 (child lock?), 40 (`relay`: LED signal). They can be added as capabilities (config/diagnostic), their meaning has to be checked.

- **Our own protocol code (0.21.0):** the 3.2/3.3 devices already speak on our own `LocalLink` (AES-ECB, CRC32, 55AA frames). Checked on a real test plug: it gives the same 18 data points as tinytuya, switching works. 3.1 still goes on tinytuya.
- **3.4 and 3.5 with our own code (0.60.0):** a session key negotiation per connection (`SESS_KEY_NEG_START/RESP/FINISH`: the XOR of the two 16-byte nonces encrypted with the local key), then `DP_QUERY_NEW` / `CONTROL_NEW`. The 3.4 55AA frame is with HMAC-SHA256 and AES-ECB, the 3.5 6699 frame with AES-GCM (12-byte IV, 16-byte tag, the header is the associated data). The mock server (`MockTuyaServer(version="3.4"|"3.5")`) speaks the same from the device's side. **It has not run on a real 3.4/3.5 device yet:** if our own link gets an unreadable answer (`bad_key`), and tinytuya is installed, the plug changes to tinytuya (no step back compared with now); to be checked in the pilot. Fetching the key from the cloud still uses tinytuya too (Tuya cloud API, HMAC signature).
- **Plug settings (0.80.0):** by the usual v2 smart plug schema 9 = countdown (s; with us in minutes,
  `{"dp", "per": 60}`), 17 = `add_ele` (Wh, HA too handles it as "total energy", in kWh), 38 = `relay_status`
  (state after a power cut), 40 = `light_mode` (indicator light), 41 = `child_lock`. 38 comes with three vocabularies
  (`power_off/power_on/last`, `0/1/2`, `off/on/memory` – the test plug sends `memory`): by the "families" list of `models.json`
  we write back in the family of the device's last value. What does not come is left out (on old
  plugs it can be 14/15 instead of 38/40: to be checked on a real device). The meaning of 39 (`overcharge_switch`) is
  uncertain, it is not shown; 42–44 (`cycle_time`, `random_time`, `switch_inching`) are base64 schedules, our own
  automations replace them.
- **Power strip (0.80.0):** its product key is not known in advance, so we recognise it by DP 2 being a switch too
  (`{"match": {"dps": ["2"]}}`). Outlets 1–4 (countdown 9–12), USB 7, the whole strip's meter and settings
  (17–20, 38, 40, 41) on a channel of their own (99). The DP number of the USB's countdown differs by schema, it is not shown.
- **The real plugs are on the channel model too (0.80.0):** until now the old `tuya.Plug` way carried only on/off and the metering;
  now every real Tuya device goes by the driver's `read_state` / `execute` (the same way as we have
  read until now), so the settings are seen on a real device too. Blocking a protected device is independent of this.
- We don't know for sure which of the two product keys measures consumption. The recognition at run time handles this, so their names are neutral.

## Robot vacuum (Tuya "sd"), 2026-11-30

- The AENO RC2S (product type `v0pgfrtfjohuyd4a`; earlier it stood by mistake as "type B smart plug") is a local
  Tuya device, with protocol 3.3 (`devtool/python/aeno_probe.py`).
- The "robot_vacuum_lidar" template of `models.json` follows the data points of Tuya's standard LiDAR vacuum (the DPCodes of HA's tuya
  integration: `power_go`, `pause`, `switch_charge`, `mode`, `status`, `electricity_left`, `suction`,
  `seek`, `fault`; the numbers from the common LiDAR schema): 1, 2, 3, 4, 5, 8, 9, 11, 28. On other vacuums the numbers differ
  (e.g. in the older gyroscope schema `power_go` = 2, `status` = 5, `electricity_left` = 6): this is an assumption, on the
  real device `python -m drivers.tuya watch` checks it.
- The rules of the model table: `{"dp", "map", "default"}` (the device's values to the catalog's names), `{"dp", "fault": true}`
  (fault bitmap → "fault code N"), and the capability's actions as DP writes (`"actions": {"start": {"4": "smart", "1": true}}`,
  in order).
- A real Tuya device that is more than a plug (its model is not the `smart_plug` template) goes on the channel model's
  way on the controller; when it is added, the record gets the product type from the advertisement.
- The real RC2S's data model (2026-11-30, Tuya IoT API Explorer, "Query Things Data Model"): 1 `switch_go`, 2 `pause`,
  3 `switch_charge`, 4 `mode` (smart, goto_charge, zone, pose, select_room – **there is no `part`**, so there is no spot
  cleaning), 5 `status` (+ select_room, seek_dust_bucket, collecting_dust, in_trouble), 6 `clean_time`, 7 `clean_area`,
  8 `battery_percentage`, 9 `suction`, 10 `cistern`, 11 `seek`, 12 `direction_control`, 13 `map_reset`, 17–24 wearing
  parts and their reset, 25 `do_not_disturb`, 26 `volume_set`, 27 `break_clean`, 28 `fault` (bitmap, 30 labels),
  29–31 totals, 36 `language`, 37–38 dust collection, 40 `mop_state`, 41 `work_mode`, 45 `auto_boost`, 48 `y_mop`.
- **"device22":** to the plain state query (DP_QUERY) it answers "json obj data unvalid" – this is not a wrong key. The
  LocalLink recognises this (`protocol.DataUnvalid`), and asks for the model's data points by name (CONTROL_NEW, the DPs
  with a null value; it sends back only those). The test before adding reads the data points on a vacuum, not a
  plug's switch. After too many tries one after another the vacuum accepts no local connection for a while (6668).

## Bulbs, sensors, cover, thermostat, fan, humidifier (0.80.0)

- **Which kind:** fetching the key from the cloud (and tinytuya's `devices.json`) gives a Tuya category for every device
  (`dj` bulb, `dc` LED strip, `wsdcg` thermometer, `mcs` opening, `pir` motion, `ywbj` smoke, `sj` water, `cl` curtain,
  `wk` thermostat, `fs` fan, `jsq` humidifier). We keep this in the record's `extra.category` (for those added
  earlier we fill it in from `known_keys` at start and at every key import), and `models.json`'s
  `{"match": {"category": [...]}}` decides. A v2 light can be recognised without a category too (DP 20 is a switch).
- **The DP numbers are Tuya's usual schemas** (the cloud fixtures of HA's `tuya` give the codes and the scales, not the local
  numbers): v2 light 20–26, v1 light 1–5; thermometer 1 (×10), 2, 3 (battery state), 4 (battery %); opening 1, 2;
  motion 1 (`pir`/`none`), 4; smoke 1 (`alarm`/`normal`), 14, 15; water 1 (`1` water / `2` dry), 4; curtain 1
  (`open`/`stop`/`close`), 2 (where to), 3 (where it is), 5 (motor direction), 7 (movement); thermostat 1, 2 and 3 (×10),
  4 (`manual`/`program`), 6 (child lock); fan 1, 2 (mode), 3 (speed `1`–`6`), 8 (direction); humidifier 1, 13
  (wanted), 14 (measured). **An assumption**, as with the vacuum: on a real device `python -m drivers.tuya watch`
  checks it; what does not come is left out.
- **The light** got a converter of its own (`protocol.light_state` / `light_writes`): in colour mode the brightness is the
  colour's HSV value (v2: `hhhhssssvvvv` 0–360/0–1000, v1: `rrggbb0hhhssvv` 0–255), in white mode DP 22 (3); the
  white shade is 0–1000 (0–255) ↔ 2700–6500 K. At a colour change the mode (21) is written first, and the light keeps its present
  brightness.
- **Battery Wi-Fi sensors** sleep most of the time, and report only to the cloud: locally they can be read only
  while awake. They can be followed reliably in cloud mode (TUYA-15).
- **New rules in `models.json`:** `{"dp", "scale": 10}` (writable, scaled), `{"dp", "write": dp}` (read from one
  place, written to another), `{"dp", "position_state": true}` (the cover's state from the position), `{"light": {...}}`.

## Cloud mode and the app's scenes (0.80.0)

- **We keep the account only when asked:** a checkbox on the form of fetching the keys ("Keep it for cloud
  access"). Without it the Secret is used once, as until now. When kept, it is in the controller's `tuya_cloud` table; the
  list for adding shows only the start of the Access ID and the data centre, it can be deleted with a "Forget" button.
- **Reading and writing:** `GET /v2.0/cloud/thing/{id}/shadow/properties` (every DP's number, code, value), writing by code:
  `POST …/shadow/properties/issue` `{"properties": "{\"code\": value}"}`. The driver stays at DP level, only the
  connection is different (`CloudLink`). HA works on the cloud too; with us the local one is first, the cloud only a fallback.
- **When the cloud:** if the local connection does not answer, or the device has no address on the network (a sleeping sensor added
  through the cloud). Not with a wrong key (`bad_key`), so that the fault is not hidden. The diagnostics'
  `through_cloud` shows which way the last reading went.
- **Scenes:** `GET /v1.0/devices/{id}` → `owner_id` (the home), `GET /v1.0/homes/{home}/scenes`, running:
  `POST /v1.0/homes/{home}/scenes/{scene}/trigger`. One scene is one button (`instance` from the scene's id,
  10–1009), without confirmation. We use tinytuya's `Cloud.cloudrequest`, as for fetching the keys (the same
  dependency); every call is at most 30 s.
- **It has not run with a real account yet:** we handle the form of the answers by the description of the Tuya OpenAPI; to be
  checked in the pilot (mainly the v1.0 endpoint of the scenes, which Tuya has lately been replacing with the v2.0 "scene rule").


## Sleeping battery sensors locally (0.83.0)

Measured on the owner's real water sensor (ZL-W-SJ-GW, Tuya `sj`, product key `keymdhvardravg4v`, 2026-12-05, watched from the
PC, with `wake_probe`: UDP 6666/6667 + TCP 6668 every 0.25 s):

- When paired, once on the Wi-Fi it advertises at once on 6667 (protocol 3.4, encrypted), first with a temporary
  id (`active: 0`), after 5 s with the final `bf…` (`active: 2`), every 5 s while it is awake.
- The local port (TCP 6668) opened 0.3 s after the advertisement, was open until 2.2 s, then again until 11.4 s. This is
  plenty for a reading.
- While asleep it is not on the network (neither ping nor ARP).
- Its DPs: `{"1": "normal", "4": 100}`: DP1 is text (`alarm`/`normal`), not `1`/`2` as the old template expected.
  HA accepts both (`on_value={"1", "alarm"}`). DP3 (`battery_state`) and tamper (`temper_alarm`) are not
  on this type.

The solution (after the pattern of Shelly's sleeping devices, SHELLY-15): the controller tells the driver of every Tuya advertisement
(`woke`); a model with a sleeping template (`SLEEPING_TEMPLATES`) is then read at once, once per time awake.
It is "awake" until 15 s after waking; outside that we don't ask it (the 3 s timeout would slow the
others down in every 5 s round), but show its last report as online, with `reported_at`, for at most 25 hours. If the cloud account
is kept, while it sleeps the driver reads the cloud's last report (leaving out the local try).

Other projects: HA's built-in Tuya integration is on the cloud, it gets the sensor's state from there (it does not use the local
waking). We did not look at how the local Tuya integrations (`localtuya`, `tuya-local`) handle it (there is no local clone of them).

The 3.4 answer (0.83.2): in the 55AA frame the 4-byte return code of the device's answer stands unencrypted after the
header, before the encrypted part (the HMAC covers it); in the 3.5 (6699) frame within the encrypted part. Our own
link and the mock too put it into the encrypted part, so it could not read the real device ("not a whole number of AES
blocks"), while the tinytuya fallback could (0.4 s). Now a test has tinytuya read the mock (3.4, 3.5).
The Mac controller with 0.83.1 read it locally on waking (`through_cloud: false`).

The battery level (DP4) can't be asked for (2026-12-06, on the same device): on waking it mostly gives only DP1,
to a status request too (`{"1": "alarm"}`); it does not answer the `UPDATEDPS` (0x12, `[4]`) request. It sends DP4 only sometimes
(after pairing yes: `{"1": "normal", "4": 100}`), so the driver keeps the last known value (on the disk
too). Pressing the button means DP1 = `alarm` (a test alarm).

Open: how often it wakes by itself (a daily report?): the 25 hours of trust assume this, to be watched on a real device.
Writing to a sleeping device (muting the smoke detector): a write waiting for the waking, at the smoke detector (TUYA-H5).

## Smoke detector (`ywbj`) and writing to a sleeping device (0.84.0)

HA (`tuya` integration, as protocol knowledge): `smoke_sensor_status` (`alarm`) or `smoke_sensor_state`
(`1`/`alarm`) as smoke, `temper_alarm` as tamper, `smoke_sensor_value` as a diagnostic reading, the battery level and
state, and `muffling` as a setting (switch). Zigbee2MQTT's Tuya smoke detectors use the same DPs
(1 smoke, 14 battery state, 15 battery, 16 mute; on some 8 self-test, 11 fault in bits: 1 serious, 2 sensor, 4 measuring head,
8 power supply). Our template: 1 smoke, 2 smoke density, 4 tamper, 8 self-test (button), 9 the self-test's result
(`checking`/`check_success`/`check_failure`/`others`), 11 fault, 14 battery state, 15 battery, 16 muted (read) and the
"Mute the alarm" button (16 = true, as on the Shelly Plus Smoke). What the device does not send is not shown.
Not checked on a real device; the tamper DP can differ by type.

Writing to a sleeping device: while it sleeps (it has not advertised itself in the last 15 s) the command's DP writes wait in the
driver (on the controller's disk too, `tuya-sleeping-sensors.json` "queued"), the UI shows the wanted value, and under the
capability: "Asleep: sent when it wakes" (`DeviceModel.queued` → the heartbeat's `queued` field). At the next
waking they go out after the reading, in order; what does not go out (it fell asleep again) stays for the next waking. The maker's
cloud does the same (it keeps the command until the device wakes). Deleting the device deletes the waiting writes too.

The owner's smoke detector (DY-YG400A, Wi-Fi, 2026-12-06, on the Mac controller, with a kept cloud account): protocol 3.3,
the cloud's "shadow" list is only `1` (`normal`), `4` (false), `15` (100): the mute (16), the self-test (8, 9) and the fault (11)
are not on it. On waking (button press, pairing) it **does not advertise itself** on 6666/6667: the PC's watcher saw
nothing at the button press, while it did see the other Tuya devices' advertisements; the cloud did get its report. So locally the
controller does not know when it is awake: it can be read only through the cloud. By blakadder this series switches off after
a few seconds, it sends the battery level rarely (always when the battery is changed).

From this (0.84.1): on a sleeping sensor only the buttons of those DPs are shown which the device has ever reported (the cloud's
list gives every DP of the type), a write waiting for a DP that does not exist is deleted; the waiting value is only in the
display, it does not get among the "what it reported" DPs.

## The log of a cloud-read sensor (0.85.2)

The Smart Life app's "Record" is the cloud's device log: `GET /v1.0/devices/{id}/logs?type=7` (7: DP reports;
`start_time`/`end_time` in ms, `size` ≤ 100, `start_row_key` for the next page). Each entry is one DP (`code`, `value`
as text, `event_time` ms); the DPs told within a few seconds are one report. The cloud keeps it 7 days, and only for the
DPs of the product's official list. The shadow (`/v2.0/cloud/thing/{id}/shadow/properties`) has only each DP's last
value and time: reports between two reads are lost there, hence the log is read when the shadow's newest time moved.

The log may name a DP otherwise than the shadow (seen on the real DY-YG400A): the shadow has `smoke_sensor_state` and
`tamper_alarm`, the log `smoke_sensor_status` and `temper_alarm` (sic); `battery_percentage` in both. The log has
entries without a code too (event_id 1: online, 2: offline, 4: reset). An alarm and its end come within a second or
two (a self-test press: alarm, then normal 1-2 s later).

## Connecting the account with a QR code, without a developer account (a study, 2026-12-07)

Today's fetching of the keys goes with a Tuya IoT developer account (Access ID and Secret, tinytuya). For an average user
this is the hardest step. We looked at how others solve it.

- **HA's built-in `tuya` integration (since 2024.2).** The user types in the app's "User code" (Smart Life or
  Tuya Smart: Me → gear → Account and Security), HA shows a QR code (`tuyaSmart--qrLogin?token=…`), they read it with the
  app, and every device of the account goes in.
  - Library: Tuya's own `tuya_sharing` package (tuya-device-sharing-sdk, MIT).
  - Cloud only: push through Tuya's message queue, it does not use a `local_key`.
  - New devices are added live by the listener, by the documentation a reload is needed.
  - It does not bring over rooms, it does bring the app's scenes.
  - It signs in with HA's own id: `TUYA_CLIENT_ID = "HA_3y9q4ak7g4ephrvke"`, `TUYA_SCHEMA = "haauthorize"`.
- **Tuya Local (make-all, MIT).** The same QR sign-in ("cloud-assisted setup"), with HA's constants, only for
  adding.
  - It takes over per device: `id`, `local_key`, `category`, `product_id`, `product_name`, `node_id`/`uuid` (for a hub's
    children), `support_local`, `online`.
  - The cloud's `ip` is the WAN address, useless. It gets the local IP and the protocol version by a LAN search
    (`tinytuya.find_device`).
  - It does not save the token, because it "expires after a few hours"; it keeps it only in memory, so that several devices can be
    added one after another.
  - A warning: at pairing again (maker's app) the `local_key` changes.
- **The protocol (from the SDK's code).**
  - QR token: `POST https://apigw.iotbing.com/v1.0/m/life/home-assistant/qrcode/tokens?clientid=…&usercode=…&schema=…`.
  - Result: `GET …/qrcode/tokens/{token}?clientid=…&usercode=…`; the caller keeps asking until it is read. The answer
    gives: `access_token`, `refresh_token`, `expire_time`, `uid`, `t`, `terminal_id`, `endpoint`.
  - Homes: `GET /v1.0/m/life/users/homes`.
  - Devices per home: `GET /v1.0/m/life/ha/home/devices?homeId=…`. The `local_key` is there among the fields of
    `CustomerDevice`.
  - Every further request is encrypted with AES-GCM: `encdata`, key HMAC(rid, md5(rid + refresh_token))[:16], and an
    `X-sign` header.
  - Refresh: `GET /v1.0/m/token/{refresh_token}`, 1 minute before it expires.
- **What we have to decide.**
  - The `client_id` and the `schema` identify the application registered at Tuya. HA's is not ours: using it would be
    signing in in HA's name (Tuya made it together with HA). A `client_id` of our own is needed from Tuya (a partner
    request); the conditions of access are not public.
  - If we have it: our own code for the protocol above, using the cloud for adding and as a fallback; the control
    stays local.
  - It has not been tried whether the `local_key` really comes filled in this way with a real account. Tuya Local builds
    on this, which suggests that it does.

## Capability survey (2026-12-09)

Source: HA's `tuya` integration (dev: switch, sensor, binary_sensor, select, number, button, light, climate, fan,
humidifier, cover, vacuum, const, strings). HA keeps the DP codes of the climate, fan, humidifier and vacuum features
in an outside package (`home-assistant-libs/tuya-device-handlers`): we have not read that yet (TUYA-30). HA sees every DP
through the cloud; we do locally with the model's DP map. There is no real device at hand; the owner's plugs
worked on real ones (TUYA-01…10). HA makes an entity only if the device reports the DP: the "HA"
column below is the full possible range.

| Category (our model) | HA (DP code) | Ours | Gap |
|---|---|---|---|
| `cz`/`pc`/`kg` plug, power strip, wall switch ("smart plug" A and general, "power strip") | `switch`/`switch_1…6` (kg: …22), `switch_usb1…6`, `countdown_1…6`, `cur_power`, `cur_voltage`, `cur_current`, `add_ele`, `pro_add_ele`, `relay_status`, `light_mode`, `child_lock`, `switch_backlight`, `warn_power1/2`; two-channel meter: `cur_power2…`, `today_acc_energy`, `reactive_power`, `reverse_energy` | on/off (4 outlets + USB), countdown, P/U/I/kWh, state after a power cut, indicator light, child lock | backlight (TUYA-20), overload threshold (TUYA-21), wall switch with 5–22 channels and power strip with 6 outlets (TUYA-22), energy fed in and the two-channel meters (TUYA-23) |
| `dj`/`dd`/`dc`/`fwd`/`xdd`/`gyd` bulb, LED ("light / LED controller", "older") | `switch_led`, `work_mode`, `bright_value(_v2)`, `temp_value(_v2)`, `colour_data(_v2)`; `dj`: 2nd light (`switch_1`, `bright_value_1`); `xdd`: night light, do not disturb | on/off, mode, brightness, colour temperature, colour, effects, countdown | the ceiling lamp's night light and "do not disturb" (TUYA-24) |
| `tyndj` solar lamp | + `switch_save_energy`, battery | no model | TUYA-24 |
| `wsdcg` temperature and humidity meter | `va_temperature`/`temp_current`, `va_humidity`/`humidity_value`, `ext_temp` (probe), `bright_value` (light), `temper_alarm`, battery (5 kinds of DP) | temperature, humidity, battery level, "battery low" (DP 1–4) | probe temperature, illuminance, tamper, the variants reporting on other DPs (TUYA-25) |
| `mcs` opening sensor | `doorcontact_state` (or `switch`), `temper_alarm`, battery | opening, battery | tamper (TUYA-26) |
| `pir` motion sensor | `pir`, `temper_alarm`, battery | motion, battery | tamper (TUYA-26) |
| `ywbj` smoke detector | `smoke_sensor_status/state`, `muffling`, `smoke_sensor_value`, `temper_alarm`, battery | all (TUYA-18) + self-test, fault | – |
| `sj` water sensor | `watersensor_state`, `temper_alarm`, battery | water, battery, "battery low" | tamper (TUYA-26) |
| `cl`/`clkg` curtain, cover | `control`/`control_2`/`control_3`, `mach_operate`, `percent_control/state(_2/_3)`, `control_back`/`opposite`, `control_back_mode`, `mode` (morning/night), `time_total`; `clkg`: backlight | open/close/stop, position, motor direction | motor with 2–3 curtains, morning/night mode, the time of the last movement, the switch's backlight (TUYA-27) |
| `wk` thermostat | climate (in the package), `child_lock`, `frost`, `temp_correction`, `valve_state`, battery | on/off, target, temperature, manual/program, child lock | frost protection, temperature correction, the valve's state, battery, the program mode's other presets (TUYA-28) |
| `wkf` radiator valve | climate, `child_lock`, `window_check`, `window_state`, battery | no model | new model (TUYA-28) |
| `fs`/`fsd` fan | fan (on/off, speed, direction, **swing**, programs), `anion`, `humidifier`, `oxygen`, `fan_cool`, `fan_beep`, `child_lock`, `fan_vertical`/`fan_horizontal` (angle), `countdown(_set)`, `temp`, `temp_current`, light(s) | on/off, 6 levels, mode, direction | swing, timer, child lock, sound, ioniser and the other switches, louvre angle, temperature, the ceiling fan's lamp (TUYA-29) |
| `jsq` humidifier | `switch`/`switch_spray`, `humidity_set`, `humidity_current`, `spray_mode`, `level`, `sleep`, `sterilization`, `switch_sound`, `moodlighting`, `countdown(_set)`, `temp_set`, `temp_current`, `level_current`, light | on/off, target humidity, humidity | mode, level, sleep, sterilising, sound, mood light, timer, temperature, water level (TUYA-29) |
| `sd` robot vacuum ("AENO RC2S") | vacuum (start/stop/pause/home/locate, suction), `switch_disturb`, `voice_switch`, `volume_set`, `cistern`, `collection_mode`, `mode`, five part resets (the map too), cleaning statistics, life of the parts, `electricity_left` | all, + manual driving, mop, carpet, voice language | dust collection mode (station), resetting the map, muting the voice (TUYA-30) |
| `scenes` the app's scenes | – (HA's `scene` platform on the cloud) | Yes (TUYA-16) | – |

HA's further Tuya categories (e.g. air purifier, dehumidifier, heater, lock, camera, kettle, meters): we have no
model for them. Listing them from HA's `DeviceCategory`: TUYA-31 (the next step when the survey goes on).

### All of HA's Tuya categories (TUYA-31, 2026-12-09)

Source: the dev branch of HA's `tuya` (const.py `DeviceCategory` and the descriptor tables of the platform files; `lock.py` and
`water_heater.py` are not there, the `ms` lock was in none of the platform tables; the end of sensor.py from a summary).
We have a model for: `cz`, `pc`, `kg`, `dj`, `dd`, `dc`, `fwd`, `xdd`, `gyd`, `wsdcg`, `mcs`, `pir`, `ywbj`, `sj`,
`cl`, `clkg`, `wk`, `fs`, `fsd`, `jsq`, `sd` (the table above). The others, without a model (code – name – HA platforms):

- **Climate, air:** `kt` air conditioner (climate, switch, light); `qn` heater (climate, select `level`, `anion`, `lock`,
  `work_power`); `dbl` electric fireplace (climate); `rs` water heater (climate); `znrb` pool heat pump
  (climate, sensor, number); `mjj` towel dryer (climate, select); `wkf` radiator valve (TUYA-28); `ntq` HVAC
  (fan, sensor); `kj` air purifier (fan; `filter`, `pm25`, `temp`, `humidity`, `tvoc`, `eco2`, `air_quality`;
  `anion`, `filter_reset`, `lock`, `wet`, `uv`; `countdown`; backlight `light`); `cs` dehumidifier (humidifier:
  `dehumidify_set_value`, `humidity_indoor`; fan; `dehumidify_set_enum`, `countdown_set`; `anion`, `child_lock`,
  `filter_reset`; fault bits in `fault`: water tank full, defrosting…); `ks` tower fan; `fskg` fan
  wall switch; `xxj` essential oil diffuser; `cwjwq` odour remover.
- **Sensors, alarms:** `co2bj` CO2 (sensor `co2_value`, `ch2o_value`, `voc_value`, `pm25_value`, `pm10`;
  siren `alarm_switch`, `alarm_volume`, `alarm_time`); `cobj` CO; `hjjcy` air quality meter; `pm2.5`; `jqbj`
  formaldehyde; `voc`; `jwbj` methane; `rqbj` gas; `dgnbj` multi-function alarm; `sgbj` siren; `sos` emergency button;
  `zd` vibration sensor; `hps` presence sensor (binary, number); `ldcg` light sensor; `ylcg` pressure sensor;
  `ywcgq` tank level; `zwjcy` soil sensor; `szjcy` water quality meter; `qxj` thermometer with an outside probe; `wkcz`
  two-way temperature/humidity switch; `mc` door/window controller; `mk` access control.
- **Energy:** `zndb` smart consumption meter (`forward/reverse_energy_total`, `power_total`, per phase, fault bits);
  `dlq`, `znjdq` circuit breaker (energy, `leakage_current`, `temp_value`, `child_lock`, `relay_status`, fault bits);
  `aqcz` single-phase meter; `xnyjcn` micro storage inverter; `znnbq` microinverter; `qccdz` AC charger (EV).
- **Security, camera:** `sp` camera (and a feeder with a camera): RTSP, motion, crying and noise detection, tracking, recording,
  night vision, siren, floodlight, restart, doorbell event; `dghsxj` battery camera; `cdsxj` security camera;
  `mal` alarm panel, `wg2` gateway (alarm_control_panel `master_mode`, delays); `ms` lock (HA: in no
  platform table).
- **Around the house:** `ggq` irrigation (valve, `switch_1…8`); `sfkzq` water timer (valve, `countdown_1…8`, `weather_delay`,
  water consumption); `ckmkzq` garage door opener, `jdcljqr` curtain robot (cover); `hwsb` outdoor device; `sz` indoor
  garden; `tyd` outdoor floodlight; `tyndj` solar lamp (TUYA-24).
- **Kitchen, household:** `bh` kettle (`temp_set`, `temp_current`, `warm`, `warm_time`, `work_type`); `kfj`
  coffee maker (`cup_number`, `concentration_set`, `water_set`, `temp_set`); `mzj` sous vide; `swtz` food thermometer;
  `cn` milk dispenser; `dr` electric blanket; `sjz` height-adjustable desk.
- **Pets:** `cwwsq` feeder, `cwysj` water fountain, `msp` cat toilet.
- **Other light, control:** `tgq`, `tgkg`, `tdq` dimmer (for TUYA-22), `dsd` filament bulb, `hcdd` running light,
  `mbd`, `qjdcz`, `hxd` wake-up light, `bzyd` white noise machine, `ykq` remote control (light), `wnykq` IR remote control,
  `cjkg` scene switch, `wxkg` wireless button (event), `szjqr` / `znjxs` Fingerbot.

The decision (which is needed and in what order) is the owner's; a proposal: first `kt`, `qn`, `cs`, `kj` (the product's aim is the
air conditioner and the household appliances), then `zndb` / `dlq` (energy), `ms` (lock), `sp` (camera), `ggq` / `sfkzq` (irrigation).

### The DPs of `tuya-device-handlers` (TUYA-30, 2026-12-09)

The package is a "quirk" library: before the entities HA adjusts the device's DPs with it. The defaults of `definition/`:

- **Climate:** on/off `switch` / `power_switch`; mode `mode` (`auto`→heat_cool, `cold`/`freeze`→cool, `heat`/`hot`→heat,
  `manual`→heat_cool, `off`, `wet`→dry, `wind`→fan_only, the others are presets); target `temp_set` / `temp_set_f`; measured
  `temp_current` / `upper_temp` (and `_f`); humidity `humidity_current`, target `humidity_set`; fan
  `fan_speed_enum` / `level` / `windspeed`; swing `swing` / `shake`, `switch_horizontal`, `switch_vertical`;
  activity `work_state(_e)` (heating, keep_warm, cooling, defrost, idle…).
- **Fan:** on/off `switch_fan` / `fan_switch` / `switch`; speed `fan_speed_percent` / `fan_speed` /
  `speed` / `fan_speed_enum`; preset `fan_mode` / `mode`; direction `fan_direction`; swing `switch_horizontal`,
  `switch_vertical`.
- **Humidifier / dehumidifier:** mode `mode`; the rest is given by HA (above: `cs`, `jsq`).
- **Cover:** tilt angle `angle_horizontal`, `angle_vertical`; position from HA's codes (`percent_control`,
  `percent_state`, `position`, `situation_set`); garage door `doorcontact_state(_2/_3)`.
- **Vacuum:** suction `suction`; the DPs of the action and the state are in `device_wrapper/vacuum.py` (we have not read it).
- Not read: the definitions of the light, the lock, the alarm, the camera, the siren, the valve, and the per-model
  `devices/` quirks. If a model of such a category is made, they have to be read then.

## The device's own DP map (2026-12-10, A1)

**The trouble:** the same kind of device numbers its DPs differently by maker. By the real descriptions of `make-all/tuya-local`
(read as knowledge), on air conditioners, heaters, dehumidifiers and air purifiers only on/off (1), the
target temperature (2) and the measured temperature (3), or the PM2.5 (2), agree. The number and the words of the mode, the fan, the swing and
the timer differ too. A template with fixed numbers would write the wrong DP.

**The solution (as HA, which works from the cloud's specification):** together with the key the Tuya cloud gives every product's
DP map too (tinytuya `getdevices(include_map=True)`, `mapping` in the wizard's `devices.json`):
number → code, type, values. The controller keeps this together with the key (`known_keys.mapping`), it goes into the home's key store
too, and gets into the record of the device added (`extra.dp_spec`). A rule of the template names a code
(`{"code": "temp_set", "dp": "2"}`): `protocol.resolve_rule` takes the number from the device's map, for a whole number the
scale (10^scale), for an enum only the device's own words. A property whose code is not on the map is left out; a
capability without its `needs` is left out. `spec_options` and `spec_range` take the values offered and the range from the
device's. Without a map (a device found only locally) only the rule's `dp` applies; the tenths of the temperature are
recognised by `scale_auto` from its size (160–310: tenths of a degree, 16–31: whole degrees).

**Codes of the air conditioner (`kt`):** `switch`, `temp_set`, `temp_current`, `mode` (cold, hot, wet, wind, auto), `fan_speed_enum` /
`windspeed` / `fan_speed` (low, mid, high, auto, strong; 1–6; tuya-local's words: mute, low_mid, mid_high, turbo),
`switch_vertical` / `swing` / `shake` and `switch_horizontal` (swing), `light` (display), `anion`, `mode_eco`, `sleep`,
`heat` (auxiliary heating), `lock`, `beep`, `humidity_current`, `humidity_set`, `countdown_set`, `countdown_left`,
`work_status` / `work_state`, `temp_unit_convert`, `fault` (fault bits with the map's labels). Not used: `windshake`
(direction enum, rare), `temp_set_f` / `temp_current_f` (we read the °C DPs).

**Heater (`qn`):** `switch`, `temp_set`, `temp_current` (1, 2, 3 everywhere in tuya-local's descriptions), `level`
("1"–"3"), `mode` (smart, auto; by tuya-local some with the words eco / comfort / af), `mode_eco`, `shake`,
`lock`, `light`, `anion`, `countdown_set`, `countdown_left`, `work_state` (heating, warming), `work_power` (W),
`temp_unit_convert`, `fault`. On the climate panel (`kind` = `climate`); there is no mode icon (it only heats).

**Dehumidifier (`cs`):** `switch`, `dehumidify_set_value` (35–80, by fives) or `dehumidify_set_enum` ("10"–"50"),
`humidity_indoor` (by tuya-local 6 everywhere), `temp_indoor`, `pm25`, `mode` (dehumidify, drying,
continuous), `fan_speed_enum` (low, mid, high), `child_lock`, `sleep`, `uv`, `heat`, `light`, `anion`, `defrost`,
`swing`, `countdown_set`, `countdown_left`, `fault` ("the water tank is full" from among its bits: tankfull,
water_full, FULL…).

**Air purifier (`kj`):** `switch`, `pm25` (by tuya-local 2 everywhere), `mode` (auto, sleep, manual, pollen,
comfortable, strong), `speed` ("1"–"6") or `fan_speed_enum` (sleep, low, mid, high, auto), `air_quality`
(great, mild, good, medium, severe), `temp`, `humidity`, `eco2`, `tvoc` (its unit and scale from its map),
`filter` (%), `filter_days`, `total_time`, `total_pm`, `filter_reset`, `anion`, `lock`, `uv`, `wet`, `light`,
`countdown_set`, `countdown_left`, `fault`.

## The extras of the existing kinds (2026-12-10, TUYA-20…30)

By HA's codes (from `tuya`'s platform files and the full list of `sensor.py`, as knowledge), **only by code**:
a device without a map (found locally, with a key not asked from the cloud) shows exactly what it did until now; the old
fixed DPs stayed as a fallback (`"dp"`) beside the rules with codes. With a map its code decides (its scale too).

- Plug, power strip, wall switch: `switch_backlight`, `warn_power1`, `pro_add_ele`; `switch_1…6` and `countdown_1…6`
  (power strip), `switch_1…22` (wall switch, new model: "Tuya Wi-Fi wall switch (multi-gang)", `kg`).
- Lamps: `switch_night_light`, `do_not_disturb`, `switch_1` + `bright_value_1` (2nd light), `switch_save_energy` and
  battery (`tyndj`, new model: "Tuya solar light").
- Sensors: `va_temperature` / `temp_current`, `va_humidity` / `humidity_value`, `ext_temp`, `bright_value`,
  `temper_alarm`, the battery's codes (`battery_percentage`, `va_battery`, `battery_value`, `battery`), `battery_state`.
- Cover: `percent_state` / `percent_control`, `control` (actions, DP 1 without a map), `control_2/3` and
  `percent_*_2/3`, `mode` (morning, night), `control_back_mode`, `control_back` / `opposite`, `time_total`,
  `switch_backlight`.
- Thermostat: `switch`, `temp_set`, `temp_current`, `mode`, `child_lock`, `frost`, `temp_correction`, `valve_state`,
  battery; radiator valve (`wkf`, new model): the same + `window_check`, `window_state`.
- Fan: `switch` / `fan_switch`, `fan_speed` / `fan_speed_enum` / `speed`, `fan_mode`, `fan_direction`,
  `switch_horizontal` / `shake` / `swing`, `switch_vertical`, `anion`, `humidifier`, `oxygen`, `fan_cool`, `fan_beep`,
  `child_lock`, `countdown_set` / `countdown_left`, `temp_current`, lamp (`light` / `switch_led`, `bright_value`).
  Not there: `fan_vertical` / `fan_horizontal` (the words of the angles are not known).
- Humidifier: `switch` / `switch_spray`, `humidity_set`, `humidity_current`, `spray_mode`, `level`, `moodlighting`,
  `sleep`, `sterilization`, `switch_sound`, `countdown_set` / `countdown_left`, `temp_current`. Not there:
  `level_current` (the type / words of the water level are not known).
- Vacuum: `voice_switch`, `reset_map`. Not there: `collection_mode` (its words are not known).

The mock gives every simulated kind a map (and the DPs belonging to it), so that every extra can be tried
simulated too; the tests check the behaviour without a map as well.
