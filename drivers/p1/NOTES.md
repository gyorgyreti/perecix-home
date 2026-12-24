# P1 smart meter (DSMR) – comparison notes

[Magyar változat](NOTES.hu.md)

The P1 (DSMR) port of smart meters: the meter sends a text telegram by itself (DSMR 5: every second, 4: every 10
seconds), the controller only listens. A cable on the controller's USB port (`/dev/ttyUSB0`, `COM3`), or a
serial–network reader (`host:port`, e.g. the TCP port of an ESP-based P1 reader).

## Sources

1. **Standard:** Netbeheer Nederland "DSMR P1 Companion Standard" (2.2, 4.x, 5.0.2): the form of the telegram
   (`/` identifier, OBIS lines, `!` + CRC16), the serial settings, the M-Bus sub-channels. The Belgian e-MUCS (5B), the
   Luxembourg Smarty (5L, an encrypted version) and the Swedish (5S) descriptions for the differences. E.ON Hungária's "P1
   interface" description (5EONHU: swapped tariffs, power factor, frequency). The encryption of the Austrian Sagemcom T210-D-R
   (AES-128-GCM, shortened, 12-byte tag) from the providers' descriptions.
2. **Home Assistant `dsmr` integration** (documentation and source, read on the web): the version codes (2.2, 4, 5, 5B,
   5L, 5S, Q3D, 5EONHU, MSn, SAGEMCOM_T210_D_R), the list of entities, serial and network connection, an update
   interval of 30 s, reconnecting every 30 s, a 60 s watch on a network link, M-Bus gas/water/heat sub-devices, reconfiguring.
   Behind it the `dsmr_parser` library (OBIS references, the structure of the encrypted frame).
3. **openHAB DSMR binding, ESPHome `dsmr`:** the same OBIS codes; ESPHome knows the encrypted Smarty too.
4. **Issues:** version 4 meters send with 7E1, version 5 ones with 8N1 (by masking a byte read as 8N1 with 0x7F
   both can be read); the gas value of 2.2 comes in the next line; MSn's `1-1:31.4.0` is not a fuse but a
   current transformer ratio; a noisy start (a telegram cut in half) when switched on.

## Comparison and decisions

| Subject | Home Assistant | We |
|---|---|---|
| Version | the user chooses the DSMR version | we **recognise it** from the first telegram (header, whether there is a CRC, OBIS codes, encryption); the model is the version |
| Serial speed | bound to the version | we **try it** (115200, then 9600), the record's key remembers it |
| Serial library | pyserial | **stdlib** (`termios`, `ctypes` on Windows): no new dependency on the controller |
| Encryption key | in the setup window | `account_login: "key"`: a field of the add window and the device settings |
| Update interval (option) | 30 s, can be set | – : we read the latest telegram, the rate of updating the device is the controller's |
| Reconfiguring | port and key | both in the device settings ("Replace the key", "Change the address"; the address on every driver without discovery) |
| Through RFXtrx | yes | – : a separate device (RFXtrx), not P1 |
| Watching, reconnecting | 60 s / 30 s | the same: 60 s without a telegram → opening again |
| Entities | every OBIS value | every value that comes (what does not come is not shown); a separate channel per phase (L1–L3), M-Bus on channels 5–8 by gas/water/heat |

## Quirks

- The tariffs of 5B (Fluvius) and 5EONHU are swapped: 1 = day, 2 = night (`protocol.SWAPPED_TARIFFS`).
- The amount of heat comes in GJ, if it is in kWh/MWh we convert it.
- The telegram's time is `YYMMDDhhmmssS/W` (summer / winter time): `+02:00` / `+01:00`.
- The fuse is only `1-0:31.4.0` (`1-1:` is a current transformer ratio).

## Open questions

- **Not tried on a real meter** (draft): neither with a serial cable nor with a network reader.
- **Windows serial port** (`\\.\COMx`, ctypes) exists only as code, it has not run on Windows.

## Capability survey (2026-12-09)

Measure: HA's `dsmr` integration (serial port or network reader; the DSMR versions; sensor entities from the telegram's
OBIS codes and the M-Bus sub-devices; encrypted meters; the settings). 10 version models, it has not run on a real meter
yet.

| Area (HA) | Ours | Row |
|---|---|---|
| connection (serial, `host:port`), versions, speed, CRC | Yes | P1-01–03 |
| encrypted meters (AES-128-GCM with a key) | Yes | P1-04 |
| power, energy by tariff, active tariff, phase data | Yes | P1-05–08 |
| power cuts, sags, swells; text message | Yes | P1-09, 10 |
| Belgian / E.ON extras (monthly peak, frequency, switch position, limit) | Yes | P1-11 |
| M-Bus gas, water, heat meter | Yes | P1-12 |
| ids, time, version; diagnostics | Yes | P1-13, 15 |
| update interval | – (not needed: we follow the meter's rate) | P1-17 |
| reconfiguring (port, key) | Yes | P1-18 |

There is no new gap. Note: Wi-Fi P1 readers with an API of their own (e.g. HomeWizard) are separate integrations in HA; if
one of them comes up, it goes among the "Planned devices" as a new device.
