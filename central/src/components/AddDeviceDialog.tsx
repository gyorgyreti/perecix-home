import ChildFriendlyOutlined from '@mui/icons-material/ChildFriendlyOutlined';
import CleaningServicesOutlined from '@mui/icons-material/CleaningServicesOutlined';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import AcUnitOutlined from '@mui/icons-material/AcUnitOutlined';
import { copyText, selectText } from '../copyText';
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, AlertTitle, Box, Button, ButtonBase, Fade, Zoom, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle,
  Divider, FormControlLabel, IconButton, InputAdornment, Link, List, ListItem, ListItemIcon, ListItemText, MenuItem, Stack, Step,
  StepButton, StepLabel, Stepper, TextField, Tooltip, Typography, useMediaQuery, useTheme,
} from '@mui/material';
import ArrowBack from '@mui/icons-material/ArrowBack';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import ContentCopy from '@mui/icons-material/ContentCopy';
import ChevronLeft from '@mui/icons-material/ChevronLeft';
import ChevronRight from '@mui/icons-material/ChevronRight';
import CloseIcon from '@mui/icons-material/Close';
import ExpandMore from '@mui/icons-material/ExpandMore';
import ZoomInOutlined from '@mui/icons-material/ZoomInOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import PowerOutlined from '@mui/icons-material/PowerOutlined';
import SensorsOutlined from '@mui/icons-material/SensorsOutlined';
import TvOutlined from '@mui/icons-material/TvOutlined';
import CloudDownloadOutlined from '@mui/icons-material/CloudDownloadOutlined';
import UploadFileOutlined from '@mui/icons-material/UploadFileOutlined';
import VisibilityOffOutlined from '@mui/icons-material/VisibilityOffOutlined';
import VisibilityOutlined from '@mui/icons-material/VisibilityOutlined';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { AccountFields, accountKey, accountReady, ApiError, defineMessages, driverAccount, driverAccountHelp, driverAccountLogin, driverDifficulty, driverModelName, driverSetupText, useI18n, useMessages, type AccountHint, type AccountValue, type Translate } from '@george-home/shared-ui';
import { DifficultyChip, DifficultyNotice } from './DifficultyChip';
import type { CentralApi, DiscoveredDevice, Discovery, ImportedHome } from '../data/api';
import { AddByAddress } from './AddByAddress';
import { useAccountText } from './accountUi';
import { HomeImport } from './HomeImport';
import { SimulateDevice } from './SimulateDevice';
import { TvPairFlow } from './TvPairFlow';

