/** The boot drive's page: what is on the machine, changing it for the other system, and the backups. */
import { sha256 } from '@noble/hashes/sha2.js';
import { ruleTitle, whyItStays, type RuleKind, type StayingRule } from '../../../central/src/ruleMoves';
import { el, field } from '../../wifi/page/dom';
import { seal } from '../../wifi/page/seal';

type System = 'ph' | 'ha';
interface Backup { file: string; system: System; version: string | null; made: number }
interface Machine {
  disk: string; disk_size: number; system: System | 'empty' | 'other'; version: string | null; unfinished: { to?: System; backup?: string } | null; backups: Backup[];
  goes: { rooms: string[]; devices: { name: string; room: string | null }[]; left: { name: string; reason: string }[]; rules: { moves: { kind: RuleKind; name: string }[]; left: StayingRule[] } };
}
interface Job { action: string; running: boolean; step: string; share: number | null; error: string | null; touched?: boolean; given?: boolean }
interface State { job: Job | null; disks?: { path: string; size: number; model: string }[]; machine?: Machine | null; images?: System[]; model?: string }

const texts = {
  hu: {
    title: 'Perecix boot-pendrive', language: 'English', looking: 'Megnézem, mi van a gépen…', lost: 'Nem érem el a gépet. Be van kapcsolva, és ugyanazon a hálózaton van a telefon?',
    driveCodeNew: 'A pendrive kódja', driveCodeNewHint: 'Írd rá a pendrive-ra. Minden indításkor ezt kéri ez az oldal, hogy más ne nyúlhasson a géphez.',
    driveCode: 'A pendrive-ra írt kód', driveCodeAsk: 'Add meg a pendrive kódját', next: 'Tovább', drive_code: 'Ez nem a pendrive kódja.', slow: 'Várj pár másodpercet, és próbáld újra.',
    driveCodeLost: 'Elveszett? Dugd a pendrive-ot egy számítógépbe, készíts a bootfs meghajtón egy perecix-new-code nevű mappát, és indítsd újra róla a gépet. A mentések megmaradnak.',
    noDisk: 'Nem találok lemezt vagy kártyát a gépben a pendrive-on kívül.', whichDisk: 'Melyik lemezzel dolgozzak?', disk: 'Lemez',
    onMachine: 'A gépen most ez van: {system}', empty: 'A gép lemeze üres.', other: 'A gépen olyan rendszer van, amit nem ismerek. Ehhez nem nyúlok.',
    version: 'Verzió: {version}', toHa: 'Váltás erre: HA', toPh: 'Váltás erre: PH', putHa: 'HA telepítése', putPh: 'PH telepítése', noImage: 'Ehhez a géphez nincs {system} a pendrive-on.',
    comes: 'Ezek átmennek', stays: 'Ezeket utána neked kell felvenni', rulesCome: 'Jelenetek és automatizmusok, amelyek átmennek', rulesStay: 'Jelenetek és automatizmusok, amelyek nem mennek át', rulesLater: 'Az új rendszer az indulása után megmutatja, melyik ment át.', none: 'Nincs átvihető eszköz.', rooms: 'Szobák: {rooms}',
    before: 'Előbb teljes mentés készül a pendrive-ra, és vissza is olvasom. A gép csak utána változik.', haNet: 'A HA első indulásához kábeles internet kell.',
    codeTitle: 'Írd le ezt a kódot', codeHint: 'Csak ezzel lehet visszaállítani a mentést. Sehol nem tárolom, és később nem tudom újra megmutatni.',
    codeAgain: 'Írd be a leírt kód utolsó négy jelét', codeWrong: 'Ez nem egyezik a kód végével.', start: 'Indulhat', cancel: 'Mégse',
    backups: 'Mentések', backupOf: '{system} {version}, {date}', restore: 'Visszaállítás', restoreTitle: 'Visszaállítás: {backup}',
    restoreHint: 'A gépen lévő rendszer helyére ez kerül, pontosan úgy, ahogy a mentéskor volt.', restoreUnsaved: 'A gépen most lévő rendszerről előbb készíts mentést, különben elvész.', restoreOther: 'A gép lemezén olyasmi van, amit nem ismerek. A visszaállítás törli.',
    code: 'A mentés kódja', bring: 'Hozza át azokat az eszközöket is, amelyek a mostani rendszerben vannak', save: 'Mentés készítése', noBackups: 'Még nincs mentés a pendrive-on.',
    unfinished: 'Az előző munka félbemaradt, a gép most nem indul el magától. Folytasd, vagy állítsd vissza a mentést.', saving: 'Mentés és ellenőrzés…', writing: 'Az új rendszer írása és ellenőrzése…',
    restoring: 'Visszaállítás…', starting: 'Előkészítem…', dontPull: 'Ne húzd ki a pendrive-ot, és ne kapcsold ki a gépet.', done_switch: 'Kész, a gépen már az új rendszer van.', done_save: 'Kész, a mentés jó.', notGiven: 'Az eszközöket nem tudtam átvinni, azokat neked kell felvenni.',
    done_restore: 'Kész, a rendszer visszakerült.', after: 'Kapcsold ki a gépet, húzd ki a pendrive-ot, majd kapcsold be újra.', off: 'A gép kikapcsolása', offNow: 'A gép kikapcsol. Várj, amíg a zöld fény már nem villog, utána húzd ki a pendrive-ot. Az otthoni wifi jelszavát a pendrive elfelejti.', back: 'Vissza',
    safe: 'A gépen nem változott semmi.', broken: 'A gépen most nincs működő rendszer. Próbáld újra, vagy állítsd vissza a mentést.',
    wrong_code: 'Ez a kód nem jó ehhez a mentéshez.', damaged: 'A mentés sérült, nem használom.', no_space: 'Nincs elég hely a pendrive-on a mentéshez.', too_small: 'A gép lemeze ehhez túl kicsi.',
    no_backup: 'Nincs hozzá mentés.', same_system: 'Már ez a rendszer van a gépen.', no_system: 'A gépen nincs olyan rendszer, amit ismerek.', no_image: 'Ehhez a géphez nincs ilyen rendszer a pendrive-on.',
    failed: 'Nem sikerült.', busy: 'Már dolgozom valamin.', changed: 'Közben más lett a gépen. Nézd meg újra.', invalid: 'Nem sikerült elküldeni.',
    r_pair_again: 'párosítani kell', r_maker_account: 'a gyártó fiókjával kell belépni', r_set_on_device: 'a készülék oldalán kell beállítani', r_simulated: 'szimulált eszköz', r_add_by_address: 'a címével kell felvenni',
    r_found_by_ha: 'a HA magától megtalálja', r_not_in_ha: 'a HA alapból nem kezeli', r_radio: 'Zigbee, Z-Wave vagy Matter, ezt a PH még nem ismeri', r_not_in_ph: 'a PH még nem ismeri', r_other: 'a másik rendszer nem tudja átvenni',
  },
  en: {
    title: 'Perecix boot drive', language: 'Magyar', looking: 'Looking at the machine…', lost: 'I cannot reach the machine. Is it on, and is the phone on the same network?',
    driveCodeNew: 'The drive’s code', driveCodeNewHint: 'Write it on the drive. This page asks for it at every start, so nobody else can touch the machine.',
    driveCode: 'The code written on the drive', driveCodeAsk: 'Enter the drive’s code', next: 'Next', drive_code: 'This is not the drive’s code.', slow: 'Wait a few seconds and try again.',
    driveCodeLost: 'Lost it? Plug the drive into a computer, make a folder named perecix-new-code on its bootfs disk, and start the machine from it again. The backups stay.',
    noDisk: 'I find no disk or card in the machine besides this drive.', whichDisk: 'Which disk should I work with?', disk: 'Disk',
    onMachine: 'On the machine now: {system}', empty: 'The machine’s disk is empty.', other: 'The machine has a system I do not know. I leave it alone.',
    version: 'Version: {version}', toHa: 'Switch to HA', toPh: 'Switch to PH', putHa: 'Install HA', putPh: 'Install PH', noImage: 'The drive has no {system} for this machine.',
    comes: 'These go over', stays: 'You add these afterwards', rulesCome: 'Scenes and automations that go over', rulesStay: 'Scenes and automations that do not go over', rulesLater: 'Once started, the new system shows which of them went over.', none: 'No device can go over.', rooms: 'Rooms: {rooms}',
    before: 'First a full backup goes onto the drive, and I read it back. The machine changes only after that.', haNet: 'HA needs internet by cable for its first start.',
    codeTitle: 'Write this code down', codeHint: 'Only this can restore the backup. I keep it nowhere and cannot show it again later.',
    codeAgain: 'Type the last four characters of the code you wrote down', codeWrong: 'This is not how the code ends.', start: 'Start', cancel: 'Cancel',
    backups: 'Backups', backupOf: '{system} {version}, {date}', restore: 'Restore', restoreTitle: 'Restore: {backup}',
    restoreHint: 'This takes the place of the system on the machine, exactly as it was when the backup was made.', restoreUnsaved: 'Back up the system that is on the machine first, or it is lost.', restoreOther: 'The machine’s disk holds something I do not know. Restoring erases it.',
    code: 'The backup’s code', bring: 'Also bring over the devices that are in the present system', save: 'Make a backup', noBackups: 'No backup on the drive yet.',
    unfinished: 'The last job was cut short, and the machine does not start by itself now. Go on with it, or restore the backup.', saving: 'Backing up and checking…', writing: 'Writing and checking the new system…',
    restoring: 'Restoring…', starting: 'Getting ready…', dontPull: 'Do not pull the drive out or switch the machine off.', done_switch: 'Done, the new system is on the machine.', done_save: 'Done, the backup is good.', notGiven: 'I could not bring the devices over, you add them yourself.',
    done_restore: 'Done, the system is back.', after: 'Switch the machine off, pull the drive out, then switch it on again.', off: 'Switch the machine off', offNow: 'The machine is switching off. Wait until the green light stops blinking, then pull the drive out. The drive forgets the home Wi-Fi’s password.', back: 'Back',
    safe: 'Nothing has changed on the machine.', broken: 'The machine has no working system now. Try again, or restore the backup.',
    wrong_code: 'This is not the code of this backup.', damaged: 'The backup is damaged, I do not use it.', no_space: 'The drive has no room for the backup.', too_small: 'The machine’s disk is too small for this.',
    no_backup: 'There is no backup for it.', same_system: 'This system is on the machine already.', no_system: 'The machine has no system I know.', no_image: 'The drive has no such system for this machine.',
    failed: 'It did not work.', busy: 'I am working on something already.', changed: 'The machine has changed meanwhile. Look again.', invalid: 'It could not be sent.',
    r_pair_again: 'has to be paired', r_maker_account: 'sign in with its maker’s account', r_set_on_device: 'set it on the device’s page', r_simulated: 'simulated device', r_add_by_address: 'add it by its address',
    r_found_by_ha: 'HA finds it by itself', r_not_in_ha: 'HA has no built-in support for it', r_radio: 'Zigbee, Z-Wave or Matter, PH does not know it yet', r_not_in_ph: 'PH does not know it yet', r_other: 'the other system cannot take it over',
  },
};
type Language = keyof typeof texts;
type Key = keyof typeof texts.hu;
type View = { kind: 'home' } | { kind: 'code'; action: 'switch' | 'save'; system?: System } | { kind: 'restore'; backup: Backup } | { kind: 'off' };

