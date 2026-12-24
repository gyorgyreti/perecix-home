# Xiaomi kamerák – összevető jegyzet

[English version](NOTES.md)

A Xiaomi (Mi Home) Wi-Fi kamerák bekötése: a Xiaomi-fiók, a MIoT-beállítások (miIO a helyi hálózaton, a felhő
tartalékként), és a videó a kamerától közvetlenül (MISS a CS2 átvitelen). A funkciólista és a kör:
`docs/devices-and-features.hu.md` 19. pont (XMC-01…30).

## Források

1. **Gyártó:** nyilvános protokoll-leírás nincs. A beállítások a MIoT-specifikációból (miot-spec.org, a két kamera
   spec-je 2026-12-08-án: `chuangmi.camera.046c04`, `chuangmi.camera.075ae1`): siid/piid, értékek, írhatóság.
2. **Mások megoldása (csak protokoll-ismeret, kód nincs átvéve):**
   - Home Assistant hivatalos `ha_xiaomi_home`: OAuth-os fiók, a spec-ből entitások; élőkép nincs („by design”).
   - `hass-xiaomi-miot` (HACS): jelszavas fiók-belépés (serviceLogin → serviceLoginAuth2, a kód e-mailben / SMS-ben,
     `identity/list`), az aláírt API-hívások (RC4, SHA-1 aláírás, `_nonce`), a felhős mozgásklipek; élőkép csak egy
     nyitott PR-ban, go2rtc-vel.
   - go2rtc `xiaomi` forrása: a MISS-ről és a CS2-ről ez a legpontosabb leírás (a `miss_get_vendor` hívás, az X25519 +
     NaCl-box kulcs, a ChaCha20 nonce, a CS2 LAN_SEARCH / PUNCH / READY / DRW / DRW_ACK keretei, a MISS parancskódjai,
     a 32 bájtos médiafejléc, a motorparancs, a hangszóró).
   - python-miio: a miIO csomag (Hello, AES-128-CBC a token MD5-jével, md5 ellenőrzőösszeg).
3. **Hibajegyek:** captcha a jelszavas belépésnél (felhős IP-ről gyakoribb); a kód csak az első belépéskor kell, a
   pass token után nem; a régi (2017–2019) kamerák TUTK-ot beszélnek, nem CS2-t; egyes kamerák csak CS2 TCP-n
   válaszolnak; a hangszóró kodekje modellenként más (PCMA vagy Opus).

## Összevetés és döntések

| Kérdés | Mások | Mi |
|---|---|---|
| Élőkép | HA: nincs; go2rtc: saját MISS-kliens | Saját MISS/CS2-kliens (`camera.py`), go2rtc nélkül: a kamerakapu (`drivers/_core/streams.py`) közvetlenül olvassa (`{"reader"}` forrás), nincs külön folyamat és RTSP-kerülő. |
| Fiók | HA: OAuth (a hivatalos), jelszó (miot) | Jelszó + kód: az OAuth-hoz a Xiaomi-alkalmazás regisztrációja kellene. A kódot nem tároljuk; a pass tokennel a következő belépés kód nélkül megy. |
| Régió | HA: a felhasználó választja | Mind (de, cn, us, sg, ru, in, i2, tw) végig, az EU-val kezdve; a talált régiót a kamerához megjegyezzük. |
| Videókulcs | go2rtc: minden kapcsolódáskor kéri | A felhőtől, 6 órára megtartva (KEYS_FOR); ha a kamera nem fogadja el, egyszer újat kér. |
| Beállítások | HA: felhőn (hivatalos), helyi miIO (miot) | miIO a helyi hálózaton a tokennel, ha nem válaszol: a felhőn át. |
| Két lencse | go2rtc: `?channel=2` | A 2. lencse a 2. csatorna kamerája; a kulcsa `<eszköz>~2` (`drivers/_core/camera.camera_key`), a kamerakapu, a felvételek, az előtöltés ezzel mennek; általános, nem csak Xiaomi. |
| Forgatás | HA: nincs | MISS motorparancs (`0x112`, balra / jobbra / fel / le), egy kattintás 1–3 lépés 0,4 s-onként, a videó kapcsolatán. |
| Beszéd | go2rtc: a kamera hangjának kodekjével | Opus (PyAV libopus, 8 kHz mono, 20 ms), ha a kamera Opust küld, különben A-law. |

