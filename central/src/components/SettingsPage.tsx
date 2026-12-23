import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Card, Chip, FormControlLabel, IconButton, List, ListItem, ListItemText, Snackbar, Stack, Switch, TextField, Typography } from '@mui/material';
import ArrowBack from '@mui/icons-material/ArrowBack';
import ExpandMore from '@mui/icons-material/ExpandMore';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import NotificationsOutlined from '@mui/icons-material/NotificationsOutlined';
import PersonOutline from '@mui/icons-material/PersonOutline';
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { useMessages, type AccountSummary } from '@george-home/shared-ui';
import { appMessages } from '../messages';
import type { AccessRequest, AccountDetails, AutomationsData, CentralApi, MailMessage } from '../data/api';
import { LocationCard, useAutomationText } from './AutomationsPanel';
import { currentSubscription, disablePush, enablePush, pushSupport, PushPermissionDenied } from '../data/push';
import { LevelChip, useAccountText } from './accountUi';
import { StatusChip } from './AdminPage';
import { ApiTokensSection } from './ApiTokensSection';
import { AiConnectSection } from './AiConnectSection';
import SmartToyOutlined from '@mui/icons-material/SmartToyOutlined';
import { TwoFactorSection } from './TwoFactorSection';

function Section({ icon, title, help, soon = false, children }: { icon: ReactNode; title: string; help: string; soon?: boolean; children?: ReactNode }) {
  const t = useMessages(appMessages);
  return (
    <Card component="section" aria-label={title} sx={{ p: { xs: 2, sm: 3 } }}>
      <Stack direction="row" spacing={1.5} alignItems="flex-start">
        <Box aria-hidden sx={{ color: 'text.secondary', pt: 0.25 }}>{icon}</Box>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Stack direction="row" spacing={1} alignItems="center">
            <Typography variant="h6" component="h2">{title}</Typography>
            {soon && <Chip size="small" label={t('comingSoon')} variant="outlined" />}
          </Stack>
          <Typography variant="body2" color="text.secondary" mt={0.5}>{help}</Typography>
          {children && <Box mt={2}>{children}</Box>}
        </Box>
      </Stack>
    </Card>
  );
}

interface SettingsPageProps {
  api: CentralApi;
  account: AccountSummary;
  /** Changes when the live state reports news; the requests and the mailbox are fetched again. */
  refreshKey: string;
  onBack: () => void;
  onRequestAccess: () => void;
}

/** Account settings (#/beallitasok): profile, password, notification channels and own access requests. */
export function SettingsPage({ api, account, refreshKey, onBack, onRequestAccess }: SettingsPageProps) {
  const app = useMessages(appMessages);
  const { t } = useAccountText();
  const [notice, setNotice] = useState('');
  return (
    <Box>
      <Stack direction="row" alignItems="center" spacing={1.5} mb={1}>
        <IconButton aria-label={app('backToOverview')} onClick={onBack} edge="start"><ArrowBack /></IconButton>
        <Typography variant="h4" component="h1">{app('settingsTitle')}</Typography>
      </Stack>
      <Typography color="text.secondary" mb={3}>{app('settingsIntro')}</Typography>
      {/* Two columns that fill on their own (a short card is not stretched to its taller neighbour's row): each card
          right under the one above it. */}
      <Box sx={{ columnCount: { xs: 1, md: 2 }, columnGap: 2, '& > *': { breakInside: 'avoid', mb: 2 } }}>
        <ProfileSection api={api} account={account} onSaved={() => setNotice(t('profileSaved'))} />
        <PasswordSection api={api} onSaved={() => setNotice(t('passwordChanged'))} />
        <TwoFactorSection api={api} Section={Section} />
        <NotificationSection api={api} refreshKey={refreshKey} onNotice={setNotice} />
        <RequestSection api={api} account={account} refreshKey={refreshKey} onRequestAccess={onRequestAccess} />
        {account.role === 'admin' && <SunLocationSection api={api} />}
        {/* What does not work yet (regional settings, sessions, integrations, data export) is not shown until it does. */}
        {api.listApiTokens && (
          <Section icon={<SmartToyOutlined />} title={app('ownAi')} help={app('ownAiHelp')}>
            <AiConnectSection api={api} />
          </Section>
        )}
        {api.listApiTokens && (
          <Section icon={<KeyOutlined />} title={app('apiTokens')} help={app('apiTokensHelp')}>
            <ApiTokensSection api={api} />
          </Section>
        )}
      </Box>
      <Snackbar open={!!notice} autoHideDuration={4000} onClose={() => setNotice('')} message={notice}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} />
    </Box>
  );
}

