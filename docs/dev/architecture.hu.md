# Architektúra

[English version](architecture.md)

Áttekintés fejlesztőknek: a részek, egy parancs és egy állapot útja, hol a helye egy meghajtónak, és hol van a kód.
A hosszabb magyar leírás a [docs/architecture.hu.md](../architecture.hu.md)-ben van (részben régebbi).

## A részek

A Perecix Home otthonvezérlő, amely a felhasználó saját gépein fut (PC, Mac, Raspberry Pi). Helyben működik, felhő és
előfizetés nélkül.

- **Vezérlő** (`edge.py`, a kód a `controller/`-ben): egy otthonban fut, és a meghajtókon át kezeli az otthon
  eszközeit. Minden telepített gép vezérlő, és mind egyenrangú.
- **Központ** (`central.py`, a kód a `server/`-ben): a webes felület és a HTTP API-ja, a felhasználók és a
  jogosultságok, a jelenetek és az automatizmusok, a nyilvános API v1. A központ **szerep**, nem gép: egy vezérlő
  viszi, és ha az kiesik, egy másik átveszi (`controller/node.py`, `controller/cluster.py`). Az adat egy
  SQLite-fájl, amely a tartalék vezérlőkre is átmásolódik.
- **Relay** (`relay.py`): távoli elérés az otthonon kívülről, portnyitás nélkül. A titkosított kapcsolatokat a
  szervernevük (SNI) szerint továbbítja.
- **Webes felület** (`central/`, `shared/ui/`, `packages/`): React + MUI + TypeScript, Vite-tal a `central/dist`-be
  buildelve, a központ szolgálja ki. Angolul és magyarul is megvan.
- **Dev Tool** (`devtool/`): webes alkalmazás a meghajtók hozzájárulóinak. Egy meghajtómappát a böngésző
  Pythonjában (Pyodide) futtat a mockján, szerkesztője van egy új meghajtóhoz, és lefuttatja az Ellenőrzést.
- **Meghajtók** (`drivers/`): eszközcsaládonként egy mappa, szabványos felépítésben; a `drivers/_core/` a közös
  alap (katalógus, modell, mock, felfedezés, sémaellenőrzés).

Minden kapcsolat kifelé épül: a vezérlők WebSocketen kapcsolódnak a központhoz (tokennel; gépek között TLS-sel), a
központ pedig a relayekhez. A más gépen futó vezérlőket kóddal párosítjuk, és telepítő teszi fel őket. **Maguktól
frissülnek** a központ verziójára (`controller/updater.py`, `server/updates.py`), ezért emel minden kódot érintő
commit `VERSION`-t. Amit telepítenek, a készítő aláírásához köthető ([releases.hu.md](releases.hu.md)).

## Egy parancs és egy állapot

```text
böngésző ──HTTP──▶ központ (server/routes/devices.py) ──sor──▶ WebSocket ──▶ vezérlő (RealDevices)
                                                                             │
                   katalógus-ellenőrzés (központ, aztán vezérlő)  ◀──────────┤
                                                                             ▼
                                                    DriverHost ─▶ AMeghajtód.execute() ─▶ kapcsolat ─▶ eszköz

állapot:  a vezérlő nagyjából 5 s-onként hívja: AMeghajtód.read_state() (push-meghajtó a tárolt állapotot adja)
          ─▶ heartbeat (2 s-onként, és változáskor azonnal) ─▶ központ ─▶ /browser WebSocket ─▶ a felület
```

- Egy parancs `{address, set: {...}}` vagy `{address, action, args}`. A cím: eszköz + csatorna + képesség +
  példány. A központ csak sorba állítja; akkor kész, ha a vezérlő visszaigazolja. 10 másodperc után lejár.
- Egy élő érték (húzott csúszka) külön úton megy: `live_write()`, a legújabb nyer, nincs válasz.
- A központ és a böngészők csak a **képességmodellt** (`DeviceModel`) látják: csatornák katalógusképességekkel és
  az állapotukkal. Semmi meghajtóspecifikus nem lépi át a vezérlő határát, ezért a felület, az automatizmusok és az
  API v1 egy új meghajtóval változtatás nélkül működik.

## Hol a helye egy meghajtónak

- **Betöltés:** `drivers/_core/registry.py`. A beépített meghajtók a `registry.BUILTIN`-ben vannak. Minden más
  `drivers/<id>/`, amelynek érvényes `manifest.json`-ja és `models.json`-ja van, **hozzájárult meghajtó**: a
  lemezen megtalálja, betölti, és az első modellje alapján eszközfajtát ad neki (`kind_of`). A be nem töltődő mappát
  kihagyja és naplózza; a vezérlő megy tovább.
