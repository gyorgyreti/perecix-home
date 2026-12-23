# Meghajtók és modellek állapota

Ezt a fájlt a `devtool/python/status_table.py --write` készíti (kézzel ne írd át): a modellek, a tesztek és a
minőségi szintek a repóból, a funkciókból számolt készültség a `docs/eszkozok-es-funkciok.md`-ből; amit csak ember
tud (valódi eszközön kipróbálva, lábjegyzetek, a még nem futott e2e-k), a `docs/meghajtok-allapota.json`-ból. A
`tests/test_status_table.py` elbukik, ha elavult. Mikor kész egy eszköz: a KÉSZ-lista (`docs/driver-standard.md`).

## Oszlopok

- **Készültség:** a funkciólista sorai alapján, kész funkció / összes funkció. A saját ötletek nem számítanak bele
  (nem validált igények). A funkciólista meghajtónként (a porszívónál külön) vezeti a funkciókat, ezért egy meghajtó modelljei
  ugyanazt a számot kapják. A „kész” a funkciólista *Igen*-je.
- **Mock:** a meghajtó `mock.py`-ja ezt a modellt is szimulálja („Szimulált eszköz hozzáadása”).
- **APP e2e:** a `tests/e2e_smoke.py` a felületről szimulált eszközként felveszi és kipróbálja (*még nem futott*:
  megírva, de a helyi alkalmazással még nem futtattuk).
- **DevTool e2e:** a `tests/e2e_devtool.py` a Dev Tool élő előnézetében (`#/local/<id>`) kiválasztja a modellt, és
  egy funkciójára a meghajtó válaszol a mockon (ahol nincs állítható funkció, ott a méréseit mutatja).
- **Jelenet:** *van* – egy jelenet beállítja a fő állapotát (be/ki, fényerő; a klímáét, a hintáét, a kulcskereső
  csipogását), vagy bármely fő beállítását, gombját egy „Beállítás vagy gomb” sorral (pl. redőny pozíciója,
  porszívó indítása); *nincs* – van mit állítani rajta, de jelenetből nem; *nem értelmezhető* –
  nincs rajta mit állítani (érzékelő, gombsor, időjárás-állomás). A modell mockjának csatornáiból számolva
  (`automations.scene_support`).
- **Automatizmus:** *van* – minden állítható funkciója automatizmus-művelet (eszköz- vagy „Egy beállítás vagy gomb”
  művelet), minden eseménye indító, és minden fő mérése, csatornánkénti állapota feltétel lehet (a KÉSZ-lista 4.
  pontja); *nincs* – valami ebből hiányzik (lásd lent: „Ami automatizmusból hiányzik”); *nem értelmezhető* –
  nincs se állítható funkciója, se mérése, se eseménye (`automations.automation_support`).
- **Valós eszközön:** a felületről, valódi vezérlőn, valódi eszközzel kipróbálva (státusz, nem feltétel):
  *igen*, *részben* (egy része), *folyamatban* (a kipróbálás most zajlik), *nem*.
- **Minőség:** a `manifest.json` `quality` szintje (meghajtónként).
- **Hátra van:** ahol a készültség nem 100%, a funkciólista (`docs/eszkozok-es-funkciok.md`) még nem kész sorai
  (azonosító és név: arra lehet hivatkozni). A saját ötletek itt sincsenek.

## Táblázat

