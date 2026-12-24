# Deye inverter – összevető jegyzet

[English version](NOTES.md)

Deye inverterek a helyi hálózaton, a Solarman adatgyűjtőjükön (Wi-Fi- vagy LAN-stick; a mikroinverteré beépített) át:

- egyfázisú hibridek (SUN-…K-SG0xLP1),
- háromfázisú hibridek alacsony (SG0xLP3) és nagy feszültségű (SG01HP3) akkuval,
- string inverterek (SUN-…K-G0x),
- mikroinverterek (SUN-M…G3/G4, SUN600/800G3).

## Források

1. **Deye Modbus-protokoll** (V104 / V105 / V118, a ha-solarman definícióiban hivatkozva): a regisztertérkép
   családonként. A 0. regiszter a család; a 32 bites értékek alsó szóval kezdődnek; a hőmérséklet `(nyers − 1000) / 10`.
2. **Solarman V5** (a `pysolarmanv5` dokumentációja, a `../reference` alatt; csak protokoll-ismeretként olvasva):
   - a keret: `A5`, hossz, `10 45`, sorszám, a logger sorozatszáma, `02`, időbélyegek, a Modbus RTU keret,
     ellenőrzőösszeg, `15`;
   - a válasz `10 15`, 14 bájtos fejléccel;
   - a logger saját keretei (szívverés, jelentés) közbejöhetnek.
3. **Home Assistant `ha-solarman`** (HACS-integráció, a `../reference/ha-solarman` másolatban):
   - a Deye-definíciók: `deye_hybrid.yaml` (egyfázisú), `deye_p3.yaml` (háromfázisú, a `mod` választja az LP3 / HP3
     skáláit), `deye_string.yaml`, `deye_micro.yaml`;
   - felfedezés: a „WIFIKIT-214028-READ” kérdés UDP 48899-re, a válasz „ip,mac,sorozatszám”;
   - frissítés: 60 s, a beállítások 5 perc, az adatok egy része óránként.
4. **Ismert hibák (issue-k)**:
   - a string és a mikroinverter éjjel alszik: a logger üres választ ad;
   - a logger egyszerre néhány kapcsolatot bír; a Solarman felhő is használja;
   - a régi (LSW-3 előtti) loggerek csak a felhőbe küldenek, helyben nem válaszolnak;
   - a háromfázisú nagyfeszültségű változat (HP3) egyes teljesítményeit 10 W-ban, az akku feszültségét 0,1 V-ban adja.

## Összevetés és döntések

| Téma | Home Assistant | Mi |
|---|---|---|
| Modell | a felhasználó választ definíciót (és `mod`-ot) | **a párosítás felismeri** a 0. regiszterből; az LP3 / HP3 skáláit a meghajtó maga választja |
| A logger sorozatszáma | a beállításban vagy a felfedezésből | a párosítás megkérdezi a loggertől (UDP), vagy a felhasználó adja meg (ha a logger nem mondja meg), és az eszköz **kulcsaként** őrzi; a felfedezett logger is így kerül fel |
| Csatornák | egy eszköz, sok entitás | hibrid: 1. inverter, 2. hálózat (fogyasztásmérőként is), 3. akku; string és mikro: csak az inverter |
| Időzónás programok | programonként 4–5 entitás | **egy szövegsor** a hat programmal (`ÓÓ:PP/W/töltöttség/töltés; …`), a napok `1234567`; a töltés-szó többi bitje megmarad |
| Bitmezők (időzónás, csúcslevágás) | bitenként írja | ugyanígy, előtte frissen olvassa a regisztert |
| Akkuszintek | külön számok | a sorrendet ellenőrizzük: lekapcsolás ≤ alacsony ≤ újraindulás |
| Írás | 0x10-es függvény | ugyanígy, egy regiszterre is |
| Offline | ismétel | három kihagyott olvasás után offline, a számlálók megmaradnak; az éjjel alvó inverter is így |
| Regiszterek | YAML-definíció családonként | **egy Python-tábla** (`registers.py`) mezőnként: regiszter(ek), fajta, skála, felirat, csatorna, írható-e, telepítői-e, olvasási ütem; a models.json ebből készül (`models_build.py`), a kiadott példányszámok megmaradnak |
| Kapcsolat | Solarman V5, Modbus TCP, RTU TCP-n, soros | ugyanez; a Modbus-utak a közös `drivers/_core/modbus.py`-on (a soros port termios-szal, csomag nélkül; Windowson átalakító kell) |
| Olvasási ütem | értékek, beállítások külön | értékek 30 s, beállítások és pakkok 5 perc, az inverter adatai 1 óra |
| Akkupakkok | a pakkok száma a 0x2712-ből, pakkonként sok entitás | ugyanígy; pakkonként saját csatorna (11–30), ahányat a BMS jelent |
| Hálózati védelem (DY-21) | szám / kapcsoló entitások | **telepítői beállítások** (`installer`): mindenki látja, csak admin írja, kérdés után; a szerver automatizmusban és jelenetben is elutasítja mástól |
| Számolt értékek | template-ek (veszteség, ciklus, SoH, kapacitás) | a meghajtó számolja; a névleges feszültséget (48 V) és ciklusszámot (6000) a vezérlő őrzi (`remember`), mert az inverter nem tudja |
| MPPT, fázisok | a definíció sorolja fel | az inverter jelentése szerint (az MPPT-k és a fázisok száma egy regiszterében) a nem használt PV-bemenetek és fázisok sorai kimaradnak |
| Óra | dátum-idő entitás | szövegként (`ÉÉÉÉ-HH-NN ÓÓ:PP:MM`) írható, és egy gomb a vezérlő idejére állítja |

