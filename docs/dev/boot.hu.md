# Boot-pendrive és Raspberry Pi-kép: a fejlesztői környezet

[English version](boot.md)

A Raspberry Pi-kép egy üres gépre telepíti a Perecix Home-ot. A boot-pendrive szintén telepíti, és átvált egy gépet a
Perecix Home és a Home Assistant között. Itt mindez kipróbálható, virtuális lemezeken és
emulátorban; valódi Raspberry Pi-n még egyik sem volt kipróbálva.

Minden Dockerben fut. Semmi nem ír valódi lemezre, kártyára vagy pendrive-ra: a képek fájlok a `perecix-boot-work`
Docker-kötetben.

## Parancsok

```
python -m tools.boot_env setup     # egyszer: kb. 1,2 GB letöltés
python -m tools.boot_env check     # minden részt kipróbál
```

| Parancs | Mit csinál |
|---|---|
| `setup` | elkészíti a műhely-konténert, letölti a Raspberry Pi-képet és a Home Assistantot (rögzített verzió, ellenőrizve) |
| `image` | elkészíti a Perecix Home képét (`perecix-home.img` a kötetben) a Raspberry Pi képéből; előtte `npm run build` kell |
| `payload` | egy frissítőfájl tartalma: a program, a weboldalak, a Python-csomagok; az `image` is elkészíti ([updates.hu.md](updates.hu.md)) |
| `update` | a képből indított otthon Dockerben frissíti magát, a rossz kiadásról visszaáll, és áramszünet után elindul |
| `update-stick` | ugyanez pendrive-ról, hálózat nélkül, az emulátorban |
| `offline` | a képből hálózat nélkül indítja el az otthont, és elkészíti az első fiókját: internet nem kellhet hozzá |
| `emulate` | elindítja a Perecix Home képét az emulátorban, amíg a weboldala válaszol; `--base`: az érintetlen kép |
| `move` | egy kitalált Perecix Home-ot új Home Assistantba költöztet, szimulált eszközökkel; a `--keep` futva hagyja |
| `take` | a `move` által átköltöztetett otthont a Home Assistant saját mentéséből visszahozza egy, a képből indított otthonba |
| `wifi` | az első csatlakozás kábel nélkül: az emulált Raspberry Pi egy virtuális routerrel és egy virtuális telefonnal |
| `disks` | a boot-pendrive tesztjei kis virtuális lemezeken, kb. egy perc (`tests/test_boot_disks.py`) |
| `drive` | a boot-pendrive munkája virtuális lemezen: PH, a mentése, HA (amely tényleg elindul róla), újra PH, és mindkét mentés visszaállítása |
| `drive-image` | elkészíti a boot-pendrive saját képét (`perecix-drive.img` a kötetben), benne mindkét rendszer képével |
| `drive-starts` | ezt a képet indítja el az emulátorban, a gép lemeze a `drive` virtuális lemeze |
| `ha` | elindítja a próba Home Assistantot a `http://127.0.0.1:18123/` címen; a `--fresh` újra elkészíti az otthonát |
| `ha-stop` | leállítja; az adatai a `perecix-boot-ha` kötetben maradnak |
| `check` | a műhely, a kép partíciói, a Home Assistant és az emulátor, egymás után |
| `shell` | parancssor a műhelyben, a képek a `/work` mappában |

A próba Home Assistant belépése az első indításkor készül, és a `data/boot/ha-login.json` fájlban van (nincs gitben).

## Mappák

| Mappa | Mi van benne |
|---|---|
| `boot/docker/` | a műhely: partíciókezelő eszközök, az emulátor |
| `boot/sample/` | a kitalált otthon: beállítás, egy jelenet, egy egyszerű és egy összetett automatizmus, `seed.py` (szobák, felhasználók); `home.py` a kitalált Perecix Home, `devices.py` a szimulált eszközei, `rules.py` a jelenetei és automatizmusai |
| `boot/image/` | a kép elkészítése: `customise.sh`, a szolgáltatás és a hálózati neve (`perecix.local`); `drive.sh`: a boot-pendrive képe (`perecix-boot.local`) |
| `boot/update/` | a telepített otthon frissítése és a visszaállás ([updates.hu.md](updates.hu.md)) |
| `boot/wifi/` | az első csatlakozás kábel nélkül: `radio.py` (NetworkManager), `setup.py`, az oldala és az oldal kiszolgálója |
| `boot/drive/` | a boot-pendrive: `disk.py` (mi van egy lemezen), `backup.py`, `writing.py` (egy rendszer a lemezre), `switch.py` (a váltás és a naplója), `server.py` és az oldala |
| `boot/migration/` | a `to_ha.py` elkészíti a költözés tervét, a `rules.py` benne a jeleneteket és az automatizmusokat, a `perecix_import/` a Home Assistantban végrehajtja |

## Költözés a Home Assistantba

