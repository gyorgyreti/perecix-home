# Perecix Home – Meghajtó-szabvány és eszközmodell

[English version](driver-standard.md)

2026-11-26

Lépésről lépésre, külső fejlesztőknek is: [dev/new-device.hu.md](dev/new-device.hu.md) (angolul: [dev/new-device.md](dev/new-device.md)).

## Cél és alapelvek

Minden eszköz egy egységes, saját meghajtón át kerül a rendszerbe. Ugyanaz a mappaszerkezet, ugyanaz az adatmodell (eszköz → csatorna → képesség), ugyanaz a parancs- és állapotszemantika, ugyanaz a felület. Így a központ, az automatizmusok, a nyilvános API és a hidak egyetlen modellt ismernek, nem harmincféle meghajtót.

- **Saját kód.** A versenytársak kódját nem használjuk fel, csak ötletet és protokoll-tudást veszünk belőle.
- **Forrássorrend minden új integrációnál:**
  1. a gyártó leírása;
  2. a versenytársak megoldása (Home Assistant, openHAB, Zigbee2MQTT, Z-Wave JS, ESPHome);
  3. a hibajegyeik.

  Előtte rövid összevető jegyzet készül.
- **A modell adat, a protokoll kód.** Egy új modell lehetőleg egy új sor a modelltáblában, nem új kód.
- **Központi katalógus.** A meghajtó nem talál ki saját képességtípust, csak a katalógusból választ.
- **Nincs kézi lépés a vezérlőgépen.** Minden függőség a telepítővel vagy az automatikus frissítéssel érkezik.
- **Átvesszük:**
  - a deklaratív eszközleírást (openHAB);
  - a tipizált képességeket és az általános tartaléktípusokat (Zigbee2MQTT);
  - a strukturált címet és a firmware-hibák leírását (Z-Wave JS);
  - a színmódokat és a „feltételezett állapotot” (ESPHome);
  - a stabil azonosítókat (Home Assistant).
- **Nem vesszük át:**
  - az óriásfájlokat;
  - a nevekbe ragasztott címeket;
  - a kötésenként kitalált típusokat;
  - a kézi összekötést;
  - az XML-t.

  A leírók JSON-ban készülnek.

## Adatmodell: eszköz → csatorna → képesség

Három szint van, és minden képesség-példánynak stabil, strukturált címe van. A felület eszközközpontú marad. Egycsatornás eszköznél a csatornaszint láthatatlan.

| Szint | Mi ez | Mi van rajta | Példa |
| --- | --- | --- | --- |
| Eszköz | Egy fizikai dolog: egy IP, egy BLE-cím, egy firmware | gyártó, modell, firmware, kapcsolat, elérhetőség, vezérlő | `d-123` Shelly 2PM |
| Csatorna | Egy önállóan használt rész | név, szoba, jogosultság, ikon, sorszám (1-től) | 2. csatorna: „Páraelszívó”, Konyha |
| Képesség | Egy szabványos funkció a katalógusból | tulajdonságok, állapot, előzmény | `switch`, `power_meter` |

**A cím szerkezet, nem szöveg:**

```json
{ "device": "d-123", "channel": 2, "capability": "switch", "property": "on" }
```

A szöveges alak csak megjelenítés és URL: `d-123/2/switch` (tulajdonsággal: `d-123/2/switch/on`). Ha egy csatornán ugyanabból a képességből több van, például két hőmérő, akkor `sensor:temperature#2`.

**Szabályok:**

- **A csatorna sorszáma stabil.** A gyártói név (`left`, `l1`, `switch:0`) csak felirat és a meghajtó belső leképezése, a címben soha nem szerepel.
- **Az eszköz azonosítója a miénk** (`d-…`). A gyártói azonosító (MAC, Tuya-azonosító, HA `unique_id`) csak a meghajtó adata. Ezért egy eszköz háttere (HA-híd → natív meghajtó) címváltozás nélkül cserélhető.
- **Egy csatorna = egy csempe, ha a felhasználó akarja.** Alapból az eszköz egy csempén látszik. Egy csatorna kiemelhető másik szobába vagy másik csempére.
- **A mostani eszközök** (Tuya-aljzat, Triones, Android TV, az ál-eszközök) egy csatornát kapnak. A mostani `{on}`, `{brightness}`, `{action}` parancsok az 1. csatorna parancsai lesznek, és egy átmeneti fordítóréteg tartja őket működésben.

## Képességkatalógus

A katalógus központi, egy JSON-fájl (`capabilities/catalog.json`). A meghajtó csak ebből választhat. Egy képesség tulajdonságokból áll, és minden tulajdonságnak rögzített a típusa, a mértékegysége, a tartománya és a hozzáférése.

**Első kör** (ami a mostani és a következő eszközökhöz kell):

