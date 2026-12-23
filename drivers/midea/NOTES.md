# Midea family air conditioners and dehumidifiers (`drivers/midea`)

Midea makes the Wi-Fi modules of many brands: Midea, Comfee, Ariston AC, Toshiba Lifestyle, Electrolux AC, Carrier
(some), Inventor (some)… They all speak the same local protocol on TCP port 6444 ("M-Smart LAN"). This driver
covers the two kinds in our plan: **air conditioners (device type 0xAC)** and **dehumidifiers (0xA1)**. The other
Midea kinds Home Assistant knows (water heaters, washers, fans, …) are separate devices for later.

## Sources (2026-12-07, read as protocol knowledge only, no code copied)

- Home Assistant core `midea` integration (added in HA 2026.8, library midea-local 15.4.0): its entities per device
  type (climate.py, humidifier.py, switch.py, select.py, sensor.py, binary_sensor.py, button.py), config flow.
- The community `midea_ac` integration (mill1000/midea-ac-py, library msmart-ng 2026.11.1, MIT): AC only, more AC
  features (iECO, breeze modes, cascade, fresh air, custom fan speed, follow me, energy format).
- msmart-ng (mill1000/midea-msmart, MIT): LAN framing, V3 handshake, AC commands, capabilities, cloud token.
- midea-local (midea-lan/midea-local, MIT): AC and A1 message layouts, the new-protocol property tags.
- midea_ac_lan (wuwentao, MIT): notes on the cloud token services being retired.

## Protocol (what we implemented)

- **Discovery:** a fixed 72-byte message (5A 5A 01 11 48 00 92 00 …) to UDP 6445 (and 20086), broadcast or to one
  address. The reply is a V2 packet (or wrapped in 8370 for V3: strip 8 bytes in front, 16 at the end). Device id:
  6 bytes little-endian at packet offset 20. The payload (offset 40 to -16) is AES-128-ECB with md5(SIGN_KEY):
  IP (bytes 0–3, reversed), port (4–5 LE), serial number (8–40), name length (40) and name (`net_ac_XXXX`: the
  device type is the hex after the first `_`). 5A5A = V2, 8370 = V3.
- **V2 packet** (5A 5A): 40-byte header (01 11, total length LE, 20 00, 4 zero, timestamp 8 bytes, device id 8 bytes
  LE, 12 zero), the frame AES-128-ECB + PKCS7 with key md5(SIGN_KEY), then md5(packet + SIGN_KEY).
- **V3 (8370):** a handshake first: type 0 with the 64-byte token; the answer's 32 bytes are AES-256-CBC (zero IV)
  with the 32-byte key from the cloud, checked by its sha256; the session key is that XOR the key (valid 12 h).
  Then each request: 83 70, size BE, 20, pad<<4|6, the plain part (2-byte request id, the V2 packet, random pad)
  AES-256-CBC with the session key, sha256(header + plain part) at the end. Answers are type 3.
- **Frame** (AA): length, device type, 5 zero, protocol version, frame type (02 set, 03 query, 04/05 report);
  the body ends with a message id and a CRC-8 (the Dallas/Maxim table, poly 0x8C reflected); the frame with a
  two's-complement sum over everything after AA.
- **AC:** query 41 81 00 FF 03 FF 00 02 …; the state answer C0 (power, mode, target with half degrees and the
  alternate byte for out-of-range values, fan 0–102, swing bits, turbo, eco, purifier, aux heat, sleep, °F,
  indoor/outdoor temperature (x−50)/2 with a decimal nibble, filter, display, error code, target humidity, freeze
  protection, comfort); capabilities B5 (id LE, size, value; a second query when the answer says so); properties
  B1/B0 (louvre angles, breeze, self clean, rate select, out silent, iECO, cascade, fresh air, buzzer…); group data
  41 21 01 4x (1 compressor, 2 indoor fan, 4 energy, 5 humidity, 7 outdoor power, 11 louvre angles); toggle display
  and follow-me temperature as special 0x41 queries. A set is the whole state (0x40), so the driver keeps the last
  one read and changes only what is asked.
- **Dehumidifier (A1):** query 41 81 00 FF; set 48 with the whole state (power, mode, fan, target humidity, child
  lock, anion, pump, swing, water level, filter reset); the answer: power, mode, fan, target, child lock, anion,
  pump (and whether it has one), filter, tank level, water level setting, humidity, temperature, swing, error.
- **Energy (group 4):** BCD by default (msmart, midea-local); some units binary. We take BCD when it is valid BCD,
  else binary, as midea-local's "analysis method" does per capability.

## Comparison and decisions

