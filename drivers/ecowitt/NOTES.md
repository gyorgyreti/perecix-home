# Ecowitt – comparison notes

[Magyar változat](NOTES.hu.md)

## Sources

1. **Maker:** the local HTTP API of the Ecowitt gateways (GW1100, GW1200, GW2000, GW3000): `get_livedata_info`, `get_units_info`, `get_network_info`, `get_device_info`, `get_version`, all GET, without parameters. We found no public, detailed description from the maker. The meaning of the fields comes from Ecowitt's own Home Assistant integration (`Ecowitt/ha-ecowitt-iot`) and the `wittiot` library it uses (`PPw096/wittiot`, `wittiot/api.py`). We only read it, did not take over the code, and don't depend on it.
2. **Home Assistant `ecowitt` (built in):** push based. By the gateway's "Customized upload" setting it sends the data to HA's address (Ecowitt protocol, form fields: `tempf`, `humidity`, `baromrelin`, `windspeedmph` …). For this the gateway has to be set up by hand, and an HTTP endpoint of our own is needed. We chose polling: nothing has to be set up, and Ecowitt's own integration works this way too.
3. **weewx `ecowitt_http` driver:** it reads the same local API. We used it only to confirm the form of the answer.

## The answer and the units

- **Structure:** `common_list` and `rain` (and `piezoRain`) are lists of `{id, val}` items. The `id` is text, sometimes hex (`"0x02"`, sometimes in capitals: `"0xA1"`), sometimes a plain number (`"3"`, `"4"`, `"5"`). We compare them without regard to case. `wh25[0]` is the indoor sensor (`intemp`, `inhumi`, `abs`, `rel`).
- **Ids** (by `wittiot`):
  - `0x02` outdoor temperature, `0x07` humidity, `0x03` dew point;
  - `0x0A` wind direction, `0x0B` wind speed, `0x0C` gust, `0x19` the day's largest gust;
  - `0x15` solar radiation, `0x17` UV index;
  - rain: `0x0D` event, `0x0E` rate, `0x10` daily, `0x11` weekly, `0x12` monthly, `0x13` yearly, `0x14` total, `0x7C` 24 hours.
- **Values:** texts, sometimes together with their unit (`"1.4 m/s"`, `"1013.2 hPa"`, `"48%"`, `"0.0 mm/Hr"`). `"--"` means there is no reading.
- **Unit codes:** if there is no unit after a number, the setting in `get_units_info` decides. The codes from `wittiot`'s conversions:
  - temperature: 0 = °C, 1 = °F;
  - air pressure: 0 = hPa, 1 = inHg, 2 = mmHg;
  - rain: 0 = mm, 1 = in;
  - light: 0 = Klux, 1 = W/m², 2 = Kfc;
  - wind: 0 = m/s, 1 = km/h, 3 = knots, 5 = Beaufort. **Uncertain:** 2 and 4 (`wittiot` leaves these unchanged); with us 2 = ft/s, 4 = mph. So we always prefer the unit written after the value.
- **Conversion:** everything goes to the catalog's units: °C, %, hPa, km/h, mm/h, mm, W/m².

## Quirks

- **The GW1000** speaks the old binary TCP API (port 45000), not the HTTP API. We give an `unsupported` error for it. The Ecowitt integration too uses the TCP API only for asking the MAC and for restarting.
- **It does not announce itself** over mDNS (the Ecowitt integration asks for an IP address too), so pairing asks for the IP address (`address` step). The device's id is the MAC address (`get_network_info`).
- **Missing sensor:** a sensor for which the gateway sends no value (e.g. there is no outdoor unit) is left out of the model, the same as on the Tuya plug without a meter.
- **Battery and signal strength** (0.47.0): `get_sensors_info?page=1..2` gives them per sensor (`type`, `id`, `batt`, `rssi`). They belong to a channel by the `type`. Certain by `wittiot`: WH31 CH1–8 = 6–13, WH51 soil CH1–8 = 14–21, WH41 PM2.5 CH1–4 = 22–25, WH57 lightning = 26 and WH55 leak CH1–4 = 27–30. Less certain (to be checked on a real gateway): the outdoor unit 0/48/49, the indoor WH25 4, WN34 31–38, WH45 CO₂ 39. The meaning of the battery depends on the sensor: WH31, WH25 and WH65 only "fine or low" (0/1), the others give a level (0–5, ×20%); 6 means mains power, then there is no battery. `FFFFFFFF` and `FFFFFFFE` mean an empty place.
- **Channel sensors** (0.47.0): `ch_aisle` (WN31 temperature and humidity meter), `ch_temp` (WN34), `ch_soil` (WH51), `ch_pm25` (WH41/43), `ch_leak` (WH55), `co2` (WH45), `lightning` (WH57). Each is a separate channel (11–18, 21–28, 31–38, 41–44, 51–54, 61, 62), with its own name if it was given one in the gateway.

