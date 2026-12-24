# Eszközök és funkciók

[English version](devices-and-features.md)

Állapot: 2026-11-29 (0.67.0). Ez a fájl eszközönként felsorolja, mit tud a Home Assistant
(HA) az adott eszközzel, és ebből mit tud már a Perecix Home. A szabály (CLAUDE.md): **egy eszköz támogatása csak akkor
„teljes”, ha a HA minden funkcióját lefedi** (ahol van értelme, többet is); ami ennél kevesebb, az nem kész. Új eszköz
bekötése előtt először ide kerül a HA-összevetés.

- **Azonosító:** erre lehet hivatkozni (pl. „csináljuk meg a GREE-03-at”).
- **Perecix Home:** *Igen* = a funkció **a felületen látszik és beállítható** (nem csak a driverben, a tesztekben vagy
  a háttérben), **és szimuláltan is felvehető és kipróbálható** (a vezérlőn „Szimulált eszköz hozzáadása”: a funkciót
  tudó modell vagy üzemmód szimulált eszközként felvehető, és a funkció a felületen működik rajta). *Nem* = hiányzik,
  csak félig van meg, vagy csak a háttérben működik. Mikor kész egy egész eszköz: a KÉSZ-lista
  (`docs/driver-standard.hu.md`).
- **Valódi eszközön (státusz, nem feltétel):** soronként jelezzük, hogy a felületről valódi vezérlőn, valódi eszközzel
  ki van-e próbálva („valódi eszközön kész” / „valódi eszközön még nincs kipróbálva”). Sok eszköz nincs kéznél, ezért
  ettől egy funkció még lehet *Igen*.
- **Saját ötlet:** minden eszköz végén külön lista arról, ami a HA-ban nincs, de szerintünk kellene.
- **Forrás:** a HA dokumentációja és az integrációk forrása (dev ág, 2026-11-29), protokoll-ismeretként, kódmásolás
  nélkül. Ahol a HA dokumentációja nem részletez (Tuya, LED BLE), a sorok a protokoll ismert adatpontjaiból jönnek; ezt
  az eszköznél jelezzük.

Összesítés:

| Eszköz | HA-funkciók | Ebből megvan | Teljes? | Élő próba a felületről |
|---|---|---|---|---|
| Gree / Cooper&Hunter klíma | 19 | 19 | Igen (szimuláltan; GREE-18 2026-12-10) | alapfunkciók és felderítés: igen (2026-11-29, két klíma); a programok, funkciók, lamellák: még nincs |
| Shelly | 38 | 36 | Nem (SHELLY-19 szándékosan nincs, SHELLY-26 a kamera és a kijelző fényereje; a 29…38 szimuláltan kész) | relék: igen (korábban, PC vezérlő); az új családok: nincs (valódi eszköz kell) |
| Tuya (helyi) | 35 | 31 | Nem (2026-12-10: TUYA-20…35 kész szimuláltan, kivéve a részben kész TUYA-23, 29, 30; a TUYA-31 (a HA többi kategóriája) még hátravan) | be/ki és mérés: igen (korábban) |
| Triones / LED BLE szalag | 14 | 14 | Igen (szimuláltan; LEDBLE-14 ESPHome Bluetooth-proxyn át 2026-12-10; a felület valódi eszközös próbája még hátravan) | folyamatban (2026-11-29, Mac vezérlő, 0x15-ös modell) |
| ESPHome Bluetooth-proxy | 11 | 7 | Nem (2026-12-10: a Triones-szalaghoz kell; a párosítás, a gyorsítótárazott kapcsolat, az iTag és a mamaRoo a proxyn át és a szkennelés módja hátravan) | nincs (nincs kéznél proxy) |
| Android TV | 20 | 19 | Nem (2026-12-10: ATV-17…19 kész szimuláltan; az ADB-s kapcsolat (ATV-20) hátravan) | alapfunkciók: igen (korábban); az új funkciók (ATV-06…14): még nincs |
| Google Cast | 18 | 14 | Nem (2026-12-13: CAST-13 (bemondás) és CAST-16…18 kész szimuláltan; az appok, a médiatallózás, a nézet kivetítése és a felderítési opciók (CAST-11, 12, 14, 15) hátravannak) | nincs |
| Philips Hue | 26 | 25 | Nem (2026-12-10: HUE-21…26 kész szimuláltan; a V1 bridge (HUE-20) hátravan) | nincs |
| Ecowitt időjárás-állomás | 26 | 24 | Nem (2026-12-10: minden HA-érték megvan, kivéve a részben kész ECO-20 (hőindex, szélhűtés) és ECO-24 (a piezo kondenzátora)) | nincs |
| 4moms mamaRoo babahinta | – (a HA-ban nincs; mérce: a hinta appja) | 12 / 12 (mamaRoo 4) | Nem (a mamaRoo5 nem támogatott) | felvétel és élő állapot a felületről: igen (2026-11-29, Mac vezérlő); minden parancs, az időzítő is: igen (parancssorból); a vezérlés végigpróbálása a felületről: folyamatban |
| Robotporszívók (közös `vacuum` képesség; első: AENO RC2S, Tuya) | 24 | 0 (10 szimuláltan kész) | Nem | felderítve (2026-11-30): az RC2S helyi Tuya-eszköz (3.3); a felület és a meghajtó kész (0.72.0), a helyi kulcs még nincs meg |
| TP-Link Tapo / Kasa (aljzatok, elosztók, kapcsolók, izzók, szalagok, hub, porszívók, kamerák) | 61 | 58 | Nem (2026-12-10: TAPO-58…60 kész szimuláltan; a Kasa ventilátoros és mozgásérzékelős kapcsolói (TAPO-56, 57) és a további modellek (TAPO-61) hátravannak) | nincs (nincs kéznél eszköz) |
| ONVIF-kamerák és csengők | 28 | 28 | Igen (szimuláltan; megvan: kép, élővideó, felvétel, idővonal, SD-kártya, Cast, kétirányú hang, események, a kamera saját állapota, PTZ) | nincs (nincs kéznél kamera) |
| Midea-családi klímák és párátlanítók | 26 | 25 | Nem (MIDEA-24: a többfokozatú tisztítóra nincs ellenőrizhető forrás; MIDEA-25, 26 a 2026-12-10-i ellenőrzés szerint már megvolt) | nincs (nincs kéznél egység) |
| P1 okosmérők (DSMR, E.ON Hungária) | 18 | 18 (a frissítési köz nálunk nem kell) | Igen, a HA-n túl: automatikus változat- és sebességfelismerés (szimuláltan; 0.92.0) | nincs (nincs kéznél mérő) |
| Fronius inverterek (Gen24, Datamanager) | 21 | 21 | Igen (szimuláltan; 0.93.0) | nincs (nincs kéznél inverter) |
| GoodWe inverterek (ET, ES, DT, MS) | 24 | 24 | Igen (szimuláltan; 0.94.0; GW-21…24 2026-12-10) | nincs (nincs kéznél inverter) |
| Huawei SUN2000 inverterek (LUNA2000, mérő, optimalizálók), EMMA, SCharger | 30 | 30 | Igen (szimuláltan; 0.95.0: RS485, a 2. akkuegység és a pakkok, az optimalizálók egyedi adatai, LG RESU, az EMMA és az SCharger külön eszközként) | nincs (nincs kéznél inverter) |
| Deye inverterek (hibrid, string, mikro; Solarman logger vagy közvetlen Modbus / RS485) | 29 | 29 | Igen (szimuláltan; 0.95.0: a HA minden Deye-értéke és -beállítása, a számolt értékek is) | nincs (nincs kéznél inverter) |
| Xiaomi kamerák (C200, Mi 360° 1080p, CW100 Dual, más MISS-es modellek) | 24 | 22 | Részben (szimuláltan; két CW100-érték a valódiról: XMC-31) | CW100 Dual: igen (2026-12-10, a felületről: két lencse, fény, éjjellátás, képbeállítások, mozgásérzékelés, SD-mód, hangszóró, sziréna röviden, kézi felvétel, pillanatkép, eseményképek); Mi 360° 1080p: igen (2026-12-09) |

2026-11-30: a szabály (a funkció szimuláltan is kipróbálható) szerint újranézve; ugyanaznap elkészült a két hiányzó
szimulációs képesség:

- **Szimulált felderítés és párosítás:** az „Eszköz csatlakoztatása” ablak „Szimulált eszköz” részében egy modell „A
  szimulált hálózatra” is tehető: ekkor a „Most látható” listában jelenik meg („Szimulált” jelzéssel), és a felvétele a
  driver saját párosításán megy át a mockon (Tuya: a saját helyi kulcsa, amit az ablak mutat; Shelly: jelszó, ha
  védett; Android TV: a „képernyőn” látható kód; Hue: a bridge gombja; Gree: kulcskérés; Triones, Cast, hinta: egy
  kattintás).
- **Szimulált „fizikai” események:** a szimulált eszköz teljes nézetében a „Szimuláció” rész azt váltja ki, amit egy
  ember a valódi eszközön tenne (gombnyomás egy bemeneten, fali kapcsoló, a hinta panelje, a TV bekapcsológombja, a
  klíma távirányítója, áramtalanítás és áram vissza). A mock úgy jelzi, ahogy a valódi eszköz.

Továbbra is „Nem” szimuláltan: GREE-02 (a szimulált eszköznek nincs IP-címe), TUYA-02 (a fájlból és a felhőből jövő
kulcs), TUYA-03 (a helyi titkosítás), ATV-15 (az ébresztés Casttal).

## 1. Gree / Cooper&Hunter klíma (`drivers/gree`)

HA: `gree` integráció (helyi, lekérdezés 60 s-onként; a gyártó Gree+ appjával kell Wi-Fire kötni).

Hol látszik a felületen: minden választás kerek ikon (lenyíló lista és fül nélkül). Kicsi kártya: szobahőmérséklet,
bekapcsológomb; közepes: a céltemperatúra − / + gombokkal is; nagy: az üzemmód és a ventilátor ikonsora is; teljes
nézet: üzemmód, ventilátor (oszlopok), függőleges és vízszintes lamella (rajzolt állások), program, funkciók. Az
automatizálás-szerkesztőben ugyanezek az ikonok (amit nem jelölsz ki, az nem változik).

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| GREE-01 | Felderítés | A klímák automatikus megtalálása a hálózaton (broadcast), felvétel cím nélkül. | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) |
| GREE-02 | Új IP követése | Ha a klíma új IP-t kap, a MAC-címe alapján újra megtalálja. | Igen (valódi eszközön kész; szimuláltan is: a szimulált eszköz szimulált IP-címet kap, a „Szimuláció” → „Új IP-címet kap a routertől” után a régin elérhetetlen, majd a vezérlő az új címén hallja, átírja a rekordját és újra eléri – minden IP-s szimulált eszköznél) |
| GREE-03 | Párosítás saját kulccsal | Kulcskérés (bind) a klímától, ECB és GCM firmware. | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) – a kulcskérés (bind) a mockon fut |
| GREE-04 | Be/ki | Ki- és bekapcsolás (bekapcsoláskor az utolsó üzemmód). | Igen |
| GREE-05 | Üzemmód | Automata, hűtés, párátlanítás, ventilátor, fűtés. | Igen |
| GREE-06 | Céltemperatúra | Egész fokokban, a klíma tartományában. | Igen |
| GREE-07 | Szobahőmérséklet | A klíma saját mérése. | Igen |
| GREE-08 | Ventilátorfokozat | Automata és 5 fokozat. | Igen |
| GREE-09 | Függőleges lamella | 12 állás: alapértelmezett, teljes lengés, 5 rögzített és 5 lengő sáv. | Igen (a teljes nézetben) |
| GREE-10 | Vízszintes lamella | 7 állás: alapértelmezett, teljes lengés, bal…jobb. | Igen (a teljes nézetben) |
| GREE-11 | Eco (energiatakarékos) | Előbeállítás. | Igen (Program: Eco) |
| GREE-12 | 8 °C-os fagyvédő fűtés | Előbeállítás (HA-ban „Away”). | Igen (Program: Fagyvédelem 8 °C) |
| GREE-13 | Turbó (boost) | Előbeállítás. | Igen (Program: Turbó, mint a HA-ban) |
| GREE-14 | Alvás | Előbeállítás. | Igen (Program: Alvás) |
| GREE-15 | Kijelző (panel) fénye | Kapcsoló. | Igen (Funkciók: Kijelző) |
| GREE-16 | Csendes mód | Kapcsoló. | Igen (Funkciók: Csendes, a fokozattól függetlenül) |
| GREE-17 | Friss levegő, X-Fan, ionizáló | Három kapcsoló (a modelltől függ, megvan-e). | Igen (Funkciók: Friss levegő, X-Fan, Ionizáló) |
| GREE-18 | °F-es egység | A °F-re állított klíma °F-ben (`TemUn`), a kijelzője nem vált át (HA: igen). | Igen, szimuláltan (2026-12-10: „Hőmérséklet-egység a készüléken” °C / °F beállítás (`TemUn`); a célhőmérséklet a protokollban mindig °C, és írása már nem állítja vissza a kijelzőt °C-ra) |
| GREE-19 | Diagnosztika | A klíma nyers oszlopai (HA: `raw_properties`). | Igen (a meghajtó diagnosztikájában) |

Saját ötletek: a Fahrenheit-kijelzésű klíma HA-funkció, ezért GREE-18 lett (GREE-S1 helyett); energiabecslés a futásidőből (GREE-S2); „ablak
nyitva” automatizmus egy nyitásérzékelővel (GREE-S3); a ventilátor, a lamellák, a programok és a funkciók az
automatizálásokban is (GREE-S4, kész); a klíma hangjelzésének (buzzer) ki-be kapcsolása, ahol a profilja engedi (GREE-S5; a HA-ban nincs).

Megjegyzés: az automatizálások a klíma minden beállítását állítják (üzemmód, hőmérséklet, ventilátor, lamellák, program,
funkciók), mint a HA `climate.*` szolgáltatásai (GREE-S4: kész).

Megjegyzés: a GREE-16 korábban ventilátorfokozat volt; 0.64.0 óta külön kapcsoló, mint a HA-ban (a turbó is külön
program lett, a ventilátornak automata és 5 fokozata van).

## 2. Shelly (`drivers/shelly`)

HA: `shelly` integráció (helyi push: Gen2+ WebSocket, Gen1 CoIoT; Gen1–Gen4).

0.66.0 óta a csatornák az eszköz saját komponenseiből épülnek (mint a HA-ban): minden Gen2/Gen3/Gen4 eszköz külön
modell nélkül működik. A terv szakaszai a `drivers/shelly/NOTES.hu.md`-ben vannak. Hol látszik a felületen: relé – a
meglévő Shelly-kártya; dimmer, RGBW – a fénynézet; redőny – ikonos fel / állj / le, pozíció és lamella; energiamérő –
nagy számmal az összteljesítmény, alatta a fázisok; bemenetek és vegyes eszközök – csatornánként egy sor; a teljes
nézetben minden képesség, a diagnosztika és az eszköz saját csatornája (jelerősség, üzemidő, firmware, újraindítás).

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| SHELLY-01 | Felderítés | mDNS, „Felfedezve” lista. | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) |
| SHELLY-02 | Jelszóval védett eszköz | Felhasználónév és jelszó megadása. | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) – a hálózatra tételkor jelszó adható, a felvétel kéri |
| SHELLY-03 | Relék kapcsolása | Minden relé külön kapcsoló. | Igen (minden relé külön csatorna) |
| SHELLY-04 | Teljesítmény, energia, feszültség, áram | Relénként. | Igen (relénként, redőnynél és fénynél is) |
| SHELLY-05 | Teljesítménytényező, frekvencia, fázisonként (Pro 3EM) | Energiamérők. | Igen (teljesítménytényező, frekvencia, látszólagos teljesítmény, visszatáplált energia; Pro 3EM fázisonként és összesen) |
| SHELLY-06 | Push frissítés | Az eszköz maga jelzi a változást (Gen2+ WebSocket). | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: a szimulált eszköz teljes nézetében a „Szimuláció” rész váltja ki) – pl. „1. relé: kapcsolás a fali kapcsolóval”: a mock jelzi, a driver azonnal újraolvassa |
| SHELLY-07 | Gen1 eszközök | CoIoT, régi API. | Igen (HTTP: relék mérővel, 2.5 redőnyüzemben, fények – dimmer, fehér, RGBW –, energiamérők, i3 bemenetek gombnyomásként, érzékelők, Gas a szeleppel; jelszó (HTTP Basic); push: a CoIoT csomagra azonnal újraolvassa; felderítés mDNS-ből; szimuláltan: 2.5, 2.5 redőny, RGBW2, Gas, Door/Window 2, i3 – a redőny-, fény- és gázszelep-URL-ek a Gen1 API ismert alakja szerint, valódi eszközön ellenőrizendők) |
| SHELLY-08 | Redőny / roló (2PM) | Fel, le, állj, pozíció, lamella (tilt). | Igen (ikonos fel / állj / le, pozíció, lamella, ha a redőnyön van; 2PM redőnyüzemben is) |
| SHELLY-09 | Fényerőszabályzók, RGBW, LED-szalag | Dimmer, RGBW2, Bulb, effektek. | Igen (dimmer, CCT, RGB, RGBW fehérrel; effektek csak a LED-szalagon vannak: SHELLY-30) |
| SHELLY-10 | Bemenetek mint események | Egy-, dupla-, háromszoros és hosszú nyomás (automatizmus indító). | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: a szimulált eszköz teljes nézetében a „Szimuláció” rész váltja ki) – bemenetenként rövid, dupla, háromszoros és hosszú nyomás |
| SHELLY-11 | Bemenet mint állapot | Kapcsoló típusú bemenet bináris érzékelőként. | Igen (kapcsoló típusú bemenet bináris állapotként, analóg bemenet százalékként) |
| SHELLY-12 | Készülékhőmérséklet | Diagnosztika. | Igen (komponensenként, diagnosztika) |
| SHELLY-13 | Túlmelegedés, túlterhelés, túl-/alulfeszültség | Hibajelzők. | Igen (a komponens hibajelzései szövegként: túlmelegedés, túlterhelés, túl-/alulfeszültség) |
| SHELLY-14 | Érzékelők: H&T, Flood, Smoke, Door/Window, Motion, Gas | Hőmérséklet, pára, szivárgás, füst, nyitás, mozgás, gáz. | Igen (H&T, Flood, Smoke – Plus Smoke némítással –, fény, feszültségmérő; BLU eszközök a Shelly átjárón át: hőmérséklet, pára, akkumulátor, nyitás, mozgás, füst, gáz, BLU Button eseményként; Gen1 Gas koncentrációval, Door/Window; Gen2+ gázérzékelő-komponens a Shelly dokumentációjában nincs) |
| SHELLY-15 | Alvó (elemes) eszközök | Ébresztés, utólagos frissítés. | Igen (a párosításkor a vezérlőhöz kapcsolódásra állítja – Ws.SetConfig, a vezérlő 8789-es portja –, ébredéskor a teljes állapotát elküldi; alvás közben az utolsó jelentése szerint látszik, online marad 3 ébredési perióduson át; Gen1 alvó eszköz a CoIoT ébredésekor olvasva; szimuláltan: Plus H&T, Plus Smoke, Door/Window 2, „Felébred és jelent”) |
| SHELLY-16 | Firmware-frissítés | Frissítés entitás, telepítés a felületről. | Igen (elérhető verzió kiírva, „Firmware frissítése” gomb) |
| SHELLY-17 | Újraindítás gomb | | Igen (az eszköz csatornáján) |
| SHELLY-18 | Térerő, üzemidő | Diagnosztika. | Igen (diagnosztika) |
| SHELLY-19 | Bluetooth proxy | BLE-hirdetések továbbítása. | Nem (szándékosan: a Shelly proxy csak passzív hirdetéseket ad, a mi Bluetooth-meghajtóinknak – Triones, mamaRoo – kapcsolat kell; a BLU eszközök a Shelly saját átjáróján át működnek, lásd SHELLY-14, SHELLY-21) |
| SHELLY-20 | Range Extender mögötti eszközök | Egyedi porttal. | Igen (a Range Extender klienseit 5 percenként lekérdezi – WiFi.ListAPClients –, a mögötte lévő Shelly „Felfedezve” jelölt lesz a kiterjesztő IP:port címével; szimuláltan: Plus 2PM „Range Extender: egy Shelly csatlakozik hozzá”, a kliens a szimulált hálózaton jelenik meg) |
| SHELLY-21 | Termosztátok (TRV, BLU TRV) | Fűtés, szelep pozíció, kalibrálás. | Igen (Wall Display termosztát: ki / fűtés vagy hűtés, célhőmérséklet, mért hőmérséklet, fűt-e most; BLU TRV a BLU átjárón: célhőmérséklet, szelepnyitás, kalibrálás; a Gen1 TRV nincs) |
| SHELLY-22 | Szelepek | Gázszelep, vízszelep, öntözőzónák. | Igen (Gen1 Gas gázszelepe nyit / zár, állapota; Gen2+ vízszelep és öntözőzónák a virtuális komponensek szerepköre szerint – „Szelep nyitva”, „Öntözőzóna N”, „Szelep nyitása” –; szimuláltan: Gas, Pro 1PM vízszeleppel) |
| SHELLY-23 | Szkriptek és virtuális komponensek | Kapcsoló, szám, lista, szöveg. | Igen (a teljes nézet „Virtuális komponensek” csatornáján: kapcsoló, szám – csúszka vagy beírás, mértékegységgel –, szöveg, lista, gomb; a „label” nézetűek csak olvashatók; „Szkriptek”: futásuk be/ki, a beállítások között; szimuláltan: Shelly Pro 1PM, a „Szimuláció”-ban egy szkript átállíthat egy virtuális kapcsolót) |
| SHELLY-24 | Bemenet-zár, LED-mód (dugalj) | Beállítások. | Igen (reléknél és redőnynél „Bemenet zárolva”; a dugaljnál „LED-gyűrű” – fogyasztás, kapcsolás, ki –, „LED éjszakai mód” és „Gomb zárolva”, az eszköz csatornáján; szimuláltan: Shelly Plus 2PM, Shelly Plus Plug S) |
| SHELLY-25 | Áramköri megszakító (cb) | Kapcsoló, biztonsági zár. | Igen (kapcsoló a kártyán; a biztonsági zár és a kapcsolások száma diagnosztika; zárolt állapotban a parancs „busy” hibával áll meg; szimuláltan: Shelly Pro CB, a „Szimuláció”-ban a kar kézzel és a biztonsági zár) |
| SHELLY-26 | Kamera, Wall Display | Kamerafolyam, kijelző fényereje, médialejátszó. | Nem (Wall Display: termosztát, relé, hőmérséklet, pára, fény: igen; a kijelző fényereje és a kamera API-ja a Shelly dokumentációjában nem szerepel) |
| SHELLY-27 | Üzemidő és kapcsolásszámláló | Diagnosztika. | Igen (relénként a bekapcsolások száma és a bekapcsolt idő, ha a Shelly számolja; a megszakítónál a kapcsolások száma) |
| SHELLY-28 | Csatornanevek | A relék saját neve. | Igen (a párosításkor adott nevek, különben a Shelly saját komponensneve) |
| SHELLY-29 | Relé extrái | A küszöb feletti bekapcsolt idő, a kapcsolás forrása, a túláram-hiba; az elosztó (Power Strip Gen4) LED-módja. | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: Shelly Power Strip 4 Gen4 – „Küszöb felett összesen”, „Utoljára kapcsolta” (fali kapcsoló, távoli parancs, felhő…), a túláram is a hibák között; az elosztó „Jelző LED-ek” módja, éjszakai módja és aljzatonként „N. gomb zárolva”) |
| SHELLY-30 | LED-szalag és RGBCCT | `ledstrip` (effektek, paletta, sebesség, háttérszín) és `rgbcct`. | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: Shelly LED strip controller, Shelly RGBCCT Bulb Gen3 – a szalag saját animációi és palettái az eszközről olvasva, sebesség, erősség, háttérszín, irány, „Következő animáció”; csak az állítható, amit a futó animáció ismer; RGBCCT: szín vagy fehér színhőmérséklet) |
| SHELLY-31 | Skálázott bemenetek | Analóg bemenet és feszültségmérő skálázott értéke; impulzusszámláló (összes, frekvencia). | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: Shelly Plus Uni – az átszámított érték az eszközön megadott mértékegységgel, impulzusok száma és frekvenciája, átszámítva is) |
| SHELLY-32 | Mérők extrái | A Pro 3EM nulla vezetőjének árama; a Pro EM energiaösszesítői (`em1data`). | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: Shelly Pro 3EM – „Nulla vezető árama”, ha az eszköz méri –, Shelly Pro EM – mérőnként fogyasztott és visszatáplált energia) |
| SHELLY-33 | Érzékelők extrái | Megvilágítási szint (sötét / alkony / világos), külső táp jelenléte, a Flood Gen4 kihúzott kábele. | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: Shelly Flood Gen4 – „Érzékelőkábel kihúzva”, „Riasztás némítva”, „Külső táp” –, Wall Display és Presence Gen4 – „Fényszint”) |
| SHELLY-34 | Jelenlétérzékelő (Presence Gen4) | Tárgyak száma, zónák foglaltsága, jelenlét. | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: Shelly Presence Gen4 – zónánként jelenlét és az észlelt személyek, tárgyak száma, a zóna saját nevével; a „Szimuláció”-ban valaki belép, mindenki kimegy) |
| SHELLY-35 | Firmware és diagnosztika extrái | Béta firmware, a BLU TRV és a LoRa-modul frissítése, BSSID, felhő kapcsolat, szabad tárhely. | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: béta firmware kiírva és telepíthető, Wi-Fi hozzáférési pont (BSSID), felhőkapcsolat, szabad tárhely az eszköz csatornáján; a LoRa-modul firmware-e és frissítése (Shelly Pro 1PM); a BLU TRV firmware-e, frissítése, külső hőmérséklete és, ha a saját szabályozása ki van kapcsolva, a szelepnyitás állítása (BLU Gateway Gen3)) |
| SHELLY-36 | Virtuális komponensek szerepkörei | Termosztátok (ST-802, ST1820: fagyvédelem, gyerekzár, munkamód, ventilátor), töltő (indítás, áramkorlát), időjárás, víz (átfolyás, nyomás, hőmérséklet), munkaállapot. | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: LinkedGo ST802 és ST1820 termosztátként – mód, célhőmérséklet, ventilátor, páratartalom, fagyvédelem, gyerekzár –; autótöltő – indítás, áramkorlát, állapot, a töltés energiája és ideje, fázisonkénti mérés –; vízszelep mérővel – átfolyás, nyomás, hőmérséklet, fogyasztás –; öntözésvezérlő – zónák, sorozat, átlaghőmérséklet, eső) |
| SHELLY-37 | Ventilátor és illatosító | Shelly `fan` (sebesség, mód, boost, fény- és páraszint) és `cury` (slotok, intenzitás, mód, töltöttség). | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: Shelly fan – be/ki, sebesség, automatikus és kézi mód, gyorsítás, fény- és páraszint –; Shelly Cury – a két illat külön csatorna: be/ki, erősség, gyorsítás, maradék, illat neve –, helyiség, távollét, dőlés-hibák) |
| SHELLY-38 | Infra (IR) | IR-kód küldése és nyers vétel. | Igen (szimuláltan, valódi eszközön még nincs kipróbálva: Shelly IR remote – az eszközre mentett kódok gombként, a távirányítók jele eseményként (automatizmus indító), az utoljára hallott nyers kód újra elküldhető; tetszőleges, máshonnan hozott nyers kód beírására nincs mező) |

