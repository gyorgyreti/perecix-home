import {
  Alert, Box, Button, Card, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle,
  FormControlLabel, FormGroup, FormHelperText, FormLabel, InputAdornment, LinearProgress, MenuItem, Paper, Stack,
  Switch, TextField, Typography,
} from '@mui/material';
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useI18n, useLocalized, useMessages, type Localized, type Translate } from '../i18n';
import { ApiError, type AccountHint, type Device, type DeviceJob, type DeviceSettingsData, type SettingsField, type SettingValue } from '../types';
import { InfoList } from '../widgets/controls';
import type { AnyDeviceDefinition, HardwareInfo, SettingsFieldText } from '../widgets/definition';
import { settingsMessages } from './messages';
import { AccountFields, accountReady, type AccountValue } from './AccountFields';
import { driverAccount, driverAccountHelp, driverAccountLogin, driverAddressHint } from '../capabilities/driverData';

type T = Translate<keyof typeof settingsMessages.hu>;

export interface DeviceSettingsApi {
  load: () => Promise<DeviceSettingsData>;
  save: (values: Record<string, SettingValue>) => Promise<DeviceSettingsData>;
  runAction: (action: string, params?: Record<string, unknown>) => Promise<DeviceSettingsData>;
}

export interface DeviceSettingsPanelProps {
  definition: AnyDeviceDefinition;
  /** Live device state (its `job` shows the progress of a running action). */
  device: Device;
  online: boolean;
  name: string;
  api: DeviceSettingsApi;
  /** Tells the page whether there are unsaved changes, so leaving can be confirmed. */
  onDirtyChange?: (dirty: boolean) => void;
}

/** Signal strength in words; thresholds as usual for Zigbee/433 MHz RSSI. */
function signalQuality(dbm: number, t: T) {
  return dbm >= -60 ? t('signalExcellent') : dbm >= -75 ? t('signalGood') : t('signalWeak');
}

/** Progress or result of a maintenance action, e.g. "Pairing · Looking for the device (2/4)". */
export function JobStatus({ job }: { job: DeviceJob }) {
  const t = useMessages(settingsMessages);
  const tr = t as (key: string, vars?: Record<string, string | number>) => string;
  const action = tr(`job_${job.action}`);
  if (job.status === 'done') return <Alert severity="success" role="status">{t('jobDone', { action })}</Alert>;
  if (job.status === 'failed') {
    const reason = tr(`error_${job.error ?? 'unknown'}`);
    return <Alert severity="error" role="status">{t('jobFailed', { action, reason })}</Alert>;
  }
  const index = job.steps.indexOf(job.step);
  return (
    <Box role="status" aria-live="polite">
      <Typography variant="body2" fontWeight={600}>
        {action} · {tr(`step_${job.step}`)} ({index + 1}/{job.steps.length})
      </Typography>
      <LinearProgress variant="determinate" value={((index + 0.5) / job.steps.length) * 100} sx={{ mt: 1, borderRadius: 1 }} />
    </Box>
  );
}

interface AccountExtra {
  name?: string; given?: boolean; problem?: boolean; hints?: { account_email?: string; account_password?: string };
  /** Every device on this controller bound to the same account (this one too): a logout logs them all out. */
  devices?: { id: string; name: string }[];
}

/** A button whose action tries something on the device first (an account, an address): while it runs, it says so
 * with a spinner, as that may take a while (the maker's cloud, then the device). */
function TryButton({ label, disabled, onClick }: { label: string; disabled: boolean; onClick: () => Promise<void> }) {
  const t = useMessages(settingsMessages);
  const [working, setWorking] = useState(false);
  return (
    <Button variant="contained" disabled={disabled || working} data-testid={working ? 'settings-trying' : undefined}
      startIcon={working ? <CircularProgress size={16} color="inherit" /> : undefined}
      onClick={async () => {
        setWorking(true);
        try { await onClick(); } finally { setWorking(false); }
      }}>
      {working ? t('trying') : label}
    </Button>
  );
}

/** A device bound to its maker's account (e.g. the TP-Link ID): the account given anew (its password changed). The
 * stored one is never shown; the controller tries the new one on the device before it keeps it. */
