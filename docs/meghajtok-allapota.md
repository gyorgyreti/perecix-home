# Drivers and models: where they stand

This file is made by `devtool/python/status_table.py --write` (do not edit it by hand): the models, the tests and
the quality levels come from the repository, the readiness from the features in `docs/eszkozok-es-funkciok.md`; what
only a person knows (tried on a real device, footnotes, e2e checks not run yet) from
`docs/meghajtok-allapota.json`. `tests/test_status_table.py` fails when it is stale. When a device is done: the
KÉSZ list in `docs/driver-standard.md`.

## Columns

- **Readiness:** from the rows of the feature list, features done / all features. Our own ideas do not count (not
  validated needs). The feature list keeps the features by driver (the vacuum's on their own), so a driver's models
  get the same number. "Done" is the feature list's *Igen* (yes).
- **Mock:** the driver's `mock.py` simulates this model too ("Add a simulated device").
- **App e2e:** `tests/e2e_smoke.py` adds it from the UI as a simulated device and tries it (*not run yet*: written,
  but not run with the local app).
- **DevTool e2e:** `tests/e2e_devtool.py` picks the model in the Dev Tool's live preview (`#/local/<id>`), and the
  driver answers to one of its features on the mock (where nothing can be set, it shows its readings).
- **Scene:** *yes*: a scene sets its main state (on/off, brightness; an air conditioner's, a swing's, a key finder's
  beep), or any of its main settings and buttons with a "Setting or button" row (e.g. a cover's position, starting
  a vacuum); *no*: it has something to set, but not from a scene; *not applicable*: it has nothing to set (a
  sensor, a set of buttons, a weather station). Worked out from the channels of the model's mock
  (`automations.scene_support`).
- **Automation:** *yes*: every settable feature is an automation action (a device's or a "One setting or button"
  action), every event is a trigger, and every main reading and channel state can be a condition (point 4 of the
  KÉSZ list); *no*: some of it is missing (see "What automations miss" below); *not applicable*: it has no settable
  feature, no reading and no event (`automations.automation_support`).
- **Real device:** tried from the UI, on a real controller, with a real device (a status, not a condition): *yes*,
  *partly*, *in progress* (being tried now), *no*.
- **Quality:** the `quality` level of `manifest.json` (by driver).
- **What is left:** where the readiness is not 100%, the rows of the feature list (`docs/eszkozok-es-funkciok.md`) not
  done yet (id and name, to refer to). Our own ideas are not here either.

## Table

| Driver | Model | Readiness | Mock | App e2e | DevTool e2e | Scene | Automation | Real device | Quality | What is left |
|---|---|---|---|---|---|---|---|---|---|---|
| androidtv | Android TV / Google TV | 95% | yes | yes | yes | yes | yes | yes (basic features; ATV-06…14 not yet) | silver | ATV-20 ADB-s kapcsolat |
| cast | Google Cast speaker | 78% | yes | yes | yes | yes | yes | partly (discovery) | draft | CAST-11 Alkalmazások: YouTube, Plex, BBC, Supla…; CAST-12 Médiatallózás; CAST-14 Vezérlőpult kivetítése; CAST-15 Ismert címek, engedélyezett eszközök |
| cast | Chromecast (TV) | 78% | yes | yes | yes | yes | yes | no | draft | CAST-11 Alkalmazások: YouTube, Plex, BBC, Supla…; CAST-12 Médiatallózás; CAST-14 Vezérlőpult kivetítése; CAST-15 Ismert címek, engedélyezett eszközök |
| cast | Nest Hub (display) | 78% | yes | yes | yes | yes | yes | no | draft | CAST-11 Alkalmazások: YouTube, Plex, BBC, Supla…; CAST-12 Médiatallózás; CAST-14 Vezérlőpult kivetítése; CAST-15 Ismert címek, engedélyezett eszközök |
| cast | Speaker group | 78% | yes | yes | yes | yes | yes | no | draft | CAST-11 Alkalmazások: YouTube, Plex, BBC, Supla…; CAST-12 Médiatallózás; CAST-14 Vezérlőpult kivetítése; CAST-15 Ismert címek, engedélyezett eszközök |
| deye | Deye single-phase hybrid inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| deye | Deye three-phase hybrid inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| deye | Deye string inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| deye | Deye microinverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| ecowitt | Ecowitt gateway (GW1100/GW1200/GW2000/GW3000) | 92% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | ECO-20 Hőérzet, hőindex, szélhűtés; ECO-24 Piezo esőmérő (WS90) |
| esphome_proxy | ESPHome Bluetooth proxy | 64% | yes | yes | yes | not applicable (nothing to switch on it, it only reports a state) | not applicable (it has no settable feature, no reading and no event) | no | draft | EBP-08 Bluetooth-párosítás (bonding) a proxyn át; EBP-09 Gyorsítótárazott kapcsolat; EBP-10 Az iTag és a mamaRoo a proxyn át; EBP-11 A szkennelés módja |
| fronius | Fronius Gen24 / Tauro inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| fronius | Fronius Gen24 Plus with battery | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| fronius | Fronius Symo / Primo / Galvo / Eco (Datamanager) | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| goodwe | GoodWe ET / EH / BT / BH hybrid inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| goodwe | GoodWe ES / EM / BP hybrid inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| goodwe | GoodWe DT / SDT three-phase inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| goodwe | GoodWe MS / DNS / XS single-phase inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| gree | Gree air conditioner | 100% | yes | yes | yes | yes | yes | yes (basic features, discovery; programmes and louvres not yet) | draft | – |
| huawei | Huawei SUN2000 three-phase inverter with LUNA2000 battery | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| huawei | Huawei SUN2000 single-phase inverter with LUNA2000 battery | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| huawei | Huawei SUN2000 three-phase inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| huawei | Huawei SUN2000 single-phase inverter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| huawei | Huawei EMMA energy manager | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| huawei | Huawei SCharger EV charger | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only reports a state) | yes | no | draft | – |
| hue | Philips Hue Bridge | 96% | yes | yes | yes | yes | yes | partly (discovery, pairing) | draft | HUE-20 V1 bridge |
| itag | iTag key finder | 100% | yes | yes | yes | yes | yes | partly (Blow KL01: connection, beeping; the button not yet) | draft | – |
| mamaroo | 4moms mamaRoo | 92% | yes | yes | yes | yes | yes | partly (adding, live state; commands from the command line) | bronze | MAMAROO-14 mamaRoo5 (UPPAbaby) |
| midea | Midea air conditioner | 96% | yes | yes | yes | yes | yes | no | draft | MIDEA-24 Többfokozatú légtisztító |
| midea | Midea dehumidifier | 96% | yes | yes | yes | yes | yes | no | draft | MIDEA-24 Többfokozatú légtisztító |
| onvif | ONVIF PTZ camera | 100% | yes | yes | yes | yes | yes | no | draft | – |
| onvif | ONVIF camera | 100% | yes | yes | yes | yes | yes | no | draft | – |
| onvif | ONVIF video doorbell | 100% | yes | yes | yes | yes | yes | no | draft | – |
| p1 | DSMR 2.2 / 3 smart meter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| p1 | DSMR 4 smart meter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| p1 | DSMR 5 smart meter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| p1 | Belgian smart meter (Fluvius, DSMR 5B) | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| p1 | Luxembourg Smarty meter (DSMR 5L) | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| p1 | Swedish smart meter (DSMR 5S) | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | draft | – |
| p1 | EasyMeter Q3D | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | draft | – |
| p1 | E.ON Hungary smart meter | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | draft | – |
| p1 | Luxembourg Smarty meter (encrypted) | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | – |
| p1 | Sagemcom T210-D-R (encrypted) | 100% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | draft | – |
| shelly | Shelly Plus 1 | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 1 Gen3 | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus 1PM | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 1PM Gen3 | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus 1PM Mini | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 1PM Mini Gen3 | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus Plug S | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus 2PM | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 2PM Gen3 | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus Wall Dimmer | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Dimmer 0/1-10V PM Gen3 | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus RGBW PM | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro 3EM | 95% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus H&T | 95% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly H&T Gen3 | 95% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus i4 | 95% | yes | yes | yes | not applicable (nothing to switch on it, it only reports a state and sends button events) | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro 2PM | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro 4PM | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plug S Gen3 | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro 1PM | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus 2PM (cover) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 2PM Gen3 (cover, with slats) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro CB (circuit breaker) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus Smoke | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Wall Display | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly BLU Gateway Gen3 (with BLU devices) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Power Strip 4 Gen4 | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly LED strip controller | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly RGBCCT Bulb Gen3 | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus Uni | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro EM | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Flood Gen4 | 95% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Presence Gen4 | 95% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | LinkedGo ST802 thermostat (Shelly) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | LinkedGo ST1820 floor thermostat (Shelly) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | EV charger (Powered by Shelly) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Water valve with meter (Powered by Shelly) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Irrigation controller (Powered by Shelly) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly fan | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Cury scent diffuser | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly IR remote | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 2.5 (Gen1) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 2.5 (Gen1, cover) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly RGBW2 (Gen1) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Gas (Gen1, with valve) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Door/Window 2 (Gen1) | 95% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly i3 (Gen1) | 95% | yes | yes | yes | not applicable (nothing to switch on it, it only reports a state and sends button events) | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly (Gen2+) | 95% | yes | yes | yes | yes | yes | no | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| tapo | Tapo P100/P105 smart plug | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P110/P115 smart plug (energy monitoring) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P110M/KP125M smart plug (overload protection) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P410M outdoor plug (energy monitoring) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P400M outdoor plug, two sockets (energy monitoring) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo H100 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo H200 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo RV30 Max robot vacuum (mop) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo C210 pan/tilt camera | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo C425 battery camera (siren) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo RV20 Max Plus robot vacuum (self-emptying, mop) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P300 power strip | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P304M power strip (energy monitoring) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo S500/S505 light switch | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo S500D/S505D dimmer switch | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo L510/L520 dimmable bulb | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo L530/L535 colour bulb | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo L920/L930 light strip | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS100/HS103/HS105/KP105 smart plug | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS110/KP115 smart plug (energy monitoring) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS300 power strip (energy monitoring) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS200/HS210 light switch | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS220 dimmer switch | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa KL125/KL130 colour bulb | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | TP-Link Tapo / Kasa device (other) | 95% | yes | yes | yes | yes | yes | no | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| triones | Triones RGB LED strip | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| triones | LEDBlue RGB LED strip | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| triones | LEDBLE RGB LED strip | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| triones | BLE-LED RGB LED strip | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| triones | LEDnet RGB LED controller | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| triones | Dream LED controller | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| triones | QHM RGB LED controller | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| triones | AP RGB LED controller | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| triones | LD-0003 RGB LED controller | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| triones | Trick RGB LED controller | 100% | yes | yes | yes | yes | yes | ? ¹ | silver | – |
| tuya | Tuya Wi-Fi smart plug (type A) | 89% | yes | yes | yes | yes | yes | ? ² | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | AENO RC2S robot vacuum | 39% | yes | yes | yes | yes | yes | no (the local key is not at hand yet) | bronze | VAC-01 Indítás; VAC-02 Szünet; VAC-03 Leállítás; VAC-04 Vissza a dokkolóba; VAC-05 Helyi (spot) takarítás; VAC-06 Megkeresés; VAC-07 Szívóerő; VAC-08 Állapot; VAC-09 Akkumulátor; VAC-10 Parancs küldése; VAC-11 Szobák / területek takarítása; VAC-12 Térkép; VAC-14 Takarítási mód; VAC-16 Porgyűjtési mód; VAC-19 Hangjelzések némítása; VAC-24 Térkép nullázása; VAC-28 Szobák helyben (DP 15 keretei) |
| tuya | Tuya Wi-Fi light / LED controller | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya solar light | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya Wi-Fi light (older) | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya temperature and humidity sensor | 89% | yes | yes | yes | not applicable (nothing to switch on it, it only measures and reports a state) | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya door / window sensor | 89% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya motion sensor | 89% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya smoke detector | 89% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | partly (DY-YG400A: through the cloud only, it does not announce itself locally; smoke, tamper, battery; it has no mute and no self-test) | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya water leak sensor | 89% | yes | yes | yes | not applicable (nothing to switch on it, it only measures) | yes | yes (ZL-W-SJ-GW: water and drying, locally, when it wakes; on the Mac controller, without the cloud) | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya curtain / blind motor | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya thermostat | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya radiator valve | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya fan | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya humidifier | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya air conditioner | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya heater | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya dehumidifier | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya air purifier | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya app scenes | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya Wi-Fi wall switch (multi-gang) | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya Wi-Fi power strip (generic) | 89% | yes | yes | yes | yes | yes | no | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya Wi-Fi smart plug (generic) | 89% | yes | yes | yes | yes | yes | yes (on/off, metering) | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| xiaomi | Xiaomi Smart Camera C200 | 86% | yes | yes | yes | yes | yes | no | bronze | XMC-18 Események; XMC-20 Hang- és fényriasztás [CW100]; XMC-29 A kamera hangja; XMC-31 Két CW100-érték valódi kameráról |
| xiaomi | Xiaomi Mi 360° Camera (1080p) | 86% | yes | yes | yes | yes | yes | in progress (live picture and its sound, cloud events, recording, panning, settings from the UI) | bronze | XMC-18 Események; XMC-20 Hang- és fényriasztás [CW100]; XMC-29 A kamera hangja; XMC-31 Két CW100-érték valódi kameráról |
| xiaomi | Xiaomi Outdoor Camera CW100 Dual | 86% | yes | yes | yes | yes | yes | yes (2026-12-10, from the UI: two lenses, light, night vision, picture settings, motion detection, SD mode, speaker, siren, manual recording, events; Talk and the restart not) | bronze | XMC-18 Események; XMC-20 Hang- és fényriasztás [CW100]; XMC-29 A kamera hangja; XMC-31 Két CW100-érték valódi kameráról |
| xiaomi | Xiaomi camera (other model) | 86% | yes | yes | yes | yes | yes | no | bronze | XMC-18 Események; XMC-20 Hang- és fényriasztás [CW100]; XMC-29 A kamera hangja; XMC-31 Két CW100-érték valódi kameráról |