Saját ötletek: az áramszünet utáni állapot beállítása a felületről (SHELLY-S1; kész, 0.70.0: reléknél „Áramszünet után”: ki, be, előző, bemenet szerint); fogyasztás forintban (SHELLY-S2).

## 3. Tuya, helyi (`drivers/tuya`)

HA: a hivatalos `tuya` integráció **felhőn át** dolgozik. Belépés a Smart Life / Tuya app QR-kódjával, a parancsok a
Tuya szerverein mennek át, az állapotváltozást a felhő küldi vissza (`cloud_push`), internet nélkül nem működik. A
termékeket a Tuya kategóriakódja szerint ismeri fel (`cz` aljzat, `pc` elosztó, `dj` lámpa…), és szinte minden
kategóriát támogat. Az adatpontokat a felhőtől kapott **nevükkel** kezeli (`switch_1`, `cur_power`, `add_ele`,
`child_lock`). Helyi, felhő nélküli Tuya-vezérlés a HA-ban csak nem hivatalos, külön telepíthető integrációval van
(LocalTuya, Tuya Local).

Mi **helyben**, a Tuya helyi protokollján (3.1–3.5) beszélünk az eszközzel, a felhő a vezérléshez nem kell. Ehhez kell
az eszköz saját helyi kulcsa (local key): ezt egyszer kell megszerezni, fájlból vagy a Tuya-felhőből (TUYA-02); a
Gree-vel ellentétben gyári kulccsal nem kérhető el. A helyi protokoll az adatpontokat **számmal** küldi (1 = kapcsoló,
9 = visszaszámláló, 17 = energia, 18 = áram, 19 = teljesítmény, 20 = feszültség a szokásos aljzaton); a számok
termékenként eltérhetnek, ezért a `models.json` rendeli őket a funkciókhoz. A táblázat sorai ezért a HA felhős
funkcióit veszik alapul, a megvalósításuk viszont nálunk a helyi DP-számokon át megy (a HA dokumentációja a számokat
nem sorolja fel).

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| TUYA-01 | Felderítés | A dugaljak UDP-hirdetése. | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) – a saját helyi kulcsát a felvételi ablak mutatja, azt kell beírni |
| TUYA-02 | Helyi kulcs | Kulcsimport fájlból vagy a felhőből. | Igen (valódi eszközön kész; szimuláltan is: a szimulált Tuya-felhő (Access ID / Secret a felvételi lépésben) adja a szimulált eszközök kulcsát, a kulcsfájlhoz a Tuya-azonosítójuk látszik; egy újrapárosított – új kulcsot kapott – felvett eszköz a lekért kulcsokból magától átveszi az újat, a felvételi ablak listájáról is: „Kulcsok a Tuya-felhőből”) |
| TUYA-03 | Protokoll 3.1–3.5 | Helyi titkosítás. | Igen (valódi eszközön kész, a 3.4/3.5 valódi eszközön nem próbálva; szimuláltan a 3.2–3.5: a szimulált hálózatra tett dugalj „Protokoll” választással a valódi helyi kapcsolaton át beszél egy helyi mock-szerverrel (titkosítás, 3.4/3.5-nél munkamenetkulcs); a 3.1-et csak a tinytuya beszéli, az szimuláltan nem próbálható) |
| TUYA-04 | Be/ki | Dugalj, relé. | Igen |
| TUYA-05 | Teljesítmény, feszültség, áram | Mérő dugalj. | Igen |
| TUYA-06 | Energia (kWh) | Fogyasztásmérő összesítő (add_ele). | Igen (0.80.0: a fogyasztásmérő „Energia” sora, DP 17, Wh → kWh, mint a HA; szimuláltan az idővel nő; valódi eszközön nem próbálva) |
| TUYA-07 | Gyerekzár | Kapcsoló. | Igen (0.80.0: „Gyerekzár” beállítás, DP 41; szimuláltan e2e; valódi eszközön nem próbálva) |
| TUYA-08 | Áramszünet utáni állapot | Be / ki / utolsó. | Igen (0.80.0: „Áramszünet utáni állapot” Ki / Be / Mint áramszünet előtt, DP 38; az eszköz saját szókincsével írja vissza (`power_on` / `1` / `on`); szimuláltan e2e; valódi eszközön nem próbálva) |
| TUYA-09 | Jelzőfény mód | Ki / állapot / helyzet. | Igen (0.80.0: „Jelzőfény” – a kapcsolás állapotát mutatja / kikapcsolva világít / ki, DP 40; valódi eszközön nem próbálva) |
| TUYA-10 | Visszaszámláló | Időzített kikapcsolás. | Igen (0.80.0: „Visszaszámláló” percben (0–1440), az eszköz másodpercben számol, DP 9; a lejártakor átkapcsol; szimuláltan is; valódi eszközön nem próbálva) |
| TUYA-11 | Többaljzatos elosztó, USB | Csatornánként. | Igen (0.80.0: „Tuya Wi-Fi elosztó (általános)”: a 2. aljzat kapcsolójáról ismeri fel, termékkulcs nélkül; 1–4. aljzat a saját visszaszámlálójával (DP 1–4, 9–12), USB (DP 7), a teljes elosztó mérője és beállításai; a hiányzó aljzat kimarad; szimuláltan app- és Dev Tool-e2e; valódi eszközön nem próbálva; az USB-nek nincs visszaszámlálója – a HA-ban sincs (csak `switch_usb1…6`), a DP-száma bizonytalan) |
| TUYA-12 | Izzók, LED-vezérlők | Fényerő, szín, színhőmérséklet, effektek. | Igen (0.80.0: „Tuya Wi-Fi izzó / LED-vezérlő” (v2, DP 20–26: be/ki, fényerő, szín, fehér árnyalat 2700–6500 K, visszaszámláló; a 20-as DP-ről kategória nélkül is felismeri) és „Tuya Wi-Fi izzó (régebbi)” (v1, DP 1–5, a `dj`/`dc`… kategóriából); színes módban a fényerő a szín része, mint az eszközön; az app saját jelenetei (`scene`) nincsenek kint, a HA sem kínálja őket; szimuláltan app- és Dev Tool-e2e; valódi eszközön nem próbálva) |
| TUYA-13 | Érzékelők (hőmérő, nyitás, mozgás, füst) | | Igen (0.80.0: hő- és páratartalom-mérő (`wsdcg`), nyitás (`mcs`), mozgás (`pir`), füst (`ywbj`), vízszivárgás (`sj`), mindegyik az elemével; a felhős kulcslekéréskor kapott kategóriából; szimuláltan „Szimuláció”-val (kinyitják, mozgás, füst, víz, melegebb); az elemes Wi-Fi-érzékelők alszanak: 0.83.0 óta helyben, ébredéskor olvassa őket a vezérlő (TUYA-17); a vízszivárgásnál a DP1 „1”/„2” és „alarm”/„normal” is, és az elemszint (DP3), ha küldi; valódi eszközön: a ZL-W-SJ-GW vízérzékelő helyben kipróbálva (TUYA-17: DP1 „alarm”/„normal”, DP4 elem)) |
| TUYA-14 | Redőny, termosztát, ventilátor, párásító, porszívó | További kategóriák. | Igen (0.80.0: függöny-/redőnymotor (`cl`: nyit, zár, állj, pozíció, motor iránya), termosztát (`wk`: be/ki, kívánt és mért hőmérséklet ×10, fűtés / program, gyerekzár), ventilátor (`fs`: be/ki, 6 sebesség, mód, irány), párásító (`jsq`: be/ki, kívánt és mért páratartalom), a porszívó már korábban (AENO RC2S); a DP-számok a Tuya szokásos sémái, a NOTES.md szerint valódi eszközön ellenőrizendők) |
| TUYA-15 | Felhős mód | Ha nincs helyi kulcs. | Igen (0.80.0: a „Kulcsok a Tuya-felhőből” űrlapon „Megőrzés a felhős eléréshez”: a vezérlő megőrzi az Access ID-t és a Secretet (a böngésző soha nem kapja vissza, „Elfelejtés” gombbal törölhető); ekkor a helyben nem látható eszköz (alvó elemes érzékelő, más hálózaton lévő) „Felvétel a felhőn át”-tal felvehető, és ami helyben nem válaszol, azt a vezérlő a felhő „shadow” adatain át olvassa és vezérli, ugyanazokkal a DP-kkel; ha helyben is megjelenik, ott beszél vele; a rossz kulcsot nem takarja el a felhő; szimuláltan a megőrzés és az elfelejtés e2e, a felhős olvasás és írás egy hamis felhővel unit tesztben; valódi fiókkal nem próbálva) |
| TUYA-16 | Jelenetek az appból | A Tuya app jelenetei. | Igen (0.80.0: megőrzött fiókkal a felvételi listában „Tuya-jelenetek (az appból)”: a Smart Life / Tuya Smart app minden „koppintásra futó” jelenete egy gomb (megerősítés nélkül), automatizmusból és jelenetből is megnyomható („Egy beállítás vagy gomb”); a gomb száma a jelenet azonosítójából jön, így újraindítás után is ugyanaz; szimuláltan app- és Dev Tool-e2e; valódi fiókkal nem próbálva) |
| TUYA-17 | Alvó elemes érzékelők helyben | A Wi-Fi-s elemes érzékelők (víz, füst, nyitás, mozgás, hőmérő) alszanak, csak eseménykor és időnként ébrednek. | Igen (0.83.0: ébredéskor hirdetik magukat (UDP 6667), a vezérlő ekkor azonnal helyben kiolvassa (a valódi ZL-W-SJ-GW-n mérve: hirdetés után kb. 11 s-ig fogad helyi kapcsolatot), a hirdetett protokollverziót (3.4) átveszi; alvás közben az utolsó jelentését mutatja „online”-ként, a jelentés idejével (legfeljebb 25 órán át), nem szól hozzá a hálózaton; megőrzött felhős fióknál alvás közben a felhőből olvas; újraindítás (frissítés) után az utolsó jelentését a vezérlő lemezéről mutatja (0.83.4), a még soha nem olvasottat percenként próbálja; szimuláltan az érzékelő alszik, a „Szimuláció” eseménye és a „Felébred és jelent” ébreszti; app- és Dev Tool-e2e; valódi eszközön kipróbálva (0.83.3, a ZL-W-SJ-GW vízérzékelő a Mac vezérlőn, felhő nélkül): a víz és a felszáradás ébredéskor, egy másodpercen belül a felületen; ébredéskor csak a változott DP-t küldi, a többi (elem) az előző jelentésből marad) |
| TUYA-18 | Füstérzékelő (`ywbj`) teljesen, írás alvó eszköznek | A HA: füstriasztás, szabotázs, füstsűrűség, elemszint és elemállapot, némítás (kapcsoló). | Igen, szimuláltan (0.84.0): füst (DP1), füstsűrűség (DP2), szabotázs (DP4), riasztás némítva (DP16), hiba (DP11, bitek), önteszt gombja (DP8) és eredménye (DP9) – a HA-nál több –, elemállapot (DP14) és elemszint (DP15); a „Riasztás némítása” és az „Önteszt” alvás közben várakozik (a gomb alatt: „Alszik: ébredéskor küldi el”), a következő ébredéskor megy ki, a vezérlő újraindítását is túléli; szimuláltan a füst, a tartóról levétel és az ébredés kipróbálható; app-e2e (a várakozó némítás és az ébredéskori küldés). Valódi eszközön részben (0.84.1, a tulajdonos DY-YG400A-ja a Mac vezérlőn): csak a felhőn át érhető el, mert ébredéskor nem hirdeti magát a helyi hálózaton (a gombnyomásra sem); a felhő szerint csak a füst (DP1), a szabotázs (DP4) és az elem (DP15) van rajta: a némítás és az önteszt gombja nála nem jelenik meg (alvó érzékelőn csak annak a DP-nek a gombja látszik, amelyet az eszköz valaha jelentett), az erre korábban várakozó parancs törlődik. A füstriasztás valódi füsttel nem kipróbált |
| TUYA-19 | Az érzékelő naplója (mint a Smart Life „Record”) | A gyártói app eszközönként listázza, mikor mit jelentett (pl. „Tamper alarm off”, „Normal”). A HA-ban a logbook mutatja az állapotváltozásokat. | Igen (0.85.0, minden meghajtó érzékelőjére): az Analitika fül „Napló” része: állapotváltozáskor (füst, szabotázs, nyitás, választás…), és egy alvó érzékelőnél minden jelentésekor (ébredés), akkor is, ha semmi nem változott, az elemszinttel együtt; ébredésenként egy sor; a vezérlő tárolja 35 napig. A felhőn át olvasott Tuya-érzékelő jelentésének ideje a felhőé (amikor ott jelentett), nem a lekérdezésé. Szimuláltan és app-e2e-vel kipróbálva; a valódi DY-YG400A-n a 0.85.0 után nézendő |
| TUYA-20 | Háttérfény | A dugalj / kapcsoló háttérvilágítása (`switch_backlight`). | Igen, szimuláltan (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): „Háttérfény” dugaljon, elosztón, fali kapcsolón, függönykapcsolón) |
| TUYA-21 | Túlterhelés-küszöb | A teljesítmény-figyelmeztetés határa (`warn_power`). | Igen, szimuláltan (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): „Teljesítmény-figyelmeztetés határa” W-ban, `warn_power1`) |
| TUYA-22 | Sok csatornás kapcsolók | 6 aljzatos elosztó, 5–22 gombos fali kapcsoló, csatornánkénti visszaszámlálóval. | Igen, szimuláltan (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): 6 aljzatos elosztó (5., 6. aljzat visszaszámlálóval); új modell: „Tuya Wi-Fi fali kapcsoló (többgombos)”, legfeljebb 22 kapcsoló, csatornánként visszaszámlálóval) |
| TUYA-23 | Betáplált energia, kétcsatornás mérők | `pro_add_ele`; a kétcsatornás mérők állapota, napi energiája, meddő teljesítménye. | Részben (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): a visszatáplált energia (`pro_add_ele`) a mérőn megvan; a kétcsatornás mérők külön csatornái (`cur_power1/2` stb.) még nincsenek) |
| TUYA-24 | Lámpák extrái | A mennyezeti lámpa éjszakai fénye és „ne zavarj” módja; a 2. fény; a napelemes lámpa energiatakarékos módja és akkuja. | Igen, szimuláltan (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): a mennyezeti lámpa éjszakai fénye és „ne zavarj” módja, a második fény (be/ki, fényerő); új modell: „Tuya napelemes lámpa” energiatakarékos móddal és akkuval) |
| TUYA-25 | Hőmérő extrái | Szondahőmérséklet, megvilágítás, a más DP-n jelentő változatok. | Igen, szimuláltan (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): a más DP-n jelentő változatok (`va_temperature`, `va_humidity`, elemkódok) a kódjuk szerint; külső szonda, megvilágítás) |
| TUYA-26 | Szabotázsjelzés | Nyitás-, mozgás-, víz- és hőmérő-érzékelő szabotázsa (`temper_alarm`). | Igen, szimuláltan (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): nyitás-, mozgás-, víz- és hőmérő-érzékelő; „Szimuláció”: leveszik a tartóról) |
| TUYA-27 | Függöny extrái | 2–3 függönyös motor, reggeli / éjszakai mód, az utolsó mozgás ideje, a függönykapcsoló háttérfénye. | Igen, szimuláltan (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): 2. és 3. függöny külön csatornán, reggeli / éjszakai mód, az utolsó mozgás ideje, fordított irány (kapcsoló vagy választó), háttérfény) |
| TUYA-28 | Termosztát és radiátorszelep | Fagyvédelem, hőmérséklet-korrekció, a szelep állapota, elem; a radiátorszelep (`wkf`) ablaknyitás-érzékeléssel. | Igen, szimuláltan (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): termosztát: fagyvédelem, hőmérséklet-korrekció, a szelep állapota, elem; új modell: „Tuya radiátorszelep” (`wkf`) ablaknyitás-érzékeléssel, ablak állapotával, gyerekzárral, fagyvédelemmel, korrekcióval, elemmel; „Szimuláció”: ablakot nyitnak) |
| TUYA-29 | Ventilátor és párásító teljesen | Ventilátor: lengés, időzítő, gyerekzár, hang, ionizáló, lamellaszög, lámpa; párásító: mód, fokozat, alvás, sterilizálás, hangulatfény, időzítő, hőmérséklet, vízszint. | Részben (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): ventilátor: forgás, függőleges lengés, ionizáló, párásítás, oxigén, természetes szél, hang, gyerekzár, időzítő, hőmérséklet, lámpa külön csatornán; párásító: párásítás módja és erőssége, hangulatfény, alvás, fertőtlenítés, hang, időzítő, hőmérséklet. Nincs: a ventilátor lamellaszöge (`fan_vertical` / `fan_horizontal`) és a párásító vízszintje (`level_current`): az értékszavaik nem ismertek pontosan) |
| TUYA-30 | Porszívó extrái | Porgyűjtő mód, a térkép nullázása, a hang némítása; a HA csomagjának (tuya-device-handlers) DP-i a klímához, ventilátorhoz, párásítóhoz, porszívóhoz. | Részben (2026-12-10, az eszköz DP-térképe szerint (kód alapján; térkép nélkül a régi DP-k maradnak): a hang némítása és a térkép törlése megvan; a `tuya-device-handlers` DP-i felmérve. Nincs: a porgyűjtő mód (`collection_mode`), mert a szavai nem ismertek: lehet, hogy a meglévő „Munkamód” DP-je) |
| TUYA-32 | Klíma (`kt`) | A HA Tuya-klímája: be/ki, üzemmód, célhőmérséklet (°C, a skálája szerint), mért hőmérséklet, ventilátorfokozatok, függőleges és vízszintes lengés, kijelző, ionizáló, eco, alvás, kiegészítő fűtés, gyerekzár, hangjelzés, páratartalom (mért, kívánt), időzítő és hátralévő ideje, mit csinál éppen, a hőmérséklet egysége, hibakódok. | Igen, szimuláltan (2026-12-10: a Gree-klíma panelje; a DP-ket az eszköz saját, a Tuya-felhőből a kulccsal kapott DP-térképe szerint olvassa és írja, így a gyártónként eltérő számozás sem gond; térkép nélkül (csak helyben megtalált eszköz) csak a mindenhol egyező be/ki és a két hőmérséklet, a tized fokot a nagyságából felismerve; „Szimuláció”: távirányító, kompresszorhiba). A HA ugyanígy a felhő specifikációjából dolgozik. Nincs: a `windshake` (irány enum) és a °F-es célhőmérséklet DP-je |
| TUYA-33 | Fűtőtest (`qn`) | A HA Tuya-fűtőteste: be/ki, célhőmérséklet, mért hőmérséklet, fokozat, üzemmód, eco, forgás, gyerekzár, kijelző, ionizáló, időzítő, mit csinál, teljesítmény, egység, hibakódok. | Igen, szimuláltan (2026-12-10: a klímapanelen; az eszköz DP-térképe szerint; „Szimuláció”: felborul – kikapcsol, a hiba magyarul) |
| TUYA-34 | Párátlanító (`cs`) | A HA Tuya-párátlanítója: be/ki, kívánt páratartalom (szám vagy a saját lépcsői), mért páratartalom és hőmérséklet, PM2.5, üzemmód, ventilátor, megtelt víztartály (a hibabitekből), gyerekzár, alvás, UV, szárító fűtés, világítás, ionizáló, leolvasztás, lengés, időzítő, hibakódok. | Igen, szimuláltan (2026-12-10: az eszköz DP-térképe szerint; „Szimuláció”: megtelik a víztartály) |
| TUYA-35 | Légtisztító (`kj`) | A HA Tuya-légtisztítója: be/ki, PM2.5, üzemmód, ventilátorfokozat (számok vagy szavak), levegőminőség, hőmérséklet, páratartalom, eCO2, TVOC (a saját egységében), szűrő (% és nap), összes idő és megtisztított levegő, szűrőnullázás, ionizáló, gyerekzár, UV, párásítás, világítás, időzítő, hibakódok. | Igen, szimuláltan (2026-12-10: az eszköz DP-térképe szerint; „Szimuláció”: főznek mellette – nő a PM2.5) |
| TUYA-31 | A HA többi Tuya-kategóriája | Légtisztító, párátlanító, fűtőtest, zár, kamera, vízforraló, mérők stb.: felsorolás és döntés, melyik kell. | Nem (a ~85 kategória felsorolva DP-kkel: `drivers/tuya/NOTES.hu.md`, 2026-12-09; a döntés a tulajdonosé) |

Saját ötlet: Tuya-modellek kategóriánként, a kulcslekéréskor kapott kategóriakódból (TUYA-S1).

## 4. Triones / LED BLE szalag (`drivers/triones`)

HA: `led_ble` integráció (Bluetooth, 15 s-os lekérdezés). Forrás: a HA `led_ble` kódja és a `led-ble` könyvtár
(2026-11-29), protokoll-ismeretként. A valódi vezérlő 0.61.0 óta a driver teljes csatornamodelljét jelenti (előtte csak
a régi állapotmezőket, ezért a fehér LED és a többi új funkció nem látszott). Ellenőrizve a tulajdonos Mac-vezérlőjén:
a szalag (0x15-ös modell, 6. firmware) a teljes funkciókészlettel jelentkezik; a funkciók végigpróbálása a felületről
folyamatban.

