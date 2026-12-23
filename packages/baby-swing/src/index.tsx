/**
 * Baby swings (the `swing` capability, e.g. a 4moms mamaRoo): on/off, the motion (start and stop), the motion
 * pattern, the speed, the sound, the track, the volume and a stop timer, with round icons. What the user asked shows
 * at once (optimistically) and the swing's own report replaces it.
 *
 * Starting the motion by hand asks for a second tap (it is a baby's swing); stopping is always one tap, for
 * everyone who may control it. Automations may change a running swing but never switch it on or start it: the
 * full view says so (a safety rule, not a missing feature).
 *
 * Sizes: small (1×1) – the state, the power and the start/stop button; large (2×2) – also the motion patterns and
 * the speed, with their titles; full – also the sound, the tracks, the volume, the timer and the safety note: every
 * property.
 *
 * `SwingPicker` is the same choices for an automation: each may be left unchanged (nothing selected).
 */
import ChildFriendly from '@mui/icons-material/ChildFriendly';
import MusicNote from '@mui/icons-material/MusicNote';
import MusicOff from '@mui/icons-material/MusicOff';
import PlayArrow from '@mui/icons-material/PlayArrow';
import PowerSettingsNew from '@mui/icons-material/PowerSettingsNew';
import Shield from '@mui/icons-material/Shield';
import Stop from '@mui/icons-material/Stop';
import Timer from '@mui/icons-material/Timer';
import TimerOff from '@mui/icons-material/TimerOff';
import { alpha, Box, IconButton, Stack, SvgIcon, Tooltip, Typography, useTheme } from '@mui/material';
import { useEffect, useRef, useState } from 'react';
import {
  controlsEnabled, defineDevice, defineMessages, describeDevice, IconChoices, RoundChoice, useMessages,
  type CapabilityV1, type Device, type DeviceCommand, type DeviceViewProps, type IconChoice,
} from '@george-home/shared-ui';

const messages = defineMessages({
  hu: {
    kind: 'Babahinta', noSwing: 'Ez az eszköz nem jelent hintát.', unknown: '–',
    standby: 'Készenlétben', standing: 'Áll', moving: 'Hintázik', stopping: 'Megáll…', offline: 'Nem elérhető',
    power: '{name} be/ki', start: 'Indítás', stop: 'Megállítás', confirmStart: 'Koppints újra az indításhoz',
    pattern: 'Mozgás', speed: 'Sebesség', sound: 'Hang', soundOn: 'Hang be', soundOff: 'Hang ki', track: 'Hangsáv',
    volume: 'Hangerő', timer: 'Időzítő (erre a hintázásra)', timerOff: 'Nincs (4 óra)', minutes: '{n} perc', autoOff: 'Magától leáll {n} perc múlva',
    timerHint: 'Ennyi perc múlva megáll (csak mozgás közben)',
    safety: 'Biztonsági okból automatizálás nem kapcsolhatja be a hintát és nem indíthatja el a mozgását – ezt szándékosan nem engedjük. Ha a hinta már megy, minden más beállítása automatizálható.',
    pickerHint: 'Csak akkor fut, ha a hinta már megy. Amit nem jelölsz ki, az nem változik.',
    stopMotion: 'Mozgás leállítása', keepMotion: 'Mozgás: nem változik',
    patternN: 'Mozgás {n}', trackN: 'Hang {n}',
  },
  en: {
    kind: 'Baby swing', noSwing: 'This device reports no swing.', unknown: '–',
    standby: 'Standing by', standing: 'Still', moving: 'Swinging', stopping: 'Stopping…', offline: 'Not reachable',
    power: '{name} on/off', start: 'Start', stop: 'Stop', confirmStart: 'Tap again to start',
    pattern: 'Motion', speed: 'Speed', sound: 'Sound', soundOn: 'Sound on', soundOff: 'Sound off', track: 'Sound track',
    volume: 'Volume', timer: 'Timer (this run)', timerOff: 'None (4 h)', minutes: '{n} min', autoOff: 'Stops by itself in {n} min',
    timerHint: 'Stops after this many minutes (while it moves)',
    safety: 'For safety, automations may not switch the swing on or start its motion – this is on purpose. While it runs, every other setting can be automated.',
    pickerHint: 'Runs only while the swing is already running. What you leave unselected stays as it is.',
    stopMotion: 'Stop the motion', keepMotion: 'Motion: unchanged',
    patternN: 'Motion {n}', trackN: 'Sound {n}',
  },
});
type Key = keyof typeof messages.hu;
type T = (key: Key, values?: Record<string, string | number>) => string;
type Values = Record<string, unknown>;


