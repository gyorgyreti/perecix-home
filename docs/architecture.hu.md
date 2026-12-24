# Perecix Home – architektúra

[English version](architecture.md)

Nov 23, 2026

## Áttekintés

A Perecix Home egy helyben futó okosotthon-rendszer: egy **központ** és több **vezérlő** (edge), internet és havidíj nélkül. A központ adja a webes felületet, a felhasználókezelést, a jogosultságokat, a jeleneteket és az automatizmusokat. A vezérlők az otthonokban kezelik a saját eszközeiket.

Tervezési elvek:

- **Helyi működés:** minden döntés a központon születik, felhő nélkül is működik. Kivétel a gyártói felhőn át elérhető eszközök csoportja.
- **A központ egy szerep:** minden Pi vezérlő a saját eszközeivel, és bármelyik átveheti a központ szerepét. Az első telepített Pi kezdi (most: „Otthon 2”, 6 lámpa és 3 kapcsoló); ha kiesik, egy tartalék vezérlő néhány másodperc alatt átveszi.
- **Minden kapcsolat kifelé épül:** a vezérlők kifelé kapcsolódnak a központhoz (WebSocket), a központ pedig a távoli eléréshez kifelé épít alagutat két továbbító szerverhez (relay). Sehol nem kell nyitott port vagy routerbeállítás.
- **Kevés függőség:** a szerver Python standard könyvtár + cryptography + `websockets`, az adat SQLite-ban; a felület React 18 + MUI 6, Vite-tal buildelve, a központ szolgálja ki.
- **Hozzáférés minden szinten:** a központ minden kérésnél és minden automatizmus futásakor ellenőrzi a jogosultságot.

## Rendszerkép

![rendszerkép · központ, vezérlők, felhő, külső szolgáltatások](images/system-overview.png)

Minden Pi ugyanazt a csomópont-szoftvert futtatja (`node.py`): a saját vezérlőjét, és ha nála van a szerep, a központot is. A böngésző otthon a helyi címen, kívülről a `https://<otthon>.<domain>` címen éri el a központot; a kívülről jövő forgalom a relayen át, titkosítva jut a Pi-ig. A tartalékok kb. másodpercenként másolatot kapnak a központ adatbázisáról. A központ maga csak a gyártói felhőhöz, a push-szerverekhez, a felhasználó levélszerveréhez és a relayekhez fordul ki.

## A központ belső felépítése

A központ egy Python folyamat (`central.py --serve`), amelyet a szerepet birtokló csomópont (`node.py`) indít gyerekfolyamatként, és amely a szerep elvesztésekor leáll. Benne egy többszálú HTTP-szerver, egy WebSocket-szerver, háttérszálak és egy közös, zárral védett SQLite-adatbázis fut. Minden állapotváltozás egy `revision` számlálót léptet, erre frissülnek a böngészők, és erre indul az adatmásolat is.

| Modul | Feladat |
| --- | --- |
| `central.py` | A központ összerakása: statikus felület (`central/dist`), WebSocket (`/edge`, `/browser`), parancssor, vezérlőállapot, munkamenetek, adatmásolat a tartalékoknak, tervezett átadás, mentés és visszaállítás (`--restore`); a HTTP-kérést a `server/routes` útvonalára adja |
| `server/routes/` | A felület HTTP API-ja (`/api/...`) témánként (`account`, `admin`, `devices`, `camera`, `home`), mindegyik útvonal a hozzáférésével (nyilvános, bejelentkezett, admin) |
| `server/api_v1.py`, `server/openapi.py` | A nyilvános API (`/api/v1`) és a kódból készülő OpenAPI-leírása |
| `node.py` | A csomópont: a saját vezérlő, a szavazó szolgáltatás a többi csomópont felé, az adatmásolat tárolása, a központ indítása és leállítása |
| `cluster.py` | A szerepre jelölt csomópontok konfigurációja, az adatok helye csomópontonként, a központ adatainak csomagja (másolat és mentés) |
| `remote.py` | Távoli elérés a központ oldalán: regisztráció a relayeknél, alagút mindkét relayhez, a TLS lezárása a Pi-n |
| `relay.py` | A továbbító szerver (külön gépen fut): SNI szerint továbbít, az otthonokat azonosítja, DEV-ben teszt-tanúsítványt ad |
| `accounts.py` | Felhasználók, szerepek, hozzáférések és kérelmek, értesítések, Web Push, az állapot szűrése felhasználónként |
| `automations.py` | Jelenetek, automatizmusok, riasztások; 2 másodpercenként ellenőrző háttérszál. Részei: `automation_features` (mit tud egy eszköz), `automation_rules` (konstansok, ellenőrzők), `automation_checks` (mentés előtti ellenőrzés), `automation_runs` (futtatás) |
| `mailer.py` | Email-küldés a felhasználó saját fiókjával (Gmail, iCloud, Outlook, Yahoo, GMX vagy SMTP), titkosított jelszóval, kimenő sorral |
| `shared.py` | Közös HTTP-kezelő, konfiguráció, címellenőrzés, a vezérlők rendszeradatai (`system_info`, `clean_system_info`) |
| `errors.py` | Egységes API-hiba (`ApiFailure`: HTTP-kód, hibakód, mezőhibák) |

