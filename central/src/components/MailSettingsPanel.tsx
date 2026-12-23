import { Alert, Box, Button, Card, Chip, Divider, MenuItem, Snackbar, Stack, TextField, Typography } from '@mui/material';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import type { CentralApi, MailProvider, MailSecurity, MailSettingsData } from '../data/api';
import { useAccountText } from './accountUi';
import { GmailGuide } from './GmailGuide';

const PROVIDERS: MailProvider[] = ['off', 'gmail', 'icloud', 'outlook', 'yahoo', 'gmx', 'custom'];
const DEFAULT_PORTS: Record<MailSecurity, number> = { starttls: 587, ssl: 465, none: 25 };

interface Form {
  provider: MailProvider;
  email: string;
  host: string;
  port: string;
  security: MailSecurity;
  username: string;
  password: string;
  from_email: string;
  from_name: string;
  public_url: string;
}

function toForm(data: MailSettingsData): Form {
  const s = data.settings;
  return {
    provider: s.provider, email: s.from_email ?? '', host: s.host ?? '', port: String(s.port ?? 587),
    security: s.security ?? 'starttls', username: s.username ?? '', password: '', from_email: s.from_email ?? '',
    from_name: s.from_name ?? '', public_url: s.public_url ?? '',
  };
}

/** Admin: the account the central sends notification emails with. */
export function MailSettingsPanel({ api, adminEmail }: { api: CentralApi; adminEmail: string }) {
  const { t, error: describe, fieldError, dateTime, codeText } = useAccountText();
  const [data, setData] = useState<MailSettingsData>();
  const [form, setForm] = useState<Form>();
  const [failure, setFailure] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [testTo, setTestTo] = useState(adminEmail);
  const [testFailure, setTestFailure] = useState<unknown>();

  const load = useCallback(async () => {
    try {
      const next = await api.getMailSettings();
      setData(next);
      setForm(toForm(next));
    } catch (reason) {
      setFailure(reason);
    }
  }, [api]);

  useEffect(() => { void load(); }, [load]);

  if (!data || !form) {
    return failure ? <Alert severity="error">{describe(failure)}</Alert> : null;
  }

  const set = (changes: Partial<Form>) => setForm(current => current && { ...current, ...changes });
  const preset = form.provider !== 'off' && form.provider !== 'custom';
  const savedProvider = data.settings.provider;
  const keepsPassword = data.has_password && form.provider === savedProvider
    && (preset ? form.email.trim().toLowerCase() === data.settings.username : form.username.trim() === data.settings.username
      && form.host.trim().toLowerCase() === data.settings.host);
  const error = (field: string) => fieldError(failure, field);
  const knownFields = ['provider', 'email', 'host', 'port', 'security', 'username', 'password', 'from_email', 'from_name', 'public_url'];
  const general = failure !== undefined && !knownFields.some(field => error(field)) ? describe(failure) : '';

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!form) return;
    setBusy(true);
    setFailure(undefined);
    try {
      const common = { provider: form.provider, from_name: form.from_name, public_url: form.public_url.trim() };
      const next = await api.saveMailSettings(form.provider === 'off' ? common
        : preset ? { ...common, email: form.email, password: form.password }
          : { ...common, host: form.host, port: Number(form.port), security: form.security, username: form.username,
            password: form.password, from_email: form.from_email });
      setData(next);
      setForm(toForm(next));
      setNotice(form.provider === 'off' ? t('mailSavedOff') : t('mailSaved'));
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy(false);
    }
  }

  async function sendTest() {
    setBusy(true);
    setTestFailure(undefined);
    try {
      setData(await api.sendTestMail(testTo));
      setNotice(t('mailTestSent', { email: testTo }));
    } catch (reason) {
      setTestFailure(reason);
      void load();
    } finally {
      setBusy(false);
    }
  }

  const status = data.status;
  const statusChip = savedProvider === 'off'
    ? <Chip size="small" variant="outlined" label={t('mailStatusOff')} />
    : status.last_error
      ? <Chip size="small" color="error" variant="outlined" label={t('mailStatusError', { reason: codeText(status.last_error) })} />
      : <Chip size="small" color="success" variant="outlined" label={t('mailStatusOk')} />;

  return (
    <Stack spacing={2}>
      <Card component="section" aria-label={t('mailTitle')} sx={{ p: { xs: 2, sm: 3 } }}>
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
          <Typography variant="h6" component="h2">{t('mailTitle')}</Typography>
          {statusChip}
        </Stack>
        <Typography variant="body2" color="text.secondary" mt={0.5}>{t('mailIntro')}</Typography>
        {savedProvider !== 'off' && (
          <Typography variant="body2" color="text.secondary" mt={1}>
            {status.last_ok_at ? t('mailLastOk', { time: dateTime(status.last_ok_at) }) : ''}
            {status.last_error_at ? ` ${t('mailLastError', { time: dateTime(status.last_error_at) })}` : ''}
            {` ${t('mailCounts', { sent: status.sent, queued: status.queued, failed: status.failed })}`}
          </Typography>
        )}
        {data.held_until && (
          <Alert severity="warning" sx={{ mt: 2 }} action={
            <Button color="inherit" size="small" disabled={busy}
              onClick={() => void api.holdMail(0).then(setData, setFailure)}>{t('mailResume')}</Button>
          }>{t('mailHeld', { time: dateTime(data.held_until) })}</Alert>
        )}
        <Stack component="form" noValidate spacing={2} mt={2.5} onSubmit={save}>
          {general && <Alert severity="error">{general}</Alert>}
          <TextField select label={t('mailProvider')} value={form.provider} sx={{ maxWidth: 360 }}
            onChange={event => { setFailure(undefined); set({ provider: event.target.value as MailProvider, password: '' }); }}
            error={!!error('provider')} helperText={error('provider')}>
            {PROVIDERS.map(provider => <MenuItem key={provider} value={provider}>{t(`mailProvider_${provider}`)}</MenuItem>)}
          </TextField>
          {preset && (
            <>
              <Alert severity={form.provider === 'outlook' ? 'warning' : 'info'}>{t(`mailHelp_${form.provider as 'gmail'}`)}</Alert>
              {form.provider === 'gmail' && <GmailGuide defaultExpanded={savedProvider !== 'gmail'} />}
              <TextField label={t('email')} type="email" value={form.email} onChange={event => set({ email: event.target.value })}
                error={!!error('email')} helperText={error('email')} autoComplete="off" />
            </>
          )}
          {form.provider === 'custom' && (
            <>
              <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '2fr 1fr' } }}>
                <TextField label={t('mailHost')} value={form.host} placeholder="mail.example.com"
                  onChange={event => set({ host: event.target.value })} error={!!error('host')} helperText={error('host')} />
                <TextField label={t('mailPort')} type="number" value={form.port} onChange={event => set({ port: event.target.value })}
                  error={!!error('port')} helperText={error('port')} inputProps={{ min: 1, max: 65535 }} />
              </Box>
              <TextField select label={t('mailSecurity')} value={form.security} error={!!error('security')} helperText={error('security')}
                onChange={event => {
                  const security = event.target.value as MailSecurity;
                  // A port still at a default follows the chosen encryption.
                  const port = Object.values(DEFAULT_PORTS).map(String).includes(form.port) ? String(DEFAULT_PORTS[security]) : form.port;
                  set({ security, port });
                }}>
                {(['starttls', 'ssl', 'none'] as const).map(option => <MenuItem key={option} value={option}>{t(`mailSecurity_${option}`)}</MenuItem>)}
              </TextField>
              {form.security === 'none' && <Alert severity="warning">{t('mailInsecure')}</Alert>}
              <TextField label={t('mailUsername')} value={form.username} onChange={event => set({ username: event.target.value })}
                error={!!error('username')} helperText={error('username') ?? t('mailUsernameHelp')} autoComplete="off" />
              <TextField label={t('mailFrom')} type="email" value={form.from_email} onChange={event => set({ from_email: event.target.value })}
                error={!!error('from_email')} helperText={error('from_email') ?? t('mailFromHelp')} />
            </>
          )}
          {form.provider !== 'off' && (
            <>
              <TextField label={preset ? t('mailAppPassword') : t('password')} type="password" value={form.password}
                autoComplete="new-password" onChange={event => set({ password: event.target.value })}
                placeholder={keepsPassword ? t('mailPasswordKept') : undefined}
                error={!!error('password')} helperText={error('password') ?? (keepsPassword ? t('mailPasswordKeptHelp') : undefined)} />
              <TextField label={t('mailFromName')} value={form.from_name} placeholder="Perecix Home"
                onChange={event => set({ from_name: event.target.value })} error={!!error('from_name')} helperText={error('from_name')} />
            </>
          )}
          <TextField label={t('mailPublicUrl')} value={form.public_url} placeholder={data.default_public_url}
            onChange={event => set({ public_url: event.target.value })}
            error={!!error('public_url')} helperText={error('public_url') ?? t('mailPublicUrlHelp')} />
          <Box>
            <Button type="submit" variant="contained" disabled={busy}>{busy ? t('mailChecking') : t('mailSave')}</Button>
          </Box>
        </Stack>
      </Card>
      {savedProvider !== 'off' && (
        <Card component="section" aria-label={t('mailTestTitle')} sx={{ p: { xs: 2, sm: 3 } }}>
          <Typography variant="h6" component="h2">{t('mailTestTitle')}</Typography>
          <Typography variant="body2" color="text.secondary" mt={0.5} mb={2}>{t('mailTestHelp')}</Typography>
          <Divider sx={{ mb: 2 }} />
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} alignItems={{ sm: 'flex-start' }}>
            <TextField size="small" label={t('mailTestTo')} type="email" value={testTo} onChange={event => setTestTo(event.target.value)}
              sx={{ flex: 1, maxWidth: { sm: 360 } }} error={!!fieldError(testFailure, 'to')}
              helperText={fieldError(testFailure, 'to') ?? (testFailure ? describe(testFailure) : undefined)} />
            <Button variant="outlined" disabled={busy || !testTo.trim()} onClick={() => void sendTest()}>{t('mailTestSend')}</Button>
          </Stack>
        </Card>
      )}
      <Snackbar open={!!notice} autoHideDuration={5000} onClose={() => setNotice('')} message={notice}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} />
    </Stack>
  );
}