| Meghajtó | Modell | Készültség | Mock | APP e2e | DevTool e2e | Jelenet | Automatizmus | Valós eszközön | Minőség | Hátra van |
|---|---|---|---|---|---|---|---|---|---|---|
| androidtv | Android TV / Google TV | 95% | van | van | van | van | van | igen (alapfunkciók; az ATV-06…14 még nem) | silver | ATV-20 ADB-s kapcsolat |
| cast | Google Cast speaker | 78% | van | van | van | van | van | részben (felderítés) | draft | CAST-11 Alkalmazások: YouTube, Plex, BBC, Supla…; CAST-12 Médiatallózás; CAST-14 Vezérlőpult kivetítése; CAST-15 Ismert címek, engedélyezett eszközök |
| cast | Chromecast (TV) | 78% | van | van | van | van | van | nem | draft | CAST-11 Alkalmazások: YouTube, Plex, BBC, Supla…; CAST-12 Médiatallózás; CAST-14 Vezérlőpult kivetítése; CAST-15 Ismert címek, engedélyezett eszközök |
| cast | Nest Hub (display) | 78% | van | van | van | van | van | nem | draft | CAST-11 Alkalmazások: YouTube, Plex, BBC, Supla…; CAST-12 Médiatallózás; CAST-14 Vezérlőpult kivetítése; CAST-15 Ismert címek, engedélyezett eszközök |
| cast | Speaker group | 78% | van | van | van | van | van | nem | draft | CAST-11 Alkalmazások: YouTube, Plex, BBC, Supla…; CAST-12 Médiatallózás; CAST-14 Vezérlőpult kivetítése; CAST-15 Ismert címek, engedélyezett eszközök |
| deye | Deye single-phase hybrid inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| deye | Deye three-phase hybrid inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| deye | Deye string inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| deye | Deye microinverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| ecowitt | Ecowitt gateway (GW1100/GW1200/GW2000/GW3000) | 92% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | ECO-20 Hőérzet, hőindex, szélhűtés; ECO-24 Piezo esőmérő (WS90) |
| esphome_proxy | ESPHome Bluetooth proxy | 64% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak állapotot jelez) | nem értelmezhető (nincs se állítható funkciója, se mérése, se eseménye) | nem | draft | EBP-08 Bluetooth-párosítás (bonding) a proxyn át; EBP-09 Gyorsítótárazott kapcsolat; EBP-10 Az iTag és a mamaRoo a proxyn át; EBP-11 A szkennelés módja |
| fronius | Fronius Gen24 / Tauro inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| fronius | Fronius Gen24 Plus with battery | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| fronius | Fronius Symo / Primo / Galvo / Eco (Datamanager) | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| goodwe | GoodWe ET / EH / BT / BH hybrid inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| goodwe | GoodWe ES / EM / BP hybrid inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| goodwe | GoodWe DT / SDT three-phase inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| goodwe | GoodWe MS / DNS / XS single-phase inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| gree | Gree air conditioner | 100% | van | van | van | van | van | igen (alapfunkciók, felderítés; programok, lamellák még nem) | draft | – |
| huawei | Huawei SUN2000 three-phase inverter with LUNA2000 battery | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| huawei | Huawei SUN2000 single-phase inverter with LUNA2000 battery | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| huawei | Huawei SUN2000 three-phase inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| huawei | Huawei SUN2000 single-phase inverter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| huawei | Huawei EMMA energy manager | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| huawei | Huawei SCharger EV charger | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak állapotot jelez) | van | nem | draft | – |
| hue | Philips Hue Bridge | 96% | van | van | van | van | van | részben (felderítés, párosítás) | draft | HUE-20 V1 bridge |
| itag | iTag key finder | 100% | van | van | van | van | van | részben (Blow KL01: kapcsolat, csipogás; a gomb még nem) | draft | – |
| mamaroo | 4moms mamaRoo | 92% | van | van | van | van | van | részben (felvétel, élő állapot; parancsok parancssorból) | bronze | MAMAROO-14 mamaRoo5 (UPPAbaby) |
| midea | Midea air conditioner | 96% | van | van | van | van | van | nem | draft | MIDEA-24 Többfokozatú légtisztító |
| midea | Midea dehumidifier | 96% | van | van | van | van | van | nem | draft | MIDEA-24 Többfokozatú légtisztító |
| onvif | ONVIF PTZ camera | 100% | van | van | van | van | van | nem | draft | – |
| onvif | ONVIF camera | 100% | van | van | van | van | van | nem | draft | – |
| onvif | ONVIF video doorbell | 100% | van | van | van | van | van | nem | draft | – |
| p1 | DSMR 2.2 / 3 smart meter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| p1 | DSMR 4 smart meter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| p1 | DSMR 5 smart meter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| p1 | Belgian smart meter (Fluvius, DSMR 5B) | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| p1 | Luxembourg Smarty meter (DSMR 5L) | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| p1 | Swedish smart meter (DSMR 5S) | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | draft | – |
| p1 | EasyMeter Q3D | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | draft | – |
| p1 | E.ON Hungary smart meter | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | draft | – |
| p1 | Luxembourg Smarty meter (encrypted) | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | – |
| p1 | Sagemcom T210-D-R (encrypted) | 100% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | draft | – |
| shelly | Shelly Plus 1 | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 1 Gen3 | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus 1PM | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 1PM Gen3 | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus 1PM Mini | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 1PM Mini Gen3 | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus Plug S | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus 2PM | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 2PM Gen3 | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus Wall Dimmer | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Dimmer 0/1-10V PM Gen3 | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus RGBW PM | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro 3EM | 95% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus H&T | 95% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly H&T Gen3 | 95% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus i4 | 95% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak állapotot jelez és gombeseményt ad) | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro 2PM | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro 4PM | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plug S Gen3 | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro 1PM | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus 2PM (cover) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 2PM Gen3 (cover, with slats) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro CB (circuit breaker) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus Smoke | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Wall Display | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly BLU Gateway Gen3 (with BLU devices) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Power Strip 4 Gen4 | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly LED strip controller | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly RGBCCT Bulb Gen3 | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Plus Uni | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Pro EM | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Flood Gen4 | 95% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Presence Gen4 | 95% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | LinkedGo ST802 thermostat (Shelly) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | LinkedGo ST1820 floor thermostat (Shelly) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | EV charger (Powered by Shelly) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Water valve with meter (Powered by Shelly) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Irrigation controller (Powered by Shelly) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly fan | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Cury scent diffuser | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly IR remote | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 2.5 (Gen1) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly 2.5 (Gen1, cover) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly RGBW2 (Gen1) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Gas (Gen1, with valve) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly Door/Window 2 (Gen1) | 95% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly i3 (Gen1) | 95% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak állapotot jelez és gombeseményt ad) | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| shelly | Shelly (Gen2+) | 95% | van | van | van | van | van | nem | draft | SHELLY-19 Bluetooth proxy; SHELLY-26 Kamera, Wall Display |
| tapo | Tapo P100/P105 smart plug | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P110/P115 smart plug (energy monitoring) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P110M/KP125M smart plug (overload protection) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P410M outdoor plug (energy monitoring) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P400M outdoor plug, two sockets (energy monitoring) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo H100 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo H200 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo RV30 Max robot vacuum (mop) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo C210 pan/tilt camera | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo C425 battery camera (siren) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo RV20 Max Plus robot vacuum (self-emptying, mop) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P300 power strip | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo P304M power strip (energy monitoring) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo S500/S505 light switch | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo S500D/S505D dimmer switch | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo L510/L520 dimmable bulb | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo L530/L535 colour bulb | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Tapo L920/L930 light strip | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS100/HS103/HS105/KP105 smart plug | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS110/KP115 smart plug (energy monitoring) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS300 power strip (energy monitoring) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS200/HS210 light switch | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa HS220 dimmer switch | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | Kasa KL125/KL130 colour bulb | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| tapo | TP-Link Tapo / Kasa device (other) | 95% | van | van | van | van | van | nem | draft | TAPO-56 Ventilátor és lámpa fali kapcsoló (Kasa KS240); TAPO-57 Mozgásérzékelős kapcsolók (Kasa ES20M, KS200M/KS220M); TAPO-61 A HA további modelljei |
| triones | Triones RGB LED strip | 100% | van | van | van | van | van | ? ¹ | silver | – |
| triones | LEDBlue RGB LED strip | 100% | van | van | van | van | van | ? ¹ | silver | – |
| triones | LEDBLE RGB LED strip | 100% | van | van | van | van | van | ? ¹ | silver | – |
| triones | BLE-LED RGB LED strip | 100% | van | van | van | van | van | ? ¹ | silver | – |
| triones | LEDnet RGB LED controller | 100% | van | van | van | van | van | ? ¹ | silver | – |
| triones | Dream LED controller | 100% | van | van | van | van | van | ? ¹ | silver | – |
| triones | QHM RGB LED controller | 100% | van | van | van | van | van | ? ¹ | silver | – |
| triones | AP RGB LED controller | 100% | van | van | van | van | van | ? ¹ | silver | – |
| triones | LD-0003 RGB LED controller | 100% | van | van | van | van | van | ? ¹ | silver | – |
| triones | Trick RGB LED controller | 100% | van | van | van | van | van | ? ¹ | silver | – |
| tuya | Tuya Wi-Fi smart plug (type A) | 89% | van | van | van | van | van | ? ² | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | AENO RC2S robot vacuum | 39% | van | van | van | van | van | nem (a helyi kulcs még nincs meg) | bronze | VAC-01 Indítás; VAC-02 Szünet; VAC-03 Leállítás; VAC-04 Vissza a dokkolóba; VAC-05 Helyi (spot) takarítás; VAC-06 Megkeresés; VAC-07 Szívóerő; VAC-08 Állapot; VAC-09 Akkumulátor; VAC-10 Parancs küldése; VAC-11 Szobák / területek takarítása; VAC-12 Térkép; VAC-14 Takarítási mód; VAC-16 Porgyűjtési mód; VAC-19 Hangjelzések némítása; VAC-24 Térkép nullázása; VAC-28 Szobák helyben (DP 15 keretei) |
| tuya | Tuya Wi-Fi light / LED controller | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya solar light | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya Wi-Fi light (older) | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya temperature and humidity sensor | 89% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér és állapotot jelez) | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya door / window sensor | 89% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya motion sensor | 89% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya smoke detector | 89% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | részben (DY-YG400A: csak a felhőn át – helyben nem hirdeti magát –; füst, szabotázs, elem; némítás és önteszt nincs rajta) | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya water leak sensor | 89% | van | van | van | nem értelmezhető (nincs mit kapcsolni rajta, csak mér) | van | igen (ZL-W-SJ-GW: víz és felszáradás helyben, ébredéskor; a Mac vezérlőn, felhő nélkül) | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya curtain / blind motor | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya thermostat | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya radiator valve | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya fan | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya humidifier | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya air conditioner | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya heater | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya dehumidifier | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya air purifier | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya app scenes | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya Wi-Fi wall switch (multi-gang) | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya Wi-Fi power strip (generic) | 89% | van | van | van | van | van | nem | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| tuya | Tuya Wi-Fi smart plug (generic) | 89% | van | van | van | van | van | igen (be/ki, mérés) | bronze | TUYA-23 Betáplált energia, kétcsatornás mérők; TUYA-29 Ventilátor és párásító teljesen; TUYA-30 Porszívó extrái; TUYA-31 A HA többi Tuya-kategóriája |
| xiaomi | Xiaomi Smart Camera C200 | 86% | van | van | van | van | van | nem | bronze | XMC-18 Események; XMC-20 Hang- és fényriasztás [CW100]; XMC-29 A kamera hangja; XMC-31 Két CW100-érték valódi kameráról |
| xiaomi | Xiaomi Mi 360° Camera (1080p) | 86% | van | van | van | van | van | folyamatban (élőkép és hangja, felhős események, felvétel, forgatás, beállítások a felületről) | bronze | XMC-18 Események; XMC-20 Hang- és fényriasztás [CW100]; XMC-29 A kamera hangja; XMC-31 Két CW100-érték valódi kameráról |
| xiaomi | Xiaomi Outdoor Camera CW100 Dual | 86% | van | van | van | van | van | igen (2026-12-10, a felületről: két lencse, fény, éjjellátás, képbeállítások, mozgásérzékelés, SD-mód, hangszóró, sziréna, kézi felvétel, események; a Beszéd és az újraindítás nem) | bronze | XMC-18 Események; XMC-20 Hang- és fényriasztás [CW100]; XMC-29 A kamera hangja; XMC-31 Két CW100-érték valódi kameráról |
| xiaomi | Xiaomi camera (other model) | 86% | van | van | van | van | van | nem | bronze | XMC-18 Események; XMC-20 Hang- és fényriasztás [CW100]; XMC-29 A kamera hangja; XMC-31 Két CW100-érték valódi kameráról |

