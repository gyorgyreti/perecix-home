# Huawei SUN2000 inverter – comparison notes

[Magyar változat](NOTES.hu.md)

Huawei SUN2000 inverters on the local network. The connection is Modbus TCP, in two ways:

- through the **Smart Dongle** (Wi-Fi or LAN, port 502), or
- on the inverter's own Wi-Fi (port 502 on newer firmware, 6607 on older).

The inverter sees the **LUNA2000** battery and the **DTSU666-H** meter wired to it (Modbus unit: 1). Since 0.95.0 over RS485
too (the shared `drivers/_core/modbus.py`: `rtu://`, `serial:`, `modbus://`), and the same driver handles the **EMMA**
energy manager and the **SCharger** car charger too, as separate devices (`emma.py`: their register map).

## Sources

1. **Huawei "SUN2000 MODBUS Interface Definitions"**: the register map.
   - from 30000: the device's data;
   - from 32000: state, alarms, PV, AC, energies;
   - from 37000: battery and meter;
   - between 40000 and 47000: settings.
2. **`huawei-solar-lib`** (in the `../reference/huawei-solar-lib` copy; read only as protocol knowledge):
   - the scales of the registers;
   - the reading limit of 64 registers, with small gaps;
   - the 1 s wait after connecting;
   - the sign-in of Huawei function 0x41 (0x24 challenge, 0x25 user name + HMAC-SHA256(SHA256(password), challenge), in the answer the inverter's own MAC);
   - the "heartbeat" register 49999;
   - the byte order of the period registers (TOU: `H` + 14 × `HHBB`, fixed: `H` + 10 × `HHI`, peak shaving: `H` + 14 × `HHIB`).
3. **Home Assistant `huawei_solar`** (HACS integration, documentation and code):
   - sensors for the inverter, meter, battery and optimizers;
   - switches: charging from the grid, low-consumption mode, back-up island mode, MPPT search, start / stop;
   - selectors: battery mode, surplus PV, peak shaving, back-up voltage, metering of the feed-in limit;
   - numbers: limits, charge levels, power reduction;
   - services:
     - forced charge / discharge by time or by charge;
     - feed-in limit in W / % / zero / DI / reset;
     - TOU, fixed and peak shaving periods;
   - "raising the permission" (installer sign-in).

   Updates: 30 s; the settings every 15 minutes.
4. **File transfer** (by `modbus_pdu.py`, `files.py` of `huawei-solar-lib`, as protocol knowledge): 0x41 / 0x05
   starts it (file type and query; the answer gives the length and the frame size), 0x06 asks for the frames (with a sequence number,
   until the length is reached), 0x0C closes it (the file's CRC, Modbus CRC-16 – the library's byte-swapped comparison means the
   same). 0x45: the optimizers' system information (versions V100–V103), 0x44: real-time data in units of 5
   minutes (we ask for the last 10 minutes, as the FusionSolar app does). With a direct connection it needs a sign-in.
5. **EMMA, SCharger**: the library's `registers.py` (EMMA: 30000–31946 values, 40000–40470 settings; SCharger:
   30000–30519, 40000–40205; the connector ("SmartAcGun") 31000–31041 and 41000–41021 on the unit after the charger) and
   HA's `number.py`, `select.py`, `switch.py` (the limits and the dynamic bounds), the discovery (`config_flow.py`: it
   begins with unit 0, the list of devices from object 0x87 of the "read device identification").
6. **Known bugs (issues, the wiki)**:
   - the inverter accepts only one Modbus connection at a time (the FusionSolar app or another program pushes it out);
   - Modbus TCP has to be turned on in FusionSolar ("Enable (unrestricted)");
   - registers are missing on firmware from before 2023;
   - with a direct connection writing is refused without a sign-in (exception 0x80).

## Comparison and decisions