const messages = defineMessages({
  hu: {
    title: 'Eszköz csatlakoztatása',
    connectTitle: '{name} csatlakoztatása',
    backToList: 'Vissza a listához',
    intro: 'A(z) {controller} vezérlő figyeli a helyi hálózatot, és itt sorolja fel, milyen eszközöket hall. Amelyiknek megvan a kulcsa, egy kattintással csatlakoztatható; a többinél lépésenként végigvezetlek.',
    loading: 'A vezérlő listája töltődik…',
    noDriver: 'Ezen a vezérlőn nincs telepítve a Tuya-meghajtó (pip install tinytuya): az eszközöket látja, de csatlakoztatni nem tudja.',
    notListening: 'A vezérlő nem tudja figyelni a hálózatot (az UDP 6666/6667 port foglalt vagy tiltott), ezért nem lát új eszközt.',
    visible: 'Most látható',
    visibleHint: 'Az elmúlt fél percben jelentkeztek a hálózaton.',
    seenBefore: 'Korábban látott',
    seenBeforeHint: 'Most nem jelentkeznek. Az elemes eszközök csak időnként ébrednek fel; a többi lehet kikapcsolva vagy kihúzva.',
    keyOnly: 'Ismert kulcs, még nem látott',
    keyOnlyHint: 'A kulcsfájlban szerepelnek, de a vezérlő még nem hallotta őket (pl. kikapcsolt aljzat, elemes érzékelő).',
    added: 'Már csatlakoztatott',
    elsewhere: 'Másik vezérlő kezeli',
    elsewhereHint: 'Egy eszközt egyszerre egy vezérlő kezel. Ha ez a vezérlő jobban eléri, átadhatod ide.',
    managedBy: 'kezeli: {name}',
    handOverHere: 'Átadás ide',
    nothing: 'A vezérlő még nem hallott egy eszközt sem. A Tuya-eszközök pár másodpercenként jelentkeznek: nyomd meg a Frissítés gombot.',
    unknownName: 'Ismeretlen eszköz', unknownTuya: 'Ismeretlen Tuya-eszköz',
    keyKnown: 'kulcs megvan',
    noKey: 'nincs kulcs',
    seenAgo: 'látva: {ago}',
    addOne: 'Csatlakoztatás',
    addGuided: 'Csatlakoztatás lépésenként',
    pairOne: 'Párosítás',
    byPairing: 'párosítással (kód a TV-n)',
    byBluetooth: 'Bluetooth, kulcs nélkül',
    byProxy: 'Bluetooth-proxyn át ({name}), kulcs nélkül',
    byButton: 'a bridge gombjával',
    pressButton: 'Nyomd meg a Hue Bridge tetején lévő nagy gombot, majd 30 másodpercen belül kattints a Csatlakoztatásra.',
    setupTitle: 'Ennél az eszköznél',
    error_press_button: 'A bridge nem engedte a csatlakozást, mert a gombja nem volt megnyomva. Nyomd meg, és 30 másodpercen belül kattints az Újra gombra.',
    notSupported: 'Még nem támogatott',
    addedChip: 'Csatlakoztatva',
    uploadKeys: 'Kulcsfájl feltöltése',
    cloudKeysList: 'Kulcsok a Tuya-felhőből',
    cloudKeysListHint: 'A Tuya-projekt Access ID-jével és Secretjével a vezérlő lekéri az összekötött fiókok összes eszközének kulcsát. Egy már felvett eszköz, amelyet azóta újrapárosítottak (és ezért „a kulcs nem illik”), magától átveszi az újat.',
    cloudKeysListResult: '{imported} eszköz kulcsa lekérve.',
    cloudKeep: 'Megőrzés a felhős eléréshez',
    cloudKeepHint: 'A vezérlő megőrzi az Access ID-t és a Secretet (a böngésző soha nem kapja vissza). Így az alvó, elemes érzékelők és a most nem látható eszközök a Tuya-felhőn át is felvehetők és követhetők, és az app jelenetei is indíthatók innen. Bármikor elfelejthető.',
    cloudKept: 'A vezérlő megőrzi a Tuya-fiókot ({access_id}, {region}): a most nem látható eszközök a felhőn át is felvehetők, az app jelenetei „Tuya-jelenetek” eszközként.',
    cloudKeptSimulated: 'A vezérlő megőrzi a szimulált Tuya-fiókot ({access_id}): valódi eszközt nem ér el.',
    cloudForget: 'Elfelejtés',
    cloudForgotten: 'A vezérlő elfelejtette a Tuya-fiókot.',
    addCloud: 'Felvétel a felhőn át',
    connectCloud: 'A vezérlő most nem hallja az eszközt a hálózaton (egy alvó érzékelő csak ritkán jelentkezik), de a megőrzött Tuya-fiókon át felvehető: amit a felhőnek jelent, azt a vezérlő is látja, és ha egyszer a hálózaton is megjelenik, helyben beszél vele.',
    error_cloud_not_kept: 'Ehhez a vezérlőnek meg kell őriznie a Tuya-fiókot (Kulcsok a Tuya-felhőből → Megőrzés a felhős eléréshez).',
    cloudKeysListAdopted: '{imported} eszköz kulcsa lekérve; {adopted} már felvett eszköz átvette az új kulcsát.',
    uploadHint: 'A tinytuya varázsló devices.json fájlja: a benne lévő kulcsokat csak ez a vezérlő tárolja.',
    imported: '{imported} eszköz kulcsa betöltve.',
    importedSkipped: '{imported} eszköz kulcsa betöltve, {skipped} bejegyzés kihagyva.',
    refresh: 'Frissítés',
    listening: 'Figyelem a hálózatot…',
    close: 'Bezárás',
    // The steps
    stepGuide: 'Tuya-fiók előkészítése',
    stepKey: 'Kulcsok a Tuya-fiókból',
    stepName: 'Név és beállítások',
    stepConnect: 'Csatlakoztatás',
    back: 'Vissza',
    next: 'Tovább',
    cancel: 'Mégse',
    visibleNow: 'Most látható',
    notVisibleNow: 'Most nem látható · utoljára {ago}',
    neverSeen: 'Még nem látta a vezérlő',
    guideIntro: 'A Tuya-eszközök a helyi hálózaton egy titkos kulccsal beszélnek. Ezt a kulcsot egyszer a Tuya felhőből kell lekérni, egy ingyenes fejlesztői fiókon át; a lekérést a vezérlő végzi. Utána felhő nélkül, közvetlenül kapcsolja az eszközt.',
    guideOnce: 'Ezt csak egyszer kell megcsinálni: a vezérlő a fiókod összes Tuya-eszközének kulcsát lekéri, a többi eszközöd utána egy kattintással csatlakoztatható.',
    guide1Title: 'Tuya fejlesztői fiók',
    guide1: 'Nyisd meg az {link} oldalt, és regisztrálj (ingyenes). Ugyanazt az e-mail-címet nem kell használnod, mint az alkalmazásban.',
    guide2Title: 'Felhőprojekt',
    guide2: 'A bal oldali sávon Cloud (1), a menüben Cloud Project → Project Management (2), majd jobb fent Create Cloud Project (3). Iparág / fejlesztési mód: Smart Home; adatközpont: Central Europe (azonos régió, mint az alkalmazás fiókodé).',
    guide2Image: 'A Tuya fejlesztői oldal: a három kattintás bekarikázva',
    enlarge: 'Kattints a nagyításhoz',
    previousImage: 'Előző kép',
    nextImage: 'Következő kép',
    imageCount: '{n} / {total}',
    guide3Image: 'A projekt Devices oldala: a négy kattintás bekarikázva',
    guide3Title: 'Az alkalmazás összekötése',
    guide3: 'Nyisd meg a projektet (Open Project), majd: Devices fül (1) → Link App Account (2) → jobb oldalt Add App Account (3) → Tuya App Account Authorization (4). A megjelenő QR-kódot azzal az alkalmazással olvasd be, amelyikben az eszközeid vannak – Smart Life, Tuya Smart, vagy egy gyártó saját, Tuya-alapú alkalmazása (pl. AENO): Én / Profil fül → jobb felső sarok szkenner ikon, majd erősítsd meg a telefonon. Ha a gyártó alkalmazása nem olvassa be, az eszközt a Smart Life alkalmazásban kell párosítani.',
    guide3b: 'Ezután a Tuya oldalán megjelenik a Link App Account ablak: válaszd az Automatic Link (Recommended) lehetőséget (5), és kattints az OK-ra (6). A fiókod ekkor megjelenik a listában, az eszközeiddel együtt.',
    guide3bImage: 'A Link App Account ablak: Automatic Link és OK bekarikázva',
    guide4Title: 'A projekt azonosítói',
    guide4: 'A projekt Overview fülén (1), az Authorization Key résznél van a kettő: az Access ID (Client ID) a másolás ikonnal (2) másolható, az Access Secret (Client Secret) a szem ikonra (3) kattintva jelenik meg, utána másold ki. Mindkettőt másold be ide, és a vezérlő lekéri velük a kulcsokat. A Secretet csak erre az egy lekérésre használja, nem tárolja el.',
    guide4Image: 'A projekt Overview oldala: az Overview fül, az Access ID másolása és a Secret megjelenítése bekarikázva',
    guideWarning: 'Az Access Secretet és a kulcsokat ne küldd el senkinek. A kulcsot csak a vezérlő tárolja; a központ titkosítva őriz egy példányt, hogy az eszköz másik vezérlőnek átadható legyen.',
    deviceIdLabel: 'Ennek az eszköznek az azonosítója',
    copy: 'Másolás',
    copied: 'Kimásolva',
    keyIntro: 'Töltsd fel a varázsló devices.json fájlját, vagy írd be ennek az eszköznek a kulcsát.',
    keyFileTitle: 'devices.json feltöltése',
    keyFileHint: 'Ajánlott: így a fiókod többi Tuya-eszközének kulcsa is meglesz.',
    or: 'vagy',
    keyManualTitle: 'Kulcs kézzel',
    keyField: 'Helyi kulcs',
    keyHelp: 'A devices.json-ban ennél az eszköznél a „key” mező (16 karakter).',
    showKey: 'Kulcs megjelenítése',
    hideKey: 'Kulcs elrejtése',
    keyFound: 'Megvan: a fájlban benne van ennek az eszköznek a kulcsa.',
    keyMissing: 'A fájl betöltődött ({imported} kulcs), de ennek az eszköznek a kulcsa nincs benne. Lehet, hogy egy másik Tuya-fiókhoz tartozik (pl. egy családtag alkalmazásában van párosítva).',
    nameField: 'Név',
    nameHelp: 'Így jelenik meg a felületen (később átnevezhető).',
    protect: 'Védett eszköz: senki nem kapcsolhatja',
    protectHelp: 'Pl. az az aljzat, amelyről egy vezérlő, a router vagy egy számítógép kap áramot. Később a beállításoknál feloldható.',
    summary: 'Ellenőrizd, mielőtt csatlakoztatod:',
    summaryName: 'Név',
    summaryController: 'Vezérlő',
    summaryAddress: 'Cím a hálózaton',
    summaryKey: 'Kulcs',
    keyFromFile: 'már megvan',
    keyTyped: 'kézzel megadva',
    summaryProtected: 'Védett',
    yes: 'igen',
    no: 'nem',
    connectHint: 'A vezérlő most kapcsolódik az eszközhöz, és kiolvassa az állapotát. Kapcsolni nem fogja.',
    connectNotVisible: 'A vezérlő most nem hallja ezt az eszközt. Ha itt van, dugd be vagy kapcsold be, és nyomd meg az Újrakeresést.',
    connectOtherNetwork: 'Ha másik hálózaton van (pl. másik épületben, a telken), ez a vezérlő nem éri el: oda egy ottani vezérlő kell.',
    connectWaitingHint: 'Fel is veheted most: amint bejelentkezik ennek a vezérlőnek a hálózatán, a vezérlő kipróbálja, és ha a kulcs jó, online lesz.',
    rescan: 'Újrakeresés',
    rescanning: 'Figyelem a hálózatot…',
    addWaiting: 'Felvétel, amint jelentkezik',
    addressUnknown: 'még nem ismert',
    waitingTitle: '{name} felvéve, várakozik',
    waitingText: 'Amint bejelentkezik a(z) {controller} hálózatán, a vezérlő kipróbálja, és online lesz. Addig a kártyáján „Várakozik” látszik.',
    connect: 'Kipróbálás és csatlakoztatás',
    connecting: 'A vezérlő kapcsolódik az eszközhöz…',
    retry: 'Újra',
    error_auth_failed: 'Az eszköz jelszóval védett, vagy a megadott jelszó nem jó. Írd be a jelszavát, és kattints az Újra gombra.',
    authFailedAccount: 'Az eszköz nem fogadta el a fiókot: add meg (vagy javítsd) a(z) {account} e-mail-címét és jelszavát, és kattints az Újra gombra.',
    authFailedKey: 'Az eszköz ezt kéri: {account}. Add meg (vagy javítsd), és kattints az Újra gombra.',
    devicePassword: 'Az eszköz jelszava', devicePasswordHint: 'A Shelly saját felületén beállított jelszó (felhasználó: admin). A vezérlő megjegyzi, a felületen nem jelenik meg.',
    simulatedChip: 'Szimulált',
    simulatedKey: 'Szimulált eszköz: a helyi kulcsa (amit a valódinál a Tuya-fiókból kapnál) ez. Írd be lent.',
    simulatedCloud: 'Vagy a szimulált Tuya-felhőből',
    simulatedCloudHint: 'A valódi eszköz kulcsát a Tuya-projekt Access ID-jével és Secretjével kérheted le; a szimulált eszközökét ezekkel a szimulált adatokkal. Utána a kulcsot nem kell beírni.',
    tuyaId: 'Tuya-azonosító (a kulcsfájlban: id)',
    simulatedPassword: 'Szimulált eszköz, jelszóval védve. A jelszava (amit a Shelly felületén állítottál volna be):',
    simulatedAccount: 'Szimulált eszköz, fiókhoz kötve. A fiókja ({account}, amit a gyártó appjában használnál):',
    simulatedSecret: 'Szimulált eszköz. Ha kéri: {account}',
    simulatedCode: 'az ellenőrző kód, amit „küld”:',
    simulatedPress: 'A bridge gombjának megnyomása (szimulált)', simulatedPressed: 'A gomb megnyomva: most kattints a Csatlakoztatásra.',
    toKey: 'Vissza a kulcshoz',
    keyAgain: 'Kulcs újra lekérése',
    successTitle: '{name} csatlakoztatva',
    successText: 'Megjelent a(z) {controller} kártyáján. Kapcsolhatod, és a teljes nézetben a fogyasztását is látod.',
    another: 'Másik eszköz csatlakoztatása',
    done: 'Kész',
    addedNotice: '„{name}” csatlakoztatva.',
    errorTitle: 'Nem sikerült csatlakoztatni',
    error_verify_code: 'A gyártó kódot küldött e-mailben vagy SMS-ben, hogy ellenőrizze, te vagy-e a fiók gazdája: írd be az Ellenőrző kód mezőbe, és próbáld újra.',
    error_captcha_needed: 'A gyártó captchát (képes ellenőrző kódot) kér: írd be a képen látható karaktereket a Captcha mezőbe, és próbáld újra.',
    error_not_in_account: 'Ez az eszköz nincs a megadott fiókban. Lehet, hogy egy másik (pl. egy családtag) fiókjában van.',
    error_wrong_key: 'A kulcs nem illik ehhez az eszközhöz. Lehet, hogy az eszközt azóta újrapárosították (ilyenkor új kulcsot kap), vagy egy másik eszköz kulcsát adtad meg. Kérd le újra a kulcsot a „Kulcs újra lekérése” gombbal; ha az eszközt egy másik fiókból (pl. egy családtag telefonjáról) párosították, azt a fiókot is kösd össze a Tuya-projekttel.',
    error_unreachable: 'Az eszköz nem válaszolt. Nézd meg, hogy be van-e dugva, és ugyanazon a hálózaton van-e, mint a vezérlő. Ha a Smart Life alkalmazás épp nyitva van a közelben, zárd be, és próbáld újra.',
    error_not_visible: 'A vezérlő most nem hallja az eszközt a hálózaton. Dugd be vagy kapcsold be, várj pár másodpercet, és próbáld újra.',
    error_key_required: 'Ehhez az eszközhöz meg kell adni a helyi kulcsát.',
    error_invalid_key: 'A helyi kulcs pontosan 16 karakter.',
    error_already_added: 'Ez az eszköz már csatlakoztatva van.',
    error_driver_unavailable: 'Ezen a vezérlőn nincs telepítve a Tuya-meghajtó.',
    error_invalid_file: 'Ez nem a tinytuya varázsló devices.json fájlja.',
    error_no_keys: 'A fájlban nem találtam eszközkulcsot.',
    error_invalid_name: 'A név 1–80 karakter legyen.',
    error_controller_offline: 'A vezérlő offline.',
    cloudTitle: 'Kulcsok lekérése a Tuya-fiókból',
    cloudHint: 'Másold be a projekt két azonosítóját. A Secretet a vezérlő csak erre az egy lekérésre használja, nem tárolja el.',
    accessId: 'Access ID (Client ID)',
    accessSecret: 'Access Secret (Client Secret)',
    region: 'Adatközpont',
    region_eu: 'Közép-Európa',
    'region_eu-w': 'Nyugat-Európa',
    region_us: 'Amerika (nyugat)',
    'region_us-e': 'Amerika (kelet)',
    region_in: 'India',
    region_sg: 'Szingapúr',
    region_cn: 'Kína',
    regionHelp: 'Amit a projekt létrehozásakor választottál (Magyarországon általában Közép-Európa).',
    fetchKeys: 'Kulcsok lekérése',
    fetching: 'A vezérlő lekéri a kulcsokat…',
    cloudFound: 'Megvan: {imported} eszköz kulcsát lekérte a vezérlő, köztük ezét is.',
    cloudMissing: 'A vezérlő {imported} eszköz kulcsát lekérte, de ezt az eszközt nem találta köztük. Lehet, hogy egy másik Tuya-fiókban van párosítva (pl. egy családtag alkalmazásában): azt a fiókot is össze kell kötni a projekttel.',
    advanced: 'Haladó: devices.json feltöltése vagy kulcs kézzel',
    advancedHint: 'Ha a tinytuya varázslót egy gépen már lefuttattad, a devices.json fájlja is feltölthető:',
    error_invalid_credentials: 'Az Access ID vagy az Access Secret formája nem jó: mindkettő betűkből és számokból áll.',
    error_cloud_auth: 'A Tuya nem fogadta el az azonosítókat. Ellenőrizd az Access ID-t, a Secretet és az adatközpontot.',
    error_cloud_expired: 'A Tuya-projekt felhős próbaideje lejárt. Az iot.tuya.com-on a projektnél (Cloud Services → IoT Core) ingyen meghosszabbítható.',
    error_cloud_unreachable: 'A vezérlő nem érte el a Tuya felhőt. Van internetkapcsolata?',
    error_cloud_timeout: 'A Tuya felhő nem válaszolt időben. Próbáld újra kicsit később.',
    error_cloud_no_devices: 'A projekthez még nincs eszköz kötve. Kösd össze az alkalmazás fiókodat a projekttel (3. lépés: Link App Account), majd próbáld újra.',
    errorOther: 'Nem sikerült: {error}',
  },
  en: {
    title: 'Connect a device',
    connectTitle: 'Connect {name}',
    backToList: 'Back to the list',
    intro: 'The {controller} controller listens on the home network and lists the devices it hears here. One whose key is known connects with one click; for the others there is a step-by-step guide.',
    loading: 'Loading the controller’s list…',
    noDriver: 'The Tuya driver is not installed on this controller (pip install tinytuya): it sees the devices but cannot connect them.',
    notListening: 'The controller cannot listen on the network (UDP port 6666/6667 is taken or blocked), so it sees no new devices.',
    visible: 'Visible now',
    visibleHint: 'Announced themselves on the network in the last half minute.',
    seenBefore: 'Seen before',
    seenBeforeHint: 'Not announcing now. Battery devices wake up only now and then; others may be switched off or unplugged.',
    keyOnly: 'Key known, not seen yet',
    keyOnlyHint: 'In the key file, but the controller has not heard them yet (e.g. a plug switched off, a battery sensor).',
    added: 'Already connected',
    elsewhere: 'Managed by another controller',
    elsewhereHint: 'A device is managed by one controller at a time. If this controller reaches it better, hand it over here.',
    managedBy: 'managed by {name}',
    handOverHere: 'Hand over here',
    nothing: 'The controller has not heard any device yet. Tuya devices announce themselves every few seconds: press Refresh.',
    unknownName: 'Unknown device', unknownTuya: 'Unknown Tuya device',
    keyKnown: 'key known',
    noKey: 'no key',
    seenAgo: 'seen {ago}',
    addOne: 'Connect',
    addGuided: 'Connect step by step',
    pairOne: 'Pair',
    byPairing: 'by pairing (code on the TV)',
    byBluetooth: 'Bluetooth, no key needed',
    byProxy: 'Through the Bluetooth proxy {name}, no key needed',
    byButton: 'with the bridge’s button',
    pressButton: 'Press the big button on top of the Hue Bridge, then click Connect within 30 seconds.',
    setupTitle: 'For this device',
    error_press_button: 'The bridge did not let the controller in: its button was not pressed. Press it and click Retry within 30 seconds.',
    notSupported: 'Not supported yet',
    addedChip: 'Connected',
    uploadKeys: 'Upload key file',
    cloudKeysList: 'Keys from the Tuya cloud',
    cloudKeysListHint: 'With the Tuya project’s Access ID and Secret the controller fetches the keys of every device of the linked accounts. A device already added that was paired again since (so “the key does not fit”) takes its new key by itself.',
    cloudKeysListResult: 'Keys of {imported} devices fetched.',
    cloudKeep: 'Keep it for cloud access',
    cloudKeepHint: 'The controller keeps the Access ID and the Secret (the browser never gets them back). Sleeping battery sensors and devices not visible now can then be added and followed through the Tuya cloud, and the app’s scenes run from here. It can be forgotten any time.',
    cloudKept: 'The controller keeps the Tuya account ({access_id}, {region}): devices not visible now can be added through the cloud, the app’s scenes as a “Tuya app scenes” device.',
    cloudKeptSimulated: 'The controller keeps the simulated Tuya account ({access_id}): it reaches no real device.',
    cloudForget: 'Forget',
    cloudForgotten: 'The controller forgot the Tuya account.',
    addCloud: 'Add through the cloud',
    connectCloud: 'The controller does not hear the device on the network now (a sleeping sensor shows up only now and then), but it can be added through the kept Tuya account: what it tells the cloud the controller sees, and once it shows up on the network the controller talks to it there.',
    error_cloud_not_kept: 'For this the controller has to keep the Tuya account (Keys from the Tuya cloud → Keep it for cloud access).',
    cloudKeysListAdopted: 'Keys of {imported} devices fetched; {adopted} device(s) already added took their new key.',
    uploadHint: 'The devices.json file of the tinytuya wizard: its keys are kept on this controller only.',
    imported: 'Keys of {imported} devices loaded.',
    importedSkipped: 'Keys of {imported} devices loaded, {skipped} entries skipped.',
    refresh: 'Refresh',
    listening: 'Listening to the network…',
    close: 'Close',
    stepGuide: 'Prepare the Tuya account',
    stepKey: 'Keys from the Tuya account',
    stepName: 'Name and settings',
    stepConnect: 'Connect',
    back: 'Back',
    next: 'Next',
    cancel: 'Cancel',
    visibleNow: 'Visible now',
    notVisibleNow: 'Not visible now · last seen {ago}',
    neverSeen: 'Not seen by the controller yet',
    guideIntro: 'Tuya devices talk on the home network with a secret key. The key is fetched once from the Tuya cloud through a free developer account; the controller does the fetching. After that it switches the device directly, without the cloud.',
    guideOnce: 'This is needed only once: the controller fetches the keys of all Tuya devices of your account, so your other devices connect with one click afterwards.',
    guide1Title: 'Tuya developer account',
    guide1: 'Open {link} and sign up (free). It does not have to be the same e-mail address as in the app.',
    guide2Title: 'Cloud project',
    guide2: 'On the left bar Cloud (1), in the menu Cloud Project → Project Management (2), then Create Cloud Project at the top right (3). Industry / development method: Smart Home; data center: Central Europe (the same region as your app account).',
    guide2Image: 'The Tuya developer site: the three clicks circled',
    enlarge: 'Click to enlarge',
    previousImage: 'Previous image',
    nextImage: 'Next image',
    imageCount: '{n} / {total}',
    guide3Image: 'The project’s Devices page: the four clicks circled',
    guide3Title: 'Link the app',
    guide3: 'Open the project (Open Project), then: Devices tab (1) → Link App Account (2) → Add App Account on the right (3) → Tuya App Account Authorization (4). Scan the QR code with the app your devices are in – Smart Life, Tuya Smart, or a maker’s own Tuya-based app (e.g. AENO): Me / Profile tab → scanner icon at the top right, then confirm on the phone. If the maker’s app does not scan it, the device has to be paired in the Smart Life app.',
    guide3b: 'The Tuya site then shows the Link App Account window: choose Automatic Link (Recommended) (5) and click OK (6). Your account then shows in the list, with your devices.',
    guide3bImage: 'The Link App Account window: Automatic Link and OK circled',
    guide4Title: 'The project’s credentials',
    guide4: 'On the project’s Overview tab (1), under Authorization Key: copy the Access ID (Client ID) with the copy icon (2); the Access Secret (Client Secret) shows when you click the eye icon (3), then copy it. Paste both here and the controller fetches the keys with them. It uses the secret for this one fetch only and does not store it.',
    guide4Image: 'The project’s Overview page: the Overview tab, copying the Access ID and showing the secret circled',
    guideWarning: 'Do not send the Access Secret or the keys to anyone. The key is kept on the controller; the central keeps an encrypted copy so the device can be handed to another controller.',
    deviceIdLabel: 'This device’s id',
    copy: 'Copy',
    copied: 'Copied',
    keyIntro: 'Upload the wizard’s devices.json file, or type this device’s key.',
    keyFileTitle: 'Upload devices.json',
    keyFileHint: 'Recommended: you get the keys of your other Tuya devices too.',
    or: 'or',
    keyManualTitle: 'Key by hand',
    keyField: 'Local key',
    keyHelp: 'The “key” field of this device in devices.json (16 characters).',
    showKey: 'Show key',
    hideKey: 'Hide key',
    keyFound: 'Found: the file has this device’s key.',
    keyMissing: 'The file was loaded ({imported} keys), but this device’s key is not in it. It may belong to another Tuya account (e.g. paired in a family member’s app).',
    nameField: 'Name',
    nameHelp: 'As it appears in the app (can be renamed later).',
    protect: 'Protected device: nobody can switch it',
    protectHelp: 'E.g. the plug a controller, the router or a computer runs from. Can be unlocked later in its settings.',
    summary: 'Check before connecting:',
    summaryName: 'Name',
    summaryController: 'Controller',
    summaryAddress: 'Network address',
    summaryKey: 'Key',
    keyFromFile: 'already known',
    keyTyped: 'typed by hand',
    summaryProtected: 'Protected',
    yes: 'yes',
    no: 'no',
    connectHint: 'The controller now connects to the device and reads its state. It does not switch it.',
    connectNotVisible: 'The controller does not hear this device now. If it is here, plug it in or switch it on, then press Search again.',
    connectOtherNetwork: 'If it is on another network (e.g. another building), this controller cannot reach it: a controller there is needed.',
    connectWaitingHint: 'You can also add it now: once it announces itself on this controller’s network, the controller tries it and, if the key fits, it goes online.',
    rescan: 'Search again',
    rescanning: 'Listening to the network…',
    addWaiting: 'Add, connect when it shows up',
    addressUnknown: 'not known yet',
    waitingTitle: '{name} added, waiting',
    waitingText: 'Once it announces itself on the {controller} network, the controller tries it and it goes online. Until then its card says “Waiting”.',
    connect: 'Try and connect',
    connecting: 'The controller is connecting to the device…',
    retry: 'Try again',
    error_auth_failed: 'The device is password protected, or the password given is wrong. Type its password and click Try again.',
    authFailedAccount: 'The device did not take the account: give (or correct) the e-mail address and password of its {account}, and click Try again.',
    authFailedKey: 'The device asks for this: {account}. Give it (or correct it), and click Try again.',
    devicePassword: 'The device’s password', devicePasswordHint: 'The password set on the Shelly’s own page (user: admin). The controller keeps it; it is never shown.',
    simulatedChip: 'Simulated',
    simulatedKey: 'A simulated device: its local key (what the Tuya account would give for a real one) is this. Type it below.',
    simulatedCloud: 'Or from the simulated Tuya cloud',
    simulatedCloudHint: 'A real device’s key is fetched with the Tuya project’s Access ID and Secret; a simulated one’s with these simulated ones. The key need not be typed then.',
    tuyaId: 'Tuya id (in a key file: id)',
    simulatedPassword: 'A simulated device, password protected. Its password (what you would have set on the Shelly’s page):',
    simulatedAccount: 'A simulated device, bound to an account. Its account ({account}, what you would use in the maker’s app):',
    simulatedSecret: 'A simulated device. If it asks: {account}',
    simulatedCode: 'the verification code it “sends”:',
    simulatedPress: 'Press the bridge’s button (simulated)', simulatedPressed: 'The button is pressed: now click Connect.',
    toKey: 'Back to the key',
    keyAgain: 'Fetch the key again',
    successTitle: '{name} connected',
    successText: 'It is on the {controller} card now. You can switch it, and see its power use in its full view.',
    another: 'Connect another device',
    done: 'Done',
    addedNotice: '“{name}” connected.',
    errorTitle: 'It could not be connected',
    error_verify_code: 'The maker sent a code by e-mail or SMS to check you own the account: type it in the Verification code field and try again.',
    error_captcha_needed: 'The maker asks for a captcha: type the characters in the picture into the Captcha field and try again.',
    error_not_in_account: 'This device is not in the account given. It may be in another account (e.g. a family member’s).',
    error_wrong_key: 'The key does not fit this device. It may have been paired again since (it gets a new key then), or it is another device’s key. Fetch the key again with “Fetch the key again”; if the device was paired from another account (e.g. a family member’s phone), link that account to the Tuya project too.',
    error_unreachable: 'The device did not answer. Check that it is plugged in and on the same network as the controller. If the Smart Life app is open nearby, close it and try again.',
    error_not_visible: 'The controller does not hear the device on the network now. Plug it in or switch it on, wait a few seconds and try again.',
    error_key_required: 'This device needs its local key.',
    error_invalid_key: 'The local key is exactly 16 characters.',
    error_already_added: 'This device is already connected.',
    error_driver_unavailable: 'The Tuya driver is not installed on this controller.',
    error_invalid_file: 'This is not the devices.json file of the tinytuya wizard.',
    error_no_keys: 'No device keys were found in the file.',
    error_invalid_name: 'The name is 1–80 characters.',
    error_controller_offline: 'The controller is offline.',
    cloudTitle: 'Fetch the keys from the Tuya account',
    cloudHint: 'Paste the project’s two credentials. The controller uses the secret for this one fetch only and does not store it.',
    accessId: 'Access ID (Client ID)',
    accessSecret: 'Access Secret (Client Secret)',
    region: 'Data center',
    region_eu: 'Central Europe',
    'region_eu-w': 'Western Europe',
    region_us: 'America (west)',
    'region_us-e': 'America (east)',
    region_in: 'India',
    region_sg: 'Singapore',
    region_cn: 'China',
    regionHelp: 'The one chosen when the project was created (in Hungary usually Central Europe).',
    fetchKeys: 'Fetch the keys',
    fetching: 'The controller is fetching the keys…',
    cloudFound: 'Found: the controller fetched the keys of {imported} devices, this one included.',
    cloudMissing: 'The controller fetched the keys of {imported} devices, but this device is not among them. It may be paired in another Tuya account (e.g. a family member’s app): link that account to the project too.',
    advanced: 'Advanced: upload devices.json or type the key',
    advancedHint: 'If you already ran the tinytuya wizard on a computer, its devices.json file can be uploaded too:',
    error_invalid_credentials: 'The Access ID or Access Secret does not look right: both are letters and digits.',
    error_cloud_auth: 'Tuya did not accept the credentials. Check the Access ID, the Secret and the data center.',
    error_cloud_expired: 'The free trial of the Tuya project’s cloud service has ended. It can be extended for free at iot.tuya.com (Cloud Services → IoT Core).',
    error_cloud_unreachable: 'The controller could not reach the Tuya cloud. Does it have internet access?',
    error_cloud_timeout: 'The Tuya cloud did not answer in time. Try again a little later.',
    error_cloud_no_devices: 'No devices are linked to the project yet. Link your app account to the project (step 3: Link App Account), then try again.',
    errorOther: 'It did not work: {error}',
  },
});

