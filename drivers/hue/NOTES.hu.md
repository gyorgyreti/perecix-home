# Philips Hue – összevető jegyzet

[English version](NOTES.md)

## Források

1. **Gyártó:** a Hue fejlesztői oldalán (developers.meethue.com, regisztrációval) leírt CLIP v2 API: HTTPS a bridge-en, `hue-application-key` fejléc, erőforrások a `/clip/v2/resource/<típus>` alatt, változások a `/eventstream/clip/v2` SSE-folyamon. A párosítás a régi v1-es `POST /api` (`devicetype`, `generateclientkey`), a bridge gombjának megnyomása után 30 másodpercig.
2. **Home Assistant `hue` + `aiohue`:** v2-es bridge-nél a CLIP v2-t és az eseményfolyamot használja (push), a lámpák a `light` erőforrások; a színt xy-ban küldi, a színhőmérsékletet mirekben. Csak olvastuk.
2b. **HA a v2-es erőforrásokat így képezi le:** light (effektek, flash = identify / breathe, transition =
   `dynamics.duration`), grouped_light (szobák, zónák), scene és smart_scene (scene entitások, `dynamic` előhívás),
   binary_sensor (motion, contact, tamper, entertainment aktív, Zigbee), sensor (temperature, light_level, battery),
   switch (az érzékelők `enabled`-je, a behavior_instance-ek), event (button, relative_rotary). Mi ugyanezt adjuk
   (csak olvasva, a protokoll megértéséhez).
3. **openHAB `hue` binding:** API v2-es módja ugyanígy SSE-t használ; tőle a „kapcsolat megszakadt → mindent újraolvas” mintát vettük.
4. **diyHue:** a bridge-emuláció válaszainak alakjához (a mock ellenőrzéséhez).

## Döntések

- **Egy bridge = egy eszköz, a lámpák csatornák.** A csatorna száma a lámpa v1-es azonosítója (`id_v1: "/lights/3"` → 3), ami a bridge-en állandó; a v2-es UUID nem szám, a csatornamodell pedig számot vár. A „Csatornák külön csempén” kapcsolóval minden lámpa saját csempét kaphat.
- **Színmódok a lámpa erőforrásából:** `color` → `rgb` (és `color_temp`, ha `color_temperature` is van), csak `color_temperature` → `color_temp`, csak `dimming` → `brightness`, különben `onoff`.
- **Szín:** a katalógus `#rrggbb`-t vár; xy ↔ sRGB átváltás (D65), a fényerő külön tulajdonság. A gamut-korrekciót a bridge maga elvégzi (a kért xy-t a lámpa gamutjára vágja).
- **Színhőmérséklet:** kelvin ↔ mirek (10⁶ / K), a lámpa `mirek_schema` határai közé szorítva. Hogy éppen melyik mód aktív: a `mirek_valid` dönt (színbeállítás után hamis), és amit innen utoljára állítottunk.
- **Push:** az eseményfolyam minden változást hoz (a Hue appét és a fali kapcsolóét is). Ha a folyam elhallgat (90 s) vagy megszakad, újracsatlakozik, és mindent újraolvas.
- **Az alkalmazáskulcs** a vezérlő eszközrekordjában van (`key`), a böngészőbe és a diagnosztikába nem kerül.

- **Minden erőforrás egy kéréssel** (`GET /clip/v2/resource`), az eseményfolyam ugyanabba a táblába fut (id szerint).
- **Csatornák:** lámpa = v1-es száma; szoba/zóna = 1000 + v1-es csoportszáma; érzékelő, kapcsoló = 2000 + a
  legkisebb v1-es érzékelőszáma (a v1 számot nem kapó eszköz, pl. Secure nyitásérzékelő: 3001–4000, az
  azonosítójából, ütközéskor a következő szabad); maga a bridge = 3000. A cím (Address) legfeljebb 4096 csatornát és
  1024 példányt enged, a központ egy eszközt legfeljebb 512 csatornával (korábban 16: egy nagyobb Hue rendszer
  ezen elbukott volna).
- **Jelenetek:** szobánként egy „Jelenet” lista (`enum` + `titles`): értéke a jelenet id-je (stabil),
  `<id>:dynamic` a dinamikus előhívás (`recall.action = dynamic_palette`, ha a jelenetnek van palettája), az okos
  jelenet id-je (`smart_scene` `recall.action = activate`). HA ugyanezt scene entitásokkal adja.
- **Gombok:** gombonként `event` (példány = `control_id`, címkéje „Button n”), a Tap dial tekerője a 10. példány.
  A két olvasás közti nyomásokat a kapcsolat számolja (`_count`, `_at`), hogy egy se vesszen el.
