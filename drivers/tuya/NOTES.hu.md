# Tuya – összevető jegyzet

[English version](NOTES.md)

## Források

1. **Gyártó:** a Tuya IoT Platform dokumentációja a felhős API-t és az adatpont-kódokat (DP code) írja le, a helyi protokollt nem.
2. **Home Assistant `tuya`** (`reference/home-assistant/homeassistant/components/tuya`). Csak ötlet, a kódját nem vettük át.
   - **Felhőalapú.** A Tuya felhőjén át vezérel, és a DP-k nevével dolgozik (`switch_1`, `cur_power`, `add_ele`, `child_lock`), nem a számával.
   - A termékeket kategóriakód szerint csoportosítja (`cz` aljzat, `pc` elosztó, `kg` kapcsoló, `dj` lámpa…). Ötlet: a felhős kulcslekéréskor megkapjuk a kategóriát is, ebből a modelltábla automatikusan javasolhat sablont.
   - DHCP-felfedezés MAC-előtag alapján (`105A17*`, `10D561*`, …). Ötlet: a DHCP-forrás bevezetésekor ugyanezekkel az előtagokkal ismerhetők fel azok a Tuya-eszközök is, amelyek nem küldenek UDP-hirdetést.
3. **tinytuya:** egyelőre ezen át beszélünk az eszközökkel (a 3.1–3.5-ös protokollverziók titkosított keretezése). A szabvány szerint saját kódra kell cserélni (lásd lent).

## Furcsaságok

- **A DP-számok termékenként mások lehetnek.** A szokásos okosaljzat: 1 = kapcsoló, 9 = visszaszámláló (mp), 18 = áram (mA), 19 = teljesítmény (W×10), 20 = feszültség (V×10). Ezért a leképezés a `models.json`-ban van, nem a kódban.
- **Mérő nélküli aljzat:** a 18–20-as DP-ket soha nem küldi. A `power_meter` képességet ilyenkor a meghajtó futás közben kihagyja.
- **Rossz kulcs vagy verzió:** az eszköz válaszol, de olvashatatlanul (tinytuya 904/914). A közös kód ilyenkor `auth_failed`.
- **A hirdetést nem minden eszköz küldi**, és egyes rendszerek (pl. a macOS adatvédelmi beállítása) a vételét is tilthatják.

## Nyitott kérdések

- A tesztaljzat további adatpontjai: 21–26 (kalibráció, energia), 38 (`memory`: áramszünet utáni állapot), 39/41 (gyerekzár?), 40 (`relay`: LED-jelzés). Képességként (config/diagnostic) felvehetők, a jelentésük ellenőrzendő.

- **Saját protokollkód (0.21.0):** a 3.2/3.3-as eszközök már a saját `LocalLink`-en beszélnek (AES-ECB, CRC32, 55AA-keretek). Egy valódi tesztaljzaton ellenőrizve: ugyanazt a 18 adatpontot adja, mint a tinytuya, a kapcsolás működik. A 3.1 még a tinytuyán megy.
- **3.4 és 3.5 saját kóddal (0.60.0):** kapcsolatonként munkamenetkulcs-egyeztetés (`SESS_KEY_NEG_START/RESP/FINISH`: a két 16 bájtos nonce XOR-ja a helyi kulccsal titkosítva), utána `DP_QUERY_NEW` / `CONTROL_NEW`. A 3.4 55AA-keret HMAC-SHA256-tal és AES-ECB-vel, a 3.5 6699-keret AES-GCM-mel (12 bájtos IV, 16 bájtos tag, a fejléc a társított adat). A mock szerver (`MockTuyaServer(version="3.4"|"3.5")`) eszközoldalról ugyanezt beszéli. **Valódi 3.4/3.5-ös eszközön még nem futott:** ha a saját link olvashatatlan választ kap (`bad_key`), és a tinytuya telepítve van, a dugalj a tinytuyára vált (nincs visszalépés a mostanihoz képest); a pilotban kell ellenőrizni. A felhős kulcslekérés is még a tinytuyát használja (Tuya-felhő API, HMAC-aláírás).
- **Dugalj-beállítások (0.80.0):** a szokásos v2-es okosaljzat-séma szerint 9 = visszaszámláló (mp; nálunk percben,
  `{"dp", "per": 60}`), 17 = `add_ele` (Wh, a HA is „összes energiaként” kezeli, kWh-ban), 38 = `relay_status`
  (áramszünet utáni állapot), 40 = `light_mode` (jelzőfény), 41 = `child_lock`. A 38 háromféle szókinccsel jön
  (`power_off/power_on/last`, `0/1/2`, `off/on/memory` – a tesztaljzat `memory`-t küld): a `models.json` „families”
  listája szerint az eszköz legutóbbi értékének családjában írjuk vissza. Ami nem jön, az kimarad (a régi
  aljzatokon a 38/40 helyett 14/15 lehet: ez valódi eszközön ellenőrizendő). A 39 (`overcharge_switch`) jelentése
  bizonytalan, nincs kint; a 42–44 (`cycle_time`, `random_time`, `switch_inching`) base64-es ütemezés, saját
  automatizmusaink kiváltják.
- **Elosztó (0.80.0):** a termékkulcsa nem ismert előre, ezért arról ismerjük fel, hogy a 2-es DP is kapcsoló
  (`{"match": {"dps": ["2"]}}`). Aljzatok 1–4 (visszaszámláló 9–12), USB 7, a teljes elosztó mérője és beállításai
  (17–20, 38, 40, 41) egy saját csatornán (99). Az USB visszaszámlálójának DP-száma sémánként más, nincs kint.
- **A valódi dugaljak is a csatornamodellen (0.80.0):** eddig a régi `tuya.Plug` út csak a be/ki-t és a mérést
  vitte; most minden valódi Tuya-eszköz a meghajtó `read_state` / `execute` útján megy (ugyanaz, amin eddig is
  olvastunk), így a beállítások valódi eszközön is látszanak. A védett eszköz tiltása ettől független.