export type SwingOptions = { patterns?: string[]; tracks?: string[] };

/** A motion's or a sound's number ("motion_3" -> 3): they are known by their place only (the order may differ by swing). */
const numberOf = (value: string) => Number(/_(\d+)$/.exec(value)?.[1] ?? NaN);

/** The number in a swinging arc (a motion) or under a note (a sound). */
/** The path each of the swing's five motions draws (the mamaRoo's own order: car ride, kangaroo, tree swing,
 * rock-a-bye, wave), so they can be told apart at a glance; its number small under it. */
const MOTION_PATHS: Record<number, string> = {
  1: 'M4 9.5 a8 3.6 0 1 0 16 0 a8 3.6 0 1 0 -16 0',                                   // car ride: round and round
  2: 'M2.5 13 q2.6 -10 5.2 0 q2.6 -10 5.2 0 q2.6 -10 5.2 0',                            // kangaroo: hops
  3: 'M4.5 3.5 Q12 21 19.5 3.5',                                                          // tree swing: a deep arc
  4: 'M12 9.5 C9.5 4.5 3.5 4.5 3.5 9.5 C3.5 14.5 9.5 14.5 12 9.5 C14.5 4.5 20.5 4.5 20.5 9.5 C20.5 14.5 14.5 14.5 12 9.5', // rock-a-bye
  5: 'M1.5 9.5 q2.6 -6 5.25 0 t5.25 0 t5.25 0 t5.25 0',                                  // wave
};

function NumberIcon({ n, kind }: { n: number; kind: 'motion' | 'sound' }) {
  const shown = Number.isFinite(n) ? n : '?';
  if (kind === 'motion' && MOTION_PATHS[n]) {
    return (
      <SvgIcon viewBox="0 0 24 24">
        <path d={MOTION_PATHS[n]} fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" />
        <text x={12} y={23.2} textAnchor="middle" fontSize={7.5} fontWeight={700} fontFamily="inherit" fill="currentColor">{shown}</text>
      </SvgIcon>
    );
  }
  return (
    <SvgIcon viewBox="0 0 24 24">
      {kind === 'motion'
        ? <path d="M4 7.5 Q12 1.5 20 7.5" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" />
        : <path d="M10 1.5 v5.2 a1.9 1.9 0 1 1 -1.2 -1.75 V1.5 h4.2 v1.6 H10z" />}
      <text x={12} y={21.5} textAnchor="middle" fontSize={13} fontWeight={700} fontFamily="inherit" fill="currentColor">{shown}</text>
    </SvgIcon>
  );
}
const TIMERS = [0, 15, 30, 60, 120];
const SWING_COLOR = '#7e57c2';

/** A level 1-5 as rising bars (the speed, the volume). */
function Bars({ level }: { level: number }) {
  return (
    <SvgIcon viewBox="0 0 24 24">
      {[1, 2, 3, 4, 5].map(bar => (
        <rect key={bar} x={2 + (bar - 1) * 4.2} y={20 - bar * 3.2} width={3} height={bar * 3.2 + 1} rx={1} opacity={bar <= level ? 1 : 0.25} />
      ))}
    </SvgIcon>
  );
}

