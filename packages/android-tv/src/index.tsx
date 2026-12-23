import FastForward from '@mui/icons-material/FastForward';
import FastRewind from '@mui/icons-material/FastRewind';
import Home from '@mui/icons-material/HomeOutlined';
import Input from '@mui/icons-material/Input';
import KeyboardArrowDown from '@mui/icons-material/KeyboardArrowDown';
import KeyboardArrowLeft from '@mui/icons-material/KeyboardArrowLeft';
import KeyboardArrowRight from '@mui/icons-material/KeyboardArrowRight';
import KeyboardArrowUp from '@mui/icons-material/KeyboardArrowUp';
import Add from '@mui/icons-material/Add';
import Remove from '@mui/icons-material/Remove';
import ArrowBack from '@mui/icons-material/ArrowBack';
import Menu from '@mui/icons-material/Menu';
import Pause from '@mui/icons-material/Pause';
import PlayArrow from '@mui/icons-material/PlayArrow';
import PowerSettingsNew from '@mui/icons-material/PowerSettingsNew';
import Tv from '@mui/icons-material/Tv';
import TvOff from '@mui/icons-material/TvOff';
import VolumeOff from '@mui/icons-material/VolumeOff';
import { alpha, Autocomplete, Avatar, Box, Button, ButtonBase, Chip, IconButton, Stack, TextField, Tooltip, Typography } from '@mui/material';
import { useRef, useState, type ReactNode } from 'react';
import type { DeviceCommand } from '@george-home/shared-ui';
import {
  capabilityViews,
  registerExtra,
  controlsEnabled, defineDevice, defineMessages, useI18n, useMessages,
  type DeviceViewProps, type TvDevice,
} from '@george-home/shared-ui';
import { ANDROID_KEYS } from './keycodes';

type TvView = DeviceViewProps<TvDevice>;