- A két termékkulcsról nem tudjuk biztosan, melyik mér fogyasztást. A futás közbeni felismerés ezt kezeli, a nevük ezért semleges.

## Robotporszívó (Tuya „sd”), 2026-11-30

- Az AENO RC2S (terméktípus `v0pgfrtfjohuyd4a`; korábban tévesen „B típusú okosaljzatként” szerepelt) helyi
  Tuya-eszköz, 3.3-as protokollal (`devtool/python/aeno_probe.py`).
- A `models.json` „robot_vacuum_lidar” sablonja a Tuya szabványos LiDAR-porszívó adatpontjait követi (a HA tuya
  integrációjának DPCode-jai: `power_go`, `pause`, `switch_charge`, `mode`, `status`, `electricity_left`, `suction`,
  `seek`, `fault`; a számok a gyakori LiDAR-sémából): 1, 2, 3, 4, 5, 8, 9, 11, 28. Más porszívókon a számok mások
  (pl. a régebbi giroszkópos sémában `power_go` = 2, `status` = 5, `electricity_left` = 6): ez egy feltételezés, a
  valódi eszközön `python -m drivers.tuya watch` ellenőrzi.
- A modelltábla szabályai: `{"dp", "map", "default"}` (az eszköz értékei a katalógus neveire), `{"dp", "fault": true}`
  (hibabitmap → „hibakód N”), és a képesség műveletei DP-írásokként (`"actions": {"start": {"4": "smart", "1": true}}`,
  sorrendben).
- Egy valódi Tuya-eszköz, amely több egy dugaljnál (a modellje nem a `smart_plug` sablon), a vezérlőn a csatornamodelles
  úton megy; a felvételkor a rekord a hirdetésből jövő terméktípust kapja.
- A valódi RC2S adatmodellje (2026-11-30, Tuya IoT API Explorer, „Query Things Data Model”): 1 `switch_go`, 2 `pause`,
  3 `switch_charge`, 4 `mode` (smart, goto_charge, zone, pose, select_room – **nincs `part`**, ezért helyi takarítás
  nincs), 5 `status` (+ select_room, seek_dust_bucket, collecting_dust, in_trouble), 6 `clean_time`, 7 `clean_area`,
  8 `battery_percentage`, 9 `suction`, 10 `cistern`, 11 `seek`, 12 `direction_control`, 13 `map_reset`, 17–24 kopó
  alkatrészek és nullázásuk, 25 `do_not_disturb`, 26 `volume_set`, 27 `break_clean`, 28 `fault` (bitmap, 30 címke),
  29–31 összesítők, 36 `language`, 37–38 porgyűjtés, 40 `mop_state`, 41 `work_mode`, 45 `auto_boost`, 48 `y_mop`.
- **„device22”:** a sima állapotlekérdezésre (DP_QUERY) „json obj data unvalid”-ot felel – ez nem rossz kulcs. A
  LocalLink ezt felismeri (`protocol.DataUnvalid`), és a modell adatpontjait név szerint kéri (CONTROL_NEW, a DP-k
  null értékkel; csak azokat küldi vissza). A felvétel előtti próba porszívónál az adatpontokat olvassa, nem egy
  dugalj kapcsolóját. Túl sok egymás utáni próba után a porszívó egy ideig nem fogad helyi kapcsolatot (6668).

## Izzók, érzékelők, redőny, termosztát, ventilátor, párásító (0.80.0)

- **Melyik fajta:** a felhős kulcslekérés (és a tinytuya `devices.json`) minden eszközhöz Tuya-kategóriát ad
  (`dj` izzó, `dc` LED-szalag, `wsdcg` hőmérő, `mcs` nyitás, `pir` mozgás, `ywbj` füst, `sj` víz, `cl` függöny,
  `wk` termosztát, `fs` ventilátor, `jsq` párásító). Ezt a rekord `extra.category`-jében tartjuk (a korábban
  felvetteknél induláskor és minden kulcsimportkor a `known_keys`-ből pótoljuk), és a `models.json`
  `{"match": {"category": [...]}}`-ja dönt. A v2-es fény kategória nélkül is felismerhető (DP 20 kapcsoló).
- **A DP-számok a Tuya szokásos sémái** (a HA `tuya` felhős fixture-jei a kódokat és a skálákat adják, a helyi
  számokat nem): v2-es fény 20–26, v1-es fény 1–5; hőmérő 1 (×10), 2, 3 (elem állapota), 4 (elem %); nyitás 1, 2;
  mozgás 1 (`pir`/`none`), 4; füst 1 (`alarm`/`normal`), 14, 15; víz 1 (`1` víz / `2` száraz), 4; függöny 1
  (`open`/`stop`/`close`), 2 (hová), 3 (hol van), 5 (motor iránya), 7 (mozgás); termosztát 1, 2 és 3 (×10),
  4 (`manual`/`program`), 6 (gyerekzár); ventilátor 1, 2 (mód), 3 (sebesség `1`–`6`), 8 (irány); párásító 1, 13
  (kívánt), 14 (mért). **Feltételezés**, mint a porszívónál: valódi eszközön a `python -m drivers.tuya watch`
  ellenőrzi; ami nem jön, kimarad.
- **A fény** saját átalakítót kapott (`protocol.light_state` / `light_writes`): színes módban a fényerő a szín
  HSV-értéke (v2: `hhhhssssvvvv` 0–360/0–1000, v1: `rrggbb0hhhssvv` 0–255), fehér módban a 22-es (3-as) DP; a
  fehér árnyalat 0–1000 (0–255) ↔ 2700–6500 K. Színváltáskor a mód (21) előbb íródik, és a fény a mostani
  fényerejével marad.
- **Az elemes Wi-Fi-érzékelők** a legtöbbször alszanak, és csak a felhőnek jelentenek: helyben csak ébren
  olvashatók. Megbízhatóan a felhős módon (TUYA-15) követhetők.