Hol látszik a felületen: a csempén a kapcsoló, a fényerő, a színkerék és a gyors színek (mérettől függően); a teljes
nézetben ezek mellett a **Fehér LED** csúszka, az **Animáció** (chipek), az **Animáció sebessége**; a Beállítások
→ Kapcsolat alatt a protokoll és a firmware.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| LEDBLE-01 | Felderítés név alapján | LEDnet (a LEDnetWF Wi-Fi-dugaljak kivételével), BLE-LED, LEDBLE, Triones, LEDBlue, Dream~, QHM-, AP-, LD-0003, Trick-. | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) |
| LEDBLE-02 | Felvétel a listából | A talált szalag egy kattintással felvehető. | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) |
| LEDBLE-03 | GATT-változatok | Írás: FFD9, FFE9, FFD5, FFE5, FF01; értesítés: FFD4, FFE4, FFD0, FFE0, FF02. | Igen |
| LEDBLE-04 | Be/ki | | Igen |
| LEDBLE-05 | RGB szín | | Igen |
| LEDBLE-06 | Fényerő | Színnél a szín skálázva, fehérnél a fehér LED szintje. | Igen |
| LEDBLE-07 | Fehér LED | A fehér csatorna önállóan (fehér mód). | Igen |
| LEDBLE-08 | Beépített effektek | 20 animáció (szivárvány, lüktetés, villogás…). | Igen |
| LEDBLE-09 | Dream-család effektjei | 255 számozott effekt a Dream-vezérlőkön, saját paranccsal. | Igen |
| LEDBLE-10 | Valódi állapot olvasása | Lekérdezés és értesítés: be/ki, mód, szín, fehér, sebesség; a rövid be/ki válasz is. | Igen |
| LEDBLE-11 | Rendszeres frissítés | A szalag állapota a háttérben frissül. | Igen |
| LEDBLE-12 | Elérhetetlenség jelzése | | Igen |
| LEDBLE-13 | Modell és firmware | A szalag saját modellszáma és firmware-verziója a beállításoknál. | Igen |
| LEDBLE-14 | Távoli Bluetooth-proxy | A HA a szalagot egy ESPHome Bluetooth-proxyn át is eléri (aktív kapcsolat), ha a gépe messze van. | Igen (2026-12-10, szimuláltan: az ESPHome Bluetooth-proxy saját eszközként vehető fel, lásd 9c.; a rajta át hallott szalag „Bluetooth-proxyn át” felvehető és vezérelhető, helyi Bluetooth nélkül is; a Shelly proxyja továbbra sem jó rá, lásd SHELLY-19) |

Ami nálunk több, mint a HA-ban: az effekt sebessége állítható (a HA-ban nem; LEDBLE-S1).

Saját ötletek: zenére és mikrofonra villogás (LEDBLE-S2); az ELK-BLEDOM / duoCo szalagok (a UX-teszt
szerint gyakoriak; a HA-ban csak külön, nem hivatalos integrációval, LEDBLE-S3).

## 5. Android TV (`drivers/androidtv`)

HA: `androidtv_remote` integráció (helyi push).

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| ATV-01 | Felderítés | Automatikus. | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) |
| ATV-02 | Párosítás kóddal | | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) – a „képernyőn” látható kódot a párosító ablak mutatja |
| ATV-03 | Be/ki | | Igen |
| ATV-04 | Hangerő, némítás | | Igen |
| ATV-05 | Aktuális alkalmazás | | Igen |
| ATV-06 | Alkalmazás indítása | Tetszőleges app azonosító szerint. | Igen (csomagnévvel, a 4 gyors gombon túl) |
| ATV-07 | Mélylinkek | URL (YouTube, Netflix, Plex…). | Igen |
| ATV-08 | Csatornaváltás | Csatornaszám. | Igen |
| ATV-09 | Távirányító gombok | D-pad, vissza, home, menü, média, számok, színes gombok… | Igen |
| ATV-10 | Hosszú nyomás | | Igen (fél másodpercig nyomva tartva) |
| ATV-11 | Szövegbevitel | Szöveg a fókuszban lévő mezőbe. | Igen |
| ATV-12 | Saját alkalmazáslista | App azonosító → név, ikon. | Igen (admin szerkeszti, mindenkinek látszik) |
| ATV-13 | Teljes gombkészlet | Minden Android TV-gombkód. | Igen (305 kód: a gyakoriak gombként, bármelyik a „Bármely gomb” kereshető listájából, kóddal és rövid magyarázattal, vagy szabadon beírva) |
| ATV-14 | Assistant gomb | | Igen |
| ATV-15 | Ébresztés Casttal | | Igen (valódi eszközön kész; szimuláltan is: „Szimuláció” → „Mély készenlét”, a TV offline, a widget kapcsolója mégis bekapcsolja: Casttal ébred) |
| ATV-16 | Lejátszás vezérlése | Lejátszás/szünet gombokkal. | Igen |
| ATV-17 | Eszközadatok a TV-től | Gyártó, típus, szoftververzió a távirányító-kapcsolat configure válaszából (HA: eszközadatok). | Igen (2026-12-10, szimuláltan: a TV remote_configure üzenetéből a gyártó, a típus és a távirányító-szolgáltatás verziója diagnosztikaként; a típus az eszköz modellneve) |
| ATV-18 | Ismételt gombnyomás | `remote.send_command` `num_repeats` és `delay_secs` (pl. hangerő tízszer). | Igen (2026-12-10, szimuláltan: „Gomb többször” művelet automatizmusban és jelenetben: gomb, hányszor (1–50), szünet a nyomások között (0–10 mp); egy új leállítja a még futót) |
| ATV-19 | Újrapárosítás ugyanazon az eszközön | A HA reauth folyamata, ha a TV elfelejtette a vezérlő tanúsítványát. | Igen (2026-12-10, szimuláltan és a vezérlő tesztjében: a figyelmeztetés gombja a beállításokba visz, ott az „Újrapárosítás” kártya kódot kér a TV-től, és az új tanúsítvánnyal ugyanaz az eszköz kapcsolódik újra; neve, automatizmusai, előzményei maradnak) |
| ATV-20 | ADB-s kapcsolat | A HA régebbi `androidtv` integrációja: képernyőkép, ADB-parancsok, pontosabb lejátszási állapot, forráslista (fejlesztői mód kell a TV-n). | Nem (más protokoll; 2026-12-09-i felmérés) |

Saját ötlet: az Android TV és a Cast összevonása egy eszközzé (ATV-S1, M11).

## 6. Google Cast (`drivers/cast`)

HA: `cast` integráció (helyi).

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| CAST-01 | Felderítés | mDNS. | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) |
| CAST-02 | Lejátszás, szünet, leállítás, következő, előző, tekerés | | Igen |
| CAST-03 | Hangerő, némítás | | Igen |
| CAST-04 | Be/ki (TV ébresztése) | | Igen |
| CAST-05 | Mi szól (cím, előadó, album, kép, pozíció) | | Igen |
| CAST-06 | URL lejátszása | Hang, kép, videó. | Igen |
| CAST-07 | Hangszórócsoport, tagok hangereje | | Igen |
| CAST-08 | Saját hangok (csengő, riasztás) | | Igen |
| CAST-09 | Jelenetben, automatizmusban lejátszás | | Igen |
| CAST-10 | Push frissítés | | Igen |
| CAST-11 | Alkalmazások: YouTube, Plex, BBC, Supla… | App-specifikus lejátszás. | Nem |
| CAST-12 | Médiatallózás | | Nem |
| CAST-13 | Felolvasás (TTS) | A HA `tts.speak`: a szöveg hangfájlként a hangszórón. | Igen (2026-12-13, szimuláltan: a teljes nézet „Bemondás” mezője, az automatizmusok és jelenetek „Bemondás” lejátszása, az AI `play_media` `say:<szöveg>` címe; a központ hangján (Piper hangok bővítmény, Macen enélkül a gép saját hangja), a vezérlő szolgálja ki a hangszórónak; valódi hangszórón még nem próbált) |
| CAST-14 | Vezérlőpult kivetítése | A felület egy nézete a Chromecaston. | Nem |
| CAST-15 | Ismert címek, engedélyezett eszközök | Felderítés más alhálózaton. | Nem |
| CAST-16 | Lejátszás metaadatokkal | Saját cím és kép a lejátszáshoz. | Igen (2026-12-10, szimuláltan: a teljes nézet „Kép” mezője, az automatizmusok „Kép címe” argumentuma; a `play_media` `image` argumentuma elhagyható, a korábban mentettek érvényesek maradnak) |
| CAST-17 | A TV bemenetjelzése (HDMI-CEC) | A HA a Chromecastot kikapcsoltnak mutatja, ha a TV nem az ő bemenetén áll (a CEC `isActiveInput` hamis); a HA `ignore_cec` opciója ezt kikapcsolja azoknál a TV-knél, amelyek rosszul jelzik. (A felmérés leírása – „ne kapcsolja át a TV bemenetét” – pontatlan volt: a pychromecast és a HA forrása szerint az opció csak az állapot értelmezését változtatja.) | Igen (2026-12-10, szimuláltan: a Chromecast (TV) „A TV bemenetjelzésének figyelmen kívül hagyása (HDMI-CEC)” beállítása, a vezérlő őrzi meg) |
| CAST-18 | A csoporttag a csoport lejátszását mutatja | Ha egy csoport szól, a HA a tag hangszórónál is mutatja, mi szól (a csoport médiája). | Igen (2026-12-10, szimuláltan: ha a tag maga nem játszik, a csoportja médiáját mutatja, a lejátszás-parancsai a csoportnak mennek, a hangereje a sajátja; a csoport és a tag ugyanazon a vezérlőn legyen) |

Saját ötletek: helyi TTS felhő nélkül (CAST-S1: a CAST-13 ezt már így tudja, a Piper helyben fut a központon); Nest Hub képei (CAST-S2).

## 7. Philips Hue (`drivers/hue`)

HA: `hue` integráció (helyi push, V2 bridge).

Szimuláltan minden kipróbálható: a szimulált Hue Bridge-en 4 lámpa (egy effektes színes, egy gradiens szalag, egy
fehér, egy csak fényerős), 2 szoba és egy zóna jelenetekkel és okos jelenettel, mozgásérzékelő (hőmérséklet,
fény), dimmer kapcsoló, Tap dial, Secure nyitásérzékelő, két Hue automatizmus, egy entertainment terület; a
„Szimuláció” panelen: mozgás, melegedés, sötétedés, gombnyomások, tekerés, ajtónyitás, szabotázs, lemerülő elem,
Zigbee-kiesés, a Hue appban indított jelenet, entertainment indulása.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| HUE-01 | Felderítés, párosítás gombbal | | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) – a bridge gombját a felvételi ablak „A bridge gombjának megnyomása (szimulált)” gombja nyomja meg |
| HUE-02 | Push frissítés | Eseményfolyam. | Igen |
| HUE-03 | Be/ki, fényerő | | Igen |
| HUE-04 | Szín, színhőmérséklet | | Igen |
| HUE-05 | Lámpánkénti nevek | | Igen |
| HUE-06 | Átmenet (transition) | | Igen (lámpánként és szobánként az „Átmenet” csúszka, 0–60 s; a lámpa- és szobaparancsok és a jelenetek előhívása ennyi idő alatt megy végbe; a vezérlő újraindulásáig marad) |
| HUE-07 | Villogtatás (azonosítás) | | Igen („Azonosítás (felvillan)” = HA rövid flash; „Lassú villogás” = HA hosszú flash, lámpán és szobán) |
| HUE-08 | Effektek (gyertya, tűz, szikra…) | Időzített effektek is. | Igen (a lámpa saját effektjei, sebességgel (effects_v2); napfelkelte, naplemente (30 perc); „Állandó szín” leállítja) |
| HUE-09 | Gradiens lámpák | Pontonkénti szín. | Igen, HA szintjén (a gradiens lámpa egész színe, effektjei; pontonként: HUE-21) |
| HUE-10 | Szobák és zónák | Csoportos lámpa. | Igen (csatorna 1000 + csoportszám: be/ki, fényerő, szín, színhőmérséklet a tagjai szerint) |
| HUE-11 | Jelenetek | Aktiválás, dinamikus mód, okos jelenetek. | Igen (szobánként „Jelenet” lista: a jelenetek, a dinamikusan is indíthatók „(dinamikus)” változattal, az okos jelenetek; a futó jelenet látszik; jelenet szerinti sebesség/fényerő-felülírás: HUE-S2) |
| HUE-12 | Mozgásérzékelők | És a be/ki kapcsolójuk. | Igen (csatorna 2000 + érzékelőszám; „Mozgásérzékelés bekapcsolva”) |
| HUE-13 | Hőmérséklet, fényerő-érzékelő | | Igen (lux; mindkettő ki-be kapcsolható) |
| HUE-14 | Nyitásérzékelő, szabotázs | | Igen (Secure nyitásérzékelő; szabotázs diagnosztikaként) |
| HUE-15 | Gombok, dimmerek, Tap (események) | Automatizmus indítók. | Igen (gombonként esemény: lenyomva, nyomva tartva, rövid / hosszú nyomás, vége; a Tap dial tekerője jobbra/balra; számolva, „Gombnyomás” automatizmus indítható róla) |
| HUE-16 | Elemszint | | Igen (elemszint és „Gyenge elem”) |
| HUE-17 | Zigbee-elérhetőség | | Igen (eszközönként „Kapcsolódva (Zigbee)”) |
| HUE-18 | Entertainment terület | | Igen, HA szintjén (aktív-e; indítani HA-ban sem lehet) |
| HUE-19 | Bridge firmware | | Igen (a bridge és minden eszköz firmware-e, a bridge frissítési állapota; a Hue automatizmusai be/ki kapcsolhatók, mint HA-ban) |
| HUE-20 | V1 bridge | Régi bridge, lekérdezéssel. | Nem (a kerek, 2020 óta nem frissülő bridge; külön, lekérdezéses kapcsolat kellene) |
| HUE-21 | Gradiens lámpa pontonként | A HA a gradiens lámpa minden pontját rejtett „Segment n” lámpaként adja (szín és átmenet). | Igen (2026-12-10, szimuláltan: minden pont külön „Színátmenet pontja” csatorna, saját színnel; a lámpa „Színátmenet módja” beállítása: folytonos, tükrözött, véletlen pontok, szakaszok) |
| HUE-22 | Szoba mozgása és fényereje | `grouped_motion`, `grouped_light_level` szobánként / zónánként, ha egynél több érzékelő van benne. | Igen (2026-12-10, szimuláltan: a szoba / zóna csatornáján mozgás és megvilágítás) |
| HUE-23 | MotionAware | `security_area_motion` / `convenience_area_motion`: mozgásérzékelés a lámpákból, zónánként. | Igen (2026-12-10, szimuláltan: területenként egy „MotionAware” csatorna, két mozgásérzékelővel: a hétköznapi és a biztonsági) |
| HUE-24 | Jelenet sebességgel és fényerővel | `hue.activate_scene` `scene_customization`: `speed` 0–100, `brightness` 1–255. | Igen (2026-12-10, szimuláltan: a szoba „Jelenet fényereje” és „Dinamikus jelenet sebessége” beállítása, a jelenet indításakor küldve) |
| HUE-25 | A Zigbee-kapcsolat részletei | `zigbee_connectivity`: kapcsolódva, nincs, kapcsolódási hiba, csak egyirányú. | Igen (2026-12-10: „Zigbee-kapcsolat” diagnosztika: kapcsolódva, nincs kapcsolat, kapcsolati hiba, csak egyirányú) |
| HUE-26 | Kapcsolat figyelmen kívül | A HA opciója: kiválasztott eszközöknél ne jelezze, ha a bridge elérhetetlennek mondja (pl. falikapcsolóról kapcsolt lámpa). | Igen, felépítésből: nálunk a Zigbee-állapot csak diagnosztika, a lámpa nem lesz tőle elérhetetlen (csak a bridge elérése számít) |

Saját ötletek: gradiens lámpa pontonkénti színe (HUE-S1: kész, HUE-21); jelenet indítása saját sebességgel és fényerővel (HA
`hue.activate_scene`, HUE-S2: kész, HUE-24); az „Átmenet” megőrzése a vezérlő újraindulása után (HUE-S3).

## 8. Ecowitt időjárás-állomás (`drivers/ecowitt`)

HA: `ecowitt` integráció (az átjáró küldi az adatot a HA-nak, helyi push). Mi az átjáró helyi API-ját kérdezzük le,
beállítás nélkül.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| ECO-01 | Kinti és benti hőmérséklet, pára | | Igen |
| ECO-02 | Légnyomás | | Igen |
| ECO-03 | Szél: sebesség, lökés, irány | | Igen |
| ECO-04 | Csapadék intenzitás, napi összeg | | Igen |
| ECO-05 | Heti, havi, éves csapadék | Igen, szimuláltan (2026-12-10: heti, havi, éves csapadék (`0x11`, `0x12`, `0x13`)) |
| ECO-06 | Napsugárzás (W/m²), UV-index | | Igen |
| ECO-07 | Megvilágítás (lux) | Igen, szimuláltan (2026-12-10: megvilágítás luxban a napsugárzásból (`0x15`; a gyártó szorzója: 1 W/m² = 126,7 lx; Klux és Kfc beállításnál is)) |
| ECO-08 | Harmatpont | Számított. | Igen, szimuláltan (2026-12-10: harmatpont (`0x03`)) |
| ECO-09 | PM2.5, PM10, CO2 | | Igen |
| ECO-10 | PM1, PM4 | Igen, szimuláltan (2026-12-10: PM1, PM4 a levegőminőség-mérőn (WH46, `co2` lista `PM1`, `PM4`)) |
| ECO-11 | Talajnedvesség | | Igen |
| ECO-12 | Talajhőmérséklet | Igen (2026-12-10: a talaj- / vízhőmérő a WN34 (`ch_temp`), ECO-17; a WH51 talajnedvesség-mérő hőmérsékletet nem küld) |
| ECO-13 | Villámlás: szám, távolság | | Igen |
| ECO-14 | Szivárgás | | Igen |
| ECO-15 | Esik-e most | Bináris. | Igen, szimuláltan (2026-12-10: „Most esik” a piezo esőmérőről (`srain_piezo`); a hagyományos esőmérőnek nincs ilyen jelzése) |
| ECO-16 | Szenzoronkénti elemszint és jelerő | | Igen |
| ECO-17 | Csatornás hő- és páramérők | WN31, WN34. | Igen |
| ECO-18 | Mértékegységek (°F, mph, inHg) | | Igen |
| ECO-19 | Levélnedvesség | WN35 érzékelő, csatornánként (HA: sensor). | Igen, szimuláltan (2026-12-10: levélnedvesség (`ch_leaf`, WN35), csatornánként; új katalógusosztály: `sensor:leaf_wetness`) |
| ECO-20 | Hőérzet, hőindex, szélhűtés | Számított értékek (HA: feels like, heat index, windchill). | Részben (2026-12-10: hőérzet (`3`), látszólagos hőmérséklet (`4`), VPD (`5`), feketegömb- és WBGT-hőmérséklet (`0xA1`, `0xA2`) megvan; külön hőindex és szélhűtés az átjáró helyi API-jában nincs) |
| ECO-21 | A nap legnagyobb széllökése | `0x19` (HA: max daily gust). | Igen, szimuláltan (2026-12-10: a nap legerősebb széllökése (`0x19`)) |
| ECO-22 | Eső: esemény, 24 órás, összes | `0x0D`, `0x7C`, `0x14` (HA: rain event, 24h, total). | Igen, szimuláltan (2026-12-10: esemény (`0x0D`), 24 órás (`0x7C`), összes (`0x14`)) |
| ECO-23 | 24 órás átlagok, AQI | PM2.5, PM10, CO2 24 órás átlaga, a levegőminőség-index (HA: sensorok). | Igen, szimuláltan (2026-12-10: a PM2.5-mérők és a WH45/46 24 órás átlagai (`PM25_24H`, `PM10_24H`, `CO2_24H`) és a PM2.5 levegőminőségi indexe (`PM25_RealAQI`)) |
| ECO-24 | Piezo esőmérő (WS90) | A `piezoRain` lista: intenzitás, esemény, napi…éves, a kondenzátor feszültsége. | Részben (2026-12-10: a piezo esőmérő saját csatornán: most esik, intenzitás, esemény, napi, 24 órás, heti, havi, éves, összes (`piezoRain`); a kondenzátor feszültsége a helyi API-ban nem ismert) |
| ECO-25 | Abszolút légnyomás | `abs` (a relatív mellett). | Igen, szimuláltan (2026-12-10: abszolút légnyomás (`wh25` `abs`)) |
| ECO-26 | Az utolsó villámlás ideje | WH57: a legutóbbi villám időpontja (HA: timestamp sensor). | Igen, szimuláltan (2026-12-10: az utolsó villám ideje (`lightning` `timestamp`, Unix-időként helyi időre írva; más alakban ahogy jön)) |

## 9. 4moms mamaRoo babahinta (`drivers/mamaroo`)

**HA: nincs.** A Home Assistantben nincs hivatalos mamaRoo-integráció. Közösségi (nem hivatalos, HACS-ból
telepíthető) integráció csak az újabb UPPAbaby mamaRoo5-höz van (`WStameris4/ha-uppababy-mamaroo`, 2026 október,
korai állapot); a 4moms mamaRoo 4-hez csak egy ESPHome-konfiguráció (külön ESP32 kell hozzá) és egy 2020-as
Python-példa létezik. Ezért itt a mérce a hinta saját appjának funkciókészlete és a közösségi integráció, nem a HA.

**Protokoll (próbálva 2026-11-29, a tulajdonos 4moms mamaRoo 4-esén, `devtool/python/mamaroo_probe.py`):**
Bluetooth LE, helyben, felhő és fiók nélkül. Bluetooth-név `Blimp1.0`, szolgáltatás `622d0100-…`, egyetlen
karakterisztika (`622d0101-…`: írás és értesítés). A mamaRoo 4-hez **nem kell párosítás vagy kötés**, a kapcsolat
nem szakad meg. Parancs: `43 <mező> <érték>`; az állapotot a hinta másodpercenként magától küldi (`53 …`, 13 bájt).
Minden alábbi parancs kétszer egymás után hibátlanul lefutott; a nem érvényes érték (pl. 7-es hangsáv) hibajelzés
nélkül figyelmen kívül marad, ezért minden parancsot a hinta saját jelentéséből kell ellenőrizni. A mamaRoo5
(UPPAbaby) ugyanezt a protokollt beszéli, de párosítást, kézfogást és Bluetooth-kötést kér.

