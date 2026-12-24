# Shelly – comparison notes

[Magyar változat](NOTES.hu.md)

## Sources

1. **Maker:** Shelly's public API description (Gen2+ JSON-RPC): `Shelly.GetDeviceInfo`, `Shelly.GetStatus`, `Switch.Set`; mDNS `_shelly._tcp`.
2. **Home Assistant `shelly`** (`reference/home-assistant/homeassistant/components/shelly`). Only an idea, the code was not taken over. They build on the external `aioshelly` library, we don't.
   - **Discovery:** zeroconf `_shelly._tcp`, and `_http._tcp` with the name `shelly*`.
   - **Channels:** with several relays every `switch:<id>` gets its own sub-device (`get_rpc_device_info`, `ChildDeviceInfo`). With us this is simply the channel.
   - **Test samples:** `tests/components/shelly/fixtures/2pm_gen3.json` showed the form of the answers (`apower`, `voltage`, `current`, `aenergy.total` in Wh, `profile`). Our `fixtures/plus2pm.json` was made with values of our own, in the same form.

## Quirks

- **Cover profile:** in the 2PM's `profile: cover` mode the two relays are a single `cover:0`; since 0.66.0 a `cover` capability (the
  `cover_profile` quirk only marks it now).
- **Password (digest authentication, `auth_en`):** supported since 0.67.0. A signed repeat to the challenge of the 401 answer (`WWW-Authenticate` or the
  message of the JSON-RPC error): `ha1 = sha256(admin:realm:password)`, `ha2 = sha256(dummy_method:dummy_uri)`,
  `response = sha256(ha1:nonce:1:cnonce:auth:ha2)`; the `nonce` is a number (in the header it comes as text). The password is the record's
  key, the diagnostics show only that there is one.
- **Gen1 devices** (`/relay/0?turn=on`, `/status`) use another protocol. This driver works only with Gen2/Gen3 devices.

## Open questions

- **The driver was made blind (`draft`).** It has not run on a real device yet, its quality level can be raised after the first test.
- **Push (0.67.0):** WebSocket on `/rpc`; a request sent with a `src` (on a protected device a signed `Shelly.GetStatus`)
  subscribes. `NotifyStatus`/`NotifyFullStatus`: the controller reads it again at once; `NotifyEvent`: the button presses go into the
  input's `event` capability (last event, counter, time), and the "Button press" automation starts from this.
- **It is not wired into the controller yet:** for devices with several channels the controller's device handling has to move to the channel model too (see the changeover chapter of the document).

## Plan for full (HA level) support (2026-11-29)

The feature list: `docs/devices-and-features.md` point 2 (SHELLY-01…28). Stages, with a working, tested
state at the end of each:

1. **Component-based model (Gen2/3/4) – done (0.66.0).** The channels are built from the device's own components (the keys of
   `Shelly.GetStatus`: `switch:N`, `cover:N`, `light:N`, `rgb:N`, `rgbw:N`, `cct:N`, `input:N`, `em:N`, `em1:N`, `pm1:N`,
   `temperature:N`, `humidity:N`, `illuminance:N`, `devicepower:N`, `flood:N`, `smoke:N`, `voltmeter:N`, `sys`,
   `wifi`), as in HA: every device works without a template per app. `models.json` gives the product names and
   the quirks. It covers: 03, 04, 05, 08, 09, 11, 12, 13, 14, 16, 17, 18, 27, 28.
2. **Password (digest, SHA-256) and push (`/rpc` WebSocket: `NotifyStatus`, `NotifyEvent`) – done (0.67.0).** 02, 06, 10 (the inputs'
   button presses start an automation).