const messages = defineMessages({
  hu: {
    kind: 'TV', on: 'Bekapcsolva', standby: 'Készenlétben', stateOn: 'BE', stateOff: 'KI', unknown: 'Ismeretlen',
    pending: 'Küldés…', home: 'Kezdőlap', unreachable: 'Nem érhető el', unreachableHint: 'Mély készenlétben van, vagy nincs a hálózaton. A bekapcsolás így is megpróbálja felébreszteni.',
    notPaired: 'Újra kell párosítani', notPairedHint: 'A TV már nem fogadja el ennek a vezérlőnek a párosítását (pl. gyári visszaállítás után). Töröld és csatlakoztasd újra.',
    remote: 'Távirányító', keyLabel: '{name}: {key}', volume: 'Hangerő', muted: 'némítva', app: 'Alkalmazás', state: 'Állapot',
    apps: 'Alkalmazások', open: '{app} megnyitása', availability: 'Elérhetőség', online: 'Online', offline: 'Offline',
    connection: 'Kapcsolat', connectionValue: 'Hálózat, párosítva (Android TV távirányító)', volumeSlider: '{name}: hangerő',
    power: 'Be/ki', up: 'Fel', down: 'Le', left: 'Balra', right: 'Jobbra', ok: 'OK', back: 'Vissza', menu: 'Menü',
    source: 'Forrás', mute: 'Némítás', vol_up: 'Hangerő fel', vol_down: 'Hangerő le', ch_up: 'Következő csatorna',
    ch_down: 'Előző csatorna', play: 'Lejátszás', pause: 'Szünet', rewind: 'Visszatekerés', fast_forward: 'Előretekerés',
    homeKey: 'Kezdőlap', ch: 'CH', vol: 'VOL',
    more: 'További gombok', holdHint: 'Hosszan nyomva: hosszú gombnyomás', assist: 'Asszisztens', settings: 'Beállítások',
    info: 'Info', guide: 'Műsorújság', captions: 'Felirat', search: 'Keresés', all_apps: 'Összes alkalmazás',
    audio_track: 'Hangsáv', last_channel: 'Előző csatorna (vissza)', teletext: 'Teletext', red: 'Piros', green: 'Zöld',
    yellow: 'Sárga', blue: 'Kék', digits: 'Számok', textTitle: 'Szöveg beírása', textHint: 'A TV-n megnyitott beviteli mezőbe (pl. keresés)',
    textSend: 'Küldés', anyKey: 'Bármely gomb', anyKeyHint: 'Keress névre, kódra vagy jelentésre (pl. HDMI, 130, felvétel), vagy írd be. Nyomva tartva: hosszú nyomás', anyKeyUnknown: 'Nincs ilyen gomb (név vagy kód)', anyKeySend: 'Megnyomás', channelTitle: 'Csatorna', channelSend: 'Váltás', openTitle: 'Alkalmazás vagy link',
    openHint: 'Csomagnév (com.disney.disneyplus) vagy link (https://…)', openSend: 'Megnyitás', ownApps: 'Saját alkalmazások',
    editApps: 'Szerkesztés', appName: 'Név', appId: 'Csomagnév vagy link', appIcon: 'Ikon (kép linkje, nem kötelező)', appIconHint: 'https://… kezdetű képlink', addApp: 'Hozzáadás', save: 'Mentés', cancel: 'Mégse',
    removeApp: '{name} törlése', noOwnApps: 'Még nincs saját alkalmazás. Az admin felveheti őket csomagnévvel vagy linkkel.',
  },
  en: {
    kind: 'TV', on: 'On', standby: 'In standby', stateOn: 'ON', stateOff: 'OFF', unknown: 'Unknown',
    pending: 'Sending…', home: 'Home screen', unreachable: 'Not reachable', unreachableHint: 'It is in deep standby or not on the network. Power still tries to wake it.',
    notPaired: 'Needs pairing again', notPairedHint: 'The TV no longer accepts this controller’s pairing (e.g. after a factory reset). Remove it and connect it again.',
    remote: 'Remote control', keyLabel: '{name}: {key}', volume: 'Volume', muted: 'muted', app: 'App', state: 'State',
    apps: 'Apps', open: 'Open {app}', availability: 'Availability', online: 'Online', offline: 'Offline',
    connection: 'Connection', connectionValue: 'Network, paired (Android TV remote)', volumeSlider: '{name}: volume',
    power: 'Power', up: 'Up', down: 'Down', left: 'Left', right: 'Right', ok: 'OK', back: 'Back', menu: 'Menu',
    source: 'Source', mute: 'Mute', vol_up: 'Volume up', vol_down: 'Volume down', ch_up: 'Channel up',
    ch_down: 'Channel down', play: 'Play', pause: 'Pause', rewind: 'Rewind', fast_forward: 'Fast forward',
    homeKey: 'Home', ch: 'CH', vol: 'VOL',
    more: 'More keys', holdHint: 'Hold for a long press', assist: 'Assistant', settings: 'Settings',
    info: 'Info', guide: 'Guide', captions: 'Captions', search: 'Search', all_apps: 'All apps',
    audio_track: 'Audio track', last_channel: 'Last channel', teletext: 'Teletext', red: 'Red', green: 'Green',
    yellow: 'Yellow', blue: 'Blue', digits: 'Numbers', textTitle: 'Type text', textHint: 'Into the field open on the TV (e.g. search)',
    textSend: 'Send', anyKey: 'Any key', anyKeyHint: 'Search by name, code or meaning (e.g. HDMI, 130, record), or type it. Hold: long press', anyKeyUnknown: 'No such key (name or code)', anyKeySend: 'Press', channelTitle: 'Channel', channelSend: 'Go', openTitle: 'App or link',
    openHint: 'Package name (com.disney.disneyplus) or link (https://…)', openSend: 'Open', ownApps: 'Own apps',
    editApps: 'Edit', appName: 'Name', appId: 'Package name or link', appIcon: 'Icon (picture link, optional)', appIconHint: 'A picture link starting with https://', addApp: 'Add', save: 'Save', cancel: 'Cancel',
    removeApp: 'Remove {name}', noOwnApps: 'No own apps yet. An admin can add them by package name or link.',
  },
});

type Text = ReturnType<typeof useMessages<keyof typeof messages.hu>>;

/** The app shortcuts the controller knows (TV_APPS of the central); colours only tint the tiles. */
const APPS: { id: string; name: string; color: string }[] = [
  { id: 'youtube', name: 'YouTube', color: '#ff3b30' },
  { id: 'netflix', name: 'Netflix', color: '#e50914' },
  { id: 'plex', name: 'Plex', color: '#e5a00d' },
  { id: 'spotify', name: 'Spotify', color: '#1db954' },
];