Hol látszik a felületen (`packages/baby-swing`, ikonokkal): **kicsi kártya** – az állapot (pl. „Hintázik · Mozgás 5”),
a kikapcsoló és az indító/megállító gomb; **nagy kártya** (az alapméret) – ugyanezek, és „MOZGÁS” és „SEBESSÉG” címmel
a mozgásprogramok és a sebesség ikonsora; közepes méret nincs. **Teljes nézet** – nagy állapotfelirat, a beépített
leállásig hátralévő idő, indítás/megállítás és be/ki, mozgás, sebesség, időzítő, hang, hangsáv, hangerő, és a
biztonsági tájékoztató. Az indításhoz második koppintás kell (a gomb belül gyűrűvel lüktet, buborék: „Koppints újra
az indításhoz”), a megállítás egy koppintás. A mozgásprogramok és hangsávok sorszámot kapnak („Mozgás 1–5”,
„Hang 1–6”, a sorszámot mutató ikonnal): a tulajdonos döntése (2026-11-30), mert nem biztos, hogy minden hintán
ugyanaz a sorrend; nevet nem adunk nekik.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| MAMAROO-01 | Felderítés | Bluetooth-hirdetés: a szolgáltatás-azonosító (a cím időnként változik). | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) |
| MAMAROO-02 | Kapcsolat | mamaRoo 4: párosítás nélkül; mamaRoo5: párosítás (zenegomb hosszan) és kötés. | Igen (valódi eszközön kész; szimuláltan is: a „Szimulált eszköz” → „A szimulált hálózatra” után a „Most látható” listában, a felvétele a driver saját párosításán megy át) (mamaRoo 4) |
| MAMAROO-03 | Be/ki | Készenlétből is bekapcsol (`43 01`). | Igen |
| MAMAROO-04 | Mozgás be/ki | `43 02`; leállításkor 3–5 s-ig lassít. | Igen (indítás megerősítéssel, leállítás egy koppintással) |
| MAMAROO-05 | Mozgásprogram | 5 program (`43 04 1–5`), mozgás közben is váltható. | Igen (sorszámos ikonok: Mozgás 1–5) |
| MAMAROO-06 | Sebesség | 1–5 (`43 06`), mozgás előtt és közben is. | Igen (ikonok) |
| MAMAROO-07 | Hang be/ki | `43 03`. | Igen |
| MAMAROO-08 | Hangsáv | 6 sáv (`43 05 1–6`). | Igen (sorszámos ikonok: Hang 1–6; nevet szándékosan nem kapnak) |
| MAMAROO-09 | Hangerő | 1–5 (`43 07`); a mamaRoo5-ön 1–4. | Igen (ikonok) |
| MAMAROO-10 | Automatikus kikapcsolás | A beépített 4 órás leállás hátralévő ideje (olvasás). | Igen (a teljes nézetben) |
| MAMAROO-11 | Élő állapot | Másodpercenkénti jelentés: a panelen tett változás is azonnal látszik. | Igen (valódi eszközön kész; szimuláltan is: a szimulált eszköz teljes nézetében a „Szimuláció” rész váltja ki) – a panel gombjai (be, mozgás, gyorsabban, következő mozgás, hang) |
| MAMAROO-12 | Időzítő | Leállítás N perc múlva (`43 0A`), az aktuális hintázásra; a következő indítás újra 4 órával kezd. | Igen (élőben igazolva: 1 perc után magától megállt) |
| MAMAROO-13 | Panelzár | `43 0B`; a mamaRoo 4-en még nem próbálva (az állapotában nincs ilyen bájt). | – (a mamaRoo 4 nem jelzi; ellenőrizendő, van-e) |
| MAMAROO-14 | mamaRoo5 (UPPAbaby) | Párosítás, kézfogás, programok (presetek), panelzár az állapotban. | Nem (csak a mamaRoo 4 támogatott) |

**Biztonsági szabály (MAMAROO-B1, saját, nem technikai korlát):** automatizálás **nem kapcsolhatja be a hintát, és
nem indíthatja el a mozgását** (akkor sem, ha a hinta már be van kapcsolva, de áll). Minden más automatizálható, ha
a hinta már megy: mozgásprogram, sebesség, hang be/ki, hangsáv, hangerő, valamint a leállítás és a kikapcsolás. A
tipikus használat: a baba fekszik, a hinta már megy, és egy automatizálás váltogatja a zenét vagy a mozgásprogramot.

A felület ezt ki is mondja, hogy ne tűnjön hiányosságnak:
- az automatizálás-szerkesztőben a hinta kapcsolója „Ha megy” / „Kikapcsolva”: a „Ha megy” beállításai csak akkor
  futnak, ha a hinta már megy; „mozgás be” nincs, csak „mozgás leállítása”. Felettük pajzs ikonnal: „Biztonsági
  okból automatizálás nem kapcsolhatja be a hintát és nem indíthatja el a mozgását – ezt szándékosan nem engedjük. Ha
  a hinta már megy, minden más beállítása automatizálható.”
- a hinta teljes nézetében ugyanez a tájékoztató;
- a központ is elutasítja az ilyen automatizálást (nem csak a felület rejti el): mentéskor `swing_start_not_allowed`,
  futáskor, ha a hinta nem megy, `swing_not_running` („a hinta nem megy (automatizálás biztonsági okból nem indítja
  el)”) – ilyenkor semmit nem küld neki.

Kézzel, a felületről indítható (megerősítéssel); a leállítás mindig, mindenkinek elérhető.

Saját ötletek: zene a hinta AUX-bemenetén egy vezérlő (pl. Pi) hangkimenetéről, kábellel (MAMAROO-S1); a mozgás
közben jövő, még ismeretlen `44 …` üzenetek megfejtése (motor- vagy mozgásadat; MAMAROO-S2); „altatás vége”
automatizmus: a hangot lassan lehalkítja, majd leállítja a mozgást (MAMAROO-S3).

## 9b. iTag kulcskereső – Blow KL01 és klónjai (`drivers/itag`)

**HA: nincs beépített integráció.** A jelenlétet (hatótávon belül van-e) a HA általános Bluetooth-követői adják
(`bluetooth_le_tracker`, `private_ble_device`), a gombot és a csipogtatást egy közösségi (HACS) integráció; az
ESPHome-ban egy ESP32-n át a gomb érhető el. Itt a mérce ezek összessége, egy eszközben (részletek:
`drivers/itag/NOTES.hu.md`).

**Protokoll (szabványos Bluetooth-szolgáltatások, a tulajdonos KL01-esén még nincs kipróbálva):** párosítás, kötés
és kulcs nélkül. Gomb: `FFE0/FFE1` értesítés, csak élő kapcsolaton; csipogás most: Immediate Alert `1802/2A06`
(0 csend, 1 halk, 2 hangos); csipogás a kapcsolat megszakadásakor: Link Loss `1803/2A06` (minden kapcsolódáskor
újra kell írni); elem: `180F/2A19` (nem mindegyiken). Bluetooth-név a manifestben a szokásosak (`iTAG*`, `KL01*`,
`Blow*`…); a KL01 valódi nevét a `python -m drivers.itag find` mondja meg.

Hol látszik a felületen: közepes kártya (a közös képesség-widgetekkel): csipogás kapcsoló, hatótávon belül, a gomb
utolsó nyomása; a teljes nézetben ezen felül a „Csipogjon, ha kiviszik a hatótávból” beállítás, az elem és a
jelerősség.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| ITAG-01 | Felderítés | Bluetooth-hirdetés a neve alapján, egy kattintással felvehető. | Igen (szimuláltan is); valódi KL01-en még nincs kipróbálva |
| ITAG-02 | Gomb | Egy nyomás és dupla nyomás (két nyomás 0,6 s-on belül) eseményként, automatizmus indítható vele. | Igen (szimuláltan: „Szimuláció” → A gomb megnyomása); 0.78.0: a közös eseménynevekkel (`single_push`, `double_push`), feliratuk az automatizmusoknál) |
| ITAG-03 | Csipogtatás (megkeresés) | Kapcsoló; 30 s után magától leáll. Automatizmus-műveletként is („Csipogjon”). | Igen (0.78.0: automatizmusból is; a Dev Toolban is leáll) |
| ITAG-04 | Hatótávon belül | Állapot, nem hiba: kivitt kulcs = „nincs hatótávon belül”, automatizmus reagálhat rá. | Igen (szimuláltan: „Kiviszik a hatótávból”; 0.78.0: automatizmus-feltétel „Hatótávon belül” – „Kikerül a hatótávból”) |
| ITAG-05 | Csipogás, ha kiviszik | Nem / halk / hangos (Link Loss); alapból „Nem”. | Igen |
| ITAG-06 | Elem | Százalék, ha a kulcskereső megadja. | Igen (diagnosztika) |
| ITAG-07 | Jelerősség | A legutóbbi megtaláláskor (dBm). | Igen (diagnosztika) |
| ITAG-08 | Türelmi idő a távozás előtt | A HA `bluetooth_le_tracker` `consider_home` beállítása (alapból 180 s): egy rövid kapcsolatvesztés nem számít távozásnak. | Igen (2026-12-10, szimuláltan: „Várakozás, mielőtt »nincs hatótávon belül«” beállítás, 0–600 s, alapból a HA-é: 180 s; a vezérlő őrzi meg; a várakozás végén a csempe magától vált) |

Saját ötletek: „Elfelejtetted a kulcsot?” automatizmus-sablon (az ajtó nyílik, a kulcs hatótávon belül marad;
ITAG-S1); a gomb dupla nyomása a telefon megkeresésére (értesítés hanggal; ITAG-S2).

## 9c. ESPHome Bluetooth-proxy (`drivers/esphome_proxy`) – 2026-12-10

**HA:** az `esphome` integráció egy Bluetooth-proxyt az ESPHome natív API-ján ér el (aioesphomeapi), a `bluetooth`
integráció pedig a `bleak-esphome` révén úgy használja, mint egy távoli Bluetooth-adaptert: a proxy hirdetései a
felderítésbe kerülnek, és a Bluetooth-integrációk (pl. a `led_ble`) aktív kapcsolatot nyitnak rajta át. Forrás:
az ESPHome `api.proto`-ja, az aioesphomeapi és a bleak-esphome kódja (2026-12-10), protokoll-ismeretként. Miért
kell: a LED-szalag (LEDBLE-14) messze lehet a vezérlő gépétől; egy kb. 5 €-s ESP32 a közelében elég. Valódi proxyn
még nem futott: a Noise-kézfogás a hivatalos tesztvektorokon, a teljes út egy szimulált proxyn (socketen is) próbált.

Hol látszik a felületen: a proxy saját eszközként: a csempén a szabad Bluetooth-kapcsolatok és a hallott eszközök
száma, a teljes nézetben az ESPHome-verzió, a panel és hogy titkosított-e a kapcsolat. A rajta át hallott LED-szalag
az „Eszköz csatlakoztatása” listájában „Bluetooth-proxyn át (név)” jelzéssel áll, és ugyanúgy egy kattintással
felvehető, mint a vezérlő saját Bluetooth-áról hallott.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| EBP-01 | Felderítés | mDNS (`_esphomelib._tcp`); felvétel cím alapján is. | Igen (valódin mDNS-sel; szimuláltan a „Szimulált eszköz hozzáadása” felől) |
| EBP-02 | Titkosított API | Noise_NNpsk0_25519_ChaChaPoly_SHA256 az ESPHome-konfiguráció API-kulcsával; titkosítás nélküli proxy is. Rossz kulcsnál a kulcsot kéri. | Igen (a hivatalos Noise-tesztvektorokkal és a szimulált proxyval ellenőrizve) |
| EBP-03 | Aktív kapcsolat a proxyn át | Csatlakozás (V3, gyorsítótár nélkül), szolgáltatások, írás válasszal és anélkül, értesítés a CCCD-leíró írásával. | Igen (a Triones-szalag saját Bluetooth-kódja megy rajta, változtatás nélkül) |
| EBP-04 | Hirdetések a felderítésbe | A proxy nyers hirdetései (a név az AD-ból); egy új eszköz azonnal megjelenik. | Igen |
| EBP-05 | A legjobb proxy | Ha több proxy hallja, a legerősebb jelű viszi a kapcsolatot. | Igen |
| EBP-06 | Szabad kapcsolatok | A proxy szabad és összes Bluetooth-kapcsolata. | Igen |
| EBP-07 | Újracsatlakozás | A megszakadt API-kapcsolat a következő olvasásnál újraépül; a ping életben tartja. | Igen |
| EBP-08 | Bluetooth-párosítás (bonding) a proxyn át | A HA `pair` / `unpair` hívásai. | Nem (a mi Bluetooth-eszközeinknek nem kell; ha kell egy újnak, akkor jön) |
| EBP-09 | Gyorsítótárazott kapcsolat | `CONNECT_V3_WITH_CACHE`: a kliens őrzi a szolgáltatások listáját, gyorsabb kapcsolódás. | Nem (mindig cache nélkül kapcsolódik: egy fél másodperccel lassabb) |
| EBP-10 | Az iTag és a mamaRoo a proxyn át | A többi Bluetooth-meghajtó is használja. | Nem (egyelőre a Triones-szalag; a másik kettő tartós kapcsolatot tart, külön kell átnézni) |
| EBP-11 | A szkennelés módja | Aktív / passzív szkennelés állítása (`FEATURE_STATE_AND_MODE`). | Nem |

Saját ötlet: a proxy teljes nézetében a hallott Bluetooth-eszközök listája jelerősséggel (EBP-S1; ma a diagnosztikában
van).

## 10. Robotporszívók – első eszköz: AENO RC2S (Tuya, helyi) – felmérés, 2026-11-30

**Felépítés:** minden robotporszívó egy közös `vacuum` képességet kap a katalógusban (indítás, szünet, megállás,
haza, szívóerő, állapot, mód…) és egy közös felületet (kártya, teljes nézet, automatizmusok) – márkától függetlenül.
Az AENO RC2S a meglévő Tuya-meghajtó egy modellje lesz (`models.json`: a terméktípusa és az adatpontjai); egy másik
Tuya-porszívó csak egy újabb modellsor. Más platform (pl. Roborock / Xiaomi) saját meghajtót kap, ugyanezzel a
képességgel és felülettel.

**Felderítés (2026-11-30, `devtool/python/aeno_probe.py`):** az RC2S a helyi hálón Tuya-eszközként hirdeti magát
(UDP, 3.3-as protokoll, terméktípus `v0pgfrtfjohuyd4a`), a helyi Tuya-portja (6668) nyitva: helyben vezérelhető lesz.
Az AENO app tehát fehércímkés Tuya app. A „Felfedezve” listában „Ismeretlen Tuya-eszköz”-ként látszik (a
terméktípusa még nincs a modelltáblában). Ami hiányzik: a helyi kulcs (a Tuya-fiókból, az AENO-fiók összekapcsolásával
egy Tuya IoT-projekttel – újrapárosítás nélkül; ha az AENO app ezt nem engedi, átpárosítás a Smart Life appba), utána
az adatpontok feltérképezése.

Az eszköz (a tulajdonosé, tesztelhető): AENO RC2S (ARC0002S fehér; az RC3S / ARC0003S ugyanez feketében). A gyártó és
a kereskedők adatai szerint lézeres (LDS/LiDAR) navigáció, térkép és virtuális szobák, 2500 Pa szívóerő, 0,6 l
portartály, 350 ml víztartály felmosókendővel, kb. 130 perc üzemidő, vezérlés az **AENO** appal (Tuya-alapú, lásd
fent).

- **Tuya-alapú** (a felderítés igazolta): a meglévő helyi Tuya-meghajtó a „sd” (robot vacuum) kategória
  adatpontjaival bővül. A helyi kulcs a Tuya-felhőből kérhető le (TUYA-02) – ha az AENO app nem
  párosítható a Tuya / Smart Life appal, a kulcs megszerzése a nehéz pont. Az adatpontok számai eszközönként
  eltérnek (más porszívókon pl. `power_go` DP 1 vagy 2, `direction_control` DP 3 vagy 4, `suction` DP 14): a
  pontos lista az eszköz saját specifikációjából jön (Tuya IoT: Device Specification), a `models.json` rendeli őket
  a funkciókhoz.

HA: a `vacuum` entitás (StateVacuumEntity) és – Tuya-eszköznél – a `tuya` integráció „sd” kategóriájának kiegészítő
entitásai (select, number, switch, sensor, button; bináris érzékelő nincs). A HA a Tuya-porszívót felhőn át kezeli;
mi helyben. Forrás: a HA vacuum dokumentációja (actions, triggers, conditions, VacuumEntityFeature) és a tuya
integráció kódja (const.py DPCode-ok, select/number/switch/sensor/button.py), protokoll-ismeretként.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| VAC-01 | Indítás | `vacuum.start` (Tuya: `power_go`). | Nem (szimuláltan kész – „AENO RC2S robotporszívó” szimulált modell –; a valódi RC2S-en a helyi kulcs és az adatpontok ellenőrzése hátravan) – kártyán ▶ |
| VAC-02 | Szünet | `vacuum.pause` (Tuya: `pause`). | Nem (szimuláltan kész – „AENO RC2S robotporszívó” szimulált modell –; a valódi RC2S-en a helyi kulcs és az adatpontok ellenőrzése hátravan) – kártyán ⏸, takarítás közben; utána „Folytatás” |
| VAC-03 | Leállítás | `vacuum.stop`. | Nem (szimuláltan kész – „AENO RC2S robotporszívó” szimulált modell –; a valódi RC2S-en a helyi kulcs és az adatpontok ellenőrzése hátravan) – kártyán ■ |
| VAC-04 | Vissza a dokkolóba | `vacuum.return_to_base` (Tuya: `switch_charge`). | Nem (szimuláltan kész – „AENO RC2S robotporszívó” szimulált modell –; a valódi RC2S-en a helyi kulcs és az adatpontok ellenőrzése hátravan) – kártyán ⌂; néhány másodperc múlva „Dokkolva” |
| VAC-05 | Helyi (spot) takarítás | `vacuum.clean_spot` (Tuya: `mode` spot/spiral, ha a modellnek van). | Nem (az RC2S nem tudja: a módjai között – smart, zone, pose, select_room – nincs helyi takarítás, a pontra küldéshez térképkoordináta kell; a gomb nála nem jelenik meg) |
| VAC-06 | Megkeresés | `vacuum.locate`: a porszívó megszólal (Tuya: `seek`). | Nem (szimuláltan kész – „AENO RC2S robotporszívó” szimulált modell –; a valódi RC2S-en a helyi kulcs és az adatpontok ellenőrzése hátravan) – teljes nézetben „Megkeresés” |
| VAC-07 | Szívóerő | `vacuum.set_fan_speed` a modell saját listájából (Tuya: `suction`, pl. gentle/normal/strong). | Nem (szimuláltan kész – „AENO RC2S robotporszívó” szimulált modell –; a valódi RC2S-en a helyi kulcs és az adatpontok ellenőrzése hátravan) – teljes nézetben „Szívóerő” |
| VAC-08 | Állapot | Takarít, dokkolva, áll, szünetel, visszatér, hiba (`cleaning`, `docked`, `idle`, `paused`, `returning`, `error`; Tuya: `status`). | Nem (szimuláltan kész – „AENO RC2S robotporszívó” szimulált modell –; a valódi RC2S-en a helyi kulcs és az adatpontok ellenőrzése hátravan) – a kártyán szóval (Takarít, Dokkolva, Áll, Szünetel, Megy a dokkolóba, Hiba + hibakód) |
| VAC-09 | Akkumulátor | Külön érzékelő (a HA-ban már nem az entitás része; Tuya: `electricity_left`). | Nem (szimuláltan kész – „AENO RC2S robotporszívó” szimulált modell –; a valódi RC2S-en a helyi kulcs és az adatpontok ellenőrzése hátravan) – akkumulátor-érzékelő a teljes nézetben |
| VAC-10 | Parancs küldése | `vacuum.send_command`: nyers parancs (Tuya: egy adatpont írása). | Nem |
| VAC-11 | Szobák / területek takarítása | `vacuum.clean_area`: a HA-területekhez rendelt szobák (szegmensek) takarítása (térképes, lézeres gépeken). | Nem |
| VAC-12 | Térkép | A térkép megléte (a HA-ban csak információ, nincs művelete). | Nem |
| VAC-13 | Automatizmus-indítók és feltételek | Elkezdte, szüneteltette, hibára futott, visszaért a dokkolóba, visszaindult; feltételként: takarít, dokkolva, szünetel, hibás, visszatér. | Igen (0.80.0: az „Eszköz értéke” feltételnél a porszívó „Állapot”-a (takarít, dokkolva, áll, szünetel, visszatér, hiba) „ez:” / „nem ez:”, legalább N percig; a hibája szövegként, az akkumulátora számként; az indítás, szünet, leállítás, dokkolás automatizmus-műveletként; szimuláltan; valódi RC2S-en nem próbálva) |
| VAC-14 | Takarítási mód | Tuya „sd” select `mode` (pl. automata, szélek mentén, spirál, véletlen). | Nem (szimuláltan kész; az RC2S módjai közül csak az „Automata” állítható gombbal – a zóna, a pont és a szobák térképet igényelnek, lásd VAC-11) |
| VAC-15 | Vízmennyiség (felmosás) | Tuya select `cistern`. | Igen (szimuláltan és az RC2S modelltáblájában: „Vízmennyiség” ki / alacsony / közepes / magas; mellette „Munkamód”: csak szívás / csak felmosás / mindkettő, „Mop felszerelve”, „Y-mintás felmosás”) |
| VAC-16 | Porgyűjtési mód | Tuya select `collection_mode` (dokkolós ürítés, ha van). | Nem |
| VAC-17 | Hangerő | Tuya number `volume_set`. | Igen (szimuláltan és az RC2S modelltáblájában: „Hangerő”, „A hang nyelve”) |
| VAC-18 | Ne zavarjanak | Tuya switch `switch_disturb`. | Igen (szimuláltan és az RC2S modelltáblájában: „Ne zavarjanak”; az időszaka (DP 33, bájtos) még nem) |
| VAC-19 | Hangjelzések némítása | Tuya switch `voice_switch`. | Nem |
| VAC-20 | Aktuális takarítás | Takarított terület és idő (Tuya: `clean_area`, `clean_time`). | Igen (szimuláltan és az RC2S modelltáblájában: az utolsó takarítás ideje és területe) |
| VAC-21 | Összesítők | Összes terület, idő, takarítások száma (Tuya: `total_clean_area`, `total_clean_time`, `total_clean_count`). | Igen (szimuláltan és az RC2S modelltáblájában: összes terület, takarítások száma, összes idő) |
| VAC-22 | Kopó alkatrészek | Oldalkefe, főkefe, szűrő, felmosókendő hátralévő élettartama (Tuya: `edge_brush`, `roll_brush`, `filter`, `duster_cloth`). | Igen (szimuláltan és az RC2S modelltáblájában: oldalkefe, hengerkefe, szűrő, mop – százalékban, lefelé kerekítve, és hátralévő órában; az eszköz a felhasznált perceket küldi, a Smart Life-fal egyezik) |
| VAC-23 | Kopó alkatrészek nullázása | Gombok csere után (Tuya: `reset_edge_brush`, `reset_roll_brush`, `reset_filter`, `reset_duster_cloth`). | Igen (szimuláltan és az RC2S modelltáblájában: „Nullázás: …” gombok) |
| VAC-24 | Térkép nullázása | Tuya button `reset_map`. | Nem |
| VAC-25 | Kézi vezérlés | Tuya `direction_control` (DP 12): előre, balra, jobbra, állj. HA-ban nincs. | Igen (szimuláltan és az RC2S modelltáblájában: „Távirányítás” csatorna) |
| VAC-26 | Szőnyegen erősebb szívás, folytatás töltés után, szobánkénti beállítások | Tuya `auto_boost` (45), `break_clean` (27), `customize_mode_switch` (39). | Igen (szimuláltan és az RC2S modelltáblájában) |
| VAC-27 | Firmware | Tuya `device_info` (DP 34, base64 JSON; a MAC-et és a modul azonosítóját nem mutatjuk). | Igen (diagnosztikaként) |
| VAC-28 | Szobák helyben (DP 15 keretei) | Szobalista névvel (0x25), szobatakarítás (0x14), átnevezés (0x24), összevonás (0x1e); a lista csak változáskor jön. | Nem (a felvétel igazolta a formátumokat; a térképes döntéssel együtt) |

Saját ötletek: kézi irányítás nyilakkal a teljes nézetben (VAC-S1; Tuya `direction_control` – a HA-ban nincs);
a hibakód magyarul, értesítéssel (VAC-S2; Tuya hiba-adatpont); „takarítás, amikor mindenki elment” jelenet a
jelenlét alapján (VAC-S3); figyelmeztetés, ha egy kopó alkatrész a végéhez ér (VAC-S4).

Kész (0.72.0): a közös `vacuum` képesség (katalógus), a porszívó-felület (kártya: állapot szóval, ▶/⏸, ■, ⌂,
helyi takarítás; teljes nézet: megkeresés, szívóerő, üzemmód, akkumulátor), a Tuya-meghajtóban az RC2S modellsora a
Tuya szabványos LiDAR-porszívó adatpontjaival (1 indítás/leállítás, 2 szünet, 3 dokkolóba, 4 mód, 5 állapot, 8
akkumulátor, 9 szívóerő, 11 megkeresés, 28 hibák – **a valódi eszköz adatmodelljével (Tuya IoT „Query Things Data Model”) igazolva, 2026-11-30**), a valódi
Tuya-porszívó a vezérlőn a csatornamodelles úton megy (nem dugaljként), a „Felfedezve” listában „AENO RC2S
robotporszívó” néven jelenik meg; szimulált modell „Szimuláció”-val (a saját gombja, elakad, kézzel a dokkolóra) és
e2e smoke.

A valódi eszközön (2026-11-30): a helyi kulcs megvan (Tuya IoT projekt), az eszköz „device22” fajta – a sima
állapotlekérdezésre „json obj data unvalid”-ot felel, az adatpontjait név szerint kell kérni (CONTROL_NEW); a kapcsolat
ezt felismeri, és a modellsorban szereplő adatpontokat kéri. Hátravan: a felvétel és a kipróbálás a felületről.

