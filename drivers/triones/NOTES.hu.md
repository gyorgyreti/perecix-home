# Triones – összevető jegyzet

[English version](NOTES.md)

## Források

1. **Gyártó:** nincs nyilvános leírás. A protokoll a HappyLighting app forgalmából és nyílt leírásokból ismert (lásd a `protocol.py` fejlécét).
2. **Home Assistant `led_ble`** (`reference/home-assistant/homeassistant/components/led_ble`). Csak ötletként használtuk, a kódját nem vettük át.
   - A felfedezés a BLE `local_name` alapján működik. A Triones mellett ugyanez az integráció kezeli a `LEDnet*`, `BLE-LED*`, `LEDBLE*`, `LEDBlue*`, `Dream~*`, `QHM-*`, `AP-*`, `LD-0003` és `Trick-*` nevű eszközöket is. Ezek egy része más bájtokat beszél, ezért nálunk csak a `Triones*`, `LEDBlue*` és `LEDBLE*` szerepel.
   - Színmódok: `RGB` és `WHITE`. A külön fehér csatornát (`56 00 00 00 WW 0F AA`) nálunk a `protocol.white_command` már ismeri, de képességként még nincs kint. Ha jön egy RGBW-szalag, `rgbw` színmód lesz belőle.
   - Az effektek sebessége náluk alapból 50, ugyanúgy, mint nálunk.

## Furcsaságok

- **Az RGB módnak nincs saját fényereje.** A fényerő a lekicsinyített szín. A meghajtó ezért a teljes színt és a fényerőt külön tartja meg: ha a lekicsinyített színből számolná vissza őket, minden körben kerekítési eltérés keletkezne.
- **Egyes változatok nem válaszolnak az állapotkérésre** (`EF 01 77`). Ilyenkor a képesség `assumed` lesz. A mock ezt az `answers_status=False` beállítással tudja utánozni.
- **Egyszerre csak egy kapcsolatot enged.** Ha a telefonos app nyitva van, a vezérlő nem tud csatlakozni (`unreachable`).
- **Két karakterisztika-változat létezik:** FFD9/FFD4 és FFE9/FFE4. Hogy melyik az adott eszközé, csatlakozás után derül ki.

## Nyitott kérdések

- A `fixtures/status.json` válaszai most a valódi válasz formátumában készültek. Ezeket a Mac-en rögzített valódi válaszokra kell cserélni.
- Zene és mikrofon mód a mi protokollunkban még nincs.

## Képességfelmérés (2026-12-09)

Mérce: a HA `led_ble` integrációja (light entitás: RGB és fehér színmód, fényerő, effektek a könyvtár listájából, a
Dream-család számozott effektjei; felfedezés a BLE-névből; a kapcsolat a gép saját Bluetooth-áról vagy egy ESPHome
Bluetooth-proxyn át). 10 névcsalád-modell, a protokoll közös. Valódi eszköz: a 0x15-ös modell (Mac vezérlő).

| Terület (HA) | Modellek | Nálunk | Sor |
|---|---|---|---|
| felfedezés a `local_name` alapján, felvétel | mind | Igen | LEDBLE-01, 02 |
| GATT-változatok | mind | Igen | LEDBLE-03 |
| be/ki, RGB, fényerő, fehér mód | mind | Igen | LEDBLE-04–07 |
| effektek (20 beépített; Dream: 255) | mind; Dream | Igen | LEDBLE-08, 09 |
| állapot olvasása, frissítés, elérhetetlenség, modell és firmware | mind | Igen | LEDBLE-10–13 |
| kapcsolat egy távoli Bluetooth-proxyn át (a HA-ban ESPHome proxy) | mind | Igen (2026-12-10, szimuláltan: `drivers/esphome_proxy`; a `Controller` a proxyn át kapcsolódik, ha egy proxy hallja a szalagot) | LEDBLE-14 |

A HA-n túl : zene és mikrofon mód, effektsebesség a felületen (a HA-ban fix 50).
