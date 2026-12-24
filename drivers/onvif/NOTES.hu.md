# ONVIF – összevető jegyzet

[English version](NOTES.md)

2026-12-04 · v1 („Kamera – induló funkciókészlet és bővítési út”, claude.ai doksi; a háttér a „Kamera eszköz
brainstorming” doksiban).

## Források

1. **Gyártó (szabvány):** az ONVIF Core, Media (ver10), PTZ (ver20) és Event (ver10) WSDL-jei és a Profile S/T
   leírása. SOAP 1.2 HTTP-n, WS-Security UsernameToken jelszókivonattal (`Base64(SHA1(nonce + created + jelszó))`),
   WS-Discovery a 239.255.255.250:3702 csoporton.
2. **Home Assistant `onvif` integráció** (helyi klón, `components/onvif`, csak protokoll-tudásként): a felvételkor
   csak H.264-profilt fogad el (`no_h264` hiba); profilonként egy kamera; egyetlen `onvif.ptz` szolgáltatás
   (`ContinuousMove`, `RelativeMove`, `AbsoluteMove`, `GotoPreset`, `Stop`; pan, tilt, zoom, távolság, sebesség,
   időtartam); események PullPointtal, vagy ha a kamera tudja, webhookkal; kapcsolók az IR-lámpára, az ablaktörlőre,
   az autofókuszra; gombok az újraindításra és az idő beállítására. A téma → esemény leképezés az `onvif-parsers`
   csomagban van; mi a gyakori témákat saját táblával képezzük le (`protocol.TOPICS`).
3. **Home Assistant `camera` és `generic`:** a kép-proxy 5 percenként cserélődő tokennel, a pillanatképekből épített
   MJPEG (`frame_interval`), az `orientation` és a `preload_stream` beállítás; a `generic` kamera külön pillanatkép-
   és stream-URL-t, Basic/Digest hitelesítést, RTSP-átviteli módot fogad.
4. **go2rtc, Frigate:** a valódi élővideó (WebRTC/MSE/HLS) és a rögzítés mintája – a 3–4. lépcsőhöz.

## Döntések

- **Saját, függőség nélküli SOAP-kód** (`protocol.py`, `xml.etree`), nem `onvif-zeep`: a vezérlőre semmit nem kell
  telepíteni, és a böngésző Pythonjában (Dev Tool) is fut.
- **A kamera órája:** a WS-Security időbélyegét a kamera ellenőrzi; ha egy kérést elutasít, a kapcsolat lekéri a
  kamera idejét (`GetSystemDateAndTime`, hitelesítés nélkül) és az eltéréssel írja alá a következőket (a HA is így
  kezeli az elcsúszott órájú kamerákat).
- **Profilok:** a legnagyobb H.264-profil a fő-, a legkisebb az al-folyam. Csak H.265-ös kamerát is felveszünk (a
  pillanatkép attól még megy), de figyelmeztetünk: a böngészők H.265-támogatása hiányos.
- **Pillanatkép:** a `GetSnapshotUri` címe, a fő profilé, ha nincs, az al-profilé. A cím gazdagépét a kamera
  címére cseréljük (a portja marad): egyes kamerák olyan nevet adnak, amit csak a saját hálózatuk ismer.
  Basic és Digest hitelesítés a kamera fiókjával.
- **Események:** PullPoint (`CreatePullPointSubscription` 10 percre, lejárat előtt `Renew`). A valódi kapcsolaton
  kameránként külön szál tart nyitva egy `PullMessages`-t (`Timeout` 50 s): a kamera az esemény pillanatában
  válaszol, és a vezérlő azonnal újraolvassa (`on_update`), mint a HA hosszú lekérdezése. Ahol nincs szál (a
  böngésző Pythonja, Dev Tool), és a mock kapcsolatán minden olvasáskor várakozás nélkül kérdez; a szimulált kamera
  maga jelez (`report`). A `PropertyOperation="Initialized"` üzenet (feliratkozáskor a tulajdonság állapota) nem
  esemény. Webhook nincs: a kamerának be kellene hívnia a vezérlőre (bejövő port, tűzfalszabály). Egy esemény akkor számít, amikor az
  adata igazra vált. A kamera által ismert témákból (`GetEventProperties`) áll össze, milyen eseményeket kínál.
