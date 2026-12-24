# A Midea-család klímái és párátlanítói (`drivers/midea`)

[English version](NOTES.md)

A Midea gyártja sok márka Wi-Fi-moduljait: Midea, Comfee, Ariston klíma, Toshiba Lifestyle, Electrolux klíma, Carrier
(némelyik), Inventor (némelyik)… Mind ugyanazt a helyi protokollt beszéli a 6444-es TCP-porton („M-Smart LAN”). Ez a
meghajtó a tervünkben szereplő két fajtát fedi le: a **klímákat (0xAC eszköztípus)** és a **párátlanítókat (0xA1)**. A
többi Midea-fajta, amelyet a Home Assistant ismer (vízmelegítő, mosógép, ventilátor, …), külön eszköz, későbbre.

## Források (2026-12-07, csak protokoll-ismeretként olvasva, kód nincs átvéve)

- A Home Assistant beépített `midea` integrációja (a HA 2026.8-ban jelent meg, midea-local 15.4.0 könyvtár): az
  entitásai eszköztípusonként (climate.py, humidifier.py, switch.py, select.py, sensor.py, binary_sensor.py, button.py),
  beállítási folyamat.
- A közösségi `midea_ac` integráció (mill1000/midea-ac-py, msmart-ng 2026.11.1 könyvtár, MIT): csak klíma, több
  klímafunkcióval (iECO, szellő-módok, kaszkád, friss levegő, saját ventilátorsebesség, follow me, energiaformátum).
- msmart-ng (mill1000/midea-msmart, MIT): LAN-keretezés, V3-as kézfogás, klímaparancsok, képességek, felhős token.
- midea-local (midea-lan/midea-local, MIT): az AC és az A1 üzeneteinek felépítése, az új protokoll tulajdonságai.
- midea_ac_lan (wuwentao, MIT): megjegyzések a felhős tokenszolgáltatások megszűnéséről.

## Protokoll (amit megvalósítottunk)

- **Felfedezés:** rögzített, 72 bájtos üzenet (5A 5A 01 11 48 00 92 00 …) a 6445-ös (és a 20086-os) UDP-portra, szórással
  vagy egy címre. A válasz V2-csomag (V3-nál 8370-be csomagolva: az elejéről 8, a végéről 16 bájt lejön). Eszközazonosító:
  6 bájt little-endian a csomag 20. helyén. A tartalom (40-től -16-ig) AES-128-ECB az md5(SIGN_KEY) kulccsal:
  IP (0–3. bájt, fordítva), port (4–5 LE), sorozatszám (8–40), a név hossza (40) és a név (`net_ac_XXXX`: az eszköztípus
  az első `_` utáni hexa). 5A5A = V2, 8370 = V3.
- **V2-csomag** (5A 5A): 40 bájtos fejléc (01 11, teljes hossz LE, 20 00, 4 nulla, 8 bájt időbélyeg, 8 bájt
  eszközazonosító LE, 12 nulla), a keret AES-128-ECB + PKCS7, md5(SIGN_KEY) kulccsal, végül md5(csomag + SIGN_KEY).
- **V3 (8370):** előbb kézfogás: 0-s típus a 64 bájtos tokennel; a válasz 32 bájtja AES-256-CBC (nulla IV) a felhőből
  kapott 32 bájtos kulccsal, a sha256-ja ellenőrzi; a munkamenetkulcs ennek és a kulcsnak a XOR-ja (12 óráig él).
  Utána minden kérés: 83 70, méret BE, 20, pad<<4|6, a nyílt rész (2 bájtos kérésazonosító, a V2-csomag, véletlen
  kitöltés) AES-256-CBC a munkamenetkulccsal, a végén sha256(fejléc + nyílt rész). A válaszok 3-as típusúak.
- **Keret** (AA): hossz, eszköztípus, 5 nulla, protokollverzió, kerettípus (02 írás, 03 kérdés, 04/05 jelentés); a törzs
  végén üzenetazonosító és CRC-8 (a Dallas/Maxim-tábla, 0x8C polinom tükrözve); a keret végén az AA utáni bájtok
  összegének kettes komplemense.
