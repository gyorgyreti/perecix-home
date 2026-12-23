import { uiLocale } from '../i18n';
import type { CameraLayout } from '../types';
/**
 * A camera (the `camera` capability) and its pan, tilt and zoom (`ptz`). The picture is never in the device's state:
 * the platform gives `camera` (CameraAccess), bound to the device, and the view asks it for a picture while it is on
 * the screen: a tile every few seconds, the full view about once a second ("live"). Privacy mode and a switched-off
 * camera show no picture at all.
 */
import ArrowBack from '@mui/icons-material/ArrowBack';
import ArrowDownward from '@mui/icons-material/ArrowDownward';
import ArrowForward from '@mui/icons-material/ArrowForward';
import ArrowUpward from '@mui/icons-material/ArrowUpward';
import Close from '@mui/icons-material/Close';
import Fullscreen from '@mui/icons-material/Fullscreen';
import FullscreenExit from '@mui/icons-material/FullscreenExit';
import Home from '@mui/icons-material/Home';
import Pause from '@mui/icons-material/Pause';
import PhotoCamera from '@mui/icons-material/PhotoCamera';
import PlayArrow from '@mui/icons-material/PlayArrow';
import VisibilityOff from '@mui/icons-material/VisibilityOff';
import VideocamOff from '@mui/icons-material/VideocamOff';
import Cast from '@mui/icons-material/Cast';
import FiberManualRecord from '@mui/icons-material/FiberManualRecord';
import Mic from '@mui/icons-material/Mic';
import ZoomIn from '@mui/icons-material/ZoomIn';
import ZoomOut from '@mui/icons-material/ZoomOut';
import VolumeOff from '@mui/icons-material/VolumeOff';
import VolumeUp from '@mui/icons-material/VolumeUp';
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Menu, MenuItem, Stack,
  TextField, Tooltip, Typography } from '@mui/material';
import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { useMessages, type Translate } from '../i18n';
import type { CapabilityViewProps } from './capabilityViews';
import { capabilityMessages, type CapabilityMessageKey } from './messages';
import { property, writable, type CapabilityV1 } from './model';
import { PropertyControl } from './PropertyControl';
import { EventList, PlaybackBar, PlaybackVideo, usePlayback } from './playback';

type T = Translate<CapabilityMessageKey>;

/** One picture kept at a camera's event. */
export interface CameraEventPicture { id: string; at: number; event: string }

/** One recording kept on the camera's controller. */
export interface CameraRecording {
  id: string; at: number; seconds: number;
  /** By hand or an automation, at the camera's events, or a piece of the continuous recording. */
  kind?: 'manual' | 'event' | 'continuous';
  /** The events in an event clip (comma-separated). */
  event?: string | null;
  /** Kept for good: the limits never delete it. */
  keep?: boolean;
  /** A copy on another controller (its name) whose original is gone or out of reach; `copy_target` is its id. */
  copy?: string; copy_target?: string;
  /** Copied to another controller (its name). */
  mirrored?: string;
}

/** Where a camera's clips are copied to: "auto", "off" or a controller id; `active` is where they go now. */
export interface CameraMirror {
  setting: string; active: string | null;
  choices: { id: string; name: string; online: boolean }[];
}

/** A media player the camera's video can be sent to (Cast). */
export interface CameraPlayer { target: string; device_id: string; channel: number; name: string }

/** What the platform gives a camera's view: its picture now (a tile asks for one about its own width), the pictures
 * kept at its events; where it can, its live video, recordings, its speaker and the media players. */
export interface CameraAccess {
  /** Which camera (and lens) this is: the views open its live video again only when it changes (the object itself
   * is made anew at every state refresh). */
  key?: string;
  snapshot(width?: number): Promise<Blob>;
  events(): Promise<CameraEventPicture[]>;
  eventPicture(id: string): Promise<Blob>;
  /** The live video: fragmented MP4 as it comes (Media Source Extensions). */
  live?(signal: AbortSignal): Promise<Response>;
  recordings?(): Promise<CameraRecording[]>;
  /** `copy`: the controller a copy is on (a recording whose original is gone). */
  recording?(id: string, copy?: string): Promise<Blob>;
  /** A recording's address for a video to play as it comes (a copy on another controller is read whole instead). */
  recordingUrl?(id: string): string;
  /** A recording's small picture (its first frame), for the list of events. */
  recordingThumb?(id: string): Promise<Blob>;
  deleteRecording?(id: string, copy?: string): Promise<void>;
  keepRecording?(id: string, keep: boolean, copy?: string): Promise<void>;
  /** Where the camera's clips are copied to (another controller), and setting it. */
  mirror?(): Promise<CameraMirror>;
  setMirror?(setting: string): Promise<CameraMirror>;
  /** What the camera holds of its own recordings (its SD card, an NVR): the range, or null. */
  storage?(): Promise<{ from: number; until: number } | null>;
  /** The camera's own recording from a moment (Unix seconds), as fragmented MP4 like the live video. */
  replay?(start: number, signal: AbortSignal): Promise<Response>;
  /** Sound for its speaker: mu-law at 8 kHz, base64, in pieces of one session; `end` closes it. */
  talk?(session: string, data: string, end?: boolean): Promise<void>;
  players?(): CameraPlayer[];
  cast?(player: CameraPlayer): Promise<void>;
  /** A camera with more lenses (channels): each lens's own access (its picture, video and recordings). */
  lens?(channel: number): CameraAccess;
  /** A camera with more lenses: where their pictures are (the user's own over the admin's), and saving it (an admin
   * also for everyone). */
  lenses?: { home: CameraLayout | null; mine: CameraLayout | null; admin: boolean;
    save?(layout: CameraLayout | null, scope: 'mine' | 'home'): Promise<void> };
}

/** The access of a camera's lens on a channel (the device's own for a camera with one lens). */
export const lensAccess = (camera: CameraAccess | undefined, channel: number) => camera?.lens ? camera.lens(channel) : camera;

/** How often a picture is asked for, by size (milliseconds). */
const REFRESH = { small: 10000, medium: 5000, large: 5000, full: 1000 } as const;

const supportedOf = (item: CapabilityV1) => Array.isArray(item.options?.supported) ? item.options!.supported as string[] : [];

/** Whether the element is on the screen (and the page is shown): pictures are asked for only then. */
function useOnScreen(ref: React.RefObject<HTMLElement>) {
  const [seen, setSeen] = useState(true);
  const [shown, setShown] = useState(typeof document === 'undefined' || document.visibilityState !== 'hidden');
  useEffect(() => {
    const element = ref.current;
    const visibility = () => setShown(document.visibilityState !== 'hidden');
    document.addEventListener('visibilitychange', visibility);
    let observer: IntersectionObserver | undefined;
    if (element && typeof IntersectionObserver !== 'undefined') {
      observer = new IntersectionObserver(entries => setSeen(entries.some(entry => entry.isIntersecting)));
      observer.observe(element);
    }
    return () => { document.removeEventListener('visibilitychange', visibility); observer?.disconnect(); };
  }, [ref]);
  return seen && shown;
}

/** A picture asked for again and again while `active`: the previous one stays until the next has come. */
function usePicture(load: (() => Promise<Blob>) | undefined, every: number, active: boolean) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [at, setAt] = useState<number | null>(null);
  const loader = useRef(load);
  loader.current = load;
  const shown = useRef<string | null>(null);
  useEffect(() => () => { if (shown.current) URL.revokeObjectURL(shown.current); }, []);
  useEffect(() => {
    if (!active || !loader.current) return undefined;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const step = async () => {
      try {
        const blob = await loader.current!();
        if (stopped) return;
        const next = URL.createObjectURL(blob);
        if (shown.current) URL.revokeObjectURL(shown.current);
        shown.current = next;
        setUrl(next);
        setFailed(false);
        setAt(Date.now());
      } catch {
        if (!stopped) setFailed(true);
      }
      if (!stopped) timer = setTimeout(() => { void step(); }, every);
    };
    void step();
    return () => { stopped = true; clearTimeout(timer); };
  }, [active, every]);
  return { url, failed, at };
}

