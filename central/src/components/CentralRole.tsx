import { Alert, AlertTitle, Box, Button, Card, CircularProgress, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, FormControlLabel, Stack, Switch, Typography } from '@mui/material';
import ReportProblemOutlined from '@mui/icons-material/ReportProblemOutlined';
import SwapHorizOutlined from '@mui/icons-material/SwapHorizOutlined';
import DownloadOutlined from '@mui/icons-material/DownloadOutlined';
import { useEffect, useState, type ReactNode } from 'react';
import { useI18n, useMessages, type ClusterInfo, type Controller } from '@george-home/shared-ui';
import { clusterMessages } from '../clusterMessages';
import type { CentralApi, ConnectionStatus } from '../data/api';

type Watched = Pick<Controller, 'name' | 'online' | 'fixed' | 'last_seen'> & { target: string };

function useNow(intervalMs = 5000) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() / 1000), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}

function useClock() {
  const { language } = useI18n();
  return (seconds: number) => {
    const date = new Date(seconds * 1000);
    const today = new Date().toDateString() === date.toDateString();
    return new Intl.DateTimeFormat(language === 'hu' ? 'hu-HU' : 'en-GB',
      today ? { timeStyle: 'medium' } : { dateStyle: 'medium', timeStyle: 'short' }).format(date);
  };
}

/** Shown on every page while the live connection is down (e.g. while the central role moves). */
export function ConnectionBanner({ status }: { status: ConnectionStatus }) {
  const t = useMessages(clusterMessages);
  if (status === 'live') return null;
  return (
    <Alert severity="warning" variant="filled" role="alert" icon={<CircularProgress size={22} color="inherit" />}
      sx={{ mb: 2, alignItems: 'center', position: 'sticky', top: { xs: 64, sm: 72 }, zIndex: 'appBar' }}>
      <AlertTitle sx={{ mb: 0 }}>{t('searchingTitle')}</AlertTitle>
      {t('searchingText')}
    </Alert>
  );
}

/**
 * The big alert of the overview: a controller that dropped out needs action now, not a small warning.
 * Admins also see when the central role moved to another controller.
 */
export function ControllerAlerts({ controllers, cluster, isAdmin, onOpen }: {
  controllers: Watched[]; cluster?: ClusterInfo; isAdmin: boolean; onOpen: (target: string) => void;
}) {
  const t = useMessages(clusterMessages);
  const clock = useClock();
  useNow();
  // A controller that never reported (just added) is not an outage; one configured or seen before is.
  const down = controllers.filter(item => !item.online && (item.fixed || item.last_seen));
  const nameOf = (id?: string | null) => controllers.find(item => item.target === id)?.name ?? id ?? '';
  const movedKey = cluster?.since ? `george-home:central-moved:${cluster.epoch}` : '';
  const [dismissed, setDismissed] = useState(() => {
    try { return movedKey ? localStorage.getItem(movedKey) === '1' : false; } catch { return false; }
  });
  useEffect(() => {
    try { setDismissed(movedKey ? localStorage.getItem(movedKey) === '1' : false); } catch { setDismissed(false); }
  }, [movedKey]);
  // The central is a role, not a machine: only an automatic takeover is news (a handover is the admin's own step).
  const moved = isAdmin && cluster?.reason === 'failover' && cluster.central && cluster.previous && cluster.since
    && Date.now() / 1000 - cluster.since < 24 * 3600 && !dismissed;

  return (
    <>
      {down.length > 0 && (
        <Alert severity="error" variant="filled" role="alert" icon={<ReportProblemOutlined sx={{ fontSize: 40 }} />}
          sx={{ mb: 3, py: 2, px: { xs: 2, sm: 3 }, '& .MuiAlert-message': { width: '100%', overflow: 'visible' }, '& .MuiAlert-icon': { mr: 2 } }}>
          <AlertTitle sx={{ fontSize: { xs: 20, sm: 24 }, fontWeight: 700, lineHeight: 1.25 }}>
            {down.length === 1 ? t('downTitleOne', { name: down[0].name }) : t('downTitleMany', { count: down.length })}
          </AlertTitle>
          <Typography sx={{ mb: 1.5 }}>{isAdmin ? t('downText') : t('downTextUser')}</Typography>
          <Stack spacing={1}>
            {down.map(item => (
              <Box key={item.target} sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap',
                bgcolor: 'rgba(255,255,255,0.14)', borderRadius: 1.5, px: 1.5, py: 1 }}>
                <Box sx={{ flex: '1 1 220px', minWidth: 0 }}>
                  <Typography fontWeight={700} sx={{ overflowWrap: 'anywhere' }}>
                    {item.name}{isAdmin && cluster?.previous === item.target && cluster.reason === 'failover' ? ` – ${t('wasCentral')}` : ''}
                  </Typography>
                  <Typography variant="body2" sx={{ opacity: 0.9 }}>
                    {item.last_seen ? t('lastSeen', { time: clock(item.last_seen) }) : t('neverSeen')}
                  </Typography>
                </Box>
                <Button variant="contained" color="inherit" onClick={() => onOpen(item.target)}
                  sx={{ color: 'error.main', bgcolor: 'common.white', '&:hover': { bgcolor: 'grey.100' } }}>{t('open')}</Button>
              </Box>
            ))}
          </Stack>
        </Alert>
      )}
      {moved && (
        <Alert severity="warning" icon={<SwapHorizOutlined />} sx={{ mb: 3 }}
          action={<Button color="inherit" size="small" onClick={() => {
            try { localStorage.setItem(movedKey, '1'); } catch { /* the banner just comes back */ }
            setDismissed(true);
          }}>{t('dismiss')}</Button>}>
          <AlertTitle>{t('takeoverTitle', { name: nameOf(cluster!.central) })}</AlertTitle>
          {t('takeoverText', { time: clock(cluster!.since!), previous: nameOf(cluster!.previous) })}
        </Alert>
      )}
    </>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <Typography component="dt" color="text.secondary">{label}</Typography>
      <Typography component="dd" sx={{ m: 0, fontWeight: 500, overflowWrap: 'anywhere' }}>{children}</Typography>
    </>
  );
}