- **Felvétel:** egy hozzájárult meghajtó eszközét a manifest felfedezési szabályai találják meg, vagy a felhasználó
  beírja a címét („Hozzáadás cím alapján”). Az első párosítási lépés `{"address", "ip"}`-t kap. A kód a
  `controller/real_adding.py`-ban van.
- **Szimuláció:** a `controller/simulated_devices.py` bármely meghajtó bármely modelljét szimulált eszközzé teszi a
  saját mockján (`registry.mock_parts`). Így működnek az e2e tesztek, a bemutatók és a fejlesztés hardver nélkül.
- **Szállítás:** a központ minden manifesttel bíró `drivers/*/` mappát elküld a vezérlőknek (`server/pairing.py`,
  `driver_files`). Minden más fájl, amely a vezérlőnek kell, a `pairing.APP_FILES`-ban van.
- **Függőségek:** a vezérlő csomagot csak a telepítővel vagy az automatikus frissítéssel kap
  (`requirements-controller.txt`, és a `devtool/python/build_runtime.py` által készített runtime-csomagok; ez
  bármelyik gépen bármelyik gépfajtára épít: macOS, Windows). A vezérlőgépen soha nincs kézi lépés. Mac, Pi vagy
  Linux az `install.sh`-sal települ, Windowsos PC az `install.ps1`-gyel (PowerShell, rendszergazdai jog nélkül, egy
  bejelentkezéskor induló feladat futtatja a `run.ps1`-et).
- **Felület:** a képességnézetek (`shared/ui/src/capabilities/`) bármely eszközt a képességeiből rajzolnak meg. A
  fő képességek a csempére kerülnek; a `config` és a `diagnostic` a teljes nézetbe. Egy meghajtó magyar szövegei a
  `strings.hu.json`-jából jönnek (a felület buildjekor olvassa be).
- **Automatizmusok és API:** a `server/automation_features.py` a képességmodellből vezeti le, mit tud egy eszköz a
  jelenetekben és az automatizmusokban. Az API v1 (`server/api_v1.py`, OpenAPI a `server/openapi.py`-ban)
  ugyanezeket a képességeket teszi elérhetővé.

## Hol van a kód

| Útvonal | Mi |
|---|---|
| `central.py` | a központ: statikus felület, WebSocketek (`/edge`, `/browser`), parancssor, munkamenetek, másolat, mentés |
| `server/routes/` | a felület HTTP API-ja témánként (`account`, `admin`, `devices`, `camera`, `home`), minden útvonal a hozzáférésével |
| `server/api_v1.py`, `server/openapi.py` | a nyilvános API v1 és az OpenAPI-leírása |
| `server/assist/` | az asszisztens: mondatminták (`sentences/hu.yaml`, `en.yaml`), magyar szóalakok, a motor |
| `server/ai_policy.py`, `server/ai_guard.py` | mit tehet egy AI az egyes funkciókkal; a kapu jóváhagyásai, korlátai, vészleállítója |
| `server/accounts.py` | felhasználók, szerepek, hozzáférés, értesítések |
| `server/automations.py` (+ `automation_*.py`) | jelenetek, automatizmusok, riasztások |
| `server/pairing.py`, `server/updates.py` | vezérlőpárosítás és telepítő, `APP_FILES`, frissítések |
| `edge.py` | a vezérlő programja (a telepített vezérlők a kiadási mappájukból indítják; a gyökérben marad) |
| `controller/real_devices.py` (+ `real_*.py`) | a vezérlő eszközei: betöltés, lekérdezés, parancsok, felvétel, kamerák, beállítások |
| `controller/simulated_devices.py` | szimulált eszközök a meghajtók mockjaiból |
| `controller/node.py`, `cluster.py` | a központ szerepe: szavazás, átvétel, másolat |
| `drivers/_core/` | katalógus, modell, meghajtó- és mock-alaposztályok, sémaellenőrzés, felfedezés, közös protokollsegédek |
| `drivers/<id>/` | egy meghajtó |
| `shared/ui/`, `central/`, `packages/` | a webes felület |
| `devtool/` | a Dev Tool (web) és a Pythonja (`devtool/python/`: váz, Ellenőrzés, szimulátor, állapottábla, sémák) |
| `tools/` | fejlesztői parancsok: `python -m tools.dev` (a dev-stack), `tools.new_driver`, `tools.setup_dev` |
| `tests/` | egységtesztek (`test_*.py`), az e2e tesztek (`e2e_smoke.py`, `e2e_devtool.py`), a gyorsteszt (`quick.py`) |
| `docs/` | dokumentumok; a `docs/dev/` a fejlesztőknek (angolul, magyar ikerpárral), a többi többnyire magyar |
| `data/` | a dev-stack adatai (nincs a gitben) |