function Picture({ item, url, failed, blocked, t, testid, onClick }: {
  item: CapabilityV1; url: string | null; failed: boolean; blocked: 'off' | 'privacy' | 'none' | null; t: T; testid: string;
  onClick?: () => void;
}) {
  const rotation = Number(item.state.rotation ?? 0) || 0;
  const mirror = item.state.mirror === true;
  const sideways = rotation === 90 || rotation === 270;
  return (
    <Box data-testid={testid} onClick={onClick} sx={{ position: 'relative', width: '100%', aspectRatio: '16 / 9', borderRadius: 1,
      overflow: 'hidden', bgcolor: 'grey.900', cursor: onClick ? 'pointer' : undefined }}>
      {url && !blocked && (
        <Box component="img" src={url} alt="" data-testid={`${testid}-image`}
          sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain',
            transform: `rotate(${rotation}deg) scaleX(${mirror ? -1 : 1})${sideways ? ' scale(0.5625)' : ''}` }} />
      )}
      {blocked && (
        <Stack data-testid={`${testid}-${blocked}`} alignItems="center" justifyContent="center" gap={1}
          sx={{ position: 'absolute', inset: 0, color: 'grey.400', textAlign: 'center', px: 2 }}>
          {blocked === 'privacy' ? <VisibilityOff fontSize="large" /> : <VideocamOff fontSize="large" />}
          <Typography variant="body2">{t(blocked === 'privacy' ? 'camera.privacyOn' : blocked === 'off' ? 'camera.switchedOff' : 'camera.noPicture')}</Typography>
        </Stack>
      )}
      {!blocked && !url && (
        <Stack alignItems="center" justifyContent="center" sx={{ position: 'absolute', inset: 0, color: 'grey.400' }}>
          <Typography variant="body2" data-testid={`${testid}-text`}>{t(failed ? (item.state.state === 'busy' ? 'camera.busy' : 'camera.unavailable') : 'camera.loading')}</Typography>
        </Stack>
      )}
    </Box>
  );
}

function download(url: string) {
  const link = document.createElement('a');
  link.href = url;
  link.download = `camera-${new Date().toISOString().replace(/[:.]/g, '-')}.jpg`;
  link.click();
}

