# Boot-pendrive és Raspberry Pi-kép: a fejlesztői környezet

[English version](boot.md)

A Raspberry Pi-kép egy üres gépre telepíti a Perecix Home-ot. A boot-pendrive szintén telepíti, és átvált egy gépet a
Perecix Home és a Home Assistant között. A kép és egy otthon átköltöztetése a Home Assistantba már kipróbálható az itt
leírt környezetben; maga a boot-pendrive még nincs megírva.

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
| `offline` | a képből hálózat nélkül indítja el az otthont, és elkészíti az első fiókját: internet nem kellhet hozzá |
| `emulate` | elindítja a Perecix Home képét az emulátorban, amíg a weboldala válaszol; `--base`: az érintetlen kép |
| `move` | egy kitalált Perecix Home-ot új Home Assistantba költöztet, szimulált eszközökkel; a `--keep` futva hagyja |
| `take` | a `move` által átköltöztetett otthont a Home Assistant saját mentéséből visszahozza egy, a képből indított otthonba |
| `ha` | elindítja a próba Home Assistantot a `http://127.0.0.1:18123/` címen; a `--fresh` újra elkészíti az otthonát |
| `ha-stop` | leállítja; az adatai a `perecix-boot-ha` kötetben maradnak |
| `check` | a műhely, a kép partíciói, a Home Assistant és az emulátor, egymás után |
| `shell` | parancssor a műhelyben, a képek a `/work` mappában |

A próba Home Assistant belépése az első indításkor készül, és a `data/boot/ha-login.json` fájlban van (nincs gitben).

## Mappák

| Mappa | Mi van benne |
|---|---|
| `boot/docker/` | a műhely: partíciókezelő eszközök, az emulátor |
| `boot/sample/` | a kitalált otthon: beállítás, egy jelenet, egy egyszerű és egy összetett automatizmus, `seed.py` (szobák, felhasználók); `home.py` a kitalált Perecix Home, `devices.py` a szimulált eszközei |
| `boot/image/` | a kép elkészítése: `customise.sh`, a szolgáltatás és a hálózati neve (`perecix.local`) |
| `boot/drive/` | üres: a boot-pendrive |
| `boot/migration/` | a `to_ha.py` elkészíti a költözés tervét, a `perecix_import/` a Home Assistantban végrehajtja |

## Költözés a Home Assistantba

A Home Assistant saját fájljaiba nem írunk: a formájuk a verzióival változik. A `perecix_import` egy egyszer használatos
integráció, amely egy új Home Assistant beállításai mellé kerül. A Home Assistanttal hozatja létre a szobákat és
állíttatja be az eszközöket, még az első fiók előtt, majd törli magát és az eszközök kulcsait.

Átkerül: az otthon neve, időzónája és nyelve, a szobák, és azok az eszközök, amelyeket a Home Assistant a felhasználója
nélkül is be tud állítani (`WAYS` és `TOGETHER` a `to_ha.py` fájlban). A többit az okával együtt felsorolja a
felhasználónak. A fiókok jelszava, a jelenetek és az automatizmusok nem kerülnek át.

## Átvétel a Home Assistantból

Az admin odaadja az otthonnak a Home Assistant saját mentését (`POST /api/home-import`, csak az otthoni hálózatról). A
`server/ha_import.py` érkezés közben olvassa ki belőle a nyilvántartásokat, és semmit nem tárol el. A böngésző a szobák
és az eszközök listáját kapja meg, kulcsot soha. Ezután egyenként kéri az eszközöket (`/api/home-import/device`), és a
vezérlő mindegyiket kipróbálja, mielőtt megtartja (`adopt` a `controller/real_adding.py` fájlban, `ADOPTED`: a
meghajtók, amelyekhez tudja).

A szobából címke lesz. A felhasználók, a jelenetek és az automatizmusok nem jönnek át. A titkosított mentést
visszautasítja, és megmondja, hogyan tölthető le feloldva.

## Mit mutat meg az emulátor

A QEMU Raspberry Pi 3-a közvetlenül a kernelt indítja. Ezért azt mutatja meg, hogy a képben lévő rendszer elindul. Nem
mutatja meg a valódi indulást SD-kártyáról, SSD-ről vagy pendrive-ról, a Raspberry Pi 4-et és 5-öt, a wifit és a
Bluetooth-t: ezekhez valódi gép kell. Az emulált hálózat a weboldalt sem
engedte kívülről megnyitni: az otthon saját naplója mutatja a konzolon, hogy kiszolgálja. Minden indítás új rétegre ír, így a letöltött kép sosem változik.