## Az asszisztens

A `POST /api/v1/assist` egy mondatot kap (magyarul vagy angolul), és megmondja, mit értett és mit tett; a nyilvános
API része, így a webes munkamenet és a személyes token egyformán eléri. Nincs nyelvi modell: a mondatok hassil-minták
a `server/assist/sentences/<nyelv>.yaml` fájlokban (a két fájlban ugyanazok a szándékok és válaszkulcsok, ezt teszt
nézi), a nevek pedig a felhasználó saját állapotából jönnek (`vocabulary.py`): csatorna- és eszköznevek, a címkék
mint helyiségek, jelenetek, automatizmusok. Egy név magyar alakjait („a nappali lámpát”, „a konyhában”, „konyhai”)
a `hungarian.py` gyártja (szabályok és kivétellista). A motor (`engine.py`) hozzáteszi az elírástűrést, a gombos
visszakérdezést, az előző eszköz emlékezetét és a jogokat: minden parancsot ugyanazon az ellenőrzésen küld át, mint
a felület (`routes.devices.device_command`), védett eszközt soha nem kapcsol, olvasási tokennel csak kérdésekre
válaszol. Minden kiadott parancsa az eseménynaplóba kerül „asszisztens” forrással; amit a felhasználó beírt, az nem.

A `GET /api/v1/assist/suggestions/{language}` adja a gépelés közben felajánlott mondatokat és néhány példát,
ugyanabból a szókincsből (`examples.py`; teszt nézi, hogy az asszisztens mindet érti). Az admin a csatornának
beceneveket adhat a „Tagek és csatornák” ablakában (`aliases`, a tagek mellett tárolva); ezek ugyanolyan nevek, mint
a többi. A felület ablaka a `central/src/components/AssistantWidget.tsx` (kerek gomb a jobb alsó sarokban, telefonon
teljes képernyő; az előzmények a böngészőben maradnak).

A beszéd a böngészőé (`central/src/speech.ts`, `AssistantVoice.tsx`): a mikrofongomb egy mondatot ismer fel (Web
Speech API), és úgy küldi el, mintha begépelték volna, jelölve, hogy kimondták, és hol ismerte fel; a bizonytalant
(0,75 alatti biztonság) a szövegdobozba teszi ellenőrzésre, a böngésző többi tippjével. Hogy hol fut, azt a
böngészőtől kérdezi (`SpeechRecognition.available` a `processLocally`-val): a gépen, ha tudja (vagy a felismerője
letöltése után), a felhőben csak a felhasználó igenje után, abban a böngészőben (a Chrome Macen magyarul csak a
felhőben ismer fel), és felhőként ott, ahol a böngésző nem mondja meg (Safari). A válaszokat a böngésző hangjaival
olvassa fel, ha az ablak menüjében bekapcsolják (hangválasztó, a felhős hang jelölve). A szerver csak szöveget kap.

Új mondat: mindkét nyelvi fájlba, és egy eset a `tests/test_assist.py`-ba (a mondatkészlet).

## A felhasználó saját AI-ja

Az AI-token (`server/api_tokens.py`, `ai` hatókör: lejár; a varázsló egyértelmű figyelmeztetése után jön létre, külön ellenőrzés nélkül) az, amivel egy
felhasználó saját AI-ja (a Claude app kapcsolata, később egy AI-chat) a `/api/v1`-et eléri. Minden parancsa a
vezérlő előtt a központ kapuján megy át (`central.py`: `ai_command`, `ai_steps`): a funkció AI-szintje dönt
(`server/ai_policy.py`: a katalógus `"ai"`-ja, a meghajtó opciója, egy általános kimenetre rákötött eszköz, az
admin szava; védett eszköz soha nem `allow`) – elutasítva (403, a szabállyal és az eszköz oldalával), a felhasználó
jóváhagyására vár (202; `server/ai_guard.py`, a jóváhagyó kártya minden oldalon; csak a felhasználó hagyhatja jóvá,
a saját belépésével), vagy elmegy. Egy jelenet vagy automatizmus a legszigorúbb lépése szintjét kapja. A kapu tartja
a tokenenkénti korlátot, a vészleállítót (a felhasználóét, vagy az admin mindenkiét) és a naplót (`ai` fajta). Az AI
minden képesség szintjét megkapja, és egy olvasható állapotnak csak a katalógusban szereplő tulajdonságait; rekordmezőt
(cím, kulcs, fiók) soha. A felület saját végpontjai (köztük a `/api/ai/*`) nem fogadnak tokent, így az AI nem
írhatja át a saját szabályait és nem hagyhatja jóvá magát. A `tests/test_ai_access.py` egy szimulált AI-kliens egy
valódi központ ellen.

