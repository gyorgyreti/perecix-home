# Perecix Home – Felhasználói kézikönyv

[English version](user-guide.md)

Nov 23, 2026

## Mielőtt elkezded

Ez a kézikönyv onnan indul, hogy a kezedben van az első Perecix Home Pi, és be van dugva a konnektorba. Kb. 10 perc múlva a Perecix Home már az otthoni wifin fut, és telefonról, böngészőből vezérelheted az otthonodat.

Amire szükséged lesz:

- egy telefon vagy laptop, amin van wifi és böngésző;
- az otthoni wifi neve és jelszava;
- egy email cím és jelszó a saját Perecix Home fiókodhoz.

Az első Pi lesz a **központ**: ez fogja össze az otthonodat. Minden később telepített Pi **vezérlő** lesz, de bármelyik vezérlőből bármikor lehet központ. A központ tehát egy szerep, nem egy kitüntetett gép, ezért külön nem kell rá vigyáznod.

## Az első Pi üzembe helyezése

A Pi először saját wifit sugároz. Erre csatlakozva adod meg neki az otthoni wifidet, utána átköltözik az otthoni hálózatra.

1. **Kapcsold be.** Dugd be a Pi tápegységét. 1–2 perc múlva megjelenik egy új wifi hálózat `GeorgeHome-XXXX` néven, ahol az XXXX a Pi címkéjén látható kód.
2. **Csatlakozz rá.** A telefonod vagy laptopod wifi-beállításaiban válaszd ezt a hálózatot. A jelszó a Pi címkéjén áll, a „Wifi jelszó” felirat mellett.
3. **Nyisd meg a telepítőt.** A csatlakozás után a telepítő általában magától megnyílik. Ha nem, írd be a böngészőbe: `http://192.168.4.1`. Ha a telefon jelzi, hogy „ezen a hálózaton nincs internet”, válaszd a „Kapcsolat megtartása” lehetőséget.
4. **Add meg az otthoni wifit.** Válaszd ki a listából, és írd be a jelszavát. A Pi mentés előtt kipróbálja a kapcsolatot, és szól, ha a jelszó rossz, vagy ha a hálózaton nincs internet.
5. **Hozd létre a fiókodat.** Add meg az otthonod nevét, az email címedet és egy jelszót. Ez lesz az otthon első **admin** fiókja: később te adhatsz hozzáférést a család többi tagjának.
6. **Jegyezd meg az elérést.** A telepítő végül megmutatja, hol éred el innentől a Perecix Home-ot, egy QR-kóddal együtt. Tedd könyvjelzőbe, vagy add hozzá a telefon kezdőképernyőjéhez.
7. **Válts vissza az otthoni wifire.** A Pi ekkor kikapcsolja a saját wifijét, és az otthoni hálózatra csatlakozik. A telefonod általában magától visszatér az otthoni wifire, ha nem, válaszd ki kézzel. Nyisd meg a 6. lépésben kapott címet, és jelentkezz be.

**Ha valami nem sikerül:** ha a Pi 2 percen belül nem tud csatlakozni az otthoni wifihez, újra elindítja a saját `GeorgeHome-XXXX` hálózatát, így a 2. lépéstől újrakezdheted. Ha később lecseréled a routert vagy a wifi jelszavát, a Pi ugyanígy visszatér a saját hálózatához, és újra megadhatod az adatokat.

## Elérés otthonon kívülről

> Szerkesztői megjegyzés: a domain és a díjazás még nyitott kérdés; a `<domain>` helyére az éles domain kerül.

Otthon a Perecix Home az otthoni wifin keresztül, internet nélkül is működik. Ha mobilnetről vagy máshonnan is el akarod érni, kapcsold be a távoli elérést.

1. Nyisd meg az **Admin → Távoli elérés** oldalt.
2. Nyomd meg a **Bekapcsolás** gombot. A Pi a címkéjén lévő kóddal regisztrál, és kap egy saját, véletlenszerű címet, például `https://k7m2x9q4w8r3t6p1.<domain>`.
3. Olvasd be a megjelenő **QR-kódot** a telefonoddal, és tedd a címet a kezdőképernyőre. A címet nem kell megjegyezned; otthon is ugyanezt használhatod.

Amit erről érdemes tudni:

- **A routeren semmit nem kell beállítanod.** A központ maga épít ki titkosított kapcsolatot kifelé, ezért akkor is működik, ha a szolgáltatód nem ad saját nyilvános IP-címet.
- **A forgalmadat senki nem látja.** A titkosítás a böngésződ és a saját Pi-d között van; a közvetítő szerver csak továbbítja az adatot, de nem tudja elolvasni.
- **A cím nem árul el rólad semmit.** Véletlenszerű, és csak a te otthonodhoz tartozik; nem lehet átírni, így más sem foglalhat le hasonlót, és nem is kerülhet máshoz.
- **Központváltáskor is ugyanaz a cím.** Ha egy másik vezérlő veszi át a központ szerepét, a cím vele együtt költözik.
- **Ha a cím illetéktelen kezekbe került,** nyomd meg az **Új cím** gombot. A régi cím azonnal és véglegesen megszűnik, senki nem kaphatja meg többé; a könyvjelzőket és a kezdőképernyő ikonját az újjá kell cserélni.
- **Bármikor kikapcsolhatod.** Ilyenkor a Perecix Home csak otthonról érhető el; visszakapcsoláskor ugyanazt a címet kapod vissza.