const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';  // boot/drive/backup.py
const NAMES = { ph: 'PH (Perecix Home)', ha: 'HA (Home Assistant)' };
const hex = (bytes: Uint8Array) => Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');

let language: Language = navigator.language.toLowerCase().startsWith('hu') ? 'hu' : 'en';
let state: State | undefined;
let serverKey = '';
let view: View = { kind: 'home' };
let trouble: Key | undefined;
let refused: 'code' | 'lost' | undefined;
let driveCode: string | undefined;  // the drive's first code, made here; undefined when it has one
let code = '';
const typed = { drive: '', end: '', code: '', bring: true };
let timer = 0;

// This browser's own word for the drive: kept, so that the page can be loaded again in the middle of a job.
const token = localStorage.getItem('perecix-drive') ?? hex(crypto.getRandomValues(new Uint8Array(24)));
localStorage.setItem('perecix-drive', token);
const mark = hex(sha256(new TextEncoder().encode('perecix drive mark ' + token)));

const t = (key: Key, values: Record<string, string> = {}) => texts[language][key].replace(/\{(\w+)\}/g, (_, name: string) => values[name] ?? '');
const known = (key: string | null | undefined, otherwise: Key): Key => key && key in texts.hu ? key as Key : otherwise;

const plain = (code: string) => code.trim().toUpperCase().replace(/O/g, '0').replace(/[IL]/g, '1');

