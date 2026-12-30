# Hozzájárulás a Perecix Home-hoz

[English version](CONTRIBUTING.md)

Köszönjük, hogy segítesz. Ez az oldal a telepítést, a szabályokat és azt írja le, hogyan kerül be egy változtatás.
A leggyakoribb hozzájárulás egy új eszköz meghajtója; ezt a [docs/dev/new-device.hu.md](docs/dev/new-device.hu.md)
lépésről lépésre végigviszi.

| Dokumentum | Mire |
|---|---|
| [docs/dev/new-device.hu.md](docs/dev/new-device.hu.md) | eszköz bekötése: a teljes munka, a felméréstől a KÉSZ-ig |
| [docs/dev/driver-reference.hu.md](docs/dev/driver-reference.hu.md) | a meghajtó formátumai: manifest, modellek, képességek, szövegek, a Python-interfész |
| [docs/dev/testing.hu.md](docs/dev/testing.hu.md) | a gyors és a teljes teszt, az e2e tesztek |
| [docs/dev/architecture.hu.md](docs/dev/architecture.hu.md) | a részek, egy parancs útja, hol van a kód |
| [docs/dev/plugins.hu.md](docs/dev/plugins.hu.md) | bővítmények: a definíció, a csomagok, hogyan jutnak el a vezérlőkre |
| [docs/dev/boot.hu.md](docs/dev/boot.hu.md) | a Raspberry Pi-kép és a boot-pendrive: a fejlesztői környezet |
| [docs/dev/updates.hu.md](docs/dev/updates.hu.md) | a telepített otthon frissítése: a fájl, a lépések, a visszaállás |
| [docs/dev/releases.hu.md](docs/dev/releases.hu.md) | aláírt kiadások: a kulcsok, az aláírás, a kulcscsere |
| [CLAUDE.md](CLAUDE.md) | a tulajdonossal egyeztetett munkaszabályok (AI-asszisztenseknek írva; mindenkire vonatkoznak) |

Minden dokumentum angolul van, mindegyik mellett magyar ikerpárral (`*.hu.md`): a fentiek, a `docs/` dokumentumai (köztük
a funkciólista, `docs/devices-and-features.hu.md`, és a meghajtó-szabvány, `docs/driver-standard.hu.md`) és a meghajtók
jegyzetei (`drivers/<id>/NOTES.hu.md`). A kettőt együtt módosítsd; az állapottábla (`docs/driver-status.md`) generált, csak angolul van.

A CI ágak és címkék feltöltésekor, pull requestre és kézi indításkor fut. Csak a `deploy-home-source/**`
mintára illeszkedő ágak feltöltése kivétel. Ezeket az ágakat a `source.yml` külön indított próbáihoz tartjuk fenn.

## Telepítés

**Python 3.11** vagy újabb kell (a vezérlők 3.11-en futnak) és **Node.js 22** npm-mel. Windows, macOS és Linux
egyaránt jó. A projekt mappájában:

```bash
python -m venv .venv                       # aktiválás: .venv\Scripts\activate (Windows) vagy . .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m playwright install chromium      # csak az e2e tesztekhez
npm install
python -m tools.dev
```

A `tools.dev` első induláskor pótolja, ami hiányzik:

- a `config.json`-t a `config.example.json`-ból (a saját példányod, nincs a gitben);
- a fejlesztői belépést: jelszót kér, és ennek sózott hash-ét a `data/dev-secrets.json`-ban tartja a vezérlők
  tokenjeivel együtt (érzékeny fájl; a `data/` nincs a gitben);
- a webes felület buildjét (`central/dist`).

Ezután egy terminálban elindítja a két relayt és a négy vezérlőt (egyikük viszi a központ szerepét). A kimenetüket a
`data/logs/<név>.log`-ba írja, és kiírja a felület címét: **http://127.0.0.1:8795/**. Belépés a
`dev@george-home.local` címmel és a jelszavaddal. Futás közben: `r` mindent újraindít, `r edge-dev` egy folyamatot,
`s` az állapot, `q` vagy `Ctrl+C` mindent leállít. A `python -m tools.dev edge-dev relay-a` csak néhány folyamatot
indít, a `--verbose` a kimenetüket is kiírja.

A vezérlők szimulált eszközökkel futnak. A `real_edge_ids`-ben felsorolt vezérlő (alapból `edge-dev`) a hálózatod
valódi eszközeit is keresi. Ha a felületet a telefonodról nyitnád meg, írd a `config.json`-ba:
`"dev_lan_address": "<a géped LAN-címe>"`. Ez titkosítatlan HTTP, és a 8795-ös portot a tűzfaladon neked kell
engedélyezni. Bluetooth-os eszközökhöz (LED-szalag, kulcskereső) írd be: `"dev_bluetooth": true`; ekkor a központi
vezérlő a géped Bluetooth-át használja (macOS-en terminálból vagy VS Code-ból indítsd, ezeknek van Bluetooth-engedélyük).

