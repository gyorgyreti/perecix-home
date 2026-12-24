# Perecix Home – működés részletesen

[English version](how-it-works.md)

A korábbi, hosszú magyar README (0.88.0-ig): a felület, a vezérlők és a központ működése részletesen. A rövid
áttekintés: [README.hu.md](../README.hu.md); fejlesztőknek: [CONTRIBUTING.hu.md](../CONTRIBUTING.hu.md).

Böngészőből használható otthonvezérlő: központ és vezérlők a saját gépeken (Raspberry Pi, Mac, Linux), helyi
eszközvezérlés felhő nélkül, távoli elérés relayen át. Az eszközönkénti állapot:
[docs/driver-status.md](driver-status.md).

## Frontend workspace

A frontend NPM workspaces monorepo. A meglévő Python központ, SQLite-adatbázis, edge hitelesítés és WebSocket szolgáltatás a helyén marad; a React alkalmazás ezeket a jelenlegi REST/WebSocket felületeken használja.

Előfeltétel: Node.js és npm. A projekt gyökeréből:

```text
npm install
npm run dev
```

Ez a React + MUI + TypeScript központi kezelőfelületet indítja a `http://127.0.0.1:5173` címen. A háttérhez a Python központ és edge folyamatok továbbra is szükségesek; a fejlesztői Vite proxy a localhost `8765` és `8767` portokhoz csatlakozik. Build után a Python központ a `central/dist` statikus frontendjét szolgálja ki a jelenlegi `http://127.0.0.1:8765/` címen.

- `npm run storybook` – Storybook a `http://127.0.0.1:6006` címen.
- `npm run dev:edge` – külön, localhostra korlátozott edge-felületi előnézet a `http://127.0.0.1:5174` címen.
- `npm run build` – közös UI, eszközcsomagok és mindkét frontend TypeScript-ellenőrzése és buildje.
- `npm run test` – jelzi, hogy még nincs frontend teszt; a meglévő Python tesztek külön futtathatók, ha kéred.

Az edge előnézet a központtal megegyező `ControllerSurface` komponenst és eszközcsomagokat (LED-szalag, okosaljzat, Shelly, Android TV) használja, de jelenleg csak előnézet: nincs mögötte edge helyi API, önálló bejelentkezés vagy LAN-kapcsolat. A meglévő edge-ek továbbra is csak a központ felé kapcsolódnak, localhoston. A LAN vezérléshez külön, megfelelő hitelesítési és titkosítási terv szükséges; addig nincs engedélyezve.

A központi felületen az eszköz állapota a parancs indításakor optimistán frissül, a kért BE/KI vagy fényerőállapotot pedig „Folyamatban” jelzés mutatja. A lámpák fényereje 1–100 között állítható; a 0 kikapcsolást jelent, a beállított érték a következő bekapcsolásig megmarad. A fényerőcsúszka csak bekapcsolt lámpánál használható. A kapcsoló és a fényerő csúszkája saját parancs közben is használható: az eszköz egyszerre csak egy parancsot kap, a visszaigazolás után pedig a legfrissebb kért állapotok következnek. A köztes értékek kimaradhatnak; hiba esetén a várakozó értékek elvesznek, és a felület az igazolt állapotra szinkronizál. A többi eszköz ettől függetlenül kezelhető; más munkamenetből érkező függő parancs esetén az adott eszköz vezérlői zároltak. Az edge parancs puszta sorba állítása nem számít sikernek; az eredményt a WebSocket erősíti meg. Kapcsolatszakadáskor az állapot bizonytalan marad, és új parancs nem indul, amíg az élő kapcsolat újra nem igazolja az eredményt. Nincs folyamatos polling; állapotfrissítés WebSocketen érkezik.

**Szimulált eszközök (0.36.0 óta):** a szimulált vezérlők eszközei a meghajtók saját mockjai (`simulated_devices.py`): a vezérlőn a valódi meghajtókód fut, csak a túloldalon nincs eszköz. Az első induláskor egyszer kapják meg őket (`seed_for`): minden szimulált vezérlő egy **Lámpát** (Triones LED-szalag) és egy **Kapcsolót** (Tuya-aljzat), az Otthon vezérlő ezen felül egy **Hibás lámpát**, egy **Nappali TV-t** (Android TV) és egy **Időjárás-állomást** (Ecowitt átjáró), az Otthon 2 hat lámpát és három kapcsolót. Ezek közönséges eszközök: átnevezhetők, törölhetők (a törölt nem jön vissza), átadhatók, és adminként bármelyik vezérlőre felvehető további szimulált eszköz az „Eszköz csatlakoztatása” párbeszédben. Az állapotuk a memóriában van: a vezérlő újraindulásakor alaphelyzetbe áll. A korábbi mock felhő és az infra-TV megszűnt. Egy később a listába kerülő kezdőeszközt (pl. az időjárás-állomást, 0.38.0) a már futó vezérlő a következő indulásakor kapja meg, a törölteket nem.

Az eszközök a saját online/offline állapotukat is jelzik, a vezérlő elérhetőségétől függetlenül. Offline eszköz nem vezérelhető, és a felület az utolsó ismert állapotát mutatja; offline vezérlőn minden eszköz offline-nak látszik. Az Otthon vezérlő **Hibás lámpájának** kapcsolata 20 másodpercig él, majd 10 másodpercig nem érhető el, és ezt ismétli (a meghajtó valódi hibaútját járja be). Az elérhetőség-váltás nem változtatja meg a lámpa BE/KI állapotát vagy fényerejét.

A Storybook külön, backend nélküli példákat tartalmaz a központi alkalmazás bejelentkező és dashboard nézetére, az edge előnézetre, a megosztott vezérlő/eszköz komponensekre, valamint az eszközcsomagokra (LED-szalag, kapcsoló, Shelly, Android TV) és a meghajtók galériájára. A minták kizárólag helyi fixture-adatokat használnak.

A workspace-ek: `central/` (React központ és Storybook), `shared/ui/` (közös komponensek és adattípusok, Screens), `edge/frontend/` (külön edge app), `devtool/` (bekötésszerkesztő a hozzájárulóknak), `packages/mock-switch/` (okosaljzat), `packages/led-strip/`, `packages/lights/` (több lámpa egy eszközön, pl. Hue), `packages/climate/` (klíma, pl. Gree), `packages/media-player/` (Cast), `packages/shelly/`, `packages/android-tv/` és `packages/weather-station/`.

### Eszközanalitika

Az eszközök előzményeit mindig a **helyi vezérlő** tárolja: minden edge a saját SQLite-fájljában (`mock-state/analytics-*.sqlite3`). A központ nem tárol analitikát, csak kérésre lekérdezi (`GET /api/analytics?target=…&device_id=…&range=24h|7d|30d`):

- **Lekérdezés:** az edge-ektől a meglévő WebSocketen (kérés–válasz).
- **Offline vezérlő:** ha a vezérlő offline, a válasz 503, mert az adat rajta van.
- **Mit tárol a vezérlő:** állapotváltásokat (BE/KI, fényerő, online/offline) és percenkénti időjárás-mintákat, 35 napig. Az aggregálás is a vezérlőn történik: helyi idő szerinti órás, 6 órás vagy napi gyűjtők, pontos idő-súlyozással. Csak az összesítés megy a központba.
- **Csak valódi előzmény:** egy eszköz előzménye a felvételétől gyűlik (0.36.0 óta nincs generált, szimulált előzmény).
- **Megjelenítés:** a teljes nézet alján, időszakválasztóval, összesítő csempékkel és diagramokkal. A diagramokon tooltip van egérrel, érintéssel és billentyűzettel, mindegyikhez tartozik táblázat-nézet, és világos és sötét témában is működnek. Hogy mit mutat, azt az eszközcsomag `analytics` leírása adja meg: csempék és diagramok, mértékegységgel. Az elérhetőség-diagram csak akkor jelenik meg, ha volt kiesés.

### Eszközbeállítások

Az eszközök beállításait is a **helyi vezérlő** tárolja és alkalmazza (`real_devices.py`). A központ semmit nem tárol belőlük, csak továbbít:

- **API:** `GET /api/device-settings?target=…&device_id=…`, `POST /api/device-settings` (`values`), `POST /api/device-action` (`action`, `params`). Az edge-ekhez a meglévő WebSocketen megy (`settings_request` / `settings_response`). Offline vezérlőnél 503, hibás értéknél 400, mezőnkénti hibakóddal (`errors`).
- **Ki mondja meg, mi állítható:** a vezérlő küldi a mezők leírását az értékekkel együtt; a felület ebből rajzolja az űrlapot. Az eszközcsomag a feliratokat és a hardverleírást (`hardware`) adja.
- **Kapcsolat és műveletek:** kapcsolódási mód (pl. Tuya helyi protokoll, Bluetooth LE, „Szimulált”), cím, utoljára látva, firmware; művelet: védetté tétel és feloldása, diagnosztika letöltése.
- **Felület:** a teljes nézet fülei: Vezérlés | Analitika | Beállítások (`#/device/<vezérlő>/<eszköz>/settings`). A widget menüjében is van „Beállítások” pont.

