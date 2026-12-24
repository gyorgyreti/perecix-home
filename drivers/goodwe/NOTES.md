# GoodWe inverter – comparison notes

[Magyar változat](NOTES.hu.md)

GoodWe inverters on the local network, through their Wi-Fi or LAN dongle. Four families, four models:

- **ET**: the ET, EH, BT, BH hybrids (and their relatives), Modbus address `0xF7`;
- **ES**: the older ES, EM, BP hybrids, with their own AA55 protocol;
- **DT**: three-phase grid inverters (DT, SDT), Modbus address `0x7F`;
- **MS**: the single-phase grid inverters (MS, D-NS, XS). This is the same DT map, only with one phase.

## Sources

1. **GoodWe Modbus descriptions** (ET/EH/BT/BH "Modbus Protocol", DT/SDT "Modbus-RTU"): the register maps
   (35000 info, 35100 running data, 36000 meter, 37000 BMS, 45000–47999 settings; DT: 30001 info, 30100 running
   data, 40000 settings).
2. **The `goodwe` Python library** (the base of HA's integration, in the `../reference/goodwe` copy; read only
   as protocol knowledge). From it:
   - the dongle's frame: UDP 8899, it answers the Modbus RTU request with an "AA55" prefix;
   - the ES family's "AA55C07F" protocol (code, length, data, 16-bit sum);
   - recognising the family by the serial number tags;
   - the byte order of the eco groups (V1 and V2);
   - the discovery message: "WIFIKIT-214028-READ" to UDP 48899.
3. **Home Assistant `goodwe`** (documentation and code):
   - entities: every running value;
   - mode selector;
   - feed-in limit (W, % on the three-phase DT);
   - depth of discharge;
   - battery charging current;
   - clock sync button.

   Updated every 10 s. It goes offline after three missed UDP answers. At night the energies stay, the daily ones
   are reset at midnight.
4. **Known bugs (HA and goodwe issues):**
   - at night a grid inverter turns off, this is not a fault;
   - UDP can get lost;
   - on old dongle firmware there is no Modbus TCP;
   - the ES family does not answer Modbus RTU;
   - on some ET firmware the eco V2 group is missing, then V1 is needed;
   - the mode looks like "eco" after eco_charge/discharge too, because it is the same register.

## Comparison and decisions

| Subject | Home Assistant | We |
|---|---|---|
| Model | one device, many sensors | **one device, with channels**: 1. inverter, 2. Smart Meter, 3. battery, 4. back-up, 5. grid |
| Recognising the family | the goodwe library tries the families one after the other | the AA55 device info first (every family answers it over UDP), then the info block of ET and DT; the serial number's tag decides; the model comes from this, the user does not choose |
| Transport | UDP 8899 or Modbus TCP 502 | in the address: `host` (UDP) or `host:502` (TCP); ES is UDP only |
| Discovery | none (only an address) | **`udp_scan`**: "WIFIKIT-214028-READ" to 48899, the answer "ip,mac,name" → in the "Visible now" list |
| Offline | after 3 lost polls | the same; until then the last data stays |
| Night | the counters stay, the daily ones are 0 after midnight | the same |
| Modes | general, off_grid, backup, eco, peak_shaving, self_use, eco_charge, eco_discharge | the same (ES: the first four and the eco charge/discharge) |
| Eco charge/discharge | an all-day eco group with ±100% power, up to 100% SoC | the same (V2, if there is none: V1) |
| Feed-in limit | W; % on the three-phase DT | the same, and on DT/MS/ET a separate switch for its enable |
| Depth of discharge | 0–99% (the min. SoC is 100 − value) | the same |
| Clock | "Synchronize clock" button | "Synchronise the clock" button (`button`, `driver.action: sync_clock`); ES has none |
| Faults | a list of the fault bits | the text of the highest fault bit (English and Hungarian), the raw bits too |

## Quirks

- ET's running block is 125 registers; some ETs know fewer. The driver remembers a missing block (battery, meter energies)
  (`absent`), and does not ask for it again. The old meter gives 45 registers instead of 58.
- The signs: the grid + feeding in, − taking; the battery + discharging, − charging.
- ES's answers are byte blocks; the 16-bit sum is not a CRC.
- DT does not answer at all at night.

## Open questions

- **Not tried on a real inverter** (draft): the protocol is proved by the mock and the tests of the real connection (UDP and Modbus
  TCP to the mock's local server).
- Some registers of the rare ET versions (e.g. the 50 kW BTN) may differ; these go into the `quirks` list if
  somebody reports them.

## Capability survey (2026-12-09)

Measure: HA's `goodwe` integration (`../reference/ha-core`: sensor from the running sensors of the `goodwe` library; number:
`grid_export_limit`, `battery_discharge_depth`, `battery_charge_current`; select: `operation_mode`; button:
`synchronize_clock`) and the family tables of the `goodwe` library (`../reference/goodwe`). A comparison by machine by register address and
name (the tables of `protocol.py`). The library's "settings" group (e.g. `comm_address`, `eco_mode_1…4`, `bms_*`,
`peak_shaving_*`) is not an entity in HA, only a value read behind the four settings above.

| Area (HA) | Ours | Row |
|---|---|---|
| number, select, button (the four settings and the clock) | Yes | GW-12–16 |
| ET running values: PV1–4, grid, inverter, energies, load, back-up, faults | Yes | GW-04–07, 10, 11 |
| ET battery (`__all_sensors_battery`) | Yes | GW-09 |
| ET second battery (`battery2`: 35262–35266, 39000–39011, the extended part) | **No** | GW-21 |
| ET further PV inputs and MPPTs (PV5–16: 35304–35327; power and current per MPPT: 35337–35352) | **No** | GW-22 |
| ET the inverter's reactive and apparent power per phase (35353–35363) | **No** (the sum is there) | GW-22 |
| ET Smart Meter (`__all_sensors_meter`) | Yes; instead of the extended meter's 32-bit powers per phase (36019–36039) the 16-bit ones | GW-08 |
| ET second meter (`meter2`: 36045, 36051) | **No** | GW-23 |
| DT running values | Yes, except the leakage current (`leakage_current`, 30210) | GW-24 |
| ES running values | Yes | GW-04–11 |

### GW-21…24 (2026-12-10)

By the blocks of the `goodwe` library (`../reference/goodwe/goodwe/et.py`, `dt.py`), as knowledge: 2nd battery 39000+ (22
registers) and 35262+ (6), MPPT block 35301+ (61: total PV, `pv_channel`, PV5–16, MPPT1–8, reactive L1–L3, apparent
L1), 2nd meter 36045 (s32, W), 36051 (state), DT leakage current 30210 (s16, mA). The library asks for these by the model
(2 batteries, ≥ 25 kW, platform 745, ≥ 15 kW); we try them, and where the inverter refuses, we don't ask for that block
any more. Those beyond the PV inputs and MPPTs by `pv_channel` are left out (the block gives 0 there).
DT's leakage current is after the library's meter block of 15 registers: we ask for 16, and at a refusal for 15.