const LISTEN_SECONDS = 7;
// Screenshots of the Tuya developer site with the clicks circled (project names blurred).
const GUIDE_CREATE_IMAGE = '/guide/tuya-create-project.png';
const GUIDE_LINK_IMAGE = '/guide/tuya-link-app.png';
const GUIDE_CONFIRM_IMAGE = '/guide/tuya-link-confirm.png';
const GUIDE_CREDENTIALS_IMAGE = '/guide/tuya-credentials.png';
const MIN_REFRESH_MS = 3000;

// Tuya cloud data centres, as the controller names them (the first is the default here, in Hungary).
const REGIONS = ['eu', 'eu-w', 'us', 'us-e', 'in', 'sg', 'cn'] as const;
type Credentials = { access_id: string; access_secret: string; region: string; keep?: boolean };

type Text = Translate<keyof typeof messages.hu>;
type Step = 'key' | 'name' | 'connect';

function errorCode(reason: unknown) {
  return reason instanceof ApiError ? reason.code : undefined;
}

function errorText(t: Text, reason: unknown) {
  const code = errorCode(reason);
  if (code && `error_${code}` in messages.hu) return t(`error_${code}` as 'error_wrong_key');
  return t('errorOther', { error: reason instanceof Error ? reason.message : String(reason) });
}