const patternLabel = (t: T, pattern: string) => (Number.isFinite(numberOf(pattern)) ? t('patternN', { n: numberOf(pattern) }) : pattern);
const trackLabel = (t: T, track: string) => (Number.isFinite(numberOf(track)) ? t('trackN', { n: numberOf(track) }) : track);
const patternChoices = (t: T, patterns: string[]): IconChoice[] => patterns.map(pattern => ({
  value: pattern, icon: <NumberIcon n={numberOf(pattern)} kind="motion" />, label: patternLabel(t, pattern), color: SWING_COLOR,
}));
const trackChoices = (t: T, tracks: string[]): IconChoice[] => tracks.map(track => ({
  value: track, icon: <NumberIcon n={numberOf(track)} kind="sound" />, label: trackLabel(t, track), color: SWING_COLOR,
}));
const levelChoices = (): IconChoice[] => [1, 2, 3, 4, 5].map(level => ({ value: String(level), icon: <Bars level={level} />, label: String(level) }));
const timerChoices = (t: T): IconChoice[] => TIMERS.map(minutes => ({
  value: String(minutes), icon: minutes ? <Timer /> : <TimerOff />, label: minutes ? t('minutes', { n: minutes }) : t('timerOff'),
}));

// ---- the device views ------------------------------------------------------------------------------------------

function swingOf(device: Device) {
  for (const channel of describeDevice(device).channels) {
    const item = channel.capabilities.find(capability => capability.type === 'swing');
    if (item) return { channel: channel.index, item, viewOnly: channel.access === 'view' };
  }
  return null;
}

/** The swing capability with what was just asked on top, and a way to ask more. */
function useSwing(props: DeviceViewProps<Device>) {
  const [asked, setAsked] = useState<Values>({});
  useEffect(() => { if (!props.pending) setAsked({}); }, [props.pending]);
  const found = swingOf(props.device);
  const item = found ? ({ ...found.item, state: { ...found.item.state, ...asked } } as CapabilityV1) : null;
  const options = (found?.item.options ?? {}) as SwingOptions;
  const set = (values: Values) => {
    if (!found) return;
    setAsked(current => ({ ...current, ...values, ...(values.moving === true ? { on: true } : {}),
      ...(values.on === false ? { moving: false, sound: false } : {}) }));
    props.send({ action: 'capability', params: { channel: found.channel, capability: 'swing', instance: 1, set: values } } as unknown as DeviceCommand);
  };
  return { item, options, set, enabled: controlsEnabled(props) && !found?.viewOnly, online: props.device.online !== false };
}

const isMoving = (device: Device) => swingOf(device)?.item.state.moving === true;

function status(t: T, state: Values, online: boolean) {
  if (!online || state.on == null) return t('offline');
  if (!state.on) return t('standby');
  if (state.stopping) return t('stopping');
  return state.moving ? t('moving') : t('standing');
}

/** Start (a second tap within 4 s confirms) or stop (one tap, always). */
function StartStop({ state, enabled, set, t, size = 56, compact = false }: {
  state: Values; enabled: boolean; set: (values: Values) => void; t: T; size?: number; compact?: boolean;
}) {
  const theme = useTheme();
  const [arming, setArming] = useState(false);
  const timer = useRef<number | null>(null);
  useEffect(() => () => { if (timer.current) window.clearTimeout(timer.current); }, []);
  const moving = state.moving === true && !state.stopping;
  const click = () => {
    if (moving) { set({ moving: false }); return; }
    if (!arming) {
      setArming(true);
      timer.current = window.setTimeout(() => setArming(false), 4000);
      return;
    }
    if (timer.current) window.clearTimeout(timer.current);
    setArming(false);
    set({ moving: true });
  };
  const color = moving ? theme.palette.error.main : SWING_COLOR;
  const label = moving ? t('stop') : arming ? t('confirmStart') : t('start');
  return (
    <Stack alignItems="center" gap={0.5}>
      <Tooltip title={label} open={compact && arming ? true : undefined}>
        <span>
          <IconButton aria-label={label} onClick={click} disabled={!enabled || state.on == null}
            sx={{ width: size, height: size, color: '#fff', bgcolor: arming ? alpha(color, 0.65) : color,
              // Armed: a ring inside the button (it never reaches past it, a card's edge cannot cut it), pulsing.
              boxShadow: arming ? `inset 0 0 0 3px ${alpha('#fff', 0.75)}` : 'none',
              animation: arming ? 'swingArmed 1s ease-in-out infinite' : 'none',
              '@keyframes swingArmed': { '50%': { opacity: 0.7 } },
              '&:hover': { bgcolor: alpha(color, 0.85) } }}>
            {moving ? <Stop /> : <PlayArrow />}
          </IconButton>
        </span>
      </Tooltip>
      {arming && !compact && <Typography variant="caption" color="text.secondary" sx={{ textAlign: 'center', maxWidth: 110, lineHeight: 1.2 }}>{t('confirmStart')}</Typography>}
    </Stack>
  );
}

