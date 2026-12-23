/**
 * Playing back a camera's recordings (its controller's own, and its own storage's where it has one): one clock for
 * all the lenses of a device, so they play the same moment side by side; the timeline under the pictures (zoomable,
 * dragged to go anywhere) and the list of its events with a small picture each. The picture itself switches from
 * live to the recording and back ("Back to live").
 */
import Bookmark from '@mui/icons-material/Bookmark';
import BookmarkBorder from '@mui/icons-material/BookmarkBorder';
import ChevronLeft from '@mui/icons-material/ChevronLeft';
import ChevronRight from '@mui/icons-material/ChevronRight';
import CloudDone from '@mui/icons-material/CloudDone';
import Delete from '@mui/icons-material/Delete';
import Download from '@mui/icons-material/Download';
import Forward10 from '@mui/icons-material/Forward10';
import Pause from '@mui/icons-material/Pause';
import PhotoCamera from '@mui/icons-material/PhotoCamera';
import PlayArrow from '@mui/icons-material/PlayArrow';
import Replay10 from '@mui/icons-material/Replay10';
import SkipNext from '@mui/icons-material/SkipNext';
import SkipPrevious from '@mui/icons-material/SkipPrevious';
import VideocamOff from '@mui/icons-material/VideocamOff';
import VolumeOff from '@mui/icons-material/VolumeOff';
import VolumeUp from '@mui/icons-material/VolumeUp';
import { Box, Button, Chip, Dialog, DialogActions, DialogContent, IconButton, Menu, MenuItem, Stack, Tooltip,
  Typography } from '@mui/material';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { uiLocale, useMessages, type Translate } from '../i18n';
import { EventLarge, eventName, useEventPicture, LiveVideo, type CameraAccess, type CameraEventPicture, type CameraRecording } from './cameraViews';
import { capabilityMessages, type CapabilityMessageKey } from './messages';
import type { CapabilityV1 } from './model';

type T = Translate<CapabilityMessageKey>;

/** A lens whose recordings are played back (a camera with one lens has one). */
export interface PlaybackLens { channel: number; title: string; access: CameraAccess; item: CapabilityV1 }
interface LensRecordings extends PlaybackLens { key: string; recordings: CameraRecording[] }

interface Playback {
  lenses: LensRecordings[];
  /** The moments of the camera's events (their pictures), every lens's. */
  events: CameraEventPicture[];
  /** The same with the lens each was taken on, newest first. */
  pictures: { lens: LensRecordings; entry: CameraEventPicture }[];
  /** What the first lens's camera holds itself (SD card, NVR), or null. */
  storage: { from: number; until: number } | null;
  /** live: the pictures are live; play: they show the recordings of `at`. */
  mode: 'live' | 'play';
  at: number; playing: boolean; rate: number;
  /** Raised at every jump (a click, an event): the videos go to the moment at once, not only when they drift. */
  seq: number;
  /** The moment now (it moves between the renders). */
  clock: React.MutableRefObject<number>;
  seek(at: number, play?: boolean): void;
  setPlaying(playing: boolean): void;
  setRate(rate: number): void;
  live(): void;
  /** A lens's video is loading: the clock waits for it. */
  waiting(key: string, value: boolean): void;
  refresh(): void;
  /** The recordings' sound on (off at first: a browser plays a video by itself only muted); kept from clip to clip. */
  heard: boolean;
  setHeard(heard: boolean): void;
  disabled?: boolean;
}

const PlaybackContext = createContext<Playback | null>(null);
export const usePlayback = () => useContext(PlaybackContext);

const keyOf = (lens: PlaybackLens) => lens.access.key ?? String(lens.channel);
const clipOf = (entry: CameraRecording) => (entry.kind ?? 'manual') !== 'continuous';
const nowSeconds = () => Date.now() / 1000;

/** The recording of a moment: the one that goes on longest from there (fewer changes), a clip first if `clips`. */
export function coverOf(recordings: CameraRecording[], at: number, clips = false): CameraRecording | null {
  let found: CameraRecording | null = null;
  for (const entry of recordings) {
    if (entry.at > at || at >= entry.at + entry.seconds) continue;
    if (!found || (clips && clipOf(entry) !== clipOf(found) ? clipOf(entry)
      : entry.at + entry.seconds > found.at + found.seconds)) found = entry;
  }
  return found;
}

/** The next recording's start after a moment (any lens), or null. */
function nextStart(lenses: LensRecordings[], at: number): number | null {
  let found: number | null = null;
  for (const lens of lenses) {
    for (const entry of lens.recordings) if (entry.at > at && (found === null || entry.at < found)) found = entry.at;
  }
  return found;
}