A Home Assistant saját fájljaiba nem írunk: a formájuk a verzióival változik. A `perecix_import` egy egyszer használatos
integráció, amely egy új Home Assistant beállításai mellé kerül. A Home Assistanttal hozatja létre a szobákat és
állíttatja be az eszközöket, még az első fiók előtt, majd törli magát és az eszközök kulcsait.

Átkerül: az otthon neve, időzónája és nyelve, a szobák, és azok az eszközök, amelyeket a Home Assistant a felhasználója
nélkül is be tud állítani (`WAYS` és `TOGETHER` a `to_ha.py` fájlban), meg azok a jelenetek és automatizmusok, amelyek ott is
ugyanazt jelentik (lásd lejjebb). A többit az okával együtt felsorolja a felhasználónak. A fiókok jelszava nem kerül át.

## Átvétel a Home Assistantból

Az admin odaadja az otthonnak a Home Assistant saját mentését (`POST /api/home-import`, csak az otthoni hálózatról). A
`server/ha_import.py` érkezés közben olvassa ki belőle a nyilvántartásokat, és semmit nem tárol el. A böngésző a szobák
és az eszközök listáját kapja meg, kulcsot soha. Ezután egyenként kéri az eszközöket (`/api/home-import/device`), és a
vezérlő mindegyiket kipróbálja, mielőtt megtartja (`adopt` a `controller/real_adding.py` fájlban, `ADOPTED`: a
meghajtók, amelyekhez tudja).

A szobából címke lesz. Az eszközök után a böngésző a jeleneteket és az automatizmusokat kéri (`/api/home-import/rules`); ha
újra kéri, semmi nem készül el kétszer. A felhasználók nem jönnek át. A titkosított mentést visszautasítja, és megmondja,
hogyan tölthető le feloldva.

Annak az otthonnak, amelyet a boot-pendrive tett egy Home Assistant helyére, nem kell fájl: a pendrive az adatai mellé
teszi a nyilvántartásokat (`ha-home.json`, csak az otthon olvashatja), és a `/api/home-import/waiting` addig ajánlja fel
őket, amíg át nem vette.

## Jelenetek és automatizmusok

Mindegyik vagy egészben megy át, vagy marad, és a felhasználó megtudja, miért. Ha egy feltétel kimaradna, vagy egy második
indító elveszne, mást csinálna, mint addig, ezért semmi nem megy át részben. A megmaradó kis eltérést is kiírja (`notes`).

| | Perecix Home-ból Home Assistantba | Home Assistantból Perecix Home-ba |
|---|---|---|
| Kód | `boot/migration/rules.py`, utána a Home Assistantban `perecix_import/rules.py` | `server/ha_rules.py` |
| Honnan olvas | az otthon adatbázisából | `automations.yaml`, `scenes.yaml`, `scripts.yaml` és a nyilvántartások |
| Hogyan ír | a Home Assistant szerkesztőjének saját fájljaiba, a saját ellenőrzése után | ugyanazokkal az ellenőrzésekkel, mint amikor egy felhasználó ment (`server/automations.py`) |

- **Mi jelenti ugyanazt:** mindkét irányhoz egy helyen van, a `server/ha_features.py` fájlban. A meghajtó megmondja, hogyan
  hívja az eszköze az adott részt (a képesség `native` mezője), és a Home Assistant entitását ez alapján, az egyedi
  azonosítójából találja meg, nem a nevéből.
- **Átmegy:** az idő, a nap, az állapot, a határérték és a gomb mint indító, a napok és az egész órák, a kapcsolás, a fényerő,
  a szín, a klíma, a hangerő, egy cím lejátszása, a várakozás, a jelenet, az üzenet az adminoknak. A címkéből ugyanolyan nevű
  címke lesz a másik rendszerben, visszafelé is.
- **Marad például:** a sablon, a tervrajz (blueprint), a szkript, a több indító, a nem időről szóló feltétel, a lassú átmenet,
  az egész szoba, és ami olyan eszközt használ, amely nem megy át. Az okok szövege a `central/src/ruleMoves.ts` és a
  `perecix_import/__init__.py` fájlban van.
- **Oda és vissza:** mindegyik megtartja a másik rendszerbeli azonosítóját (`origins`), így ugyanazként tér vissza. Ha közben
  ezen az oldalon módosították, az a változat marad, és a felhasználó ezt megtudja.
- A Home Assistant fájljai valaki más fájljai: semmi nem fut le belőlük, és egy hibás vagy rosszindulatú fájlból nem lesz szabály.

A `tests/test_rules_move.py` mindkét irányt Home Assistant nélkül ellenőrzi, a `boot_env move` és a `take` pedig egy igazival.

## Az első csatlakozás wifin

A `perecix-wifi.service` az otthon előtt fut. Amíg az otthonnak nincs fiókja, nincs bedugva kábel, és wifit sem kapott,
legfeljebb 15 percre saját, nyílt wifit nyit. Azon egyetlen oldal van, és csak az otthoni wifi állítható be rajta.

