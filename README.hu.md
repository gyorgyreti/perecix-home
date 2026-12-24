# Perecix Home

[English version](README.md)

Otthonvezérlő, amely a saját gépeiden fut (PC, Mac, Raspberry Pi), és böngészőből használható. Az eszközöket
helyben vezérli, felhő és előfizetés nélkül. Minden gép, amelyre telepíted, vezérlő a közelében lévő eszközöknek;
egyikük a központot is viszi (a webes felület, a felhasználók, a jelenetek és az automatizmusok), és ha kiesik, egy
másik átveszi ezt a szerepet. A távoli elérés relayen át megy, otthon nem kell portot nyitni.

A felület angol és magyar nyelvű. A projekt fejlesztés alatt áll (0.x).

**Eszközök ma:** Gree / Cooper&Hunter klímák, Shelly relék és érzékelők, Tuya (helyi) aljzatok, lámpák és
érzékelők, Triones Bluetooth LED-szalagok, Android TV, Google Cast, Philips Hue, Ecowitt időjárás-állomások, a 4moms
mamaRoo babahinta, iTag kulcskeresők, TP-Link Tapo / Kasa, valamint ONVIF-kamerák és -kapucsengők. Az egyes
meghajtók és modellek állapota: [docs/driver-status.md](docs/driver-status.md) (generált, angolul).

## Gyors indítás

Python 3.11+ és Node.js 22 kell hozzá.

```bash
python -m venv .venv                       # aktiválás: .venv\Scripts\activate (Windows) vagy . .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm install
python -m tools.dev                        # egyszer fejlesztői jelszót kér, aztán mindent elindít
```

Nyisd meg a http://127.0.0.1:8795/ címet, és lépj be `dev@george-home.local` néven. A vezérlők szimulált
eszközökkel futnak, így semmihez nem kell valódi hardver.

## Fejlesztőknek

- [CONTRIBUTING.hu.md](CONTRIBUTING.hu.md): telepítés, szabályok, verziók, tesztek, pull requestek
- [docs/dev/new-device.hu.md](docs/dev/new-device.hu.md): új eszköz bekötése lépésről lépésre
- [docs/dev/driver-reference.hu.md](docs/dev/driver-reference.hu.md): a meghajtók formátumai és interfészei
- [docs/dev/testing.hu.md](docs/dev/testing.hu.md): a gyors és a teljes teszt
- [docs/dev/architecture.hu.md](docs/dev/architecture.hu.md): hogyan illeszkednek a részek
- [docs/dev/updates.hu.md](docs/dev/updates.hu.md): hogyan frissíti magát egy telepített otthon, és hogyan áll vissza, ha nem sikerül
- [docs/dev/releases.hu.md](docs/dev/releases.hu.md): aláírt kiadások, a kulcsok és a cseréjük

Részletesebben: a [felhasználói kézikönyv](docs/user-guide.hu.md), a működés ([docs/how-it-works.hu.md](docs/how-it-works.hu.md)), a meghajtó-szabvány ([docs/driver-standard.hu.md](docs/driver-standard.hu.md)),
eszközök és funkciók ([docs/devices-and-features.hu.md](docs/devices-and-features.hu.md)).

## Kapcsolat

[info@perecix.hu](mailto:info@perecix.hu). Biztonsági hibát kérjük ide jelents, ne nyilvános hibajegyben.

## Licenc

MIT, lásd [LICENSE](LICENSE).