function newCode(length = 20) {
  const picked = Array.from(crypto.getRandomValues(new Uint8Array(length)), byte => ALPHABET[byte % 32]).join('');
  return picked.match(/.{4}/g)!.join('-');
}

async function send(action: string, more: Record<string, unknown> = {}) {
  trouble = undefined;
  try {
    const answer = await fetch('/api/do', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(seal({ ...more, action, token, number: Date.now() }, serverKey)) });
    if (answer.status === 403) { await askCode(); draw(); return false; }
    if (!answer.ok) trouble = known((await answer.json() as { error?: string }).error, 'invalid');
  } catch { trouble = 'lost'; }
  return !trouble;
}

async function key() {
  const answer = await (await fetch('/api/key')).json() as { key: string; new: boolean };
  serverKey = answer.key;
  return answer.new;
}

async function askCode() {
  const first = await key();
  driveCode = first ? driveCode ?? newCode(8) : undefined;
  refused = 'code';
}

async function giveCode(given: string) {
  try {
    await askCode();  // it may have been started again, or got its code from another phone
    if (await send('hello', { drive_code: given, new: driveCode !== undefined })) { refused = undefined; state = undefined; typed.drive = ''; void ask(); }
    else if (trouble === 'drive_code') await askCode();
  } catch { trouble = 'lost'; }
  draw();
}