| Topic | HA core `midea` | community `midea_ac` | Perecix Home |
|---|---|---|---|
| Setup | discovery, or manual; V3 key from the cloud (own or preset account) | discovery with country; token shown to copy | discovery; V3: the maker's app account once (MSmartHome); V2: nothing |
| AC presets | comfort, eco, boost, sleep, away (fixed) | sleep, away, eco, ieco, boost per mode and capability | all six, narrowed by the unit's capabilities |
| Fan | silent…full, auto | the unit's speeds + custom % | the unit's speeds (our 5-bar names) + custom % when it has it |
| Louvres | swing on/off both ways + angle selects | the same + louvre angle sensors | swing and the five angles in one choice per direction (the climate view's drawn louvres) |
| Extras | aux heat, prompt tone, display, out silent, smart eye, anion, sound, self clean, rate select, filter reset, sensors | breeze, cascade, flash, fresh air, purifier, aux mode, follow me, self clean, diagnostics | all of both |
| Dehumidifier | humidifier entity: modes, target 35–85; fan, water level, pump, child lock, anion, prompt tone, tank, filter | – | all of HA core |

- **Local only after adding.** The cloud is used once, while adding a V3 unit, to get its token and key with the
  user's own MSmartHome account. We never use built-in or shared accounts (msmart-ng ships some): it is the user's
  own unit. The token and key are kept as the device record's key (`3:ac:<unit id>:<token + key, base64>`: 64 + 32
  bytes give 128 characters, the whole key stays under 200); a V2 unit's key is `2:<kind>:<unit id>:`. The unit id is
  in the key because a contributed driver's record keeps only key, address, ip and product (no extra).