## Open questions

- **The driver was made blind (`draft`).** It has not run on a real gateway yet: the wind codes (2, 4) and the differences between firmware versions have to be checked with the answer of a real GW1100/GW2000.

## Capability survey (2026-12-09)

Measure: HA's built-in `ecowitt` integration (aioecowitt: push, sent by the gateway's "Customized upload") and the ids of the gateway's
local API (`wittiot`). One model (GW1100/GW1200/GW2000/GW3000 gateway with its sensors), it has not run on a real
gateway yet. The mapping today (`models.json`): `0x02`, `0x07`, `0x0A`, `0x0B`, `0x0C`, `0x0E`, `0x10`, `0x15`,
`0x17`, `wh25` (indoor temperature, humidity, relative air pressure) and the channel sensors.

| Area (HA / aioecowitt) | Ours | Row |
|---|---|---|
| outdoor, indoor temperature and humidity | Yes | ECO-01 |
| air pressure: relative | Yes | ECO-02 |
| air pressure: absolute (`abs`) | **No** | ECO-25 |
| wind: speed, gust, direction | Yes | ECO-03 |
| the day's largest gust (`0x19`) | **No** | ECO-21 |
| rain: rate, daily | Yes | ECO-04 |
| rain: weekly, monthly, yearly | No | ECO-05 |
| rain: event (`0x0D`), 24 hours (`0x7C`), total (`0x14`) | **No** | ECO-22 |
| piezo rain gauge (WS90: `piezoRain` list, whether it is raining, the capacitor's voltage) | **No** | ECO-15, ECO-24 |
| solar radiation, UV | Yes | ECO-06 |
| light level (lux) | No | ECO-07 |
| dew point (`0x03`), feels like, heat index, wind chill | No | ECO-08, ECO-20 |
| PM2.5, PM10, CO2 (WH41/43, WH45) | Yes | ECO-09 |
| PM1, PM4 | No | ECO-10 |
| 24-hour averages (PM2.5, PM10, CO2), AQI | **No** | ECO-23 |
| soil moisture (WH51) | Yes | ECO-11 |
| soil temperature | No | ECO-12 |
| leaf wetness (WN35) | **No** | ECO-19 |
| lightning: number, distance | Yes | ECO-13 |
| lightning: time of the last one | **No** | ECO-26 |
| leak (WH55) | Yes | ECO-14 |
| battery and signal per sensor | Yes | ECO-16 |
| channel temperature and humidity meters (WN31, WN34) | Yes | ECO-17 |
| units | Yes | ECO-18 |

## HA's other readings (2026-12-10, ECO-05…26)

The ids are from `api.py` of `wittiot` (PPw096, MIT) (read as knowledge): `common_list`: `0x03` dew point, `3`
feels like, `4` apparent temperature, `5` VPD (kPa), `0x19` the day's strongest gust, `0xA1` / `0xA2` black globe /
WBGT temperature; `rain` and `piezoRain`: `0x0D` event, `0x0E` rate, `0x10` day, `0x11` week, `0x12` month, `0x13`
year, `0x14` total, `0x7C` 24 hours, on the piezo `srain_piezo` (0: not raining); `wh25`: `abs`, `rel`; `ch_leaf`: `humidity`;
`ch_pm25`: `PM25_24H`, `PM25_RealAQI`, `PM25_24HAQI`; `co2` (WH45/46): `PM1`, `PM4`, `PM25_24H`, `PM10_24H`, `CO2_24H`,
`*_RealAQI`; `lightning`: `timestamp`. The light level is from the solar radiation (with the maker's factor of 126.7 lx / (W/m²)).
Not in the local API: a separate heat index and wind chill, the voltage of the piezo's capacitor. The form of `timestamp` is not
certain (if it is Unix seconds we write it as local time, otherwise as it comes).