Az oldal a jelszót a gép egyszeri kulcsával zárja le (X25519, ChaCha20-Poly1305), így aki a közelben hallgatózik, nem tudja
elolvasni. Amit nem véd ki: valaki a közelben nyithat egy hamis `Perecix-XXXX` wifit, és elkérheti a jelszót, vagy egy új,
üres gépnek előbb adhatja meg a saját wifijét. A második azonnal kiderül (az otthon nem jelenik meg az otthoni hálózaton),
és a gépen akkor még nincs semmi.

## A boot-pendrive

A pendrive egy külön Raspberry Pi OS, amely otthon helyett a `boot.drive.server` programot indítja. Az oldala a
`http://perecix-boot.local` címen van. Egy váltás sorrendje:

1. Megnézi, mi van a gép lemezén (`disk.system_on`), és mi vihető át (`switch.carried`). Az ismeretlen rendszerhez nem
   nyúl, és ahhoz a lemezhez sem, amelyen nincs partíciós tábla, de van rajta valami. Azt a lemezt, amelyről maga fut, sosem
   ajánlja fel, és a használatban lévő lemez megnyitását a kernel is megtagadja.
2. Ha a gép áramszünettel állt le, előbb befejezi a fájlrendszerek naplóját, ahogy a gép következő indulása is tenné.
   Utána a mentés: a partíciós tábla és amit a fájlrendszerek használnak, lezárt darabokban, majd visszaolvassa a pendrive-ról. A
   helyreállító kód a telefonon készül, egyszer látszik, és sehol nem marad meg. 100 bites; a kulcsot scrypt készíti belőle.
3. A másik rendszer képét végigolvassa: épnek kell lennie, és el kell férnie. Csak ezután írja fel (`writing.py`): először a
   munka jelét a partíciós tábla helyére, utána a rendszert, amelyet visszaolvas, a lemez elejét pedig utoljára.
4. Ami átmegy, azt az új rendszer mellé teszi, mielőtt a lemez elejét kiírja; a rendszer az első indulásakor veszi át. Ha ez
   nem sikerül, a rendszer akkor is ott van, és az oldal szól.

Így azon a lemezen, amely közben áram nélkül maradt, ott van a jel, és semmi nem indul el róla. A jel ugyanaz, mint a
pendrive `journal.json` fájljában, ezért a pendrive meg tudja különböztetni a félbehagyott lemezt egy másik otthonétól. Az
oldal szól, hogy a munka félbemaradt; újra elvégezhető, vagy visszaállítható a mentés. A visszaállítás ugyanígy megy, miután
az egész mentést végigolvasta.

A pendrive-nak saját, 8 karakteres kódja van. Az a böngésző készíti, amelyik legelőször nyitja meg az oldalt, a felhasználó
pedig ráírja a pendrive-ra; utána az oldal minden indításkor ezt kéri. Az a böngésző kezeli a pendrive-ot, amelyik utoljára
megadta. Rossz kód után két másodpercig semmit nem próbál ki. Aki elvesztette a kódot, számítógépen készít egy
`perecix-new-code` nevű mappát a pendrive `bootfs` partícióján: a következő indításkor a pendrive újat kap, a mentések
megmaradnak. Ezért egy új pendrive-ot olyan helyen érdemes először elindítani, ahol a tulajdonos megbízik a hálózatban.

A parancsok lezárva és sorszámozva mennek, így nem olvashatók el, és nem küldhetők el újra. Az oldal csak az otthoni hálózat címére vagy nevére válaszol, így egy internetes weboldal nem
érheti el a böngészőn keresztül.

A pendrive otthonról otthonra jár. Ha a gépet az oldalán kapcsolják ki, elfelejti az otthon wifijét. Az eszközök kulcsairól
csak addig van rajta másolat, amíg egy rendszert ír; a soha be nem fejezett munka után a következőig ott marad.

A pendrive-nak saját lemezazonosítója van. A gépen lévő Perecix Home ugyanabból a képből készül, és azonos azonosítóval a gép
arról a lemezről is futhatna, amelyet éppen írunk.

## Mit mutat meg az emulátor

A QEMU Raspberry Pi 3-a közvetlenül a kernelt indítja. Ezért azt mutatja meg, hogy a képben lévő rendszer elindul. Nem
mutatja meg a valódi indulást SD-kártyáról, SSD-ről vagy pendrive-ról, a Raspberry Pi 4-et és 5-öt, a valódi wifi-rádiót és a
Bluetooth-t: ezekhez valódi gép kell. Az emulált hálózat a weboldalt sem
engedte kívülről megnyitni: az otthon saját naplója mutatja a konzolon, hogy kiszolgálja. Minden indítás új rétegre ír, így a letöltött kép sosem változik.
