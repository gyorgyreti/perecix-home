# Új eszköz bekötése (meghajtó)

[English version](new-device.md)

Ez az útmutató attól, hogy „támogassuk az X eszközt”, egy kész meghajtóig visz, amely minden teszten átmegy, és
teljesíti a projekt KÉSZ-listáját. Úgy készült, hogy az is egyedül végig tudja vinni, aki még nem látta a kódot.
Előbb olvasd el a [CONTRIBUTING.hu.md](../../CONTRIBUTING.hu.md)-t a telepítésért és a szabályokért. Ha valamit
keresel, nézd a [meghajtó-referenciát](driver-reference.hu.md) és a [tesztelési útmutatót](testing.hu.md).

**Tartalom:** [Mit építesz](#mit-építesz) ·
[0. lépés: az eszköz és a szabályok](#0-lépés-válaszd-ki-az-eszközt-és-olvasd-el-a-szabályokat) ·
[1. lépés: felmérés](#1-lépés-felmérés-kód-előtt) · [2. lépés: váz](#2-lépés-a-váz-létrehozása) ·
[3. lépés: modellek](#3-lépés-az-eszköz-leírása-manifest-és-modellek) ·
[4. lépés: protokoll és kapcsolat](#4-lépés-a-protokoll-és-a-kapcsolat-megírása) ·
[5. lépés: meghajtó](#5-lépés-a-képességréteg-driverpy) · [6. lépés: mock](#6-lépés-a-mock-a-szimulált-eszköz) ·
[7. lépés: szövegek](#7-lépés-szövegek-angolul-és-magyarul) · [8. lépés: egységtesztek](#8-lépés-egységtesztek) ·
[9. lépés: e2e](#9-lépés-az-alkalmazás-e2e-je-modellenként-egy-bejegyzés) ·
[10. lépés: Dev Tool](#10-lépés-a-dev-tool-ellenőrzése-és-e2e-je) ·
[11. lépés: követő dokumentumok](#11-lépés-a-követő-dokumentumok) ·
[12. lépés: szállítás](#12-lépés-verzió-changelog-és-az-utolsó-futtatás) · [KÉSZ-lista](#a-kész-lista) ·
[Gyakori hibák](#gyakori-hibák)

## Mit építesz

A meghajtó **egy mappa**, `drivers/<id>/`. Ahhoz, hogy az eszköz működjön, ezen kívül semmit nem kell módosítani. A
vezérlő megtalálja a mappát a lemezen (`drivers/_core/registry.py`), és betölti. A központ minden telepített
vezérlőnek elküldi (`server/pairing.py`, `driver_files`). A felület a jelentett képességekből rajzolja meg az
eszközt. A mockja révén szimulált eszközként is felvehető. Így készült a TP-Link Tapo (`drivers/tapo`) és az ONVIF
(`drivers/onvif`). Jó olvasnivalók, bár nagyok.

```text
drivers/<id>/
  __init__.py        egy docstring: mi ez a meghajtó
  manifest.json      ki ez: név, átvitel, felfedezés, párosítási lépések, minőség, hibák (angolul)
  models.json        a modelltábla: melyik modellnek milyen csatornái és képességei vannak
  protocol.py        csak az üzenetek: bájtok, JSON, titkosítás. Hálózat nélkül, önmagában tesztelve.
  connection.py      a kapcsolat egy valódi eszközzel: kapcsolódás, kérés, bontás, újrakapcsolódás
  driver.py          a képességréteg: állapot olvasása, parancsok, párosítás, diagnosztika
  mock.py            a szimulált eszköz: memóriából beszéli a protocol.py-t (és a mock-kapcsolata)
  diagnostics.py     ami a hibakeresést segíti, soha nem titok
  __main__.py        python -m drivers.<id> mock | state <cím>
  strings.hu.json    minden felhasználói szöveg magyarja (az angol a manifestben és a models.json-ban)
  fixtures/          az eszköz válaszai (legalább state.json; valódi, rögzített válaszok, ha vannak)
  NOTES.md           a felmérés: források, mások megoldása, furcsaságok, nyitott kérdések
```

A mappán kívül csak teszteket és dokumentumokat érintesz: az e2e bejegyzéseket, a funkciólistát, az
állapottáblát, a `VERSION`-t és a `CHANGELOG.md`-t. Ezeket a 9–12. lépés magyarázza el. Ritkán egy képesség még
hiányzik a katalógusból (lásd a [3. lépést](#3-lépés-az-eszköz-leírása-manifest-és-modellek)).

**Hogyan beszélnek a részek:** a felület és az automatizmusok csak a katalógus (`drivers/_core/catalog.json`)
**képességeit** ismerik, pl. a `switch`-et az `on` tulajdonsággal, vagy a `light`-ot a `brightness`-szel és a
`color`-ral. A meghajtó ezeket fordítja le az eszköz saját protokolljára. Egy parancs már a katalógus szerint
ellenőrizve érkezik az `execute()`-ba (típus, tartomány, írási jog), ezért értéket soha nem ellenőrzöl kézzel.

## 0. lépés: válaszd ki az eszközt, és olvasd el a szabályokat

- A tervezett eszközök sorrendben a `docs/devices-and-features.hu.md` **„A következő eszközök”** részében vannak. A
  következőt vedd, hacsak a tulajdonos mást nem mond.
- Kemény szabályok (a `CLAUDE.md`-ből; a CONTRIBUTING is felsorolja őket):
  - **Helyi elsőként.** Vezérlés az otthoni hálózaton, nem a gyártó felhőjén. A felhő egyszer, csak beállításra
    használható (pl. egy helyi kulcs lekérésére).
  - **Saját kód.** A Home Assistant, az openHAB, a Zigbee2MQTT, a Z-Wave JS és az ESPHome protokoll-ismeret és
    ötletek forrása. A kódjukat soha ne másold, és ne függj a csomagjaiktól.
  - **Új függőség csak a tulajdonos igenjével.** Letöltés előtt engedély kell. Inkább a Python standard könyvtára
    (meg a `cryptography`, ami már megy a vezérlőkre).
  - **A valódi eszköz nem tesztpad.** A mockon fejlessz. Mielőtt valódi eszközhöz nyúlsz, olvasd ki az állapotát.
    Ha használatban van, kérdezz. Utána állítsd vissza. Védettnek jelölt eszközt soha ne kapcsolj.
  - **Titok nem kerül a repóba:** se kulcs, se tanúsítvány, se e-mail-cím, se valódi eszközazonosító. A
    fixture-ökben kitalált értékek legyenek (pl. `AA:BB:CC:00:00:01`, `192.0.2.10`).
  - **Minden felhasználói szöveg angolul és magyarul** ([7. lépés](#7-lépés-szövegek-angolul-és-magyarul)).
- A „teljes támogatás” azt jelenti: **mindaz, amit a Home Assistant az eszközre kínál**, minden funkció látszik és
  állítható a felületen, és mindegyik kipróbálható a szimulált eszközön. Ami ennél kevesebb, az hiányként szerepel;
  „majdnem kész” nincs.

## 1. lépés: felmérés (kód előtt)

1. **Nézd át a Home Assistant funkciókészletét** az eszközre: az integráció dokumentációs oldalát és a kódját (csak
   protokoll-ismeretként). Írd össze minden entitását, szolgáltatását, beállítását, eseményét és diagnosztikáját.
2. **Vesd össze, mások hogyan oldják meg:** a gyártó leírása, aztán a többi projekt kódja, aztán a hibajegyeik
   (ismert firmware-hibák, időtúllépések, eltérő modellek). A referenciaprojektek helyi, sekély klónjai a
   `../reference/`-ben lehetnek. Ha nincsenek, olvasd a dokumentációjukat és a forrásukat a weben (a GitHub
   oldalainak olvasása nem letöltés); klónozás vagy telepítés előtt kérdezd meg a tulajdonost.
3. **Az eredményt a meghajtó `NOTES.md`-jébe írd** (a váz létrehozza, lásd a 2. lépést). Ezek a részek legyenek
   benne: források, összevetés (ki mit csinál, mit veszünk át ötletként), döntések, furcsaságok (modellenként vagy
   firmware-enként), nyitott kérdések. Angolul írd; a magyar ikerpár (`NOTES.hu.md`) akkor kerül mellé, ha a meghajtót a tulajdonos gondozza.
4. **Készíts modellenként képességtáblázatot, és mutasd meg a tulajdonosnak, mielőtt kódot írsz.** Egy sor minden
   funkcióra, ami az eszközben megvan (akár támogatjuk, akár nem): a funkció, hol van a protokollban (pl. a MIoT
   `siid.piid`, egy regiszter, egy parancs), az értékei vagy a tartománya, a valódi eszközről olvasott érték, ha van
   kéznél (**csak olvasás**: felmérés közben semmit nem állítunk), és hogy ma támogatjuk-e. Források: a gyártó
   adatlapja, a protokoll saját leírása (pl. a pontos modell MIoT-specje), a Home Assistant és a többi integráció,
   a hibajegyeik. Az eltérő modell (más értékek, hiányzó szolgáltatás) saját oszlopot vagy táblázatot kap. A táblázat
   a `NOTES.md`-be kerül; a fejlesztés akkor indul, ha a tulajdonos látta.
5. **Vedd fel a funkciósorokat a `docs/devices-and-features.md`-be** és a magyar ikerpárjába (`devices-and-features.hu.md`).
   Az állapottábla az angolból készül. Új részt adj hozzá **„A következő eszközök” („The next devices”) elé**, és annak a résznek a számát léptesd. Ha az eszköz szerepel a számozott
   listájában, vedd ki onnan. A formátum:

   ```markdown
   ## 13. Acme Wi-Fi aljzatok (`drivers/acme`) – 2026-12-06

   HA: az `acme` integráció (kapcsoló, mérések, LED, gyerekzár, firmware-frissítés). Részletek: `drivers/acme/NOTES.hu.md`.

   | Azonosító | Funkció | Leírás | Perecix Home |
   |---|---|---|---|
   | ACME-01 | Be/ki | `switch.turn_on/off`. | Igen (a csempén; jelenetben és automatizmusban is) |
   | ACME-02 | Fogyasztásmérés | W, V, A, kWh érzékelők. | Nem |
   | ACME-03 | Jelenetek | Az eszköz nem kínálja. | – |

   Saját ötletek: ACME-S1 …

   Valódi eszközön: még nem.
   ```

   - A rész címében **szerepelnie kell a `` (`drivers/<id>`) ``-nek**. Az állapottábla erről találja meg.
   - A sorok azonosítója `ELŐTAG-NN` (nagybetűs, szabadon választott előtag). Az utolsó oszlop **`Igen`**-nel
     (az angolban `Yes`) kezdődik (látszik és állítható a felületen, **és** működik a szimulált eszközön), **`Nem`**-mel (`No`; hiányzik vagy
     csak félig van meg) vagy **`–`**-vel (nem vonatkozik rá; nem számít bele). A cella többi része szabad szöveg.
     Kezdd `Nem`-mel, és amit befejeztél, írd `Igen`-re.
   - A Home Assistanton túli saját ötletek a „Saját ötletek” alá kerülnek, `ELŐTAG-S1`, … azonosítóval. A
     készültségbe nem számítanak bele.
   - A „Valódi eszközön” státusz, nem feltétel. Írd azt, hogy „még nem”, ha nem tudtad kipróbálni.
   - A fájl elején lévő összesítő táblába („Összesítés”) is vegyél fel egy sort.

## 2. lépés: a váz létrehozása

```bash
python -m tools.new_driver new acme --name "Acme Wi-Fi plug" --transport wifi --kind-hu Aljzat \
    --model "Acme P1 smart plug" --capability switch:outlet --capability power_meter
python -m drivers.acme mock          # a meghajtó a saját mockját olvassa: kiírja az eszközmodellt
python -m tools.new_driver check acme
```

- `--transport`: hogyan érhető el, a manifest átvitelei közül ([meghajtó-referencia](driver-reference.hu.md#manifestjson); a `python -m tools.new_driver new --help` felsorolja őket).
- `--kind-hu`: az eszközfajta magyarul, a felületen látszik (pl. `Aljzat`, `Lámpa`, `Érzékelő`, `Klíma`,
  `Kamera`).
- `--capability`: a katalógusból `típus` vagy `típus:eszközosztály`, vagy JSON-objektum egy opciókkal bíró
  képességhez, pl. `--capability '{"type": "light", "color_modes": ["rgb", "color_temp"], "effects": ["rainbow"]}'`.
  Képességenként ismételd; mind az 1. csatornára kerül.

A mappa azonnal fut. A `protocol.py` egy helyőrző JSON-protokoll, amelyet a `mock.py` beszél, így a meghajtó
szimulált eszközként felvehető, mielőtt a valódi protokollt megírnád. A `check` öt eredményt ír ki: **files**,
**strings**, **imports**, **mock** és **link**. Egy friss váznál csak a **link** bukik el, mert a protocol.py, a
connection.py és az `__init__.py` leírása még a helyőrző. Ha más nem bukik el, a mappa szerkezetével kész vagy. A
**strings** minden angol szöveg magyarját kéri, amelyet a felület mutat, ott, ahol a felület keresi: minden képesség
feliratát, a nehézségi megjegyzéseket és egy választás címeit a `labels`-ben, a leíró szót tartalmazó modellnevet
(„single-phase inverter”; a puszta terméknév, pl. „Shelly Plus 1”, mindkét nyelven ugyanaz) a `models`-ben, minden
beállítási szöveget a `setup`-ban, a manifest `account`-ját és `address_hint`-jét; azt a kulcsot, amelyet a felület
nem olvas (pl. egy `difficulty` részt), jelzi.

Ugyanez a váz a Dev Tool webes szerkesztőjében is elkészíthető (`npm run dev:devtool`, aztán
`http://127.0.0.1:5180/`), amely a meghajtót a böngészőben futtatja is. A kettő ugyanazokat a fájlokat adja.

## 3. lépés: az eszköz leírása (manifest és modellek)

Szerkeszd a `manifest.json`-t és a `models.json`-t. A [meghajtó-referencia](driver-reference.hu.md) minden kulcsot
felsorol. A lényeg:

- **manifest.json:** `discovery` (hogyan találja meg a vezérlő: mDNS, UDP-szórás, UDP-kérdés, BLE…; maradjon üres,
  ha a felhasználó a címet írja be), `pairing` (a lépések; `confirm_device` = a meghajtó ellenőrzi, hogy az eszköz
  válaszol), `account` (ha az eszköz csak a gyártói fiókkal működik), `requirements` (rögzített verzióval, csak a
  tulajdonos igenjével), `difficulty` (`easy` / `medium` / `hard` és egy angol megjegyzés), `errors` (angol szöveg
  minden használt hibakódhoz), `description` (angolul), `quality` (`draft`, amíg valódi eszközön nem futott).
- **models.json:** modellenként egy bejegyzés, mindegyikben `match` (ami azonosítja), angol `name` és a `channels`
  (vagy `uses` egy sablonnal). Egy többaljzatos elosztónak aljzatonként van egy csatornája. A beállítások
  `"category": "config"`-gal, a diagnosztika (jelerősség, firmware) `"category": "diagnostic"`-kal kerül be.
  Ezek a teljes nézetben látszanak, nem a csempén.
- **Képesség csak a `drivers/_core/catalog.json`-ból jöhet.** A legközelebbit válaszd. Az általánosak (`binary`,
  `number`, `enum`, `text`, `button`, `sensor:<fajta>`) a legtöbb beállítást és mérést lefedik. Előbb nézd meg,
  a meglévő meghajtók hogyan írják le a hasonló funkciókat (`grep -r '"type": "enum"' drivers/*/models.json`), és
  ugyanarra ugyanazt a nevet használd (pl. a gombesemények `single_push`, `double_push`, `long_push`).
- **Ha a katalógusból hiányzik valami,** előbb kérdezd meg a tulajdonost. A katalógus csak bővülhet. Vedd fel a
  `catalog.json`-ba, másold rá a `tests/fixtures/catalog_baseline.json`-ra, és futtasd a
  `python devtool/python/schemas.py`-t (újragenerálja a szerkesztő JSON-sémáit). Minden új képesség, tulajdonság
  és érték felületi szavát add hozzá **mindkét** nyelven a `shared/ui/src/capabilities/messages.ts`-ben (`hu` és
  `en`). Egy teljesen új képességtípusnak a nézete is kell a `shared/ui/src/capabilities/`-ben. Ez nagyobb munka:
  egyeztesd a tulajdonossal.

Minden szerkesztés után futtasd a `python -m drivers.<id> mock` és a `python -m tools.new_driver check <id>`
parancsot. A sémahibákat a fájllal és a hibával együtt jelzik.

**Egy nagy models.json-t** (egy inverter 60–140 mérését és beállítását) egy rövid Python-szkriptből írj a
`tools/models_json.py`-jal (a `Channel(1, "Inverter").add("number", label=..., driver=...)` egy csatornán típusonként
maga számozza a képességeket; a `write()` a repó formáját tartja), és a szkriptet ne tedd a meghajtó mappájába. Egy
képesség címe a csatornája, típusa és **példánya** (`instance`), és egy kiadott példányszám soha nem változik (a
mentett automatizmusok rá mutatnak). Kézi szerkesztés után a `python -m tools.models_json number <id>` az ütköző
képességnek („has number #1 twice”) a következő szabad példányt adja, a többit úgy hagyja, ahogy van.

## 4. lépés: a protokoll és a kapcsolat megírása

- **protocol.py:** csak kódolás és dekódolás: kérés összeállítása, válasz feldolgozása, titkosítás,
  ellenőrzőösszeg. Se socket, se szál, se idő. Tartsd meg a váz függvényneveit (vagy a driver.py-ban és a
  mock.py-ban is nevezd át): `read_request()`, `set_request()`, `action_request()`, `state_of(answer)` és
  `refused(answer)`. Rögzített válaszokkal teszteld.
- **connection.py:** egy osztály, `<Név>Connection(Connection)` (`drivers/_core/driver.py`): `connect()`,
  `close()`, `available` és a választ visszaadó `request(message)`. Hibánál `DriverError(kód, részlet)`, a közös
  kódokkal: `unreachable`, `timeout`, `auth_failed`, `protocol_error`, `busy`, `unsupported`, `invalid_value`,
  `not_paired`. Megszakadás után magától kapcsolódjon újra (a következő kérésnél).
- **Push-eszközök** (az eszköz magától küldi a változást): a kapcsolat tartsa a legutolsó állapotot, változáskor
  hívja a `self.notify(state)`-et, a meghajtó pedig tárolja (`link.on_change(...)`). A vezérlő nagyjából 5
  másodpercenként hívja a `read_state()`-et. Push-eszköznél ez a tárolt állapotot adja vissza, kérés nélkül.
- **Kímélendő, lekérdezett eszközök** (lassú webszerver, adatgyűjtő, korlátos felhő): a vezérlő ekkor is 5
  másodpercenként hívja a `read_state()`-et, ezért a meghajtó tartsa a legutóbbi értékeket, és minden forrást csak a
  saját időköze lejártakor kérdezzen (pl. Fronius: az energiafolyamot 10 s-onként, a többit percenként). Ha
  `connection_factory`-t kap (a mock, tesztben és szimulációban), az időközök legyenek 0-k, hogy a szimulált változás
  azonnal látsszon (`drivers/fronius/driver.py`: `self.intervals`).
- **Két protokoll egy eszközhöz** (pl. olvasás HTTP-n, írás Modbus TCP-n): akkor is egy kapcsolatosztály; a
  `request(message)` az üzenet kulcsairól ismeri fel, melyik (`{"http": path}` vagy `{"modbus": unit, "pdu": bytes}`),
  és a mock `respond(message)`-e mindkettőre válaszol. A második port a címbe kerül (`host:port`), és a manifest
  `address_hint`-je írja le.
- **Importok:** a csak a valódi kapcsolathoz kellő könyvtárat (`bleak`, `av`, akár `cryptography`) **abban a
  függvényben** importáld, amelyik használja, soha ne a modul tetején. A meghajtó a böngészőben (Pyodide) is fut a
  mockján, ahol ezek a csomagok nincsenek meg. Egy teszt ezt ellenőrzi. Ahol magának a mocknak kell titkosított
  bájtokat küldenie (a titkosítás a vezetéken menő formátum, pl. egy titkosított mérő kerete), ott a
  visszafejtésnek kell egy tiszta Python útja arra az esetre, ha az import nem sikerül (`drivers/p1/protocol.py`: a
  `_aes_block` egy kis AES-re vált, a `cryptography`-val összevetve tesztelve).
- **A titok** (helyi kulcs, jelszó, token) a vezérlőn, az eszközrekord `key` mezőjében van. Soha nem kerül
  naplóba, diagnosztikába, az állapotba vagy a repóba.

## 5. lépés: a képességréteg (driver.py)

A váz meghajtója már működik. Ezeket a részeit igazítsd (minden metódus: `drivers/_core/driver.py`):

- **`model_for(device)`:** a tárolt eszközhöz tartozó models.json-bejegyzést választja. A vezérlőn a
  `device["product"]` a modell `name`-je, szimulált és valódi eszköznél is (valódinál az a `model`, amit a
  `pair_step` visszaadott). A Dev Tool `device["model"]`-ként adja át. A váz `model_for`-ja már mindkettőt olvassa,
  a váz mockja pedig azt a modellt szimulálja, amelyre készült. Ha átírod őket, ez maradjon meg.
- **`read_state(device)` → `DeviceModel`:** a csatornák, mindegyik képesség `state`-jével. Az állapotban csak a
  katalógus tulajdonságai vannak, a mértékegységükben (W, °C, %…). Hibánál `online=False`-szal és
  `problem=<hibakód>`-dal add vissza a modellt, ne dobj kivételt.
- **`execute(device, address, command)`:** a `command` `{"set": {tulajdonság: érték}}` vagy `{"action": név,
  "args": {...}}`. Az `address`-nek `.channel`, `.capability` és `.instance` mezője van. A váz szerint hívd a
  `self.catalog.check_set()` / `check_action()`-t, küldd el, és add vissza az új értékeket.
- **`pair_step(step, data)`:** az első lépés `{"address", "ip"}`-t kap (és `"key"`-t, ha a felhasználó fiókot
  adott meg). Add vissza: `PairStep("done", data={"model": <models.json név>, "key": <titok vagy "">})`, vagy
  `PairStep("error", code=...)`. Egy talált eszköz (`discover`) is ad `"model"`-t.
- **`discover(match)`:** ha a manifestben van `discovery` szabály, egy jelöltet ad a felvételi listába (lásd
  `drivers/tapo/driver.py` vagy `drivers/onvif/driver.py`).
- **`live_write()`:** csak `live` tulajdonságokra (fényerő, szín, hangerő, pozíció), csúszka húzása közben. Azonnal
  küld, nem vár.
- **`diagnostics(device)`:** modell, firmware, kapcsolat és nyers állapot, de **soha** nem kulcs, token vagy
  jelszó. Egy teszt titkot tesz a rekordba, és ellenőrzi, hogy nem jön vissza.

## 6. lépés: a mock (a szimulált eszköz)

A `mock.py` teszi az eszközt hardver nélkül kipróbálhatóvá: az egységtesztekben, a Dev Toolban (a böngészőben), a
vezérlőn „szimulált eszközként” és az e2e-ben. Az alakja rögzített (`drivers/_core/mock.py`):

- **Pontosan egy `MockDevice`-alosztály.** A `respond(request)` egy kérésre felel, az eszköz saját protokolljában
  (a protocol.py-jal, így a mock a kódolásodat is ellenőrzi). Az argumentum nélküli `MockX()` legyen egy hihető
  eszköz. A `for_record(record)` azt az eszközt adja, amelyet egy tárolt szimulált eszköz jelent
  (a modell neve a `record["product"]`-ban vagy a `record["model"]`-ben), így **a models.json minden modellje önmagaként szimulálódik**.
- **Legfeljebb egy mock-kapcsolat**, `Mock<a valódi kapcsolat neve>` néven (pl. `MockAcmeConnection`), és
  `MockAcmeConnection(target, device)` alakban jön létre. A valódi kapcsolat minden nyilvános metódusa megvan
  rajta, ugyanazokkal a paraméterekkel (egy teszt összeveti). Ha a meghajtó csak `request()`-et hív, nem kell
  saját: a sima `MockConnection` kiszolgálja.
- **A mock-kapcsolatban se szál, se socket**, és a `connect()`-ből nincs `notify()`. A böngészőben se szál, se
  socket nincs.
- **`simulations()` / `simulate(action)`:** amit egy ember magán az eszközön tenne, pl. megnyomja a gombját,
  kinyitja az ajtót, kihúzza a konnektorból. A szimulált eszköz teljes nézete ezeket a „Szimuláció” alatt kínálja,
  és az e2e is ezeket használja. A feliratok `{"hu": ..., "en": ...}` alakúak.
- **`pairing_hints()`:** amit a felhasználó a valódi eszközről leolvasna (egy kód, egy kulcs). Szimulált eszköznél
  a felvételi ablak mutatja.
- A kezdőállapot a `fixtures/`-ben legyen (a váz a `fixtures/state.json`-t olvassa). A valódi eszköz rögzített
  válaszai is a `fixtures/`-be kerülnek, a titkok helyén kitalált értékekkel.

Próbáld ki egy futó stacken. Indítsd el a dev-stacket (`python -m tools.dev`, lásd a CONTRIBUTING-et), és lépj be.
Aztán nyiss meg egy vezérlőt, válaszd az „Eszköz csatlakoztatása” → „Szimulált eszköz” pontot, és vedd fel a
meghajtód minden modelljét. Minden funkciót próbálj ki rajtuk.

## 7. lépés: szövegek angolul és magyarul

A felület angolul és magyarul is megvan, és a meghajtó mindkettőt hozza:

- **Angolul** a meghajtó saját fájljaiban: a manifestben (`name`, `description`, `errors`, `difficulty.note`) és a
  models.json-ban (`name`, `setup`), valamint minden feliratban, amelyet a kód ad (csatornanevek, választási
  értékek).
- **Magyarul** a `strings.hu.json`-ban:

  | Kulcs | Mi |
  |---|---|
  | `name` | az eszközfajta (a `--kind-hu`-ból) |
  | `title`, `description` | a manifest neve és leírása |
  | `models` | `{angol modellnév: magyar}` |
  | `labels` | `{angol felirat: magyar}`: a kód feliratai, a csatornanevek, a nehézségi megjegyzés, egy enum `titles`-ei (az angol szövegükkel) (`{n}` helyőrző is működik: `"Outlet {n}": "Aljzat {n}"`) |
  | `values` | `{érték: magyar}`: egy enum `titles` nélküli értékei, események (pl. `"single_push": "Egy nyomás"`) |
  | `errors` | `{hibakód: magyar}`: pontosan ugyanazok a kódok, mint a manifest `errors`-ában, és mindig az `unreachable` |
  | `pairing` | `{lépés: magyar utasítás}` |
  | `setup` | `{angol modellnév: magyar}` egy modell `setup` szövegéhez |
  | `account` | a gyártói fiók magyar neve (vagy a kulcsé, `account_login: "key"` esetén) |
  | `address_hint` | a manifest `address_hint`-jének magyarja (mit írjon címként a kézi felvételnél) |
  | `account_help` | a manifest `account_help` szövegének magyarja (hogyan csináljon fiókot); a linkek felirata a `labels`-be kerül |

- A meghajtó angol fájljaiban és kódjában nem maradhat magyar betű. Kivétel a docstring, a `mock.py` és a
  `__main__.py`. A `tests/test_driver_rules.py` ellenőrzi.
- A felhasználó vagy az eszköz által adott neveket soha nem fordítjuk.
- A webes felület buildkor olvassa be a `strings.hu.json`-t. Az új magyar szövegekhez futtasd az `npm run build`-et
  (vagy indítsd újra a `python -m tools.dev`-et, amely szükség esetén buildel).

## 8. lépés: egységtesztek

Írd meg a `tests/test_<id>_driver.py`-t. Jó minta a `tests/test_tapo_driver.py`. Ezeket fedd le:

- **protokoll:** kódolás és dekódolás, rögzített vagy dokumentált válaszokkal;
- **a valódi kapcsolat a mock ellen:** ha a mock.py-ban egy kis helyi szervert teszel a `MockDevice` köré
  (HTTP/TCP/UDP a 127.0.0.1-en), a connection.py valóban tesztelhető, a hibás jelszóval és az időtúllépéssel együtt;
- **a meghajtó a mockján, minden modellen:** read_state, minden parancs, párosítás (siker és minden hiba), és
  titok nélküli diagnosztika.

Az általános szabályok maguktól lefutnak a mappádon (`tests/test_driver_rules.py`: séma, szövegek, a mock alakja,
nincs külső csomag importja a modul tetején, diagnosztika). Ugyanígy a `test_devtool.py` (az Ellenőrzés, 10.
lépés), a `test_contributed_drivers.py`, a `test_simulated_devices.py` és a `test_pairing.py` (szállítás).

```bash
python -m unittest discover -s tests -p "test_acme_driver.py"
```

## 9. lépés: az alkalmazás e2e-je (modellenként egy bejegyzés)

**A models.json minden modellje kap egy e2e-ellenőrzést** (a `tests/test_e2e_coverage.py` addig bukik, amíg
nincs). A `tests/e2e_smoke.py` `MOCK_DEVICES` listájába modellenként egy sort vegyél fel:

```python
("acme", "Acme P1 smart plug", "E2E Acme P1", None, "mock_plug"),
#  meghajtó  modellnév (pontosan, ahogy a models.json-ban)  az eszköz neve a tesztben  csempeméret  ellenőrző függvény
```

- A csempeméret `None` (kicsi), `"medium"` vagy `"large"`.
- Az ellenőrző függvény egy `MockDevice` segédet kap. Használj meglévőt, ha illik: `mock_plug` (kapcsoló + mérő),
  `mock_relays` (több kapcsoló), `tapo_plug`, `tapo_light` (egy lámpa fényereje és színe). Különben írj egy
  `def acme_plug(device):` függvényt a többi mellé, **fő funkciónként egy ellenőrzéssel**: használd a csempén vagy a
  teljes nézetben lévő vezérlőt, aztán várd meg az állapotot a `device.expect_state(...)`-tel vagy a
  `device.expect_item(...)`-mel.
- Az e2e felülete **magyar**, ezért a vezérlőket a magyar feliratukkal keresd (pl. az „E2E Acme P1” nevű eszköz
  kapcsolója az `"E2E Acme P1 kapcsoló"` nevű checkbox). A mintákat a meglévő függvényekben találod:
  `device.tile`, `device.app.open_full_view(device.widget)`, `device.widget.full`, `simulate(device, "<id>")`.

Futtasd (saját, eldobható Perecix Home-ot indít szimulált vezérlőkkel, valódi eszköz nélkül):

```bash
python tests/e2e_smoke.py --quick --headless --models "Acme P1 smart plug"
```

## 10. lépés: a Dev Tool ellenőrzése és e2e-je

- A `python -m tools.new_driver check <id>` mind az öt eredményre **ok**-ot kell mutasson. A `link` akkor lesz
  zöld, amikor a protocol.py, a connection.py és az `__init__.py` leírása már a sajátod.
- A Dev Tool e2e-je megnyitja a mappádat a Dev Tool webes felületén (`#/local/<id>`), betölti a böngésző
  Pythonjában, és a mockon **minden modell** egy funkcióját kipróbálja. Magától lefedi minden meghajtómappát, így
  csak futtatni kell:

  ```bash
  python tests/e2e_devtool.py --headless --drivers acme --only live
  ```

## 11. lépés: a követő dokumentumok

- **Az állapottábla** (`docs/driver-status.md`) generált. Minden modell-, teszt- vagy funkciósor-változás
  után:

  ```bash
  python devtool/python/status_table.py --write
  ```

  A `tests/test_status_table.py` bukik, amíg elavult, vagy ha a meghajtódnak nincs része a funkciólistában. Amit
  csak ember tud, az a `docs/driver-status.json`-ba kerül, pl. `"real": {"acme": "no"}` (nem próbálták
  valódi eszközön; „yes (2026-12-06, P1, fw 1.2)”, ha igen).
- **A funkciólista:** a részed minden sorát állítsd `Igen`-re vagy `Nem`-re, ahogy valójában áll, és töltsd ki az
  összesítő sort.
- **NOTES.md:** a döntések és a furcsaságok, amelyeket a kód írása közben találtál.

## 12. lépés: verzió, changelog és az utolsó futtatás

1. Emeld a `VERSION`-t. Egy új meghajtó új funkció, ezért **MINOR** (pl. `0.89.0` → `0.90.0`).
2. Tegyél bejegyzést a `CHANGELOG.md` elejére: mit tud az eszköz, melyek a modelljei, mi hiányzik még, és futott-e
   valódi eszközön.
3. Futtasd a gyorstesztet (30 s alatt): `python tests/quick.py --models "<minden modelled neve>"`. A ruff is:
   `python -m ruff check .`.
4. Javasold a tulajdonosnak a teljes tesztet: `python tests/full.py` és `python tests/e2e_smoke.py
   --headless`. Sokáig tart, ezért csak akkor fut, ha a tulajdonos kéri.
5. Commitolni csak kérésre, a saját ágadon (a pull request listáját lásd a CONTRIBUTING-ben).

## A KÉSZ-lista

Egy eszköz akkor **KÉSZ**, ha az alábbi pontok mindegyike teljesül. Ami hiányzik, azt a funkciólistában hiányként
kell jelezni. Az eredeti a `docs/driver-standard.hu.md` KÉSZ-listája.

**Felmérés**
- [ ] A Home Assistant funkciókészlete az eszközre átnézve (dokumentáció és kód, protokoll-ismeretként).
- [ ] Az összevetés (gyártó → mások kódja → a hibajegyeik) a `NOTES.md`-ben, a döntésekkel és a furcsaságokkal.
- [ ] A funkciósorok azonosítóval a `docs/devices-and-features.hu.md`-ben. A HA minden funkciója szerepel; a saját
      ötletek külön.

**Meghajtó**
- [ ] A szabványos mappa, hiánytalanul.
- [ ] Minden képesség a katalógusból, és egyetlen értéket sem ellenőrzünk kézzel.
- [ ] Közös dolgokra közös nevek (ugyanazok az esemény-, tulajdonság- és értéknevek, mint a többi meghajtóban).
- [ ] A hibák a közös kódokkal, és a meghajtó a kapcsolat megszakadása után magától helyreáll.
- [ ] A diagnosztikában nincs titok.
- [ ] A manifest őszinte: felfedezés, párosítás, `difficulty`, platformok, `requirements` (függőség csak a
      telepítővel vagy az automatikus frissítéssel érkezik), `quality`.
- [ ] A saját egységtesztje és az általános meghajtótesztek zöldek.

**Felület (angolul és magyarul)**
- [ ] Minden funkció látszik és állítható a felületen: a fők a csempén, mind a teljes nézetben.
- [ ] Felvehető a „Hozzáadás” ablakból (felfedezve vagy cím alapján), a saját eszközfajtájával és ikonjával.
- [ ] Az állapotai megkülönböztethetők: elérhetetlen, kikapcsolt, működő (érzékelőnél: friss jelentés).
- [ ] Minden felhasználói szöveg megvan angolul és magyarul.

**Automatizmusok és API**
- [ ] Minden olvasható állapota automatizmus-feltétel lehet.
- [ ] Minden eseménye (gomb) automatizmust indíthat, felirattal a felületen.
- [ ] Minden állítható funkciója automatizmus-művelet lehet, kivéve, amit biztonsági szabály tilt (az okát a
      funkciólistában meg kell adni).
- [ ] Az API v1-en (`/api/v1/devices`) olvasható és állítható, a katalógus szerint.

**Szimuláció és e2e**
- [ ] Minden modell és üzemmód, amelyet egy funkció igényel, szimulált modellként felvehető, és minden funkció
      működik rajta.
- [ ] Ami a valóságban az eszköznél történik (gombnyomás, új IP-cím), az a „Szimuláció” részből kiváltható.
- [ ] A models.json **minden modelljének** van e2e bejegyzése a `tests/e2e_smoke.py`-ban, a felületről felvéve.

**Dev Tool**
- [ ] A meghajtó megjelenik a Dev Tool élő előnézetében, betölt a böngésző Pythonjában, és a játszótéren minden
      funkciója működik a mockján.
- [ ] Az Ellenőrzés (`python -m tools.new_driver check <id>`) mindenhol ok.
- [ ] A valódi kapcsolat könyvtárai csak ott töltődnek be, ahol használják őket.
- [ ] A Dev Tool e2e-je minden modellen átmegy.

**Szállítás és dokumentumok**
- [ ] Eljut a vezérlőkre: a meghajtómappa magától megy; minden új függőség a `requirements-controller.txt`-ben (a
      tulajdonos igenjével).
- [ ] A `VERSION` és a `CHANGELOG.md` frissítve, a funkciólista és a NOTES.md naprakész, az állapottábla
      újragenerálva.

**Státuszok (nem feltételek):** *valódi eszközön kipróbálva* (funkciósoronként), `quality` a manifestben (`draft`
→ a `bronze`-hoz valódi eszköz kell → `silver` → `gold`), és hogy a `fixtures/` valódi eszközről való-e.

## Gyakori hibák

- **`import bleak` (vagy `av`, `cryptography`) a modul tetején** elrontja a Dev Toolt és egy tesztet. A függvényen
  belül importáld.
- **Egy mock-kapcsolat, amely szálat indít, vagy a `connect()`-ben `notify()`-t hív,** elbuktatja az általános
  tesztet, és megakasztja a böngészőt.
- **Magyar szöveg a driver.py-ban** (felirat, hiba) elbuktatja a `test_driver_rules`-t. A kódba az angol kerül, a
  magyar a `strings.hu.json`-ba.
- **A manifest `errors`-a és a `strings.hu.json` `errors`-a** ugyanazokat a kódokat sorolja fel.
- **Egy betűben eltérő e2e modellnév** a models.json-hoz képest elbuktatja a `test_e2e_coverage`-et.
- **Ha kimarad a `status_table.py --write`,** a `test_status_table` bukik.
- **Ha egy átírt `model_for()` vagy mock nem nézi a rekord modelljét,** minden szimulált modell az elsőnek
  látszik.
- **Valódi IP, MAC, sorozatszám, e-mail-cím vagy kulcs egy fixture-ben.** Commit előtt cseréld le.
- **Windows-konzol:** állítsd be a `PYTHONIOENCODING=utf-8`-at, ha egy szkript egy magyar betű vagy egy jel
  kiírásán elhasal.
