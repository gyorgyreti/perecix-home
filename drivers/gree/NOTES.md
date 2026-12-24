# Gree – notes

[Magyar változat](NOTES.hu.md)

## What this is

Local control of Wi-Fi air conditioners made by Gree (Gree, Cooper&Hunter and other brands fitted with a Gree module), over UDP
(port 7000), without a cloud and an account.

## How others solve it (a source of ideas, not a dependency)

- **Home Assistant `gree` integration** (built on the `greeclimate` library): discovery with a broadcast `scan`, `bind` for the
  unit's own key, then polling (`status`) and command (`cmd`). Old firmware is AES-ECB, newer (from about version V1.21 of the
  module) AES-GCM, with a fixed IV and associated data; the `tag` field of the answer shows it.
- **Gree+ app:** it uses the same local protocol on the LAN, so after pairing the unit can be controlled locally too.
- **Known bugs of the others:** on some firmware `bind` gives back the old key with GCM too; `TemSen`
  is shifted by +40 on some units and not on others (`room_temperature` handles both); a unit reset
  in the Gree+ app gets a new key, then it has to be paired again (`protocol_error`).

## Our own decisions

- One air conditioner is one channel, with one `climate` capability. "off" is one of the modes (Pow 0): on the UI the mode selector
  turns it off instead of a switch.
- Fan: auto + 5 speeds. Turbo (`Tur`) is a preset, quiet (`Quiet`: 2 on, 0 off) a switch, as in HA.
- Presets (`preset_mode`, HA's names): `none`, `eco` (`SvSt`), `away` (`StHt`, frost protection heating at 8 °C), `boost`
  (`Tur`), `sleep` (`SwhSlp` and `SlpMod` together). One at a time: choosing one turns the others off. When reading, HA's
  order decides if several are on (frost protection, eco, sleep, turbo).
- Switches: display (`Lig`), quiet (`Quiet`), fresh air (`Air`), X-Fan (`Blo`), ionizer (`Health`). If the unit's
  status does not give the column, `null` (the UI does not show it).
- Source (2026-11-29): HA's `gree` integration (climate.py, switch.py) and greeclimate's column names, only
  as protocol knowledge.
- Target temperature in whole degrees, 16–30 °C (the catalog's `climate` capability has been `range_from_options` since 0.61.0).
- Discovery: the unit does not announce itself over mDNS, it only answers the `scan` question. The shared discovery's new source,
  `udp_scan` (manifest), asks by broadcast on port 7000 every 30 seconds and when "Add a device" is opened;
  the driver's `discover` reads the answers. A unit found can be added with one click (pairing is the same:
  `identify` + `bind`). HA looks for it in the same way (broadcast `scan`, in greeclimate).
- The device's address is its MAC: if the router gives a new IP, the next discovery finds it by the MAC, and the record's IP
  follows it (`real_devices._seen`). Adding by address (`address`) is still there, if the broadcast does not get through (another
  subnet, broadcast forbidden).
- Louvres: `SwUpDn` (12 positions) and `SwingLfRig` (7 positions) as the `swing_mode` and
  `swing_horizontal_mode` properties of the `climate` capability (HA's naming); if the unit's status gives no such column, `null`
  (it has no such louvre), an unknown value is read as the default position.
- The encryption is in the connection (`GreeConnection.ask`), the driver handles plain messages: so it runs on the mock in the browser
  editor too, without an encryption library.
- Not push: the controller asks for the state every 5 seconds (the unit sends nothing by itself).

## To check on a real unit

- 2026-11-29: two real units answered the broadcast `scan` (V1.2.1 firmware, ECB encryption). Their `model` field
  is only "gree", their name is a factory id of 8 hex digits; the discovery does not show these (the user gives a name).

- The firmware's encryption (ECB or GCM) and the answer to `bind`.
- The shift of `TemSen` on the given type.
- Whether the Turbo and Quiet columns (`Tur`, `Quiet`) are there on every type.

Command line: `python -m drivers.gree find`, `pair <ip>`, `status <ip> <key> [gcm]`, `set ...` (only when asked).

## Capability survey (2026-12-09)

Sources: HA's `gree` integration (dev branch: climate.py, switch.py, const.py, coordinator.py, diagnostics.py,
manifest.json; only the `climate` and `switch` platforms, no service of its own), greeclimate's `device.py` (the
`Props` columns; HA pins 4.3.1, its master branch is newer), our own protocol description. There is no real unit at hand
now (on 2026-11-29 two real units answered `scan` and `bind`, V1.2.1, ECB); so the "on a real one"
column is empty. There is one model ("Gree air conditioner"): every air conditioner fitted with a Gree module speaks the same
protocol, a missing column is `null`.

