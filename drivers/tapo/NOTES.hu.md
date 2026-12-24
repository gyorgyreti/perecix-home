# TP-Link Tapo / Kasa – összevető jegyzet

[English version](NOTES.md)

2026-12-03. Források (protokoll-tudásként, kódmásolás nélkül): a Home Assistant `tplink` integrációja (entitások,
beállítási folyamat, szolgáltatások; a protokollt a `python-kasa` csomag adja, az nincs a helyi klónok között), az
openHAB `tapocontrol` kötése (KLAP, AES passthrough, XOR, a felfedezés csomagja) és `tplinksmarthome` kötése (a
régi Kasa XOR-protokoll). Gyártói nyilvános leírás nincs.

## Két JSON-család, három átvitel

| | „smart” (Tapo, újabb Kasa) | „iot” (régi Kasa: HS, KP, KL) |
|---|---|---|
| Kérés | `{"method", "params"}`, több egyszerre: `multipleRequest` | `{"system": {"get_sysinfo": {}}}` modulonként |
| Mit tud | `component_nego` listája (pl. `energy_monitoring`, `auto_off`, `led`) | a `get_sysinfo` mezői (`feature: "TIM:ENE"`, `children`, `light_state`) |
| Elosztó aljzata | `control_child` + `get_child_device_list` | `"context": {"child_ids": [...]}` |
| Átvitel | KLAP (v2), régebbi firmware-en AES passthrough | XOR a 9999-es TCP-porton; újabb firmware-en KLAP (v1) |

- **KLAP v2:** hash = sha256(sha1(e-mail) + sha1(jelszó)); handshake1: 16 véletlen bájt → az eszköz 16 bájtja +
  sha256(saját + eszközé + hash); handshake2: sha256(eszközé + saját + hash). Utána AES-128-CBC: kulcs, IV (12 bájt +
  előjeles 32 bites sorszám) és aláírás a magokból; kérésenként +1 a sorszám (`/app/request?seq=N`).
- **KLAP v1** (régi Kasa KLAP-pal): hash = md5(md5(e-mail) + md5(jelszó)); a két bizonyíték sha256(saját + hash) és
  sha256(eszközé + hash). Az openHAB csak a v2-t tudja; a v1 a python-kasa ismert leírásából.
- **AES passthrough:** a mi RSA-kulcsunk a `handshake`-ben, a válasz a 32 bájtos AES-kulcs és IV PKCS#1 v1.5-tel;
  `login_device` (base64(sha1-hex(e-mail)), base64(jelszó)) → token; minden kérés `securePassthrough`-ba csomagolva.
- **XOR:** minden bájt az előző titkosított bájttal (az első 171-gyel); TCP-n 4 bájtos hossz előtte.
- **Gyári fiókok:** a fiókhoz még nem kötött eszköz üres, `kasa@tp-link.net`/`kasaSetup` vagy `test@tp-link.net`/`test`
  fiókkal enged be (a python-kasa és a gyártó appjai is így próbálják).

**Felfedezés:** UDP 20002 szórás, 16 bájtos fejléc (2-es verzió, hossz, 0x11-es jelzők, sorszám, CRC32 – a CRC-t
0x5A6B7C8D helyén számolják) és `{"params": {"rsa_key": <PEM>}}`; a válasz fejléc + JSON (`device_model`, `mac`,
`device_type`, `mgt_encrypt_schm`). A régi Kasa a 9999-es UDP-re küldött XOR-os `get_sysinfo`-ra felel. A közös
felfedezés ezt a manifest `"query": "driver"` szabályával kéri (a meghajtó `scan_query(port)`-ja adja a bináris
kérdést).

## Döntések

- **Egy meghajtó mindkét családra.** A HA is egy integrációval kezeli; a felhasználónak egy „TP-Link” eszköz. A
  kapcsolat maga dönti el, hogyan beszél az eszköz (KLAP → AES → XOR), a meghajtó pedig a két JSON-ból egy közös
  nézetet csinál (`protocol.normalise_smart` / `normalise_iot`), abból a csatornákat (`protocol.channels`).
