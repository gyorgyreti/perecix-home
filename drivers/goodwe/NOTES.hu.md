# GoodWe inverter – összevető jegyzet

[English version](NOTES.md)

GoodWe inverterek a helyi hálózaton, a Wi-Fi- vagy LAN-dongle-jükön keresztül. Négy család, négy modell:

- **ET**: az ET, EH, BT, BH hibridek (és rokonaik), Modbus-cím `0xF7`;
- **ES**: a régebbi ES, EM, BP hibridek, saját AA55-protokollal;
- **DT**: háromfázisú hálózati inverterek (DT, SDT), Modbus-cím `0x7F`;
- **MS**: az egyfázisú hálózati inverterek (MS, D-NS, XS). Ez ugyanaz a DT-térkép, csak egy fázissal.

## Források

1. **GoodWe Modbus-leírások** (ET/EH/BT/BH „Modbus Protocol”, DT/SDT „Modbus-RTU”): a regisztertérképek
   (35000 info, 35100 futási adatok, 36000 mérő, 37000 BMS, 45000–47999 beállítások; DT: 30001 info, 30100 futási
   adatok, 40000 beállítások).
2. **A `goodwe` Python-könyvtár** (a HA integrációjának alapja, a `../reference/goodwe` másolatban; csak
   protokoll-ismeretként olvasva). Ebből:
   - a dongle kerete: UDP 8899, a Modbus RTU kérést „AA55” előtaggal válaszolja meg;
   - az ES család „AA55C07F” protokollja (kód, hossz, adat, 16 bites összeg);
   - a sorozatszám-címkék szerinti családfelismerés;
   - az eco csoportok bájtrendje (V1 és V2);
   - a felderítő üzenet: „WIFIKIT-214028-READ” az UDP 48899-re.
3. **Home Assistant `goodwe`** (dokumentáció és kód):
   - entitások: minden futási érték;
   - üzemmód-választó;
   - betáplálási korlát (W, a háromfázisú DT-n %);
   - kisütési mélység;
   - akku töltőáram;
   - óraszinkron gomb.

   Frissítés 10 s-onként. Három kihagyott UDP-válasz után lesz offline. Éjjel az energiák megmaradnak, a napiak
   éjfélkor nullázódnak.
4. **Ismert hibák (HA és goodwe issue-k):**
   - éjjel a hálózati inverter kikapcsol, ez nem hiba;
   - az UDP elveszhet;
   - régi dongle-firmware-en a Modbus TCP nincs;
   - az ES család nem felel Modbus RTU-ra;
   - egyes ET firmware-eken az eco V2 csoport hiányzik, ilyenkor a V1 kell;
   - az „eco” üzemmód eco_charge/discharge után is annak látszik, mert ugyanaz a regiszter.

## Összevetés és döntések

| Téma | Home Assistant | Mi |
|---|---|---|
| Modell | egy eszköz, sok érzékelő | **egy eszköz, csatornákkal**: 1. inverter, 2. Smart Meter, 3. akku, 4. back-up, 5. hálózat |
| Családfelismerés | a goodwe könyvtár sorra próbálja a családokat | az AA55 eszközinfó először (minden család válaszol rá UDP-n), majd az ET és a DT info-blokkja; a sorozatszám címkéje dönt; a modell ebből jön, a felhasználó nem választ |
| Átvitel | UDP 8899 vagy Modbus TCP 502 | a címben: `host` (UDP) vagy `host:502` (TCP); az ES csak UDP |
| Felderítés | nincs (csak cím) | **`udp_scan`**: „WIFIKIT-214028-READ” a 48899-re, a válasz „ip,mac,név” → a „Most látható” listában |
| Offline | 3 elveszett lekérdezés után | ugyanígy; addig a legutóbbi adat marad |
| Éjszaka | a számlálók megmaradnak, a napiak éjfél után 0 | ugyanígy |
| Üzemmódok | general, off_grid, backup, eco, peak_shaving, self_use, eco_charge, eco_discharge | ugyanígy (ES: az első négy és az eco töltés/kisütés) |
| Eco töltés/kisütés | egész napos eco csoport ±100% teljesítménnyel, 100% SoC-ig | ugyanígy (V2, ha nincs: V1) |
| Betáplálási korlát | W; a háromfázisú DT-n % | ugyanígy, és a DT/MS/ET-n külön kapcsoló az engedélyére |
| Kisütési mélység | 0–99% (a min. SoC 100 − érték) | ugyanígy |
| Óra | „Synchronize clock” gomb | „Óra szinkronizálása” gomb (`button`, `driver.action: sync_clock`); az ES-nek nincs |
| Hibák | a hibabitek listája | a legmagasabb hibabit szövege (angol és magyar), a nyers bitek is |