/** Admins, on a controller's full view: its part in the central role (standby, handover, backup). */
export function CentralRoleCard({ controller, name, cluster, api, onNotice }: {
  controller: Controller; name: string; cluster: ClusterInfo; api: CentralApi; onNotice: (text: string) => void;
}) {
  const t = useMessages(clusterMessages);
  const clock = useClock();
  const now = useNow(2000);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState('');
  const node = cluster.nodes.find(item => item.id === controller.id);
  if (!node) return null;
  const isCentral = cluster.central === controller.id;
  const canHandover = !isCentral && controller.online && !!node.standby && !!node.replica_at;
  const failure = (reason: unknown) => setError(t('error', { message: reason instanceof Error ? reason.message : String(reason) }));

  const toggleStandby = async (standby: boolean) => {
    setBusy(true);
    setError('');
    try { await api.setStandby?.(controller.id, standby); } catch (reason) { failure(reason); } finally { setBusy(false); }
  };
  const handover = async () => {
    setConfirm(false);
    setBusy(true);
    setError('');
    try {
      await api.handover?.(controller.id);
      onNotice(t('handoverStarted', { name }));
    } catch (reason) {
      failure(reason);
      setBusy(false);
    }
  };

  return (
    <Card sx={{ p: { xs: 2, sm: 3 } }} component="section" aria-label={t('roleTitle')}>
      <Typography variant="h6" component="h2" mb={1.5}>{t('roleTitle')}</Typography>
      <Box component="dl" sx={{ m: 0, mb: 2, display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1.3fr)', gap: 1, columnGap: 2 }}>
        <Row label={t('roleRow')}>{isCentral ? t('roleThis') : node.standby ? t('roleStandby') : t('roleNone')}</Row>
        {isCentral && cluster.since && <Row label={t('sinceRow')}>{clock(cluster.since)}</Row>}
        <Row label={t('replicaRow')}>
          {/* replica_at comes in 30 s steps (so it does not change the state with every copy). */}
          {isCentral ? t('replicaSource') : !node.replica_at ? t('replicaNone')
            : now - node.replica_at < 60 ? t('replicaFresh') : t('replicaAgo', { seconds: Math.max(0, Math.round(now - node.replica_at)) })}
        </Row>
        <Row label={t('autoRow')}>{cluster.automatic ? t('autoOn', { seconds: cluster.failover_seconds ?? 0 }) : t('autoOff')}</Row>
      </Box>
      {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}
      <Stack spacing={1.5} alignItems="flex-start">
        <FormControlLabel disabled={busy || isCentral}
          control={<Switch checked={!!node.standby} onChange={event => void toggleStandby(event.target.checked)} />}
          label={t('standbySwitch')} />
        <Typography variant="body2" color="text.secondary">{t('standbyHint')}</Typography>
        {!isCentral && (
          <>
            <Button variant="contained" startIcon={busy ? <CircularProgress size={18} color="inherit" /> : <SwapHorizOutlined />}
              disabled={busy || !canHandover} onClick={() => setConfirm(true)}>{t('handover')}</Button>
            {!canHandover && <Typography variant="body2" color="text.secondary">{t('handoverNeedsOnline')}</Typography>}
          </>
        )}
        {isCentral && (
          <>
            <Button variant="outlined" startIcon={<DownloadOutlined />} href="/api/admin/backup" download>{t('backup')}</Button>
            <Typography variant="body2" color="text.secondary">{t('backupHint')}</Typography>
          </>
        )}
      </Stack>
      <Dialog open={confirm} onClose={() => setConfirm(false)} maxWidth="xs" fullWidth>
        <DialogTitle>{t('handoverTitle', { name })}</DialogTitle>
        <DialogContent><DialogContentText>{t('handoverDialogText')}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirm(false)}>{t('cancel')}</Button>
          <Button variant="contained" onClick={() => void handover()}>{t('handoverConfirm')}</Button>
        </DialogActions>
      </Dialog>
    </Card>
  );
}