- **Új szabályok a `models.json`-ban:** `{"dp", "scale": 10}` (írható skálázott), `{"dp", "write": dp}` (máshonnan
  olvasott, máshová írt), `{"dp", "position_state": true}` (redőny állapota a pozícióból), `{"light": {...}}`.

## Felhős mód és az app jelenetei (0.80.0)

- **Csak kérésre őrizzük meg a fiókot:** a kulcslekérés űrlapján egy jelölőnégyzet („Megőrzés a felhős
  eléréshez”). Enélkül a Secret egyszer használt, mint eddig. Megőrizve a vezérlő `tuya_cloud` táblájában van; a
  felvételi lista csak az Access ID elejét és az adatközpontot mutatja, „Elfelejtés” gombbal törölhető.
- **Olvasás és írás:** `GET /v2.0/cloud/thing/{id}/shadow/properties` (minden DP száma, kódja, értéke), írás kóddal:
  `POST …/shadow/properties/issue` `{"properties": "{\"kód\": érték}"}`. A meghajtó DP-szinten marad, csak a
  kapcsolat más (`CloudLink`). A HA is felhőn dolgozik; nálunk a helyi az első, a felhő csak tartalék.
- **Mikor a felhő:** ha a helyi kapcsolat nem válaszol, vagy az eszköznek nincs címe a hálózaton (felhőn át
  felvett, alvó érzékelő). Rossz kulcsnál (`bad_key`) nem, hogy a hiba ne bújjon el. A diagnosztika
  `through_cloud`-ja mutatja, merre ment az utolsó olvasás.
- **Jelenetek:** `GET /v1.0/devices/{id}` → `owner_id` (az otthon), `GET /v1.0/homes/{home}/scenes`, futtatás:
  `POST /v1.0/homes/{home}/scenes/{scene}/trigger`. Egy jelenet egy gomb (`instance` a jelenet azonosítójából,
  10–1009), megerősítés nélkül. A tinytuya `Cloud.cloudrequest`-jét használjuk, mint a kulcslekérésnél (ugyanaz a
  függőség); minden hívás legfeljebb 30 mp.
- **Valódi fiókkal még nem futott:** a válaszok formáját a Tuya OpenAPI leírása szerint kezeljük; a pilotban kell
  ellenőrizni (főleg a jelenetek v1.0-s végpontját, amit a Tuya újabban a v2.0 „scene rule”-ra cserél).


## Alvó elemes érzékelők helyben (0.83.0)

Mérés a tulajdonos valódi vízérzékelőjén (ZL-W-SJ-GW, Tuya `sj`, termékkulcs `keymdhvardravg4v`, 2026-12-05, a PC-ről
figyelve, `wake_probe`-bal: UDP 6666/6667 + TCP 6668 0,25 s-onként):

- Párosításkor a Wi-Fire kerülve azonnal hirdet a 6667-en (3.4-es protokoll, titkosított), előbb ideiglenes
  azonosítóval (`active: 0`), 5 s múlva a végleges `bf…`-vel (`active: 2`), 5 s-onként, amíg ébren van.
- A helyi port (TCP 6668) a hirdetés után 0,3 s-mal nyílt, 2,2 s-ig, majd újra 11,4 s-ig volt nyitva. Ennyi idő
  bőven elég egy kiolvasáshoz.
- Alvás közben nincs a hálózaton (se ping, se ARP).
- A DP-i: `{"1": "normal", "4": 100}`: a DP1 szöveges (`alarm`/`normal`), nem `1`/`2`, mint a régi sablon várta.
  A HA mindkettőt elfogadja (`on_value={"1", "alarm"}`). DP3 (`battery_state`) és szabotázs (`temper_alarm`) nincs
  ezen a típuson.

Megoldás (a Shelly alvó eszközeinek mintájára, SHELLY-15): a vezérlő minden Tuya-hirdetést a meghajtónak jelez
(`woke`); egy alvó sablonú modell (`SLEEPING_TEMPLATES`) ekkor azonnal olvasásra kerül, ébrenlétenként egyszer.
Ébredés után 15 s-ig „ébren” van; azon kívül nem kérdezzük (a 3 s-os időtúllépés minden 5 s-os körben lassítaná a
többit), hanem az utolsó jelentését mutatjuk online-ként, `reported_at`-tel, legfeljebb 25 órán át. Ha a felhős fiók
meg van tartva, alvás közben a felhő utolsó jelentését olvassa (a helyi próbát kihagyva).

Más projektek: a HA beépített Tuya-integrációja felhős, az érzékelő állapotát a felhőből kapja (a helyi ébredést nem
használja). A helyi Tuya-integrációk (`localtuya`, `tuya-local`) kezelését nem néztük meg (nincs helyi klónjuk).

A 3.4-es válasz (0.83.2): az 55AA-keretben az eszköz válaszának 4 bájtos visszatérési kódja titkosítatlanul áll a
fejléc után, a titkosított rész előtt (a HMAC lefedi); a 3.5-ös (6699) keretben a titkosított részen belül. A saját
linkünk és a mock is a titkosított részbe tette, ezért a valódi eszközt nem tudta olvasni („not a whole number of AES
blocks”), a tinytuya-tartalék viszont igen (0,4 s). Most egy teszt a tinytuya-val olvastatja a mockot (3.4, 3.5).
A Mac vezérlő 0.83.1-gyel ébredéskor helyben kiolvasta (`through_cloud: false`).

Az elemszint (DP4) nem kérhető (2026-12-06, ugyanezen az eszközön): ébredéskor többnyire csak a DP1-et adja, a
státuszkérésre is (`{"1": "alarm"}`); az `UPDATEDPS` (0x12, `[4]`) kérésre nem válaszol. A DP4-et csak néha küldi
(párosítás után igen: `{"1": "normal", "4": 100}`), ezért a meghajtó az utolsó ismert értéket tartja (a lemezen
is). A gombnyomás DP1 = `alarm`-ot jelent (próbariasztás).

Nyitott: milyen gyakran ébred magától (napi jelentés?): a 25 órás bizalom ezt feltételezi, valódi eszközön figyelendő.
Írás alvó eszköznek (a füstérzékelő némítása): várakozó írás ébredéskor, a füstérzékelőnél (TUYA-H5).

