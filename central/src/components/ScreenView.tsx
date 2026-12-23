/**
 * A Screen in kiosk mode: the whole window, no menu and no header, a link to bookmark (#/screen/<id>). The screen
 * is kept awake (Screen Wake Lock) where the browser can; where it cannot, nothing happens. Its own controls: a
 * faint exit button that shows for a few seconds after the pointer moves (or Escape) – on a locked Screen only a
 * long press (about a second, anywhere) opens a small menu instead, so a passing touch never leaves it. At night
 * (the Screen's hours) it is dimmed; a touch brightens it for a minute, the tiles keep working meanwhile.
 */
import Close from '@mui/icons-material/Close';
import { Box, Button, IconButton, Paper, Stack, Tooltip, Typography } from '@mui/material';
import { useEffect, useRef, useState } from 'react';
import { CameraTileLive, GlassTile, inNight, NoAccessTile, ScreenBoard, tileKey, useMessages, type Screen } from '@george-home/shared-ui';
import type { CentralApi } from '../data/api';
import { screensMessages } from '../screensMessages';
import { sourceOf, type RenderTile } from './screenParts';

type WakeLockSentinel = { release(): Promise<void> };
type WakeLockNavigator = Navigator & { wakeLock?: { request(type: 'screen'): Promise<WakeLockSentinel> } };

/** Keeps the display on while the view is shown and visible; the lock is dropped by the browser when hidden. */
function useWakeLock() {
  useEffect(() => {
    const wakeLock = (navigator as WakeLockNavigator).wakeLock;
    if (!wakeLock) return undefined;
    let sentinel: WakeLockSentinel | null = null;
    let stopped = false;
    const acquire = async () => {
      if (document.visibilityState !== 'visible') return;
      try {
        sentinel = await wakeLock.request('screen');
        if (stopped) void sentinel.release();
      } catch { /* refused (e.g. battery saver): the screen may sleep */ }
    };
    void acquire();
    const visible = () => void acquire();
    document.addEventListener('visibilitychange', visible);
    return () => {
      stopped = true;
      document.removeEventListener('visibilitychange', visible);
      void sentinel?.release().catch(() => undefined);
    };
  }, []);
}

const LONG_PRESS_MS = 900;
const BRIGHT_MS = 60000;

/** Whether the night dimming holds now (checked every half minute). */
function useNight(night: Screen['night'] | undefined) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 30000);
    return () => window.clearInterval(timer);
  }, []);
  return inNight(night, now);
}