### Felhasználók, jogosultságok, értesítések

A felhasználók a központ adatbázisában vannak (`accounts.py`). Regisztrációhoz email és legalább 8 karakteres jelszó kell, a név nem kötelező.

- **Első admin:** első induláskor a `dev-secrets.json` jelszavával létrejön a `dev@george-home.local` email címmel (a `config.json` `admin_email` kulcsával módosítható). Az email cím a Fiókbeállításokban átírható. A korábbi egyetlen fiók nyelve, sorrendje és widgetméretei az adminhoz kerülnek.
- **Szerepek:** az admin mindenhez hozzáfér, kezeli a vezérlőket, az eszközbeállításokat és a felhasználókat, és admin jogot adhat vagy elvehet. A saját szerepét nem módosíthatja, és legalább egy adminnak mindig maradnia kell.
- **Jogszintek:** *megtekintés* (állapot, analitika) és *vezérlés* (parancsok is).
- **Kétlépcsős belépés** (Fiókbeállítások, `two_factor.py`): a jelszó után egy hitelesítő app 6 jegyű kódja (TOTP, RFC 6238) vagy egy egyszer használható tartalék kód (10 darab, csak egyszer látható). Bekapcsolás és kikapcsolás a jelenlegi jelszóval; egy kód nem használható kétszer. A titok a levelezés kulcsával titkosítva van az adatbázisban. Elveszett telefonnál az admin kikapcsolja (a felhasználó adatlapján). A belépések okai (kód kell, rossz kód, tartalék kód) az eseménynaplóban.
- **Elfelejtett jelszó:** a belépőoldal „Elfelejtetted a jelszavad?” linkje e-mailben küld egy egyszer használható, 30 percig érvényes linket (`#/new-password/<token>`; csak a hash-e van az adatbázisban). A válasz ugyanaz, ha nincs ilyen fiók; címenként és IP-nként 15 percenként legfeljebb 5 kérés. Az új jelszó után a fiók minden munkamenete kilép. Kikapcsolt levélküldésnél a levél csak a mock postafiókba kerül: ilyenkor az admin segít.
- **Eseménynapló** (Admin → Eseménynapló, `event_log.py`, `GET /api/admin/events`): ki, mikor, mit kapcsolt vagy módosított – a vezérlés és az eszközbeállítások, a jelenetek és automatizmusok (a maguktól lefutók is), a fiókok, a belépések (a sikertelenek is, IP-címmel) és az admin műveletei. Fajta, személy, időszak és „csak a sikertelenek” szerint szűrhető. A kérésből csak egy engedélyezett mezőlista kerül be, így jelszó, kulcs vagy token soha. A központ adatbázisában van (a tartalékokra is átmegy), 180 napig, legfeljebb 100 000 esemény. Nem kerül bele a saját elrendezés, a Screens, az értesítések olvasása és a húzás közbeni élő érték.
  - A vezérlőre adott jog minden eszközére érvényes, a később hozzáadottakra is; egy-egy eszköz ennél magasabb szintet is kaphat.
  - A központ csak azt küldi el a felhasználónak, amihez joga van, és minden parancsot, analitika-lekérést ellenőriz.
  - Az eszközbeállítás, az átnevezés és a törlés admin művelet.
  - A sorrend, a widgetméret és a nyelv felhasználónként tárolódik.
- **Jogkérés:** regisztráció után a felhasználó semmit nem lát. Hozzáférést kérhet egy teljes vezérlőhöz vagy egyes eszközeihez, megtekintésre vagy vezérlésre, üzenettel.
- **Admin felület** (`#/admin`):
  - nyitott kérések jóváhagyása (akár alacsonyabb szinttel) vagy elutasítása;
  - felhasználónként a jogok fája (Nincs / Megtekintés / Vezérlés, Mentés sávval);
  - admin jog adása vagy elvétele, felhasználó törlése.
- **Értesítések:** új regisztrációról és kérésről az adminok kapnak értesítést, a döntésről és a jogváltozásról a felhasználó. Három csatorna van:
  - **Alkalmazáson belül:** csengő az olvasatlan értesítések számával.
  - **Email:** a felhasználó a fiókbeállításokban kikapcsolhatja. A küldő fiókot egy admin állítja be az admin felület „Email küldés” fülén (`mailer.py`):
    - **Lehetőségek:** kikapcsolva (alapértelmezés; a levelek csak a fiókbeállításokban látható mock postafiókba kerülnek), ismert szolgáltató (Gmail, iCloud Mail, Outlook.com, Yahoo, GMX – email cím + alkalmazásjelszó) vagy egyéb SMTP-szerver (szerver, port, STARTTLS / SSL-TLS / titkosítás nélkül, felhasználónév, feladó). Titkosítás nélkül figyelmeztetést mutat.
    - **Mentéskor** a központ belép a szerverre (levelet nem küld), és csak sikeres ellenőrzés után ment. A jelszó titkosítva kerül az adatbázisba, a kulcs a `mail-secret.key` fájlban van (ne commitold, a `.gitignore` kizárja).
    - **Küldés** az adatbázisban tárolt sorból: átmeneti hibánál 1, 5, 30 perc és 2 óra múlva újrapróbálja, utána sikertelennek jelöli. Az állapot és a teszt email küldése az admin felületen látszik.
    - A levelek linkjei a beállított „felület címére” mutatnak (alapból a `central_url`).
  - **Web Push:** böngészőnként kapcsolható be (VAPID-kulcs az adatbázisban, `central/public/sw.js`). Csak biztonságos kapcsolaton működik (localhost vagy HTTPS), a sima HTTP-s LAN-módban nem. Csak a böngészők push-szolgáltatásai (FCM, Mozilla, Microsoft, Apple) fogadhatók el végpontként.

### Jelenetek, automatizmusok, riasztások

Mind a központon fut (`automations.py`), internet nélkül. Mindenki eléri a felső sáv **Automatizmusok** gombjáról (`#/scenes`, `#/automations`).

- **Ki mit csinálhat:** mindennek van készítője, és a készítő jogaival fut. Sima felhasználó csak az általa vezérelhető eszközöket kapcsolhatja, feltételnek csak a számára látható eszközöket/vezérlőket figyelheti, értesítést csak magának küldhet, és csak a sajátjait látja/szerkesztheti. Az admin mindent lát (a készítő nevével), bárkit értesíthet, és jeleneteit megoszthatja mindenkivel; a helyszínt (napkelte/napnyugta) csak admin állíthatja. A jogokat a központ futáskor is újraellenőrzi: visszavont jog után az automatizmus azt az eszközt nem kapcsolja („nincs hozzá jog” a naplóban); törölt felhasználó jelenetei és automatizmusai is törlődnek.

- **Jelenet:** több eszköz kívánt állapota (lámpa be/ki és fényerő, kapcsoló, TV be/ki). Futtatáskor a központ csak a szükséges parancsokat küldi (ami már jó állapotban van, ahhoz nem nyúl; a TV bekapcsológombját csak eltérő állapotnál nyomja meg), és megvárja a vezérlő visszaigazolását. A jelenetek a Jelenetek fülön futtathatók: a saját jelenetek a készítőnek, a megosztott (admin) jelenetek mindenkinek látszanak, aki az összes eszközüket vezérelheti.
- **Automatizmus:** feltétel + műveletek. Feltétel: időpont, napkelte/napnyugta (eltolással; a helyszín koordinátáiból számolva, alapból Budapest), eszköz értéke (be/ki, elérhetőség, fényerő, mért teljesítmény – „legalább N percig” lehetőséggel), vezérlő kiesése, vezérlő állapota (csak adminnak: CPU-hőmérséklet vagy szabad tárhely határérték fölött/alatt; offline vezérlőnél vagy nem mérhető értéknél nem jelez); mindegyik napokra szűrhető. Művelet: eszköz beállítása, jelenet futtatása, értesítés (magamnak; adminnak az adminoknak vagy kiválasztott felhasználóknak is – alkalmazásban, push és email a címzett beállításai szerint).
- **Riasztás:** olyan automatizmus, amelynek a művelete értesítés. Egy feltétel egyszer jelez, amíg igaz marad; ha visszaáll, újra jelezhet. A központ újraindításakor a már eleve igaz feltétel nem jelez újra.
- Minden futás naplózódik (utolsó 200): ki/mi indította, és melyik eszköznél mi nem sikerült (offline, időtúllépés stb.).

