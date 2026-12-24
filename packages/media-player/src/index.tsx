/**
 * Media players (kind "media_player", e.g. Google Cast speakers, Chromecasts, Nest Hubs and speaker groups): what
 * plays, playback and volume. A group's member speakers are channels of their own, each with its volume.
 *
 * Sizes: small (1×1) – the title and play/pause; medium (2×1) – the cover, title and artist, playback, volume;
 * large (2×2) – the same bigger with the progress, and the members of a group; full – all of it, every member's
 * volume, and the device's capabilities.
 */
import Album from '@mui/icons-material/Album';
import Cast from '@mui/icons-material/Cast';
import CastConnected from '@mui/icons-material/CastConnected';
import Pause from '@mui/icons-material/Pause';
import PlayArrow from '@mui/icons-material/PlayArrow';
import SkipNext from '@mui/icons-material/SkipNext';
import SkipPrevious from '@mui/icons-material/SkipPrevious';
import Speaker from '@mui/icons-material/Speaker';
import SpeakerGroup from '@mui/icons-material/SpeakerGroup';
import Stop from '@mui/icons-material/Stop';
import VolumeOff from '@mui/icons-material/VolumeOff';
import VolumeUp from '@mui/icons-material/VolumeUp';
import { alpha, Box, Button as TextButton, Chip, IconButton, LinearProgress, Slider, Stack, TextField, Tooltip, Typography } from '@mui/material';
import { useEffect, useState, type ReactNode } from 'react';
import {
  controlsEnabled, defineDevice, defineMessages, describeDevice, DeviceCapabilityView, driverValueLabels, useI18n,
  useMessages, type CapabilityV1, type ChannelV1, type Device, type DeviceCommand, type DeviceViewProps,
} from '@george-home/shared-ui';

const messages = defineMessages({
  hu: {
    kind: 'Médialejátszó', group: 'Hangszórócsoport', idle: 'Csend', nothing: 'Nem szól semmi', paused: 'Szünetel',
    buffering: 'Töltés…', play: 'Lejátszás', pause: 'Szünet', stop: 'Leállítás', next: 'Következő', previous: 'Előző',
    mute: 'Némítás', unmute: 'Hang vissza', volume: '{name}: hangerő', members: 'Hangszórók', member: '{n}. hangszóró',
    noData: 'Nincs adat', offline: 'Nem érhető el', position: '{at} / {length}', live: 'Élő adás', from: '{app}',
    readOnly: 'csak megtekintés', playSection: 'Lejátszás', sounds: 'Hangok', doorbell: 'Csengő', notify: 'Értesítés',
    alarm: 'Riasztás', url: 'Webcím (rádió, fájl)', urlHint: 'http:// vagy https://', name: 'Név', image: 'Kép (webcím, elhagyható)', moreMembers: '+{n} további hangszóró a teljes nézetben',
    playUrl: 'Lejátszás', favorites: 'Kedvencek', addFavorite: 'Mentés kedvencként', removeFavorite: '{name} törlése',
    badUrl: 'Csak http:// vagy https:// cím játszható le.', favoritesHint: 'A kedvencek ebben a böngészőben maradnak.',
    announce: 'Bemondás', announceText: 'Mit mondjon?', announceHint: 'A központ hangján szól (Piper hangok bővítmény).',
    announceButton: 'Bemondás',
  },
  en: {
    kind: 'Media player', group: 'Speaker group', idle: 'Silent', nothing: 'Nothing plays', paused: 'Paused',
    buffering: 'Loading…', play: 'Play', pause: 'Pause', stop: 'Stop', next: 'Next', previous: 'Previous',
    mute: 'Mute', unmute: 'Unmute', volume: '{name}: volume', members: 'Speakers', member: 'Speaker {n}',
    noData: 'No data', offline: 'Not reachable', position: '{at} / {length}', live: 'Live', from: '{app}',
    readOnly: 'view only', playSection: 'Play', sounds: 'Sounds', doorbell: 'Doorbell', notify: 'Notification',
    alarm: 'Alarm', url: 'Web address (radio, file)', urlHint: 'http:// or https://', name: 'Name', image: 'Picture (web address, optional)', moreMembers: '+{n} more speakers in the full view',
    playUrl: 'Play', favorites: 'Favourites', addFavorite: 'Save as favourite', removeFavorite: 'Remove {name}',
    badUrl: 'Only an http:// or https:// address can be played.', favoritesHint: 'Favourites stay in this browser.',
    announce: 'Announcement', announceText: 'What should it say?', announceHint: 'Said in the central\'s voice (the Piper voices plugin).',
    announceButton: 'Announce',
  },
});