¹ A tulajdonos szalagja (0x15-ös modell, 6. firmware, Mac vezérlő) a teljes funkciókészlettel jelentkezett, a felületről végigpróbálása folyamatban; nincs feljegyezve, melyik névvel hirdeti magát.  
² Valószínűleg a tulajdonos aljzatainak terméktípusa, nincs feljegyezve.

## Összesítés

| | Modell | Van | Nincs |
|---|---|---|---|
| Mock | 153 | 153 | 0 |
| APP e2e (a felületről felvéve) | 153 | 153 (ebből lefutott: 153) | 0 |
| DevTool e2e | 153 | 153 | 0 |
| Valós eszközön (igen, részben vagy folyamatban) | 153 | 11 | 142 (nem, vagy nincs feljegyezve melyik modell) |

| | Modell | Van | Nincs | Nem értelmezhető |
|---|---|---|---|---|
| Jelenet | 153 | 111 | 0 | 42 |
| Automatizmus | 153 | 152 | 0 | 1 |

## Ami automatizmusból hiányzik

Meghajtónként: mi nem érhető el automatizmusból (`képesség.tulajdonság` vagy `képesség.művelet`: művelet;
„(feltétel)”: mérés vagy állapot, ami nem lehet feltétel; „n:” a csatorna száma), és melyik modellnél.