## 11. TP-Link Tapo / Kasa (`drivers/tapo`) – 2026-12-03

**Kör:** aljzatok (P100/P105, P110/P115, P110M/KP125M), elosztók (P300, P304M), fali kapcsolók (S500/S505) és
fényerő-szabályzók (S500D/S505D), izzók (L510/L520, L530/L535), LED-szalagok (L920/L930), valamint a régi Kasa
aljzatok (HS100/HS103/HS105/KP105, HS110/KP115), elosztó (HS300), kapcsolók (HS200/HS210, HS220) és izzók
(KL125/KL130); a többi Tapo/Kasa eszköz az „egyéb” sorral, amit jelent. **2026-12-04 (0.80.0):** a P400M/P410M
kültéri dugalj és a H100/H200 hub az érzékelőivel (T110 nyitás, T100 mozgás, T300 vízszivárgás, T310/T315 hő- és
páramérő, S200B gomb), a TAPO-28…36 sorok. **2026-12-05 (0.82.0):** a KE100 radiátor-termosztátfej a hub
gyerekeként, a TAPO-37…40 sorok; a H200 hub saját (HTTPS-es) protokollja, TAPO-41; a robotporszívók (RV30 Max,
RV20 Max Plus, RV10), TAPO-42…49; a kamerák (C2xx forgatható, C4xx akkus), TAPO-50…55. **Nem része ennek a
körnek** (külön tétel a 12. pontban): a csengők (a csengetés eseményét még senki nem olvassa helyben), a KS240 ventilátor-kapcsoló és a KL430 szalag szabad effektjei.

**Protokoll (felmérés: a HA `tplink` integrációja és az openHAB `tapocontrol` kötése, protokoll-tudásként):** a
Tapo és az újabb Kasa „smart” JSON-t beszél (`component_nego` szerint, egy `multipleRequest`-ben olvasva), KLAP-on
(v2: a TP-Link-fiók sha1-ei, v1: md5-jei) vagy a régebbi AES „securePassthrough”-on; a régi Kasa „iot” JSON-t,
XOR-ral a 9999-es TCP-porton (vagy KLAP-on). A felfedezés UDP 20002 (RSA-kulccsal) és 9999 szórással. Részletek:
`drivers/tapo/NOTES.hu.md`.

HA: a `tplink` integráció entitásai ezekre az eszközökre (switch, light, sensor, binary_sensor, number, select,
button) és a beállítási folyamata (felfedezés, fiók, újrahitelesítés), valamint a diagnosztikája.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| TAPO-01 | Be/ki | Aljzat, fali kapcsoló (`switch` entitás). | Igen (kártyán kapcsoló; szimuláltan minden modellen) |
| TAPO-02 | Elosztó aljzatai | Aljzatonként külön kapcsoló, saját névvel (`control_child`, a régieknél `child_ids`). | Igen (aljzatonként csatorna, a nevük az eszközből; P300, P304M, HS300) |
| TAPO-03 | Fényerő | Izzó, szalag, fényerő-szabályzó (`light`). | Igen (élőben is, húzás közben) |
| TAPO-04 | Szín | Színárnyalat és telítettség (`hs`). | Igen (színkerék és színgombok; L530, L920, KL130) |
| TAPO-05 | Színhőmérséklet | Az izzó saját tartományában. | Igen (L530: 2500–6500 K, KL130: 2500–9000 K) |
| TAPO-06 | Fényeffektek | A szalag effektjei (`effect_list`; a régi KL430-nál `sequence_effect` / `random_effect`). | Igen (8 saját effekt – sorozat és véletlen, ahogy a HA két szolgáltatása – sebességgel, kikapcsolással; a gyártó appjából indított beépített effekt neve látszik, és innen leállítható; szimuláltan: „Effekt indítása a gyártó appjából”) |
| TAPO-07 | Fény-előbeállítások | `light_preset` (az eszköz mentett színei, fényerői). | Igen (teljes nézetben választható; az éppen illőt jelzi) |
| TAPO-08 | Fokozatos be- és kikapcsolás, átmenet | `smooth_transition_on/off` (Tapo), a régi dimmer felfutása, a régi izzó átmenete. | Igen (felfutási és lekapcsolási idő; a régi izzónál „Átmenet”, minden változással elküldve) |
| TAPO-09 | Pillanatnyi teljesítmény | `current_consumption`. | Igen (kártyán W; elosztón aljzatonként) |
| TAPO-10 | Mai és havi fogyasztás | `consumption_today`, `consumption_this_month`. | Igen (kWh, teljes nézetben) |
| TAPO-11 | Összes fogyasztás, feszültség, áram | `consumption_total`, `voltage`, `current` (ahol mér). | Igen (P110M/KP125M, P304M, a régi Kasák mérői) |
| TAPO-12 | Bekapcsolva óta | `on_since`. | Igen („bekapcsolva ennyi ideje”) |
| TAPO-13 | Automatikus kikapcsolás | `auto_off_enabled`, `auto_off_minutes`, `auto_off_at`. | Igen (be/ki, percek, „kikapcsol ennyi idő múlva”; aljzaton, elosztó aljzatán, fali kapcsolón, dimmeren) |
| TAPO-14 | Túlterhelés-védelem | `power_protection_threshold`, `overloaded`. | Igen (be/ki, határ wattban, „Túlterhelve” jelzés; szimuláltan: „Túlterhelés”) |
| TAPO-15 | Túlmelegedés | `overheated`. | Igen (szimuláltan: „Túlmelegedés”) |
| TAPO-16 | Jelzőfény | `led`. | Igen |
| TAPO-17 | Gyerekzár | `child_lock`. | Igen (ahol van, pl. P100) |
| TAPO-18 | Automatikus firmware-frissítés | `auto_update_enabled`; a firmware verziója. | Igen (kapcsoló; a firmware és a hardververzió a diagnosztikában és a beállításokban) |
| TAPO-19 | Wi-Fi jel | `rssi`, `signal_level`, `ssid`. | Igen |
| TAPO-20 | Felhőkapcsolat | `cloud_connection`. | Igen (szimuláltan: „Felhőkapcsolat megszakad”) |
| TAPO-21 | Az eszköz órája | `device_time`. | Igen |
| TAPO-22 | Újraindítás | `reboot` gomb. | Igen (megerősítéssel) |
| TAPO-23 | Felfedezés | A HA a hálózaton keresi (UDP, DHCP). | Igen (UDP 20002 a Tapóknak, 9999 a régi Kasáknak, 30 s-onként; „Most látható” lista; cím szerint is felvehető) |
| TAPO-24 | Felvétel a fiókkal | A TP-Link-fiók e-mail-címe és jelszava; a gyári (kötetlen) fiókok. | Igen (ha az eszköz kéri, a felület az e-mail-címet és a jelszót kéri; KLAP v2/v1, AES, XOR magától; a vezérlő tárolja, nem mutatja) |
| TAPO-25 | Új jelszó (újrahitelesítés) | A HA reauth folyamata, ha a fiók jelszava megváltozott. | Igen (a kártya jelzi; az eszköz beállításaiban „Fiók cseréje”; szimuláltan: „A TP-Link-fiók jelszavát megváltoztatták”) |
| TAPO-26 | Diagnosztika | Letölthető, titkok nélkül. | Igen (a fiók soha nincs benne) |
| TAPO-27 | Automatizmusok | Kapcsolás, fényerő műveletként; állapot, teljesítmény feltételként; a HA-ban minden entitás szolgáltatása (number, select, switch, button) hívható. | Igen (be/ki és fényerő művelet, címkével aljzatonként is; „Egy beállítás vagy gomb” művelet: bármely állítható beállítása – LED, időzítő, védelem, előbeállítás, átmenet, effekt – és az újraindítás; feltétel: bármely aljzat be/ki állapota, fényereje, teljesítménye, energiája, minden mérése és állapota – 0.80.0) |
| TAPO-28 | Kültéri dugalj (P400M/P410M) | A P410M egy, a P400M két aljzattal, fogyasztásméréssel (Matter is). | Igen (saját modellsor: be/ki, teljesítmény, mai/havi/összes fogyasztás, feszültség, áram, automatikus kikapcsolás, jelzőfény; a P400M két aljzata az elosztókéhoz hasonlóan csatornánként, mindkettő a saját mérőjével – 0.82.0-tól saját szimulált modell, „Tapo P400M outdoor plug, two sockets”; szimuláltan mindkettő app- és Dev Tool-e2e; valódi eszközön nem próbálva) |
| TAPO-29 | Hub és érzékelői | A H100/H200 a rádiós érzékelőit `get_child_device_list`-tel adja, mindegyik `control_child`-dal érhető el (HA: a hub és minden érzékelője külön eszköz). | Igen (a hub egy eszköz, minden érzékelője egy saját csatorna a nevével, mindig ugyanazzal a számmal; a később párosított magától megjelenik; szimuláltan mind az öt fajtával) |
| TAPO-30 | A hub szirénája | `alarm` kapcsoló, `alarm_sound`, `alarm_volume`, `alarm_duration` (HA: siren entitás a hangokkal). | Igen (Sziréna kapcsoló, hang a hub saját listájából, hangerő némától hangosig, időtartam 1–300 s, „A szirénát elindította”; szimuláltan a szivárgásra magától is megszólal) |
| TAPO-31 | Nyitásérzékelő (T110) | `is_open`. | Igen („Nyitva” / „Zárva”; szimuláltan: „Kinyitják / becsukják az ajtót”) |
| TAPO-32 | Mozgásérzékelő (T100) | `motion_detected`. | Igen („Mozgás” / „Nincs mozgás”; szimuláltan) |
| TAPO-33 | Vízszivárgás-érzékelő (T300) | `water_alert`, a szivárgás állapota, a saját riasztása. | Igen („Szivárgás!” / „Száraz”, az állapota (száraz, víz, szárad), szól-e a riasztása; szimuláltan) |
| TAPO-34 | Hő- és páramérő (T310/T315) | `temperature`, `humidity`, `temperature_warning`, `humidity_warning`, a kijelző mértékegysége. | Igen (hőmérséklet, páratartalom, mennyivel van kívül a kényelmes tartományon, a kijelző °C / °F választható – nálunk mindig °C-ban; szimuláltan: „Melegebb lesz”) |
| TAPO-35 | Okosgomb (S200B/S200D) | A gomb nyomásai és elforgatása (az eszköz eseménynaplója, `get_trigger_logs`). | Igen (egy és dupla nyomás, forgatás balra / jobbra eseményként, automatizmus-indítóként; a vezérlő indulása előtti nyomás nem indít; szimuláltan; a HA-ban ez nincs, nálunk több) |
| TAPO-36 | Érzékelők állapota | `battery_low`, `rssi`, `signal_level`, `report_interval`, elérhető-e. | Igen (gyenge elem, jelerősség, jelentési idő, „A hub eléri”, firmware a teljes nézetben, csendes sorokban; szimuláltan: „Lemerül a nyitásérzékelő eleme”) |
| TAPO-37 | Radiátor-termosztátfej (KE100) | A hub gyereke (`subg.trv`): `target_temp`, `current_temp`, a `min_control_temp`/`max_control_temp` határ, `frost_protection_on` (HA: climate fűtés / ki, a cél- és a mért hőmérséklet). | Igen (klíma Ki / Fűtés üzemmóddal – a „Ki” a fej fagyvédelme –, kívánt hőmérséklet 0,5 °C-os lépésben a fej határai közt, a mért hőmérséklet; új célérték fűtésre kapcsol, mint az appban; szimuláltan: „Felmelegszik a szoba a radiátornál”) |
| TAPO-38 | A szelep állapota | `trv_states` (`heating`, `progress_calibration`) (HA: a termosztát pillanatnyi tevékenysége). | Igen („Szelep”: áll, fűt, kalibrál, csak fagyvédelem – diagnosztikai sorban; szimuláltan: „A szelep kalibrál / kész”) |
| TAPO-39 | Hőmérséklet-korrekció | `temp_offset` −10…+10 °C (HA: number entitás). | Igen (beállításként a teljes nézetben) |
| TAPO-40 | Gyerekzár, elem | `child_protection`, `battery_percentage` (HA: kapcsoló és akkumulátor-szenzor). | Igen (gyerekzár kapcsoló – a fej gombjai nem működnek –, az elem töltöttsége %-ban, a többi érzékelőhöz hasonlóan gyenge elem, jelerősség) |
| TAPO-41 | A H200 hub (HTTPS) | A H200 nem a H100 protokollján beszél: HTTPS (443), kétlépcsős bejelentkezés (cnonce, a jelszó sha256/md5 hash-e, `stok`), AES-titkosított `securePassthrough` `Seq` és `Tapo_tag` fejléccel, „cam” JSON (`getDeviceInfo`, `getSirenConfig`/`setSirenStatus`, `getLedStatus`, `getChildDeviceList`), az érzékelők `controlChild`-dal (HA: python-kasa `SslAesTransport` + `SmartCamProtocol`). | Igen (0.82.0: saját modell „Tapo H200 hub”; ugyanazok az érzékelők és a sziréna, mint a H100-nál; a hangerő 1–10-es skáláját halk/közepes/hangos-ra képezzük, néma nincs; újraindítás nincs (a HA-ban sincs); a régebbi firmware md5-ös, titkosítatlan munkamenete is; szimuláltan app- és Dev Tool-e2e, a valódi kapcsolat HTTPS-mock szerverrel tesztelve; valódi eszközön nem próbálva) |
| TAPO-42 | Robotporszívó: takarítás | `setSwitchClean`, `setRobotPause`, `setSwitchCharge`, a `getVacStatus` állapota és hibája (HA: vacuum start / pause / return_home, állapot). | Igen (0.82.0: Indítás, Szünet, Folytatás (szünetből nem kezd újat), Dokkolóba – hazafelé a Szünet ott megállítja –, a tevékenység (takarít, szünetel, hazatér, dokkolón, áll, hiba) és a hiba szövege magyarul (beakadt kefe, beszorult, kivett portartály …); szimuláltan: „Indítás / megállítás a porszívó gombjával”, „Végez és visszaér”, „Beakad az oldalkefe”) |
| TAPO-43 | Szívóerő, takarítási körök, szőnyeg | `setCleanAttr` {`suction` 1–5, `clean_number` 1–3}, `setCarpetClean` (HA: fan speed, number, switch). | Igen (szívóerő: csendes, normál, turbó, max, ultra; takarítási körök 1–3; szőnyegen erősebb szívás) |
| TAPO-44 | Mop | `getMopState`, `setCleanAttr` {`cistern` 0–3} (HA: binary sensor, select). | Igen (mop felszerelve; vízmennyiség ki / kevés / közepes / sok a kártyán is; szimuláltan: „A mopot leveszik / visszateszik”) |
| TAPO-45 | Porgyűjtő állomás (Plus) | `setSwitchDustCollection`, `getDustCollectionInfo` / `setDustCollectionInfo` (HA: button, switch, select). | Igen (A portartály ürítése gomb; automatikus ürítés ki / okos / kímélő / kiegyensúlyozott / maximum; csak a Plus modellnél) |
| TAPO-46 | Kopóalkatrészek | `getConsumablesInfo` (percek), `resetConsumablesTime` (HA: sensor és reset button alkatrészenként). | Igen (hengerkefe 400 h, oldalkefe 200 h, szűrő 200 h, érzékelők 30 h, töltőérintkezők 30 h: %-ban és hátralévő órában, nullázás megerősítéssel) |
| TAPO-47 | Takarítási adatok | `getCleanInfo` (a mostani: terület, idő, haladás), `getCleanRecords` (utolsó és összes), `getAreaUnit` (HA: sensorok). | Igen (mostani terület / idő / haladás, utolsó takarítás ideje, területe, időpontja, összes terület, idő, darab; m²-ben, a ft²-ben vagy pingben mérő gépnél átszámolva) |
| TAPO-48 | Hangszóró, gyerekzár, akku | `playSelectAudio` {`seek_me`}, `getVolume` / `setVolume`, `getChildLockInfo` / `setChildLockInfo`, `getBatteryInfo` (HA: locate, number, switch, battery). | Igen (megkeresés hanggal, hangerő 0–100%, gyerekzár, akkumulátor) |
| TAPO-49 | Átvitel | KLAP HTTPS-en a 4433-as porton (újabb firmware), a régebbin bejelentkezés e-mail + a jelszó md5-je, token (python-kasa `SslTransport`). | Igen (mindkettő, valódi HTTPS-mock szerverrel tesztelve; a TPAP-os firmware (pl. RV20 Max Plus 1.3.0) helyben senkinél nem vezérelhető – a modell súgója megmondja; valódi eszközön nem próbálva) |
| TAPO-50 | Kamera: kép és videó | RTSP `stream1` / `stream2` (554-es port) a kamerafiókkal (Tapo app → Speciális beállítások → Kamerafiók; nem a TP-Link-fiók). A kép a videóból vágva (PyAV) (HA: camera entity, ffmpeg). | Igen (0.82.0: a kamerafiók a beállítások új kártyáján, a kamerán kipróbálva; kép a csempén, élővideó és felvétel a vezérlő átjáróján; elutasított fióknál a beállítások szólnak) |
| TAPO-51 | Adatvédelmi mód | `getLensMaskConfig` / `setLensMaskConfig` (HA: switch „privacy mode”). | Igen (a csempéről és a teljes nézetből; szimuláltan: „Az appban adatvédelmi módba teszik”) |
| TAPO-52 | Észlelések | `getDetectionConfig` (mozgás) és a személy-, háziállat-, jármű-, ugatás-, nyávogás-, üvegtörés-, babasírás-, szabotázs-, vonalátlépés-észlelés `get/set…Config` (HA: switchek). | Igen (a mozgásérzékelés a kamera kapcsolója, a többi beállítás-kapcsoló, amit a kamera tud) |
| TAPO-53 | Események képpel | `getLastAlarmInfo` (`last_alarm_time`, `last_alarm_type`) minden olvasáskor (HA: last alert sensor). | Igen (új időpont → „Mozgás” esemény, a kép megőrizve legfeljebb 30 mp-enként; a vezérlő eseménykori klipje is; szimuláltan: „Mozgást észlel”) |
| TAPO-54 | Forgatás és pozíciók | `do` → `motor.move` (`x_coord`, `y_coord`), `getPresetConfig`, `motorMoveToPreset`, `addMotorPostion`, `deletePreset` (HA: pan/tilt gombok, preset select). | Igen (lépések a nagy csempéről, pozícióra állás, mentés és törlés a teljes nézetben; a kamera nem mondja meg, hol áll) |
| TAPO-55 | Sziréna, LED, akku, újraindítás | `getSirenConfig/Status/TypeList`, `setSirenStatus/Config`, `getLedStatus/setLedStatus`, `basic_info.battery_percent`, `rebootDevice` (HA: siren, switch, battery, button). | Igen (a sziréna a H200-éval közös kód) |
| TAPO-56 | Ventilátor és lámpa fali kapcsoló (Kasa KS240) | `Module.Fan`: be/ki, sebesség 1–4, `fan_sleep_mode`; mellette a lámpa fényereje (HA: fan, switch, light). | Nem (nincs ilyen modellünk; 2026-12-09-i felmérés) |
| TAPO-57 | Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M) | `pir_enabled`, a mozgás, a környezeti fény (`ambient_light`) (HA: switch, binary sensor, sensor). | Nem (nincs ilyen modellünk; 2026-12-09-i felmérés) |
| TAPO-58 | Érzékelő párosítása a hubhoz | A hub `pair` / `unpair` gombja: új rádiós érzékelő felvétele, levétele (HA: button). | Igen (2026-12-10, szimuláltan, H100 és H200: „Új érzékelők párosítása” a hub saját beállításai közt, a párosítás állapotával; „Levétel a hubról” érzékelőnként, megerősítéssel) |
| TAPO-59 | A kamera forgatási lépése | `pan_step`, `tilt_step` (HA: number, fokban). | Igen (2026-12-10, szimuláltan: „Forgatási lépés”, „Döntési lépés” fokban, alapból 30° és 10°; a nyilak és a billentyűk ennyit forgatnak) |
| TAPO-60 | Az utolsó szivárgás ideje | `water_alert_timestamp` (T300) (HA: sensor). | Igen (2026-12-10, szimuláltan: „Utolsó szivárgás” a T300 diagnosztikájában) |
| TAPO-61 | A HA további modelljei | Tapo L900/L630, S505D, KP303/KP400/EP40, KS205/KS225, további kamerák (C100, C200, C220, C520WS) és a D230 csengő; a HA a közös modulok szerint kezeli őket. | Részben (az „egyéb” modellsor a közös modulokat érti; saját szimulált modell és e2e nincs; 2026-12-09-i felmérés) |

Saját ötletek: a fiókot elég egyszer megadni, a következő eszköz már kérdés nélkül bekerül (TAPO-S1, kész); egy
helyen megadott új jelszót a többi, ugyanahhoz a fiókhoz kötött eszköz is átveszi (TAPO-S2, kész).

Valódi eszközön: még nem (nincs kéznél Tapo vagy Kasa eszköz); a protokollt a mock helyi szervere (KLAP v2 és v1,
AES, XOR) és a többi projekt rögzített válaszai igazolják.

## 12. ONVIF-kamerák és videós kapucsengők (`drivers/onvif`) – 2026-12-04

**Kör (v1, „Kamera – induló funkciókészlet”):** minden ONVIF Profile S/T kamera és csengő (Reolink, Hikvision, Dahua,
TP-Link Tapo és VIGI, Amcrest, Axis…) a helyi hálózaton: kép, események, forgatás/döntés/nagyítás presetekkel, az
infravörös fény és az ablaktörlő, újraindítás, óra; 0.82.0 óta a vezérlő saját, tiszta Python stream-átjárójával
(`drivers/_core/rtsp.py`, `video.py`, `streams.py`, letöltött függőség nélkül) élővideó, felvétel, Cast-lejátszás és
kétirányú hang is. Tervek:
„Kamera eszköz brainstorming” és „Kamera – induló funkciókészlet és bővítési út” (claude.ai doksik).