- **Klíma:** kérdés 41 81 00 FF 03 FF 00 02 …; az állapotválasz a C0 (be/ki, mód, célérték fél fokokkal és a tartományon
  kívüli értékek másik bájtjával, ventilátor 0–102, lengésbitek, turbó, eco, tisztító, kiegészítő fűtés, alvás, °F,
  beltéri/kültéri hőmérséklet (x−50)/2 egy tizedes félbájttal, szűrő, kijelző, hibakód, kívánt páratartalom,
  fagyvédelem, komfort); képességek B5 (azonosító LE, méret, érték; második kérdés, ha a válasz kéri); tulajdonságok
  B1/B0 (lamellaszögek, szellő, öntisztítás, teljesítménykorlát, kültéri csend, iECO, kaszkád, friss levegő, hangjelzés…);
  csoportadatok 41 21 01 4x (1 kompresszor, 2 beltéri ventilátor, 4 energia, 5 páratartalom, 7 kültéri teljesítmény,
  11 lamellaszögek); a kijelző váltása és a follow-me hőmérséklet külön 0x41-es kérdésként. Az írás a teljes állapot
  (0x40), ezért a meghajtó megtartja az utoljára olvasottat, és csak azt változtatja, amit kértek.
- **Párátlanító (A1):** kérdés 41 81 00 FF; írás 48 a teljes állapottal (be/ki, mód, ventilátor, kívánt páratartalom,
  gyerekzár, ionizáló, szivattyú, lengés, vízszint, szűrő-nullázás); a válasz: be/ki, mód, ventilátor, célérték,
  gyerekzár, ionizáló, szivattyú (és hogy van-e), szűrő, tartályszint, vízszint-beállítás, páratartalom, hőmérséklet,
  lengés, hiba.
- **Energia (4-es csoport):** alapból BCD (msmart, midea-local); némelyik készüléken bináris. BCD-nek vesszük, ha
  érvényes BCD, különben binárisnak, ahogy a midea-local „analysis method”-ja teszi képességenként.

## Összevetés és döntések

| Téma | HA beépített `midea` | közösségi `midea_ac` | Perecix Home |
|---|---|---|---|
| Beállítás | felfedezés vagy kézzel; V3-as kulcs a felhőből (saját vagy előre beállított fiók) | felfedezés országgal; a token kimásolható | felfedezés; V3: egyszer a gyártói app fiókja (MSmartHome); V2: semmi |
| Klíma-programok | comfort, eco, boost, sleep, away (rögzített) | sleep, away, eco, ieco, boost mód és képesség szerint | mind a hat, a készülék képességeire szűkítve |
| Ventilátor | silent…full, auto | a készülék fokozatai + saját % | a készülék fokozatai (a mi 5 sávos neveinkkel) + saját %, ha van |
| Lamellák | lengés be/ki mindkét irányban + szögválasztók | ugyanez + lamellaszög-érzékelők | a lengés és az öt szög irányonként egy választóban (a klímanézet rajzolt lamellái) |
| Extrák | kiegészítő fűtés, hangjelzés, kijelző, kültéri csend, okos szem, ionizáló, hang, öntisztítás, teljesítménykorlát, szűrő-nullázás, érzékelők | szellő, kaszkád, gyorshűtés, friss levegő, tisztító, kiegészítő fűtés módja, follow me, öntisztítás, diagnosztika | mindkettőé |
| Párátlanító | humidifier entitás: módok, célérték 35–85; ventilátor, vízszint, szivattyú, gyerekzár, ionizáló, hangjelzés, tartály, szűrő | – | a HA beépítettjének minden funkciója |