| Feature | Column | Values | HA | Ours |
|---|---|---|---|---|
| On/off | `Pow` | 0 / 1 | hvac `off` | Yes ("Off" in the mode selector, and the card's button) |
| Mode | `Mod` | 0 auto, 1 cooling, 2 drying, 3 fan, 4 heating | yes | Yes |
| Target temperature | `SetTem` | whole degree, 16–30 °C | yes (step 1) | Yes |
| Room temperature | `TemSen` | °C, shifted by +40 on some units | yes | Yes (reads both forms) |
| Temperature unit | `TemUn` | 0 °C, 1 °F | yes: works in °F on a °F unit | **No**: `TemUn` = 0 when writing, the display of a °F unit changes to °C (GREE-18) |
| Half degree in °F | `TemRec` | bit | no | not needed (whole degrees in °C) |
| Fan | `WdSpd` | 0 auto, 1–5 | yes (6 speeds) | Yes |
| Vertical louvre | `SwUpDn` | 0–11 | yes | Yes (drawn positions) |
| Horizontal louvre | `SwingLfRig` | 0–6 | yes | Yes |
| Eco | `SvSt` | bool | preset `eco` | Yes (Preset) |
| 8 °C frost protection | `StHt` | bool | preset `away` | Yes (Preset) |
| Turbo | `Tur` | bool | preset `boost` | Yes (Preset) |
| Sleep | `SwhSlp` (+ `SlpMod`) | bool | preset `sleep` (only `SwhSlp`) | Yes (writes both) |
| Display light | `Lig` | bool | switch | Yes |
| Quiet | `Quiet` | 0 / 2 | switch | Yes |
| Fresh air | `Air` | bool | switch | Yes (if the unit gives it) |
| X-Fan | `Blo` | bool | switch | Yes (if the unit gives it) |
| Ionizer | `Health` | bool | switch (disabled by default) | Yes (if the unit gives it) |
| Discovery | broadcast `scan` | 7000/UDP | every 300 s, with DHCP MAC prefixes too | Yes (every 30 s and when the add window is opened) |
| Following a new IP | MAC | | yes (at discovery) | Yes |
| Unreachable | | | after 2 timeouts | Yes (the controller's shared rule) |
| Diagnostics | | the raw columns | yes (`raw_properties`) | Yes (the columns are in the driver's diagnostics) |
| Dehumidifier columns | `Dwet`, `DwatSen`, `Dfltr`, `DwatFul`, `Dmod` | | no (those of Gree's dehumidifiers) | – (another product; if such a device comes, a separate model) |
| Unknown | `HeatCoolType` | ? | no | – |
| Heat pump water heater data | greeclimate's "capability" names (water in/out temperature, tank) | | no | – (another product) |
| Beep (buzzer) | by profile | | no | – (nor in HA; as an idea: GREE-S5) |

Summary: every Gree feature of HA is there, with one exception: the °F unit (GREE-18, until now an idea:
GREE-S1). Beyond this ours asks more often (5 s, HA 60 s), and automations can set every setting.

### GREE-18 (2026-12-10)

`SetTem` is always °C (whole degrees) in the protocol; `TemUn` only tells what the indoor unit's display shows
(0: °C, 1: °F). Earlier every write of the target temperature sent `TemUn = 0` too, which changed the display of a unit
set to °F to °C. Now the display's unit is a separate setting (the temperature unit on the device), and writing the
target temperature does not touch it. `TemRec` (the rounding bit for °F) is not needed: the UI sets it in °C.
