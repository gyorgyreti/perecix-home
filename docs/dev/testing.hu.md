# Tesztelés

[English version](testing.md)

Kétféle tesztfuttatás van. A **gyorsteszt** minden változtatás után fut; a **teljes teszt** csak akkor, ha a
tulajdonos kéri. Egyik sem nyúl valódi eszközhöz vagy a futó dev-stackhez: az e2e tesztek saját, eldobható George
Home-ot indítanak szimulált vezérlőkkel.

## Előkészítés (egyszer)

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium     # a böngésző az e2e tesztekhez
npm install                               # a webes felület és a Dev Tool
```

Ha készítettél virtuális környezetet, azt használd (lásd [CONTRIBUTING](../../CONTRIBUTING.hu.md)). Windowson
állítsd be a `PYTHONIOENCODING=utf-8`-at, ha egy szkript egy magyar betű kiírásán elhasal.

## A gyorsteszt (minden változtatás után, legfeljebb 30 s)

```bash
python tests/quick.py --models "<a szimulált modellek, amelyeken dolgozol>"
```

Párhuzamosan futtatja:

- a gyors egységteszt-modulokat (minden `tests/test_*.py`-t, kivéve a `SLOW`-ban lévőket, lásd lent);
- a lintert, a `ruff`-ot (szabályok a `pyproject.toml`-ban; a kód mentes a jelzéseitől);
- az e2e gyors smoke-ot: belépés, az áttekintés, egy kapcsolt szimulált aljzat, és a `--models`-ban megnevezett
  modellek (a nevek pontosan, ahogy a models.json-ban és a `MOCK_DEVICES`-ban).

A `--no-e2e` csak az egységteszteket és a ruffot futtatja. A `--also test_x` hozzávesz egy lassú modult, ha a
változtatásod a területét érinti. A CI (`.github/workflows/ci.yml`) a Windows-vezérlő tesztjei mellett lefuttatja a
ruffot, minden egységtesztet, a TypeScript-ellenőrzést és a buildet, valamint az e2e gyors smoke-ot.

A CI ágak és címkék feltöltésekor, pull requestre és kézi indításkor fut. Csak a `deploy-home-source/**`
mintára illeszkedő ágak feltöltése kivétel. Ezeket az ágakat a `source.yml` külön indított próbáihoz tartjuk fenn.

Egy felületi változtatáshoz TypeScript-ellenőrzés, build és egy képernyőkép megnézése is jár:
`npx tsc --noEmit -p central`, `npm run build`.
Az e2e a megépített felületet használja, amely a meghajtók `models.json`, `manifest.json` és `strings.hu.json`
fájljait is tartalmazza: ha a build régebbi ezek bármelyikénél vagy a TypeScriptnél, az e2e első ellenőrzése hibát ad,
és megmondja, melyik fájl újabb (`tests/ui_build.py`). Egy új magyar szöveg, egy új mező vagy egy felületi javítás csak
`npm run build` után próbálható ki.

## A teljes teszt (csak a tulajdonos kérésére)

```bash
python tests/full.py                          # minden egységteszt (néhány perc)
python tests/e2e_smoke.py --headless          # minden eszköz és funkció a felületen (több perc)
python tests/e2e_devtool.py --headless        # minden meghajtó és modell a Dev Toolban (több perc)
```

Kiadás előtt, vagy egy nagyobb funkció commitja előtt javasold, és mondd meg, miért.

## Egy modul vagy egy modell futtatása

```bash
python -m unittest discover -s tests -p "test_acme_driver.py"
python tests/e2e_smoke.py --quick --headless --models "Acme P1 smart plug"
python tests/e2e_devtool.py --headless --drivers acme --only live
python -m tools.new_driver check acme
```

A gyökérből a `python -m unittest test_x` nem találja a modulokat: használd a `discover -s tests -p ...` alakot,
vagy állítsd be a `PYTHONPATH=tests`-et.

## Ami magától lefut egy meghajtón

| Teszt | Mit ellenőriz |
|---|---|
| `test_driver_rules.py` | a katalógus csak bővül; minden meghajtónál: a szövegek (`name`, `errors.unreachable`), ugyanazok a hibakódok mindkét nyelven, nincs magyar szöveg az angol fájlokban és a kódban, van `difficulty`; a saját mockjáról olvassa az állapotát, ott nem indít szálat, és nem importál külső csomagot a modul szintjén; a mock-kapcsolatnak megvannak a valódi metódusai; a diagnosztikában nincs titok |
| `test_devtool.py` | a Dev Tool Ellenőrzése a repó minden meghajtóján átmegy; a szerkesztő JSON-sémái naprakészek |
| `test_contributed_drivers.py` | egy a beépített listán kívüli mappát megtalál, betölt, cím alapján felvesz, vezérel és szimulál |
| `test_simulated_devices.py` | minden meghajtó szimulált eszközként kínálva, a modelljeivel |
| `test_pairing.py` | a meghajtómappa eljut a vezérlőkre |
| `test_e2e_coverage.py` | minden models.json minden modelljének van bejegyzése a `tests/e2e_smoke.py` `MOCK_DEVICES`-ában |
| `test_status_table.py` | a `docs/driver-status.md` az, amit a `status_table.py` készít, és minden meghajtónak van része a funkciólistában |

A saját `tests/test_<id>_driver.py`-d a protokollt, a valódi kapcsolatot (a mock köré tett helyi szerver ellen) és
a meghajtót fedi le minden modellen.

## Az e2e tesztek

- A `tests/e2e_smoke.py` saját Perecix Home-ot indít (`tests/e2e_stack.py`: saját mappa és portok, egy teszt-admin,
  csak szimulált vezérlők), és a végén leállítja. A `--url http://127.0.0.1:8795/` helyette a futó dev-stacked ellen
  futtatja. Ehhez kell a `GEORGE_HOME_USER` és a `GEORGE_HOME_PASSWORD`.
- Minden `MOCK_DEVICES`-bejegyzést **a felületről** vesz fel szimulált eszközként, és az ellenőrző függvénye minden
  fő funkciót egyszer kipróbál. A felület angolul fut, ezért a vezérlőket az angol feliratukkal keresd.
- A `--keep` megtartja a stack mappáját (a naplóit) egy pillantásra; a `--slow 400` `--headless` nélkül lassítva
  mutatja.
- **A szimulált hálózat** (`--models "Simulated network"` a gyors smoke-ban): minden `SIMNET_DEVICES`-bejegyzést az
  eszközfelvétel ablakából a szimulált hálózatra tesz; az eszköz megjelenik a „Most látható” listában a „Szimulált”
  jelzéssel és a nehézségével, és a meghajtója saját párosításával kerül fel, a bejegyzés utolsó mezője szerint: `key`
  (a helyi kulcs, amit mutat), `key35` (ugyanez a valódi helyi kapcsolaton, 3.5-ös protokollal), `cloud` (a kulcs a
  szimulált Tuya-felhőből), `password` (először elutasítja, aztán az eszköz jelszava), `button` (elutasítja, amíg a
  bridge gombját meg nem nyomják), `code` (a kód a TV „képernyőjén”), `account` (először elutasítja, aztán a
  manifestben megnevezett fiók, vagy csak egy kulcs). A végén mindet törli. Egy új fajta párosítású meghajtó felvesz
  egy bejegyzést, és egy ágat, ha egyik sem illik rá.
- **Az asszisztens és a saját AI** (`--models "Assistant and AI"` a gyors smoke-ban; a teljes futásban mindig): a
  szimulált aljzaton az asszisztens ablaka (becenév a felületen, begépelt parancsok, javaslat, „erre gondoltál”, link
  az eszközre, telefon), az admin AI-hozzáférés lapja, és csak a saját eldobható környezetben (kétlépcsős belépést
  kapcsol be) egy AI-token jóváhagyó kártyája és a Saját AI varázsló egy szimulált MCP-kéréssel.
- **A saját AI telefonon** (`--models "Own AI on the phone"` a gyors smoke-ban; a teljes futásban mindig): a varázsló
  telefonos útjai (kikapcsolt távoli elérés: miért kell; bekapcsolt, az oldalnak válaszolva: a cím és a lépések), és
  egy app belépése (OAuth) helyi visszatérési címmel: az engedélyező oldal, a kód, a tokenek, egy MCP-kérés, a
  kapcsolat a listában a telefonosként.
- **Hangszatellitek** (`--models "Voice satellite"` a gyors smoke-ban; a teljes futásban mindig): két szimulált szatellit
  kerül fel az oldalon, az egyik mellett elhangzik egy mondat, és csak az felel, a saját szobájáról; némítás, megszakadó
  kapcsolat, törlés.
- **Az asszisztens hangja** (`--models "Assistant's voice"` a gyors smoke-ban; a teljes futásban mindig): a böngésző
  beszédét szimulálva a felhős felismerés engedélye, egy kimondott parancs végrehajtva és jelölve, egy bizonytalan a
  szövegdobozba tippekkel, egy válasz felolvasva, a hangválasztó.
- **A saját AI a chatben** (`--models "AI in the chat"` a gyors smoke-ban; a teljes futásban mindig): az asszisztens
  „AI” gombja egy szimulált helyi modellel beállítva (OpenAI-kompatibilis szerver a tesztben), a kapcsolat
  ellenőrzése, mindkét mód és a jelölésük, az AI művelete az AI-szabályok szerint, a Claude app lépése a chatben.
- A `tests/e2e_devtool.py` elindítja a Dev Tool fejlesztői szerverét (`npm run dev:devtool`, 5180-as port), ha nem
  fut. A böngésző Pythonjának első betöltése néhány percig is tarthat.

## Lassú modulok

A `tests/quick.py` `SLOW` listája azokat az egységteszt-modulokat sorolja fel, amelyek kimaradnak a gyorstesztből
(szervert indítanak, vagy időtúllépésre várnak). Ha a modulod 30 s fölé lassítja a gyorstesztet, tedd oda, és a
területén dolgozva a `--also`-val futtasd.

## Szabályok a tesztekhez

- Automatikus teszt soha nem használ valódi eszközt. A mockot használd, vagy egy helyi szervert a mock körül a
  127.0.0.1-en.
- Fixture-ben és tesztben nincs valódi kulcs, IP- vagy MAC-cím, sorozatszám vagy e-mail-cím. Kitalált értékeket
  használj (`192.0.2.x`, `AA:BB:CC:00:00:01`, `@example.com`).
- Egy teszt maga után takarít: ideiglenes mappák, szálak, szerverek.