Portok fejlesztéskor, csomópontonként (HTTP / WebSocket / szavazás): Otthon 2 `8765` / `8767` / `8790`, Otthon `8775` / `8777` / `8791`, Nyaraló `8785` / `8787` / `8792`; mock felhő `8766`; relayek `127.0.0.1` és `127.0.0.2` címen, `8443` (böngészők), `8444` (otthonok), `8445` (regisztráció). A böngészők a `/browser` WebSocketen kapják a saját jogosultságuk szerint szűrt pillanatképet, nincs polling.

Háttérszálak:

- **Felhőfigyelő** (`watch_cloud`): a gyártói felhő eseményfolyamát (`/events`, SSE) olvassa.
- **Automatizmusok** (`Automations._loop`): időzítések, feltételek, riasztások.
- **Email-sor** (`Mailer`): a kimenő leveleket küldi, újrapróbálással. Mellette az `Accounts` saját kézbesítő szála küldi az értesítéseket emailben és pushban.
- **Adatmásolat** (`replication_loop`): változáskor, legfeljebb másodpercenként, változás nélkül 30 másodpercenként elküldi az adatbázis pillanatképét a tartalék vezérlőknek (kb. 530 KB-ból 190 KB tömörítve, kb. 10 ms).
- **Távoli alagút** (`remote.Tunnel`): relayenként 8 várakozó kapcsolatot tart, amíg a távoli elérés be van kapcsolva.
- **Szülőfigyelő** (`watch_parent`): ha a csomópont leáll (akár kilőtték), a központ is kilép.

## A vezérlő (edge)

A vezérlő (`edge.py`) egy otthon eszközeit kezeli, és egyetlen kimenő WebSocket-kapcsolatot tart a központtal (`/edge?id=…`, Bearer tokennel). A központot az összes, szerepre jelölt csomópont között keresi, előbb ott, ahol legutóbb volt, és csak a legnagyobb epochú központot követi: egy régebbit, például egy hálózati szakadás után visszatérőt, elutasít.

- **Heartbeat:** két másodpercenként, és azonnal minden változáskor elküldi az eszközei állapotát, a parancseredményeket és a saját rendszeradatait. A központ `ack` üzenettel nyugtázza az eredményeket. Ha 7 másodpercig nincs üzenet, a központ offline-nak tekinti a vezérlőt.
- **Parancsok:** a központ `command` üzenetben küldi a sorban álló parancsokat. A vezérlő végrehajtja őket, az eredményt a következő heartbeatben jelenti.
- **Kérés–válasz:** ugyanezen a kapcsolaton kéri le a központ az eszközelőzményeket (`analytics_request`) és az eszközbeállításokat (`settings_request`). A bemondás hangját (`media_clip`) is így küldi a vezérlőnek, a lejátszás parancsa előtt.
- **Valódi eszközök** (`controller/real_devices.py`, a `RealDevices` osztály): a mag (betöltés, lekérdezés, parancsok, állapot) mellett témánként külön részek: `real_live` (élő fényérték, TV), `real_adding` (keresés, kulcsok, felvétel, szimuláció, párosítás), `real_handover` (eltávolítás, védelem, átadás), `real_cameras`, `real_settings`; a közös konstansok a `real_common`-ban.
- **Saját adatok helyben:** az eszközelőzmények (35 nap) és az eszközbeállítások (párosítás, automatikus kikapcsolás, kalibráció) a vezérlő saját SQLite-fájljaiban vannak (`analytics.py`, `device_settings.py`). A központ csak összesítést kér le.
- **Rendszeradatok:** verzió, platform, indulási idő, CPU-hőmérséklet (Linuxon `/sys/class/thermal`-ból, különben `null`) és szabad tárhely %-ban. A központ ellenőrzi és csak memóriában tartja, adminoknak mutatja.