### Tesztelés másik eszközről a helyi hálózaton (DEV)

Alapból minden szolgáltatás csak a `127.0.0.1` címen érhető el. Mobilos teszteléshez a központ kapcsolóval a gép LAN-címén is megnyitható:

```text
python edge.py --id edge-home-2 --lan-address 192.168.0.10
```

- **Mi nyílik meg:** csak a böngészős felület (HTTP a `central_port`-on és WebSocket a `websocket_port`-on), a megadott magánhálózati címen, nem minden hálózati kártyán.
- **Ki érheti el:** a központ csak magánhálózati és helyi címekről fogad kérést, és csak a megadott címre szóló `Host` fejlécet fogadja el. Az edge-ek továbbra is csak helyben kapcsolódhatnak.
- **Titkosítás:** a kapcsolat titkosítatlan HTTP, a jelszó és a munkamenet-süti nyíltan halad a hálózaton. Csak megbízható otthoni hálózaton, tesztelésre használd.
- **Tűzfal:** a Windows tűzfalon a két portot külön kell engedélyezni, lehetőleg csak a helyi alhálózatnak és magánhálózati profilon, például: `New-NetFirewallRule -DisplayName "Perecix Home DEV (LAN)" -Direction Inbound -Protocol TCP -LocalPort 8765,8767 -Action Allow -Profile Private -RemoteAddress LocalSubnet`.

### Hálózati térkép és a vezérlők teljes nézete

- **Kártyák / Térkép:** az áttekintés fejlécében váltható; a választást a központ felhasználónként menti (`overview_view` beállítás, a kártya az alapértelmezés). A térkép (`central/src/components/NetworkMap.tsx`) a Cytoscape.js-t használja: középen a központ vezérlője a saját eszközeivel, körülötte a többi vezérlő az eszközeivel. A csomópontok valódi gombok a vászon fölött (ugyanazok az ikonok, mint a widgeteken, billentyűzettel is elérhetők), és ugyanazt a teljes nézetet nyitják, mint a kártyák. A térkép külön csomagban töltődik be, csak amikor megnyitják.
- **Alaprajz a csoportok mögött:** csak díszítés (`central/src/map/floorPlan.ts`, saját kód): a vezérlő azonosítójából képzett kiinduló értékkel generált, véletlenszerű alaprajz, annál több szobával, minél több eszköz tartozik a vezérlőhöz.
- **Vezérlő teljes nézete** (`#/controller/<azonosító>`): a vezérlő kártyáján a ⤢ ikonnal vagy a menüből nyílik meg. Megmutatja a kapcsolatot (mikor jelentkezett utoljára) és a vezérlő eszközeit; adminnak a vezérlő saját adatait is (szoftververzió, üzemidő, processzor-hőmérséklet, szabad tárhely). Ezeket az edge a heartbeat-ben küldi, a központ ellenőrzi és csak memóriában tartja. A hőmérséklet csak ott jelenik meg, ahol a gép méri (Raspberry Pi / Linux).
- **Bármely gép lehet vezérlő:** Pi, PC, Mac vagy más Linuxos gép, ugyanazzal a szoftverrel; nincs géptípus szerinti korlát (a központ szerepét is bármelyik átveheti, ha tartaléknak van jelölve). A vezérlő maga mondja meg, milyen gépen fut (`machine.py`): géptípus és modell, operációs rendszer, memória, a gép indulásának ideje, helyi IP-cím, és a kapcsolódási képességei (kábeles hálózat, WiFi, Bluetooth, Zigbee-dongle, GPIO, HDMI-CEC: van / nincs / nem ismert). A szimulált vezérlő „Szimulált vezérlő” jelölést kap (lombik ikon), a valódi a gépe ikonját.
- **Bekapcsolási napló:** a vezérlő maga vezeti (`controller_log.py`, `mock-state/controller-*.sqlite3`, 90 napig): mikor indult, meddig futott, leállították-e vagy váratlanul állt le (áramszünet, összeomlás: ilyenkor az utolsó életjel ideje látszik), és ha a gép közben újraindult. A teljes nézet „Bekapcsolási napló” kártyája a vezérlőtől kéri le (`GET /api/controller-log`, admin).
- **Helyszín:** az admin beírhatja, hol van a vezérlő fizikailag („Dolgozószoba, íróasztal alatt”); csak adminok látják (`POST /api/controllers/location`).

### Valódi eszközök: felvétel, védettség, átadás

A vezérlők a szimulált eszközök mellett **valódi** eszközöket is kezelnek; egyelőre Tuya WiFi-s okosaljzatokat, a Tuya helyi protokollján, felhő nélkül (`drivers/tuya.py`, a `tinytuya` csomaggal). Egy valódi eszközt mindig pontosan egy vezérlő kezel.

- **Felfedezés:** a vezérlő csak hallgatózik: a Tuya-eszközök pár másodpercenként UDP-n (6666/6667) bejelentkeznek a hálózaton, egy nyilvános kulccsal titkosítva. Ismeretlen eszköznek a vezérlő soha nem küld semmit. A vezérlő megjegyzi, mit és mikor hallott (`sightings` tábla), így a ritkán ébredő, elemes eszközök is látszanak („Korábban látott”). Ha a router új címet ad egy eszköznek, a vezérlő a bejelentkezéséből felismeri, és követi.
- **Felvétel** (vezérlő teljes nézete → **Eszköz felvétele**, admin): a lista csoportjai: most látható, korábban látott, ismert kulcs (még nem látott), már felvett. Ha az eszköz helyi kulcsa ismert (feltöltött `devices.json`), egy kattintás; ha nem, lépésenkénti varázsló mondja el, hogyan kérhető le egyszer a Tuya felhőből (iot.tuya.com projekt, a Smart Life fiók összekötése, `python -m tinytuya wizard`), majd a `devices.json` feltöltése vagy a kulcs beírása jön. A vezérlő felvétel előtt kipróbálja az eszközt (rossz kulcs, nem válaszol: érthető hibaüzenet).
- **A kulcs helye:** csak a kezelő vezérlő tárolja (`mock-state/devices-*.sqlite3`); a központ egy titkosított példányt őriz (`real_devices` tábla, a levelezési jelszó kulcsával titkosítva), hogy az eszköz átadható legyen akkor is, ha a régi vezérlő offline. A felület és a központ API-ja a kulcsot soha nem adja vissza.
- **Élő állapot:** a vezérlő 5 másodpercenként lekérdezi az aljzatot (be/ki, teljesítmény W, feszültség V, áram mA); két kihagyott válasz után offline. A kapcsolás a háttérben fut, a vezérlő hurka nem vár rá.
- **Védett eszköz:** amelyik eszközt senki nem kapcsolhatja (pl. amiről egy vezérlő vagy a router kap áramot), felvételkor vagy később a beállításoknál védetté tehető. A vezérlő és a központ is elutasítja a kapcsolását, az automatizmusokét is; a felületen lakat jelzi. Nincs beégetett eszköz: a védettség eszközbeállítás.
- **Átadás másik vezérlőnek** (az eszköz menüje, admin): az ablak megmutatja, mely vezérlők látják az eszközt (csak ezek választhatók), mi marad meg (jelenetek, automatizmusok, jogok), általános figyelmeztetést ad, ha jelenet vagy automatizmus használja (az új vezérlő nem feltétlenül kezeli ugyanúgy), felajánlja, hogy a régi vezérlő egészére jogot kapott felhasználók az eszközt továbbra is lássák, és tájékoztat a régi vezérlőről szóló szabályokról (azok nem mozdulnak). Az átadás menete (`device_directory.py`): az új vezérlő kipróbálja az eszközt, és csak ha sikerült, a központ **egy tranzakcióban** átírja az eszköz minden hivatkozását (név, elrendezés, jogok, kérések, jelenetek, automatizmusok, várakozó parancsok). Az eszköz azonosítója nem változik. Az átadás pár másodperce alatt a parancsok várnak, utána az új vezérlőhöz mennek. A régi vezérlő a következő jelentkezésekor átküldi az eszköz előzményét az új vezérlőnek, és elengedi az eszközt; addig a központ figyelmen kívül hagyja a jelentésében.
- **DEV:** a `config.json` `real_edge_ids` listájában szereplő vezérlő (`edge-dev`, megjelenített neve **Fejlesztői gép**, angolul **Dev machine**) csak valódi eszközöket kezel; a szimulált vezérlők is felvehetnek valódi eszközt, mert ugyanazon a gépen futnak (így az átadás egy gépen is kipróbálható). API: `GET /api/devices/discover`, `POST /api/devices/keys`, `POST /api/devices/add`, `GET`/`POST /api/devices/handover`, `POST /api/devices/delete`.
- **Teszt:** `tests/test_real_devices.py` ál-aljzattal (hálózat és valódi eszköz nélkül) ellenőrzi a felvételt, a rossz kulcsot, a védettséget, a címváltást, az átadást (offline régi vezérlővel is), a sikertelen átadást és az eltávolítást.

