# Devices and features

[Magyar változat](devices-and-features.hu.md)

State: 2026-11-29 (0.67.0). This file lists, device by device, what Home Assistant
(HA) can do with the device and how much of that Perecix Home can do already. The rule (CLAUDE.md): **a device's support is
"full" only if it covers every feature of HA** (more where it makes sense); anything less is not done. Before a new device
is connected, its comparison with HA comes here first.

- **Id:** what a row can be referred to by (e.g. "let's do GREE-03").
- **Perecix Home:** *Yes* = the feature **can be seen and set on the UI** (not only in the driver, the tests or
  the background), **and it can be added and tried simulated too** ("add a simulated device" on a controller: a model or
  mode that has the feature can be added as a simulated device, and the feature works on it in the UI). *No* = missing,
  only half there, or it works only in the background. When a whole device is done: the DONE list
  (`docs/driver-standard.md`).
- **On a real device (a status, not a condition):** each row says whether it was tried from the UI on a real controller, with a
  real device ("done on a real device" / "not tried on a real device yet"). Many devices are not at hand, so
  a feature can be *Yes* without it.
- **Our own idea:** at the end of every device a separate list of what is not in HA, but we think it should be.
- **Source:** HA's documentation and the source of its integrations (dev branch, 2026-11-29), as protocol knowledge, without copying
  code. Where HA's documentation gives no details (Tuya, LED BLE), the rows come from the protocol's known data points; this
  is noted at the device.

Summary:

