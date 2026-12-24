# P1 smart meter (DSMR) – összevető jegyzet

[English version](NOTES.md)

Okosmérők P1 (DSMR) portja: a mérő magától küld egy szöveges telegramot (DSMR 5: másodpercenként, 4: 10
másodpercenként), a vezérlő csak hallgat. Kábel a vezérlő USB-portján (`/dev/ttyUSB0`, `COM3`), vagy egy
soros–hálózati olvasó (`host:port`, pl. egy ESP-alapú P1-olvasó TCP-portja).

## Források

1. **Szabvány:** Netbeheer Nederland „DSMR P1 Companion Standard” (2.2, 4.x, 5.0.2): a telegram formája
   (`/` azonosító, OBIS-sorok, `!` + CRC16), a soros beállítások, az M-Bus alcsatornák. A belga e-MUCS (5B), a
   luxemburgi Smarty (5L, titkosított változat) és a svéd (5S) leírások az eltérésekhez. E.ON Hungária „P1
   interfész” leírás (5EONHU: felcserélt tarifák, teljesítménytényező, frekvencia). Az osztrák Sagemcom T210-D-R
   titkosítása (AES-128-GCM, rövidített, 12 bájtos tag) a szolgáltatói leírásokból.
2. **Home Assistant `dsmr` integráció** (dokumentáció és forrás, a weben olvasva): a verziókódok (2.2, 4, 5, 5B,
   5L, 5S, Q3D, 5EONHU, MSn, SAGEMCOM_T210_D_R), az entitáslista, soros és hálózati kapcsolat, 30 s-os frissítési
   köz, újrakapcsolódás 30 s-onként, 60 s-os őrzés hálózati linken, M-Bus gáz/víz/hő alkészülékek, átkonfigurálás.
   Mögötte a `dsmr_parser` könyvtár (OBIS-hivatkozások, a titkosított keret felépítése).
3. **openHAB DSMR binding, ESPHome `dsmr`:** ugyanazok az OBIS-kódok; az ESPHome a titkosított Smartyt is ismeri.
4. **Hibajegyek:** a 4-es mérők 7E1-gyel, az 5-ösök 8N1-gyel küldenek (a 8N1-ként olvasott bájtot 0x7F-fel maszkolva
   mindkettő olvasható); a 2.2-es gázérték a következő sorban jön; az MSn `1-1:31.4.0`-ja nem biztosíték, hanem
   áramváltó-arány; zajos kezdet (félbe vágott telegram) bekapcsoláskor.

## Összevetés és döntések

| Téma | Home Assistant | Mi |
|---|---|---|
| Változat | a felhasználó választja ki a DSMR-verziót | **felismerjük** az első telegramból (fejléc, CRC megléte, OBIS-kódok, titkosítás); a modell a változat |
| Soros sebesség | a verzióhoz kötött | **kipróbáljuk** (115200, majd 9600), a rekord kulcsa megjegyzi |
| Soros könyvtár | pyserial | **stdlib** (`termios`, Windowson `ctypes`): nincs új függőség a vezérlőn |
| Titkosítás kulcsa | a beállítási ablakban | `account_login: "key"`: a felvételi ablak és az eszközbeállítások egy mezője |
| Frissítési köz (opció) | 30 s, állítható | – : a legutóbbi telegramot olvassuk, az eszközfrissítés üteme a vezérlőé |
| Átkonfigurálás | port és kulcs | mindkettő az eszközbeállításokban („Kulcs cseréje”, „Cím cseréje”; a cím minden felderítés nélküli meghajtónál) |
| RFXtrx-en át | igen | – : külön eszköz (RFXtrx), nem P1 |
| Őrzés, újrakapcsolódás | 60 s / 30 s | ugyanígy: 60 s telegram nélkül → újranyitás |
| Entitások | minden OBIS-érték | minden érték, ami jön (ami nem, az nem jelenik meg); fázisonként külön csatorna (L1–L3), M-Bus 5–8. csatorna gáz/víz/hő szerint |

## Furcsaságok

- A 5B (Fluvius) és az 5EONHU tarifái felcserélve: 1 = nappali, 2 = éjszakai (`protocol.SWAPPED_TARIFFS`).
- A hőmennyiség GJ-ban jön, ha kWh/MWh, átváltjuk.
- A telegram ideje `YYMMDDhhmmssS/W` (nyári / téli idő): `+02:00` / `+01:00`.
- A biztosíték csak `1-0:31.4.0` (az `1-1:` áramváltó-arány).

## Nyitott kérdések

- **Valódi mérőn nincs kipróbálva** (draft): sem soros kábellel, sem hálózati olvasóval.
- **Windows soros port** (`\\.\COMx`, ctypes) csak kódként létezik, Windowson nem futott.

## Képességfelmérés (2026-12-09)

Mérce: a HA `dsmr` integrációja (soros port vagy hálózati olvasó; a DSMR-változatok; sensor entitások a telegram
OBIS-kódjaiból és az M-Bus alkészülékekből; titkosított mérők; a beállítások). 10 változat-modell, valódi mérőn még
nem futott.

| Terület (HA) | Nálunk | Sor |
|---|---|---|
| kapcsolat (soros, `host:port`), változatok, sebesség, CRC | Igen | P1-01–03 |
| titkosított mérők (AES-128-GCM kulccsal) | Igen | P1-04 |
| teljesítmény, energia tarifánként, aktív tarifa, fázisadatok | Igen | P1-05–08 |
| áramszünetek, letörések, túllövések; szöveges üzenet | Igen | P1-09, 10 |
| belga / E.ON kiegészítők (havi csúcs, frekvencia, kapcsolóállás, korlát) | Igen | P1-11 |
| M-Bus gáz-, víz-, hőmérő | Igen | P1-12 |
| azonosítók, idő, verzió; diagnosztika | Igen | P1-13, 15 |
| frissítési köz | – (nem kell: a mérő ütemét követjük) | P1-17 |
| átkonfigurálás (port, kulcs) | Igen | P1-18 |

Új hiány nincs. Megjegyzés: a Wi-Fi-s P1-olvasók saját API-val (pl. HomeWizard) a HA-ban külön integrációk; ha
egy ilyen kerül sorra, az új eszközként a „Tervezett eszközök” közé megy.