- **The cloud's app keys** (MSmartHome app id 1010, its HMAC/IOT/login keys) are the maker's app's own, as every
  integration uses them; they identify the app, not us. Decided with the owner (2026-12-07): we use them as Home
  Assistant does (only while adding a V3 unit, with the user's own account, the password not stored), and ask Midea
  for official access before v1.0.
- **The prompt tone** is not reported by the units: the driver keeps it (on by default, as the remote) and sends it
  with every command, as HA does (a "restore" switch).
- **The swing and the angle in one choice:** `default` = no swing, no fixed angle (the unit's own); `full_swing` =
  swinging; the five fixed positions = the angle property (1, 25, 50, 75, 100). A unit without angles offers
  default and full swing only.
- **Slow data** (energy, the diagnostic groups) is read once a minute, the state and the properties at every read.

## Quirks

- A set is always the whole state: a command before the first read reads first.
- The display is toggled, not set: the driver sends the toggle only when the reported state differs.
- `out_silent` must be sent as 3 (1 gives a firmware error, per midea-local).
- Breeze-away direction is only taken together with a breeze command (msmart).
- The cloud's token services are being retired by Midea (midea_ac_lan README): a unit added now keeps working
  locally, but adding a new V3 unit may stop working one day. A re-paired unit gets a new token.

## Open questions

- Not tried on a real unit (none at hand): the frames follow the sources above; the mock speaks the same frames
  (V2 and V3 with real encryption) so our encoder and decoder agree with each other, not yet with a unit.
- The cloud login (MSmartHome) is written from msmart-ng's description and not run against the real cloud.
- iECO's value layout (msmart: `[0, …]` + 10 zero bytes) is uncertain; we send `[0, on]` + 10 zero bytes.
- The maker's app keys: used for now (see Decisions); official access from Midea is planned before v1.0. If Midea
  changes the keys, new V3 units cannot be added until we update (added units keep working locally).
- Midea's newer API v2 units (HA: "partially supported") and the 0xCC commercial units are not covered.

## Képességfelmérés (2026-12-09)

Sources re-read on 2026-12-09: HA core `midea` (dev: climate, humidifier, switch, select, sensor, binary_sensor,
button, diagnostics, config_flow; no AC/A1 number or fan entity, no custom service, no options flow) and the
community `midea_ac` (main: climate with the `set_follow_me` / `send_follow_me_temperature` services, switch,
select, sensor, binary_sensor, number, button; AC only, its options). No real unit at hand: the "real" column is empty.

### Midea air conditioner (0xAC)

| Feature | Protocol | Values | HA core / midea_ac | Ours |
|---|---|---|---|---|
| Power, mode | C0 power, mode (B5 narrows) | auto, cool, dry, heat, fan; off | both | Igen |
| Target temperature | C0 target (+ half degree) | 16–30 °C (B5 min/max), 0.5 or 1 step | both | Igen |
| Smart dry with target humidity | mode smart dry, target humidity | 30–80 % | midea_ac | Igen (number, in dry mode) |
| Fan | C0 fan 0–102 | silent…full, auto; custom % | both (midea_ac: number) | Igen (5 bars + auto; % when the unit has custom speed) |
| Presets | eco, turbo, sleep, freeze protection, comfort, iECO | per mode and capability | both (comfort: core; ieco: midea_ac) | Igen (all six, narrowed by capabilities) |
| Swing and louvre angles | C0 swing bits; B1 angles | off/vertical/horizontal/both; five angles each way | core: swing + angle selects; midea_ac: angle selects (reversible) | Igen (swing and angle in one choice per direction) |
| Display | toggle (0x41 special) | on/off | both | Igen |
| Ioniser / purifier | C0 purifier | on/off | core `anion`; midea_ac purifier on/off **and multi-mode select** | Részben: on/off only (the multi-mode purifier: MIDEA-24) |
| Aux heating | aux mode | off / aux / aux only | both | Igen |
| Breeze away / mild / breezeless, direction | B1 | | midea_ac | Igen |
| Cascade airflow | B1 | | midea_ac | Igen |
| Flash cool | | | midea_ac | Igen |
| Fresh air | B1 | levels | (core: no; midea_ac: in its library) | Igen |
| Rate select (power limit) | B1 | levels | both | Igen |
| Smart eye, self clean, outdoor silent, sound | B1 | on/off | core | Igen |
| Self clean start / running | | button, binary | midea_ac | Igen (switch shows and starts it) |
| Prompt tone | sent with each command | on/off, never reported | core (restore switch), midea_ac option | Igen (kept by the driver) |
| Follow me + room temperature | 0x41 special | on/off, 0–37 °C | midea_ac services | Igen |
| °F on the unit | C0 | on/off | midea_ac (follows HA's units) | Igen (switch) |
| Indoor / outdoor temperature, humidity | C0, group 5 | °C, % | both | Igen |
| Energy (total, this run), power | group 4 (BCD or binary) | kWh, W | both (midea_ac: format option) | Igen (format detected) |
| Filter alert, reset | C0, command | | both | Igen |
| Error code, PMV | C0 | | core (PMV off by default), midea_ac (error code attribute) | Igen |
| Group 1, 2, 5, 7, 11 diagnostics | 41 21 01 4x | compressor Hz/A/V, coils, discharge, fan rpm, pump, defrost, outdoor power, louvre angles | midea_ac (off by default) | Igen |
| Compressor power and temperature, evaporator and condenser temperature, water in/out | (core sensor list, presence-gated) | W, °C | core, only if the library reports them | Igen (2026-12-10: group 7 = compressor power, group 1 = discharge, evaporator, condenser; water in/out is not an AC value; MIDEA-25) — was: Nem (MIDEA-25: which AC units and which frame give them is to be checked in midea-local) |
| Child lock | | | core lists it for many kinds; for AC not certain | – (check with MIDEA-25) |
| Diagnostics | | raw attributes (token, key redacted) | both | Igen |
| Options: temperature step, fan step, reversed horizontal angles, capability overrides, fan-only workaround, update interval | | | midea_ac | – (the unit's capabilities decide; no per-unit tuning offered; MIDEA-S idea if asked) |

### Midea dehumidifier (0xA1)

| Feature | Protocol | Values | HA core | Ours |
|---|---|---|---|---|
| Power, mode | 48 / answer | modes per unit (set, continuous, smart, clothes dry, shoes dry…) | humidifier | Igen |
| Target humidity | | 35–85 % | humidifier | Igen |
| Current humidity, temperature | answer | | sensors | Igen |
| Fan speed | | unit's speeds | select | Igen |
| Water level setting, tank level, tank full | | | select, sensor, binary | Igen |
| Pump | | on/off (if it has one) | switch | Igen |
| Pump running | | binary | `water_pump_running` | – (2026-12-10: `water_pump_running` is the AC's condensate pump, group 2 byte 8 bit 4, which we read; the A1 tells only its pump switch and whether it has one, byte 9 bits 3/4, both ours; MIDEA-26) |
| Child lock, ioniser, swing, prompt tone | | | switches | Igen |
| Filter alert, reset, error code | | | binary | Igen |
| Diagnostics | | | yes | Igen |

Summary: HA parity except MIDEA-24 (multi-mode purifier), MIDEA-25 (the extra sensors HA core shows when the library
has them) and MIDEA-26 (the dehumidifier's pump-running state). midea_ac's per-unit tuning options are not offered:
our driver reads the unit's capabilities instead.

### Utóellenőrzés (2026-12-10)

- MIDEA-24 (többfokozatú tisztító): a `midea_ac` `select.py` egy `PurifierMode` felsorolást és
  `supported_purifier_modes`-t használ, de az msmart-ng fő ágában és az általa rögzített 2026.11.1-es kiadásban
  (`device.py`, `command.py`) egyik sincs: a tisztító ott be/ki (C0 / 40 payload[9] 0x20; B5 0x021E = 1: van
  tisztító; a 0x021E tulajdonság nincs a támogatottak közt). Forrás nélkül nem készül; ha egy későbbi kiadás
  megmutatja a fokozatok kódolását, akkor.
- MIDEA-25: a 41 21 01 4x csoportok (1: kompresszor Hz / A / V, T1–T4, nyomóoldal; 2: beltéri ventilátor, a
  kondenzvíz-szivattyú jár; 5: páratartalom, leolvasztás; 7: kültéri egység teljesítménye W) mind megvannak.
- MIDEA-26: lásd fent.