- **A képességek a komponenslistából jönnek**, nem a modelltáblából (mint a Shellynél): egy ismeretlen Tapo is azt
  mutatja, amit tud. A `models.json` a terméknevet adja; az utolsó sora (`*`) minden más Tapót/Kasát elkap.
- **A fiók a rekord kulcsa** (JSON: username, password), csak a vezérlőn; a diagnosztikában soha. A meghajtó
  megjegyzi a működő fiókot: a következő eszköz kérdés nélkül bekerül (TAPO-S1); ha egy eszköz fiókja megváltozik,
  és egy másiknál megadják az újat, az első is átveszi (TAPO-S2). Az eszköz beállításaiban „Fiók cseréje” (a HA
  reauth-ja).
- **A szalag effektjei saját effektek** (sorozat és véletlen, ahogy a HA `sequence_effect` / `random_effect`
  szolgáltatása): a gyártó beépített effektjeinek teljes leírása csak a python-kasában van, az nincs nálunk; a
  sajátjaink a szalag „custom” effektjeként mennek, a sebesség a váltások ideje.
- **A régi izzó átmenete** a meghajtóban él (mint a Hue-nál), minden változással elküldve (`transition_period`).
- **Lekérdezés**, nem push (a HA is `local_polling`); a szimulált eszköz a gombnyomását jelzi (`report`).

## Ismert furcsaságok (más projektek hibajegyeiből)

- A KLAP-munkamenet lejár, vagy a gyártó appja / egy hub elveszi: 403 → a kapcsolat egyszer újra bejelentkezik.
- Áramszünet után egyes eszközök csak egy UDP-felfedezés után fogadják a handshake-et (az openHAB ezért küld
  egyet); nálunk a felfedezés 30 s-onként úgyis kérdez.
- A `nickname` és az `ssid` base64-ben jön.
- A P110 `get_energy_usage` teljesítménye mW-ban, az energia Wh-ban; feszültséget és áramot csak az újabbak
  (`energy_monitoring` v2: `get_emeter_data`) adnak.
- Sok hibás bejelentkezés után az eszköz egy időre letilt (-1012): a meghajtó nem próbálgat sokat.

## Fixture-ök

A `fixtures/` válaszai a mockból készültek, a más projektek rögzített mezőnevei szerint; **valódi eszközről még
nincs** (bronze-hoz kell).

## Hub és érzékelők, kültéri dugalj (0.80.0)

- **HA-összevetés (protokoll-tudásként):** a HA `tplink` integrációja (python-kasa „smart” modulok) a H100/H200
  hubot és minden érzékelőjét külön eszközként veszi fel: a hub szirénája (`alarm`, hang, hangerő, időtartam), az
  érzékelők `is_open` (T110), `motion_detected` (T100), `water_alert` (T300), `temperature` / `humidity` és a
  kényelmi figyelmeztetések, a kijelző mértékegysége (T310/T315), és mindegyiknél `battery_low`, `rssi`,
  `signal_level`, `report_interval`. Az S200B gomb eseményeit a HA nem adja ki; mi a gomb eseménynaplójából
  (`get_trigger_logs`) igen.
- **Nálunk a hub egy eszköz:** a sziréna az 1. csatorna, minden érzékelő egy saját csatorna. A csatornaszám az
  érzékelő azonosítójából jön (100–4095), így egy később párosított érzékelő nem tolja el a többit, és az
  automatizmusok a helyükön maradnak.
- **Hívások:** `get_child_device_list` (az érzékelők és állapotuk), `get_child_device_component_list`,
  `control_child` → `get_trigger_logs` {`page_size`: 5, `start_id`: 0} a gombnak, `set_device_info` {`temp_unit`}
  a hőmérőnek; a hubon `get_alarm_configure`, `get_support_alarm_type_list`, `set_alarm_configure`
  {`type`, `volume`, `duration`}, `play_alarm`, `stop_alarm`; az `in_alarm` / `in_alarm_source` a `get_device_info`-ban.
- **A gomb eseményei:** `singleClick` → `single_push`, `doubleClick` → `double_push`, `rotation` a `rotate_deg`
  előjele szerint `rotate_right` / `rotate_left`. Az első olvasás csak megjegyzi, hol tart a napló (a vezérlő
  indulása előtti nyomás nem indít automatizmust), utána minden új bejegyzés növeli a számlálót.