function AccountCard({ data, driver, busy, onSave, onLogout, askCode = false, hint }: {
  data: DeviceSettingsData; driver?: string; busy: boolean; onSave: (value: AccountValue) => Promise<boolean>;
  /** Logs the controller out of the account (every device here on it). */
  onLogout: () => Promise<boolean>;
  /** The maker sent a code to check the owner (the last try failed with "verify_code"). */
  askCode?: boolean;
  /** What the last try's refusal showed: where the code went, or a captcha's picture. */
  hint?: AccountHint;
}) {
  const t = useMessages(settingsMessages);
  const { language } = useI18n();
  const own = (data.extra.account ?? {}) as AccountExtra;
  const account = driverAccount(driver, language) ?? own.name ?? '';
  const [value, setValue] = useState<AccountValue>({ username: '', password: '' });
  const login = driverAccountLogin(driver);
  // A key alone (a meter's decryption key) is told in its own words; an account in the account's.
  const word = (name: 'Title' | 'Hint' | 'Given' | 'Missing' | 'Problem' | 'Save' | 'Saved' | 'Simulated') =>
    `${login === 'key' ? 'key' : 'account'}${name}` as const;
  const [saved, setSaved] = useState(false);
  const [loggedOut, setLoggedOut] = useState<number>();
  const [asking, setAsking] = useState(false);
  const bound = own.devices ?? [];
  const canLogout = !!own.given && login !== 'key';
  return (
    <Card sx={{ p: { xs: 2, sm: 3 } }} component="section" aria-labelledby="settings-account" data-testid="account-card">
      <Typography id="settings-account" variant="h6" component="h2" mb={1}>{t(word('Title'), { account })}</Typography>
      <Typography variant="body2" color="text.secondary" mb={2}>{t(word('Hint'))}</Typography>
      <Stack spacing={2} sx={{ maxWidth: 520 }}>
        {own.problem && own.given ? <Alert severity="warning">{t(word('Problem'))}</Alert>
          : <Typography variant="body2">{own.given ? t(word('Given')) : t(word('Missing'))}</Typography>}
        {(own.hints?.account_email || (login === 'key' && own.hints?.account_password)) && (
          <Alert severity="info" data-testid="simulated-account">
            {t(word('Simulated'))}: {own.hints?.account_email && <><strong>{own.hints.account_email}</strong> / </>}<strong>{own.hints?.account_password}</strong>
          </Alert>
        )}
        {saved && <Alert severity="success" onClose={() => setSaved(false)}>{t(word('Saved'))}</Alert>}
        {loggedOut !== undefined && (
          <Alert severity="success" onClose={() => setLoggedOut(undefined)} data-testid="account-logged-out">
            {t('accountLoggedOut', { count: loggedOut })}
          </Alert>
        )}
        <AccountFields account={account} login={login} value={value} onChange={next => { setValue(next); setSaved(false); }} disabled={busy}
          askCode={askCode || !!value.code} hint={hint} help={own.given ? undefined : driverAccountHelp(driver, language)} />
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          <TryButton disabled={busy || !accountReady(value, login)}
            label={!own.given && login !== 'key' ? t('accountGive') : t(word('Save'))}
            onClick={async () => {
              setSaved(false);
              setLoggedOut(undefined);
              if (await onSave(value)) {
                setSaved(true);
                setValue({ username: '', password: '' });
              }
            }} />
          {canLogout && (
            <Button variant="outlined" color="error" disabled={busy} onClick={() => setAsking(true)} data-testid="account-logout">
              {t('accountLogout')}
            </Button>
          )}
        </Stack>
      </Stack>
      <Dialog open={asking} onClose={() => setAsking(false)} fullWidth maxWidth="xs">
        <DialogTitle>{t('accountLogoutTitle', { account })}</DialogTitle>
        <DialogContent data-testid="account-logout-dialog">
          <DialogContentText>
            {bound.length > 1 ? t('accountLogoutMany', { count: bound.length }) : t('accountLogoutOne')}
          </DialogContentText>
          {bound.length > 1 && (
            <Box component="ul" sx={{ mt: 1, mb: 0, pl: 3 }}>
              {bound.map(item => <li key={item.id}><Typography variant="body2">{item.name}</Typography></li>)}
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setAsking(false)}>{t('cancel')}</Button>
          <Button color="error" variant="contained" data-testid="account-logout-confirm" onClick={async () => {
            setAsking(false);
            setSaved(false);
            const count = Math.max(bound.length, 1);
            if (await onLogout()) setLoggedOut(count);
          }}>{t('accountLogout')}</Button>
        </DialogActions>
      </Dialog>
    </Card>
  );
}

interface AddressExtra { value?: string; simulated?: string[] }

/** A device added by its address (no discovery, e.g. a meter on a serial port): a new address given here, tried on
 * the device by its driver before it is kept. */
function AddressCard({ data, driver, busy, onSave }: {
  data: DeviceSettingsData; driver?: string; busy: boolean; onSave: (address: string) => Promise<boolean>;
}) {
  const t = useMessages(settingsMessages);
  const { language } = useI18n();
  const own = (data.extra.address ?? {}) as AddressExtra;
  const [value, setValue] = useState('');
  const [saved, setSaved] = useState(false);
  const ready = value.trim().length > 0 && value.trim().length <= 120 && value.trim() !== own.value;
  return (
    <Card sx={{ p: { xs: 2, sm: 3 } }} component="section" aria-labelledby="settings-address" data-testid="address-card">
      <Typography id="settings-address" variant="h6" component="h2" mb={1}>{t('addressTitle')}</Typography>
      <Typography variant="body2" color="text.secondary" mb={2}>{t('addressHint')}</Typography>
      <Stack spacing={2} sx={{ maxWidth: 520 }}>
        <Typography variant="body2">{t('addressNow')}: <code>{own.value}</code></Typography>
        {!!own.simulated?.length && (
          <Alert severity="info" data-testid="simulated-address">
            {t('addressSimulated')}: {own.simulated.map((item, index) => <span key={item}>{index > 0 && ', '}<strong>{item}</strong></span>)}
          </Alert>
        )}
        {saved && <Alert severity="success" onClose={() => setSaved(false)}>{t('addressSaved')}</Alert>}
        <TextField size="small" label={t('addressField')} value={value} disabled={busy} fullWidth autoComplete="off"
          helperText={driverAddressHint(driver, language)} inputProps={{ maxLength: 120, spellCheck: false }}
          onChange={event => { setValue(event.target.value); setSaved(false); }} />
        <Box>
          <TryButton disabled={busy || !ready} label={t('addressSave')}
            onClick={async () => {
              setSaved(false);
              if (await onSave(value.trim())) {
                setSaved(true);
                setValue('');
              }
            }} />
        </Box>
      </Stack>
    </Card>
  );
}

interface TvPairExtra { problem?: boolean; started?: boolean; simulated_code?: string | null }

/** A TV that forgot this controller (ATV-19): paired again in place. The TV shows a code, typed here; the device
 * stays the same (its name, automations, history). */
function TvPairCard({ data, busy, onStart, onSave }: {
  data: DeviceSettingsData; busy: boolean; onStart: () => Promise<boolean>; onSave: (code: string) => Promise<boolean>;
}) {
  const t = useMessages(settingsMessages);
  const own = (data.extra.tv_pair ?? {}) as TvPairExtra;
  const [code, setCode] = useState('');
  const [saved, setSaved] = useState(false);
  const ready = /^[0-9A-Fa-f]{6}$/.test(code.trim());
  return (
    <Card sx={{ p: { xs: 2, sm: 3 } }} component="section" aria-labelledby="settings-tv-pair" data-testid="tv-pair-card">
      <Typography id="settings-tv-pair" variant="h6" component="h2" mb={1}>{t('tvPairTitle')}</Typography>
      <Typography variant="body2" color="text.secondary" mb={2}>{t('tvPairHint')}</Typography>
      <Stack spacing={2} sx={{ maxWidth: 520 }}>
        {own.problem && !saved && <Alert severity="warning">{t('tvPairProblem')}</Alert>}
        {saved && <Alert severity="success" onClose={() => setSaved(false)}>{t('tvPairSaved')}</Alert>}
        <Box>
          <TryButton disabled={busy} label={t('tvPairStart')}
            onClick={async () => { setSaved(false); setCode(''); await onStart(); }} />
        </Box>
        {own.started && (
          <>
            <Typography variant="body2">{t('tvPairShown')}</Typography>
            {own.simulated_code && (
              <Alert severity="info" data-testid="simulated-tv-code">{t('tvPairSimulated')}: <strong>{own.simulated_code}</strong></Alert>
            )}
            <TextField size="small" label={t('tvPairCode')} value={code} disabled={busy} autoComplete="off"
              inputProps={{ maxLength: 6, spellCheck: false, 'data-testid': 'tv-pair-code' }}
              onChange={event => setCode(event.target.value.toUpperCase())} />
            <Box>
              <TryButton disabled={busy || !ready} label={t('tvPairSave')}
                onClick={async () => {
                  if (await onSave(code.trim())) {
                    setSaved(true);
                    setCode('');
                  }
                }} />
            </Box>
          </>
        )}
      </Stack>
    </Card>
  );
}

interface CameraAccountExtra { given?: boolean; problem?: boolean; hints?: { username?: string; password?: string } }

/** A camera's own account (its video's, e.g. the Tapo camera account), separate from the maker's account: given
 * here, tried on the camera, never shown. */
function CameraAccountCard({ data, busy, onSave }: {
  data: DeviceSettingsData; busy: boolean; onSave: (value: AccountValue) => Promise<boolean>;
}) {
  const t = useMessages(settingsMessages);
  const own = (data.extra.camera_account ?? {}) as CameraAccountExtra;
  const [value, setValue] = useState<AccountValue>({ username: '', password: '' });
  const [saved, setSaved] = useState(false);
  return (
    <Card sx={{ p: { xs: 2, sm: 3 } }} component="section" aria-labelledby="settings-camera-account" data-testid="camera-account-card">
      <Typography id="settings-camera-account" variant="h6" component="h2" mb={1}>{t('cameraAccountTitle')}</Typography>
      <Typography variant="body2" color="text.secondary" mb={2}>{t('cameraAccountHint')}</Typography>
      <Stack spacing={2} sx={{ maxWidth: 520 }}>
        {own.problem ? <Alert severity="warning">{t('cameraAccountProblem')}</Alert>
          : <Typography variant="body2">{own.given ? t('cameraAccountGiven') : t('cameraAccountMissing')}</Typography>}
        {own.hints?.username && (
          <Alert severity="info" data-testid="simulated-camera-account">
            {t('accountSimulated')}: <strong>{own.hints.username}</strong> / <strong>{own.hints.password}</strong>
          </Alert>
        )}
        {saved && <Alert severity="success" onClose={() => setSaved(false)}>{t('cameraAccountSaved')}</Alert>}
        <AccountFields account={t('cameraAccountName')} login="username" value={value}
          onChange={next => { setValue(next); setSaved(false); }} disabled={busy} />
        <Box>
          <TryButton disabled={busy || !accountReady(value)} label={t('cameraAccountSave')}
            onClick={async () => {
              setSaved(false);
              if (await onSave(value)) {
                setSaved(true);
                setValue({ username: '', password: '' });
              }
            }} />
        </Box>
      </Stack>
    </Card>
  );
}

function useFieldText(definition: AnyDeviceDefinition) {
  return useCallback((id: string): SettingsFieldText => {
    const own = definition.settings?.fields?.[id];
    if (own) return own;
    const both = (hu: string, en: string): Localized => ({ hu, en });
    if (id === 'power_on_behavior') {
      return {
        label: both(settingsMessages.hu.power_on_behavior, settingsMessages.en.power_on_behavior),
        help: both(settingsMessages.hu.power_on_behavior_help, settingsMessages.en.power_on_behavior_help),
        options: {
          last: both(settingsMessages.hu.power_on_last, settingsMessages.en.power_on_last),
          on: both(settingsMessages.hu.power_on_on, settingsMessages.en.power_on_on),
          off: both(settingsMessages.hu.power_on_off, settingsMessages.en.power_on_off),
        },
      };
    }
    if (id === 'auto_off_minutes') {
      return {
        label: both(settingsMessages.hu.auto_off_minutes, settingsMessages.en.auto_off_minutes),
        help: both(settingsMessages.hu.auto_off_help, settingsMessages.en.auto_off_help),
      };
    }
    return { label: { hu: id, en: id } };
  }, [definition]);
}

/** Client-side check mirroring the controller's; the controller has the final word. */
function check(field: SettingsField, value: SettingValue | string): string | undefined {
  if (field.type === 'number') {
    const number = typeof value === 'number' ? value : Number(String(value).replace(',', '.'));
    if (String(value).trim() === '' || !Number.isFinite(number)) return 'type';
    if (number < field.min || number > field.max) return 'range';
    const steps = (number - field.min) / field.step;
    if (Math.abs(steps - Math.round(steps)) > 1e-6) return 'step';
  }
  if (field.type === 'text') {
    const text = String(value).trim();
    if (!text) return 'required';
    if (text.length > field.max_length) return 'length';
    if (!/^[\x20-\x7e]*$/.test(text)) return 'ascii';
  }
  return undefined;
}

function toValue(field: SettingsField, value: SettingValue | string): SettingValue {
  if (field.type === 'number') return typeof value === 'number' ? value : Number(String(value).replace(',', '.'));
  if (field.type === 'text') return String(value).trim();
  return value;
}

function sameValue(a: SettingValue | string, b: SettingValue | string) {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** Settings tab of a device: connection and maintenance, the controller's settings form, package sections, hardware notes. */
export function DeviceSettingsPanel({ definition, device, online, name, api, onDirtyChange }: DeviceSettingsPanelProps) {
  const t = useMessages(settingsMessages);
  const tr = t as (key: string, vars?: Record<string, string | number>) => string;
  const localized = useLocalized();
  const { locale } = useI18n();
  const fieldText = useFieldText(definition);
  const [data, setData] = useState<DeviceSettingsData>();
  const [loadError, setLoadError] = useState<'offline' | 'timeout' | 'failed'>();
  const [loading, setLoading] = useState(true);
  const [draft, setDraft] = useState<Record<string, SettingValue | string>>({});
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ severity: 'success' | 'error'; text: string }>();
  const [confirm, setConfirm] = useState<string>();
  const [actionBusy, setActionBusy] = useState(false);

  const fields = useMemo(() => new Map((data?.sections ?? []).flatMap(section => section.fields).map(field => [field.id, field])), [data]);
  const changed = Object.entries(draft).filter(([id, value]) => data && !sameValue(value, data.values[id]));
  const dirty = changed.length > 0;
  const localErrors = Object.fromEntries(changed.map(([id, value]) => {
    const field = fields.get(id);
    return [id, field && check(field, value)];
  }).filter(([, error]) => error));
  const errors = { ...serverErrors, ...localErrors };

  useEffect(() => { onDirtyChange?.(dirty); }, [dirty, onDirtyChange]);
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const describeError = (reason: unknown): 'offline' | 'timeout' | 'failed' => {
    const status = reason instanceof ApiError ? reason.status : 0;
    return status === 503 ? 'offline' : status === 504 ? 'timeout' : 'failed';
  };

  const reload = useCallback(() => {
    let active = true;
    setLoading(true);
    api.load().then(result => {
      if (!active) return;
      setData(result);
      setLoadError(undefined);
    }, reason => {
      if (active) setLoadError(describeError(reason));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [api]);

  useEffect(() => reload(), [reload]);
  // The controller's view changes when an action finishes, the device comes or goes, or pairing changes.
  const jobKey = device.job ? `${device.job.id}:${device.job.status}` : '';
  const refreshKey = `${jobKey}|${online}|${device.paired}`;
  const lastRefresh = useRef(refreshKey);
  useEffect(() => {
    if (lastRefresh.current === refreshKey) return;
    lastRefresh.current = refreshKey;
    return reload();
  }, [refreshKey, reload]);

  async function save() {
    if (!data || Object.keys(localErrors).length) return;
    setSaving(true);
    setMessage(undefined);
    setServerErrors({});
    try {
      const values = Object.fromEntries(changed.map(([id, value]) => [id, toValue(fields.get(id)!, value)]));
      const result = await api.save(values);
      setData(result);
      setDraft({});
      setMessage({ severity: 'success', text: t('saved') });
    } catch (reason) {
      if (reason instanceof ApiError && reason.fieldErrors) {
        setServerErrors(reason.fieldErrors);
        setMessage({ severity: 'error', text: t('invalid') });
      } else {
        const kind = describeError(reason);
        setMessage({ severity: 'error', text: kind === 'offline' ? t('offlineLoad') : t(kind) });
      }
    } finally {
      setSaving(false);
    }
  }

  const [failedCode, setFailedCode] = useState<string>();
  const [failedHint, setFailedHint] = useState<AccountHint>();
  const runAction = useCallback(async (action: string, params?: Record<string, unknown>) => {
    setActionBusy(true);
    setMessage(undefined);
    setFailedCode(undefined);
    setFailedHint(undefined);
    try {
      setData(await api.runAction(action, params));
      return true;
    } catch (reason) {
      const code = reason instanceof ApiError ? reason.code : undefined;
      setFailedCode(code);
      setFailedHint(reason instanceof ApiError ? reason.hint : undefined);
      const known = code && `error_${code}` in settingsMessages.hu;
      setMessage({ severity: 'error', text: known ? tr(`error_${code}`) : t(describeError(reason) === 'offline' ? 'offlineLoad' : 'failed') });
      return false;
    } finally {
      setActionBusy(false);
    }
  }, [api, t, tr]);

  if (!data) {
    return (
      <Stack spacing={2}>
        {loadError ? (
          <Alert severity={loadError === 'offline' ? 'info' : 'error'}
            action={<Button color="inherit" size="small" onClick={reload}>{t('retry')}</Button>}>
            {loadError === 'offline' ? t('offlineLoad') : t(loadError)}
          </Alert>
        ) : <Typography color="text.secondary">{t('loading')}</Typography>}
        <HardwareCard definition={definition} protocol={undefined} />
      </Stack>
    );
  }

  const connection = data.connection;
  const liveJob = device.job ?? data.job;
  const genericActions = data.actions.filter(action => !action.custom);
  const jobRunning = liveJob?.status === 'running';
  const lastSeen = connection.last_seen ? new Date(connection.last_seen * 1000).toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'medium' }) : '–';

  const rows: [string, ReactNode][] = [
    [t('protocol'), tr(`protocol_${connection.protocol}`)],
    [t('controller'), connection.controller === 'cloud' ? t('controllerCloud') : t('controllerEdge')],
  ];
  if (connection.address) rows.push([t('address'), <code key="address">{connection.address}</code>]);
  rows.push([t('status'), online ? t('online') : t('offline')]);
  // IR and cloud links have nothing to pair; a TV is attached by cable or by line of sight.
  if (connection.protocol !== 'cloud' && data.kind !== 'tv') {
    rows.push([t('pairing'), connection.paired ? t('paired') : t('notPaired')]);
  }
  if (connection.signal_dbm !== null) rows.push([t('signal'), `${connection.signal_dbm} dBm · ${signalQuality(connection.signal_dbm, t)}`]);
  rows.push([t('lastSeen'), lastSeen]);
  if (connection.firmware) rows.push([t('firmware'), connection.firmware]);
  if (connection.state_source) rows.push([t('stateSource'), connection.state_source === 'reported' ? t('stateReported') : t('stateEstimated')]);
  if (connection.cec_osd_name) rows.push([t('cecName'), connection.cec_osd_name]);

  const sectionTitle = (id: string) => {
    const own = definition.settings?.sections?.[id];
    if (own) return localized(own);
    return id === 'behavior' ? t('behavior') : id;
  };

  return (
    <Stack spacing={2.5} sx={{ pb: dirty ? 10 : 0 }}>
      <Typography variant="body2" color="text.secondary">{t('storedLocally')}</Typography>
      {message && <Alert severity={message.severity} onClose={() => setMessage(undefined)}>{message.text}</Alert>}

      <Card sx={{ p: { xs: 2, sm: 3 } }} component="section" aria-labelledby="settings-connection">
        <Typography id="settings-connection" variant="h6" component="h2" mb={2}>{t('connection')}</Typography>
        {!connection.paired && <Alert severity="warning" sx={{ mb: 2 }}>{t('unpairedHint')}</Alert>}
        <Box sx={{ opacity: loading ? 0.6 : 1, transition: 'opacity 200ms' }}><InfoList rows={rows} /></Box>
        {liveJob && !liveJob.action.startsWith('learn') && <Box mt={2}><JobStatus job={liveJob} /></Box>}
        {genericActions.length > 0 && (
          <Stack direction="row" spacing={1} mt={2} flexWrap="wrap" useFlexGap>
            {genericActions.map(action => (
              <Button key={action.id} variant={action.id === 'pair' ? 'contained' : 'outlined'}
                color={action.id === 'unpair' ? 'error' : 'primary'} disabled={jobRunning || actionBusy}
                onClick={() => (action.confirm ? setConfirm(action.id) : void runAction(action.id))}>
                {tr(`action_${action.id}`)}
              </Button>
            ))}
          </Stack>
        )}
      </Card>

      {data.actions.some(action => action.id === 'account') && (
        <AccountCard data={data} driver={device.driver} busy={actionBusy || jobRunning}
          askCode={failedCode === 'verify_code'} hint={failedHint}
          onLogout={() => runAction('account_logout')}
          onSave={value => runAction('account', { username: value.username.trim(), password: value.password,
            ...(value.code?.trim() ? { code: value.code.trim() } : {}),
            ...(value.captcha?.trim() ? { captcha: value.captcha.trim() } : {}) })} />
      )}

      {data.actions.some(action => action.id === 'address') && (
        <AddressCard data={data} driver={device.driver} busy={actionBusy || jobRunning}
          onSave={address => runAction('address', { address })} />
      )}

      {data.actions.some(action => action.id === 'tv_pair') && (
        <TvPairCard data={data} busy={actionBusy || jobRunning}
          onStart={() => runAction('tv_pair_start')} onSave={code => runAction('tv_pair', { code })} />
      )}

      {data.actions.some(action => action.id === 'camera_account') && (
        <CameraAccountCard data={data} busy={actionBusy || jobRunning}
          onSave={value => runAction('camera_account', { username: value.username.trim(), password: value.password })} />
      )}

      {data.sections.length === 0 && !definition.settings?.custom?.length && (
        <Typography color="text.secondary">{t('noSettings')}</Typography>
      )}
      {data.sections.map(section => (
        <Card key={section.id} sx={{ p: { xs: 2, sm: 3 } }} component="section" aria-labelledby={`settings-${section.id}`}>
          <Typography id={`settings-${section.id}`} variant="h6" component="h2" mb={2}>{sectionTitle(section.id)}</Typography>
          <Stack spacing={2.5} sx={{ maxWidth: 520 }}>
            {section.fields.map(field => (
              <SettingInput key={field.id} field={field} text={fieldText(field.id)}
                value={draft[field.id] ?? data.values[field.id]} error={errors[field.id]} disabled={saving}
                onChange={value => {
                  setServerErrors(current => {
                    const next = { ...current };
                    delete next[field.id];
                    return next;
                  });
                  setDraft(current => ({ ...current, [field.id]: value }));
                }} />
            ))}
          </Stack>
        </Card>
      ))}

      {definition.settings?.custom?.map(section => (
        <Card key={section.id} sx={{ p: { xs: 2, sm: 3 } }} component="section" aria-labelledby={`settings-${section.id}`}>
          <Typography id={`settings-${section.id}`} variant="h6" component="h2" mb={2}>{localized(section.title)}</Typography>
          <section.Component device={device} data={data} online={online} runAction={async (action, params) => { await runAction(action, params); }} />
        </Card>
      ))}

      <HardwareCard definition={definition} protocol={connection.protocol} />

      {dirty && (
        // Sticky save bar: always reachable while there are unsaved changes.
        <Paper elevation={6} sx={{ position: 'sticky', bottom: 16, zIndex: 2, p: 1.5, pl: 2.5, borderRadius: 2,
          display: 'flex', alignItems: 'center', gap: 1, border: 1, borderColor: 'primary.main' }}>
          <Typography variant="body2" fontWeight={600} sx={{ flex: 1 }}>{t('unsaved')}</Typography>
          <Button onClick={() => { setDraft({}); setServerErrors({}); }} disabled={saving}>{t('discard')}</Button>
          <Button variant="contained" onClick={() => void save()} disabled={saving || Object.keys(localErrors).length > 0}>
            {saving ? t('saving') : t('save')}
          </Button>
        </Paper>
      )}

      <Dialog open={!!confirm} onClose={() => setConfirm(undefined)} fullWidth maxWidth="xs">
        <DialogTitle>{t('unpairTitle')}</DialogTitle>
        <DialogContent><DialogContentText>{t('unpairText', { name })}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirm(undefined)}>{t('cancel')}</Button>
          <Button color="error" variant="contained" onClick={() => {
            const action = confirm!;
            setConfirm(undefined);
            void runAction(action);
          }}>{t('confirm')}</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}

function SettingInput({ field, text, value, error, disabled, onChange }: {
  field: SettingsField; text: SettingsFieldText; value: SettingValue | string; error?: string; disabled: boolean;
  onChange: (value: SettingValue | string) => void;
}) {
  const t = useMessages(settingsMessages);
  const tr = t as (key: string, vars?: Record<string, string | number>) => string;
  const localized = useLocalized();
  const label = localized(text.label);
  const help = text.help && localized(text.help);
  const option = (id: string) => (text.options?.[id] ? localized(text.options[id]) : id);
  const errorText = error && tr(`field_${error}`, field.type === 'number'
    ? { min: field.min, max: field.max, step: field.step }
    : field.type === 'text' ? { max: field.max_length } : {});
  const helperText = errorText ?? help;

  if (field.type === 'select') {
    return (
      <TextField select label={label} value={String(value)} disabled={disabled} error={!!error} helperText={helperText}
        onChange={event => onChange(event.target.value)}>
        {field.options.map(id => <MenuItem key={id} value={id}>{option(id)}</MenuItem>)}
      </TextField>
    );
  }
  if (field.type === 'multiselect') {
    const selected = Array.isArray(value) ? value : [];
    return (
      <Box component="fieldset" sx={{ border: 0, p: 0, m: 0 }}>
        <FormLabel component="legend" sx={{ mb: 0.5 }}>{label}</FormLabel>
        <FormGroup row>
          {field.options.map(id => (
            <FormControlLabel key={id} label={option(id)} disabled={disabled} control={
              <Checkbox checked={selected.includes(id)} onChange={(_, checked) =>
                onChange(field.options.filter(item => (item === id ? checked : selected.includes(item))))} />
            } />
          ))}
        </FormGroup>
        {helperText && <FormHelperText error={!!error}>{helperText}</FormHelperText>}
      </Box>
    );
  }
  if (field.type === 'boolean') {
    return (
      <Box>
        <FormControlLabel label={label} disabled={disabled}
          control={<Switch checked={value === true} onChange={(_, checked) => onChange(checked)} />} />
        {helperText && <FormHelperText error={!!error}>{helperText}</FormHelperText>}
      </Box>
    );
  }
  if (field.type === 'text') {
    const length = String(value).length;
    return (
      <TextField label={label} value={String(value)} disabled={disabled} error={!!error}
        helperText={`${helperText ?? ''}${helperText ? ' · ' : ''}${length}/${field.max_length}`}
        slotProps={{ htmlInput: { maxLength: field.max_length + 10 } }}
        onChange={event => onChange(event.target.value)} />
    );
  }
  const unit = field.unit === 'min' ? localized({ hu: 'perc', en: 'min' }) : field.unit;
  return (
    <TextField label={label} type="number" value={String(value)} disabled={disabled} error={!!error} helperText={helperText}
      slotProps={{
        htmlInput: { min: field.min, max: field.max, step: field.step, inputMode: 'decimal' },
        input: unit ? { endAdornment: <InputAdornment position="end">{unit}</InputAdornment> } : undefined,
      }}
      onChange={event => onChange(event.target.value)} />
  );
}

/** "How does the controller reach it?" – the package's text when it is about this connection, else the protocol's. */
function HardwareCard({ definition, protocol }: { definition: AnyDeviceDefinition; protocol: string | undefined }) {
  const t = useMessages(settingsMessages);
  const localized = useLocalized();
  const both = (key: 'hw_zigbee' | 'hw_rf433' | 'hw_cloud' | 'hw_tuya_local' | 'hw_zigbee_part' | 'hw_rf433_part'): Localized =>
    ({ hu: settingsMessages.hu[key], en: settingsMessages.en[key] });
  const own = definition.hardware;
  const fits = own && (!own.protocols || !protocol || protocol === 'simulated' || own.protocols.includes(protocol));
  const info: HardwareInfo | undefined = (fits ? own : undefined)
    ?? (protocol === 'zigbee' ? { paragraphs: [both('hw_zigbee')], parts: [both('hw_zigbee_part')] }
      : protocol === 'rf433' ? { paragraphs: [both('hw_rf433')], parts: [both('hw_rf433_part')] }
        : protocol === 'cloud' ? { paragraphs: [both('hw_cloud')] }
          : protocol === 'tuya_local' ? { paragraphs: [both('hw_tuya_local')] } : undefined);
  if (!info) return null;
  return (
    <Card variant="outlined" sx={{ p: { xs: 2, sm: 3 }, bgcolor: 'action.hover' }} component="section" aria-labelledby="settings-hardware">
      <Typography id="settings-hardware" variant="h6" component="h2" mb={1.5}>
        {info.title ? localized(info.title) : t('hardwareTitle')}
      </Typography>
      <Stack spacing={1.25}>
        {info.paragraphs.map((paragraph, index) => <Typography key={index} variant="body2">{localized(paragraph)}</Typography>)}
        {info.parts && (
          <Box>
            <Typography variant="subtitle2" component="h3">{t('hardwareParts')}</Typography>
            <Box component="ul" sx={{ m: 0, mt: 0.5, pl: 2.5 }}>
              {info.parts.map((part, index) => <Typography key={index} component="li" variant="body2">{localized(part)}</Typography>)}
            </Box>
          </Box>
        )}
        {protocol === 'simulated' && <Typography variant="caption" color="text.secondary">{t('mockNote')}</Typography>}
      </Stack>
    </Card>
  );
}