**Android TV / Google TV** (`drivers/androidtv.py`, külső csomag nélkül, csak a `cryptography`): a vezérlő úgy beszél a TV-vel, mint a telefonos Google TV-távirányító.

- **Felfedezés:** a TV nem jelentkezik be magától, ezért a vezérlő 30 másodpercenként (és Frissítéskor) egy mDNS-kérdést tesz fel (`_androidtvremote2._tcp`, `_googlecast._tcp`) a gép minden IPv4-címén, mert a PC-n a virtuális hálózati kártyák (Hyper-V, WSL) is címet kapnak. Az eszköz azonosítója a TV Cast-azonosítója, így címváltás vagy átnevezés után is ugyanaz marad.
- **Párosítás** (Eszköz csatlakoztatása → **Párosítás**): TLS a 6467-es porton, a vezérlő saját, eszközönkénti RSA-tanúsítványával. A TV egy 6 karakteres kódot mutat, ezt kell beírni. Az elgépelést a vezérlő maga kiszűri (a kód első bájtja ellenőrzőösszeg), ilyenkor a kód újra beírható; rossz kódnál új kód kell. API: `POST /api/devices/pair-start`, `POST /api/devices/pair-finish`.
- **Vezérlés:** állandó TLS-kapcsolat a 6466-os porton. A TV maga jelenti, hogy be van-e kapcsolva, a hangerőt és az elöl futó alkalmazást. Gombok (`action: key`), alkalmazás-gyorsgombok (`action: launch`: YouTube, Netflix, Plex, Spotify) és a hangerő (`action: volume`, a Cast-on át) küldhetők. A be- és kikapcsolás (`on: true/false`, jelenetek és automatizmusok is) az állapot szerint dönt, így egy kapcsológomb soha nem kapcsol rossz irányba. Mély készenlétből, amikor a távirányító-kapcsolat már nem él, a vezérlő a TV Cast-szolgáltatásán (8009) ébreszti fel.
- **Kulcs:** a tanúsítvány az eszköz `key` mezőjében van (JSON), és a Tuya-kulcshoz hasonlóan titkosítva utazik a központon át: átadáskor nem kell újra párosítani. Ha a TV elfelejti a párosítást (pl. gyári visszaállítás), a felület „Újra kell párosítani” állapotot mutat.
- **Felület:** `packages/android-tv` (registry-kulcs: `tv:androidtv`, a `resolveDefinition` a `kind:driver` kulcsot előbb nézi): kicsi és közepes widget, a teljes nézetben a „képernyő” (az alkalmazás színével), hangerő-csúszka, alkalmazás-csempék és távirányító.
- **Teszt:** `tests/test_androidtv.py` (protobuf, mDNS, párosítás ál-TV-vel, elgépelés, állapot szerinti be/ki, Cast-ébresztés, védettség, átadás).

### Vezérlő másik gépen: párosítás, telepítés, automatikus frissítés

- **Hozzáadás** (Vezérlő hozzáadása → valódi gép, admin): a központ egyszer használatos párosító kódot ad (15 percig érvényes), és egy parancsot, amit az új gépen kell futtatni: `curl -fsSL http://<központ>/install.sh | sh -s XXXX-XXXX`. A telepítő (`pairing.py`, `INSTALL_SH`) a felhasználó saját mappájába telepít (macOS: `~/Library/Application Support/GeorgeHome`, Linux: `~/.local/share/george-home`), saját Pythonnal (`dist/<platform>/`: python-build-standalone és wheel-ek), rendszerszintű változtatás nélkül, és szolgáltatásként indítja (launchd vagy systemd user unit). A `controller_pair.py` a kóddal megkapja a vezérlő azonosítóját, tokenjét és a központ tanúsítványát.
- **Windows (0.90.0):** a felvételi ablak „Windows” fülén PowerShell-parancs: `irm "http://<központ>/install.ps1?code=XXXX-XXXX" | iex` (a kód a címben van, mert az `irm | iex` nem kap argumentumot, és nem fájlt futtat, így a végrehajtási házirendhez nem kell nyúlni). A telepítő (`pairing.py`, `INSTALL_PS1`) rendszergazdai jog nélkül a `%LOCALAPPDATA%\GeorgeHome` mappába telepít, ugyanazzal a szerkezettel, saját Pythonnal (`dist/windows-x64/`), és egy bejelentkezéskor induló, rejtett ütemezett feladatot (`GeorgeHomeController`) regisztrál. Ez a `run.ps1`-et indítja (`updater.RUN_PS1`, a `run.sh` párja: ugyanaz a 3 próba és visszaállás, és mivel Windowson nincs launchd/systemd, a vezérlőt maga indítja újra, ha kilép, például frissítés után). A vezérlő a bejelentkezett felhasználóval fut, amíg be van jelentkezve. Eltávolítás: `uninstall.ps1` (`-KeepData`: csak a feladat és a folyamatok, újratelepítéshez). A Bluetooth Windowson a bleak WinRT-hátterével megy.
- **Runtime-csomagok:** `devtool/python/build_runtime.py --platform <macos-arm64|macos-x64|windows-x64>` bármelyik gépen bármelyik gépfajtára épít: az `uv` a célplatformra oldja fel a `requirements-controller.txt`-t (a csomagok saját feltételeivel), a pip pontosan azokat a wheel-eket tölti le. Apple siliconon macOS 14 a legrégebbi (az `av` arm64-es wheel-jei miatt). A kész csomag a központon a `dist/<platform>/` mappában van; enélkül a központ az adott gépfajtának nem tud frissítést felajánlani.
- **Titkosított kapcsolat:** a vezérlő a központhoz a `websocket_port + 1` porton TLS-sel kapcsolódik, és a központ párosításkor kapott tanúsítványát rögzíti (pinning). A tanúsítvány a központ adatbázisában van, így egy átvevő központ ugyanazt használja.
- **Kiadások, verzió:** a `VERSION` fájl (szemantikus verziózás, a szabályok a `CLAUDE.md`-ben, a változások a `CHANGELOG.md`-ben). Egy kiadás gépfajtánként két csomag (`updates.py`): az **app** (a vezérlő fájljai, pár száz kB) és a **runtime** (Python és a függőségek, tízes MB). Mindkettő bájtra azonos, ha a fájlok azonosak, így a SHA-256 stabil azonosító.
- **Telepített mappa:** `releases/<verzió>/app`, `runtimes/<id>/venv`, `current` / `previous` / `pending`, és a `run.sh`, amit a szolgáltatás indít (`updater.RUN_SH`).
- **Aláírt kiadások** (`release_signature.py`, [dev/releases.hu.md](dev/releases.hu.md)): a vezérlő csak a készítő kulcsával aláírt kiadást telepíti, amint a kiadásában van megbízható kulcs (`release_keys.json`; most még üres, tehát nincs bekapcsolva). Az elutasítás oka a vezérlő teljes nézetében látszik.
- **Automatikus frissítés** (`updater.py`): ha a telepített vezérlő régebbi verziót jelent, a központ azonnal felajánlja az újat (`update_offer`). A vezérlő a csomagokat darabonként (`update_chunk_request` / `update_chunk`, 512 kB) ugyanazon a titkosított kapcsolaton kéri le, ellenőrzi a SHA-256-ot, a futó kiadás mellé csomagolja ki, átírja a `current`-et és újraindul. A runtime csak akkor jön újra, ha változott. Az új kiadás akkor erősíti meg magát, amikor eléri a központot. Ha 90 másodpercen belül nem éri el (vagy el sem indul), a `run.sh` 3 próba után visszaállítja az előzőt, és azt a verziót többé nem veszi fel. A sikertelen letöltést a központ 2 perc múlva újra felajánlja. A vezérlő teljes nézete mutatja a verziót és a frissítés állapotát.
- **Visszaállítás:** a `run.sh` csak akkor áll vissza automatikusan az előző kiadásra, ha az új nem indul el vagy nem éri el a központot. A frissítő csak nagyobb verziót telepít; ha egy már működő kiadás hibás, a javított kódot magasabb verziószámmal kell kiadni (például 0.9.16), nem a központ verzióját visszaállítani.
- **Triones kapcsolat:** a vezérlő a LED Bluetooth-kapcsolatát az utolsó vezérlőparancs után 10 másodpercig nyitva tartja, majd bontja; háttér-állapotolvasás nem hosszabbítja meg ezt az időt. Új parancsnál újracsatlakozik. Amíg a kapcsolat nyitva van, a HappyLighting telefonos app nem tud ugyanahhoz az eszközhöz csatlakozni.
- **A központ azt terjeszti, amit maga futtat:** a verzióját és az app-csomagját induláskor rögzíti (`updates.capture`), így a lemezen később átírt fájlokból nem lesz frissítés, amíg maga a központ nem futtatja őket (DEV-ben: újraindul). Egy régebbi verziójú központ soha nem küld visszafelé.
- **A rendszer frissítése a felületen:** ha a központ mappájában újabb verzió jelenik meg (`VERSION`), 10 másodperces visszaszámlálás indul, és minden bejelentkezett felhasználónál piros sáv látszik az oldal tetején. Ezután a sáv kék („Frissítés folyamatban”): a központ elmenti, hogy frissít, 90 másodpercre megkéri a vezérlőket, hogy ne vegyék át a szerepet (`hold_failover` az `ack`-ban), majd a 75-ös kóddal kilép. A node erre maga is újraindul az új kóddal, és újra átveszi a szerepet. Az új központ felajánlja a verziót a vezérlőknek. Amikor minden elérhető vezérlő az új verziót jelenti (legfeljebb 5 perc), a sáv zöld lesz („Sikeres frissítés”), de csak abban a fülben, amely látta a frissítést. Ha valamelyik vezérlő nem frissült, a sáv narancssárga, és megnevezi.
- **DEV, forráskódból futó vezérlők:** nincs mit telepíteniük. Ha a központ újabb verziót futtat, és a vezérlő mappájában is ez a verzió van, a vezérlő újraindul, és betölti a kódot (Windowson a `tee_run.py` indítja újra a 75-ös kilépési kódnál, máshol `os.execv`). Ha a mappában más verzió van, csak naplózza. Egy gépet, amely a frissítő előtt kapott telepítést, egyszer még kézzel újra kell telepíteni (új párosító kód a vezérlő teljes nézetében).
- **Teszt:** `tests/test_pairing.py` (kód, csomag, telepítő-szintaxis, titkosított kapcsolat), `tests/test_updates.py` (verziók, csomagok, frissítés végig két ideiglenes mappa között, sérült letöltés, megerősítés, visszaállás a `run.sh`-val).