function useAgo() {
  const { language } = useI18n();
  return (seconds: number | null) => {
    if (seconds === null) return '';
    const diff = Math.round(seconds - Date.now() / 1000);
    const format = new Intl.RelativeTimeFormat(language === 'hu' ? 'hu' : 'en', { numeric: 'auto' });
    const abs = Math.abs(diff);
    return abs < 60 ? format.format(diff, 'second') : abs < 3600 ? format.format(Math.round(diff / 60), 'minute')
      : abs < 86400 ? format.format(Math.round(diff / 3600), 'hour') : format.format(Math.round(diff / 86400), 'day');
  };
}

/** Reads a devices.json file the user picked; throws an ApiError("invalid_file") for anything else. */
async function readKeyFile(file: File): Promise<unknown[]> {
  let entries: unknown;
  try {
    entries = JSON.parse(await file.text());
  } catch {
    throw new ApiError('invalid file', 400, 'invalid_file');
  }
  if (!Array.isArray(entries)) throw new ApiError('invalid file', 400, 'invalid_file');
  return entries;
}

/** Admins: devices a controller sees on its network, and connecting one of them step by step. */
export function AddDeviceDialog({ open, target, controllerName, api, onClose, onNotice, onHandOverHere }: {
  open: boolean; target: string; controllerName: string; api: CentralApi; onClose: () => void; onNotice: (text: string) => void;
  /** A device another controller manages: hand it over to this one (the handover dialog). */
  onHandOverHere?: (device: DiscoveredDevice) => void;
}) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const ago = useAgo();
  const theme = useTheme();
  const phone = useMediaQuery(theme.breakpoints.down('sm'));
  const [discovery, setDiscovery] = useState<Discovery>();
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [listening, setListening] = useState(false);
  const listeningRef = useRef(false);
  // The device being connected (its address); its details follow the controller's latest list.
  const [chosen, setChosen] = useState<DiscoveredDevice>();
  const fileInput = useRef<HTMLInputElement>(null);
  const [cloudOpen, setCloudOpen] = useState(false);

  const load = useCallback(() => {
    if (!api.discoverDevices) return;
    // A fresh listen running now answers better than this regular look.
    api.discoverDevices(target)
      .then(result => { setDiscovery(current => listeningRef.current ? current : result); setError(''); },
        reason => setError(errorText(t, reason)));
  }, [api, target, t]);

  // Refresh: the controller listens afresh (devices announce themselves every ~5 s), then answers.
  function listenNow() {
    if (!api.discoverDevices || listeningRef.current) return;
    listeningRef.current = true;
    setListening(true);
    // At least MIN_REFRESH_MS of "listening" even when the answer is quick (e.g. it joined a running listen),
    // so a click visibly does something and cannot be repeated right away.
    const minimum = new Promise(resolve => window.setTimeout(resolve, MIN_REFRESH_MS));
    Promise.allSettled([api.discoverDevices(target, LISTEN_SECONDS), minimum]).then(([outcome]) => {
      if (outcome.status === 'fulfilled') {
        setDiscovery(outcome.value);
        setError('');
      } else {
        setError(errorText(t, outcome.reason));
      }
      listeningRef.current = false;
      setListening(false);
    });
  }

  useEffect(() => {
    if (!open) return;
    setChosen(undefined);
    setInfo('');
    load();
    // New announcements arrive every few seconds: the list follows them while the dialog is open.
    const timer = window.setInterval(load, 8000);
    return () => window.clearInterval(timer);
  }, [open, load]);

  /** Sends the keys of a devices.json file to the controller; the list is reloaded. */
  const importKeys = useCallback(async (file: File) => {
    if (!api.importDeviceKeys) throw new ApiError('unavailable', 501, 'unavailable');
    const result = await api.importDeviceKeys(target, await readKeyFile(file));
    if (api.discoverDevices) setDiscovery(await api.discoverDevices(target));
    return result;
  }, [api, target]);

  /** A fresh listen (at least MIN_REFRESH_MS long); the list follows it. */
  const rescan = useCallback(async () => {
    if (!api.discoverDevices) return;
    const [result] = await Promise.all([api.discoverDevices(target, LISTEN_SECONDS),
      new Promise(resolve => window.setTimeout(resolve, MIN_REFRESH_MS))]);
    setDiscovery(result);
  }, [api, target]);

  /** The controller fetches the account's keys from the Tuya cloud; the list is reloaded. */
  const fetchCloudKeys = useCallback(async (credentials: Credentials) => {
    if (!api.cloudDeviceKeys) throw new ApiError('unavailable', 501, 'unavailable');
    const result = await api.cloudDeviceKeys(target, credentials);
    if (api.discoverDevices) setDiscovery(await api.discoverDevices(target));
    return result;
  }, [api, target]);

  /** The controller forgets the Tuya cloud account it kept. */
  async function forgetCloud() {
    if (!api.cloudForget) return;
    setError('');
    try {
      await api.cloudForget(target);
      setInfo(t('cloudForgotten'));
      if (api.discoverDevices) setDiscovery(await api.discoverDevices(target));
    } catch (reason) {
      setError(errorText(t, reason));
    }
  }

  const [importing, setImporting] = useState(false);
  const [waiting, setWaiting] = useState<ImportedHome>();
  const { t: account } = useAccountText();

  async function uploadFromList(file: File | undefined) {
    if (!file) return;
    setError('');
    setInfo('');
    try {
      const result = await importKeys(file);
      setInfo(result.skipped ? t('importedSkipped', result) : t('imported', result));
    } catch (reason) {
      setError(errorText(t, reason));
    }
  }

  const devices = discovery?.devices ?? [];
  const current = chosen && (devices.find(item => item.address === chosen.address) ?? chosen);
  const groups: { id: string; title: string; hint?: string; items: DiscoveredDevice[] }[] = [
    { id: 'visible', title: t('visible'), hint: t('visibleHint'), items: easyFirst(devices.filter(item => !item.device_id && !item.managed_by && item.visible)) },
    { id: 'before', title: t('seenBefore'), hint: t('seenBeforeHint'), items: easyFirst(devices.filter(item => !item.device_id && !item.managed_by && !item.visible && item.last_seen !== null)) },
    { id: 'key', title: t('keyOnly'), hint: t('keyOnlyHint'), items: easyFirst(devices.filter(item => !item.device_id && !item.managed_by && item.last_seen === null)) },
    { id: 'elsewhere', title: t('elsewhere'), hint: t('elsewhereHint'), items: devices.filter(item => item.managed_by) },
    { id: 'added', title: t('added'), items: devices.filter(item => item.device_id) },
  ];
  const canAdd = !!discovery?.driver_available;

  async function openImport() {
    setWaiting(await api.waitingHome?.().catch(() => null) ?? undefined);
    setImporting(true);
  }

  return (
    // Escape and the backdrop go back to the list from a device's steps; only the list closes the dialog.
    <Dialog open={open} onClose={() => (chosen ? setChosen(undefined) : onClose())} fullWidth maxWidth="sm" scroll="paper"
      fullScreen={phone}>
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1, pr: 2 }}>
        {chosen && (
          <Tooltip title={t('backToList')}>
            <IconButton edge="start" aria-label={t('backToList')} onClick={() => setChosen(undefined)}><ArrowBack /></IconButton>
          </Tooltip>
        )}
        <Box component="span" sx={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {current ? t('connectTitle', { name: current.name ?? (current.product ? driverModelName(current.driver, current.product, language) : null) ?? t(current.driver === 'tuya' ? 'unknownTuya' : 'unknownName') }) : t('title')}
        </Box>
      </DialogTitle>
      {current?.pairing ? (
        <TvPairFlow key={current.address} device={current} target={target} api={api} onBackToList={() => setChosen(undefined)}
          onConnected={name => { onNotice(t('addedNotice', { name })); load(); }} onDone={onClose} />
      ) : current ? (
        <ConnectFlow key={current.address} device={current} target={target} controllerName={controllerName} api={api} t={t}
          importKeys={importKeys} fetchCloudKeys={fetchCloudKeys} rescan={rescan} onBackToList={() => setChosen(undefined)}
          onConnected={name => { onNotice(t('addedNotice', { name })); load(); }}
          onDone={onClose} />
      ) : (
        <>
          <DialogContent dividers>
            <input ref={fileInput} type="file" accept=".json,application/json" hidden
              onChange={event => { const file = event.target.files?.[0]; event.target.value = ''; void uploadFromList(file); }} />
            {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}
            {info && <Alert severity="success" sx={{ mb: 2 }} onClose={() => setInfo('')}>{info}</Alert>}
            <Typography color="text.secondary" mb={2}>{t('intro', { controller: controllerName })}</Typography>
            {discovery && !discovery.driver_available && <Alert severity="warning" sx={{ mb: 2 }}>{t('noDriver')}</Alert>}
            {discovery && !discovery.listening && <Alert severity="warning" sx={{ mb: 2 }}>{t('notListening')}</Alert>}
            {!discovery && !error && (
              <Stack direction="row" spacing={1.5} alignItems="center"><CircularProgress size={20} /><Typography>{t('loading')}</Typography></Stack>
            )}
            {discovery?.cloud_kept && (
              <Alert severity="info" sx={{ mb: 2 }} data-testid="cloud-kept" action={api.cloudForget ? (
                <Button color="inherit" size="small" onClick={() => void forgetCloud()}>{t('cloudForget')}</Button>) : undefined}>
                {t(discovery.cloud_kept.simulated ? 'cloudKeptSimulated' : 'cloudKept',
                  { access_id: discovery.cloud_kept.access_id, region: discovery.cloud_kept.region })}
              </Alert>
            )}
            {cloudOpen && (
              <Box component="section" mb={2} data-testid="cloud-keys-list">
                <Typography variant="subtitle1" component="h3" fontWeight={600}>{t('cloudKeysList')}</Typography>
                <Typography variant="body2" color="text.secondary">{t('cloudKeysListHint')}</Typography>
                <Stack spacing={2} sx={{ mt: 1.5 }}>
                  <CloudKeysForm t={t} api={api} fetchCloudKeys={fetchCloudKeys} onFetched={result => {
                    setCloudOpen(false);
                    setInfo(result.adopted ? t('cloudKeysListAdopted', { imported: result.imported, adopted: result.adopted })
                      : t('cloudKeysListResult', { imported: result.imported }));
                  }} />
                </Stack>
              </Box>
            )}
            {discovery && devices.length === 0 && <Typography color="text.secondary">{t('nothing')}</Typography>}
            {groups.filter(group => group.items.length > 0).map(group => (
              <Box key={group.id} component="section" mb={2}>
                <Typography variant="subtitle1" component="h3" fontWeight={600}>{group.title}</Typography>
                {group.hint && <Typography variant="body2" color="text.secondary">{group.hint}</Typography>}
                <List dense disablePadding>
                  {group.items.map(item => (
                    <ListItem key={item.address} data-address={item.address} disableGutters secondaryAction={
                      item.device_id ? <Chip size="small" color="success" variant="outlined" label={t('addedChip')} />
                        : item.managed_by ? (
                          onHandOverHere && item.visible
                            ? <Button size="small" variant="outlined" onClick={() => onHandOverHere(item)}>{t('handOverHere')}</Button>
                            : <Chip size="small" variant="outlined" label={t('managedBy', { name: item.managed_by.name })} />
                        )
                        : !item.supported ? <Chip size="small" variant="outlined" label={t('notSupported')} />
                          : item.pairing ? (
                            <Button size="small" variant="outlined" sx={QUIET_ACTION} disabled={!item.visible || !api.startTvPairing}
                              onClick={() => setChosen(item)}>
                              {t('pairOne')}
                            </Button>
                          ) : (
                            <Button size="small" variant="outlined" sx={QUIET_ACTION} disabled={!canAdd}
                              onClick={() => setChosen(item)}>
                              {item.key_known ? t('addOne') : t('addGuided')}
                            </Button>
                          )
                    } sx={{ pr: wideAction(item) ? { xs: 15, sm: 22 } : { xs: 13, sm: 17 } }}>
                      <ListItemIcon sx={{ minWidth: 32 }}>
                        {item.pairing ? <TvOutlined /> : item.kind === 'climate' ? <AcUnitOutlined /> : item.kind === 'baby_swing' ? <ChildFriendlyOutlined /> : item.kind === 'vacuum' ? <CleaningServicesOutlined /> : item.kind === 'key_finder' ? <KeyOutlined /> : item.supported ? <PowerOutlined /> : <SensorsOutlined />}
                      </ListItemIcon>
                      {/* How hard connecting it is: its own column, the same place in every row. */}
                      <Box sx={{ width: 28, flexShrink: 0, display: 'flex', justifyContent: 'flex-start', mr: 1.5 }}>
                        {!item.device_id && !item.managed_by && item.supported && <DifficultyChip driver={item.driver} model={item.model ?? item.product} column />}
                      </Box>
                      <ListItemText primary={<>
                          {item.name ?? (item.product ? driverModelName(item.driver, item.product, language) : null) ?? t(item.driver === 'tuya' ? 'unknownTuya' : 'unknownName')}
                          {item.simulated && <Chip size="small" variant="outlined" color="info" label={t('simulatedChip')} sx={{ ml: 1, height: 20 }} />}
                        </>}
                        secondary={[item.managed_by ? t('managedBy', { name: item.managed_by.name }) : null,
                          // Its model, unless the name says the same ("KIVI 4K Android TV" twice).
                          item.name && item.product && driverModelName(item.driver, item.product, language) !== item.name
                            ? driverModelName(item.driver, item.product, language) : null, item.ip,
                          item.managed_by ? null : item.pairing ? t('byPairing') : item.ble ? (item.via ? t('byProxy', { name: item.via }) : t('byBluetooth')) : item.press_button ? t('byButton') : item.key_known ? t('keyKnown') : t('noKey'),
                          item.last_seen !== null && !item.visible ? t('seenAgo', { ago: ago(item.last_seen) }) : null]
                          .filter(Boolean).join(' · ')} />
                    </ListItem>
                  ))}
                </List>
              </Box>
            ))}
            {discovery && api.readHomeBackup && (importing ? (
              <Box component="section" mb={2}>
                <Typography variant="subtitle1" component="h3" fontWeight={600}>{account('haTitle')}</Typography>
                <Typography variant="body2" color="text.secondary" mb={2}>{account('haHint')}</Typography>
                <HomeImport api={api} target={target} waiting={waiting} onBack={() => setImporting(false)} onDone={() => { setImporting(false); load(); }} />
              </Box>
            ) : <Button size="small" sx={{ mb: 2 }} onClick={() => void openImport()}>{account('setupFromHa')}</Button>)}
            {discovery && (
              <AddByAddress target={target} drivers={discovery.manual} api={api}
                onAdded={name => { onNotice(t('addedNotice', { name })); load(); }} />
            )}
            {discovery && (
              <SimulateDevice target={target} simulators={discovery.simulators} api={api}
                placed={devices.filter(item => item.simulated && !item.device_id)} onPlaced={load}
                onAdded={name => { onNotice(t('addedNotice', { name })); load(); }} />
            )}
          </DialogContent>
          <DialogActions sx={{ flexWrap: 'wrap', gap: 1 }}>
            <Button startIcon={<UploadFileOutlined />} onClick={() => fileInput.current?.click()} title={t('uploadHint')}
              disabled={!api.importDeviceKeys} sx={{ mr: 'auto' }}>
              {t('uploadKeys')}
            </Button>
            <Button startIcon={<CloudDownloadOutlined />} onClick={() => setCloudOpen(open => !open)} disabled={!api.cloudDeviceKeys}>
              {t('cloudKeysList')}
            </Button>
            <Button onClick={listenNow} disabled={listening} startIcon={listening ? <CircularProgress size={16} /> : undefined}>
              {listening ? t('listening') : t('refresh')}
            </Button>
            <Button onClick={onClose}>{t('close')}</Button>
          </DialogActions>
        </>
      )}
    </Dialog>
  );
}

