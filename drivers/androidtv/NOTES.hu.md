# Android TV – összevető jegyzet

[English version](NOTES.md)

## Források

1. **Gyártó (Google):** a távirányító-protokoll (v2) nincs hivatalosan dokumentálva. A Cast-protokoll szerkezete ismert, a Google TV-k az mDNS-hirdetésükben mindkettőt jelzik.
2. **Home Assistant `androidtv_remote`** (a HA a külső `androidtvremote2` könyvtárra épít). Csak ötlet, a kódot nem vettük át.
   - Ugyanez a három lépés: felfedezés mDNS-szel, párosítás kóddal a 6467-es porton, majd tartós távirányító-kapcsolat a 6466-oson.
   - Az alkalmazásokat náluk is linkkel indítják (deep link / `market://launch`).
3. **A korábbi saját mérések** a KIVI TV-n: a bekapcsolás egy váltógomb, a hangerő a Casten át pontosan állítható, a készenléti állapotot a Cast mondja meg.

## Furcsaságok

- **A bekapcsolás váltógomb.** Ezért a meghajtó csak akkor küldi, ha a kért állapot eltér a mostanitól. Ha a távirányító-kapcsolat nem él, a TV a Casten át ébreszthető: egy app elindítása felébreszti.
- **A virtuális hálózati adapterek elnyelik az mDNS-t** (a PC-n a 192.168.144.1 és a 192.168.130.1). Ezért a keresés minden LAN-címen külön kérdez.
- **A párosítási kódban elírás esetén a kapcsolat nyitva marad**, így a kód újra beírható.
- **Ha a TV elfelejti a tanúsítványt** (gyári visszaállítás), a hiba `not_paired`, és újra kell párosítani.

## Nyitott kérdések

- A `fixtures/remote.json` üzenetei a valódi formátumban készültek, de az értékeik kitaláltak. Ezeket a KIVI TV-ről rögzített üzenetekre kell cserélni.
- Bemenetváltás (HDMI 1–3) és csatornaváltás képességként még nincs kint. Gombként már elérhetők.

## A távirányító-protokoll további részei (2026-11-29, a HA `androidtv_remote` és az androidtvremote2 alapján)

Protokoll-ismeret, kódmásolás nélkül. RemoteMessage mezők: 1 configure, 2 set_active, 3 error, 8 ping_request,
9 ping_response, 10 key_inject, 20 ime_key_inject, 21 ime_batch_edit, 22 ime_show_request, 30–32 voice, 40 start,
50 set_volume_level, 51 adjust_volume_level, 90 app_link_launch_request.

- **Gomb, hosszú nyomás:** key_inject {1 key_code, 2 direction}; direction: 1 START_LONG (lenyomás), 2 END_LONG
  (felengedés), 3 SHORT. Hosszú nyomás = START_LONG, várakozás, END_LONG.
- **Szövegbevitel:** ime_batch_edit {1 ime_counter, 2 field_counter, 3 edit_info [{1 insert = 1, 2 {1 start, 2 end,
  3 value}}]}, start = end = a szöveg hossza. A számlálók a TV üzeneteiből: ime_key_inject {1 app_info {1 counter,
  12 app_package}, 2 text_field_status {1 counter_field, 2 value…}} adja az ime_counter-t és a field_counter-t;
  ime_show_request {2 text_field_status {1 counter_field}} a field_counter-t; az ime_batch_edit a TV-től tartalékként.
  A jelenlegi alkalmazás is az ime_key_inject app_package-éből jön (IME funkcióbit kell: 4).
- **Alkalmazás / link:** app_link_launch_request {1 app_link}: URL-sémával (https://, plex://…) változatlanul, csak
  csomagnévvel `market://launch?id=<csomag>`.
- **Csatorna:** a számjegyek egyenként (KEYCODE_0–9), 0,1 s szünettel; Enter nélkül.
- **Gombkódok:** a teljes Android KEYCODE lista (0–304), pl. ASSIST 219, SETTINGS 176, SEARCH 84, INFO 165,
  GUIDE 172, CAPTIONS 175, TV_INPUT 178, PROG_RED…BLUE 183–186, MEDIA_PLAY_PAUSE 85, NEXT 87, PREVIOUS 88,
  MEDIA_AUDIO_TRACK 222, LAST_CHANNEL 229, ALL_APPS 284, F1–F12 131–142, 0–9 = 7–16.
- **Funkcióbitek:** PING 1, KEY 2, IME 4, VOICE 8, POWER 32, VOLUME 64, APP_LINK 512.
- **HA alkalmazáslista:** csomagnév → név és ikon (opciókban), a felületen tallózható listaként.

## Képességfelmérés (2026-12-09)

Mérce: a HA `androidtv_remote` integrációja (media_player, remote, a párosítás, az alkalmazáslista opció) és mellette
a régebbi, ADB-s `androidtv` integráció (más protokoll). Egy modell van (Android TV / Google TV). Valódi eszközt nem
kapcsoltunk; a sorok azonosítói a `docs/devices-and-features.hu.md` Android TV részében vannak.

| Terület (HA) | Nálunk | Sor |
|---|---|---|
| zeroconf felfedezés, párosítás kóddal | Igen | ATV-01, 02 |
| media_player: be/ki, hangerő (szint, lépés), némítás, az aktuális app | Igen | ATV-03–05 |
| play_media: app, URL, csatorna | Igen | ATV-06–08 |
| remote.send_command: gombok, `hold_secs` (hosszú nyomás) | Igen | ATV-09, 10, 13 |
| remote.send_command: `num_repeats`, `delay_secs` (ismétlés) | Igen (`media.repeat`: key, times 1–50, delay 0–10 mp; az első nyomás azonnal, a többi saját szálon, legfeljebb 60 mp; a HA a késleltetést minden parancs után várja, nálunk a nyomások között) | ATV-18 |
| szövegbevitel (IME) | Igen | ATV-11 |
| alkalmazáslista névvel és ikonnal (opciók, médiatallózó) | Igen | ATV-12 |
| eszközadatok a TV-től (gyártó, típus, szoftververzió; a configure válaszából) | Igen (RemoteDeviceInfo: 1 model, 2 vendor, 6 app_version, ahogy az androidtvremote2 olvassa; a HA csak a gyártót és a típust használja; nálunk három diagnosztikai szöveg, a „version” a távirányító-szolgáltatásé, nem a TV rendszeréé) | ATV-17 |
| reauth: a TV elfelejtette a vezérlőt → újrapárosítás ugyanazon az eszközön | Igen (a beállítások `tv_pair_start` / `tv_pair` művelete; a HA a meglévő bejegyzést frissíti, nálunk új tanúsítvány készül, a régi Remote leáll, az új indul) | ATV-19 |
| lejátszás vezérlése | Igen | ATV-16 |
| ADB-s integráció: képernyőkép, ADB-parancsok, pontosabb állapot (lejátszik / szünet / tétlen), forráslista | **Nem** (más protokoll; a TV-n fejlesztői mód kell) | ATV-20 |
| diagnosztika | Igen (`diagnostics.py`) | – |

Saját ötletek a HA-n túl: ébresztés Casttal (ATV-15, kész); bemenetváltás (HDMI 1–3) képességként, ma gombként
elérhető (lásd „Nyitott kérdések”).