### A központ szerepe: tartalék, átvétel, átadás, mentés

A „központ” nem egy kinevezett gép, hanem egy szerep. A legelső telepített Pi kapja meg, minden később telepített Pi vezérlő lesz, de bármikor bármelyik vezérlő átveheti a szerepet. Ezért a központra nem kell külön figyelni: ha kiesik, egy másik vezérlő viszi tovább. Minden vezérlő (`node.py`) a saját eszközeit kezeli. Amelyiknél épp a központ szerepe van, az mellé gyerekfolyamatként elindítja a központot is (`central.py --serve`). A szerep elvesztésekor ez a gyerekfolyamat leáll, a vezérlő pedig fut tovább. A szerepre jelölt vezérlőket és a portjaikat a `config.json` `cluster.nodes` listája adja meg. DEV-ben ezek: `edge-home-2` (8765/8767), `edge-home` (8775/8777), `edge-holiday-home` (8785/8787) és `edge-dev` (8795/8797), valamint egymás közti „szavazóportjaik”, a 8790–8793. **DEV-ben a fejlesztői gép (`edge-dev`, korábban `edge-pc`) a központ** (`config.json` `central_edge_id`), így a felület a **http://127.0.0.1:8795/** címen van (LAN-on a 8795-ös porton); a Vite proxy és az e2e teszt is ezt használja.

- **Adatmásolat:** a központ a teljes adatbázisát (felhasználók, jogok, munkamenetek, jelenetek, szabályok, levelezési beállítások és titkok) a meglévő WebSocketen elküldi a **tartaléknak** jelölt vezérlőknek. Ez minden változás után legfeljebb másodpercenként egyszer történik meg, változás nélkül pedig 30 másodpercenként. A másolat a vezérlő `cluster-data/<azonosító>/` mappájába kerül. Tartalék alapból minden szereplő vezérlő; admin a vezérlő teljes nézetében, a **Központ szerep** kártyán kapcsolhatja ki. Kikapcsoláskor a vezérlő törli a másolatát.
- **Automatikus átvétel (failover):** ha a vezérlők `failover_seconds` ideig (DEV-ben 6 s) nem érik el a központot, a legfrissebb másolattal rendelkező tartalék szavazást kér. A szerepet csak az **összes** vezérlő többségének szavazatával veheti át, ezért ez legalább 3 vezérlővel működik. Egy elszigetelt vezérlő így sosem indít második központot. Minden szerepváltás növeli a fürt **epoch** számát. A vezérlők mindig a legmagasabb epochú központot követik, a régebbi központ pedig magától visszalép. A DEV-mérés szerint a központ kilövésétől az új központ elérhetőségéig kb. 8 s telik el (`tests/failover_smoke.py`). Az utolsó, legfeljebb körülbelül egy másodpercnyi változás elveszhet.
- **A böngésző megtalálja az új központot:** ha megszakad az élő kapcsolat, az oldal tetején „Megszakadt a kapcsolat a központtal” sáv jelenik meg. Ilyenkor az oldal minden jelölt vezérlőtől megkérdezi, nála van-e a központ (`/api/ping`), és átvált az új címre. A bejelentkezés megmarad, mert a munkamenetek is az adatbázisban vannak (token-hashként), így a központ újraindítása sem jelentkeztet ki senkit.
- **Riasztás:** a kezdőoldal tetején nagy piros riasztás jelzi, ha egy vezérlő elérhetetlen, a vezérlő nevével, az utolsó jelentkezés idejével és egy „Megnyitás” gombbal. Automatikus átvétel után az admin a kezdőoldalon azt is látja, melyik vezérlő vette át a szerepet, mikor és melyik helyett (a kézi átadásról nincs ilyen üzenet, azt ő maga indította). Átvétel után az admin értesítést is kap (az alkalmazásban, pushban és levélben), benne az elérhetetlen vezérlőkkel. A „vezérlő offline” automatizmusok az új központon is lefutnak, ha a vezérlő a 12 s türelmi idő után sem jelentkezik.
- **Tervezett átadás:** a vezérlő teljes nézetében a **Legyen ez a központ** gomb (admin, csak elérhető tartaléknál) adja át a szerepet. A régi központ megállítja a módosításokat, elküldi az utolsó állapotot, megvárja, hogy az új központ visszaigazolja, majd visszalép. Adat nem vész el, az oldal magától átvált.
- **A régi központ visszatérése:** ha az első telepített Pi (`python edge.py --id edge-home-2`) úgy indul, hogy egy másik vezérlő már központ, vagy frissebb adattal rendelkezik, akkor sima vezérlőként indul. Nincs „eredeti” központ, amelyhez vissza kellene térni: ha mégis azt szeretnéd, a vezérlő nézetében a **Legyen ez a központ** gombbal kaphatja meg újra a szerepet.
- **Mentés és visszaállítás:** a központ teljes nézetében a **Mentés letöltése** egyetlen fájlba menti a központ adatait (`/api/admin/backup`, csak admin). **A fájl titkokat tartalmaz**, ezért biztonságos helyen tárold. Visszaállítás leállított vezérlőnél: `python central.py --restore <fájl>`. Az előző adatbázis `.before-restore-…` néven megmarad.
- **LAN:** egy átvevő vezérlő csak akkor érhető el telefonról, ha a `--lan-address` kapcsolóval indul (`python edge.py --id edge-home --lan-address 192.168.0.10`). Ehhez az ő portjait (pl. 8775, 8777) is engedélyezni kell a tűzfalon.

### Távoli elérés (relay)

Kívülről, routerbeállítás nélkül érhető el az otthon: `https://<otthon neve>.<domain>`. Minden kívülről érkező kapcsolat egy továbbító szerveren, relayen át jut el a Pi-hez.