## Füstérzékelő (`ywbj`) és írás alvó eszköznek (0.84.0)

A HA (`tuya` integráció, protokollismeretként): `smoke_sensor_status` (`alarm`) vagy `smoke_sensor_state`
(`1`/`alarm`) füstként, `temper_alarm` szabotázsként, `smoke_sensor_value` diagnosztikai mérésként, az elemszint és
-állapot, és a `muffling` beállításként (kapcsoló). A Zigbee2MQTT Tuya-füstérzékelői ugyanezeket a DP-ket használják
(1 füst, 14 elemállapot, 15 elem, 16 némítás; némelyiknél 8 önteszt, 11 hiba bitekben: 1 súlyos, 2 érzékelő, 4 mérőfej,
8 tápellátás). A mi sablonunk: 1 füst, 2 füstsűrűség, 4 szabotázs, 8 önteszt (gomb), 9 önteszt eredménye
(`checking`/`check_success`/`check_failure`/`others`), 11 hiba, 14 elemállapot, 15 elem, 16 némítva (olvasva) és a
„Riasztás némítása” gomb (16 = true, mint a Shelly Plus Smoke-nál). Amit az eszköz nem küld, az nem jelenik meg.
Valódi eszközön nem ellenőrzött; a szabotázs DP-je típusonként eltérhet.

Írás alvó eszköznek: alvás közben (nem hirdette magát az utolsó 15 s-ban) a parancs DP-írásai a meghajtóban
várakoznak (a vezérlő lemezén is, `tuya-sleeping-sensors.json` „queued”), a felület a kért értéket mutatja, és a
képesség alatt: „Alszik: ébredéskor küldi el” (`DeviceModel.queued` → a heartbeat `queued` mezője). A következő
ébredéskor a kiolvasás után mennek ki, sorrendben; ami nem megy ki (újra elaludt), a következő ébredésre marad. A gyártói
felhő is így tesz (a parancsot az eszköz ébredéséig tartja). Az eszköz törlése a várakozó írásokat is törli.

A tulajdonos füstérzékelője (DY-YG400A, Wi-Fi, 2026-12-06, a Mac vezérlőn, megtartott felhős fiókkal): protokoll 3.3,
a felhő „shadow” listája csak `1` (`normal`), `4` (false), `15` (100): a némítás (16), az önteszt (8, 9) és a hiba (11)
nincs rajta. Ébredéskor (gombnyomás, párosítás) **nem hirdeti magát** a 6666/6667-en: a PC figyelője a gombnyomásra
semmit nem látott, a többi Tuya-eszköz hirdetéseit közben igen; a felhő viszont megkapta a jelentését. Helyben tehát a
vezérlő nem tudja, mikor van ébren: csak a felhőn át olvasható. A blakadder szerint ez a sorozat pár másodperc után
lekapcsol, az elemszintet ritkán küldi (elemcserekor mindig).

Ebből (0.84.1): alvó érzékelőn csak annak a DP-nek a gombja látszik, amelyet az eszköz valaha jelentett (a felhő
listája a típus minden DP-jét adja), a nem létező DP-re várakozó írás törlődik; a várakozó érték csak a megjelenítésben
van, a „mit jelentett” DP-k közé nem kerül.

## The log of a cloud-read sensor (0.85.2)

The Smart Life app's "Record" is the cloud's device log: `GET /v1.0/devices/{id}/logs?type=7` (7: DP reports;
`start_time`/`end_time` in ms, `size` ≤ 100, `start_row_key` for the next page). Each entry is one DP (`code`, `value`
as text, `event_time` ms); the DPs told within a few seconds are one report. The cloud keeps it 7 days, and only for the
DPs of the product's official list. The shadow (`/v2.0/cloud/thing/{id}/shadow/properties`) has only each DP's last
value and time: reports between two reads are lost there, hence the log is read when the shadow's newest time moved.

The log may name a DP otherwise than the shadow (seen on the real DY-YG400A): the shadow has `smoke_sensor_state` and
`tamper_alarm`, the log `smoke_sensor_status` and `temper_alarm` (sic); `battery_percentage` in both. The log has
entries without a code too (event_id 1: online, 2: offline, 4: reset). An alarm and its end come within a second or
two (a self-test press: alarm, then normal 1-2 s later).

## Fiók összekötése QR-kóddal, fejlesztői fiók nélkül (vizsgálat, 2026-12-07)

Mai kulcslekérésünk a Tuya IoT fejlesztői fiókkal megy (Access ID és Secret, tinytuya). Egy átlagos felhasználónak
ez a legnehezebb lépés. Megnéztük, hogyan oldják meg mások.

- **A HA beépített `tuya` integrációja (2024.2 óta).** A felhasználó beírja az app „User code”-ját (Smart Life vagy
  Tuya Smart: Én → fogaskerék → Fiók és biztonság), a HA egy QR-kódot mutat (`tuyaSmart--qrLogin?token=…`), az appal
  beolvassa, és a fiók minden eszköze bekerül.
  - Könyvtár: a Tuya saját `tuya_sharing` csomagja (tuya-device-sharing-sdk, MIT).
  - Csak felhő: push a Tuya üzenetsorán át, `local_key`-t nem használ.
  - Az új eszközöket a listener élőben hozzáadja, a dokumentáció szerint újratöltés kell.
  - Szobákat nem hoz át, az app jeleneteit igen.
  - A HA saját azonosítójával lép be: `TUYA_CLIENT_ID = "HA_3y9q4ak7g4ephrvke"`, `TUYA_SCHEMA = "haauthorize"`.
