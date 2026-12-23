# Bővítmények

[English version](plugins.md)

A bővítmény egy nagyobb rész, ami nem minden otthonnak kell: egy külső program (a GitHub Copilot futtatókörnyezete),
egy modell, Python-csomagok, egy adatfájl, egy mod. Nincs benne minden vezérlő frissítésében. Egy admin kapcsolja be
az **Admin → Bővítmények** alatt, és a Perecix Home a saját frissítési csatornáján küldi el azokra a vezérlőkre, ahol
kell. Egy bővítmény futás közben soha nem tölt le semmit az eredeti forrásból, és magát sem frissíti: a verziója a
Perecix Home kiadásáé.

A kód: `controller/plugins.py` (a szabvány, az ellenőrző, egy vezérlő tára), `server/plugins.py` (melyik bővítmény
hova kerül, be- és kikapcsolás, a csomagok), `server/routes/plugins.py` (az admin API),
`devtool/python/build_plugins.py` (a csomagok), `central/src/components/PluginsPanel.tsx` (az oldal).

## A definíció

A `plugins/<id>/` tartalma:

| Fájl | Mi ez |
|---|---|
| `plugin.json` | a definíció (lent) |
| `strings.hu.json` | a magyar szövegei: `name`, `description` és `settings` (beállításonként egy felirat) |
| a licencfájl | a `licence.file` által megnevezett szöveg (pl. `LICENSE.md`) |
| `packages.json` | az építés készíti: gépfajtánként a csomag SHA-256-ja és mérete (ne szerkeszd) |
| egyéb fájlok | amit egy `{"file": …}` forrás megnevez |

`plugin.json`:

| Mező | Értékek |
|---|---|
| `id`, `name`, `description`, `version` | az azonosító (kisbetű, `-`), az angol név és leírás, egy egész szám |
| `kind` | a `program`, `python`, `data`, `mod` listája |
| `provides` | mit ad hozzá: `ai_provider`, `driver`, `voice`, `speech`, `tts`, `test` |
| `criticality` | `essential` (minden vezérlőre; amelyikről hiányzik, az nem veszi át a központ szerepét, amíg egy másikon mind megvan) vagy `optional` |
| `runs_on` | `central`, `where_needed` (olyan vezérlő, amelyen a `provides.driver` egyik meghajtójának eszköze van) vagy `every_controller` |
| `stage` | `stable`, `experimental`, `deprecated` (már nem kapcsolható be) |
| `access` | mit tehet: `internet`, `local_network`, `files`, `runs_program`, `own_code` |
| `licence` | `{name, file, accept}`: `accept: true` esetén az első telepítéskor egy admin elfogadja |
| `requires` | `os` (`{"darwin": ">=14"}`), `machine`, `app` (Perecix Home verzió), `plugins` (`{"other": "*"}`), `resources` (`memory_gb`, `disk_gb`), `hardware`, `network` (`internet`) |
| `conflicts` | bővítmények, amelyekkel nem lehet együtt bekapcsolva |
| `settings` | `{kulcs: {type, default, label, …}}`; típusok: `string`, `boolean`, `integer`, `number` (`min`, `max`), `enum` (`values`) |
| `sources` | gépfajtánként (`macos-arm64`, `macos-x64`, `linux-arm64`, `linux-x64`, `windows-x64`) vagy `any`: `{"file": …}` a mappából, vagy `{"url", "sha256", "extract": "tar"/"zip", "strip", "into"}` |
| `python` | rögzített csomagok (`név==verzió`), gépfajtánként wheelként a `site-packages/` alá telepítve |
| `size` | `download_mb`, `installed_mb` (az oldalon látszik) |

Egy `python` bővítményhez a vezérlők Pythonja kell (`controller/plugins.py` `PYTHON`); egy más Pythonú vezérlő az
okot kapja helyette. Az ellenőrző (`controller/plugins.check`, minden bővítményen futtatja a `tests/test_plugins.py`)
megmondja, mi a hiba egy definícióban.

Egy program licence tilthatja a módosítását: ilyenkor az archívuma úgy kerül a csomagba, ahogy kiadták (a Copilot
futtatókörnyezete így), és az azt használó kód csomagolja ki a gépen.

## A csomagok építése

```
.venv/bin/python devtool/python/build_plugins.py copilot                      minden gépfajtára, amelyre van forrása
.venv/bin/python devtool/python/build_plugins.py copilot --platform macos-arm64
```

Az építés minden forrást a rögzített címéről tölt le, és elutasítja, ha más az SHA-256-ja (letöltéshez előbb a
tulajdonos igene kell), a célgépre telepíti a rögzített Python-csomagokat, és megírja a
`dist/<platform>/plugins/<id>-<sha16>.tar.gz` fájlt és a `plugins/<id>/packages.json`-t. Ugyanabból ugyanazok a
bájtok lesznek. Egy kiadás csomagjai a projekt kiadási helyére kerülnek (GitHub Releases, `plugins` címke); a
központ, amelyikről egy hiányzik, onnan tölti le, és a hash-ét a `packages.json`-hoz méri.

## Hogyan jut el egy bővítmény a vezérlőre

1. Egy admin bekapcsolja (a szükséges bővítményekkel és azok licencével). A központ a `plugin_state` táblában tartja.
2. Minden heartbeattel a vezérlő elmondja az adatait (operációs rendszer, gép, Python, memória) és a telepített
   bővítményeit (`system.plugins`). Csak az a vezérlő kap bővítmény-üzenetet, amelyik ezt elmondja: egy régebbi
   bontaná a kapcsolatot egy ismeretlen üzenetre.
3. A központ vezérlőnként tervez: telepíteni, megtartani, eltávolítani, itt nem kell, vagy nem lehet (az okokkal).
   Felkínálja a csomagot (`plugin_offer`), a vezérlő 512 KB-os darabokban kéri (`plugin_chunk_request`,
   `plugin_chunk`), ellenőrzi az SHA-256-ját (és ha már [aláírtak a kiadások](releases.hu.md), azt is, hogy a saját kiadása felsorolja), kicsomagolja a `<data>/plugins/<node>/<id>/<sha16>/` alá, és azonnal
   átáll rá. A kikapcsolt bővítmény lekerül (`plugin_remove`).
4. A bővítményt használó kód a `controller.plugins.Store(folder).path(id)` hívással találja meg a mappáját, és az
   `activate_python(path)` teszi importálhatóvá a Python-csomagjait.

Ha egy bekapcsolt, a központon futó bővítmény (még) nincs ott, azt minden oldalon egy sáv mondja meg.

## KÉSZ-lista

- [ ] A `plugin.json` átmegy az ellenőrzőn; a `strings.hu.json`-ban ott a név, a leírás és minden beállítás felirata.
- [ ] A licence a mappában van; `accept: true`, ahol a licenc beleegyezést kér; a közlemények (`NOTICE.md`) megnevezik.
- [ ] Minden forrás és Python-csomag rögzítve; a `packages.json` megépítve a támogatott gépfajtákra.
- [ ] Az azt használó kód megmondja (mindkét nyelven), ha ki van kapcsolva vagy úton van, és nélküle sem hibázik.
- [ ] A tesztjei kihagyódnak, nem buknak el, ahol nincs telepítve.
- [ ] Valódi vezérlőn kipróbálva: bekapcsolva, felkerült, használva, kikapcsolva és lekerült.