function Power({ props, state, enabled, set, t, size = 40 }: {
  props: DeviceViewProps<Device>; state: Values; enabled: boolean; set: (values: Values) => void; t: T; size?: number;
}) {
  const theme = useTheme();
  const on = state.on === true;
  return (
    <IconButton aria-label={t('power', { name: props.device.name })} aria-pressed={on} disabled={!enabled || state.on == null}
      onClick={() => set({ on: !on })}
      sx={{ width: size, height: size, bgcolor: on ? SWING_COLOR : alpha(theme.palette.text.primary, 0.06), color: on ? '#fff' : 'text.secondary',
        '&:hover': { bgcolor: on ? alpha(SWING_COLOR, 0.85) : alpha(theme.palette.text.primary, 0.12) } }}>
      <PowerSettingsNew />
    </IconButton>
  );
}

/** The state: in the full view a big word with what it plays under it; on a card one small line, like the other
 * cards' "Switched off" (the state in bold, what it plays after it). */
function Status({ state, online, t, big = false, stacked = false }: {
  state: Values; online: boolean; t: T; big?: boolean; stacked?: boolean;
}) {
  const playing = state.on === true ? [state.moving ? patternLabel(t, String(state.pattern)) : null,
    state.sound ? trackLabel(t, String(state.track)) : null].filter(Boolean).join(' · ') : '';
  if (stacked) {  // the small card: the state and what it plays on two short lines beside the buttons
    return (
      <Box sx={{ minWidth: 0 }}>
        <Typography variant="caption" component="p" noWrap sx={{ fontWeight: 600 }}>{status(t, state, online)}</Typography>
        {playing && <Typography variant="caption" color="text.secondary" component="p" noWrap>{playing}</Typography>}
      </Box>
    );
  }
  if (!big) {
    return (
      <Typography variant="caption" color="text.secondary" component="p" noWrap sx={{ minWidth: 0 }}>
        <Box component="span" sx={{ fontWeight: 600, color: 'text.primary' }}>{status(t, state, online)}</Box>
        {playing && ` · ${playing}`}
      </Typography>
    );
  }
  return (
    <Box sx={{ minWidth: 0 }}>
      <Typography variant="h4" component="p" sx={{ fontWeight: 600, lineHeight: 1.15 }}>{status(t, state, online)}</Typography>
      {playing && <Typography variant="caption" color="text.secondary">{playing}</Typography>}
    </Box>
  );
}

function Small(props: DeviceViewProps<Device>) {
  const t = useMessages(messages) as T;
  const { item, set, enabled, online } = useSwing(props);
  if (!item) return <Typography variant="body2" color="text.secondary">{t('noSwing')}</Typography>;
  return (
    <Stack direction="row" alignItems="center" justifyContent="space-between" gap={0.75}>
      <Status state={item.state} online={online} t={t} stacked />
      <Stack direction="row" alignItems="center" gap={0.75} sx={{ flexShrink: 0 }}>
        <Power props={props} state={item.state} enabled={enabled} set={set} t={t} size={30} />
        <StartStop state={item.state} enabled={enabled} set={set} t={t} size={30} compact />
      </Stack>
    </Stack>
  );
}

function SoundToggle({ state, enabled, set, t, caption = true, size = 44 }: {
  state: Values; enabled: boolean; set: (values: Values) => void; t: T; caption?: boolean; size?: number;
}) {
  const on = state.sound === true;
  return (
    <RoundChoice choice={{ value: 'sound', icon: on ? <MusicNote /> : <MusicOff />, label: on ? t('soundOn') : t('soundOff'), color: SWING_COLOR }}
      selected={on} disabled={!enabled} onClick={() => set({ sound: !on })} caption={caption} size={size} />
  );
}

