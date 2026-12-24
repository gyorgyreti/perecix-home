# Gree – jegyzetek

[English version](NOTES.md)

## Mi ez

A Gree gyártotta Wi-Fi-s klímák (Gree, Cooper&Hunter és más, Gree-modullal szerelt márkák) helyi vezérlése, UDP-n
(7000-es port), felhő és fiók nélkül.

## Hogyan oldják meg mások (ötletforrás, nem függőség)

- **Home Assistant `gree` integráció** (a `greeclimate` könyvtárra épül): felderítés broadcast `scan`-nel, `bind` a
  saját kulcsért, utána lekérdezés (`status`) és parancs (`cmd`). A régi firmware AES-ECB, az újabb (a modul V1.21
  körüli verziójától) AES-GCM, rögzített IV-vel és társított adattal; a válasz `tag` mezője jelzi.
- **Gree+ app:** ugyanezt a helyi protokollt használja a LAN-on, ezért párosítás után a klíma helyben is vezérelhető.
- **Ismert hibák a többieknél:** a `bind` néhány firmware-en a régi kulcsot adja vissza GCM-mel is; a `TemSen`
  egyes egységeken +40-nel eltolt, máshol nem (a `room_temperature` mindkettőt kezeli); a Gree+ appban
  visszaállított klíma új kulcsot kap, ilyenkor újra kell párosítani (`protocol_error`).

## Saját döntések

- Egy klíma egy csatorna, egy `climate` képességgel. Az „off” az üzemmódok egyike (Pow 0): a felületen egy
  kapcsoló helyett az üzemmód-választó kapcsolja ki.
- Ventilátor: automata + 5 fokozat. A turbó (`Tur`) program, a csendes (`Quiet`: 2 be, 0 ki) kapcsoló, mint a HA-ban.
- Programok (`preset_mode`, a HA nevei): `none`, `eco` (`SvSt`), `away` (`StHt`, 8 °C-os fagyvédő fűtés), `boost`
  (`Tur`), `sleep` (`SwhSlp` és `SlpMod` együtt). Egyszerre egy: a választás a többit kikapcsolja. Olvasáskor a HA
  sorrendje dönt, ha több is be van (fagyvédelem, eco, alvás, turbó).
- Kapcsolók: kijelző (`Lig`), csendes (`Quiet`), friss levegő (`Air`), X-Fan (`Blo`), ionizáló (`Health`). Ha a klíma
  státusza nem adja az oszlopot, `null` (a felület nem mutatja).
- Forrás (2026-11-29): a HA `gree` integrációja (climate.py, switch.py) és a greeclimate oszlopnevei, csak
  protokoll-ismeretként.
- Céltemperatúra egész fokokban, 16–30 °C (a katalógus `climate` képessége 0.61.0 óta `range_from_options`).
- Felderítés: a klíma nem hirdeti magát mDNS-en, csak a `scan` kérdésre válaszol. A közös felderítés új forrása, az
  `udp_scan` (manifest), 30 másodpercenként és az „Eszköz hozzáadása” megnyitásakor szórással kérdez a 7000-es
  porton; a válaszokat a driver `discover`-je olvassa. A talált klíma egy kattintással felvehető (a párosítás ugyanaz:
  `identify` + `bind`). A HA ugyanígy keres (broadcast `scan`, a greeclimate-ben).
- Az eszköz címe a MAC-je: ha a router új IP-t ad, a következő felderítés a MAC alapján megtalálja, és a rekord IP-je
  követi (`real_devices._seen`). Cím szerinti felvétel (`address`) továbbra is van, ha a szórás nem jut el (más
  alhálózat, tiltott broadcast).
- Lamellák: `SwUpDn` (12 állás) és `SwingLfRig` (7 állás) a `climate` képesség `swing_mode` és
  `swing_horizontal_mode` tulajdonságaként (a HA elnevezése); ha a klíma státusza nem ad ilyen oszlopot, `null`
  (nincs ilyen lamellája), ismeretlen érték alapállásnak olvasódik.
- A titkosítás a kapcsolatban van (`GreeConnection.ask`), a driver sima üzeneteket kezel: így a böngészős
  szerkesztőben is fut a mockon, titkosító könyvtár nélkül.
- Nem push: az állapotot a vezérlő 5 másodpercenként lekérdezi (a klíma magától nem küld semmit).

## Ellenőrizni valódi klímán

- 2026-11-29: két valódi klíma válaszolt a szórásos `scan`-re (V1.2.1 firmware, ECB titkosítás). A `model` mezőjük
  csak „gree”, a nevük gyári, 8 hexa jegyű azonosító; ezeket a felderítés nem mutatja (a felhasználó ad nevet).

- A firmware titkosítása (ECB vagy GCM) és a `bind` válasza.
- A `TemSen` eltolása az adott típuson.
- A Turbó és a Csendes oszlop (`Tur`, `Quiet`) minden típuson megvan-e.

Parancssor: `python -m drivers.gree find`, `pair <ip>`, `status <ip> <kulcs> [gcm]`, `set ...` (csak kérésre).