**MCP és a helyi híd.** A `POST /api/v1/mcp` (`server/mcp.py`) az otthon MCP-szerverként, csak AI-tokennek:
JSON-RPC 2.0 streamable HTTP-n, állapot nélkül (szerveroldali folyam nincs); eszközök (tools): az otthon, eszközök
(keresés, helyiség, lapozva), egy eszköz, egy funkció vezérlése, jelenetek, automatizmusok és egy jóváhagyásra váró
kérés állapota – mindegyik vékony hívás arra, amit az API már tud, így a fenti kapu érvényes. A Claude Desktop a
helyi hídon át éri el (`server/ai_bridge/`: Node.js-szkript csak a Node saját moduljaival, és a manifestje), amelyet
`.mcpb` bővítményként a `/api/ai/bridge.mcpb` ad, a központ címével kitöltve; a tokent a Claude Desktopba kell
beírni. Egy AI-kapcsolat szűkíthető: csak kérdezhet, és láthat-e kameraképet (a token `options`-a). A varázsló a
Beállítások → Saját AI alatt van. A `tests/test_mcp.py` egy MCP-kliens, közvetlenül és a hídon át.

**Javasolt jelenetek és automatizmusok.** Az AI új jelenetet vagy automatizmust, módosítást vagy törlést javasolhat
(`propose_scene`, `propose_automation`, `propose_deletion`; `central.py` `ai_propose`): a vázlatot (v1
eszközazonosítókkal) ugyanúgy ellenőrzi, mint a szerkesztő (`automations.check_scene`, `check_automation`), és az
AI-szintek szerint is, aztán mindig a felhasználó jóváhagyására vár (`ai_guard`, `scene_save`, `automation_save`,
`scene_delete`, `automation_delete` fajták; egy napig). A felhasználó a Jelenetek vagy az Automatizmusok oldalon, a
javaslatkártyákon menti el úgy, ahogy van, vagy szerkesztve (a szerkesztettet az elfogadás előtt ellenőrzi); a
mentett megőrzi az AI-kapcsolat nevét (`ai_source`). Az adminok minden AI-ra kikapcsolhatják a javaslatokat
(`ai_policy.options`, `/api/ai/options`).

**A telefonos út (OAuth a távoli elérésen át).** A telefonon és a weben futó Claude a csatlakozókat a saját
felhőjéből hívja, ezért az MCP-t a távoli elérés címén éri el (`https://<otthon>.<relay-domain>/api/v1/mcp`). A relay
a titkosított kapcsolatot csak továbbadja (csak a TLS szervernevét olvassa); a TLS a központon ér véget, így az
eszköznevek és a parancsok ott nem olvashatók. Az app OAuth 2.1-gyel lép be (`server/ai_oauth.py`): token nélküli
MCP-hívásra 401 jön, a `WWW-Authenticate` a `/.well-known/oauth-protected-resource/api/v1/mcp`-re mutat (RFC 9728),
a központ a saját engedélyező szervere (`/.well-known/oauth-authorization-server`, `/oauth/authorize`,
`/oauth/token`, `/oauth/register`). Csak ismert AI-appok visszatérési címét fogadja el (`KNOWN_APPS`: a Claude
visszahívási címe; helyi cím a felhasználó gépén futó programnak), dinamikus regisztrációval vagy a gyártó saját
oldalán lévő kliensleíróval (client ID metadata document); csak PKCE S256. A `/oauth/authorize` a kérést tíz percig
tartja, és a böngészőt az engedélyező oldalra küldi (`#/ai-access/<id>`): a belépett felhasználó látja az appot,
hová tér vissza és a jogokat (a varázsló választása az ajánlott), és engedélyezi vagy nem. Az egyszer használható kód
(öt perc) hozzáférési tokenre (egy óra) és megújító tokenre (30 nap, minden használatkor új; egy régi újra
használva megszünteti a kapcsolatot) cserélhető. Maga a kapcsolat egy AI-token (`options.via = "oauth"`): a többivel
együtt listázható és letiltható, a lejárata minden megújításkor kitolódik. A sikertelen próbálkozások címenként
korlátozottak. `tests/test_ai_oauth.py`.

