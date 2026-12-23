# Boot-pendrive és Raspberry Pi-kép: a fejlesztői környezet

[English version](boot.md)

A Raspberry Pi-kép egy üres gépre telepíti a Perecix Home-ot. A boot-pendrive szintén telepíti, és átvált egy gépet a
Perecix Home és a Home Assistant között. **Még egyik sincs megírva:** ez a környezet, amelyben készülnek.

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
| `emulate` | elindítja a Raspberry Pi-képet az emulátorban, és megvárja a bejelentkezési sort |
| `ha` | elindítja a próba Home Assistantot a `http://127.0.0.1:18123/` címen; a `--fresh` újra elkészíti az otthonát |
| `ha-stop` | leállítja; az adatai a `perecix-boot-ha` kötetben maradnak |
| `check` | a műhely, a kép partíciói, a Home Assistant és az emulátor, egymás után |
| `shell` | parancssor a műhelyben, a képek a `/work` mappában |

A próba Home Assistant belépése az első indításkor készül, és a `data/boot/ha-login.json` fájlban van (nincs gitben).

## Mappák

| Mappa | Mi van benne |
|---|---|
| `boot/docker/` | a műhely: partíciókezelő eszközök, az emulátor |
| `boot/ha-sample/` | a kitalált otthon: beállítás, egy jelenet, egy egyszerű és egy összetett automatizmus, `seed.py` (szobák, felhasználók) |
| `boot/image/` | üres: a Raspberry Pi-kép elkészítése |
| `boot/drive/` | üres: a boot-pendrive |
| `boot/migration/` | üres: amit a két rendszer között átviszünk |

## Mit mutat meg az emulátor

A QEMU Raspberry Pi 3-a közvetlenül a kernelt indítja. Ezért azt mutatja meg, hogy a képben lévő rendszer elindul. Nem
mutatja meg a valódi indulást SD-kártyáról, SSD-ről vagy pendrive-ról, a Raspberry Pi 4-et és 5-öt, a wifit és a
Bluetooth-t: ezekhez valódi gép kell. Minden indítás új rétegre ír, így a letöltött kép sosem változik.
