import { Alert, Box, Button, Card, Chip, CircularProgress, Stack, Typography } from '@mui/material';
import { useCallback, useEffect, useState } from 'react';
import { defineMessages, useI18n, useMessages, type ControllerRun } from '@george-home/shared-ui';
import type { CentralApi } from '../data/api';

const messages = defineMessages({
  hu: {
    title: 'Bekapcsolási napló',
    hint: 'A vezérlő maga vezeti: mikor indult el, és meddig futott (az elmúlt 30 napban).',
    summary: '{runs} indulás, ebből {unexpected} váratlan leállás',
    running: 'fut most',
    since: '{start} óta',
    range: '{start} – {end}',
    duration: '{duration}',
    stoppedClean: 'leállították',
    stoppedUnexpected: 'váratlanul leállt',
    unexpectedHint: 'Áramszünet, a gép kikapcsolása vagy összeomlás: az utolsó életjel ideje látszik.',
    machineRestarted: 'a gép újraindult',
    empty: 'Még nincs bejegyzés.',
    offline: 'A vezérlő offline, a naplója rajta van: ha újra jelentkezik, itt látszik.',
    error: 'A napló nem tölthető be: {error}',
    more: 'Továbbiak ({count})',
    refresh: 'Frissítés',
    minutes: '{n} perc',
    hours: '{h} óra {m} perc',
    days: '{d} nap {h} óra',
    tail: 'A napló vége',
    tailHint: 'A vezérlő legutóbbi kiírásai (kulcsok és jelszavak kitakarva). Hibakereséshez.',
  },
  en: {
    title: 'Run log',
    hint: 'Kept by the controller itself: when it started and how long it ran (last 30 days).',
    summary: '{runs} starts, {unexpected} unexpected stops',
    running: 'running now',
    since: 'since {start}',
    range: '{start} – {end}',
    duration: '{duration}',
    stoppedClean: 'stopped',
    stoppedUnexpected: 'stopped unexpectedly',
    unexpectedHint: 'Power cut, machine switched off or a crash: the time of the last sign of life is shown.',
    machineRestarted: 'the machine restarted',
    empty: 'No entries yet.',
    offline: 'The controller is offline and its log is on it: it shows here once it is back.',
    error: 'The log could not be loaded: {error}',
    more: 'More ({count})',
    refresh: 'Refresh',
    minutes: '{n} min',
    hours: '{h} h {m} min',
    days: '{d} d {h} h',
    tail: 'End of the log',
    tailHint: 'What the controller printed last (keys and passwords masked). For debugging.',
  },
});

const SHOWN = 8;

/** The controller's own run log (admins), loaded from the controller through the central. */
export function ControllerRunLog({ target, online, api }: { target: string; online: boolean; api: CentralApi }) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const [runs, setRuns] = useState<ControllerRun[]>();
  const [tail, setTail] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [all, setAll] = useState(false);

  const load = useCallback(() => {
    if (!api.getControllerLog || !online) return;
    setLoading(true);
    api.getControllerLog(target)
      .then(result => { setRuns(result.runs); setTail(result.tail); setError(''); },
        reason => setError(reason instanceof Error ? reason.message : String(reason)))
      .finally(() => setLoading(false));
  }, [api, target, online]);
  useEffect(load, [load]);

  if (!api.getControllerLog) return null;
  const format = new Intl.DateTimeFormat(language === 'hu' ? 'hu-HU' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' });
  const clock = (seconds: number) => format.format(new Date(seconds * 1000));
  const length = (seconds: number) => {
    const s = Math.max(0, Math.round(seconds));
    if (s < 3600) return t('minutes', { n: Math.max(1, Math.floor(s / 60)) });
    if (s < 86400) return t('hours', { h: Math.floor(s / 3600), m: Math.floor((s % 3600) / 60) });
    return t('days', { d: Math.floor(s / 86400), h: Math.floor((s % 86400) / 3600) });
  };
  const now = Date.now() / 1000;
  const list = runs ?? [];
  const unexpected = list.filter(run => run.ended_at !== null && !run.clean).length;
  const visible = all ? list : list.slice(0, SHOWN);

  return (
    <Card sx={{ p: { xs: 2, sm: 3 } }}>
      <Stack direction="row" alignItems="center" spacing={1} mb={0.5}>
        <Typography variant="h6" component="h2" sx={{ flex: 1 }}>{t('title')}</Typography>
        {online && <Button size="small" onClick={load} disabled={loading}>{loading ? <CircularProgress size={16} /> : t('refresh')}</Button>}
      </Stack>
      <Typography variant="body2" color="text.secondary" mb={1.5}>{t('hint')}</Typography>
      {!online && runs === undefined ? (
        <Typography color="text.secondary">{t('offline')}</Typography>
      ) : error ? (
        <Alert severity="error">{t('error', { error })}</Alert>
      ) : runs === undefined ? (
        <CircularProgress size={22} />
      ) : list.length === 0 ? (
        <Typography color="text.secondary">{t('empty')}</Typography>
      ) : (
        <>
          <Typography fontWeight={500} mb={1}>{t('summary', { runs: list.length, unexpected })}</Typography>
          <Stack component="ol" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
            {visible.map((run, index) => {
              const previous = list[index + 1];
              const rebooted = run.booted_at !== null && previous?.booted_at !== null && previous !== undefined
                && Math.abs(run.booted_at - (previous.booted_at ?? 0)) > 120;
              const end = run.ended_at;
              return (
                <Box component="li" key={run.started_at} sx={{ borderLeft: 3, pl: 1.5, py: 0.25,
                  borderColor: end === null ? 'success.main' : run.clean ? 'divider' : 'warning.main' }}>
                  <Typography sx={{ fontVariantNumeric: 'tabular-nums' }}>
                    {end === null ? t('since', { start: clock(run.started_at) }) : t('range', { start: clock(run.started_at), end: clock(end) })}
                  </Typography>
                  <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                    <Typography variant="body2" color="text.secondary">{length((end ?? now) - run.started_at)}</Typography>
                    {end === null
                      ? <Chip size="small" color="success" label={t('running')} />
                      : run.clean
                        ? <Chip size="small" variant="outlined" label={t('stoppedClean')} />
                        : <Chip size="small" color="warning" variant="outlined" label={t('stoppedUnexpected')} title={t('unexpectedHint')} />}
                    {rebooted && <Typography variant="body2" color="text.secondary">· {t('machineRestarted')}</Typography>}
                  </Stack>
                </Box>
              );
            })}
          </Stack>
          {!all && list.length > SHOWN && (
            <Button size="small" sx={{ mt: 1 }} onClick={() => setAll(true)}>{t('more', { count: list.length - SHOWN })}</Button>
          )}
        </>
      )}
      {tail && (
        <Box component="details" sx={{ mt: 2 }}>
          <Box component="summary" sx={{ cursor: 'pointer', fontWeight: 500 }}>{t('tail')}</Box>
          <Typography variant="body2" color="text.secondary" my={1}>{t('tailHint')}</Typography>
          <Box component="pre" sx={{ m: 0, p: 1.5, maxHeight: 360, overflow: 'auto', bgcolor: 'action.hover', borderRadius: 1,
            fontSize: 12, lineHeight: 1.45, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{tail}</Box>
        </Box>
      )}
    </Card>
  );
}
