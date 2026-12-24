# 4moms mamaRoo – jegyzetek

[English version](NOTES.md)

## Mi ez

A 4moms mamaRoo 4 babahinta helyi vezérlése Bluetooth LE-n, felhő, fiók és párosítás nélkül. A tulajdonos hintáján
kipróbálva (2026-11-29, `devtool/python/mamaroo_probe.py`): Bluetooth-név `Blimp1.0`, gyártó 4moms, típus mamaRoo,
firmware 1.1, hardver 4.3.0, szoftver 4.0.0.

## Hogyan oldják meg mások (ötletforrás, nem függőség)

- **Home Assistant:** hivatalos integráció nincs.
- **Közösségi HA-integráció** (`WStameris4/ha-uppababy-mamaroo`, MIT, 2026 október, korai): az UPPAbaby mamaRoo5-höz.
  Ugyanaz a szolgáltatás és karakterisztika, `43 <mező> <érték>` parancsok, `53 …` állapot. A mamaRoo5 párosítást
  (zenegomb hosszan), kézfogást (`B0`, `B2 01` + 16 bájtos azonosító) és Bluetooth-kötést kér, különben 30 s után
  bont; hangereje 1–4, állapotában panelzár és program (preset) is van.
- **ESPHome-konfiguráció a mamaRoo 4-hez** (ESP32 kell hozzá): kézfogás nélkül ír, a neve alapján (`Blimp*`) keres.
- **Python-példa (2020, bleak):** a mozgás és a sebesség írása.

## Amit a saját hintán mértünk (a forrásoktól eltérő)

- Nem kell párosítás vagy kötés; a kapcsolat percekig nem szakad meg.
- 6 hangsávot fogad el (a 7-est hibajelzés nélkül figyelmen kívül hagyja); a hangerő 1–5.
- A sebesség állás közben is beállítható; az állapotban állás közben 0.
- Leállításkor 3–5 s-ig lassít: ilyenkor a 12. bájt 1, a sebesség 0, a mozgás még „be”.
- A 10–11. bájt a beépített 4 órás automatikus leállásig hátralévő másodpercek (mozgás közben fogy).
- Mozgás közben `44 …` (16 bájt) üzenetek is jönnek 2–3 s-onként: még ismeretlenek (motor- vagy mozgásadat?).
- Bekapcsoláskor az utoljára használt hangsávot jelzi; hang nélkül a sáv 0.

## Saját döntések

- Egy hinta egy csatorna, egy új `swing` képességgel (katalógus): `on`, `moving`, `pattern`, `speed`, `sound`,
  `track`, `volume`, `timer`, olvasható `stopping` és `auto_off`.
- A mozgásprogramok és hangsávok azonosítói a hinta számozását követik (`motion_1`–`motion_5`, `track_1`–`track_6`),
  a felületen sorszámmal („Mozgás 1”, „Hang 1”): a tulajdonos döntése (2026-11-30), mert a sorrend hintánként eltérhet;
  nevet nem kapnak.
- Minden parancsot a hinta következő jelentéséből ellenőrzünk (a figyelmen kívül hagyott érték: `invalid_value`).
- Indítás készenlétből: előbb bekapcsol, utána indul (mint a hinta saját gombja); leállítás és kikapcsolás mindig
  elérhető. Kézzel, a felületről az indítás második koppintással erősítendő meg.
- **Biztonsági szabály (MAMAROO-B1):** automatizálás nem kapcsolhatja be és nem indíthatja el a hintát; ha megy,
  minden más beállítása automatizálható. A központ mentéskor (`swing_start_not_allowed`) és futáskor
  (`swing_not_running`) is ellenőrzi; a felület kiírja, hogy ez szándékos.
- Folyamatos kapcsolat a vezérlő közös Bluetooth-futtatóján; az állapot a hinta saját, másodpercenkénti jelentéséből
  jön, a változást a driver azonnal továbbadja (`on_update`), a visszaszámláló nem számít változásnak.
- Ha a tárolt cím nem található, és pontosan egy hinta van a közelben, azt használja (a cím változhat).

## Ellenőrizni valódi hintán

- Az időzítő (`43 0A <perc>`), 2026-11-29: mozgás közben a hinta átveszi (a visszaszámláló 240 percről azonnal
  58 mp-re ugrott). **Egy hintázásra szól:** a következő indítás újra a gyári 4 órával kezd. Álló hintánál a
  visszaszámláló csak az előző futás maradékát mutatja (pl. 1m00s), ez nem beállítás; álló hintánál a `43 0A` nem
  hat. A „nincs időzítő” 240 percet küld (a 0-nak nem volt látható hatása). Lejáratkor a hinta magától megáll
  (1 perces időzítővel pontosan 60 s után lassítani kezdett), a visszaszámláló ekkor 0xFFFF-re fordul.
- A panelzár (`43 0B`): a mamaRoo 4 állapota nem jelzi; lehet, hogy ezen a típuson nincs.

Parancssor: `python -m drivers.mamaroo find`, `status <cím>`, `set <cím> <tulajdonság> <érték>` (csak kérésre).

## Képességfelmérés (2026-12-09)

Hivatalos HA-integráció nincs; a mérce a hinta appja, a közösségi mamaRoo5-integráció (`WStameris4/ha-uppababy-mamaroo`)
és az ESPHome-konfiguráció (lásd fent). Egy modell (mamaRoo 4), valódi eszközön kipróbálva (2026-11-29).

| Terület | Forrás | Nálunk | Sor |
|---|---|---|---|
| felderítés, kapcsolat párosítás nélkül | app, ESPHome | Igen | MAMAROO-01, 02 |
| be/ki, mozgás be/ki, mozgásprogram 1–5, sebesség 1–5 | app, mindhárom forrás | Igen | MAMAROO-03–06 |
| hang be/ki, hangsáv 1–6, hangerő 1–5 | app, közösségi | Igen | MAMAROO-07–09 |
| a 4 órás leállás hátralévő ideje, időzítő | app | Igen | MAMAROO-10, 12 |
| élő állapot (a panelen tett változás is) | közösségi | Igen | MAMAROO-11 |
| panelzár | közösségi (mamaRoo5 állapotában) | – (a mamaRoo 4 nem jelzi; ellenőrizendő) | MAMAROO-13 |
| mamaRoo5: párosítás, kézfogás, kötés, presetek, hangerő 1–4 | közösségi | Nem | MAMAROO-14 |

Új hiány a felmérésből nincs. Mint a Trionesnél (LEDBLE-14): a vezérlő gépének a hinta BLE-hatótávján belül kell lennie.