**Csomópont:** a központ szerepére jelölt vezérlők (`config.json` → `cluster.nodes`) `node.py`-ként futnak: a vezérlő mellett egy szavazó szolgáltatást is indítanak, tárolják a központ adatmásolatát (háttérszálon, hogy a lemezírás ne fogja meg a vezérlőt), és szükség esetén elindítják a központot. A `python edge.py --id edge-otthon-2` az első telepített Pi-t indítja (`central_edge_id`, most `edge-otthon-2`), amely induláskor felveszi a szerepet, ha még senkinél sincs.

Az eszközök most szimuláltak (`mock_state.py`, `mock_weather.py`, valamint a `packages/` alatti mock csomagok: lámpa, kapcsoló, időjárás-állomás, Samsung TV). Valódi hardver (Zigbee, Shelly, Matter) még nincs bekötve.

## A központ szerepe és az átvétel

A központ nem egy kinevezett gép, hanem egy szerep, amelyet mindig egy csomópont visel. A központ adatai a tartalékoknál is megvannak, így kieséskor egy tartalék pillanatok alatt átveszi a szerepet; az egész egy SQLite-fájl másolására épül, külön adatbázis-szerver nélkül.

1. **Adatmásolat:** a központ a teljes adatbázist (felhasználók, munkamenetek, jogok, szabályok, titkok) elküldi a tartaléknak jelölt vezérlőknek; azok visszaigazolják a sorszámát. Tartalék alapból minden csomópont; admin kikapcsolhatja, ekkor a másolat törlődik.
2. **Kiesés észlelése:** a vezérlők elvesztik a kapcsolatot, és `failover_seconds` (DEV-ben 6 s) után a legfrissebb másolatú tartalék szavazást kér.
3. **Szavazás:** egy csomópont csak akkor szavaz rá, ha maga is elvesztette a központot, és a jelölt adata nem régebbi a sajátjánál; epochonként egy szavazat. A szerephez az összes csomópont többsége kell, ezért az automatikus átvétel legalább 3 csomóponttal működik, és egy elszigetelt vezérlő sosem indít második központot.
4. **Átvétel:** a nyertes megemeli az epochot, és a másolatból elindítja a központot. A vezérlők és a böngészők megtalálják, a munkamenetek megmaradnak.
5. **A régi központ:** ha visszatér, és más már központ, vezérlőként indul. Ha valahogy mégis központként futna, a nagyobb epoch látásán magától visszalép.

Az átvételt követően az új központ 12 másodpercig vár, hogy a vezérlők visszakapcsolódjanak, majd értesíti az adminokat a vissza nem tért vezérlőkről. **Tervezett átadás** („Legyen ez a központ” gomb): a központ megállítja a módosításokat, elküldi az utolsó állapotot, megvárja, hogy a cél visszaigazolja, majd visszalép; adat nem vész el.

| Esemény | Mért idő (DEV, egy gépen) |
| --- | --- |
| A központ kilövésétől az új központig | kb. 8 s (6 s várakozás + szavazás + indulás) |
| Tervezett átadás | kb. 6 s |
| Elveszhető adat váratlan kiesésnél | az utolsó kb. 1 s változásai |

## Távoli elérés

Kívülről a `https://<otthon>.<domain>` cím éri el az otthont, routerbeállítás nélkül. A központ kifelé tart kapcsolatot a relayekkel; a relay csak a szervernevet (SNI) olvassa ki, a titkosított bájtokat továbbítja, és a TLS a Pi-n ér véget, a Pi saját tanúsítványával.