export function CameraView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const { item, size, camera, disabled, cameraPart } = view;
  const pictured = cameraPart === undefined || cameraPart === 'picture';
  // A camera with more lenses: what is the camera's shown once (common), what is a lens's on its tab (lens).
  const common = cameraPart !== 'lens';
  const own = cameraPart !== 'common';
  // A camera's second (third…) lens: "<device id>~<channel>" in its key.
  const otherLens = !!camera?.key?.includes('~');
  const box = useRef<HTMLDivElement>(null);
  // The picture with what is over it (the pan/tilt arrows, the sound): full screen as one, the buttons on it then.
  const stage = useRef<HTMLDivElement>(null);
  const [fullscreen, setFullscreen] = useState(false);
  useEffect(() => {
    const changed = () => setFullscreen(!!stage.current && document.fullscreenElement === stage.current);
    document.addEventListener('fullscreenchange', changed);
    return () => document.removeEventListener('fullscreenchange', changed);
  }, []);
  // Full screen, the keyboard's arrows turn the camera too (each way it turns; + and - zoom), a step at most each 0.3 s.
  const ptz = view.ptz;
  const stepped = useRef(0);  // kept across renders (the effect is set again at each)
  useEffect(() => {
    if (!fullscreen || !ptz || disabled) return undefined;
    const { pan, tilt } = ptzAxes(ptz.item);
    const each = ptzSteps(ptz.item);
    const zoom = supportedOf(ptz.item).includes('zoom');
    const steps: Record<string, [number, number, number] | false> = {
      ArrowLeft: pan && [-each.pan, 0, 0], ArrowRight: pan && [each.pan, 0, 0], ArrowUp: tilt && [0, each.tilt, 0],
      ArrowDown: tilt && [0, -each.tilt, 0], '+': zoom && [0, 0, STEP], '=': zoom && [0, 0, STEP], '-': zoom && [0, 0, -STEP] };
    const pressed = (event: KeyboardEvent) => {
      const step = steps[event.key];
      if (!step) return;
      event.preventDefault();
      if (Date.now() - stepped.current < 300) return;
      stepped.current = Date.now();
      ptz.onAction('move', { mode: 'relative', pan: step[0], tilt: step[1], zoom: step[2], speed: 0.5 });
    };
    document.addEventListener('keydown', pressed);
    return () => document.removeEventListener('keydown', pressed);
  }, [fullscreen, ptz, disabled]);
  const toggleFullscreen = () => (document.fullscreenElement ? void document.exitFullscreen?.()
    : void stage.current?.requestFullscreen?.());
  const onScreen = useOnScreen(box);
  const [paused, setPaused] = useState(false);
  // Why the live video did not play: 'codec' (the browser cannot decode it: H.265 mostly), or true (the stream).
  const [videoFailed, setVideoFailed] = useState<false | true | 'codec'>(false);
  const [castAnchor, setCastAnchor] = useState<HTMLElement | null>(null);
  const [castDone, setCastDone] = useState<string | null>(null);
  const supported = supportedOf(item);
  const blocked = item.state.on === false ? 'off' : item.state.privacy === true ? 'privacy'
    : !supported.includes('snapshot') && !supported.includes('stream') ? 'none' : null;
  const full = size === 'full';
  // The full view plays the camera's video where it can (its controller's stream gateway); a picture each second else.
  const video = full && supported.includes('stream') && !!camera?.live && !videoFailed && typeof MediaSource !== 'undefined';
  const active = pictured && onScreen && !blocked && !paused && !!camera && !disabled;
  // The device's recordings played back (CameraPlayback around the page): this lens shows its recording then.
  const playback = usePlayback();
  const played = full && !!playback && playback.lenses.some(lens => lens.key === camera?.key);
  const replaying = played && playback!.mode === 'play';
  const { url, failed } = usePicture(camera ? () => camera.snapshot() : undefined, REFRESH[size], active && !video && !replaying);
  const setting = (name: string) => {
    const spec = property(item, name);
    // Shown only with a value (null: this camera has none of it): no "none" choice among the values.
    return spec && item.state[name] !== undefined && item.state[name] !== null ? (
      <PropertyControl key={name} spec={{ ...spec, nullable: false }} value={item.state[name]} label={t(`prop.${name}` as CapabilityMessageKey)}
        valueLabel={value => name === 'rotation' ? `${value}°` : name === 'recording' ? t(`recording.${value}` as CapabilityMessageKey)
          : name === 'recording_trigger' ? t(`trigger.${value}` as CapabilityMessageKey) : value}
        disabled={disabled || !writable(spec)}
        onSet={view.onSet} />
    ) : null;
  };
  const note = full && typeof item.options?.note === 'string' ? item.options.note : null;
  const streams = item.options?.streams as Record<string, string> | undefined;
  const lastEvent = typeof item.state.last_event_at === 'number' ? item.state.last_event_at : null;
  const recording = item.state.state === 'recording';
  const players = full && supported.includes('stream') && camera?.players && camera.cast ? camera.players() : [];
  const grab = () => {
    const shown = box.current?.querySelector('video, img') as HTMLVideoElement | HTMLImageElement | null;
    if (shown instanceof HTMLVideoElement) {
      const canvas = document.createElement('canvas');
      canvas.width = shown.videoWidth;
      canvas.height = shown.videoHeight;
      canvas.getContext('2d')?.drawImage(shown, 0, 0);
      canvas.toBlob(blob => blob && download(URL.createObjectURL(blob)), 'image/jpeg', 0.92);
    } else if (url) {
      download(url);
    }
  };
  const toolbar = size === 'small' ? null : (
        <Stack direction="row" gap={0.5} flexWrap="wrap" alignItems="center" data-testid="camera-buttons"
          // Full screen: on the picture's bottom left corner, light on a dark band.
          sx={fullscreen ? { position: 'absolute', left: 12, bottom: 12, maxWidth: 'calc(100% - 140px)', px: 0.75, py: 0.25,
            borderRadius: 2, bgcolor: 'rgba(0,0,0,0.55)', color: 'common.white', '& .MuiIconButton-root': { color: 'common.white' },
            '& .MuiIconButton-root.Mui-disabled': { color: 'grey.600' } } : undefined}>
          {full && !replaying && (
            <Tooltip title={t(paused ? 'camera.live' : 'camera.pause')}>
              <span>
                <IconButton size="small" data-testid="camera-live" aria-label={t(paused ? 'camera.live' : 'camera.pause')}
                  disabled={!!blocked} onClick={() => setPaused(value => !value)}>
                  {paused ? <PlayArrow /> : <Pause />}
                </IconButton>
              </span>
            </Tooltip>
          )}
          <Tooltip title={t('camera.photo')}>
            <span>
              <IconButton size="small" data-testid="camera-photo" aria-label={t('camera.photo')} disabled={!!blocked || (!url && !video)}
                onClick={grab}><PhotoCamera /></IconButton>
            </span>
          </Tooltip>
          {full && (
            <Tooltip title={t('camera.fullscreen')}>
              <span>
                <IconButton size="small" data-testid="camera-fullscreen" aria-label={t('camera.fullscreen')} disabled={!!blocked}
                  onClick={toggleFullscreen}>{fullscreen ? <FullscreenExit /> : <Fullscreen />}</IconButton>
              </span>
            </Tooltip>
          )}
          {full && supported.includes('record') && (
            <Tooltip title={t('camera.record')}>
              <span>
                <IconButton size="small" data-testid="camera-record" aria-label={t('camera.record')} disabled={disabled || !!blocked || recording}
                  color={recording ? 'error' : 'default'} onClick={() => view.onAction('record', { duration: 15, lookback: 5 })}>
                  <FiberManualRecord />
                </IconButton>
              </span>
            </Tooltip>
          )}
          {full && cameraPart !== 'picture' && supported.includes('talk') && camera?.talk && (
            <TalkButton access={camera} t={t} disabled={disabled || !!blocked} />
          )}
          {players.length > 0 && (
            <>
              <Tooltip title={t('camera.cast')}>
                <span>
                  <IconButton size="small" data-testid="camera-cast" aria-label={t('camera.cast')} disabled={disabled || !!blocked}
                    onClick={event => setCastAnchor(event.currentTarget)}><Cast /></IconButton>
                </span>
              </Tooltip>
              <Menu anchorEl={castAnchor} open={!!castAnchor} onClose={() => setCastAnchor(null)}>
                {players.map(player => (
                  <MenuItem key={`${player.target}/${player.device_id}/${player.channel}`} data-testid="camera-cast-player"
                    onClick={() => { setCastAnchor(null); void camera!.cast!(player).then(() => setCastDone(player.name)).catch(() => setCastDone(null)); }}>
                    {player.name}
                  </MenuItem>
                ))}
              </Menu>
            </>
          )}
          {supported.includes('privacy') && (
            <Chip size="small" data-testid="camera-privacy" icon={<VisibilityOff />} label={t('camera.privacyShort')}
              color={item.state.privacy === true ? 'primary' : 'default'} variant={item.state.privacy === true ? 'filled' : 'outlined'}
              disabled={disabled} onClick={() => view.onSet({ privacy: item.state.privacy !== true })} />
          )}
          {recording && <Chip size="small" color="error" data-testid="camera-recording" icon={<FiberManualRecord />} label={t('camera.recording')} />}
          {full && lastEvent && (
            <Typography variant="caption" color="text.secondary" sx={{ ml: 'auto' }}>
              {t('prop.last_event_at')}: {new Date(lastEvent * 1000).toLocaleString(uiLocale())}
            </Typography>
          )}
        </Stack>
  );
  return (
    <Stack ref={box} gap={1} data-testid={pictured ? 'camera-view' : 'camera-settings'} data-live={active && full ? 'true' : 'false'}>
      {pictured && (<>
      <Box ref={stage} data-testid="camera-stage" data-fullscreen={fullscreen ? 'true' : 'false'} sx={{ position: 'relative',
        // Full screen: the picture fills it (no 16:9 box, no corners), black around it.
        '&:fullscreen': { bgcolor: 'common.black', display: 'flex' },
        '&:fullscreen > *:first-of-type': { width: '100%', height: '100%', aspectRatio: 'auto', borderRadius: 0, bgcolor: 'common.black' } }}>
      {replaying ? (
        <PlaybackVideo access={camera!} item={item} />
      ) : video && !blocked && active ? (
        <LiveVideo item={item} access={camera!} t={t} onFail={reason => setVideoFailed(reason ?? true)} />
      ) : (
        <Picture item={item} url={url} failed={failed} blocked={blocked} t={t} testid="camera-picture"
          onClick={full && url ? toggleFullscreen : undefined} />
      )}
      {full && view.ptz && !replaying && !blocked && <PtzOverlay item={view.ptz.item} disabled={disabled} onAction={view.ptz.onAction} t={t} />}
      {fullscreen && toolbar}
      </Box>
      {full && videoFailed === 'codec' && (
        <Typography variant="caption" color="text.secondary" data-testid="camera-codec-note">{t('camera.codecNote')}</Typography>
      )}
      {!fullscreen && toolbar}
      {full && view.ptz && <PtzPresets item={view.ptz.item} full disabled={disabled} onAction={view.ptz.onAction} t={t} />}
      {played && cameraPart === undefined && <PlaybackBar />}
      {/* Under the picture and its timeline: the events and recordings (one click plays it there), or a camera's
          event pictures where it records nothing. */}
      {full && cameraPart === undefined && camera && (played ? (
        <Stack gap={1} data-testid="camera-events">
          <Typography variant="overline" color="text.secondary">{t('events.title')}</Typography>
          <EventList valueLabels={view.valueLabels} />
        </Stack>
      ) : <EventPictures camera={camera} changed={lastEvent} t={t} valueLabels={view.valueLabels} />)}
      {castDone && <Alert severity="success" data-testid="camera-cast-done" onClose={() => setCastDone(null)}>{t('camera.castDone', { name: castDone })}</Alert>}
      {note && <Alert severity="warning" data-testid="camera-note">{note}</Alert>}
      </>)}
      {full && cameraPart !== 'picture' && (
        <Stack gap={1}>
          {/* Privacy mode: its button under the picture (one place only). */}
          {common && ['on', 'motion_detection'].map(setting)}
          {/* What the controller records is the camera's: set at its first lens, it holds for every lens. */}
          {common && (otherLens ? (
            <Typography variant="caption" color="text.secondary" data-testid="camera-recording-shared">{t('camera.recordingShared')}</Typography>
          ) : setting('recording'))}
          {/* What starts an event clip (a camera that tells a person apart: a tree in the wind starts none). */}
          {common && !otherLens && item.state.recording === 'events' && setting('recording_trigger')}
          {/* How long a clip goes on after the last event or movement: a new one meanwhile starts the count again. */}
          {common && !otherLens && item.state.recording === 'events' && setting('record_after')}
          {/* A camera that tells the controller no events (a Xiaomi: its alerts go to its maker's cloud only). */}
          {common && Array.isArray(item.options?.events) && (item.options!.events as unknown[]).length === 0 && item.state.recording !== undefined
            && item.state.recording !== null && (
            <Typography variant="caption" color={item.state.recording === 'events' ? 'warning.main' : 'text.secondary'}
              data-testid="camera-no-events">{t('camera.noEventSource')}</Typography>
          )}
          {own && ['rotation', 'mirror'].map(setting)}
          {common && setting('preload')}
          {common && streams && Object.keys(streams).length > 0 && (
            <Typography variant="caption" color="text.secondary">
              {t('camera.streams', { list: Object.entries(streams).map(([role, text]) => `${role}: ${text}`).join(' · ') })}
            </Typography>
          )}
          {common && !otherLens && camera?.mirror && (supported.includes('record') || supported.includes('playback')) && (
            <MirrorSetting access={camera} t={t} disabled={disabled} />
          )}
          {/* A lens of a camera with more lenses: its pictures here unless played under all the pictures. */}
          {(cameraPart === 'settings' || cameraPart === 'lens') && camera && !played && (
            <EventPictures camera={camera} changed={lastEvent} t={t} valueLabels={view.valueLabels} />
          )}
        </Stack>
      )}
    </Stack>
  );
}

