/**
 * The developer documentation's pages. The reference pages are made from the sources the controllers use, so they
 * cannot go stale: "Funkciók" from drivers/_core/catalog.json, "Leíró fájl" from the editor's own generator and
 * the transports it offers.
 */
import { Alert, Box, Button, Link, Table, TableBody, TableCell, TableContainer, TableHead, TableRow } from '@mui/material';
import AddLinkOutlined from '@mui/icons-material/AddLinkOutlined';
import type { ComponentType } from 'react';
import { capabilityLabel, capabilityMessages, catalog, useLocalized, useMessages } from '@george-home/shared-ui';
import { DEVICE_TYPES, emptyDraft, manifestOf, modelsOf, TRANSPORTS } from '../draft';
import { Block, Code, P, Section, T, type Both } from './text';

export type SectionId = 'start' | 'bind' | 'how';
export interface Page {
  id: string;
  section: SectionId;
  title: Both;
  /** The page's own sections, for "On this page". */
  toc: { id: string; title: Both }[];
  /** Words the search finds the page by besides its titles (both languages). */
  keywords?: string[];
  Content: ComponentType<{ go: (target: string) => void }>;
}

export const SECTIONS: { id: SectionId; title: Both }[] = [
  { id: 'start', title: { hu: 'Kezdd itt', en: 'Start here' } },
  { id: 'bind', title: { hu: 'Eszköz bekötése', en: 'Integrating a device' } },
  { id: 'how', title: { hu: 'Hogyan működik', en: 'How it works' } },
];

function AddButton({ go }: { go: (target: string) => void }) {
  return (
    <Button variant="contained" size="large" startIcon={<AddLinkOutlined />} onClick={() => go('add')} sx={{ px: 4, py: 1.5, fontSize: 16 }}>
      <T hu="Eszköz hozzáadása a Perecix Home-hoz" en="Add a device to Perecix Home" />
    </Button>
  );
}