- **A felvétel után csak helyben.** A felhő egyszer kell, egy V3-as készülék felvételekor: a tokent és a kulcsot a
  felhasználó saját MSmartHome-fiókjával kérjük el. Beépített vagy közös fiókot sosem használunk (az msmart-ng szállít
  ilyet): a készülék a felhasználóé. A token és a kulcs az eszközrekord kulcsa (`3:ac:<készülékazonosító>:<token + kulcs,
  base64>`: 64 + 32 bájt 128 karakter, a teljes kulcs 200 alatt marad); a V2-es készüléké `2:<fajta>:<készülékazonosító>:`.
  A készülékazonosító azért van a kulcsban, mert egy hozzáadott meghajtó rekordja csak a kulcsot, a címet, az ip-t és a
  terméket őrzi (extra nélkül).
- **A felhő alkalmazáskulcsai** (az MSmartHome app 1010-es azonosítója, a HMAC/IOT/belépési kulcsai) a gyártó appjáé,
  minden integráció ezeket használja; az appot azonosítják, nem minket. A tulajdonossal eldöntve (2026-12-07): úgy
  használjuk, mint a Home Assistant (csak V3-as készülék felvételekor, a felhasználó saját fiókjával, a jelszót nem
  tároljuk), és a v1.0 előtt hivatalos hozzáférést kérünk a Mideától.
- **A hangjelzést** a készülékek nem jelentik: a meghajtó őrzi (alapból be, mint a távirányítón), és minden paranccsal
  elküldi, ahogy a HA is (egy „restore” kapcsoló).
- **A lengés és a szög egy választóban:** `default` = nincs lengés, nincs rögzített szög (a készülékre bízva);
  `full_swing` = leng; az öt rögzített állás = a szög-tulajdonság (1, 25, 50, 75, 100). Szögek nélküli készülék csak az
  alapállást és a teljes lengést kínálja.
- **A lassú adatok** (energia, a diagnosztikai csoportok) percenként egyszer, az állapot és a tulajdonságok minden
  olvasáskor jönnek.

## Furcsaságok

- Az írás mindig a teljes állapot: az első olvasás előtti parancs előbb olvas.
- A kijelző váltható, nem állítható: a meghajtó csak akkor küldi a váltást, ha a jelentett állapot eltér.
- Az `out_silent` 3-ként megy (az 1 a midea-local szerint firmware-hibát ad).
- Az „elkerülő szellő” irányát csak szellő-paranccsal együtt fogadja (msmart).
- A Midea megszünteti a felhős tokenszolgáltatásokat (a midea_ac_lan README-je): a most felvett készülék helyben tovább
  működik, de új V3-as készülék felvétele egy nap leállhat. Az újrapárosított készülék új tokent kap.

## Nyitott kérdések

- Valódi készüléken nem próbáltuk (nincs kéznél): a keretek a fenti források szerintiek; a mock ugyanezeket a kereteket
  beszéli (V2 és V3, valódi titkosítással), így a kódolónk és a dekódolónk egymással egyezik, készülékkel még nem.
- A felhős belépés (MSmartHome) az msmart-ng leírása szerint készült, a valódi felhővel nem futott.
- Az iECO értékének felépítése (msmart: `[0, …]` + 10 nulla bájt) bizonytalan; mi `[0, on]` + 10 nulla bájtot küldünk.
- A gyártói app kulcsai: egyelőre használjuk (lásd a döntéseket); a hivatalos hozzáférést a v1.0 elé tervezzük. Ha a
  Midea kicseréli a kulcsokat, új V3-as készülék a frissítésünkig nem vehető fel (a felvettek helyben tovább működnek).
- A Midea újabb, API v2-es készülékei (HA: „partially supported”) és a 0xCC kereskedelmi készülékek nincsenek lefedve.

## Képességfelmérés (2026-12-09)

A források 2026-12-09-én újra átolvasva: a HA beépített `midea` integrációja (dev: climate, humidifier, switch, select,
sensor, binary_sensor, button, diagnostics, config_flow; AC/A1-hez nincs number és fan entitás, saját szolgáltatás,
beállítási folyamat) és a közösségi `midea_ac` (main: climate a `set_follow_me` / `send_follow_me_temperature`
szolgáltatásokkal, switch, select, sensor, binary_sensor, number, button; csak klíma, a beállításaival). Valódi készülék
nincs kéznél: a „valódi” oszlop üres.