/** The codec of an fMP4 init segment, or null: "avc1.PPCCLL" from its avcC box, or "hvc1.<profile>.<compatibility>.
 * <tier><level>.<constraints>" from its hvcC box (ISO/IEC 14496-15, E.3). */
export function codecOf(data: Uint8Array): string | null {
  const hex = (value: number) => value.toString(16).padStart(2, '0').toUpperCase();
  for (let index = 0; index + 8 < data.length; index += 1) {
    if (data[index] === 0x61 && data[index + 1] === 0x76 && data[index + 2] === 0x63 && data[index + 3] === 0x43) {
      return `avc1.${hex(data[index + 5])}${hex(data[index + 6])}${hex(data[index + 7])}`;
    }
    if (data[index] === 0x68 && data[index + 1] === 0x76 && data[index + 2] === 0x63 && data[index + 3] === 0x43
        && index + 17 <= data.length) {
      const record = data.subarray(index + 5);  // after configurationVersion
      const space = record[0] >> 6, tier = (record[0] >> 5) & 1, profile = record[0] & 0x1F;
      let flags = ((record[1] << 24) | (record[2] << 16) | (record[3] << 8) | record[4]) >>> 0;
      let reversed = 0;
      for (let bit = 0; bit < 32; bit += 1) {
        reversed = ((reversed << 1) | (flags & 1)) >>> 0;
        flags >>>= 1;
      }
      const constraints = Array.from(record.subarray(5, 11));
      while (constraints.length && constraints[constraints.length - 1] === 0) constraints.pop();
      return `hvc1.${space ? 'ABC'[space - 1] : ''}${profile}.${reversed.toString(16).toUpperCase()}.${tier ? 'H' : 'L'}${record[11]}`
        + constraints.map(byte => `.${byte.toString(16).toUpperCase()}`).join('');
    }
  }
  return null;
}

/** Whether a camera's tile plays its live video: a Screen says it per tile (not under the night dimming, nor in its
 * editor); elsewhere (the dashboard) a large tile does, a small one shows a picture now and then. */
export const CameraTileLive = createContext<boolean | undefined>(undefined);

/** Live videos playing at once on a page. Each holds one of the browser's few connections to the central (six per
 * address): more would leave none for the pictures, the commands and the rest of the page. The other tiles show a
 * picture now and then, and go live when a place frees. */
export const LIVE_SLOTS = 3;
const liveHolders = new Set<symbol>();
const liveWaiters = new Set<() => void>();

/** Whether this tile may play its live video now (it wants to; a place is free or becomes free). */
export function useLiveSlot(wanted: boolean): boolean {
  const [granted, setGranted] = useState(false);
  useEffect(() => {
    if (!wanted) return undefined;
    const me = Symbol('live');
    const take = () => {
      if (liveHolders.has(me) || liveHolders.size >= LIVE_SLOTS) return;
      liveHolders.add(me);
      liveWaiters.delete(take);
      setGranted(true);
    };
    liveWaiters.add(take);
    take();
    return () => {
      liveWaiters.delete(take);
      setGranted(false);
      if (liveHolders.delete(me)) [...liveWaiters].forEach(next => next());
    };
  }, [wanted]);
  return wanted && granted;
}

/** The camera's live video (fragmented MP4 from its controller into Media Source Extensions), kept near the live
 * edge; onFail when the browser cannot play it (the view falls back to pictures). */