const keyText = (key: string, t: Text) => key === 'home' ? t('homeKey') : t(key as keyof typeof messages.hu);

/** Power works while the TV looks offline too: the controller tries to wake it. */
function canSend(view: TvView, key: string) {
  if (key === 'power') return !view.readOnly && !(view.pending && !view.interactivePending) && view.device.problem !== 'not_paired';
  return controlsEnabled(view) && view.device.on === true;
}


/** A remote's media action (the catalogue's press, text, open, channel) on the TV's media capability. */
function act(view: TvView, action: string, args: Record<string, unknown>) {
  view.send({ action: 'capability', params: { channel: 1, capability: 'media', instance: 1, action, args } } as unknown as DeviceCommand);
}

/** A tap sends the key; held for half a second it is a long press (down now, up when let go), as on a real remote. */
function useHold(view: TvView, keyId: string, tapAsPress = false) {
  const timer = useRef<number | null>(null);
  const held = useRef(false);
  const release = () => {
    if (timer.current !== null) { window.clearTimeout(timer.current); timer.current = null; }
    if (held.current) { held.current = false; act(view, 'press', { key: keyId, direction: 'end_long' }); }
  };
  return {
    onPointerDown: () => {
      held.current = false;
      timer.current = window.setTimeout(() => { held.current = true; timer.current = null;
        act(view, 'press', { key: keyId, direction: 'start_long' }); }, 500);
    },
    onPointerUp: release,
    onPointerLeave: release,
    onClick: () => { if (timer.current !== null || !held.current) { if (timer.current !== null) { window.clearTimeout(timer.current); timer.current = null; }
      if (tapAsPress) act(view, 'press', { key: keyId }); else view.send({ action: 'key', params: { key: keyId } }); } },
  };
}

function Key({ view, keyId, children, size = 44, color, round = true, label }: {
  view: TvView; keyId: string; children: ReactNode; size?: number; color?: 'error' | 'primary'; round?: boolean; label?: string;
}) {
  const t = useMessages(messages);
  const name = label ?? keyText(keyId, t);
  return (
    <Tooltip title={name}>
      <span style={{ display: 'inline-grid' }}>
        <IconButton aria-label={t('keyLabel', { name: view.device.name, key: name })} disabled={!canSend(view, keyId)}
          color={color ?? 'default'} {...useHold(view, keyId)}
          sx={{ width: size, height: size, borderRadius: round ? '50%' : 2, bgcolor: 'action.hover',
            '&:hover': { bgcolor: 'action.selected' }, transition: 'transform 80ms', '&:active': { transform: 'scale(0.92)' } }}>
          {children}
        </IconButton>
      </span>
    </Tooltip>
  );
}




function AppTiles({ view }: { view: TvView }) {
  const t = useMessages(messages);
  const enabled = controlsEnabled(view) && view.device.on === true;
  return (
    <Box component="section" aria-label={t('apps')}
      sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: 1.5 }}>
      {APPS.map(app => {
        const current = view.device.app === app.name && view.online && view.device.on;
        return (
          <ButtonBase key={app.id} disabled={!enabled} aria-label={t('open', { app: app.name })}
            onClick={() => view.send({ action: 'launch', params: { app: app.id } })}
            sx={{ height: 64, borderRadius: 2, justifyContent: 'flex-start', px: 2, gap: 1.25, border: 1,
              borderColor: current ? app.color : 'divider', bgcolor: current ? alpha(app.color, 0.12) : 'background.paper',
              opacity: enabled ? 1 : 0.5, transition: 'all 150ms',
              '&:hover': { borderColor: app.color, bgcolor: alpha(app.color, 0.08) } }}>
            <Box aria-hidden sx={{ width: 28, height: 28, borderRadius: 1.5, bgcolor: app.color, display: 'grid', placeItems: 'center' }}>
              <PlayArrow sx={{ color: 'common.white', fontSize: 18 }} />
            </Box>
            <Typography variant="body2" fontWeight={600}>{app.name}</Typography>
          </ButtonBase>
        );
      })}
    </Box>
  );
}