async function ask() {
  window.clearTimeout(timer);
  const before = JSON.stringify([state, refused]);
  try {
    if (!serverKey) await key();
    const answer = await fetch('/api/state', { headers: { 'X-Perecix-Mark': mark } });
    if (answer.status === 403) await askCode();  // it was started again, or another phone gave the code
    else { state = await answer.json() as State; refused = undefined; }
  } catch { refused = view.kind === 'off' ? undefined : 'lost'; serverKey = ''; }
  if (JSON.stringify([state, refused]) !== before) draw();
  if (refused !== 'code') timer = window.setTimeout(() => void ask(), state?.job?.running || refused || !state ? 1500 : 5000);
}

function go(next: View) {
  view = next;
  trouble = undefined;
  typed.end = '';
  typed.code = '';
  typed.bring = true;
  code = next.kind === 'code' ? newCode() : '';
  draw();
  window.scrollTo(0, 0);
}

async function act(action: string, more: Record<string, unknown>) {
  if (await send(action, { ...more, found: state?.machine?.system })) {
    state = { ...state, job: { action, running: true, step: 'start', share: 0, error: null } };
    go({ kind: 'home' });
    void ask();
  } else draw();
}

const button = (label: string, onclick: () => void, className = 'plain') => el('button', { type: 'button', className, onclick }, label);
const quiet = (text: string) => el('p', { className: 'quiet' }, text);
const alarm = (text: string) => el('p', { className: 'bad', role: 'alert' }, text);
const card = (...children: (Node | string)[]) => el('section', {}, ...children);
const nameOf = (backup: Backup) => t('backupOf', { system: backup.system.toUpperCase(), version: backup.version ?? '', date: new Date(backup.made * 1000).toLocaleString(language) });

function draw() {
  const focused = document.activeElement?.id;
  document.documentElement.lang = language;
  document.title = t('title');
  document.getElementById('page')!.replaceChildren(
    el('header', {}, t('title'), el('button', { id: 'language', className: 'small', type: 'button', onclick: () => { language = language === 'hu' ? 'en' : 'hu'; draw(); } }, t('language'))),
    ...content());
  if (focused) document.getElementById(focused)?.focus();
}