- **Tuya Local (make-all, MIT).** Ugyanez a QR-es belépés („cloud-assisted setup”), a HA konstansaival, csak a
  felvételhez.
  - Eszközönként átveszi: `id`, `local_key`, `category`, `product_id`, `product_name`, `node_id`/`uuid` (hub
    gyermekeinél), `support_local`, `online`.
  - A felhős `ip` a WAN-cím, haszontalan. A helyi IP-t és a protokollverziót LAN-kereséssel kapja
    (`tinytuya.find_device`).
  - A tokent nem menti, mert „néhány óra után lejár”; csak a memóriában tartja, hogy egymás után több eszköz is
    felvehető legyen.
  - Figyelmeztetés: újrapárosításkor (gyári app) a `local_key` megváltozik.
- **A protokoll (az SDK kódjából).**
  - QR-token: `POST https://apigw.iotbing.com/v1.0/m/life/home-assistant/qrcode/tokens?clientid=…&usercode=…&schema=…`.
  - Eredmény: `GET …/qrcode/tokens/{token}?clientid=…&usercode=…`; a hívó kérdezgeti, amíg be nem olvassák. Választ
    ad: `access_token`, `refresh_token`, `expire_time`, `uid`, `t`, `terminal_id`, `endpoint`.
  - Otthonok: `GET /v1.0/m/life/users/homes`.
  - Eszközök otthononként: `GET /v1.0/m/life/ha/home/devices?homeId=…`. A `CustomerDevice` mezői között ott a
    `local_key`.
  - Minden további kérés AES-GCM-mel titkosított: `encdata`, kulcs HMAC(rid, md5(rid + refresh_token))[:16], és
    `X-sign` fejléc.
  - Frissítés: `GET /v1.0/m/token/{refresh_token}`, lejárat előtt 1 perccel.
- **Ami nálunk eldöntendő.**
  - A `client_id` és a `schema` a Tuyánál regisztrált alkalmazást azonosítja. A HA-é nem a miénk: a használata a
    HA nevében való belépés volna (a Tuya a HA-val együtt csinálta). Saját `client_id` a Tuyától kell (partneri
    kérés); a hozzáférés feltételei nem nyilvánosak.
  - Ha megvan: saját kód a fenti protokollra, a felhőt a felvételhez és a tartalékhoz használva; a vezérlés
    helyben marad.
  - Nincs kipróbálva, hogy a `local_key` valódi fiókkal ezen az úton tényleg kitöltve jön-e. A Tuya Local erre
    épít, ami arra utal, hogy igen.

## Képességfelmérés (2026-12-09)

Forrás: a HA `tuya` integrációja (dev: switch, sensor, binary_sensor, select, number, button, light, climate, fan,
humidifier, cover, vacuum, const, strings). A klíma, ventilátor, párásító és porszívó funkcióinak DP-kódjait a HA
egy külső csomagban tartja (`home-assistant-libs/tuya-device-handlers`): azt még nem olvastuk (TUYA-30). A HA a
felhőn át minden DP-t lát; mi helyben a modell DP-térképével. Valódi eszköz nincs kéznél; a tulajdonos dugaljai
valódin mentek (TUYA-01…10). A HA egy entitást csak akkor hoz létre, ha az eszköz jelenti a DP-t: a lenti „HA”
oszlop a lehetséges teljes kör.

| Kategória (modellünk) | HA (DP-kód) | Nálunk | Hiány |
|---|---|---|---|
| `cz`/`pc`/`kg` dugalj, elosztó, fali kapcsoló („smart plug” A és általános, „power strip”) | `switch`/`switch_1…6` (kg: …22), `switch_usb1…6`, `countdown_1…6`, `cur_power`, `cur_voltage`, `cur_current`, `add_ele`, `pro_add_ele`, `relay_status`, `light_mode`, `child_lock`, `switch_backlight`, `warn_power1/2`; kétcsatornás mérő: `cur_power2…`, `today_acc_energy`, `reactive_power`, `reverse_energy` | be/ki (4 aljzat + USB), visszaszámláló, P/U/I/kWh, áramszünet utáni állapot, jelzőfény, gyerekzár | háttérfény (TUYA-20), túlterhelés-küszöb (TUYA-21), 5–22 csatornás fali kapcsoló és 6 aljzatos elosztó (TUYA-22), betáplált energia és a kétcsatornás mérők (TUYA-23) |
| `dj`/`dd`/`dc`/`fwd`/`xdd`/`gyd` izzó, LED („light / LED controller”, „older”) | `switch_led`, `work_mode`, `bright_value(_v2)`, `temp_value(_v2)`, `colour_data(_v2)`; `dj`: 2. fény (`switch_1`, `bright_value_1`); `xdd`: éjszakai fény, ne zavarj | be/ki, mód, fényerő, színhő, szín, effektek, visszaszámláló | a mennyezeti lámpa éjszakai fénye és „ne zavarj”-ja (TUYA-24) |
| `tyndj` napelemes lámpa | + `switch_save_energy`, akkumulátor | nincs modell | TUYA-24 |
| `wsdcg` hő- és páramérő | `va_temperature`/`temp_current`, `va_humidity`/`humidity_value`, `ext_temp` (szonda), `bright_value` (fény), `temper_alarm`, elem (5 féle DP) | hőmérséklet, pára, elemszint, „elem gyenge” (DP 1–4) | szonda-hőmérséklet, megvilágítás, szabotázs, a más DP-n jelentő változatok (TUYA-25) |
| `mcs` nyitásérzékelő | `doorcontact_state` (vagy `switch`), `temper_alarm`, elem | nyitás, elem | szabotázs (TUYA-26) |
| `pir` mozgásérzékelő | `pir`, `temper_alarm`, elem | mozgás, elem | szabotázs (TUYA-26) |
| `ywbj` füstérzékelő | `smoke_sensor_status/state`, `muffling`, `smoke_sensor_value`, `temper_alarm`, elem | mind (TUYA-18) + önteszt, hiba | – |
| `sj` vízérzékelő | `watersensor_state`, `temper_alarm`, elem | víz, elem, „elem gyenge” | szabotázs (TUYA-26) |
| `cl`/`clkg` függöny, redőny | `control`/`control_2`/`control_3`, `mach_operate`, `percent_control/state(_2/_3)`, `control_back`/`opposite`, `control_back_mode`, `mode` (reggel/éjjel), `time_total`; `clkg`: háttérfény | nyit/zár/állj, pozíció, motorirány | 2–3 függönyös motor, reggeli/éjszakai mód, az utolsó mozgás ideje, a kapcsoló háttérfénye (TUYA-27) |
| `wk` termosztát | klíma (a csomagban), `child_lock`, `frost`, `temp_correction`, `valve_state`, elem | be/ki, célhő, hőmérséklet, kézi/program, gyerekzár | fagyvédelem, hőmérséklet-korrekció, a szelep állapota, elem, a program-mód többi előbeállítása (TUYA-28) |
| `wkf` radiátorszelep | klíma, `child_lock`, `window_check`, `window_state`, elem | nincs modell | új modell (TUYA-28) |
| `fs`/`fsd` ventilátor | ventilátor (be/ki, sebesség, irány, **lengés**, programok), `anion`, `humidifier`, `oxygen`, `fan_cool`, `fan_beep`, `child_lock`, `fan_vertical`/`fan_horizontal` (szög), `countdown(_set)`, `temp`, `temp_current`, fény(ek) | be/ki, 6 fokozat, mód, irány | lengés, időzítő, gyerekzár, hang, ionizáló és a többi kapcsoló, lamellaszög, hőmérséklet, a mennyezeti ventilátor lámpája (TUYA-29) |
| `jsq` párásító | `switch`/`switch_spray`, `humidity_set`, `humidity_current`, `spray_mode`, `level`, `sleep`, `sterilization`, `switch_sound`, `moodlighting`, `countdown(_set)`, `temp_set`, `temp_current`, `level_current`, fény | be/ki, célpára, páratartalom | mód, fokozat, alvás, sterilizálás, hang, hangulatfény, időzítő, hőmérséklet, vízszint (TUYA-29) |
| `sd` robotporszívó („AENO RC2S”) | porszívó (start/stop/szünet/haza/keresés, szívóerő), `switch_disturb`, `voice_switch`, `volume_set`, `cistern`, `collection_mode`, `mode`, öt alkatrész-nullázás (térkép is), takarítási statisztikák, alkatrész-élettartamok, `electricity_left` | mind, + kézi irányítás, felmosó, szőnyeg, hang nyelve | porgyűjtő mód (állomás), a térkép nullázása, a hang némítása (TUYA-30) |
| `scenes` az app jelenetei | – (a HA `scene` platformja a felhőn) | Igen (TUYA-16) | – |