export function ScreenView({ api, screen, renderTile, onExit }: {
  api: CentralApi; screen: Screen | null | undefined; renderTile: RenderTile; onExit: () => void;
}) {
  const t = useMessages(screensMessages);
  const [showExit, setShowExit] = useState(false);
  const [menu, setMenu] = useState(false);
  const [brightUntil, setBrightUntil] = useState(0);
  const locked = !!screen?.locked;
  const night = useNight(screen?.night);
  const dimmed = night && Date.now() > brightUntil;
  const press = useRef<{ timer: number; x: number; y: number } | null>(null);
  useWakeLock();
  useEffect(() => {
    let timer = 0;
    const show = () => {
      if (locked) return;  // a locked Screen shows no exit button: a long press opens the menu instead
      setShowExit(true);
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setShowExit(false), 3000);
    };
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape') onExit(); };
    window.addEventListener('pointermove', show);
    window.addEventListener('pointerdown', show);
    window.addEventListener('keydown', key);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('pointermove', show);
      window.removeEventListener('pointerdown', show);
      window.removeEventListener('keydown', key);
    };
  }, [onExit, locked]);
  useEffect(() => {
    if (!brightUntil) return undefined;
    const timer = window.setTimeout(() => setBrightUntil(0), Math.max(0, brightUntil - Date.now()));
    return () => window.clearTimeout(timer);
  }, [brightUntil]);
  // A long press anywhere (held still) opens the menu; a touch at night brightens the Screen for a minute.
  const onPointerDown = (event: React.PointerEvent) => {
    if (dimmed) setBrightUntil(Date.now() + BRIGHT_MS);
    const timer = window.setTimeout(() => { press.current = null; setMenu(true); }, LONG_PRESS_MS);
    press.current = { timer, x: event.clientX, y: event.clientY };
  };
  const cancelPress = (event?: React.PointerEvent) => {
    if (!press.current) return;
    if (event && event.type === 'pointermove' && Math.hypot(event.clientX - press.current.x, event.clientY - press.current.y) < 10) return;
    window.clearTimeout(press.current.timer);
    press.current = null;
  };
  const exit = () => {
    if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined);
    onExit();
  };
  return (
    <Box sx={{ position: 'fixed', inset: 0, zIndex: 'modal', bgcolor: '#20262b' }}
      onPointerDown={onPointerDown} onPointerUp={() => cancelPress()} onPointerCancel={() => cancelPress()}
      onPointerMove={cancelPress} onContextMenu={event => event.preventDefault()}>
      {screen === undefined ? null : screen === null ? (
        <Box sx={{ height: '100%', display: 'grid', placeItems: 'center' }}>
          <Typography color="common.white">{t('notFound')}</Typography>
        </Box>
      ) : (
        <ScreenBoard type={screen.type} background={sourceOf(api, screen.background)} tileStyle={screen.tile_style}
          label={t('boardLabel', { name: screen.name })}
          items={screen.tiles.map(tile => {
            const node = tile.allowed === false ? null : renderTile(tile, false);
            // A live camera tile plays its video (not under the night dimming: a picture now and then there).
            return { key: tileKey(tile), col: tile.col, row: tile.row, size: tile.size,
              node: node ? <CameraTileLive.Provider value={tile.live === true && !dimmed}><GlassTile>{node}</GlassTile></CameraTileLive.Provider>
                : <NoAccessTile text={t('noAccess')} /> };
          })} />
      )}
      {/* Night: darker, but the tiles keep working through it. */}
      <Box aria-hidden sx={{ position: 'absolute', inset: 0, pointerEvents: 'none', bgcolor: 'common.black',
        opacity: dimmed ? (screen?.night?.level ?? 70) / 100 : 0, transition: 'opacity 1200ms' }} />
      {menu && (
        <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', bgcolor: 'rgba(0,0,0,0.35)' }}
          onPointerDown={event => event.stopPropagation()} onClick={() => setMenu(false)}>
          <Paper role="dialog" aria-label={t('menu')} sx={{ p: 2, borderRadius: 3, minWidth: 240 }} onClick={event => event.stopPropagation()}>
            <Typography variant="subtitle1" fontWeight={600} mb={1.5}>{screen?.name}</Typography>
            <Stack gap={1}>
              <Button variant="contained" onClick={exit}>{t('exit')}</Button>
              {document.fullscreenEnabled && !document.fullscreenElement && (
                <Button variant="outlined" onClick={() => { setMenu(false); void document.documentElement.requestFullscreen().catch(() => undefined); }}>
                  {t('fullscreen')}
                </Button>
              )}
              <Button onClick={() => setMenu(false)}>{t('close')}</Button>
            </Stack>
          </Paper>
        </Box>
      )}
      {!locked && <Tooltip title={t('exit')}>
        <IconButton aria-label={t('exit')} onClick={exit}
          sx={{ position: 'absolute', top: 12, right: 12, color: 'common.white', bgcolor: 'rgba(0,0,0,0.35)',
            opacity: showExit || screen === null ? 1 : 0, transition: 'opacity 300ms', '&:hover': { bgcolor: 'rgba(0,0,0,0.55)' },
            '&:focus-visible': { opacity: 1 } }}>
          <Close />
        </IconButton>
      </Tooltip>}
    </Box>
  );
}