/** The recordings of a device's lenses, and the clock they are played back by. */
export function CameraPlayback({ lenses, changed, disabled, children }: { lenses: PlaybackLens[]; changed?: unknown;
  disabled?: boolean; children: ReactNode }) {
  const [found, setFound] = useState<Record<string, CameraRecording[]>>({});
  const [storage, setStorage] = useState<{ from: number; until: number } | null>(null);
  const [events, setEvents] = useState<Record<string, CameraEventPicture[]>>({});
  const [version, setVersion] = useState(0);
  const [mode, setMode] = useState<'live' | 'play'>('live');
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [rate, setRate] = useState(1);
  const [seq, setSeq] = useState(0);
  const [heard, setHeard] = useState(false);
  const clock = useRef(0);
  const stalled = useRef(new Set<string>());
  const given = useRef(lenses);
  given.current = lenses;
  const keys = lenses.map(keyOf).join('|');
  useEffect(() => {
    let stopped = false;
    for (const lens of given.current) {
      const key = keyOf(lens);
      lens.access.recordings?.().then(items => { if (!stopped) setFound(current => ({ ...current, [key]: items })); })
        .catch(() => undefined);
      lens.access.events().then(items => { if (!stopped) setEvents(current => ({ ...current, [key]: items })); })
        .catch(() => undefined);
    }
    given.current[0]?.access.storage?.().then(value => { if (!stopped) setStorage(value); }).catch(() => undefined);
    return () => { stopped = true; };
  }, [keys, version, changed]);
  useEffect(() => {  // read again now and then: clips finish while the page is open
    const timer = window.setInterval(() => setVersion(value => value + 1), 15000);
    return () => window.clearInterval(timer);
  }, []);
  const withRecordings = useMemo(() => lenses.map(lens => ({ ...lens, key: keyOf(lens),
    recordings: [...(found[keyOf(lens)] ?? [])].sort((a, b) => a.at - b.at) })), [lenses, found]);
  const state = useRef({ withRecordings, storage });
  state.current = { withRecordings, storage };
  const live = useCallback(() => {
    setMode('live');
    stalled.current.clear();
  }, []);
  const seek = useCallback((moment: number, play = true) => {
    const to = Math.min(moment, nowSeconds() - 1);
    clock.current = to;
    setAt(to);
    setMode('play');
    setPlaying(play);
    setSeq(value => value + 1);
  }, []);
  // The clock: on while playing, waiting for a lens still loading; over a gap to the next recording, at the end live.
  useEffect(() => {
    if (mode !== 'play' || !playing) return undefined;
    let last = performance.now();
    const timer = window.setInterval(() => {
      const now = performance.now();
      const step = ((now - last) / 1000) * rate;
      last = now;
      if (stalled.current.size) return;
      let next = clock.current + step;
      const { withRecordings: all, storage: held } = state.current;
      const covered = all.some(lens => coverOf(lens.recordings, next)) || (held && next >= held.from && next < held.until
        && !!all[0]?.access.replay);
      if (!covered) {
        const after = nextStart(all, next);
        if (after === null) {
          live();
          return;
        }
        next = after;
        setSeq(value => value + 1);
      }
      if (next >= nowSeconds() - 1) {
        live();
        return;
      }
      clock.current = next;
      setAt(next);
    }, 250);
    return () => window.clearInterval(timer);
  }, [mode, playing, rate, live]);
  const waiting = useCallback((key: string, value: boolean) => {
    if (value) stalled.current.add(key);
    else stalled.current.delete(key);
  }, []);
  const pictures = useMemo(() => withRecordings.flatMap(lens => (events[lens.key] ?? []).map(entry => ({ lens, entry })))
    .sort((a, b) => b.entry.at - a.entry.at), [withRecordings, events]);
  const value: Playback = { lenses: withRecordings, events: Object.values(events).flat(), pictures, storage, mode, at, playing, rate, seq, clock, seek,
    setPlaying, setRate, live, waiting, refresh: () => setVersion(current => current + 1), heard, setHeard, disabled };
  return <PlaybackContext.Provider value={value}>{children}</PlaybackContext.Provider>;
}

// ---- a lens's video of the recordings ---------------------------------------------------------------------------

/** The recordings' videos as they were read (a few, the newest used kept): the next piece is read ahead. */
const videos = new Map<string, Promise<string>>();

function recordingUrl(access: CameraAccess, entry: CameraRecording): Promise<string> {
  if (access.recordingUrl && !entry.copy_target) return Promise.resolve(access.recordingUrl(entry.id));
  const id = `${access.key ?? ''}|${entry.id}|${entry.copy_target ?? ''}`;
  let found = videos.get(id);
  if (found) {
    videos.delete(id);
  } else {
    found = access.recording!(entry.id, entry.copy_target).then(blob => URL.createObjectURL(blob));
    found.catch(() => videos.delete(id));
  }
  videos.set(id, found);
  while (videos.size > 24) {
    const [oldest, url] = videos.entries().next().value as [string, Promise<string>];
    videos.delete(oldest);
    void url.then(address => URL.revokeObjectURL(address)).catch(() => undefined);
  }
  return found;
}

const clockTime = (at: number) => new Date(at * 1000).toLocaleTimeString(uiLocale(),
  { hour: '2-digit', minute: '2-digit', second: '2-digit' });