- **Két relay:** a központ mindkettőhöz relayenként 8 várakozó kapcsolatot tart; ha az egyik kiesik, a másik viszi a forgalmat. Élesben két zónában vagy két szolgáltatónál futnak, a DNS (vagy egy anycast belépési pont) mindkettőre mutat.
- **Központváltás:** a név, a token és a tanúsítvány az adatbázisban van (`remote_access`), így az átvevő központ ugyanazzal a címmel, nagyobb epochhal kapcsolódik; a relay a nagyobb epochot fogadja el. Mérve: kb. 7,5 s alatt jön vissza ugyanazon a címen.
- **A Pi-n belül:** a kérés útvonala alapján a központ HTTP- vagy WebSocket-portjára megy, egy folyamatonkénti titokkal és a böngésző címével kiegészítve; a böngészőtől jövő azonos nevű fejléceket előbb eldobja.
- **Regisztráció:** a Pi a sorozatszámával és a címkéjén lévő kóddal igazolja magát (csak a gyári listán szereplő eszköz regisztrálhat), kulcspárt generál, és a relay ad neki egy 16 karakteres, véletlen címet. A cím nem választható és nem írható át; az „Új cím” után a régit soha nem adják ki újra. DEV-ben a relay saját teszt-kiadóval írja alá; élesben Let’s Encrypt adja (DNS-01).
- **Kiesett relayek:** otthon minden működik tovább a helyi címen, csak a kívülről elérés áll le.

## Adatfolyamok

![egy eszközparancs útja · böngésző, központ, vezérlő](images/command-path.png)

A központ a parancsot csak sorba állítja; sikeres csak a vezérlő visszaigazolása után lesz. Ha 10 másodpercen belül nem jön eredmény, a parancs `expired` lesz, a felület pedig a visszaigazolt állapotra áll vissza. Eszközönként egyszerre egy parancs lehet folyamatban.

A többi fő folyamat ugyanerre épül:

- **Állapotfrissítés:** minden heartbeat, amely változást hoz, lépteti a `revision` számlálót; minden böngésző megkapja a saját jogosultsága szerint szűrt pillanatképet.
- **Felhős eszköz:** a központ HTTP-n küldi a parancsot a gyártói felhőnek, és annak válasza a visszaigazolás (200); az állapotot eseményfolyamból olvassa.
- **Riasztás:** az automatizmusok szála ugyanebből az állapotból dönt, majd értesítést rögzít; a kézbesítő szál küldi ki pushban és emailben.
- **Adatmásolat:** a változás egyúttal felébreszti a másoló szálat; a pillanatkép (`replica`) a vezérlők meglévő WebSocketjén megy, a tartalék `replica_ack`-kal nyugtázza.
- **Kapcsolatvesztés a böngészőben:** helyi címen az oldal minden jelölt csomóponttól megkérdezi (`/api/ping`), nála van-e a központ, és átvált a legnagyobb epochúra; távoli címen ugyanarra a címre kapcsolódik vissza, mert az a szereppel együtt költözik.

## Adatmodell

A központ mindent egy SQLite-fájlban tart: az első telepítés csomópontján `george-home.sqlite3`, a többinél `cluster-data/<azonosító>/george-home.sqlite3`. Ugyanez a fájl a tartalék másolata is, és ebből indul a központ, ha a csomópont megkapja a szerepet. Az eszközöket a `(target, device_id)` pár azonosítja, ahol a `target` a vezérlő azonosítója vagy `cloud`. A táblákat az indulás hozza létre és egészíti ki; külön migrációs eszköz nincs.

| Terület | Táblák | Mit tárol |
| --- | --- | --- |
| Vezérlők és eszközök | `edges`, `controller_names`, `simulated_controllers`, `device_settings`, `rooms` | Élő kapcsolat (`seen`) és utolsó jelentkezés (`last_seen`), eszközlista (JSON), megjelenített nevek, felületen létrehozott vezérlők tokenje, eszköznév és szoba |
| Parancsok | `commands` | Sorban álló és kiküldött parancsok: állapot (`queued`, `delivered`, `completed`, `failed`, `expired`), 10 mp-es lejárat, hiba |
| Felhasználók | `users`, `user_preferences`, `user_widget_layout`, `sessions` | Email, név, sózott jelszóhash, szerep (`admin`/`user`), értesítési csatornák, nézet- és widgetbeállítások; munkamenetek token-hashként, 12 órás lejárattal |
| Hozzáférés | `grants`, `access_requests` | Szint (`view`/`control`) egész vezérlőre (`device_id = ''`) vagy egy eszközre; kérelmek és döntések |
| Értesítések | `notifications`, `push_subscriptions`, `server_keys`, `mail_outbox`, `mail_settings` | Alkalmazáson belüli értesítések, böngészős push-feliratkozások, a push aláírókulcsa, kimenő levelek, a levélfiók titkosított jelszava |
| Automatizálás | `scenes`, `automations`, `automation_runs`, `central_settings` | Jelenetek, feltétel + műveletek (JSON), az utolsó 200 futás, a helyszín koordinátái |
| Központ szerep | `cluster_state`, `cluster_nodes` | Az aktuális központ, az epoch, mióta és miért (indulás, átvétel, átadás), az előző központ; mely vezérlők tartalékok |
| Távoli elérés | `remote_access` | Be/ki, az otthon neve és címe, a relay-token, a tanúsítvány és a kulcsa |
| Felület | `ui_preferences`, `widget_layout` | Régebbi, fiókszintű beállítások (a felhasználónkénti táblák előtti állapotból) |

