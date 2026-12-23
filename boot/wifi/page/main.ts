/** The page on the Pi's own Wi-Fi: which home Wi-Fi it should join, and its password (sealed, seal.ts). */
import { el, field } from './dom';
import { seal } from './seal';

interface Network { ssid: string; signal: number; secured: boolean; supported: boolean }
interface State { key: string; networks: Network[]; countries: string[]; address: string; error?: string; tried?: string }

const texts = {
  hu: {
    title: 'Csatlakozás az otthoni wifihez', hint: 'Melyik wifin legyen ez a gép? Válaszd ki, és add meg a jelszavát.',
    network: 'Az otthoni wifi neve', choose: 'Válassz…', other: 'Másik, a nevét beírom', name: 'A wifi pontos neve', open: 'nyílt', unsupported: 'céges, nem támogatott',
    password: 'A wifi jelszava', show: 'Mutasd a jelszót', country: 'Ország', countryHint: 'A wifi szabályai országonként mások.', join: 'Csatlakozás',
    cable: 'Kábellel is lehet: dugd be a routerbe, és ez a wifi bezárul.', joining: 'Csatlakozom…', joiningTo: 'Most csatlakozom ehhez: {ssid}. Ez a wifi közben eltűnik.',
    next1: 'Csatlakozz a telefonnal ehhez: {ssid}.', next2: 'Egy perc múlva nyisd meg: {address}',
    again: 'Ha a Perecix wifi újra megjelenik, nem sikerült. Csatlakozz rá megint, és itt látod, miért.',
    wrong_password: 'Nem sikerült: {ssid} nem fogadta el a jelszót.', not_found: 'Nem sikerült: nem találom ezt a wifit: {ssid}. Közelebb kell vinni a routerhez?',
    no_address: 'Nem sikerült: {ssid} nem adott címet a gépnek. Indítsd újra a routert.', failed: 'Nem sikerült csatlakozni ehhez: {ssid}. Próbáld újra.',
    not_sent: 'Nem ért oda. Nézd meg, hogy a telefon még a Perecix wifin van-e.', short: 'A jelszó 8–63 karakter.', language: 'English',
  },
  en: {
    title: 'Join your home Wi-Fi', hint: 'Which Wi-Fi should this machine be on? Choose it and enter its password.',
    network: 'Your home Wi-Fi', choose: 'Choose…', other: 'Another one, I type its name', name: 'The exact name of the Wi-Fi', open: 'open', unsupported: 'company network, not supported',
    password: 'Its password', show: 'Show the password', country: 'Country', countryHint: 'The rules of Wi-Fi differ by country.', join: 'Join',
    cable: 'A cable works too: plug it into the router and this Wi-Fi closes.', joining: 'Joining…', joiningTo: 'Now joining: {ssid}. This Wi-Fi goes away meanwhile.',
    next1: 'Connect your phone to: {ssid}.', next2: 'In a minute, open: {address}',
    again: 'If the Perecix Wi-Fi comes back, it did not work. Connect to it again and you will see why here.',
    wrong_password: 'It did not work: {ssid} did not accept the password.', not_found: 'It did not work: I cannot find this Wi-Fi: {ssid}. Closer to the router?',
    no_address: 'It did not work: {ssid} gave the machine no address. Restart the router.', failed: 'Could not join: {ssid}. Try again.',
    not_sent: 'It did not get there. Check that the phone is still on the Perecix Wi-Fi.', short: 'The password is 8–63 characters.', language: 'Magyar',
  },
};
type Language = keyof typeof texts;
type Key = keyof typeof texts.hu;

let language: Language = navigator.language.toLowerCase().startsWith('hu') ? 'hu' : 'en';
let state: State | undefined;
let joining: string | undefined;
const form = { chosen: '', name: '', password: '', show: false, country: navigator.language.split('-')[1]?.toUpperCase() ?? (language === 'hu' ? 'HU' : '') };
let failure: Key | undefined;

const t = (key: Key, values: Record<string, string> = {}) => texts[language][key].replace(/\{(\w+)\}/g, (_, name: string) => values[name] ?? '');

