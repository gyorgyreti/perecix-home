# Ecowitt – összevető jegyzet

[English version](NOTES.md)

## Források

1. **Gyártó:** az Ecowitt átjárók (GW1100, GW1200, GW2000, GW3000) helyi HTTP API-ja: `get_livedata_info`, `get_units_info`, `get_network_info`, `get_device_info`, `get_version`, mind GET, paraméter nélkül. Nyilvános, részletes gyártói leírást nem találtunk. A mezők értelmezése az Ecowitt saját Home Assistant integrációjából (`Ecowitt/ha-ecowitt-iot`) és az általa használt `wittiot` könyvtárból (`PPw096/wittiot`, `wittiot/api.py`) származik. Csak olvastuk, a kódot nem vettük át, és nem is függünk tőle.
2. **Home Assistant `ecowitt` (beépített):** push alapú. Az átjáró „Customized upload” beállításában a HA címére küldi az adatokat (Ecowitt protokoll, form-mezők: `tempf`, `humidity`, `baromrelin`, `windspeedmph` …). Ehhez az átjárót kézzel kell beállítani, és egy saját HTTP-végpont kell. Mi a lekérdezést választottuk: nem kell semmit beállítani, és az Ecowitt saját integrációja is így működik.
3. **weewx `ecowitt_http` meghajtó:** ugyanezt a helyi API-t olvassa. Csak arra használtuk, hogy megerősítsük a válasz alakját.

## A válasz és a mértékegységek

- **Szerkezet:** a `common_list` és a `rain` (és a `piezoRain`) `{id, val}` elemek listája. Az `id` szöveg, hol hexa (`"0x02"`, néha nagybetűvel: `"0xA1"`), hol sima szám (`"3"`, `"4"`, `"5"`). Kis- és nagybetűtől függetlenül hasonlítjuk össze. A `wh25[0]` a beltéri érzékelő (`intemp`, `inhumi`, `abs`, `rel`).
- **Azonosítók** (a `wittiot` szerint):
  - `0x02` kinti hőmérséklet, `0x07` páratartalom, `0x03` harmatpont;
  - `0x0A` szélirány, `0x0B` szélsebesség, `0x0C` széllökés, `0x19` a nap legnagyobb széllökése;
  - `0x15` napsugárzás, `0x17` UV-index;
  - eső: `0x0D` esemény, `0x0E` intenzitás, `0x10` napi, `0x11` heti, `0x12` havi, `0x13` éves, `0x14` összes, `0x7C` 24 órás.
- **Értékek:** szövegek, néha a mértékegységükkel együtt (`"1.4 m/s"`, `"1013.2 hPa"`, `"48%"`, `"0.0 mm/Hr"`). A `"--"` azt jelenti, hogy nincs mérés.
- **Egységkódok:** ha egy szám mögött nincs mértékegység, a `get_units_info` beállítása dönt. A kódok a `wittiot` átváltásaiból:
  - hőmérséklet: 0 = °C, 1 = °F;
  - légnyomás: 0 = hPa, 1 = inHg, 2 = mmHg;
  - eső: 0 = mm, 1 = in;
  - fény: 0 = Klux, 1 = W/m², 2 = Kfc;
  - szél: 0 = m/s, 1 = km/h, 3 = csomó, 5 = Beaufort. **Bizonytalan:** a 2 és a 4 (a `wittiot` ezeket változatlanul hagyja); nálunk 2 = ft/s, 4 = mph. Ezért mindig előnyben részesítjük az értékhez írt mértékegységet.
- **Átváltás:** minden a katalógus egységeire kerül: °C, %, hPa, km/h, mm/h, mm, W/m².

## Furcsaságok

- **A GW1000** a régi bináris TCP API-t (45000-es port) beszéli, a HTTP API-t nem. Rá `unsupported` hibát adunk. A TCP API-t az Ecowitt integráció is csak a MAC lekérdezésére és az újraindításra használja.
- **Nem hirdeti magát** mDNS-en (az Ecowitt integráció is IP-címet kér), ezért a párosítás az IP-címet kéri (`address` lépés). Az eszköz azonosítója a MAC-cím (`get_network_info`).
- **Hiányzó érzékelő:** egy olyan érzékelő, amelyről az átjáró nem küld értéket (pl. nincs kinti egység), kimarad a modellből, ugyanúgy, mint a Tuya mérő nélküli aljzatánál.
- **Elem és jelerősség** (0.47.0): a `get_sensors_info?page=1..2` adja őket érzékelőnként (`type`, `id`, `batt`, `rssi`). A `type` alapján tartoznak egy csatornához. A `wittiot` szerint biztos: a WH31 CH1–8 = 6–13, a WH51 talaj CH1–8 = 14–21, a WH41 PM2.5 CH1–4 = 22–25, a WH57 villám = 26 és a WH55 szivárgás CH1–4 = 27–30. Kevésbé biztos (valódi átjárón ellenőrizendő): a kinti egység 0/48/49, a beltéri WH25 4, a WN34 31–38, a WH45 CO₂ 39. Az elem jelentése érzékelőtől függ: a WH31, a WH25 és a WH65 csak „rendben vagy gyenge” (0/1), a többi szintet ad (0–5, ×20%); a 6 hálózati táplálást jelent, ilyenkor nincs elem. Az `FFFFFFFF` és az `FFFFFFFE` üres helyet jelent.
- **Csatornás érzékelők** (0.47.0): `ch_aisle` (WN31 hő- és páramérő), `ch_temp` (WN34), `ch_soil` (WH51), `ch_pm25` (WH41/43), `ch_leak` (WH55), `co2` (WH45), `lightning` (WH57). Mindegyik külön csatorna (11–18, 21–28, 31–38, 41–44, 51–54, 61, 62), a saját nevével, ha az átjáróban adtak neki nevet.