| Subject | Home Assistant | We |
|---|---|---|
| Model | separate by device (inverter, battery, meter, optimizers) | **one device, with channels**: 1. inverter, 2. meter, 3. battery; what is not there is left out |
| Version | found out at setup | pairing recognises it: single- or three-phase (the model name's `-L…`), whether there is a LUNA2000 (47000 = 2 or there is a capacity); from this one of the four models |
| Sign-in | an option in the setup (installer + password) | the account (`account`, `username`) is optional; if there is none, the factory installer / 00000a before writing; the Smart Dongle refuses 0x41 → no sign-in is needed; refused sign-in: `auth_failed`, "Replace the account" |
| Services | HA services with parameters | settings and buttons: the forced power, time and target charge are numbers, starting is four buttons, stopping one |
| Periods | text by lines | the same form, separated by `;` too (a one-line field); overlap and wrong form: `invalid_value` |
| Limit check | charging / discharging power ≤ the battery's largest | the same |
| Offline | tries again at a fault | offline after three missed readings, the counters stay |
| Battery units, packs | by device | unit 2 and the packs on their own channels (4–10), only what is there (the pack's serial number is not empty); the Smart Dongle's totals on channel 11 |
| Optimizers | a separate device per optimizer, every 5 minutes | a channel per optimizer: 100 + its address (models.json gives 101 as a template, the driver repeats it); the heading is the FusionSolar name, if there is one; of the alarm bits the first one and their number (enum, can be translated); wrong CRC or refusal: the channels are left out, tried again hourly; it does not try a refused account again (it would lock the installer out) |
| RS485 | a serial client in the setup | the addresses of the shared Modbus connection; over RTU byte 4 gives the length of the 0x41 answer (6 + length) |
| EMMA | primary device on unit 0, below it the inverters, chargers | a separate model; adding looks at the model name on unit 0 first (`EMMA…`), then on unit 1; the list of the devices found (unit: type) is on its channel, so that the others can be added |
| SCharger and connector | two devices (charger, "SmartAcGun") | one device: the connector's values and settings on the charger's channel (from the next unit); in kW, as the charger gives it |

## Quirks

- A value of 0xFFFF / 0x7FFF / 0xFFFFFFFF is "no data": we leave it out.
- The timestamps give the inverter's local time in seconds from 1970, without a time zone.
- The meter's power + = fed in; the battery's + = charging (the opposite of GoodWe).
- The bits of the days: bit 0 = Sunday; in the text 1 = Monday … 7 = Sunday.
- Some of the optimizers' alarm bits are repeated on the upper bits (overheating, short circuit…): we count them
  once.
- The file 0x44 may be empty (there is no fresh 5-minute unit): then the channel shows only the information.
- Some of EMMA's counters are 64-bit (u64 / i64); tables longer than 64 registers are read in parts.

## Open questions

- **Not tried on a real inverter** (draft).
- Since 0.95.0 HA's full range is there (`docs/devices-and-features.md` point 17, HW-01–HW-30). Still to be
  proved on a real device (assumptions):
  - the inverter answers on unit 0 too (HA begins with this too), so looking for the EMMA does not slow adding down;
  - the charger's connector is on the unit id after the charger (HA links them this way);
  - through the Smart Dongle the optimizers' file comes without a sign-in too.
- Four models: single- and three-phase, with a LUNA2000 battery and without. The single-phase one without a battery (a model of its own
  since 0.94.1) got the name of the model with a battery until then, with an empty battery channel.

## Capability survey (2026-12-09)

Measure: the `huawei_solar` HACS integration (`../reference/huawei_solar`: sensor, number, select, switch, button) and the
register table of `huawei-solar-lib`. A comparison by machine by register address: whether the address of every `rn.*` entity of the
integration is in our driver (`protocol.py`, `emma.py`; the packs, the MPPT energies and EMMA's meter tables
with addresses computed by a formula).

| Platform | Entity (`rn.*`) | Missing with us |
|---|---|---|
| sensor | 335 | only the SmartLogger's 40xxx / 50000 values and the 32260–32357 values of the SmartLogger's external meter |
| number | 32 | 0 |
| select | 12 | 0 |
| switch | 12 | 0 |
| button | 4 | 0 |

The SmartLogger (the data logger of larger systems) is a separate device: it is among the "Planned devices"
(`docs/devices-and-features.md`, "The next devices"). There is no new gap for the driver's models (SUN2000 single- and three-phase, with a battery
and without, EMMA, SCharger); all 30 HW rows are "Yes". It has not run on a real device yet.