Nincs hiány.

## Tervezett eszközök (még nincs meghajtójuk)

Minden eszközt követünk ebben a dokumentumban: a tervezetteket is, a támogatási sorrendben (a
`docs/eszkozok-es-funkciok.md` „A következő eszközök” listájából). Amikor egy elkészül, a fenti táblába kerül a
modelljeivel.

| Sorrend | Eszköz | Készültség | Állapot |
|---|---|---|---|
| 1 | Energia: Huawei SmartLogger és SmartGuard (a nagyobb rendszerek adatgyűjtője és back-up doboza) | 0% | tervezett |
| 2 | Samsung és LG TV | 0% | tervezett |
| 3 | Általános MQTT-híd (Zigbee2MQTT, Tasmota) | 0% | tervezett |
| 4 | Roborock / Xiaomi porszívó | 0% | tervezett |
| 5 | WiZ, Yeelight | 0% | tervezett |
| 6 | LG ThinQ, Bosch/Siemens Home Connect | 0% | tervezett |
| 7 | TP-Link Tapo kamerák és csengők | 0% | tervezett |
| 8 | TP-Link KS240 ventilátor-kapcsoló | 0% | tervezett |
| 9 | Midea: más eszközfajták (vízmelegítő, mosógép, szárító, hűtő – a `midea` meghajtó új modelljei) | 0% | tervezett |

## A Dev Tool modellhez nem kötött e2e-je (`tests/e2e_devtool.py`)

| Rész | Teszt |
|---|---|
| Élő előnézet (`#/local`) | a fejléc „Saját gépen” gombja, a meghajtók listája, betöltés a böngésző Pythonjában, a bekötési szabályok |
| Szerkesztő (`#/editor`) | ED-A1…D15: varázsló, saját funkció, Ellenőrzés, űrlap ↔ JSON, Python- és sémahiba, mentés és állapot, mentetlen változás, zip oda-vissza, hibás zip, folytatás, telefon, nyelv |