/** A lens's picture while the recordings are played back: its recording of the clock's moment, kept with it. */
export function PlaybackVideo({ access, item }: { access: CameraAccess; item: CapabilityV1 }) {
  const t = useMessages(capabilityMessages);
  const play = usePlayback()!;
  const key = access.key ?? '';
  const lens = play.lenses.find(entry => entry.key === key);
  const current = lens ? coverOf(lens.recordings, play.at) : null;
  const ref = useRef<HTMLVideoElement>(null);
  const [url, setUrl] = useState<{ id: string; address: string } | null>(null);
  const [failed, setFailed] = useState(false);
  // Whether the recording has the camera's sound (seen once it plays: an AAC track the browser decodes).
  const [sound, setSound] = useState(false);
  useEffect(() => setSound(false), [current?.id]);
  const seen = useRef(-1);
  const { waiting } = play;
  useEffect(() => {
    if (!current || !access.recording) {
      waiting(key, false);
      return undefined;
    }
    let stopped = false;
    setFailed(false);
    waiting(key, true);
    recordingUrl(access, current).then(address => { if (!stopped) setUrl({ id: current.id, address }); })
      .catch(() => { if (!stopped) { setFailed(true); waiting(key, false); } });
    return () => { stopped = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current?.id, key]);
  useEffect(() => () => waiting(key, false), [key, waiting]);
  // Near its end: the next piece is read ahead (no wait between them).
  const upcoming = lens && current && current.at + current.seconds - play.at < 10
    ? lens.recordings.find(entry => entry.at >= current.at + current.seconds - 2 && entry.id !== current.id) : undefined;
  useEffect(() => { if (upcoming && access.recording) void recordingUrl(access, upcoming).catch(() => undefined); },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [upcoming?.id]);
  // Kept with the clock: moved when it drifted (or at a jump), its speed and pause as the clock's.
  useEffect(() => {
    const element = ref.current;
    if (!element || !current || url?.id !== current.id || element.readyState < 1) return;
    const wanted = play.clock.current - current.at;
    const jump = seen.current !== play.seq;
    seen.current = play.seq;
    if (Math.abs(element.currentTime - wanted) > (jump ? 0.3 : 1.5)) element.currentTime = Math.max(0, wanted);
    if (element.playbackRate !== play.rate) element.playbackRate = play.rate;
    if (play.playing && element.paused) void element.play().catch(() => undefined);
    if (!play.playing && !element.paused) element.pause();
    if (element.muted === play.heard) element.muted = !play.heard;
  });
  const storage = play.storage;
  const fromStorage = !current && lens && play.lenses[0]?.key === key && storage && access.replay
    && play.at >= storage.from && play.at < storage.until;
  const start = Math.floor(play.clock.current);
  const replaySource = useMemo(() => (fromStorage ? (signal: AbortSignal) => access.replay!(start, signal) : undefined),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [fromStorage, play.seq]);
  if (fromStorage && replaySource) {
    return <LiveVideo item={item} access={access} t={t} onFail={() => undefined} source={replaySource}
      badge={t('play.badge', { time: clockTime(play.at) })} />;
  }
  const rotation = Number(item.state.rotation ?? 0) || 0;
  const mirror = item.state.mirror === true;
  return (
    <Box data-testid="playback-video" data-recording={current?.id ?? ''} sx={{ position: 'relative', width: '100%',
      aspectRatio: '16 / 9', borderRadius: 1, overflow: 'hidden', bgcolor: 'grey.900' }}>
      {current && url?.id === current.id && (
        <Box component="video" ref={ref} src={url.address} muted playsInline data-testid="playback-video-element"
          onLoadedMetadata={() => {
            const element = ref.current;
            if (!element) return;
            element.currentTime = Math.max(0, play.clock.current - current.at);
            element.playbackRate = play.rate;
            if (play.playing) void element.play().catch(() => undefined);
          }}
          onTimeUpdate={() => {
            const element = ref.current as (HTMLVideoElement & { audioTracks?: { length: number }; mozHasAudio?: boolean;
              webkitAudioDecodedByteCount?: number }) | null;
            if (element && !sound && ((element.audioTracks?.length ?? 0) > 0 || element.mozHasAudio
              || (element.webkitAudioDecodedByteCount ?? 0) > 0)) setSound(true);
          }}
          onWaiting={() => waiting(key, true)} onPlaying={() => waiting(key, false)} onSeeked={() => waiting(key, false)}
          onCanPlay={() => waiting(key, false)} onError={() => { setFailed(true); waiting(key, false); }}
          sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain',
            transform: `rotate(${rotation}deg) scaleX(${mirror ? -1 : 1})` }} />
      )}
      {(!current || failed || url?.id !== current.id) && (
        <Stack data-testid={current && !failed ? 'playback-loading' : 'playback-empty'} alignItems="center"
          justifyContent="center" gap={1} sx={{ position: 'absolute', inset: 0, color: 'grey.400', textAlign: 'center', px: 2 }}>
          {(!current || failed) && <VideocamOff fontSize="large" />}
          <Typography variant="body2">{t(current && !failed ? 'play.loading' : 'play.noRecording')}</Typography>
        </Stack>
      )}
      <Chip size="small" color="info" label={t('play.badge', { time: clockTime(play.at) })}
        sx={{ position: 'absolute', left: 8, top: 8 }} />
      {sound && current && url?.id === current.id && (
        <Tooltip title={play.heard ? t('camera.soundOff') : t('camera.soundOn')}>
          <IconButton size="small" data-testid="playback-sound" data-on={play.heard ? 'true' : 'false'}
            aria-label={play.heard ? t('camera.soundOff') : t('camera.soundOn')}
            onClick={() => {
              if (ref.current) ref.current.muted = play.heard;
              play.setHeard(!play.heard);
            }}
            sx={{ position: 'absolute', right: 8, bottom: 8, color: 'common.white', bgcolor: 'rgba(0,0,0,0.5)',
              '&:hover': { bgcolor: 'rgba(0,0,0,0.7)' } }}>
            {play.heard ? <VolumeUp fontSize="small" /> : <VolumeOff fontSize="small" />}
          </IconButton>
        </Tooltip>
      )}
    </Box>
  );
}

// ---- the timeline and its buttons -------------------------------------------------------------------------------

const SPANS = [86400, 21600, 3600, 600];
const RATES = [0.5, 1, 2, 4, 8];
const STEPS: Record<number, number> = { 86400: 10800, 21600: 3600, 3600: 600, 600: 60 };
const KIND_COLOR = { manual: 'primary.main', event: 'warning.main', continuous: 'grey.500' } as const;
const STRIPES = 'repeating-linear-gradient(135deg, rgba(2,136,209,.9) 0 4px, rgba(2,136,209,.25) 4px 8px)';

/** Recordings of the same kind that follow one another (a continuous recording's pieces) as one bar each. */
function runs(entries: CameraRecording[], from: number, until: number) {
  const bars: { at: number; end: number; kind: 'manual' | 'event' | 'continuous' }[] = [];
  for (const entry of [...entries].sort((a, b) => a.at - b.at)) {
    const end = entry.at + entry.seconds;
    if (end < from || entry.at > until) continue;
    const kind = entry.kind ?? 'manual';
    const last = bars.filter(bar => bar.kind === kind).pop();
    if (last && entry.at <= last.end + 2) last.end = Math.max(last.end, end);
    else bars.push({ at: entry.at, end, kind });
  }
  return bars;
}

/** The starts of the events and of the recordings by hand (each lens's, the same moment once). */
function eventStarts(lenses: LensRecordings[]) {
  const starts = lenses.flatMap(lens => lens.recordings.filter(clipOf).map(entry => entry.at)).sort((a, b) => a - b);
  return starts.filter((value, index) => index === 0 || value - starts[index - 1] > GROUP_SECONDS);
}

function localStep(from: number, step: number) {
  const offset = -new Date(from * 1000).getTimezoneOffset() * 60;
  return Math.ceil((from + offset) / step) * step - offset;
}

