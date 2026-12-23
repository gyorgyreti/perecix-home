import { Box, CircularProgress, IconButton, Typography } from '@mui/material';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import CloseIcon from '@mui/icons-material/Close';
import SystemUpdateAltOutlined from '@mui/icons-material/SystemUpdateAltOutlined';
import { useEffect, useRef, useState } from 'react';
import { defineMessages, useMessages, type SoftwareUpdate } from '@george-home/shared-ui';
import type { ConnectionStatus } from '../data/api';

const messages = defineMessages({
  hu: {
    scheduled: 'Frissítés érkezik ({version}): a rendszer {time} múlva frissül',
    starting: 'A frissítés ({version}) indul…',
    updating: 'Frissítés folyamatban ({version})…',
    updatingHint: 'A központ újraindul, aztán a vezérlők is átállnak. Az oldal magától visszajön.',
    waiting: 'Még frissül: {names}',
    done: 'Sikeres frissítés: {version}',
    doneSome: 'A frissítés ({version}) kész, de ezek még a régi verzión vannak: {names}',
    close: 'Bezárás',
  },
  en: {
    scheduled: 'An update is coming ({version}): the system updates in {time}',
    starting: 'The update ({version}) is starting…',
    updating: 'Updating ({version})…',
    updatingHint: 'The central restarts, then the controllers follow. The page comes back by itself.',
    waiting: 'Still updating: {names}',
    done: 'Updated: {version}',
    doneSome: 'The update ({version}) is done, but these are still on the old version: {names}',
    close: 'Close',
  },
});

const COLORS = { scheduled: '#c62828', updating: '#1565c0', done: '#2e7d32', partial: '#ef6c00' } as const;

/**
 * The whole system's update, fixed at the top of every page: red while it counts down, blue while it runs
 * (also while the central restarts and the page has no connection), green when it is done; the green one only
 * in a tab that saw it coming.
 */
export function UpdateBanner({ update, connection }: { update: SoftwareUpdate | null | undefined; connection: ConnectionStatus }) {
  const t = useMessages(messages);
  const [now, setNow] = useState(() => Date.now() / 1000);
  const seen = useRef<string | null>(null);
  const last = useRef<SoftwareUpdate | null>(null);
  const [closed, setClosed] = useState<string | null>(null);

  if (update && update.state !== 'done') seen.current = update.version;
  if (update) last.current = update;
  const counting = update?.state === 'scheduled';
  useEffect(() => {
    if (!counting) return;
    const timer = setInterval(() => setNow(Date.now() / 1000), 250);
    return () => clearInterval(timer);
  }, [counting]);

  // While the central restarts the page loses its connection: still "updating", not "connection lost".
  const shown: SoftwareUpdate | null = connection !== 'live' && last.current && last.current.state !== 'done'
    ? { ...last.current, state: 'updating' } : update ?? null;
  if (!shown) return null;
  if (shown.state === 'done' && (seen.current !== shown.version || closed === shown.version)) return null;

  let color: string = COLORS.updating;
  let icon = <CircularProgress size={20} sx={{ color: 'inherit' }} />;
  let text: string;
  let hint: string | null = null;
  if (shown.state === 'scheduled') {
    const left = Math.max(0, Math.ceil((shown.at ?? now) - now));
    color = COLORS.scheduled;
    icon = <SystemUpdateAltOutlined />;
    text = left > 0
      ? t('scheduled', { version: shown.version, time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}` })
      : t('starting', { version: shown.version });
  } else if (shown.state === 'done') {
    const partial = (shown.waiting ?? []).length > 0;
    color = partial ? COLORS.partial : COLORS.done;
    icon = <CheckCircleOutline />;
    text = partial ? t('doneSome', { version: shown.version, names: shown.waiting!.join(', ') }) : t('done', { version: shown.version });
  } else {
    text = t('updating', { version: shown.version });
    hint = shown.state === 'finishing' && (shown.waiting ?? []).length > 0
      ? t('waiting', { names: shown.waiting!.join(', ') }) : t('updatingHint');
  }

  return (
    <Box role="status" aria-live="polite" sx={{
      bgcolor: color, color: 'common.white', px: { xs: 2, sm: 3 }, py: 1, display: 'flex', alignItems: 'center', gap: 1.5,
      transition: 'background-color 400ms',
    }}>
      <Box sx={{ display: 'grid', placeItems: 'center', flex: 'none' }}>{icon}</Box>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Typography fontWeight={700} sx={{ fontVariantNumeric: 'tabular-nums' }}>{text}</Typography>
        {hint && <Typography variant="body2" sx={{ opacity: 0.9 }}>{hint}</Typography>}
      </Box>
      {shown.state === 'done' && (
        <IconButton size="small" aria-label={t('close')} onClick={() => setClosed(shown.version)} sx={{ color: 'inherit' }}>
          <CloseIcon fontSize="small" />
        </IconButton>
      )}
    </Box>
  );
}