A HA további Tuya-kategóriái (pl. légtisztító, párátlanító, fűtőtest, zár, kamera, vízforraló, mérők): nálunk nincs
modelljük. Ezek felsorolása a HA `DeviceCategory` listájából: TUYA-31 (a következő lépés a felmérés folytatásakor).

### A HA összes Tuya-kategóriája (TUYA-31, 2026-12-09)

Forrás: a HA `tuya` dev ága (const.py `DeviceCategory` és a platformfájlok leíró táblái; a `lock.py` és a
`water_heater.py` ott nincs, a `ms` zár egyik platformtáblában sem szerepelt; a sensor.py vége összefoglalóból).
Nálunk modell van: `cz`, `pc`, `kg`, `dj`, `dd`, `dc`, `fwd`, `xdd`, `gyd`, `wsdcg`, `mcs`, `pir`, `ywbj`, `sj`,
`cl`, `clkg`, `wk`, `fs`, `fsd`, `jsq`, `sd` (a fenti tábla). A többi, modell nélkül (kód – név – HA platformok):

- **Klíma, levegő:** `kt` klíma (climate, switch, light); `qn` fűtőtest (climate, select `level`, `anion`, `lock`,
  `work_power`); `dbl` elektromos kandalló (climate); `rs` vízmelegítő (climate); `znrb` medence-hőszivattyú
  (climate, sensor, number); `mjj` törölközőszárító (climate, select); `wkf` radiátorszelep (TUYA-28); `ntq` HVAC
  (fan, sensor); `kj` légtisztító (fan; `filter`, `pm25`, `temp`, `humidity`, `tvoc`, `eco2`, `air_quality`;
  `anion`, `filter_reset`, `lock`, `wet`, `uv`; `countdown`; háttérfény `light`); `cs` párátlanító (humidifier:
  `dehumidify_set_value`, `humidity_indoor`; fan; `dehumidify_set_enum`, `countdown_set`; `anion`, `child_lock`,
  `filter_reset`; hibabitek a `fault`-ban: víztartály tele, leolvasztás…); `ks` toronyventilátor; `fskg` ventilátor
  fali kapcsoló; `xxj` illóolaj-párologtató; `cwjwq` szagtalanító.
- **Érzékelők, riasztók:** `co2bj` CO2 (sensor `co2_value`, `ch2o_value`, `voc_value`, `pm25_value`, `pm10`;
  sziréna `alarm_switch`, `alarm_volume`, `alarm_time`); `cobj` CO; `hjjcy` levegőminőség-mérő; `pm2.5`; `jqbj`
  formaldehid; `voc`; `jwbj` metán; `rqbj` gáz; `dgnbj` többfunkciós riasztó; `sgbj` sziréna; `sos` vészgomb;
  `zd` rezgésérzékelő; `hps` jelenlét-érzékelő (binary, number); `ldcg` fényérzékelő; `ylcg` nyomásérzékelő;
  `ywcgq` tartályszint; `zwjcy` talajérzékelő; `szjcy` vízminőség-mérő; `qxj` hőmérő külső szondával; `wkcz`
  kétirányú hő/pára kapcsoló; `mc` ajtó-/ablakvezérlő; `mk` beléptető.
- **Energia:** `zndb` okos fogyasztásmérő (`forward/reverse_energy_total`, `power_total`, fázisonként, hibabitek);
  `dlq`, `znjdq` kismegszakító (energia, `leakage_current`, `temp_value`, `child_lock`, `relay_status`, hibabitek);
  `aqcz` egyfázisú mérő; `xnyjcn` mikro tároló-inverter; `znnbq` mikroinverter; `qccdz` AC töltő (EV).