/** Under the pictures: where the recordings are (zoomable, dragged or clicked to play from there), and the buttons. */
export function PlaybackBar() {
  const t = useMessages(capabilityMessages);
  const play = usePlayback();
  const [span, setSpan] = useState(21600);
  const [end, setEnd] = useState<number | null>(null);
  const [now, setNow] = useState(nowSeconds);
  const [hover, setHover] = useState<number | null>(null);
  const [rates, setRates] = useState<HTMLElement | null>(null);
  const dragging = useRef(false);
  const line = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(nowSeconds()), 5000);
    return () => window.clearInterval(timer);
  }, []);
  const mode = play?.mode;
  const at = play?.at ?? 0;
  // The window follows the moment played (live: it ends now).
  useEffect(() => {
    if (mode === 'live') setEnd(null);
  }, [mode]);
  const until = Math.min(now, end ?? now);
  const from = until - span;
  useEffect(() => {
    if (mode === 'play' && !dragging.current && (at < from || at > until)) setEnd(Math.min(nowSeconds(), at + span / 2));
  }, [mode, at, from, until, span]);
  if (!play) return null;
  const all = play.lenses.flatMap(lens => lens.recordings);
  const bars = runs(all, from, until);
  const starts = eventStarts(play.lenses);
  const marks = starts.filter(value => value >= from && value <= until);
  const position = (moment: number) => `${((moment - from) / span) * 100}%`;
  const momentAt = (clientX: number) => {
    const box = line.current!.getBoundingClientRect();
    return from + Math.max(0, Math.min(1, (clientX - box.left) / box.width)) * span;
  };
  const storage = play.storage && play.lenses[0]?.access.replay ? play.storage : null;
  const held = storage && storage.until > from && storage.from < until
    ? { at: Math.max(from, storage.from), end: Math.min(until, storage.until) } : null;
  const step = STEPS[span];
  const ticks: number[] = [];
  for (let tick = localStep(from, step); tick <= until; tick += step) ticks.push(tick);
  const hours = (moment: number) => new Date(moment * 1000).toLocaleTimeString(uiLocale(), { hour: '2-digit', minute: '2-digit' });
  const playing = play.mode === 'play';
  const moment = playing ? at : now;
  // What the buttons keep or download: each lens's recording shown now (a clip over a continuous piece).
  const shown = playing ? play.lenses.map(lens => ({ lens, entry: coverOf(lens.recordings, at, true) }))
    .filter((pair): pair is { lens: LensRecordings; entry: CameraRecording } => pair.entry !== null) : [];
  const kept = shown.length > 0 && shown.every(pair => pair.entry.keep);
  const keepable = shown.filter(pair => pair.lens.access.keepRecording);
  const prev = [...starts].reverse().find(value => value < (playing ? at - 2 : now));
  const next = playing ? starts.find(value => value > at + 1) : undefined;
  const button = (testid: string, label: CapabilityMessageKey, icon: ReactNode, onClick: () => void, disabled = false) => (
    <Tooltip title={t(label)}>
      <span>
        <IconButton size="small" data-testid={testid} aria-label={t(label)} disabled={disabled} onClick={onClick}>{icon}</IconButton>
      </span>
    </Tooltip>
  );
  const rateText = (rate: number) => (rate === 0.5 ? '½×' : `${rate}×`);
  return (
    <Stack gap={0.75} data-testid="playback-bar" data-mode={play.mode}>
      <Stack direction="row" alignItems="center" gap={0.5} flexWrap="wrap" useFlexGap>
        {button('playback-prev', 'play.prevEvent', <SkipPrevious />, () => prev !== undefined && play.seek(prev), prev === undefined)}
        {button('playback-back10', 'play.back10', <Replay10 />, () => play.seek((playing ? play.clock.current : nowSeconds()) - 10, play.playing || !playing))}
        {playing && button('playback-toggle', play.playing ? 'play.pause' : 'play.play', play.playing ? <Pause /> : <PlayArrow />,
          () => play.setPlaying(!play.playing))}
        {button('playback-forward10', 'play.forward10', <Forward10 />, () => play.seek(play.clock.current + 10, play.playing), !playing)}
        {button('playback-next', 'play.nextEvent', <SkipNext />, () => next !== undefined && play.seek(next), next === undefined)}
        <Tooltip title={t('play.speed')}>
          <Chip size="small" variant="outlined" data-testid="playback-speed" label={rateText(play.rate)}
            onClick={event => setRates(event.currentTarget)} />
        </Tooltip>
        <Menu anchorEl={rates} open={!!rates} onClose={() => setRates(null)}>
          {RATES.map(rate => (
            <MenuItem key={rate} selected={rate === play.rate} data-testid={`playback-rate-${rate}`}
              onClick={() => { play.setRate(rate); setRates(null); }}>{rateText(rate)}</MenuItem>
          ))}
        </Menu>
        <Typography variant="body2" data-testid="playback-time" sx={{ ml: 1, fontVariantNumeric: 'tabular-nums' }}>
          {playing ? `${new Date(at * 1000).toLocaleDateString(uiLocale(), { month: 'short', day: 'numeric' })} ${clockTime(at)}`
            : t('camera.liveVideo')}
        </Typography>
        <Box sx={{ flex: 1 }} />
        {keepable.length > 0 && button('playback-keep', kept ? 'play.unkeepShown' : 'play.keepShown',
          kept ? <Bookmark color="primary" /> : <BookmarkBorder />, () => {
            void Promise.all(keepable.map(pair => pair.lens.access.keepRecording!(pair.entry.id, !kept, pair.entry.copy_target)))
              .then(play.refresh);
          }, play.disabled)}
        {shown.length > 0 && button('playback-download', 'play.downloadShown', <Download />, () => {
          for (const pair of shown) {
            void recordingUrl(pair.lens.access, pair.entry).then(address => {
              const link = document.createElement('a');
              link.href = address;
              link.download = `camera-${pair.lens.channel}-${pair.entry.id}.mp4`;
              link.click();
            });
          }
        })}
        {playing && (
          <Button size="small" variant="contained" color="error" data-testid="playback-live" onClick={play.live}>
            {t('play.backToLive')}
          </Button>
        )}
      </Stack>
      <Box>
        <Box ref={line} role="slider" tabIndex={0} aria-label={t('play.timeline')} aria-valuemin={from} aria-valuemax={until}
          aria-valuenow={moment} aria-valuetext={clockTime(moment)} data-testid="playback-timeline"
          data-from={Math.round(from)} data-until={Math.round(until)}
          onPointerDown={event => {
            event.currentTarget.setPointerCapture(event.pointerId);
            dragging.current = true;
            play.seek(momentAt(event.clientX), false);
          }}
          onPointerMove={event => {
            const value = momentAt(event.clientX);
            setHover(value);
            if (dragging.current) play.seek(value, false);
          }}
          onPointerUp={event => {
            if (!dragging.current) return;
            dragging.current = false;
            play.seek(momentAt(event.clientX), true);
          }}
          onPointerLeave={() => setHover(null)}
          onKeyDown={event => {
            if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
              event.preventDefault();
              play.seek(moment + (event.key === 'ArrowLeft' ? -1 : 1) * (span / 60), play.playing || !playing);
            }
          }}
          sx={{ position: 'relative', height: 44, borderRadius: 1, bgcolor: 'action.hover', cursor: 'pointer', overflow: 'hidden',
            touchAction: 'none', userSelect: 'none', outline: 'none', '&:focus-visible': { boxShadow: 2 } }}>
          {held && (
            <Box data-testid="playback-storage" sx={{ position: 'absolute', bottom: 2, height: 5, borderRadius: 0.5,
              background: STRIPES, left: position(held.at), width: `${((held.end - held.at) / span) * 100}%` }} />
          )}
          {bars.map(bar => (
            <Box key={`${bar.kind}/${bar.at}`} data-testid="playback-segment" data-kind={bar.kind}
              sx={{ position: 'absolute', top: bar.kind === 'continuous' ? 24 : 8, height: bar.kind === 'continuous' ? 10 : 12,
                left: position(Math.max(from, bar.at)), width: `max(3px, ${((Math.min(until, bar.end) - Math.max(from, bar.at)) / span) * 100}%)`,
                bgcolor: KIND_COLOR[bar.kind], borderRadius: 0.5, opacity: 0.9 }} />
          ))}
          {marks.map(value => (
            <Box key={value} data-testid="playback-marker" sx={{ position: 'absolute', top: 0, width: 2, height: 6,
              bgcolor: 'warning.dark', left: position(value) }} />
          ))}
          {play.events.filter(item => item.at >= from && item.at <= until).map(item => (
            <Box key={item.id} data-testid="playback-event" title={`${clockTime(item.at)} · ${eventName(t, item.event)}`}
              sx={{ position: 'absolute', bottom: 0, width: 2, height: 6, bgcolor: 'error.main', left: position(item.at) }} />
          ))}
          {hover !== null && (
            <Box sx={{ position: 'absolute', top: 0, bottom: 0, width: '1px', bgcolor: 'text.secondary', opacity: 0.5,
              left: position(hover), pointerEvents: 'none' }} />
          )}
          <Box data-testid="playback-playhead" sx={{ position: 'absolute', top: 0, bottom: 0, width: 2,
            bgcolor: playing ? 'info.main' : 'error.main', left: `calc(${position(Math.min(until, moment))} - 1px)`, pointerEvents: 'none' }} />
          {hover !== null && (
            <Typography variant="caption" sx={{ position: 'absolute', top: 0, px: 0.5, borderRadius: 0.5, bgcolor: 'background.paper',
              left: position(hover), transform: (hover - from) / span > 0.85 ? 'translateX(-100%)' : 'none', pointerEvents: 'none',
              fontVariantNumeric: 'tabular-nums' }}>
              {clockTime(hover)}
            </Typography>
          )}
        </Box>
        <Box sx={{ position: 'relative', height: 18, color: 'text.secondary', typography: 'caption' }}>
          {ticks.map(tick => (
            <Box key={tick} component="span" sx={{ position: 'absolute', left: position(tick), transform: 'translateX(-50%)',
              whiteSpace: 'nowrap', display: (tick - from) / span < 0.03 || (tick - from) / span > 0.97 ? 'none' : undefined }}>
              {hours(tick)}
            </Box>
          ))}
        </Box>
      </Box>
      <Stack direction="row" alignItems="center" gap={0.5} flexWrap="wrap" useFlexGap>
        {button('playback-earlier', 'play.earlier', <ChevronLeft />, () => setEnd(until - span * 0.8))}
        <Typography variant="caption" color="text.secondary" data-testid="playback-day">
          {new Date(from * 1000).toLocaleDateString(uiLocale(), { month: 'short', day: 'numeric', weekday: 'short' })}
          {new Date(from * 1000).toDateString() !== new Date(until * 1000).toDateString()
            && ` – ${new Date(until * 1000).toLocaleDateString(uiLocale(), { month: 'short', day: 'numeric', weekday: 'short' })}`}
        </Typography>
        {button('playback-later', 'play.later', <ChevronRight />, () => setEnd(Math.min(nowSeconds(), until + span * 0.8)),
          until >= now - 1)}
        <Stack direction="row" gap={0.5} aria-label={t('play.zoom')} sx={{ ml: 1 }}>
          {SPANS.map(value => (
            <Chip key={value} size="small" data-testid={`playback-zoom-${value}`}
              label={value >= 3600 ? t('play.hours', { n: value / 3600 }) : t('play.minutes', { n: value / 60 })}
              color={span === value ? 'primary' : 'default'} variant={span === value ? 'filled' : 'outlined'}
              onClick={() => { setSpan(value); if (playing) setEnd(Math.min(nowSeconds(), at + value / 2)); }} />
          ))}
        </Stack>
        <Box sx={{ flex: 1 }} />
        <Stack direction="row" gap={1.5} sx={{ typography: 'caption', color: 'text.secondary' }}>
          {(['continuous', 'event', 'manual'] as const).map(kind => (
            <Stack key={kind} direction="row" alignItems="center" gap={0.5}>
              <Box sx={{ width: 10, height: 8, borderRadius: 0.5, bgcolor: KIND_COLOR[kind] }} />
              {t(`play.legend.${kind}` as CapabilityMessageKey)}
            </Stack>
          ))}
          {storage && (
            <Stack direction="row" alignItems="center" gap={0.5}>
              <Box sx={{ width: 10, height: 8, borderRadius: 0.5, background: STRIPES }} />
              {t('play.legend.storage')}
            </Stack>
          )}
        </Stack>
      </Stack>
      {storage && (
        <Typography variant="caption" color="text.secondary" data-testid="camera-storage-note">
          {t('camera.storageNote', { from: new Date(storage.from * 1000).toLocaleString(uiLocale()) })}
        </Typography>
      )}
    </Stack>
  );
}