## Furcsaságok

- A C200 és a C300 HD-minősége a `videoquality` 3, a többié 2 (`protocol.HD_THREE`).
- A 2. lencse indítása: `{"videoquality": -1, "videoquality2": q}`.
- A CS2 keret hossza 2 bájt: a nagy kulcsképek több DRW-keretben jönnek (a mock is így küld UDP-n és TCP-n).
- UDP-n minden DRW-keretet nyugtázni kell, a parancsokat nyugtáig újra kell küldeni, a médiát sorrendbe kell rakni.

## Összevetés a go2rtc forrásával (2026-12-08, `../reference/go2rtc`, 41e43dc)

Soronként átnézve: `pkg/xiaomi/cloud.go`, `crypto/`, `miss/client.go`, `miss/producer.go`, `miss/backchannel.go`,
`miss/cs2/conn.go`, `internal/xiaomi/xiaomi.go`, `DEVICES.md`. Ami ebből nálunk hiányzott vagy eltért, és javítva:

- **A kamera válaszainak kódja little-endian** (a mienk big-endian): a valódi kamera belépési válaszát nem ismertük
  volna fel. Most `parse_command` little-endian; a belépésnél (mint a go2rtc) az eredmény szövege dönt.
- **UDP-nyugta csak a megtartott keretre:** ha a sorrendező puffer tele van, a keret nyugtázatlan marad, és a kamera
  újraküldi (nálunk elveszett volna, és a kép szétesik).
- **A hangszóró:** A-law 40 ms-os (320 bájtos) darabokban; modellenként más kodek (`isa.camera.hlc6`, `df3`,
  `isc5c1`: 16 bites PCM; `chuangmi.camera.72ac1`: Opus); a beszéd a kamera hangjának kodekjével indul (ha
  még nem jött hang, legfeljebb 2 s-ot vár rá); a hangszóró nyitása után legfeljebb 1 s várakozás (a go2rtc 1 s-ot
  alszik); a `SPEAKER_START` üres törzzsel megy.
- **Opus a hangszóróra, ahogy a kamera maga küldi** (a valódi CW100-on olvasva, 2026-12-09): a CW100 hangja Opus
  (1032), flags `0b10011000` (16 kHz), ~305 bájtos csomagok, TOC `0xba`: config 23 = CELT wideband 20 ms-os
  keretek, kettő egy csomagban (40 ms). A böngészőé (8 kHz, 20 ms, egy keret) mellett a CW100 néma maradt; most
  16 kHz-re duplázva, libopus „lowdelay” (CELT), 40 ms-os csomagok (`sound.OpusEncoder`) minden Opus-kamerának.
  A go2rtc a 72ac1-nél két 20 ms-os keretet fűz egybe, a többinek a böngésző csomagjait adja tovább.
- **A CW100 a titkosított választ (`0x1001`) big-endian írja** (a többi kódját little-endian): így a
  `SPEAKER_STARTED` (0x107) elveszett. A `0x1001` most mindkét bájtsorrendben az.
- **Lezáráskor előbb `VIDEO_STOP`**, aztán CS2 `CLOSE` (a kamera kevés folyamhelyét így azonnal felszabadítja).
- **Médiaidő modellenként:** `loock.cateye.v02` (és a TUTK-os `df3`, `isc5c1`) idő nélkül: a vezérlő órája;
  `yunlu.door.sd2106` mikroszekundum.
- **Kukucskáló-csengő (`.cateye.`):** a kapcsolódás előtt a felhőn át felébresztjük (`/home/rpc/<did>`, `wakeup`).
- **Etetők (`.feeder.`)** kamerája is kamera.
- **A belépés `skipUrl` megerősítő oldala:** egyszer követjük; a pass tokenes belépés `ssecurity`-je az átirányítás
  fejlécéből is jöhet (eddig hibának vettük, ha az első válaszban nincs).