- **Működés:** csak az aktuális központ tart fenn várakozó kapcsolatot (relayenként 8 darabot), kifelé mindkét relayhez (`remote.py`), ezért CGNAT mögött is működik. A böngésző TLS-kapcsolatából a relay (`relay.py`) csak a szervernevet (SNI) olvassa ki, és a titkosított bájtokat továbbítja az otthon egyik várakozó kapcsolatán. A TLS a Pi-n ér véget, a Pi saját tanúsítványával, így a relay nem lát bele a forgalomba. A Pi az útvonal alapján a központ HTTP- vagy WebSocket-portjára adja tovább a kérést, két fejléccel: egy folyamatonkénti titokkal és a böngésző IP-címével. Az ilyen nevű, a böngészőtől érkező fejléceket előbb eltávolítja.
- **Biztonság:**
  - A relay felé az otthon kihívás-válasszal azonosítja magát, a token sosem megy át a hálózaton.
  - A regisztráció TLS-en fut, és csak a gyári listán szereplő eszköz regisztrálhat: a Pi a sorozatszámával és a címkéjén lévő kóddal igazolja magát (DEV-ben ezeket a `python -m tools.dev_factory` készíti el, a relayek a kód hash-ét ismerik).
  - A címet a relay adja: 16 véletlen karakter, nem választható és nem írható át, mert a tanúsítványok nyilvános naplókba kerülnek, és egy választott név visszaélésre adna módot. Az **Új cím** gomb új címet kér, a régi végleg megszűnik, és soha nem adják ki újra.
  - A központ az alagútból érkező kérést csak a nyilvános néven és HTTPS-originnel fogadja el, a süti ilyenkor `Secure`.
  - Sikertelen belépésnél címenként és email-címenként 15 perc alatt 5 próbálkozás után 429-es hibát ad (ez helyben is érvényes).
- **Adatforgalom:** a távoli forgalmat a relayek mérik, nem a Pi, így az otthonból nem hamisítható.
  - Minden relay a saját továbbított bájtjait számolja irányonként (letöltés: otthon → böngésző, feltöltés: böngésző → otthon), az eszköz sorozatszámához kötve, így az **Új cím** nem nullázza. Óránkénti bontásban, 40 napig tárolja (`relay-data/<relay>/usage.json`).
  - Az elszámolási adat a havi forgalom legfeljebb 1%-át veszítheti el:
    - A relay 10 másodpercenként és leálláskor ment, lemezre kényszerítve (`fsync`). Az előző mentést `usage.json.bak` néven megtartja, és sérült fájlnál abból tölt vissza, naplózva. Összeomlás vagy áramszünet így legfeljebb 10 másodperc forgalmába kerül.
    - A relayen kívüli másolatot a `usage_backup.py` készíti, óránként futtatva (`--every 3600` vagy időzítő). Sérült fájlt nem másol, relayenként a legutóbbi 24 másolatot tartja meg. Az adatmappa vagy a gép elvesztése így legfeljebb 1 óra forgalmába kerül. Visszaállítás leállított relaynél: `python usage_backup.py --target <mappa> --restore relay-a`. Ez soha nem csökkent számlálót, eszközönként és óránként a nagyobb érték marad. Élesben a másolatokat egy másik gép húzza le magának (scp), így aki a relayt elrontja, a másolatokat sem tudja törölni.
    - Összeomlási hurok ellen a systemd korlátozza az újraindításokat (`StartLimitBurst=5`, `StartLimitIntervalSec=600`). Utána a relay leállva marad, a forgalom a másik relayen megy, a kiesést külső figyelő jelzi.
  - A központ a tokennel kérdezi le mindkét relayt (`usage` művelet), és helyi napokra összesíti: `GET /api/admin/remote/usage`. Az **Admin → Távoli elérés** oldalon látszik a havi és a mai forgalom, egy 30 napos diagram (táblázatként is), és relayenkénti bontás. Ha egy relay nem válaszol, a felület jelzi, hogy a forgalma hiányzik az összesítésből.
  - A relay csak bájtokat lát: azt nem tudja, mi volt bennük (kamera, állapot, oldalbetöltés).
- **Kiesés:**
  - Ha egy relay kiesik, a másik viszi tovább a forgalmat.
  - Ha a központ esik ki, az átvevő vezérlő a másolt adatokból (név, token, tanúsítvány) ugyanazzal a névvel, de nagyobb epochhal kapcsolódik. A relay a nagyobb epochot fogadja el, a régi központ kapcsolatait eldobja.
  - Mérve: a központ kilövésétől kb. 7,5 s alatt jön vissza ugyanazon a címen.
- **DEV:**
  - A két relay a `127.0.0.1` és a `127.0.0.2` címen fut (8443 a böngészőknek, 8444 az otthonoknak, 8445 a regisztrációnak). Domainjük `georgehome.test`, tanúsítványaik egy helyi teszt-tanúsítványkiadótól jönnek (`relay-data/`).
  - Indítás két külön ablakban: `python relay.py --name relay-a` és `python relay.py --name relay-b`.
  - Bekapcsolás: **Admin → Távoli elérés** → **Bekapcsolás**. A cím QR-kóddal jelenik meg.
  - Kipróbálás böngészőből, a hosts-fájl módosítása nélkül: `chrome --user-data-dir=%TEMP%\gh-remote --host-resolver-rules="MAP *.georgehome.test 127.0.0.2"`. A teszt-tanúsítvány miatt a böngésző figyelmeztet, de tovább lehet lépni.
- **Élesben (még nincs kész):**
  - két relay két zónában vagy két szolgáltatónál, 443-as porton;
  - DNS: `*.<domain>` → a relayek;
  - a tanúsítványt Let's Encrypt állítja ki (DNS-01, a TXT-rekordot a regisztrációs API teszi be);
  - a gyári eszközlista a relayek közös adatbázisában (DEV-ben a `relay-data/devices.json` fájl);
  - a domain felkerül a Public Suffix Listre.
- **Teszt:** `python tests/remote_smoke.py --browser`, ugyanúgy izoláltan, mint a failover próbája.

### Nyilvános API (v1) és tagek

- **Hitelesítés:** személyes token a fiókbeállításokból (`Authorization: Bearer <token>`, olvasási vagy vezérlési jogú).
- **Leírás:** `GET /api/v1/openapi.json` – OpenAPI 3.1, teljesen a kódból generálva (`openapi.py`): a végpontok a routerbe jegyzik be magukat (`api_router.py`, `api_v1.ROUTER`), a parancssémák a képességkatalógusból jönnek. **Eszközönként is:** `GET /api/v1/devices/<id>/openapi.json` – az eszköz saját útjai, pontosan azokkal a tulajdonságokkal, értékkészletekkel és műveletekkel, amelyeket az eszköz elfogad, kipróbálható példákkal (a példák az eszköz mostani értékeit küldik).
- **Kipróbálás a felületen:** `#/api` (az eszköz menüjében „API (fejlesztőknek)”, a beállításokban az API-tokeneknél): a Scalar mutatja a leírást, a „Test Request” a bejelentkezett fiókkal küld valódi kérést. A Scalar a központból töltődik (`central/public/vendor/scalar`, CDN nélkül), telemetria és felhős funkciók nélkül.
- **Eszközök:** `GET /api/v1/devices`, `/devices/<id>` (eszköz → csatorna → képesség, a tagekkel), `GET /api/v1/capabilities`, `GET /api/v1/events` (Server-Sent Events); parancs: `POST /api/v1/devices/<id>/<csatorna>/<képesség>` (`{"set": …}` vagy `{"action", "args"}`), élő érték: `…/live`.
- **Tagek:** szabad szavak az eszközökön (szoba, alkalom, helyzet: „Nappali”, „Karácsony”, „Üres ház”), többcsatornás eszköznél csatornánként; az admin adja őket (eszköz menüje → „Tagek és csatornák…”). `GET /api/v1/tags`, `POST /api/v1/tags/<tag>` `{"on": true|false}`. Jelenet és automatizmus is kapcsolhat tag szerint, és jog is adható tagre.

### Eszközcsomagok és widgetek

Az áttekintés helyszínenként (vezérlőnként) rácsban mutatja az eszközöket. Minden eszköztípus egy csomagból érkezik, amely egy `DeviceDefinition`-t exportál (`shared/ui/src/widgets/definition.ts`, létrehozás `defineDevice`-szal):

