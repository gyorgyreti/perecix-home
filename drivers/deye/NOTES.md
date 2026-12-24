# Deye inverter – comparison notes

[Magyar változat](NOTES.hu.md)

Deye inverters on the local network, through their Solarman data logger (Wi-Fi or LAN stick; built in on the microinverter):

- single-phase hybrids (SUN-…K-SG0xLP1),
- three-phase hybrids with a low (SG0xLP3) and a high voltage (SG01HP3) battery,
- string inverters (SUN-…K-G0x),
- microinverters (SUN-M…G3/G4, SUN600/800G3).

## Sources

1. **Deye Modbus protocol** (V104 / V105 / V118, referred to in ha-solarman's definitions): the register map
   by family. Register 0 is the family; 32-bit values begin with the low word; the temperature is `(raw − 1000) / 10`.
2. **Solarman V5** (the documentation of `pysolarmanv5`, under `../reference`; read only as protocol knowledge):
   - the frame: `A5`, length, `10 45`, sequence number, the logger's serial number, `02`, timestamps, the Modbus RTU frame,
     checksum, `15`;
   - the answer `10 15`, with a 14-byte header;
   - the logger's own frames (heartbeat, report) may come in between.
3. **Home Assistant `ha-solarman`** (HACS integration, in the `../reference/ha-solarman` copy):
   - the Deye definitions: `deye_hybrid.yaml` (single-phase), `deye_p3.yaml` (three-phase, `mod` chooses the scales of LP3 /
     HP3), `deye_string.yaml`, `deye_micro.yaml`;
   - discovery: the "WIFIKIT-214028-READ" question to UDP 48899, the answer "ip,mac,serial number";
   - updates: 60 s, the settings 5 minutes, some of the data hourly.
4. **Known bugs (issues)**:
   - the string and the microinverter sleep at night: the logger gives an empty answer;
   - the logger can take a few connections at a time; the Solarman cloud uses it too;
   - old loggers (before LSW-3) send only to the cloud, and don't answer locally;
   - the three-phase high voltage version (HP3) gives some of its powers in 10 W, and the battery's voltage in 0.1 V.

## Comparison and decisions

| Subject | Home Assistant | We |
|---|---|---|
| Model | the user chooses a definition (and a `mod`) | **pairing recognises it** from register 0; the driver itself chooses the scales of LP3 / HP3 |
| The logger's serial number | in the setup or from the discovery | pairing asks the logger for it (UDP), or the user gives it (if the logger does not tell it), and it is kept as the device's **key**; a discovered logger is added this way too |
| Channels | one device, many entities | hybrid: 1. inverter, 2. grid (as an energy meter too), 3. battery; string and micro: only the inverter |
| Time-of-use programs | 4–5 entities per program | **one line of text** with the six programs (`HH:MM/W/charge/charging; …`), the days `1234567`; the other bits of the charging word stay |
| Bit fields (time-of-use, peak shaving) | writes them bit by bit | the same, reading the register freshly before it |
| Battery levels | separate numbers | we check the order: shutdown ≤ low ≤ restart |
| Writing | function 0x10 | the same, for one register too |
| Offline | tries again | offline after three missed readings, the counters stay; so is an inverter sleeping at night |
| Registers | a YAML definition per family | **one Python table** (`registers.py`) by field: register(s), kind, scale, label, channel, whether it can be written, whether it is an installer's, reading rate; models.json is made from it (`models_build.py`), the instance numbers already given out stay |
| Connection | Solarman V5, Modbus TCP, RTU over TCP, serial | the same; the Modbus ways on the shared `drivers/_core/modbus.py` (the serial port with termios, without a package; on Windows a converter is needed) |
| Reading rate | values, settings separately | values 30 s, settings and packs 5 minutes, the inverter's data 1 hour |
| Battery packs | the number of packs from 0x2712, many entities per pack | the same; a channel per pack (11–30), as many as the BMS reports |
| Grid protection (DY-21) | number / switch entities | **installer settings** (`installer`): everybody sees them, only an admin writes them, after a question; the server refuses them from others in automations and scenes too |
| Computed values | templates (loss, cycle, SoH, capacity) | the driver computes them; the controller keeps the rated voltage (48 V) and number of cycles (6000) (`remember`), because the inverter does not know them |
| MPPT, phases | listed by the definition | by the inverter's report (the number of MPPTs and phases is in one of its registers) the rows of unused PV inputs and phases are left out |
| Clock | date-time entity | can be written as text (`YYYY-MM-DD HH:MM:SS`), and a button sets it to the controller's time |

## Quirks

- The grid power + = taken; the battery's + = **discharging** (the opposite of Huawei and GoodWe).
- GoodWe's Wi-Fi module answers the same discovery question; the Solarman logger is told apart by the all-digit serial
  number (the GoodWe driver no longer takes these as its own).
- Some of the three-phase powers are 32-bit, with the high word far away (e.g. 0x025C and 0x02BC); on a household
  inverter the low word is enough (±32 kW), so we read only that.
- Bit fields in one register: 0x0146 of the single-phase hybrid (bit 0: energy meter, 6/7: AC coupling on the grid /
  load side, 13: generator input), 0x0081 of the three-phase one (bit 0: charging from the generator, 8: waking the battery).
  HA writes these as a whole; we read them freshly, and change only our own bit.
- Grid peak shaving is bit 8 of 0x0118 on the single-phase one, and **bit 4 of 0x00B2** on the three-phase one (until 0.94.x we
  wrote bit 8 on the three-phase one too: it was a bug, fixed in 0.95.0).
- The microinverter's EEPROMs are reset by writing 1 (control board) or 2 (communication board) to 0x0036:
  an installer button, with a question.
- The word of the relays (0x0228) is a choice (which relays are closed) and bits (2: grid, 3: generator) at the same time.

## Open questions

- **Not tried on a real inverter** (draft).
- Every Deye value and setting of HA is there (0.95.0; the comparison: 0 missing per family).
- If the logger does not answer the UDP question (another subnet), the user gives its serial number (since 0.94.1): the
  manifest's `account` field (`account_login: "key"`) is an optional field on the "Add by address" form and in the
  settings; the driver accepts plain digits and the form `{"username": "", "password": "<serial number>"}` too,
  and keeps the digits. The command line (`python -m drivers.deye state 192.168.1.50#2712345678`) works too.

## Capability survey (2026-12-09)

Measure: the four Deye definitions of `ha-solarman` (`deye_hybrid.yaml`, `deye_p3.yaml`, `deye_string.yaml`,
`deye_micro.yaml`, in the `../reference/ha-solarman` copy). A comparison by machine: whether at least one register of every `registers:`
line of the definitions is in the family tables of `registers.py` (the programs and the time-of-use word, and the
three-phase hybrid's 20 packs too).

| Definition | Items with a register | Missing with us |
|---|---|---|
| `deye_hybrid.yaml` (single-phase hybrid) | all | 0 |
| `deye_p3.yaml` (three-phase hybrid, LP3 / HP3) | all | 0 |
| `deye_string.yaml` | all | 0 |
| `deye_micro.yaml` | all | 0 (`EEPROM` (0x0036) is an action with us: `EEPROM_ACTIONS`) |

The computed values (loss, cycle, SoH, capacity) are in the driver (see "Comparison and decisions"). There is no new
gap; all 29 DY rows are "Yes". It has not run on a real inverter yet.