- **A vezérlő tartja** a be/ki, a magánszféra mód és a mozgásérzékelés állapotát (ONVIF-ben nincs rájuk közös
  parancs): kikapcsolva és magánszféra módban nincs kép és eseménykép, kikapcsolt mozgásérzékelésnél az észlelések
  (mozgás, ember, jármű, hang…) kimaradnak, a szabotázs, a bemenet és a tárolóhiba nem. A kép forgatása és
  tükrözése szintén a vezérlőé (a HA `orientation` beállítása). Fájl: `<adatmappa>/camera-settings.json`.
- **Eseményképek:** minden új eseménynél (fajtánként legfeljebb 10 másodpercenként) egy pillanatkép a vezérlőn,
  kameránként az utolsó 50, legfeljebb 7 napig és 20 MB-ig (`<adatmappa>/camera-events/`), mint a HA Nest-
  integrációjának helyi eseménymédia-tára.
- **PTZ a felületen lépésenként** (relatív mozgás): a folyamatos mozgást egy elakadt „Állj” parancs nem állítaná
  meg. A driver mindhárom módot tudja (automatizmusból, API-ból).
- **Hol áll a kamera:** a `GetStatus` pozíciója a `ptz` tulajdonságaiban (pan, tilt, zoom), és ha egy preset
  helyén áll (0,02-on belül), a preset is.

- **Videó saját, tiszta Python átjáróval** (0.82.0, a tulajdonos döntése: nincs go2rtc, nincs letöltés). A go2rtc
  és a Frigate mintája szerint egy kamerát egyszer olvasunk (RTSP, interleaved TCP: NAT és tűzfal mögött is megy,
  Digest/Basic), és a H.264-et **átkódolás nélkül** csomagoljuk: fragmentált MP4 az élőképhez (MSE a böngészőben),
  HLS (fMP4, ~2 s-os szeletek) a Cast-eszközöknek, MP4-fájl a felvételhez. Az átkódolás (H.265 → H.264) kimarad: ahhoz
  ffmpeg kellene. A kezdés előtti másodpercek egy gyűrűpufferből jönnek (a HA `record` `lookback`-je is így megy,
  ha a stream előtöltve fut).
- **Kétirányú hang az ONVIF backchannelen** (`Require: www.onvif.org/ver20/backchannel`, PCMU 8 kHz), ahogy a
  go2rtc is beszél a kamerákkal; a böngésző mikrofonjának hangját a felület alakítja μ-law-ra. WebRTC nem kell hozzá.
- **Kicsinyített kép:** a HA a teljes képet méretezi át (PIL); mi a kamera al-profiljának pillanatképét kérjük, ha a
  kért szélesség kicsi – a vezérlőn így sincs képfeldolgozás.
- **Autofókusz:** az `imaging` szolgáltatás `GetImagingSettings` / `SetImagingSettings` (`Focus/AutoFocusMode`),
  csak ha a kamera képbeállításai között van.
- **Rögzítés a vezérlőn** (ki / eseménykor / folyamatosan): az eseményklip a gyűrűpufferből 5 s-mal az esemény
  előttről indul, és az utolsó esemény után 10 s-ig tart (legfeljebb 2 perc) – mint a Frigate „pre/post capture”-je;
  a folyamatos felvétel perces darabokból áll, kulcskockánál vágva (a következő darab ugyanazzal a kockával indul,
  így nincs hézag). A fájlnév hordozza a fajtát, az eseményeket és a megőrzést (`<id>+<tized s>+<fajta>+<események>
  [+keep].mp4`), külön adatbázis nincs; a régi `<id>-<tized s>.mp4` kézi felvételnek számít.
- **A kamera saját felvételei (ONVIF Profile G):** `GetRecordingSummary` (search) adja a tartományt,
  `GetRecordings` (recording) a felvétel tokenjét, `GetReplayUri` (replay) a címet; a lejátszás RTSP-n
  `Require: onvif-replay`, `Range: clock=…Z-` és `Rate-Control: yes` fejlécekkel (ONVIF Streaming Spec). Csak ha
  mindhárom szolgáltatás megvan a `GetCapabilities` `Extension` részében. Nézőnként külön olvasás (a visszajátszás
  nem közös, mint az élőkép), a felvétel végén nem nyitjuk újra. A HA ezt nem tudja; a Frigate/NVR-ek a saját
  felvételükből dolgoznak.