| Device | HA features | Of these done | Full? | Live try from the UI |
|---|---|---|---|---|
| Gree / Cooper&Hunter air conditioner | 19 | 19 | Yes (simulated; GREE-18 2026-12-10) | basic features and discovery: yes (2026-11-29, two units); presets, functions, louvres: not yet |
| Shelly | 38 | 36 | No (SHELLY-19 left out on purpose, SHELLY-26 is the camera and the display's brightness; 29…38 done simulated) | relays: yes (earlier, PC controller); the new families: no (a real device is needed) |
| Tuya (local) | 35 | 31 | No (2026-12-10: TUYA-20…35 done simulated, except TUYA-23, 29, 30, which are partly done; TUYA-31 (HA's other categories) is still to do) | on/off and metering: yes (earlier) |
| Triones / LED BLE strip | 14 | 14 | Yes (simulated; LEDBLE-14 through an ESPHome Bluetooth proxy 2026-12-10; trying the UI on a real device is still to do) | in progress (2026-11-29, Mac controller, model 0x15) |
| ESPHome Bluetooth proxy | 11 | 7 | No (2026-12-10: needed for the Triones strip; pairing, the cached connection, iTag and mamaRoo through the proxy and the scanning mode are still to do) | no (no proxy at hand) |
| Android TV | 20 | 19 | No (2026-12-10: ATV-17…19 done simulated; the ADB connection (ATV-20) is still to do) | basic features: yes (earlier); the new features (ATV-06…14): not yet |
| Google Cast | 18 | 14 | No (2026-12-13: CAST-13 (announcement) and CAST-16…18 done simulated; apps, media browsing, casting a view and the discovery options (CAST-11, 12, 14, 15) are still to do) | no |
| Philips Hue | 26 | 25 | No (2026-12-10: HUE-21…26 done simulated; the V1 bridge (HUE-20) is still to do) | no |
| Ecowitt weather station | 26 | 24 | No (2026-12-10: every HA value is there, except ECO-20 (heat index, wind chill) and ECO-24 (the piezo's capacitor), which are partly done) | no |
| 4moms mamaRoo baby swing | – (not in HA; the measure is the swing's app) | 12 / 12 (mamaRoo 4) | No (mamaRoo5 is not supported) | adding and live state from the UI: yes (2026-11-29, Mac controller); every command, the timer too: yes (from the command line); trying all the controls from the UI: in progress |
| Robot vacuums (shared `vacuum` capability; first: AENO RC2S, Tuya) | 24 | 0 (10 done simulated) | No | explored (2026-11-30): the RC2S is a local Tuya device (3.3); the UI and the driver are ready (0.72.0), the local key is not there yet |
| TP-Link Tapo / Kasa (plugs, power strips, switches, bulbs, strips, hub, vacuums, cameras) | 61 | 58 | No (2026-12-10: TAPO-58…60 done simulated; Kasa's fan and motion switches (TAPO-56, 57) and further models (TAPO-61) are still to do) | no (no device at hand) |
| ONVIF cameras and doorbells | 28 | 28 | Yes (simulated; there are: picture, live video, recording, timeline, SD card, Cast, two-way sound, events, the camera's own state, PTZ) | no (no camera at hand) |
| Air conditioners and dehumidifiers of the Midea family | 26 | 25 | No (MIDEA-24: there is no source to check the multi-stage cleaning against; MIDEA-25, 26 were there already by the check of 2026-12-10) | no (no unit at hand) |
| P1 smart meters (DSMR, E.ON Hungária) | 18 | 18 (we don't need the update interval) | Yes, beyond HA: the version and the speed are recognised automatically (simulated; 0.92.0) | no (no meter at hand) |
| Fronius inverters (Gen24, Datamanager) | 21 | 21 | Yes (simulated; 0.93.0) | no (no inverter at hand) |
| GoodWe inverters (ET, ES, DT, MS) | 24 | 24 | Yes (simulated; 0.94.0; GW-21…24 2026-12-10) | no (no inverter at hand) |
| Huawei SUN2000 inverters (LUNA2000, meter, optimizers), EMMA, SCharger | 30 | 30 | Yes (simulated; 0.95.0: RS485, the 2nd battery unit and the packs, each optimizer's own data, LG RESU, EMMA and SCharger as separate devices) | no (no inverter at hand) |
| Deye inverters (hybrid, string, micro; Solarman logger or direct Modbus / RS485) | 29 | 29 | Yes (simulated; 0.95.0: every Deye value and setting of HA, the computed values too) | no (no inverter at hand) |
| Xiaomi cameras (C200, Mi 360° 1080p, CW100 Dual, other MISS models) | 24 | 22 | Partly (simulated; two CW100 values from the real one: XMC-31) | CW100 Dual: yes (2026-12-10, from the UI: two lenses, light, night vision, picture settings, motion detection, SD mode, speaker, siren briefly, manual recording, snapshot, event pictures); Mi 360° 1080p: yes (2026-12-09) |

2026-11-30: looked through again by the rule (a feature can be tried simulated too); the two missing simulation abilities
were made on the same day:

- **Simulated discovery and pairing:** in the "Simulated device" part of the "Connect a device" window a model can also be put
  "Onto the simulated network": it then appears in the "Visible now" list (marked "Simulated"), and adding it goes through the
  driver's own pairing on the mock (Tuya: its own local key, which the window shows; Shelly: a password, if it is
  protected; Android TV: the code shown "on the screen"; Hue: the bridge's button; Gree: asking for the key; Triones, Cast, the swing: one
  click).
- **Simulated "physical" events:** in the simulated device's full view the "Simulation" part triggers what a
  person would do on the real device (a button press on an input, a wall switch, the swing's panel, the TV's power button, the
  air conditioner's remote, a power cut and the power coming back). The mock reports it as the real device does.

Still "No" simulated: GREE-02 (a simulated device has no IP address), TUYA-02 (a key from a file and from the
cloud), TUYA-03 (the local encryption), ATV-15 (waking over Cast).

## 1. Gree / Cooper&Hunter air conditioner (`drivers/gree`)

HA: `gree` integration (local, polling every 60 s; it has to be put on the Wi-Fi with the maker's Gree+ app).

Where it is on the UI: every choice is a round icon (no dropdown and no tabs). Small card: room temperature,
power button; medium: the target temperature with − / + buttons too; large: the row of mode and fan icons too; full
view: mode, fan (columns), vertical and horizontal louvre (drawn positions), preset, functions. In the
automation editor the same icons (what you don't mark does not change).

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| GREE-01 | Discovery | Finding the units on the network automatically (broadcast), adding without an address. | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) |
| GREE-02 | Following a new IP | If the unit gets a new IP, it is found again by its MAC address. | Yes (done on a real device; simulated too: the simulated device gets a simulated IP address, and after "Simulation" → a new IP address from the router it can't be reached at the old one, then the controller hears it at the new one, rewrites its record and reaches it again – for every simulated device with an IP) |
| GREE-03 | Pairing with its own key | Asking the unit for the key (bind), ECB and GCM firmware. | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) – asking for the key (bind) runs on the mock |
| GREE-04 | On/off | Turning off and on (on: the last mode). | Yes |
| GREE-05 | Mode | Auto, cooling, drying, fan, heating. | Yes |
| GREE-06 | Target temperature | In whole degrees, in the unit's range. | Yes |
| GREE-07 | Room temperature | The unit's own reading. | Yes |
| GREE-08 | Fan speed | Auto and 5 speeds. | Yes |
| GREE-09 | Vertical louvre | 12 positions: default, full swing, 5 fixed and 5 swinging bands. | Yes (in the full view) |
| GREE-10 | Horizontal louvre | 7 positions: default, full swing, left…right. | Yes (in the full view) |
| GREE-11 | Eco (energy saving) | Preset. | Yes (Preset: Eco) |
| GREE-12 | 8 °C frost protection heating | Preset ("Away" in HA). | Yes (Preset: frost protection 8 °C) |
| GREE-13 | Turbo (boost) | Preset. | Yes (Preset: Turbo, as in HA) |
| GREE-14 | Sleep | Preset. | Yes (Preset: Sleep) |
| GREE-15 | Display (panel) light | Switch. | Yes (Functions: Display) |
| GREE-16 | Quiet mode | Switch. | Yes (Functions: Quiet, independently of the speed) |
| GREE-17 | Fresh air, X-Fan, ionizer | Three switches (whether they are there depends on the model). | Yes (Functions: Fresh air, X-Fan, Ionizer) |
| GREE-18 | °F unit | A unit set to °F in °F (`TemUn`), its display does not change over (HA: yes). | Yes, simulated (2026-12-10: "Temperature unit on the unit" °C / °F setting (`TemUn`); the target temperature is always °C in the protocol, and writing it no longer puts the display back to °C) |
| GREE-19 | Diagnostics | The unit's raw columns (HA: `raw_properties`). | Yes (in the driver's diagnostics) |

Our own ideas: a unit showing Fahrenheit is an HA feature, so it became GREE-18 (instead of GREE-S1); an energy estimate from the running time (GREE-S2); a "window
open" automation with an opening sensor (GREE-S3); the fan, the louvres, the presets and the functions in
automations too (GREE-S4, done); turning the unit's beep (buzzer) on and off where its profile allows it (GREE-S5; not in HA).

Note: automations set every setting of the unit (mode, temperature, fan, louvres, preset,
functions), like HA's `climate.*` services (GREE-S4: done).

Note: GREE-16 used to be a fan speed; since 0.64.0 it is a separate switch, as in HA (turbo became a separate
preset too, and the fan has auto and 5 speeds).

## 2. Shelly (`drivers/shelly`)

HA: `shelly` integration (local push: Gen2+ WebSocket, Gen1 CoIoT; Gen1–Gen4).

Since 0.66.0 the channels are built from the device's own components (as in HA): every Gen2/Gen3/Gen4 device works without a
model of its own. The parts of the plan are in `drivers/shelly/NOTES.md`. Where it is on the UI: relay – the
existing Shelly card; dimmer, RGBW – the light view; cover – up / stop / down with icons, position and slats; energy meter –
the total power in large figures, below it the phases; inputs and mixed devices – a row per channel; in the full
view every capability, the diagnostics and the device's own channel (signal strength, uptime, firmware, restart).

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| SHELLY-01 | Discovery | mDNS, "Found" list. | Yes (simulated, not tried on a real device yet: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) |
| SHELLY-02 | Password protected device | Giving a user name and a password. | Yes (simulated, not tried on a real device yet: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) – a password can be given when it is put on the network, and adding asks for it |
| SHELLY-03 | Switching relays | Every relay is a separate switch. | Yes (every relay is a separate channel) |
| SHELLY-04 | Power, energy, voltage, current | Per relay. | Yes (per relay, for covers and lights too) |
| SHELLY-05 | Power factor, frequency, per phase (Pro 3EM) | Energy meters. | Yes (power factor, frequency, apparent power, returned energy; Pro 3EM per phase and in total) |
| SHELLY-06 | Push updates | The device itself reports the change (Gen2+ WebSocket). | Yes (simulated, not tried on a real device yet: the "Simulation" part of the simulated device's full view triggers it) – e.g. relay 1 switched with the wall switch: the mock reports it, the driver reads it again at once |
| SHELLY-07 | Gen1 devices | CoIoT, old API. | Yes (HTTP: relays with a meter, 2.5 in cover mode, lights – dimmer, white, RGBW –, energy meters, i3 inputs as button presses, sensors, Gas with the valve; password (HTTP Basic); push: on a CoIoT packet it reads again at once; discovery from mDNS; simulated: 2.5, 2.5 cover, RGBW2, Gas, Door/Window 2, i3 – the cover, light and gas valve URLs follow the known form of the Gen1 API, to be checked on a real device) |
| SHELLY-08 | Cover / roller (2PM) | Up, down, stop, position, slats (tilt). | Yes (up / stop / down with icons, position, slats if the cover has them; 2PM in cover mode too) |
| SHELLY-09 | Dimmers, RGBW, LED strip | Dimmer, RGBW2, Bulb, effects. | Yes (dimmer, CCT, RGB, RGBW with white; only the LED strip has effects: SHELLY-30) |
| SHELLY-10 | Inputs as events | Single, double, triple and long press (starts an automation). | Yes (simulated, not tried on a real device yet: the "Simulation" part of the simulated device's full view triggers it) – short, double, triple and long press per input |
| SHELLY-11 | Input as a state | A switch type input as a binary sensor. | Yes (a switch type input as a binary state, an analog input as a percentage) |
| SHELLY-12 | Device temperature | Diagnostics. | Yes (per component, diagnostics) |
| SHELLY-13 | Overheating, overload, over-/undervoltage | Fault signals. | Yes (the component's faults as text: overheating, overload, over-/undervoltage) |
| SHELLY-14 | Sensors: H&T, Flood, Smoke, Door/Window, Motion, Gas | Temperature, humidity, leak, smoke, opening, motion, gas. | Yes (H&T, Flood, Smoke – Plus Smoke with muting –, light, voltmeter; BLU devices through the Shelly gateway: temperature, humidity, battery, opening, motion, smoke, gas, BLU Button as an event; Gen1 Gas with concentration, Door/Window; there is no Gen2+ gas sensor component in Shelly's documentation) |
| SHELLY-15 | Sleeping (battery) devices | Waking, updating afterwards. | Yes (at pairing it is set to connect to the controller – Ws.SetConfig, the controller's port 8789 –, and it sends its whole state on waking; while it sleeps it is shown by its last report, and stays online for 3 waking periods; a sleeping Gen1 device is read at its CoIoT waking; simulated: Plus H&T, Plus Smoke, Door/Window 2, waking and reporting) |
| SHELLY-16 | Firmware update | Update entity, installing from the UI. | Yes (the available version is shown, "Update firmware" button) |
| SHELLY-17 | Restart button | | Yes (on the device's channel) |
| SHELLY-18 | Signal strength, uptime | Diagnostics. | Yes (diagnostics) |
| SHELLY-19 | Bluetooth proxy | Passing on BLE advertisements. | No (on purpose: the Shelly proxy gives only passive advertisements, and our Bluetooth drivers – Triones, mamaRoo – need a connection; BLU devices work through Shelly's own gateway, see SHELLY-14, SHELLY-21) |
| SHELLY-20 | Devices behind a Range Extender | With a port of their own. | Yes (it asks for the Range Extender's clients every 5 minutes – WiFi.ListAPClients –, and the Shelly behind it becomes a "Found" candidate with the extender's IP:port address; simulated: on a Plus 2PM a Shelly connects to the Range Extender, and the client appears on the simulated network) |
| SHELLY-21 | Thermostats (TRV, BLU TRV) | Heating, valve position, calibration. | Yes (Wall Display thermostat: off / heating or cooling, target temperature, measured temperature, whether it is heating now; BLU TRV on the BLU gateway: target temperature, valve opening, calibration; no Gen1 TRV) |
| SHELLY-22 | Valves | Gas valve, water valve, irrigation zones. | Yes (Gen1 Gas's gas valve opens / closes, its state; Gen2+ water valve and irrigation zones by the role of the virtual components – "Valve open", an irrigation zone each, "Valve opening" –; simulated: Gas, Pro 1PM with a water valve) |
| SHELLY-23 | Scripts and virtual components | Switch, number, list, text. | Yes (on the full view's "Virtual components" channel: switch, number – slider or typing, with a unit –, text, list, button; those with a "label" view are read only; "Scripts": running on/off, among the settings; simulated: Shelly Pro 1PM, in "Simulation" a script can change a virtual switch) |
| SHELLY-24 | Input lock, LED mode (plug) | Settings. | Yes (locking the input on relays and covers; on the plug "LED ring" – power use, switching, off –, "LED night mode" and locking the button, on the device's channel; simulated: Shelly Plus 2PM, Shelly Plus Plug S) |
| SHELLY-25 | Circuit breaker (cb) | Switch, safety lock. | Yes (the switch on the card; the safety lock and the number of switchings are diagnostics; when locked the command stops with a "busy" error; simulated: Shelly Pro CB, in "Simulation" the lever by hand and the safety lock) |
| SHELLY-26 | Camera, Wall Display | Camera stream, display brightness, media player. | No (Wall Display: thermostat, relay, temperature, humidity, light: yes; the display's brightness and the camera's API are not in Shelly's documentation) |
| SHELLY-27 | Uptime and switching counter | Diagnostics. | Yes (per relay the number of times switched on and the time on, if the Shelly counts them; on the breaker the number of switchings) |
| SHELLY-28 | Channel names | The relays' own names. | Yes (the names given at pairing, otherwise Shelly's own component name) |
| SHELLY-29 | Relay extras | The time on above the threshold, the source of the switching, the overcurrent fault; the LED mode of the power strip (Power Strip Gen4). | Yes (simulated, not tried on a real device yet: Shelly Power Strip 4 Gen4 – "Above the threshold (total)", "Last switched by" (wall switch, remote command, cloud…), overcurrent among the faults too; the strip's "LED indicators" mode, night mode and a button lock per outlet) |
| SHELLY-30 | LED strip and RGBCCT | `ledstrip` (effects, palette, speed, background colour) and `rgbcct`. | Yes (simulated, not tried on a real device yet: Shelly LED strip controller, Shelly RGBCCT Bulb Gen3 – the strip's own animations and palettes read from the device, speed, intensity, background colour, direction, "Next animation"; only what the running animation knows can be set; RGBCCT: a colour or a white colour temperature) |
| SHELLY-31 | Scaled inputs | The scaled value of an analog input and a voltmeter; pulse counter (total, frequency). | Yes (simulated, not tried on a real device yet: Shelly Plus Uni – the converted value in the unit set on the device, the number and the frequency of the pulses, converted too) |
| SHELLY-32 | Meter extras | The Pro 3EM's neutral current; the Pro EM's energy totals (`em1data`). | Yes (simulated, not tried on a real device yet: Shelly Pro 3EM – "Neutral current", if the device measures it –, Shelly Pro EM – used and returned energy per meter) |
| SHELLY-33 | Sensor extras | Light level (dark / twilight / bright), external power present, the Flood Gen4's unplugged cable. | Yes (simulated, not tried on a real device yet: Shelly Flood Gen4 – "Sensor cable unplugged", "Alarm muted", "External power" –, Wall Display and Presence Gen4 – "Light level") |
| SHELLY-34 | Presence sensor (Presence Gen4) | Number of objects, zones occupied, presence. | Yes (simulated, not tried on a real device yet: Shelly Presence Gen4 – per zone the presence and the number of people and objects seen, with the zone's own name; in "Simulation" somebody comes in, everybody goes out) |
| SHELLY-35 | Firmware and diagnostics extras | Beta firmware, updating the BLU TRV and the LoRa module, BSSID, cloud connection, free storage. | Yes (simulated, not tried on a real device yet: beta firmware shown and can be installed, Wi-Fi access point (BSSID), cloud connection, free storage on the device's channel; the LoRa module's firmware and its update (Shelly Pro 1PM); the BLU TRV's firmware, its update, external temperature and, if its own control is off, setting the valve opening (BLU Gateway Gen3)) |
| SHELLY-36 | Roles of virtual components | Thermostats (ST-802, ST1820: frost protection, child lock, work mode, fan), charger (start, current limit), weather, water (flow, pressure, temperature), work state. | Yes (simulated, not tried on a real device yet: LinkedGo ST802 and ST1820 as thermostats – mode, target temperature, fan, humidity, frost protection, child lock –; car charger – start, current limit, state, the charge's energy and time, metering per phase –; water valve with a meter – flow, pressure, temperature, consumption –; irrigation controller – zones, sequence, average temperature, rain) |
| SHELLY-37 | Fan and scent diffuser | Shelly `fan` (speed, mode, boost, light and humidity level) and `cury` (slots, intensity, mode, level). | Yes (simulated, not tried on a real device yet: Shelly fan – on/off, speed, automatic and manual mode, boost, light and humidity level –; Shelly Cury – the two scents are separate channels: on/off, intensity, boost, what is left, the scent's name –, room, away, tilt faults) |
| SHELLY-38 | Infrared (IR) | Sending an IR code and raw receiving. | Yes (simulated, not tried on a real device yet: Shelly IR remote – the codes saved on the device as buttons, the remotes' signals as events (start an automation), the raw code last heard can be sent again; there is no field for typing in any raw code from elsewhere) |

Our own ideas: setting the state after a power cut from the UI (SHELLY-S1; done, 0.70.0: "After a power cut" on relays: off, on, previous, by the input); consumption in forints (SHELLY-S2).

## 3. Tuya, local (`drivers/tuya`)

HA: the official `tuya` integration works **through the cloud**. Sign-in with a QR code of the Smart Life / Tuya app, the commands go through
Tuya's servers, and the cloud sends the changes of state back (`cloud_push`); it does not work without internet. It
recognises the products by Tuya's category code (`cz` plug, `pc` power strip, `dj` lamp…), and supports almost every
category. It handles the data points by the **names** it gets from the cloud (`switch_1`, `cur_power`, `add_ele`,
`child_lock`). Local Tuya control without a cloud is in HA only with unofficial integrations installed separately
(LocalTuya, Tuya Local).

We talk to the device **locally**, over Tuya's local protocol (3.1–3.5); control does not need the cloud. This needs
the device's own local key: it has to be got once, from a file or from the Tuya cloud (TUYA-02);
unlike with Gree, it can't be asked for with a factory key. The local protocol sends the data points by **number** (1 = switch,
9 = countdown, 17 = energy, 18 = current, 19 = power, 20 = voltage on a usual plug); the numbers
can differ by product, so `models.json` assigns them to the features. So the rows of the table are based on HA's cloud
features, while with us they are carried out through the local DP numbers (HA's documentation does not list
the numbers).

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| TUYA-01 | Discovery | The plugs' UDP announcement. | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) – the window shows its own local key, and that has to be typed in |
| TUYA-02 | Local key | Importing the key from a file or from the cloud. | Yes (done on a real device; simulated too: the simulated Tuya cloud (Access ID / Secret in the adding step) gives the simulated devices' keys, and for the key file their Tuya id is shown; an added device that was paired again – and got a new key – takes the new one by itself from the keys fetched, from the add window's list too: "Keys from the Tuya cloud") |
| TUYA-03 | Protocol 3.1–3.5 | Local encryption. | Yes (done on a real device, 3.4/3.5 not tried on a real device; simulated 3.2–3.5: with the "Protocol" choice a plug put on the simulated network talks over the real local connection to a local mock server (encryption, a session key for 3.4/3.5); only tinytuya speaks 3.1, which can't be tried simulated) |
| TUYA-04 | On/off | Plug, relay. | Yes |
| TUYA-05 | Power, voltage, current | Metering plug. | Yes |
| TUYA-06 | Energy (kWh) | The meter's total (add_ele). | Yes (0.80.0: the meter's energy row, DP 17, Wh → kWh, as HA; simulated it grows with time; not tried on a real device) |
| TUYA-07 | Child lock | Switch. | Yes (0.80.0: "Child lock" setting, DP 41; simulated e2e; not tried on a real device) |
| TUYA-08 | Power-on state | On / off / last. | Yes (0.80.0: "Power-on state" off / on / as before the power cut, DP 38; it writes back in the device's own vocabulary (`power_on` / `1` / `on`); simulated e2e; not tried on a real device) |
| TUYA-09 | Indicator light mode | Off / state / position. | Yes (0.80.0: "Indicator light" – shows the state of the switch / lit when off / off, DP 40; not tried on a real device) |
| TUYA-10 | Countdown | Timed switching off. | Yes (0.80.0: "Countdown" in minutes (0–1440), the device counts in seconds, DP 9; it switches over when it ends; simulated too; not tried on a real device) |
| TUYA-11 | Power strip with several outlets, USB | Per channel. | Yes (0.80.0: "Tuya Wi-Fi power strip (generic)": recognised by the switch of the 2nd outlet, without a product key; outlets 1–4 with their own countdown (DP 1–4, 9–12), USB (DP 7), the whole strip's meter and settings; a missing outlet is left out; simulated app and Dev Tool e2e; not tried on a real device; USB has no countdown – nor in HA (only `switch_usb1…6`), and its DP number is uncertain) |
| TUYA-12 | Bulbs, LED controllers | Brightness, colour, colour temperature, effects. | Yes (0.80.0: "Tuya Wi-Fi light / LED controller" (v2, DP 20–26: on/off, brightness, colour, white shade 2700–6500 K, countdown; recognised by DP 20 without a category too) and "Tuya Wi-Fi light (older)" (v1, DP 1–5, from the `dj`/`dc`… category); in colour mode the brightness is part of the colour, as on the device; the app's own scenes (`scene`) are not offered, and HA does not offer them either; simulated app and Dev Tool e2e; not tried on a real device) |
| TUYA-13 | Sensors (thermometer, opening, motion, smoke) | | Yes (0.80.0: temperature and humidity meter (`wsdcg`), opening (`mcs`), motion (`pir`), smoke (`ywbj`), water leak (`sj`), each with its battery; from the category got when the key is fetched from the cloud; simulated with "Simulation" (opened, motion, smoke, water, warmer); battery Wi-Fi sensors sleep: since 0.83.0 the controller reads them locally when they wake (TUYA-17); for a water leak DP1 "1"/"2" and "alarm"/"normal" too, and the battery level (DP3) if it sends it; on a real device: the ZL-W-SJ-GW water sensor tried locally (TUYA-17: DP1 "alarm"/"normal", DP4 battery)) |
| TUYA-14 | Cover, thermostat, fan, humidifier, vacuum | Further categories. | Yes (0.80.0: curtain/cover motor (`cl`: open, close, stop, position, motor direction), thermostat (`wk`: on/off, target and measured temperature ×10, heating / programme, child lock), fan (`fs`: on/off, 6 speeds, mode, direction), humidifier (`jsq`: on/off, target and measured humidity), the vacuum already earlier (AENO RC2S); the DP numbers are Tuya's usual schemes, by NOTES.md to be checked on a real device) |
| TUYA-15 | Cloud mode | If there is no local key. | Yes (0.80.0: "Keep it for cloud access" on the "Keys from the Tuya cloud" form: the controller keeps the Access ID and the Secret (the browser never gets them back, the "Forget" button deletes them); then a device not seen locally (a sleeping battery sensor, one on another network) can be added with "Add through the cloud", and what does not answer locally is read and controlled by the controller through the cloud's "shadow" data, with the same DPs; if it appears locally too, it talks to it there; the cloud does not hide a wrong key; simulated: keeping and forgetting in e2e, reading and writing through the cloud in a unit test with a fake cloud; not tried with a real account) |
| TUYA-16 | Scenes from the app | The Tuya app's scenes. | Yes (0.80.0: with a kept account "Tuya app scenes" in the add list: every tap-to-run scene of the Smart Life / Tuya Smart app is a button (without confirmation), which can be pressed from an automation and a scene too ("A setting or a button"); the button's number comes from the scene's id, so it is the same after a restart; simulated app and Dev Tool e2e; not tried with a real account) |
| TUYA-17 | Sleeping battery sensors locally | Battery Wi-Fi sensors (water, smoke, opening, motion, thermometer) sleep, and wake only at an event and from time to time. | Yes (0.83.0: on waking they announce themselves (UDP 6667), and the controller then reads them locally at once (measured on the real ZL-W-SJ-GW: it accepts a local connection for about 11 s after the announcement), and takes over the announced protocol version (3.4); while it sleeps its last report is shown as "online", with the time of the report (for at most 25 hours), and nothing is sent to it on the network; with a kept cloud account it reads from the cloud while the sensor sleeps; after a restart (update) its last report is shown from the controller's disk (0.83.4), and one never read is tried every minute; simulated the sensor sleeps, and an event in "Simulation" or waking and reporting wakes it; app and Dev Tool e2e; tried on a real device (0.83.3, the ZL-W-SJ-GW water sensor on the Mac controller, without the cloud): water and drying up on waking, within a second on the UI; on waking it sends only the DP that changed, the rest (battery) stays from the previous report) |
| TUYA-18 | Smoke sensor (`ywbj`) in full, writing to a sleeping device | HA: smoke alarm, tamper, smoke density, battery level and state, muting (switch). | Yes, simulated (0.84.0): smoke (DP1), smoke density (DP2), tamper (DP4), alarm muted (DP16), fault (DP11, bits), the self-test's button (DP8) and result (DP9) – more than HA –, battery state (DP14) and level (DP15); "Mute the alarm" and "Self-test" wait while it sleeps (below the button: "Asleep: sent when it wakes"), go out at the next waking, and survive a restart of the controller; simulated: smoke, taking it off its holder and waking can be tried; app e2e (the waiting mute and sending it on waking). On a real device partly (0.84.1, the owner's DY-YG400A on the Mac controller): it can be reached only through the cloud, because it does not announce itself on the local network when it wakes (nor at a button press); by the cloud it has only smoke (DP1), tamper (DP4) and battery (DP15): muting and the self-test's button do not appear for it (on a sleeping sensor only the button of a DP the device has ever reported is shown), and a command waiting for it from before is deleted. The smoke alarm was not tried with real smoke |
| TUYA-19 | The sensor's log (like Smart Life's "Record") | The maker's app lists per device what it reported and when (e.g. "Tamper alarm off", "Normal"). In HA the logbook shows the changes of state. | Yes (0.85.0, for the sensors of every driver): the "Log" part of the Analytics tab: at a change of state (smoke, tamper, opening, a choice…), and for a sleeping sensor at every report (waking), even if nothing changed, together with the battery level; one row per waking; the controller stores it for 35 days. The time of a report of a Tuya sensor read through the cloud is the cloud's (when it reported there), not that of the reading. Tried simulated and with app e2e; to be looked at on the real DY-YG400A after 0.85.0 |
| TUYA-20 | Backlight | The backlight of a plug / switch (`switch_backlight`). | Yes, simulated (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): "Backlight" on a plug, a power strip, a wall switch, a curtain switch) |
| TUYA-21 | Overload threshold | The limit of the power warning (`warn_power`). | Yes, simulated (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): "Power warning threshold" in W, `warn_power1`) |
| TUYA-22 | Switches with many channels | Power strip with 6 outlets, wall switch with 5–22 buttons, with a countdown per channel. | Yes, simulated (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): power strip with 6 outlets (the 5th and 6th with a countdown); new model: "Tuya Wi-Fi wall switch (multi-gang)", at most 22 switches, with a countdown per channel) |
| TUYA-23 | Energy fed in, two-channel meters | `pro_add_ele`; the state, daily energy and reactive power of two-channel meters. | Partly (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): the energy fed back (`pro_add_ele`) is on the meter; the separate channels of two-channel meters (`cur_power1/2` etc.) are not there yet) |
| TUYA-24 | Lamp extras | The ceiling lamp's night light and "do not disturb" mode; the 2nd light; the solar lamp's energy saving mode and battery. | Yes, simulated (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): the ceiling lamp's night light and "do not disturb" mode, the second light (on/off, brightness); new model: "Tuya solar light" with an energy saving mode and a battery) |
| TUYA-25 | Thermometer extras | Probe temperature, light level, versions reporting on other DPs. | Yes, simulated (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): the versions reporting on other DPs (`va_temperature`, `va_humidity`, battery codes) by their code; external probe, light level) |
| TUYA-26 | Tamper signal | Tamper of opening, motion, water and thermometer sensors (`temper_alarm`). | Yes, simulated (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): opening, motion, water and thermometer sensors; "Simulation": taken off its holder) |
| TUYA-27 | Curtain extras | Motor with 2–3 curtains, morning / night mode, the time of the last movement, the curtain switch's backlight. | Yes, simulated (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): the 2nd and 3rd curtain on separate channels, morning / night mode, the time of the last movement, reversed direction (switch or selector), backlight) |
| TUYA-28 | Thermostat and radiator valve | Frost protection, temperature correction, the valve's state, battery; the radiator valve (`wkf`) with open window detection. | Yes, simulated (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): thermostat: frost protection, temperature correction, the valve's state, battery; new model: "Tuya radiator valve" (`wkf`) with open window detection, the window's state, child lock, frost protection, correction, battery; "Simulation": a window is opened) |
| TUYA-29 | Fan and humidifier in full | Fan: swing, timer, child lock, sound, ionizer, slat angle, lamp; humidifier: mode, level, sleep, sterilizing, mood light, timer, temperature, water level. | Partly (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): fan: rotation, vertical swing, ionizer, humidifying, oxygen, natural wind, sound, child lock, timer, temperature, the lamp on a separate channel; humidifier: the mode and strength of the mist, mood light, sleep, sterilizing, sound, timer, temperature. Missing: the fan's slat angle (`fan_vertical` / `fan_horizontal`) and the humidifier's water level (`level_current`): the words of their values are not known exactly) |
| TUYA-30 | Vacuum extras | Dust collection mode, resetting the map, muting the sound; the DPs of HA's package (tuya-device-handlers) for air conditioners, fans, humidifiers, vacuums. | Partly (2026-12-10, by the device's DP map (by code; without a map the old DPs stay): muting the sound and deleting the map are there; the DPs of `tuya-device-handlers` surveyed. Missing: the dust collection mode (`collection_mode`), because its words are not known: it may be the DP of the existing "Work mode") |
| TUYA-32 | Air conditioner (`kt`) | HA's Tuya air conditioner: on/off, mode, target temperature (°C, by its scale), measured temperature, fan speeds, vertical and horizontal swing, display, ionizer, eco, sleep, auxiliary heating, child lock, beep, humidity (measured, target), timer and time left, what it is doing now, the unit of temperature, fault codes. | Yes, simulated (2026-12-10: the panel of the Gree air conditioner; it reads and writes the DPs by the device's own DP map, got from the Tuya cloud with the key, so numbering that differs by maker is no problem either; without a map (a device found only locally) only on/off and the two temperatures, which are the same everywhere, with tenths of a degree recognised from the size; "Simulation": remote control, compressor fault). HA works from the cloud's specification in the same way. Missing: `windshake` (a direction enum) and the DP of a °F target temperature |
| TUYA-33 | Heater (`qn`) | HA's Tuya heater: on/off, target temperature, measured temperature, level, mode, eco, rotation, child lock, display, ionizer, timer, what it is doing, power, unit, fault codes. | Yes, simulated (2026-12-10: on the air conditioner's panel; by the device's DP map; "Simulation": it tips over – turns off, the fault in Hungarian) |
| TUYA-34 | Dehumidifier (`cs`) | HA's Tuya dehumidifier: on/off, target humidity (a number or its own steps), measured humidity and temperature, PM2.5, mode, fan, full water tank (from the fault bits), child lock, sleep, UV, drying heat, light, ionizer, defrosting, swing, timer, fault codes. | Yes, simulated (2026-12-10: by the device's DP map; "Simulation": the water tank fills up) |
| TUYA-35 | Air purifier (`kj`) | HA's Tuya air purifier: on/off, PM2.5, mode, fan speed (numbers or words), air quality, temperature, humidity, eCO2, TVOC (in its own unit), filter (% and days), total time and air cleaned, filter reset, ionizer, child lock, UV, humidifying, light, timer, fault codes. | Yes, simulated (2026-12-10: by the device's DP map; "Simulation": somebody cooks beside it – PM2.5 grows) |
| TUYA-31 | HA's other Tuya categories | Air purifier, dehumidifier, heater, lock, camera, kettle, meters etc.: listing them and deciding which is needed. | No (the ~85 categories listed with their DPs: `drivers/tuya/NOTES.md`, 2026-12-09; the decision is the owner's) |

Our own idea: Tuya models by category, from the category code got when the key is fetched (TUYA-S1).

## 4. Triones / LED BLE strip (`drivers/triones`)

HA: `led_ble` integration (Bluetooth, polling every 15 s). Source: the code of HA's `led_ble` and the `led-ble` library
(2026-11-29), as protocol knowledge. Since 0.61.0 the real controller reports the driver's whole channel model (before that only
the old state fields, so the white LED and the other new features were not visible). Checked on the owner's Mac controller:
the strip (model 0x15, firmware 6) reports with the whole feature set; trying all the features from the UI is
in progress.

Where it is on the UI: on the tile the switch, the brightness, the colour wheel and the quick colours (depending on the size); in the full
view also the **white LED** slider, the **animation** (chips), the **animation speed**; under Settings
→ Connection the protocol and the firmware.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| LEDBLE-01 | Discovery by name | LEDnet (except the LEDnetWF Wi-Fi plugs), BLE-LED, LEDBLE, Triones, LEDBlue, Dream~, QHM-, AP-, LD-0003, Trick-. | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) |
| LEDBLE-02 | Adding from the list | The strip found can be added with one click. | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) |
| LEDBLE-03 | GATT versions | Writing: FFD9, FFE9, FFD5, FFE5, FF01; notifying: FFD4, FFE4, FFD0, FFE0, FF02. | Yes |
| LEDBLE-04 | On/off | | Yes |
| LEDBLE-05 | RGB colour | | Yes |
| LEDBLE-06 | Brightness | For a colour the colour scaled, for white the level of the white LED. | Yes |
| LEDBLE-07 | White LED | The white channel on its own (white mode). | Yes |
| LEDBLE-08 | Built-in effects | 20 animations (rainbow, pulsing, flashing…). | Yes |
| LEDBLE-09 | Effects of the Dream family | 255 numbered effects on Dream controllers, with a command of their own. | Yes |
| LEDBLE-10 | Reading the real state | Polling and notifications: on/off, mode, colour, white, speed; the short on/off answer too. | Yes |
| LEDBLE-11 | Regular updates | The strip's state is updated in the background. | Yes |
| LEDBLE-12 | Showing that it can't be reached | | Yes |
| LEDBLE-13 | Model and firmware | The strip's own model number and firmware version in the settings. | Yes |
| LEDBLE-14 | Remote Bluetooth proxy | HA reaches the strip through an ESPHome Bluetooth proxy too (active connection), if its machine is far away. | Yes (2026-12-10, simulated: the ESPHome Bluetooth proxy can be added as a device of its own, see 9c.; a strip heard through it can be added and controlled through the Bluetooth proxy, without local Bluetooth too; Shelly's proxy is still no good for it, see SHELLY-19) |

What we have beyond HA: the speed of the effect can be set (not in HA; LEDBLE-S1).

Our own ideas: flashing to music and the microphone (LEDBLE-S2); the ELK-BLEDOM / duoCo strips (common according to the UX
test; in HA only with a separate, unofficial integration, LEDBLE-S3).

## 5. Android TV (`drivers/androidtv`)

HA: `androidtv_remote` integration (local push).

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| ATV-01 | Discovery | Automatic. | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) |
| ATV-02 | Pairing with a code | | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) – the pairing window shows the code seen "on the screen" |
| ATV-03 | On/off | | Yes |
| ATV-04 | Volume, mute | | Yes |
| ATV-05 | Current app | | Yes |
| ATV-06 | Starting an app | Any app by its id. | Yes (by package name, beyond the 4 quick buttons) |
| ATV-07 | Deep links | URL (YouTube, Netflix, Plex…). | Yes |
| ATV-08 | Changing channel | Channel number. | Yes |
| ATV-09 | Remote buttons | D-pad, back, home, menu, media, numbers, coloured buttons… | Yes |
| ATV-10 | Long press | | Yes (held for half a second) |
| ATV-11 | Text input | Text into the focused field. | Yes |
| ATV-12 | Own list of apps | App id → name, icon. | Yes (edited by the admin, seen by everybody) |
| ATV-13 | Full set of keys | Every Android TV key code. | Yes (305 codes: the common ones as buttons, any of them from the searchable "Any key" list, with its code and a short explanation, or typed in freely) |
| ATV-14 | Assistant button | | Yes |
| ATV-15 | Waking over Cast | | Yes (done on a real device; simulated too: with deep standby in "Simulation" the TV is offline, and the widget's switch still turns it on: it wakes over Cast) |
| ATV-16 | Playback control | Play/pause with buttons. | Yes |
| ATV-17 | Device data from the TV | Maker, model, software version from the configure answer of the remote connection (HA: device data). | Yes (2026-12-10, simulated: from the TV's remote_configure message the maker, the model and the version of the remote service as diagnostics; the model is the device's model name) |
| ATV-18 | Repeated key press | `remote.send_command` `num_repeats` and `delay_secs` (e.g. volume ten times). | Yes (2026-12-10, simulated: an action in automations and scenes that presses a key several times: key, how many times (1–50), pause between presses (0–10 s); a new one stops the one still running) |
| ATV-19 | Pairing again on the same device | HA's reauth flow, if the TV forgot the controller's certificate. | Yes (2026-12-10, simulated and in the controller's test: the warning's button leads to the settings, where the "Pair again" card asks the TV for a code, and with the new certificate the same device connects again; its name, automations and history stay) |
| ATV-20 | ADB connection | HA's older `androidtv` integration: screenshot, ADB commands, more exact playback state, list of sources (needs developer mode on the TV). | No (another protocol; survey of 2026-12-09) |

Our own idea: joining the Android TV and the Cast into one device (ATV-S1, M11).

## 6. Google Cast (`drivers/cast`)

HA: `cast` integration (local).

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| CAST-01 | Discovery | mDNS. | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) |
| CAST-02 | Play, pause, stop, next, previous, seek | | Yes |
| CAST-03 | Volume, mute | | Yes |
| CAST-04 | On/off (waking the TV) | | Yes |
| CAST-05 | What is playing (title, artist, album, picture, position) | | Yes |
| CAST-06 | Playing a URL | Sound, picture, video. | Yes |
| CAST-07 | Speaker group, the members' volume | | Yes |
| CAST-08 | Own sounds (doorbell, alarm) | | Yes |
| CAST-09 | Playing in a scene or automation | | Yes |
| CAST-10 | Push updates | | Yes |
| CAST-11 | Apps: YouTube, Plex, BBC, Supla… | App-specific playback. | No |
| CAST-12 | Browsing media | | No |
| CAST-13 | Reading aloud (TTS) | HA's `tts.speak`: the text as a sound file on the speaker. | Yes (2026-12-13, simulated: the "Announcement" field of the full view, the "Announcement" playback of automations and scenes, the `say:<text>` address of the AI's `play_media`; in the central's voice (the Piper voices add-on, on a Mac without it the machine's own voice), served to the speaker by the controller; not tried on a real speaker yet) |
| CAST-14 | Casting a dashboard | A view of the UI on the Chromecast. | No |
| CAST-15 | Known addresses, allowed devices | Discovery on another subnet. | No |
| CAST-16 | Playback with metadata | Own title and picture for the playback. | Yes (2026-12-10, simulated: the "Picture" field of the full view, the picture address argument in automations; the `image` argument of `play_media` can be left out, those saved earlier stay valid) |
| CAST-17 | The TV's input signal (HDMI-CEC) | HA shows the Chromecast as off if the TV is not on its input (CEC `isActiveInput` is false); HA's `ignore_cec` option turns this off for TVs that signal it wrongly. (The survey's description – "don't switch the TV's input" – was not exact: by the source of pychromecast and HA the option only changes how the state is read.) | Yes (2026-12-10, simulated: the "Ignore the TV's input (HDMI-CEC)" setting of the Chromecast (TV), kept by the controller) |
| CAST-18 | A group member shows the group's playback | If a group is playing, HA shows at the member speaker too what is playing (the group's media). | Yes (2026-12-10, simulated: if the member itself is not playing it shows its group's media, its playback commands go to the group, its volume is its own; the group and the member should be on the same controller) |

Our own ideas: local TTS without a cloud (CAST-S1: CAST-13 does this already, Piper runs locally on the central); the Nest Hub's pictures (CAST-S2).

## 7. Philips Hue (`drivers/hue`)

HA: `hue` integration (local push, V2 bridge).

Everything can be tried simulated: on the simulated Hue Bridge there are 4 lamps (a colour one with effects, a gradient strip, a
white one, one with brightness only), 2 rooms and a zone with scenes and a smart scene, a motion sensor (temperature,
light), a dimmer switch, a Tap dial, a Secure contact sensor, two Hue automations, an entertainment area; on the
"Simulation" panel: motion, getting warmer, getting dark, button presses, turning the dial, a door opening, tamper, a low battery,
a Zigbee outage, a scene started in the Hue app, entertainment starting.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| HUE-01 | Discovery, pairing with the button | | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) – the bridge's button is pressed by the "Press the bridge's button (simulated)" button of the add window |
| HUE-02 | Push updates | Event stream. | Yes |
| HUE-03 | On/off, brightness | | Yes |
| HUE-04 | Colour, colour temperature | | Yes |
| HUE-05 | Names per lamp | | Yes |
| HUE-06 | Transition | | Yes ("Transition" slider per lamp and room, 0–60 s; lamp and room commands and recalling scenes take this long; it stays until the controller restarts) |
| HUE-07 | Flashing (identify) | | Yes ("Identify (blink)" = HA's short flash; "Slow flashing" = HA's long flash, on a lamp and a room) |
| HUE-08 | Effects (candle, fire, sparkle…) | Timed effects too. | Yes (the lamp's own effects, with speed (effects_v2); sunrise, sunset (30 minutes); "Steady colour" stops it) |
| HUE-09 | Gradient lamps | Colour per point. | Yes, at HA's level (the whole colour of the gradient lamp, its effects; per point: HUE-21) |
| HUE-10 | Rooms and zones | Group lamp. | Yes (channel 1000 + group number: on/off, brightness, colour, colour temperature by its members) |
| HUE-11 | Scenes | Activating, dynamic mode, smart scenes. | Yes (a "Scene" list per room: the scenes, those that can be started dynamically too in a "(dynamic)" version, the smart scenes; the running scene is shown; overriding speed/brightness by scene: HUE-S2) |
| HUE-12 | Motion sensors | And their on/off switch. | Yes (channel 2000 + sensor number; "Motion detection on") |
| HUE-13 | Temperature, light sensor | | Yes (lux; both can be turned on and off) |
| HUE-14 | Contact sensor, tamper | | Yes (Secure contact sensor; tamper as diagnostics) |
| HUE-15 | Buttons, dimmers, Tap (events) | Start automations. | Yes (an event per button: pressed, held, short / long press, end; the Tap dial's dial right/left; counted, a "Button press" automation can start from it) |
| HUE-16 | Battery level | | Yes (battery level and a low battery signal) |
| HUE-17 | Zigbee reachability | | Yes ("Connected (Zigbee)" per device) |
| HUE-18 | Entertainment area | | Yes, at HA's level (whether it is active; it can't be started in HA either) |
| HUE-19 | Bridge firmware | | Yes (the firmware of the bridge and every device, the bridge's update state; Hue's automations can be turned on/off, as in HA) |
| HUE-20 | V1 bridge | Old bridge, with polling. | No (the round bridge, not updated since 2020; it would need a separate, polling connection) |
| HUE-21 | Gradient lamp per point | HA gives every point of the gradient lamp as a hidden "Segment n" lamp (colour and transition). | Yes (2026-12-10, simulated: every point is a separate "Gradient point" channel with its own colour; the lamp's "Gradient mode" setting: continuous, mirrored, random points, segments) |
| HUE-22 | A room's motion and light level | `grouped_motion`, `grouped_light_level` per room / zone, if there is more than one sensor in it. | Yes (2026-12-10, simulated: motion and light level on the room's / zone's channel) |
| HUE-23 | MotionAware | `security_area_motion` / `convenience_area_motion`: motion detection from the lamps, per zone. | Yes (2026-12-10, simulated: a "MotionAware" channel per area, with two motion sensors: the everyday and the security one) |
| HUE-24 | A scene with speed and brightness | `hue.activate_scene` `scene_customization`: `speed` 0–100, `brightness` 1–255. | Yes (2026-12-10, simulated: the room's "Scene brightness" and "Dynamic scene speed" settings, sent when the scene is started) |
| HUE-25 | Details of the Zigbee connection | `zigbee_connectivity`: connected, none, connection fault, one-way only. | Yes (2026-12-10: "Zigbee link" diagnostics: connected, no connection, connection fault, one-way only) |
| HUE-26 | Ignoring the connection | HA's option: for chosen devices don't show it when the bridge says they can't be reached (e.g. a lamp switched at the wall). | Yes, by design: with us the Zigbee state is only diagnostics, it does not make the lamp unreachable (only reaching the bridge counts) |

Our own ideas: a gradient lamp's colour per point (HUE-S1: done, HUE-21); starting a scene with its own speed and brightness (HA
`hue.activate_scene`, HUE-S2: done, HUE-24); keeping "Transition" after the controller restarts (HUE-S3).

## 8. Ecowitt weather station (`drivers/ecowitt`)

HA: `ecowitt` integration (the gateway sends the data to HA, local push). We ask the gateway's local API,
without any setting up.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| ECO-01 | Outdoor and indoor temperature, humidity | | Yes |
| ECO-02 | Air pressure | | Yes |
| ECO-03 | Wind: speed, gust, direction | | Yes |
| ECO-04 | Rain rate, daily total | | Yes |
| ECO-05 | Weekly, monthly, yearly rain | | Yes, simulated (2026-12-10: weekly, monthly, yearly rain (`0x11`, `0x12`, `0x13`)) |
| ECO-06 | Solar radiation (W/m²), UV index | | Yes |
| ECO-07 | Light level (lux) | | Yes, simulated (2026-12-10: light level in lux from the solar radiation (`0x15`; the maker's factor: 1 W/m² = 126.7 lx; with the Klux and Kfc settings too)) |
| ECO-08 | Dew point | Computed. | Yes, simulated (2026-12-10: dew point (`0x03`)) |
| ECO-09 | PM2.5, PM10, CO2 | | Yes |
| ECO-10 | PM1, PM4 | | Yes, simulated (2026-12-10: PM1, PM4 on the air quality meter (WH46, `co2` list `PM1`, `PM4`)) |
| ECO-11 | Soil moisture | | Yes |
| ECO-12 | Soil temperature | | Yes (2026-12-10: the soil / water thermometer is the WN34 (`ch_temp`), ECO-17; the WH51 soil moisture meter sends no temperature) |
| ECO-13 | Lightning: number, distance | | Yes |
| ECO-14 | Leak | | Yes |
| ECO-15 | Whether it is raining now | Binary. | Yes, simulated (2026-12-10: "Raining now" from the piezo rain gauge (`srain_piezo`); the traditional rain gauge has no such signal) |
| ECO-16 | Battery level and signal per sensor | | Yes |
| ECO-17 | Channel temperature and humidity meters | WN31, WN34. | Yes |
| ECO-18 | Units (°F, mph, inHg) | | Yes |
| ECO-19 | Leaf wetness | WN35 sensor, per channel (HA: sensor). | Yes, simulated (2026-12-10: leaf wetness (`ch_leaf`, WN35), per channel; new catalog class: `sensor:leaf_wetness`) |
| ECO-20 | Feels like, heat index, wind chill | Computed values (HA: feels like, heat index, windchill). | Partly (2026-12-10: feels like (`3`), apparent temperature (`4`), VPD (`5`), black globe and WBGT temperature (`0xA1`, `0xA2`) are there; a separate heat index and wind chill are not in the gateway's local API) |
| ECO-21 | The day's strongest gust | `0x19` (HA: max daily gust). | Yes, simulated (2026-12-10: the day's strongest gust (`0x19`)) |
| ECO-22 | Rain: event, 24 hours, total | `0x0D`, `0x7C`, `0x14` (HA: rain event, 24h, total). | Yes, simulated (2026-12-10: event (`0x0D`), 24 hours (`0x7C`), total (`0x14`)) |
| ECO-23 | 24-hour averages, AQI | The 24-hour average of PM2.5, PM10, CO2, the air quality index (HA: sensors). | Yes, simulated (2026-12-10: the 24-hour averages of the PM2.5 meters and the WH45/46 (`PM25_24H`, `PM10_24H`, `CO2_24H`) and the air quality index of PM2.5 (`PM25_RealAQI`)) |
| ECO-24 | Piezo rain gauge (WS90) | The `piezoRain` list: rate, event, daily…yearly, the capacitor's voltage. | Partly (2026-12-10: the piezo rain gauge on its own channel: raining now, rate, event, daily, 24 hours, weekly, monthly, yearly, total (`piezoRain`); the capacitor's voltage is not known in the local API) |
| ECO-25 | Absolute air pressure | `abs` (beside the relative one). | Yes, simulated (2026-12-10: absolute air pressure (`wh25` `abs`)) |
| ECO-26 | The time of the last lightning | WH57: when the last lightning was (HA: timestamp sensor). | Yes, simulated (2026-12-10: the time of the last lightning (`lightning` `timestamp`, a Unix time turned into local time; in another form as it comes)) |

## 9. 4moms mamaRoo baby swing (`drivers/mamaroo`)

**HA: none.** Home Assistant has no official mamaRoo integration. A community (unofficial, installed from HACS)
integration exists only for the newer UPPAbaby mamaRoo5 (`WStameris4/ha-uppababy-mamaroo`, October 2026,
early state); for the 4moms mamaRoo 4 there is only an ESPHome configuration (it needs a separate ESP32) and a Python
example from 2020. So the measure here is the feature set of the swing's own app and the community integration, not HA.

**Protocol (tried 2026-11-29, on the owner's 4moms mamaRoo 4, `devtool/python/mamaroo_probe.py`):**
Bluetooth LE, locally, without a cloud or an account. Bluetooth name `Blimp1.0`, service `622d0100-…`, a single
characteristic (`622d0101-…`: write and notify). The mamaRoo 4 **needs no pairing or bonding**, and the connection
does not break. Command: `43 <field> <value>`; the swing sends its state by itself every second (`53 …`, 13 bytes).
Every command below ran twice in a row without a fault; an invalid value (e.g. sound track 7) is ignored without an error
signal, so every command has to be checked from the swing's own report. The mamaRoo5
(UPPAbaby) speaks the same protocol, but asks for pairing, a handshake and Bluetooth bonding.

Where it is on the UI (`packages/baby-swing`, with icons): **small card** – the state (e.g. swinging, motion 5),
the off button and the start/stop button; **large card** (the default size) – the same, and under "Motion" and "Speed"
the row of icons of the motion programmes and the speed; there is no medium size. **Full view** – a large state label, the time left until the built-in
stop, start/stop and on/off, motion, speed, timer, sound, sound track, volume, and the
safety notice. Starting needs a second tap (the button pulses with a ring inside, a bubble says "Tap again
to start"), stopping is one tap. The motion programmes and sound tracks get numbers (Motion 1–5,
Sound 1–6, with an icon showing the number): the owner's decision (2026-11-30), because it is not certain that the
order is the same on every swing; we give them no names.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| MAMAROO-01 | Discovery | Bluetooth advertisement: the service id (the address changes from time to time). | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) |
| MAMAROO-02 | Connection | mamaRoo 4: without pairing; mamaRoo5: pairing (a long press of the music button) and bonding. | Yes (done on a real device; simulated too: after "Simulated device" → "Onto the simulated network" it is in the "Visible now" list, and adding it goes through the driver's own pairing) (mamaRoo 4) |
| MAMAROO-03 | On/off | It turns on from standby too (`43 01`). | Yes |
| MAMAROO-04 | Motion on/off | `43 02`; when stopping it slows down for 3–5 s. | Yes (starting with a confirmation, stopping with one tap) |
| MAMAROO-05 | Motion programme | 5 programmes (`43 04 1–5`), can be changed while moving too. | Yes (numbered icons: Motion 1–5) |
| MAMAROO-06 | Speed | 1–5 (`43 06`), before and during the motion too. | Yes (icons) |
| MAMAROO-07 | Sound on/off | `43 03`. | Yes |
| MAMAROO-08 | Sound track | 6 tracks (`43 05 1–6`). | Yes (numbered icons: Sound 1–6; on purpose they get no names) |
| MAMAROO-09 | Volume | 1–5 (`43 07`); 1–4 on the mamaRoo5. | Yes (icons) |
| MAMAROO-10 | Automatic switch-off | The time left until the built-in 4-hour stop (reading). | Yes (in the full view) |
| MAMAROO-11 | Live state | A report every second: a change made on the panel is seen at once too. | Yes (done on a real device; simulated too: the "Simulation" part of the simulated device's full view triggers it) – the panel's buttons (on, motion, faster, next motion, sound) |
| MAMAROO-12 | Timer | Stopping in N minutes (`43 0A`), for the present swinging; the next start begins with 4 hours again. | Yes (proved live: it stopped by itself after 1 minute) |
| MAMAROO-13 | Panel lock | `43 0B`; not tried yet on the mamaRoo 4 (there is no such byte in its state). | – (the mamaRoo 4 does not report it; to be checked whether it has one) |
| MAMAROO-14 | mamaRoo5 (UPPAbaby) | Pairing, handshake, programmes (presets), panel lock in the state. | No (only the mamaRoo 4 is supported) |

**Safety rule (MAMAROO-B1, our own, not a technical limit):** an automation **may not switch the swing on, nor
start its motion** (not even if the swing is on already but stands still). Everything else can be automated when
the swing is already running: motion programme, speed, sound on/off, sound track, volume, and stopping and switching off. The
typical use: the baby lies in it, the swing is already running, and an automation varies the music or the motion programme.

The UI says so too, so that it does not look like something missing:
- in the automation editor the swing's switch is "If running" / off: the settings of "If running" are carried out only
  if the swing is already running; there is no starting the motion, only "Stop the motion". Above them, with a shield icon, it says that for
  safety automations may not switch the swing on or start its motion, that this is on purpose, and that
  everything else can be automated when the swing is already running.
- the same notice is in the swing's full view;
- the central refuses such an automation too (it is not only hidden by the UI): on saving `swing_start_not_allowed`,
  at the run, if the swing is not running, `swing_not_running` ("the swing is not running (for safety an automation never starts
  it)") – and then nothing is sent to it.

By hand it can be started from the UI (with a confirmation); stopping is always there for everybody.

Our own ideas: music on the swing's AUX input from a controller's (e.g. a Pi's) sound output, with a cable (MAMAROO-S1); working out
the still unknown `44 …` messages that come during motion (motor or motion data; MAMAROO-S2); an "end of putting to sleep"
automation: it slowly turns the sound down, then stops the motion (MAMAROO-S3).

## 9b. iTag key finder – Blow KL01 and its clones (`drivers/itag`)

**HA: no built-in integration.** Presence (whether it is in range) comes from HA's general Bluetooth trackers
(`bluetooth_le_tracker`, `private_ble_device`), the button and the beeping from a community (HACS) integration; in
ESPHome the button can be reached through an ESP32. The measure here is all of these together, in one device (details:
`drivers/itag/NOTES.md`).

**Protocol (standard Bluetooth services, not tried yet on the owner's KL01):** without pairing, bonding
or a key. Button: `FFE0/FFE1` notification, only on a live connection; beeping now: Immediate Alert `1802/2A06`
(0 silent, 1 low, 2 loud); beeping when the connection breaks: Link Loss `1803/2A06` (has to be written again at every
connection); battery: `180F/2A19` (not on every one). The Bluetooth names in the manifest are the usual ones (`iTAG*`, `KL01*`,
`Blow*`…); `python -m drivers.itag find` tells the KL01's real name.

Where it is on the UI: a medium card (with the shared capability widgets): beep switch, in range, the last press of the
button; in the full view also the "Beep when carried out of range" setting, the battery and the
signal strength.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| ITAG-01 | Discovery | Bluetooth advertisement by its name, can be added with one click. | Yes (simulated too); not tried on a real KL01 yet |
| ITAG-02 | Button | One press and a double press (two within 0.6 s) as an event, an automation can start from it. | Yes (simulated: pressing the button in "Simulation"); 0.78.0: with the shared event names (`single_push`, `double_push`), labelled in the automations) |
| ITAG-03 | Beeping (finding it) | Switch; it stops by itself after 30 s. As an automation action too ("Beep"). | Yes (0.78.0: from an automation too; it stops in the Dev Tool as well) |
| ITAG-04 | In range | A state, not a fault: a key taken away = "Out of range", an automation can react to it. | Yes (simulated: it is taken out of range; 0.78.0: automation condition "In range" – "Goes out of range") |
| ITAG-05 | Beeping when it is taken away | No / low / loud (Link Loss); "No" by default. | Yes |
| ITAG-06 | Battery | Percentage, if the key finder gives it. | Yes (diagnostics) |
| ITAG-07 | Signal strength | When it was last found (dBm). | Yes (diagnostics) |
| ITAG-08 | Grace time before leaving | The `consider_home` setting of HA's `bluetooth_le_tracker` (180 s by default): a short loss of connection does not count as leaving. | Yes (2026-12-10, simulated: a setting for the wait before "Out of range", 0–600 s, HA's by default: 180 s; kept by the controller; at the end of the wait the tile changes by itself) |

Our own ideas: a "Did you forget your key?" automation template (the door opens, the key stays in range;
ITAG-S1); a double press of the button to find the phone (a notification with a sound; ITAG-S2).

## 9c. ESPHome Bluetooth proxy (`drivers/esphome_proxy`) – 2026-12-10

**HA:** the `esphome` integration reaches a Bluetooth proxy on ESPHome's native API (aioesphomeapi), and the `bluetooth`
integration uses it through `bleak-esphome` like a remote Bluetooth adapter: the proxy's advertisements go into the
discovery, and the Bluetooth integrations (e.g. `led_ble`) open an active connection through it. Source:
ESPHome's `api.proto`, the code of aioesphomeapi and bleak-esphome (2026-12-10), as protocol knowledge. Why it is
needed: the LED strip (LEDBLE-14) may be far from the controller's machine; an ESP32 for about 5 € near it is enough. It has
not run on a real proxy yet: the Noise handshake was tried on the official test vectors, the whole way on a simulated proxy (over a socket too).

Where it is on the UI: the proxy is a device of its own: on the tile the free Bluetooth connections and the number of devices
heard, in the full view the ESPHome version, the board and whether the connection is encrypted. A LED strip heard through it
is in the list of "Connect a device" with the mark that it comes through the Bluetooth proxy (with its name), and can be added with one
click in the same way as one heard on the controller's own Bluetooth.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| EBP-01 | Discovery | mDNS (`_esphomelib._tcp`); adding by address too. | Yes (real: with mDNS; simulated from "add a simulated device") |
| EBP-02 | Encrypted API | Noise_NNpsk0_25519_ChaChaPoly_SHA256 with the API key of the ESPHome configuration; a proxy without encryption too. With a wrong key it asks for the key. | Yes (checked with the official Noise test vectors and the simulated proxy) |
| EBP-03 | Active connection through the proxy | Connecting (V3, without a cache), services, writing with and without an answer, notifications by writing the CCCD descriptor. | Yes (the Triones strip's own Bluetooth code runs on it, unchanged) |
| EBP-04 | Advertisements into the discovery | The proxy's raw advertisements (the name from the AD); a new device appears at once. | Yes |
| EBP-05 | The best proxy | If several proxies hear it, the one with the strongest signal carries the connection. | Yes |
| EBP-06 | Free connections | The proxy's free and total Bluetooth connections. | Yes |
| EBP-07 | Reconnecting | A broken API connection is built again at the next reading; the ping keeps it alive. | Yes |
| EBP-08 | Bluetooth pairing (bonding) through the proxy | HA's `pair` / `unpair` calls. | No (our Bluetooth devices don't need it; if a new one does, it will come) |
| EBP-09 | Cached connection | `CONNECT_V3_WITH_CACHE`: the client keeps the list of services, connecting is faster. | No (it always connects without a cache: half a second slower) |
| EBP-10 | iTag and mamaRoo through the proxy | The other Bluetooth drivers use it too. | No (for now the Triones strip; the other two keep a lasting connection, and have to be looked at separately) |
| EBP-11 | Scanning mode | Setting active / passive scanning (`FEATURE_STATE_AND_MODE`). | No |

Our own idea: the list of the Bluetooth devices heard, with their signal strength, in the proxy's full view (EBP-S1; today it is in the
diagnostics).

## 10. Robot vacuums – first device: AENO RC2S (Tuya, local) – survey, 2026-11-30

**How it is built:** every robot vacuum gets a shared `vacuum` capability in the catalog (start, pause, stop,
home, suction, state, mode…) and a shared UI (card, full view, automations) – whatever the brand.
The AENO RC2S will be a model of the existing Tuya driver (`models.json`: its product type and data points); another
Tuya vacuum is only one more model row. Another platform (e.g. Roborock / Xiaomi) gets a driver of its own, with the same
capability and UI.

**Exploring it (2026-11-30, `devtool/python/aeno_probe.py`):** the RC2S announces itself on the local network as a Tuya device
(UDP, protocol 3.3, product type `v0pgfrtfjohuyd4a`), and its local Tuya port (6668) is open: it can be controlled locally.
So the AENO app is a white label Tuya app. In the "Found" list it is shown as "Unknown Tuya device" (its
product type is not in the model table yet). What is missing: the local key (from the Tuya account, by linking the AENO account
with a Tuya IoT project – without pairing again; if the AENO app does not allow this, pairing it into the Smart Life app), then
mapping the data points.

The device (the owner's, can be tested): AENO RC2S (ARC0002S white; the RC3S / ARC0003S is the same in black). By the data of the
maker and the shops: laser (LDS/LiDAR) navigation, a map and virtual rooms, 2500 Pa suction, 0.6 l
dust container, 350 ml water tank with a mop cloth, about 130 minutes of running time, control with the **AENO** app (Tuya based, see
above).

- **Tuya based** (proved by exploring it): the existing local Tuya driver is extended with the data points of the "sd" (robot
  vacuum) category. The local key can be fetched from the Tuya cloud (TUYA-02) – if the AENO app can't be
  linked with the Tuya / Smart Life app, getting the key is the hard point. The numbers of the data points differ
  by device (on other vacuums e.g. `power_go` DP 1 or 2, `direction_control` DP 3 or 4, `suction` DP 14): the
  exact list comes from the device's own specification (Tuya IoT: Device Specification), and `models.json` assigns them
  to the features.

HA: the `vacuum` entity (StateVacuumEntity) and – for a Tuya device – the extra entities of the `tuya` integration's "sd"
category (select, number, switch, sensor, button; there is no binary sensor). HA handles the Tuya vacuum through the cloud;
we do it locally. Source: HA's vacuum documentation (actions, triggers, conditions, VacuumEntityFeature) and the code of the tuya
integration (DPCodes in const.py, select/number/switch/sensor/button.py), as protocol knowledge.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| VAC-01 | Start | `vacuum.start` (Tuya: `power_go`). | No (done simulated – the "AENO RC2S robot vacuum" simulated model –; checking the local key and the data points on the real RC2S is still to do) – ▶ on the card |
| VAC-02 | Pause | `vacuum.pause` (Tuya: `pause`). | No (done simulated – the "AENO RC2S robot vacuum" simulated model –; checking the local key and the data points on the real RC2S is still to do) – ⏸ on the card, while cleaning; then "Continue" |
| VAC-03 | Stop | `vacuum.stop`. | No (done simulated – the "AENO RC2S robot vacuum" simulated model –; checking the local key and the data points on the real RC2S is still to do) – ■ on the card |
| VAC-04 | Back to the dock | `vacuum.return_to_base` (Tuya: `switch_charge`). | No (done simulated – the "AENO RC2S robot vacuum" simulated model –; checking the local key and the data points on the real RC2S is still to do) – ⌂ on the card; docked after a few seconds |
| VAC-05 | Spot cleaning | `vacuum.clean_spot` (Tuya: `mode` spot/spiral, if the model has it). | No (the RC2S can't do it: there is no spot cleaning among its modes – smart, zone, pose, select_room –, and sending it to a point needs a map coordinate; the button does not appear for it) |
| VAC-06 | Finding it | `vacuum.locate`: the vacuum makes a sound (Tuya: `seek`). | No (done simulated – the "AENO RC2S robot vacuum" simulated model –; checking the local key and the data points on the real RC2S is still to do) – a button for finding it in the full view |
| VAC-07 | Suction | `vacuum.set_fan_speed` from the model's own list (Tuya: `suction`, e.g. gentle/normal/strong). | No (done simulated – the "AENO RC2S robot vacuum" simulated model –; checking the local key and the data points on the real RC2S is still to do) – suction in the full view |
| VAC-08 | State | Cleaning, docked, idle, paused, returning, fault (`cleaning`, `docked`, `idle`, `paused`, `returning`, `error`; Tuya: `status`). | No (done simulated – the "AENO RC2S robot vacuum" simulated model –; checking the local key and the data points on the real RC2S is still to do) – in words on the card (cleaning, docked, idle, paused, going to the dock, fault + fault code) |
| VAC-09 | Battery | A separate sensor (in HA no longer part of the entity; Tuya: `electricity_left`). | No (done simulated – the "AENO RC2S robot vacuum" simulated model –; checking the local key and the data points on the real RC2S is still to do) – a battery sensor in the full view |
| VAC-10 | Sending a command | `vacuum.send_command`: a raw command (Tuya: writing a data point). | No |
| VAC-11 | Cleaning rooms / areas | `vacuum.clean_area`: cleaning the rooms (segments) assigned to HA areas (on machines with a map and a laser). | No |
| VAC-12 | Map | Whether there is a map (in HA only information, with no action). | No |
| VAC-13 | Automation triggers and conditions | Started, paused, ran into a fault, got back to the dock, started again; as a condition: cleaning, docked, paused, faulty, returning. | Yes (0.80.0: in the "Device value" condition the vacuum's "Status" (cleaning, docked, idle, paused, returning, fault) "is" / "is not", for at least N minutes; its fault as text, its battery as a number; start, pause, stop, dock as automation actions; simulated; not tried on a real RC2S) |
| VAC-14 | Cleaning mode | Tuya "sd" select `mode` (e.g. auto, along the edges, spiral, random). | No (done simulated; of the RC2S's modes only auto can be set with a button – the zone, the point and the rooms need a map, see VAC-11) |
| VAC-15 | Amount of water (mopping) | Tuya select `cistern`. | Yes (simulated and in the RC2S's model table: "Water level" off / low / medium / high; beside it "Work mode": vacuum only / mop only / both, "Mop attached", "Y-pattern mopping") |
| VAC-16 | Dust collection mode | Tuya select `collection_mode` (emptying at the dock, if there is one). | No |
| VAC-17 | Volume | Tuya number `volume_set`. | Yes (simulated and in the RC2S's model table: "Volume", "Voice language") |
| VAC-18 | Do not disturb | Tuya switch `switch_disturb`. | Yes (simulated and in the RC2S's model table: "Do not disturb"; its period (DP 33, in bytes) not yet) |
| VAC-19 | Muting the voice prompts | Tuya switch `voice_switch`. | No |
| VAC-20 | Current cleaning | Area cleaned and time (Tuya: `clean_area`, `clean_time`). | Yes (simulated and in the RC2S's model table: the last cleaning's time and area) |
| VAC-21 | Totals | Total area, time, number of cleanings (Tuya: `total_clean_area`, `total_clean_time`, `total_clean_count`). | Yes (simulated and in the RC2S's model table: total area, number of cleanings, total time) |
| VAC-22 | Wearing parts | Life left of the side brush, main brush, filter, mop cloth (Tuya: `edge_brush`, `roll_brush`, `filter`, `duster_cloth`). | Yes (simulated and in the RC2S's model table: side brush, roller brush, filter, mop – as a percentage, rounded down, and in hours left; the device sends the minutes used, and it agrees with Smart Life) |
| VAC-23 | Resetting the wearing parts | Buttons after replacing them (Tuya: `reset_edge_brush`, `reset_roll_brush`, `reset_filter`, `reset_duster_cloth`). | Yes (simulated and in the RC2S's model table: a reset button for each) |
| VAC-24 | Resetting the map | Tuya button `reset_map`. | No |
| VAC-25 | Manual control | Tuya `direction_control` (DP 12): forward, left, right, stop. Not in HA. | Yes (simulated and in the RC2S's model table: "Remote control" channel) |
| VAC-26 | Stronger suction on carpets, going on after charging, settings per room | Tuya `auto_boost` (45), `break_clean` (27), `customize_mode_switch` (39). | Yes (simulated and in the RC2S's model table) |
| VAC-27 | Firmware | Tuya `device_info` (DP 34, base64 JSON; the MAC and the module's id are not shown). | Yes (as diagnostics) |
| VAC-28 | Rooms locally (the frames of DP 15) | The list of rooms with names (0x25), cleaning rooms (0x14), renaming (0x24), joining (0x1e); the list comes only on a change. | No (the recording proved the formats; together with the decision on the map) |

Our own ideas: manual steering with arrows in the full view (VAC-S1; Tuya `direction_control` – not in HA);
the fault code in Hungarian, with a notification (VAC-S2; Tuya fault data point); a "clean when everybody has left" scene by
presence (VAC-S3); a warning when a wearing part is near its end (VAC-S4).

Done (0.72.0): the shared `vacuum` capability (catalog), the vacuum UI (card: state in words, ▶/⏸, ■, ⌂,
spot cleaning; full view: finding it, suction, mode, battery), in the Tuya driver the RC2S's model row with the
data points of Tuya's standard LiDAR vacuum (1 start/stop, 2 pause, 3 to the dock, 4 mode, 5 state, 8
battery, 9 suction, 11 finding it, 28 faults – **proved with the real device's data model (Tuya IoT "Query Things Data Model"), 2026-11-30**), a real
Tuya vacuum goes the way of the channel model on the controller (not as a plug), and appears in the "Found" list as "AENO RC2S
robot vacuum"; a simulated model with "Simulation" (its own button, it gets stuck, put on the dock by hand) and
e2e smoke.

On the real device (2026-11-30): the local key is there (Tuya IoT project), the device is of the "device22" kind – it answers the
plain state request with "json obj data unvalid", and its data points have to be asked for by name (CONTROL_NEW); the connection
recognises this, and asks for the data points in the model row. Still to do: adding it and trying it from the UI.

## 11. TP-Link Tapo / Kasa (`drivers/tapo`) – 2026-12-03

**Scope:** plugs (P100/P105, P110/P115, P110M/KP125M), power strips (P300, P304M), wall switches (S500/S505) and
dimmers (S500D/S505D), bulbs (L510/L520, L530/L535), LED strips (L920/L930), and the old Kasa
plugs (HS100/HS103/HS105/KP105, HS110/KP115), power strip (HS300), switches (HS200/HS210, HS220) and bulbs
(KL125/KL130); every other Tapo/Kasa device with the "other" row, by what it reports. **2026-12-04 (0.80.0):** the P400M/P410M
outdoor plug and the H100/H200 hub with its sensors (T110 opening, T100 motion, T300 water leak, T310/T315 temperature and
humidity meter, S200B button), rows TAPO-28…36. **2026-12-05 (0.82.0):** the KE100 radiator thermostat head as the hub's
child, rows TAPO-37…40; the H200 hub's own (HTTPS) protocol, TAPO-41; the robot vacuums (RV30 Max,
RV20 Max Plus, RV10), TAPO-42…49; the cameras (C2xx with rotation, C4xx with a battery), TAPO-50…55. **Not part of this
round** (a separate item in point 12): the doorbells (nobody reads the event of the ring locally yet), the KS240 fan switch and the free effects of the KL430 strip.

**Protocol (survey: HA's `tplink` integration and openHAB's `tapocontrol` binding, as protocol knowledge):** Tapo and
newer Kasa speak "smart" JSON (by `component_nego`, read in one `multipleRequest`), over KLAP
(v2: sha1s of the TP-Link account, v1: its md5s) or the older AES "securePassthrough"; old Kasa speaks "iot" JSON,
with XOR on TCP port 9999 (or over KLAP). Discovery is by broadcast on UDP 20002 (with an RSA key) and 9999. Details:
`drivers/tapo/NOTES.md`.

HA: the `tplink` integration's entities for these devices (switch, light, sensor, binary_sensor, number, select,
button) and its setup flow (discovery, account, authenticating again), and its diagnostics.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| TAPO-01 | On/off | Plug, wall switch (`switch` entity). | Yes (a switch on the card; simulated on every model) |
| TAPO-02 | The outlets of a power strip | A separate switch per outlet, with its own name (`control_child`, `child_ids` on the old ones). | Yes (a channel per outlet, their names from the device; P300, P304M, HS300) |
| TAPO-03 | Brightness | Bulb, strip, dimmer (`light`). | Yes (live too, during a drag) |
| TAPO-04 | Colour | Hue and saturation (`hs`). | Yes (colour wheel and colour buttons; L530, L920, KL130) |
| TAPO-05 | Colour temperature | In the bulb's own range. | Yes (L530: 2500–6500 K, KL130: 2500–9000 K) |
| TAPO-06 | Light effects | The strip's effects (`effect_list`; on the old KL430 `sequence_effect` / `random_effect`). | Yes (8 effects of our own – sequence and random, as HA's two services – with speed and switching off; the name of a built-in effect started from the maker's app is shown, and it can be stopped from here; simulated: an effect started from the maker's app) |
| TAPO-07 | Light presets | `light_preset` (the device's saved colours and brightness). | Yes (can be chosen in the full view; the one that fits now is marked) |
| TAPO-08 | Gradual on and off, transition | `smooth_transition_on/off` (Tapo), the old dimmer's ramp, the old bulb's transition. | Yes (time of fading in and out; on the old bulb "Transition", sent with every change) |
| TAPO-09 | Current power | `current_consumption`. | Yes (W on the card; per outlet on a power strip) |
| TAPO-10 | Today's and this month's consumption | `consumption_today`, `consumption_this_month`. | Yes (kWh, in the full view) |
| TAPO-11 | Total consumption, voltage, current | `consumption_total`, `voltage`, `current` (where it measures them). | Yes (P110M/KP125M, P304M, the meters of the old Kasas) |
| TAPO-12 | On since | `on_since`. | Yes (how long it has been on) |
| TAPO-13 | Auto-off | `auto_off_enabled`, `auto_off_minutes`, `auto_off_at`. | Yes (on/off, minutes, "Turns off in"; on a plug, a strip's outlet, a wall switch, a dimmer) |
| TAPO-14 | Overload protection | `power_protection_threshold`, `overloaded`. | Yes (on/off, the limit in watts, "Overloaded" signal; simulated: an overload) |
| TAPO-15 | Overheating | `overheated`. | Yes (simulated: overheating) |
| TAPO-16 | Indicator light | `led`. | Yes |
| TAPO-17 | Child lock | `child_lock`. | Yes (where there is one, e.g. P100) |
| TAPO-18 | Automatic firmware update | `auto_update_enabled`; the firmware's version. | Yes (switch; the firmware and hardware version in the diagnostics and the settings) |
| TAPO-19 | Wi-Fi signal | `rssi`, `signal_level`, `ssid`. | Yes |
| TAPO-20 | Cloud connection | `cloud_connection`. | Yes (simulated: the cloud connection breaks) |
| TAPO-21 | The device's clock | `device_time`. | Yes |
| TAPO-22 | Restart | `reboot` button. | Yes (with a confirmation) |
| TAPO-23 | Discovery | HA looks for it on the network (UDP, DHCP). | Yes (UDP 20002 for Tapo, 9999 for old Kasa, every 30 s; "Visible now" list; can be added by address too) |
| TAPO-24 | Adding with the account | The TP-Link account's email address and password; the factory (unbound) accounts. | Yes (if the device asks for it, the UI asks for the email address and the password; KLAP v2/v1, AES, XOR by itself; the controller stores it and does not show it) |
| TAPO-25 | New password (authenticating again) | HA's reauth flow, if the account's password has changed. | Yes (the card shows it; "Replace the account" in the device's settings; simulated: the TP-Link account's password was changed) |
| TAPO-26 | Diagnostics | Can be downloaded, without secrets. | Yes (the account is never in it) |
| TAPO-27 | Automations | Switching and brightness as actions; state and power as conditions; in HA the services of every entity (number, select, switch, button) can be called. | Yes (on/off and brightness actions, by tag per outlet too; the "A setting or a button" action: any of its settings – LED, timer, protection, preset, transition, effect – and the restart; condition: any outlet's on/off state, brightness, power, energy, every reading and state – 0.80.0) |
| TAPO-28 | Outdoor plug (P400M/P410M) | The P410M with one outlet, the P400M with two, with metering (Matter too). | Yes (its own model row: on/off, power, today's/monthly/total consumption, voltage, current, auto-off, indicator light; the P400M's two outlets by channel like the power strips', each with its own meter – since 0.82.0 a simulated model of its own, "Tapo P400M outdoor plug, two sockets"; both in simulated app and Dev Tool e2e; not tried on a real device) |
| TAPO-29 | Hub and its sensors | The H100/H200 gives its radio sensors with `get_child_device_list`, each can be reached with `control_child` (HA: the hub and every sensor is a separate device). | Yes (the hub is one device, every sensor a channel of its own with its name, always with the same number; one paired later appears by itself; simulated with all five kinds) |
| TAPO-30 | The hub's siren | `alarm` switch, `alarm_sound`, `alarm_volume`, `alarm_duration` (HA: siren entity with the sounds). | Yes (siren switch, sound from the hub's own list, volume from mute to loud, duration 1–300 s, "Siren started by"; simulated it also goes off by itself at a leak) |
| TAPO-31 | Contact sensor (T110) | `is_open`. | Yes (open / closed; simulated: the door is opened / closed) |
| TAPO-32 | Motion sensor (T100) | `motion_detected`. | Yes (motion / "No motion"; simulated) |
| TAPO-33 | Water leak sensor (T300) | `water_alert`, the state of the leak, its own alarm. | Yes ("Leak!" / "Dry", its state (dry, water, drying), whether its alarm sounds; simulated) |
| TAPO-34 | Temperature and humidity meter (T310/T315) | `temperature`, `humidity`, `temperature_warning`, `humidity_warning`, the display's unit. | Yes (temperature, humidity, how far it is outside the comfortable range, the display's °C / °F can be chosen – with us always in °C; simulated: it gets warmer) |
| TAPO-35 | Smart button (S200B/S200D) | The button's presses and turns (the device's event log, `get_trigger_logs`). | Yes (single and double press, turning left / right as events, as automation triggers; a press from before the controller started does not trigger; simulated; not in HA, we have more here) |
| TAPO-36 | The state of the sensors | `battery_low`, `rssi`, `signal_level`, `report_interval`, whether it can be reached. | Yes (low battery, signal strength, reporting time, "Reachable by the hub", firmware in the full view, in quiet rows; simulated: the contact sensor's battery runs down) |
| TAPO-37 | Radiator thermostat head (KE100) | The hub's child (`subg.trv`): `target_temp`, `current_temp`, the `min_control_temp`/`max_control_temp` limit, `frost_protection_on` (HA: climate heating / off, the target and measured temperature). | Yes (climate with Off / Heating modes – "Off" is the head's frost protection –, target temperature in steps of 0.5 °C within the head's limits, the measured temperature; a new target switches to heating, as in the app; simulated: the room warms up at the radiator) |
| TAPO-38 | The valve's state | `trv_states` (`heating`, `progress_calibration`) (HA: what the thermostat is doing now). | Yes ("Valve": idle, heating, calibrating, frost protection only – in a diagnostics row; simulated: the valve is calibrating / ready) |
| TAPO-39 | Temperature correction | `temp_offset` −10…+10 °C (HA: number entity). | Yes (as a setting in the full view) |
| TAPO-40 | Child lock, battery | `child_protection`, `battery_percentage` (HA: switch and battery sensor). | Yes (child lock switch – the head's buttons don't work –, the battery's charge in %, low battery and signal strength as on the other sensors) |
| TAPO-41 | The H200 hub (HTTPS) | The H200 does not speak the H100's protocol: HTTPS (443), two-step sign-in (cnonce, the password's sha256/md5 hash, `stok`), AES-encrypted `securePassthrough` with `Seq` and `Tapo_tag` headers, "cam" JSON (`getDeviceInfo`, `getSirenConfig`/`setSirenStatus`, `getLedStatus`, `getChildDeviceList`), the sensors with `controlChild` (HA: python-kasa `SslAesTransport` + `SmartCamProtocol`). | Yes (0.82.0: its own model "Tapo H200 hub"; the same sensors and siren as on the H100; the volume's scale of 1–10 is mapped to low/medium/loud, there is no mute; there is no restart (nor in HA); the older firmware's md5, unencrypted session too; simulated app and Dev Tool e2e, the real connection tested with an HTTPS mock server; not tried on a real device) |
| TAPO-42 | Robot vacuum: cleaning | `setSwitchClean`, `setRobotPause`, `setSwitchCharge`, the state and fault from `getVacStatus` (HA: vacuum start / pause / return_home, state). | Yes (0.82.0: Start, Pause, Continue (from a pause it does not begin a new one), To the dock – on the way home Pause stops it there –, the activity (cleaning, paused, going home, on the dock, idle, fault) and the fault's text in Hungarian (a stuck brush, trapped, the dust container taken out …); simulated: starting / stopping with the vacuum's button, finishing and returning, the side brush getting stuck) |
| TAPO-43 | Suction, cleaning passes, carpet | `setCleanAttr` {`suction` 1–5, `clean_number` 1–3}, `setCarpetClean` (HA: fan speed, number, switch). | Yes (suction: quiet, normal, turbo, max, ultra; 1–3 cleaning passes; stronger suction on carpets) |
| TAPO-44 | Mop | `getMopState`, `setCleanAttr` {`cistern` 0–3} (HA: binary sensor, select). | Yes (mop attached; water level off / low / medium / high on the card too; simulated: the mop is taken off / put back) |
| TAPO-45 | Dust collection station (Plus) | `setSwitchDustCollection`, `getDustCollectionInfo` / `setDustCollectionInfo` (HA: button, switch, select). | Yes (a button for emptying the dust container; automatic emptying off / smart / light / balanced / maximum; only on the Plus model) |
| TAPO-46 | Wearing parts | `getConsumablesInfo` (minutes), `resetConsumablesTime` (HA: a sensor and a reset button per part). | Yes (roller brush 400 h, side brush 200 h, filter 200 h, sensors 30 h, charging contacts 30 h: in % and in hours left, reset with a confirmation) |
| TAPO-47 | Cleaning data | `getCleanInfo` (the present one: area, time, progress), `getCleanRecords` (last and total), `getAreaUnit` (HA: sensors). | Yes (present area / time / progress, the last cleaning's time, area and date, total area, time, number; in m², converted on a machine measuring in ft² or ping) |
| TAPO-48 | Speaker, child lock, battery | `playSelectAudio` {`seek_me`}, `getVolume` / `setVolume`, `getChildLockInfo` / `setChildLockInfo`, `getBatteryInfo` (HA: locate, number, switch, battery). | Yes (finding it by sound, volume 0–100%, child lock, battery) |
| TAPO-49 | Transport | KLAP over HTTPS on port 4433 (newer firmware), on the older one sign-in with the email + the password's md5, token (python-kasa `SslTransport`). | Yes (both, tested with a real HTTPS mock server; firmware with TPAP (e.g. RV20 Max Plus 1.3.0) can't be controlled locally by anybody – the model's help says so; not tried on a real device) |
| TAPO-50 | Camera: picture and video | RTSP `stream1` / `stream2` (port 554) with the camera account (Tapo app → Advanced settings → Camera account; not the TP-Link account). The picture is cut from the video (PyAV) (HA: camera entity, ffmpeg). | Yes (0.82.0: the camera account on a new card of the settings, tried on the camera; picture on the tile, live video and recording through the controller's gateway; if the account is refused the settings say so) |
| TAPO-51 | Privacy mode | `getLensMaskConfig` / `setLensMaskConfig` (HA: "privacy mode" switch). | Yes (from the tile and the full view; simulated: put into privacy mode in the app) |
| TAPO-52 | Detections | `getDetectionConfig` (motion) and `get/set…Config` of person, pet, vehicle, barking, meowing, glass breaking, baby crying, tamper and line crossing detection (HA: switches). | Yes (motion detection is the camera's switch, the others setting switches, those the camera has) |
| TAPO-53 | Events with a picture | `getLastAlarmInfo` (`last_alarm_time`, `last_alarm_type`) at every reading (HA: last alert sensor). | Yes (a new time → a motion event, the picture kept at most every 30 s; the controller's event clip too; simulated: it detects motion) |
| TAPO-54 | Rotation and positions | `do` → `motor.move` (`x_coord`, `y_coord`), `getPresetConfig`, `motorMoveToPreset`, `addMotorPostion`, `deletePreset` (HA: pan/tilt buttons, preset select). | Yes (steps from the large tile, going to a position, saving and deleting in the full view; the camera does not say where it stands) |
| TAPO-55 | Siren, LED, battery, restart | `getSirenConfig/Status/TypeList`, `setSirenStatus/Config`, `getLedStatus/setLedStatus`, `basic_info.battery_percent`, `rebootDevice` (HA: siren, switch, battery, button). | Yes (the siren shares its code with the H200's) |
| TAPO-56 | Fan and lamp wall switch (Kasa KS240) | `Module.Fan`: on/off, speed 1–4, `fan_sleep_mode`; beside it the lamp's brightness (HA: fan, switch, light). | No (we have no such model; survey of 2026-12-09) |
| TAPO-57 | Switches with a motion sensor (Kasa ES20M, KS200M/KS220M) | `pir_enabled`, the motion, the ambient light (`ambient_light`) (HA: switch, binary sensor, sensor). | No (we have no such model; survey of 2026-12-09) |
| TAPO-58 | Pairing a sensor with the hub | The hub's `pair` / `unpair` button: adding and removing a new radio sensor (HA: button). | Yes (2026-12-10, simulated, H100 and H200: "Pair new sensors" among the hub's own settings, with the state of the pairing; "Remove from the hub" per sensor, with a confirmation) |
| TAPO-59 | The camera's rotation step | `pan_step`, `tilt_step` (HA: number, in degrees). | Yes (2026-12-10, simulated: "Pan step", "Tilt step" in degrees, 30° and 10° by default; the arrows and the keys rotate this much) |
| TAPO-60 | The time of the last leak | `water_alert_timestamp` (T300) (HA: sensor). | Yes (2026-12-10, simulated: "Last leak" in the T300's diagnostics) |
| TAPO-61 | HA's further models | Tapo L900/L630, S505D, KP303/KP400/EP40, KS205/KS225, further cameras (C100, C200, C220, C520WS) and the D230 doorbell; HA handles them by the shared modules. | Partly (the "other" model row understands the shared modules; there is no simulated model and e2e of their own; survey of 2026-12-09) |

Our own ideas: giving the account once is enough, the next device goes in without a question (TAPO-S1, done); a
new password given in one place is taken over by the other devices bound to the same account (TAPO-S2, done).

On a real device: not yet (no Tapo or Kasa device at hand); the protocol is proved by the mock's local server (KLAP v2 and v1,
AES, XOR) and the recorded answers of the other projects.

## 12. ONVIF cameras and video doorbells (`drivers/onvif`) – 2026-12-04

**Scope (v1, "Camera – starting feature set"):** every ONVIF Profile S/T camera and doorbell (Reolink, Hikvision, Dahua,
TP-Link Tapo and VIGI, Amcrest, Axis…) on the local network: picture, events, pan/tilt/zoom with presets, the
infrared light and the wiper, restart, clock; since 0.82.0, with the controller's own pure Python stream gateway
(`drivers/_core/rtsp.py`, `video.py`, `streams.py`, without a downloaded dependency), also live video, recording, Cast playback and
two-way sound. Plans:
"Camera device brainstorming" and "Camera – starting feature set and the way to extend it" (claude.ai documents, in Hungarian).

HA: the shared `camera` entity (state, on/off, motion detection on/off, `snapshot`, `record`, `play_stream`, picture proxy,
MJPEG, HLS/WebRTC with go2rtc, `orientation` and `preload_stream` settings) and the `onvif` integration (WS-Discovery,
user/password, H.264 profiles only, `onvif.ptz` service, PullPoint/webhook events, IR lamp, wiper,
autofocus switches, restart and set time buttons, diagnostics). Details: `drivers/onvif/NOTES.md`.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| ONVIF-01 | Discovery | WS-Discovery (HA looks for it with this too). | Yes (a Probe to the 239.255.255.250:3702 group every 30 s; "Visible now" list; can be added by address too; simulated with "Onto the simulated network") |
| ONVIF-02 | Adding with the camera's account | User name and password; wrong password; new password (reauth). | Yes (the UI asks for the user name and the password; WS-Security password digest, adjusted to the camera's clock; "Replace the account"; simulated: the camera's password was changed) |
| ONVIF-03 | Profiles | HA adds it only with an H.264 profile. | Yes (the largest and the smallest H.264 profile are the main and the sub stream, shown in the full view; without H.264 the H.265 ones: live video works there where the browser decodes H.265, elsewhere a picture every second with an explanation; simulated: the camera sends only H.265) |
| ONVIF-04 | Snapshot | `camera_image`, `snapshot`, picture proxy with a short-lived token. | Yes (on the tile, only while it is visible; saving a photo; the picture comes from the controller, the central does not store it; API v1: `…/camera/snapshot`) |
| ONVIF-05 | Live picture | HLS / WebRTC (go2rtc), MJPEG proxy. | Yes (real video in the full view: the controller reads the camera's H.264 stream over RTSP (TCP), packs it into fragmented MP4 without transcoding, the central passes it on, the browser plays it with MSE; it reads a camera once, however many viewers there are; where the browser can't do it, a picture refreshed every second) |
| ONVIF-06 | Turning on and off | `turn_on` / `turn_off`. | Yes (kept by the controller: when off there is no picture and no event picture; in scenes and automations too) |
| ONVIF-07 | Motion detection on/off | `enable/disable_motion_detection`. | Yes (the controller filters the detections; tamper, the input and a storage fault still come) |
| ONVIF-08 | Events | Motion, human shape, vehicle, animal, sound, tamper, digital input, storage fault (`binary_sensor`, `event`). | Yes (PullPoint, by the camera's topics, at once: a request waiting on a separate thread, which the camera answers at the moment of the event; as automation triggers; simulated: visitor, car, sound, covering, input, storage fault) |
| ONVIF-09 | Ringing | The visitor event of a video doorbell. | Yes (a `doorbell` event on the doorbell model; simulated: the doorbell is pressed) |
| ONVIF-10 | Pan, tilt, zoom | `onvif.ptz`: continuous, relative, absolute movement, speed, stopping. | Yes (step by step on the UI, so that it can't be left moving; the driver knows all three modes) |
| ONVIF-11 | Presets | `GotoPreset`. | Yes (chips on the large tile and in the full view; saving with a name and deleting too – not in HA) |
| ONVIF-12 | Home position | `GotoHomePosition`. | Yes (where the camera can do it) |
| ONVIF-13 | Infrared light, wiper | Auxiliary commands (`tt:IRLamp`, `tt:Wiper`). | Yes (if the camera's PTZ node offers them; in the settings of the full view) |
| ONVIF-14 | Autofocus | A switch of the `imaging` service. | Yes (where the camera's picture settings offer it: an "Autofocus" switch in the full view, in scenes and automations too) |
| ONVIF-15 | Restart, setting the clock | `reboot`, `set_system_date_and_time` buttons. | Yes (the restart with a confirmation) |
| ONVIF-16 | Rotating and mirroring the picture | `orientation` setting. | Yes (0/90/180/270°, mirroring; on the tile and in the full view) |
| ONVIF-17 | Preloading the stream | `preload_stream`. | Yes (a preload setting per camera: the controller keeps the stream open, the live picture starts at once, and a recording has something from before) |
| ONVIF-18 | Reduced picture | `camera_image(width, height)`. | Yes (the tile asks for a picture of its own width; for a small request the picture of the camera's sub profile comes; `…/camera/snapshot?width=`) |
| ONVIF-19 | Recording | `record` (length, looking back). | Yes (a `record` action with a length and looking back – the seconds before the start too, from the ring buffer –, with a button on the UI, from an automation too; MP4 on the controller, at most 30 / 600 MB; listed in the full view, can be played back and deleted) |
| ONVIF-20 | Playing it on a media player | `play_stream`. | Yes (from a menu of the full view on any Cast device: the controller gives HLS (fMP4) at a short-lived address for this camera only) |
| ONVIF-21 | Two-way sound | A preview feature (WebRTC). | Yes (while the "Speak" button is held, the browser's microphone goes as μ-law sound over the ONVIF backchannel to the camera's speaker; where the camera has no speaker the button is not shown) |
| ONVIF-22 | Event pictures | The Nest integration's local store of event pictures. | Yes (the picture of the last 50 events on the controller, for at most 7 days and up to 20 MB; in the full view, can be enlarged) |
| ONVIF-23 | Diagnostics | Can be downloaded, without secrets. | Yes (the account and the serial number are never in it) |
| ONVIF-24 | Automations | Events start them; on/off, motion detection, PTZ as a service. | Yes (events start them; on/off, privacy, motion detection, recording, picture, PTZ movement and preset as actions; the camera's picture at the run can be attached to the notification – it is seen at the bell, the email mentions it) |
| ONVIF-25 | Continuous and event recording, timeline | Not in HA (Frigate/NVRs can do it). | Yes (the setting for recording on the controller: off / at an event (5 s before it, 10 s after the last event, at most 2 minutes) / continuously (pieces of a minute cut at a key frame, without a gap); the kind of the recording (manual, event – with the events –, continuous) and keeping it (the limits don't delete it); limits by kind; in the full view the picture itself changes from live to the recording and back; below it a timeline that can be zoomed (24 hours / 6 hours / 1 hour / 10 minutes, paged earlier and later), dragging or clicking plays from there, previous/next event, ±10 s, ½–8× speed, keeping and downloading; with several lenses the lenses play together by one clock; the list of events and recordings: cards with a small picture (the clip's first frame), kind, time, length, a mark for new ones, filters (kinds of event, manual, kept, only the new ones), the same event of the lenses is one card; the recording comes from the controller in parts, with Range, so it starts at once; simulated: demo recordings (made up: the continuous pieces of the last hour, the day's clips, one kept, two from yesterday); on a phone the timeline is horizontal (a vertical timeline beside the event list: not yet)) |
| ONVIF-26 | The camera's own recordings (SD card, NVR) | Not in HA (ONVIF Profile G). | Yes (the range of the camera's storage is a blue band on the timeline; clicking on it plays from there: RTSP replay through the controller's gateway, separately per viewer; simulated: the last 3 days on the SD card, the clock in the picture is the time of the recording) |
| ONVIF-27 | Mirroring clips to another controller | Not in HA. | Yes (a copy of event and manual recordings goes to another controller of the house – by default to the central's machine, can be chosen or turned off per camera –, so they are still there after losing the camera's controller; a mark in the list shows that there is a copy, and without the original that it is a copy and on which controller; keeping follows it, deleting by hand deletes everywhere) |
| ONVIF-28 | The camera's state events | HA's event parsers: state of the relay output, processor load, time of the last restart / reset / clock sync / backup, state of the recording job (binary sensor, sensor). | Yes (simulated: in the diagnostics, only what the camera reports among its topics; one per relay output, by `GetRelayOutputs`; the "Initialized" state at subscribing counts too) |

Our own ideas: a privacy mode for every camera, even if the camera can't do it (ONVIF-S1, done); viewing the
picture in the event log, every 10 minutes per user and camera (ONVIF-S2, done).

On a real device: not yet (no ONVIF camera at hand); the protocol is proved by the mock's local server (SOAP over HTTP, WS-Security,
a picture with Basic authentication) and local RTSP server (Digest authentication, H.264 over RTP, sound backchannel).

## 13. Air conditioners and dehumidifiers of the Midea family (`drivers/midea`) – 2026-12-07

**Scope:** air conditioners (0xAC) and dehumidifiers (0xA1) with Midea's Wi-Fi module – Midea, Comfee, Ariston, Toshiba
Lifestyle, Electrolux and other brands – on the local network. Measure: HA's `midea` integration and the community `midea_ac`
(msmart-ng) together; as protocol knowledge, without copying code. Details: `drivers/midea/NOTES.md`.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| MIDEA-01 | Discovery | A UDP question to ports 6445 and 20086; from the answer the unit's id, type and protocol version. | Yes (in the "Visible now" list; can be added by address too; simulated with "Onto the simulated network") |
| MIDEA-02 | V2 and V3 protocol | The older (V2) unit without a key, the newer (V3, 8370) with a token and key handshake. | Yes (both; the session is renewed every 11 hours; wrong key: "auth_failed" and asking for a new account) |
| MIDEA-03 | Key from the cloud, once | The V3 unit's token and key from the maker's cloud (MSmartHome), with the user's own account. | Yes (only when adding it, email + password; after that without the cloud; "Replace the account" in the settings; we use no built-in factory account) |
| MIDEA-04 | On/off, mode, target temperature | Auto, cooling, drying, heating, fan; 16–30 °C by half degrees. | Yes (on the tile and in the full view; the capability list leaves out what the unit can't do) |
| MIDEA-05 | Fan | Speeds (low…high, auto) and a custom speed (%). | Yes (five speeds + auto in the climate view; percentage in the settings) |
| MIDEA-06 | Louvres | Vertical and horizontal swing, fixed angles (five positions). | Yes (swing and angle in one choice, in both directions) |
| MIDEA-07 | Presets | Eco, turbo, sleep, frost protection (8 °C), comfort, iECO. | Yes |
| MIDEA-08 | Display, ionizer | The indoor unit's display, the ionizer (health mode). | Yes |
| MIDEA-09 | Auxiliary heating | Off / auxiliary heating / auxiliary heating only. | Yes |
| MIDEA-10 | Air flow (Breeze) | Away, mild, breezeless; the direction of the flow turned away; stepped air flow. | Yes |
| MIDEA-11 | Fresh air, quick cooling | Fresh air speeds, Flash cool. | Yes |
| MIDEA-12 | Power limit | The compressor's limit (no limit…level 1). | Yes |
| MIDEA-13 | Smart eye, self-cleaning, quiet outdoor unit | Presence sensor, self-cleaning, the outdoor unit's quiet mode. | Yes |
| MIDEA-14 | Follow me | The remote control / the controller tells the room's temperature. | Yes (on/off, and sending the room temperature) |
| MIDEA-15 | Beep, °F on the display | The unit's beep at a command; Fahrenheit on the display. | Yes |
| MIDEA-16 | Readings | Indoor and outdoor temperature, humidity, power, energy (total and per run). | Yes (updated every minute) |
| MIDEA-17 | Filter | Filter cleaning signal and resetting it. | Yes (simulated: the filter gets dirty) |
| MIDEA-18 | Fault code, comfort index (PMV) | The unit's fault code, the PMV value. | Yes (simulated: it reports a fault code (E5)) |
| MIDEA-19 | Diagnostics | Compressor (frequency, current, voltage), heat exchangers, discharge pipe, fan speeds, defrosting, pump, louvre angles. | Yes (in the state of the full view; what the unit does not answer is left out) |
| MIDEA-20 | Dehumidifier: on/off, target humidity, mode | 35–85 %; set, continuous, clothes drying, shoe drying… | Yes |
| MIDEA-21 | Dehumidifier: fan, water tank | Speed; the tank's level and full signal; water level setting; pump. | Yes (simulated: the water tank fills up, and is emptied) |
| MIDEA-22 | Dehumidifier: child lock, ionizer, swing, beep |  | Yes |
| MIDEA-23 | Automation and scene | Every settable feature from an automation and in a scene. | Yes (from the channel model) |
| MIDEA-24 | Multi-stage air purifier | Where the unit knows more than two purifier modes (`midea_ac`'s selector). | No, and it can't be made exactly either (2026-12-10): `midea_ac`'s selector refers to a `PurifierMode` enum that is neither in msmart-ng's main branch nor in the 2026.11.1 release it pins; in the protocol the purifier is an on/off bit (C0 / 40 payload[9] 0x20, the B5 0x021E capability only says whether there is one). We can do this (on/off). If a source shows the stages, it has to be taken up again |
| MIDEA-25 | Further readings | The compressor's power and temperature, the evaporator's and condenser's temperature, the temperature of the outgoing and incoming water (in HA core, if the unit gives them). | Yes (check of 2026-12-10: by midea-local and msmart the air conditioner gives these for the 41 21 01 4x group requests, and the driver reads them already: compressor power = group 7 (W), compressor (discharge side) temperature, evaporator and condenser temperature = group 1; all of them are diagnostics values. The incoming and outgoing water temperature is in neither library for an air conditioner: HA's list is for other Midea devices) |
| MIDEA-26 | The pump is running | A signal that the pump works (HA: `water_pump_running`). | Yes (check of 2026-12-10: `water_pump_running` is that of the air conditioner's condensate pump, bit 4 of byte 8 of group 2; the driver reads it already. For the dehumidifier midea-local knows only the pump's switch and whether there is one (byte 9, bits 3 and 4), not a running state; both are there) |

On a real device: not yet (no Midea unit at hand); the protocol is proved by the mock's local server (V2 and V3 handshake, TCP and
UDP) and local cloud (signed requests).

## 14. P1 smart meters (`drivers/p1`) – 2026-12-07

**Scope:** electricity meters with a P1 (DSMR) port and their national versions, among them the smart meters of E.ON Hungária, with the
gas, water and heat meters connected to them. Measure: HA's `dsmr` integration (as protocol knowledge). Details:
`drivers/p1/NOTES.md`.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| P1-01 | Connection | A serial cable on the controller's USB port (`/dev/ttyUSB0`, `COM3`), or a serial–network reader (`host:port`). | Yes (adding by address; the field's help shows what to type; simulated: "Simulated device" and "Onto the simulated network") |
| P1-02 | Versions | DSMR 2.2/3, 4, 5, 5B (Belgian), 5L and MSn (Luxembourg, encrypted too), 5S (Swedish), EasyMeter Q3D, E.ON Hungária (5EONHU), Sagemcom T210-D-R. | Yes (all 10; recognised from the first telegram, the user does not have to choose; each as a simulated model too) |
| P1-03 | Serial speed, check | 115200 8N1 / 7E1, 9600 7E1; CRC16 from version 4. | Yes (by trying; a telegram with a wrong CRC is dropped) |
| P1-04 | Encrypted meters | AES-128-GCM, with the meter's key (Luxembourg, Austria). | Yes (a field for the decryption key when adding; can be changed in the device settings; wrong key: a fault is shown) |
| P1-05 | Power | Power used and returned, net; per phase too. | Yes (on the tile in the meter view; per phase on channels L1–L3) |
| P1-06 | Energy by tariff | Energy used and returned, tariffs 1–4 and total (the Swedish/Belgian/Q3D totals too). | Yes |
| P1-07 | Active tariff | Day / night (with the swapped codes of 5B and E.ON). | Yes (simulated: a change of tariff) |
| P1-08 | Phase data | Voltage, current, power, power factor per phase; fuse. | Yes |
| P1-09 | Grid events | The number of short and long power cuts, voltage sags and swells per phase. | Yes (simulated: a power cut, a voltage sag) |
| P1-10 | The provider's message | The meter's text message. | Yes (simulated: a message from the provider) |
| P1-11 | Belgian and E.ON extras | Monthly peak and its time, the previous month's peak, average demand; power factor, frequency, switch position, limit. | Yes |
| P1-12 | Gas, water and heat meter (M-Bus) | The M-Bus sub-devices' reading, its time, their id, valve position. | Yes (a separate channel named "Gas meter" / "Water meter" / "Heat meter") |
| P1-13 | Ids, time | The meter's id, the telegram's time, the DSMR version. | Yes (as diagnostics in the full view) |
| P1-14 | Watching the connection | Without a telegram it opens it again after 60 s; an offline signal, the last values stay. | Yes |
| P1-15 | Diagnostics | Port, speed, time of the last telegram, version (without the key). | Yes |
| P1-16 | Automation | A condition on any reading (e.g. power used > 3 kW). | Yes (from the channel model; there is nothing to set in a scene) |
| P1-17 | Setting the update interval | 30 s in HA, can be set. | – (we read at the meter's own rate of sending; there is nothing to set) |
| P1-18 | Reconfiguring | In HA the port and the key can be changed afterwards. | Yes ("Replace the key" and "Change the address" in the device settings: the controller tries it first; simulated: to the address of a meter put on the simulated network) |

On a real device: not yet (no P1 meter at hand); the protocol is proved by the mock's telegrams (all 10 versions, the
encrypted ones too) and the tests of the real connection (TCP, a pseudo-terminal serial port with 7E1).

## 15. Fronius inverters (`drivers/fronius`) – 2026-12-07

**Scope:** Fronius Gen24 / Gen24 Plus / Tauro inverters and Symo, Primo, Galvo, Eco systems with a Datamanager (several
inverters, Smart Meter, battery, Ohmpilot). Measure: HA's `fronius` integration (as protocol knowledge). Details:
`drivers/fronius/NOTES.md`.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| FRO-01 | Connection | Local Solar API (HTTP/JSON) on the inverter (Gen24, Tauro) or the Datamanager (Symo, Primo, Galvo, Eco); the Gen24's HTTPS redirect with a self-signed certificate. | Yes (adding by IP address; it follows the redirect; simulated: "Simulated device" and "Onto the simulated network") |
| FRO-02 | Discovery | DHCP: Fronius's network cards (MAC `00:03:AC*`). | Yes (a new `dhcp` discovery source: from the controller's neighbour table, it sends nothing; it appears in the "Visible now" list) |
| FRO-03 | Recognising the system | Datamanager or a single inverter; whether there is a battery. | Yes (pairing recognises it: Gen24, Gen24 Plus with a battery, Datamanager; the user does not have to choose) |
| FRO-04 | Energy flow | Solar, grid (taken / fed in), the house's consumption, the battery's power, autonomy, self-consumption, the site's daily / yearly / total energy, metering mode, island mode. | Yes (on the "PV system" channel; the production on the tile) |
| FRO-05 | Inverter | AC power, current, voltage, frequency; daily, yearly, total energy; DC voltage and current per input; state, state code, LED. | Yes (on the inverter's channel; several inverters: numbered channels) |
| FRO-06 | Fault codes | The inverter's fault code and its text (~150 codes). | Yes (with English and Hungarian text; simulated: a grid fault, the fault clears) |
| FRO-07 | Smart Meter | Power, voltage, current, apparent and reactive power, power factor per phase, line voltages, frequency, energies (active, reactive), the meter's place and type. | Yes (on the "Smart Meter" channel) |
| FRO-08 | Battery | Charge, charging / discharging, voltage, current, cell temperature, highest / lowest cell voltage, capacities, type, mode, standby. | Yes (on the "Battery" channel; simulated: the battery gets full, a power cut, the grid comes back) |
| FRO-09 | Ohmpilot | State, power, energy, temperature, fault code. | Yes (on the "Ohmpilot" channel; simulated: "Boost") |
| FRO-10 | Logger | Datamanager: CO2 factor, price of the energy taken, feed-in tariff, currency, firmware. | Yes (on the "PV system" channel; the firmware among the device's data) |
| FRO-11 | MPPT inputs | Modbus (SunSpec 160): power, energy, voltage, current per input; the total solar (DC) energy. | Yes (on the inverter's channel, if Modbus is turned on) |
| FRO-12 | AC power limit | Modbus (SunSpec 123): the limit in % and its enable; a new value takes effect by writing the enable again. | Yes (can be set in the full view; simulated the production drops to the limit) |
| FRO-13 | Battery charge / discharge limit | Modbus (SunSpec 124): the charge and discharge limit (−100…100%, negative: forced) and their enables; conflict check (both on, their sum < 0: refused). | Yes (in the full view; a clear error message at a conflict) |
| FRO-14 | Minimum reserve, charging from the grid | Modbus (SunSpec 124): the minimum charge and the enable for charging from the grid. | Yes (in the full view) |
| FRO-15 | Going back if the controller stops | The limits go back after an hour if nobody renews them; renewed every 15 minutes. | Yes (a switch in the full view; the driver writes the active limits again every 15 minutes) |
| FRO-16 | Night, a sleeping inverter | At night the inverter sleeps (behind a Datamanager it does not answer); during an update the Gen24 says 0 Wh of total energy. | Yes (the inverter is in the "Sleeping" state, not offline; the total energy stays the last good value; simulated: night falls, "Firmware update") |
| FRO-17 | Modbus turned off | If the installer did not turn on Modbus TCP, there are only the Solar API's values. | Yes (the limits are not shown then; the setup text says where to turn it on; simulated: the installer turns Modbus off) |
| FRO-18 | Polling rate | Power flow 10 s, the rest 1 minute, the logger 1 hour, the Modbus settings 5 minutes. | Yes (the same; it looks for the missing parts (battery, Ohmpilot) again every hour) |
| FRO-19 | Reconfiguring | In HA the host and the Modbus port can be changed afterwards. | Yes ("Change the address" in the device settings: `host` or `host:1502`) |
| FRO-20 | Diagnostics | The parts found, last values, SunSpec models per inverter. | Yes (there is no secret in it; unique ids left out) |
| FRO-21 | Automation | A condition on any reading (e.g. fed in > 3 kW), an action on the limits. | Yes (from the channel model: a condition on any reading, an action on the limits; in a scene there is no main settable state, the limits are settings) |

On a real device: not yet (no Fronius inverter at hand); the protocol is proved by the mock (Solar API and SunSpec registers) and the
tests of the real connection (HTTP and Modbus TCP to the mock's local server).

## 16. GoodWe inverters (`drivers/goodwe`) – 2026-12-07

**Scope:** GoodWe ET / EH / BT / BH and ES / EM / BP hybrids, DT / SDT three-phase and MS / D-NS / XS single-phase
grid inverters, with a Wi-Fi or LAN dongle. Measure: HA's `goodwe` integration (as protocol knowledge).
Details: `drivers/goodwe/NOTES.md`.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| GW-01 | Connection | UDP 8899 (Modbus RTU in an "AA55" frame; the ES family's own AA55 protocol) or Modbus TCP 502 (LAN dongle). | Yes (adding by IP address, `host` or `host:502`; simulated: "Simulated device" and "Onto the simulated network") |
| GW-02 | Discovery | The dongles answer the "WIFIKIT-214028-READ" message (UDP 48899). | Yes (`udp_scan` discovery; it appears in the "Visible now" list) |
| GW-03 | Recognising the family | ET, ES, DT, single-phase DT from the serial number. | Yes (pairing recognises it; the user does not have to choose) |
| GW-04 | PV strings | Voltage, current, power, mode per string (ET: 4, DT: 3, ES: 2); the total PV power. | Yes (on the inverter's channel; the production on the tile) |
| GW-05 | Inverter | AC power, voltage, current, frequency, power per phase; reactive and apparent power, power factor; temperatures; operating hours; working state; safety country code. | Yes (on the inverter's and the "Grid" channel) |
| GW-06 | Energies | Daily and total PV production, fed in, taken, consumption, battery charge and discharge. | Yes (kWh; they stay at night, the daily ones are 0 after midnight) |
| GW-07 | The house's consumption | From the balance of the PV, the battery and the grid; load per phase. | Yes |
| GW-08 | Smart Meter | Power, voltage, current, power factor per phase; frequency; reactive and apparent power; energies (per phase too); the meter's state, type, communication. | Yes (on the "Smart Meter" channel; simulated: the meter's connection breaks) |
| GW-09 | Battery | Charge, health (SoH), voltage, current, power, temperature, mode, BMS state, charge and discharge limit, cell voltages and temperatures, warnings, faults, modules, versions. | Yes (on the "Battery" channel; ET and ES) |
| GW-10 | Back-up output | Voltage, current, frequency, power per phase; UPS load; the load's mode. | Yes (on the "Back-up" channel; simulated: a power cut, the grid comes back) |
| GW-11 | Faults | The fault bits and the text of the most important fault; warning code, diagnostics code. | Yes (with English and Hungarian text; simulated: a grid voltage fault, the fault clears) |
| GW-12 | Mode | general, off_grid, backup, eco, peak_shaving, self_use, eco_charge, eco_discharge (ES: general, off_grid, backup, eco, eco_charge, eco_discharge). | Yes (can be chosen in the full view; eco charge/discharge writes an all-day eco group) |
| GW-13 | Feed-in limit | In W (in % on the three-phase DT) and its enable. | Yes (in the full view; simulated the feed-in drops to the limit) |
| GW-14 | Depth of discharge | The depth of discharge allowed on the grid (0–99%). | Yes (ET and ES) |
| GW-15 | The battery's charging current | The largest charging current (A). | Yes (ET) |
| GW-16 | Clock sync | Setting the inverter's clock to the controller's time. | Yes ("Synchronise the clock" button and showing the clock; the ES has no clock) |
| GW-17 | Night, missed answers | An answer can be lost over UDP; at night a grid inverter turns off. | Yes (offline after three misses, until then the last data; simulated: night falls, the sun rises) |
| GW-18 | Polling rate | Running data every 10 s. | Yes (running data 10 s, settings 1 minute) |
| GW-19 | Diagnostics | Connection, last values, settings, missing blocks. | Yes (there is no secret in it) |
| GW-20 | Automation | A condition on any reading, an action on the mode and the limits. | Yes (from the channel model) |
| GW-21 | Second battery (ET) | The second battery unit's values (`battery2`: charge, SoH, voltage, current, power, temperature, mode, faults, warnings). | Yes, simulated (2026-12-10: a "Battery 2" channel: voltage, current, power, mode, charge, SoH, temperature, limits, modules, cell extremes (39000+, 35262+); where the block does not answer it is left out) |
| GW-22 | Further PV inputs, MPPTs (ET) | Voltage and current of PV5–16, power and current per MPPT; the inverter's reactive and apparent power per phase. | Yes, simulated (2026-12-10: voltage and current of PV5–16, power and current of MPPT1–8, total PV power (35301+), as many as the inverter says it has PV inputs (`pv_channel`); reactive power L1–L3 and apparent L1 — the apparent L2/L3 is after `goodwe`'s block, we don't read it) |
| GW-23 | Second meter (ET) | The second Smart Meter's power and communication state (`meter2`). | Yes, simulated (2026-12-10: the 2nd meter's power and communication (36045, 36051)) |
| GW-24 | Leakage current (DT) | `leakage_current` (mA). | Yes, simulated (2026-12-10: leakage current in mA (30210: we ask for the meter block with 16 registers, and if the inverter refuses that, with 15, without the leakage current)) |

On a real device: not yet (no GoodWe inverter at hand); the protocol is proved by the mock and the tests of the real connection (UDP and
Modbus TCP to the mock's local server).

## 17. Huawei SUN2000 inverters (`drivers/huawei`) – 2026-12-07

**Scope:** Huawei SUN2000 single- and three-phase inverters through their Smart Dongle (Modbus TCP) or over RS485, with the
LUNA2000 battery (units, packs), the DTSU666-H meter and the optimizers; since 0.95.0 the EMMA energy manager and
the SCharger car charger too (as separate devices). Measure: the `huawei_solar` HACS integration (as protocol knowledge, with the `huawei-solar-lib` library).
Details: `drivers/huawei/NOTES.md`.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| HW-01 | Connection | Modbus TCP on the Smart Dongle (502) or on the inverter's own Wi-Fi (6607 / 502); one connection at a time; it has to wait after connecting. | Yes (adding by IP address, `host` or `host:6607`; a connection kept open, a wait of 1 s; simulated: "Simulated device" and "Onto the simulated network") |
| HW-02 | Serial (RS485) connection | HA reads over RS485 wired to the inverter's COM port too. | Yes (0.95.0; with the shared Modbus connection: `rtu://converter:port` through a transparent RS485 converter, `serial:/dev/ttyUSB0` on the controller's USB-RS485 adapter, `modbus://host:502` through a Modbus TCP converter, with a `?unit=` part; the installer sign-in and the file transfer (0x41) work over RTU too; there is no Smart Dongle then; tried in a test through an RTU converter) |
| HW-03 | Recognising the system | Single- or three-phase, whether there is a LUNA2000 battery. | Yes (pairing recognises it from the model name and the battery's registers; four models: single- and three-phase, with a battery and without – the single-phase one without a battery is a model of its own since 0.94.1, until then it got the name of the one with a battery) |
| HW-04 | Raising the permission | With a direct connection, writing the settings needs an installer sign-in (Huawei function 0x41, HMAC-SHA256). | Yes (the installer account is the device's account; if it is not given, the factory installer / 00000a; refused sign-in: "auth_failed", "Replace the account" fixes it; simulated: the installer changes the password) |
| HW-05 | PV strings | Voltage, current, power per string. | Yes (at most 4 strings; the model shows as many as the inverter reports) |
| HW-06 | Inverter | Input and active power, phase voltages and currents, line voltages, reactive power, power factor, frequency, efficiency, temperature, insulation resistance, today's peak, rated and largest power, model, time of starting and stopping. | Yes (on the inverter's channel) |
| HW-07 | Production | Total, daily, hourly, monthly, yearly production; total DC input energy. | Yes (kWh; the counters stay when offline too, the daily ones are 0 after midnight) |
| HW-08 | State and alarms | Device state (~30 states), the grid / island state, alarm bits (~48), fault code. | Yes (with English and Hungarian text; the first alarm and the number of alarms; simulated: "Grid overvoltage", the alarm clears) |
| HW-09 | Meter | Power, voltage, current, power per phase, line voltages, reactive power, power factor, frequency, energy fed in and taken, reactive energy, the meter's state and type. | Yes (on the "Energy meter" channel; simulated: the meter's connection breaks) |
| HW-10 | The house's consumption | From the balance of the inverter's output and the meter. | Yes |
| HW-11 | Battery | Charge, state, voltage, current, power, daily and total charge / discharge, rated capacity, largest charging and discharging power, unit 1's state, SoH, temperature, working state, time left, fault id, type. | Yes (on the "Battery" channel) |
| HW-12 | Second battery unit, battery packs | The own values of unit 2 and of the packs (1–3). | Yes (0.95.0; the "Battery unit 2" channel, if unit 2 works; 1–3 packs per unit on their own channels ("Unit 1, pack 1"): charge, power, voltage, current, temperatures, daily and total charge / discharge, working state, SoH calibration, serial number, firmware – only the packs that are there; unit 1's counters and SoH calibration too; the Smart Dongle's own channel with the system's totals; simulated the three-phase hybrid has two units and three packs) |
| HW-13 | Optimizers | HA reads the optimizers' own data by file transfer (0x41 / 0x05); their number from a register. | Yes (0.95.0; the same way, from the files 0x45 (system information, hourly) and 0x44 (real-time data, every 5 minutes), with a CRC check; a channel per optimizer (100 + its address, numbered, the name given in FusionSolar is the heading): output power, total energy, input and output voltage and current, voltage to ground, temperature, string and position, working state, connection, alarm and the number of alarms, serial number, software, type; with a direct connection it signs in first, and does not try a refused account again (it would lock it); simulated the hybrids have 4 and 2 optimizers, and optimizer 2 overheats) |
| HW-14 | Feed-in control | Unlimited, DI scheduling, zero feed-in, a limit in W or %; total or per phase metering; limit at a communication fault. | Yes (in the full view; simulated the feed-in drops to the limit) |
| HW-15 | Power reduction | Active power in % and in W. | Yes |
| HW-16 | Start / stop | Stopping and starting the inverter. | Yes ("Inverter running" switch) |
| HW-17 | MPPT search | Multi-peak search on / off, search interval. | Yes |
| HW-18 | Battery mode | Maximising self-consumption, full feed-in, time-of-use, fixed charge / discharge periods. | Yes (can be chosen in the full view) |
| HW-19 | The battery's limits | Charging from the grid on / off and up to what level, grid charging power, largest charging and discharging power, end of charge and discharge, back-up reserve, surplus PV in time-of-use mode, low-consumption mode. | Yes (it does not allow more than the battery's own largest power) |
| HW-20 | Periods | Time-of-use (LUNA2000: 14 periods with days, charge / discharge), fixed charge / discharge (10), peak shaving (14, with days and power). | Yes (as text, in the same form as HA's services, separated by `;`; a wrong or overlapping period: a clear error) |
| HW-21 | LG RESU time-of-use price | The LG RESU battery's time-of-use periods with a price. | Yes (0.95.0; as text (`HH:MM-HH:MM/price; …`, at most 10), only if the battery is an LG RESU; simulated: the battery is an LG RESU) |
| HW-22 | Peak shaving | Off / active / apparent power limit, reserve charge. | Yes |
| HW-23 | Back-up | Switching over to island mode, the island mode voltage (101 / 202 V). | Yes (simulated: a power cut, the grid comes back) |
| HW-24 | Forced charge / discharge | With a given power for a given time or up to a given charge; stopping. | Yes (power, duration and target charge settings, four start buttons and the stop; its state on the channel) |
| HW-25 | EMMA energy manager, SCharger charger | Separate Huawei devices on the same Modbus connection. | Yes (0.95.0; two separate models in the same driver, adding recognises them from the model name: the EMMA at its own address on unit 0, the charger behind the EMMA with the address `modbus://EMMA:502?unit=N`; details: HW-29, HW-30) |
| HW-26 | Polling rate | Values 30 s, settings 15 minutes. | Yes (the same; it looks for the missing parts again every hour; offline after three misses) |
| HW-27 | Diagnostics | Connection, values, settings. | Yes (without the serial number and the account) |
| HW-28 | Automation | A condition on any reading, an action on the settings and the buttons. | Yes (from the channel model) |
| HW-29 | EMMA | The system's powers (PV, house, grid, battery, inverters), daily / monthly / yearly / total energies, the battery's charge, energies and capacities, the built-in and the external meter per phase; the battery's mode, surplus PV, time-of-use grid charging and periods, feed-in control (W / %, total or per phase), peak shaving, its reserve and periods. | Yes (0.95.0; all of them, with the 64-bit counters; the list of the devices found with their unit id (Modbus "read device identification"), so that the others can be added; the phase asymmetry control too; the battery's settings only with a battery, peak shaving not with an LG RESU; simulated: inverter, LUNA2000, a charger behind it, external meter; night falls) |
| HW-30 | SCharger (FusionCharge AC) | The charger's voltages, temperature, energy, Wi-Fi signal, what it waits for; the connector's state, power, voltage and current per phase, lock, the cable's current, the planned start and the energy to charge; charging mode (fast / green energy), largest current, dynamic and scheduled power, largest grid power, the PV surplus that starts charging, cable lock mode, three-phase charging, dynamic power control, random delay. | Yes (0.95.0; all of them, the connector (the next unit id) on the charger's channel; it checks the charger's own limits (smallest, largest power, the cable's current) before writing; simulated: the car is plugged in / unplugged) |

On a real device: not yet (no Huawei inverter, EMMA or charger at hand); the protocol is proved by the mock and the tests of the real
connection (Modbus TCP to the mock's local server, with the sign-in and the optimizers' files; RS485 through an RTU converter).
Still to be proved on a real device: whether the inverter answers on unit 0 too (this is how adding recognises the
EMMA; HA uses this as the base too), and whether the charger's connector is really on the next unit id.

## 18. Deye inverters (`drivers/deye`) – 2026-12-07

**Scope:** Deye single- and three-phase hybrid inverters (SG0xLP1, SG0xLP3, SG01HP3) with their battery, the string inverters and
the microinverters, through their Solarman data logger (Wi-Fi / LAN stick, built in on the microinverter). Measure: the Deye definitions of the
`ha-solarman` HACS integration (as protocol knowledge, with `pysolarmanv5`'s description of V5). Details:
`drivers/deye/NOTES.md`.

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| DY-01 | Connection | Solarman V5 (TCP 8899), with Modbus RTU in it; the logger's serial number in every frame. | Yes (with the logger's IP address; we ask the logger for its serial number over UDP, or if it does not tell it, the user gives it on the "Add by address" form (the logger's serial number, optional); we keep it as the device's key; the logger's own frames are left out) |
| DY-02 | Discovery | The logger answers the "WIFIKIT-214028-READ" question (UDP 48899) with its IP, MAC and serial number. | Yes (it appears in the "Add" list; the GoodWe driver no longer takes answers with an all-digit serial number as its own) |
| DY-03 | Recognising the type | Register 0: string, single-phase hybrid, three-phase hybrid (low / high voltage battery), microinverter. | Yes (pairing chooses the model from this; the driver itself handles the coarser scales of the high voltage version) |
| DY-04 | Direct Modbus TCP, RS485 | HA reads over serial (RS485) and through a Modbus TCP converter too. | Yes (0.95.0; without the Solarman logger too: `modbus://host:502` through a Modbus TCP converter, `rtu://host:port` through a transparent RS485 converter, `serial:/dev/ttyUSB0` on the controller's USB-RS485 adapter, with `?unit=` and `?baud=` parts; the serial port works without a package, with the system's termios (Linux, macOS; on Windows a converter is needed); simulated, the three ways tried in a test) |
| DY-05 | PV strings | Voltage, current, power per string; on the microinverter today's production per input too. | Yes (hybrid: single-phase 4, three-phase 8, string 4, microinverter 4 inputs, on the microinverter today's and total production per input; the rows of unused MPPTs are left out by the inverter's report) |
| DY-06 | Production | Today's and total PV production. | Yes (kWh; the counters stay when offline too, the daily ones are 0 after midnight) |
| DY-07 | The house's consumption | Power (per phase on a three-phase one), today's and total consumption. | Yes (on hybrids) |
| DY-08 | Grid | Power (+ taken, − fed in; per phase on a three-phase one), voltage, current, frequency, taken and fed in today and in total. | Yes (on the "Grid" channel, as an energy meter too) |
| DY-09 | Battery | Charge, power, voltage, current, temperature, today's and total charge and discharge. | Yes (on the "Battery" channel) |
| DY-10 | BMS data, battery packs | The BMS's charge / discharge voltage and current, limits, alarm; values per pack on the three-phase one. | Yes (0.95.0; the BMS's charge / discharge voltage, current, limits, charge, voltage, current, alarm, fault, type; on the three-phase one per pack (as many as the BMS reports, at most 20) on its own channel: voltage, current, temperatures, charge, SoH, capacity, cell voltages, cycles, alarm, fault, versions; simulated two packs) |
| DY-11 | State and faults | The inverter's state, alarm and fault bits (F01–F64). | Yes (the state in English and Hungarian; the fault codes as the inverter's display shows them, e.g. "F13"; simulated: "Grid overvoltage", the fault clears) |
| DY-12 | Temperatures, rated data | DC and AC side temperature, rated power. | Yes |
| DY-13 | Turning on and off | The inverter on / off. | Yes ("Inverter running" switch) |
| DY-14 | Mode and selling | Mode (selling first, zero feed-in by the loads / by the CT), selling solar energy, largest power sold, power taken that is kept at zero feed-in. | Yes (simulated the feed-in drops to the limit, at zero feed-in 20 W taken remains) |
| DY-15 | Energy order | Battery first / loads first. | Yes |
| DY-16 | The battery's settings | Battery management (by voltage / by charge, no battery), capacity, largest charging and discharging current, shutdown, low and restart level (%). | Yes (it checks the order of the levels: shutdown ≤ low ≤ restart) |
| DY-17 | Charging from the grid | On / off, the charge below which it starts, charging current. | Yes |
| DY-18 | Time-of-use programs | On / off, the days, six programs: start, power, target charge (%), charging from the grid / generator. | Yes (the days in the form `1234567`, the six programs in one line: `HH:MM/W/charge/charging; …`; wrong form, wrong order: a clear error) |
| DY-19 | Peak shaving | Grid peak shaving on / off and its limit. | Yes (simulated: 6 in the evening with a large consumption; the generator's peak shaving is in DY-20) |
| DY-20 | Generator, SmartLoad, AC coupling | The generator input's values and settings (the generator's peak shaving too), the SmartLoad output, AC coupling with a microinverter. | Yes (0.95.0; on a channel of the GEN input: the generator's power per phase, voltage, frequency, energy, whether it runs; the use of the GEN input (generator / SmartLoad / microinverter), charging from the generator and its limits, running and cooling time, peak shaving and its limit, the SmartLoad's levels for turning on and off, AC coupling (grid / load side), cutting off the microinverter; simulated: the generator starts) |
| DY-21 | Grid protection settings | Voltage and frequency limits, reconnection time, island protection, self-test, (microinverter) soft start, GFDI, RISO. | Yes (0.95.0; all can be read; as installer settings on a separate panel, with a warning: only an admin can write them, after a confirmation, in automations and scenes too only an admin; voltage and frequency limits, reconnection time, island mode, self-test time, BMS protocol, energy meter, AC coupling, asymmetric feed-in, MPPT search; on the microinverter island protection, soft start, GFDI, RISO, over-frequency reduction, power factor and resetting the EEPROMs (button)) |
| DY-22 | The microinverter's output limit | Controlling the active power in %. | Yes (0–120%; simulated the output drops to the limit) |
| DY-23 | Clock | The inverter's date and time (reading, setting). | Yes (0.95.0; reading and writing in the form `YYYY-MM-DD HH:MM:SS`, and a button: "Set the clock to now" (the controller's time)) |
| DY-24 | Polling rate | Values 30–60 s, settings 5 minutes. | Yes (values 30 s, settings and battery packs 5 minutes, the inverter's data hourly; offline after three misses; the string and the microinverter sleep at night: offline, the counters stay) |
| DY-25 | Diagnostics | Connection, values, settings. | Yes (without the serial numbers) |
| DY-26 | Automation | A condition on any reading, an action on the settings. | Yes (from the channel model) |
| DY-27 | Battery levels by voltage | Shutdown, low, restart voltage and the one that starts charging from the grid; equalisation, absorption, float, empty voltage; the lead-acid battery's equalisation cycle. | Yes (0.95.0; shutdown, low, restart voltage (it checks their order), those starting charging from the grid and the generator, SmartLoad, equalisation, absorption, float, empty voltage, how often and how long to equalise, temperature compensation, internal resistance, efficiency; the charging voltages are installer settings; the driver handles the 0.1 V scale of the high voltage version) |
| DY-28 | Voltage target per program | The target of the time-of-use programs in volts (with battery management by voltage). | Yes (0.95.0; the time-of-use battery voltages: six voltages in one line, separated by `;`) |
| DY-29 | Computed values | HA computes: PV power, loss (power, today's, total), the battery's state (charging / idle / discharging), daily and total cycles, SoH, an estimate of the usable capacity; for this the battery's rated voltage and rated number of cycles are settings. | Yes (0.95.0; the same; the controller keeps the rated voltage and number of cycles (48 V, 6000) for the driver (the inverter does not know them); it learns the capacity from the change of the charge and the energy counters) |

On a real device: not yet (no Deye inverter at hand); the protocol is proved by the mock and the tests of the real connection (V5 over TCP to the
mock's local logger, the serial number over UDP; Modbus TCP, RTU over TCP and a serial port to the mock).

0.95.0: full HA parity. The registers are in one table (`drivers/deye/registers.py`), models.json is made from it (the
instance numbers already given out stay); every value and setting of the Deye definitions of HA (ha-solarman) is there
by family (checked with a comparing script: 0 missing), the computed values too (DY-29). Fixed meanwhile: the
three-phase hybrid's grid peak shaving is bit 4 of register 0x00B2 (until now we wrote bit 8, as on the
single-phase one).

## 19. Xiaomi cameras (`drivers/xiaomi`) – 2026-12-08

**Scope:** Xiaomi (Mi Home) Wi-Fi cameras that speak the newer "MISS" protocol with CS2 transport (models after 2020:
C200, C300, C400, C500, C700, C701, CW100/CW400/CW500, the 2K/PTZ series). The first two real devices at the
owner's: **Xiaomi C200** (`chuangmi.camera.046c04`, can rotate) and **Xiaomi CW100 Dual**
(`chuangmi.camera.075ae1`, outdoor, two lenses, white light). The third: **Xiaomi Mi 360° Camera (1080p)**
(`chuangmi.camera.026c02`, MJSXJ10CM, in China "Smart Camera PTZ Version SE+", can rotate; 2026-12-09, surveyed on the real
one: `drivers/xiaomi/NOTES.md`). The old models with TUTK (2017–2019) are left for later.
The other models with MISS are added as "Xiaomi camera (other model)": picture, recording, speaking, without settings.

**How:** the controller signs in to the cloud with the Xiaomi account (password, at the first sign-in a code by email / SMS), and from there
gets the list of the cameras and the keys of the video connection; it reads and writes the settings on the local network (miIO, with the camera's
token), and if the camera does not answer there, through the cloud. The video comes on the local network (MISS/CS2, X25519 +
ChaCha20), with the driver's own code (`drivers/xiaomi/camera.py`), without go2rtc; the camera gateway
(`drivers/_core/streams.py`) makes the live picture, HLS and the recording from it. Recording is on the controller: Xiaomi's cloud subscription
is not needed. Details and the comparison: `drivers/xiaomi/NOTES.md`.

**The cloud's role (the owner's decision, 2026-12-08: fine, as with Tuya):** the keys of the video connection come from Xiaomi's
cloud; the driver keeps them for 6 hours, and asks for new ones only when opening a new connection.

**The scope (the owner's decision, 2026-12-08):** HA has no live picture for Xiaomi, so the measure is the basic features: camera picture,
rotation (where possible), both lenses, sound, light, speaking into the camera, night mode. AI detection and similar
complex features are not needed: their rows are "–". A camera with several lenses is general: every lens is a camera on its own
channel (with a `<device>~<channel>` key for the recordings, the preloading and the recording mode).

| Id | Feature | Description | Perecix Home |
|---|---|---|---|
| XMC-01 | Xiaomi account | Sign-in with a password, a code by email or SMS, a captcha; region; asking for the account again when it expires (HA: OAuth / account). | Yes (email + password when adding and in the device's settings; if Xiaomi sends a code, the error opens a "Verification code" field, we don't store the code; with the remembered sign-in (pass token) the next sign-in goes without a code, when it expires it signs in again once; it searches every region (EU first); at a captcha it shows its picture and asks for its text; below the code it says where Xiaomi sent it) |
| XMC-02 | Cameras from the account | Device list (`did`, model, local IP, name); only the supported cameras are offered. | Yes (the local miIO search finds it, and we match it in the account by IP or `did`; if the camera is not in the account: "not_in_account" error; a new IP address is found out from the account again) |
| XMC-03 | Live picture | MISS/CS2 on the local network, H.265 (+ Opus/PCMA sound); HD/SD quality (HA: only PR #3010, with go2rtc). | Yes (H.265 / H.264, HD quality, CS2 over UDP and TCP; the picture's sound is a separate row: XMC-29) |
| XMC-04 | Two lenses [CW100] | The second lens as a separate picture (`channel=2`), at the same time too. | Yes (channel 2 is a camera of its own: live picture, snapshot, recording, on/off, privacy, preloading separately; the two lenses can go over one connection too) |
| XMC-05 | Snapshot | Cut from the video (HA: `camera_image`). | Yes (from the last key frame of the running video, otherwise from a short view; JPEG, at the width asked for) |
| XMC-06 | Recording on the controller | Manual, event and continuous recording, timeline, mirroring to another controller (with the existing camera gateway; without Xiaomi's cloud subscription). | Yes (manual and continuous recording, mirroring, per lens; the recordings of the two lenses on one timeline, played back together (ONVIF-25); a manual clip played back on a real CW100 (0.96.0); event recording from the cloud's events (XMC-18), for people only too; tried simulated) |
| XMC-07 | Two-way sound | To the camera's speaker (`talk-mode`; PCMA or Opus). | Yes (from the browser's microphone, in the format of the camera's own sound: Opus at 16 kHz, CELT, in packets of 40 ms, if the camera sends Opus, otherwise in A-law; with several lenses one button above the pictures; tried on a real device (0.96.0, the CW100 Dual on the Mac controller): it can be heard at the camera) |
| XMC-08 | Camera on/off | `camera-control.on` (sleep mode). | Yes |
| XMC-09 | Night vision | `night-shot` (the model's own values: on/off/auto, infrared/colour/smart). | Yes (C200 and Mi 360° 1080p: auto / on / off; CW100: off / black and white / smart colour; values 3–5 of the C200's spec (infrared / colour / smart switching) are not offered: the real C200 will tell what they mean) |
| XMC-10 | Picture settings | Rotating the picture by 180° (`image-rollover`), WDR, a colour picture in low light (`glimmer-full-color`). | Yes (rotation by 180°, WDR, a colour picture in low light as switches on all three models) |
| XMC-11 | Timestamp, distortion correction, AI frame [CW100, Mi 360° 1080p: timestamp] | `time-watermark`, `image-distortion-correction`, `ai-frame`. | Yes (timestamp on the CW100 and the Mi 360° 1080p; the CW100's distortion correction and AI frame as switches) |
| XMC-12 | The camera's own recording mode | `recording-mode` (always / on motion / never), [C200] `local-storage`. | Yes (always / on motion / never on all three models, with the CW100's reversed order of values; the C200's local storage switch) |
| XMC-13 | Motion tracking [C200, Mi 360° 1080p] | `motion-tracking`. | Yes |
| XMC-14 | Status LED | `indicator-light.on`. | Yes |
| XMC-15 | SD card | State, total / free / used space, [CW100] recording time left, formatting, ejecting (`memory-card-management`). | Yes (the state (12 kinds on the CW100); the total, free and used space in GB from the camera's KB, only if there is a card; formatting and ejecting with a button, after a confirmation; the CW100's recording time left: XMC-31) |
| XMC-16 | Motion detection | On/off, alarm interval (1–30 minutes), sensitivity, start and end time, [CW100] repetition. | Yes (on/off; alarm interval in minutes (C200, CW100: 1–30, Mi 360° 1080p: 0–30); sensitivity (C200, Mi 360°: low / high, CW100: low / medium / high); the start and end of watching in a time field; the CW100's repetition: XMC-31) |
| XMC-17 | AI detection [CW100] | Face, person, motion, car, a person approaching the car, sensitivity, detection area (switch, drawing, showing). | – (by the scope) |
| XMC-18 | Events | Motion, person ([C200] `people-motion`, [CW100] `someone-appeared`), car, a person approaching the car, infrared on/off, virtual fence in/out: as events and automation triggers. | Partly (0.96.0): motion, person, [CW100] vehicle per lens from the Xiaomi cloud's list of events (which Mi Home shows too; without a subscription), asked for every 5 s, with a delay of about 10 s: an `event` element (automation trigger), event picture, event clip (from before the event in spite of the delay), and what should start the recording: any motion / only a person. Tried simulated; tried on a real Mi 360° from the UI (2026-12-09): from the event of the motion and the person a clip of 29 s was made on the controller, from 2.6 s before the event. The camera reports only once per alarm interval (every few minutes): the clip lasts as long as the picture moves (the controller compares the key frames). Missing: a person approaching the car, infrared and virtual fence (we have not seen them in the list of events). |
| XMC-19 | White light [CW100] | `white-light` on/off, brightness. | Yes (as a light: on/off, brightness) |
| XMC-20 | Sound and light alarm [CW100] | Automatic and manual alarm, repetition, period, light and sound switch, way of flashing, playing the alarm sound, triggering event. | Partly (2026-12-10, simulated: "Alarm on motion (light and/or sound)", an alarm now, "Light in the alarm" (20.3), "Sound in the alarm" (20.4), "The alarm's light": steady / fast / slow flashing (20.6): so the light turns on at motion, without a sound too; the text form of the repetition, the period, the alarm setting and the triggering event is unknown (to be read from the real one), there is no sound test and no playing of the alarm sound) |
| XMC-21 | Virtual fence [CW100] | Switch, area, watching entering / leaving, showing the area. | – (by the scope) |
| XMC-22 | Privacy area [CW100] | `region-privacy` switch and area. | – (by the scope; the full privacy mode is there per lens) |
| XMC-23 | Speaker [CW100] | Volume, mute. | Yes |
| XMC-24 | Restart [CW100] | `restart-device`. | Yes (with a button, after a confirmation) |
| XMC-25 | Diagnostics | Maker, model, firmware, the codec of the video and the sound, resolutions, the kind of connection (CS2 UDP/TCP); not the serial number. | Yes (MIoT model, firmware (from miIO.info: the MIoT device data answers with -4003), region, whether it is in the account, local or cloud reading, the kind of the video connections per lens; without a secret) |
| XMC-26 | Unknown settings | [C200] `lock-region-attr`, [CW100] `hl-camera-switch` (0–3): to be found out on a real camera what they are for. | – (by the scope) |
| XMC-27 | Cloud motion clips | HA's miot integration shows the motion clip stored in the cloud; to be found out what is available without a subscription. | – (by the scope: the recording is made on the controller) |
| XMC-28 | Automations and scenes | Events start them; the switches, settings and actions as actions. | Yes (every setting, the light, the camera on/off, the recording and the rotation as actions) |
| XMC-29 | The camera's sound | The sound of the camera's microphone in the live picture and the recording (Opus / PCMA). | Partly (0.96.0): yes in the live picture (as AAC beside the picture, with a speaker button; tried simulated, on a real Mi 360° A-law 16 kHz arrives and can be heard); in the recordings too (beside the picture, with the seconds before it; tried simulated); the sound of the RTSP cameras (ONVIF, Tapo) not yet |
| XMC-30 | Pan and tilt [C200, Mi 360° 1080p] | Step by step with MISS's motor command (not in the spec or in HA; the app rotates this way). | Yes (with the arrows at the picture's edges, in full screen with the keyboard's arrows too; one click is 1–3 steps) |
| XMC-31 | Two CW100 values from a real camera | The memory card's recording time left (`remaining-recording-duration`, its unit is not in the spec) and the repetition of watching for motion (`motion-detection-repetition`, text, its format is not in the spec). | No (2026-12-10, read from the real CW100: the repetition is text, a list of seven 0/1 items, `"[1,1,1,1,1,1,1]"` = every day; whether it starts with Monday or Sunday neither the spec nor the Xiaomi Home app tells (the app does not even show it). The recording time left is 0, because there is no card in the camera: its unit will be found out with a card. By the owner's decision (2026-12-10) we don't show the repetition: the app does not show it either, and a wrong order of the days would turn watching off on the wrong days; the time left has to be looked at on a camera with a card) |
| XMC-32 | Signing out of the Xiaomi account | The controller signs out of the account (HA: deleting the integration). | Yes ("Sign out" in the device's settings; the confirmation says how many and which devices on this controller are in the same account, and all of them sign out; the account can be given again: given on one device, the others signed out with it get it back too (0.99.0); when the account's last device is deleted it signs out by itself too) |
| XMC-33 | No Xiaomi account yet | A guide for those who have no account (HA: none). | Yes (below the account's fields "No account yet?": the steps, and links to Xiaomi's registration page and the Xiaomi Home app's Google Play and App Store pages) |
| XMC-34 | Several lenses: the camera's settings once | Not in HA. | Yes (2026-12-10, at the owner's request: on/off, motion detection, recording on the controller, what should start it, the time after it, preloading, the streams, the copy of the clips and the light in the camera's shared part, once; per lens only rotating and mirroring the picture and the lens's events; the on/off state of lens 2 is the camera's, it can't be switched separately; the tile of the whole camera shows every lens's picture) |

Our own ideas: XMC-S2 playing back the recordings of the camera's SD card (MISS playback command) on the timeline;
XMC-S3 drawing the detection, privacy and fence area on the picture; XMC-S4 bridging a short cloud outage with the stored
keys; XMC-S5 the old models with TUTK.

On a real device: the picture and speech of the Mi 360° Camera (1080p) work on the owner's controller (2026-12-09, added as
"other model"); its settings have not been tried on the real one yet. At hand: C200; from 2026-12-09 CW100 Dual. The manual test passes only if it goes through on **both
cameras**.

## 20. The next devices (by the order of support)

For each of them the comparison with HA comes here before the work
(a feature table with ids), and it is only done when every row of it is *Yes*. The "Planned devices" table of
`docs/driver-status.md` is made from this list.

1. Energy: Huawei SmartLogger and SmartGuard (the data logger and back-up box of larger systems)
2. Samsung and LG TV
3. General MQTT bridge (Zigbee2MQTT, Tasmota)
4. Roborock / Xiaomi vacuum
5. WiZ, Yeelight
6. LG ThinQ, Bosch/Siemens Home Connect
7. TP-Link Tapo cameras and doorbells
8. TP-Link KS240 fan switch
9. Midea: other kinds of device (water heater, washing machine, dryer, refrigerator – new models of the `midea` driver)

Capability survey of the existing devices (the owner's request, 2026-12-09; it comes after the Xiaomi cameras): for every device
and model already supported, the capability table of step 1 of `docs/dev/new-device.md` (maker's datasheet, protocol
description, HA and other integrations, the real device read only), per driver in its `NOTES.md`; what is missing is a new row
in the device's feature table.

Research (not adding a device): Fisher-Price Linkimals plush toys – a closed 2.4 GHz radio, without an app and Bluetooth; later.