/** Up/down pair in a pill (volume, channel). */
function Rocker({ view, up, down, label, upIcon, downIcon }: {
  view: TvView; up: string; down: string; label: string; upIcon: ReactNode; downIcon: ReactNode;
}) {
  return (
    <Stack alignItems="center" sx={{ borderRadius: 999, bgcolor: 'action.hover', py: 0.5, width: 52 }}>
      <Key view={view} keyId={up} size={44}>{upIcon}</Key>
      <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, letterSpacing: 1, my: 0.5 }}>{label}</Typography>
      <Key view={view} keyId={down} size={44}>{downIcon}</Key>
    </Stack>
  );
}

function Remote({ view }: { view: TvView }) {
  const t = useMessages(messages);
  const arrow = (key: string, icon: ReactNode, area: string) => (
    <Box sx={{ gridArea: area, display: 'grid', placeItems: 'center' }}>
      <Key view={view} keyId={key} size={48}>{icon}</Key>
    </Box>
  );
  return (
    <Box component="section" aria-label={t('remote')} sx={theme => ({
      width: '100%', maxWidth: 280, mx: 'auto', p: 3, borderRadius: '40px', border: 1, borderColor: 'divider',
      background: `linear-gradient(180deg, ${theme.palette.background.paper}, ${alpha(theme.palette.text.primary, 0.03)})`,
      boxShadow: `0 24px 48px -28px ${alpha(theme.palette.common.black, 0.45)}`,
      display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2.5,
    })}>
      <Stack direction="row" justifyContent="space-between" sx={{ width: '100%' }}>
        <Key view={view} keyId="power" color="error"><PowerSettingsNew /></Key>
        <Key view={view} keyId="source"><Input /></Key>
      </Stack>
      <Box sx={{ width: 200, height: 200, borderRadius: '50%', bgcolor: 'action.hover', display: 'grid', p: 0.5,
        gridTemplateAreas: '". up ." "left ok right" ". down ."', gridTemplateColumns: '1fr 1.2fr 1fr', gridTemplateRows: '1fr 1.2fr 1fr' }}>
        {arrow('up', <KeyboardArrowUp />, 'up')}
        {arrow('left', <KeyboardArrowLeft />, 'left')}
        <Box sx={{ gridArea: 'ok', display: 'grid', placeItems: 'center' }}>
          <ButtonBase aria-label={t('keyLabel', { name: view.device.name, key: t('ok') })} disabled={!canSend(view, 'ok')}
            onClick={() => view.send({ action: 'key', params: { key: 'ok' } })}
            sx={{ width: 76, height: 76, borderRadius: '50%', bgcolor: 'primary.main', color: 'primary.contrastText',
              fontWeight: 700, fontSize: 18, boxShadow: 2, opacity: canSend(view, 'ok') ? 1 : 0.4,
              transition: 'transform 80ms', '&:active': { transform: 'scale(0.94)' } }}>
            {t('ok')}
          </ButtonBase>
        </Box>
        {arrow('right', <KeyboardArrowRight />, 'right')}
        {arrow('down', <KeyboardArrowDown />, 'down')}
      </Box>
      <Stack direction="row" spacing={2}>
        <Key view={view} keyId="back"><ArrowBack /></Key>
        <Key view={view} keyId="home"><Home /></Key>
        <Key view={view} keyId="menu"><Menu /></Key>
      </Stack>
      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ width: '100%', px: 1 }}>
        <Rocker view={view} up="vol_up" down="vol_down" label={t('vol')} upIcon={<Add />} downIcon={<Remove />} />
        <Key view={view} keyId="mute"><VolumeOff /></Key>
        <Rocker view={view} up="ch_up" down="ch_down" label={t('ch')} upIcon={<KeyboardArrowUp />} downIcon={<KeyboardArrowDown />} />
      </Stack>
      <Stack direction="row" spacing={1}>
        <Key view={view} keyId="rewind" size={40}><FastRewind fontSize="small" /></Key>
        <Key view={view} keyId="play" size={40}><PlayArrow fontSize="small" /></Key>
        <Key view={view} keyId="pause" size={40}><Pause fontSize="small" /></Key>
        <Key view={view} keyId="fast_forward" size={40}><FastForward fontSize="small" /></Key>
      </Stack>
    </Box>
  );
}