/** The Tuya project's Access ID and Secret: the controller fetches every device key of the linked accounts with
 * them (the secret is used once, kept nowhere). Used for a new device's key and, from the list, for devices already
 * added that were paired again (they take their new key by themselves). */
function CloudKeysForm({ t, api, fetchCloudKeys, onFetched }: {
  t: Text; api: CentralApi;
  fetchCloudKeys: (credentials: Credentials) => Promise<{ imported: number; skipped: number; adopted?: number }>;
  onFetched: (result: { imported: number; skipped: number; adopted?: number }) => void;
}) {
  const [accessId, setAccessId] = useState('');
  const [secret, setSecret] = useState('');
  const [showSecret, setShowSecret] = useState(false);
  const [region, setRegion] = useState<string>(REGIONS[0]);
  const [fetching, setFetching] = useState(false);
  const [keep, setKeep] = useState(false);
  const [cloudError, setCloudError] = useState('');
  // Not password fields: the browser would fill in the Perecix Home sign-in there; the secret is masked instead.
  const masked = (shown: boolean) => ({ spellCheck: false, 'data-lpignore': 'true', 'data-1p-ignore': 'true',
    style: { fontFamily: 'monospace', ...(shown ? {} : { WebkitTextSecurity: 'disc' }) } });

  async function fetchKeys() {
    setFetching(true);
    setCloudError('');
    try {
      onFetched(await fetchCloudKeys({ access_id: accessId.trim(), access_secret: secret.trim(), region, ...(keep ? { keep: true } : {}) }));
      setSecret('');  // used once: not kept in the page either
    } catch (reason) {
      setCloudError(errorText(t, reason));
    } finally {
      setFetching(false);
    }
  }

  return (
    <>
            <TextField label={t('accessId')} value={accessId} onChange={event => setAccessId(event.target.value)} fullWidth
              name="tuya-access-id" autoComplete="off" inputProps={masked(true)} />
            <TextField label={t('accessSecret')} value={secret} onChange={event => setSecret(event.target.value)} fullWidth
              name="tuya-access-secret" autoComplete="off" inputProps={masked(showSecret)}
              InputProps={{ endAdornment: (
                <InputAdornment position="end">
                  <IconButton aria-label={showSecret ? t('hideKey') : t('showKey')} onClick={() => setShowSecret(value => !value)} edge="end">
                    {showSecret ? <VisibilityOffOutlined /> : <VisibilityOutlined />}
                  </IconButton>
                </InputAdornment>
              ) }} />
            <TextField select label={t('region')} value={region} onChange={event => setRegion(event.target.value)}
              helperText={t('regionHelp')} sx={{ maxWidth: 360 }}>
              {REGIONS.map(item => <MenuItem key={item} value={item}>{t(`region_${item}` as 'region_eu')}</MenuItem>)}
            </TextField>
            <FormControlLabel sx={{ alignItems: 'flex-start' }} control={<Checkbox checked={keep} onChange={event => setKeep(event.target.checked)} />}
              label={<Box sx={{ pt: 1 }}><Typography>{t('cloudKeep')}</Typography>
                <Typography variant="body2" color="text.secondary">{t('cloudKeepHint')}</Typography></Box>} />
            <Box>
              <Button variant="contained" onClick={() => void fetchKeys()}
                disabled={fetching || !accessId.trim() || !secret.trim() || !api.cloudDeviceKeys}
                startIcon={fetching ? <CircularProgress size={16} color="inherit" /> : undefined}>
                {fetching ? t('fetching') : t('fetchKeys')}
              </Button>
            </Box>
            {cloudError && <Alert severity="error">{cloudError}</Alert>}
    </>
  );
}