- **A mock** a C200-at TCP-n adja (a go2rtc listája szerint a valódi `cs2+tcp`, H.265 + Opus); a CW100 `cs2`,
  H.265 + Opus.

Második kör (ugyanaznap, a go2rtc tesztjeivel együtt), javítva:

- **A CS2-üzenet saját hossza:** a go2rtc nem bízik benne, a beérkezett datagram / TCP-keret méretét veszi; mi a
  hossz-mező szerint vágtunk (egy eltérő mezőjű kamera adatot vesztett volna). Most mi is a beérkezett méretet.
- **A belépés vége:** a go2rtc a user id-t és a pass tokent is megköveteli; mi csak a service tokent és az
  `ssecurity`-t néztük.
- **A hangszóró nyitása után mindig 1 s** (a go2rtc is ennyit vár, válasz ide vagy oda): ami előbb jön, elveszhet.
- **Eszközlista lapozva** (`has_more`, `max_did`): 200-nál több eszközű fiókban is megvan a kamera.
- **HD = 3** a `isa.camera.hlc9a` és a `mxiang.camera.mod11` modellen is (a go2rtc eszközlistájának megjegyzései).

Eltérés, szándékosan meghagyva:

- UDP-n csak a kamera IP-címéről jövő csomagot fogadjuk el (a go2rtc bármelyik címről, ha legalább 8 bájt): egy
  idegen gép ne zavarhassa a folyamot. Ha egy valódi kamera más címről válaszolna, ez kiderül a próbán.
- A beszéd végén `SPEAKER_STOP`-ot küldünk (a go2rtc nem küld semmit, csak a kapcsolat zárul).
- **A forgatás parancsa** (`0x112`, `{"operation": 1–4}`): a go2rtc-ben csak a kód szerepel, a törzse nincs;
  a mienk nem a go2rtc-ből van, és valódi kamerán még nincs igazolva: a C200-on az első próba.

Egyezik: a fiók lépései (serviceLogin, serviceLoginAuth2, a kód `identity/list` → `verify…` → `send…Ticket` →
`verify` a jeggyel), az aláírt API-hívás, a `miss_get_vendor`, a NaCl-box kulcs és a ChaCha20 nonce, a CS2
kézfogás, a DRW / DRW_ACK / PING / PONG, a TCP keretezés, a sorrendezés (250 keret), a 2. lencse parancsa, a C200 /
C300 HD-értéke (3), a motorparancs (a go2rtc-ben nincs; a mienk az app forgalmából).

Eltérés, szándékosan: a videókulcsot 6 órára megtartjuk (a go2rtc minden kapcsolódáskor kéri), elutasításkor
egyszer újat kérünk; a kód-ellenőrzés `trust=true` (a gép megbízható, ritkábban kér kódot; a go2rtc `false`).

A harmadik összevetésből átvéve: a captcha képe és beírása (a kép és az `ick` süti lekérése, a szöveg a következő
belépés `captCode`-jában, vagy a kódküldésnél az `icode`-ban), és hogy hova küldte a Xiaomi a kódot (a maszkolt e-mail
vagy telefonszám a „Ellenőrző kód” mező alatt). Amíg a kód vagy a captcha függőben van (10 percig, ugyanazzal a
jelszóval), a háttér nem lép be újra: az új kódot küldene, vagy új képet adna, miközben a felhasználó az előzőt írja.

A negyedik összevetés (a go2rtc tesztjei: `cloud_test.go`, `cs2/conn_test.go`, és a CS2 worker újra) alapján: az
olvashatatlan üzenet (idegen datagram, sérült elem) eldobva, nem bontja a kapcsolatot; az ismeretlen csatorna kerete
nyugtázva (UDP), de nem tárolva; egyszerre egy parancs (a go2rtc `cmdMu`-ja), és csak a parancscsatorna nyugtája
számít (a hangszóróé nem); TCP-n egész keretek több szálból is (írási zár); a törlő süti (`Max-Age=0`) nem írja felül
a jót; a „no available vendor support” (régi, legacy kamera) „nem támogatott”, nem protokollhiba. A belépés lépései
(megerősítő oldal egyszer, a kód utáni pass tokenes út, a captcha a belépésnél és a kódküldésnél) hamis Xiaomi-oldalakkal
tesztelve (`CloudLoginTest`).