// ---- an event's picture and its recording -----------------------------------------------------------------------

/** How long before its picture an event's recording is played from: the moment that set it off is seen. */
const PICTURE_LEAD = 3;
/** A clip starting at most this many seconds after an event picture's moment is still its recording. */
const PICTURE_LATE = 10;

/** Where an event picture's recording plays from (any lens: the picture's own first), or null without one. */
function playFrom(lenses: LensRecordings[], lens: LensRecordings, at: number): number | null {
  for (const each of [lens, ...lenses.filter(other => other.key !== lens.key)]) {
    const before = coverOf(each.recordings, at - PICTURE_LEAD, true);
    if (before) return at - PICTURE_LEAD;
    const after = coverOf(each.recordings, at, true);
    if (after) return Math.max(after.at, at - PICTURE_LEAD);
    // A clip that starts a little after the picture's moment (its first keyframe came later).
    const soon = each.recordings.find(entry => clipOf(entry) && entry.at > at && entry.at - at < PICTURE_LATE);
    if (soon) return soon.at;
  }
  return null;
}

// ---- the list of events -----------------------------------------------------------------------------------------

/** The same event on more lenses (their clips start together) is one card. */
interface EventGroup { id: string; at: number; seconds: number; kind: 'manual' | 'event' | 'picture'; events: string[];
  items: { lens: LensRecordings; entry: CameraRecording }[];
  /** kind "picture": an event with its picture only (no recording of it: recording was off). */
  picture?: { lens: LensRecordings; entry: CameraEventPicture } }

