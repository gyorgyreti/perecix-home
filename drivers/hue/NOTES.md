# Philips Hue – comparison notes

[Magyar változat](NOTES.hu.md)

## Sources

1. **Maker:** the CLIP v2 API described on Hue's developer site (developers.meethue.com, with registration): HTTPS on the bridge, `hue-application-key` header, resources under `/clip/v2/resource/<type>`, changes on the `/eventstream/clip/v2` SSE stream. Pairing is the old v1 `POST /api` (`devicetype`, `generateclientkey`), for 30 seconds after pressing the bridge's button.
2. **Home Assistant `hue` + `aiohue`:** with a v2 bridge it uses CLIP v2 and the event stream (push), the lamps are the `light` resources; it sends the colour in xy, the colour temperature in mireds. We only read it.
2b. **HA maps the v2 resources like this:** light (effects, flash = identify / breathe, transition =
   `dynamics.duration`), grouped_light (rooms, zones), scene and smart_scene (scene entities, `dynamic` recall),
   binary_sensor (motion, contact, tamper, entertainment active, Zigbee), sensor (temperature, light_level, battery),
   switch (`enabled` of the sensors, the behavior_instances), event (button, relative_rotary). We give the same
   (only read, to understand the protocol).
3. **openHAB `hue` binding:** its API v2 mode uses SSE in the same way; the "connection broke → read everything again" pattern is from it.
4. **diyHue:** for the form of the bridge emulation's answers (to check the mock).

## Decisions

- **One bridge = one device, the lamps are channels.** A channel's number is the lamp's v1 id (`id_v1: "/lights/3"` → 3), which is permanent on the bridge; the v2 UUID is not a number, and the channel model expects a number. With the "channels on separate tiles" switch every lamp can get its own tile.
- **Colour modes from the lamp's resource:** `color` → `rgb` (and `color_temp`, if there is `color_temperature` too), only `color_temperature` → `color_temp`, only `dimming` → `brightness`, otherwise `onoff`.
- **Colour:** the catalog expects `#rrggbb`; xy ↔ sRGB conversion (D65), the brightness is a separate property. The bridge does the gamut correction itself (it cuts the xy asked for to the lamp's gamut).
- **Colour temperature:** kelvin ↔ mired (10⁶ / K), kept within the limits of the lamp's `mirek_schema`. Which mode is active: `mirek_valid` decides (false after setting a colour), and what was last set from here.
- **Push:** the event stream brings every change (those of the Hue app and the wall switch too). If the stream goes silent (90 s) or breaks, it reconnects, and reads everything again.
- **The application key** is in the controller's device record (`key`), it does not get into the browser or the diagnostics.

- **Every resource with one request** (`GET /clip/v2/resource`), the event stream runs into the same table (by id).
- **Channels:** lamp = its v1 number; room/zone = 1000 + its v1 group number; sensor, switch = 2000 + the
  smallest v1 sensor number (a device that gets no v1 number, e.g. the Secure contact sensor: 3001–4000, from its
  id, at a collision the next free one); the bridge itself = 3000. The address (Address) allows at most 4096 channels and
  1024 instances, the central a device with at most 512 channels (earlier 16: a larger Hue system
  would have failed on this).
- **Scenes:** a "Scene" list per room (`enum` + `titles`): its value is the scene's id (stable),
  `<id>:dynamic` the dynamic recall (`recall.action = dynamic_palette`, if the scene has a palette), the smart
  scene's id (`smart_scene` `recall.action = activate`). HA gives the same with scene entities.
- **Buttons:** an `event` per button (instance = `control_id`, its label "Button n"), the Tap dial's dial is instance 10.
  The connection counts the presses between two readings (`_count`, `_at`), so that none is lost.
- **State of the rooms:** on/off and brightness from the `grouped_light`; the colour and colour temperature from the first member that is
  on and can do it (the bridge does not give back the group's colour).
- **Effects:** `effects_v2` (with speed), if there is none, the old `effects`; sunrise/sunset is
  `timed_effects` (30 minutes). Identifying is `identify`, the long flash `alert: breathe`.

## Quirks

- The bridge's certificate is signed by Signify's own CA (CN = bridge id); we don't ship the CA, so we don't check the certificate, the key is the identification.
- The Hue Bridge v1 (round, BSB001) does not know CLIP v2; it is not supported (`modelid` BSB002 = the square v2).
- The bridge can take about 10 lamp commands per second; so a dragged colour/brightness (live value) goes by "the newest wins".

## Open questions

- **Made blind (`draft`):** it has not run on a real bridge yet. To be checked: the keep-alive of the SSE stream, how `mirek_valid` behaves at a change of colour, the time window after pressing the button.
- **The V1 (round) bridge** is not there: another API (v1, polling), not updated since 2020.
- **"Transition"** is in the driver's memory (0 after the controller restarts); in HA too it is a parameter per command.

## Capability survey (2026-12-09)

Measure: the v2 part of HA's `hue` integration (dev branch, 2026-12-09: sensor, binary_sensor, select, light, hue_event,
services.yaml; as protocol knowledge). One model (Hue bridge v2 with its lamps, sensors, buttons). We did not connect a real
device; the rows are in the Hue part of `docs/devices-and-features.md`.

| Area (HA v2) | Ours | Row |
|---|---|---|
| light: on/off, brightness, XY colour, colour temperature within the mired range, transition, flash (identify / breathe), effects and timed effects | Yes | HUE-03, 04, 06–08 |
| a gradient lamp's colour per point (HA: hidden `Segment n` lamps, only colour and transition) | Yes (a channel per point, `GRADIENT_BASE` 5000 + lamp·10 + point; the PUT sends the full `gradient.points` list, the colour of the other points stays; the `gradient.mode` setting) | HUE-21 |
| rooms, zones (grouped light) | Yes | HUE-10 |
| select "active scene" per room and zone, smart scenes | Yes | HUE-11 |
| `hue.activate_scene`: `transition`, `dynamic` | Yes | HUE-06, 11 |
| `hue.activate_scene`: `scene_customization` (`speed` 0–100, `brightness` 1–255) | Yes (two settings of the room; the recall with `dimming.brightness`, for a dynamic scene a PUT of the scene's `speed` before it) | HUE-24 |
| motion, camera_motion, temperature, light_level, contact, tamper | Yes | HUE-12–14 |
| grouped_motion, grouped_light_level (per room / zone, if there is more than one sensor) | Yes (`sensor:motion` and `sensor:illuminance` on the channel of the room / zone) | HUE-22 |
| security_area_motion / convenience_area_motion (MotionAware: motion from the lamps) | Yes (`AREA_BASE` 4001+ per area; 1 is the everyday, 2 the security motion; stopped area: no value) | HUE-23 |
| hue_event: buttons (`button_report`), relative_rotary | Yes | HUE-15 |
| device_power (battery, `battery_state`) | Yes | HUE-16 |
| zigbee_connectivity: connected / disconnected / connectivity_issue / unidirectional_incoming | Yes (beside the binary one a "Zigbee link" enum with the four states) | HUE-25 |
| entertainment_configuration (whether it runs) | Yes | HUE-18 |
| option: "Ignore connectivity status" for chosen devices | Yes, by design (the Zigbee state is only diagnostics; whether the device can be reached is the bridge's) | HUE-26 |
| behavior_instance (Hue's automations on/off), firmware | Yes (not seen in HA's source today, from an older version) | HUE-19 |
| V1 bridge (polling) | No | HUE-20 |
