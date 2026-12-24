# Triones – comparison notes

[Magyar változat](NOTES.hu.md)

## Sources

1. **Maker:** there is no public description. The protocol is known from the traffic of the HappyLighting app and from open descriptions (see the header of `protocol.py`).
2. **Home Assistant `led_ble`** (`reference/home-assistant/homeassistant/components/led_ble`). Used only as an idea, its code was not taken over.
   - Discovery works by the BLE `local_name`. Beside Triones the same integration handles devices named `LEDnet*`, `BLE-LED*`, `LEDBLE*`, `LEDBlue*`, `Dream~*`, `QHM-*`, `AP-*`, `LD-0003` and `Trick-*` too. Some of these speak other bytes, so we list only `Triones*`, `LEDBlue*` and `LEDBLE*`.
   - Colour modes: `RGB` and `WHITE`. The separate white channel (`56 00 00 00 WW 0F AA`) is already known by our `protocol.white_command`, but it is not out as a capability yet. If an RGBW strip comes, it will become an `rgbw` colour mode.
   - The speed of the effects is 50 by default there, the same as with us.

## Quirks

- **The RGB mode has no brightness of its own.** The brightness is the scaled-down colour. So the driver keeps the full colour and the brightness separately: if it computed them back from the scaled-down colour, every round would add a rounding error.
- **Some versions do not answer the state request** (`EF 01 77`). Then the capability becomes `assumed`. The mock can imitate this with the `answers_status=False` setting.
- **It allows only one connection at a time.** If the phone app is open, the controller can't connect (`unreachable`).
- **There are two versions of the characteristics:** FFD9/FFD4 and FFE9/FFE4. Which one a device has turns out after connecting.

## Open questions

- The answers in `fixtures/status.json` were made in the format of the real answer. They have to be replaced with real answers recorded on the Mac.
- Music and microphone mode are not in our protocol yet.

## Capability survey (2026-12-09)

Measure: HA's `led_ble` integration (light entity: RGB and white colour mode, brightness, effects from the library's list, the
numbered effects of the Dream family; discovery from the BLE name; connection over the machine's own Bluetooth or through an ESPHome
Bluetooth proxy). 10 name family models, the protocol is shared. Real device: the 0x15 model (Mac controller).

| Area (HA) | Models | Ours | Row |
|---|---|---|---|
| discovery by `local_name`, adding | all | Yes | LEDBLE-01, 02 |
| GATT versions | all | Yes | LEDBLE-03 |
| on/off, RGB, brightness, white mode | all | Yes | LEDBLE-04–07 |
| effects (20 built in; Dream: 255) | all; Dream | Yes | LEDBLE-08, 09 |
| reading the state, updating, unreachable, model and firmware | all | Yes | LEDBLE-10–13 |
| connection through a remote Bluetooth proxy (in HA an ESPHome proxy) | all | Yes (2026-12-10, simulated: `drivers/esphome_proxy`; the `Controller` connects through the proxy if a proxy hears the strip) | LEDBLE-14 |

Beyond HA: music and microphone mode, the speed of the effect on the UI (fixed at 50 in HA).
