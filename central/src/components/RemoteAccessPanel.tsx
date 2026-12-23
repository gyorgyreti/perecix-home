import { Alert, Box, Button, Card, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, FormControlLabel, Link, Stack, Switch, Typography } from '@mui/material';
import ContentCopy from '@mui/icons-material/ContentCopy';
import PublicOutlined from '@mui/icons-material/PublicOutlined';
import Autorenew from '@mui/icons-material/Autorenew';
import qrcode from 'qrcode-generator';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, useMessages } from '@george-home/shared-ui';
import { clusterMessages } from '../clusterMessages';
import type { CentralApi, RemoteAccess } from '../data/api';
import { RemoteUsageCard } from './RemoteUsageCard';

/** The address as a QR code (drawn from the code's modules, dark on a white quiet zone). */
export function QrCode({ text, label, size = 184 }: { text: string; label: string; size?: number }) {
  const modules = useMemo(() => {
    const code = qrcode(0, 'M');
    code.addData(text);
    code.make();
    const count = code.getModuleCount();
    let path = '';
    for (let row = 0; row < count; row++) {
      for (let col = 0; col < count; col++) {
        if (code.isDark(row, col)) path += `M${col + 4} ${row + 4}h1v1h-1z`;
      }
    }
    return { count, path };
  }, [text]);
  const side = modules.count + 8; // 4 modules of quiet zone on each side
  return (
    <Box component="svg" role="img" aria-label={label} viewBox={`0 0 ${side} ${side}`} width={size} height={size}
      sx={{ display: 'block', borderRadius: 1, border: 1, borderColor: 'divider', flexShrink: 0 }} shapeRendering="crispEdges">
      <rect width={side} height={side} fill="#fff" />
      <path d={modules.path} fill="#000" />
    </Box>
  );
}

/** Admin: remote access through the relays (on/off, the home's random address with a QR code, a new address). */
export function RemoteAccessPanel({ api }: { api: CentralApi }) {
  const t = useMessages(clusterMessages);
  const [data, setData] = useState<RemoteAccess>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [confirmRotate, setConfirmRotate] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await api.getRemoteAccess!());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }, [api]);

  useEffect(() => {
    void load();
    // The relays' state changes by itself (connections come and go).
    const timer = setInterval(() => { if (!document.hidden) void load(); }, 3000);
    return () => clearInterval(timer);
  }, [load]);

  const run = async (action: () => Promise<RemoteAccess>) => {
    setBusy(true);
    setError('');
    try {
      setData(await action());
      setCopied(false);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : t('error', { message: String(reason) }));
    } finally {
      setBusy(false);
    }
  };

  if (!data) return error ? <Alert severity="error">{error}</Alert> : <Box sx={{ display: 'grid', placeItems: 'center', py: 6 }}><CircularProgress /></Box>;
  if (!data.available) return <Alert severity="info">{t('remoteNotAvailable')}</Alert>;

  const connected = data.relays.filter(relay => relay.connected).length;
  return (
    <Stack spacing={2}>
      <Card sx={{ p: { xs: 2, sm: 3 } }}>
        <Stack direction="row" spacing={1.5} alignItems="center" mb={1}>
          <PublicOutlined color={data.enabled ? 'primary' : 'disabled'} />
          <Typography variant="h6" component="h2" sx={{ flex: 1 }}>{t('remoteTitle')}</Typography>
          <FormControlLabel label={data.enabled ? t('remoteOn') : t('remoteOff')} labelPlacement="start" disabled={busy}
            control={<Switch checked={data.enabled} onChange={event => void run(() => api.setRemoteAccess!({ enabled: event.target.checked }))} />} />
        </Stack>
        <Typography color="text.secondary">{t('remoteIntro')}</Typography>
        {!data.enabled && !data.url && (
          <Box mt={2}>
            <Typography color="text.secondary" mb={2}>{t('remoteFirstTime')}</Typography>
            <Button variant="contained" disabled={busy} onClick={() => void run(() => api.setRemoteAccess!({ enabled: true }))}
              startIcon={busy ? <CircularProgress size={18} color="inherit" /> : <PublicOutlined />}>{t('remoteEnable')}</Button>
          </Box>
        )}
        {error && <Alert severity="error" sx={{ mt: 2 }} onClose={() => setError('')}>{error}</Alert>}
      </Card>
      {data.enabled && data.url && (
        <Card sx={{ p: { xs: 2, sm: 3 } }}>
          <Typography variant="h6" component="h2" mb={1.5}>{t('remoteAddress')}</Typography>
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3} alignItems={{ xs: 'flex-start', sm: 'center' }}>
            <QrCode text={data.url} label={t('remoteQr', { url: data.url })} />
            <Box sx={{ minWidth: 0 }}>
              <Link href={data.url} target="_blank" rel="noopener" sx={{ fontSize: 17, fontWeight: 600, overflowWrap: 'anywhere', fontFamily: 'monospace' }}>{data.url}</Link>
              <Stack direction="row" spacing={1} mt={1} flexWrap="wrap" useFlexGap>
                <Button size="small" startIcon={<ContentCopy />} onClick={() => {
                  void navigator.clipboard?.writeText(data.url!).then(() => setCopied(true));
                }}>{copied ? t('remoteCopied') : t('remoteCopy')}</Button>
                <Button size="small" color="warning" startIcon={<Autorenew />} disabled={busy} onClick={() => setConfirmRotate(true)}>{t('remoteRotate')}</Button>
              </Stack>
              <Typography color="text.secondary" mt={1}>{t('remoteQrHint')}</Typography>
              <Typography color="text.secondary" mt={1}>{t('remoteAddressHint')}</Typography>
            </Box>
          </Stack>
          <Typography variant="subtitle2" mt={3} mb={1}>{t('remoteRelays', { connected, total: data.relays.length })}</Typography>
          <Stack spacing={1}>
            {data.relays.map(relay => (
              <Stack key={relay.name} direction="row" spacing={1.5} alignItems="center">
                <Chip size="small" color={relay.connected ? 'success' : 'default'} variant={relay.connected ? 'filled' : 'outlined'}
                  label={relay.connected ? t('relayConnected') : t('relayDown')} />
                <Typography sx={{ fontWeight: 500 }}>{relay.name}</Typography>
                <Typography variant="body2" color="text.secondary">
                  {relay.connected ? t('relayIdle', { count: relay.idle }) : relay.error ?? ''}
                </Typography>
              </Stack>
            ))}
          </Stack>
          {connected === 0 && <Alert severity="warning" sx={{ mt: 2 }}>{t('remoteNoRelay')}</Alert>}
        </Card>
      )}
      {data.url && <RemoteUsageCard api={api} />}
      <Dialog open={confirmRotate} onClose={() => setConfirmRotate(false)} maxWidth="xs" fullWidth>
        <DialogTitle>{t('remoteRotateTitle')}</DialogTitle>
        <DialogContent><DialogContentText>{t('remoteRotateText')}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmRotate(false)}>{t('cancel')}</Button>
          <Button variant="contained" color="warning" onClick={() => {
            setConfirmRotate(false);
            void run(() => api.rotateRemoteAccess!());
          }}>{t('remoteRotateConfirm')}</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