HA: a közös `camera` entitás (állapot, be/ki, mozgásérzékelés be/ki, `snapshot`, `record`, `play_stream`, kép-proxy,
MJPEG, HLS/WebRTC a go2rtc-vel, `orientation` és `preload_stream` beállítás) és az `onvif` integráció (WS-Discovery,
felhasználó/jelszó, csak H.264-profilok, `onvif.ptz` szolgáltatás, PullPoint/webhook események, IR-lámpa, ablaktörlő,
autofókusz kapcsolók, újraindítás és időbeállítás gomb, diagnosztika). Részletek: `drivers/onvif/NOTES.hu.md`.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| ONVIF-01 | Felfedezés | WS-Discovery (a HA is ezzel keres). | Igen (Probe a 239.255.255.250:3702 csoportnak 30 s-onként; „Most látható” lista; cím szerint is felvehető; szimuláltan „A szimulált hálózatra”) |
| ONVIF-02 | Felvétel a kamera fiókjával | Felhasználónév és jelszó; hibás jelszó; új jelszó (reauth). | Igen (a felület a felhasználónevet és a jelszót kéri; WS-Security jelszókivonat, a kamera órájához igazítva; „Fiók cseréje”; szimuláltan: „A kamera jelszavát megváltoztatták”) |
| ONVIF-03 | Profilok | A HA csak H.264-profillal veszi fel. | Igen (a legnagyobb és a legkisebb H.264-profil a fő- és az al-folyam, a teljes nézetben látszik; H.264 nélkül a H.265-ösök: az élővideó ott megy, ahol a böngésző dekódolja a H.265-öt, máshol másodpercenkénti kép magyarázattal; szimuláltan: „A kamera csak H.265-öt küld”) |
| ONVIF-04 | Pillanatkép | `camera_image`, `snapshot`, kép-proxy rövid életű tokennel. | Igen (a csempén, csak ha látszik; „Fotó mentése”; a kép a vezérlőtől jön, a központ nem tárolja; API v1: `…/camera/snapshot`) |
| ONVIF-05 | Élőkép | HLS / WebRTC (go2rtc), MJPEG-proxy. | Igen (a teljes nézetben valódi videó: a vezérlő RTSP-n (TCP) olvassa a kamera H.264-folyamát, átkódolás nélkül fragmentált MP4-be csomagolja, a központ továbbítja, a böngésző MSE-vel játssza; egy kamerát egyszer olvas, akárhány néző; ahol a böngésző nem tudja, másodpercenként frissülő kép) |
| ONVIF-06 | Be- és kikapcsolás | `turn_on` / `turn_off`. | Igen (a vezérlő tartja: kikapcsolva nincs kép és eseménykép; jelenetben, automatizmusban is) |
| ONVIF-07 | Mozgásérzékelés be/ki | `enable/disable_motion_detection`. | Igen (a vezérlő szűri az észleléseket; a szabotázs, a bemenet és a tárolóhiba továbbra is jön) |
| ONVIF-08 | Események | Mozgás, emberalak, jármű, állat, hang, szabotázs, digitális bemenet, tárolóhiba (`binary_sensor`, `event`). | Igen (PullPoint, a kamera témái szerint, azonnal: külön szálon várakozó lekérdezés, a kamera az esemény pillanatában válaszol; automatizmus-indítóként; szimuláltan: látogató, autó, hang, letakarás, bemenet, tárolóhiba) |
| ONVIF-09 | Csengetés | Videós csengő látogató-eseménye. | Igen (a csengő modellnél `doorbell` esemény; szimuláltan: „Megnyomják a csengőt”) |
| ONVIF-10 | Forgatás, döntés, nagyítás | `onvif.ptz`: folyamatos, relatív, abszolút mozgás, sebesség, megállás. | Igen (a felületen lépésenként, hogy ne maradhasson mozgásban; a driver mindhárom módot tudja) |
| ONVIF-11 | Presetek | `GotoPreset`. | Igen (chipek a nagy csempén és a teljes nézetben; mentés névvel és törlés is – a HA-ban ez nincs) |
| ONVIF-12 | Alaphelyzet | `GotoHomePosition`. | Igen (ahol a kamera tudja) |
| ONVIF-13 | Infravörös fény, ablaktörlő | Kiegészítő parancsok (`tt:IRLamp`, `tt:Wiper`). | Igen (ha a kamera PTZ-csomópontja kínálja; a teljes nézet beállításaiban) |
| ONVIF-14 | Autofókusz | `imaging` szolgáltatás kapcsolója. | Igen (ahol a kamera képbeállításai kínálják: „Autofókusz” kapcsoló a teljes nézetben, jelenetben és automatizmusban is) |
| ONVIF-15 | Újraindítás, óra beállítása | `reboot`, `set_system_date_and_time` gombok. | Igen (az újraindítás megerősítéssel) |
| ONVIF-16 | Kép elforgatása, tükrözése | `orientation` beállítás. | Igen (0/90/180/270°, tükrözés; a csempén és a teljes nézetben) |
| ONVIF-17 | Stream előtöltése | `preload_stream`. | Igen (kameránkénti „Előtöltés” beállítás: a vezérlő nyitva tartja a folyamot, az élőkép azonnal indul, a felvételnek van előzménye) |
| ONVIF-18 | Kicsinyített kép | `camera_image(width, height)`. | Igen (a csempe a saját szélességének megfelelő képet kér; kis kérésre a kamera al-profiljának képe jön; `…/camera/snapshot?width=`) |
| ONVIF-19 | Felvétel | `record` (hossz, visszatekerés). | Igen (`record` művelet hosszal és visszatekeréssel – a gyűrűpufferből a kezdés előtti másodpercek is –, a felületen gombbal, automatizmusból is; MP4 a vezérlőn, legfeljebb 30 db / 600 MB; a teljes nézetben listázva, visszajátszható, törölhető) |
| ONVIF-20 | Lejátszás médialejátszón | `play_stream`. | Igen (a teljes nézet „Lejátszás itt” menüjéből bármely Cast-eszközre: a vezérlő HLS-t (fMP4) ad egy rövid életű, csak erre a kamerára szóló címen) |
| ONVIF-21 | Kétirányú hang | Előzetes funkció (WebRTC). | Igen (a „Beszéd” gombot nyomva tartva a böngésző mikrofonja μ-law hangként az ONVIF backchannelen a kamera hangszórójára megy; ahol a kamerának nincs hangszórója, a gomb nem látszik) |
| ONVIF-22 | Eseményképek | A Nest-integráció helyi eseménykép-tára. | Igen (az utolsó 50 esemény képe a vezérlőn, legfeljebb 7 napig és 20 MB-ig; a teljes nézetben, nagyítható) |
| ONVIF-23 | Diagnosztika | Letölthető, titkok nélkül. | Igen (a fiók és a sorozatszám soha nincs benne) |
| ONVIF-24 | Automatizmusok | Az események indítanak; be/ki, mozgásérzékelés, PTZ szolgáltatásként. | Igen (az események indítanak; be/ki, magánszféra, mozgásérzékelés, felvétel, kép, PTZ-mozgás és preset műveletként; az értesítéshez a kamera futáskori képe csatolható – a harangnál látszik, az e-mail jelzi) |
| ONVIF-25 | Folyamatos és eseményfelvétel, idővonal | A HA-ban nincs (a Frigate/NVR-ek tudják). | Igen (a „Rögzítés a vezérlőn” beállítás: ki / eseménykor (5 s-mal előtte, 10 s-mal az utolsó esemény után, legfeljebb 2 perc) / folyamatosan (perces darabok kulcskockánál vágva, hézag nélkül); a felvétel fajtája (kézi, esemény – az eseményekkel –, folyamatos) és „Megőrzés” (a korlátok nem törlik); korlátok fajtánként; a teljes nézetben a kép maga vált élőről a felvételre és vissza („Vissza élőbe”); alatta nagyítható idővonal (24 óra / 6 óra / 1 óra / 10 perc, korábbra-későbbre lapozva), húzva vagy kattintva onnan játszik, előző/következő esemény, ±10 s, ½–8× sebesség, megőrzés és letöltés; több lencsénél a lencsék egy órán, együtt játszanak; „Események és felvételek”: kártyák kis képpel (a klip első kockája), fajta, idő, hossz, „új” jel, szűrők (eseményfajták, kézi, megőrzött, csak az újak), a lencsék ugyanazon eseménye egy kártya; a felvétel részenként, Range-dzsel jön a vezérlőről, így azonnal indul; szimuláltan „Bemutató felvételek” (kitalált: az elmúlt óra folyamatos darabjai, a nap klipjei, egy megőrzött, kettő tegnapról); telefonon az idővonal vízszintes (függőleges idővonal az eseménylista mellett: még nincs)) |
| ONVIF-26 | A kamera saját felvételei (SD-kártya, NVR) | A HA-ban nincs (ONVIF Profile G). | Igen (a kamera tárolójának tartománya kék sávként az idővonalon; rákattintva onnan játssza vissza: RTSP replay a vezérlő átjáróján át, nézőnként külön; szimuláltan: az utolsó 3 nap az „SD-kártyán”, a kép órája a felvétel ideje) |
| ONVIF-27 | Klipek tükrözése másik vezérlőre | A HA-ban nincs. | Igen (az esemény- és kézi felvételek másolata a ház egy másik vezérlőjére kerül – alapból a központ gépére, kameránként választható vagy kikapcsolható –, így a kamera vezérlőjének elvesztése után is megvannak; a listában „Másolat van belőle” jel, az eredeti nélkül „Másolat · <vezérlő>”; a megőrzés követi, a kézi törlés mindenhol töröl) |
| ONVIF-28 | A kamera állapot-eseményei | A HA eseményértelmezői: relékimenet állapota, processzorterhelés, utolsó újraindítás / visszaállítás / óraszinkron / mentés ideje, a felvételi feladat állapota (binary sensor, sensor). | Igen (szimuláltan: a diagnosztikában, csak amit a kamera jelez a témái közt; relékimenetenként egy, a `GetRelayOutputs` szerint; a feliratkozáskori „Initialized” állapot is számít) |

Saját ötletek: magánszféra mód minden kamerára, akkor is, ha a kamera nem tudja (ONVIF-S1, kész); a kép
megtekintése az eseménynaplóban, felhasználónként és kameránként 10 percenként (ONVIF-S2, kész).

Valódi eszközön: még nem (nincs kéznél ONVIF-kamera); a protokollt a mock helyi szervere (SOAP HTTP-n, WS-Security,
Basic-hitelesítésű kép) és helyi RTSP-szervere (Digest-hitelesítés, H.264 RTP-n, hang-backchannel) igazolja.

## 13. Midea-családi klímák és párátlanítók (`drivers/midea`) – 2026-12-07

**Kör:** a Midea Wi-Fi-modullal szerelt klímák (0xAC) és párátlanítók (0xA1) – Midea, Comfee, Ariston, Toshiba
Lifestyle, Electrolux és más márkák – a helyi hálózaton. Mérce: a HA `midea` integrációja és a közösségi `midea_ac`
(msmart-ng) együtt; protokoll-ismeretként, kódmásolás nélkül. Részletek: `drivers/midea/NOTES.hu.md`.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| MIDEA-01 | Felfedezés | UDP-kérdés a 6445-ös és a 20086-os portra; a válaszból az egység azonosítója, típusa, protokollverziója. | Igen (a „Most látható” listában; cím szerint is felvehető; szimuláltan „A szimulált hálózatra”) |
| MIDEA-02 | V2 és V3 protokoll | A régebbi (V2) egység kulcs nélkül, az újabb (V3, 8370) token és kulcs kézfogással. | Igen (mindkettő; a munkamenet 11 óránként megújul; hibás kulcs: „auth_failed” és új fiók kérése) |
| MIDEA-03 | Kulcs a felhőből, egyszer | A V3 egység tokenje és kulcsa a gyártó felhőjéből (MSmartHome), a felhasználó saját fiókjával. | Igen (csak felvételkor, e-mail + jelszó; utána felhő nélkül; „Fiók cseréje” a beállításokban; beépített gyári fiókot nem használunk) |
| MIDEA-04 | Be/ki, üzemmód, céltemperatúra | Automata, hűtés, párátlanítás, fűtés, ventilátor; 16–30 °C fél fokkal. | Igen (a csempén és a teljes nézetben; a képességlista szűkíti, amit az egység nem tud) |
| MIDEA-05 | Ventilátor | Fokozatok (alacsony…magas, automata) és egyedi sebesség (%). | Igen (öt fokozat + automata a klímanézetben; százalék a beállításokban) |
| MIDEA-06 | Lamellák | Függőleges és vízszintes lengés, rögzített szögek (öt állás). | Igen (lengés és szög egy választásban, mindkét irányban) |
| MIDEA-07 | Programok | Eco, turbó, alvás, fagyvédelem (8 °C), komfort, iECO. | Igen |
| MIDEA-08 | Kijelző, ionizáló | A beltéri egység kijelzője, az ionizáló (egészség mód). | Igen |
| MIDEA-09 | Kiegészítő fűtés | Ki / kiegészítő fűtés / csak kiegészítő fűtés. | Igen |
| MIDEA-10 | Légáram (Breeze) | Elterelt, lágy, huzatmentes; az elterelt légáram iránya; lépcsőzetes légáram. | Igen |
| MIDEA-11 | Friss levegő, gyorshűtés | Friss levegő fokozatai, Flash cool. | Igen |
| MIDEA-12 | Teljesítménykorlát | A kompresszor korlátja (nincs korlát…1. fokozat). | Igen |
| MIDEA-13 | Okosszem, öntisztítás, csendes kültéri egység | Jelenlét-érzékelő, öntisztítás, a kültéri egység csendes módja. | Igen |
| MIDEA-14 | Követő mód (Follow me) | A távirányító / a vezérlő mondja meg a szoba hőmérsékletét. | Igen (be/ki, és a szobahőmérséklet küldése) |
| MIDEA-15 | Hangjelzés, °F a kijelzőn | Az egység sípolása parancsra; Fahrenheit a kijelzőn. | Igen |
| MIDEA-16 | Mérések | Beltéri és kültéri hőmérséklet, páratartalom, teljesítmény, energia (összes és futásonként). | Igen (percenként frissül) |
| MIDEA-17 | Szűrő | Szűrőtisztítás-jelzés és a jelzés nullázása. | Igen (szimuláltan: „Elkoszolódik a szűrő”) |
| MIDEA-18 | Hibakód, hőérzet-index (PMV) | Az egység hibakódja, a PMV-érték. | Igen (szimuláltan: „Hibakódot jelez (E5)”) |
| MIDEA-19 | Diagnosztika | Kompresszor (frekvencia, áram, feszültség), hőcserélők, nyomócső, ventilátorfordulatok, leolvasztás, szivattyú, lamellaszögek. | Igen (a teljes nézet állapotában; amit az egység nem válaszol, kimarad) |
| MIDEA-20 | Párátlanító: be/ki, célpáratartalom, üzemmód | 35–85 %; beállított, folyamatos, ruhaszárítás, cipőszárítás… | Igen |
| MIDEA-21 | Párátlanító: ventilátor, víztartály | Sebesség; a tartály szintje és megtelt jelzése; vízszint-beállítás; szivattyú. | Igen (szimuláltan: „Megtelik a víztartály”, „Kiöntik a víztartályt”) |
| MIDEA-22 | Párátlanító: gyerekzár, ionizáló, lengés, hangjelzés |  | Igen |
| MIDEA-23 | Automatizmus és jelenet | Minden állítható funkció automatizmusból és jelenetben. | Igen (a csatornamodellből) |
| MIDEA-24 | Többfokozatú légtisztító | Ahol az egység kettőnél több tisztítómódot tud (`midea_ac` választója). | Nem, és pontosan nem is készíthető el (2026-12-10): a `midea_ac` választója egy `PurifierMode` felsorolásra hivatkozik, ami sem az msmart-ng fő ágában, sem az általa rögzített 2026.11.1-es kiadásban nincs; a protokollban a tisztító egy be/ki bit (C0 / 40 payload[9] 0x20, a B5 0x021E képesség csak azt mondja, van-e). Ezt tudjuk (be/ki). Ha egy forrás megmutatja a fokozatokat, újra elő kell venni |
| MIDEA-25 | További mérések | Kompresszor teljesítménye és hőmérséklete, elpárologtató és kondenzátor hőmérséklete, ki- és bemenő víz hőmérséklete (a HA core-ban, ha az egység adja). | Igen (2026-12-10-i ellenőrzés: a midea-local és az msmart szerint a klíma ezeket a 41 21 01 4x csoportlekérdezésekre adja, és a meghajtó már olvassa: kompresszorteljesítmény = 7. csoport (W), kompresszor (nyomóoldali) hőmérséklete, elpárologtató és kondenzátor hőmérséklete = 1. csoport; mind diagnosztikai érték. Be- és kimenő víz hőmérséklete klímánál egyik könyvtárban sincs: a HA listája más Midea-eszközöknek szól) |
| MIDEA-26 | A szivattyú jár | A szivattyú működésének jelzése (HA: `water_pump_running`). | Igen (2026-12-10-i ellenőrzés: a `water_pump_running` a klíma kondenzvíz-szivattyújáé, a 2. csoport 8. bájtjának 4. bitje; a meghajtó már olvassa („Kondenzvíz-szivattyú”). A párátlanítónál a midea-local csak a szivattyú kapcsolóját és azt, hogy van-e (9. bájt 3. és 4. bit) ismeri, futási állapotot nem; mindkettő megvan) |

Valódi eszközön: még nem (nincs kéznél Midea-egység); a protokollt a mock helyi szervere (V2 és V3 kézfogás, TCP és
UDP) és helyi felhője (aláírt kérések) igazolja.

## 14. P1 okosmérők (`drivers/p1`) – 2026-12-07

**Kör:** a P1 (DSMR) porttal szerelt villanyórák és nemzeti változataik, köztük az E.ON Hungária okosmérői, a rájuk
kötött gáz-, víz- és hőmérőkkel. Mérce: a HA `dsmr` integrációja (protokoll-ismeretként). Részletek:
`drivers/p1/NOTES.hu.md`.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| P1-01 | Kapcsolat | Soros kábel a vezérlő USB-portján (`/dev/ttyUSB0`, `COM3`), vagy soros–hálózati olvasó (`host:port`). | Igen (felvétel cím alapján; a mező súgója mutatja, mit írjon; szimuláltan: „Szimulált eszköz” és „A szimulált hálózatra”) |
| P1-02 | Változatok | DSMR 2.2/3, 4, 5, 5B (belga), 5L és MSn (luxemburgi, titkosított is), 5S (svéd), EasyMeter Q3D, E.ON Hungária (5EONHU), Sagemcom T210-D-R. | Igen (mind a 10; az első telegramból felismeri, a felhasználónak nem kell választania; mindegyik szimulált modellként is) |
| P1-03 | Soros sebesség, ellenőrzés | 115200 8N1 / 7E1, 9600 7E1; CRC16 a 4-es verziótól. | Igen (próbálgatással; hibás CRC-jű telegram eldobva) |
| P1-04 | Titkosított mérők | AES-128-GCM, a mérő kulcsával (Luxemburg, Ausztria). | Igen (a felvételkor „Visszafejtő kulcs” mező; az eszközbeállításokban módosítható; rossz kulcs: hibajelzés) |
| P1-05 | Teljesítmény | Felvett és visszatáplált teljesítmény, nettó; fázisonként is. | Igen (a mérőnézetben a csempén; fázisonként L1–L3 csatorna) |
| P1-06 | Energia tarifánként | Felvett és visszatáplált energia, tarifa 1–4 és összes (a svéd/belga/Q3D összesítők is). | Igen |
| P1-07 | Aktív tarifa | Nappali / éjszakai (az 5B és az E.ON felcserélt kódjaival). | Igen (szimuláltan: „Tarifaváltás”) |
| P1-08 | Fázisadatok | Feszültség, áram, teljesítmény, teljesítménytényező fázisonként; biztosíték. | Igen |
| P1-09 | Hálózati események | Rövid és hosszú áramszünetek száma, feszültségletörések és -túllövések fázisonként. | Igen (szimuláltan: „Áramszünet”, „Feszültségletörés”) |
| P1-10 | Szolgáltatói üzenet | A mérő szöveges üzenete. | Igen (szimuláltan: „Üzenet a szolgáltatótól”) |
| P1-11 | Belga és E.ON kiegészítők | Havi csúcs és ideje, előző havi csúcs, átlagos igény; teljesítménytényező, frekvencia, kapcsolóállás, korlát. | Igen |
| P1-12 | Gáz-, víz-, hőmérő (M-Bus) | Az M-Bus alkészülékek állása, leolvasás ideje, azonosítója, szelepállás. | Igen (külön csatorna „Gázóra” / „Vízóra” / „Hőmennyiségmérő” néven) |
| P1-13 | Azonosítók, idő | A mérő azonosítója, a telegram ideje, a DSMR-verzió. | Igen (diagnosztikaként a teljes nézetben) |
| P1-14 | Kapcsolat őrzése | Telegram nélkül 60 s után újranyitás; offline jelzés, az utolsó értékek megmaradnak. | Igen |
| P1-15 | Diagnosztika | Port, sebesség, utolsó telegram ideje, változat (kulcs nélkül). | Igen |
| P1-16 | Automatizmus | Feltétel bármely mért értékre (pl. a felvett teljesítmény > 3 kW). | Igen (a csatornamodellből; jelenetben nincs mit állítani) |
| P1-17 | Frissítési köz beállítása | A HA-ban 30 s, állítható. | – (a mérő küldési üteme szerint olvasunk; nincs mit állítani) |
| P1-18 | Átkonfigurálás | A HA-ban a port és a kulcs utólag módosítható. | Igen (az eszközbeállításokban „Kulcs cseréje” és „Cím cseréje”: a vezérlő előbb kipróbálja; szimuláltan: egy szimulált hálózatra tett mérő címére) |

Valódi eszközön: még nem (nincs kéznél P1-es mérő); a protokollt a mock telegramjai (mind a 10 változat, a
titkosítottak is) és a valódi kapcsolat tesztjei (TCP, pszeudoterminálos soros port 7E1-gyel) igazolják.

## 15. Fronius inverterek (`drivers/fronius`) – 2026-12-07

**Kör:** a Fronius Gen24 / Gen24 Plus / Tauro inverterek és a Datamanageres Symo, Primo, Galvo, Eco rendszerek (több
inverter, Smart Meter, akku, Ohmpilot). Mérce: a HA `fronius` integrációja (protokoll-ismeretként). Részletek:
`drivers/fronius/NOTES.hu.md`.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| FRO-01 | Kapcsolat | Helyi Solar API (HTTP/JSON) az inverteren (Gen24, Tauro) vagy a Datamanageren (Symo, Primo, Galvo, Eco); a Gen24 HTTPS-átirányítása önaláírt tanúsítvánnyal. | Igen (felvétel IP-cím alapján; az átirányítást követi; szimuláltan: „Szimulált eszköz” és „A szimulált hálózatra”) |
| FRO-02 | Felderítés | DHCP: a Fronius hálózati kártyái (MAC `00:03:AC*`). | Igen (új `dhcp` felderítési forrás: a vezérlő szomszédtáblájából, semmit nem küld; a „Most látható” listában jelenik meg) |
| FRO-03 | Rendszerfelismerés | Datamanager vagy önálló inverter; akku van-e. | Igen (a párosítás felismeri: Gen24, Gen24 Plus akkuval, Datamanager; a felhasználónak nem kell választania) |
| FRO-04 | Energiafolyam | Napelem, hálózat (vételezés / betáplálás), a ház fogyasztása, az akku teljesítménye, önellátás, saját felhasználás, a telephely napi / éves / összes energiája, mérési mód, szigetüzem. | Igen (a „Napelemes rendszer” csatornán; a csempén a termelés) |
| FRO-05 | Inverter | AC teljesítmény, áram, feszültség, frekvencia; napi, éves, összes energia; DC-feszültség és -áram bemenetenként; állapot, állapotkód, LED. | Igen (az „Inverter” csatornán; több inverter: „Inverter 2”, … csatornák) |
| FRO-06 | Hibakódok | Az inverter hibakódja és szövege (~150 kód). | Igen (angol és magyar szöveggel; szimuláltan: „Hálózati hiba”, „A hiba elmúlik”) |
| FRO-07 | Smart Meter | Teljesítmény, feszültség, áram, látszólagos és meddő teljesítmény, teljesítménytényező fázisonként, vonali feszültségek, frekvencia, energiák (hatásos, meddő), a mérő helye és típusa. | Igen (a „Smart Meter” csatornán) |
| FRO-08 | Akku | Töltöttség, töltés / kisütés, feszültség, áram, cellahőmérséklet, legmagasabb / legalacsonyabb cellafeszültség, kapacitások, típus, üzemmód, készenlét. | Igen (az „Akku” csatornán; szimuláltan: „Feltöltődik az akku”, „Áramszünet”, „Visszajön a hálózat”) |
| FRO-09 | Ohmpilot | Állapot, teljesítmény, energia, hőmérséklet, hibakód. | Igen (az „Ohmpilot” csatornán; szimuláltan: „Rásegítés”) |
| FRO-10 | Logger | Datamanager: CO2-tényező, a vételezett energia ára, a betáplálási díj, pénznem, firmware. | Igen (a „Napelemes rendszer” csatornán; a firmware az eszköz adatai közt) |
| FRO-11 | MPPT-bemenetek | Modbus (SunSpec 160): bemenetenként teljesítmény, energia, feszültség, áram; az összes napelemes (DC) energia. | Igen (az inverter csatornáján, ha a Modbus be van kapcsolva) |
| FRO-12 | AC-teljesítménykorlát | Modbus (SunSpec 123): a korlát %-ban és az engedélye; új érték az engedély újraírásával lép életbe. | Igen (a teljes nézetben állítható; szimuláltan a termelés a korlátig csökken) |
| FRO-13 | Akku töltési / kisütési korlát | Modbus (SunSpec 124): a töltési és kisütési korlát (−100…100%, negatív: kényszerített) és az engedélyük; ütközésvizsgálat (mindkettő be, összegük < 0: elutasítva). | Igen (a teljes nézetben; ütközésnél érthető hibaüzenet) |
| FRO-14 | Minimális tartalék, hálózati töltés | Modbus (SunSpec 124): a minimális töltöttség és a hálózatról töltés engedélye. | Igen (a teljes nézetben) |
| FRO-15 | Visszaállás, ha a vezérlő leáll | A korlátok egy óra után visszaállnak, ha senki nem újítja meg; 15 percenként megújítás. | Igen (kapcsoló a teljes nézetben; a meghajtó 15 percenként újraírja az aktív korlátokat) |
| FRO-16 | Éjszaka, alvó inverter | Éjjel az inverter alszik (Datamanager mögött nem válaszol); frissítés közben a Gen24 0 Wh összes energiát mond. | Igen (az inverter „Alszik” állapotú, nem offline; az összes energia a legutóbbi jó érték marad; szimuláltan: „Leszáll az éj”, „Firmware-frissítés”) |
| FRO-17 | Modbus kikapcsolva | Ha a telepítő nem kapcsolta be a Modbus TCP-t, csak a Solar API értékei vannak. | Igen (a korlátok ilyenkor nem látszanak; a beállítási szöveg elmondja, hol kell bekapcsolni; szimuláltan: „A telepítő kikapcsolja a Modbust”) |
| FRO-18 | Lekérdezési ütem | Power flow 10 s, a többi 1 perc, a logger 1 óra, a Modbus-beállítások 5 perc. | Igen (ugyanígy; a hiányzó részeket (akku, Ohmpilot) óránként keresi újra) |
| FRO-19 | Átkonfigurálás | A HA-ban a host és a Modbus-port utólag módosítható. | Igen (az eszközbeállításokban „Cím cseréje”: `host` vagy `host:1502`) |
| FRO-20 | Diagnosztika | A talált részek, utolsó értékek, SunSpec-modellek inverterenként. | Igen (titok nincs; az egyedi azonosítók kihagyva) |
| FRO-21 | Automatizmus | Feltétel bármely mért értékre (pl. betáplálás > 3 kW), művelet a korlátokra. | Igen (a csatornamodellből: feltétel bármely mért értékre, művelet a korlátokra; jelenetben nincs fő állítható állapot, a korlátok beállítások) |