/** One device, step by step: (how to get the key, the key,) name and settings, connecting. */
/** The rows' buttons are outlined (many filled buttons weigh on the list); one fills when it is pointed at. */
const QUIET_ACTION = { '&:hover': { bgcolor: 'primary.main', color: 'primary.contrastText', borderColor: 'primary.main' } };
const DIFFICULTY_ORDER = { easy: 0, medium: 1, hard: 2 } as const;

/** In a group, the easy ones first (a user starts with what works at once), the rest in their order. */
function easyFirst(items: DiscoveredDevice[]) {
  const rank = (item: DiscoveredDevice) => item.supported
    ? DIFFICULTY_ORDER[driverDifficulty(item.driver, item.model ?? item.product)?.level ?? 'medium'] : 3;
  return items.map((item, index) => ({ item, index })).sort((a, b) => rank(a.item) - rank(b.item) || a.index - b.index).map(entry => entry.item);
}

/** A row whose button is the long one ("Csatlakoztatás lépésenként", a handover): it keeps more room on the right. */
function wideAction(item: DiscoveredDevice) {
  return !item.device_id && !item.pairing && item.supported && (!item.key_known || !!item.managed_by);
}

function ConnectFlow({ device, target, controllerName, api, t, importKeys, fetchCloudKeys, rescan, onBackToList, onConnected, onDone }: {
  device: DiscoveredDevice; target: string; controllerName: string; api: CentralApi; t: Text;
  importKeys: (file: File) => Promise<{ imported: number; skipped: number }>;
  fetchCloudKeys: (credentials: Credentials) => Promise<{ imported: number; skipped: number; adopted?: number }>;
  rescan: () => Promise<void>;
  onBackToList: () => void; onConnected: (name: string) => void; onDone: () => void;
}) {
  const ago = useAgo();
  // The steps are fixed when the flow starts: a key found later only fills the key step.
  const { language } = useI18n();
  const [steps, setSteps] = useState<Step[]>(() => (device.key_known ? ['name', 'connect'] : ['key', 'name', 'connect']));

  /** The known key no longer fits (the device was paired again, it got a new one): fetch the keys again. */
  function refetchKey() {
    setSteps(['key', 'name', 'connect']);
    setIndex(0);
    setReached(0);
    setStatus('idle');
    setFailure(undefined);
  }
  const [index, setIndex] = useState(0);
  const [reached, setReached] = useState(0);
  const [key, setKey] = useState('');
  const [showKey, setShowKey] = useState(false);
  const [fileResult, setFileResult] = useState<{ imported: number } | null>(null);
  const [fileError, setFileError] = useState('');
  const [cloudResult, setCloudResult] = useState<{ imported: number } | null>(null);
  const [name, setName] = useState(device.name ?? '');
  const [protect, setProtect] = useState(false);
  // A device that asks for its own password (a Shelly with authentication): asked when the controller says so.
  const [password, setPassword] = useState('');
  // A device bound to its maker's account (e.g. the TP-Link ID): its e-mail address and password, asked the same way.
  const account = driverAccount(device.driver, language);
  const [accountValue, setAccountValue] = useState<AccountValue>({ username: '', password: '' });
  const accountLogin = driverAccountLogin(device.driver);
  const accountGiven = !!account && accountReady(accountValue, accountLogin);
  const [showPassword, setShowPassword] = useState(false);
  const [status, setStatus] = useState<'idle' | 'working' | 'done' | 'error'>('idle');
  const [failure, setFailure] = useState<{ code?: string; text: string; hint?: AccountHint }>();
  const fileInput = useRef<HTMLInputElement>(null);
  const step = steps[index];
  const keyFromFile = device.key_known;
  const keyReady = keyFromFile || key.trim().length === 16;

  // A key file uploaded in the key step brings the device's name with it (once; a cleared name stays cleared).
  const prefilled = useRef(!!device.name);
  useEffect(() => {
    if (device.name && !prefilled.current) {
      prefilled.current = true;
      setName(current => current || device.name!);
    }
  }, [device.name]);

  const go = (next: number) => {
    setIndex(next);
    setReached(value => Math.max(value, next));
    if (status === 'error') setStatus('idle');
  };
  const back = () => (index === 0 ? onBackToList() : go(index - 1));

  async function upload(file: File | undefined) {
    if (!file) return;
    setFileError('');
    setFileResult(null);
    try {
      setFileResult(await importKeys(file));
    } catch (reason) {
      setFileError(errorText(t, reason));
    }
  }

  const [rescanning, setRescanning] = useState(false);
  const [addedWaiting, setAddedWaiting] = useState(false);

  async function searchAgain() {
    setRescanning(true);
    try {
      await rescan();
    } catch (reason) {
      setStatus('error');
      setFailure({ code: errorCode(reason), text: errorText(t, reason) });
    } finally {
      setRescanning(false);
    }
  }

  // A simulated Hue Bridge: its button is pressed from here (the real one's is on top of the bridge).
  const [pressed, setPressed] = useState(false);
  async function pressSimulated() {
    if (!api.simulateEvent) return;
    try {
      await api.simulateEvent(target, { address: device.address, action: 'link_button' });
      setPressed(true);
    } catch (reason) {
      setStatus('error');
      setFailure({ code: errorCode(reason), text: errorText(t, reason), hint: reason instanceof ApiError ? reason.hint : undefined });
    }
  }

  async function connect(waiting = false) {
    if (!api.addDevice) return;
    setStatus('working');
    setFailure(undefined);
    try {
      await api.addDevice(target, { address: device.address, name: name.trim(), protected: protect,
        ...(accountGiven ? { key: accountKey(accountValue) } : password ? { key: password } : keyFromFile ? {} : { key: key.trim() }),
        ...(waiting ? { waiting: true } : {}) });
      setAddedWaiting(waiting);
      setStatus('done');
      onConnected(name.trim());
    } catch (reason) {
      setStatus('error');
      setFailure({ code: errorCode(reason), text: errorText(t, reason), hint: reason instanceof ApiError ? reason.hint : undefined });
    }
  }

  const stepLabel = { key: t('stepKey'), name: t('stepName'), connect: t('stepConnect') };
  const canNext = (step === 'key' && keyReady) || (step === 'name' && name.trim().length > 0);
  const locked = status === 'working' || status === 'done';

  let body: ReactNode;
  // Not password fields: the browser would fill in the Perecix Home sign-in there; the secret is masked instead.
  const masked = (shown: boolean) => ({ spellCheck: false, 'data-lpignore': 'true', 'data-1p-ignore': 'true',
    style: { fontFamily: 'monospace', ...(shown ? {} : { WebkitTextSecurity: 'disc' }) } });
  const cloudForm = (
          <Stack spacing={2} sx={{ mt: 1.5 }}>
            <CloudKeysForm t={t} api={api} fetchCloudKeys={fetchCloudKeys} onFetched={setCloudResult} />
            {cloudResult && keyFromFile && <Alert severity="success">{t('cloudFound', cloudResult)}</Alert>}
            {cloudResult && !keyFromFile && <Alert severity="warning">{t('cloudMissing', cloudResult)}</Alert>}
          </Stack>
  );
  if (step === 'key' && device.simulated) {
    // A simulated plug: no account to get the key from, it is shown here (what the real one's account would give).
    body = (
      <Stack spacing={2}>
        <Alert severity="info">{t('simulatedKey')}</Alert>
        {device.hints?.key && <CopyLine label={t('keyField')} text={device.hints.key} t={t} />}
        <TextField label={t('keyField')} value={key} onChange={event => setKey(event.target.value)} fullWidth
          name="tuya-local-key" helperText={t('keyHelp')} autoComplete="off" inputProps={{ maxLength: 16, ...masked(showKey) }}
          InputProps={{ endAdornment: (
            <InputAdornment position="end">
              <IconButton aria-label={showKey ? t('hideKey') : t('showKey')} onClick={() => setShowKey(value => !value)} edge="end">
                {showKey ? <VisibilityOffOutlined /> : <VisibilityOutlined />}
              </IconButton>
            </InputAdornment>
          ) }} />
        {device.hints?.cloud_access_id && device.hints.cloud_secret && (
          <Box data-testid="simulated-cloud">
            <Typography variant="subtitle2">{t('simulatedCloud')}</Typography>
            <Typography variant="body2" color="text.secondary" mb={1}>{t('simulatedCloudHint')}</Typography>
            <Stack spacing={1}>
              <CopyLine label={t('accessId')} text={device.hints.cloud_access_id} t={t} />
              <CopyLine label={t('accessSecret')} text={device.hints.cloud_secret} t={t} />
              {device.hints.tuya_id && <CopyLine label={t('tuyaId')} text={device.hints.tuya_id} t={t} />}
            </Stack>
            <Stack spacing={2} sx={{ mt: 1.5 }}>
              <CloudKeysForm t={t} api={api} fetchCloudKeys={fetchCloudKeys} onFetched={setCloudResult} />
              {cloudResult && keyFromFile && <Alert severity="success">{t('cloudFound', cloudResult)}</Alert>}
              {cloudResult && !keyFromFile && <Alert severity="warning">{t('cloudMissing', cloudResult)}</Alert>}
            </Stack>
          </Box>
        )}
      </Stack>
    );
  } else if (step === 'key') {
    body = (
      <Stack spacing={2}>
        <Guide t={t} form={cloudForm} />
        {keyFromFile && !cloudResult && <Alert severity="success">{t('keyFound')}</Alert>}
        <Accordion disableGutters variant="outlined" sx={{ '&:before': { display: 'none' } }}>
          <AccordionSummary expandIcon={<ExpandMore />}>
            <Typography>{t('advanced')}</Typography>
          </AccordionSummary>
          <AccordionDetails>
            <Stack spacing={1.5}>
              <Typography variant="body2" color="text.secondary">{t('advancedHint')}</Typography>
              <CopyLine text="pip install tinytuya" t={t} />
              <CopyLine text="python -m tinytuya wizard" t={t} />
              <CopyLine label={t('deviceIdLabel')} text={device.address} t={t} />
              <input ref={fileInput} type="file" accept=".json,application/json" hidden
                onChange={event => { const file = event.target.files?.[0]; event.target.value = ''; void upload(file); }} />
              <Box>
                <Button variant="outlined" startIcon={<UploadFileOutlined />} onClick={() => fileInput.current?.click()}>
                  {t('uploadKeys')}
                </Button>
              </Box>
              {fileError && <Alert severity="error">{fileError}</Alert>}
              {!keyFromFile && fileResult && <Alert severity="warning">{t('keyMissing', fileResult)}</Alert>}
              {!keyFromFile && (
                <>
                  <Divider><Typography variant="body2" color="text.secondary">{t('or')}</Typography></Divider>
                  <TextField label={t('keyField')} value={key} onChange={event => setKey(event.target.value)} fullWidth
                    name="tuya-local-key" helperText={t('keyHelp')} autoComplete="off"
                    inputProps={{ maxLength: 16, ...masked(showKey) }}
                    InputProps={{ endAdornment: (
                      <InputAdornment position="end">
                        <IconButton aria-label={showKey ? t('hideKey') : t('showKey')} onClick={() => setShowKey(value => !value)} edge="end">
                          {showKey ? <VisibilityOffOutlined /> : <VisibilityOutlined />}
                        </IconButton>
                      </InputAdornment>
                    ) }} />
                </>
              )}
            </Stack>
          </AccordionDetails>
        </Accordion>
      </Stack>
    );
  } else if (step === 'name') {
    body = (
      <Stack spacing={2.5}>
        <TextField label={t('nameField')} value={name} onChange={event => setName(event.target.value)} helperText={t('nameHelp')}
          inputProps={{ maxLength: 80 }} autoFocus required fullWidth />
        <FormControlLabel sx={{ alignItems: 'flex-start' }}
          control={<Checkbox checked={protect} onChange={event => setProtect(event.target.checked)} sx={{ mt: -0.75 }} />}
          label={<><Typography>{t('protect')}</Typography><Typography variant="body2" color="text.secondary">{t('protectHelp')}</Typography></>} />
      </Stack>
    );
  } else if (status === 'done') {
    body = (
      <Stack alignItems="center" spacing={1.5} sx={{ py: 3, textAlign: 'center' }}>
        <CheckCircleOutline color="success" sx={{ fontSize: 64 }} />
        <Typography variant="h6" component="p">{t(addedWaiting ? 'waitingTitle' : 'successTitle', { name: name.trim() })}</Typography>
        <Typography color="text.secondary" sx={{ maxWidth: 420 }}>{t(addedWaiting ? 'waitingText' : 'successText', { controller: controllerName })}</Typography>
      </Stack>
    );
  } else {
    const rows: [string, ReactNode][] = [
      [t('summaryName'), name.trim()],
      [t('summaryController'), controllerName],
      [t('summaryAddress'), device.visible && device.ip ? device.ip : t('addressUnknown')],
      // A device bound to an account (or a key of its own) is asked for it below, not told here.
      ...(account ? [] : [[t('summaryKey'), keyFromFile ? t('keyFromFile') : t('keyTyped')] as [string, ReactNode]]),
      [t('summaryProtected'), protect ? <Stack component="span" direction="row" spacing={0.5} alignItems="center">
        <LockOutlined sx={{ fontSize: 16 }} /><span>{t('yes')}</span></Stack> : t('no')],
    ];
    body = (
      <Stack spacing={2}>
        <Typography>{t('summary')}</Typography>
        <Box component="dl" sx={{ display: 'grid', gridTemplateColumns: 'max-content 1fr', columnGap: 3, rowGap: 1, m: 0 }}>
          {rows.map(([label, value]) => (
            <Box key={label} sx={{ display: 'contents' }}>
              <Typography component="dt" color="text.secondary">{label}</Typography>
              <Typography component="dd" sx={{ m: 0 }}>{value}</Typography>
            </Box>
          ))}
        </Box>
        {!device.visible && device.cloud && status !== 'working' && (
          <Alert severity="info" data-testid="connect-cloud">{t('connectCloud')}</Alert>
        )}
        {!device.visible && !device.cloud && status !== 'working' && (
          <Alert severity="warning" action={
            <Button color="inherit" size="small" onClick={() => void searchAgain()} disabled={rescanning}
              startIcon={rescanning ? <CircularProgress size={14} color="inherit" /> : undefined}>
              {rescanning ? t('rescanning') : t('rescan')}
            </Button>
          }>
            {t('connectNotVisible')}
            <Typography variant="body2" mt={0.75}>{t('connectOtherNetwork')}</Typography>
            <Typography variant="body2" mt={0.75}>{t('connectWaitingHint')}</Typography>
          </Alert>
        )}
        {device.setup && (
          <Alert severity="info" data-testid="model-setup">
            <AlertTitle>{t('setupTitle')}</AlertTitle>{driverSetupText(device.driver, device.model, device.setup, language)}
          </Alert>
        )}
        {device.press_button && <Alert severity="info">{t('pressButton')}</Alert>}
        {device.simulated && device.press_button && api.simulateEvent && status !== 'working' && (
          <Box>
            <Button variant="outlined" onClick={() => void pressSimulated()} disabled={pressed}>{t('simulatedPress')}</Button>
            {pressed && <Typography variant="body2" color="success.main" mt={1}>{t('simulatedPressed')}</Typography>}
          </Box>
        )}
        {device.simulated && device.hints?.password && (
          <Alert severity="info">{t('simulatedPassword')} <strong>{device.hints.password}</strong></Alert>
        )}
        {device.simulated && device.hints?.account_email && (
          <Alert severity="info" data-testid="simulated-account">
            {t('simulatedAccount', { account: account ?? '' })} <strong>{device.hints.account_email}</strong> / <strong>{device.hints.account_password}</strong>
            {device.hints.verify_code && <> · {t('simulatedCode')} <strong>{device.hints.verify_code}</strong></>}
          </Alert>
        )}
        {device.simulated && accountLogin === 'key' && device.hints?.account_password && (
          <Alert severity="info" data-testid="simulated-account">
            {t('simulatedSecret', { account: account ?? '' })} <strong>{device.hints.account_password}</strong>
          </Alert>
        )}
        {status === 'idle' && device.visible && !device.press_button && <Typography variant="body2" color="text.secondary">{t('connectHint')}</Typography>}
        {status === 'working' && (
          <Stack direction="row" spacing={1.5} alignItems="center"><CircularProgress size={20} /><Typography>{t('connecting')}</Typography></Stack>
        )}
        {status === 'error' && failure && (
          <Alert severity="error"><AlertTitle>{t('errorTitle')}</AlertTitle>{failure.code === 'auth_failed' && account
            ? t(accountLogin === 'key' ? 'authFailedKey' : 'authFailedAccount', { account }) : failure.text}</Alert>
        )}
        {account && (['auth_failed', 'verify_code', 'captcha_needed', 'not_in_account'].includes(failure?.code ?? '') || accountValue.username || accountValue.password) && (
          <AccountFields account={account} login={accountLogin} value={accountValue} onChange={setAccountValue} disabled={status === 'working'}
            askCode={failure?.code === 'verify_code' || !!accountValue.code} hint={failure?.hint}
            help={driverAccountHelp(device.driver, language)} />
        )}
        {!account && (failure?.code === 'auth_failed' || password) && (
          <TextField label={t('devicePassword')} value={password} onChange={event => setPassword(event.target.value)} fullWidth
            name="device-password" autoComplete="off" helperText={t('devicePasswordHint')} inputProps={masked(showPassword)}
            InputProps={{ endAdornment: (
              <InputAdornment position="end">
                <IconButton aria-label={showPassword ? t('hideKey') : t('showKey')} onClick={() => setShowPassword(value => !value)} edge="end">
                  {showPassword ? <VisibilityOffOutlined /> : <VisibilityOutlined />}
                </IconButton>
              </InputAdornment>
            ) }} />
        )}
      </Stack>
    );
  }

  return (
    <>
      <DialogContent dividers>
        {/* The device being connected, and whether the controller hears it now. */}
        <Stack direction="row" spacing={1.5} alignItems="center" mb={2.5}>
          {device.kind === 'vacuum' ? <CleaningServicesOutlined color="action" /> : <PowerOutlined color="action" />}
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="body2" color="text.secondary" noWrap>
              {[device.product ? driverModelName(device.driver, device.product, language) : null, device.ip, device.address].filter(Boolean).join(' · ')}
            </Typography>
          </Box>
          <Chip size="small" variant="outlined" color={device.visible ? 'success' : 'warning'}
            label={device.visible ? t('visibleNow') : device.last_seen ? t('notVisibleNow', { ago: ago(device.last_seen) }) : t('neverSeen')} />
        </Stack>
        {/* What to expect, before the first step (not halfway through). */}
        {index === 0 && status !== 'done' && <Box mb={2.5}><DifficultyNotice driver={device.driver} model={device.model ?? device.product} /></Box>}
        {steps.length > 1 && (
          <Stepper nonLinear activeStep={index} alternativeLabel sx={{ mb: 3 }}>
            {steps.map((item, position) => (
              <Step key={item} completed={position < index || status === 'done'}>
                {/* Steps already reached can be opened again (e.g. to read the guide once more). */}
                {position <= reached && position !== index && !locked
                  ? <StepButton onClick={() => go(position)}>{stepLabel[item]}</StepButton>
                  : <StepLabel>{stepLabel[item]}</StepLabel>}
              </Step>
            ))}
          </Stepper>
        )}
        {body}
      </DialogContent>
      <DialogActions sx={{ flexWrap: 'wrap', gap: 1 }}>
        {status === 'done' ? (
          <>
            <Button onClick={onBackToList} sx={{ mr: 'auto' }}>{t('another')}</Button>
            <Button variant="contained" onClick={onDone}>{t('done')}</Button>
          </>
        ) : (
          <>
            <Button startIcon={<ArrowBack />} onClick={back} disabled={status === 'working'} sx={{ mr: 'auto' }}>
              {index === 0 ? t('backToList') : t('back')}
            </Button>
            <Button onClick={onBackToList} disabled={status === 'working'}>{t('cancel')}</Button>
            {step !== 'connect' ? (
              <Button variant="contained" onClick={() => go(index + 1)} disabled={!canNext}>{t('next')}</Button>
            ) : status === 'error' && failure?.code === 'wrong_key' && steps.includes('key') ? (
              <Button variant="contained" onClick={() => go(steps.indexOf('key'))}>{t('toKey')}</Button>
            ) : status === 'error' && failure?.code === 'wrong_key' ? (
              <Button variant="contained" onClick={refetchKey}>{t('keyAgain')}</Button>
            ) : (
              // Not heard now: trying it would fail, so the choice is to add it as waiting (or search again).
              <Button variant="contained" onClick={() => void connect(!device.visible && !device.cloud)}
                disabled={status === 'working' || rescanning || !api.addDevice}>
                {!device.visible && device.cloud ? t('addCloud') : !device.visible ? t('addWaiting')
                  : status === 'error' ? t('retry') : t('connect')}
              </Button>
            )}
          </>
        )}
      </DialogActions>
    </>
  );
}

