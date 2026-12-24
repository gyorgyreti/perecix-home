# Google Cast – összevető jegyzet

[English version](NOTES.md)

## Források

1. **Gyártó:** a Google a Cast küldőoldalát csak SDK-ként adja (Android, iOS, Chrome), a hálózati protokollt (CASTV2) nem dokumentálja. Nyilvános: a Default Media Receiver (`CC1AD845`) és a média névtér üzenetei (`LOAD`, `PLAY`, `PAUSE`, `SEEK`, `MEDIA_STATUS`) a Web Receiver dokumentációjában.
2. **Home Assistant `cast` + `pychromecast`:** a legteljesebb nyílt megvalósítás. Tartós TLS-kapcsolat a 8009-es portra, `socket_client.py`: hossz-előtagos protobuf `CastMessage`, `connection`/`heartbeat`/`receiver` névterek, a média névtér a futó app `transportId`-jára CONNECT után. A csoportokat (`Google Cast Group`) a vezérlő hangszóró más porton hirdeti; a `multizone` névtér adja a tagokat. Csak olvastuk.
3. **openHAB `chromecast` binding (`api.chromecast` könyvtár):** ugyanez Javában; tőle vettük át az ötletet, hogy a `supportedMediaCommands` bitjeiből döntjük el, mit enged az éppen játszó app.
4. **node-castv2 / go-chromecast:** a keretformátum és a heartbeat időzítés megerősítésére (PING ~5 s, kb. 10–15 s csend után a kapcsolat halottnak számít).

## Döntések

- **Push, nem lekérdezés:** a kapcsolat nyitva marad, az eszköz minden változást magától küld (`RECEIVER_STATUS`, `MEDIA_STATUS`). A driver `on_update` hívással szól a vezérlőnek, így nincs pollozás.
- **Nincs párosítás, nincs kulcs:** a Cast egy küldőt sem azonosít. A felvétel egy rövid `GET_STATUS`: válaszol-e az eszköz.
- **Az Android TV a saját driveréé:** ha egy gép az `_androidtvremote2._tcp`-t is hirdeti, a Cast driver kihagyja (a TV driver úgyis használja a Castot a hangerőhöz és az ébresztéshez). Későbbre: a kettő összevonása.
- **Osztály** (`models.json`): a TXT `md` (modell) és a `ca` (képességbitek, az 1-es bit a videókimenet) alapján: `group`, `display` (Nest Hub), `tv` (Chromecast), különben `speaker`.
- **„on”:** azt jelenti, hogy fut rajta valami (egy app); TV-n és kijelzőn az is, ha nincs készenlétben (`isStandBy: false`, az üresjárati képernyő látszik). Kikapcsolás = az app leállítása (ha csak az üresjárati képernyő fut, `unsupported`: készenlétbe a TV saját távirányítója teszi); bekapcsolás: szüneteltetett lejátszásnál folytatás, TV-n és kijelzőn a Backdrop indítása (`wake`: felébreszt, csak a vevő válaszát várja, mert a Backdrop nem nyit médiakapcsolatot), hangszórón nem értelmezett.
- **Pozíció:** az eszköz csak változáskor küldi; a driver a státusz óta eltelt idővel lépteti, amíg szól.
- **Csoport tagjai** (C szakasz): külön csatornák a saját hangerővel (`SET_DEVICE_VOLUME`). A csoport hangerejét a
  csoport maga osztja szét arányosan a tagokra, és `multizone` üzenetben jelzi.
- **Saját hangok** (`chime.py`): a Cast eszköz csak azt játssza le, amit maga tölt le, ezért a vezérlő WAV-ot állít
  elő, és HTTP-n szolgálja ki azon a címén, amelyen az eszköz eléri (`chime:doorbell|notify|alarm`). Ha a vezérlő
  gépén tűzfal szűri a bejövő kapcsolatokat, ezt engedélyezni kell (a tulajdonos dönti el).

## Furcsaságok

- A csoport címe `ip:port` alakban utazik (a vezető hangszóró címe, a csoport saját portjával).
- A csoport `id`-je kötőjelekkel jön a TXT-ben; kötőjelek nélkül, kisbetűvel tároljuk.
- Egy másik küldő (telefon) által indított app is látszik; a médiájához ugyanúgy CONNECT kell a `transportId`-ra.

## Nyitott kérdések

- **Vakon készült (`draft`):** valódi eszközön még nem futott. Ellenőrizendő: a Spotify és a YouTube `supportedMediaCommands` értéke, a csoport portjának változása újraindítás után, a Nest Hub `ca` bitjei.

## Képességfelmérés (2026-12-09)