**A saját AI a chatben.** Az asszisztens ablakában „AI” gomb van (`server/ai_chat.py`, `/api/ai/chat/*`): a
felhasználó saját API-kulcsa (a Claude Messages API, vagy egy OpenAI-kompatibilis: OpenAI, Gemini), vagy egy modell a
helyi hálón (Ollama, LM Studio); a központ hívja, sima HTTP-vel (SDK nélkül); a kulcsot a levelezési kulccsal
titkosítva őrzi, és soha nem adja vissza. Módok: ki, csak ha az asszisztens nem érti (az asszisztens válaszában
`understood: false`), minden üzenet. A chatnek saját AI-kapcsolata van (AI-token, `options.via = "chat"`), és minden
eszközhívás az MCP eszközeit futtatja ennek a tokennek a környezetében, így az AI-szintek, a jóváhagyások, a korlátok
és a vészleállító ugyanúgy érvényesek, mint a Claude appnál. Egy beszélgetést fél óráig tart meg, csak hozzáfűzve (a
modell blokkjai változatlanul mennek vissza). A chat azt is mutatja, mit csináltak a felhasználó más AI-kapcsolatai
(`/api/ai/activity`). Tesztek szimulált modell-végpontokkal: `tests/test_ai_chat.py`.

**GitHub Copilot a chatben (az alapértelmezett szolgáltató).** `server/copilot.py`: a Copilot SDK
(`microsoft-copilot-sdk`) a GitHub Copilot-futtatókörnyezetét vezérli. Mindkettő a `copilot` bővítményben jön
([plugins.hu.md](plugins.hu.md)), amelyet egy admin kapcsol be, és a központ saját vezérlőjére kerül: a
futtatókörnyezet archívuma úgy, ahogy a GitHub kiadta (rögzített `RUNTIME_VERSION`, a modulba írt SHA-256-tal
ellenőrizve), amelyet az SDK az első használatkor a központ adatmappájába (`copilot/`) bont ki; az SDK maga soha nem
tölt le (`COPILOT_SKIP_CLI_DOWNLOAD`). A bővítmény nélkül a chat megmondja, hogy ki van kapcsolva vagy úton van. Egy
kliens fut az SDK „empty” módjában (fájl-, parancs- és webeszközök nélkül), saját eseményhurkon; minden beszélgetés egy
munkamenet a felhasználó saját fine-grained tokenjével (a „Copilot Requests” joggal; a `ghp_` tokent elutasítja) és
csak az MCP eszközeivel (`available_tools`), amelyek a chat AI-kapcsolatán át az AI-kapun mennek. Tesztek:
`tests/test_copilot.py` (GitHub nélkül).

**„Hé, Perec” (`server/voice.py`).** Két bővítmény a központ saját vezérlőjén: `wakeword` (a mi modellünk az
openWakeWord jellemzőmodelljein; a `Features` maga számolja a jellemzőket, 80 ms-os lépésekben, csak onnxruntime-mal)
és `whisper` (faster-whisper, kis modell). A figyelő (`Listener`, amelyet a `central.py` `voice_watch` indít és
állít le a bővítmények és az ébresztőszó-bővítmény beállításai szerint) a mikrofont olvassa (macOS AVFoundation,
PyAV-vel), minden lépést pontoz, az ébredést a Whisperrel ellenőrzi („Hé, Perec-et hallott?”, az ébresztőszóval mint
súgással), leírja a parancsot, és átadja a `voice_answer`-nek (a választ a `piper` bővítmény hangja mondja ki, ha be van kapcsolva, `piper_say`,
különben a gép saját hangja): az asszisztensnek mint begépelt mondatot, a felhasználó
saját AI-jának a chat-módja szerint, annak az adminnak a nevében, aki utoljára módosította az ébresztőszó-bővítményt.
A választ a `say` mondja ki, és naplózza. A `state["voice"]` minden oldalon mutatja, hogy figyel-e. A
`tests/test_voice.py` hamis mikrofonnal és modellekkel futtatja. A modellt a `tools/wakeword.py` készíti és méri, csak
CC0-s beszédből (az elején áll, mi kell hozzá); az ébresztőszó cseréje az ottani mondatok, a `server/voice.py` `PROMPT`-ja
és `WORD`-je, meg a nevét említő szövegek cseréje.