- **Biztonság, kamera:** `sp` kamera (és kamerás etető): RTSP, mozgás, sírás- és zajérzékelés, követés, felvétel,
  éjjellátás, sziréna, reflektor, újraindítás, csengő-esemény; `dghsxj` elemes kamera; `cdsxj` biztonsági kamera;
  `mal` riasztóközpont, `wg2` átjáró (alarm_control_panel `master_mode`, késleltetések); `ms` zár (HA: nincs
  platformtáblában).
- **Ház körül:** `ggq` öntöző (valve, `switch_1…8`); `sfkzq` vízidőzítő (valve, `countdown_1…8`, `weather_delay`,
  vízfogyasztás); `ckmkzq` garázskapu-nyitó, `jdcljqr` függönyrobot (cover); `hwsb` kültéri eszköz; `sz` beltéri
  kert; `tyd` kültéri reflektor; `tyndj` napelemes lámpa (TUYA-24).
- **Konyha, háztartás:** `bh` vízforraló (`temp_set`, `temp_current`, `warm`, `warm_time`, `work_type`); `kfj`
  kávéfőző (`cup_number`, `concentration_set`, `water_set`, `temp_set`); `mzj` sous vide; `swtz` maghőmérő;
  `cn` tejadagoló; `dr` elektromos takaró; `sjz` állítható asztal.
- **Háziállat:** `cwwsq` etető, `cwysj` itatókút, `msp` macskavécé.
- **Egyéb fény, vezérlés:** `tgq`, `tgkg`, `tdq` dimmer (TUYA-22-höz), `dsd` filament-izzó, `hcdd` futófény,
  `mbd`, `qjdcz`, `hxd` ébresztőfény, `bzyd` fehérzaj-gép, `ykq` távirányító (fény), `wnykq` IR-távirányító,
  `cjkg` jelenetkapcsoló, `wxkg` vezeték nélküli gomb (event), `szjqr` / `znjxs` Fingerbot.

Döntés (melyik kell és milyen sorrendben) a tulajdonosé; javaslat: előbb `kt`, `qn`, `cs`, `kj` (a termék célja a
klíma és a háztartási gépek), aztán `zndb` / `dlq` (energia), `ms` (zár), `sp` (kamera), `ggq` / `sfkzq` (öntözés).

### A `tuya-device-handlers` DP-i (TUYA-30, 2026-12-09)

A csomag „quirk”-könyvtár: a HA az entitások előtt vele igazítja az eszköz DP-it. A `definition/` alapértékei:

- **Klíma:** be/ki `switch` / `power_switch`; mód `mode` (`auto`→heat_cool, `cold`/`freeze`→cool, `heat`/`hot`→heat,
  `manual`→heat_cool, `off`, `wet`→dry, `wind`→fan_only, a többi preset); célhő `temp_set` / `temp_set_f`; mért
  `temp_current` / `upper_temp` (és `_f`); pára `humidity_current`, cél `humidity_set`; ventilátor
  `fan_speed_enum` / `level` / `windspeed`; lengés `swing` / `shake`, `switch_horizontal`, `switch_vertical`;
  tevékenység `work_state(_e)` (heating, keep_warm, cooling, defrost, idle…).
- **Ventilátor:** be/ki `switch_fan` / `fan_switch` / `switch`; sebesség `fan_speed_percent` / `fan_speed` /
  `speed` / `fan_speed_enum`; preset `fan_mode` / `mode`; irány `fan_direction`; lengés `switch_horizontal`,
  `switch_vertical`.
- **Párásító / párátlanító:** mód `mode`; a többit a HA adja (fent: `cs`, `jsq`).
- **Redőny:** dőlésszög `angle_horizontal`, `angle_vertical`; pozíció a HA kódjaiból (`percent_control`,
  `percent_state`, `position`, `situation_set`); garázskapu `doorcontact_state(_2/_3)`.
- **Porszívó:** szívóerő `suction`; a művelet és az állapot DP-i a `device_wrapper/vacuum.py`-ban (nem olvastuk).
- Nem olvastuk: a fény, a zár, a riasztó, a kamera, a sziréna, a szelep definícióit és a modellenkénti
  `devices/` quirk-öket. Ha egy ilyen kategória modellje készül, azokat akkor kell elolvasni.

## Az eszköz saját DP-térképe (2026-12-10, A1)

**A gond:** ugyanaz a fajta eszköz gyártónként másképp számozza a DP-it. A `make-all/tuya-local` valódi
leírásaiból (ismeretként olvasva) a klímáknál, fűtőtesteknél, párátlanítóknál és légtisztítóknál csak a be/ki (1), a
célhőmérséklet (2) és a mért hőmérséklet (3), illetve a PM2.5 (2) egyezik. Az üzemmód, a ventilátor, a lengés és az
időzítő száma és szavai is eltérnek. Egy fix számozású sablon így rossz DP-t írna.

**A megoldás (mint a HA, ami a felhő specifikációjából dolgozik):** a Tuya-felhő a kulccsal együtt minden termék
DP-térképét is megadja (tinytuya `getdevices(include_map=True)`, a varázsló `devices.json`-jában `mapping`):
szám → kód, típus, értékek. Ezt a vezérlő a kulccsal együtt őrzi (`known_keys.mapping`), a ház kulcstárába is
elmegy, és a hozzáadott eszköz rekordjába kerül (`extra.dp_spec`). A sablon egy szabálya kódot nevez meg
(`{"code": "temp_set", "dp": "2"}`): a `protocol.resolve_rule` az eszköz térképéből veszi a számot, egész értéknél a
skálát (10^scale), enumnál csak az eszköz saját szavait. Ami kód nincs a térképén, az a tulajdonság kimarad; a
képesség a `needs` nélkül kimarad. A `spec_options` és a `spec_range` a felkínált értékeket és a tartományt az
eszközéből veszi. Térkép nélkül (csak helyben megtalált eszköz) csak a szabály `dp`-je él; a hőmérséklet tizedeit a
`scale_auto` a nagyságából ismeri fel (160–310: tized fok, 16–31: egész fok).