- **Klipek tükrözése** (`camera_mirror.py`, a központban): ötmásodpercenként összeveti a rögzítő kamerák
  vezérlőjének felvételeit a tükör-vezérlő másolataival (`camera-mirror` mappa, ugyanazok a fájlnevek és korlátok), és
  átmásolja a hiányzó esemény- és kézi felvételeket (a folyamatosakat nem: túl nagyok) és a megőrzés jelét. A
  központ húzza, nem a vezérlő tolja: egy kiesett vezérlő után magától pótol. Alapból a központ gépe a tükör; egy
  vezérlővel nincs tükör. 40 MB fölötti felvétel nem megy (egy üzenetben utazik). A másolat túléli az eredetit
  (a vezérlő korlátai törölték), a kézi törlés mindenhol töröl.

- **H.265 átkódolás nélkül** (0.82.0): a go2rtc is így adja a böngészőnek, ha az tudja. RTP: RFC 7798 (egyedi NAL,
  aggregáló (48) és töredék (49) csomag, DONL nélkül, ahogy a kamerák küldik); SDP: `sprop-vps/sps/pps`. fMP4-ben
  `hvc1` sáv `hvcC`-vel (a paraméterkészletek csak abban, nem a mintákban); a codec-karakterlánc ISO/IEC 14496-15
  E.3 szerint. Előbb a H.264-profilokat választjuk (minden böngésző tudja), csak H.265-ös kameránál a H.265-öt.
  A böngésző `MediaSource.isTypeSupported`-dal dönt; ahol nem tudja, másodpercenkénti kép és magyarázat. Ha a kamera
  nézés közben folyamot vált, a nézők az új init szegmenst is megkapják, a böngésző `SourceBuffer.changeType`-pal
  követi. A szimulált kamerák H.265-je saját kódolóból jön (`drivers/_core/hevc.py`: minden 16×16-os blokk PCM, a
  hozzá kellő néhány CABAC-elemmel); hogy a Chrome hibátlanul dekódolja, kézzel ellenőriztük (a képpontok a
  helyükön), az e2e pedig a telepített Chrome-mal le is játssza.
- **WebRTC nincs** (a tulajdonos szabályai szerint): a videó UDP-n közvetlenül jönne a vezérlőre, ehhez bejövő
  tűzfalszabály kellene a vezérlő gépén (Windowson felugró kérdés: kézi lépés, biztonsági beállítás), és távolról
  TURN-relé nélkül nem menne. A mostani út (fMP4 MSE-vel a központon át) mindenhol működik, ~1–2 s késéssel.

## Furcsaságok (ismert, a szabványból és a HA hibajegyeiből)

- Sok kamera a `GetCapabilities`-ben a belső vagy egy másik címét adja a szolgáltatásoknak: a szolgáltatások címét
  mindig a kamera saját címére írjuk át (az útvonal marad).
- Egyes kamerák (pl. Reolink, Tapo) külön ONVIF-felhasználót kérnek, vagy az ONVIF-et az appban kell bekapcsolni:
  ezt a hibaszöveg és a párosítás szövege mondja.
- A PTZ-csomópont kiegészítő parancsai gyártónként eltérnek (`tt:IRLamp|On`, `tt:Wiper|On`; néhol `IRLampOn`):
  csak a `tt:` alakokat kínáljuk.
- A WS-Discovery válaszát egyes kamerák a küldő portjára, mások a 3702-re küldik; a közös felfedezés a kérdező
  socketen várja.

## Nyitott

- **Valódi kamerán még nem futott** (`draft`). Az első próba egy olcsó ONVIF-es PTZ-kamerával (Tapo C2xx vagy
  Reolink) a funkciólista ONVIF-sorain.
- A `fixtures/` még nem tartalmaz valódi választ; a mock a szabvány példáiból és a HA tesztjeinek alakjából épül.
- A HA (`event_manager.py`) induláskor `SetSynchronizationPoint`-ot is küld (a kamera újraküldi az állapotokat):
  nálunk nincs eseményállapot (mozgás „folyamatban”), csak esemény, így nem kell.