function Large(props: DeviceViewProps<Device>) {
  const t = useMessages(messages) as T;
  const { item, options, set, enabled, online } = useSwing(props);
  if (!item) return <Typography variant="body2" color="text.secondary">{t('noSwing')}</Typography>;
  const running = enabled && item.state.on === true;
  return (
    <Stack gap={0.5}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
        <Status state={item.state} online={online} t={t} />
        <Stack direction="row" alignItems="center" gap={1} sx={{ flexShrink: 0 }}>
          <Power props={props} state={item.state} enabled={enabled} set={set} t={t} size={36} />
          <StartStop state={item.state} enabled={enabled} set={set} t={t} size={36} compact />
        </Stack>
      </Stack>
      <IconChoices title={t('pattern')} choices={patternChoices(t, options.patterns ?? [])} value={item.state.pattern}
        caption={false} size={32} disabled={!running} onChange={pattern => pattern && set({ pattern })} />
      <IconChoices title={t('speed')} choices={levelChoices()} value={String(item.state.speed)} caption={false} size={32}
        disabled={!running} onChange={speed => speed && set({ speed: Number(speed) })} />
      {/* The timer in the room the tile has left (switching off by itself after 15 / 30 / 60 / 120 minutes). */}
      <IconChoices choices={timerChoices(t)} value={String(item.state.timer ?? 0)} caption={false} size={32}
        disabled={!running || item.state.moving !== true} onChange={timer => timer !== null && set({ timer: Number(timer) })} />
    </Stack>
  );
}

function SafetyNote({ t }: { t: T }) {
  return (
    <Stack direction="row" gap={1} alignItems="flex-start" sx={{ p: 1.5, borderRadius: 2, bgcolor: theme => alpha(theme.palette.info.main, 0.08) }}>
      <Shield color="info" fontSize="small" sx={{ mt: 0.25 }} />
      <Typography variant="body2" color="text.secondary">{t('safety')}</Typography>
    </Stack>
  );
}

function Full(props: DeviceViewProps<Device>) {
  const t = useMessages(messages) as T;
  const { item, options, set, enabled, online } = useSwing(props);
  if (!item) return <Typography variant="body2" color="text.secondary">{t('noSwing')}</Typography>;
  const state = item.state;
  const running = enabled && state.on === true;
  return (
    <Stack gap={2}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={2} flexWrap="wrap">
        <Box>
          <Status state={state} online={online} t={t} big />
          {typeof state.auto_off === 'number' && state.moving === true && (
            <Typography variant="caption" color="text.secondary" component="p">{t('autoOff', { n: state.auto_off })}</Typography>
          )}
        </Box>
        <Stack direction="row" alignItems="center" gap={2}>
          <StartStop state={state} enabled={enabled} set={set} t={t} size={64} />
          <Power props={props} state={state} enabled={enabled} set={set} t={t} />
        </Stack>
      </Stack>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, columnGap: 4, rowGap: 2, alignItems: 'start' }}>
        <Stack gap={2}>
          <IconChoices title={t('pattern')} choices={patternChoices(t, options.patterns ?? [])} value={state.pattern}
            disabled={!running} onChange={pattern => pattern && set({ pattern })} />
          <IconChoices title={t('speed')} choices={levelChoices()} value={String(state.speed)} disabled={!running}
            onChange={speed => speed && set({ speed: Number(speed) })} size={40} />
          <IconChoices title={t('timer')} choices={timerChoices(t)} value={String(state.timer ?? 0)}
            disabled={!running || state.moving !== true} onChange={minutes => minutes !== null && set({ timer: Number(minutes) })} size={40} />
        </Stack>
        <Stack gap={2}>
          <Box>
            <Typography variant="overline" color="text.secondary" component="h3" sx={{ lineHeight: 2 }}>{t('sound')}</Typography>
            <SoundToggle state={state} enabled={running} set={set} t={t} />
          </Box>
          <IconChoices title={t('track')} choices={trackChoices(t, options.tracks ?? [])} value={state.sound ? state.track : null}
            disabled={!running} onChange={track => track && set({ track, ...(state.sound ? {} : { sound: true }) })} />
          <IconChoices title={t('volume')} choices={levelChoices()} value={String(state.volume)} disabled={!running}
            onChange={volume => volume && set({ volume: Number(volume) })} size={40} />
        </Stack>
      </Box>
      <SafetyNote t={t} />
    </Stack>
  );
}

// ---- automations -----------------------------------------------------------------------------------------------