function content(): HTMLElement[] {
  if (refused === 'lost') return [card(alarm(t(refused)))];
  if (refused) return [driveCodeCard()];
  if (view.kind === 'off') return [card(el('p', {}, t('offNow')))];
  if (!state) return [card(quiet(t('looking')))];
  if (state.job) return [working(state.job)];
  if (!state.disks?.length) return [card(alarm(t('noDisk')))];
  if (!state.machine) return [choose(state.disks)];
  if (view.kind === 'code') return [codeCard(view, state.machine)];
  if (view.kind === 'restore') return [restoreCard(view.backup, state.machine)];
  return [machineCard(state.machine), backupsCard(state.machine)];
}

function working(job: Job) {
  if (job.running) {
    const step: Key = job.step === 'start' ? 'starting' : known(job.step, 'starting');
    const bar = el('progress', { max: 1, ...(job.share === null ? {} : { value: job.share }) });
    bar.setAttribute('aria-label', t(step));
    return card(el('h1', {}, t(step)), bar, el('p', { role: 'status' }, job.share === null ? '' : `${Math.floor(job.share * 100)}%`), quiet(t('dontPull')));
  }
  const forget = () => void send('forget').then(() => { state = undefined; go({ kind: 'home' }); return ask(); });
  if (job.error) return card(alarm(t(known(job.error, 'failed'))), el('p', {}, t(job.touched ? 'broken' : 'safe')), button(t('back'), forget, 'main'));
  if (job.action === 'save') return card(el('p', { className: 'good' }, t('done_save')), button(t('back'), forget, 'main'));
  return card(el('p', { className: 'good' }, t(job.action === 'restore' ? 'done_restore' : 'done_switch')), ...(job.given === false ? [el('p', { className: 'bad' }, t('notGiven'))] : []), el('p', {}, t('after')),
    button(t('off'), () => void send('off').then(sent => sent ? go({ kind: 'off' }) : draw()), 'main'), button(t('back'), forget));
}

function driveCodeCard() {
  const input = el('input', { value: typed.drive, required: true, autocomplete: 'off', maxLength: 12, oninput: (event: Event) => { typed.drive = (event.target as HTMLInputElement).value; } });
  input.setAttribute('autocapitalize', 'characters');
  const first = driveCode;
  return card(el('h1', {}, t(first ? 'driveCodeNew' : 'driveCodeAsk')),
    ...(first ? [el('p', { className: 'code' }, first), quiet(t('driveCodeNewHint'))] : []),
    el('form', { onsubmit: (event: Event) => {
      event.preventDefault();
      if (first && plain(typed.drive) !== first.slice(-4)) { trouble = 'codeWrong'; draw(); return; }
      void giveCode(first ?? typed.drive);
    } }, ...field('drive', t(first ? 'codeAgain' : 'driveCode'), input), ...(trouble ? [alarm(t(trouble))] : []),
      el('button', { type: 'submit', className: 'main' }, t('next'))), ...(first ? [] : [quiet(t('driveCodeLost'))]));
}

function choose(disks: NonNullable<State['disks']>) {
  return card(el('h1', {}, t('whichDisk')), ...disks.map(item => button(`${item.model || t('disk')}, ${Math.round(item.size / 1e9)} GB`,
    () => void send('choose', { disk: item.path }).then(() => { state = undefined; draw(); return ask(); }))));
}