function ProfileSection({ api, account, onSaved }: { api: CentralApi; account: AccountSummary; onSaved: () => void }) {
  const app = useMessages(appMessages);
  const { t, error: describe, fieldError } = useAccountText();
  const [name, setName] = useState(account.name);
  const [email, setEmail] = useState(account.email);
  const [password, setPassword] = useState('');
  const [failure, setFailure] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const emailChanged = email.trim().toLowerCase() !== account.email;
  const dirty = name.trim() !== account.name || emailChanged;

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailure(undefined);
    try {
      await api.updateProfile({ name, email, ...(emailChanged ? { current_password: password } : {}) });
      setPassword('');
      onSaved();
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy(false);
    }
  }

  const general = failure !== undefined && !fieldError(failure, 'email') && !fieldError(failure, 'name')
    && !fieldError(failure, 'current_password') ? describe(failure) : '';
  return (
    <Section icon={<PersonOutline />} title={app('profile')} help={t('roleLabel', { role: account.role === 'admin' ? t('roleAdmin') : t('roleUser') })}>
      <Stack component="form" spacing={2} onSubmit={save} noValidate>
        {general && <Alert severity="error">{general}</Alert>}
        <TextField size="small" label={t('name')} value={name} onChange={event => setName(event.target.value)}
          error={!!fieldError(failure, 'name')} helperText={fieldError(failure, 'name')} />
        <TextField size="small" label={t('email')} type="email" value={email} onChange={event => setEmail(event.target.value)}
          error={!!fieldError(failure, 'email')} helperText={fieldError(failure, 'email')} />
        {emailChanged && (
          <TextField size="small" label={t('currentPassword')} type="password" autoComplete="current-password" value={password}
            onChange={event => setPassword(event.target.value)} error={!!fieldError(failure, 'current_password')}
            helperText={fieldError(failure, 'current_password') ?? t('currentPasswordForEmail')} />
        )}
        <Box><Button type="submit" variant="contained" disabled={busy || !dirty || (emailChanged && !password)}>{app('save')}</Button></Box>
      </Stack>
    </Section>
  );
}

function PasswordSection({ api, onSaved }: { api: CentralApi; onSaved: () => void }) {
  const app = useMessages(appMessages);
  const { t, error: describe, fieldError } = useAccountText();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [failure, setFailure] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const mismatch = repeat.length > 0 && repeat !== next;

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailure(undefined);
    try {
      await api.changePassword(current, next);
      setCurrent('');
      setNext('');
      setRepeat('');
      onSaved();
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy(false);
    }
  }

  const general = failure !== undefined && !fieldError(failure, 'current_password') && !fieldError(failure, 'new_password')
    ? describe(failure) : '';
  return (
    <Section icon={<LockOutlined />} title={app('security')} help={t('passwordHelp')}>
      <Stack component="form" spacing={2} onSubmit={save} noValidate>
        {general && <Alert severity="error">{general}</Alert>}
        <TextField size="small" label={t('currentPassword')} type="password" autoComplete="current-password" value={current}
          onChange={event => setCurrent(event.target.value)} error={!!fieldError(failure, 'current_password')}
          helperText={fieldError(failure, 'current_password')} />
        <TextField size="small" label={t('newPassword')} type="password" autoComplete="new-password" value={next}
          onChange={event => setNext(event.target.value)} error={!!fieldError(failure, 'new_password')}
          helperText={fieldError(failure, 'new_password')} />
        <TextField size="small" label={t('newPasswordRepeat')} type="password" autoComplete="new-password" value={repeat}
          onChange={event => setRepeat(event.target.value)} error={mismatch} helperText={mismatch ? t('passwordMismatch') : undefined} />
        <Box><Button type="submit" variant="outlined" disabled={busy || !current || !next || !repeat || mismatch}>{t('changePasswordButton')}</Button></Box>
      </Stack>
    </Section>
  );
}

