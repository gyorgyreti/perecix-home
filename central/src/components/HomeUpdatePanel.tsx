import { Alert, Box, Button, Card, CircularProgress, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, FormControlLabel, LinearProgress, Stack, Switch, Typography } from '@mui/material';
import { useCallback, useEffect, useState } from 'react';
import { ApiError, useMessages } from '@george-home/shared-ui';
import type { CentralApi, HomeUpdateAction, HomeUpdateState } from '../data/api';
import { homeUpdateMessages, type HomeUpdateKey } from '../homeUpdateMessages';

const RESULT = { updated: 'success', went_back: 'warning', refused: 'error', interrupted: 'warning' } as const;

/** Admin → Update: an installed home's own update, from the internet or from a USB stick, and how the last one ended. */
export function HomeUpdatePanel({ api }: { api: CentralApi }) {
  const t = useMessages(homeUpdateMessages);
  const [state, setState] = useState<HomeUpdateState>();
  const [failure, setFailure] = useState('');
  const [working, setWorking] = useState(false);
  const [confirm, setConfirm] = useState<HomeUpdateAction | null>(null);

  const reason = useCallback((code: string) => {
    const key = `code_${code}` as HomeUpdateKey;
    return key in homeUpdateMessages.hu ? t(key) : t('code_unknown', { code });
  }, [t]);

  const reload = useCallback(async () => {
    try {
      setState(await api.getHomeUpdate!());
    } catch {
      // The home restarts in the middle of an update: the last known state stays until it answers again.
    }
  }, [api]);
  useEffect(() => { void reload(); }, [reload]);
  const busy = !!state?.installed && (!!state.phase || !!state.download || state.stick?.state === 'looking');
  useEffect(() => {
    const timer = setInterval(() => void reload(), busy ? 2000 : 15000);
    return () => clearInterval(timer);
  }, [busy, reload]);

  const act = async (action: HomeUpdateAction, on?: boolean) => {
    setWorking(true);
    setFailure('');
    try {
      setState(await api.homeUpdate!(action, on));
    } catch (error) {
      setFailure(reason(error instanceof ApiError && error.code ? error.code : 'unknown'));
    } finally {
      setWorking(false);
    }
  };

  if (!state) return <Box sx={{ display: 'grid', placeItems: 'center', py: 6 }}><CircularProgress /></Box>;
  if (!state.installed) return null;
  const { result, stick } = state;
  const off = working || busy;
  return (
    <Stack spacing={2} sx={{ maxWidth: 720 }}>
      <Typography fontWeight={650}>{t('version', { version: state.version })}</Typography>
      <Typography color="text.secondary">{t('intro')}</Typography>
      {failure && <Alert severity="error" onClose={() => setFailure('')}>{failure}</Alert>}
      {state.failure && <Alert severity="error">{reason(state.failure)}</Alert>}
      {result && !busy && (
        <Alert severity={RESULT[result.state]} action={<Button color="inherit" size="small" onClick={() => void act('seen')}>{t('ok')}</Button>}>
          {t(`result_${result.state}`, { version: result.version ?? '', previous: result.previous ?? '' })}
          {result.code && ` ${reason(result.code)}`}
        </Alert>
      )}
      {!state.signed && <Alert severity="info">{t('unsigned')}</Alert>}
      {(state.phase || state.download) && (
        <Box role="status">
          <Typography mb={1}>{state.download ? t('downloading', { progress: state.download.progress }) : t(`phase_${state.phase!}`)}</Typography>
          <LinearProgress variant={state.download ? 'determinate' : 'indeterminate'} value={state.download?.progress} />
        </Box>
      )}
      {state.signed && (
        <>
          <Card sx={{ p: 2 }}>
            <Stack spacing={1.5} alignItems="flex-start">
              {state.available ? (
                <>
                  <Typography fontWeight={650}>{t('available', { version: state.available.version })}</Typography>
                  <Typography variant="body2" color="text.secondary">{t('size', { size: Math.round(state.available.size / 1e6) })}</Typography>
                  {state.failed_before && <Alert severity="warning">{t('failedBefore')}</Alert>}
                  <Button variant="contained" disabled={off} onClick={() => setConfirm('install')}>{t('install')}</Button>
                </>
              ) : (
                <>
                  {state.looked && <Typography>{state.looked === 'ok' ? t('newest') : reason(state.looked)}</Typography>}
                  <Button variant="outlined" disabled={off} onClick={() => void act('look')}>{t('look')}</Button>
                </>
              )}
              <Box>
                <FormControlLabel label={t('daily')} control={<Switch checked={state.daily} disabled={working} onChange={(_, on) => void act('daily', on)} />} />
                <Typography variant="body2" color="text.secondary">{t('dailyHint')}</Typography>
              </Box>
            </Stack>
          </Card>
          <Card component="section" aria-label={t('stickTitle')} sx={{ p: 2 }}>
            <Stack spacing={1.5} alignItems="flex-start">
              <Typography fontWeight={650}>{t('stickTitle')}</Typography>
              <Typography variant="body2" color="text.secondary">{t('stickHint')}</Typography>
              {stick?.state === 'looking' && <Typography role="status">{t('stickLooking')}</Typography>}
              {stick?.state === 'none' && <Alert severity="warning">{reason(stick.code ?? 'unknown')}</Alert>}
              {stick?.state === 'controllers' && <Alert severity="success">{t('stickControllers', { version: stick.version ?? '' })}</Alert>}
              {stick?.state === 'found' && <Alert severity="success">{t('stickFound', { version: stick.version ?? '' })}</Alert>}
              <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                {stick?.state === 'found' && <Button variant="contained" disabled={off} onClick={() => setConfirm('stick/install')}>{t('stickInstall')}</Button>}
                <Button variant="outlined" disabled={off} onClick={() => void act('stick')}>{t('stickLook')}</Button>
              </Stack>
            </Stack>
          </Card>
        </>
      )}
      <Dialog open={!!confirm} onClose={() => setConfirm(null)}>
        <DialogTitle>{t('confirmTitle')}</DialogTitle>
        <DialogContent><DialogContentText>{t('confirmText')}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirm(null)}>{t('cancel')}</Button>
          <Button variant="contained" onClick={() => { void act(confirm!); setConfirm(null); }}>{t('install')}</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