**Hangszatellitek (`server/satellites.py`).** Mikrofonok a többi szobában, az ESPHome natív API-ján
(`satellite_link.py`, a Bluetooth-proxyk Noise-kódjára építve). **A központ kapcsolódik a szatellithez**, csak privát
címre és csak kulccsal; a központon semmi nem vár szatellitekre, így egy nem párosított eszköz se hangot küldeni, se
hallgatózni nem tud. A kulcs nélküli eszköz véletlen kulcsot kap (titkosítva tároljuk, és a szatellit törlésekor
visszavesszük). Az ilyen eszköz első kézfogása nem bizonyítja, ki felel, ezért megbízható hálózaton párosítsd.
Minden szatellitnek van egy `Station`-je (egy szál): ébresztőszó (a központ modellje a hangján, vagy a szatellit
sajátja), majd `voice.Arbiter` (minden mikrofon, amely 0,4 s-on belül hallotta, jelentkezik; az nyer, ahol a beszéd
a legjobban kiemelkedik a saját zajából, a többi 2 s-ig csendben marad), Whisper, `satellite_answer`, és a válasz
hangként a kapcsolaton (sima hangszóró) vagy címként (médialejátszó). A parancs végrehajtása előtt a station megnézi,
hogy a kapcsolat él-e még, és nincs-e némítva; ha nem, a parancsot eldobja. A némított szatellitről leiratkozik (az
leállítja a mikrofonját), és ami hang mégis jönne, azt eldobja. Az asszisztens megkapja a szatellit szobáját (`room`):
ha a mondat nem nevez meg helyet, az a szoba, és ha ott nincs hozzá illő eszköz, ezt mondja, nem egy másik szobáét
kapcsolja. A kiválasztott felhasználó jogaival működik, soha nem a felhasználó saját AI-ján át, és kaput nem nyit,
biztonsági vagy babafunkciót nem indít, jelenetben vagy automatizmusban sem (`ai_policy.kept_from_voice`): nem tudni,
ki beszél. A `satellite_mock.py` szimulált szatellit: a valódi protokoll, beszéd helyett szöveggel (`SimulatedEars`),
ezért bővítmény sem kell hozzá. Tesztek: `tests/test_satellites.py`. Valódi eszközön a „Hé, Perec”-hez az ESPHome-beállításnak
folyamatosan kell küldenie a hangot (`use_wake_word: true` és `voice_assistant.start_continuous`); amelyiknek saját
ébresztőszava van, az úgy működik, ahogy van, azzal a szóval.

**Bemondás hangszórón (CAST-13).** Egy médialejátszó `play_media` parancsa `say:<szöveg>` címmel (a teljes nézet
„Bemondás” mezője, egy automatizmus vagy jelenet lejátszása, az AI `control_device`-a) a központon hanggá válik, mielőtt
sorba kerül (`central.py` `announcement`): a `piper` bővítmény hangján (`voice.piper_wav`), különben a gép saját
hangján (`say_wav`, macOS), különben a parancs elutasítva (`announce_no_voice`). A WAV egy `media_clip` üzenetben
megy az eszköz vezérlőjének (csak `CLIP_VERSION` vagy újabb vezérlőnek: egy régebbi ismeretlen üzenetre bontaná a
kapcsolatot), amely tíz percig a memóriában tartja egy véletlen azonosítóval (`drivers/_core/clips.py`); a lejátszás
parancsa ezután erre hivatkozik (`clip:<azonosító>`), és a Cast driver a vezérlőről szolgálja ki a hangszórónak
(`drivers/cast/chime.py`), ahogy a saját hangjait. `tests/test_announce.py`, `tests/test_clips.py`.

## A dev-stack

A `python -m tools.dev` mindent egy gépen futtat: két relayt és négy vezérlőt, amelyek közül egy viszi a központ
szerepét (`central_edge_id` a `config.json`-ban). A felület a `http://127.0.0.1:8795/` címen van. Minden vezérlőnek
vannak szimulált eszközei; a `real_edge_ids`-ben lévő (alapból `edge-dev`) a hálózat valódi eszközeit is keresi. A
parancsokat a [CONTRIBUTING](../../CONTRIBUTING.hu.md) írja le.
