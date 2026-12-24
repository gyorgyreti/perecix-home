# Huawei SUN2000 inverter – összevető jegyzet

[English version](NOTES.md)

Huawei SUN2000 inverterek a helyi hálózaton. A kapcsolat Modbus TCP, kétféleképpen:

- a **Smart Dongle**-on át (Wi-Fi vagy LAN, port 502), vagy
- az inverter saját Wi-Fi-jén (újabb firmware-en port 502, régebbin 6607).

Az inverter látja a hozzá kötött **LUNA2000** akkut és a **DTSU666-H** mérőt (Modbus-egység: 1). 0.95.0 óta RS485-ön
is (a közös `drivers/_core/modbus.py`: `rtu://`, `serial:`, `modbus://`), és ugyanez a meghajtó kezeli az **EMMA**
energiamenedzsert és az **SCharger** autótöltőt is, külön eszközként (`emma.py`: a regisztertérképük).

## Források

1. **Huawei „SUN2000 MODBUS Interface Definitions”**: a regisztertérkép.
   - 30000-től: az eszköz adatai;
   - 32000-től: állapot, riasztások, PV, AC, energiák;
   - 37000-től: akku és mérő;
   - 40000 és 47000 között: beállítások.
2. **`huawei-solar-lib`** (a `../reference/huawei-solar-lib` másolatban; csak protokoll-ismeretként olvasva):
   - a regiszterek skálái;
   - a 64 regiszteres olvasási korlát, kis hézagokkal;
   - a kapcsolódás utáni 1 s várakozás;
   - a 0x41-es Huawei-függvény belépése (0x24 kihívás, 0x25 felhasználónév + HMAC-SHA256(SHA256(jelszó), kihívás), a válaszban az inverter saját MAC-je);
   - a 49999-es „heartbeat” regiszter;
   - az időszak-regiszterek bájtrendje (TOU: `H` + 14 × `HHBB`, fix: `H` + 10 × `HHI`, csúcslevágás: `H` + 14 × `HHIB`).
3. **Home Assistant `huawei_solar`** (HACS-integráció, dokumentáció és kód):
   - érzékelők inverterre, mérőre, akkura és optimalizálókra;
   - kapcsolók: hálózati töltés, alacsony fogyasztású mód, back-up szigetüzem, MPPT-keresés, indítás / leállítás;
   - választók: akku üzemmód, többlet PV, csúcslevágás, back-up feszültség, a betáplálási korlát mérése;
   - számok: korlátok, töltöttségi szintek, teljesítménycsökkentés;
   - szolgáltatások:
     - kényszerített töltés / kisütés idő vagy töltöttség szerint;
     - betáplálási korlát W / % / nulla / DI / visszaállítás;
     - TOU-, fix- és csúcslevágási időszakok;
   - „jogosultság emelése” (telepítői belépés).

   Frissítés: 30 s; a beállítások 15 percenként.
4. **Fájlátvitel** (a `huawei-solar-lib` `modbus_pdu.py`, `files.py` alapján, protokoll-ismeretként): 0x41 / 0x05
   indítja (fájltípus és lekérdezés; a válasz a hosszt és a keretméretet adja), 0x06 kéri a kereteket (sorszámmal,
   amíg a hossz meg nem telik), 0x0C zárja (a fájl CRC-je, Modbus CRC-16 – a könyvtár bájtcserés összevetése ugyanezt
   jelenti). 0x45: az optimalizálók rendszerinformációja (V100–V103 változat), 0x44: valós idejű adatok 5 perces
   egységekben (a legutóbbi 10 percet kérjük, mint a FusionSolar app). Közvetlen kapcsolatnál belépés kell hozzá.
5. **EMMA, SCharger**: a könyvtár `registers.py` (EMMA: 30000–31946 értékek, 40000–40470 beállítások; SCharger:
   30000–30519, 40000–40205; a csatlakozó („SmartAcGun”) 31000–31041 és 41000–41021 a töltő utáni egységen) és a
   HA `number.py`, `select.py`, `switch.py` (a korlátok és a dinamikus határok), a felderítés (`config_flow.py`: a
   0-s egységgel kezd, a „read device identification” 0x87-es objektumától az eszközlista).
6. **Ismert hibák (issue-k, a wiki)**:
   - az inverter egyszerre csak egy Modbus-kapcsolatot fogad (a FusionSolar app vagy egy másik program kiszorítja);
   - a Modbus TCP-t a FusionSolarban be kell kapcsolni („Engedélyezés (korlátlan)”);
   - a 2023 előtti firmware-eken hiányoznak regiszterek;
   - közvetlen kapcsolatnál belépés nélkül az írás elutasítva (0x80-as kivétel).

## Összevetés és döntések