## Szabályok

A [CLAUDE.md](CLAUDE.md)-ből valók, és mindenkire vonatkoznak:

- **Angol és magyar.** Minden felhasználói szöveg megvan mindkét nyelven: a felület szövegei a `hu` és `en`
  üzenetkészletben, egy meghajtóé angolul a saját fájljaiban, magyarul a `strings.hu.json`-ban. Ami fejlesztőknek
  szól (kód, API-leírás, napló), az angol marad.
- **Helyi elsőként.** Az eszközöket az otthoni hálózaton vezéreljük. A gyártó felhője csak egyszeri beállításra
  való (pl. egy kulcs).
- **Csak saját kód.** Más projektek (Home Assistant, openHAB, Zigbee2MQTT, Z-Wave JS, ESPHome) ötletek és
  protokoll-ismeret forrásai. A kódjukat soha nem másoljuk, és nem függünk tőlük.
- **Titok nem kerül a repóba.** Soha ne commitolj kulcsot, tanúsítványt, e-mail-címet vagy valódi eszközazonosítót
  (IP, MAC, sorozatszám). A repó MIT-licencű, és nyilvános lesz.
- **Letöltéshez a tulajdonos igenje kell:** új csomag, klónozott repó, runtime-build.
- **Soha ne módosíts rendszer- vagy biztonsági beállítást** (tűzfal, OS-beállítás). Írd le a lépéseket a
  tulajdonosnak.
- **A valódi eszköz nem tesztpad.** A fejlesztés és a tesztelés a mockokon megy. Valódi eszköz kipróbálása előtt
  olvasd ki az állapotát. Ha használatban van, kérdezz. Utána állítsd vissza. Védettnek jelölt eszközt soha ne
  kapcsolj.
- **A vezérlőgépen nincs kézi lépés.** Minden vezérlő egy véletlen felhasználó gépe: ami kell neki, a telepítővel
  vagy az automatikus frissítéssel érkezik.
- **Képesség csak a katalógusból** (`drivers/_core/catalog.json`), amely csak bővülhet.
- A dev-stacket te (vagy a tulajdonos) indítod, nem szkript és nem asszisztens kérés nélkül.

## Verziók és a changelog

A `VERSION` a verzió (szemantikus verziózás). A telepített vezérlők azonnal a központ verziójára frissülnek, ezért
**minden kódot érintő commit emeli a `VERSION`-t**, és a `CHANGELOG.md` elejére bejegyzést tesz:

- **MAJOR:** a központ–vezérlő protokoll úgy változik, hogy a régebbi vezérlők nem tudják követni (0.x alatt
  MINOR-t emelünk, és ezt jelezzük). A frissítési üzenetek (`update_offer`, `update_chunk_request`,
  `update_chunk`) soha nem változnak inkompatibilisen.
- **MINOR:** új funkció (eszközmeghajtó, képernyő, API).
- **PATCH:** csak javítás.

Egy új fájl, amely a vezérlőnek kell, a `pairing.APP_FILES`-ba kerül (`server/pairing.py`). Egy teszt ellenőrzi az
importokat. A meghajtómappák maguktól mennek.

## Tesztek

Minden változtatás után a gyorsteszt (legfeljebb 30 s):

```bash
python tests/quick.py --models "<a szimulált modellek, amelyeken dolgozol>"
```

Lefuttatja a gyors egységteszteket, a lintert (ruff) és az e2e gyors smoke-ot. A teljes teszt hosszabb, és csak
akkor fut, ha a tulajdonos kéri. Lásd [docs/dev/testing.hu.md](docs/dev/testing.hu.md).

## Commitok és pull requestek

- A saját ágadon dolgozz (pl. `driver/acme`), soha ne közvetlenül a `main`-en. Commitolni és pusholni csak akkor,
  ha a tulajdonos kéri.
- Változtatásonként egy commitüzenet-sor, a napló stílusában: `0.90.0: Acme Wi-Fi plugs (P1, P2), simulated and in
  the e2e`.
- Pull request előtt menj végig a `.github/pull_request_template.md` listáján. Egy meghajtónál a
  [docs/dev/new-device.hu.md](docs/dev/new-device.hu.md#a-kész-lista) KÉSZ-listája a lista.
- Mondd meg őszintén, mi hiányzik, és futott-e valódi eszközön. A „kész” e lista szerint kész; ami kevesebb, az
  hiányként szerepel.