/** An automation's settings of a swing that already runs: the pattern, speed, sound, track, volume (each optional:
 * unchanged) and "stop the motion". Starting it is not offered (safety); the note says why. */
export function SwingPicker({ choices, value, onChange }: { choices: SwingOptions; value: Values; onChange: (next: Values) => void }) {
  const t = useMessages(messages) as T;
  const set = (values: Values) => {
    const next = { ...value };
    for (const [key, item] of Object.entries(values)) {
      if (item === null || item === undefined) delete next[key]; else next[key] = item;
    }
    onChange(next);
  };
  const number = (key: string) => (choice: string | null) => set({ [key]: choice === null ? null : Number(choice) });
  return (
    <Stack gap={0.5}>
      <SafetyNote t={t} />
      <Typography variant="caption" color="text.secondary">{t('pickerHint')}</Typography>
      <IconChoices title={t('pattern')} choices={patternChoices(t, choices.patterns ?? [])} value={value.pattern} disabled={false}
        optional onChange={pattern => set({ pattern })} size={38} />
      <IconChoices title={t('speed')} choices={levelChoices()} value={value.speed === undefined ? null : String(value.speed)}
        disabled={false} optional onChange={number('speed')} size={34} />
      <Box>
        <Typography variant="overline" color="text.secondary" component="h3" sx={{ lineHeight: 2 }}>{t('sound')}</Typography>
        <Stack direction="row" gap={0.5}>
          <RoundChoice size={38} disabled={false} selected={value.sound === true} crossed={value.sound === false}
            choice={{ value: 'sound', icon: value.sound === false ? <MusicOff /> : <MusicNote />, color: SWING_COLOR,
              label: value.sound === true ? t('soundOn') : value.sound === false ? t('soundOff') : `${t('sound')}: –` }}
            onClick={() => set({ sound: value.sound === undefined ? true : value.sound === true ? false : null })} />
          <RoundChoice size={38} disabled={false} selected={value.moving === false}
            choice={{ value: 'stop', icon: <Stop />, label: value.moving === false ? t('stopMotion') : t('keepMotion') }}
            onClick={() => set({ moving: value.moving === false ? null : false })} />
        </Stack>
      </Box>
      <IconChoices title={t('track')} choices={trackChoices(t, choices.tracks ?? [])} value={value.track} disabled={false}
        optional onChange={track => set({ track })} size={38} />
      <IconChoices title={t('volume')} choices={levelChoices()} value={value.volume === undefined ? null : String(value.volume)}
        disabled={false} optional onChange={number('volume')} size={34} />
    </Stack>
  );
}

export const babySwingDefinition = defineDevice<Device>({
  kindLabel: { hu: messages.hu.kind, en: messages.en.kind },
  icon: (device, online) => <ChildFriendly sx={{ color: online && isMoving(device) ? SWING_COLOR : 'action.disabled' }} />,
  isActive: isMoving,
  defaultSize: 'large',
  widgets: { small: Small, large: Large },  // no medium: the small one has both buttons, the large one the motion
  FullView: Full,
  analytics: {
    stats: [
      { key: 'on_seconds_total', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, unit: 'duration' },
      { key: 'switch_ons', label: { hu: 'Bekapcsolások', en: 'Times switched on' }, unit: 'count' },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, unit: 'percent' },
    ],
    charts: [
      { key: 'on_seconds', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, type: 'bar', unit: 'duration', color: 'blue' },
    ],
  },
  hardware: {
    protocols: ['bluetooth_le'],
    title: { hu: 'Hogyan vezérli a vezérlő?', en: 'How does the controller control it?' },
    paragraphs: [{
      hu: 'A hinta Bluetooth-on, helyben kapcsolódik a vezérlőhöz: felhő, fiók és párosítás nélkül. A hinta másodpercenként magától jelenti az állapotát, így a paneljén tett változás is azonnal látszik. A vezérlőnek a hinta közelében kell lennie (Bluetooth-hatótáv).',
      en: 'The swing connects to the controller locally over Bluetooth: no cloud, account or pairing. It reports its state every second by itself, so a change made on its panel shows at once. The controller must be near the swing (Bluetooth range).',
    }],
  },
});