## Furcsaságok

- A hálózati teljesítmény + = vételezés; az akkué + = **kisütés** (a Huawei-vel és a GoodWe-vel ellentétes).
- A GoodWe Wi-Fi-modulja ugyanarra a felfedező kérdésre válaszol; a Solarman loggert a csupa számjegy sorozatszám
  különbözteti meg (a GoodWe-meghajtó ezeket már nem veszi magáénak).
- A háromfázisú teljesítmények egy része 32 bites, a felső szó messze van (pl. 0x025C és 0x02BC); egy háztartási
  inverternél az alsó szó elég (±32 kW), ezért csak azt olvassuk.
- Bitmezők egy regiszterben: az egyfázisú hibrid 0x0146-osa (0. bit: fogyasztásmérő, 6/7.: AC-csatolás hálózati /
  fogyasztói oldal, 13.: aggregát bemenet), a háromfázisú 0x0081-ese (0. bit: aggregátos töltés, 8.: akku ébresztése).
  A HA ezeket egészben írja; mi frissen olvassuk, és csak a saját bitünket változtatjuk.
- A hálózati csúcslevágás az egyfázisúnál a 0x0118 8. bitje, a háromfázisúnál a **0x00B2 4. bitje** (0.94.x-ig a
  háromfázisúnál is a 8. bitet írtuk: hiba volt, 0.95.0-ban javítva).
- A mikroinverter EEPROM-jai a 0x0036-ba írt 1-gyel (vezérlőpanel) vagy 2-vel (kommunikációs panel) állnak
  alaphelyzetbe: telepítői gomb, kérdéssel.
- A relék szava (0x0228) egyszerre választás (melyik relék zártak) és bitek (2.: hálózat, 3.: aggregát).

## Nyitott kérdések

- **Valódi inverteren nincs kipróbálva** (draft).
- A HA minden Deye-értéke és -beállítása megvan (0.95.0; az összevetés: családonként 0 hiányzó).
- Ha a logger nem válaszol az UDP-kérdésre (más alhálózat), a sorozatszámát a felhasználó adja meg (0.94.1 óta): a
  manifest `account` mezője (`account_login: "key"`) egy nem kötelező mező a „Hozzáadás cím alapján” űrlapon és a
  beállításokban; a meghajtó a sima számjegyeket és a `{"username": "", "password": "<sorozatszám>"}` alakot is
  elfogadja, és a számjegyeket őrzi. A parancssor (`python -m drivers.deye state 192.168.1.50#2712345678`) is megy.

## Képességfelmérés (2026-12-09)

Mérce: a `ha-solarman` négy Deye-definíciója (`deye_hybrid.yaml`, `deye_p3.yaml`, `deye_string.yaml`,
`deye_micro.yaml`, a `../reference/ha-solarman` másolatban). Gépi összevetés: a definíciók minden `registers:`
sorának legalább egy regisztere szerepel-e a `registers.py` családtábláiban (a programok és az időzónás szó, a
háromfázisú hibrid 20 pakkja is).

| Definíció | Elemek regiszterrel | Nálunk hiányzik |
|---|---|---|
| `deye_hybrid.yaml` (egyfázisú hibrid) | mind | 0 |
| `deye_p3.yaml` (háromfázisú hibrid, LP3 / HP3) | mind | 0 |
| `deye_string.yaml` | mind | 0 |
| `deye_micro.yaml` | mind | 0 (az `EEPROM` (0x0036) nálunk művelet: `EEPROM_ACTIONS`) |

A számolt értékek (veszteség, ciklus, SoH, kapacitás) a meghajtóban vannak (lásd „Összevetés és döntések”). Új hiány
nincs; a 29 DY-sor mind „Igen”. Valódi inverteren még nem futott.