- **Widgetek három fix méretben:** kicsi (1×1 cella), közepes (2×1), nagy (2×2). A csomag dönti el, melyiket valósítja meg, de legalább az alapértelmezett (`defaultSize`) méret kötelező.
- **Teljes nézet (`FullView`), kötelező:** az eszköz minden funkciója. A widget fejlécében lévő ⤢ gombbal vagy a menüből nyílik meg, címe `#/device/<vezérlő>/<eszköz>`. Magára a widgetre kattintva nem történik semmi, eszközművelet csak a saját vezérlőelemeivel indul.
- **A platform feladatai:** a keret (ikon, név, offline és folyamatban jelzés, menü), a parancsok sorba állítása és visszaigazolása, valamint az offline kezelés. A csomag a `send(command)` hívással küld parancsot, a `device`, `online` és `pending` értékekből rajzol, és a `shared-ui` közös elemeit (`PowerSwitch`, `BrightnessSlider`, `InfoList`, `usePowerStatus`) használhatja. A szövegeit magyarul és angolul is magával hozza (`defineMessages`, `useMessages`); a TypeScript jelzi, ha egy kulcs valamelyik nyelvből hiányzik.
- **Méretválasztás:** a widget „⋯” menüjében csak a csomag által megvalósított méretek közül lehet választani. A választást a központ tárolja (`widget_layout` tábla, `POST /api/layout`), és minden nyitott böngészőben érvényesül. Az alapértelmezett méret kiválasztása törli a tárolt értéket.
- **Parancsok:** a csatornamodellű eszközök képességparancsot kapnak (`{set: …}` vagy `{action, args}`, csatornára és képességre címezve), a régi `{on}` / `{brightness}` parancs az első csatornára megy. Az értékeket a központ és a vezérlő ugyanazzal a katalógussal ellenőrzi.
- **Ismeretlen eszköztípus:** általános tartalék widgetet és a nyers állapotot mutató teljes nézetet kap.
- **Átnevezés és törlés:** minden helyszín és eszköz menüjében elérhető, a törlés megerősítést kér. A konfigurációban rögzített vezérlőket a központ nem engedi átnevezni vagy törölni (403); az eszközeik átnevezhetők és törölhetők.
- **Rendezés:** az „Elrendezés” gombbal szerkesztő módba lehet lépni. A widgetek a helyszínükön belül, a helyszínek a fogantyújuknál fogva húzhatók egérrel, érintéssel vagy billentyűzettel (Szóköz, nyilak, Szóköz; `@dnd-kit`). A sorrendet a központ tárolja (`ui_preferences` tábla, `POST /api/preferences`).
- **Nyelv:** magyar és angol, a fiókmenüben választható. A központ a fiókhoz tárolja, belépés előtt a böngésző nyelve számít. A központ saját hibaüzenetei egyelőre magyarul érkeznek; az elutasítások (403, 501) a választott nyelven jelennek meg.
- **Fiókbeállítások:** a fiókmenüből érhető el (`#/settings`): profil, jelszó, értesítések, hozzáférés-kérések, API-tokenek; a területi beállítások, a munkamenetek és az integrációk még csak helyőrzők.

| Csomag | Kicsi | Közepes | Nagy | Alapértelmezett |
|---|---|---|---|---|
| LED-szalag (`led-strip`) | állapot, kapcsoló | kapcsoló, fényerő, színgombok | színkerék, fényerő, színgombok | közepes |
| Okosaljzat (`mock-switch`) | állapot, kapcsoló | – | – | kicsi |
| Shelly (`shelly`) | relénként név, teljesítmény, kapcsoló | relék egymás mellett | relénként minden mérés | kicsi |
| Android TV (`android-tv`) | állapot, kapcsoló | kapcsoló, hangerő | alkalmazásgombok is | közepes |
| Időjárás-állomás (`weather-station`) | kinti hőmérséklet, pára | hőmérséklet, pára, szél, csapadék | kinti mérések, beltér egy sorban | közepes |
| Médialejátszó (`media-player`, Cast) | cím, lejátszás/szünet | borító, cím, lejátszás, hangerő | ugyanez nagyobban, haladás, csoport tagjai | közepes |
| Lámpák (`lights`, pl. Hue) | hány világít, mind ki/be | két lámpa kapcsolóval és fényerővel | négy lámpa, „Mind be / Mind ki” | közepes |
| Klíma (`climate`, pl. Gree) | szobahőmérséklet, üzemmód, be/ki | + céltemperatúra − / + | + üzemmódok, ventilátor | közepes |

A Storybook „Devices” részében minden csomag összes widgetmérete és teljes nézete megtekinthető (`DeviceGallery`). A `tests/e2e_smoke.py` a futó rendszeren, valódi Chrome-ban ellenőrzi a widgeteket, a méretváltást és a teljes nézeteket. Futás közben a valódi email küldést szünetelteti (`POST /api/admin/mail/hold`, legfeljebb 20 percre, a végén visszakapcsolja); addig az új levelek csak a mock postafiókba kerülnek, az admin felület Email küldés fülén ez figyelmeztetésként látszik.

A fejlesztői környezet **szimuláció**: a szimulált vezérlők eszközei a meghajtók mockjai (lásd fent), a valódi vezérlők valódi eszközöket kezelnek.

## Weboldal

A nyilvános oldal a https://perecix.hu/home/ (a `perecix` tárolóból): bemutatás, eszközlista, telepítés, és a `dev/` alatt a fejlesztői oldal a szerkesztővel (a `devtool/` buildje).

## Fejlesztői környezet

A telepítés, az indítás (`python -m tools.dev`) és a tesztek leírása: [CONTRIBUTING.hu.md](../CONTRIBUTING.hu.md).

## Régi telepítés és átnevezés

**Korábbi telepítés átállítása:** először állíts le **minden** Perecix Home-folyamatot, beleértve az összes edge-et, majd a projekt könyvtárában futtasd egyszer:

```text
python -m tools.migrate_controllers
```

Linuxon `python3 -m tools.migrate_controllers`. A program a régi beépített azonosítókat `edge-home` és `edge-holiday-home` névre migrálja, megőrzi a tokeneket, állapotokat és parancsokat, és ütközésnél nem írja felül az adatokat. A létrehozott `data/migration-backup-*` mappa biztonsági mentés: **titkokat is tartalmaz**, ezért ne oszd meg, és gondoskodj a hozzáférés védelméről, különösen Windows alatt. Megszakítás esetén ne indítsd újra a szolgáltatásokat, amíg a mentésből történő helyreállítás nem történt meg. Az új telepítésnél az első beállítás után is futtasd egyszer a migrációt, ha a konfiguráció még a korábbi azonosítókat tartalmazza.

**Vezérlő átnevezése:** egy beállított vezérlő azonosítóját a `python -m tools.rename_controller --old <régi> --new <új>` cseréli le mindenhol: a konfigurációban, a titkokban, az adatbázisban és minden másolatában, a vezérlő saját fájljaiban és a `cluster-data` mappában. Előtte biztonsági mentést készít `data/migration-backup-*` néven. Csak leállított rendszer mellett fut. A szimulált vezérlők azonosítója 2026 decemberéig magyar volt (`edge-otthon`, `edge-otthon-2`, `edge-nyaralo`): ezeket a `python -m tools.rename_controller --old-names` írja át `edge-home`, `edge-home-2` és `edge-holiday-home` névre, a `python -m tools.dev` pedig indulás előtt magától megteszi.

**Helyreállítás megszakított migrációból:** minden folyamat maradjon leállítva. A legutóbbi mentés `manifest.json` fájljában a `databases` az eredeti adatbázis-útvonalakhoz tartozó mentési fájlneveket sorolja fel. A `state_files` résznél szereplő, esetleg már létrejött `new` fájlokat előbb mozgasd a mentési mappába, majd a `databases` minden mentését másold vissza az ott megadott eredeti útvonalára. Végül a mentés `config.json` és `secrets.json` fájlját másold a `manifest.json` megfelelő `config` és `secrets` útvonalára. A mentés és minden másolat érzékeny; megőrzésükről és jogosultságaikról gondoskodj. Ezután a migráció újraindítható.

## Működés a fejlesztői gépen

**Minden Pi vezérlő:** mindegyiken ugyanaz a szoftver fut; amelyiknél épp a központ szerepe van, az mellé gyerekfolyamatként a központot is elindítja (`central.py --serve`). A konfiguráció `central_edge_id` kulcsa az első telepített Pi-t nevezi meg: az `edge.py` ezzel az azonosítóval induláskor felveszi a szerepet, ha még senkinél sincs (DEV-ben `edge-home-2`, megjelenített neve **Otthon 2**, 6 lámpa és 3 kapcsoló). Ha a központ kiesik, egy másik vezérlő veszi át a szerepét (lásd „A központ szerepe”). A felületen az aktuális központ kap „Központ” jelölést, a térképen ő áll középen. Ha egy felhasználó ehhez a vezérlőhöz nem kapott jogot, a térkép közepén egy eszközök nélküli „Központ” csomópont jelenik meg.

**Vezérlők és eszközök:** az eszközök a hozzájuk tartozó **Vezérlők** alatt láthatók, amint a vezérlőjük először jelentette őket. Az `edge-home` megjelenített neve **Otthon (mock)**, az `edge-holiday-home` neve **Nyaraló (mock)**. A konfigurációban szereplő vezérlők rögzítettek (nem nevezhetők át, nem törölhetők); az eszközeik átnevezhetők, offline is, és törölhetők. A felületen felvett vezérlők átnevezhetők és törölhetők.

