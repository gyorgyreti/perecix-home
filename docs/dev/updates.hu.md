# A telepített otthon frissítése

[English version](updates.md)

A Raspberry Pi-képből telepített Perecix Home egyetlen aláírt fájlból frissíti magát, az internetről vagy pendrive-ról.
Ha az új kiadás nem működik a gépen, magától visszajön az előző, a frissítés előtti adatokkal.

**Állapot:** elkészült, Dockerben és az emulátorban kipróbálva, valódi Raspberry Pi-n még nem. Nincs bekapcsolva: a
`controller/release_keys.json` még nem sorol fel kulcsot, és kulcs nélkül semmi nem települ. Csak az az otthon frissíthető,
amelynek a képében már volt kulcs, ezért a kulcsok az első kiadott kép előtt készülnek el
([releases.hu.md](releases.hu.md#bekapcsolás)).

Ez a leírás a központ saját gépéről szól. Hogy a központ hogyan frissíti a többi vezérlőjét, az a
[releases.hu.md](releases.hu.md) fájlban van.

## Ki mit csinál

- **Az otthon** (`server/home_update.py`, `perecix` felhasználó) új változatot keres, letölti és kéri a telepítését. A
  saját programját nem tudja írni.
- **A frissítő** (`boot/update/`, root) maga ellenőrzi az aláírást, bármit mond az otthon, és elvégzi a cserét. Hálózata
  nincs. Mindig az utolsó bevált kiadásból fut, soha nem abból, amelyet éppen kipróbál.
- **Az admin** indít el minden frissítést az Admin → Frissítés oldalon. Az otthon naponta egyszer keres új változatot, és
  csak szól róla; a keresés kikapcsolható.

Két mappán át beszélnek: az otthon a `/var/lib/perecix-home/update/` mappába ír (`request.json`, `download.update`), a
frissítő a `/var/lib/perecix-update/` mappába (a `state.json` mondja meg, hol tart, és hogyan végződött az előző).

## A lemezen

| Hely az `/opt/perecix-home` mappában | Mi az |
|---|---|
| `releases/<verzió>/` | egy teljes kiadás: `app/`, a Python-csomagjai a `venv/` mappában, és `.ready`, ha kész |
| `current` | hivatkozás a futó kiadásra |
| `confirmed` | hivatkozás az utolsó bevált kiadásra; a frissítő ebből fut |
| `app`, `venv` | hivatkozások a `current` mappába, mindannak, ami a régi helyeket ismeri |

Az `/etc/systemd/system` szolgáltatásai a kiadásokra mutató hivatkozások, így velük együtt cserélődnek és állnak vissza. A
futó előtti kiadás megmarad.

## A frissítés lépései

1. `checking`: az aláírás, a verzió (csak újabb lehet), a gépfajta, a Python verziója, a szabad hely.
2. `installing`: a kiadás a futó mellé kerül, a csomagjai a fájlból települnek, és egy próbaindításnak sikerülnie kell.
   Az otthon közben működik.
3. `stopping`: az otthon leáll, az adatairól másolat készül.
4. `trying`: elindul az új kiadás. 60 másodpercig, újraindulás nélkül kell válaszolnia az `/api/alive` címen a saját
   verziójával és a vezérlőjével.
5. Marad (a `confirmed` átkerül rá), vagy visszaáll: ha 10 percig ez nem sikerül, 5 újraindulás vagy a gép 3 indulása után.

Visszaálláskor a lemásolt adatok kerülnek a helyükre, mert az új kiadás megváltoztathatta a formájukat. Elvész, amit az
otthon az új kiadás futása közben rögzített; ez pár perc. A bővítmények csomagjairól nem készül másolat, és vissza sem állnak. Az oldal
megmondja az okot, és ha ugyanez a változat újra szóba kerül, azt is, hogy itt nem működött.

Minden lépés előbb a lemezre kerül, és csak utána történik meg. Áramszünet után a `perecix-recover.service` az otthon
előtt fut: a `trying` előtt semmi nem változott, a frissítést újra kell indítani; `trying` közben az új kiadás újabb
esélyt kap; a megkezdett visszaállás befejeződik.

## A fájl

`perecix-home-<verzió>-linux-arm64.update`: egy fejléc sor, az aláírt nyilatkozat hossza, a nyilatkozat és egy `tar.gz`,
benne `app/` és `wheels/`. A nyilatkozatban a verzió, a gépfajta, a Python verziója, a tartalom mérete és SHA-256
értéke van. A kiadási kulcsok írják alá, de másfajta nyilatkozatként, így egy vezérlő kiadása és egy otthon frissítése nem
cserélhető össze. Az órát nem használja: a Raspberry Pi áram nélkül nem tartja meg az időt.

Mellette a `perecix-home-linux-arm64.json` csak a nyilatkozat: ebből látja az otthon, hogy van-e új.

| Kód | Miért utasítja vissza |
|---|---|
| `unsigned`, `unknown_key`, `bad_signature` | nincs aláírva, nem olyan kulccsal, amelyben ez a kiadás megbízik, vagy átírták |
| `not_newer` | ugyanaz vagy régebbi verzió |
| `not_an_update`, `wrong_release` | nem frissítőfájl, vagy másfajta géphez készült |
| `not_as_signed` | a tartalma nem az, amit aláírtak, vagy a fájl csonka |
| `wrong_system` | másik Pythonhoz készült: a gépnek újabb rendszer kell |
| `invalid_keys` | az új kiadásban nincs kulcslista, így utána semmi nem jöhetne |
| `no_room`, `install_failed` | kevés a hely, vagy nem sikerült telepíteni a csomagjait |

## Internet nélkül

A pendrive gyökerébe tedd az [öt eredeti fájlt](releases.hu.md) tartalmazó `perecix-controller-<version>` mappát is. Az első indítás után az aktuális, megerősített verzió mappája önmagában is importálható az adminfelület USB-keresésével.

Online és USB-s telepítésnél a leállítás előtt a gép ellenőrzi a megerősített és az új verzió aláírt vezérlőcsomagját. Hiba esetén a régi verzió fut tovább. A csomagtár megmarad visszaállításkor. A központ csak a futó verzió csomagjait szolgálja ki.

Az admin egy számítógépen letölti a fájlt, egy FAT32 vagy exFAT pendrive legfelső mappájába másolja, és az oldalon
keresést kér. A frissítő csak olyan USB-lemezt olvas, amelyről semmi nincs felcsatolva, csak olvasásra csatolja fel, és
lemásolja róla a legújabb jó fájlt. Utána a pendrive kihúzható.

## Egy kiadás fájljának elkészítése

Arm64-es gépen, Dockerrel, az `npm run build` után:

```bash
python -m tools.boot_env payload
python -m tools.release_signing sign-home
```

A két fájl a `dist/home/` mappában van. Mindkettő a `v<verzió>` címkéjű GitHub-kiadásba kerül, és annak kell a
legfrissebbnek lennie, mert az otthon onnan olvassa a kis fájlt. A kiadás a tulajdonos lépése.

## Kipróbálás

- `tests/test_home_update.py`: a teljes csere egy ideiglenes mappában, minden lépésnél áramszünettel.
- `python -m tools.boot_env update --trial-id ID --manifest FILE` az egyszer használatos ARM64 Linux vendégben fut. A Deploy adja a 32 hexadecimális számjegyből álló azonosítót, a bemeneti jegyzék útvonalát és a kötelező `PERECIX_BOOT_TAG=:deploy-<workshop-id>` értéket. Legalább 32 GiB szabad hely kell. A vendégnek a próba előtt ellenőriznie kell az importált képet, és be kell állítania a `HOME_WORKSHOP_ID=sha256:<64 kisbetűs hexadecimális számjegy>` értéket.
- `python -m tools.boot_env update-stick`: a kép az emulátorban, a frissítés pendrive-on, hálózat nélkül.

A próbák eldobható aláírókulccsal ellenőrzik a befogadást és a megőrzést. Az apró TEST-ONLY archívumokban nincs asztali futtatókörnyezet.

## Amire nem terjed ki

- **Az operációs rendszer.** A Raspberry Pi OS a saját csomagjait maga frissíti, azok nem állnak vissza. Ha egy kiadásnak
  újabb rendszer vagy másik Python kell, visszautasítja: azt a boot-pendrive telepíti.
- **A központ szerepének átadása** több gép között külön próbát igényel.
- **A boot-pendrive** nem frissíti magát. Újra el kell készíteni.
- **Az áramszünet előtti utolsó másodpercek.** Amit az otthon akkor mentett, elveszhet, frissítéssel és anélkül is.

## A Deploy frissítési próba függőségeinek ellenőrzése

A próba módosításakor a `python3 -m tools.boot_env update` parancstól indulva kövesd az importokat,
a csomagok inicializálóit, a betöltött shellfájlokat és a segédfájlokat. Vesd össze az útvonalakat
a Deploy `deploy/home_trial_stage.py` fájljának `SOURCES` listájával. Tartalmi változáskor a lista
maradhat. Új függőségnél állj meg, amíg a pontos útvonalat át nem nézték és fel nem vették.
A munkapéldányból ne pótolj fájlt. A próbát elkülönített vendéggépen ellenőrizd, csak a lezárt
fájlokkal és a műhelyképpel. Hiányzó függőségnél a próba bukjon meg. A gazdagépen tilos
a kiadásra jelölt kód futtatása.