type View = DeviceViewProps<Device>;

interface Player {
  channel: ChannelV1;
  media: CapabilityV1;
  members: ChannelV1[];
  supported: string[];
  state: Record<string, unknown>;
}

const mediaOf = (channel: ChannelV1) => channel.capabilities.find(item => item.type === 'media');

function playerOf(device: Device): Player | null {
  const channels = describeDevice(device).channels;
  const channel = channels.find(item => mediaOf(item));
  const media = channel && mediaOf(channel);
  if (!channel || !media) return null;
  const supported = Array.isArray(media.options?.supported) ? (media.options!.supported as string[]) : [];
  return { channel, media, members: channels.filter(item => item !== channel && mediaOf(item)), supported, state: media.state ?? {} };
}

const text = (value: unknown) => (typeof value === 'string' && value ? value : null);
const number = (value: unknown) => (typeof value === 'number' && Number.isFinite(value) ? value : null);

function clock(seconds: number) {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = String(total % 60).padStart(2, '0');
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`;
}

/** The position, moving on by itself while it plays (the device tells it only when something changes). */
function usePosition(player: Player | null) {
  const position = number(player?.state.position);
  const playing = player?.state.playback === 'playing';
  const [since, setSince] = useState(() => Date.now());
  const [, tick] = useState(0);
  useEffect(() => setSince(Date.now()), [position, playing]);
  useEffect(() => {
    if (!playing) return undefined;
    const timer = window.setInterval(() => tick(value => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [playing]);
  if (position === null) return null;
  const moved = playing ? position + (Date.now() - since) / 1000 : position;
  const duration = number(player?.state.duration);
  return duration ? Math.min(moved, duration) : moved;
}

/** "Evening jazz", "Demo radio · Media player" – or what the device does when nothing plays. */
function useDescription(view: View, player: Player | null) {
  const t = useMessages(messages);
  if (!player) return { title: t('noData'), subtitle: null };
  if (!view.online) return { title: t('offline'), subtitle: null };
  const state = player.state;
  const title = text(state.title) ?? text(state.app);
  if (!title || !state.on) return { title: t('idle'), subtitle: null };
  const status = state.playback === 'paused' ? t('paused') : state.playback === 'buffering' ? t('buffering') : null;
  const subtitle = [status, text(state.artist), text(state.title) ? text(state.app) : null].filter(Boolean).join(' · ') || null;
  return { title, subtitle };
}

function command(view: View, channel: number, body: { set: Record<string, unknown> } | { action: string; args: Record<string, unknown> }) {
  view.send({ action: 'capability', params: { channel, capability: 'media', instance: 1, ...body } } as unknown as DeviceCommand);
}

function Cover({ player, size }: { player: Player; size: number }) {
  const image = text(player.state.image);
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [image]);
  return (
    <Box aria-hidden sx={theme => ({
      width: size, height: size, flex: 'none', borderRadius: size > 80 ? 3 : 2, overflow: 'hidden', display: 'grid', placeItems: 'center',
      bgcolor: alpha(theme.palette.primary.main, 0.12), color: 'primary.main',
    })}>
      {image && !broken
        ? <Box component="img" src={image} alt="" onError={() => setBroken(true)} sx={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        : <Album sx={{ fontSize: size * 0.55, opacity: player.state.on ? 1 : 0.4 }} />}
    </Box>
  );
}

function Button({ label, onClick, disabled, children, primary = false, size = 40 }: {
  label: string; onClick: () => void; disabled: boolean; children: ReactNode; primary?: boolean; size?: number;
}) {
  return (
    <Tooltip title={label}>
      <span style={{ display: 'inline-grid' }}>
        <IconButton aria-label={label} onClick={onClick} disabled={disabled} color={primary ? 'primary' : 'default'}
          sx={theme => ({ width: size, height: size, ...(primary && !disabled ? {
            bgcolor: alpha(theme.palette.primary.main, 0.14), '&:hover': { bgcolor: alpha(theme.palette.primary.main, 0.22) },
          } : {}) })}>
          {children}
        </IconButton>
      </span>
    </Tooltip>
  );
}

/** Previous, play/pause (stop when it cannot pause), next – each only when what plays allows it. */
function Transport({ view, player, size = 40, compact = false }: { view: View; player: Player; size?: number; compact?: boolean }) {
  const t = useMessages(messages);
  const enabled = controlsEnabled(view) && player.channel.access !== 'view' && player.state.on === true;
  const can = (action: string) => enabled && player.supported.includes(action);
  const playing = player.state.playback === 'playing' || player.state.playback === 'buffering';
  const run = (action: string) => command(view, player.channel.index, { action, args: {} });
  const main = playing
    ? (player.supported.includes('pause')
      ? <Button label={t('pause')} onClick={() => run('pause')} disabled={!enabled} primary size={size + 4}><Pause /></Button>
      : <Button label={t('stop')} onClick={() => run('stop')} disabled={!enabled} primary size={size + 4}><Stop /></Button>)
    : <Button label={t('play')} onClick={() => run('play')} disabled={!enabled || player.state.playback !== 'paused'} primary size={size + 4}>
        <PlayArrow /></Button>;
  if (compact) return main;
  return (
    <Stack direction="row" alignItems="center" gap={0.5}>
      <Button label={t('previous')} onClick={() => run('previous')} disabled={!can('previous')} size={size}><SkipPrevious /></Button>
      {main}
      <Button label={t('next')} onClick={() => run('next')} disabled={!can('next')} size={size}><SkipNext /></Button>
    </Stack>
  );
}

/** Mute and a volume slider for one channel (the device, or a group's member speaker). */
function Volume({ view, channel, name, dense = false }: { view: View; channel: ChannelV1; name: string; dense?: boolean }) {
  const t = useMessages(messages);
  const media = mediaOf(channel);
  const volume = number(media?.state?.volume);
  const muted = media?.state?.muted === true;
  const [dragged, setDragged] = useState<number | null>(null);
  useEffect(() => setDragged(null), [volume]);
  const enabled = controlsEnabled(view) && channel.access !== 'view' && volume !== null;
  return (
    <Stack direction="row" alignItems="center" gap={1} sx={{ minWidth: 0 }}>
      <Button label={muted ? t('unmute') : t('mute')} disabled={!enabled} size={dense ? 28 : 36}
        onClick={() => command(view, channel.index, { set: { muted: !muted } })}>
        {muted ? <VolumeOff fontSize="small" /> : <VolumeUp fontSize="small" />}
      </Button>
      <Slider size="small" min={0} max={100} value={dragged ?? volume ?? 0} disabled={!enabled}
        aria-label={t('volume', { name })} sx={{ flex: 1, mx: 0.5, opacity: muted ? 0.5 : 1, ...(dense ? { py: 1 } : {}) }}
        onChange={(_, value) => setDragged(value as number)}
        onChangeCommitted={(_, value) => command(view, channel.index, { set: { volume: value as number } })} />
      <Typography variant="caption" color="text.secondary" sx={{ width: 32, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
        {volume === null ? '–' : `${dragged ?? volume}%`}
      </Typography>
    </Stack>
  );
}

function Progress({ player, position }: { player: Player; position: number | null }) {
  const t = useMessages(messages);
  const duration = number(player.state.duration);
  if (!player.state.on || position === null) return null;
  if (!duration) {
    return <Typography variant="caption" color="text.secondary">{t('live')} · {clock(position)}</Typography>;
  }
  return (
    <Box>
      <LinearProgress variant="determinate" value={Math.min(100, (position / duration) * 100)} aria-hidden
        sx={{ height: 4, borderRadius: 2 }} />
      <Stack direction="row" justifyContent="space-between" mt={0.5}>
        <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{clock(position)}</Typography>
        <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{clock(duration)}</Typography>
      </Stack>
    </Box>
  );
}

function Titles({ view, player, big = false }: { view: View; player: Player; big?: boolean }) {
  const { title, subtitle } = useDescription(view, player);
  return (
    <Box sx={{ minWidth: 0, flex: 1 }}>
      <Typography variant={big ? 'h6' : 'body2'} fontWeight={600} noWrap title={title}
        color={view.online && player.state.on ? 'text.primary' : 'text.secondary'}>{title}</Typography>
      {subtitle && <Typography variant={big ? 'body2' : 'caption'} color="text.secondary" noWrap component="div" title={subtitle}>{subtitle}</Typography>}
      {big && text(player.state.album) && (
        <Typography variant="caption" color="text.secondary" noWrap component="div">{text(player.state.album)}</Typography>
      )}
    </Box>
  );
}

function useMemberName() {
  const t = useMessages(messages);
  return (channel: ChannelV1) => channel.name ?? t('member', { n: channel.index - 1 });
}

/** Small (1×1): what plays and play/pause. */
function Small(view: View) {
  const player = playerOf(view.device);
  const { title, subtitle } = useDescription(view, player);
  if (!player) return null;
  return (
    <Stack direction="row" alignItems="center" gap={1} sx={{ minWidth: 0 }}>
      <Box sx={{ minWidth: 0, flex: 1 }}>
        <Typography variant="body2" fontWeight={600} noWrap title={title}>{title}</Typography>
        {subtitle && <Typography variant="caption" color="text.secondary" noWrap component="div">{subtitle}</Typography>}
      </Box>
      {player.state.on === true && <Transport view={view} player={player} size={32} compact />}
    </Stack>
  );
}

/** Medium (2×1): the cover, the titles and the playback in one row; the volume under them. */
function Medium(view: View) {
  const player = playerOf(view.device);
  if (!player) return null;
  return (
    // A 2×1 tile's body holds two rows: the cover with the titles and the buttons, then the volume.
    <Stack gap={0.25}>
      <Stack direction="row" alignItems="center" gap={1.25} sx={{ minWidth: 0 }}>
        <Cover player={player} size={40} />
        <Titles view={view} player={player} />
        <Transport view={view} player={player} size={34} />
      </Stack>
      <Volume view={view} channel={player.channel} name={view.device.name} dense />
    </Stack>
  );
}

/** Large (2×2): a bigger cover with the progress; a group's speakers with their own volume. */
function Large(view: View) {
  const t = useMessages(messages);
  const player = playerOf(view.device);
  const position = usePosition(player);
  const memberName = useMemberName();
  if (!player) return null;
  return (
    <Stack gap={1.25}>
      <Stack direction="row" alignItems="center" gap={1.5} sx={{ minWidth: 0 }}>
        <Cover player={player} size={88} />
        <Stack sx={{ minWidth: 0, flex: 1 }} gap={0.75}>
          <Titles view={view} player={player} big />
          <Progress player={player} position={position} />
        </Stack>
      </Stack>
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
        <Transport view={view} player={player} />
        <Box sx={{ flex: 1, maxWidth: 220 }}><Volume view={view} channel={player.channel} name={view.device.name} /></Box>
      </Stack>
      {player.members.length > 0 && (
        <Stack component="section" aria-label={t('members')} gap={0.25}>
          {player.members.slice(0, 2).map(member => (
            <Stack key={member.index} direction="row" alignItems="center" gap={1}>
              <Typography variant="caption" noWrap sx={{ width: 84, flex: 'none' }}>{memberName(member)}</Typography>
              <Box sx={{ flex: 1, minWidth: 0 }}><Volume view={view} channel={member} name={memberName(member)} dense /></Box>
            </Stack>
          ))}
          {player.members.length > 2 && (
            <Typography variant="caption" color="text.secondary">{t('moreMembers', { n: player.members.length - 2 })}</Typography>
          )}
        </Stack>
      )}
    </Stack>
  );
}

/** Full view: the player large, every member speaker, and what the device can do. */
function Full(view: View) {
  const t = useMessages(messages);
  const player = playerOf(view.device);
  const position = usePosition(player);
  const memberName = useMemberName();
  if (!player) return <Typography color="text.secondary">{t('noData')}</Typography>;
  return (
    <Stack gap={3} sx={{ maxWidth: 640 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ xs: 'flex-start', sm: 'center' }} gap={2.5}>
        <Cover player={player} size={160} />
        <Stack sx={{ minWidth: 0, flex: 1, width: '100%' }} gap={1.5}>
          <Titles view={view} player={player} big />
          <Progress player={player} position={position} />
          <Transport view={view} player={player} size={44} />
        </Stack>
      </Stack>
      <Volume view={view} channel={player.channel} name={view.device.name} />
      {view.readOnly && <Typography variant="body2" color="text.secondary">{t('readOnly')}</Typography>}
      <PlayPanel view={view} player={player} />
      <Settings view={view} player={player} />
      {player.members.length > 0 && (
        <Box component="section" aria-label={t('members')}>
          <Typography variant="subtitle1" fontWeight={600} mb={1}>{t('members')}</Typography>
          <Stack gap={1}>
            {player.members.map(member => (
              <Stack key={member.index} direction="row" alignItems="center" gap={1.5}
                sx={{ p: 1, pl: 1.5, borderRadius: 2, border: 1, borderColor: 'divider' }}>
                <Speaker fontSize="small" color="action" />
                <Typography variant="body2" noWrap sx={{ width: 120, flex: 'none' }}>{memberName(member)}</Typography>
                <Box sx={{ flex: 1, minWidth: 0 }}><Volume view={view} channel={member} name={memberName(member)} /></Box>
              </Stack>
            ))}
          </Stack>
        </Box>
      )}
    </Stack>
  );
}

/** The player's other capabilities (its settings, e.g. a Chromecast's "ignore the TV's input"), as every view has them. */
function Settings({ view, player }: { view: View; player: Player }) {
  const { language } = useI18n();
  const model = describeDevice(view.device);
  const rest = player.channel.capabilities.filter(item => item.type !== 'media');
  if (rest.length === 0) return null;
  const own = { ...model, channels: [{ ...player.channel, capabilities: rest }] };
  const params = (address: { channel: number; capability: string; instance?: number }) =>
    ({ channel: address.channel, capability: address.capability, instance: address.instance ?? 1 });
  return (
    <DeviceCapabilityView device={own} size="full" disabled={!controlsEnabled(view) || player.channel.access === 'view'}
      valueLabels={driverValueLabels(view.device.driver, language)}
      onSet={(address, values) => view.send({ action: 'capability', params: { ...params(address), set: values } } as unknown as DeviceCommand)}
      onAction={(address, action, args) => view.send({ action: 'capability',
        params: { ...params(address), action, args } } as unknown as DeviceCommand)} />
  );
}

interface Favorite { url: string; title: string; image?: string }
const URL_PATTERN = /^https?:\/\/\S{1,190}$/;
const SOUND_NAMES = ['doorbell', 'notify', 'alarm'] as const;

/** Favourites are a per-viewer convenience: kept in this browser only (and nothing breaks without storage). */
function useFavorites(deviceId: string) {
  const key = `george-home:favorites:${deviceId}`;
  const read = (): Favorite[] => {
    try { return JSON.parse(window.localStorage.getItem(key) ?? '[]') as Favorite[]; } catch { return []; }
  };
  const [items, setItems] = useState<Favorite[]>(read);
  const save = (next: Favorite[]) => {
    setItems(next);
    try { window.localStorage.setItem(key, JSON.stringify(next)); } catch { /* no storage: kept for this visit */ }
  };
  return { items, add: (item: Favorite) => save([item, ...items.filter(other => other.url !== item.url)].slice(0, 12)),
    remove: (url: string) => save(items.filter(item => item.url !== url)) };
}

/** Full view: the controller's sounds, a web address (a radio stream, a file) and the saved favourites. */
function PlayPanel({ view, player }: { view: View; player: Player }) {
  const t = useMessages(messages);
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [image, setImage] = useState('');
  const [words, setWords] = useState('');
  const favorites = useFavorites(view.device.id);
  const enabled = controlsEnabled(view) && player.channel.access !== 'view';
  const valid = URL_PATTERN.test(url.trim());
  const pictureValid = image.trim() === '' || URL_PATTERN.test(image.trim());
  // Its picture (CAST-16) only when given: an older controller knows no "image".
  const play = (address: string, name = '', picture = '') => command(view, player.channel.index, {
    action: 'play_media', args: { url: address, title: name, ...(picture ? { image: picture } : {}) } });
  return (
    <Box component="section" aria-label={t('playSection')}>
      <Typography variant="subtitle1" fontWeight={600} mb={1}>{t('playSection')}</Typography>
      <Stack gap={1.5}>
        <Stack direction="row" gap={1} flexWrap="wrap" aria-label={t('sounds')}>
          {SOUND_NAMES.map(name => (
            <TextButton key={name} variant="outlined" size="small" disabled={!enabled} onClick={() => play(`chime:${name}`)}>
              {t(name)}
            </TextButton>
          ))}
        </Stack>
        <Stack direction={{ xs: 'column', sm: 'row' }} gap={1} component="form" aria-label={t('announce')}
          onSubmit={event => { event.preventDefault(); if (enabled && words.trim()) play(`say:${words.trim()}`); }}>
          <TextField size="small" label={t('announceText')} helperText={t('announceHint')} value={words} sx={{ flex: 3 }}
            slotProps={{ htmlInput: { maxLength: 190 } }} onChange={event => setWords(event.target.value.replace(/[\u0000-\u001f]/g, ' '))} />
          <TextButton type="submit" variant="outlined" disabled={!enabled || !words.trim()} sx={{ alignSelf: 'flex-start' }}>
            {t('announceButton')}
          </TextButton>
        </Stack>
        <Stack direction={{ xs: 'column', sm: 'row' }} gap={1}>
          <TextField size="small" label={t('url')} placeholder={t('urlHint')} value={url} sx={{ flex: 2 }}
            error={url.trim() !== '' && !valid} helperText={url.trim() !== '' && !valid ? t('badUrl') : undefined}
            onChange={event => setUrl(event.target.value)} />
          <TextField size="small" label={t('name')} value={title} sx={{ flex: 1 }} onChange={event => setTitle(event.target.value)} />
        </Stack>
        <Stack direction={{ xs: 'column', sm: 'row' }} gap={1}>
          <TextField size="small" label={t('image')} placeholder={t('urlHint')} value={image} sx={{ flex: 2 }}
            error={!pictureValid} helperText={!pictureValid ? t('badUrl') : undefined}
            onChange={event => setImage(event.target.value)} />
          <TextButton variant="contained" disabled={!enabled || !valid || !pictureValid}
            onClick={() => play(url.trim(), title.trim(), image.trim())} startIcon={<PlayArrow />}>{t('playUrl')}</TextButton>
          <TextButton disabled={!valid || !pictureValid}
            onClick={() => favorites.add({ url: url.trim(), title: title.trim(), ...(image.trim() ? { image: image.trim() } : {}) })}>
            {t('addFavorite')}
          </TextButton>
        </Stack>
        {favorites.items.length > 0 && (
          <Box aria-label={t('favorites')}>
            <Typography variant="caption" color="text.secondary" component="div" mb={0.5}>
              {t('favorites')} · {t('favoritesHint')}
            </Typography>
            <Stack direction="row" gap={1} flexWrap="wrap">
              {favorites.items.map(item => {
                const name = item.title || item.url.replace(/^https?:\/\//, '').slice(0, 40);
                return (
                  <Chip key={item.url} label={name} icon={<PlayArrow />} disabled={!enabled} onClick={() => play(item.url, item.title, item.image ?? '')}
                    onDelete={() => favorites.remove(item.url)} aria-label={name} title={t('removeFavorite', { name })} />
                );
              })}
            </Stack>
          </Box>
        )}
      </Stack>
    </Box>
  );
}

const isGroup = (device: Device) => playerOf(device)?.media.device_class === 'group';

export const mediaPlayerDefinition = defineDevice<Device>({
  kindLabel: { hu: messages.hu.kind, en: messages.en.kind },
  kindLabelOf: device => isGroup(device) ? { hu: messages.hu.group, en: messages.en.group } : { hu: messages.hu.kind, en: messages.en.kind },
  icon: (device, online) => {
    const playing = online && playerOf(device)?.state.on === true;
    if (isGroup(device)) return <SpeakerGroup color={playing ? 'primary' : 'disabled'} />;
    return playing ? <CastConnected color="primary" /> : <Cast color={online ? 'action' : 'disabled'} />;
  },
  isActive: device => playerOf(device)?.state.playback === 'playing',
  defaultSize: 'medium',
  widgets: { small: Small, medium: Medium, large: Large },
  FullView: Full,
  hardware: {
    protocols: ['google_cast'],
    title: { hu: 'Hogyan beszél vele a vezérlő?', en: 'How does the controller talk to it?' },
    paragraphs: [{
      hu: 'A Google Cast eszköz (hangszóró, Chromecast, Nest Hub vagy hangszórócsoport) a helyi hálózaton hirdeti magát, és a vezérlő tartós, titkosított kapcsolatot tart vele, felhő és párosítás nélkül. Minden változást az eszköz maga jelez, akkor is, ha telefonról indítottak rajta valamit: ezért látszik azonnal, mi szól, és mekkora a hangerő.',
      en: 'The Google Cast device (a speaker, a Chromecast, a Nest Hub or a speaker group) announces itself on the home network, and the controller keeps a lasting, encrypted link to it, with no cloud and no pairing. The device itself tells every change, even when something was started on it from a phone: that is why what plays and the volume show at once.',
    }],
  },
});

