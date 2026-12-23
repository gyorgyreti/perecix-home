import { Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControl, FormControlLabel, FormLabel, InputLabel, List, ListItem, ListItemButton, ListItemIcon, ListItemText, MenuItem, Radio, RadioGroup, Select, Stack, TextField, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material';
import { useEffect, useMemo, useState } from 'react';
import { useMessages, type AccessLevel, type DashboardState } from '@george-home/shared-ui';
import { appMessages } from '../messages';
import type { AccessRequest, CatalogController, CentralApi } from '../data/api';
import { useAccountText } from './accountUi';

const RANK = { view: 1, control: 2 } as const;
const rank = (level: AccessLevel | null | undefined) => (level ? RANK[level] : 0);

export interface AccessRequestPreset {
  target: string;
  deviceId?: string;
  level?: AccessLevel;
}

interface AccessRequestDialogProps {
  open: boolean;
  api: CentralApi;
  state?: DashboardState;
  preset?: AccessRequestPreset;
  onClose: () => void;
  onSent: (message: string) => void;
}

/** The user's current level on a controller or device, from the live state (which holds only what they see). */
function currentLevel(state: DashboardState | undefined, target: string, deviceId?: string): AccessLevel | null {
  if (!state) return null;
  const group = state.edges.find(edge => edge.id === target);
  if (!group) return null;
  if (!deviceId) return group.access ?? null;
  return group.devices.find(device => device.id === deviceId)?.access ?? null;
}

/** A user asks for view or control access to a whole controller or to some of its devices. */
export function AccessRequestDialog({ open, api, state, preset, onClose, onSent }: AccessRequestDialogProps) {
  const { t, level: levelLabel, item, error: describe } = useAccountText();
  const app = useMessages(appMessages);
  const [catalog, setCatalog] = useState<CatalogController[]>();
  const [requests, setRequests] = useState<AccessRequest[]>([]);
  const [target, setTarget] = useState('');
  const [scope, setScope] = useState<'controller' | 'devices'>('controller');
  const [selected, setSelected] = useState<string[]>([]);
  const [level, setLevel] = useState<AccessLevel>('view');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState('');

  useEffect(() => {
    if (!open) return;
    let active = true;
    setFailure('');
    setMessage('');
    setCatalog(undefined);
    void Promise.all([api.getCatalog(), api.getOwnRequests()]).then(([controllers, own]) => {
      if (!active) return;
      setCatalog(controllers);
      setRequests(own);
      const first = preset?.target ?? controllers[0]?.target ?? '';
      setTarget(first);
      setScope(preset?.deviceId ? 'devices' : 'controller');
      setSelected(preset?.deviceId ? [preset.deviceId] : []);
      setLevel(preset?.level ?? 'view');
    }, reason => active && setFailure(describe(reason)));
    return () => { active = false; };
  }, [open, api, preset, describe]);

  const controller = catalog?.find(entry => entry.target === target);
  const pending = useMemo(() => new Set(requests.filter(request => request.status === 'pending')
    .map(request => `${request.target}/${request.device_id ?? ''}`)), [requests]);
  const controllerName = (entry: CatalogController) => item(entry.target, entry.name);

  const controllerBlocked = rank(currentLevel(state, target)) >= rank(level) || pending.has(`${target}/`);
  const deviceBlocked = (deviceId: string) =>
    rank(currentLevel(state, target, deviceId)) >= rank(level) || pending.has(`${target}/${deviceId}`);
  const chosen = scope === 'controller' ? (controllerBlocked ? [] : [null]) : selected.filter(id => !deviceBlocked(id));

  async function send() {
    setBusy(true);
    setFailure('');
    try {
      await api.requestAccess(chosen.map(deviceId => ({ target, device_id: deviceId })), level, message.trim());
      onSent(t('requestSent'));
      onClose();
    } catch (reason) {
      setFailure(describe(reason));
    } finally {
      setBusy(false);
    }
  }

  const status = (deviceId?: string) => {
    const key = `${target}/${deviceId ?? ''}`;
    if (pending.has(key)) return <Chip size="small" color="warning" variant="outlined" label={t('alreadyRequested')} />;
    const current = currentLevel(state, target, deviceId);
    return current ? <Chip size="small" variant="outlined" label={t('alreadyHas', { level: levelLabel(current).toLowerCase() })} /> : null;
  };

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" aria-labelledby="access-request-title">
      <DialogTitle id="access-request-title">{t('requestTitle')}</DialogTitle>
      <DialogContent dividers>
        {failure && <Alert severity="error" sx={{ mb: 2 }}>{failure}</Alert>}
        {!catalog ? (
          !failure && <Box sx={{ display: 'grid', placeItems: 'center', py: 4 }}><CircularProgress /></Box>
        ) : (
          <Stack spacing={2.5}>
            <FormControl fullWidth>
              <InputLabel id="access-request-controller">{t('requestController')}</InputLabel>
              <Select labelId="access-request-controller" label={t('requestController')} value={target}
                onChange={event => { setTarget(event.target.value); setSelected([]); }}>
                {catalog.map(entry => <MenuItem key={entry.target} value={entry.target}>{controllerName(entry)}</MenuItem>)}
              </Select>
            </FormControl>
            <FormControl>
              <FormLabel id="access-request-scope">{t('requestScope')}</FormLabel>
              <RadioGroup aria-labelledby="access-request-scope" value={scope} onChange={event => setScope(event.target.value as 'controller' | 'devices')}>
                <FormControlLabel value="controller" control={<Radio />} label={
                  <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                    <span>{t('wholeController')}</span>
                    <Typography component="span" variant="body2" color="text.secondary">{t('wholeControllerHelp')}</Typography>
                    {status()}
                  </Stack>} />
                <FormControlLabel value="devices" control={<Radio />} label={t('scopeDevices')} />
              </RadioGroup>
            </FormControl>
            {scope === 'devices' && (controller?.devices.length ? (
              <List dense disablePadding sx={{ border: 1, borderColor: 'divider', borderRadius: 2, mt: -1 }}>
                {controller.devices.map(device => {
                  const blocked = deviceBlocked(device.id);
                  const checked = selected.includes(device.id) && !blocked;
                  return (
                    <ListItem key={device.id} disablePadding secondaryAction={status(device.id)}>
                      <ListItemButton disabled={blocked} onClick={() => setSelected(current =>
                        current.includes(device.id) ? current.filter(id => id !== device.id) : [...current, device.id])}>
                        <ListItemIcon sx={{ minWidth: 36 }}>
                          <Checkbox edge="start" checked={checked} tabIndex={-1} disableRipple
                            inputProps={{ 'aria-label': device.name }} />
                        </ListItemIcon>
                        <ListItemText primary={device.name} />
                      </ListItemButton>
                    </ListItem>
                  );
                })}
              </List>
            ) : <Typography color="text.secondary">{t('noDevices')}</Typography>)}
            <FormControl>
              <FormLabel id="access-request-level" sx={{ mb: 1 }}>{t('requestLevel')}</FormLabel>
              <ToggleButtonGroup exclusive value={level} aria-labelledby="access-request-level"
                onChange={(_, next: AccessLevel | null) => next && setLevel(next)}>
                {(['view', 'control'] as const).map(option => (
                  <ToggleButton key={option} value={option} sx={{ flex: 1, flexDirection: 'column', textTransform: 'none', py: 1 }}>
                    <Typography fontWeight={650}>{levelLabel(option)}</Typography>
                    <Typography variant="caption" color="text.secondary">
                      {option === 'view' ? t('levelViewHelp') : t('levelControlHelp')}
                    </Typography>
                  </ToggleButton>
                ))}
              </ToggleButtonGroup>
            </FormControl>
            <TextField label={t('requestMessage')} value={message} onChange={event => setMessage(event.target.value)}
              multiline minRows={2} inputProps={{ maxLength: 500 }} />
          </Stack>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{app('cancel')}</Button>
        <Button variant="contained" onClick={() => void send()} disabled={busy || !catalog || chosen.length === 0}>
          {t('requestSend')}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