Valódi eszközön: még nem (nincs kéznél Fronius inverter); a protokollt a mock (Solar API és SunSpec-regiszterek) és a
valódi kapcsolat tesztjei (HTTP és Modbus TCP a mock helyi szerverére) igazolják.

## 16. GoodWe inverterek (`drivers/goodwe`) – 2026-12-07

**Kör:** a GoodWe ET / EH / BT / BH és ES / EM / BP hibridek, a DT / SDT háromfázisú és az MS / D-NS / XS egyfázisú
hálózati inverterek, Wi-Fi- vagy LAN-dongle-lel. Mérce: a HA `goodwe` integrációja (protokoll-ismeretként).
Részletek: `drivers/goodwe/NOTES.hu.md`.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| GW-01 | Kapcsolat | UDP 8899 (Modbus RTU „AA55” keretben; az ES család saját AA55-protokollja) vagy Modbus TCP 502 (LAN-dongle). | Igen (felvétel IP-cím alapján, `host` vagy `host:502`; szimuláltan: „Szimulált eszköz” és „A szimulált hálózatra”) |
| GW-02 | Felderítés | A dongle-ök válaszolnak a „WIFIKIT-214028-READ” üzenetre (UDP 48899). | Igen (`udp_scan` felderítés; a „Most látható” listában jelenik meg) |
| GW-03 | Családfelismerés | ET, ES, DT, egyfázisú DT a sorozatszámból. | Igen (a párosítás felismeri; a felhasználónak nem kell választania) |
| GW-04 | PV-stringek | Feszültség, áram, teljesítmény, mód stringenként (ET: 4, DT: 3, ES: 2); a PV összteljesítmény. | Igen (az „Inverter” csatornán; a csempén a termelés) |
| GW-05 | Inverter | AC teljesítmény, fázisonként feszültség, áram, frekvencia, teljesítmény; meddő és látszólagos teljesítmény, teljesítménytényező; hőmérsékletek; üzemórák; működési állapot; biztonsági országkód. | Igen (az „Inverter” és a „Hálózat” csatornán) |
| GW-06 | Energiák | Napi és összes PV termelés, betáplálás, vételezés, fogyasztás, akkutöltés és -kisütés. | Igen (kWh; éjjel megmaradnak, a napiak éjfél után 0) |
| GW-07 | A ház fogyasztása | A PV, az akku és a hálózat egyenlegéből; terhelés fázisonként. | Igen |
| GW-08 | Smart Meter | Teljesítmény, feszültség, áram, teljesítménytényező fázisonként; frekvencia; meddő és látszólagos teljesítmény; energiák (fázisonként is); a mérő állapota, típusa, kommunikációja. | Igen (a „Smart Meter” csatornán; szimuláltan: „A mérő kapcsolata megszakad”) |
| GW-09 | Akku | Töltöttség, állapot (SoH), feszültség, áram, teljesítmény, hőmérséklet, üzemmód, BMS-állapot, töltési és kisütési korlát, cellafeszültségek és -hőmérsékletek, figyelmeztetések, hibák, modulok, verziók. | Igen (az „Akku” csatornán; ET és ES) |
| GW-10 | Back-up kimenet | Feszültség, áram, frekvencia, teljesítmény fázisonként; UPS-terhelés; a terhelés módja. | Igen (a „Back-up” csatornán; szimuláltan: „Áramszünet”, „Visszajön a hálózat”) |
| GW-11 | Hibák | A hibabitek és a legfontosabb hiba szövege; figyelmeztetéskód, diagnosztikai kód. | Igen (angol és magyar szöveggel; szimuláltan: „Hálózati feszültséghiba”, „A hiba elmúlik”) |
| GW-12 | Üzemmód | general, off_grid, backup, eco, peak_shaving, self_use, eco_charge, eco_discharge (ES: general, off_grid, backup, eco, eco_charge, eco_discharge). | Igen (a teljes nézetben választható; az eco töltés/kisütés egész napos eco csoportot ír) |
| GW-13 | Betáplálási korlát | W-ban (a háromfázisú DT-n %-ban) és az engedélye. | Igen (a teljes nézetben; szimuláltan a betáplálás a korlátig csökken) |
| GW-14 | Kisütési mélység | A hálózaton megengedett kisütési mélység (0–99%). | Igen (ET és ES) |
| GW-15 | Akku töltőárama | A legnagyobb töltőáram (A). | Igen (ET) |
| GW-16 | Óraszinkron | Az inverter órájának beállítása a vezérlő idejére. | Igen („Óra szinkronizálása” gomb és az óra kiírása; az ES-nek nincs órája) |
| GW-17 | Éjszaka, kihagyott válaszok | UDP-n elveszhet egy válasz; éjjel a hálózati inverter kikapcsol. | Igen (három kihagyás után offline, addig a legutóbbi adat; szimuláltan: „Leszáll az éj”, „Felkel a nap”) |
| GW-18 | Lekérdezési ütem | Futási adatok 10 s-onként. | Igen (futási adatok 10 s, beállítások 1 perc) |
| GW-19 | Diagnosztika | Kapcsolat, utolsó értékek, beállítások, hiányzó blokkok. | Igen (titok nincs) |
| GW-20 | Automatizmus | Feltétel bármely mért értékre, művelet az üzemmódra és a korlátokra. | Igen (a csatornamodellből) |
| GW-21 | Második akku (ET) | A második akkuegység értékei (`battery2`: töltöttség, SoH, feszültség, áram, teljesítmény, hőmérséklet, mód, hibák, figyelmeztetések). | Igen, szimuláltan (2026-12-10: „2. akku” csatorna: feszültség, áram, teljesítmény, mód, töltöttség, SoH, hőmérséklet, korlátok, modulok, cellaszélsők (39000+, 35262+); ahol a blokk nem válaszol, kimarad) |
| GW-22 | További PV-bemenetek, MPPT-k (ET) | PV5–16 feszültsége és árama, MPPT-nkénti teljesítmény és áram; az inverter fázisonkénti meddő és látszólagos teljesítménye. | Igen, szimuláltan (2026-12-10: PV5–16 feszültség és áram, MPPT1–8 teljesítmény és áram, összes PV-teljesítmény (35301+), annyi, ahány PV-bemenetet az inverter mond (`pv_channel`); meddő teljesítmény L1–L3 és látszólagos L1 — a látszólagos L2/L3 a `goodwe` blokkja után van, nem olvassuk) |
| GW-23 | Második mérő (ET) | A második Smart Meter teljesítménye és kommunikációs állapota (`meter2`). | Igen, szimuláltan (2026-12-10: a 2. mérő teljesítménye és kommunikációja (36045, 36051)) |
| GW-24 | Szivárgóáram (DT) | `leakage_current` (mA). | Igen, szimuláltan (2026-12-10: szivárgóáram mA-ben (30210: a mérőblokkot 16 regiszterrel kérjük, és ha az inverter ezt elutasítja, 15-tel, szivárgóáram nélkül)) |

Valódi eszközön: még nem (nincs kéznél GoodWe inverter); a protokollt a mock és a valódi kapcsolat tesztjei (UDP és
Modbus TCP a mock helyi szerverére) igazolják.

## 17. Huawei SUN2000 inverterek (`drivers/huawei`) – 2026-12-07

**Kör:** a Huawei SUN2000 egy- és háromfázisú inverterek a Smart Dongle-jukon át (Modbus TCP) vagy RS485-ön, a
LUNA2000 akkuval (egységek, pakkok), a DTSU666-H mérővel és az optimalizálókkal; 0.95.0 óta az EMMA energiamenedzser és
az SCharger autótöltő is (külön eszközként). Mérce: a `huawei_solar` HACS-integráció (protokoll-ismeretként, a `huawei-solar-lib` könyvtárral).
Részletek: `drivers/huawei/NOTES.hu.md`.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| HW-01 | Kapcsolat | Modbus TCP a Smart Dongle-on (502) vagy az inverter saját Wi-Fi-jén (6607 / 502); egyszerre egy kapcsolat; csatlakozás után várni kell. | Igen (felvétel IP-cím alapján, `host` vagy `host:6607`; nyitva tartott kapcsolat, 1 s várakozás; szimuláltan: „Szimulált eszköz” és „A szimulált hálózatra”) |
| HW-02 | Soros (RS485) kapcsolat | A HA az inverter COM-portjára kötött RS485-ön is olvas. | Igen (0.95.0; a közös Modbus-kapcsolattal: `rtu://átalakító:port` átlátszó RS485-átalakítón, `serial:/dev/ttyUSB0` a vezérlő USB-RS485 adapterén, `modbus://gép:502` Modbus TCP-átalakítón, `?unit=` résszel; a telepítői belépés és a fájlátvitel (0x41) RTU-n is megy; Smart Dongle ilyenkor nincs; tesztben RTU-átalakítón át kipróbálva) |
| HW-03 | Rendszerfelismerés | Egy- vagy háromfázisú, van-e LUNA2000 akku. | Igen (a párosítás felismeri a modellnévből és az akku regisztereiből; négy modell: egy- és háromfázisú, akkuval és anélkül – az akku nélküli egyfázisú 0.94.1 óta saját modell, addig az akkus nevét kapta) |
| HW-04 | Jogosultság emelése | Közvetlen kapcsolatnál a beállítások írásához telepítői belépés kell (0x41-es Huawei-függvény, HMAC-SHA256). | Igen (a telepítői fiók az eszköz fiókja; ha nincs megadva, a gyári installer / 00000a; elutasított belépés: „auth_failed”, a „Fiók cseréje” javítja; szimuláltan: „A telepítő megváltoztatja a jelszót”) |
| HW-05 | PV-stringek | Feszültség, áram, teljesítmény stringenként. | Igen (legfeljebb 4 string; a modell annyit mutat, ahányat az inverter jelent) |
| HW-06 | Inverter | Bemeneti és hatásos teljesítmény, fázisfeszültségek és -áramok, vonali feszültségek, meddő teljesítmény, teljesítménytényező, frekvencia, hatásfok, hőmérséklet, szigetelési ellenállás, mai csúcs, névleges és legnagyobb teljesítmény, modell, indulás és leállás ideje. | Igen (az „Inverter” csatornán) |
| HW-07 | Termelés | Összes, napi, órai, havi, éves termelés; összes DC bemeneti energia. | Igen (kWh; a számlálók offline is megmaradnak, a napiak éjfél után 0) |
| HW-08 | Állapot és riasztások | Eszközállapot (~30 állapot), a hálózati / szigetüzemi állapot, riasztásbitek (~48), hibakód. | Igen (angol és magyar szöveggel; a legelső riasztás és a riasztások száma; szimuláltan: „Hálózati túlfeszültség”, „A riasztás elmúlik”) |
| HW-09 | Mérő | Teljesítmény, feszültség, áram, teljesítmény fázisonként, vonali feszültségek, meddő teljesítmény, teljesítménytényező, frekvencia, betáplált és vételezett energia, meddő energia, a mérő állapota és típusa. | Igen (a „Fogyasztásmérő” csatornán; szimuláltan: „A mérő kapcsolata megszakad”) |
| HW-10 | A ház fogyasztása | Az inverter kimenete és a mérő egyenlegéből. | Igen |
| HW-11 | Akku | Töltöttség, állapot, feszültség, áram, teljesítmény, napi és összes töltés / kisütés, névleges kapacitás, legnagyobb töltő- és kisütési teljesítmény, az 1. egység állapota, SoH-ja, hőmérséklete, működési állapota, hátralévő ideje, hibaazonosítója, típusa. | Igen (az „Akku” csatornán) |
| HW-12 | Második akkuegység, akkupakkok | A 2. egység és a pakkok (1–3) saját értékei. | Igen (0.95.0; a „2. akkuegység” csatorna, ha a 2. egység működik; egységenként 1–3 pakk saját csatornán („1. egység, 1. pakk”): töltöttség, teljesítmény, feszültség, áram, hőmérsékletek, napi és összes töltés / kisütés, működési állapot, SoH-kalibráció, sorozatszám, firmware – csak a meglévő pakkok; az 1. egység számlálói és a SoH-kalibráció is; a Smart Dongle saját csatornája a rendszer összegeivel; szimuláltan a háromfázisú hibridnek két egysége és három pakkja van) |
| HW-13 | Optimalizálók | A HA fájlátvitellel (0x41 / 0x05) olvassa az optimalizálók egyedi adatait; a darabszámot regiszterből. | Igen (0.95.0; ugyanígy, a 0x45 (rendszerinformáció, óránként) és a 0x44 (valós idejű adatok, 5 percenként) fájlból, CRC-ellenőrzéssel; optimalizálónként saját csatorna (100 + a címe, „2. optimalizáló”, a FusionSolarban adott név a fejléc): kimeneti teljesítmény, összes energia, be- és kimeneti feszültség és áram, földfeszültség, hőmérséklet, string és pozíció, működési állapot, kapcsolat, riasztás és a riasztások száma, sorozatszám, szoftver, típus; közvetlen kapcsolatnál előbb belép, az elutasított fiókot nem próbálja újra (zárolná); szimuláltan a hibrideknek 4, illetve 2 optimalizálójuk van, és „A 2. optimalizáló túlmelegszik”) |
| HW-14 | Betáplálás szabályozása | Korlátlan, DI ütemezés, nulla betáplálás, korlát W-ban vagy %-ban; teljes vagy fázisonkénti mérés; korlát kommunikációs hibánál. | Igen (a teljes nézetben; szimuláltan a betáplálás a korlátig csökken) |
| HW-15 | Teljesítménycsökkentés | Hatásos teljesítmény %-ban és W-ban. | Igen |
| HW-16 | Indítás / leállítás | Az inverter leállítása és indítása. | Igen („Inverter működik” kapcsoló) |
| HW-17 | MPPT-keresés | Többcsúcsos keresés be / ki, keresési időköz. | Igen |
| HW-18 | Akku üzemmód | Saját fogyasztás maximalizálása, teljes betáplálás, időzónás, fix töltési / kisütési időszakok. | Igen (a teljes nézetben választható) |
| HW-19 | Akku korlátai | Hálózati töltés be / ki és eddig, hálózati töltőteljesítmény, legnagyobb töltő- és kisütési teljesítmény, töltés és kisütés vége, back-up tartalék, többlet PV időzónás módban, alacsony fogyasztású mód. | Igen (az akku saját legnagyobb teljesítményénél többet nem enged) |
| HW-20 | Időszakok | Időzónás (LUNA2000: 14 időszak napokkal, töltés / kisütés), fix töltési / kisütési (10), csúcslevágási (14, napokkal és teljesítménnyel). | Igen (szövegként, a HA szolgáltatásaival azonos formában, `;`-vel elválasztva; hibás vagy átfedő időszak: érthető hiba) |
| HW-21 | LG RESU időzónás ára | Az LG RESU akku időzónás időszakai árral. | Igen (0.95.0; „LG RESU időzónás árai” szövegként (`ÓÓ:PP-ÓÓ:PP/ár; …`, legfeljebb 10), csak ha az akku LG RESU; szimuláltan: „Az akku LG RESU”) |
| HW-22 | Csúcslevágás | Ki / hatásos / látszólagos teljesítmény korlát, tartalék töltöttség. | Igen |
| HW-23 | Back-up | Átkapcsolás szigetüzemre, a szigetüzemi feszültség (101 / 202 V). | Igen (szimuláltan: „Áramszünet”, „Visszajön a hálózat”) |
| HW-24 | Kényszerített töltés / kisütés | Adott teljesítménnyel adott ideig vagy adott töltöttségig; leállítás. | Igen (teljesítmény, időtartam és cél töltöttség beállítás, négy indítógomb és a leállítás; állapota a csatornán) |
| HW-25 | EMMA energiamenedzser, SCharger töltő | Külön Huawei-eszközök ugyanazon a Modbus-kapcsolaton. | Igen (0.95.0; két külön modell ugyanebben a meghajtóban, a felvétel a modellnévből ismeri fel őket: az EMMA a saját címén a 0-s egységen, az EMMA mögötti töltő `modbus://EMMA:502?unit=N` címmel; részletek: HW-29, HW-30) |
| HW-26 | Lekérdezési ütem | Értékek 30 s, beállítások 15 perc. | Igen (ugyanígy; a hiányzó részeket óránként keresi újra; három kihagyás után offline) |
| HW-27 | Diagnosztika | Kapcsolat, értékek, beállítások. | Igen (a sorozatszám és a fiók nélkül) |
| HW-28 | Automatizmus | Feltétel bármely mért értékre, művelet a beállításokra és a gombokra. | Igen (a csatornamodellből) |
| HW-29 | EMMA | A rendszer teljesítményei (PV, ház, hálózat, akku, inverterek), napi / havi / éves / összes energiái, az akku töltöttsége, energiái és kapacitásai, a beépített és a külső mérő fázisonként; az akku üzemmódja, többlet PV, időzónás hálózati töltés és időszakok, betáplálás-szabályozás (W / %, teljes vagy fázisonként), csúcslevágás, tartaléka és időszakai. | Igen (0.95.0; mind, a 64 bites számlálókkal; a talált eszközök listája egységazonosítóval (Modbus „read device identification”), hogy a többit fel lehessen venni; a fázisaszimmetria-szabályozás is; az akku beállításai csak akkuval, a csúcslevágás LG RESU-val nem; szimuláltan: inverter, LUNA2000, töltő mögötte, külső mérő; „Leszáll az éj”) |
| HW-30 | SCharger (FusionCharge AC) | A töltő feszültségei, hőmérséklete, energiája, Wi-Fi-jele, mire vár; a csatlakozó állapota, teljesítménye, fázisonkénti feszültsége és árama, zárja, a kábel árama, a tervezett indulás és a betöltendő energia; töltési üzemmód (gyors / zöld energia), legnagyobb áram, dinamikus és ütemezett teljesítmény, legnagyobb hálózati teljesítmény, a töltést indító PV-többlet, kábelzár módja, háromfázisú töltés, dinamikus teljesítményszabályozás, véletlen késleltetés. | Igen (0.95.0; mind, a csatlakozó (a következő egységazonosító) a töltő csatornáján; a töltő saját határait (legkisebb, legnagyobb teljesítmény, a kábel árama) írás előtt ellenőrzi; szimuláltan: „Az autót rádugják / lehúzzák”) |

Valódi eszközön: még nem (nincs kéznél Huawei inverter, EMMA vagy töltő); a protokollt a mock és a valódi kapcsolat
tesztjei (Modbus TCP a mock helyi szerverére, belépéssel és az optimalizálók fájljaival; RS485 RTU-átalakítón át)
igazolják. Valódi eszközön még igazolandó: az inverter a 0-s egységen is válaszol-e (a felvétel így ismeri fel az
EMMA-t; a HA is ezt használja alapnak), és a töltő csatlakozója valóban a következő egységazonosítón van-e.

## 18. Deye inverterek (`drivers/deye`) – 2026-12-07