## Hang a többi szobában: hangszatellitek

A hangszatellit egy mikrofon hangszóróval egy másik szobában. Az **Admin → Hangszatellitek** oldalon adható hozzá:

- **Kipróbálás eszköz nélkül:** „Szimulált szatellit”. Megadod a szobáját, beírod, mit mondanál mellette, és a válasz a
  chatben is megjelenik. Két szimulált szatellittel az is látszik, hogy egy mondatra csak a közelebbi felel.
- **Valódi szatellit:** ESPHome-alapú, mikrofonos eszköz, a címével. Ha még nincs kulcsa, a központ ad neki; ha van, azt
  add meg. Az első párosítást a saját, megbízható hálózatodon végezd. Kell hozzá a központon a „Hé, Perec” ébresztőszó
  és a Whisper bővítmény (ma csak Macen futó központon érhetők el). Valódi eszközön még nem próbáltuk.
- **Szoba:** olyan címke, amilyen az ott lévő eszközökön van. „Hé, Perec, kapcsold fel a lámpát”: a szatellit
  szobájának lámpája. Másik szobához mondd a nevét, az egész lakáshoz azt, hogy „mindenhol”.
- **Némítás:** a fejlécben bárki némíthatja egyenként vagy mindet; ilyenkor a szatellit nem küld hangot. Újraindítás
  után is némítva marad.
- **Biztonság:** a hang titkosítva a központig megy, és nem marad meg. Kaput, garázst hangszatellitről nem lehet nyitni,
  biztonsági és babafunkciót nem lehet indítani, bármelyik felhasználó jogaival működik is.

## A Perecix Home frissítése

Az **Admin → Frissítés** oldal mutatja, melyik változat fut. Az otthon naponta megnézi, van-e új, és egy pötty jelzi a fülön, ha talált. Magától nem telepít: a **Frissítés** gombbal te indítod el.

- **Mi történik közben:** az otthon pár percre leáll. Az adataid és a beállításaid megmaradnak. Ne húzd ki a gépet az áramból; ha mégis elmegy az áram, a gép utána magától rendbe teszi a dolgot.
- **Ha az új változat nem működik:** a gép magától visszaáll az előzőre, a frissítés előtti adatokkal, és az oldal megmondja, mi volt a baj.
- **Internet nélkül:** töltsd le a frissítőfájlt egy számítógépen, másold egy pendrive-ra (nem mappába), dugd a pendrive-ot a központba, és nyomd meg a **Keresés a pendrive-on** gombot.

## Ha a központ vagy egy vezérlő kiesik

Ha egy Pi kiesik (áramszünet, kihúztak egy kábelt, elromlott), a kezdőoldal tetején nagy piros riasztás jelenik meg. Ez mutatja a Pi nevét és azt, hogy mikor jelentkezett utoljára. Amíg nem áll vissza, az eszközei nem vezérelhetők, és az ott futó szabályok sem működnek, ezért nézd meg minél hamarabb: van-e árama, és eléri-e a hálózatot.

**Ha épp a központ esik ki,** nincs teendőd, ha legalább három Pi van az otthonodban. Néhány másodperc után az egyik vezérlő átveszi a központ szerepét. Közben az oldal tetején ez áll: „Megszakadt a kapcsolat a központtal”, majd az oldal magától átvált az új központra, és bejelentkezve maradsz. A felhasználók, jogosultságok, jelenetek és szabályok megmaradnak; a kiesés előtti utolsó másodperc változásai elveszhetnek. Az admin értesítést is kap arról, melyik Pi vette át a szerepet, és melyik esett ki.

**Ha csak egy vagy két Pi-d van,** a szerepet nem lehet automatikusan átvenni. Ilyenkor állítsd helyre a kiesett Pi-t, vagy egy másik vezérlő oldalán nyomd meg a **Legyen ez a központ** gombot.

**Ha a kiesett Pi visszatér,** magától visszacsatlakozik, és vezérlőként dolgozik tovább, a riasztás pedig eltűnik. A központ szerepe ott marad, ahol most van, és ez így rendben is van: nem számít, melyik Pi a központ.

### Bármelyik vezérlőből lehet központ

Adminként egy vezérlő oldalán, a **Központ szerep** kártyán az alábbiakat állíthatod:

- **Tartalék központ:** a bekapcsolt vezérlő folyamatosan másolatot kap a központ adatairól, így kieséskor át tudja venni a szerepet. Alapból minden vezérlő tartalék. A másolatban a felhasználók és a jelszavak is benne vannak, ezért egy olyan Pi-n, amelyhez mások is hozzáférnek, kapcsold ki.
- **Legyen ez a központ:** átadja a központ szerepét ennek a vezérlőnek, például ha a mostani központot át akarod vinni, vagy le akarod cserélni. Az átadás pár másodperc, és semmilyen adat nem vész el közben.
- **Mentés letöltése** (a központ oldalán): a központ összes adata egy fájlban. Biztonságos helyen tárold, mert jelszavakat is tartalmaz.
