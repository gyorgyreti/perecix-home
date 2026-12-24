# Shelly – összevető jegyzet

[English version](NOTES.md)

## Források

1. **Gyártó:** a Shelly nyilvános API-leírása (Gen2+ JSON-RPC): `Shelly.GetDeviceInfo`, `Shelly.GetStatus`, `Switch.Set`; mDNS `_shelly._tcp`.
2. **Home Assistant `shelly`** (`reference/home-assistant/homeassistant/components/shelly`). Csak ötlet, a kódot nem vettük át. Ők a külső `aioshelly` könyvtárra építenek, mi nem.
   - **Felfedezés:** zeroconf `_shelly._tcp` és `_http._tcp` `shelly*` néven.
   - **Csatornák:** több relénél minden `switch:<id>` saját aleszközt kap (`get_rpc_device_info`, `ChildDeviceInfo`). Nálunk ez egyszerűen a csatorna.
   - **Tesztminták:** a `tests/components/shelly/fixtures/2pm_gen3.json` mutatta meg a válaszok alakját (`apower`, `voltage`, `current`, `aenergy.total` Wh-ban, `profile`). A mi `fixtures/plus2pm.json`-unk saját értékekkel készült, ugyanebben az alakban.

## Furcsaságok

- **Redőny profil:** a 2PM `profile: cover` módban a két relé egyetlen `cover:0`; 0.66.0 óta `cover` képesség (a
  `cover_profile` quirk már csak jelzi).
- **Jelszó (digest hitelesítés, `auth_en`):** 0.67.0 óta támogatott. A 401-es válasz kihívására (`WWW-Authenticate` vagy a
  JSON-RPC hiba üzenete) aláírt ismétlés: `ha1 = sha256(admin:realm:jelszó)`, `ha2 = sha256(dummy_method:dummy_uri)`,
  `response = sha256(ha1:nonce:1:cnonce:auth:ha2)`; a `nonce` szám (a fejlécben szövegként jön). A jelszó a rekord
  kulcsa, a diagnosztikában csak az látszik, hogy van.
- **A Gen1 eszközök** (`/relay/0?turn=on`, `/status`) más protokollt használnak. Ez a meghajtó csak Gen2/Gen3 eszközökkel működik.

## Nyitott kérdések

- **A meghajtó vakon készült (`draft`).** Valódi eszközön még nem futott, a minőségi szintje az első próba után emelhető.
- **Push (0.67.0):** WebSocket a `/rpc`-n; egy `src`-vel küldött kérés (védett eszköznél aláírt `Shelly.GetStatus`)
  feliratkoztat. `NotifyStatus`/`NotifyFullStatus`: a vezérlő azonnal újraolvassa; `NotifyEvent`: a gombnyomások a
  bemenet `event` képességébe kerülnek (utolsó esemény, számláló, időpont), ebből indul a „Gombnyomás” automatizmus.
- **A vezérlőbe még nincs bekötve:** a többcsatornás eszközökhöz a vezérlő eszközkezelésének is a csatornamodellre kell állnia (lásd a dokumentum átállás-fejezetét).

## Terv a teljes (HA-szintű) támogatáshoz (2026-11-29)

A funkciólista: `docs/devices-and-features.hu.md` 2. pont (SHELLY-01…28). Szakaszok, mindegyik végén működő, tesztelt
állapot:

1. **Komponens-alapú modell (Gen2/3/4) – kész (0.66.0).** A csatornák az eszköz saját komponenseiből épülnek (`Shelly.GetStatus`
   kulcsai: `switch:N`, `cover:N`, `light:N`, `rgb:N`, `rgbw:N`, `cct:N`, `input:N`, `em:N`, `em1:N`, `pm1:N`,
   `temperature:N`, `humidity:N`, `illuminance:N`, `devicepower:N`, `flood:N`, `smoke:N`, `voltmeter:N`, `sys`,
   `wifi`), ahogy a HA is: alkalmazásonkénti sablon nélkül minden eszköz működik. A `models.json` a termékneveket és
   a hibákat (quirks) adja. Lefedi: 03, 04, 05, 08, 09, 11, 12, 13, 14, 16, 17, 18, 27, 28.
2. **Jelszó (digest, SHA-256) és push (`/rpc` WebSocket: `NotifyStatus`, `NotifyEvent`) – kész (0.67.0).** 02, 06, 10 (a bemenetek
   gombnyomásai automatizmust indítanak).