export function LiveVideo({ item, access, t, onFail, source, badge, fill }: { item: CapabilityV1; access: CameraAccess; t: T;
  /** `codec`: the browser cannot decode the camera's codec (H.265 in most of them); else the stream failed. */
  onFail: (reason?: 'codec') => void;
  /** Where the video comes from: the live stream by default (a replay of the camera's own recording else). */
  source?: (signal: AbortSignal) => Promise<Response>; badge?: string;
  /** On a tile: as high as the tile (the whole picture, never cut or stretched; no badge). */
  fill?: boolean }) {
  const ref = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  // The camera's sound (a second track): a browser starts a video by itself only muted; one click turns it on.
  const [sound, setSound] = useState(false);
  const [heard, setHeard] = useState(false);
  useEffect(() => {
    if (ref.current) ref.current.muted = !heard;
  }, [heard]);
  const failRef = useRef(onFail);
  failRef.current = onFail;
  const accessRef = useRef(access);
  accessRef.current = access;
  // The same camera at the next state refresh is a new object: the video goes on (a new one would flicker).
  const camera = access.key ?? access;
  useEffect(() => {
    const access = accessRef.current;
    const element = ref.current;
    if (!element) return undefined;
    const controller = new AbortController();
    const media = new MediaSource();
    const address = URL.createObjectURL(media);
    element.src = address;
    let stopped = false;
    media.addEventListener('sourceopen', () => {
      void (async () => {
        try {
          const response = await (source ?? access.live!)(controller.signal);
          if (!response.ok || !response.body) throw new Error('no video');
          const reader = response.body.getReader();
          let buffer: SourceBuffer | null = null;
          // What goes into the buffer, in order: MP4 boxes, or a change of codec (a camera that changed its stream).
          const waiting: (Uint8Array | { change: string })[] = [];
          let pending = new Uint8Array(0);   // bytes of a box not whole yet
          let initParts: Uint8Array[] = [];  // an init segment's ftyp until its moov comes
          let codec: string | null = null;
          const pump = () => {
            while (buffer && !stopped && media.readyState === 'open' && !buffer.updating && waiting.length) {
              const next = waiting.shift()!;
              if (!(next instanceof Uint8Array)) {
                buffer.changeType(next.change);
                continue;
              }
              try {
                buffer.appendBuffer(next as unknown as ArrayBuffer);
              } catch {
                // Full: drop what was seen long ago, then go on.
                if (buffer.buffered.length && element.currentTime > 5) buffer.remove(0, element.currentTime - 3);
                waiting.unshift(next);
              }
              return;
            }
          };
          // A whole top-level box: an init segment (ftyp + moov) opens the buffer, or changes its codec when the
          // camera changed its stream; anything else (moof, mdat) is queued.
          const take = (box: Uint8Array) => {
            const kind = String.fromCharCode(box[4], box[5], box[6], box[7]);
            if (kind === 'ftyp') {
              initParts = [box];
              return;
            }
            if (kind !== 'moov') {
              if (buffer) waiting.push(box);
              return;
            }
            const init = new Uint8Array(initParts.reduce((sum, part) => sum + part.length, 0) + box.length);
            let offset = 0;
            for (const part of [...initParts, box]) {
              init.set(part, offset);
              offset += part.length;
            }
            initParts = [];
            const picture = codecOf(init);
            if (!picture) throw new Error('no video');
            const withSound = hasSound(init);
            const found = withSound ? `${picture},mp4a.40.2` : picture;
            setSound(withSound);
            const type = `video/mp4; codecs="${found}"`;
            if (!MediaSource.isTypeSupported(type)) throw new Error('codec');
            if (!buffer) {
              buffer = media.addSourceBuffer(type);
              buffer.mode = 'segments';
              buffer.addEventListener('updateend', () => {
                // The view closed (the media source with it): nothing more to do.
                if (stopped || media.readyState !== 'open') return;
                try {
                  pump();
                  // Stay near the live edge (a second or so behind).
                  const ranges = buffer!.buffered;
                  if (ranges.length) {
                    const end = ranges.end(ranges.length - 1);
                    if (end - element.currentTime > 2.5) element.currentTime = end - 0.5;
                    if (element.currentTime > 30 && !buffer!.updating) buffer!.remove(0, element.currentTime - 20);
                  }
                } catch {
                  return;
                }
                if (element.paused) void element.play().then(() => setPlaying(true)).catch(() => undefined);
              });
            } else if (found !== codec) {
              if (typeof buffer.changeType !== 'function') throw new Error('codec');
              waiting.push({ change: type });
            }
            codec = found;
            waiting.push(init);
          };
          while (!stopped) {
            const { value, done } = await reader.read();
            if (done) break;
            const joined = new Uint8Array(pending.length + value.length);
            joined.set(pending);
            joined.set(value, pending.length);
            pending = joined;
            while (pending.length >= 8) {
              const size = ((pending[0] << 24) | (pending[1] << 16) | (pending[2] << 8) | pending[3]) >>> 0;
              if (size < 8) throw new Error('no video');
              if (pending.length < size) break;
              take(pending.subarray(0, size));
              pending = pending.slice(size);
            }
            pump();
          }
        } catch (error) {
          if (!stopped) failRef.current(error instanceof Error && error.message === 'codec' ? 'codec' : undefined);
        }
      })();
    }, { once: true });
    return () => {
      stopped = true;
      controller.abort();
      URL.revokeObjectURL(address);
    };
  }, [camera, source]);
  const rotation = Number(item.state.rotation ?? 0) || 0;
  const mirror = item.state.mirror === true;
  return (
    <Box data-testid="camera-video" data-playing={playing ? 'true' : 'false'} sx={{ position: 'relative', width: '100%',
      ...(fill ? { height: '100%' } : { aspectRatio: '16 / 9' }), borderRadius: 1, overflow: 'hidden', bgcolor: 'grey.900' }}>
      <Box component="video" ref={ref} muted autoPlay playsInline data-testid="camera-video-element"
        sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain',
          transform: `rotate(${rotation}deg) scaleX(${mirror ? -1 : 1})` }} />
      {!playing && (
        <Stack alignItems="center" justifyContent="center" sx={{ position: 'absolute', inset: 0, color: 'grey.400' }}>
          <Typography variant="body2">{t('camera.loading')}</Typography>
        </Stack>
      )}
      {!fill && <Chip size="small" label={badge ?? t('camera.liveVideo')} color={badge ? 'info' : 'error'}
        sx={{ position: 'absolute', left: 8, top: 8, opacity: playing ? 1 : 0.5 }} />}
      {sound && (
        <Tooltip title={heard ? t('camera.soundOff') : t('camera.soundOn')}>
          <IconButton size="small" data-testid="camera-sound" data-on={heard ? 'true' : 'false'}
            aria-label={heard ? t('camera.soundOff') : t('camera.soundOn')}
            onClick={() => {
              const element = ref.current;
              if (element) {
                element.muted = heard;
                if (!heard && element.paused) void element.play().catch(() => undefined);
              }
              setHeard(!heard);
            }}
            sx={{ position: 'absolute', right: 8, bottom: 8, color: 'common.white', bgcolor: 'rgba(0,0,0,0.5)',
              '&:hover': { bgcolor: 'rgba(0,0,0,0.7)' } }}>
            {heard ? <VolumeUp fontSize="small" /> : <VolumeOff fontSize="small" />}
          </IconButton>
        </Tooltip>
      )}
    </Box>
  );
}

/** Whether an init segment has the camera's sound beside the picture (an AAC track, "mp4a"). */
export function hasSound(init: Uint8Array): boolean {
  for (let index = 0; index + 4 <= init.length; index += 1) {
    if (init[index] === 0x6d && init[index + 1] === 0x70 && init[index + 2] === 0x34 && init[index + 3] === 0x61) return true;
  }
  return false;
}

/** mu-law (G.711) of one 16-bit sample. */
function mulaw(sample: number): number {
  const sign = sample < 0 ? 0x80 : 0;
  let magnitude = Math.min(32635, Math.abs(sample)) + 0x84;
  let exponent = 7;
  for (let mask = 0x4000; (magnitude & mask) === 0 && exponent > 0; mask >>= 1) exponent -= 1;
  const mantissa = (magnitude >> (exponent + 3)) & 0x0f;
  return ~(sign | (exponent << 4) | mantissa) & 0xff;
}

/** Hold to talk: the microphone to the camera's speaker (8 kHz mu-law, a piece every quarter second). */
/** The speaker of a camera with more lenses: one for the device, over all its pictures. */
export function CameraTalk({ item, access, disabled }: { item: CapabilityV1; access?: CameraAccess; disabled?: boolean }) {
  const t = useMessages(capabilityMessages);
  return supportedOf(item).includes('talk') && access?.talk ? <TalkButton access={access} t={t} disabled={disabled} /> : null;
}

function TalkButton({ access, t, disabled }: { access: CameraAccess; t: T; disabled?: boolean }) {
  const [talking, setTalking] = useState(false);
  const [failed, setFailed] = useState(false);
  const stopRef = useRef<(() => void) | null>(null);
  // Whether the button is still held: a quick press may be let go before the microphone is on.
  const heldRef = useRef(false);
  const start = async () => {
    heldRef.current = true;
    if (stopRef.current) return;
    setFailed(false);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!heldRef.current) {  // let go meanwhile: nothing to send
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      const context = new AudioContext({ sampleRate: 8000 });
      const source = context.createMediaStreamSource(stream);
      const processor = context.createScriptProcessor(1024, 1, 1);
      const session = Math.random().toString(36).slice(2, 14);
      let pending: number[] = [];
      let sending = Promise.resolve();
      const flush = (end = false) => {
        const bytes = String.fromCharCode(...pending);
        pending = [];
        sending = sending.then(() => access.talk!(session, btoa(bytes), end)).catch(() => setFailed(true));
      };
      processor.onaudioprocess = event => {
        const input = event.inputBuffer.getChannelData(0);
        for (let index = 0; index < input.length; index += 1) pending.push(mulaw(Math.round(input[index] * 32767)));
        if (pending.length >= 2000) flush();
      };
      source.connect(processor);
      processor.connect(context.destination);
      setTalking(true);
      stopRef.current = () => {
        processor.disconnect();
        source.disconnect();
        stream.getTracks().forEach(track => track.stop());
        void context.close();
        flush(true);
        setTalking(false);
        stopRef.current = null;
      };
    } catch {
      setFailed(true);
    }
  };
  const stop = () => { heldRef.current = false; stopRef.current?.(); };
  useEffect(() => () => { heldRef.current = false; stopRef.current?.(); }, []);
  return (
    <Tooltip title={failed ? t('camera.talkFailed') : t('camera.talk')}>
      <span>
        <Button size="small" variant={talking ? 'contained' : 'outlined'} color={failed ? 'error' : 'primary'} startIcon={<Mic />}
          data-testid="camera-talk" data-talking={talking ? 'true' : 'false'} disabled={disabled}
          onPointerDown={() => { void start(); }} onPointerUp={stop} onPointerLeave={stop}>
          {t('camera.talkShort')}
        </Button>
      </span>
    </Tooltip>
  );
}