/** Clips of the lenses this close are one event (each lens starts its clip at its own keyframe). */
const GROUP_SECONDS = 10;

function groupsOf(lenses: LensRecordings[], pictures: { lens: LensRecordings; entry: CameraEventPicture }[] = []): EventGroup[] {
  const clips = lenses.flatMap(lens => lens.recordings.filter(clipOf).map(entry => ({ lens, entry })))
    .sort((a, b) => b.entry.at - a.entry.at);
  const groups: EventGroup[] = [];
  for (const clip of clips) {
    const kind = (clip.entry.kind ?? 'manual') as 'manual' | 'event';
    const events = (clip.entry.event ?? '').split(',').filter(Boolean);
    const same = groups.find(group => group.kind === kind && Math.abs(group.at - clip.entry.at) <= GROUP_SECONDS
      && !group.items.some(item => item.lens.key === clip.lens.key));
    if (same) {
      same.items.push(clip);
      same.at = Math.min(same.at, clip.entry.at);
      same.seconds = Math.max(same.seconds, clip.entry.seconds);
      for (const event of events) if (!same.events.includes(event)) same.events.push(event);
    } else {
      groups.push({ id: `${clip.lens.key}|${clip.entry.id}`, at: clip.entry.at, seconds: clip.entry.seconds, kind, events, items: [clip] });
    }
  }
  for (const group of groups) group.items.sort((a, b) => a.lens.channel - b.lens.channel);
  // The events with a picture only (no clip of them): their picture is their card.
  for (const picture of pictures) {
    if (playFrom(lenses, picture.lens, picture.entry.at) !== null) continue;
    groups.push({ id: `picture|${picture.lens.key}|${picture.entry.id}`, at: picture.entry.at, seconds: 0, kind: 'picture',
      events: picture.entry.event ? [picture.entry.event] : [], items: [], picture });
  }
  return groups.sort((a, b) => b.at - a.at);
}

/** What was seen of a camera's events: all before a moment, and the ones opened one by one since. */
function useSeen(camera: string) {
  const name = `george-home.camera-seen.${camera}`;
  const read = () => {
    try {
      const value = JSON.parse(localStorage.getItem(name) ?? '') as { before?: number; ids?: string[] };
      return { before: Number(value.before) || 0, ids: Array.isArray(value.ids) ? value.ids : [] };
    } catch {
      return { before: 0, ids: [] as string[] };
    }
  };
  const [seen, setSeen] = useState(read);
  const save = (value: { before: number; ids: string[] }) => {
    setSeen(value);
    try { localStorage.setItem(name, JSON.stringify(value)); } catch { /* private mode: for this visit only */ }
  };
  return {
    isNew: (group: EventGroup) => group.at > seen.before && !seen.ids.includes(group.id),
    open: (group: EventGroup) => { if (!seen.ids.includes(group.id)) save({ ...seen, ids: [...seen.ids, group.id].slice(-300) }); },
    all: () => save({ before: nowSeconds(), ids: [] }),
  };
}

const thumbs = new Map<string, Promise<string | null>>();

function useThumb(access: CameraAccess, id: string) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!access.recordingThumb) return undefined;
    const name = `${access.key ?? ''}|${id}`;
    let found = thumbs.get(name);
    if (!found) {
      found = access.recordingThumb(id).then(blob => URL.createObjectURL(blob)).catch(() => null);
      thumbs.set(name, found);
    }
    let stopped = false;
    void found.then(value => { if (!stopped) setUrl(value); });
    return () => { stopped = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [access.key, id]);
  return url;
}

type EventFilter = 'all' | 'unseen' | 'kept' | 'manual' | `event:${string}`;