function machineCard(machine: Machine) {
  const known = machine.system === 'ph' || machine.system === 'ha';
  const targets: System[] = machine.system === 'ph' ? ['ha'] : machine.system === 'ha' ? ['ph'] : ['ph', 'ha'];
  const reason = (key: string) => t(`r_${key}` in texts.hu ? `r_${key}` as Key : 'r_other');
  const list = (title: Key, items: string[]) => items.length ? [el('h2', {}, t(title)), el('ul', {}, ...items.map(item => el('li', {}, item)))] : [];
  return card(
    el('h1', {}, machine.unfinished ? t('title') : known ? t('onMachine', { system: NAMES[machine.system as System] }) : t(machine.system === 'empty' ? 'empty' : 'other')),
    ...(known && machine.version ? [quiet(t('version', { version: machine.version }))] : []),
    ...(trouble ? [alarm(t(trouble))] : []), ...(machine.unfinished ? [alarm(t('unfinished'))] : []),
    ...(known ? [
      ...(machine.goes.rooms.length ? [el('p', {}, t('rooms', { rooms: machine.goes.rooms.join(', ') }))] : []),
      ...(machine.goes.devices.length ? list('comes', machine.goes.devices.map(item => item.room ? `${item.name} (${item.room})` : item.name)) : [quiet(t('none'))]),
      ...list('stays', machine.goes.left.map(item => `${item.name}: ${reason(item.reason)}`)),
      ...list('rulesCome', machine.goes.rules.moves.map(item => ruleTitle(language, item))), ...(machine.goes.rules.moves.length ? [quiet(t('rulesLater'))] : []),
      ...list('rulesStay', machine.goes.rules.left.map(item => `${ruleTitle(language, item)}: ${whyItStays(language, item)}`)), quiet(t('before'))] : []),
    ...(machine.system === 'other' && !machine.unfinished ? [] : targets.flatMap(system => state?.images?.includes(system)
      ? [...(system === 'ha' ? [quiet(t('haNet'))] : []), button(t(known ? system === 'ha' ? 'toHa' : 'toPh' : system === 'ha' ? 'putHa' : 'putPh'),
        () => known ? go({ kind: 'code', action: 'switch', system }) : void act('switch', { system }), 'main')]
      : [quiet(t('noImage', { system: system.toUpperCase() }))])));
}

function backupsCard(machine: Machine) {
  const known = machine.system === 'ph' || machine.system === 'ha';
  return card(el('h1', {}, t('backups')), ...(machine.backups.length ? [] : [quiet(t('noBackups'))]),
    ...machine.backups.flatMap(backup => [el('p', { className: 'last' }, nameOf(backup)), button(t('restore'), () => go({ kind: 'restore', backup }))]),
    ...(known && !machine.unfinished ? [button(t('save'), () => go({ kind: 'code', action: 'save' }))] : []));
}

function codeCard(next: { action: 'switch' | 'save'; system?: System }, machine: Machine) {
  const input = el('input', { value: typed.end, required: true, maxLength: 4, autocomplete: 'off', oninput: (event: Event) => { typed.end = (event.target as HTMLInputElement).value; } });
  input.setAttribute('autocapitalize', 'characters');
  return card(el('h1', {}, t('codeTitle')), el('p', { className: 'code' }, code), quiet(t('codeHint')),
    el('form', { onsubmit: (event: Event) => {
      event.preventDefault();
      if (plain(typed.end) !== code.slice(-4)) { trouble = 'codeWrong'; draw(); return; }
      void act(next.action, { code, system: next.system });
    } }, ...field('end', t('codeAgain'), input), ...(trouble ? [alarm(t(trouble))] : []), ...(next.action === 'switch' && machine.system !== 'empty' ? [el('p', { className: 'quiet last' }, t('before'))] : []),
      el('button', { type: 'submit', className: 'main' }, t('start')), button(t('cancel'), () => go({ kind: 'home' }))));
}

function restoreCard(backup: Backup, machine: Machine) {
  const input = el('input', { value: typed.code, required: true, autocomplete: 'off', maxLength: 40, oninput: (event: Event) => { typed.code = (event.target as HTMLInputElement).value; } });
  input.setAttribute('autocapitalize', 'characters');
  const crossing = (machine.system === 'ph' || machine.system === 'ha') && machine.system !== backup.system && !machine.unfinished;
  const newer = (machine.system === 'ph' || machine.system === 'ha') && !machine.unfinished;
  return card(el('h1', {}, t('restoreTitle', { backup: nameOf(backup) })), quiet(t('restoreHint')), ...(newer ? [el('p', {}, t('restoreUnsaved'))] : machine.system === 'other' ? [alarm(t('restoreOther'))] : []),
    el('form', { onsubmit: (event: Event) => { event.preventDefault(); void act('restore', { file: backup.file, code: typed.code, bring: crossing && typed.bring }); } },
      ...field('code', t('code'), input),
      ...(crossing ? [el('label', { className: 'show' }, el('input', { id: 'bring', type: 'checkbox', checked: typed.bring, onchange: () => { typed.bring = !typed.bring; } }), t('bring'))] : []),
      ...(trouble ? [alarm(t(trouble))] : []), el('button', { type: 'submit', className: 'main' }, t('restore')), button(t('cancel'), () => go({ kind: 'home' }))));
}

draw();
void ask();