## Nyitott kérdések

- **A meghajtó vakon készült (`draft`).** Valódi átjárón még nem futott: a szélkódokat (2, 4) és a firmware-változatok közti eltéréseket egy valódi GW1100/GW2000 válaszával kell ellenőrizni.

## Képességfelmérés (2026-12-09)

Mérce: a HA beépített `ecowitt` integrációja (aioecowitt: push, az átjáró „Customized upload” küldi) és az átjáró
helyi API-jának azonosítói (`wittiot`). Egy modell (GW1100/GW1200/GW2000/GW3000 átjáró az érzékelőivel), valódi
átjárón még nem futott. A mapping ma (`models.json`): `0x02`, `0x07`, `0x0A`, `0x0B`, `0x0C`, `0x0E`, `0x10`, `0x15`,
`0x17`, a `wh25` (benti hő, pára, relatív légnyomás) és a csatornás érzékelők.

| Terület (HA / aioecowitt) | Nálunk | Sor |
|---|---|---|
| kinti, benti hőmérséklet és pára | Igen | ECO-01 |
| légnyomás: relatív | Igen | ECO-02 |
| légnyomás: abszolút (`abs`) | **Nem** | ECO-25 |
| szél: sebesség, lökés, irány | Igen | ECO-03 |
| a nap legnagyobb széllökése (`0x19`) | **Nem** | ECO-21 |
| eső: intenzitás, napi | Igen | ECO-04 |
| eső: heti, havi, éves | Nem | ECO-05 |
| eső: esemény (`0x0D`), 24 órás (`0x7C`), összes (`0x14`) | **Nem** | ECO-22 |
| piezo esőmérő (WS90: `piezoRain` lista, „esik-e”, a kondenzátor feszültsége) | **Nem** | ECO-15, ECO-24 |
| napsugárzás, UV | Igen | ECO-06 |
| megvilágítás (lux) | Nem | ECO-07 |
| harmatpont (`0x03`), hőérzet, hőindex, szélhűtés | Nem | ECO-08, ECO-20 |
| PM2.5, PM10, CO2 (WH41/43, WH45) | Igen | ECO-09 |
| PM1, PM4 | Nem | ECO-10 |
| 24 órás átlagok (PM2.5, PM10, CO2), AQI | **Nem** | ECO-23 |
| talajnedvesség (WH51) | Igen | ECO-11 |
| talajhőmérséklet | Nem | ECO-12 |
| levélnedvesség (WN35) | **Nem** | ECO-19 |
| villámlás: szám, távolság | Igen | ECO-13 |
| villámlás: az utolsó ideje | **Nem** | ECO-26 |
| szivárgás (WH55) | Igen | ECO-14 |
| érzékelőnkénti elem és jelerő | Igen | ECO-16 |
| csatornás hő- és páramérők (WN31, WN34) | Igen | ECO-17 |
| mértékegységek | Igen | ECO-18 |

## A HA többi mérése (2026-12-10, ECO-05…26)

Az azonosítók a `wittiot` (PPw096, MIT) `api.py`-jából (ismeretként olvasva): `common_list`: `0x03` harmatpont, `3`
hőérzet, `4` látszólagos hőmérséklet, `5` VPD (kPa), `0x19` a nap legerősebb széllökése, `0xA1` / `0xA2` feketegömb- /
WBGT-hőmérséklet; `rain` és `piezoRain`: `0x0D` esemény, `0x0E` intenzitás, `0x10` nap, `0x11` hét, `0x12` hónap, `0x13`
év, `0x14` összes, `0x7C` 24 óra, a piezónál `srain_piezo` (0: nem esik); `wh25`: `abs`, `rel`; `ch_leaf`: `humidity`;
`ch_pm25`: `PM25_24H`, `PM25_RealAQI`, `PM25_24HAQI`; `co2` (WH45/46): `PM1`, `PM4`, `PM25_24H`, `PM10_24H`, `CO2_24H`,
`*_RealAQI`; `lightning`: `timestamp`. A megvilágítás a napsugárzásból (a gyártó 126,7 lx / (W/m²) szorzójával).
Nincs a helyi API-ban: külön hőindex és szélhűtés, a piezo kondenzátorának feszültsége. A `timestamp` alakja nem
biztos (Unix-másodperc esetén helyi időre írjuk, máskülönben ahogy jön).