/** Where the camera's clips are copied to (another controller): its setting, and where they go now. */
function MirrorSetting({ access, t, disabled }: { access: CameraAccess; t: T; disabled?: boolean }) {
  const [mirror, setMirror] = useState<CameraMirror | null>(null);
  const accessRef = useRef(access);
  accessRef.current = access;
  const camera = access.key ?? access;
  useEffect(() => {
    let stopped = false;
    accessRef.current.mirror?.().then(found => { if (!stopped) setMirror(found); }).catch(() => undefined);
    return () => { stopped = true; };
  }, [camera]);
  if (!mirror || mirror.choices.length === 0) return null;
  const controllerName = (id: string | null) => mirror.choices.find(choice => choice.id === id)?.name ?? id ?? '';
  return (
    <TextField select size="small" label={t('camera.mirror')} value={mirror.setting} disabled={disabled || !access.setMirror}
      sx={{ maxWidth: 420 }}
      SelectProps={{ SelectDisplayProps: { 'data-testid': 'camera-mirror' } as React.HTMLAttributes<HTMLDivElement> }}
      helperText={mirror.active ? t('camera.mirrorTo', { name: controllerName(mirror.active) }) : t('camera.mirrorNone')}
      onChange={event => { void access.setMirror!(event.target.value).then(setMirror); }}>
      <MenuItem value="auto">{t('camera.mirrorAuto')}</MenuItem>
      <MenuItem value="off">{t('camera.mirrorOff')}</MenuItem>
      {mirror.choices.map(choice => <MenuItem key={choice.id} value={choice.id}>{choice.name}</MenuItem>)}
    </TextField>
  );
}

/** The pictures kept at the camera's events, newest first; one opens big. */
function EventPictures({ camera, changed, t, valueLabels }: { camera: CameraAccess; changed: number | null; t: T;
  valueLabels?: Record<string, string> }) {
  const [items, setItems] = useState<CameraEventPicture[] | null>(null);
  const [open, setOpen] = useState<CameraEventPicture | null>(null);
  const access = useRef(camera);
  access.current = camera;
  useEffect(() => {
    let stopped = false;
    access.current.events().then(found => { if (!stopped) setItems(found); }).catch(() => { if (!stopped) setItems([]); });
    return () => { stopped = true; };
  }, [changed]);
  const name = (event: string) => valueLabels?.[event] ?? eventName(t, event);
  return (
    <Stack gap={1} data-testid="camera-event-pictures">
      <Typography variant="overline" color="text.secondary">{t('camera.events')}</Typography>
      {items && items.length === 0 && <Typography variant="body2" color="text.secondary">{t('camera.noEvents')}</Typography>}
      <Stack direction="row" gap={1} flexWrap="wrap">
        {(items ?? []).slice(0, 12).map(entry => (
          <EventThumb key={entry.id} camera={camera} entry={entry} label={name(entry.event)} onOpen={() => setOpen(entry)} />
        ))}
      </Stack>
      <Dialog open={open !== null} onClose={() => setOpen(null)} maxWidth="md" fullWidth>
        {open && (
          <>
            <DialogTitle>{name(open.event)} · {new Date(open.at * 1000).toLocaleString(uiLocale())}</DialogTitle>
            <DialogContent><EventLarge camera={camera} entry={open} /></DialogContent>
            <DialogActions><Button startIcon={<Close />} onClick={() => setOpen(null)}>{t('camera.close')}</Button></DialogActions>
          </>
        )}
      </Dialog>
    </Stack>
  );
}

export function useEventPicture(camera: CameraAccess, id: string) {
  const [url, setUrl] = useState<string | null>(null);
  // The access is made again at every state change: the picture is fetched once per camera and id only.
  const access = useRef(camera);
  access.current = camera;
  useEffect(() => {
    let made: string | null = null;
    let stopped = false;
    access.current.eventPicture(id).then(blob => {
      if (stopped) return;
      made = URL.createObjectURL(blob);
      setUrl(made);
    }).catch(() => undefined);
    return () => { stopped = true; if (made) URL.revokeObjectURL(made); };
  }, [camera.key, id]);
  return url;
}