## Képességfelmérés (2026-12-09)

Források: a HA `gree` integrációja (dev ág: climate.py, switch.py, const.py, coordinator.py, diagnostics.py,
manifest.json; csak `climate` és `switch` platform, saját szolgáltatás nincs), a greeclimate `device.py`-ja (a
`Props` oszlopok; a HA 4.3.1-et rögzít, a master ága újabb), a saját protokoll-leírásunk. Valódi klíma most nincs
kéznél (2026-11-29-én két valódi egység válaszolt a `scan`-re és a `bind`-ra, V1.2.1, ECB); a „valódin” oszlop
ezért üres. Egy modell van („Gree air conditioner”): minden Gree-modullal szerelt klíma ugyanazt a protokollt
beszéli, a hiányzó oszlop `null`.

| Funkció | Oszlop | Értékek | HA | Nálunk |
|---|---|---|---|---|
| Be/ki | `Pow` | 0 / 1 | hvac `off` | Igen (az üzemmód-választó „Ki”, és a kártya gombja) |
| Üzemmód | `Mod` | 0 auto, 1 hűtés, 2 párátlanítás, 3 ventilátor, 4 fűtés | igen | Igen |
| Céltemperatúra | `SetTem` | egész fok, 16–30 °C | igen (lépés 1) | Igen |
| Szobahőmérséklet | `TemSen` | °C, egyes egységeken +40 eltolással | igen | Igen (mindkét formát olvassa) |
| Hőmérséklet-egység | `TemUn` | 0 °C, 1 °F | igen: °F-es egységen °F-ben dolgozik | **Nem**: íráskor `TemUn` = 0, egy °F-es klíma kijelzője °C-ra vált (GREE-18) |
| Fél fok °F-ben | `TemRec` | bit | nem | nem kell (°C-ban egész fok) |
| Ventilátor | `WdSpd` | 0 auto, 1–5 | igen (6 fokozat) | Igen |
| Függőleges lamella | `SwUpDn` | 0–11 | igen | Igen (rajzolt állások) |
| Vízszintes lamella | `SwingLfRig` | 0–6 | igen | Igen |
| Eco | `SvSt` | bool | preset `eco` | Igen (Program) |
| 8 °C fagyvédelem | `StHt` | bool | preset `away` | Igen (Program) |
| Turbó | `Tur` | bool | preset `boost` | Igen (Program) |
| Alvás | `SwhSlp` (+ `SlpMod`) | bool | preset `sleep` (csak `SwhSlp`) | Igen (mindkettőt írja) |
| Kijelző fénye | `Lig` | bool | kapcsoló | Igen |
| Csendes | `Quiet` | 0 / 2 | kapcsoló | Igen |
| Friss levegő | `Air` | bool | kapcsoló | Igen (ha a klíma adja) |
| X-Fan | `Blo` | bool | kapcsoló | Igen (ha a klíma adja) |
| Ionizáló | `Health` | bool | kapcsoló (alapból tiltva) | Igen (ha a klíma adja) |
| Felderítés | broadcast `scan` | 7000/UDP | 300 s-onként, DHCP MAC-előtagokkal is | Igen (30 s-onként és a hozzáadó ablak nyitásakor) |
| Új IP követése | MAC | | igen (felderítéskor) | Igen |
| Elérhetetlenség | | | 2 időtúllépés után | Igen (a vezérlő közös szabálya) |
| Diagnosztika | | a nyers oszlopok | igen (`raw_properties`) | Igen (az oszlopok a meghajtó diagnosztikájában) |
| Párátlanító-oszlopok | `Dwet`, `DwatSen`, `Dfltr`, `DwatFul`, `Dmod` | | nem (a Gree párátlanítóké) | – (más termék; ha lesz ilyen eszköz, külön modell) |
| Ismeretlen | `HeatCoolType` | ? | nem | – |
| Hőszivattyús vízmelegítő adatai | a greeclimate „capability” nevei (víz be/ki hőmérséklet, tartály) | | nem | – (más termék) |
| Hangjelzés (buzzer) | profil szerint | | nem | – (a HA sem; ötletként: GREE-S5) |

Összegzés: a HA minden Gree-funkciója megvan, egy kivétellel: a °F-es egység (GREE-18, eddig ötlet volt:
GREE-S1). Ezen felül a mienk sűrűbben kérdez (5 s, a HA 60 s), és az automatizmusok minden beállítást állítanak.

### GREE-18 (2026-12-10)

A `SetTem` a protokollban mindig °C (egész fok); a `TemUn` csak azt mondja meg, mit mutat a beltéri egység kijelzője
(0: °C, 1: °F). Korábban minden célhőmérséklet-írás `TemUn = 0`-t is küldött, ami egy °F-re állított egység
kijelzőjét °C-ra váltotta. Most a kijelző egysége külön beállítás („Hőmérséklet-egység a készüléken”), és a
célhőmérséklet írása nem nyúl hozzá. A `TemRec` (a °F-es kerekítés bitje) nem kell: a felület °C-ban állít.