function draw() {
  const focused = document.activeElement?.id;  // everything is made again
  document.documentElement.lang = language;
  document.title = t('title');
  const page = document.getElementById('page')!;
  page.replaceChildren(
    el('header', {}, 'Perecix Home', el('button', { id: 'language', className: 'small', type: 'button', onclick: () => { language = language === 'hu' ? 'en' : 'hu'; draw(); } }, t('language'))),
    joining !== undefined ? afterwards(joining) : state ? choice(state) : el('section', {}, el('p', { className: 'quiet' }, '…')),
  );
  if (focused) document.getElementById(focused)?.focus();
}

function choice(now: State) {
  const other = form.chosen === '\n';
  const network = now.networks.find(item => item.ssid === form.chosen);
  const secured = other || !network || network.secured;
  const countryName = (code: string) => { try { return new Intl.DisplayNames([language], { type: 'region' }).of(code) ?? code; } catch { return code; } };
  const networks = el('select', { required: true, onchange: (event: Event) => { form.chosen = (event.target as HTMLSelectElement).value; draw(); } },
    el('option', { value: '' }, t('choose')),
    ...now.networks.map(item => el('option', { value: item.ssid, disabled: !item.supported },
      item.ssid + (!item.supported ? ` (${t('unsupported')})` : item.secured ? '' : ` (${t('open')})`))),
    el('option', { value: '\n' }, t('other')));
  networks.value = form.chosen;
  const countries = el('select', { required: true, onchange: (event: Event) => { form.country = (event.target as HTMLSelectElement).value; } },
    el('option', { value: '' }, t('choose')),
    ...now.countries.map(code => ({ code, name: countryName(code) })).sort((a, b) => a.name.localeCompare(b.name, language))
      .map(({ code, name }) => el('option', { value: code }, name)));
  countries.value = now.countries.includes(form.country) ? form.country : '';
  const password = el('input', { type: form.show ? 'text' : 'password', value: form.password, autocomplete: 'off', required: true, minLength: 8, maxLength: 63,
    oninput: (event: Event) => { form.password = (event.target as HTMLInputElement).value; } });
  password.setAttribute('autocapitalize', 'none');
  const said = failure ? t(failure) : now.error ? t(now.error in texts.hu ? now.error as Key : 'failed', { ssid: now.tried ?? '' }) : undefined;
  return el('section', {},
    el('h1', {}, t('title')), el('p', { className: 'quiet' }, t('hint')),
    ...(said ? [el('p', { className: 'bad', role: 'alert' }, said)] : []),
    el('form', { onsubmit: (event: Event) => { event.preventDefault(); void join(now, other ? form.name : form.chosen, secured, other); } },
      ...field('network', t('network'), networks),
      ...(other ? field('name', t('name'), el('input', { value: form.name, required: true, maxLength: 32, autocomplete: 'off',
        oninput: (event: Event) => { form.name = (event.target as HTMLInputElement).value; } })) : []),
      ...(secured ? [...field('password', t('password'), password),
        el('label', { className: 'show' }, el('input', { id: 'show', type: 'checkbox', checked: form.show, onchange: () => { form.show = !form.show; draw(); } }), t('show'))] : []),
      ...field('country', t('country'), countries), el('p', { className: 'quiet' }, t('countryHint')),
      el('button', { className: 'main', type: 'submit' }, t('join'))),
    el('p', { className: 'quiet last' }, t('cable')));
}

function afterwards(ssid: string) {
  return el('section', {}, el('h1', {}, t('joining')), el('p', {}, t('joiningTo', { ssid })),
    el('ol', {}, el('li', {}, t('next1', { ssid })), el('li', {}, t('next2', { address: state?.address ?? 'http://perecix.local' }))),
    el('p', { className: 'quiet' }, t('again')));
}

async function join(now: State, ssid: string, secured: boolean, hidden: boolean) {
  failure = undefined;
  if (secured && form.password.length < 8) { failure = 'short'; draw(); return; }
  try {
    const answer = await fetch('/api/join', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(seal({ ssid, password: secured ? form.password : '', country: form.country, hidden }, now.key)) });
    if (!answer.ok) throw new Error(String(answer.status));
    form.password = '';
    joining = ssid;
  } catch { failure = 'not_sent'; }
  draw();
}

draw();
void fetch('/api/state').then(answer => answer.json()).then((now: State) => { state = now; draw(); });