- **°F-es kijelző:** a T310/T315 a mértékegységében küldi a hőmérsékletet; mi mindig °C-ban mutatjuk.
- **Kültéri dugalj:** a P410M egy aljzat, mérővel (a meglévő aljzat-kód); a P400M két aljzata a `control_child`
  útján, mint az elosztóké.
- **Valódi eszközön még nem futott** (a válaszok formája a python-kasa rögzített válaszai szerint).


## KE100 radiátor-termosztátfej (0.82.0)

- **HA-összevetés (protokoll-tudásként):** a HA `tplink` integrációja a KE100-at (a hub `subg.trv` gyereke) climate
  entitásként adja: fűtés / ki, cél- és mért hőmérséklet, a tevékenység (fűt / áll); mellette a hőmérséklet-korrekció
  (number), a gyerekzár (kapcsoló) és az elem (szenzor). Nálunk ugyanez, plusz a kalibrálás látszik a szelep
  állapotában.
- **„Ki” = fagyvédelem:** a fejnek nincs valódi kikapcsolása; a `frost_protection_on` igaz állapotban csak 5 °C-ot
  tart. A climate „Ki” üzemmódja ezt kapcsolja; új célérték megadása fűtésre vált (mint a Tapo app).
- **Hívások:** `control_child` → `set_device_info` {`target_temp`, `frost_protection_on`, `temp_offset`
  (−10…+10, egész), `child_protection`}; az állapot a `get_child_device_list`-ből (`current_temp`, `target_temp`,
  `min_control_temp`, `max_control_temp`, `trv_states`, `battery_percentage`).
- **Összevetve a python-kasa rögzített KE100-válaszaival** (EU és UK, firmware 2.4.0–2.15.0): a mezők és a
  `trv_states` értékei (`heating`, `progress_calibration`; a `shutdown`-t nálunk „csak fagyvédelem” jelzi) egyeznek,
  a korrekció −10…+10 egész. A fejnek további komponensei is vannak (`window_open_detect`, `early_start`,
  `night_mode`, `shutdown_mode`), ezeket a HA nem adja ki; nálunk sincsenek (saját ötletnek jók).
- **Valódi eszközön még nem futott.**

## A H200 hub: a „cam” protokoll (0.82.0)

- **Hiba volt:** a H200-at eddig a H100 modellsora fogta (`H100*|H200*`), de a python-kasa rögzített válaszai
  szerint (H200 EU/US, firmware 1.3.2–1.3.6) a H200 a kamerák protokollján beszél: `SMART.AES.HTTPS` a felfedezésben,
  HTTPS a 443-as porton. Valódi H200-zal nem működött volna.
- **Bejelentkezés:** 1. `login` {`cnonce`, `encrypt_type`: "3", `username`: "admin"} → -40413, benne a készülék
  `nonce`-a és `device_confirm`-ja = SHA256(cnonce + jelszóhash + nonce) + nonce + cnonce (a jelszó hash-e SHA256,
  régebbi firmware-en MD5, nagybetűs hexában); 2. `login` a `digest_passwd`-dal = SHA256(hash + cnonce + nonce) +
  cnonce + nonce → `stok`, `start_seq`. A kulcs és az IV: SHA256("lsk"/"ivb" + cnonce + nonce + SHA256(cnonce + hash
  + nonce))[:16]. A kérések a `/stok=<stok>/ds` címre mennek `securePassthrough`-ként, `Seq` és `Tapo_tag` fejléccel
  (SHA256(SHA256(hash + cnonce) + törzs + seq)). Ha a készülék nem a "3"-as titkosítást kéri: MD5-ös, titkosítatlan
  munkamenet. -40404: a készülék egy ideig nem enged be (túl sok próba).
- **A felhasználó „admin”, a jelszó a TP-Link-fiók jelszava;** kötetlen készüléknél a gyári `admin` / a python-kasa
  által rögzített második alapjelszó.
- **A tanúsítványt nem ellenőrizzük:** minden Tapo-készüléknek saját, magának aláírt tanúsítványa van (a gyártó appja
  és a többi projekt is így csatlakozik, helyi hálón). Egyes régi firmware-ekhez a régi titkosítási készletek is kellenek.