function NotificationSection({ api, refreshKey, onNotice }: { api: CentralApi; refreshKey: string; onNotice: (text: string) => void }) {
  const app = useMessages(appMessages);
  const { t, error: describe, dateTime, codeText } = useAccountText();
  const [details, setDetails] = useState<AccountDetails>();
  const [mail, setMail] = useState<MailMessage[]>([]);
  const [subscribed, setSubscribed] = useState(false);
  const [pushProblem, setPushProblem] = useState('');
  const [failure, setFailure] = useState('');
  const [busy, setBusy] = useState(false);
  const support = pushSupport();

  const reload = useCallback(async () => {
    try {
      const [account, messages, subscription] = await Promise.all([api.getAccount(), api.getMailbox(), currentSubscription()]);
      setDetails(account);
      setMail(messages);
      setSubscribed(!!subscription);
    } catch (reason) {
      setFailure(describe(reason));
    }
  }, [api, describe]);

  useEffect(() => { void reload(); }, [reload, refreshKey]);

  const act = async (action: () => Promise<void>) => {
    setBusy(true);
    setFailure('');
    try {
      await action();
    } catch (reason) {
      setFailure(describe(reason));
    } finally {
      setBusy(false);
      await reload();
    }
  };

  const togglePush = (on: boolean) => act(async () => {
    setPushProblem('');
    if (on) {
      try {
        const subscription = await enablePush(details!.push_public_key);
        await api.subscribePush(subscription);
        if (!details!.notify_push) await api.setNotificationChannels({ push: true });
      } catch (reason) {
        if (reason instanceof PushPermissionDenied) setPushProblem(t('pushDenied'));
        else throw reason;
      }
    } else {
      const endpoint = await disablePush();
      if (endpoint) await api.unsubscribePush(endpoint);
    }
  });

  const pushHint = support === 'insecure' ? t('pushInsecure') : support === 'unsupported' ? t('pushUnsupported')
    : pushProblem || (typeof Notification !== 'undefined' && Notification.permission === 'denied' ? t('pushDenied') : '');

  return (
    <Section icon={<NotificationsOutlined />} title={app('notifications')} help={app('notificationsHelp')}>
      <Stack spacing={1.5}>
        {failure && <Alert severity="error">{failure}</Alert>}
        <Box>
          <FormControlLabel control={<Switch checked disabled />} label={t('channelInApp')} />
          <Typography variant="body2" color="text.secondary">{t('channelInAppHelp')}</Typography>
        </Box>
        <Box>
          <FormControlLabel label={t('channelEmail')} control={
            <Switch checked={!!details?.notify_email} disabled={!details || busy}
              onChange={(_, checked) => void act(async () => { await api.setNotificationChannels({ email: checked }); })} />} />
          {details && (
            <Typography variant="body2" color="text.secondary">
              {t('channelEmailHelp', { email: details.user.email })} {!details.mail_enabled && t('channelEmailMock')}
            </Typography>
          )}
        </Box>
        <Box>
          <FormControlLabel label={t('channelPush')} control={
            <Switch checked={subscribed} disabled={!details || busy || support !== 'supported'}
              onChange={(_, checked) => void togglePush(checked)} />} />
          <Typography variant="body2" color={pushHint ? 'warning.main' : 'text.secondary'}>{pushHint || t('channelPushHelp')}</Typography>
          {details && details.push_subscriptions > 0 && (
            <Typography variant="body2" color="text.secondary">{t('pushBrowsers', { count: details.push_subscriptions })}</Typography>
          )}
        </Box>
        <Box>
          <Button variant="outlined" disabled={busy} onClick={() => void act(async () => {
            await api.sendTestNotification();
            onNotice(t('testSent'));
            // Email and push are sent in the background; the mailbox shows the mail a moment later.
            window.setTimeout(() => void reload(), 1500);
          })}>{t('sendTest')}</Button>
        </Box>
        <Accordion disableGutters variant="outlined" sx={{ borderRadius: 2, '&:before': { display: 'none' } }}>
          <AccordionSummary expandIcon={<ExpandMore />}>
            <Typography fontWeight={650}>{t('mailbox')} · {mail.length}</Typography>
          </AccordionSummary>
          <AccordionDetails>
            <Typography variant="body2" color="text.secondary" mb={1}>{t('mailboxHelp')}</Typography>
            {mail.length === 0 ? <Typography color="text.secondary">{t('mailboxEmpty')}</Typography> : (
              <List dense disablePadding aria-label={t('mailbox')}>
                {mail.map(message => (
                  <ListItem key={message.id} disableGutters alignItems="flex-start" sx={{ display: 'block' }}>
                    <Stack direction="row" spacing={1} alignItems="center">
                      <Typography fontWeight={650} sx={{ flex: 1, minWidth: 0 }} noWrap title={message.subject}>{message.subject}</Typography>
                      <Chip size="small" variant="outlined"
                        color={message.status === 'failed' ? 'error' : message.status === 'sent' ? 'success' : message.status === 'queued' ? 'warning' : 'default'}
                        label={t(`mail_${message.status}`)} title={message.error ? codeText(message.error) : undefined} />
                    </Stack>
                    <Typography variant="caption" color="text.secondary">{message.to_email} · {dateTime(message.created_at)}</Typography>
                    <Typography variant="body2" sx={{ whiteSpace: 'pre-line', mt: 0.5 }}>{message.body}</Typography>
                  </ListItem>
                ))}
              </List>
            )}
          </AccordionDetails>
        </Accordion>
      </Stack>
    </Section>
  );
}