**Klíma (`kt`) kódjai:** `switch`, `temp_set`, `temp_current`, `mode` (cold, hot, wet, wind, auto), `fan_speed_enum` /
`windspeed` / `fan_speed` (low, mid, high, auto, strong; 1–6; a tuya-local szavai: mute, low_mid, mid_high, turbo),
`switch_vertical` / `swing` / `shake` és `switch_horizontal` (lengés), `light` (kijelző), `anion`, `mode_eco`, `sleep`,
`heat` (kiegészítő fűtés), `lock`, `beep`, `humidity_current`, `humidity_set`, `countdown_set`, `countdown_left`,
`work_status` / `work_state`, `temp_unit_convert`, `fault` (hibabitek a térkép címkéivel). Nem használt: `windshake`
(irány enum, ritka), `temp_set_f` / `temp_current_f` (a °C-os DP-ket olvassuk).

**Fűtőtest (`qn`):** `switch`, `temp_set`, `temp_current` (a tuya-local leírásaiban 1, 2, 3 mindenhol), `level`
(„1”–„3”), `mode` (smart, auto; a tuya-local szerint egyesek eco / comfort / af szavakkal), `mode_eco`, `shake`,
`lock`, `light`, `anion`, `countdown_set`, `countdown_left`, `work_state` (heating, warming), `work_power` (W),
`temp_unit_convert`, `fault`. A klímapanelen (`kind` = `climate`); üzemmód-ikon nincs (csak fűt).

**Párátlanító (`cs`):** `switch`, `dehumidify_set_value` (35–80, ötösével) vagy `dehumidify_set_enum` („10”–„50”),
`humidity_indoor` (a tuya-local szerint mindenhol a 6), `temp_indoor`, `pm25`, `mode` (dehumidify, drying,
continuous), `fan_speed_enum` (low, mid, high), `child_lock`, `sleep`, `uv`, `heat`, `light`, `anion`, `defrost`,
`swing`, `countdown_set`, `countdown_left`, `fault` (a „megtelt a víztartály” a bitjei közül: tankfull,
water_full, FULL…).

**Légtisztító (`kj`):** `switch`, `pm25` (a tuya-local szerint mindenhol a 2), `mode` (auto, sleep, manual, pollen,
comfortable, strong), `speed` („1”–„6”) vagy `fan_speed_enum` (sleep, low, mid, high, auto), `air_quality`
(great, mild, good, medium, severe), `temp`, `humidity`, `eco2`, `tvoc` (egysége és skálája a térképéből),
`filter` (%), `filter_days`, `total_time`, `total_pm`, `filter_reset`, `anion`, `lock`, `uv`, `wet`, `light`,
`countdown_set`, `countdown_left`, `fault`.

## A meglévő fajták extrái (2026-12-10, TUYA-20…30)

A HA kódjai (a `tuya` platformfájljaiból és a `sensor.py` teljes listájából, ismeretként) szerint, **csak kóddal**:
egy térkép nélküli eszköz (helyben talált, a felhőből nem kért kulccsal) pontosan azt mutatja, amit eddig; a régi
rögzített DP-k tartalékként (`"dp"`) maradtak a kódos szabályok mellett. Térképpel a kódja dönt (a skálája is).

- Dugalj, elosztó, fali kapcsoló: `switch_backlight`, `warn_power1`, `pro_add_ele`; `switch_1…6` és `countdown_1…6`
  (elosztó), `switch_1…22` (fali kapcsoló, új modell: „Tuya Wi-Fi fali kapcsoló (többgombos)”, `kg`).
- Lámpák: `switch_night_light`, `do_not_disturb`, `switch_1` + `bright_value_1` (2. fény), `switch_save_energy` és
  elem (`tyndj`, új modell: „Tuya napelemes lámpa”).
- Érzékelők: `va_temperature` / `temp_current`, `va_humidity` / `humidity_value`, `ext_temp`, `bright_value`,
  `temper_alarm`, az elem kódjai (`battery_percentage`, `va_battery`, `battery_value`, `battery`), `battery_state`.
- Redőny: `percent_state` / `percent_control`, `control` (műveletek, térkép nélkül az 1-es DP), `control_2/3` és
  `percent_*_2/3`, `mode` (morning, night), `control_back_mode`, `control_back` / `opposite`, `time_total`,
  `switch_backlight`.
- Termosztát: `switch`, `temp_set`, `temp_current`, `mode`, `child_lock`, `frost`, `temp_correction`, `valve_state`,
  elem; radiátorszelep (`wkf`, új modell): ugyanez + `window_check`, `window_state`.
- Ventilátor: `switch` / `fan_switch`, `fan_speed` / `fan_speed_enum` / `speed`, `fan_mode`, `fan_direction`,
  `switch_horizontal` / `shake` / `swing`, `switch_vertical`, `anion`, `humidifier`, `oxygen`, `fan_cool`, `fan_beep`,
  `child_lock`, `countdown_set` / `countdown_left`, `temp_current`, lámpa (`light` / `switch_led`, `bright_value`).
  Nincs: `fan_vertical` / `fan_horizontal` (a szögek szavai nem ismertek).
- Párásító: `switch` / `switch_spray`, `humidity_set`, `humidity_current`, `spray_mode`, `level`, `moodlighting`,
  `sleep`, `sterilization`, `switch_sound`, `countdown_set` / `countdown_left`, `temp_current`. Nincs:
  `level_current` (a vízszint típusa / szavai nem ismertek).
- Porszívó: `voice_switch`, `reset_map`. Nincs: `collection_mode` (a szavai nem ismertek).

A mock minden szimulált fajtának ad egy térképet (és a hozzá tartozó DP-ket), hogy minden extra szimuláltan is
kipróbálható legyen; a tesztek a térkép nélküli viselkedést is ellenőrzik.