export const androidTvDefinition = defineDevice<TvDevice>({
  kindLabel: { hu: messages.hu.kind, en: messages.en.kind },
  icon: (device, online) => online && device.on ? <Tv color="warning" /> : <TvOff color="disabled" />,
  isActive: device => device.on === true,
  defaultSize: 'medium',
  ...capabilityViews<TvDevice>(),
  analytics: {
    stats: [
      { key: 'on_seconds_total', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, unit: 'duration' },
      { key: 'switch_ons', label: { hu: 'Bekapcsolások', en: 'Times switched on' }, unit: 'count' },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, unit: 'percent' },
    ],
    charts: [
      { key: 'on_seconds', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, type: 'bar', unit: 'duration', color: 'orange' },
    ],
  },
  hardware: {
    protocols: ['android_tv_remote', 'ir', 'cec', 'ir_cec'],
    title: { hu: 'Hogyan vezérli a vezérlő?', en: 'How does the controller control it?' },
    paragraphs: [
      {
        hu: 'Nem kell hozzá semmilyen eszköz vagy alkalmazás: a vezérlő a helyi hálózaton ugyanazon a módon beszél a TV-vel, mint a telefonos Google TV-távirányító. Egyszer kell párosítani (a TV egy kódot mutat), utána a TV megbízik ebben a vezérlőben.',
        en: 'No extra device or app is needed: the controller talks to the TV on the home network the same way the Google TV remote on a phone does. It is paired once (the TV shows a code); from then on the TV trusts this controller.',
      },
      {
        hu: 'A TV maga jelenti, hogy be van-e kapcsolva, mekkora a hangerő és melyik alkalmazás fut, ezért az állapot mindig valós. Készenlétből a vezérlő a be/ki gombbal, mély készenlétből a TV beépített Cast-szolgáltatásán át ébreszti fel.',
        en: 'The TV reports itself whether it is on, its volume and the app in front, so the state is always real. The controller wakes it from standby with the power key, from deep standby through the TV’s built-in Cast service.',
      },
      {
        hu: 'Ha a TV-t másik vezérlőnek adod át, a párosítás vele megy (titkosítva, a központon át): nem kell újra kódot beírni.',
        en: 'When the TV is handed to another controller, its pairing goes with it (encrypted, through the central): no code is needed again.',
      },
    ],
  },
});

/** The TV's app tiles and remote: the driver's extra below the capability views (manifest "android-tv-remote"). */
function TvRemoteExtra(view: TvView) {
  const t = useMessages(messages);
  return (
    <Box sx={{ display: 'grid', gap: 4, gridTemplateColumns: { xs: '1fr', md: 'minmax(0, 1fr) 300px' }, alignItems: 'start' }}>
      <Box sx={{ minWidth: 0 }}>
        <Typography variant="overline" color="text.secondary">{t('apps')}</Typography>
        <AppTiles view={view} />
        <Box sx={{ mt: 3 }}><MoreControls view={view} /></Box>
      </Box>
      <Remote view={view} />
    </Box>
  );
}

const MORE_KEYS = ['assist', 'settings', 'info', 'guide', 'captions', 'search', 'all_apps', 'audio_track', 'last_channel', 'teletext'];
const COLOR_KEYS: [string, string][] = [['red', '#e53935'], ['green', '#43a047'], ['yellow', '#fdd835'], ['blue', '#1e88e5']];

function TextKey({ view, keyId, label, color }: { view: TvView; keyId: string; label: string; color?: string }) {
  const t = useMessages(messages);
  const hold = useHold(view, keyId);
  return (
    <Button size="small" variant="outlined" disabled={!canSend(view, keyId)} {...hold}
      aria-label={t('keyLabel', { name: view.device.name, key: label })}
      sx={color ? { borderColor: color, color, minWidth: 64 } : { minWidth: 64 }}>{label}</Button>
  );
}

function SendField({ label, hint, button, type = 'text', disabled, onSend }: {
  label: string; hint?: string; button: string; type?: string; disabled: boolean; onSend: (value: string) => void;
}) {
  const [value, setValue] = useState('');
  const send = () => { if (value.trim()) { onSend(value.trim()); setValue(''); } };
  return (
    <Stack direction="row" gap={1} alignItems="flex-start">
      <TextField size="small" fullWidth label={label} helperText={hint} type={type} value={value} disabled={disabled}
        onChange={event => setValue(event.target.value)} onKeyDown={event => { if (event.key === 'Enter') send(); }} />
      <Button variant="contained" disabled={disabled || !value.trim()} onClick={send} sx={{ mt: 0.25 }}>{button}</Button>
    </Stack>
  );
}