**Kör:** a Deye egy- és háromfázisú hibrid inverterek (SG0xLP1, SG0xLP3, SG01HP3) az akkujukkal, a string inverterek és
a mikroinverterek, a Solarman adatgyűjtőjükön (Wi-Fi- / LAN-stick, a mikroinverteré beépített) át. Mérce: a
`ha-solarman` HACS-integráció Deye-definíciói (protokoll-ismeretként, a `pysolarmanv5` V5-leírásával). Részletek:
`drivers/deye/NOTES.hu.md`.

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| DY-01 | Kapcsolat | Solarman V5 (TCP 8899), benne Modbus RTU; minden keretben a logger sorozatszáma. | Igen (a logger IP-címével; a sorozatszámát a loggertől kérdezzük UDP-n, vagy ha nem mondja meg, a felhasználó adja meg a „Hozzáadás cím alapján” űrlapon („Az adatgyűjtő sorozatszáma”, nem kötelező); az eszköz kulcsaként őrizzük; a logger saját keretei kimaradnak) |
| DY-02 | Felfedezés | A logger válaszol a „WIFIKIT-214028-READ” kérdésre (UDP 48899) az IP-jével, MAC-jével, sorozatszámával. | Igen (a „Hozzáadás” listában megjelenik; a GoodWe-meghajtó a számjegyes sorozatszámú válaszokat már nem veszi magáénak) |
| DY-03 | Típusfelismerés | A 0. regiszter: string, egyfázisú hibrid, háromfázisú hibrid (alacsony / nagy feszültségű akku), mikroinverter. | Igen (a párosítás ebből választ modellt; a nagyfeszültségű változat durvább skáláit a meghajtó maga kezeli) |
| DY-04 | Közvetlen Modbus TCP, RS485 | A HA soros (RS485) és Modbus TCP-átalakítón át is olvas. | Igen (0.95.0; a Solarman logger nélkül is: `modbus://gép:502` Modbus TCP-átalakítón, `rtu://gép:port` átlátszó RS485-átalakítón, `serial:/dev/ttyUSB0` a vezérlő USB-RS485 adapterén, `?unit=` és `?baud=` résszel; a soros port csomag nélkül, a rendszer termios-ával megy (Linux, macOS; Windowson átalakító kell); szimuláltan a három út tesztben kipróbálva) |
| DY-05 | PV-stringek | Feszültség, áram, teljesítmény stringenként; a mikroinverternél a bemenetenkénti mai termelés is. | Igen (hibrid: egyfázisú 4, háromfázisú 8, string 4, mikroinverter 4 bemenet, a mikroinverternél bemenetenként mai és összes termelés; a nem használt MPPT-k sorai az inverter jelentése szerint kimaradnak) |
| DY-06 | Termelés | Mai és összes PV-termelés. | Igen (kWh; a számlálók offline is megmaradnak, a napiak éjfél után 0) |
| DY-07 | A ház fogyasztása | Teljesítmény (háromfázisúnál fázisonként), mai és összes fogyasztás. | Igen (hibrideknél) |
| DY-08 | Hálózat | Teljesítmény (+ vételezés, − betáplálás; háromfázisúnál fázisonként), feszültség, áram, frekvencia, mai és összes vételezés és betáplálás. | Igen (a „Hálózat” csatornán, fogyasztásmérőként is) |
| DY-09 | Akku | Töltöttség, teljesítmény, feszültség, áram, hőmérséklet, mai és összes töltés és kisütés. | Igen (az „Akku” csatornán) |
| DY-10 | BMS-adatok, akkupakkok | A BMS töltési / kisütési feszültsége és árama, korlátai, riasztása; a háromfázisúnál pakkonkénti értékek. | Igen (0.95.0; a BMS töltési / kisütési feszültsége, árama, korlátai, töltöttsége, feszültsége, árama, riasztása, hibája, típusa; a háromfázisúnál pakkonként (ahányat a BMS jelent, legfeljebb 20) saját csatornán: feszültség, áram, hőmérsékletek, töltöttség, SoH, kapacitás, cellafeszültségek, ciklusok, riasztás, hiba, verziók; szimuláltan két pakk) |
| DY-11 | Állapot és hibák | Az inverter állapota, riasztás- és hibabitek (F01–F64). | Igen (állapot angolul és magyarul; a hibakódok, ahogy az inverter kijelzője mutatja, pl. „F13”; szimuláltan: „Hálózati túlfeszültség”, „A hiba elmúlik”) |
| DY-12 | Hőmérsékletek, névleges adatok | DC- és AC-oldali hőmérséklet, névleges teljesítmény. | Igen |
| DY-13 | Be- és kikapcsolás | Az inverter be / ki. | Igen („Az inverter jár” kapcsoló) |
| DY-14 | Üzemmód és eladás | Üzemmód (eladás előbb, nulla betáplálás a fogyasztók / CT szerint), napenergia eladása, legnagyobb eladott teljesítmény, nulla betáplálásnál tartott vételezés. | Igen (szimuláltan a betáplálás a korlátig csökken, nulla betáplálásnál 20 W vételezés marad) |
| DY-15 | Energiasorrend | Akku előbb / fogyasztók előbb. | Igen |
| DY-16 | Akku beállításai | Akkukezelés (feszültség / töltöttség szerint, nincs akku), kapacitás, legnagyobb töltő- és kisütőáram, lekapcsolási, alacsony és újraindulási szint (%). | Igen (a szintek sorrendjét ellenőrzi: lekapcsolás ≤ alacsony ≤ újraindulás) |
| DY-17 | Hálózati töltés | Be / ki, ez alatt a töltöttség alatt indul, töltőáram. | Igen |
| DY-18 | Időzónás programok | Be / ki, a napok, hat program: kezdés, teljesítmény, cél töltöttség (%), töltés hálózatról / generátorról. | Igen (a napok `1234567` formában, a hat program egy sorban: `ÓÓ:PP/W/töltöttség/töltés; …`; rossz forma, rossz sorrend: érthető hiba) |
| DY-19 | Csúcslevágás | Hálózati csúcslevágás be / ki és a határa. | Igen (szimuláltan: „Este 6 óra” nagy fogyasztással; a generátoros csúcslevágás a DY-20-ban) |
| DY-20 | Generátor, SmartLoad, AC-csatolás | A generátorbemenet értékei és beállításai (a generátoros csúcslevágás is), a SmartLoad kimenet, a mikroinverteres AC-csatolás. | Igen (0.95.0; a „GEN bemenet” csatornán: az aggregát teljesítménye fázisonként, feszültsége, frekvenciája, energiája, jár-e; a GEN bemenet használata (aggregát / SmartLoad / mikroinverter), aggregátos töltés és határai, üzem- és hűlési idő, csúcslevágás és határa, a SmartLoad be- és kikapcsolási szintjei, AC-csatolás (hálózati / fogyasztói oldal), a mikroinverter lekapcsolása; szimuláltan: „Elindul az aggregát”) |
| DY-21 | Hálózati védelmi beállítások | Feszültség- és frekvenciahatárok, újracsatlakozási idő, szigetüzem-védelem, önteszt, (mikroinverter) lágyindítás, GFDI, RISO. | Igen (0.95.0; mind olvasható; telepítői beállításként külön panelen, figyelmeztetéssel: csak admin írhatja, megerősítés után, automatizmusban és jelenetben is csak admin; feszültség- és frekvenciahatárok, újracsatlakozási idő, szigetüzem, önteszt ideje, BMS-protokoll, fogyasztásmérő, AC-csatolás, aszimmetrikus betáplálás, MPPT-keresés; a mikroinverternél szigetüzem-védelem, lágyindítás, GFDI, RISO, túlfrekvenciás csökkentés, teljesítménytényező és az EEPROM-ok alaphelyzetbe állítása (gomb)) |
| DY-22 | Mikroinverter kimenő korlátja | Hatásos teljesítmény szabályozása %-ban. | Igen (0–120%; szimuláltan a kimenet a korlátig csökken) |
| DY-23 | Óra | Az inverter dátuma és ideje (olvasás, beállítás). | Igen (0.95.0; olvasás és beírás `ÉÉÉÉ-HH-NN ÓÓ:PP:MM` formában, és egy gomb: „Az óra beállítása a mostani időre” (a vezérlő ideje)) |
| DY-24 | Lekérdezési ütem | Értékek 30–60 s, beállítások 5 perc. | Igen (értékek 30 s, beállítások és akkupakkok 5 perc, az inverter adatai óránként; három kihagyás után offline; a string és a mikroinverter éjjel alszik: offline, a számlálók megmaradnak) |
| DY-25 | Diagnosztika | Kapcsolat, értékek, beállítások. | Igen (a sorozatszámok nélkül) |
| DY-26 | Automatizmus | Feltétel bármely mért értékre, művelet a beállításokra. | Igen (a csatornamodellből) |
| DY-27 | Feszültség szerinti akkuszintek | Lekapcsolási, alacsony, újraindulási, hálózati töltést indító feszültség; kiegyenlítő, abszorpciós, tartó, üres feszültség; ólomakku kiegyenlítési ciklusa. | Igen (0.95.0; lekapcsolási, alacsony, újraindulási (a sorrendjüket ellenőrzi), hálózati és aggregátos töltést indító, SmartLoad-, kiegyenlítő, abszorpciós, tartó, üres feszültség, a kiegyenlítés gyakorisága és ideje, hőmérséklet-kompenzáció, belső ellenállás, hatásfok; a töltőfeszültségek telepítői beállítások; a nagyfeszültségű változat 0,1 V-os skáláját a meghajtó kezeli) |
| DY-28 | Programonkénti feszültségcél | Az időzónás programok célja voltban (feszültség szerinti akkukezelésnél). | Igen (0.95.0; „Időzónás akkufeszültségek”: hat feszültség egy sorban, `;`-vel elválasztva) |
| DY-29 | Számolt értékek | A HA kiszámolja: PV-teljesítmény, veszteség (teljesítmény, mai, összes), az akku állapota (töltődik / nyugalomban / merül), napi és összes ciklus, SoH, a használható kapacitás becslése; ehhez az akku névleges feszültsége és névleges ciklusszáma beállítás. | Igen (0.95.0; ugyanígy; a névleges feszültséget és ciklusszámot (48 V, 6000) a vezérlő őrzi a meghajtónak (az inverter nem tudja); a kapacitást a töltöttség és az energiaszámlálók változásából tanulja) |

Valódi eszközön: még nem (nincs kéznél Deye inverter); a protokollt a mock és a valódi kapcsolat tesztjei (V5 TCP-n a
mock helyi loggerére, a sorozatszám UDP-n; Modbus TCP, RTU TCP-n és soros port a mockra) igazolják.

0.95.0: teljes HA-paritás. A regiszterek egy táblában (`drivers/deye/registers.py`), a models.json ebből készül (a
kiadott példányszámok megmaradnak); a HA (ha-solarman) Deye-definícióinak minden értéke és beállítása megvan
családonként (egy összevető szkripttel ellenőrizve: 0 hiányzó), a számolt értékek is (DY-29). Közben javítva: a
háromfázisú hibrid hálózati csúcslevágása a 0x00B2-es regiszter 4. bitje (eddig a 8. bitet írtuk, mint az
egyfázisúnál).

## 19. Xiaomi kamerák (`drivers/xiaomi`) – 2026-12-08

**Kör:** a Xiaomi (Mi Home) Wi-Fi kamerák, amelyek az újabb „MISS” protokollt CS2 átvitellel beszélik (2020 utáni
modellek: C200, C300, C400, C500, C700, C701, CW100/CW400/CW500, 2K/PTZ sorozat). Első két valódi eszköz a
tulajdonosnál: **Xiaomi C200** (`chuangmi.camera.046c04`, forgatható) és **Xiaomi CW100 Dual**
(`chuangmi.camera.075ae1`, kültéri, két lencse, fehér fény). Harmadik: **Xiaomi Mi 360° Camera (1080p)**
(`chuangmi.camera.026c02`, MJSXJ10CM, Kínában „Smart Camera PTZ Version SE+”, forgatható; 2026-12-09, a valódin
felmérve: `drivers/xiaomi/NOTES.hu.md`). A régi TUTK-os modellek (2017–2019) későbbre maradnak.
A többi MISS-es modell „Xiaomi kamera (más modell)”-ként kerül fel: kép, felvétel, beszéd, beállítások nélkül.

**Hogyan:** a vezérlő a Xiaomi-fiókkal belép a felhőbe (jelszó, az első belépéskor e-mailes / SMS-es kód), onnan
kapja a kamerák listáját és a videókapcsolat kulcsait; a beállításokat a helyi hálózaton (miIO, a kamera tokenjével)
olvassa és írja, ha a kamera ott nem válaszol, a felhőn át. A videó a helyi hálózaton jön (MISS/CS2, X25519 +
ChaCha20), a meghajtó saját kódjával (`drivers/xiaomi/camera.py`), go2rtc nélkül; a kamerakapu
(`drivers/_core/streams.py`) ebből ad élőképet, HLS-t, felvételt. Felvétel a vezérlőn: a Xiaomi felhős előfizetése
nem kell. Részletek és az összevetés: `drivers/xiaomi/NOTES.hu.md`.

**A felhő szerepe (a tulajdonos döntése, 2026-12-08: rendben, mint a Tuya-nál):** a videókapcsolat kulcsait a Xiaomi
felhője adja; a meghajtó 6 órára megtartja őket, és csak egy új kapcsolat nyitásakor kér újat.

**A kör (a tulajdonos döntése, 2026-12-08):** a HA-nak nincs Xiaomi-élőképe, így a mérce az alapfunkciók: kamerakép,
forgatás (ahol lehet), mindkét lencse, hang, fény, beszéd a kamerába, éjszakai mód. Az MI-észlelés és a hasonló
összetett funkciók nem kellenek: ezek sorai „–”. A többlencsés kamera általános: minden lencse a saját csatornáján
egy kamera (`<eszköz>~<csatorna>` kulccsal a felvételeknél, az előtöltésnél és a felvételi módnál).

| Azonosító | Funkció | Leírás | Perecix Home |
|---|---|---|---|
| XMC-01 | Xiaomi-fiók | Belépés jelszóval, e-mailes vagy SMS-es kóddal, captchával; régió; a fiók újra kérése, ha lejár (HA: OAuth / fiók). | Igen (e-mail + jelszó a hozzáadáskor és az eszköz beállításaiban; ha a Xiaomi kódot küld, a hiba „Ellenőrző kód” mezőt nyit, a kódot nem tároljuk; a megjegyzett belépéssel (pass token) a következő belépés kód nélkül megy, lejáratkor egyszer újra belép; minden régióban keres (EU először); captcha esetén a képét mutatja és a szövegét kéri; a kód alatt látszik, hova küldte a Xiaomi) |
| XMC-02 | Kamerák a fiókból | Eszközlista (`did`, modell, helyi IP, név); csak a támogatott kamerák ajánlva. | Igen (a helyi miIO-keresés találja, a fiókban IP vagy `did` alapján párosítjuk; ha a kamera nincs a fiókban: „not_in_account” hiba; új IP-cím a fiókból újra kiderül) |
| XMC-03 | Élőkép | MISS/CS2 a helyi hálózaton, H.265 (+ Opus/PCMA hang); HD/SD minőség (HA: csak a #3010-es PR, go2rtc-vel). | Igen (H.265 / H.264, HD minőség, CS2 UDP-n és TCP-n; a kép hangja külön sor: XMC-29) |
| XMC-04 | Két lencse [CW100] | A második lencse külön képként (`channel=2`), egyszerre is. | Igen (a 2. csatorna saját kamera: élőkép, pillanatkép, felvétel, be/ki, magánszféra, előtöltés külön; a két lencse egy kapcsolaton is mehet) |
| XMC-05 | Pillanatkép | A videóból vágva (HA: `camera_image`). | Igen (a futó videó utolsó kulcsképéből, különben egy rövid nézésből; JPEG, kért szélességre) |
| XMC-06 | Felvétel a vezérlőn | Kézi, esemény- és folyamatos felvétel, idővonal, tükrözés másik vezérlőre (a meglévő kamerakapuval; a Xiaomi felhős előfizetése nélkül). | Igen (kézi és folyamatos felvétel, tükrözés, lencsénként; a két lencse felvételei egy idővonalon, együtt visszajátszva (ONVIF-25); valódi CW100-on kézi klip visszajátszva (0.96.0); eseményfelvétel a felhő eseményeiből (XMC-18), „csak emberre” is; szimulálva kipróbálva) |
| XMC-07 | Kétirányú hang | A kamera hangszórójára (`talk-mode`; PCMA vagy Opus). | Igen (a böngésző mikrofonjáról, a kamera saját hangjának formátumában: Opus 16 kHz-en, CELT, 40 ms-os csomagokban, ha a kamera Opust küld, különben A-law-ban; több lencsénél egy gomb a képek fölött; valódi eszközön kipróbálva (0.96.0, a CW100 Dual a Mac vezérlőn): a kameránál hallható) |
| XMC-08 | Kamera be/ki | `camera-control.on` (alvó mód). | Igen |
| XMC-09 | Éjjellátó | `night-shot` (a modell saját értékei: be/ki/automata, infra/színes/okos). | Igen (C200 és Mi 360° 1080p: automata / be / ki; CW100: ki / fekete-fehér / okos színes; a C200 specjének 3–5-ös értékei (infra / színes / okos váltás) nincsenek kínálva: a valódi C200-on derül ki, mit jelentenek) |
| XMC-10 | Képbeállítások | Kép elforgatása 180°-kal (`image-rollover`), WDR, gyenge fényű színes kép (`glimmer-full-color`). | Igen (180°-os elforgatás, WDR, színes kép gyenge fényben kapcsolóként mindhárom modellen) |
| XMC-11 | Időbélyeg, torzításjavítás, MI-keret [CW100, Mi 360° 1080p: időbélyeg] | `time-watermark`, `image-distortion-correction`, `ai-frame`. | Igen (időbélyeg a CW100-on és a Mi 360° 1080p-n; a CW100 torzításjavítása és MI-kerete kapcsolóként) |
| XMC-12 | A kamera saját felvételi módja | `recording-mode` (mindig / mozgásra / nincs), [C200] `local-storage`. | Igen (mindig / mozgásra / soha mindhárom modellen, a CW100 fordított értéksorrendjével; a C200 helyi tárolás kapcsolója) |
| XMC-13 | Mozgáskövetés [C200, Mi 360° 1080p] | `motion-tracking`. | Igen |
| XMC-14 | Állapotjelző LED | `indicator-light.on`. | Igen |
| XMC-15 | SD-kártya | Állapot, teljes / szabad / foglalt hely, [CW100] hátralévő felvételi idő, formázás, kiadás (`memory-card-management`). | Igen (az állapot (a CW100-nál 12 féle); a teljes, szabad és foglalt hely GB-ban a kamera KB-jából, csak ha van kártya; formázás és kiadás gombbal, megerősítés után; a CW100 hátralévő felvételi ideje: XMC-31) |
| XMC-16 | Mozgásérzékelés | Be/ki, riasztási köz (1–30 perc), érzékenység, kezdő és záró idő, [CW100] ismétlődés. | Igen (be/ki; riasztási köz percben (C200, CW100: 1–30, Mi 360° 1080p: 0–30); érzékenység (C200, Mi 360°: alacsony / magas, CW100: alacsony / közepes / magas); a figyelés kezdete és vége időmezőben; a CW100 ismétlődése: XMC-31) |
| XMC-17 | MI-észlelés [CW100] | Arc, ember, mozgás, autó, autóhoz közelítő ember, érzékenység, észlelési terület (kapcsoló, rajz, mutatás). | – (a kör szerint) |
| XMC-18 | Események | Mozgás, ember ([C200] `people-motion`, [CW100] `someone-appeared`), autó, autóhoz közelítő ember, infra be/ki, virtuális kerítés be/ki: event-ként és automatizmus-indítóként. | Részben (0.96.0): mozgás, ember, [CW100] jármű lencsénként a Xiaomi felhő eseménylistájából (amit a Mi Home is mutat; előfizetés nélkül), 5 mp-enként lekérdezve, kb. 10 mp késéssel: `event` elem (automatizmus-indító), eseménykép, eseményklip (a késés ellenére az esemény előttről), „Mire induljon a felvétel: bármilyen mozgás / csak ember”. Szimulálva kipróbálva; valódi Mi 360°-on a felületről kipróbálva (2026-12-09): a mozgás és az ember eseményéből 29 s-os klip lett a vezérlőn, 2,6 s-mal az esemény előttről. A kamera csak riasztási időközönként (pár percenként) jelez: a klip addig tart, amíg a kép mozog (a vezérlő a kulcsképeket veti össze). Hiányzik: autóhoz közelítő ember, infra és virtuális kerítés be/ki (az eseménylistában nem láttuk őket). |
| XMC-19 | Fehér fény [CW100] | `white-light` be/ki, fényerő. | Igen (fényként: be/ki, fényerő) |
| XMC-20 | Hang- és fényriasztás [CW100] | Automatikus és kézi riasztás, ismétlődés, időszak, fény és hang kapcsoló, villogás módja, riasztási hang lejátszása, kiváltó esemény. | Részben (2026-12-10, szimuláltan: „Riasztás mozgásra (fény és/vagy hang)”, „riasztás most”, „Fény a riasztásban” (20.3), „Hang a riasztásban” (20.4), „A riasztás fénye”: folyamatos / gyors / lassú villogás (20.6): így a fény mozgásra felkapcsol, hang nélkül is; az ismétlődés, az időszak, a riasztási beállítás és a kiváltó esemény szöveges formája ismeretlen (a valódin kiolvasandó), a hangpróba és a riasztási hang lejátszása nincs) |
| XMC-21 | Virtuális kerítés [CW100] | Kapcsoló, terület, belépés / kilépés figyelése, a terület mutatása. | – (a kör szerint) |
| XMC-22 | Magánszféra-terület [CW100] | `region-privacy` kapcsoló és terület. | – (a kör szerint; a teljes magánszféra-mód lencsénként megvan) |
| XMC-23 | Hangszóró [CW100] | Hangerő, némítás. | Igen |
| XMC-24 | Újraindítás [CW100] | `restart-device`. | Igen (gombbal, megerősítés után) |
| XMC-25 | Diagnosztika | Gyártó, modell, firmware, a videó és a hang kodekje, felbontások, a kapcsolat módja (CS2 UDP/TCP); a sorozatszám nem. | Igen (MIoT-modell, firmware (a miIO.info-ból: a MIoT eszközadatai -4003-at felelnek), régió, a fiókban megvan-e, a helyi vagy felhős olvasás, a videókapcsolatok módja lencsénként; titok nélkül) |
| XMC-26 | Ismeretlen beállítások | [C200] `lock-region-attr`, [CW100] `hl-camera-switch` (0–3): valódi kamerán kiderítendő, mire valók. | – (a kör szerint) |
| XMC-27 | Felhős mozgásklipek | A HA miot-integrációja a felhőben tárolt mozgásklipet mutatja; előfizetés nélkül kiderítendő, mi érhető el. | – (a kör szerint: a felvétel a vezérlőn készül) |
| XMC-28 | Automatizmusok és jelenetek | Az események indítanak; a kapcsolók, beállítások és akciók műveletként. | Igen (minden beállítás, a fény, a kamera be/ki, a felvétel és a forgatás műveletként) |
| XMC-29 | A kamera hangja | A kamera mikrofonjának hangja az élőképen és a felvételen (Opus / PCMA). | Részben (0.96.0): az élőképen igen (AAC-ként a kép mellett, hangszóró-gombbal; szimulálva kipróbálva, valódi Mi 360°-on A-law 16 kHz érkezik és szól); a felvételeken is (a kép mellett, az előtte lévő másodpercekkel; szimulálva kipróbálva); az RTSP-s kamerák (ONVIF, Tapo) hangja még nem |
| XMC-30 | Forgatás és döntés [C200, Mi 360° 1080p] | A MISS motorparancsával lépésenként (a spec-ben és a HA-ban nincs; az app így forgat). | Igen (a kép szélein lévő nyilakkal, teljes képernyőn a billentyűzet nyilaival is; egy kattintás 1–3 lépés) |
| XMC-31 | Két CW100-érték valódi kameráról | A memóriakártya hátralévő felvételi ideje (`remaining-recording-duration`, a mértékegysége nincs a specben) és a mozgásfigyelés ismétlődése (`motion-detection-repetition`, szöveg, a formátuma nincs a specben). | Nem (2026-12-10, a valódi CW100-ról olvasva: az ismétlődés szöveg, hét 0/1 elemű lista, `"[1,1,1,1,1,1,1]"` = minden nap; hogy hétfővel vagy vasárnappal kezdődik, sem a spec, sem a Xiaomi Home app nem mondja meg (az app nem is mutatja). A hátralévő felvételi idő 0, mert a kamerában nincs kártya: az egysége kártyával derül ki. Az ismétlődést a tulajdonos döntése szerint (2026-12-10) nem mutatjuk: az app sem mutatja, és rossz napsorrend rossz napokon kapcsolná ki a figyelést; a hátralévő időt egy kártyás kamerán kell megnézni) |
| XMC-32 | Kijelentkezés a Xiaomi-fiókból | A vezérlő kilép a fiókból (HA: az integráció törlése). | Igen (az eszköz beállításaiban „Kijelentkezés”; a megerősítés megmondja, hány és mely eszköz van ezen a vezérlőn ugyanabban a fiókban, és mindegyik kijelentkezik; a fiók újra megadható: egy eszközön megadva a vele kiléptetett többi is visszakapja (0.99.0); a fiók utolsó eszközének törlésekor magától is kilép) |
| XMC-33 | Még nincs Xiaomi-fiók | Útmutató annak, akinek nincs fiókja (HA: nincs). | Igen (a fiók mezői alatt „Nincs még fiókod?”: a lépések, és link a Xiaomi regisztrációs oldalára és a Xiaomi Home alkalmazás Google Play- és App Store-oldalára) |
| XMC-34 | Több lencse: a kamera beállításai egyszer | A HA-ban nincs. | Igen (2026-12-10, a tulajdonos kérésére: a be/ki, a mozgásérzékelés, a rögzítés a vezérlőn, mire induljon, az utófutás, az előtöltés, a folyamok, a klipek másolata és a fény a kamera közös részén, egyszer; lencsénként csak a kép forgatása, tükrözése és a lencse eseményei; a 2. lencse be/ki állapota a kameráé, külön nem kapcsolható; az egész kamera csempéje minden lencse képét mutatja) |

Saját ötletek: XMC-S2 a kamera SD-kártyás felvételeinek visszajátszása (MISS lejátszás-parancs) az idővonalon;
XMC-S3 az észlelési, magánszféra- és kerítésterület rajzolása a képen; XMC-S4 rövid felhőkiesés áthidalása a tárolt
kulcsokkal; XMC-S5 a régi TUTK-os modellek.

Valódi eszközön: a Mi 360° Camera (1080p) képe és beszéde a tulajdonos vezérlőjén megy (2026-12-09, „más modellként”
felvéve); a beállításai a valódin még nincsenek kipróbálva. Kéznél: C200; 2026-12-09-től CW100 Dual. A kézi próba csak akkor sikeres, ha **mindkét
kamerán** végigmegy.

## 20. A következő eszközök (a támogatási sorrend szerint)

Mindegyiknél a munka előtt ide kerül a HA-összevetés
(funkciótábla azonosítókkal), és csak akkor kész, ha minden sora *Igen*. A `docs/driver-status.md` „Tervezett
eszközök” táblája ebből a listából készül.

1. Energia: Huawei SmartLogger és SmartGuard (a nagyobb rendszerek adatgyűjtője és back-up doboza)
2. Samsung és LG TV
3. Általános MQTT-híd (Zigbee2MQTT, Tasmota)
4. Roborock / Xiaomi porszívó
5. WiZ, Yeelight
6. LG ThinQ, Bosch/Siemens Home Connect
7. TP-Link Tapo kamerák és csengők
8. TP-Link KS240 ventilátor-kapcsoló
9. Midea: más eszközfajták (vízmelegítő, mosógép, szárító, hűtő – a `midea` meghajtó új modelljei)

Visszamenőleges képességfelmérés (a tulajdonos kérése, 2026-12-09; a Xiaomi kamerák után következik): minden már
bekötött eszközre és modellre a `docs/dev/new-device.md` 1. lépésének képességtáblázata (gyártói adatlap, protokoll-
leírás, HA és más integrációk, a valódi eszköz csak olvasva), meghajtónként a `NOTES.md`-be; ami hiányzik, új sor
az eszköz funkciótáblájában.

Kutatás (nem eszközbekötés): Fisher-Price Linkimals plüssök – zárt 2,4 GHz-es rádió, app és Bluetooth nélkül; később.