| Képesség | Tulajdonságok | Akciók | Első használó |
| --- | --- | --- | --- |
| `switch` | `on` (bool) | – | Tuya-aljzat, Shelly |
| `light` | `on`, `brightness` (1–100 %), `color_mode`, `color` (#rrggbb), `color_temp` (K), `effect`, `effect_speed` (1–100), `background_color` (az animáció háttere, ha a `background` opció jelzi) | – | Triones |
| `media` | `on`, `volume` (0–100), `muted`, `source`/`app` | `key`, `launch` | Android TV |
| `power_meter` | `power` (W), `energy` (kWh), `voltage` (V), `current` (A) | – | Tuya-aljzat |
| `climate` | `mode`, `target_temperature`, `current_temperature`, `fan_mode` | – | klíma, termosztát |
| `cover` | `position` (0–100), `state` | `open`, `close`, `stop` | redőny |
| `sensor:<osztály>` | `value` + mértékegység az osztályból | – | hőmérő, páratartalom |
| `appliance` | `state`, `program`, `remaining` (perc) | `start`, `pause` | mosógép, szárító |

**Általános tartalékok** a ritka, gyártóspecifikus dolgokra, hogy vakon is minden beállítás elérhető legyen új képesség nélkül: `binary`, `number` (min/max/lépés/egység), `enum` (értéklista), `text`, `button`.

**Minden tulajdonságon:**

- **Hozzáférés:** `read` (az állapotban jelenik meg), `write` (parancs adható), `poll` (kérésre lekérdezhető).
- **Kategória:**
  - `main`: a widgeten;
  - `config`: beállítás, a részletes nézetben;
  - `diagnostic`: jelerősség, firmware, csak olvasható.
- **Eszközosztály** a képességen: `switch` → `outlet` / `light` / `fan`, `sensor` → `temperature` / `humidity` / `motion`… Ebből jön az ikon, a hangasszisztensek és a hidak leképezése.
- **Feltételezett állapot** (`assumed: true`): az eszköz nem tud visszajelezni (infra, egyes BLE-eszközök). A felület ilyenkor két gombot mutat (Be / Ki), nem kapcsolót, és az állapotot halványan jelzi.

**Színmódok az elejétől:** `onoff`, `brightness`, `rgb`, `color_temp`, `rgbw`, `rgbww`. A lámpa `supported_color_modes` listát ad, az aktuális mód a `color_mode` tulajdonság. A közös ColorWheel komponens ebből dönti el, mit mutat.

**Futás közben kiderülő képességek:** a meghajtó a csatlakozáskor jelenti, mi létezik ténylegesen. A modelltábla csak a várható készletet adja, a firmware ezt szűkítheti vagy bővítheti.

**Katalógusverzió:** a katalógus csak bővülhet (új képesség, új opcionális tulajdonság). Átnevezés vagy törlés csak elavultnak jelöléssel történhet, egy MAJOR verzióig megtartva.

## Meghajtó felépítése

Minden meghajtó egy mappa, mindig ugyanazokkal a fájlokkal. Két rétegből áll:

- a **kapcsolatréteg** szabad: protokoll, kapcsolódás, lekérdezés vagy push, újrapróbálás;
- a **képességréteg** rögzített: a katalógus szemantikáját beszéli a központ felé.

```
drivers/
  _core/                    közös: alaposztályok, katalógus, cím, hibakódok, séma-ellenőrzés
  triones/
    manifest.json           ki ez, hogyan található meg, hogyan párosítható, mi kell hozzá
    models.json             modelltábla: ujjlenyomat → csatornák és képességek, ismert hibák
    protocol.py             csak a protokoll: bájtok, üzenetek, kódolás (tisztán tesztelhető)
    connection.py           kapcsolatréteg: kapcsolódás, életciklus, újrapróbálás, élő író
    driver.py               képességréteg: Driver osztály (felfedezés, párosítás, állapot, parancs)
    diagnostics.py          diagnosztikai csomag, titkok nélkül
    mock.py                 az eszköz utánzata protokollszinten (MockDevice + mock-kapcsolat, ld. lent)
    __main__.py             kipróbáló eszköz: python -m drivers.<id> …
    strings.hu.json         minden felhasználói szöveg magyarul (párosítási lépések, hibák, értékek, a manifest neve és
                            leírása: title/description, a modellnevek: models, a kód feliratai: labels, setup)
    fixtures/               valódi eszközválaszok a tesztekhez
    NOTES.md                összevető jegyzet: gyártó, versenytársak, furcsaságok
packages/<driver>/          a felület, ha a közös widgetek nem elégek (pl. TV-távirányító)
tests/drivers/test_triones.py
```

**Két nyelv (EN + HU, kötelező):** a meghajtó saját fájljai (manifest.json, models.json) és a kódja által adott
nevek, feliratok angolok; a magyarjuk a `strings.hu.json`-ban: `title` és `description` (a manifesté), `models`
(angol modellnév → magyar), `labels` (a kód feliratai és csatornanevei, `{n}` helyőrzővel is: „Input {n}” →
„Bemenet {n}”), `values` (választások értékei), `setup` (modellnév szerint). A felület a nyelv szerint mutatja; a
felhasználó vagy az eszköz által adott neveket nem fordítja. A `test_driver_rules` ellenőrzi, hogy a meghajtó
fájljaiban és kódjában ne maradjon magyar felhasználói szöveg.

**manifest.json** (példa):

```json
{
  "id": "triones",
  "name": "Triones / HappyLighting LED",
  "version": 1,
  "transport": "ble",
  "iot_class": "local_polling",
  "platforms": ["darwin", "linux", "win32"],
  "requirements": ["bleak==3.1.0"],
  "discovery": [{ "ble": { "local_name": "Triones*" } }],
  "pairing": ["confirm_device"],
  "quality": "silver"
}
```

**models.json** (példa):

```json
{
  "templates": {
    "rgb_strip": [{ "channel": 1, "capabilities": [
      { "type": "light", "color_modes": ["rgb"], "effects": "triones_effects" }
    ]}]
  },
  "models": [
    {
      "match": { "local_name": "Triones-*" },
      "name": "Triones RGB LED-szalag",
      "uses": "rgb_strip",
      "quirks": [{ "firmware": "<1.4", "id": "no_status_reply", "assumed": true }]
    }
  ]
}
```

A `templates` megfelel a Z-Wave JS `$import` sablonjainak. Egy új Tuya- vagy Zigbee-modell így többnyire egy új sor. A `quirks` firmware-tartománnyal írja le az ismert hibákat, a meghajtó kódjában csak az azonosítójukra hivatkozunk.

Egy képesség mellé a meghajtó saját leképezése is kerülhet a `driver` kulcs alá. A Tuyánál például az adatpontok száma és skálája: `{"type": "power_meter", "driver": {"dp": {"power": ["19", 10]}}}`. Ezt csak a meghajtó olvassa, a központ nem látja. Így egy eltérő adatpontú termék is csak egy új sor.

**Közös hibakódok** (minden meghajtóban ugyanazok, a szöveg a `strings`-ből jön): `unreachable`, `auth_failed`, `not_paired`, `busy`, `unsupported`, `invalid_value`, `timeout`, `protocol_error`.

## Felfedezés és párosítás

A felfedezés közös szolgáltatás a vezérlőn, nem minden meghajtó saját ciklusa. A meghajtók a `manifest.json`-ban mondják meg, mire figyeljen. A párosítás deklaratív lépésekből áll, ezeket egyetlen közös párosító felület rajzolja meg.

**Felfedezési források** (egy szolgáltatás figyeli őket, a találatot a megfelelő meghajtónak adja át):

| Forrás | Illesztés a manifestben | Ma kinek kell |
| --- | --- | --- |
| mDNS | `{"mdns": "_androidtvremote2._tcp"}` | Android TV |
| BLE hirdetés | `{"ble": {"local_name": "Triones*"}}` | Triones |
| UDP szórás | `{"udp": {"port": 6667}}` | Tuya |
| Kérdés szórással | `{"udp_scan": {"port": 7000, "message": "{\"t\":\"scan\"}"}}` (30 s-onként; a válaszok a driver `discover`-jéhez) | Gree |
| Bináris kérdés szórással | `{"udp_scan": {"port": 20002, "query": "driver"}}`: a kérdést a meghajtó `scan_query(port)`-ja adja (pl. fejléc és ellenőrzőösszeg) | TP-Link Tapo / Kasa |
| DHCP / ARP | `{"dhcp": {"hostname": "shelly*", "mac": "A4CF12*"}}` | Shelly (később) |
| SSDP | `{"ssdp": {"st": "urn:…"}}` | később |
| Zigbee / Thread | a koordinátor jelentése | később |

A meglévő mDNS-javítás átkerül a közös szolgáltatásba: minden LAN-címen külön figyel, a virtuális adaptereket kihagyja.

**Párosítási lépések** (a manifest `pairing` listája, a szöveg a `strings.hu.json`-ból):

| Lépés | Mit csinál a felület | Példa |
| --- | --- | --- |
| `confirm_device` | Mutatja a talált eszközt, a felhasználó rábök | Triones |
| `code` | Kódot kér, amit az eszköz mutat (formátum a manifestben) | Android TV: 6 hexa |
| `credentials` | Kulcsot vagy jelszót kér, ami a vezérlőn marad, a böngésző soha nem kapja vissza | Tuya helyi kulcs |
| `press_button` | Utasítás + visszaszámlálás, a meghajtó vár | Hue híd (később) |
| `choose_channels` | Többcsatornás eszköznél: nevek, szobák csatornánként | Shelly 2PM |

A meghajtó a párosításkor egyetlen függvényt ad: `pair_step(step, input) → next | done | error(code)`. A mostani TV-s `pair_start` / `pair_finish` ennek az első példája lesz.

**Gyártói fiók (`"account"`, 0.79.0):** ha az eszköz csak a gyártó fiókjával enged be (pl. `"account": "TP-Link ID"`,
magyarul a strings.hu.json `account`-ja), a `confirm_device` lépés `auth_failed`-del felel, amíg nincs fiók; a
felület ekkor a fiók e-mail-címét és jelszavát kéri, és a meghajtó a rekord kulcsaként kapja (JSON: `username`,
`password`). Csak a vezérlőn marad, soha nem látszik. Ha a fiók jelszava megváltozik, az eszköz `auth_failed`
problémát jelez, és a beállításaiban („Fiók cseréje”) adható meg az új: a vezérlő a meghajtó párosításával
kipróbálja, és csak akkor cseréli.

**Titkok:** a kulcsok és a tanúsítványok a vezérlőn, a repón kívül maradnak (`~/george-home-<driver>/`). A diagnosztikában, a naplóban és az API-ban soha nem jelennek meg.

### Nehézségi szint (`difficulty`)

Minden meghajtó manifestje megmondja, mennyire nehéz egy felhasználónak bekötni az eszközét. Egy modell a
models.json-ban felülírhatja. Cél: a felhasználó **előre** lássa, mely eszközeit kötheti be maga, és hol számítson
nehézségre, ne a folyamat közben jöjjön rá.

```json
"difficulty": {"level": "medium", "note": "Needs the device's local key: a free Tuya developer account ... gives it."}
```

| Szint | Jelentése | Példa |
|---|---|---|
| `easy` – Egyszerű (mérőóra, mutató a zöldön) | magától megtalálja, egy kattintás, gombnyomás vagy a képernyőn megjelenő kód | Triones, mamaRoo, Shelly, Hue, Android TV |
| `medium` – Haladó (mutató a narancson) | kell valami a felhasználótól (kulcs, IP-cím) | Tuya (helyi kulcs), Ecowitt (IP-cím) |
| `hard` – Nehéz (mutató a pirosan) | technikai tudás, fejlesztői fiók, párosítási csapdák | AENO RC2S |

A `note` angolul van, a magyarja a strings.hu.json `labels`-ében (szabályteszt figyeli). A felület a felvételi
listában ikont mutat (mérőóra zöld, narancs és piros szakasszal, a mutató a szintnél; rámutatva a szint neve és az indoklás), a „medium” és „hard” bekötés elején figyelmeztető sávot.

### Jelentési gyakoriság (`report_interval`)

A models.json egy modellje megadhatja, milyen gyakran szokott jelenteni, másodpercben (10 – 604 800). A csak mérő
eszközök (érzékelők, nyomógombok) kártyája ebből mondja meg, friss-e a mérés: a fejlécben egy pont és az utolsó
jelentés óta eltelt idő („2 p”), narancsban, ha az háromszor régebbi a vártnál (lemerült elem, hatótáv). Ha nincs
megadva: **600** (10 perc). Alvó, elemes eszköznél az ébredései közti idő (pl. Shelly Plus H&T: 7200).

A vezérlő minden sikeres olvasáskor feljegyzi az időt (`reported_at`, percre kerekítve); egy alvó eszköz drivere a
`DeviceModel.reported_at`-ban az utolsó ébredését adja meg.

## C3: komponensek

```mermaid
flowchart TB
  client["Böngésző, mobilapp, külső vezérlő"]
  subgraph central["Központ (central.py) – egy gépen, most a PC"]
    api["HTTP API<br/>/api és /api/v1, WebSocket<br/>munkamenet, személyes token"]
    validate["Ellenőrzés<br/>katalógus szerint: típus,<br/>tartomány, védett, offline"]
    registry["Eszköznyilvántartás<br/>eszköz → csatorna → képesség<br/>cím, név, szoba, jog, előzmény"]
    automation["Automatizmusok, jelenetek<br/>címekre hivatkoznak"]
    catalog["Képességkatalógus<br/>catalog.json, csak bővülhet"]
    release["Kiadás és frissítés<br/>updates.py: update_offer / update_chunk"]
    api --> validate --> registry
    catalog --> validate
  end
  subgraph edge["Vezérlő (edge.py) – minden gépen, ahol eszköz van"]
    link["Központi kapcsolat<br/>parancs, élő érték, állapot,<br/>szívverés, frissítés"]
    host["Meghajtó-futtató<br/>betölti a manifesteket,<br/>cím szerint irányít"]
    discovery["Felfedezés<br/>mDNS, BLE, UDP, DHCP"]
    live["Élő író<br/>eszközönként egy, a legújabb nyer"]
    drivers["Meghajtók<br/>tuya, triones, androidtv<br/>mind saját mockkal; később ha_bridge"]
    updater["Frissítő<br/>updater.py: 3 próba, majd visszaállás"]
    link --> host
    discovery --> host
    host --> drivers
    link --> live --> drivers
  end
  client -- "HTTPS: felület és API v1" --> central
  central -- "rögzített TLS: parancs, élő érték, állapot, frissítés" --> edge
  drivers -- "saját protokollkód" --> tuya["Tuya-aljzatok (Wi-Fi)"]
  drivers --> triones["Triones LED-szalag (BLE)"]
  drivers --> tv["Android TV (LAN, TLS)"]
  drivers --> ha["Home Assistant (WebSocket, később)"]
```

A központ címekkel dolgozik, a vezérlő meghajtó-futtatója fordítja őket a meghajtók protokolljára. Az automatizmusok és az API ugyanazon az ellenőrzésen mennek át, a katalógust mindkét oldal ugyanúgy ismeri.

## C4: a meghajtó-interfész kódszinten

```mermaid
classDiagram
  class DriverHost {
    load_manifests()
    route(address)
    LiveWriter eszközönként
  }
  class Catalog {
    validate(address, value) ok | DriverError
  }
  class Driver {
    <<abstract>>
    discover(match) Candidate
    pair_step(step, input) Step
    setup(device) Connection
    read_state(device) States
    execute(address, command) State
    live_write(address, value)
    diagnostics(device) dict
  }
  class Connection {
    <<abstract>>
    connect()
    close()
    on_change(callback)
    available: bool
  }
  class Address {
    device
    channel
    capability
    property
  }
  class Device {
    id, driver, model, firmware
    online
    channels[]
  }
  class Channel {
    index, name, room
    capabilities[]
  }
  class CapabilityInstance {
    type, instance, device_class
    assumed, properties
  }
  class TrionesDriver
  class TrionesConnection
  class protocol_py["triones/protocol.py"]
  DriverHost --> Driver
  Catalog --> Driver
  Driver --> Connection
  Driver --> Address
  Driver --> Device
  Device --> Channel
  Channel --> CapabilityInstance
  Driver <|-- TrionesDriver
  Connection <|-- TrionesConnection
  TrionesDriver --> TrionesConnection
  TrionesConnection --> protocol_py
```

Egy új meghajtó két osztályt ír: egy `Driver` és egy `Connection` leszármazottat, plusz a tiszta `protocol.py`-t. A többi adat: manifest, modelltábla, szövegek. A `DriverHost` cím szerint hívja a meghajtót, az értéket előtte a `Catalog` ellenőrzi, ezért a meghajtóban nincs kézi értékellenőrzés.

## Parancsok, élő vezérlés, állapotfolyam

Három út van, mindhárom ugyanazzal a címmel.

- **A parancs** megerősített: van válasz, van hibakód.
- **Az élő érték** „előre lőve” megy: nincs válasz, a legújabb nyer.
- **Az állapotfolyam** a meghajtótól érkező változásokat viszi.

| Út | Formája | Mikor | Ma |
| --- | --- | --- | --- |
| Parancs | `{address, set: {brightness: 40}}` vagy `{address, action: "launch", args: {app: "youtube"}}` | gomb, kapcsoló, csúszka elengedése | `{on}`, `{brightness}`, `{action}` |
| Élő érték | `{address, live: {color: "#ff8800"}}` | húzás közben (80 ms-onként), kattintás után 2 s-ig | `POST /api/devices/live` |
| Állapot | `{address, state: {…}, ts}` | a meghajtó jelenti (push vagy lekérdezés) | szívverés + `device` üzenet |

**Szabályok:**

1. **A parancs a katalógus szerint ellenőrzött** (típus, tartomány, `write` hozzáférés). Ez egy helyen történik a központban, és még egyszer a vezérlőn. A mostani, képességenként kézzel írt ellenőrzések (szín, effekt, sebesség) ebbe olvadnak.
2. **Az élő út csak `live: true` tulajdonságokra** működik (`brightness`, `color`, `color_temp`, `effect`, `effect_speed`, `volume`, `position`).
   - A vezérlőn eszközönként egy író fut, csak a legújabb értékkel.
   - A meghajtó `live_write(address, value)` függvénye nem vár válaszra.
3. **A felület a közös `useLiveControl` / `useHeld` párost használja**, minden folyamatos vezérlőnél (ez már így működik).
4. **Védett eszköz és offline eszköz:** minden úton ugyanaz a központi ellenőrzés fut, képességtől függetlenül. Ez a mostani TV-s if/elif hiba tanulsága.
5. **Az állapot értéke a képesség tulajdonságai,** semmi más. A meghajtó belső adata (DP-számok, nyers bájtok) a diagnosztikába kerül, nem az állapotba.

## Felület

Minden képességnek van React-komponense, de három rétegben. Így egy vakon írt meghajtónak is van felülete, és ugyanaz a képesség mindenhol ugyanúgy néz ki. A komponensek a meghajtóról semmit nem tudnak, csak a képességet ismerik.

| Réteg | Mi ez | Példa |
| --- | --- | --- |
| 1. Tulajdonság-vezérlők | Tulajdonságtípusonként egyszer megírva, csak a katalógus metaadataiból (min/max/lépés/egység, `live`, hozzáférés). Bármely tulajdonságot meg tud jeleníteni, ez a háló a ritka beállításokhoz. | bool → kapcsoló (feltételezett állapotnál két gomb), number → csúszka, enum → szegmentált gomb vagy legördülő, color → ColorWheel |
| 2. Képesség-komponensek | Egy a katalógus minden típusára, az 1. réteg elemeiből. Méretek: kis, közepes, nagy csempe + részletes nézet. | `LightControl` (a színmódokból dönt), `SwitchControl`, `MediaControl`, `ClimateControl`, `CoverControl`, `SensorValue`, `PowerMeter`, `ApplianceStatus` |
| 3. Eszköznézet | Automatikusan áll össze csatornánként. A `main` kategória a csempére kerül, a `config` és a `diagnostic` a részletes nézetbe. | Többcsatornás csempe: csatornánként egy sor, vagy csatornánként külön csempe |

**Szabályok:**

- **Tiszta komponens:** állapot be, `send` / `sendLive` ki, hálózati hívás nélkül. A `useLiveControl` / `useHeld` be van építve.
- **Az ikon és a szöveg** az eszközosztályból és a katalógus szövegeiből jön. A `switch`/`outlet` és a `switch`/`light` más ikont kap.
- **Képességtípus szerinti regiszter** (`light`, `media`…) a mostani `lamp:triones` / `tv:androidtv` kulcsok helyett. A mostani `packages/led-strip` lesz a `LightControl`.
- **Meghajtóspecifikus felület csak kiegészítés.**
  - A manifestben: `"ui": {"extras": ["android-tv-remote"]}`.
  - Egy kijelölt helyre kerül a képesség-komponens alatt, nem helyette.
  - A TV be/ki kapcsolója és hangereje ugyanaz a `MediaControl`, alatta a távirányító és az app-csempék.

**Storybook** (csak fejlesztői eszköz, nem kerül a telepítőbe):

- `.storybook/` a `shared/ui` mellett. A képesség-storyk a komponensek mellett vannak (`LightControl.stories.tsx`), a kiegészítőké a `packages/<driver>` mappában.
- **Driver-storyk, automatikusan.**
  - Egy Storybook-indexelő a `manifest.json`-ból és a `models.json`-ból generálja őket, kézzel senki nem ír ilyet.
  - Szerkezet: `Drivers / <meghajtó> / <modell>`.
  - Minden modellhez: a csempék minden méretben, a részletes nézet, a kiegészítők, a párosítás lépései, a hibaállapotok (offline, `auth_failed`, feltételezett állapot).
- **Adat egy helyről:** a kezdőállapotok a meghajtó `fixtures` mappájából jönnek. A kattintásokat egy közös, böngészőbeli állapotkezelő alkalmazza a katalógus szemantikája szerint, nem meghajtónként megírva.
- **Kiegészítők:**
  - vezérlőpanel;
  - interakciós tesztek (pl. színkerék húzása: élő érték, majd elengedéskor megerősítés);
  - világos/sötét téma, telefonszélesség;
  - akadálymentességi ellenőrzés;
  - helyi képernyőképes összevetés minden meghajtó minden modelljére.

**Terv, nem része az első körnek: élő mód mockszerverrel.**

- Egy „Mock backend” kapcsoló a Storybook eszköztárában.
- Egy helyi Python-mockszerverhez (demóotthon) csatlakozik, amely a valódi meghajtókódot futtatja a `mock.py`-val, a valódi API v1-en és eseményfolyamon.
- Így a felület a protokollkódon át, késleltetéssel, kapcsolatvesztéssel és hibás firmware-rel is kipróbálható.
- Ugyanez lehet később az e2e és a bemutató mód háttere.

## Nyilvános API v1 (vázlat)

Az API a központ webes felületén érhető el. Ugyanazt a modellt és ugyanazokat a jogosultságokat használja, mint a saját felületünk, így egy külső mobilapp vagy vezérlő pontosan annyit lát és tehet, amennyit a felhasználója.

| Művelet | Végpont | Törzs / válasz |
| --- | --- | --- |
| Eszközök, csatornák, képességek, állapot | `GET /api/v1/devices` | lista, a cím mezőkkel |
| Egy eszköz | `GET /api/v1/devices/d-123` | csatornák + képességek + állapot |
| Katalógus | `GET /api/v1/capabilities` | a `catalog.json` |
| Parancs | `POST /api/v1/devices/d-123/2/switch` | `{"on": true}` → `200 {state}` vagy hibakód |
| Akció | `POST /api/v1/devices/d-9/1/media/launch` | `{"app": "youtube"}` |
| Élő érték | `POST /api/v1/devices/d-7/1/light/live` | `{"color": "#ff8800"}` → `202` |
| Eseményfolyam | `GET /api/v1/events` (WebSocket) | `{type: "state", address, state, ts}`, `online`, `added`, `removed` |
| Szobák, jelenetek | `GET /api/v1/rooms`, `POST /api/v1/scenes/s-4/run` | később |

**Hozzáférés:**

- **Személyes token** (0.25.0, `Authorization: Bearer gh_…`), amelyet a felhasználó a beállításokban hoz létre és von vissza. Csak hash-ként tároljuk, a jogosultsága a felhasználóé vagy szűkebb (csak olvasás, csak egyes szobák).
- **OAuth később**, külső alkalmazásokhoz.
- **A védett eszköz** (pl. a PC aljzata) az API-n át sem kapcsolható.

**Leírás és verziózás:**

- **OpenAPI-leírás:** `GET /api/v1/openapi.json`, ebből külső fejlesztő klienst generálhat.
- **A v1 csak bővülhet** (új mező, új végpont). Ami törne, az v2-be kerül, és a v1 egy MAJOR verzióig tovább él. Az ESPHome-mintára a régi mezők elavultnak jelölve maradnak.

**Mi lesz a mostani `/api/devices` végpontokkal:** a saját felület fokozatosan átáll a v1-re. A régiek addig maradnak, amíg egyetlen hívójuk sincs.

## Hidak más rendszerek felé

A híd egy meghajtó a többi között. Egy másik rendszer nyilvános API-jával beszél, a kódját nem használja. Az első a **Home Assistant híd**: egy már HA-s házban az ott regisztrált eszközök azonnal használhatók nálunk.

**HA → Perecix Home (import):**

1. **Csatlakozás** a HA WebSocket API-jához egy hosszú élettartamú tokennel. A tokent a felhasználó a HA felületén hozza létre, és a vezérlőn marad.
2. **Lekérés:** eszközregiszter, entitásregiszter, állapotok. Utána feliratkozás a `state_changed` eseményekre.
3. **Leképezés:**
   - HA eszköz → a mi eszközünk;
   - HA domain → képesség (`light` színmódokkal, `switch`, `climate`, `cover`, `media_player`, `sensor` + `device_class`);
   - `number` / `select` / `text` / `binary_sensor` → a tartaléktípusok.
4. **A csatornák visszaépítése**, ebben a sorrendben:
   1. a HA aleszközei (pl. Shelly) pontosan;
   2. a névvégződések (`_0`/`_1`, `l1`/`l2`) javaslatként;
   3. a felhasználó áthúzással javíthat az importáló felületen.
5. **Parancs:** `call_service` (`light.turn_on` stb.). Az élő út ugyanezen megy, a legújabb érték nyer.
6. **Azonosítás:** a HA entitásregiszterének belső azonosítójához kötünk, nem az `entity_id`-hoz, mert az átnevezéskor változik.

**Fokozatos átállás:**

- A cím a miénk (`d-123/2/switch`), ezért egy eszköz háttere átkapcsolható HA-hídról natív meghajtóra.
- A név, a szoba, az automatizmusok, a jogosultságok és az előzmény megmarad.
- A meghajtó a képességeket egyeztetve ajánlja fel az átállást („Ehhez az eszközhöz már van saját meghajtónk”).

**Korlátok:** a HA-nak futnia kell, amíg a híd használatban van. Egy plusz ugrás jelenik meg, ez az élő úton mérendő.

**Perecix Home → más rendszer (később):** MQTT discovery (ezt a HA, az openHAB és sok más rendszer is érti), HomeKit- és Matter-híd. Mind a képességkatalógusból képez le, ezért nem kell minden hidat eszközönként megírni.

## Diagnosztika, minőségi szint, tesztelés

Minden meghajtónak van diagnosztikai csomagja, minőségi szintje és mockja. A minőségi szint a felületen is látszik, így egy vakon megírt meghajtó nem tűnik ugyanolyan biztosnak, mint egy valódi eszközön kipróbált.

**Diagnosztika** (`diagnostics.py`, a vezérlő részletes nézetéből letölthető):

- modell, firmware, kapcsolat, utolsó hibák a közös kódokkal;
- nyers állapot (DP-k, bájtok), az aktív `quirks`;
- titkok nélkül: a kulcsokat, tokeneket és tanúsítványokat egy közös kitakaró függvény cseréli le.

Ebből lesz a hibabejelentés csatolmánya, és akár új `fixtures` minta is.

A vezérlő naplójának vége (titkok nélkül) távolról is elérhető a vezérlő részletes nézetéből. A 0.14.0 után a Mac LED-szalagjánál ez hiányzott a hibakereséshez.

**Minőségi szint** (saját, a HA quality scale ötletéből, egyszerűsítve):

| Szint | Feltétel |
| --- | --- |
| `draft` | Protokoll a leírásból, a mockos tesztek zöldek, valódi eszközön még nem futott. A felületen „kísérleti” jelzéssel látszik. |
| `bronze` | Valódi eszközön működik az alapképesség, van `NOTES.md` és valódi `fixtures`. |
| `silver` | Kapcsolatvesztés után magától helyreáll, minden hibakód lefedett, van diagnosztika, nincs kézi lépés a vezérlőn. |
| `gold` | Felfedezés, teljes párosítási folyamat, élő vezérlés, ahol értelmes, és minden ismert modell a táblában. |

**Tesztelés eszköz nélkül**:

- minden meghajtó saját `mock.py`-ja (közös mock-alapra épülve, TCP, UDP, BLE, mDNS), amely a `fixtures` válaszait játssza vissza;
- egy általános teszt minden meghajtóra lefut:
  - a manifest és a modelltábla érvényes a sémán;
  - minden képesség a katalógusból való;
  - minden szöveg megvan a `strings`-ben;
  - a diagnosztika nem szivárogtat titkot;
  - a mappa `.py` és `.json` fájljait a központ magától szállítja a vezérlőknek (`pairing.driver_files`, 0.51.0 óta nem kézi lista);
  - a vezérlő a kézzel be nem kötött mappákat magától betölti (`drivers/_core/registry.py`, 0.56.0): az eszközfajta a modelltáblából jön, az eszköz a „Hozzáadás cím alapján” résznél vehető fel (az első párosítási lépés `{"address", "ip"}` adatot kap), szimulálva pedig a saját `mock.py`-jával fut. Egy betöltéskor hibás bekötést a vezérlő kihagy és naplóz;
- a versenytársak tesztjeiben rögzített valódi válaszok mint minta (adat, nem kód).

**Döntés: minden meghajtó kap egy mockot** (`mock.py`), külön `simulated` meghajtó nincs.

- **Hogyan működik:**
  - a `Connection` helyére egy `MockConnection` áll;
  - mögötte egy memóriabeli eszközmodell, amely a meghajtó saját `protocol.py`-jával kódol és dekódol, és a `fixtures` válaszaival felel;
  - a meghajtó kódja ugyanaz marad.
- **Egy alak minden meghajtónak** (`drivers/_core/mock.py`, `parts()`): a szerkesztő, az Ellenőrzés, a vezérlő szimulált eszközei és az általános teszt ugyanígy futtatja.
  - Pontosan egy `MockDevice`-alosztály: az eszköz memóriában. Argumentum nélkül egy hihető eszköz; a `for_record(record)` a tárolt szimulált eszköz modelljét adja (pl. a Shelly appja, a Cast osztálya), a `record_fields()` azt, amit a párosítás eltárolt volna (pl. a Hue alkalmazáskulcsa).
  - Legfeljebb egy mock-kapcsolat, `Mock<a valódi kapcsolat neve>` (pl. `MockShellyConnection` a `ShellyConnection` helyett), `(target, device)` paraméterekkel: a `target` az, amit a meghajtó `connection_factory`-ja kap (rekord, cím vagy ip). A valódi kapcsolat minden metódusa megvan rajta, ugyanazokkal a paraméterekkel; ezt az általános teszt ellenőrzi. Ha a meghajtó csak `request()`-et hív, nem kell saját: a sima `MockConnection` kiszolgálja.
  - A mock-kapcsolat nem indít szálat, és a `connect()`-ből nem hív `notify()`-t (a meghajtó ott a zárát tartja). A böngészőben (Pyodide) se szál, se socket nincs.
  - A valódi hálózati kód (`connection.py`) tesztjeihez a `mock.py`-ban szerver is lehet (HTTP, HTTPS, TLS) ugyanazon `MockDevice` körül, burokként; a hálózati moduljait csak létrehozáskor tölti be.
  - Felhős meghajtónál a `MockDevice` a felhő API-ját utánozza (a valódi végpontok válaszaival), a felhőre jellemző hibákkal együtt: lejárt vagy visszavont token, kvóta és sebességkorlát, a felhő kiesése, késve érkező állapot. Egyirányú átvitelnél (IR) a mock rögzíti, mit küldött a meghajtó, de állapotot nem jelent vissza.
- **Mire jó:**
  - fejlesztés és e2e eszköz nélkül;
  - a mostani szimulált lámpák és aljzatok kiváltása (a Tuya- és Triones-mock példányai lesznek);
  - bemutató mód („demóotthon”).
- **Beállítható hibák:** késleltetés, kapcsolatvesztés, a `quirks` szerinti hibás firmware, feltételezett állapot.
- **Szabály:** mock nélkül nincs meghajtó, már `draft` szinten sem. Az általános meghajtóteszt minden meghajtót elindít a saját mockján (`tests/test_driver_rules.py`), és a szerkesztő Ellenőrzésének mockos lépése a repó minden meghajtóján zöld.

## KÉSZ-lista: mikor kész egy eszköz (2026-12-03)

Egy eszköz (meghajtó) akkor **KÉSZ**, ha az alábbi pontok mindegyike teljesül. Ami kimarad, azt a funkciólistában
(`docs/devices-and-features.hu.md`) hiányként kell jelezni; „majdnem kész” nincs.

**A valódi eszközös próba nem feltétel, hanem státusz.** Sok eszköz nincs kéznél, ezért a KÉSZ nem vár rá. Külön
jelezzük (lásd lent, „Státuszok”), így mindig látszik, mi bizonyított élőben és mi csak szimuláltan.

### 1. Felmérés

- [ ] A Home Assistant funkciókészlete az eszközre átnézve (dokumentáció és kód, csak protokoll-tudásként).
- [ ] Összevetés a többiekkel (gyártói leírás → a versenytársak kódja → az issue-k) a meghajtó `NOTES.md`-jében,
  a döntésekkel és az ismert hibákkal (quirks).
- [ ] A funkciólista sorai azonosítóval a `docs/devices-and-features.hu.md`-ben; a HA minden funkciója szerepel benne
  (ahol van értelme, több is), a saját ötletek külön.

### 2. Meghajtó

- [ ] A szabványos mappa: `protocol.py`, `connection.py`, `driver.py`, `mock.py`, `diagnostics.py`, `__main__.py`,
  `manifest.json`, `models.json`, `strings.hu.json`, `fixtures/`, `NOTES.md`.
- [ ] Minden képesség a katalógusból (`drivers/_core/catalog.json`); ami hiányzik, az a katalógusba kerül (az csak
  bővülhet), értékellenőrzés nem kézzel.
- [ ] A közös szóhasználat: ugyanaz a dolog ugyanazzal a névvel, mint a többi meghajtóban (pl. a gombesemények
  `single_push`, `double_push`, `triple_push`, `long_push`), hogy a felület és az automatizmusok feliratai ráillenek.
- [ ] A hibák a közös hibakódokkal; a kapcsolat megszakadása után magától helyreáll.
- [ ] Diagnosztika titkok nélkül.
- [ ] A manifest: felfedezés, párosítási lépések, `difficulty`, platformok, `requirements` (minden függőség a
  telepítővel vagy az automatikus frissítéssel érkezik, a vezérlőn nincs kézi lépés), őszinte `quality` szint.
- [ ] A saját unit tesztje (`tests/test_<id>_driver.py`) és az általános meghajtóteszt zöld.
- [ ] Kameránál a hangszóró a kamera saját hangjának formátumában kap hangot (kodek, mintavétel, csomaghossz), a
  talker naplózza a választott formátumot és a kamera visszaigazolását, és egységteszt ellenőrzi a csomagjait
  (`docs/dev/driver-reference.md`, „A camera's speaker”). A valódi próba csak akkor sikeres, ha valaki a kameránál
  hallotta.

### 3. Felület (angolul és magyarul)

- [ ] Minden funkció látszik és állítható a felületen: a kártyán a fő funkciók, a teljes nézetben az összes
  (beállítások, diagnosztika is). Nem elég, ha csak a meghajtóban vagy a tesztben van meg.
- [ ] Felvehető a „Hozzáadás” ablakból (felfedezés vagy cím), a saját eszközfajtájával és ikonjával.
- [ ] Az állapotai megkülönböztethetők: elérhetetlen, kikapcsolt, működő (érzékelőnél a friss jelentés).
- [ ] Minden felhasználói szöveg megvan angolul (manifest, models.json) és magyarul (`strings.hu.json`): nevek,
  feliratok, választható értékek, események, hibák, párosítási szövegek.

### 4. Automatizmusok és API

- [ ] Minden olvasható állapota automatizmus-feltétel lehet (ami a HA-ban trigger vagy condition).
- [ ] Minden eseménye (gomb) automatizmust indíthat, felirattal a felületen.
- [ ] Minden állítható funkciója automatizmus-művelet lehet (ami a HA-ban szolgáltatáshívás), kivéve, amit
  biztonsági szabály tilt (pl. MAMAROO-B1); ezt a funkciólistában meg kell indokolni.
- [ ] Az API v1-en (`/api/v1/devices`) olvasható és állítható, a katalógus szerint.
- [ ] Minden funkciójának van AI-szintje (2026-12-11): a katalógus alapértelmezése illik rá, vagy a models.json
  `"ai"` opciója indoklással felülírja (pl. babát mozgat: tilos; biztonsági eszköz kikapcsolása: tilos; egy
  belépési pont nyitása vagy egy érzékeny olvasás, pl. jelenlét, ajtó: kérdezzen). Lásd `docs/dev/driver-reference.md`.

### 5. Szimuláció és e2e

- [ ] Minden modell és üzemmód, amelyet egy funkció igényel, szimulált modellként felvehető („Szimulált eszköz
  hozzáadása”), és minden funkció működik rajta a felületen.
- [ ] Ami a valóságban kívülről történik (gombnyomás, kivitt kulcs, új IP-cím), az a szimulált eszköz „Szimuláció”
  részéből kiváltható.
- [ ] A `models.json` **minden modelljének** van e2e smoke tesztje (`tests/e2e_smoke.py`): a felületről szimulált
  eszközként felvéve (nem előre betöltve), funkciónként egy ellenőrzéssel.

### 6. Dev Tool (fejlesztői webes felület)

- [ ] A meghajtó megjelenik a Dev Tool élő előnézetében (`#/local`), betölt a böngésző Pythonjában (Pyodide), és a
  mockján minden funkciója kipróbálható a játszótéren.
- [ ] A szerkesztő „Ellenőrzés” lépései zöldek rá (`devtool/python/check.py`; a repó meghajtóin
  `tests/test_devtool.py` is futtatja).
- [ ] A valódi kapcsolat könyvtárai (pl. `bleak`) csak használatkor töltődnek be, így a böngészőben nem akad el.
- [ ] **Modellenként** legalább egy Dev Tool-os e2e teszt a teljes (hosszú) e2e-ben: a meghajtó mappája megnyílik a
  Dev Tool webes felületén (`#/local/<id>`), betölt a böngésző Pythonjában, és a `models.json` minden modelljén
  legalább egy funkció működik a mockon a játszótéren.

### 7. Szállítás és dokumentáció

- [ ] A vezérlő megkapja (a meghajtómappa magától megy; minden más fájl a `pairing.APP_FILES`-ban), a függőségei a
  runtime-csomagban (`devtool/python/build_runtime.py`).
- [ ] `VERSION` és `CHANGELOG.md` a commitnál; a funkciólista és a `NOTES.md` naprakész.

### Státuszok (nem feltételek)

| Státusz | Hol | Mit jelent |
| --- | --- | --- |
| Valódi eszközön kipróbálva | funkciólista, soronként: „valódi eszközön: igen (dátum, modell, firmware) / még nem” | a funkció egy valódi vezérlőn, valódi eszközzel, a felületről működött |
| Minőségi szint | `manifest.json` `quality` | `draft` → `gold` (fent); a `bronze`-tól kell hozzá valódi eszköz, ezért egy KÉSZ eszköz lehet `draft` is |
| Valódi fixture | `fixtures/` | a mintaválaszok valódi eszközről valók-e (a `NOTES.md` írja) |

## Átállás lépései és verziózás

Az átállás hat, egyenként kiadható lépésben történik, összesen 10–11 óra futási időben. Minden lépés után:

- lefut a teljes tesztcsomag és az e2e;
- MINOR verzióemelés következik (a 0.x szabály szerint, mert a központ–vezérlő protokoll bővül);
- az otthoni eszközök végig működnek.

Az `update_offer` / `update_chunk_request` / `update_chunk` üzenetekhez nem nyúlunk.

1. **Kiindulópont:** a 0.12.2 commitolva (63b0013).
2. **Alapréteg** (kb. 2 óra), 0.13.0.
   - `drivers/_core`: katalógus, cím, csatorna, hibakódok, JSON-sémák, általános meghajtóteszt, közös mock-alap.
   - Egy fordítóréteg a mostani eszközök fölé, így a működés változatlan.
3. **Triones átírása referenciának** (kb. 1,5 óra), 0.14.0.
   - Itt dől el, hogy a szabvány jó-e. Ha nem, itt javítjuk.
4. **Tuya, modelltáblával** (kb. 2 óra), 0.15.0.
5. **Android TV** (kb. 1,5 óra), 0.16.0.
   - A közös felfedezési szolgáltatás itt váltja ki a saját mDNS-ciklust.
6. **Felület a képességmodellből + csak olvasható API v1** (kb. 3 óra), 0.17.0.
   - A három felületi réteg, a képességtípus szerinti regiszter, a Storybook a statikus driver-storykkal.
   - `GET /api/v1/devices`, `/capabilities`, `/events`.

**A 3. lépés (Triones, 0.14.0) tapasztalatai:**

- A szabvány bevált: protokoll, kapcsolat, képességréteg, mock, adatfájlok külön, a mockos tesztek a valódi meghajtókódot futtatják.
- A mappaszerkezetbe bekerült a `__main__.py` (kipróbáló eszköz).
- **A meghajtó-futtató (DriverHost) bevezetése kimaradt a tervből.** Amíg nincs, a vezérlő a csomag által továbbadott régi függvényeken át dolgozik, és a meghajtó maga hívja a katalógus-ellenőrzést. Az 5. lépés (Android TV) után jön egy külön lépés: a futtató, és a vezérlő egyszerre áll át mindhárom meghajtóra.

**A 4. lépés (Tuya, 0.15.0) tapasztalatai:**

- A modelltábla a termékkulcs szerint választ, az utolsó sor (`*`) minden más terméket elkap. A mérő nélküli aljzat `power_meter`-ét a meghajtó futás közben hagyja ki.
- **Nyitott: a Tuya 3.1 és a felhős kulcslekérés még a külső `tinytuya` csomagon át megy.** A 3.2–3.5 saját kóddal beszél (0.60.0; a 3.4/3.5 valódi eszközön még nem futott, olvashatatlan válasznál a tinytuyára vált).
- A közös hibakódok mellett a meghajtó saját oka a `reason` mezőben marad meg (pl. `bad_key` → `auth_failed`).

**Az 5. lépés (Android TV, 0.16.0) tapasztalatai:**

- A TV egy `media` képesség. A bekapcsolás váltógomb: a meghajtó csak akkor küldi, ha a kért állapot eltér, és ha a távirányító-kapcsolat nem él, a Casten át ébreszt. A hangerő élőben állítható. A párosítás két deklaratív lépés: `confirm_device` és `code`.
- A TV-távirányító felülete a manifestben kiegészítőként szerepel (`android-tv-remote`).
- **A közös felfedezési szolgáltatás átkerül a meghajtó-futtató lépésébe**, mert az köti össze a felfedezést a meghajtók `discover`-ével. A 0.16.0-ban a TV még a saját mDNS-ciklusát használja.

**A 6. lépés (felület és API v1, 0.17.0) állapota:**

- **Kész:**
  - a csak olvasható API v1 (`/api/v1`, `/api/v1/devices`, `/api/v1/devices/<id>`, `/api/v1/capabilities`);
  - a három felületi réteg a `shared/ui/src/capabilities` mappában (a katalógust a böngésző is a `catalog.json`-ból olvassa);
  - két Storybook-story: „Drivers / Gallery” és „Capabilities / Catalogue”.
- **A szimulált eszközök** azonosítója a v1-ben `<vezérlő>--<id>`, mert vezérlőnként ismétlődik. A valódi `d-…` azonosítók változatlanok.
- **Eltérés a tervtől:** a driver-storyk egyetlen automatikus galériában vannak (minden meghajtó, modell, méret és állapot, meghajtóválasztóval), nem egy saját indexelővel generált külön storyként. A kezdőállapot a katalógusból generált minta, nem a `fixtures`.
- **Még nincs élesben:** az alkalmazás mostani widgetjei maradtak. Az átállás a képesség-komponensekre a meghajtó-futtatóval és az író API-val együtt jön. Az `/api/v1/events` eseményfolyam szintén akkor.

**Meghajtó-futtató, író API, saját Tuya-protokoll (0.18.0–0.23.0) állapota:**

| | LED (Triones) | TV (Android TV) | Aljzat (Tuya) |
| --- | --- | --- | --- |
| Parancsok a futtatón át | 0.18.0 | 0.19.0 | 0.20.0 |
| Felfedezés (közös szolgáltatás) | 0.23.0, BLE | 0.23.0, mDNS | 0.23.0, UDP |
| Állapot-visszaolvasás a meghajtón át | 0.23.0 | a távirányító-kapcsolat jelenti | 0.23.0 |
| Párosítás, hozzáadás | 0.24.0 (`pair_step`) | 0.24.0 (`pair_step`) | 0.24.0 (`pair_step`) |
| Felület: képesség-komponensek | 0.24.0 | még a saját csomag (a távirányító a kiegészítő-helyre költözik) | 0.24.0 |

- **Író API (0.22.0):** `POST /api/v1/devices/<id>/<csatorna>/<képesség>` (`set` vagy `action`) és `…/live`. A képesség-parancs a mai parancsformára fordítódik, és ugyanazokon az ellenőrzéseken megy át, mint a webes felület saját parancsai. Az `/api/v1/events` Server-Sent Events folyam.
- **Saját Tuya-protokoll (0.21.0):** a 3.2/3.3-as eszközök a saját `LocalLink`-en beszélnek, egy valódi tesztaljzaton ellenőrizve. A 3.1/3.4/3.5 és a felhős kulcslekérés még a tinytuyán megy.
- **Hátravan:** a TV átállítása a képesség-komponensekre (a távirányító és az app-csempék kiegészítőként), a szimulált eszközök átállítása (az e2e-vel együtt), a 3.1/3.4/3.5-ös Tuya-protokoll és a felhős kulcslekérés saját kódra.

**Nem része ennek a körnek:** az író API (token, OAuth), a Storybook élő módja a mockszerverrel, a HA-híd, a profilok, a többcsatornás eszközök felülete. Ezek az alapra épülnek, külön döntéssel.

## Megfelelőségi ellenőrzés (0.29.0, 2026-11-26)

A terv nagy része megvalósult és élesben működik: a közös mag, a négy szabványos meghajtó, a meghajtó-futtató, a közös felfedezés, a katalógus szerinti ellenőrzés, az egységes felület és az API v1 tokenekkel. A legnagyobb eltérés, hogy a vezérlő eszközkezelése (`real_devices.py`) még egycsatornás eszközformát használ: ezért nem köthető be még a kétcsatornás Shelly, és nincs csatornánkénti név, szoba és jog.

✔ megvan · ◐ részben · ✘ még nincs

| Fejezet | Követelmény | Állapot | Megjegyzés |
| --- | --- | --- | --- |
| Alapelvek | Saját meghajtók, versenytárs-összevetés (`NOTES.md`) | ✔ | Mind a négy meghajtónál. A Tuya 3.1/3.4/3.5 és a felhős kulcslekérés még a tinytuyán megy. |
| Alapelvek | A modell adat, a protokoll kód | ✔ | A `models.json` ad minden képességet és leképezést. 0.44.0: a `quirks` firmware-tartománnyal a kódban is hat (`drivers/_core/quirks.py`, `driver.quirk(...)`), a diagnosztika kiírja az aktívakat. |
| Adatmodell | Eszköz → csatorna → képesség, strukturált cím | ◐ | A magban, az API-ban és a felületen megvan. A vezérlő eszközkezelése még egycsatornás. |
| Adatmodell | Név, szoba, jogosultság a csatornán; csatorna külön csempén | ✔ | 0.39–0.41: csatornanév, tagek (szoba helyett szabad szavak) és jog csatornára és tagre; jelenet, automatizmus, API tag szerint. 0.46.0: csatornák külön csempén. |
| Adatmodell | Saját, stabil eszközazonosító | ✔ | A szimulált eszközök a v1-ben `<vezérlő>--<id>` alakúak. |
| Katalógus | Típusok, tartalékok, hozzáférés, kategória, eszközosztály, színmódok, feltételezett állapot | ✔ | |
| Katalógus | Csak bővülhet | ✔ | 0.44.0: teszt veti össze a `tests/fixtures/catalog_baseline.json` pillanatképpel (semmi nem tűnhet el, típus és egység nem változhat). |
| Meghajtó | Egységes mappaszerkezet, közös hibakódok | ✔ | Triones, Tuya, Android TV, Shelly. A tesztek `tests/test_<id>_driver.py` néven vannak, nem `tests/drivers/` alatt. |
| Felfedezés | Közös szolgáltatás a manifest szerint | ✔ | mDNS, BLE, UDP. DHCP, SSDP, Zigbee még nincs (nem kellett). |
| Párosítás | Deklaratív lépések (`pair_step`) | ◐ | A meghajtókban megvan. A felület még a saját párosító párbeszédeit használja, nem egy közös, a manifestből rajzolt folyamatot (`choose_channels` sincs a felületen). |
| Titkok | Kulcsok a vezérlőn, diagnosztika és napló kitakarva | ✔ | |
| C3/C4 | DriverHost, Catalog, Driver/Connection | ◐ | Megvan. Az élő író még a `real_devices.py`-ban van, nem a futtatóban. |
| Parancsok | Egy helyen, a katalógus szerint | ✔ | 0.29.0 óta a központ és a vezérlő ugyanazt használja. |
| Felület | Három réteg, kiegészítők, egységes nézet | ✔ | A szimulált időjárás-állomás és infra-TV még saját nézetű. |
| Felület | Képességtípus szerinti regiszter, ikon az eszközosztályból | ✔ | 0.42.0: a nézet a fő képességekből jön (`capabilityKey`: lámpa, TV, relék, kapcsoló, érzékelők), a felirat a meghajtó saját nevéből, a kapcsoló ikonja az eszközosztályból (aljzat vagy kapcsoló). |
| Felület | Storybook: galéria; interakciós, akadálymentességi és képernyőképes tesztek | ◐ | A galéria megvan, a tesztkiegészítők nincsenek bekapcsolva. |
| API v1 | Olvasás, parancs, élő érték, eseményfolyam, személyes token | ✔ | Az eseményfolyam Server-Sent Events, nem WebSocket. |
| API v1 | Szobák, jelenetek, szobaszintű token, OAuth, OpenAPI-leírás | ✘ | |
| Hidak | Home Assistant híd, MQTT | ✘ | Nem volt része ennek a körnek. |
| Diagnosztika | Meghajtónkénti diagnosztika; letölthető a felületről | ✔ | 0.31.0: a Beállítások fülön letölthető, kulcs nélkül. |
| Minőségi szint | `quality` a manifestben; „kísérleti” jelzés a felületen | ✔ | 0.30.0: a `draft` meghajtójú eszköz teljes nézetén „Kísérleti” jelzés. |
| Tesztelés | Minden meghajtónak mock, általános meghajtóteszt | ✔ | 0.44.0: az általános teszt minden meghajtón ellenőrzi a nevet, a hibaszövegeket (csak ismert kódok, az `unreachable` kötelező) és hogy a diagnosztika nem ad ki titkot. |
| Tesztelés | A mockok váltják ki a szimulált eszközöket | ✔ | 0.34.0: az admin bármelyik meghajtó mockját felveheti. 0.36.0: a régi szimuláció (mock lámpák és kapcsolók, mock felhő, szimulált időjárás-állomás és infra-TV, generált előzmények) megszűnt; a szimulált vezérlők a meghajtók mockjaival indulnak, az e2e is ezeken fut. Az időjárás-állomás saját meghajtóval tér vissza. |

**Javasolt sorrend a hiányokra:**

1. Többcsatornás eszközök a vezérlőben (a Shelly bekötése, csatornánkénti név és szoba).
2. Közös párosító felület a manifest lépéseiből.
3. ~~Minőségi szint és diagnosztika a felületen~~ (kész: 0.30.0, 0.31.0).
4. A mockok váltják ki a szimulált eszközöket.
5. OpenAPI-leírás, majd a HA-híd.