Csak memóriában él: a vezérlők rendszeradatai, az automatizmusok feltételfigyelése és a sikertelen belépések számlálója. A vezérlők saját fájljai (`mock-state/analytics-*.sqlite3`, `settings-*.sqlite3`) az előzményeket és az eszközbeállításokat tartják. A csomópontok állapota (észlelt epoch, szavazat) a `cluster-data/<azonosító>/node.json`-ban, a másolat verziója a `replica.json`-ban van. A titkok az adatbázison kívül: `dev-secrets.json`, `mail-secret.key`; a tartalékok ezeket is megkapják a másolattal. A relayek közös nyilvántartása (otthon → token) DEV-ben a `relay-data/homes.json`.

## Jogosultságok és biztonság

Két szerep van: az **admin** mindent lát és vezérel, a **felhasználó** csak azt, amire hozzáférést kapott. A hozzáférés szintje `view` (megtekintés) vagy `control` (vezérlés), egész vezérlőre vagy egy eszközre; a kettő közül a magasabb érvényes.

| Mit véd | Hogyan |
| --- | --- |
| Mit lát a felhasználó | Az állapotot a központ felhasználónként szűri (`filter_state`), minden eszköz mellé írja a szintet. A vezérlők rendszeradatait és a központ szerepének részleteit csak admin kapja meg. |
| Mit tehet a felhasználó | Minden parancsnál és módosításnál szintellenőrzés (`require`). Automatizmus a tulajdonosa aktuális jogaival fut, így egy visszavont hozzáférés azonnal hat. |
| Bejelentkezés | PBKDF2-SHA256 jelszóhash sóval. Munkamenet-süti `HttpOnly`, `SameSite=Strict`, 12 óra; távoli elérésnél `Secure` is. A munkamenetek token-hashként az adatbázisban vannak, így újraindítás és átvétel után is megmaradnak. Címenként és email-címenként 15 perc alatt 5 sikertelen próbálkozás után 429. |
| Vezérlők azonosítása | Vezérlőnkénti Bearer token, állandó idejű összehasonlítással. Egy azonosítóval egyszerre egy kapcsolat lehet. |
| Csomópontok egymás között | A szavazás és az állapotlekérés közös kulccsal (`cluster_key`, ennélkül a vezérlőtokenekből származtatva). A központ adatmásolatát (titkokkal) csak tartaléknak jelölt vezérlő kapja. |
| Böngészős WebSocket | Érvényes munkamenet + egyező `Origin` és `Host` fejléc szükséges. A jogosultság minden körben újra ellenőrződik. |
| Távoli elérés | Végponttól végpontig TLS, a relay nem lát bele. Az otthon kihívás-válasszal azonosítja magát a relaynél, a token nem megy át. A központ az alagútból érkező kérést csak a nyilvános néven és HTTPS-originnel fogadja el; a böngésző által küldött belső fejléceket az alagút eldobja. |
| Hálózat | Helyben csak helyi és magánhálózati címről fogad kérést. Fejlesztéskor a vezérlők csak localhostról kapcsolódhatnak; a felület opcionálisan egy LAN-címen is elérhető (`--lan-address`). |
| Titkok | Vezérlőtokenek `dev-secrets.json`-ban; a levélfiók jelszava Fernet-titkosítással az adatbázisban, kulcsa `mail-secret.key`-ben. Web Push csak a böngészőgyártók ismert szervereire megy (VAPID/ES256 aláírás). A letöltött mentés titkokat tartalmaz, csak admin kérheti. |

**Ami még hiányzik az éles használathoz:** helyben nincs TLS (a jelszó és a süti a LAN-on nyitottan halad), nincs tokenforgatás és kétlépcsős belépés, a mock felhő API-ja nem hitelesített, a relay-regisztrációt még nem hitelesíti a Pi címkéjén lévő kód, és a vezérlők még nem futhatnak külön gépen.