¹ The owner's strip (model 0x15, firmware 6, Mac controller) reported the full feature set; trying it all from the UI is in progress; which name it advertises was not noted.  
² Probably the product type of the owner's sockets; it was not noted.

## Summary

| | Models | Yes | No |
|---|---|---|---|
| Mock | 153 | 153 | 0 |
| App e2e (added from the UI) | 153 | 153 (run: 153) | 0 |
| DevTool e2e | 153 | 153 | 0 |
| On a real device (yes, partly or in progress) | 153 | 11 | 142 (no, or which model was not noted) |

| | Models | Yes | No | Not applicable |
|---|---|---|---|---|
| Scene | 153 | 111 | 0 | 42 |
| Automation | 153 | 152 | 0 | 1 |

## What automations miss

By driver: what automations cannot reach (`capability.property` or `capability.action`: an action;
"(condition)": a reading or state that cannot be a condition; "n:" is the channel's number), and for which model.

Nothing is missing.

## Planned devices (no driver yet)

Every device is followed in this document, the planned ones too, in the order they will be supported (from the
"A következő eszközök" list of `docs/eszkozok-es-funkciok.md`). When one is done, it moves into the table above
with its models.

| Order | Device | Readiness | State |
|---|---|---|---|
| 1 | Energia: Huawei SmartLogger és SmartGuard (a nagyobb rendszerek adatgyűjtője és back-up doboza) | 0% | planned |
| 2 | Samsung és LG TV | 0% | planned |
| 3 | Általános MQTT-híd (Zigbee2MQTT, Tasmota) | 0% | planned |
| 4 | Roborock / Xiaomi porszívó | 0% | planned |
| 5 | WiZ, Yeelight | 0% | planned |
| 6 | LG ThinQ, Bosch/Siemens Home Connect | 0% | planned |
| 7 | TP-Link Tapo kamerák és csengők | 0% | planned |
| 8 | TP-Link KS240 ventilátor-kapcsoló | 0% | planned |
| 9 | Midea: más eszközfajták (vízmelegítő, mosógép, szárító, hűtő – a `midea` meghajtó új modelljei) | 0% | planned |

## The Dev Tool's e2e not tied to a model (`tests/e2e_devtool.py`)

| Part | Test |
|---|---|
| Live preview (`#/local`) | the header's "On my machine" button, the list of drivers, loading in the browser's Python, the driver rules |
| Editor (`#/editor`) | ED-A1…D15: the wizard, a custom feature, the Check, form ↔ JSON, Python and schema errors, saving and state, unsaved changes, zip there and back, a faulty zip, going on, phone, language |