function SimpleTable({ head, rows }: { head: Both[]; rows: React.ReactNode[][] }) {
  const pick = useLocalized();
  return (
    <TableContainer sx={{ mb: 2, maxWidth: 900 }}>
      <Table size="small">
        <TableHead><TableRow>{head.map((cell, index) => <TableCell key={index} sx={{ fontWeight: 650 }}>{pick(cell)}</TableCell>)}</TableRow></TableHead>
        <TableBody>
          {rows.map((row, index) => <TableRow key={index}>{row.map((cell, column) => <TableCell key={column} sx={{ verticalAlign: 'top' }}>{cell}</TableCell>)}</TableRow>)}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

// ---- Kezdd itt ------------------------------------------------------------------------------------------------

/** The public repository; null while it is private (the pages then leave the link out). */
const REPOSITORY_URL: string | null = null;

/** While the repository is private: what can be done already. Nothing once it is public. */
function NotYetPublic() {
  return REPOSITORY_URL ? null : (
    <Alert severity="info" sx={{ mb: 3, maxWidth: 760 }}>
      <T hu="A Perecix Home forráskódja még nem nyilvános. A szerkesztőben már most elkészítheted, kipróbálhatod és letöltheted a bekötésedet; beküldeni és a saját gépeden futtatni a megnyitása után lehet."
        en="The source of Perecix Home is not public yet. You can already make, try and download your integration in the editor; submitting it and running it on your own machine will be possible once the source opens." />
    </Alert>
  );
}

/** " (github.com/…)" after the words "Perecix Home's repository", when the address is public. */
function Repository() {
  return REPOSITORY_URL
    ? <> (<Link href={REPOSITORY_URL} target="_blank" rel="noreferrer">{REPOSITORY_URL.replace(/^https:\/\//, '')}</Link>)</>
    : null;
}

const overview: Page = {
  id: 'overview', section: 'start', title: { hu: 'Áttekintés', en: 'Overview' },
  toc: [{ id: 'what', title: { hu: 'Mi a Perecix Home', en: 'What Perecix Home is' } }, { id: 'add', title: { hu: 'Eszköz hozzáadása', en: 'Add a device' } },
    { id: 'help', title: { hu: 'Ha elakadsz', en: 'If you get stuck' } }],
  Content: ({ go }) => (
    <>
      <Section id="what" title={{ hu: 'Mi a Perecix Home', en: 'What Perecix Home is' }}>
        <P><T hu="Okosotthon-rendszer: a vezérlők (például egy Raspberry Pi) elsősorban a helyi hálózaton beszélnek az eszközökkel, és minden eszköz egy közös felületen jelenik meg. Minden eszközfajtát egy bekötés (driver) szolgál ki."
          en="A smart home system: its controllers (a Raspberry Pi, for example) talk to the devices mostly on the local network, and every device shows on one common interface. Each kind of device is served by an integration (driver)." /></P>
        <P><T hu="Ha a bekötésed bekerül a repóba, a központ magától kiszállítja minden vezérlőre, a felhasználók pedig az „Eszköz hozzáadása” ablak „Hozzáadás cím alapján” részénél veszik fel az eszközt. Kézi telepítés sehol nem kell."
          en="Once your integration is in the repository, the hub ships it to every controller by itself, and users add the device under “Add by address” in the “Add device” dialog. Nothing is installed by hand anywhere." /></P>
        <P><T hu="A Perecix Home MIT-licencű" en="Perecix Home is under the MIT licence" /><Repository /><T hu="; a beküldött bekötés is ezzel a licenccel kerül be." en="; a submitted integration comes in under the same licence." /></P>
      </Section>
      <Section id="add" title={{ hu: 'Köss be egy eszközt', en: 'Integrate a device' }}>
        <P><T hu="Öt perc alatt, telepítés nélkül: a böngészőben megadod az eszközt, kiválasztod, mit tud, és rögtön ki is próbálod egy szimulált vezérlőn."
          en="In five minutes, with nothing to install: describe the device in the browser, pick what it can do, and try it at once on a simulated controller." /></P>
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}><AddButton go={go} /></Box>
      </Section>
      <Section id="help" title={{ hu: 'Ha elakadsz', en: 'If you get stuck' }}>
        <P>
          <Link component="button" onClick={() => go('docs/bug')}><T hu="Hibajelentés" en="Reporting a problem" /></Link>
          {' · '}
          <Link component="button" onClick={() => go('docs/glossary')}><T hu="Szótár" en="Glossary" /></Link>
        </P>
      </Section>
    </>
  ),
};

const first: Page = {
  id: 'first', section: 'start', title: { hu: 'Első bekötés böngészőben', en: 'First integration in the browser' },
  toc: [{ id: 'steps', title: { hu: 'A szerkesztő', en: 'The editor' } }, { id: 'after', title: { hu: 'Utána', en: 'Afterwards' } }],
  Content: ({ go }) => (
    <>
      <Section id="steps" title={{ hu: 'A szerkesztő', en: 'The editor' }}>
        <P><b><T hu="Indulás" en="Starting" />.</b> <T hu="Új bekötésnél megadod a nevet, a gyártót, a kapcsolatot és az eszköztípust, majd a funkciókat (a típusból javaslunk) és azt, hány egyforma csatornája van (például egy elosztó aljzatai: mindegyik külön kapcsolható és mérhető). Ebből elkészül a bekötés teljes mappája, és rögtön fut a saját mockján. Egy korábban letöltött zipet is megnyithatsz, a munkádat pedig a böngésző megőrzi."
          en="For a new integration you give its name, maker, connection and device type, then its features (the type suggests some) and how many alike channels it has (the outlets of a power strip, say: each switched and measured on its own). Its whole folder is made and runs on its own mock at once. You can also open a zip downloaded earlier, and the browser keeps your work." /></P>
        <P><b><T hu="Egy képernyőn" en="On one screen" />.</b> <T hu="Bal oldalt a bekötés fájljai, középen a megnyitott fájl, jobbra a szimulált eszköz, alul a napló, a problémák és az ellenőrzés. A kódszerkesztő a VSCode-é: a leíró fájlok hibáit gépelés közben aláhúzza, és a katalógusból kiegészít. A models.json űrlapon is szerkeszthető: csatornák, funkciók a palettáról, beállításaik az Inspectorban."
          en="The integration's files on the left, the open file in the middle, the simulated device on the right, the log, the problems and the check at the bottom. The code editor is VSCode's: it underlines mistakes in the description files while you type and completes from the catalogue. models.json can be edited as a form too: channels, features from the palette, their settings in the Inspector." /></P>
        <P><b><T hu="Mentés és ellenőrzés" en="Saving and checking" />.</b> <T hu="Mentéskor (Ctrl+S) a bekötés újratöltődik, a szimulált eszköz megtartja az állapotát; a csempe ugyanaz, mint egy valódi vezérlőn, a napló mutatja, milyen üzenetet küldött a bekötés. Az Ellenőrzés ugyanazokat a szabályokat futtatja, mint a repó a beküldéskor."
          en="On saving (Ctrl+S) the integration reloads and the simulated device keeps its state; the tile is the one a real controller shows and the log shows the messages the integration sent. Check runs the same rules as the repository on submission." /></P>
        <Box sx={{ py: 2 }}><AddButton go={go} /></Box>
      </Section>
      <Section id="after" title={{ hu: 'Utána', en: 'Afterwards' }}>
        <P><T hu="A bekötést letöltöd, és a valódi protokollt a protocol.py-ba és a connection.py-ba írod."
          en="Download the integration and write the real protocol into protocol.py and connection.py." />{' '}
          <Link component="button" onClick={() => go('docs/github')}><T hu="Hozzájárulás GitHubon" en="Contributing on GitHub" /></Link></P>
      </Section>
    </>
  ),
};

const local: Page = {
  id: 'local', section: 'start', title: { hu: 'Fejlesztés a saját gépeden', en: 'Developing on your own machine' },
  toc: [{ id: 'start', title: { hu: 'Indítás', en: 'Starting' } }, { id: 'live', title: { hu: 'Élő előnézet', en: 'Live preview' } },
    { id: 'completion', title: { hu: 'Kódkiegészítés', en: 'Code completion' } }, { id: 'publish', title: { hu: 'Feltöltés branch-re', en: 'Putting it on a branch' } }],
  Content: ({ go }) => (
    <>
      <NotYetPublic />
      <Section id="start" title={{ hu: 'Indítás', en: 'Starting' }}>
        <P><T hu="A bekötés mappája a repó drivers/ mappájába kerül: a zipet a repó gyökerébe csomagolod ki, vagy a GitHubos regisztráció után a driver/<azonosító> branch-et veszed ki. Mindkét esetben ugyanígy folytatod:"
          en="The integration's folder goes into the repository's drivers/ folder: unpack the zip at the repository's root, or after the GitHub registration check out the driver/<id> branch. Either way, carry on like this:" /></P>
        <P><T hu="Kell hozzá: Node.js és npm, Python 3.9 vagy újabb, és ajánlott a VSCode." en="You need Node.js with npm and Python 3.9 or later; VSCode is recommended." /></P>
        <Block>{'npm install\nnpm run dev:devtool'}</Block>
        <P><T hu="Ezután nyisd meg a böngészőben: " en="Then open in the browser: " /><Code>http://127.0.0.1:5180/#/local</Code></P>
      </Section>
      <Section id="live" title={{ hu: 'Élő előnézet', en: 'Live preview' }}>
        <P><T hu="A #/local oldal a repó bekötéseit listázza. Egyet kiválasztva ugyanazt a szimulált vezérlőt, naplót és fájlokat látod, mint a szerkesztőben. Ha a szerkesztődben elmentesz egy fájlt, a bekötés fél másodpercen belül újratöltődik, a szimulált eszköz pedig megtartja az állapotát. A kezdőállapotot a „Kezdőállapot” gomb hozza vissza."
          en="The #/local page lists the repository's integrations. Pick one and you see the simulated controller, the log and the files, as in the editor. Save a file in your editor and the integration reloads within half a second; the simulated device keeps its state. “Starting state” brings back the beginning." /></P>
        <P><T hu="Ha hiba van a kódban, az oldal megmutatja a fájlt, a sort és a Python hibaüzenetét, és egy kattintással megnyitja a helyet a VSCode-ban."
          en="When the code has an error, the page shows the file, the line and Python's message, and opens the place in VSCode with one click." /></P>
        <Link component="button" onClick={() => go('local')}><T hu="Élő előnézet megnyitása" en="Open the live preview" /></Link>
      </Section>
      <Section id="completion" title={{ hu: 'Kódkiegészítés', en: 'Code completion' }}>
        <P><T hu="Nyisd meg a repó gyökerét a VSCode-ban. A manifest.json-ban, a models.json-ban és a strings.hu.json-ban a VSCode felkínálja a mezőket és az értékeket, például a funkciók típusát, az eszközfajtákat és a színmódokat. Gépelés közben jelzi a hibát, és ha a mező fölé viszed az egeret, elmagyarázza. A funkciók listájában a „Ctrl+Szóköz” kész mintát is ad (pl. „Fény (light)”). A sémák a funkciókatalógusból készülnek, ezért mindig naprakészek."
          en="Open the repository's root in VSCode. In manifest.json, models.json and strings.hu.json, VSCode offers the fields and values (feature types, device classes, colour modes, …), marks mistakes as you type and explains a field when you hover it. In a capabilities list, Ctrl+Space also offers ready entries (e.g. “Fény (light)”). The schemas are made from the feature catalogue, so they are always current." /></P>
        <P><T hu="A Python-kódban a generált fájlok típusjelölései és a közös mag (drivers/_core) adják a kiegészítést. A VSCode a Python és a Pylance bővítményt ajánlja hozzá."
          en="In the Python code, the generated files' type hints and the common core (drivers/_core) give the completion; VSCode recommends the Python and Pylance extensions." /></P>
      </Section>
      <Section id="publish" title={{ hu: 'Feltöltés branch-re', en: 'Putting it on a branch' }}>
        <P><T hu="Ha kész, egy paranccsal saját branch-re teszed. Csak a bekötés mappája kerül fel, a gyorsítótárak és a repó többi változtatása nem, és a munkakönyvtáradhoz a parancs nem nyúl. Előtte ellenőrzi a szabályokat, betölti a kódot, és titkokat keres."
          en="When it is ready, one command puts it on a branch of its own. Only the integration's folder goes there (no caches, nothing else you changed in the repository), and your working copy is not touched. It checks the rules, imports the code and looks for secrets first." /></P>
        <Block>{'python devtool/python/publish.py <id>          # driver/<id> branch\npython devtool/python/publish.py <id> --push   # ... and push it'}</Block>
        <P><T hu="Közös fájlhoz nem kell nyúlnod. A központ a drivers/ mappák fájljait magától szállítja a vezérlőknek, és a vezérlő magától betölti a bekötést. Ha egy bekötés kódja hibás, a vezérlő kihagyja, és a többi eszköz zavartalanul működik tovább."
          en="No shared file needs a change: the hub ships the drivers/ folders' files to the controllers, and a controller loads the integration by itself (one whose code fails is left out, the rest goes on)." /></P>
        <P><T hu="A központ „Eszköz hozzáadása” ablakában a „Hozzáadás cím alapján” résznél a bekötés eszközét az IP-címével vagy a nevével lehet felvenni: a vezérlő a bekötés első párosítási lépésével megnézi, hogy válaszol-e ott. A „Szimulált eszköz” résznél pedig a bekötés saját mockja vehető fel, eszköz nélkül."
          en="In the hub's “Add device” dialog, “Add by address” takes the integration's device by its IP address or name (the controller checks with the integration's first pairing step that it answers there); “Simulated device” adds the integration's own mock, with no device." /></P>
      </Section>
    </>
  ),
};

const github: Page = {
  id: 'github', section: 'start', title: { hu: 'Hozzájárulás GitHubon', en: 'Contributing on GitHub' },
  toc: [{ id: 'download', title: { hu: 'Letöltéssel', en: 'By download' } }, { id: 'connect', title: { hu: 'GitHub-összekötéssel', en: 'With GitHub connected' } }],
  Content: ({ go }) => (
    <>
      <NotYetPublic />
      <Section id="download" title={{ hu: 'Letöltéssel', en: 'By download' }}>
        <P><b>1. <T hu="Saját példány" en="Your own copy" />.</b> <T hu="Forkold a GitHubon a Perecix Home repóját" en="Fork Perecix Home's repository on GitHub" /><Repository /><T hu=", és klónozd a saját példányodat. A beküldött bekötés MIT-licenccel kerül be." en=" and clone your fork. A submitted integration comes in under the MIT licence." /></P>
        <P><b>2. <T hu="A mappa a helyén" en="The folder in place" />.</b> <T hu="A szerkesztő „Bekötés letöltése (zip)” gombja a teljes mappát adja, drivers/<azonosító>/ alakban. Csomagold ki a klón gyökerébe, és nézd meg, hogy fut:"
          en="The editor's “Download the integration (zip)” gives the whole folder as drivers/<id>/. Unpack it at your clone's root and check that it runs:" /></P>
        <Block>{'python -m drivers.<id> mock\npython -m unittest discover -s tests'}</Block>
        <P><b>3. <T hu="A valódi eszközzel" en="With the real device" />.</b> <T hu="Írd meg az üzeneteket (protocol.py) és a kapcsolatot (connection.py) a gyártói leírás alapján, és töltsd ki a NOTES.md-t. A böngésző nem éri el a hálózatodon lévő eszközt, ezért a valódi eszközt a saját gépedről kérdezd le:"
          en="Write the messages (protocol.py) and the link (connection.py) from the maker's documentation and fill in NOTES.md. The browser cannot reach a device on your network, so ask the real device from your own machine:" /></P>
        <Block>{'python -m drivers.<id> state <az eszköz IP-címe>'}</Block>
        <P><T hu="A felületet közben az élő előnézet mutatja a mockon. Ha a mock is a valódi eszköz válaszait adja vissza (fixtures/), a kettő egyezik."
          en="Meanwhile the live preview shows the interface on the mock; when the mock plays the real device's answers back (fixtures/), the two agree." />{' '}
          <Link component="button" onClick={() => go('docs/local')}><T hu="Fejlesztés a saját gépeden" en="Developing on your own machine" /></Link></P>
        <P><b>4. <T hu="Beküldés" en="Submitting" />.</b> <T hu="Ha a szerkesztő Ellenőrzése zöld (a valódi kapcsolat is), a publish-parancs a forkodra teszi a bekötést egy saját branch-en; onnan nyiss pull requestet a Perecix Home main ágára."
          en="When the editor's Check is green (the real link too), the publish command puts the integration on a branch of its own in your fork; open a pull request from there to Perecix Home's main branch." /></P>
        <Block>{'python devtool/python/publish.py <id> --push'}</Block>
      </Section>
      <Section id="connect" title={{ hu: 'GitHub-összekötéssel', en: 'With GitHub connected' }}>
        <P><T hu="Később a szerkesztő maga nyitja meg a branch-et és a pull requestet, regisztráció és szerveres ellenőrzés után. Ugyanaz a fájllista megy fel, mint a publish-parancsnál. A branch-et kivéve az élő előnézet és a kódkiegészítés ugyanígy működik. Ez a rész még készül."
          en="Later the editor opens the branch and the pull request itself, after registration and a server-side check, with the same file list the publish command takes; with the branch checked out, the live preview and the completion work the same. That is still being built." /></P>
      </Section>
    </>
  ),
};

const bug: Page = {
  id: 'bug', section: 'start', title: { hu: 'Hibajelentés', en: 'Reporting a problem' },
  toc: [{ id: 'what', title: { hu: 'Mit küldj', en: 'What to send' } }],
  Content: () => (
    <Section id="what" title={{ hu: 'Mit küldj', en: 'What to send' }}>
      <P><T hu="Az eszköz teljes nézetéből letölthető diagnosztikát (titkok nélkül), a vezérlő naplójának végét, és hogy mit vártál, mi történt helyette. A szerkesztő hibájánál a szerkesztő naplóját és az ellenőrzés eredményét is."
        en="The diagnostics from the device's full view (no secrets in it), the end of the controller's log, and what you expected versus what happened. For a problem in the editor, its log and the check's results as well." /></P>
      <P><T hu="Hogy hová küldd, azt a forráskód megnyitásakor írjuk ide."
        en="Where to send it will be written here when the source opens." /></P>
    </Section>
  ),
};

// ---- Eszköz bekötése ------------------------------------------------------------------------------------------

const FOLDER: [string, Both][] = [
  ['manifest.json', { hu: 'a bekötés leírása: azonosító, kapcsolat, párosítás, minőségi szint', en: 'the integration: id, connection, pairing, quality level' }],
  ['models.json', { hu: 'modelltábla: melyik modell milyen csatornákat és funkciókat ad', en: 'model table: which model gives which channels and features' }],
  ['protocol.py', { hu: 'csak az üzenetek és a jelentésük, hálózat nélkül', en: 'only the messages and their meaning, no network' }],
  ['connection.py', { hu: 'a kapcsolat az eszközzel (Wi-Fi, Bluetooth, felhő…)', en: 'the link to the device (Wi-Fi, Bluetooth, cloud…)' }],
  ['driver.py', { hu: 'a funkciók rétege: állapot olvasása, parancs végrehajtása', en: 'the feature layer: reads the state, runs commands' }],
  ['mock.py', { hu: 'szimulált eszköz, amely a protocol.py üzeneteire válaszol', en: 'a simulated device answering protocol.py’s messages' }],
  ['diagnostics.py', { hu: 'ami a hibakereséshez kell, titkok nélkül', en: 'what helps debugging, without secrets' }],
  ['__main__.py', { hu: 'kipróbálás parancssorból', en: 'trying it from the command line' }],
  ['strings.hu.json', { hu: 'a felület szövegei: név, párosítás, hibák', en: 'the UI texts: name, pairing, errors' }],
  ['fixtures/', { hu: 'rögzített válaszok a mockhoz és a tesztekhez', en: 'recorded answers for the mock and the tests' }],
  ['NOTES.md', { hu: 'összevető jegyzet: gyártói leírás, mások megoldása, furcsaságok', en: 'comparison notes: maker docs, others’ solutions, quirks' }],
];

const rules: Page = {
  id: 'rules', section: 'bind', title: { hu: 'Bekötési szabályok', en: 'Integration rules' },
  toc: [{ id: 'folder', title: { hu: 'A mappa', en: 'The folder' } }, { id: 'musts', title: { hu: 'Szabályok', en: 'Rules' } }],
  Content: () => (
    <>
      <Section id="folder" title={{ hu: 'A mappa', en: 'The folder' }}>
        <P><T hu="Minden eszköz saját bekötést kap a drivers/<azonosító>/ mappában, mindig ugyanebben a felépítésben. A szerkesztő pontosan ezt a mappát készíti el."
          en="Every device gets its own integration in drivers/<id>/, always in this layout. The editor makes exactly this folder." /></P>
        <SimpleTable head={[{ hu: 'Fájl', en: 'File' }, { hu: 'Mire való', en: 'What it is for' }]}
          rows={FOLDER.map(([file, what]) => [<Code key="f">{file}</Code>, <T key="w" {...what} />])} />
      </Section>
      <Section id="musts" title={{ hu: 'Szabályok', en: 'Rules' }}>
        <P>• <T hu="Saját kód: más projektek (Home Assistant, openHAB, Zigbee2MQTT, Z-Wave JS, ESPHome) csak ötlet- és protokollforrás. Kódot nem veszünk át, és nem függünk tőlük."
          en="Own code: other projects (Home Assistant, openHAB, Zigbee2MQTT, Z-Wave JS, ESPHome) are a source of ideas and protocol knowledge only. No code is copied, nothing depends on them." /></P>
        <P>• <T hu="Funkció csak a funkciókatalógusból jöhet; a katalógus csak bővülhet." en="Features come only from the feature catalogue; the catalogue only grows." /></P>
        <P>• <T hu="Az értékeket a katalógus ellenőrzi, a bekötés nem ellenőrzi újra." en="Values are checked by the catalogue; the integration does not check them again." /></P>
        <P>• <T hu="Minden bekötés hoz egy mockot; az általános teszt minden mappán lefut." en="Every integration brings a mock; the general test runs on every folder." /></P>
        <P>• <T hu="A vezérlőn nincs kézi lépés: a függőségek a telepítővel vagy az automatikus frissítéssel érkeznek." en="No manual step on a controller: dependencies come with the installer or the automatic update." /></P>
        <P>• <T hu="A diagnosztika soha nem tartalmaz titkot (kulcs, token, jelszó)." en="Diagnostics never hold a secret (key, token, password)." /></P>
      </Section>
    </>
  ),
};

function FunctionsTable() {
  const ct = useMessages(capabilityMessages);
  const rows = Object.entries(catalog.capabilities).flatMap(([type, spec]) => {
    const properties = Object.entries(spec.properties).map(([name, raw]) => {
      const range = raw.min !== undefined || raw.max !== undefined ? ` ${raw.min ?? ''}…${raw.max ?? ''}` : '';
      return `${name}: ${raw.type}${range}${raw.unit ? ` ${raw.unit}` : ''}${Array.isArray(raw.access) && raw.access.includes('write') ? ' ✎' : ''}`;
    });
    const actions = Object.keys(spec.actions ?? {});
    const classes = Object.keys(spec.classes ?? {});
    return [[
      <Box key="n"><b>{capabilityLabel(ct, type)}</b><br /><Code>{type}</Code>{spec.generic ? ' *' : ''}</Box>,
      <Box key="p" sx={{ fontFamily: 'monospace', fontSize: 12 }}>{properties.join('\n').split('\n').map(line => <div key={line}>{line}</div>)}
        {classes.length > 0 && <div style={{ marginTop: 4 }}>{classes.map(name => `${type}:${name}`).join(', ')}</div>}</Box>,
      <Box key="a" sx={{ fontFamily: 'monospace', fontSize: 12 }}>{actions.join(', ') || '–'}</Box>,
    ]];
  });
  return <SimpleTable head={[{ hu: 'Funkció', en: 'Feature' }, { hu: 'Tulajdonságok (✎ állítható)', en: 'Properties (✎ settable)' }, { hu: 'Akciók', en: 'Actions' }]} rows={rows} />;
}

const functions: Page = {
  id: 'functions', section: 'bind', title: { hu: 'Funkciók', en: 'Features' },
  keywords: ['katalógus', 'catalog', 'switch', 'kapcsoló', 'cover', 'redőny', 'sensor', 'érzékelő', 'enum', 'binary', 'number', 'button', 'text'],
  toc: [{ id: 'catalog', title: { hu: 'A funkciókatalógus', en: 'The feature catalogue' } }],
  Content: () => (
    <Section id="catalog" title={{ hu: 'A funkciókatalógus', en: 'The feature catalogue' }}>
      <P><T hu="Ez a táblázat a drivers/_core/catalog.json-ból készül, ugyanabból, amit a vezérlők használnak. A *-gal jelöltek általános funkciók: a bekötés adja meg a nevüket és a tartományukat."
        en="This table is made from drivers/_core/catalog.json, the one the controllers use. Those marked * are generic: the integration gives their name and range." /></P>
      <FunctionsTable />
    </Section>
  ),
};

const recipes: Page = {
  id: 'recipes', section: 'bind', title: { hu: 'Nem hétköznapi eszköz', en: 'An unusual device' },
  toc: [{ id: 'blocks', title: { hu: 'Építőkockák', en: 'Building blocks' } }, { id: 'many', title: { hu: 'Tetszőleges számú csatorna', en: 'Any number of channels' } },
    { id: 'faults', title: { hu: 'Hibák és hibakódok', en: 'Faults and fault codes' } }, { id: 'new', title: { hu: 'Ha semmi nem illik', en: 'When nothing fits' } }],
  keywords: ['szelep', 'valve', 'pneumatika', 'relé', 'aljzat', 'elosztó', 'modul', 'csatorna', 'channel', 'hibakód', 'fault', 'error code',
    'enum', 'választás', 'saját funkció', 'custom', 'egyetem', 'hobbi', 'DIY'],
  Content: () => (
    <>
      <Section id="blocks" title={{ hu: 'Építőkockák', en: 'Building blocks' }}>
        <P><T hu="Egy eszközhöz nem kell saját funkció a katalógusban: a meglévőkből bármi összerakható. Például egy pneumatikus szelepsor szelepenként egy kapcsoló (be = nyitva, az állapotot visszajelzi) és egy választás (a hibakód)."
          en="A device needs no feature of its own in the catalogue: anything is built from the ones there. A pneumatic valve row, say, is a switch per valve (on = open, its state reported back) and a choice (the fault code)." /></P>
        <SimpleTable head={[{ hu: 'Amit az eszköz tud', en: 'What the device does' }, { hu: 'Funkció', en: 'Feature' }]} rows={[
          [<T key="a" hu="be/ki, nyit/zár, visszajelzett állapottal" en="on/off, open/close, with its state reported" />, <Code key="b">switch</Code>],
          [<T key="a" hu="mozog, és megmondja, hol tart (nyílik, zárul, áll)" en="moves and tells where it is (opening, closing, stopped)" />, <Code key="b">cover</Code>],
          [<T key="a" hu="mér valamit (hőmérséklet, nyomás, fogyasztás…)" en="measures something (temperature, pressure, power…)" />, <><Code key="b">sensor:…</Code>, <Code key="c">power_meter</Code></>],
          [<T key="a" hu="saját nevű igen/nem állapot (állítható vagy csak olvasható)" en="a yes/no state with its own name (settable or read-only)" />, <Code key="b">binary</Code>],
          [<T key="a" hu="saját nevű szám, tartománnyal és egységgel" en="a number with its own name, range and unit" />, <Code key="b">number</Code>],
          [<T key="a" hu="értékek közül egy (üzemmód, hibakód)" en="one of some values (a mode, a fault code)" />, <Code key="b">enum</Code>],
          [<T key="a" hu="egyszeri parancs (nullázás, kalibrálás)" en="a one-off command (reset, calibrate)" />, <Code key="b">button</Code>],
          [<T key="a" hu="szöveg (firmware-verzió, utolsó üzenet)" en="text (firmware version, last message)" />, <Code key="b">text</Code>],
        ]} />
        <P><T hu="A választás értékeit a szerkesztőben magyarul írod be („Rendben, Alacsony nyomás”): az azonosítót a szerkesztő képezi, a nevek a strings.hu.json values részébe kerülnek, és a felület azokat mutatja."
          en="In the editor you type a choice's values by name (“OK, Low pressure”): the editor makes the ids, the names go to the values part of strings.hu.json, and the interface shows them." /></P>
      </Section>
      <Section id="many" title={{ hu: 'Tetszőleges számú csatorna', en: 'Any number of channels' }}>
        <P><T hu="Ha a csatornák száma nem a modelltől, hanem az eszköztől függ (bővíthető elosztó, szelepsor, modulok), jelöld be az új bekötésnél: „A számukat az eszköz mondja meg”. A models.json ekkor egy mintacsatornát ír le, és a bekötés annyi csatornát mutat, ahányat az eszköz az állapotában jelent; mindegyik olyan, mint az utolsó leírt csatorna. A parancsok is ezekre mennek."
          en="When the number of channels depends on the device, not the model (an extendable strip, a valve row, modules), tick “The device tells how many” for a new integration. models.json then describes one channel as the pattern, and the integration shows as many channels as the device reports in its state, each like the last channel described; commands go to them too." /></P>
      </Section>
      <Section id="faults" title={{ hu: 'Hibák és hibakódok', en: 'Faults and fault codes' }}>
        <P><T hu="Ha az egész eszköz nem érhető el vagy hibásan válaszol, a bekötés a közös hibakódok egyikét adja (unreachable, timeout, protocol_error…), a szövegük a strings.hu.json errors részében van. Egy csatorna saját hibáját (pl. beragadt szelep) egy választás mutatja, magyar nevű értékekkel."
          en="When the whole device cannot be reached or answers wrongly, the integration gives one of the common error codes (unreachable, timeout, protocol_error…), their words in the errors part of strings.hu.json. A channel's own fault (a stuck valve, say) shows as a choice with named values." /></P>
      </Section>
      <Section id="new" title={{ hu: 'Ha semmi nem illik', en: 'When nothing fits' }}>
        <P><T hu="A funkciókatalógus csak bővülhet, és a vezérlőkkel közös, ezért új funkciót a karbantartók vesznek fel. Javasold egy GitHub-hibajegyben (issue): mit tud az eszköz, milyen állapotai és parancsai vannak, és miért nem elég a fenti építőkockák egyike. Addig a saját funkciókkal (binary, number, enum, text, button) minden elérhető."
          en="The feature catalogue only grows and is shared with the controllers, so the maintainers add a new feature. Propose it in a GitHub issue: what the device does, its states and commands, and why none of the blocks above is enough. Meanwhile the generic features (binary, number, enum, text, button) reach everything." /></P>
      </Section>
    </>
  ),
};

function DescriptorExample() {
  const draft = { ...emptyDraft, name: 'Smart Plug Mini', maker: 'Példa Kft.', transport: 'wifi' as const, type: 'plug' as const,
    features: DEVICE_TYPES.find(item => item.id === 'plug')!.suggests };
  return <><Block>{JSON.stringify(manifestOf(draft), null, 2)}</Block><Block>{JSON.stringify(modelsOf(draft), null, 2)}</Block></>;
}

const descriptor: Page = {
  id: 'descriptor', section: 'bind', title: { hu: 'Leíró fájl', en: 'Description file' },
  toc: [{ id: 'fields', title: { hu: 'Mezők', en: 'Fields' } }, { id: 'example', title: { hu: 'Példa', en: 'Example' } }],
  Content: () => {
    const pick = useLocalized();
    return (
      <>
        <Section id="fields" title={{ hu: 'Mezők', en: 'Fields' }}>
          <SimpleTable head={[{ hu: 'Mező', en: 'Field' }, { hu: 'Jelentés', en: 'Meaning' }]} rows={[
            [<Code key="k">id</Code>, <T key="v" hu="kisbetű, szám és _, betűvel kezdve; a mappa neve" en="lower-case letters, digits and _, from a letter; the folder's name" />],
            [<Code key="k">transport</Code>, TRANSPORTS.map(item => `${item.id} (${pick(item.label)})`).join(', ')],
            [<Code key="k">iot_class</Code>, 'local_push, local_polling, cloud_push, cloud_polling, assumed'],
            [<Code key="k">pairing</Code>, 'confirm_device, code, credentials, press_button, choose_channels, address'],
            [<Code key="k">quality</Code>, 'draft, bronze, silver, gold'],
            [<Code key="k">requirements</Code>, <T key="v" hu="rögzített verziójú csomagok (név==verzió)" en="pinned packages (name==version)" />],
          ]} />
        </Section>
        <Section id="example" title={{ hu: 'Példa', en: 'Example' }}>
          <P><T hu="Egy mérős okosaljzat leíró fájljai, ahogy a szerkesztő elkészíti őket:" en="A metered smart plug's description files, as the editor makes them:" /></P>
          <DescriptorExample />
        </Section>
      </>
    );
  },
};

const sim: Page = {
  id: 'sim', section: 'bind', title: { hu: 'Szimulált központ', en: 'Simulated hub' },
  toc: [{ id: 'runs', title: { hu: 'Mi fut a böngészőben', en: 'What runs in the browser' } }],
  Content: () => (
    <Section id="runs" title={{ hu: 'Mi fut a böngészőben', en: 'What runs in the browser' }}>
      <P><T hu="A böngészőben Python fut (Pyodide). Ugyanaz a közös bekötési mag (drivers/_core), amit a vezérlők használnak, és mellette a te bekötésed. A szimulált vezérlő csempéje a bekötés által jelentett állapotot mutatja; minden parancs a bekötés execute() függvényén megy át, a katalógus ellenőrzi, és a mock kapja meg protokoll-üzenetként."
        en="Python runs in the browser (Pyodide): the same common integration core (drivers/_core) the controllers use, and your integration next to it. The simulated controller's tile shows the state your integration reports; every command goes through its execute(), is checked by the catalogue, and reaches the mock as a protocol message." /></P>
    </Section>
  ),
};

const levels: Page = {
  id: 'levels', section: 'bind', title: { hu: 'Megbízhatósági szintek', en: 'Reliability levels' },
  toc: [{ id: 'table', title: { hu: 'A szintek', en: 'The levels' } }],
  Content: () => (
    <Section id="table" title={{ hu: 'A szintek', en: 'The levels' }}>
      <SimpleTable head={[{ hu: 'Szint', en: 'Level' }, { hu: 'Feltétel', en: 'Condition' }]} rows={[
        [<Code key="k">draft</Code>, <T key="v" hu="Protokoll a leírásból, a mockos tesztek zöldek, valódi eszközön még nem futott. A felületen „kísérleti” jelzés." en="Protocol from the documentation, mock tests green, not yet run on a real device. Marked “experimental” in the UI." />],
        [<Code key="k">bronze</Code>, <T key="v" hu="Valódi eszközön működik az alapfunkció, van NOTES.md és valódi fixtures." en="The basic feature works on a real device; NOTES.md and real fixtures exist." />],
        [<Code key="k">silver</Code>, <T key="v" hu="Kapcsolatvesztés után magától helyreáll, minden hibakód lefedett, van diagnosztika, nincs kézi lépés." en="Recovers by itself after a lost link, every error code covered, diagnostics, no manual step." />],
        [<Code key="k">gold</Code>, <T key="v" hu="Felfedezés, teljes párosítás, élő vezérlés, ahol értelmes, és minden ismert modell a táblában." en="Discovery, full pairing, live control where it makes sense, every known model in the table." />],
      ]} />
    </Section>
  ),
};

// ---- Hogyan működik -------------------------------------------------------------------------------------------

const arch: Page = {
  id: 'arch', section: 'how', title: { hu: 'Architektúra', en: 'Architecture' },
  toc: [{ id: 'parts', title: { hu: 'A részek', en: 'The parts' } }, { id: 'model', title: { hu: 'Adatmodell', en: 'Data model' } }],
  Content: () => (
    <>
      <Section id="parts" title={{ hu: 'A részek', en: 'The parts' }}>
        <P><T hu="A központ tartja a felhasználókat, a jogokat és a felületet. A vezérlők az otthonokban futnak, és a bekötéseiken keresztül beszélnek az eszközökkel. A vezérlők a központ verziójára frissülnek automatikusan, így egy új bekötés a következő kiadással mindenhová eljut."
          en="The hub holds the users, the rights and the UI. The controllers run in the homes and talk to the devices through their integrations. Controllers update to the hub's version automatically, so a new integration reaches every home with the next release." /></P>
      </Section>
      <Section id="model" title={{ hu: 'Adatmodell', en: 'Data model' }}>
        <Block>{'eszköz / device\n └─ csatorna / channel (1, 2, …)\n     └─ funkció / capability (switch, light, sensor:temperature, …)\n         └─ tulajdonság / property (on, brightness, value, …)'}</Block>
      </Section>
    </>
  ),
};

const security: Page = {
  id: 'security', section: 'how', title: { hu: 'Biztonság', en: 'Security' },
  toc: [{ id: 'principles', title: { hu: 'Alapelvek', en: 'Principles' } }],
  Content: () => (
    <Section id="principles" title={{ hu: 'Alapelvek', en: 'Principles' }}>
      <P>• <T hu="Helyi először: ahol az eszköz engedi, a vezérlő a helyi hálózaton beszél vele, felhő nélkül." en="Local first: where the device allows it, the controller talks to it on the local network, without a cloud." /></P>
      <P>• <T hu="A diagnosztikában és a naplóban nincs titok." en="No secret in diagnostics or logs." /></P>
      <P>• <T hu="A vezérlőn nincs kézi lépés, és a bekötés nem nyúl a rendszer beállításaihoz." en="No manual step on a controller, and an integration never changes system settings." /></P>
      <P>• <T hu="A szerkesztő mindent a böngészőben futtat; regisztráció és szerver csak a következő lépésnél kell." en="The editor runs everything in the browser; registration and a server are needed only for the next step." /></P>
    </Section>
  ),
};

const GLOSSARY: [string, Both, Both][] = [
  ['driver', { hu: 'eszközbekötés (fejlesztőknek: integráció)', en: 'integration' }, { hu: 'a felhasználó a saját eszközét köti be', en: 'the user integrates their own device' }],
  ['driver standard', { hu: 'bekötési szabályok', en: 'integration rules' }, { hu: '', en: '' }],
  ['mock central', { hu: 'szimulált központ', en: 'simulated hub' }, { hu: '', en: '' }],
  ['manifest', { hu: 'leíró fájl', en: 'description file' }, { hu: '', en: '' }],
  ['capability', { hu: 'funkció', en: 'feature' }, { hu: '„amit az eszköz tud”', en: '“what the device can do”' }],
  ['quality level', { hu: 'megbízhatósági szint', en: 'reliability level' }, { hu: '', en: '' }],
];

const glossary: Page = {
  id: 'glossary', section: 'how', title: { hu: 'Szótár', en: 'Glossary' },
  toc: [{ id: 'words', title: { hu: 'Kifejezések', en: 'Words' } }],
  Content: () => (
    <Section id="words" title={{ hu: 'Kifejezések', en: 'Words' }}>
      <P><T hu="A dokumentáció a felhasználó nyelvén ír; a fejlesztői kifejezések itt vannak." en="The documentation uses the user's words; the developer terms are here." /></P>
      <SimpleTable head={[{ hu: 'Fejlesztői szó', en: 'Developer term' }, { hu: 'Itt', en: 'Here' }, { hu: 'Megjegyzés', en: 'Note' }]}
        rows={GLOSSARY.map(([term, here, note]) => [<Code key="t">{term}</Code>, <T key="h" {...here} />, <T key="n" {...note} />])} />
    </Section>
  ),
};

export const PAGES: Page[] = [overview, first, local, github, bug, rules, functions, recipes, descriptor, sim, levels, arch, security, glossary];
