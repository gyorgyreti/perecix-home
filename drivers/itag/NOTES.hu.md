# iTag kulcskeresők (Blow KL01 és klónjai) – jegyzet

[English version](NOTES.md)

## Az eszköz

A Blow KL01-et Bluetooth 4.0-s kulcskeresőként árulják; a Blow saját iTagja ugyanaz az olcsó kivitel, amelyet több
tucat néven kapni („iTAG”, „Smart Tag”, Blow KL01). A GATT-felépítésük közös:

| Szolgáltatás | Jellemző | Mire való |
|---|---|---|
| FFE0 (gyártói) | FFE1, notify | a gomb: nyomásonként egy bájt (0x01); csak élő kapcsolaton |
| 1802 Immediate Alert | 2A06, írás válasz nélkül | 0 néma, 1 halk, 2 hangos: „csipogj most” |
| 1803 Link Loss | 2A06, írás | ugyanezek a szintek: mit tegyen, ha a kapcsolat megszakad |
| 180F Battery | 2A19, olvasás | százalék (nem minden iTagen van) |

Nincs párosítás, kötés, kulcs. A kapcsolódott iTag többnyire nem hirdeti magát. A legtöbb hangosan csipog, ha a
kapcsolat megszakad (az alapértelmezett szintje „high”), ezért a szintet minden kapcsolódáskor kiírjuk: az iTag elfelejti.

A tulajdonos KL01-én még ellenőrizendő (`python -m drivers.itag find`, majd `status`): milyen néven hirdeti magát (a
manifest a szokásosakat sorolja fel), van-e rajta 180F, és hogy a 0x02 vagy a 0x01 szólaltatja-e meg. A fixture addig a
szabványos szolgáltatások szerint készült.

## Mit csinálnak mások (csak protokoll-ismeret, kód nincs átvéve)

| | Home Assistant | ESPHome cookbook | iTag–MQTT-hidak | telefonos appok (iTracing) |
|---|---|---|---|---|
| Jelenlét (hatótávon belül) | `bluetooth_le_tracker` / `private_ble_device` követők a hirdetésekből | – | van | van |
| Gomb | közösségi integráció (HACS): bináris érzékelő az FFE1-en | bináris érzékelő az FFE1-en, ESP32-n át | MQTT-üzenet | fényképezőgomb, telefonkeresés |
| Csipogtatás (keresés) | közösségi integráció: a 2A06-ot író kapcsoló | – | MQTT-parancs | van |
| Riasztás a kapcsolat megszakadásakor | a közösségi integráció időnként 0-t ír, hogy csendben maradjon | – | némelyik | beállítás |
| Elem | – (néhány közösségi olvassa a 180F-et) | – | némelyik | van |
| Jelerősség (RSSI) | a követő attribútuma | – | van | távolságjelzés |

A Home Assistantban nincs beépített iTag-integráció: a jelenlét az általános Bluetooth-követőkből jön, a gomb és a
csipogás egy közösségi integrációból. Itt ezek mind megvannak, egy eszközben:

| Nálunk | Képesség |
|---|---|
| gombnyomás, dupla nyomás (két nyomás 0,6 s-on belül; az iTag csak egyes nyomásokat küld) | `event` |
| csipogtatás a megkereséshez (30 s után itt leállítjuk: némelyik magától sosem hagyja abba) | `binary` 1., olvasható/írható, feltételezett |
| hatótávon belül (él a kapcsolat) | `binary` 2. |
| csipogás, ha kiviszik a hatótávból: nem / halkan / hangosan | `enum`, config |
| elem | `sensor:battery`, diagnosztika |
| jelerősség, amikor utoljára megtaláltuk | `sensor:signal`, diagnosztika |

Döntések:

- **A hatótávon kívül állapot, nem hiba:** az eszköz online marad, a „hatótávon belül” kikapcsol, így egy automatizmus
  szólhat, hogy „otthon maradt a kulcs”. Offline csak akkor lesz, ha a gépen nincs Bluetooth.
- **A kapcsolatot fenntartjuk**, a gombhoz kell. Az elveszett iTaget legfeljebb 30 s-onként, 6 s-os kereséssel
  keressük, így a közös futtatón nem tartja fel a többi Bluetooth-eszközt.
- **A kapcsolatvesztés szintje alapból „ki”** (a Home Assistant közösségi integrációja is csendben tartja): különben a
  vezérlő újraindítása vagy egy séta a kertbe is csipogna. A felhasználó „ne hagyd el a kulcsod” riasztásként kapcsolja be.
- **Hosszú nyomás:** az iTag erre nem küld mást, ezért nincs.

## A közösségben látott furcsaságok

- Némelyik klón a 0x01-re is csipog, némelyik csak a 0x02-re.
- Némelyik néhány perc forgalom nélkül bontja a kapcsolatot; a következő állapotlekérdezés újra kapcsolódik.
- Ha a telefonos app fogja az iTaget, a vezérlő nem éri el (egyszerre egy központ).

## Képességfelmérés (2026-12-09)

Beépített HA-integráció nincs; a mérce a HA általános Bluetooth-követői (`bluetooth_le_tracker`, `private_ble_device`),
a közösségi iTag-integráció és az ESPHome együtt (lásd fent). Egy modell (Blow KL01 és klónjai), valódi eszközön még
nincs kipróbálva.

| Terület | Forrás | Nálunk | Sor |
|---|---|---|---|
| felderítés név alapján, felvétel | közösségi, ESPHome | Igen | ITAG-01 |
| gomb: egy és dupla nyomás eseményként | közösségi, ESPHome | Igen | ITAG-02 |
| csipogtatás (Immediate Alert) | közösségi | Igen | ITAG-03 |
| hatótávon belül (jelenlét) | `bluetooth_le_tracker` | Igen | ITAG-04 |
| türelmi idő a „nincs itthon” előtt (`consider_home`, alapból 180 s), hogy egy rövid kapcsolatvesztés ne váltson | `bluetooth_le_tracker` | Igen (1. csatorna `number` config, 0–600 s, 10 s-os lépés, alapból 180; `remember: away_after`; csak az indulás óta már látott, majd elveszett kapcsolat vár; a vég jelzése időzítővel, szál nélkül olvasáskor) | ITAG-08 |
| csipogás, ha kiviszik (Link Loss) | közösségi | Igen | ITAG-05 |
| elem (`180F`), a tracker elem-olvasása | `bluetooth_le_tracker` (`track_battery`), közösségi | Igen | ITAG-06 |
| jelerősség | Bluetooth-integráció | Igen | ITAG-07 |
| `private_ble_device` (változó című telefonok, óra IRK-val) | HA | nem ide tartozik (az iTag címe fix) | – |