/** How to get a Tuya device's local key, once for the whole account. */
function Guide({ t, form }: { t: Text; form: ReactNode }) {
  const section = (number: number, title: string, children: ReactNode) => (
    <Box component="li" sx={{ display: 'flex', gap: 1.5 }}>
      <Box aria-hidden sx={{ width: 26, height: 26, borderRadius: '50%', flexShrink: 0, display: 'grid', placeItems: 'center',
        bgcolor: 'primary.main', color: 'primary.contrastText', fontSize: 14, fontWeight: 700 }}>{number}</Box>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Typography fontWeight={600}>{title}</Typography>
        <Box sx={{ color: 'text.secondary', mt: 0.25 }}>{children}</Box>
      </Box>
    </Box>
  );
  // Every screenshot of the guide, in order: the enlarged view pages through them.
  const pictures = [
    { src: GUIDE_CREATE_IMAGE, alt: t('guide2Image'), title: `2. ${t('guide2Title')}` },
    { src: GUIDE_LINK_IMAGE, alt: t('guide3Image'), title: `3. ${t('guide3Title')}` },
    { src: GUIDE_CONFIRM_IMAGE, alt: t('guide3bImage'), title: `3. ${t('guide3Title')}` },
    { src: GUIDE_CREDENTIALS_IMAGE, alt: t('guide4Image'), title: `4. ${t('guide4Title')}` },
  ];
  const [viewing, setViewing] = useState<number | null>(null);
  const picture = (src: string) => {
    const index = pictures.findIndex(item => item.src === src);
    return (
      <>
        <ButtonBase onClick={() => setViewing(index)} aria-label={`${pictures[index].alt} – ${t('enlarge')}`}
          sx={{ display: 'block', position: 'relative', width: '100%', mt: 1, border: 1, borderColor: 'divider', borderRadius: 1,
            overflow: 'hidden', cursor: 'zoom-in', '&:hover .zoom, &:focus-visible .zoom': { opacity: 1 } }}>
          <Box component="img" src={src} alt="" sx={{ display: 'block', width: '100%', height: 'auto' }} />
          <Box className="zoom" aria-hidden sx={{ position: 'absolute', right: 8, bottom: 8, width: 34, height: 34, borderRadius: '50%',
            display: 'grid', placeItems: 'center', bgcolor: 'rgba(0, 0, 0, 0.6)', color: 'common.white', opacity: 0,
            transition: 'opacity 150ms' }}>
            <ZoomInOutlined fontSize="small" />
          </Box>
        </ButtonBase>
        <Typography variant="caption">{t('enlarge')}</Typography>
      </>
    );
  };
  const [before, after] = t('guide1', { link: '\u0000' }).split('\u0000');
  return (
    <Stack spacing={2}>
      <Typography>{t('guideIntro')}</Typography>
      <Alert severity="info">{t('guideOnce')}</Alert>
      <Stack component="ol" spacing={2} sx={{ listStyle: 'none', m: 0, p: 0 }}>
        {section(1, t('guide1Title'), <Typography variant="body2">
          {before}<Link href="https://iot.tuya.com" target="_blank" rel="noreferrer">iot.tuya.com</Link>{after}</Typography>)}
        {section(2, t('guide2Title'), <>
          <Typography variant="body2">{t('guide2')}</Typography>
          {picture(GUIDE_CREATE_IMAGE)}
        </>)}
        {section(3, t('guide3Title'), <>
          <Typography variant="body2">{t('guide3')}</Typography>
          {picture(GUIDE_LINK_IMAGE)}
          <Typography variant="body2" mt={1.5}>{t('guide3b')}</Typography>
          {picture(GUIDE_CONFIRM_IMAGE)}
        </>)}
        {section(4, t('guide4Title'), <><Typography variant="body2">{t('guide4')}</Typography>
          {picture(GUIDE_CREDENTIALS_IMAGE)}
          <Box sx={{ color: 'text.primary' }}>{form}</Box></>)}
      </Stack>
      <Alert severity="warning">{t('guideWarning')}</Alert>
      <Lightbox pictures={pictures} index={viewing} onChange={setViewing} t={t} />
    </Stack>
  );
}

