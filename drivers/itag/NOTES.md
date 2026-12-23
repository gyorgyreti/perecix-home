# iTag key finders (Blow KL01 and clones) – notes

## The device

The Blow KL01 is sold as a Bluetooth 4.0 key finder; Blow's own iTag is the same cheap design sold under dozens of
names ("iTAG", "Smart Tag", Blow KL01). They share one GATT layout:

| Service | Characteristic | What |
|---|---|---|
| FFE0 (vendor) | FFE1, notify | the button: one byte (0x01) per press; only over a live connection |
| 1802 Immediate Alert | 2A06, write without response | 0 silent, 1 mild, 2 high: "beep now" |
| 1803 Link Loss | 2A06, write | the same levels: what the tag does when the link drops |
| 180F Battery | 2A19, read | percent (not on every tag) |

No pairing, no bonding, no key. A connected tag usually stops advertising. Most tags beep loud when the link drops
(their default link-loss level is "high"), so the level is written on every connection, and the tag forgets it.

Still to check on the owner's KL01 (`python -m drivers.itag find`, then `status`): its advertised name (the manifest
lists the usual ones), whether it has 180F, and whether 0x02 or 0x01 makes it beep. The fixture is from the standard
services until then.

## What the others do (protocol knowledge only, no code taken)

| | Home Assistant | ESPHome cookbook | iTag MQTT bridges | phone apps (iTracing) |
|---|---|---|---|---|
| Presence (in range) | `bluetooth_le_tracker` / `private_ble_device` device trackers from adverts | – | yes | yes |
| Button | custom integration (HACS): binary sensor on FFE1 | binary sensor on FFE1 via an ESP32 | MQTT message | camera shutter, find the phone |
| Beep (find it) | custom integration: a switch writing 2A06 | – | MQTT command | yes |
| Link-loss alarm | the custom integration writes 0 now and then to keep it quiet | – | some | a setting |
| Battery | – (some custom ones read 180F) | – | some | yes |
| Signal (RSSI) | the tracker's attribute | – | yes | distance hint |

Home Assistant has no built-in iTag integration: presence comes from the generic Bluetooth trackers, the button and
the beep from a custom integration. Everything there is covered here, in one device:

| Ours | Capability |
|---|---|
| button press, double press (two presses within 0.6 s; the tag sends single presses only) | `event` |
| beep to find it (stopped after 30 s here: some tags never stop by themselves) | `binary` #1, read/write, assumed |
| in range (the link is up) | `binary` #2 |
| beep when carried out of range: no / quiet / loud | `enum`, config |
| battery | `sensor:battery`, diagnostic |
| signal when last found | `sensor:signal`, diagnostic |

Decisions:

- **Out of range is a state, not an error:** the device stays online with "in range" off, so an automation can say
  "keys left behind". Only a machine without Bluetooth makes it offline.
- **The link is kept**, the button needs it. A lost tag is looked for at most every 30 s with a 6 s search, so it
  never holds up the other Bluetooth devices on the shared runner.
- **The link-loss level defaults to "off"** (as Home Assistant's custom integration keeps it quiet): a controller
  restart or a walk to the garden would beep otherwise. The user turns it on as a "don't forget your keys" alarm.
- **Long press**: the tags send nothing different for it, so there is none.

## Quirks seen in the community

- Some clones beep on 0x01 too, some only on 0x02.
- Some disconnect after a few minutes of no traffic; the next status reconnects.
- The phone app holding the tag keeps it from the controller (one central at a time).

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