function OwnApps({ view }: { view: TvView }) {
  const t = useMessages(messages);
  const apps = view.device.custom_apps ?? [];
  const enabled = controlsEnabled(view) && view.device.on === true;
  const [editing, setEditing] = useState<{ app: string; name: string; icon?: string }[] | null>(null);
  const [app, setApp] = useState('');
  const [name, setName] = useState('');
  const [icon, setIcon] = useState('');
  const iconOk = !icon.trim() || /^https:\/\/\S+$/.test(icon.trim());
  const picture = (item: { name: string; icon?: string }) => (item.icon ? <Avatar src={item.icon} alt="" /> : undefined);
  return (
    <Stack gap={1}>
      <Stack direction="row" alignItems="center" justifyContent="space-between">
        <Typography variant="overline" color="text.secondary">{t('ownApps')}</Typography>
        {view.setCustomApps && editing === null && <Button size="small" onClick={() => setEditing(apps)}>{t('editApps')}</Button>}
      </Stack>
      {editing === null ? (apps.length ? (
        <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
          {apps.map(item => <Chip key={item.app} label={item.name} avatar={picture(item)} disabled={!enabled} onClick={() => act(view, 'open', { app: item.app })} />)}
        </Stack>
      ) : <Typography variant="body2" color="text.secondary">{t('noOwnApps')}</Typography>) : (
        <Stack gap={1}>
          <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
            {editing.map(item => <Chip key={item.app} label={item.name} avatar={picture(item)} onDelete={() => setEditing(editing.filter(other => other !== item))}
              deleteIcon={undefined} aria-label={t('removeApp', { name: item.name })} />)}
          </Stack>
          <Stack direction={{ xs: 'column', sm: 'row' }} gap={1}>
            <TextField size="small" label={t('appName')} value={name} onChange={event => setName(event.target.value)} />
            <TextField size="small" label={t('appId')} value={app} onChange={event => setApp(event.target.value)} sx={{ flex: 1 }} />
            <TextField size="small" label={t('appIcon')} value={icon} error={!iconOk} helperText={iconOk ? undefined : t('appIconHint')}
              onChange={event => setIcon(event.target.value)} sx={{ flex: 1 }} />
            <Button disabled={!app.trim() || !name.trim() || !iconOk} onClick={() => {
              setEditing([...editing, { app: app.trim(), name: name.trim(), ...(icon.trim() ? { icon: icon.trim() } : {}) }]);
              setApp(''); setName(''); setIcon('');
            }}>
              {t('addApp')}
            </Button>
          </Stack>
          <Stack direction="row" gap={1}>
            <Button variant="contained" onClick={() => { void view.setCustomApps!(editing).then(() => setEditing(null)); }}>{t('save')}</Button>
            <Button onClick={() => setEditing(null)}>{t('cancel')}</Button>
          </Stack>
        </Stack>
      )}
    </Stack>
  );
}

type AndroidKey = (typeof ANDROID_KEYS)[number];
const normal = (text: string) => text.trim().toLowerCase().replace(/^keycode_/, '').replace(/[\s-]+/g, '_');

/** A key typed: by its Android name (with or without KEYCODE_) or its code; null if there is no such key. A digit key
 * ("5") typed is code 5; picked from the list it is the digit (the picked option wins while the text is unchanged). */
function resolveKey(text: string): AndroidKey | null {
  const wanted = normal(text);
  if (!wanted) return null;
  if (/^\d+$/.test(wanted)) return ANDROID_KEYS.find(key => key[1] === Number(wanted)) ?? null;  // typed: a number is a code
  return ANDROID_KEYS.find(key => key[0].toLowerCase() === wanted) ?? null;
}