- **„cam” JSON:** `multipleRequest` {`requests`: [{`method`: "getDeviceInfo", `params`: {`device_info`: {`name`:
  ["basic_info"]}}}, …]}; a sziréna `getSirenConfig` / `setSirenConfig` {`siren`: {`siren_type`, `volume` ("1"–"10",
  szövegként), `duration`}}, `setSirenStatus` {`siren`: {`status`: "on"/"off"}}; a LED `getLedStatus` /
  `setLedStatus`; az érzékelők `getChildDeviceList` / `getChildDeviceComponentList` {`childControl`: {`start_index`}},
  és `controlChild` {`childControl`: {`device_id`, `request_data`: <smart kérés>}} → `response_data`. Az érzékelők
  válasza ugyanaz a smart forma, mint a H100-nál, így a kódjuk közös (`cam_hub_reads` a hub válaszait a H100 alakjára
  hozza).
- **Nincs:** újraindítás (a python-kasa és a HA sem ismer rá hívást), a hub felhőállapota; a H200-hoz párosított
  kamerák és csengők (a CAM-H3 része).
- **Valódi eszközön még nem futott.**

## Robotporszívók (0.82.0)

- **HA-összevetés (protokoll-tudásként):** a HA `tplink` integrációja a python-kasa porszívó-moduljait adja ki:
  vacuum (start, pause, return home, locate, fan speed, állapot), akkumulátor, hiba, a mostani takarítás területe /
  ideje / haladása, a takarítási napló (utolsó és összes), takarítási körök (number), szőnyeg-turbó (switch), mop és
  vízmennyiség, porgyűjtő (ürítés gomb, automatikus ürítés és módja), hangerő, kopóalkatrészek (hátralévő idő +
  nullázó gomb), gyerekzár. Nálunk ugyanez; a térkép, a szobák, a zónák a Tapo appban maradnak (a HA-ban sincsenek).
- **Átvitel:** HTTPS a 4433-as porton. Újabb firmware: KLAP (ugyanaz, mint HTTP-n az aljzatoknál, csak TLS-ben);
  régebbi (pl. RV20 Max Plus 1.0.7, a felfedezésben `AES` + `is_support_https`): `login` {`username`: e-mail,
  `password`: a jelszó md5-je nagybetűs hexában} → `token`, utána sima smart JSON a `/app?token=` címre. A legújabb
  RV20-firmware (1.3.0) `TPAP`-ot jelez: ezt a python-kasa sem ismeri, helyben nem vezérelhető (a modell súgója
  megmondja).
- **Hívások:** olvasás `getVacStatus` (`status`: 0 áll, 1 takarít, 2 térképez, 4 hazamegy, 5 tölt, 6 feltöltve,
  7 szünet, 8 levéve, 100 hiba; `err_status` lista), `getCleanInfo`, `getCleanAttr` {`type`: "global"} (`suction`,
  `cistern`, `clean_number`), `getCarpetClean`, `getAreaUnit` (0 m², 1 ft², 2 ping), `getBatteryInfo`,
  `getConsumablesInfo` (percek), `getMopState`, `getVolume`, `getCleanRecords`, `getDustCollectionInfo`,
  `getChildLockInfo`; írás `setSwitchClean` {`clean_mode`: 0, `clean_on`, `clean_order`, `force_clean`},
  `setRobotPause`, `setSwitchCharge`, `playSelectAudio` {`audio_type`: "seek_me"}, `setCleanAttr`, `setCarpetClean`,
  `setVolume`, `setChildLockInfo`, `setSwitchDustCollection`, `setDustCollectionInfo`, `resetConsumablesTime`
  {`reset_list`: [`roll_brush`, …]}.
- **Szünet hazafelé:** a gép hazaútját a `setSwitchCharge` false állítja le (mint a python-kasa); szünetből az
  Indítás folytat (`setRobotPause` false), nem kezd újat.
- **Kopóalkatrészek élettartama** a python-kasa szerint: hengerkefe 400 h, oldalkefe 200 h, szűrő 200 h, érzékelők
  30 h, töltőérintkezők 30 h.