- **Szobák állapota:** be/ki és fényerő a `grouped_light`-ból; a szín és színhőmérséklet az első világító, azt
  tudó tagból (a bridge a csoport színét nem adja vissza).
- **Effektek:** `effects_v2` (sebességgel), ha nincs, a régi `effects`; a napfelkelte/naplemente a
  `timed_effects` (30 perc). Az azonosítás `identify`, a hosszú villogás `alert: breathe`.

## Furcsaságok

- A bridge tanúsítványát a Signify saját CA-ja írja alá (CN = bridge id); a CA-t nem szállítjuk, ezért a tanúsítványt nem ellenőrizzük, a kulcs az azonosítás.
- A Hue Bridge v1 (kerek, BSB001) a CLIP v2-t nem tudja; azt nem támogatjuk (`modelid` BSB002 = a négyzetes v2).
- A bridge másodpercenként kb. 10 lámpaparancsot visel el; a húzott szín/fényerő (élő érték) ezért „a legújabb nyer” elven megy.

## Nyitott kérdések

- **Vakon készült (`draft`):** valódi bridge-en még nem futott. Ellenőrizendő: az SSE-folyam keep-alive-ja, a `mirek_valid` viselkedése színváltásnál, a gombnyomás utáni időablak.
- **A V1 (kerek) bridge** nincs: más API (v1, lekérdezés), 2020 óta nem frissül.
- **Az „Átmenet”** a driver memóriájában van (a vezérlő újraindulásával 0 lesz); HA-ban is parancsonkénti paraméter.

## Képességfelmérés (2026-12-09)

Mérce: a HA `hue` integrációjának v2 része (dev ág, 2026-12-09: sensor, binary_sensor, select, light, hue_event,
services.yaml; protokoll-ismeretként). Egy modell (Hue bridge v2 a lámpáival, érzékelőivel, gombjaival). Valódi
eszközt nem kapcsoltunk; a sorok a `docs/devices-and-features.hu.md` Hue részében.

| Terület (HA v2) | Nálunk | Sor |
|---|---|---|
| light: be/ki, fényerő, XY szín, színhőmérséklet a mirek-tartományban, átmenet, flash (identify / breathe), effektek és időzített effektek | Igen | HUE-03, 04, 06–08 |
| gradiens lámpa pontonkénti színe (HA: rejtett `Segment n` lámpák, csak szín és átmenet) | Igen (pontonként egy csatorna, `GRADIENT_BASE` 5000 + lámpa·10 + pont; a PUT a teljes `gradient.points` listát küldi, a többi pont színe marad; a `gradient.mode` beállítás) | HUE-21 |
| szobák, zónák (grouped light) | Igen | HUE-10 |
| select „aktív jelenet” szobánként és zónánként, okos jelenetek | Igen | HUE-11 |
| `hue.activate_scene`: `transition`, `dynamic` | Igen | HUE-06, 11 |
| `hue.activate_scene`: `scene_customization` (`speed` 0–100, `brightness` 1–255) | Igen (a szoba két beállítása; a recall `dimming.brightness`-szel, dinamikus jelenetnél előtte a jelenet `speed` PUT-ja) | HUE-24 |
| motion, camera_motion, temperature, light_level, contact, tamper | Igen | HUE-12–14 |
| grouped_motion, grouped_light_level (szobánként / zónánként, ha egynél több érzékelő van) | Igen (a szoba / zóna csatornáján `sensor:motion` és `sensor:illuminance`) | HUE-22 |
| security_area_motion / convenience_area_motion (MotionAware: mozgás a lámpákból) | Igen (`AREA_BASE` 4001+ területenként; 1. a hétköznapi, 2. a biztonsági mozgás; leállított terület: nincs érték) | HUE-23 |
| hue_event: gombok (`button_report`), relative_rotary | Igen | HUE-15 |
| device_power (elem, `battery_state`) | Igen | HUE-16 |
| zigbee_connectivity: connected / disconnected / connectivity_issue / unidirectional_incoming | Igen (a bináris mellett „Zigbee link” enum a négy állapottal) | HUE-25 |
| entertainment_configuration (fut-e) | Igen | HUE-18 |
| opció: „Ignore connectivity status” kiválasztott eszközökre | Igen, felépítésből (a Zigbee-állapot csak diagnosztika; az eszköz elérhetősége a bridge-é) | HUE-26 |
| behavior_instance (a Hue automatizmusai be/ki), firmware | Igen (a HA forrásában ma nem láttuk, régebbi változatból) | HUE-19 |
| V1 bridge (lekérdezéses) | Nem | HUE-20 |