A go2rtc-ben megvan, nálunk nincs (lásd a nyitott kérdéseket): a TUTK-os és a régi
(legacy, `devicepass`) kamerák; a hubon át elérhető akkus kamerák (`mxiang.camera.mwc10` + `subdid`); a kamera
hangja a képpel (a mintavétel a fejléc jelzőbitjeiből: 8 vagy 16 kHz; Opusnál 48 kHz, 40 ms-os csomagok).

## Képességfelmérés: Mi 360° Camera (1080p), `chuangmi.camera.026c02` (2026-12-09)

Termék: Mi 360° Camera (1080p), MJSXJ10CM; Kínában „小米智能摄像机云台版SE+” (Smart Camera PTZ Version SE+), 2021.
1920×1080, 110°-os látószög, F2.1, microSD 32 GB-ig, beltéri, mikrofon és hangszóró, 360°-ban forgatható (a dőlés
szögét a gyártó nem adja meg). Források: a mi.com adatlapja és GYIK-ja (KA-06538), a go2rtc eszközlistája és #1982-es
hibajegye („PTZ Version SE+”, cs2), a homebridge-xiaomi-go2rtc README-je (MJSXJ10CM = 026c02; 16 kHz-es hang; a PTZ
lépései), a hass-xiaomi-miot #1676 (ott nincs élőkép), a MIoT spec (`urn:…:chuangmi-026c02:2`). Egy harmadik projekt
C300-nak írja: téves (a C300 `xiaomi.camera.c01a01`).

A valódi kamera, csak olvasva (helyi miIO), firmware 4.3.2_0436:

| Funkció | MIoT | Értékek | A valódin | Nálunk |
|---|---|---|---|---|
| Be/ki (alvás) | 2.1 | bool | be | kamera be/ki |
| Kép 180°-kal | 2.2 | 0 / 180 | 0 | kapcsoló |
| Éjjellátó | 2.3 | 0 be, 1 ki, 2 automata | 0 | választó |
| WDR | 2.5 | bool | ki | kapcsoló |
| Színes kép gyenge fényben | 2.6 | bool | be | kapcsoló |
| Felvétel a kártyára | 2.7 | 0 mindig, 1 mozgásra, 2 soha | 0 | választó |
| Mozgáskövetés | 2.8 | bool | ki | kapcsoló |
| Időbélyeg a képen | 2.9 | bool | be | kapcsoló |
| Állapotjelző fény | 3.1 | bool | ki | kapcsoló |
| Kártya állapota | 4.1 | 0–7 | 1 (nincs kártya) | diagnosztika |
| Kártya teljes / szabad / foglalt helye | 4.2–4.4 | KB (lásd lent) | 2304 / 0 / 2304 kártya nélkül | GB, csak ha van kártya |
| Formázás, kiadás | 4 A1, A2 | művelet | – | gomb, megerősítéssel |
| Mozgásérzékelés | 5.1 | bool | be | a kamera beállítása |
| Riasztási köz | 5.2 | 0–30 perc | 5 | csúszka |
| Érzékenység | 5.3 | 0 alacsony, 1 magas | 0 | választó |
| Figyelés kezdete / vége | 5.4 / 5.5 | „HH:MM:SS” | 00:00:00 / 23:59:00 | időmező (HH:MM) |
| Forgatás, döntés | CS2 0x112 | operation 1–4 | nem próbáltuk (mozgatná) | nyilak |
| Kép, beszéd | CS2 | H.265 20 kép/s, A-law 16 kHz | megy | megy |
| Gyártói adatok | 1.1–1.4 | szöveg | -4003 | a firmware a miIO.info-ból |
| Google / Alexa stream | S7, S8 | felhős | 7.9 = 8.9 = 1 | nem kell (helyi kép van) |
| Nem dokumentált | 9.1–17.1 | ? | válaszolnak (pl. 13.1 = 67) | nem használjuk |