- **Valódi eszközön még nem futott;** a válaszok formája a python-kasa rögzített válaszai szerint (RV30 Max US 1.2.0,
  RV20 Max Plus EU 1.0.7 / 1.3.0).

## Kamerák (0.82.0)

- **HA-összevetés (protokoll-tudásként):** a HA `tplink` a python-kasa `smartcam` moduljait adja ki: camera
  (élőkép ffmpeg-gel a kamerafiókkal), privacy mode (lens mask), a detection-kapcsolók (motion, person, pet,
  vehicle, bark, meow, glass, baby cry, tamper, line crossing), az utolsó riasztás ideje, pan/tilt lépésgombok és
  preset-választó, siren, LED, battery. Nálunk ugyanez, plusz pozíció mentése / törlése és eseménykép.
- **Átvitel:** a H200-zal közös cam-család (HTTPS 443, kétlépéses login, securePassthrough). A motor lépése egyedül
  küldött `{"method": "do", "motor": {"move": …}}`, minden más multipleRequest-ben.
- **Kép:** a kamera nem ad kép-címet: az RTSP-videó első képét a PyAV (FFmpeg-könyvtárak wheelben) vágja ki és
  teszi JPEG-gé (`drivers/_core/frames.py`, ~0,3 s helyben). A kamerafiók (Tapo app → Kamerafiók) a vezérlő saját
  fájljában van (`tapo-camera-settings.json`), nem a kulcsban (az legfeljebb 200 karakter): másik vezérlőre
  költözéskor újra meg kell adni.
- **Esemény:** a `getLastAlarmInfo` ideje minden olvasáskor; a mozgás közben tovább nő, ezért a kép legfeljebb
  30 mp-enként készül. A típus eddig csak „motion” volt látható.
- **Hiányzik:** a csengők csengetés-eseménye (helyben senki nem olvassa még), a kamera pozíciója (nem mondja meg),
  valódi kamerán még nem futott.

## Képességfelmérés (2026-12-09)

Mérce: a Home Assistant `tplink` integrációja (python-kasa modulok; entitáskulcsok: sensor, binary_sensor, switch,
number, select, button, light, fan, climate, camera, siren, vacuum). Valódi eszköz nincs kéznél, csak a protokoll és
a mock. A sorok azonosítói a `docs/devices-and-features.hu.md` 11. részében vannak.

| Terület (HA kulcs) | Modellek nálunk | Nálunk | Sor |
|---|---|---|---|
| `state`, `led`, `child_lock`, `auto_update_enabled` | minden aljzat, kapcsoló, izzó | Igen | TAPO-01, 16–18 |
| `current_consumption`, `consumption_today/this_month/total`, `voltage`, `current` | P110/P110M/P304M/P400M/P410M, HS110/KP115/HS300 | Igen | TAPO-09–11 |
| `on_since`, `auto_off_enabled/minutes/at` | aljzat, kapcsoló, dimmer | Igen | TAPO-12, 13 |
| `power_protection_threshold`, `overloaded`, `overheated` | P110M, P304M | Igen | TAPO-14, 15 |
| `rssi`, `signal_level`, `ssid`, `cloud_connection`, `device_time`, `reboot` | mind | Igen | TAPO-19–22 |
| light: fényerő, `hs`, színhőmérséklet, `effect`, `light_preset`, `smooth_transition_on/off` | L510/L530/L920, S500D, HS220, KL130 | Igen | TAPO-03–08 |
| hub: `alarm`, `alarm_sound/volume/duration`, `alarm_source` (siren) | H100, H200 | Igen | TAPO-30 |
| `is_open`, `motion_detected`, `water_alert`, `temperature`, `humidity`, `*_warning`, `battery_low`, `report_interval` | T110, T100, T300, T310/T315 | Igen | TAPO-31–36 |
| `water_alert_timestamp` (az utolsó szivárgás ideje) | T300 | Igen (2026-12-10, szimuláltan) | TAPO-60 |
| S200B/S200D gombesemények | S200B/S200D | Igen | TAPO-35 |
| climate (KE100): cél- és mért hőmérséklet, `frost_protection`, `temperature_offset`, `child_lock`, akku, HVAC action | KE100 | Igen | TAPO-37–40 |
| hub `pair` / `unpair` gombok (új érzékelő párosítása, levétel) | H100, H200 | Igen (2026-12-10, szimuláltan) | TAPO-58 |
| vacuum: start/pause/return/locate, `fan_speed`, `clean_count`, `carpet_boost`, mop, porgyűjtő, kopóalkatrészek és nullázásuk, takarítási adatok, `vacuum_error`, hangerő | RV30 Max, RV20 Max Plus | Igen | TAPO-42–48 |
| camera: élővideó, kép, `privacy`, `motion/person/tamper/baby_cry…_detection`, `last_alert`, pan/tilt gombok, pozíciók | C210, C425 | Igen | TAPO-50–55 |
| `pan_step`, `tilt_step` (a lépés mérete számként) | C210 | Igen (2026-12-10, szimuláltan) | TAPO-59 |
| siren, LED, akku (kamera) | C425 | Igen | TAPO-55 |
| fan (`Module.Fan`, sebesség 1–4), `fan_sleep_mode` | Kasa KS240 (ventilátor + lámpa fali kapcsoló) | **Nem** (nincs modell) | TAPO-56 |
| `pir_enabled`, mozgás, környezeti fény (`ambient_light`) | Kasa ES20M, KS200M/KS220M | **Nem** (nincs modell) | TAPO-57 |
| a HA további modelljei (Tapo L900/L630, S505D, KP303/KP400/EP40, KS205/KS225, további kamerák és a D230 csengő) | – | **Részben** (az „egyéb” modellsor a közös modulokat érti; saját szimulált modell nincs) | TAPO-61 |