/** A screenshot enlarged over the page, with paging between the guide's screenshots (keys ←/→, Esc closes). */
function Lightbox({ pictures, index, onChange, t }: {
  pictures: { src: string; alt: string; title: string }[]; index: number | null; onChange: (index: number | null) => void; t: Text;
}) {
  const open = index !== null;
  const last = useRef(0);
  if (index !== null) last.current = index;
  const shown = pictures[last.current];  // stays during the closing animation
  const move = useCallback((step: number) => {
    if (index === null) return;
    onChange((index + step + pictures.length) % pictures.length);
  }, [index, onChange, pictures.length]);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'ArrowRight') move(1);
      if (event.key === 'ArrowLeft') move(-1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, move]);
  const round = { bgcolor: 'rgba(255, 255, 255, 0.12)', color: 'common.white', '&:hover': { bgcolor: 'rgba(255, 255, 255, 0.24)' } };
  return (
    <Dialog open={open} onClose={() => onChange(null)} fullScreen TransitionComponent={Fade}
      PaperProps={{ sx: { bgcolor: 'rgba(10, 12, 16, 0.88)', backgroundImage: 'none', backdropFilter: 'blur(8px)' } }}
      aria-label={shown.alt}>
      <Box onClick={() => onChange(null)}
        sx={{ position: 'relative', height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center',
          justifyContent: 'center', p: { xs: 2, sm: 6 }, gap: 2 }}>
        <IconButton aria-label={t('close')} onClick={() => onChange(null)} sx={{ ...round, position: 'absolute', top: 16, right: 16 }}>
          <CloseIcon />
        </IconButton>
        <Zoom in={open} key={last.current}>
          <Box component="img" src={shown.src} alt={shown.alt} onClick={event => event.stopPropagation()}
            sx={{ width: 'min(100%, 1000px)', height: 'auto', maxHeight: 'calc(100% - 64px)', objectFit: 'contain', borderRadius: 2, boxShadow: 12,
              bgcolor: 'common.white', cursor: 'default' }} />
        </Zoom>
        <Typography onClick={event => event.stopPropagation()} sx={{ color: 'common.white', textAlign: 'center', maxWidth: 720 }}>
          {/* The step the screenshot belongs to; what is circled is on the picture itself (and in its alt text). */}
          {shown.title}
          <Typography component="span" sx={{ color: 'grey.400', ml: 1 }}>
            {t('imageCount', { n: last.current + 1, total: pictures.length })}
          </Typography>
        </Typography>
        {pictures.length > 1 && (
          <>
            <IconButton aria-label={t('previousImage')} onClick={event => { event.stopPropagation(); move(-1); }}
              sx={{ ...round, position: 'absolute', left: { xs: 8, sm: 24 }, top: '50%', transform: 'translateY(-50%)' }}>
              <ChevronLeft />
            </IconButton>
            <IconButton aria-label={t('nextImage')} onClick={event => { event.stopPropagation(); move(1); }}
              sx={{ ...round, position: 'absolute', right: { xs: 8, sm: 24 }, top: '50%', transform: 'translateY(-50%)' }}>
              <ChevronRight />
            </IconButton>
          </>
        )}
      </Box>
    </Dialog>
  );
}

/** A command or id with a copy button. */
function CopyLine({ text, label, t }: { text: string; label?: string; t: Text }) {
  const [copied, setCopied] = useState(false);
  return (
    <Box>
      {label && <Typography variant="caption" display="block">{label}</Typography>}
      <Stack direction="row" alignItems="center" data-copy sx={{ bgcolor: 'action.hover', borderRadius: 1, pl: 1.5, pr: 0.5, py: 0.25 }}>
        <Typography component="code" sx={{ flex: 1, minWidth: 0, fontFamily: 'monospace', fontSize: 14, color: 'text.primary',
          overflowWrap: 'anywhere' }}>{text}</Typography>
        <Tooltip title={copied ? t('copied') : t('copy')}>
          <IconButton size="small" aria-label={`${t('copy')}: ${text}`} onClick={event => {
            const box = event.currentTarget.closest('[data-copy]');
            void copyText(text).then(ok => {
                      // Not copied (an old browser): the text is selected, for Cmd/Ctrl + C.
                      if (!ok) selectText(box?.querySelector('code') ?? null);
                      setCopied(ok); if (ok) window.setTimeout(() => setCopied(false), 1500);
                    });
          }}><ContentCopy fontSize="small" /></IconButton>
        </Tooltip>
      </Stack>
    </Box>
  );
}