### Midea klíma (0xAC)

| Funkció | Protokoll | Értékek | HA beépített / midea_ac | Nálunk |
|---|---|---|---|---|
| Be/ki, mód | C0 be/ki, mód (a B5 szűkíti) | auto, hűtés, szárítás, fűtés, ventilátor; ki | mindkettő | Igen |
| Célhőmérséklet | C0 célérték (+ fél fok) | 16–30 °C (B5 min/max), 0,5-ös vagy 1-es lépés | mindkettő | Igen |
| Okos szárítás kívánt páratartalommal | okos szárítás mód, kívánt páratartalom | 30–80 % | midea_ac | Igen (szám, szárítás módban) |
| Ventilátor | C0 ventilátor 0–102 | silent…full, auto; saját % | mindkettő (midea_ac: szám) | Igen (5 sáv + auto; %, ha a készülék tud saját sebességet) |
| Programok | eco, turbó, alvás, fagyvédelem, komfort, iECO | mód és képesség szerint | mindkettő (comfort: beépített; ieco: midea_ac) | Igen (mind a hat, a képességekre szűkítve) |
| Lengés és lamellaszögek | C0 lengésbitek; B1 szögek | ki/függőleges/vízszintes/mindkettő; irányonként öt szög | beépített: lengés + szögválasztók; midea_ac: szögválasztók (megfordítható) | Igen (a lengés és a szög irányonként egy választóban) |
| Kijelző | váltás (külön 0x41) | be/ki | mindkettő | Igen |
| Ionizáló / tisztító | C0 tisztító | be/ki | beépített `anion`; midea_ac tisztító be/ki **és többfokozatú választó** | Részben: csak be/ki (a többfokozatú tisztító: MIDEA-24) |
| Kiegészítő fűtés | kiegészítő fűtés módja | ki / kiegészítő / csak kiegészítő | mindkettő | Igen |
| Elkerülő / enyhe / szellőmentes, irány | B1 | | midea_ac | Igen |
| Kaszkád légáram | B1 | | midea_ac | Igen |
| Gyorshűtés | | | midea_ac | Igen |
| Friss levegő | B1 | fokozatok | (beépített: nincs; midea_ac: a könyvtárában) | Igen |
| Teljesítménykorlát | B1 | fokozatok | mindkettő | Igen |
| Okos szem, öntisztítás, kültéri csend, hang | B1 | be/ki | beépített | Igen |
| Öntisztítás indítása / fut | | gomb, bináris | midea_ac | Igen (a kapcsoló mutatja és indítja) |
| Hangjelzés | minden paranccsal megy | be/ki, sosem jelenti | beépített (restore kapcsoló), midea_ac beállítás | Igen (a meghajtó őrzi) |
| Follow me + szobahőmérséklet | külön 0x41 | be/ki, 0–37 °C | midea_ac szolgáltatások | Igen |
| °F a készüléken | C0 | be/ki | midea_ac (a HA mértékegységét követi) | Igen (kapcsoló) |
| Beltéri / kültéri hőmérséklet, páratartalom | C0, 5-ös csoport | °C, % | mindkettő | Igen |
| Energia (összes, mostani működés), teljesítmény | 4-es csoport (BCD vagy bináris) | kWh, W | mindkettő (midea_ac: formátum-beállítás) | Igen (a formátumot felismeri) |
| Szűrő-figyelmeztetés, nullázás | C0, parancs | | mindkettő | Igen |
| Hibakód, PMV | C0 | | beépített (a PMV alapból ki), midea_ac (hibakód attribútum) | Igen |
| Az 1, 2, 5, 7, 11-es csoport diagnosztikája | 41 21 01 4x | kompresszor Hz/A/V, hőcserélők, nyomóoldal, ventilátor-fordulatszám, szivattyú, leolvasztás, kültéri teljesítmény, lamellaszögek | midea_ac (alapból ki) | Igen |
| A kompresszor teljesítménye és hőmérséklete, az elpárologtató és a kondenzátor hőmérséklete, víz be/ki | (a beépített érzékelőlistája, ha jelenti) | W, °C | beépített, csak ha a könyvtár jelenti | Igen (2026-12-10: 7-es csoport = kompresszor-teljesítmény, 1-es csoport = nyomóoldal, elpárologtató, kondenzátor; a víz be/ki nem klímaérték; MIDEA-25) — korábban: Nem (MIDEA-25: a midea-localban ellenőrizendő, melyik klíma és melyik keret adja) |
| Gyerekzár | | | a beépített sok fajtánál felsorolja; klímánál nem biztos | – (a MIDEA-25-tel ellenőrizendő) |
| Diagnosztika | | nyers attribútumok (token, kulcs kitakarva) | mindkettő | Igen |
| Beállítások: hőmérséklet lépése, ventilátor lépése, fordított vízszintes szögek, képességek felülírása, csak-ventilátor kerülőút, frissítési köz | | | midea_ac | – (a készülék képességei döntenek; készülékenkénti hangolás nincs; kérésre MIDEA-S ötlet) |