/** An event's small picture (a camera that records nothing: its pictures are its events). */
function EventThumb({ camera, entry, label, onOpen }: { camera: CameraAccess; entry: CameraEventPicture; label: string;
  onOpen: () => void }) {
  const url = useEventPicture(camera, entry.id);
  return (
    <Stack component="button" type="button" onClick={onOpen} data-testid="camera-event-thumb" gap={0.25}
      sx={{ all: 'unset', cursor: 'pointer', width: 112 }}>
      <Box sx={{ width: 112, aspectRatio: '16 / 9', borderRadius: 0.5, overflow: 'hidden', bgcolor: 'grey.900' }}>
        {url && <Box component="img" src={url} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover' }} />}
      </Box>
      <Typography variant="caption" noWrap>
        {label} · {new Date(entry.at * 1000).toLocaleTimeString(uiLocale(), { hour: '2-digit', minute: '2-digit' })}
      </Typography>
    </Stack>
  );
}

export function EventLarge({ camera, entry }: { camera: CameraAccess; entry: CameraEventPicture }) {
  const url = useEventPicture(camera, entry.id);
  return url ? <Box component="img" src={url} alt="" sx={{ width: '100%', borderRadius: 1 }} /> : null;
}

/** A camera event's name in the UI's language ("person" -> "Ember"), or the id made readable. */
export function eventName(t: T, event: string): string {
  const key = `event.${event}` as CapabilityMessageKey;
  return key in capabilityMessages.hu ? t(key) : event.charAt(0).toUpperCase() + event.slice(1).replace(/_/g, ' ');
}

// ---- pan, tilt and zoom ----------------------------------------------------------------------------------------

/** One click moves the camera a step (a relative move): it never keeps moving if a stop got lost on the way. */
const STEP = 0.15;

/** The ways a camera turns: `pan` (left and right) and `tilt` (up and down) in its `supported` list; a camera that
 * lists neither turns both ways (every camera before the two words). */
export function ptzAxes(item: CapabilityV1) {
  const supported = supportedOf(item);
  const pan = supported.includes('pan');
  const tilt = supported.includes('tilt');
  return pan || tilt ? { pan, tilt } : { pan: true, tilt: true };
}

/** One arrow's step each way: the camera's own (its `steps` option, e.g. a Tapo's pan and tilt step set in degrees),
 * else STEP. A click on the picture is not a step: it turns as far as the spot clicked. */
export function ptzSteps(item: CapabilityV1) {
  const own = (item.options?.steps ?? {}) as { pan?: unknown; tilt?: unknown };
  const of = (value: unknown) => typeof value === 'number' && value > 0 && value <= 1 ? value : STEP;
  return { pan: of(own.pan), tilt: of(own.tilt) };
}

type PtzAct = CapabilityViewProps['onAction'];

/** The steps of a camera's pan, tilt and zoom over its picture: an arrow at each edge it turns to. */
function PtzOverlay({ item, disabled, onAction, t }: { item: CapabilityV1; disabled?: boolean; onAction: PtzAct; t: T }) {
  const { pan, tilt } = ptzAxes(item);
  const steps = ptzSteps(item);
  const supported = supportedOf(item);
  const move = (x: number, y: number, zoom: number) => onAction('move', { mode: 'relative', pan: x, tilt: y, zoom, speed: 0.5 });
  const button = (key: string, label: string, icon: JSX.Element, onClick: () => void, at: object) => (
    <Tooltip title={label} key={key}>
      <IconButton size="medium" data-testid={`ptz-${key}`} aria-label={label} disabled={disabled} onClick={onClick}
        sx={{ position: 'absolute', pointerEvents: 'auto', color: 'common.white', bgcolor: 'rgba(0,0,0,0.45)',
          '&:hover': { bgcolor: 'rgba(0,0,0,0.65)' }, '&.Mui-disabled': { color: 'grey.600' }, ...at }}>{icon}</IconButton>
    </Tooltip>
  );
  const middle = { top: '50%', transform: 'translateY(-50%)' };
  const centre = { left: '50%', transform: 'translateX(-50%)' };
  return (
    <Box data-testid="ptz-view" data-pan={pan ? 'true' : 'false'} data-tilt={tilt ? 'true' : 'false'}
      sx={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>
      {pan && button('left', t('ptz.left'), <ArrowBack />, () => move(-steps.pan, 0, 0), { left: 8, ...middle })}
      {pan && button('right', t('ptz.right'), <ArrowForward />, () => move(steps.pan, 0, 0), { right: 8, ...middle })}
      {tilt && button('up', t('ptz.up'), <ArrowUpward />, () => move(0, steps.tilt, 0), { top: 8, ...centre })}
      {tilt && button('down', t('ptz.down'), <ArrowDownward />, () => move(0, -steps.tilt, 0), { bottom: 8, ...centre })}
      {supported.includes('home') && button('home', t('ptz.home'), <Home />, () => onAction('home', {}), { left: 8, top: 8 })}
      {supported.includes('zoom') && button('zoom-in', t('ptz.zoomIn'), <ZoomIn />, () => move(0, 0, STEP), { right: 8, top: 8 })}
      {supported.includes('zoom') && button('zoom-out', t('ptz.zoomOut'), <ZoomOut />, () => move(0, 0, -STEP), { right: 8, top: 56 })}
    </Box>
  );
}

/** A camera's saved positions: one click turns it there; the full view also saves and deletes them. */
function PtzPresets({ item, full, disabled, onAction, t }: { item: CapabilityV1; full: boolean; disabled?: boolean; onAction: PtzAct; t: T }) {
  const presets = Array.isArray(item.options?.presets) ? item.options!.presets as string[] : [];
  const titles = (item.options?.preset_titles ?? {}) as Record<string, string>;
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState('');
  const [removing, setRemoving] = useState<string | null>(null);
  if (!supportedOf(item).includes('presets')) return null;
  return (
    <Stack direction="row" gap={0.75} flexWrap="wrap" alignItems="center" data-testid="ptz-presets">
      {full && <Typography variant="caption" color="text.secondary">{t('ptz.presets')}:</Typography>}
      {presets.length === 0 && full && <Typography variant="caption" color="text.secondary">{t('ptz.noPresets')}</Typography>}
      {presets.map(preset => (
        <Chip key={preset} size="small" label={titles[preset] ?? preset} data-testid={`ptz-preset-${preset}`} disabled={disabled}
          variant={item.state.preset === preset ? 'filled' : 'outlined'}
          onClick={() => onAction('goto_preset', { preset })}
          onDelete={full ? () => setRemoving(preset) : undefined} />
      ))}
      {full && <Chip size="small" label={`+ ${t('ptz.save')}`} data-testid="ptz-save" variant="outlined" disabled={disabled}
        onClick={() => { setName(''); setSaving(true); }} />}
      <Dialog open={saving} onClose={() => setSaving(false)}>
        <DialogTitle>{t('ptz.saveTitle')}</DialogTitle>
        <DialogContent>
          <TextField autoFocus fullWidth size="small" label={t('ptz.name')} value={name} sx={{ mt: 1 }}
            inputProps={{ maxLength: 60, 'data-testid': 'ptz-save-name' }} onChange={event => setName(event.target.value)} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setSaving(false)}>{t('confirmNo')}</Button>
          <Button variant="contained" data-testid="ptz-save-ok" disabled={!name.trim()}
            onClick={() => { setSaving(false); onAction('save_preset', { name: name.trim() }); }}>{t('confirmYes')}</Button>
        </DialogActions>
      </Dialog>
      <Dialog open={removing !== null} onClose={() => setRemoving(null)}>
        <DialogTitle>{t('ptz.delete')}: {removing ? titles[removing] ?? removing : ''}</DialogTitle>
        <DialogContent><Typography>{t('confirmText')}</Typography></DialogContent>
        <DialogActions>
          <Button onClick={() => setRemoving(null)}>{t('confirmNo')}</Button>
          <Button variant="contained" onClick={() => { const preset = removing; setRemoving(null);
            if (preset) onAction('delete_preset', { preset }); }}>{t('confirmYes')}</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}

/** A `ptz` without a camera picture on its channel (beside one, it is on the picture: CameraView). */
export function PtzView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const { item, size, disabled } = view;
  const supported = supportedOf(item);
  const { pan, tilt } = ptzAxes(item);
  const steps = ptzSteps(item);
  const move = (x: number, y: number, zoom: number) => view.onAction('move', { mode: 'relative', pan: x, tilt: y, zoom, speed: 0.5 });
  const full = size === 'full';
  const button = (key: string, label: string, icon: JSX.Element, onClick: () => void) => (
    <Tooltip title={label} key={key}>
      <span>
        <IconButton size={full ? 'medium' : 'small'} data-testid={`ptz-${key}`} aria-label={label} disabled={disabled}
          onClick={onClick} sx={{ border: 1, borderColor: 'divider' }}>{icon}</IconButton>
      </span>
    </Tooltip>
  );
  return (
    <Stack gap={1.5} data-testid="ptz-view" data-pan={pan ? 'true' : 'false'} data-tilt={tilt ? 'true' : 'false'}>
      <Stack direction="row" gap={2} alignItems="center" flexWrap="wrap">
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, auto)', gap: 0.5, justifyItems: 'center', alignItems: 'center' }}>
          <span />{tilt ? button('up', t('ptz.up'), <ArrowUpward />, () => move(0, steps.tilt, 0)) : <span />}<span />
          {pan ? button('left', t('ptz.left'), <ArrowBack />, () => move(-steps.pan, 0, 0)) : <span />}
          {supported.includes('home') ? button('home', t('ptz.home'), <Home />, () => view.onAction('home', {})) : <span />}
          {pan ? button('right', t('ptz.right'), <ArrowForward />, () => move(steps.pan, 0, 0)) : <span />}
          <span />{tilt ? button('down', t('ptz.down'), <ArrowDownward />, () => move(0, -steps.tilt, 0)) : <span />}<span />
        </Box>
        {supported.includes('zoom') && (
          <Stack gap={0.5}>
            {button('zoom-in', t('ptz.zoomIn'), <ZoomIn />, () => move(0, 0, STEP))}
            {button('zoom-out', t('ptz.zoomOut'), <ZoomOut />, () => move(0, 0, -STEP))}
          </Stack>
        )}
      </Stack>
      {size !== 'small' && size !== 'medium' && <PtzPresets item={item} full={full} disabled={disabled} onAction={view.onAction} t={t} />}
    </Stack>
  );
}

// ---- the tile ----------------------------------------------------------------------------------------------------

