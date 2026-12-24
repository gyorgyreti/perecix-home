# Meghajtó-referencia

[English version](driver-reference.md)

Egy meghajtómappa formátumai és interfészei, hogy kikereshesd őket, miközben az
[Új eszköz bekötése](new-device.hu.md) útmutatót követed. A végső szó a kódé. A sémaellenőrzés a
`drivers/_core/schema.py`-ban, a katalógus a `drivers/_core/catalog.json`-ban, az alaposztályok a
`drivers/_core/driver.py`-ban, a `model.py`-ban és a `mock.py`-ban vannak. A szerkesztő JSON-sémái
(`devtool/schemas/`) VS Code-ban kiegészítést adnak a manifest.json-hoz, a models.json-hoz és a strings.hu.json-hoz.

## manifest.json

| Kulcs | Kötelező | Érték |
|---|---|---|
| `id` | igen | a mappa neve: `[a-z][a-z0-9_]{1,31}` |
| `name` | igen | angol név, legfeljebb 120 karakter (a magyarja: strings.hu.json `title`) |
| `version` | igen | egész ≥ 1 (a meghajtó saját formátumverziója; maradjon 1) |
| `transport` | igen | `lan`, `wifi`, `ble`, `zigbee`, `thread`, `zwave`, `cloud`, `bridge`, `serial` (kábel a vezérlő portján, vagy soros–hálózati olvasó `host:port` címen) |
| `iot_class` | igen | `local_push`, `local_polling`, `cloud_push`, `cloud_polling`, `assumed` |
| `platforms` | igen | a `darwin`, `linux`, `win32` közül néhány |
| `pairing` | igen | lépések a `confirm_device`, `code`, `credentials`, `press_button`, `choose_channels`, `address` közül |
| `quality` | igen | `draft`, `bronze`, `silver`, `gold` (lásd [Minőségi szintek](#minőségi-szintek)) |
| `requirements` | nem | rögzített csomagok, `név==verzió` (csak a tulajdonos igenjével; a `requirements-controller.txt`-ben is) |
| `discovery` | nem | szabályok listája, mindegyikben pontosan egy forrás (lent); üres: cím alapján vehető fel (és a címe az eszközbeállításokban módosítható: a `pair_step("confirm_device")` az új címen fut az eszköz kulcsával, és csak a `done` tartja meg) |
| `description` | nem | angolul, mit támogat (a magyarja: strings.hu.json `description`) |
| `errors` | nem | `{hibakód: angol szöveg a felhasználónak}`; ugyanazok a kódok, mint a strings.hu.json `errors`-ában |
| `difficulty` | gyakorlatilag igen | `{"level": "easy" \| "medium" \| "hard", "note": "angolul, miért"}` (egy teszt megköveteli) |
| `account` | nem | a fiók rövid neve (legfeljebb 40 karakter), amely az eszközhöz kell, pl. `"TP-Link ID"`; az eszköz saját, csak egyes parancsokhoz kellő fiókja is (pl. egy inverter telepítői fiókja a beállításokhoz): ilyenkor a meghajtó fiók nélkül is felveszi, és `auth_failed`-et ad, amikor egy parancshoz kell |
| `account_login` | nem | `"email"` (alapértelmezett), `"username"` (az eszköz saját fiókja, pl. egy kameráé) vagy `"key"` (csak egy kulcs, pl. egy mérő visszafejtő kulcsa: egy mező; a meghajtó fiókként `{"username": "", "password": "<kulcs>"}`-t kap) |
| `address_hint` | nem | angolul, legfeljebb 240 karakter: mit írjon címként a kézi felvételnél (pl. `/dev/ttyUSB0`, `COM3` vagy `host:port`); a magyarja: strings.hu.json `address_hint`. Ha megvan (vagy nincs `discovery`), az eszközbeállításokban van „Cím cseréje” (a driver `pair_step("confirm_device")`-je előbb kipróbálja az újat) |
| `account_help` | nem | Az `account` mellett: `{"text": angolul (legfeljebb 400), "links": [{"label", "url"}]}` (legfeljebb 4 https link, pl. a regisztrációs oldal és az alkalmazás áruházi oldalai). A felvételi ablak a fiók mezői alatt mutatja a „Nincs még fiókod?” mögött (a beállítások is, amíg nincs fiók megadva). A magyarja: strings.hu.json `account_help`, a linkek felirata a `labels`-ben |
| `ui` | nem | `{"extras": ["komponens-id"]}`: meghajtóspecifikus felületi kiegészítés (ritka; kérdezd a tulajdonost) |

**Felfedezési források** (a vezérlő közös felfedezése futtatja őket, és minden találatot a meghajtó
`discover(match)`-ének ad):

| Forrás | Példa |
|---|---|
| `mdns` | `{"mdns": "_androidtvremote2._tcp"}` |
| `ble` | `{"ble": {"local_name": "Triones*"}}` |
| `udp` | `{"udp": {"port": 6667}}` (figyeli az eszköz szórásait) |
| `udp_scan` | `{"udp_scan": {"port": 7000, "message": "{\"t\":\"scan\"}"}}`, 30 s-onként; vagy `{"port": 20002, "query": "driver"}`, ahol a meghajtó `scan_query(port)`-ja ad bináris kérdést; opcionális `"address"`: multicast-csoport (alapból a 255.255.255.255 broadcast). A meghajtó `discover`-je minden választ `{"udp_scan": {"ip", "port", "data"}}` alakban kap (`data`: a válasz bájtjai). Ha két meghajtó ugyanazt kérdezi (a GoodWe és a Deye Solarman-adatgyűjtője: „WIFIKIT-214028-READ” a 48899-re), mindkettő a saját socketjéről küldi, és mindkettő minden választ megkap: mindegyik `discover` csak a magáéit tartja meg (a formájukról), a többire nem ad vissza semmit |
| `dhcp` | `{"dhcp": {"mac": "00:03:AC*"}}`: a vezérlő szomszéd- (ARP-) táblájának azon gépei, amelyek MAC-címe így kezdődik (a hálózati kártya gyártója, mint a Home Assistant DHCP-illesztője), 60 másodpercenként; a meghajtó `{"dhcp": {"ip", "mac"}}`-et kap. Semmit nem küld: amelyik gépről a vezérlő nem hallott, azt nem találja meg, így az cím alapján továbbra is felvehető |
| `ssdp`, `zigbee` | a sémában fenntartva; mielőtt építenél rájuk, kérdezz |

**Párosítási lépések:** `confirm_device` (a meghajtó ellenőrzi, hogy az eszköz válaszol; az első lépés
`{"address", "ip"}`-t kap), `code` (az eszközön megjelenő kód), `credentials` (kulcs vagy jelszó, amely a vezérlőn
marad), `press_button` (gombnyomás az eszközön, a meghajtó vár), `choose_channels` (csatornánkénti nevek). A cím
alapján felvett meghajtó a `confirm_device`-ot használja.

**Fiók** (`"account"`): ha az eszköz csak a tulajdonosa fiókját engedi be, az első lépés
`PairStep("error", code="auth_failed")`-del felel, amíg nincs fiók. Ekkor a felvételi ablak elkéri a fiók
e-mail-címét (vagy felhasználónevét) és jelszavát, a meghajtó pedig a `data["key"]`-ben, később a rekord `key`
mezőjében kapja meg, `{"username": ..., "password": ...}` JSON-szövegként. A megváltozott jelszó az eszköz
beállításaiban cserélhető („Fiók cseréje”). A rekord azt a `key`-t tartja meg, amit a `done` lépés adata ad: az a
meghajtó, amelynek a fiók csak egyszer kell (az eszköz saját kulcsát kéri le vele a gyártó felhőjéből, pl. a
`midea`), azt a kulcsot adja vissza, és a jelszót sosem tárolja. A „Fiók cseréje” újra meghívja a
`pair_step("confirm_device", {"address", "ip", "key": <a fiók JSON-ja>})`-t, és a válasza kulcsát tárolja (ha nem ad,
magát a fiókot). A `setup`-ban különböztesd meg a kettőt (pl. a `midea` `read_key`-e).
Ha a gyártó felhője az első belépéskor kódot küld e-mailben (pl. `xiaomi`), a meghajtó
`PairStep("error", code="verify_code")`-dal felel; a felvételi ablak (és az eszköz beállításai) ekkor „Ellenőrző
kód” mezőt mutat, és a kódot egyszer, a fiók JSON-jában küldi (`{"username", "password", "code"}`); sosem tároljuk.
Az eszköz beállításainak „Kijelentkezés” gombja a vezérlőn a meghajtó minden azonos felhasználónevű eszközétől
elveszi a fiókot (a `key`-jük kiürül; a megerősítés felsorolja őket), és meghívja a meghajtó
`forget_account(username, device_ids)`-ét (a felhasználónév kisbetűsen): dobja el a fiók belépését és amit a fiók
ezekről az eszközökről mondott (pl. a `xiaomi` felhős azonosítóit és tokenjeit). A vezérlő akkor is hívja, amikor a
fiók utolsó eszközét törlik onnan. Az alaposztályban nem csinál semmit. Ha a fiókot az egyiken újra megadják (vagy
új jelszót adnak), a vezérlő ott kipróbálja, és a vele együtt kiléptetett (meg a régi jelszóval ugyanazon a fiókon
levő) többi eszköznek is megadja.
A `captcha_needed` és a `not_in_account` az ilyen felhő másik két elutasítását jelzi. Az elutasítás adataiban a
felhasználónak szóló jelzés is lehet: `{"hint": {"sent_to": "ca****@example.com"}}` (hova ment a kód, legfeljebb 80
karakter) vagy `{"hint": {"captcha": "data:image/...;base64,..."}}` (a captcha képe); a felvételi ablak megmutatja, a
captcha szövege pedig ugyanúgy jön vissza, mint a kód (`"captcha"` a fiók JSON-jában). Amit a következő próba kér (a
gyártó sütijei), azt a meghajtó maga tartja meg; a jelzést a vezérlő ellenőrzi (`controller/real_common.py`
`clean_hint`).
A gyártó felhőjéhez HTTPS-en a `drivers/_core/tls.public_context()` kell (ellenőrzött tanúsítvány; ha a Mac Pythonjának
nincs saját tanúsítványlistája, a Mac gyökértanúsítványaival), sosem a Python puszta alapértelmezése.

**Több lencsés kamera** (pl. kétlencsés): minden lencse egy `camera` képesség a saját csatornáján. A kamerakapu, a
felvételek, az előtöltés és a felvételi mód a kamera kulcsával mennek,
`drivers/_core/camera.camera_key(device_id, channel)`: az 1. csatornánál az eszköz azonosítója, a többinél
`"<eszköz>~<csatorna>"`. A meghajtó `stream_source`-a és `snapshot`-ja ehhez `channel=`-t kap (amelyiknek nincs,
annak egy lencséje van).

**A kamera hangszórója („Beszéd”)**: a böngésző 8 kHz-es mu-law-t küld; a meghajtó talkere a kamerának **azt
küldi, amit a kamera maga is küld**: ugyanazt a kodeket, mintavételt és csomaghosszt, a kamera saját hangjából
kiolvasva (a kodekazonosítója, a flagjei, egy Opus-csomag TOC-bájtja), nem a böngésző formátumát és nem azt, amit
egy másik projekt küld. A kamera hibajelzés nélkül elnyelheti a rossz formátumot, és néma marad: egy Xiaomi CW100
a 8 kHz-es, 20 ms-os Opusra így tett, a 16 kHz-es, 40 ms-os csomagokban jövő CELT-et pedig lejátszotta, ahogy maga
is küldi (`drivers/xiaomi/NOTES.hu.md`). Ezért:

- a talker nyitáskor naplózza a választott formátumot, és hogy a kamera visszaigazolta-e a hangszórót (a hiányzó
  visszaigazolás nyom: a Xiaomié megvolt, csak váratlan bájtsorrendben);
- a mock a valódi kamera formátumában küld hangot, és egységteszt ellenőrzi a talker csomagjait (kodek, hossz,
  Opusnál a TOC);
- valódi kamerán előbb csenddel (hang nélkül) ellenőrizzük a formátumot és a visszaigazolást; azt, hogy „a beszéd
  működik”, csak akkor mondjuk ki, ha valaki a kameránál hallotta (az élőkép nem biztos, hogy visszahozza a kamera
  hangját).

**A kamera felvételei** a vezérlő kamerakapujáé (`drivers/_core/streams.py`), nem a meghajtóé: a meghajtó csak a
videót adja. A szimulált kamera (minden lencséje) magától kap „Bemutató felvételek” gombot a „Szimuláció” listájában:
a mockja saját videójából kitalált felvételeket az elmúlt órákból, az idővonal és az eseménylista kipróbálásához (az
e2e ezzel nézi a több lencsés kamerát).

**A kamera eseményei** indítják az eseményklipjeit: a meghajtó a `camera_streams.event(key, "motion,person",
at=<mikor történt>)` hívással jelzi őket. A későn érkező eseményt (a gyártó felhőjéből, másodpercekkel utána) a saját
idejével (`at`) jelzi, és a kamera visszatekintését egyszer meghosszabbítja (`camera_streams.set_lookback(key)`): a klip
így is az esemény előtt kezdődik. Ha a kamera felismeri az embert (az `event` elemében ott a `person`), a `camera`
állapotában `recording_trigger` is van ("any" vagy "person"): "person"-nál a kamerakapu csak azt az eseményt rögzíti,
amelyben ott a `person`.
Az eseményklip addig tart, amíg a kép mozog (a kamerakapu maga veti össze a kulcsképeket, `drivers/_core/motion.py`):
a meghajtó csak az esemény kezdetét jelzi.

**A kamera hangja:** a meghajtó saját olvasója (`{"reader"}`), ha van hangja, `sound = True`-t mond; a kamerakapu
ekkor beállítja az `on_audio(codec, payload, rate)` hívását (codec "PCMA", "PCMU", "OPUS" vagy "PCM", rate 8000 vagy
16000), és AAC-ként a kép mellé teszi az élőképen (`drivers/_core/audio.py`).

## models.json

```json
{
  "templates": {"plug": [{"channel": 1, "capabilities": [{"type": "switch", "device_class": "outlet"}]}]},
  "models": [
    {"match": {"model": "P1*"}, "name": "Acme P1 smart plug", "uses": "plug"},
    {"match": {"model": "P2"}, "name": "Acme P2 smart plug (energy monitoring)",
     "channels": [{"channel": 1, "capabilities": [
       {"type": "switch", "device_class": "outlet"},
       {"type": "power_meter"},
       {"type": "binary", "category": "config", "label": "LED indicator", "access": ["read", "write"]},
       {"type": "sensor:signal", "category": "diagnostic"}]}],
     "difficulty": {"level": "easy", "note": "Found on the network; one click."},
     "report_interval": 600,
     "quirks": [{"id": "slow_reply", "firmware": "<1.4", "description": "Answers after 3 s."}]}
  ]
}
```

| Modellkulcs | Érték |
|---|---|
| `match` | nem üres objektum: ami a modellt azonosítja (a meghajtód `model_for`-ja olvassa; a sima szöveges értékei egy szimulált eszköz rekordjába is átkerülnek) |
| `name` | angolul, egyedi, legfeljebb 120 karakter. Az e2e, az állapottábla és a `record["product"]` ezt használja |
| `channels` vagy `uses` | a modell saját csatornái, vagy egy sablon neve (pontosan az egyik) |
| `setup` | angolul, legfeljebb 600 karakter: mi a teendő a modell felvételekor (a magyarja a strings `setup`-jában) |
| `difficulty` | erre a modellre felülírja a manifestét |
| `report_interval` | a jelentések közti idő másodpercben, 10–604800 (alapból 600): egy érzékelő csempéje mutatja, ha késik |
| `quirks` | ismert hibák: `{"id", "firmware": "<1.4" vagy ">=1.2,<1.5", "assumed", "description"}`; a kód a `self.quirk(model, "id", firmware)`-val kérdez |

**Egy csatorna:** `{"channel": n, "capabilities": [...], "label": "angol felirat"}`. A számok 1-től indulnak,
egyediek és állandók. Az utolsó felsorolt csatorna minden további, az eszköz által jelentett csatornát is jelent
(egy szalag, amelynek a hosszát az eszköz mondja meg). Egy változó részekből álló központ (adatgyűjtő egy vagy több inverterrel, akkuval vagy anélkül) részfajtánként egy csatornát sorol fel; a meghajtó kihagyja azoknak a részeknek a csatornáit, amelyek az eszközből hiányoznak, minden további részhez megismétli az utolsót (utána következő számokkal), és ezeket mintás felirattal látja el, amelynek magyarja a strings `labels`-ben van (pl. `"Input {n}"` → `"Bemenet {n}"`; lásd `drivers/fronius/driver.py` `_layout`). A parancsai ugyanebből az elrendezésből keresik meg a leírást. A `label` a meghajtó saját szava a csatornára (gépi azonosító is lehet, pl. `switch:0`).
A csatorna fejléce a teljes nézetben a `name` (a felhasználóé, a rekord `channel_names`-e, különben a meghajtóé);
különben a label, ha az a meghajtó saját szava (a strings `labels`-ben vagy `channels`-ben van, pl. egy mérő „Gas
meter” → „Gázóra”); különben „N. csatorna”. A csempe sorai csak a `name`-et mutatják, ezért egy olvasható labelű
meghajtó névként is adja őket: `name=names.get(str(index)) or (label if index != 1 else None)`. Az 1. csatornának
ne adj saját nevet: a csempe az 1. csatorna nevét mutatja az eszköz neve helyett.

**Egy képességbejegyzés:** `type` (a katalógusból), és opcionálisan `instance` (2, 3… egy csatornán ugyanabból a
típusból a másodikhoz), `device_class`, `category` (`main` a csempén; `config` a beállításoknak, `diagnostic` a
diagnosztikának, mindkettő a teljes nézetben), `assumed` (az eszköz nem jelenti vissza ezt az állapotot) és
`driver` (a saját leképezésed, pl. egy adatpont száma; a központ nem látja). Minden más kulcs a képesség
**opciója** (lent), kivéve hármat, amellyel egy meghajtó eszközönként állítja össze a képességet az eszköz saját
térképéből (`tuya`: a Tuya-felhő kulccsal együtt adott DP-térképe): `needs` (ami nélkül kimarad), `spec_options` (az
eszköz saját értékeiből álló opció, pl. `{"modes": "mode"}`: a szavai mely üzemmódokat jelentik) és `spec_range` (egy
szám tartománya és lépése az eszköz specifikációjából).

## A képességkatalógus

A `drivers/_core/catalog.json` a képességek egyetlen forrása. A `*` írható tulajdonságot jelöl. Az opciókat a
models.json képességbejegyzésében kell megadni.

| Típus | Eszközosztályok | Tulajdonságok | Műveletek | Opciók |
|---|---|---|---|---|
| `switch` | outlet, light, fan, heater, generic | on* | | |
| `light` | | on*, brightness*, color_mode, white*, color*, color_temp*, effect*, effect_speed*, background_color* | | color_modes, effects, background |
| `media` | tv, speaker, receiver, display, group, generic | on*, volume*, muted*, app, source, playback, title, artist, album, image, position, duration | key, launch, play, pause, stop, next, previous, seek, play_media, press, text, open, channel | apps, keys, supported |
| `power_meter` | | power, energy, voltage, current, power_factor, frequency, returned_energy, apparent_power | | |
| `climate` | | on*, mode*, target_temperature*, current_temperature, fan_mode*, swing_mode*, swing_horizontal_mode*, preset_mode*, display_light*, quiet*, fresh_air*, xfan*, ionizer* | | modes, fan_modes, min, max, step, swing_modes, swing_horizontal_modes, preset_modes |
| `cover` | shutter, blind, curtain, garage, gate | position*, state, tilt* | open, close, stop | |
| `event` | | event, count, at | | events, label |
| `sensor:<fajta>` | | value | | |
| `appliance` | washer, dryer, dishwasher, oven, generic | state, program, remaining | start, pause | |
| `vacuum` | | activity, fan_speed*, mode*, error | start, pause, stop, return_home, clean_spot, locate | fan_speeds, modes, supported, note |
| `camera` | camera, doorbell, generic | on*, state, privacy*, motion_detection*, recording*, last_event_at, rotation*, mirror*, preload* | snapshot, snapshot_at, record, refresh, wake, sleep, save_clips | supported, streams, mode, events, note |
| `ptz` | | preset, pan, tilt, zoom, patrol*, tracking* | move, stop, home, goto_preset, save_preset, delete_preset, calibrate | supported, presets, preset_titles, steps (egy nyíl relatív lépése: `{"pan", "tilt"}`, 0–1) |
| `swing` | | on*, moving*, pattern*, speed*, sound*, track*, volume*, timer*, stopping, auto_off | | patterns, tracks |
| `binary` | | value (bool) | | általános opciók |
| `number` | | value (szám) | | általános opciók |
| `enum` | | value | | általános opciók, values, titles |
| `text` | | value (szöveg) | | általános opciók |
| `button` | | | press | általános opciók, confirm, installer |

**Érzékelőfajták** (`sensor:<fajta>`, csak olvasható): temperature, humidity, pressure, illuminance, co2,
wind_speed, wind_direction, rainfall, wind_gust, precipitation, irradiance, uv_index, soil_moisture, pm25, pm10,
lightning_distance, lightning_count, leak, battery_low, battery, signal, motion, occupancy, contact, smoke, voltage, uptime,
percent, gas, gas_concentration, valve_position. Mindegyiknek saját típusa és mértékegysége van a katalógusban.

**AI-szintek.** A katalógusban minden képességnek van `"ai"` bejegyzése: mit tehet vele alapból egy AI (egy
felhasználó saját AI-ja, AI-tokennel) – `read`, `write`, ahol más, `off` (kikapcsolás, megállítás, zárás), kameránál `picture` (a képe),
mindegyik `allow`, `confirm` (a felhasználó hagyja jóvá a Perecix Home-ban) vagy `deny`, egy `reason` szóval;
eszközosztályonként a `classes` alatt. A meghajtó egy képességnél a models.json `"ai"` opciójával írja felül, ha az
eszköze különleges, pl. egy gázszelep: `"ai": {"write": "deny", "off": "allow", "reason": "safety"}` (elzárni
szabad, kinyitni nem). Az admin később eszközönként állítja (`server/ai_policy.py`); a központ kikényszeríti.

**Általános opciók** (`binary`, `number`, `enum`, `text`, `button`): `label` (angolul, legfeljebb 80 karakter; a
magyarja a strings `labels`-ében), `access` (alapból `["read"]`; a `["read", "write"]` állíthatóvá teszi), `min`,
`max`, `step`, `unit` (számnál), `live` (csúszka húzása közben is megy), `tile` (true: config kategóriában is a
csempén látszik), `values` és `titles` (egy enum értékei és angol címeik; egy cím magyarja a strings `labels`-ében, az angol szövegével, a cím nélküli értéké a `values`-ában),
`confirm` (a gomb megnyomás előtt kérdez, pl. újraindításnál; a megnyomás `{"action": "press", "args": {}}` alakban jut
az `execute`-hoz, és a képesség `driver` része, pl. `{"action": "sync_clock"}`, mondja meg a meghajtónak, melyik gomb volt),
`installer` (telepítői beállítás: hálózati védelmi határ, az akku töltőfeszültségei, egy panel alaphelyzetbe állítása.
Mindenki látja, a teljes nézet végén a saját „Telepítői beállítások” paneljén, figyelmeztetéssel; csak admin
módosíthatja, az új értéket megnevező kérdés után; a szerver mástól elutasítja, kézzel, automatizmusban és jelenetben
is), `time` (egy `text`, ami napszak, `HH:MM`: a felületen időmező, és a katalógus más alakot elutasít), `group` (a teljes nézet panelje, amelyben a beállítás vagy gomb látszik, pl. „Motion
detection”: a sok beállítású eszköz néhány megnevezett panelen mutatja őket, egy panelbe tett mért érték annak sora, amíg van
értéke; a magyarja a strings `labels`-ében). Egy `button` megmondhatja, megnyomható-e most (`available` állapot, pl. a
memóriakártya formázása kártya nélkül: szürke). A legtöbb
eszközbeállítás így írható le: LED be/ki,
gyerekzár, áramszünet utáni állapot, visszaszámláló, hangerő.

**Forgatás** (`ptz`): a `supported` mondja meg, mit tud a kamera: `relative`, `continuous`, `absolute` (a mozgatás
módjai), `pan` (balra-jobbra fordul), `tilt` (fel-le), `zoom`, `presets`, `home`. A csak vízszintesen forduló kamera
`tilt` nélkül sorolja a `pan`-t (csak azok a nyilak látszanak); amelyik egyiket sem sorolja, mindkét irányba fordul.
Egy `camera` mellett, ugyanazon a csatornán, a nyilak a teljes nézet képén vannak, a mentett pozíciók alatta.

**Események** (egy gomb az eszközön): `{"type": "event", "events": ["single_push", "double_push", "long_push"],
"label": "Button"}`. Használd a közös eseményneveket (`single_push`, `double_push`, `triple_push`, `long_push`,
`rotate_left`, `rotate_right`…). Automatizmus indulhat róluk.

## strings.hu.json

| Kulcs | Érték |
|---|---|
| `name` | kötelező: az eszközfajta magyarul (pl. `"Aljzat"`) |
| `title`, `description` | a manifest `name`-je és `description`-je magyarul |
| `models` | `{angol modellnév: magyar név}` |
| `labels` | `{angol felirat: magyar}`: csatornafeliratok, képességfeliratok, a nehézségi megjegyzések, a kód szövegei, az enum-címek (`"Medium": "Közepes"`); a `{n}` helyőrző (`"Outlet {n}": "Aljzat {n}"`) |
| `values` | `{érték: magyar}`: a cím nélküli enum-értékek (a cím előrébb való), események, effektek |
| `errors` | kötelező, az `unreachable`-lel: `{hibakód: magyar}`, ugyanazok a kódok, mint a manifest `errors`-ában |
| `pairing` | `{párosítási lépés: magyar utasítás}` |
| `setup` | `{angol modellnév: magyar beállítási szöveg}` |
| `account` | a gyártói fiók magyarul (pl. `"TP-Link-fiók"`) |
| `effects`, `apps` | régebbiek, még olvassuk: mint a `values` |

## A meghajtó Python-interfésze

**`Driver`** (`drivers/_core/driver.py`): állítsd be: `FOLDER = os.path.dirname(os.path.abspath(__file__))`. Az
alaposztály betölti és ellenőrzi a manifestet és a modelleket (`self.manifest`, `self.models`, `self.id`).

| Metódus | Kötelező | Mi |
|---|---|---|
| `setup(device)` | igen | a kapcsolat egy tárolt eszközrekordhoz (eszközazonosítónként egyet tarts) |
| `read_state(device)` | igen | → `DeviceModel`; a vezérlő nagyjából 5 s-onként hívja; hibánál `online=False, problem=<kód>` |
| `execute(device, address, command)` | igen | `{"set": {...}}` vagy `{"action": név, "args": {...}}` → az új értékek; `"remember": {név: érték}`-kel a vezérlő megőrzi a meghajtó saját beállításait az eszközről (lent). A katalógusban `"optional"` jelű műveleti argumentumot (egy később hozzáadottat, pl. a `media.play_media` `image`-ét) a hívó elhagyhatja; a meghajtó akkor is megtalálja az `args`-ban, üresen (szövegnél `""`) |
| `live_write(device, address, value)` | nem | egy `live` tulajdonság értéke azonnal, válasz nélkül |
| `prepare(device)` | nem | a felhasználó mindjárt vezérli: egy lassú kapcsolat most nyíljon meg |
| `discover(match)` | nem | egy felfedezési találat → jelölt a felvételi listába, vagy None |
| `pair_step(step, data)` | felvételhez igen | → `PairStep("next", step=..., data=...)`, `PairStep("done", data={"model", "key", ...})` vagy `PairStep("error", code=...)` |
| `forget(device_id)` | nem | az eszköz kapcsolatának eldobása (alapból bezárja a `self._links[device_id]`-t) |
| `diagnostics(device)` | igen | egy szótár, titkok nélkül |
| `snapshot`, `event_pictures`, `event_picture` | kameráknál | egy kép és a megőrzött eseményképek |
| `stream_source(device, channel=1)` | videós kameráknál | honnan olvassa a kamerakapu: `{"url", "username", "password"}` (RTSP), vagy a meghajtó saját protokolljához `{"reader": make(on_frame)}` és `{"talker": make()}` (lásd `drivers/_core/streams.py`) |
| `quirk(model, id, firmware)` | segéd | érvényes-e egy models.json-beli furcsaság |

A konstruktor `connection_factory`-t kap (a tesztek és a szimulátor ezen adják át a mock-kapcsolatot). Ezt a
paramétert tartsd meg: a `registry.load(driver_id, connection_factory=..., log=...)` hívja.

**`Connection`**: `connect()`, `close()` (kétszer is hívható), `available` (property), `on_change(callback)`,
`notify(state)`, meg a saját metódusaid (általában `request(message)`).

**Az eszközrekord** (a fenti `device`), ahogy a vezérlő tárolja: `id` (`d-` + 12 hexa számjegy), `name`, `driver`,
`address` (amit a felhasználó beírt, vagy amit a felfedezés talált), `ip`, `key` (a titok, vagy `""`), `product` (a
models.json modellneve), `kind`, `protected`, `extra`, és `channel_names`, ha a felhasználó elnevezte a
csatornákat. Egy beküldött meghajtónál (minden `drivers/<id>/`, amit nem kézzel kötöttünk be) a felvételből csak a
`key`, az `address`, az `ip` és a `product` jön: az `extra` üres marad, így amit a meghajtónak meg kell jegyeznie (egy
egységazonosító, egy protokollverzió), az a `key`-be kerül, ami legfeljebb 200 karakter. Egy cím legfeljebb 128 karakter: betűvel vagy számjeggyel kezdődik,
utána betűk, számjegyek és `_ . : [ ] -` (`registry.ADDRESS`; nincs benne `#`, `/` vagy szóköz), vagy egy Modbus-link
címe (`registry.MODBUS_ADDRESS`: `modbus://gép:port`, `rtu://gép:port` vagy `serial:/dev/<port>`, `?unit=` és `?baud=`
résszel; ezekhez a `drivers/_core/modbus.py` a közös link, Modbus TCP, RTU TCP-n át és soros port, csomag nélkül), így egy gép a
portjával belefér, de minden más (egy adatgyűjtő sorozatszáma, egy egységazonosító) a `key`-be kerül, vagy a
manifest `account`-jával (`account_login: "key"`) nem kötelező mezőként kérdezhető. A cím alapján felvett
eszköz a `done` lépésben megnevezett modellt kapja; a felfedezett is, ha az a models.json egyik modellje (a párosítás
kiolvassa, amit a felfedezés nem tudhat, pl. egy inverter családját), különben a `discover()` jelöltjének
`"product"`-ját.
A rekord `kind`-ja a meghajtóé, a models.json első modelljéből (`registry.kind_of`); a felület minden eszköz nézetét
a képességeiből választja, így egy többféle modellű meghajtó (klíma és párátlanító) is mindegyiket a sajátjaként
mutatja. Egy meghajtó, amelynek nincs kapcsoló, lámpa, klíma vagy média képessége, `sensor` (csak érzékelők) vagy
`device` (egy mérő, egy nyomkövető) fajtájú; mindkettő elfogadott.

**A meghajtó saját beállításai egy eszközről** (amit maga az eszköz nem tud, pl. egy akku névleges feszültsége a
ciklusszámhoz): az `execute` válasza `{"value": ..., "remember": {"battery_nominal_voltage": 51.2}}`, a vezérlő a
rekordban őrzi (legfeljebb 16-ot, mindegyik egy rövid kisbetűs név számmal, igaz/hamis értékkel vagy legfeljebb 200
karakteres szöveggel), és minden későbbi rekordban átadja, újraindítás után is; a rekord saját mezőit soha nem írja
felül. Egy ilyen beállítás olyan képesség, amelynek `driver` része `"store"`-t mond (ld. `drivers/deye`).

**Táblákból készült models.json:** egy több száz regiszteres meghajtó egy Python-táblában tarthatja őket, és abból
készítheti a models.json-t (`drivers/deye/registers.py` és `models_build.py`, `python -m drivers.deye models`); egy
már kiadott képesség megtartja a példányszámát (a csatornája, típusa és `driver` része alapján találja meg), és egy
teszt ellenőrzi, hogy a fájl naprakész.

**A vezérlőtől messze lévő Bluetooth-eszköz:** egy ESPHome Bluetooth-proxy (`drivers/esphome_proxy`) éri el. A
`drivers/_core/ble_proxy.py` tartja nyilván a csatlakozott proxykat: a `route(cím)` megmondja, melyik hallotta
mostanában azt a címet (vagy None), a `ProxyBleClient(link, cím)` pedig a bleak BleakClient-jének azokat a hívásait
adja, amelyeket egy meghajtó használ (connect, services, write_gatt_char, start_notify, stop_notify, disconnect). Egy
Bluetooth-meghajtó előbb a `route`-ot kérdezi, és ha az ad proxyt, rajta át kapcsolódik (ld.
`drivers/triones/connection.py`); amit a proxyk hallanak, az magától a közös felderítésbe kerül.

**`DeviceModel`** (`drivers/_core/model.py`): `id`, `driver`, `channels` (`Channel`-lista), `model`, `firmware`,
`online`, `problem` (hibakód), `reported_at` (egy alvó eszköz utolsó ébredése, epoch másodperc), valamint `queued`,
`reported`, `reports` alvó vagy felhős eszközöknél. **`Channel`**: `index`, `capabilities`, `name`, `room`,
`label`. **`CapabilityInstance`**: `type`, `instance`, `device_class`, `category`, `assumed`, `options`, `state`
(tulajdonság → érték, semmi más).

**`Address`**: `device`, `channel`, `capability`, `instance`, `property`.

**Hibák:** `DriverError(kód, részlet)` (`drivers/_core/errors.py`). A kódok: `unreachable`, `auth_failed`,
`not_paired`, `busy`, `unsupported`, `invalid_value`, `timeout`, `protocol_error`, `wrong_key`, a gyártói fióknál
pedig `verify_code`, `captcha_needed`, `not_in_account`. A felület a meghajtó adott
kódhoz tartozó szövegét mutatja (a manifest `errors`-a angolul, a strings `errors`-a magyarul). A `részlet` csak a
naplóba megy.

**A mock** (`drivers/_core/mock.py`): pontosan egy `MockDevice`-alosztály a `respond(request)`-tel, és
opcionálisan `for_record(record)` (classmethod), `record_fields()`, `simulations()`, `simulate(action)`,
`pairing_hints()` és `report(state)` (változás küldése). Legfeljebb egy mock-kapcsolat,
`Mock<ValódiKapcsolatNeve>(target, device)`. A `MockConnection(device, latency=0, offline=False, fail_every=0)` egy
csak kérést küldő meghajtót szolgál ki, és lassúvá, elérhetetlenné vagy akadozóvá tehető. A `sample_state(item)`
egy képességhez hihető állapotot ad. Egy **magától küldő** eszköz (egy mérő másodpercenkénti telegramja, egy soros
vonal) is ebbe illik: a valódi kapcsolat egy olvasószálat futtat, amely a legutóbbi üzenetet tartja meg, és a
`request()` azt adja vissza, így a meghajtó csak kérdez, a mockot pedig a sima `MockConnection` szolgálja ki (a
böngészőben nincs szál). Egy titkosított eszköz kulcsa, amit a felhasználó ad meg, `account_login: "key"`-es
`account`; a mock `pairing_hints()`-e a szimulált felvételi ablaknak `{"account_password": kulcs}`-ot ad, a
`record_fields()`-e pedig a közvetlenül felvett szimulált eszköz rekordjának `key`-ét.

## Minőségi szintek

| Szint | Feltétel |
|---|---|
| `draft` | protokoll a leírásból, a mockos tesztek zöldek, valódi eszközön nem futott (a felület kísérletinek jelöli) |
| `bronze` | az alapképesség működik valódi eszközön; van NOTES.md és valódi fixture |
| `silver` | kapcsolatvesztés után magától helyreáll, minden hibakód lefedett, van diagnosztika, nincs kézi lépés a vezérlőn |
| `gold` | felfedezés, teljes párosítás, élő vezérlés, ahol van értelme, és minden ismert modell a táblában |

## Nehézség

| Szint | Jelentése | Példa |
|---|---|---|
| `easy` | magától megtalálja; egy kattintás, egy gombnyomás vagy egy kód a képernyőn | Shelly, Hue, Android TV |
| `medium` | kell valami a felhasználótól (kulcs, IP-cím, a gyártói fiók) | Tuya (helyi kulcs), Ecowitt (IP-cím) |
| `hard` | technikai tudás, fejlesztői fiók, párosítási csapdák | egy robotporszívó, amelyhez felhős kulcs kell |