Mérce: a HA `cast` integrációja (pychromecast; media_player hangszórónként, kijelzőnként, TV-nként és csoportonként,
a `cast.show_lovelace_view` szolgáltatás, az opciók). Modellek nálunk: hangszóró, Chromecast (TV), Nest Hub
(kijelző), hangszórócsoport. Valódi eszközt nem kapcsoltunk; a sorok a `docs/devices-and-features.hu.md` Cast részében.

| Terület (HA) | Modellek | Nálunk | Sor |
|---|---|---|---|
| zeroconf felfedezés | mind | Igen | CAST-01 |
| lejátszás, szünet, leállítás, következő, előző, tekerés | mind | Igen | CAST-02 |
| hangerő, némítás; be/ki (app leállítása, TV ébresztése) | mind | Igen | CAST-03, 04 |
| mi szól (cím, előadó, album, kép, pozíció, app neve) | mind | Igen | CAST-05 |
| play_media URL-lel | mind | Igen | CAST-06 |
| csoportok, a tagok hangereje (multizone) | csoport | Igen | CAST-07 |
| a csoporttag a csoport lejátszását mutatja (HA: a tag entitása „playing”, a csoport médiájával) | hangszóró | Igen (2026-12-10, szimuláltan) | CAST-18 |
| app-specifikus lejátszás (YouTube, Plex, BBC, Supla, Lovelace) | mind | Nem | CAST-11 |
| médiatallózás, TTS | mind | Nem | CAST-12, 13 |
| `show_lovelace_view` (nézet kivetítése) | kijelző, TV | Nem | CAST-14 |
| opciók: ismert címek, engedélyezett eszközök | – | Nem | CAST-15 |
| opció: `ignore_cec` (a TV CEC-es bemenetjelzése nem számít az állapotban) | TV | Igen (2026-12-10, szimuláltan) | CAST-17 |
| play_media metaadatokkal (cím, kép) | mind | Igen (2026-12-10, szimuláltan) | CAST-16 |

Saját a HA-n túl: saját hangok (csengő, riasztás) a vezérlő HTTP-jéről (CAST-08), push frissítés (CAST-10).

### CAST-16…18 (2026-12-10)

Forrás (csak ismeretként): a pychromecast `Chromecast.is_idle` és `ignore_cec`, a HA `cast/media_player.py`
`state`, `_media_status`, `_media_controller` és `multizone_new_media_status` része.

- **CAST-17, HDMI-CEC:** a vevő `RECEIVER_STATUS`-ában az `isActiveInput` mondja meg, hogy a TV most a Chromecast
  bemenetét mutatja-e. A HA egy Chromecast (TV) típusú eszközt kikapcsoltnak vesz, ha ez hamis (a TV ki van kapcsolva,
  vagy másik bemeneten áll), kivéve, ha a neve az `ignore_cec` listán van. A felmérés sorában az állt, hogy az opció
  „nem kapcsolja át a TV bemenetét”; ez pontatlan volt: az opció csak az állapot értelmezését változtatja. Nálunk
  a TV-nek van egy beállítása („Ignore the TV's input (HDMI-CEC)”), a vezérlő őrzi meg (`remember`: `ignore_cec`).
  A bekapcsolás a HA-hoz hasonlóan működik: ha a Chromecast nem látszik, a vezérlő elindítja rajta az alapképernyőt,
  és a CEC átkapcsolja rá a TV-t.
- **CAST-18, csoporttag:** a HA a `MultizoneManager`-rel tudja, mely csoportoknak tagja egy hangszóró. Ha a hangszóró
  maga nem játszik, akkor egy játszó csoportjának médiáját mutatja, és a lejátszás-parancsait annak a médiavezérlőjére
  küldi. Nálunk a vezérlő Cast-meghajtója tudja ugyanezt: a csoport kapcsolata `MULTIZONE_STATUS`-ból ismeri a tagok
  Cast-azonosítóit (a hangszóró rekordjának címe; szimulált eszköznél a `cast_id` mezője). A csoport hírei a tagjaihoz
  is eljutnak (`on_update`), a hangerő a tag sajátja marad. Feltétel: a csoport és a tag ugyanazon a vezérlőn legyen
  (egy hálózaton ez így szokott lenni). Szimuláltan az első három szimulált hangszóró a szimulált csoportok tagja
  (Nappali, Konyha, Hálószoba).
- **CAST-16, metaadatok:** a `LOAD` `metadata.images` listájába kerül a kép címe. A katalógus `play_media` műveletének
  új `image` argumentuma elhagyható („optional”), így a korábban mentett automatizmusok érvényesek maradnak.