## Furcsaságok

- Az ET futási blokkja 125 regiszter; egyes ET-k kevesebbet tudnak. A hiányzó blokkot (akku, mérő-energiák) a
  meghajtó megjegyzi (`absent`), és nem kérdezi újra. A régi mérő 45 regisztert ad 58 helyett.
- Az előjelek: a hálózat + betáplálás, − vételezés; az akku + kisütés, − töltés.
- Az ES válaszai bájtblokkok; a 16 bites összeg nem CRC.
- A DT éjjel egyáltalán nem válaszol.

## Nyitott kérdések

- **Valódi inverteren nincs kipróbálva** (draft): a protokollt a mock és a valódi kapcsolat tesztjei (UDP és Modbus
  TCP a mock helyi szerverére) igazolják.
- A ritka ET-változatok (pl. az 50 kW-os BTN) egyes regiszterei eltérhetnek; ezek a `quirks` listába kerülnek, ha
  valaki jelez.

## Képességfelmérés (2026-12-09)

Mérce: a HA `goodwe` integrációja (`../reference/ha-core`: sensor a `goodwe` könyvtár futási érzékelőiből; number:
`grid_export_limit`, `battery_discharge_depth`, `battery_charge_current`; select: `operation_mode`; button:
`synchronize_clock`) és a `goodwe` könyvtár (`../reference/goodwe`) családtáblái. Gépi összevetés regisztercím és név
szerint (`protocol.py` táblái). A könyvtár „settings” csoportja (pl. `comm_address`, `eco_mode_1…4`, `bms_*`,
`peak_shaving_*`) a HA-ban nem entitás, csak a fenti négy beállítás mögött olvasott érték.

| Terület (HA) | Nálunk | Sor |
|---|---|---|
| number, select, button (a négy beállítás és az óra) | Igen | GW-12–16 |
| ET futási értékek: PV1–4, hálózat, inverter, energiák, terhelés, back-up, hibák | Igen | GW-04–07, 10, 11 |
| ET akku (`__all_sensors_battery`) | Igen | GW-09 |
| ET második akku (`battery2`: 35262–35266, 39000–39011, a bővített rész) | **Nem** | GW-21 |
| ET további PV-bemenetek és MPPT-k (PV5–16: 35304–35327; MPPT-nkénti teljesítmény és áram: 35337–35352) | **Nem** | GW-22 |
| ET az inverter fázisonkénti meddő és látszólagos teljesítménye (35353–35363) | **Nem** (az összeg megvan) | GW-22 |
| ET Smart Meter (`__all_sensors_meter`) | Igen; a bővített mérő 32 bites fázisonkénti teljesítményei (36019–36039) helyett a 16 bitesek | GW-08 |
| ET második mérő (`meter2`: 36045, 36051) | **Nem** | GW-23 |
| DT futási értékek | Igen, kivéve a szivárgóáramot (`leakage_current`, 30210) | GW-24 |
| ES futási értékek | Igen | GW-04–11 |

### GW-21…24 (2026-12-10)

A `goodwe` könyvtár (`../reference/goodwe/goodwe/et.py`, `dt.py`) blokkjai szerint, ismeretként: 2. akku 39000+ (22
regiszter) és 35262+ (6), MPPT-blokk 35301+ (61: összes PV, `pv_channel`, PV5–16, MPPT1–8, meddő L1–L3, látszólagos
L1), 2. mérő 36045 (s32, W), 36051 (állapot), DT szivárgóáram 30210 (s16, mA). A könyvtár ezeket a modell szerint
kérdezi (2 akku, ≥ 25 kW, 745-ös platform, ≥ 15 kW); mi megpróbáljuk, és ahol az inverter elutasítja, azt a blokkot
többé nem kérdezzük. A `pv_channel` szerinti PV-bemeneteken és MPPT-ken túliakat kihagyjuk (a blokk ott 0-t ad).
A DT szivárgóárama a könyvtár 15 regiszteres mérőblokkja után van: 16-tal kérjük, elutasításkor 15-tel.