| Téma | Home Assistant | Mi |
|---|---|---|
| Modell | eszközönként külön (inverter, akku, mérő, optimalizálók) | **egy eszköz, csatornákkal**: 1. inverter, 2. mérő, 3. akku; ami nincs, kimarad |
| Változat | a beállításkor felderíti | a párosítás felismeri: egy- vagy háromfázisú (a modellnév `-L…`), van-e LUNA2000 (47000 = 2 vagy van kapacitás); ebből a négy modell egyike |
| Belépés | opció a beállításban (installer + jelszó) | a fiók (`account`, `username`) nem kötelező; ha nincs, írás előtt a gyári installer / 00000a; a Smart Dongle elutasítja a 0x41-et → nem kell belépni; elutasított belépés: `auth_failed`, „Fiók cseréje” |
| Szolgáltatások | HA-szolgáltatások paraméterekkel | beállítások és gombok: a kényszerítés teljesítménye, ideje, cél töltöttsége szám, az indítás négy gomb, a leállítás egy |
| Időszakok | szöveg soronként | ugyanaz a forma, `;`-vel is elválasztva (egysoros mező); átfedés és rossz forma: `invalid_value` |
| Korlát-ellenőrzés | a töltő- / kisütési teljesítmény ≤ az akku legnagyobbja | ugyanígy |
| Offline | hibánál újrapróbál | három kihagyott olvasás után offline, a számlálók megmaradnak |
| Akkuegységek, pakkok | eszközönként | a 2. egység és a pakkok saját csatornán (4–10), csak ami van (a pakk sorozatszáma nem üres); a Smart Dongle összegei a 11. csatornán |
| Optimalizálók | optimalizálónként külön eszköz, 5 percenként | optimalizálónként csatorna: 100 + a címe (a models.json a 101-et sablonként adja, a meghajtó ismétli); a fejléc a FusionSolar-név, ha van; a riasztásbitekből a legelső és a darabszám (enum, fordítható); hibás CRC vagy elutasítás: a csatornák kimaradnak, óránként újra; elutasított fiókot nem próbál újra (zárolná a telepítőt) |
| RS485 | soros kliens a beállításban | a közös Modbus-kapcsolat címei; RTU-n a 0x41-es válasz hosszát a 4. bájt adja (6 + hossz) |
| EMMA | elsődleges eszköz a 0-s egységen, alatta az inverterek, töltők | külön modell; a felvétel előbb a 0-s egységen nézi a modellnevet (`EMMA…`), aztán az 1-esen; a talált eszközök listája (egység: típus) a csatornáján, hogy a többi felvehető legyen |
| SCharger és csatlakozó | két eszköz (töltő, „SmartAcGun”) | egy eszköz: a csatlakozó értékei és beállításai a töltő csatornáján (a következő egységről); kW-ban, ahogy a töltő adja |

## Furcsaságok

- A 0xFFFF / 0x7FFF / 0xFFFFFFFF érték „nincs adat”: kihagyjuk.
- Az időbélyegek az inverter helyi idejét adják másodpercben 1970-től, időzóna nélkül.
- A mérő teljesítménye + = betáplálás; az akkué + = töltés (a GoodWe-vel ellentétes).
- A napok bitjei: 0. bit = vasárnap; a szövegben 1 = hétfő … 7 = vasárnap.
- Az optimalizálók riasztásbitjei közül néhány a felső biteken megismétlődik (túlmelegedés, rövidzár…): egyszer
  számoljuk.
- A 0x44-es fájl lehet üres (nincs friss 5 perces egység): akkor a csatorna csak az információkat mutatja.
- Az EMMA számlálói között 64 bitesek is vannak (u64 / i64); a 64 regiszternél hosszabb táblákat részekben olvassuk.

## Nyitott kérdések

- **Valódi inverteren nincs kipróbálva** (draft).
- 0.95.0 óta a HA teljes köre megvan (`docs/devices-and-features.hu.md` 17. pont, HW-01–HW-30). Valódi eszközön még
  igazolandó (feltevések):
  - az inverter a 0-s egységen is válaszol (a HA is ezzel kezd), így a felvétel az EMMA keresésével nem lassul;
  - a töltő csatlakozója a töltő utáni egységazonosítón van (a HA így köti össze őket);
  - a Smart Dongle-on át az optimalizálók fájlja belépés nélkül is jön.
- Négy modell: egy- és háromfázisú, LUNA2000 akkuval és anélkül. Az akku nélküli egyfázisú (0.94.1 óta saját
  modell) addig az akkus modell nevét kapta, üres akkucsatornával.

## Képességfelmérés (2026-12-09)

Mérce: a `huawei_solar` HACS-integráció (`../reference/huawei_solar`: sensor, number, select, switch, button) és a
`huawei-solar-lib` regisztertáblája. Gépi összevetés regisztercím szerint: az integráció minden `rn.*` entitásának
címe szerepel-e a meghajtónkban (`protocol.py`, `emma.py`; a pakkok, az MPPT-energiák és az EMMA mérőtáblái
képlettel számolt címekkel).

| Platform | Entitás (`rn.*`) | Nálunk hiányzik |
|---|---|---|
| sensor | 335 | csak a SmartLogger 40xxx / 50000-es és a SmartLogger külső mérőjének 32260–32357-es értékei |
| number | 32 | 0 |
| select | 12 | 0 |
| switch | 12 | 0 |
| button | 4 | 0 |

A SmartLogger (a nagyobb rendszerek adatgyűjtője) külön eszköz: a „Tervezett eszközök” között van
(`docs/devices-and-features.hu.md`, „A következő eszközök”). A meghajtó modelljeire (SUN2000 egy- és háromfázisú, akkuval
és anélkül, EMMA, SCharger) új hiány nincs; a 30 HW-sor mind „Igen”. Valódi eszközön még nem futott.