Furcsaságok: kártya nélkül is 2304-et mond a teljes és a foglalt helyre (ezért csak 0/2 állapotnál mutatjuk). A
méret KB: a xiaovv kamera specje kiírja („存储总空间(KB)”), és egy valódi chuangmi kamera 30294016-ot mond egy 32 GB-os
kártyára (hass-xiaomi-miot #548). A hang A-law 16 kHz-en (640 bájtos darabok, 16000 bájt/s), a jelzőbitek
(0b10011000) ezt helyesen mondják: `protocol.sample_rate()` jól olvassa; a kamera hangjánál (XMC-29) ebből kell venni.
A PTZ egy vízszintes lépése kicsi (≈3 egység), egy függőleges nagyobb (≈9) a homebridge plugin szerint.

A C200 és a CW100 ugyanígy felmérve a specjükből (a valódin még nem): a C200 2.9-e helyi tárolás, a riasztási köze
1–30, az éjjellátónak 3–5-ös értékei is vannak (infra / színes / okos váltás); a CW100 felvételi módja fordított
sorrendű (0 soha, 2 mindig), 12 kártyaállapota, háromfokú érzékenysége, újraindítása, torzításjavítása, MI-kerete,
hang- és fényriasztása van, a hátralévő felvételi idő (3.6) és az ismétlődés (5.6) formája ismeretlen (XMC-31).

## Képességfelmérés: Xiaomi Outdoor Camera CW100 Dual, `chuangmi.camera.075ae1` (2026-12-09)

Termék: kültéri, két lencse, lencsénként 2304×1296, H.265, microSD 16–256 GB, 2,4 GHz Wi-Fi, Bluetooth 5.2 (mi.com
adatlap; a mi.com oldalai automatán 403-at adnak). go2rtc: cs2, hevc + opus; a #2472-es hibajegyben a CS2
parancscsatornája telik meg („pop buffer is full”, „unknown msg f1f00000”), a go2rtc PR #2489 javítja; a mi
`camera.py`-nk az ismeretlen üzenetet nyugtázza és eldobja, a parancsokból csak az utolsó 20-at tartja.
A valódi kamera 2026-12-09-én nem volt elérhető: helyben más alhálózaton van, a felhő a legtöbb
tulajdonságra -704042011-et (nem elérhető) adott; ami jött, a felhő tárolt értéke. Firmware: 5.3.1_0694 (1.4).

| Szolgáltatás | Funkció | MIoT | Értékek | A valódin (felhő) | Nálunk |
|---|---|---|---|---|---|
| Kamera | be/ki | 2.1 | bool | ? | ✔ |
| Kamera | forgatható-e (`ptz-camera`) | 2.2 | bool, csak olvasható | ? | ✗ (nincs PTZ a modellben) |
| Kamera | éjjellátó | 2.3 | 0 ki, 1 fekete-fehér, 2 okos színes | ? | ✔ |
| Kamera | kép 180°, időbélyeg, WDR, színes gyenge fényben | 2.4–2.7 | | ? | ✔ |
| Kamera | felvételi mód | 2.11 | 0 soha, 1 mozgásra, 2 mindig | ? | ✔ |
| Kamera | torzításjavítás, MI-keret | 2.14, 2.17 | bool | ? | ✔ |
| Kamera | automatikus / kézi hang- és fényriasztás | 2.15 / 2.16 | bool | ? / ki | ✔ |
| Kamera | újraindítás | 2 A2 | művelet | | ✔ |
| Kamera | infra be / ki esemény | 2 E1, E2 | esemény | | ✗ (felhős esemény, XMC-18) |
| Kártya | állapot | 3.1 | 0–11 | 1 (nincs kártya) | ✔ |
| Kártya | teljes / szabad / foglalt hely | 3.2–3.4 | KB | ? | ✔ |
| Kártya | hátralévő felvételi idő | 3.6 | uint32, egység nélkül | ? | ✗ (XMC-31) |
| Kártya | „kiadva” párbeszéd jelzője | 3.5 | bool | ? | – (az app belső jelzője) |
| Kártya | formázás, kiadás | 3 A1, A2 | művelet | | ✔ |
| Mozgás | be/ki, köz, érzékenység, kezdet, vég | 5.1–5.5 | 1–30 perc, 3 fok, „HH:MM:SS” | be, 10, közepes, 00:00:00–23:59:00 | ✔ |
| Mozgás | ismétlődés | 5.6 | szöveg | ? | ✗ (XMC-31) |
| Fény | állapotjelző | 4.1 | bool | ki | ✔ |
| Hangszóró | hangerő, némítás | 6.1, 6.2 | 0–100 | ? | ✔ |
| Fehér fény | be/ki, fényerő | 16.1, 16.2 | 1–100 | ki, ? | ✔ |
| MI-észlelés | arc, ember, mozgás, autó, autó-mód, autóhoz közelítő ember | 8.1, 8.6, 8.7, 8.21–8.23 | bool | ? | ✗ (a kör szerint –) |
| MI-észlelés | terület mutatása, terület be/ki, érzékenység, terület | 8.26–8.29 | bool, 3 fok, szöveg | ? | ✗ |
| MI-észlelés | mozgás, ember, autó, autóhoz közelítő ember | 8 E4, E5, E8, E12 | esemény | | ✗ (felhős esemény) |
| Virtuális kerítés | be/ki, terület, belépés, kilépés, mutatás; alak, darab | 17.1–17.8 | bool, szöveg | ? | ✗ |
| Virtuális kerítés | belépés / kilépés | 17 E1, E2 | esemény | | ✗ |
| Magánszféra-terület | be/ki, terület | 18.1, 18.3 | bool, szöveg | ? | ✗ (a teljes magánszféra megvan) |
| Hang- és fényriasztás | ismétlődés, időszak, fény, hang, beállítás, villogás (1 folyamatos, 2 gyors, 3 lassú), hangpróba, kiváltó esemény | 20.1–20.8 | szöveg, bool, enum | ? | részben: fény (20.3), hang (20.4), villogás (20.6) ✔ – a 2.15-tel együtt ez a „mozgásra felkapcsoló fény”; a szövegesek formája ismeretlen ✗ |
| Hang- és fényriasztás | riasztási hang lejátszása | 20 A1 | művelet | | ✗ |
| Videó | kodek, hangkodek, bitmélység, mintavétel, csatornák, beszéd kodekje és módja, felbontások, torzítás-középpont | 9.1–9.10 | csak olvasható | ? | ✗ (diagnosztikába való) |
| Felhő | GOP, eltolások | 14.1–14.3 | csak olvasható | ? | – (a felhős tárolásé) |
| Google / Alexa stream | | 19, 21 | felhős | ? | – (helyi kép van) |
| Egyéb | `hl-camera-switch` | 22.1 | 0–3 | ? | ✗ (jelentése ismeretlen, XMC-26) |

## Események: a felhő eseménylistája (XMC-18, 2026-12-09)

A kamera a riasztásait (mozgás, ember) csak a Xiaomi felhőjének küldi; a vezérlő a helyi hálózaton nem kap róluk
semmit (miIO-n és a MISS-en sincs eseményüzenet). Valódi fiókon, valódi C200-on, CW100-on és Mi 360°-on kipróbálva
(csak olvasás):

- **Ami működik:** `GET https://{régió}.business.smartcamera.api.io.mi.com/common/app/get/eventlist`, aláírva, mint a
  többi felhőkérés (RC4; az aláírás útja a teljes `/common/app/get/eventlist`, a mezők a lekérdezésben). POST-ra 405,
  rövidebb úttal aláírva 401. A válasz `{"code": 0, "data": {"thirdPartPlayUnits": [...]}}` (a `data`-ban, nem a
  `result`-ban). Egy elem: `eventType` (több is, kettősponttal: `ObjectMotion:PeopleMotion`), `channel` (nincs vagy
  `"0"` az 1. lencse, `"10"` a CW100 2. lencséje), `createTime` (ms), `duration`, `isAlarm`. Felhős előfizetés nem
  kell; ugyanezt mutatja a Mi Home eseménylistája. Késés: a felhőbe kb. 5–10 s, plusz a lekérdezés köze (5 s).
- **Ami nem:** `/user/get_user_device_data` (mindig üres); a Xiaomi felhős MQTT-je (a ha_xiaomi_home útja) a Home
  Assistant saját OAuth-alkalmazásával megy, a licence csak HA-n belül engedi: nem használható.
- Látott típusok: `ObjectMotion`, `PeopleMotion`, `IgnoreEvent` (eldobjuk). A többi szót (`Face`, `Pet`, `Car`,
  `Cry`, `Fence`) a kamerák beállításai alapján vesszük fel (`protocol.EVENT_WORDS`); ami ismeretlen, mozgásnak
  számít.
- A meghajtó csak a látott (megjelenített) kamerát kérdezi, 5 s-enként, az utolsó 5 percet; az első lekérdezés csak
  jegyez (régi eseményből nem lesz klip). Ha a felhő nem válaszol, egyszer naplózza, és a kamera nem lesz offline.
- A kamera mozgásérzékelése és a riasztások köze (Mi Home: 3–30 perc) a kamerában dől el: folyamatos mozgásnál is
  csak ennyi időnként jön esemény (valódi Mi 360°-on: 17:40:46, 17:45:04, 17:48:19). Ezért a klip addig tart, amíg
  a kép mozog: ezt a vezérlő a kulcsképekből maga látja (`drivers/_core/motion.py`). A saját, vezérlőn futó mozgásérzékelés (fák a szélben, zónák) külön munka.

## Nyitott kérdések (valódi kamerán)

- [Mi 360° 1080p] a forgatás lépései a valódin (a vízszintes és a függőleges lépés eltér); a beállítások írása.
- [C200] a 3–5-ös éjjellátó-értékek jelentése; [CW100] a 3.6 egysége és az 5.6 formája (XMC-31).

- A C200 és a CW100 valódi válaszai: UDP vagy TCP, a hang kodekje (PCMA / Opus), a HD-érték, a 2. lencse parancsa.
- [C200] `lock-region-attr`, [CW100] `hl-camera-switch`: mire valók (XMC-26).
- A kamera hangja (XMC-29): a vezérlő AAC-vé alakítja az élőképen és a felvételen; a valódi Mi 360° A-law 16 kHz-es
  hangja megérkezik (2026-12-09), a CW100 Opus-hangja a valódin még nincs kipróbálva.
- A captcha a valódi fiókon: a kép típusa és mérete, és hogy a kis- és nagybetű számít-e (a mock nem nézi).
- Az Opus a hangszóróra 8 kHz-es monó (a go2rtc a böngésző 48 kHz-es Opusát küldi tovább): a C200-on ki kell
  próbálni, hogy szól-e.
- A hubos akkus kamerák (`subdid`) és a TUTK-os modellek: ha a tulajdonosnak lesz ilyen.

## Valódi kamerákon (2026-12-09)

- **Mi 360° Camera (1080p)** (`chuangmi.camera.026c02`, firmware 4.3.2_0436, a felületről, Mac vezérlőn): élőkép
  (H.265), a hangja (A-law 16 kHz), forgatás lépésenként, a beállítások olvasása. A helyi miIO-válasza, csak
  olvasva és kitalált azonosítóval: `fixtures/mi360-real-properties.json` (minden kért tulajdonság 0-s kóddal jön; a
  teszt ebből építi az állapotot).
- **CW100 Dual** (`chuangmi.camera.075ae1`): délelőtt felvéve, a kép, a fény és a beállítások parancsai végrehajtva;
  délben a kamera elérhetetlen lett (a videó megállt), és utána „nincs a fiók eszközlistájában” hibával ragadt be,
  pedig a de régió listája a kamera címét mutatta (XMC-H1). Az ok: időtúllépéskor a meghajtó eldobta a kamerából
  tudottakat (azonosító, token, cím), az újrakeresést 5 percenként egyszer engedi, és a Xiaomi-felhő több régiója
  közben nem válaszolt (SSL-időtúllépés, DNS). Javítva: amit a fiók mondott, megmarad; az újrakeresés csak új címet
  vesz át (az azonosítója szerint először), a hiba „timeout” marad.
- **CW100 Dual, 2026-12-10** (a felületről, Mac vezérlőn, a tulajdonos engedélyével, a végén minden visszaállítva):
  két lencse élőképe és hangja (Opus 16 kHz), fény be/ki, éjjellátás, a hét képbeállítás-kapcsoló, állapotjelző
  fény, riasztási köz, érzékenység, a figyelés kezdete, SD-felvételi mód (kártya nélkül is elfogadja), hangerő,
  némítás, automatikus és kézi hang- és fényriasztás (a sziréna kb. 3 s, 2%-os hangerőn), kézi felvétel mindkét
  lencsén, pillanatkép mindkét lencsén, eseménylista és eseménykép a felhőből. Nem próbáltuk: a Beszéd (a böngésző
  mikrofonja), az újraindítás, a formázás és a kiadás (nincs kártya). XMC-H1: igazolva, a kamera közben kétszer kiesett (a felhő is elérhetetlen volt): „timeout”, majd magától újraindult a kép.
  XMC-31 (csak olvasva): `5.6` = `"[1,1,1,1,1,1,1]"` (hét 0/1, a napsorrend ismeretlen; a spec-ben és az appban sincs),
  `3.6` = 0 (nincs kártya; 3.1 = 1 „missing”). Megfigyelések: a 2. lencse eseményképe ugyanaz, mint az 1.-é (a
  felhő eseményenként egy képet ad); az 1. lencse kézi klipje tükröződik a másik vezérlőre, a 2.-é nem, mert a
  2. lencse vezérlőoldali rögzítése ki van kapcsolva (a tükrözés csak rögzítő kamerát figyel). Közben kiderült: a
  tükrözés a többlencsés kamera további lencséit (`<id>~2`) egyáltalán nem nézte; javítva (`server/camera_mirror.py`).
- **Mozgásjelzések gyakorisága (CW100, 2026-12-10):** a felhő eseménylistájába a kamera a saját riasztási köze
  (`alarm-interval`, 5.2, 1–30 perc) szerint ír. 10 percen kb. 10 percenként jött esemény; 1 percre állítva
  (tulajdonosi engedéllyel, utána vissza 10-re) folyamatos mozgásnál 61, 63, 70, 72 s-onként, a két lencse külön
  számolva. A Xiaomi Home app ennél ritkább értékeket kínál, a kamera az 1 percet is tartja. Ezért a vezérlő
  eseményklipje a Xiaomi-kameráknál alapból 60 s-ig tart az utolsó mozgás után (`RECORD_AFTER`), és a felvétel
  beállításai (mód, mire induljon, utófutás, tükrözés) a kameráé, nem lencsénként.

## Kipróbálás valódi kamerán

Parancssorból (a jelszót és, ha kell, a kódot kérdezi; titkot nem ír ki): `python -m drivers.xiaomi state <ip>
<e-mail>`. Utána a felületen: „Eszköz hozzáadása” → a talált kamera → a Xiaomi-fiók (és a kód) → kép, forgatás,
beszéd, éjjellátó, a CW100-nál a 2. lencse és a fény.

### Kihúzott kamera, mindkét lencse rögzít (2026-12-10)

- A Xiaomi-felhő a `/miotspec/prop/get`-re a kamera utolsó értékeit adja 0-s kóddal akkor is, ha a kamera nincs
  áramon (a valódi Mi 360-on és CW100-on kipróbálva, csak olvasva: `updateTime` régi). Ezért ha helyben nem válaszol,
  a meghajtó a fiók eszközlistájából (`/v2/home/device_list_page`, `isOnline`) nézi meg, online-e (régiónként
  legfeljebb percenként egyszer); offline kamera offline, nem „be”.
- Egy lencse mozgásakor (a felhő eseménylistája lencsénként jelez) minden lencse eseményklipje indul (a tulajdonos
  kérése): a 2. lencse képe is rögzül, amikor az 1. lát mozgást, és fordítva.