function RequestSection({ api, account, refreshKey, onRequestAccess }: {
  api: CentralApi; account: AccountSummary; refreshKey: string; onRequestAccess: () => void;
}) {
  const { t, item, error: describe, ago } = useAccountText();
  const [requests, setRequests] = useState<AccessRequest[]>([]);
  const [failure, setFailure] = useState('');

  const reload = useCallback(async () => {
    try {
      setRequests(await api.getOwnRequests());
    } catch (reason) {
      setFailure(describe(reason));
    }
  }, [api, describe]);

  useEffect(() => { void reload(); }, [reload, refreshKey]);

  if (account.role === 'admin') {
    return <Section icon={<KeyOutlined />} title={t('myRequests')} help={t('adminNoRequests')} />;
  }
  return (
    <Section icon={<KeyOutlined />} title={t('myRequests')} help={t('myRequestsHelp')}>
      {failure && <Alert severity="error" sx={{ mb: 1 }}>{failure}</Alert>}
      {requests.length === 0 ? <Typography color="text.secondary" mb={1}>{t('myRequestsEmpty')}</Typography> : (
        <List dense disablePadding aria-label={t('myRequests')} sx={{ mb: 1 }}>
          {requests.map(request => (
            <ListItem key={request.id} disableGutters secondaryAction={request.status === 'pending' ? (
              <Button size="small" onClick={() => void api.cancelRequest(request.id).then(reload, reason => setFailure(describe(reason)))}>
                {t('cancelRequest')}
              </Button>
            ) : undefined} sx={{ pr: request.status === 'pending' ? 12 : 0 }}>
              <ListItemText primary={item(request.target, request.target_name, request.device_name)}
                secondary={<Stack component="span" direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                  <LevelChip level={request.granted_level ?? request.level} />
                  <StatusChip status={request.status} />
                  <span>{ago(request.decided_at ?? request.created_at)}</span>
                </Stack>} secondaryTypographyProps={{ component: 'span' }} />
            </ListItem>
          ))}
        </List>
      )}
      <Button variant="outlined" onClick={onRequestAccess}>{t('newRequest')}</Button>
    </Section>
  );
}

/** Where sunrise and sunset are counted for (the sun triggers of the automations): the admin's setting. */
function SunLocationSection({ api }: { api: CentralApi }) {
  const [data, setData] = useState<AutomationsData | null>(null);
  const text = useAutomationText([], [], []);
  useEffect(() => {
    let alive = true;
    api.getAutomations().then(found => { if (alive) setData(found); }).catch(() => undefined);
    return () => { alive = false; };
  }, [api]);
  return data?.can_edit_location ? <LocationCard api={api} data={data} onSaved={setData} text={text} /> : null;
}