## Webes felület

A felület egy React 18 + MUI 6 + TypeScript egyoldalas alkalmazás, npm workspace monorepóban. Buildelés után a központ szolgálja ki statikus fájlként; az adatot REST hívásokból és a `/browser` WebSocket pillanatképeiből kapja.

| Workspace | Tartalom |
| --- | --- |
| `central/` | A központi alkalmazás: bejelentkezés, áttekintés, beállítások, admin oldal, automatizmusok, hálózati térkép, Storybook |
| `shared/ui/` | Közös komponensek és típusok: vezérlőkártya és teljes nézet, eszközwidgetek és teljes nézet, előzmények, eszközbeállítások, téma, fordítások (hu/en) |
| `packages/*` | Eszközcsomagok: minden eszköztípus egy definíciót ad (ikon, widget, állapotszöveg, műveletek) |
| `edge/frontend/` | A vezérlő saját felületének előnézete; még nincs mögötte helyi API |

Fő elemek:

- **Nézetek:** az áttekintés kártyás vagy térképes; a választást a felhasználó beállításai között tárolja a központ (`overview_view`). Az útvonalak hash alapúak: `#/device/…`, `#/controller/…`, `#/settings`, `#/admin/remote-access`.
- **Eszközdefiníciók:** a widget és a teljes nézet a csomag definíciójából épül, így egy új eszköztípus a felület többi részéhez való hozzányúlás nélkül bővíthető.
- **Optimista vezérlés:** a kapcsoló azonnal vált, „Folyamatban” jelzéssel; a végleges állapotot a vezérlő visszaigazolása adja.
- **Hálózati térkép:** Cytoscape.js rajzolja a vonalakat és a csoportokat, külön betöltött csomagban. A csomópontok React-elemek a vászon fölött. Minden vezérlő mögött saját kódból, determinisztikusan generált alaprajz van, a felhő mögött égbolt.
- **Kiesés jelzése:** megszakadt élő kapcsolatnál sáv az oldal tetején, majd automatikus átváltás az új központra; eltűnt vezérlőnél nagy piros riasztás a kezdőoldalon (név, utolsó jelentkezés, megnyitás). Automatikus átvétel után az admin a központváltást is látja; kézi átadásról nincs üzenet.
- **Központ szerep kártya** (admin, a vezérlő teljes nézetében): tartalék be/ki, „Legyen ez a központ”, a másolat frissessége, a központon mentés letöltése.
- **Távoli elérés** (admin oldal): kapcsoló, az otthon neve, a kapott cím és mindkét relay állapota. HTTPS-en a felület a `wss://` WebSocketet ugyanazon a címen éri el.
- **Push:** service worker (`/sw.js`) és a böngésző Push API-ja.

## Automatizmusok, jelenetek, riasztások

Minden szabály a központon fut, internet nélkül. Egy automatizmus = egy feltétel + 1–20 művelet; a riasztás olyan automatizmus, amelynek művelete értesítés.

| Feltétel | Mikor teljesül |
| --- | --- |
| `time` | Adott időpontban, kiválasztott napokon (5 perc türés, pl. újraindítás miatt) |
| `sun` | Napkelte/napnyugta ±180 perc, a helyszín koordinátáiból számolva (alap: Budapest) |
| `device` | Eszközérték: be/ki, elérhetőség, fényerő, időjárás-mérések; „legalább N percig” |
| `controller` | Egy vezérlő offline lesz, legalább N percig |
| `system` | Csak adminnak: egy vezérlő CPU-hőmérséklete vagy szabad tárhelye határérték fölött/alatt; offline vezérlőnél és nem mérhető értéknél nem jelez |

Műveletek: eszköz beállítása, jelenet futtatása, értesítés. A felhasználó csak saját magát értesítheti, az admin az adminokat vagy kiválasztott felhasználókat is.

Működés:

- **Ellenőrzés:** egy háttérszál 2 másodpercenként végignézi a bekapcsolt szabályokat (`tick`), a teljesülteket külön szálon futtatja.
- **Egyszer jelez:** egy feltétel egyszer sül el, amíg igaz marad; ha visszavált, újra jelezhet. A központ indulásakor már igaz feltétel nem jelez; kivétel az átvétel: ott a 12 másodperces várakozás után is offline vezérlő riasztása elküldődik, mert az az előző központ alatt még elérhető volt.
- **Kevesebb parancs:** a jelenet csak azt küldi ki, ami eltér a kívánt állapottól, és megvárja a visszaigazolást (legfeljebb 12 másodperc).
- **Napló:** minden futás eredménye eszközönként megmarad (az utolsó 200).