3. **Scripts, virtual components (`boolean:200`, `number:200`, `enum:200`, `text:200`, `button:200`),
   settings (input lock, LED mode, state after a power cut), breaker – done (0.70.0).** 23, 24, 25, S1.
   - Source: the documentation of the Shelly Gen2+ API (Script, Virtual/*, Switch, CB, PLUGS_UI on the page of the Plus Plug S) and
     HA's `shelly` integration (switch.py, number.py, select.py, text.py, button.py, const.py), as protocol knowledge.
   - Script: `Script.Start`/`Script.Stop` `{id}`, state `running` (HA: a switch, in the config category).
   - Virtual: `Boolean.Set`/`Number.Set`/`Text.Set`/`Enum.Set` `{id, value}`, `Button.Trigger {id, event:
     "single_push"}` (HA sends this too). A `meta.ui.view` of "label" is read only (HA: a sensor), a number's
     "slider" view is a slider (min/max/step/unit), "field" is typing in. List values that don't look like an identifier
     (accent, space) get an `option_N` id, the command turns it back (the catalog's enum value is an identifier).
   - Settings: `Switch.SetConfig`/`Cover.SetConfig {id, config: {initial_state | in_locked}}`;
     `PLUGS_UI.SetConfig {config: {leds: {mode | night_mode: {enable}}, controls: {"switch:0": {in_mode}}}}` (locking the
     button = `in_mode: "detached"`). We accept the `plugs_ui` key in `Shelly.GetConfig` both as `plugs_ui` and as `plugs_ui:0`
     (the documentation does not say; HA reads `plugs_ui`). To be checked on a real plug.
   - Breaker (`cb:N`, Shelly Pro CB): `CB.Set {id, output}`; under `safety: true` error -110 ("disabled
     remotely") → `busy`. The Pro CB's "app" id is not in the documentation: the "ProCB" entry of `models.json` is only
     the simulated model's, the real device works fully with the component-based model with the "*" entry too.
   - After a setting the controller reads the configuration again too (it does not wait for the 10-minute cache).
4. **Sleeping (battery) devices, devices behind a Range Extender, BLE proxy – done (0.71.0), except the BLE proxy.** 15, 20.
   - Sleeping Gen2+: `sys.wakeup_period` > 0 (in the status). At pairing (the device is awake) `Ws.SetConfig {config:
     {enable, server: "ws://<controller>:8789/shelly", ssl_ca: "*"}}`; on waking a `NotifyFullStatus` (src = the device's
     id) to the controller's `OutboundServer`. While it sleeps the driver does not ask it (does not wake it): the last report
     is valid for 3 wake-up periods. The port is `GEORGE_HOME_SHELLY_WS_PORT` (default 8789); if it is taken, it can be read only while awake.
     HA uses the same outbound WebSocket (on its own `/api/shelly/ws` route).
   - Range Extender: `WiFi.ListAPClients` → `ap_clients[].mport`; the client can be reached at the extender's `ip:mport` address
     (mapped to its port 80). The controller asks the extenders every 5 minutes, a device found is a candidate in "Found".
     HA asks for adding it by hand (host + port); we find it ourselves.
   - BLE proxy (SHELLY-19): not there on purpose. Shelly passes on only passive advertisements; Triones and mamaRoo
     need a connection. The BLU devices come through Shelly's own BTHome gateway (`bthomedevice:2xx`,
     `bthomesensor:2xx` – the object ids by bthome.io/format –, `blutrv:2xx`).
5. **Thermostat (BLU TRV), valve, Wall Display / camera – done (0.71.0), except the display's brightness and the camera.** 21, 22.
   - `thermostat:N` (Wall Display): `Thermostat.SetConfig {id, config: {enable | target_C}}`, heating or cooling by the `type` (heating /
     cooling). The Wall Display's "app" id is not in the documentation: the
     "WallDisplay" entry of `models.json` is the simulated model's (the real one works with "*", by components).
   - BLU TRV: `BluTRV.Call {id, method: "Trv.SetTarget" | "Trv.Calibrate", params: {id: 0, …}}` (by aioshelly).
     The "app" id of the BLU Gateway Gen3 (BluGwG3) is not documented either: only the simulated model's.
   - Valves: Gen1 Gas `valves[]` and `/valve/0?go=open|close`; Gen2+ virtual components with a role (`role`:
     `state` water valve, `zone0…5` irrigation zone, `position` valve opening), as HA reads them.
   - The display's brightness (`ui.brightness`) and the camera are not in Shelly's documentation: SHELLY-26 "No".
6. **Gen1 (HTTP `/shelly`, `/status`, `/settings`, `/relay`, `/roller`, `/light`, `/color`, `/white`, `/valve`; CoIoT push)
   – done (0.71.0).** 07.
   - The same link (`ShellyConnection.get`, HTTP Basic with the user "admin"); the driver knows it from the stored `gen: 1` or
     the Gen1 type code (SHSW-25…). Pairing: if there is no `/rpc` (404), `/shelly` (type, auth), `/status`, `/settings`.
   - CoIoT: 224.0.1.187:5683, code 30 (periodic) / 69, option 3332 is "TYPE#MAC#2"; the controller takes from it only
     which device spoke, and reads it again at once (it does not decode the `G` values).
   - The presses of the i3's inputs become events from the growth of `event_cnt` (S, SS, SSS, L).
   - The parameters of the cover (`go=open|close|stop|to_pos&roller_pos`), the light (`turn`, `brightness`, `gain`, `red/green/blue/white`,
     `temp`) and the gas valve (`/valve/0?go=`) are by the known form of the Gen1 API: we could not read these parts of the documentation
     through now, they have to be checked on a real device.
7. **Switching counter (SHELLY-27) – done (0.71.0):** `switch:N.counts` (`switch_on`, `on_time` in seconds) as diagnostics.

## Capability survey (2026-12-09)

Source: HA's `shelly` integration (dev, every platform file: sensor, binary_sensor, switch, number, select, button,
event, update, valve, text, climate, light, cover, camera, fan, media_player, infrared, const, utils). The driver is
component based (the plan of 2026-11-29, SHELLY-01…28): one model = its components, so the table is by
component; the models of `models.json` (33, with Gen1 among them) are made of these components. No real Shelly is at hand.

| Component (Gen2+) | HA | Ours | Gap |
|---|---|---|---|
| `switch` | output; P, U, I, kWh, returned kWh, f, PF, temperature, number and time of switching on, time "above the threshold", source of the switching, input lock; faults: overtemp, overpower, overvoltage, overcurrent | output, P/U/I/kWh, returned, f, PF, temperature, counters, input lock, faults as text, `on_above_thr`, `source` (SHELLY-29) | – |
| `cover` | position, slat (`slat_pos`), whether calibrated (`pos_control`), readings, input lock | Yes | – |
| `light`, `cct`, `rgb`, `rgbw` | on/off, brightness, colour, white, colour temperature (`ct_range`), effect, readings | Yes (these have no effect) | – |
| `rgbcct` | light, readings | Yes (SHELLY-30) | – |
| `ledstrip` | light, background colour, speed, intensity, palette, next effect, direction | Yes (SHELLY-30) | – |
| `input` | button press events (down, up, 1–3×, long), state, analogue %, `xpercent`, pulse counter (`counts.total`, `xtotal`, `freq`, `xfreq`) | Yes (the scaled value and the counter: SHELLY-31) | – |
| `em`, `emdata` (Pro 3EM) | per phase P, apparent P, U, I, PF, f, current of the neutral wire, total; energy per phase, returned | Yes (SHELLY-05, `n_current`: SHELLY-32) | – |
| `em1`, `em1data` (Pro EM) | P, apparent P, U, I, PF, f; total energy, returned | Yes (SHELLY-32) | – |
| `pm1` | P, U, I, kWh, returned, f, PF | Yes | – |
| `temperature`, `humidity`, `illuminance` | °C, %, lux and level (dark / twilight / bright) | Yes (the level: SHELLY-33) | – |
| `devicepower` | battery %, external power | Yes (SHELLY-33) | – |
| `flood`, `smoke` | alarm, mute, cable unplugged (Flood Gen4) | Yes (SHELLY-33) | – |
| `voltmeter` | voltage, scaled value (`xvoltage`) | Yes (SHELLY-31) | – |
| `motion` | motion | Yes | – |
| `presence`, `presencezone`, `occupancy` (Presence Gen4) | number of objects, occupancy of zones, presence | Yes (SHELLY-34) | – |
| `cb` | output, safety lock, source | Yes (SHELLY-25) | – |
| `thermostat` (Wall Display), `blutrv` | climate, external temperature, valve %, calibration and its fault, battery, signal, firmware | Yes (SHELLY-21, the firmware: SHELLY-35) | – |
| virtual `boolean`/`number`/`enum`/`text`/`button`, `script` | general + roles: frost protection, child lock, enabling, starting charging, current limit, water valve and irrigation, weather, flow, water pressure, water and charging data, working state; ST-802 / ST1820 thermostats | Yes (SHELLY-22, 23, 36) | – |
| `fan` (Shelly fan) | on/off, speed, mode, boost, light and humidity level | Yes (SHELLY-37) | – |
| `cury` (scent diffuser) | left/right slot, boost, away, intensity, mode, level, tilt faults | Yes (SHELLY-37) | – |
| `camera`, `camerazone`, `media`, `ui` (Wall Display) | camera (RTSP), motion, zones, privacy; media player; the display's brightness, on/off | No | SHELLY-26 |
| `ir` | sending an IR code, raw receiving | Yes (SHELLY-38) | typing in any raw code |
| `sys`, `wifi`, `cloud`, `storage`, `lora` | firmware (stable and **beta**), restart, restart needed, uptime, last seen, signal, BSSID, cloud connection, free storage, firmware of the LoRa module | Yes (SHELLY-35) | – |
| `plugs_ui`, `powerstrip_ui` | the LED mode of the plug and the power strip | Yes (SHELLY-24, SHELLY-29) | – |

Summary: the common devices (relays, cover, light, meters, sensors, H&T, i4, Pro 3EM, the Wall Display's thermostat)
are there at HA's level; the camera and the display's brightness are missing
(SHELLY-26).

## The missing components, first part (2026-12-23, 0.112.0: SHELLY-29…34)

Sources: the documentation of the Shelly Gen2+ API (Switch, LedStrip, RGBCCT, Input, Voltmeter, EM, EM1Data, Illuminance,
DevicePower, Flood, PresenceZone) and HA's `shelly` integration (dev), as protocol knowledge.

| Question | Documentation | HA | Ours |
|---|---|---|---|
| `counts.on_time`, `on_above_thr` | seconds | seconds | seconds (until 0.111 "minutes" stood beside it by mistake) |
| `source` | free text, no full list | text in lower case | the known words drawn together into six or seven clear sources, an unknown one as it comes |
| Effects of the LED strip | `ListAllEffects` (paged), the settings used per effect (`controls`) | the same; it refuses a colour if the effect uses none | the same, but a colour then changes to a single colour (`solid`); the other settings not used are refused |
| RGBCCT | `mode: rgb / cct`, `ct` | the same | the same, `ct` kept within the lamp's limits (`ct_range`, default 2700–6500 K) |
| Presence | `presencezone:2xx {value, num_objects}` | this, and the older `presence.num_objects`, `occupancy:N` | all three; a zone turned off is not shown |
| Light level without `lux` | the Presence Gen4 gives only the level | – | then there is no lux sensor |

**To be checked on a real device**, because it was only tried simulated:

- SHELLY-29: which `source` words it really sends; `POWERSTRIP_UI` (it has no documentation, by HA's code).
- SHELLY-30: the paging and size of the effect lists, the `solid` key, the form of `temperature`; the `ct_range`.
- SHELLY-31: the place of the unit (`xpercent.unit`, `xcounts.unit`, `xfreq.unit`, `xvoltage.unit`).
- SHELLY-32: the current of the neutral wire is shown only on a three-phase meter with a clamp on the neutral.
- SHELLY-33: the word of the cable fault (`cable_unplugged`), and whether the Flood Gen4 has a thermometer of its own.
- SHELLY-34: the ids of the zones (from 200) and the speed of the signal.

The `LedStrip` and `RGBCCTBulbG3` "app" ids, the strip's `S-LEDSTRIP` and the bulb's `S3BL-RGBCCT` type code are not in the
documentation: they are only the simulated model's, the real device works with the "*" entry, by its components.

## The missing components, second part (2026-12-23, 0.113.0: SHELLY-35…38)

Sources: as in the first part, and HA's test samples (ST802, ST1820, EV charger, FK-06X, Cury) for the form of the roles; our
own samples were made with values of our own.

- **Firmware:** `Shelly.Update {stage: "beta"}`; `AddOn.Update {timeout}` (LoRa) and `BluTrv.UpdateFirmware {id}`: they answer only after the
  update has started, so we wait up to 25 seconds for them. The beta button can be pressed only if there is a beta.
- **Roles (`role`):** if there is `target_temperature` and `enable`, the virtual components are shown as a single thermostat
  (mode = `enable` + `working_mode`; `ventilation` = fan only, `floor_heating` = heating, the `boost` mode is not known
  by HA either). When turning on, the mode goes first, then `enable`. The components of the maker's service (`owner: service:N`)
  get the name of their role in two languages, the user's own components keep their names.
- **Charger:** the power in the `phase_info` object comes in kW, its energy in kWh (by HA).
- **Fan:** boost starts only in automatic mode; an own speed or on/off changes to manual mode (as in HA).
- **IR:** raw receiving is `NotifyEvent` (`component: "ir"`, `event: "raw_receive"`, `timings`), only if `raw_receive`
  is turned on; the last code stays until the controller restarts. HA sends raw codes for other integrations; we have
  none of those, and the text field (200 characters) is short for a raw code.

**To be checked on a real device:** how the LoRa and BLU TRV updates run and how long they take; the `fw_ver` field; the full list of roles of the thermostats and the
charger; the unit of the phases under load; the faults of the fan and the Cury; the form of the IR events.
The ST802, ST1820, EVCharger, WaterValve, FK06X, Fan and IR "app" ids are only the simulated models' (real products with XT1
give the shared id "XT1"): the real device works with the "*" entry, by its components.