## Képességfelmérés (2026-12-09)

Mérce: a HA `onvif` integrációja (camera, PTZ szolgáltatás, az eseményértelmezők binary_sensor és sensor entitásai,
switch: autofókusz, IR-lámpa, ablaktörlő; button: újraindítás, óra beállítása) és a mellé tartozó go2rtc / stream.
Modellek: kamera, PTZ-kamera, videós csengő. Valódi kamerán még nem futott.

| Terület (HA) | Nálunk | Sor |
|---|---|---|
| felfedezés, felvétel fiókkal, reauth, profilok | Igen | ONVIF-01–03 |
| kép, kicsinyített kép, élőkép, előtöltés, orientáció | Igen | ONVIF-04, 05, 16–18 |
| be/ki, mozgásérzékelés be/ki | Igen | ONVIF-06, 07 |
| események: mozgás, ember, jármű, állat, arc, csomag, csengő, vonalátlépés, behatolás, szabotázs, hang, digitális bemenet, tárolóhiba | Igen | ONVIF-08, 09 |
| események: relékimenet állapota (`Device/Trigger/Relay`), processzorterhelés (`Monitoring/ProcessorUsage`), utolsó újraindítás / visszaállítás / óraszinkron / mentés (`Monitoring/OperatingTime/*`, `Monitoring/Backup/Last`), felvételi feladat állapota (`RecordingConfig/JobState`) | Igen (2026-12-10, szimuláltan) | ONVIF-28 |
| PTZ: folyamatos, relatív, abszolút, sebesség, preset, alaphelyzet | Igen | ONVIF-10–12 |
| switch: IR-lámpa, ablaktörlő, autofókusz | Igen | ONVIF-13, 14 |
| button: újraindítás, óra beállítása | Igen | ONVIF-15 |
| felvétel, lejátszás médialejátszón, kétirányú hang | Igen | ONVIF-19–21 |
| diagnosztika, automatizmusok | Igen | ONVIF-23, 24 |

A HA-n túl: eseményképek, folyamatos és eseményfelvétel idővonallal, a kamera saját felvételei, klipek tükrözése
(ONVIF-22, 25–27).

### A kamera saját állapota (ONVIF-28, 2026-12-10)

Forrás: a HA `onvif` integrációja ma az `onvif_parsers` könyvtár értelmezőit hívja (`parsers/uncategorized.py`),
csak ismeretként olvasva. Mindegyik téma tulajdonság: a feliratkozás után „Initialized” üzenettel jön az állapota,
utána „Changed”-del a változás; ezért ezeket (az eseményekkel ellentétben) az „Initialized” üzenetből is vesszük.

| Téma | Adat (első `Data` elem) | Nálunk (diagnosztika) |
|---|---|---|
| `Device/Trigger/Relay` | `LogicalState`: `active` / `inactive` (Source: `RelayToken`) | „Relay output” bináris, relékimenetenként (a `GetRelayOutputs` tokenjei, legfeljebb 4; ha nem mondja meg, egy) |
| `RecordingConfig/JobState` | `State`: `Active` / `Idle` (Source: `RecordingJobToken`) | „Recording job running”: bármelyik feladat aktív |
| `Monitoring/ProcessorUsage` | `Value`: 0–1 (néhány kamera 0–100; a HA is így kezeli: ≤ 1 → ×100) | „Processor load”, %, csak olvasható szám |
| `Monitoring/OperatingTime/LastReboot`, `LastReset`, `LastClockSynchronization`, `Monitoring/Backup/Last` | `Status`: xs:dateTime | szöveg, a vezérlő helyi idejében („ÉÉÉÉ-HH-NN ÓÓ:PP”); érvénytelen dátum: ismeretlen |

Csak az a képesség jelenik meg, amelyik témát a kamera a `GetEventProperties` válaszában felsorolja. Valódi kamerán
még nem futott: a relé tokenjének egyezése (Source ↔ `GetRelayOutputs`) bizonytalan, ezért egy relénél bármelyik
token értéke számít.