Értesítési csatornák: alkalmazáson belüli lista, Web Push és email a felhasználó saját levélfiókjával (pl. Gmail alkalmazásjelszóval), a címzett beállításai szerint.

## Fejlesztés, futtatás, tesztek

Fejlesztéskor egy gépen fut minden: négy csomópont (Otthon 2, Otthon, Nyaraló, PC; a `central_edge_id` viszi induláskor a központ szerepét) és két relay. A konfiguráció a `config.json` (`cluster` és `remote` résszel); minden adat (adatbázis, titkok, kulcsok, naplók, a csomópontok másolatai, a relayek nyilvántartása) a `data/` mappában (`data_dir`), a titkokat első indításkor a `tools/setup_dev.py` hozza létre. Az ablakokat a fejlesztő saját `run.py`-ja indítja újra.

| Feladat | Parancs |
| --- | --- |
| Folyamatok indítása | `python edge.py --id edge-otthon-2`, `python edge.py --id edge-otthon`, `python edge.py --id edge-nyaralo`, `python relay.py --name relay-a`, `python relay.py --name relay-b` |
| Felület fejlesztői szerverrel | `npm run dev` (Vite, `5173`-as port, proxy a központhoz) |
| Build (típusellenőrzéssel) | `npm run build` → `central/dist`, amit a központ kiszolgál |
| Komponensminta | `npm run storybook` (`6006`-os port) |
| Python tesztek | `python -m unittest` a `tests/` mappában (58 teszt): fiókok, automatizmusok, vezérlőadatok, mailer, migráció, integráció, központ szerep (szavazás, másolat, átadás), távoli elérés (SNI, azonosítás, epoch, fejlécek) |
| Végponti teszt | `python tests/e2e_smoke.py`: Playwright + Chrome, a teljes felületet végigkattintja, a végén visszaállítja az eszközöket és a beállításokat |
| Átvétel próbája | `python tests/failover_smoke.py --browser`: külön portokon, az adatbázis másolatával kilövi a központot, méri az átvételt, majd visszaadja a szerepet |
| Távoli elérés próbája | `python tests/remote_smoke.py --browser`: két relay, kilövi az egyiket, majd a központot, és ellenőrzi, hogy ugyanaz a cím működik |

A frontendnek még nincs saját egységtesztje; a felületet az e2e teszt és a Storybook-minták fedik le.

## Korlátok és következő lépések

A rendszer most fejlesztői prototípus: egy gépen fut, szimulált eszközökkel. Az éles telepítéshez ezek kellenek, nagyjából ebben a sorrendben:

1. **Több gép:** a csomópontok külön Raspberry Pi-n; a mostani localhost-címek helyett a csomópontok címei, a vezérlő a tokenjét ne a közös adatbázisból olvassa.
2. **Távoli elérés élesben:** domain, két relay két zónában vagy szolgáltatónál, DNS, Let’s Encrypt DNS-01, a regisztráció hitelesítése a Pi címkéjén lévő kóddal, Public Suffix List.
3. **Titkosítás és belépés:** TLS helyben is, tokenforgatás, kétlépcsős belépés.
4. **Valódi eszközök:** illesztők Zigbee/Thread dongle-höz és Wi-Fi relékhéz (pl. Shelly), a meglévő eszközdefiníciós mintára.
5. **Első indítás:** a Pi saját wifije, telepítő varázsló, előkészített Pi-kép (a felhasználói kézikönyv szerint).
6. **Üzemeltetés:** frissítési csatorna a vezérlőknek, automatikus mentés (a kézi mentés és visszaállítás már megvan).
7. **Bővíthetőség:** nyitott API és pluginek.

Eldőlt: a központ SQLite-alapú marad; a szerepváltást a teljes adatbázis másolása és az epoch-alapú szavazás adja. Nyitott kérdések: a relay domainje, szolgáltatója és díjazása; illetve hogy otthon, internetkimaradáskor a távoli címről hogyan jusson a böngésző a helyi címre (a HTTPS-oldal nem hívhat helyi `http` címet).