/** A camera's tile: the picture fills it; a medium one has privacy mode and the last event over the picture, a large
 * one the pan/tilt/zoom steps and the presets under it. Everything else is in the full view. */
export function CameraTile({ camera: item, ptz, event, size, disabled, access, valueLabels, onSet, onAction }: {
  camera: CapabilityV1; ptz?: CapabilityV1; event?: CapabilityV1; size: 'small' | 'medium' | 'large'; disabled?: boolean;
  access?: CameraAccess; valueLabels?: Record<string, string>;
  onSet: (item: CapabilityV1, values: Record<string, PropertyValueLike>) => void;
  onAction: (item: CapabilityV1, action: string, args: Record<string, PropertyValueLike>) => void;
}) {
  const t = useMessages(capabilityMessages);
  const box = useRef<HTMLDivElement>(null);
  const onScreen = useOnScreen(box);
  const supported = supportedOf(item);
  const blocked = item.state.on === false ? 'off' : item.state.privacy === true ? 'privacy'
    : !supported.includes('snapshot') ? 'none' : null;
  // A Screen's live tile: its video while it is on the screen (the browser cannot play it: pictures again).
  const wantsLive = useContext(CameraTileLive) ?? size === 'large';
  const [liveFailed, setLiveFailed] = useState(false);
  const live = useLiveSlot(wantsLive && !liveFailed && onScreen && !blocked && !disabled && !!access?.live && supported.includes('stream')
    && typeof MediaSource !== 'undefined');
  const { url, failed } = usePicture(access ? () => access.snapshot(Math.round(Math.max(box.current?.clientWidth || 0, 480) * (window.devicePixelRatio || 1)))
    : undefined, REFRESH[size], onScreen && !blocked && !!access && !disabled && !live);
  const last = event && typeof event.state.event === 'string' ? event.state.event : null;
  const at = event && typeof event.state.at === 'number' ? event.state.at : null;
  const lastText = last ? `${valueLabels?.[last] ?? eventName(t, last)} · ${new Date((at ?? 0) * 1000)
    .toLocaleTimeString(uiLocale(), { hour: '2-digit', minute: '2-digit' })}` : null;
  const presets = ptz && Array.isArray(ptz.options?.presets) ? ptz.options!.presets as string[] : [];
  const titles = (ptz?.options?.preset_titles ?? {}) as Record<string, string>;
  const step = (pan: number, tilt: number, zoom: number) => ptz && onAction(ptz, 'move', { mode: 'relative', pan, tilt, zoom, speed: 0.5 });
  const steps = ptz ? ptzSteps(ptz) : { pan: STEP, tilt: STEP };
  const small = (key: string, label: string, icon: JSX.Element, onClick: () => void) => (
    <IconButton key={key} size="small" data-testid={`ptz-${key}`} aria-label={label} title={label} disabled={disabled}
      onClick={onClick} sx={{ p: 0.5 }}>{icon}</IconButton>
  );
  return (
    <Stack ref={box} gap={0.75} data-testid="camera-view" sx={{ flex: 1, minHeight: 0, height: '100%' }}>
      <Box sx={{ position: 'relative', flex: 1, minHeight: 0 }}>
        <Box sx={{ position: 'absolute', inset: 0 }} data-live={live ? 'true' : 'false'}>
          {live ? <LiveVideo item={item} access={access!} t={t} fill onFail={() => setLiveFailed(true)} />
            : <TilePicture item={item} url={url} failed={failed} blocked={blocked} t={t} cover={false} />}
        </Box>
        {size !== 'small' && supported.includes('privacy') && (
          <Chip size="small" data-testid="camera-privacy" icon={<VisibilityOff />} label={t('camera.privacyShort')}
            color={item.state.privacy === true ? 'primary' : 'default'} disabled={disabled}
            onClick={() => onSet(item, { privacy: item.state.privacy !== true })}
            sx={{ position: 'absolute', left: 6, bottom: 6, bgcolor: item.state.privacy === true ? undefined : 'rgba(255,255,255,0.85)' }} />
        )}
        {size !== 'small' && lastText && (
          <Chip size="small" data-testid="camera-last-event" label={lastText}
            sx={{ position: 'absolute', right: 6, bottom: 6, bgcolor: 'rgba(0,0,0,0.6)', color: 'common.white', maxWidth: '55%' }} />
        )}
      </Box>
      {size === 'large' && ptz && (
        <Stack direction="row" alignItems="center" gap={0.25} sx={{ flexShrink: 0, overflow: 'hidden' }} data-testid="ptz-view">
          {ptzAxes(ptz).pan && small('left', t('ptz.left'), <ArrowBack fontSize="small" />, () => step(-steps.pan, 0, 0))}
          {ptzAxes(ptz).tilt && small('up', t('ptz.up'), <ArrowUpward fontSize="small" />, () => step(0, steps.tilt, 0))}
          {ptzAxes(ptz).tilt && small('down', t('ptz.down'), <ArrowDownward fontSize="small" />, () => step(0, -steps.tilt, 0))}
          {ptzAxes(ptz).pan && small('right', t('ptz.right'), <ArrowForward fontSize="small" />, () => step(steps.pan, 0, 0))}
          {supportedOf(ptz).includes('zoom') && small('zoom-in', t('ptz.zoomIn'), <ZoomIn fontSize="small" />, () => step(0, 0, STEP))}
          {supportedOf(ptz).includes('zoom') && small('zoom-out', t('ptz.zoomOut'), <ZoomOut fontSize="small" />, () => step(0, 0, -STEP))}
          <Stack direction="row" gap={0.5} sx={{ ml: 0.5, overflowX: 'auto', minWidth: 0 }} data-testid="ptz-presets">
            {presets.map(preset => (
              <Chip key={preset} size="small" label={titles[preset] ?? preset} data-testid={`ptz-preset-${preset}`} disabled={disabled}
                variant={ptz.state.preset === preset ? 'filled' : 'outlined'}
                onClick={() => onAction(ptz, 'goto_preset', { preset })} />
            ))}
          </Stack>
        </Stack>
      )}
    </Stack>
  );
}

type PropertyValueLike = boolean | number | string | null;

function TilePicture({ item, url, failed, blocked, t, cover }: {
  item: CapabilityV1; url: string | null; failed: boolean; blocked: 'off' | 'privacy' | 'none' | null; t: T; cover: boolean;
}) {
  const rotation = Number(item.state.rotation ?? 0) || 0;
  const mirror = item.state.mirror === true;
  return (
    <Box data-testid="camera-picture" sx={{ position: 'relative', width: '100%', height: '100%', borderRadius: 1, overflow: 'hidden', bgcolor: 'grey.900' }}>
      {url && !blocked && (
        <Box component="img" src={url} alt="" data-testid="camera-picture-image"
          sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: cover ? 'cover' : 'contain',
            transform: `rotate(${rotation}deg) scaleX(${mirror ? -1 : 1})` }} />
      )}
      {blocked && (
        <Stack data-testid={`camera-picture-${blocked}`} alignItems="center" justifyContent="center"
          sx={{ position: 'absolute', inset: 0, color: 'grey.400' }} title={t(blocked === 'privacy' ? 'camera.privacyOn'
            : blocked === 'off' ? 'camera.switchedOff' : 'camera.noPicture')}>
          {blocked === 'privacy' ? <VisibilityOff /> : <VideocamOff />}
        </Stack>
      )}
      {!blocked && !url && (
        <Stack alignItems="center" justifyContent="center" sx={{ position: 'absolute', inset: 0, color: 'grey.500' }}>
          <Typography variant="caption">{t(failed ? (item.state.state === 'busy' ? 'camera.busy' : 'camera.unavailable') : 'camera.loading')}</Typography>
        </Stack>
      )}
    </Box>
  );
}