3. **Szkriptek, virtuális komponensek (`boolean:200`, `number:200`, `enum:200`, `text:200`, `button:200`),
   beállítások (bemenet-zár, LED-mód, áramszünet utáni állapot), megszakító – kész (0.70.0).** 23, 24, 25, S1.
   - Forrás: a Shelly Gen2+ API dokumentációja (Script, Virtual/*, Switch, CB, a Plus Plug S oldalán a PLUGS_UI) és a
     HA `shelly` integrációja (switch.py, number.py, select.py, text.py, button.py, const.py), protokoll-ismeretként.
   - Szkript: `Script.Start`/`Script.Stop` `{id}`, állapot `running` (HA: kapcsoló, beállítás-kategória).
   - Virtuális: `Boolean.Set`/`Number.Set`/`Text.Set`/`Enum.Set` `{id, value}`, `Button.Trigger {id, event:
     "single_push"}` (a HA is ezt küldi). A `meta.ui.view` „label” értéke csak olvasható (HA: érzékelő), a szám
     „slider” nézete csúszka (min/max/lépés/mértékegység), a „field” beírás. A nem azonosító-alakú listaértékek
     (ékezet, szóköz) `option_N` azonosítót kapnak, a parancs visszaalakítja (a katalógus enum-értéke azonosító).
   - Beállítások: `Switch.SetConfig`/`Cover.SetConfig {id, config: {initial_state | in_locked}}`;
     `PLUGS_UI.SetConfig {config: {leds: {mode | night_mode: {enable}}, controls: {"switch:0": {in_mode}}}}` (a gomb
     zárolása = `in_mode: "detached"`). A `plugs_ui` kulcsot `Shelly.GetConfig`-ben `plugs_ui`-ként és `plugs_ui:0`-ként
     is elfogadjuk (a dokumentáció nem mondja meg; a HA `plugs_ui`-t olvas). Valódi dugaljon ellenőrizendő.
   - Megszakító (`cb:N`, Shelly Pro CB): `CB.Set {id, output}`; `safety: true` alatt -110-es hiba („távolról
     letiltva”) → `busy`. A Pro CB „app” azonosítója a dokumentációban nincs: a `models.json` „ProCB” bejegyzése csak
     a szimulált modellé, a valódi eszköz a komponens-alapú modellel a „*” bejegyzéssel is teljesen működik.
   - Beállítás után a vezérlő a konfigurációt is újraolvassa (nem vár a 10 perces gyorsítótárra).
4. **Alvó (elemes) eszközök, Range Extender mögötti eszközök, BLE proxy – kész (0.71.0), a BLE proxy kivételével.** 15, 20.
   - Alvó Gen2+: `sys.wakeup_period` > 0 (a státuszban). Párosításkor (az eszköz ébren van) `Ws.SetConfig {config:
     {enable, server: "ws://<vezérlő>:8789/shelly", ssl_ca: "*"}}`; ébredéskor `NotifyFullStatus` (src = az eszköz
     azonosítója) a vezérlő `OutboundServer`-ére. Alvás közben a meghajtó nem kérdezi (nem ébreszti): az utolsó jelentés
     3 ébredési perióduson át érvényes. A port `GEORGE_HOME_SHELLY_WS_PORT` (alap 8789); ha foglalt, csak ébren olvasható.
     A HA ugyanezt a kimenő WebSocketet használja (a saját `/api/shelly/ws` útvonalán).
   - Range Extender: `WiFi.ListAPClients` → `ap_clients[].mport`; a kliens a kiterjesztő `ip:mport` címén érhető el
     (a 80-as portjára képezve). A vezérlő 5 percenként kérdezi a kiterjesztőket, a talált eszköz „Felfedezve” jelölt.
     A HA kézi felvételt kér hozzá (host + port); mi magunk találjuk meg.
   - BLE proxy (SHELLY-19): szándékosan nincs. A Shelly csak passzív hirdetéseket továbbít; a Triones és a mamaRoo
     kapcsolatot igényel. A BLU eszközök a Shelly saját BTHome-átjáróján át jönnek (`bthomedevice:2xx`,
     `bthomesensor:2xx` – az objektumazonosítók a bthome.io/format szerint –, `blutrv:2xx`).
5. **Termosztát (BLU TRV), szelep, Wall Display / kamera – kész (0.71.0), a kijelző fényereje és a kamera kivételével.** 21, 22.
   - `thermostat:N` (Wall Display): `Thermostat.SetConfig {id, config: {enable | target_C}}`, a `type` (heating /
     cooling) szerint fűtés vagy hűtés. A Wall Display „app” azonosítója a dokumentációban nincs: a `models.json`
     „WallDisplay” bejegyzése a szimulált modellé (a valódi a „*”-gal, komponensek szerint működik).
   - BLU TRV: `BluTRV.Call {id, method: "Trv.SetTarget" | "Trv.Calibrate", params: {id: 0, …}}` (az aioshelly alapján).
     A BLU Gateway Gen3 „app” azonosítója (BluGwG3) sem dokumentált: csak a szimulált modellé.
   - Szelepek: Gen1 Gas `valves[]` és `/valve/0?go=open|close`; Gen2+ virtuális komponensek szerepkörrel (`role`:
     `state` vízszelep, `zone0…5` öntözőzóna, `position` szelepnyitás), ahogy a HA olvassa.
   - A kijelző fényereje (`ui.brightness`) és a kamera nincs a Shelly dokumentációjában: SHELLY-26 „Nem”.
6. **Gen1 (HTTP `/shelly`, `/status`, `/settings`, `/relay`, `/roller`, `/light`, `/color`, `/white`, `/valve`; CoIoT push)
   – kész (0.71.0).** 07.
   - Ugyanaz a link (`ShellyConnection.get`, HTTP Basic „admin” felhasználóval); a meghajtó a tárolt `gen: 1`-ből vagy
     a Gen1 típuskódból (SHSW-25…) tudja. Párosítás: ha nincs `/rpc` (404), `/shelly` (típus, auth), `/status`, `/settings`.
   - CoIoT: 224.0.1.187:5683, kód 30 (periodikus) / 69, a 3332-es opció „TÍPUS#MAC#2”; a vezérlő csak azt veszi ki
     belőle, melyik eszköz szólt, és azonnal újraolvassa (a `G` értékeket nem dekódolja).
   - Az i3 bemeneteinek nyomásai az `event_cnt` növekedéséből (S, SS, SSS, L) lesznek események.
   - A redőny (`go=open|close|stop|to_pos&roller_pos`), a fény (`turn`, `brightness`, `gain`, `red/green/blue/white`,
     `temp`) és a gázszelep (`/valve/0?go=`) paraméterei a Gen1 API ismert alakja szerint: a dokumentáció ezen részeit
     most nem tudtuk végigolvasni, valódi eszközön ellenőrizendők.
7. **Kapcsolásszámláló (SHELLY-27) – kész (0.71.0):** a `switch:N.counts` (`switch_on`, `on_time` másodpercben) diagnosztika.

## Képességfelmérés (2026-12-09)

Forrás: a HA `shelly` integrációja (dev, minden platformfájl: sensor, binary_sensor, switch, number, select, button,
event, update, valve, text, climate, light, cover, camera, fan, media_player, infrared, const, utils). A meghajtó
komponens-alapú (a 2026-11-29-i terv, SHELLY-01…28): egy modell = a komponensei, ezért a táblázat komponensenként
áll; a `models.json` modelljei (33, köztük Gen1) ezekből a komponensekből állnak. Valódi Shelly nincs kéznél.

| Komponens (Gen2+) | HA | Nálunk | Hiány |
|---|---|---|---|
| `switch` | kimenet; P, U, I, kWh, visszatáplált kWh, f, PF, hőmérséklet, bekapcsolások száma és ideje, „küszöb feletti” idő, a kapcsolás forrása, bemenet-zár; hibák: overtemp, overpower, overvoltage, overcurrent | kimenet, P/U/I/kWh, visszatáplált, f, PF, hőmérséklet, számlálók, bemenet-zár, hibák szövegként, `on_above_thr`, `source` (SHELLY-29) | – |
| `cover` | pozíció, lamella (`slat_pos`), kalibrált-e (`pos_control`), mérések, bemenet-zár | Igen | – |
| `light`, `cct`, `rgb`, `rgbw` | be/ki, fényerő, szín, fehér, színhő (`ct_range`), effekt, mérések | Igen (effekt ezeken nincs) | – |
| `rgbcct` | fény, mérések | Igen (SHELLY-30) | – |
| `ledstrip` | fény, háttérszín, sebesség, intenzitás, paletta, következő effekt, irány | Igen (SHELLY-30) | – |
| `input` | gombnyomás-események (le, fel, 1–3×, hosszú), állapot, analóg %, `xpercent`, impulzusszámláló (`counts.total`, `xtotal`, `freq`, `xfreq`) | Igen (a skálázott érték és a számláló: SHELLY-31) | – |
| `em`, `emdata` (Pro 3EM) | fázisonként P, látszólagos P, U, I, PF, f, nulla vezető árama, összesen; energia fázisonként, visszatáplált | Igen (SHELLY-05, `n_current`: SHELLY-32) | – |
| `em1`, `em1data` (Pro EM) | P, látszólagos P, U, I, PF, f; összes energia, visszatáplált | Igen (SHELLY-32) | – |
| `pm1` | P, U, I, kWh, visszatáplált, f, PF | Igen | – |
| `temperature`, `humidity`, `illuminance` | °C, %, lux és szint (sötét / alkony / világos) | Igen (a szint: SHELLY-33) | – |
| `devicepower` | akku %, külső táp | Igen (SHELLY-33) | – |
| `flood`, `smoke` | riasztás, némítás, kábel kihúzva (Flood Gen4) | Igen (SHELLY-33) | – |
| `voltmeter` | feszültség, skálázott érték (`xvoltage`) | Igen (SHELLY-31) | – |
| `motion` | mozgás | Igen | – |
| `presence`, `presencezone`, `occupancy` (Presence Gen4) | tárgyak száma, zónák foglaltsága, jelenlét | Igen (SHELLY-34) | – |
| `cb` | kimenet, biztonsági zár, forrás | Igen (SHELLY-25) | – |
| `thermostat` (Wall Display), `blutrv` | klíma, külső hőmérséklet, szelep %, kalibrálás és hibája, akku, térerő, firmware | Igen (SHELLY-21, a firmware: SHELLY-35) | – |
| virtuális `boolean`/`number`/`enum`/`text`/`button`, `script` | általános + szerepkörök: fagyvédelem, gyerekzár, engedélyezés, töltés indítása, áramkorlát, vízszelep és öntözés, időjárás, átfolyás, víznyomás, víz- és töltési adatok, munkaállapot; ST-802 / ST1820 termosztátok | Igen (SHELLY-22, 23, 36) | – |
| `fan` (Shelly ventilátor) | be/ki, sebesség, mód, boost, fény- és páraszint | Igen (SHELLY-37) | – |
| `cury` (illatosító) | bal/jobb slot, boost, távollét, intenzitás, mód, töltöttség, dőlés-hibák | Igen (SHELLY-37) | – |
| `camera`, `camerazone`, `media`, `ui` (Wall Display) | kamera (RTSP), mozgás, zónák, magánszféra; médialejátszó; a kijelző fényereje, be/ki | Nem | SHELLY-26 |
| `ir` | IR-kód küldése, nyers vétel | Igen (SHELLY-38) | tetszőleges nyers kód beírása |
| `sys`, `wifi`, `cloud`, `storage`, `lora` | firmware (stabil és **béta**), újraindítás, újraindítás kell, üzemidő, utoljára látva, térerő, BSSID, felhő kapcsolat, szabad tárhely, LoRa-modul firmware | Igen (SHELLY-35) | – |
| `plugs_ui`, `powerstrip_ui` | a dugalj és az elosztó LED-módja | Igen (SHELLY-24, SHELLY-29) | – |

Összegzés: a gyakori eszközök (relék, redőny, fény, mérők, érzékelők, H&T, i4, Pro 3EM, Wall Display termosztátja)
HA-szinten megvannak; hiányzik a kamera és a kijelző fényereje
(SHELLY-26).

## A hiányzó komponensek, első rész (2026-12-23, 0.112.0: SHELLY-29…34)

Források: a Shelly Gen2+ API dokumentációja (Switch, LedStrip, RGBCCT, Input, Voltmeter, EM, EM1Data, Illuminance,
DevicePower, Flood, PresenceZone) és a HA `shelly` integrációja (dev), protokoll-ismeretként.

| Kérdés | Dokumentáció | HA | Nálunk |
|---|---|---|---|
| `counts.on_time`, `on_above_thr` | másodperc | másodperc | másodperc (0.111-ig tévesen „perc” állt mellette) |
| `source` | szabad szöveg, teljes lista nincs | kisbetűs szöveg | az ismert szavak hat-hét érthető forrásra vonva, az ismeretlen úgy, ahogy jön |
| LED-szalag effektjei | `ListAllEffects` (lapozva), effektenként a használt beállítások (`controls`) | ugyanez; színt elutasít, ha az effekt nem használ | ugyanez, de a szín ilyenkor egyszínűre (`solid`) vált; a többi, nem használt beállítás elutasítva |
| RGBCCT | `mode: rgb / cct`, `ct` | ugyanez | ugyanez, a `ct` a lámpa határai közé szorítva (`ct_range`, alap 2700–6500 K) |
| Jelenlét | `presencezone:2xx {value, num_objects}` | ez, és a régebbi `presence.num_objects`, `occupancy:N` | mindhárom; a kikapcsolt zóna nem látszik |
| Fényszint `lux` nélkül | a Presence Gen4 csak a szintet adja | – | ilyenkor nincs lux érzékelő |

**Valódi eszközön ellenőrizendő**, mert csak szimulálva próbáltuk:

- SHELLY-29: milyen `source` szavakat küld valójában; a `POWERSTRIP_UI` (dokumentációja nincs, a HA kódja szerint).
- SHELLY-30: az effektlisták lapozása és mérete, a `solid` kulcs, a `temperature` alakja; a `ct_range`.
- SHELLY-31: a mértékegység helye (`xpercent.unit`, `xcounts.unit`, `xfreq.unit`, `xvoltage.unit`).
- SHELLY-32: a nulla vezető árama csak háromfázisú, nulla-lakatfogós mérőn látszik.
- SHELLY-33: a kábelhiba szava (`cable_unplugged`), és hogy a Flood Gen4-nek van-e saját hőmérője.
- SHELLY-34: a zónák azonosítói (200-tól) és a jelzés sebessége.

A `LedStrip` és az `RGBCCTBulbG3` „app” azonosító, a szalag `S-LEDSTRIP` és az izzó `S3BL-RGBCCT` típuskódja nincs a
dokumentációban: csak a szimulált modellé, a valódi eszköz a „*” bejegyzéssel, a komponensei szerint működik.

## A hiányzó komponensek, második rész (2026-12-23, 0.113.0: SHELLY-35…38)

Források: mint az első résznél, és a HA tesztmintái (ST802, ST1820, EV-töltő, FK-06X, Cury) a szerepkörök alakjához; a
mi mintáink saját értékekkel készültek.

- **Firmware:** `Shelly.Update {stage: "beta"}`; `AddOn.Update {timeout}` (LoRa) és `BluTrv.UpdateFirmware {id}`: csak a
  frissítés indulása után válaszolnak, ezért 25 másodpercig várunk rájuk. A béta gombja csak akkor nyomható, ha van béta.
- **Szerepkörök (`role`):** ha van `target_temperature` és `enable`, a virtuális komponensek egyetlen termosztátként
  látszanak (mód = `enable` + `working_mode`; a `ventilation` = csak ventilátor, a `floor_heating` = fűtés, a `boost` módot
  a HA sem ismeri). Bekapcsoláskor előbb a mód, aztán az `enable` megy el. A gyártói szolgáltatás (`owner: service:N`)
  komponensei a szerepkörük nevét kapják két nyelven, a felhasználó saját komponensei megtartják a nevüket.
- **Töltő:** a `phase_info` objektum teljesítménye kW-ban, energiája kWh-ban jön (a HA szerint).
- **Ventilátor:** a gyorsítás csak automatikus módban indul; saját sebesség vagy be/ki kézi módra vált (mint a HA).
- **IR:** a nyers vétel `NotifyEvent` (`component: "ir"`, `event: "raw_receive"`, `timings`), csak ha a `raw_receive`
  be van kapcsolva; az utolsó kód a vezérlő újraindításáig marad meg. A HA nyers kódokat más integrációknak küld; nálunk
  ilyen nincs, a szövegmező (200 karakter) pedig rövid egy nyers kódhoz.

**Valódi eszközön ellenőrizendő:** a LoRa- és a BLU TRV-frissítés lefutása és ideje; a `fw_ver` mező; a termosztátok és a
töltő teljes szerepkörlistája; a fázisok mértékegysége terhelés alatt; a ventilátor és a Cury hibái; az IR-események alakja.
Az ST802, ST1820, EVCharger, WaterValve, FK06X, Fan és IR „app” azonosító csak a szimulált modellé (a valódi XT1-es
termékek közös „XT1” azonosítót adnak): a valódi eszköz a „*” bejegyzéssel, a komponensei szerint működik.