**Új szimulált vezérlő kipróbálása:** bejelentkezés után add meg a nevét az **Új szimulált vezérlő** űrlapon, majd kattints a **Szimulált vezérlő felvétele** gombra. A bejegyzés eleinte offline. A megjelenő `python edge.py --id sim-...` parancsot másold be egy **új, külön terminálba**, a projekt könyvtárában (Linuxon `python3`-mal). Egyedi `--config` esetén ehhez a parancshoz is add hozzá ugyanazt a `--config` kapcsolót. A valóban elindult és csatlakozott edge online lesz, és megjelenik két szimulált eszköze (egy LED-szalag és egy aljzat a meghajtók mockjaiból). A terminálban `Ctrl+C` leállítja ezt az edge-et; a bejegyzés és az utoljára jelentett állapot megmarad. A bejelentkezés a központ újraindítása és a központ szerepének átvétele után is megmarad.

A felvétel kizárólag helyi szimulált bejegyzést hoz létre, **nem csatlakoztat valódi Raspberry Pi-t**. A korábbi helyiségek és hozzárendelések az adatbázisban változatlanul megmaradnak, de az új felület nem használja és nem jeleníti meg őket.

**Leállítás:** a `tools.dev` terminálban `q` vagy `Ctrl+C`; a kézzel indított további edge-eket a saját terminálukban `Ctrl+C`.

A `config.json` tartalmazza a portokat, köztük a helyi `websocket_port` értékét (alapértelmezésben 8767), URL-eket, edge-azonosítókat, a felhasználónevet, a titokfájl és adatbázis nevét, valamint a `mock_state_dir` állapotmappát (a vezérlők helyi adatai). Régebbi saját konfigurációt egészíts ki a `websocket_port` mezővel. A fájlnevek a konfigurációs fájlhoz képest értendők. Változtatás után indítsd újra az érintett folyamatokat; a központ portja és URL-je egyezzen. Másik fájl a `--config` kapcsolóval adható meg a beállítónak és minden folyamatnak. Edge-azonosítók módosításakor új titokfájl szükséges: állítsd le a folyamatokat, a régit biztonságosan távolítsd el, majd futtasd újra a beállítót.

## További próbák

Központ-átvétel próbája: a futó DEV-folyamatoktól függetlenül, külön portokon (+1000) és az adatbázis másolatával fut. A másolatban a levélküldés ki van kapcsolva, a push-feliratkozások törölve vannak. A teszt kilövi a központot, megméri az átvételt, visszahozza a régi központot, majd visszaadja neki a szerepet. A `--browser` kapcsolóval Chrome-ban a felületet is ellenőrzi.

```text
GEORGE_HOME_USER=<admin email> GEORGE_HOME_PASSWORD=<jelszó> python tests/failover_smoke.py --browser
```

## Működés és korlátok

- Az edge a saját tokenjével hitelesített, tartós WebSocketen csatlakozik a központhoz, ezen küld állapotot és heartbeatet, fogad parancsot és küld eredményt. Kiesés után automatikusan újracsatlakozik. A böngésző bejelentkezett munkamenettel, ellenőrzött originnel kapcsolódik a külön helyi WebSocket-porthoz, és élő állapotfrissítést kap; kapcsolatvesztés után újrapróbálkozik. A böngészős bejelentkezés és parancsok továbbra is REST-en mennek; állapotot csak induláskor vagy kapcsolódási hiba után kér le REST-en. A kapcsolatokon küldött heartbeat nem ismétlődő HTTP-lekérdezés.
- A böngésző élő állapota takarékos, mert távoli elérésnél mobilnetet és relayforgalmat használ:
  - az első üzenet a teljes állapot, utána csak a változás megy ki (`{"$patch": {…}, "$edges": [...], "$removed": [...]}`): a megváltozott felső szintű részek és a megváltozott vezérlők, azonosító szerint;
  - a böngészőnek küldött üzenetek tömörítve mennek (permessage-deflate); a vezérlők kapcsolatán nincs tömörítés, mert a replika eleve tömörített;
  - a vezérlő `last_seen` értéke csak elérhetetlen vezérlőnél szerepel, a tartalék másolat ideje (`replica_at`) pedig 30 másodperces lépésekben, így ezek nem okoznak üzenetet néhány másodpercenként;
  - a 30 másodpercnél tovább háttérben lévő fül bezárja az élő kapcsolatot, és előtérbe kerüléskor újracsatlakozik. Az admin oldalak időzített lekérdezései háttérben szünetelnek.
  - Mérve egy nyitott fülön: kb. 570 KB/percről 1,2 KB/percre csökkent a forgalom.
- Az edge parancs egyedi azonosítót, célt és 10 másodperces lejáratot kap; a központ a sorba állított, kézbesített, végrehajtott, sikertelen vagy lejárt állapotot mutatja. Kézbesítést nem ismétel: elveszett válasz esetén a parancs lejár, nem garantált a végrehajtása. A központ újraindításakor a függő parancsok sikertelenek lesznek, és nem ismétlődnek meg. A felhőparancs szinkron mock kérés; időtúllépésnél a végrehajtás nem bizonyítható.
- A központ SQLite-adatbázisa megőrzi az edge-ek, az utoljára jelentett eszközök és a parancsok állapotát. Az offline állapot utolsó ismert érték, nem friss mérés. Az edge-ek a saját eszközeiket (a szimuláltakat is) külön SQLite-fájlban tartják a `mock-state` mappában; a szimulált eszközök állapota csak a memóriában van, újrainduláskor alaphelyzetbe áll. Az alapértelmezett állapotmappa kizárt a Gitből; más hely beállításakor erről külön gondoskodni kell. A központ újraindításakor a munkamenetek megszűnnek, újra be kell jelentkezni.
- **Tárolás lassú lemezen is:** minden SQLite-adatbázis WAL módban, `synchronous=NORMAL` beállítással nyílik meg (`storage.py`): egy mentés egy naplófájl végére ír, és nem várja meg a lemezt. Merevlemezen mérve egy mentés kb. 230 ms-ról 0,01 ms-ra, egy parancs végrehajtása 1,3–3,4 s-ról 0,0–0,2 s-ra csökkent; SD-kártyán ugyanez a különbség, és kevesebb a kopás. Áramszünetkor az utolsó pillanat változásai elveszhetnek, de az adatbázis épen marad. A központ a vezérlők heartbeatjét memóriában tartja, és csak változáskor, lekapcsolódáskor és 30 másodpercenként írja ki. A tartalék vezérlőknek küldött adatmásolat hagyományos (nem WAL) fejlécet kap, a fogadó oldal pedig törli a régi naplófájlokat (`tests/test_storage.py`).
- Nincs eseménynapló, kétlépcsős belépés, GPIO, Zigbee. Valódi vezérlőn a Tuya okosaljzat (3.3), a Triones LED-szalag (Bluetooth), az Android TV, a Google Cast és a Philips Hue vehető fel; a Shelly (mDNS-felfedezéssel), az Ecowitt és a Gree / Cooper&Hunter klíma (cím alapján); a Cast, a Hue, a Shelly, az Ecowitt és a Gree kísérleti (valódi eszközön még nem futott).
- A böngészős kiszolgálók alapból csak a `127.0.0.1` címen figyelnek; LAN-on a `--lan-address` kapcsoló nyitja meg őket. Más gépen futó vezérlő a párosító kóddal és a telepítővel csatlakozik, TLS-sel, a központ rögzített tanúsítványával (lásd „Vezérlő másik gépen”); kívülről a relay ad elérést (lásd „Távoli elérés”).
- A bejelentkezés fejlesztői session cookie-t, az edge-ek külön bearer tokeneket használnak. A konfigurált edge-ek tokenje a közös titokfájlban, a felületen létrehozott szimulált vezérlőké a központ SQLite-adatbázisában van; **mindkettő érzékeny**, ne oszd meg és ne commitold. Az új edge induláskor a közös adatbázisból olvassa a tokenjét, ezért ez nem biztosít eszközönkénti titokelkülönítést. Az alapértelmezett adatbázist a `.gitignore` kizárja; egyedi útvonal esetén erről és a fájl jogosultságairól külön gondoskodni kell. A böngésző helyben HTTP-n éri el a központot (a relayen át HTTPS-en, ott a süti `Secure`); nincs tokenforgatás vagy éles, tartós idempotencia-kezelés. A localhost-korlátozás nem védi a rendszert más helyi felhasználóktól vagy folyamatoktól. Nem éles használatra készült, ne tedd ki hálózatra vagy internetre. Valódi eszközt csak tesztre vegyél fel, olyat, amelynek a kapcsolgatása nem okoz kárt; amiről fontos gép kap áramot, azt jelöld védettnek.