/** The camera's events and recordings by hand, newest first, a small picture each: one click plays it above. */
export function EventList({ valueLabels }: { valueLabels?: Record<string, string> }) {
  const t = useMessages(capabilityMessages);
  const play = usePlayback();
  const [filter, setFilter] = useState<EventFilter>('all');
  const [count, setCount] = useState(24);
  const [deleting, setDeleting] = useState<EventGroup | null>(null);
  const [opened, setOpened] = useState<EventGroup | null>(null);  // a picture-only event, shown big
  const seen = useSeen(play?.lenses[0]?.key ?? '');
  if (!play) return null;
  const groups = groupsOf(play.lenses, play.pictures);
  const names = [...new Set(groups.flatMap(group => group.events))];
  const name = (event: string) => valueLabels?.[event] ?? eventName(t, event);
  const labelOf = (group: EventGroup) => (group.kind !== 'manual' && group.events.length
    ? group.events.map(name).join(', ') : t(`camera.kind.${group.kind}` as CapabilityMessageKey));
  const shown = groups.filter(group => filter === 'all' || (filter === 'unseen' ? seen.isNew(group)
    : filter === 'kept' ? group.items.length > 0 && group.items.every(item => item.entry.keep) : filter === 'manual' ? group.kind === 'manual'
      : group.events.includes(filter.slice(6))));
  const dayOf = (at: number) => {
    const day = new Date(at * 1000).toDateString();
    if (day === new Date().toDateString()) return t('events.today');
    if (day === new Date(Date.now() - 86400000).toDateString()) return t('events.yesterday');
    return new Date(at * 1000).toLocaleDateString(uiLocale(), { month: 'long', day: 'numeric', weekday: 'long' });
  };
  const chip = (value: EventFilter, label: string) => (
    <Chip key={value} size="small" label={label} data-testid={`events-filter-${value.replace(':', '-')}`}
      color={filter === value ? 'primary' : 'default'} variant={filter === value ? 'filled' : 'outlined'}
      onClick={() => { setFilter(value); setCount(24); }} />
  );
  const several = play.lenses.length > 1;
  const days: { day: string; items: EventGroup[] }[] = [];
  for (const group of shown.slice(0, count)) {
    const day = dayOf(group.at);
    if (days[days.length - 1]?.day !== day) days.push({ day, items: [] });
    days[days.length - 1].items.push(group);
  }
  const unseen = groups.filter(seen.isNew).length;
  return (
    <Stack gap={1.5} data-testid="camera-event-list">
      <Stack direction="row" gap={0.5} flexWrap="wrap" useFlexGap alignItems="center">
        {chip('all', t('camera.filter.all'))}
        {names.map(event => chip(`event:${event}`, name(event)))}
        {groups.some(group => group.kind === 'manual') && chip('manual', t('camera.filter.manual'))}
        {chip('kept', t('camera.filter.kept'))}
        {chip('unseen', unseen ? `${t('events.unseen')} (${unseen})` : t('events.unseen'))}
        <Box sx={{ flex: 1 }} />
        {unseen > 0 && <Button size="small" data-testid="events-mark-seen" onClick={seen.all}>{t('events.markSeen')}</Button>}
      </Stack>
      {shown.length === 0 && <Typography variant="body2" color="text.secondary">{t('events.none')}</Typography>}
      {days.map(({ day, items }) => (
        <Stack key={day} gap={1}>
          <Typography variant="overline" color="text.secondary">{day}</Typography>
          <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fill, minmax(168px, 1fr))' }}>
            {items.map(group => {
              if (group.picture) {
                return <PictureCard key={group.id} group={group} label={labelOf(group)} isNew={seen.isNew(group)}
                  lens={several ? group.picture.lens.title : null} onOpen={() => { seen.open(group); setOpened(group); }} t={t} />;
              }
              const active = play.mode === 'play' && play.at >= group.at && play.at < group.at + group.seconds;
              const keep = group.items.every(item => item.entry.keep);
              const keepable = group.items.filter(item => item.lens.access.keepRecording);
              const deletable = group.items.filter(item => item.lens.access.deleteRecording);
              return (
                <EventCard key={group.id} group={group} label={labelOf(group)} active={active} isNew={seen.isNew(group)}
                  lenses={several ? (group.items.length === play.lenses.length ? t('events.lenses', { n: group.items.length })
                    : group.items.map(item => item.lens.title).join(', ')) : null}
                  keep={keep} onOpen={() => { seen.open(group); play.seek(group.at); }}
                  onKeep={keepable.length && !play.disabled ? () => {
                    void Promise.all(keepable.map(item => item.lens.access.keepRecording!(item.entry.id, !keep, item.entry.copy_target)))
                      .then(play.refresh);
                  } : undefined}
                  onDelete={deletable.length && !play.disabled ? () => setDeleting(group) : undefined} t={t} />
              );
            })}
          </Box>
        </Stack>
      ))}
      {shown.length > count && (
        <Button size="small" data-testid="events-more" onClick={() => setCount(value => value + 24)} sx={{ alignSelf: 'center' }}>
          {t('events.more')} ({shown.length - count})
        </Button>
      )}
      <Dialog open={opened !== null} onClose={() => setOpened(null)} maxWidth="md" fullWidth>
        {opened?.picture && (
          <>
            <DialogContent>
              <Typography variant="subtitle1" sx={{ mb: 1 }}>
                {labelOf(opened)} · {new Date(opened.at * 1000).toLocaleString(uiLocale())} · {t('events.pictureOnly')}
              </Typography>
              <EventLarge camera={opened.picture.lens.access} entry={opened.picture.entry} />
            </DialogContent>
            <DialogActions><Button onClick={() => setOpened(null)}>{t('camera.close')}</Button></DialogActions>
          </>
        )}
      </Dialog>
      <Dialog open={deleting !== null} onClose={() => setDeleting(null)} maxWidth="xs" fullWidth>
        <DialogContent>
          <Typography>{deleting && t('events.deleteConfirm', { what: `${labelOf(deleting)} · ${new Date(deleting.at * 1000).toLocaleString(uiLocale())}` })}</Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleting(null)}>{t('confirmNo')}</Button>
          <Button color="error" variant="contained" data-testid="events-delete-yes" onClick={() => {
            const group = deleting!;
            setDeleting(null);
            void Promise.all(group.items.filter(item => item.lens.access.deleteRecording)
              .map(item => item.lens.access.deleteRecording!(item.entry.id, item.entry.copy_target))).then(play.refresh);
          }}>{t('camera.deleteRecording')}</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}