Saját ötlet a HA-n túl: a hub-párosítást a felület lépésről lépésre vezesse (a HA csak egy gomb).

### TAPO-58…60 (2026-12-10)

Forrás (csak ismeretként): a python-kasa `smart/modules/childsetup.py`, `smartcam/modules/childsetup.py`,
`smartcam/modules/pantilt.py`, `smart/modules/waterleaksensor.py`, `smart/smartdevice.py` („unpair” gomb); a HA
`tplink` `number.py` és `button.py` sora.

- **TAPO-58, párosítás:** H100 (smart): `get_support_child_device_category` → `begin_scanning_child_device` →
  `get_scan_child_device_list` (`{"scan_list": <a kategóriák>}`) → `add_child_device_list` (a talált lista); levétel:
  `remove_child_device_list` (`{"child_device_list": [{"device_id"}]}`). H200 (cam): ugyanez a
  `getSupportChildDeviceCategory`, `startScanChildDevice`, `getScanChildDeviceList`, `addScanChildDeviceList`,
  `removeChildDeviceList` hívásokkal, `{"childControl": {...}}` paraméterekkel (a kategórianevek, az „ipcamera”
  „camera”-ként). A python-kasa 10 s-ot vár a keresés és a lista között. Nálunk nincs várakozó szál (a Dev Tool
  böngészős Pythonjában nincs szál): a gomb elindítja a keresést, és a hub következő olvasásai kérdezik le, mit
  talált. A talált érzékelőt azonnal felveszi („added”); ha 10 s alatt nincs találat, az állapot „none_found”.
  Bizonytalan (valódi hubon még nem futott): egy egyszerre párosított második érzékelő az elsővel együtt csak akkor
  kerül be, ha addigra a hub listáján van; különben a gombot újra kell nyomni.
- **TAPO-59, lépés:** a kamera nem tud lépésméretet: a `pan_step` / `tilt_step` a kliensé (alapból 30° és 10°), és a
  `do.motor.move` `x_coord` / `y_coord` értékeként megy. Nálunk a vezérlő őrzi meg, a `ptz` képesség `steps`
  opciójaként (relatív lépés, 1,0 = 180°) jut a felülethez, és a nyilak, a billentyűk ezt küldik. A képre kattintásos
  forgatás nem lépés: annyit forgat, amennyit a kattintás helye kíván.
- **TAPO-60:** a T300 `trigger_timestamp` mezője (Unix-másodperc; az első szivárgás előtt nincs); a vezérlő helyi
  idejében mutatjuk.
