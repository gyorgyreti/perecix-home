# Aláírt kiadások

[English version](releases.md)

A telepített vezérlő a központjától frissíti magát. Ha az aláírás be van kapcsolva, csak azt telepíti, amit a készítő
kiadási kulcsa aláírt: egy feltört központ, vagy egy rajta átírt fájl nem juttathat kódot a többi gépre.

**Állapot:** az ellenőrzés a kódban van és tesztelt, de nincs bekapcsolva. A `controller/release_keys.json` még nem
sorol fel kulcsot, ezért a frissítések úgy mennek, mint eddig. Az első kiadás, amely kulcsot hoz, bekapcsolja
([Bekapcsolás](#bekapcsolás)).

## Hogyan működik

- **A kulcsok** Ed25519-párok. A titkos fele csak a tulajdonosnál van (Perecix Safe), soha nem a projektben, CI-titokban
  vagy egy központon. A nyilvános felük a `controller/release_keys.json`-ban van, minden kiadás része.
- **A nyilatkozat** a projektmappa `RELEASE.json` fájlja. Megnevezi a verziót, az app-csomag és minden gépfajta
  runtime-csomagja tartalmának hash-ét, és egy vagy több aláírás van rajta. A hash a fájlokról szól (név és bájtok),
  nem a tömörített csomagról, így bármelyik központ becsomagolhatja őket.
- **A központ saját gépének**, ha a Raspberry Pi-képből telepítették, külön frissítőfájlja van, ugyanezekkel a kulcsokkal
  aláírva ([updates.hu.md](updates.hu.md)).
- **A központ** az ajánlatával küldi a nyilatkozatot (`update_offer`, `release` mező). Csak továbbadja. A régebbi
  vezérlő nem veszi figyelembe a mezőt.
- **A vezérlő** (`controller/release_signature.py`, `controller/updater.py`) az aláírást és a verziót a letöltés előtt
  ellenőrzi, a tartalmat pedig azelőtt, hogy bármit kiírna. Egy ismert kulcs egy jó aláírása elég. Különben marad a
  saját verzióján, és az oldala a felületen megmondja, miért.
- **Bővítmények:** a bővítménycsomagok hash-ei (`plugins/<id>/packages.json`) az app-csomagban vannak, így azzal együtt
  alá vannak írva. Az a vezérlő, amely csak aláírt kiadást fogad el, csak a saját kiadásában felsorolt
  bővítménycsomagot veszi fel.

| Kód | Miért utasítja el |
|---|---|
| `unsigned` | az ajánlatban nincs aláírt nyilatkozat |
| `unknown_key` | egyik aláírás sem olyan kulcstól van, amelyben ez a vezérlő megbízik |
| `bad_signature` | a nyilatkozatot átírták, vagy az aláírás nem kiadáshoz készült |
| `wrong_release` | a nyilatkozat másik verzióról szól |
| `not_as_signed` | a letöltött fájlok nem az aláírtak |
| `runtime_not_signed` | a nyilatkozatban nincs runtime ehhez a gépfajtához, és a vezérlőnek kellene |
| `invalid_keys` | a megbízható kulcsok listája hiányzik, sérült vagy üres (itt vagy az új kiadásban) |

## Bekapcsolás

A tulajdonos egyszer csinálja meg. Az első naptól két kulcs kell: egy, amelyik aláír, és egy tartalék arra az esetre,
ha az első elvész vagy ellopják.

1. Készítsd el a két kulcsot, mindkettőt a projekten kívüli fájlba:

   ```bash
   python -m tools.release_signing new-key --out ~/perecix-home-key-1.txt
   python -m tools.release_signing new-key --out ~/perecix-home-key-spare.txt
   ```

   Mindkét parancs kiírja a kulcs nyilvános felét. A titkos fele a fájlban lévő egyetlen sor.
2. Tedd mindkét sort a Perecix Safe-be („Kulcsok” elem). A tartalékról legyen másolat a Safe-en kívül is (egy pendrive a
   fiókban), hogy a Safe elvesztésével ne vesszen el mindkettő. Nyisd meg őket egyszer a Safe-ben, hogy tényleg ott
   vannak-e, aztán töröld a két fájlt.
3. Vedd fel a nyilvános feleket a listára:

   ```bash
   python -m tools.release_signing trust --name "release 1" --public <nyilvános fél>
   python -m tools.release_signing trust --name "spare 1" --public <a tartalék nyilvános fele>
   ```

4. Emeld a `VERSION`-t, commitolj, majd írd alá az alábbiak szerint. Ezt a kiadást a vezérlők még a régi szabály szerint
   veszik fel, utána már csak aláírtat. Azzal, hogy ez a kiadás is alá van írva, kiderül, hogy az aláírás működik,
   mielőtt szükség lenne rá.

## Egy kiadás aláírása

A `VERSION`-t emelő commit után, azon a gépen, ahol a runtime-ok a `dist/`-ben vannak:

```bash
python -m tools.release_signing sign
python -m tools.release_signing check
```

A `sign` bekéri a kulcsot: illeszd be a sort a Safe-ből (nem látszik, és nem tárolja). Ezután commitold a
`RELEASE.json`-t; ez a commit nem emel verziót. A `sign` nem fogad el nem commitolt fájlt, üres kulcslistát és olyan
kulcsot, amely nincs a listán. Figyelmeztet, ha egy legutóbb még aláírt gépfajta hiányzik.

Az alá nem írt verzió nem vész el: a vezérlők elutasítják és maradnak a sajátjukon, majd felveszik, ha aláírod, vagy
ha jön egy későbbi aláírt verzió. Fejlesztés közben tehát nem kell minden verziót aláírni, csak azt, amelyiket a
telepített vezérlőknek szánod. A forráskódból futó vezérlőt ez nem érinti: azt futtatja, ami a mappájában van.

A központnak azt a runtime-ot kell küldenie, amelyik alá van írva: ha másik gépen fut, másold oda a `dist/`-et, ne
építsd újra (addigra a csomagoknak újabb verziója lehet).

## Kulcs cseréje

1. Készíts új kulcsot, vedd fel (`trust`), és vedd le a régit (`untrust`).
2. Emeld a `VERSION`-t, commitolj, és olyan kulccsal írd alá, amelyet a vezérlők már ismernek: tervezett cserénél a
   régivel, elveszett vagy ellopott kulcsnál a tartalékkal. Ha a tartalékot használtad, később ugyanígy cseréld le.
3. A következő kiadástól az új kulcs ír alá.

Az a vezérlő, amely közben ki volt kapcsolva, csak a régi listát ismeri, és elutasítja a csak az új kulccsal aláírt
kiadást. Írd alá az aktuális kiadást a tartalékkal is: futtasd vele újra a `sign`-t, a korábbi aláírás megmarad.

Ha egy kulcsot ellopnak, a tolvajnak még el kell jutnia egy központhoz vagy a vezérlők kapcsolatához. A cserét akkor is
azonnal csináld meg: a vezérlő addig bízik az ellopott kulcsban, amíg fel nem veszi a kiadást, amely leveszi.

Ha minden kulcs elvész, a vezérlők tovább futnak, de több frissítést nem vesznek fel. Mindegyiket újra kell telepíteni
egy párosító kóddal.

## Mire nem terjed ki

- **Az első telepítés.** A telepítő a központtól jön, a helyi hálózaton, amikor még nincs kulcs, amivel ellenőrizni
  lehetne. Aki akkor a központot uralja, az új vezérlő első kiadását is uralja.
- **Maga a központ** és a forráskódból futó vezérlők: a mappájukban lévő fájlokat futtatják.
- **Visszatartás.** A központ visszatarthat egy újabb kiadást a vezérlőktől, de régebbire nem viheti vissza őket.
- **Amit a központ amúgy is megtehet:** vezérelheti a vezérlői eszközeit.

## Vezérlőcsomagok hálózat nélkül

USB-ről vagy jóváhagyott GitHub-kiadási fájlokból másold üres, saját mappába az eredeti `RELEASE.json`,
`app.tar.gz` és a három eredeti `runtime.tar.gz` fájlt. Utóbbiak neve `macos-arm64-runtime.tar.gz`,
`macos-x64-runtime.tar.gz`, `windows-x64-runtime.tar.gz`. Ellenőrzés közben ne változzon a mappa.
Megbízható Home forrásból futtasd a `python -m server.controller_companion FOLDER VERSION TRUSTED_KEYS` parancsot.
A várt verziót és a megbízható nyilvános kulcsfájlt az átadástól függetlenül add meg. Nincs hálózat vagy telepítés.
Az aláírás a tartalmat igazolja. A bájtpontos egyezéshez vesd össze a kiírt méreteket és SHA-256 értékeket
az eredeti építési és aláírási bizonylatokkal. Hiba vagy eltérés esetén állj meg.