/** Any of the 305 Android keys: searched by name, code or meaning, or typed freely (name or code). Held: long press. */
function AnyKey({ view, disabled }: { view: TvView; disabled: boolean }) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const [text, setText] = useState('');
  const [picked, setPicked] = useState<AndroidKey | null>(null);
  const key = picked && picked[0] === text ? picked : resolveKey(text);
  const hold = useHold(view, key ? `KEYCODE_${key[0]}` : '', true);
  const meaning = (option: AndroidKey) => (language === 'en' ? option[3] : option[2]);
  const matching = (options: readonly AndroidKey[], typed: string) => {
    const wanted = normal(typed);
    const words = typed.trim().toLowerCase();
    return wanted ? options.filter(option => option[0].toLowerCase().includes(wanted) || String(option[1]).startsWith(wanted)
      || meaning(option).toLowerCase().includes(words)) : [...options];
  };
  const unknown = Boolean(text.trim()) && !key && !matching(ANDROID_KEYS, text).length;
  return (
    <Stack direction="row" gap={1} alignItems="flex-start">
      <Autocomplete freeSolo fullWidth size="small" options={ANDROID_KEYS as AndroidKey[]} disabled={disabled}
        inputValue={text} onInputChange={(_, value) => setText(value)}
        value={picked} onChange={(_, value) => setPicked(typeof value === 'string' ? null : value)}
        getOptionLabel={option => (typeof option === 'string' ? option : option[0])}
        filterOptions={(options, { inputValue }) => matching(options, inputValue)}
        renderOption={({ key: id, ...props }, option) => (
          <Box component="li" key={id} {...props} sx={{ display: 'flex', gap: 1.5, alignItems: 'baseline !important' }}>
            <Typography component="span" sx={{ fontFamily: 'monospace', fontWeight: 600, fontSize: 14 }}>{option[0]}</Typography>
            <Typography component="span" variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{option[1]}</Typography>
            <Typography component="span" variant="caption" color="text.secondary" sx={{ ml: 'auto', textAlign: 'right' }}>{meaning(option)}</Typography>
          </Box>
        )}
        renderInput={params => (
          <TextField {...params} label={t('anyKey')}
            error={unknown}
            helperText={unknown ? t('anyKeyUnknown') : key ? `${key[0]} · ${key[1]} · ${meaning(key)}` : t('anyKeyHint')} />
        )} />
      <Button variant="contained" disabled={disabled || !key} sx={{ mt: 0.25, whiteSpace: 'nowrap' }} {...hold}>{t('anyKeySend')}</Button>
    </Stack>
  );
}

/** Every other key (held for a long press), text into the TV, a channel number, any app or link, own apps. */
function MoreControls({ view }: { view: TvView }) {
  const t = useMessages(messages);
  const enabled = controlsEnabled(view) && view.device.on === true;
  return (
    <Stack gap={2.5} component="section" aria-label={t('more')}>
      <Box>
        <Typography variant="overline" color="text.secondary">{t('more')}</Typography>
        <Typography variant="caption" color="text.secondary" display="block" mb={1}>{t('holdHint')}</Typography>
        <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
          {MORE_KEYS.map(key => <TextKey key={key} view={view} keyId={key} label={t(key as keyof typeof messages.hu)} />)}
          {COLOR_KEYS.map(([key, color]) => <TextKey key={key} view={view} keyId={key} label={t(key as keyof typeof messages.hu)} color={color} />)}
        </Stack>
      </Box>
      <Box>
        <Typography variant="overline" color="text.secondary">{t('digits')}</Typography>
        <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
          {Array.from({ length: 10 }, (_, digit) => <TextKey key={digit} view={view} keyId={`num_${digit}`} label={String(digit)} />)}
        </Stack>
      </Box>
      <AnyKey view={view} disabled={!enabled} />
      <SendField label={t('textTitle')} hint={t('textHint')} button={t('textSend')} disabled={!enabled} onSend={text => act(view, 'text', { text })} />
      <SendField label={t('channelTitle')} button={t('channelSend')} type="number" disabled={!enabled}
        onSend={number => act(view, 'channel', { number: Math.max(1, Math.min(9999, Math.round(Number(number)))) })} />
      <SendField label={t('openTitle')} hint={t('openHint')} button={t('openSend')} disabled={!enabled} onSend={app => act(view, 'open', { app })} />
      <OwnApps view={view} />
    </Stack>
  );
}

registerExtra('android-tv-remote', TvRemoteExtra);