### Midea párátlanító (0xA1)

| Funkció | Protokoll | Értékek | HA beépített | Nálunk |
|---|---|---|---|---|
| Be/ki, mód | 48 / válasz | készülékenkénti módok (beállított, folyamatos, okos, ruhaszárítás, cipőszárítás…) | humidifier | Igen |
| Kívánt páratartalom | | 35–85 % | humidifier | Igen |
| Mért páratartalom, hőmérséklet | válasz | | érzékelők | Igen |
| Ventilátorsebesség | | a készülék fokozatai | select | Igen |
| Vízszint-beállítás, tartályszint, tele a tartály | | | select, sensor, binary | Igen |
| Szivattyú | | be/ki (ha van) | switch | Igen |
| Jár a szivattyú | | bináris | `water_pump_running` | – (2026-12-10: a `water_pump_running` a klíma kondenzvíz-szivattyúja, 2-es csoport 8. bájt 4. bit, ezt olvassuk; az A1 csak a szivattyú kapcsolóját mondja meg, és hogy van-e, 9. bájt 3/4. bit, mindkettő megvan; MIDEA-26) |
| Gyerekzár, ionizáló, lengés, hangjelzés | | | kapcsolók | Igen |
| Szűrő-figyelmeztetés, nullázás, hibakód | | | binary | Igen |
| Diagnosztika | | | van | Igen |

Összegzés: HA-szint, kivéve a MIDEA-24-et (többfokozatú tisztító), a MIDEA-25-öt (a további érzékelők, amelyeket a HA
beépítettje akkor mutat, ha a könyvtárában megvannak) és a MIDEA-26-ot (jár-e a párátlanító szivattyúja). A midea_ac
készülékenkénti hangolási beállításait nem kínáljuk: a meghajtónk helyette a készülék képességeit olvassa.

### Utóellenőrzés (2026-12-10)

- MIDEA-24 (többfokozatú tisztító): a `midea_ac` `select.py` egy `PurifierMode` felsorolást és
  `supported_purifier_modes`-t használ, de az msmart-ng fő ágában és az általa rögzített 2026.11.1-es kiadásban
  (`device.py`, `command.py`) egyik sincs: a tisztító ott be/ki (C0 / 40 payload[9] 0x20; B5 0x021E = 1: van
  tisztító; a 0x021E tulajdonság nincs a támogatottak közt). Forrás nélkül nem készül; ha egy későbbi kiadás
  megmutatja a fokozatok kódolását, akkor.
- MIDEA-25: a 41 21 01 4x csoportok (1: kompresszor Hz / A / V, T1–T4, nyomóoldal; 2: beltéri ventilátor, a
  kondenzvíz-szivattyú jár; 5: páratartalom, leolvasztás; 7: kültéri egység teljesítménye W) mind megvannak.
- MIDEA-26: lásd fent.