/** An event with its picture only (no recording of it): the picture opens big. */
function PictureCard({ group, label, isNew, lens, onOpen, t }: { group: EventGroup; label: string; isNew: boolean;
  lens: string | null; onOpen: () => void; t: T }) {
  const url = useEventPicture(group.picture!.lens.access, group.picture!.entry.id);
  const time = new Date(group.at * 1000).toLocaleTimeString(uiLocale(), { hour: '2-digit', minute: '2-digit' });
  return (
    <Stack data-testid="camera-event-card" data-kind="picture" data-new={isNew ? 'true' : 'false'} data-at={Math.round(group.at)}
      sx={{ borderRadius: 1, overflow: 'hidden', border: 2, borderColor: 'transparent', bgcolor: 'action.hover' }}>
      <Box component="button" type="button" onClick={onOpen} aria-label={`${label} · ${time} · ${t('events.pictureOnly')}`}
        sx={{ all: 'unset', cursor: 'pointer', position: 'relative', aspectRatio: '16 / 9', bgcolor: 'grey.900',
          '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main' } }}>
        {url && <Box component="img" src={url} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />}
        {isNew && (
          <Box aria-label={t('events.new')} sx={{ position: 'absolute', left: 6, top: 6, width: 10, height: 10, borderRadius: '50%',
            bgcolor: 'error.main', boxShadow: '0 0 0 2px rgba(0,0,0,.4)' }} />
        )}
        <Stack direction="row" alignItems="center" gap={0.25} sx={{ position: 'absolute', right: 4, bottom: 4, px: 0.5,
          borderRadius: 0.5, bgcolor: 'rgba(0,0,0,.65)', color: 'common.white' }}>
          <PhotoCamera sx={{ fontSize: 14 }} />
          <Typography variant="caption">{t('events.pictureOnly')}</Typography>
        </Stack>
      </Box>
      <Stack direction="row" alignItems="center" gap={0.5} sx={{ px: 1, py: 0.5 }}>
        <Box sx={{ width: 4, alignSelf: 'stretch', borderRadius: 1, bgcolor: 'grey.500' }} />
        <Stack sx={{ minWidth: 0, flex: 1 }}>
          <Typography variant="body2" fontWeight={600} noWrap title={label}>{label}</Typography>
          <Typography variant="caption" color="text.secondary" noWrap>{time}{lens ? ` · ${lens}` : ''}</Typography>
        </Stack>
      </Stack>
    </Stack>
  );
}

function EventCard({ group, label, active, isNew, lenses, keep, onOpen, onKeep, onDelete, t }: { group: EventGroup;
  label: string; active: boolean; isNew: boolean; lenses: string | null; keep: boolean; onOpen: () => void;
  onKeep?: () => void; onDelete?: () => void; t: T }) {
  const first = group.items[0];
  const copy = group.items.find(item => item.entry.copy)?.entry.copy;
  const mirrored = group.items.find(item => item.entry.mirrored)?.entry.mirrored;
  const thumb = useThumb(first.lens.access, first.entry.id);
  const time = new Date(group.at * 1000).toLocaleTimeString(uiLocale(), { hour: '2-digit', minute: '2-digit' });
  return (
    <Stack data-testid="camera-event-card" data-kind={group.kind} data-new={isNew ? 'true' : 'false'}
      data-active={active ? 'true' : 'false'} data-at={Math.round(group.at)}
      sx={{ borderRadius: 1, overflow: 'hidden', border: 2, borderColor: active ? 'info.main' : 'transparent',
        bgcolor: 'action.hover' }}>
      <Box component="button" type="button" onClick={onOpen} aria-label={`${label} · ${time}`}
        sx={{ all: 'unset', cursor: 'pointer', position: 'relative', aspectRatio: '16 / 9', bgcolor: 'grey.900',
          '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main' } }}>
        {thumb && <Box component="img" src={thumb} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />}
        {!thumb && <Stack alignItems="center" justifyContent="center" sx={{ position: 'absolute', inset: 0, color: 'grey.600' }}><PlayArrow /></Stack>}
        {isNew && (
          <Box aria-label={t('events.new')} sx={{ position: 'absolute', left: 6, top: 6, width: 10, height: 10, borderRadius: '50%',
            bgcolor: 'error.main', boxShadow: '0 0 0 2px rgba(0,0,0,.4)' }} />
        )}
        <Typography variant="caption" sx={{ position: 'absolute', right: 4, bottom: 4, px: 0.5, borderRadius: 0.5,
          bgcolor: 'rgba(0,0,0,.65)', color: 'common.white', fontVariantNumeric: 'tabular-nums' }}>
          {group.seconds >= 60 ? `${Math.floor(group.seconds / 60)}:${String(Math.round(group.seconds % 60)).padStart(2, '0')}`
            : `0:${String(Math.round(group.seconds)).padStart(2, '0')}`}
        </Typography>
      </Box>
      <Stack direction="row" alignItems="center" gap={0.5} sx={{ px: 1, py: 0.5 }}>
        <Box sx={{ width: 4, alignSelf: 'stretch', borderRadius: 1, bgcolor: KIND_COLOR[group.kind as 'manual' | 'event'] }} />
        <Stack sx={{ minWidth: 0, flex: 1 }}>
          <Typography variant="body2" fontWeight={600} noWrap title={label}>{label}</Typography>
          <Typography variant="caption" color="text.secondary" noWrap>{time}{lenses ? ` · ${lenses}` : ''}</Typography>
          {copy && (
            <Tooltip title={t('camera.copyNote')}>
              <Typography variant="caption" color="warning.main" noWrap data-testid="camera-recording-copy">{t('camera.copy', { name: copy })}</Typography>
            </Tooltip>
          )}
        </Stack>
        {mirrored && (
          <Tooltip title={t('camera.mirrored', { name: mirrored })}>
            <CloudDone fontSize="small" color="success" data-testid="camera-recording-mirrored" aria-label={t('camera.mirrored', { name: mirrored })} />
          </Tooltip>
        )}
        {onKeep ? (
          <Tooltip title={t(keep ? 'camera.unkeep' : 'camera.keep')}>
            <IconButton size="small" data-testid="camera-event-card-keep" aria-pressed={keep ? 'true' : 'false'}
              aria-label={t(keep ? 'camera.unkeep' : 'camera.keep')} onClick={onKeep}>
              {keep ? <Bookmark fontSize="small" color="primary" /> : <BookmarkBorder fontSize="small" />}
            </IconButton>
          </Tooltip>
        ) : keep ? <Bookmark fontSize="small" color="primary" /> : null}
        {onDelete && (
          <Tooltip title={t('camera.deleteRecording')}>
            <IconButton size="small" data-testid="camera-event-card-delete" aria-label={t('camera.deleteRecording')} onClick={onDelete}>
              <Delete fontSize="small" />
            </IconButton>
          </Tooltip>
        )}
      </Stack>
    </Stack>
  );
}
