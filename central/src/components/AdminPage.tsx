import { Alert, Avatar, Badge, Box, Button, Card, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, Divider, FormControlLabel, IconButton, InputAdornment, List, ListItemAvatar, ListItemButton, ListItemText, Paper, Snackbar, Stack, Switch, Tab, Tabs, TextField, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material';
import ArrowBack from '@mui/icons-material/ArrowBack';
import ExpandMore from '@mui/icons-material/ExpandMore';
import Search from '@mui/icons-material/Search';
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { AccessLevel, AccountSummary, SatellitesState } from '@george-home/shared-ui';
import type { AccessRequest, AdminUser, CatalogController, CentralApi, Grant, HomeUpdateState } from '../data/api';
import { useAccountText } from './accountUi';
import { MailSettingsPanel } from './MailSettingsPanel';
import { RemoteAccessPanel } from './RemoteAccessPanel';
import { EventLogPanel } from './EventLogPanel';
import { AiPolicyPanel } from './AiPolicyPanel';
import { PluginsPanel } from './PluginsPanel';
import { HomeUpdatePanel } from './HomeUpdatePanel';
import { SatellitesPanel } from './SatellitesPanel';
import { satelliteMessages } from '../satelliteMessages';
import { homeUpdateMessages } from '../homeUpdateMessages';
import { pluginMessages } from '../pluginMessages';
import { aiMessages } from '../aiMessages';
import { useMessages } from '@george-home/shared-ui';
import type { AiStopped } from '../data/api';

export type AdminRoute = { view: 'requests' } | { view: 'users' } | { view: 'mail' } | { view: 'remote' } | { view: 'events' } | { view: 'ai' } | { view: 'plugins' } | { view: 'satellites' } | { view: 'update' } | { view: 'user'; userId: string };
type AdminTab = Exclude<AdminRoute['view'], 'user'>;

export const ADMIN_ROUTE = '#/admin';
export const ADMIN_USERS_ROUTE = '#/admin/felhasznalok';
export const ADMIN_MAIL_ROUTE = '#/admin/email';
export const ADMIN_REMOTE_ROUTE = '#/admin/tavoli-eleres';
export const ADMIN_EVENTS_ROUTE = '#/admin/esemenynaplo';
export const ADMIN_AI_ROUTE = '#/admin/ai';
export const ADMIN_PLUGINS_ROUTE = '#/admin/bovitmenyek';
export const ADMIN_SATELLITES_ROUTE = '#/admin/hangszatellitek';
export const ADMIN_UPDATE_ROUTE = '#/admin/update';
const TAB_ROUTES: Record<AdminTab, string> = { requests: ADMIN_ROUTE, users: ADMIN_USERS_ROUTE, mail: ADMIN_MAIL_ROUTE, remote: ADMIN_REMOTE_ROUTE, events: ADMIN_EVENTS_ROUTE, ai: ADMIN_AI_ROUTE, plugins: ADMIN_PLUGINS_ROUTE, satellites: ADMIN_SATELLITES_ROUTE, update: ADMIN_UPDATE_ROUTE };

export function adminUserHash(userId: string) {
  return `${ADMIN_USERS_ROUTE}/${encodeURIComponent(userId)}`;
}

/** "#/admin", "#/admin/felhasznalok" or "#/admin/felhasznalok/<user id>". */
export function readAdminRoute(hash: string): AdminRoute | undefined {
  if (hash === ADMIN_ROUTE) return { view: 'requests' };
  if (hash === ADMIN_USERS_ROUTE) return { view: 'users' };
  if (hash === ADMIN_MAIL_ROUTE) return { view: 'mail' };
  if (hash === ADMIN_REMOTE_ROUTE) return { view: 'remote' };
  if (hash === ADMIN_EVENTS_ROUTE) return { view: 'events' };
  if (hash === ADMIN_AI_ROUTE) return { view: 'ai' };
  if (hash === ADMIN_PLUGINS_ROUTE) return { view: 'plugins' };
  if (hash === ADMIN_SATELLITES_ROUTE) return { view: 'satellites' };
  if (hash === ADMIN_UPDATE_ROUTE) return { view: 'update' };
  if (hash.startsWith(`${ADMIN_USERS_ROUTE}/`)) return { view: 'user', userId: decodeURIComponent(hash.slice(ADMIN_USERS_ROUTE.length + 1)) };
  return undefined;
}

type Level = AccessLevel | 'none';
const RANK: Record<Level, number> = { none: 0, view: 1, control: 2 };
const grantKey = (target: string, deviceId: string | null) => `${target}/${deviceId ?? ''}`;

function toDraft(grants: Grant[]) {
  return Object.fromEntries(grants.map(grant => [grantKey(grant.target, grant.device_id), grant.level])) as Record<string, AccessLevel>;
}

function fromDraft(draft: Record<string, AccessLevel>): Grant[] {
  return Object.entries(draft).map(([key, level]) => {
    const slash = key.indexOf('/');
    const deviceId = key.slice(slash + 1);
    return { target: key.slice(0, slash), device_id: deviceId || null, level };
  });
}

interface AdminPageProps {
  api: CentralApi;
  route: AdminRoute;
  account: AccountSummary;
  /** Changes when the live state reports news (new requests or notifications): the lists are fetched again. */
  refreshKey: string;
  onNavigate: (hash: string) => void;
  onBack: () => void;
  /** The emergency stop's state (the AI access tab). */
  aiStopped?: AiStopped;
  /** The voice satellites' live state, and the rooms (tags) the devices are in. */
  satellites?: SatellitesState;
  rooms?: string[];
}

/** Admin page: open access requests, users, and each user's role and access. */
export function AdminPage({ api, route, account, refreshKey, onNavigate, onBack, aiStopped = null, satellites, rooms = [] }: AdminPageProps) {
  const { t, error: describe } = useAccountText();
  const at = useMessages(aiMessages);
  const pt = useMessages(pluginMessages);
  const st = useMessages(satelliteMessages);
  const ut = useMessages(homeUpdateMessages);
  const [update, setUpdate] = useState<HomeUpdateState>();
  const [users, setUsers] = useState<AdminUser[]>();
  const [requests, setRequests] = useState<AccessRequest[]>();
  const [catalog, setCatalog] = useState<CatalogController[]>();
  const [failure, setFailure] = useState('');
  const [notice, setNotice] = useState('');

  const reload = useCallback(async () => {
    try {
      const [nextUsers, nextRequests, nextCatalog] = await Promise.all([api.getUsers(), api.getAllRequests(), api.getCatalog()]);
      setUsers(nextUsers);
      setRequests(nextRequests);
      setCatalog(nextCatalog);
      setFailure('');
    } catch (reason) {
      setFailure(describe(reason));
    }
  }, [api, describe]);

  useEffect(() => { void reload(); }, [reload, refreshKey]);

  // Only an installed home has a page for its own update; a mark on its tab when there is a new version.
  useEffect(() => { void api.getHomeUpdate?.().then(setUpdate, () => undefined); }, [api, refreshKey]);

  const pendingCount = requests?.filter(request => request.status === 'pending').length ?? 0;
  const run = async (action: () => Promise<unknown>, done?: string) => {
    try {
      await action();
      if (done) setNotice(done);
    } catch (reason) {
      setFailure(describe(reason));
    } finally {
      await reload();
    }
  };

  const decide: Decide = (id, approve, level) =>
    run(() => api.decideRequest(id, approve, level), t(approve ? 'status_approved' : 'status_rejected'));

  const loading = !users || !requests || !catalog;
  let content;
  if (loading) {
    content = failure ? null : <Box sx={{ display: 'grid', placeItems: 'center', py: 6 }}><CircularProgress /></Box>;
  } else if (route.view === 'user') {
    const user = users.find(item => item.id === route.userId);
    content = user ? (
      <UserEditor key={user.id} api={api} user={user} self={user.id === account.id} catalog={catalog}
        requests={requests.filter(request => request.user_id === user.id && request.status === 'pending')}
        onBack={() => onNavigate(ADMIN_USERS_ROUTE)} run={run} onDecide={decide}
        onDelete={() => void run(() => api.deleteUser(user.id), t('userDeleted')).then(() => onNavigate(ADMIN_USERS_ROUTE))} />
    ) : <Typography>{t('userNotFound')}</Typography>;
  } else if (route.view === 'mail') {
    content = <MailSettingsPanel api={api} adminEmail={account.email} />;
  } else if (route.view === 'remote') {
    content = <RemoteAccessPanel api={api} />;
  } else if (route.view === 'events') {
    content = <EventLogPanel api={api} />;
  } else if (route.view === 'plugins') {
    content = <PluginsPanel api={api} refreshKey={refreshKey} />;
  } else if (route.view === 'update') {
    content = <HomeUpdatePanel api={api} />;
  } else if (route.view === 'satellites') {
    content = <SatellitesPanel api={api} satellites={satellites} users={users} rooms={rooms} self={account.id} />;
  } else if (route.view === 'ai') {
    content = <AiPolicyPanel api={api} stopped={aiStopped} />;
  } else if (route.view === 'users') {
    content = <UserList users={users} self={account.id} onOpen={id => onNavigate(adminUserHash(id))} />;
  } else {
    content = <RequestList requests={requests} onDecide={decide} onOpenUser={id => onNavigate(adminUserHash(id))} />;
  }

  return (
    <Box>
      <Stack direction="row" alignItems="center" spacing={1.5} mb={1}>
        <IconButton aria-label={t('backToUsers')} onClick={route.view === 'user' ? () => onNavigate(ADMIN_USERS_ROUTE) : onBack} edge="start">
          <ArrowBack />
        </IconButton>
        <Typography variant="h4" component="h1">{t('adminTitle')}</Typography>
      </Stack>
      <Typography color="text.secondary" mb={2}>{t('adminIntro')}</Typography>
      {route.view !== 'user' && (
        <Tabs value={route.view} variant="scrollable" allowScrollButtonsMobile
          onChange={(_, next: AdminTab) => onNavigate(TAB_ROUTES[next])}
          sx={{ mb: 3, borderBottom: 1, borderColor: 'divider' }}>
          <Tab value="requests" label={
            <Badge color="error" badgeContent={pendingCount} sx={{ '& .MuiBadge-badge': { right: -12 } }}>{t('tabRequests')}</Badge>} />
          <Tab value="users" label={t('tabUsers')} />
          <Tab value="mail" label={t('tabMail')} />
          {api.getRemoteAccess && <Tab value="remote" label={t('tabRemote')} />}
          {api.getEvents && <Tab value="events" label={t('tabEvents')} />}
          {api.getAiPolicy && <Tab value="ai" label={at('tab')} />}
          {api.getPlugins && <Tab value="plugins" label={pt('tab')} />}
          {api.addSatellite && <Tab value="satellites" label={st('tab')} />}
          {(update?.installed || route.view === 'update') && <Tab value="update" label={
            <Badge color="primary" variant="dot" invisible={!update?.installed || !update.available}>{ut('tab')}</Badge>} />}
        </Tabs>
      )}
      {failure && <Alert severity="error" onClose={() => setFailure('')} sx={{ mb: 2 }}>{failure}</Alert>}
      {content}
      <Snackbar open={!!notice} autoHideDuration={4000} onClose={() => setNotice('')} message={notice}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} />
    </Box>
  );
}

type Run = (action: () => Promise<unknown>, done?: string) => Promise<void>;

type Decide = (id: string, approve: boolean, level?: AccessLevel) => Promise<void>;

function RequestCard({ request, onDecide, onOpenUser }: { request: AccessRequest; onDecide: Decide; onOpenUser?: (id: string) => void }) {
  const { t, level: levelLabel, item, ago } = useAccountText();
  const [grant, setGrant] = useState<AccessLevel>(request.level);
  const [busy, setBusy] = useState(false);
  const decide = (approve: boolean) => {
    setBusy(true);
    void onDecide(request.id, approve, approve ? grant : undefined).finally(() => setBusy(false));
  };
  const name = item(request.target, request.target_name, request.device_name);
  return (
    <Card component="article" aria-label={`${request.user_name}: ${name}`} sx={{ p: 2 }}>
      <Stack spacing={1.5}>
        <Stack direction="row" spacing={1.5} alignItems="flex-start">
          <Avatar sx={{ bgcolor: 'primary.main', width: 36, height: 36, fontSize: 15 }}>{request.user_name.slice(0, 1).toUpperCase()}</Avatar>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography fontWeight={650}>
              {onOpenUser ? <Box component="button" type="button" onClick={() => onOpenUser(request.user_id)}
                sx={{ all: 'unset', cursor: 'pointer', '&:hover, &:focus-visible': { textDecoration: 'underline' } }}>{request.user_name}</Box>
                : request.user_name}
              <Typography component="span" color="text.secondary" fontWeight={400}> · {request.user_email}</Typography>
            </Typography>
            <Typography>{request.device_id ? name : `${name} – ${t('wholeController').toLowerCase()}`}</Typography>
            <Typography variant="body2" color="text.secondary">
              {t('requestedLevel', { level: levelLabel(request.level).toLowerCase() })} · {ago(request.created_at)}
            </Typography>
            {request.message && <Typography variant="body2" sx={{ mt: 0.5, fontStyle: 'italic' }}>„{request.message}”</Typography>}
          </Box>
        </Stack>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }}>
          <Typography variant="body2" color="text.secondary">{t('grantAs')}:</Typography>
          <ToggleButtonGroup size="small" exclusive value={grant} onChange={(_, next: AccessLevel | null) => next && setGrant(next)}
            aria-label={t('grantAs')}>
            <ToggleButton value="view">{levelLabel('view')}</ToggleButton>
            <ToggleButton value="control">{levelLabel('control')}</ToggleButton>
          </ToggleButtonGroup>
          <Box sx={{ flex: 1 }} />
          <Stack direction="row" spacing={1}>
            <Button color="error" disabled={busy} onClick={() => decide(false)}>{t('reject')}</Button>
            <Button variant="contained" disabled={busy} onClick={() => decide(true)}>{t('approve')}</Button>
          </Stack>
        </Stack>
      </Stack>
    </Card>
  );
}

function RequestList({ requests, onDecide, onOpenUser }: { requests: AccessRequest[]; onDecide: Decide; onOpenUser: (id: string) => void }) {
  const { t, level: levelLabel, item, dateTime } = useAccountText();
  const pending = requests.filter(request => request.status === 'pending');
  const past = requests.filter(request => request.status !== 'pending').slice(0, 30);
  return (
    <Stack spacing={3}>
      <Box component="section" aria-label={t('pendingRequests')}>
        <Typography variant="h6" component="h2" mb={1.5}>{t('pendingRequests')}</Typography>
        {pending.length === 0 ? <Typography color="text.secondary">{t('noPendingRequests')}</Typography> : (
          <Stack spacing={1.5}>{pending.map(request => <RequestCard key={request.id} request={request} onDecide={onDecide} onOpenUser={onOpenUser} />)}</Stack>
        )}
      </Box>
      {past.length > 0 && (
        <Box component="section" aria-label={t('pastRequests')}>
          <Typography variant="h6" component="h2" mb={1.5}>{t('pastRequests')}</Typography>
          <Paper variant="outlined">
            <List dense disablePadding>
              {past.map((request, index) => (
                <Box key={request.id}>
                  {index > 0 && <Divider component="li" />}
                  <ListItemButton onClick={() => onOpenUser(request.user_id)}>
                    <ListItemText
                      primary={`${request.user_name} · ${item(request.target, request.target_name, request.device_name)}`}
                      secondary={`${levelLabel(request.granted_level ?? request.level)} · ${request.decided_by_name
                        ? t('decidedBy', { name: request.decided_by_name, time: dateTime(request.decided_at ?? request.created_at) })
                        : dateTime(request.decided_at ?? request.created_at)}`} />
                    <StatusChip status={request.status} />
                  </ListItemButton>
                </Box>
              ))}
            </List>
          </Paper>
        </Box>
      )}
    </Stack>
  );
}

export function StatusChip({ status }: { status: AccessRequest['status'] }) {
  const { t } = useAccountText();
  const color = status === 'approved' ? 'success' : status === 'rejected' ? 'error' : status === 'pending' ? 'warning' : 'default';
  return <Chip size="small" variant="outlined" color={color} label={t(`status_${status}`)} sx={{ ml: 1, flexShrink: 0 }} />;
}

function accessSummary(user: AdminUser, t: ReturnType<typeof useAccountText>['t']) {
  if (user.role === 'admin') return t('accessAll');
  const controllers = user.grants.filter(grant => !grant.device_id).length;
  const devices = user.grants.length - controllers;
  return user.grants.length ? t('accessSummary', { controllers, devices }) : t('accessNone');
}

function UserList({ users, self, onOpen }: { users: AdminUser[]; self: string; onOpen: (id: string) => void }) {
  const { t } = useAccountText();
  const [query, setQuery] = useState('');
  const shown = users.filter(user => `${user.name} ${user.email}`.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <Stack spacing={2}>
      <TextField size="small" placeholder={t('searchUsers')} value={query} onChange={event => setQuery(event.target.value)}
        inputProps={{ 'aria-label': t('searchUsers') }}
        InputProps={{ startAdornment: <InputAdornment position="start"><Search fontSize="small" /></InputAdornment> }}
        sx={{ maxWidth: 420 }} />
      <Paper variant="outlined">
        <List disablePadding aria-label={t('tabUsers')}>
          {shown.map((user, index) => (
            <Box key={user.id}>
              {index > 0 && <Divider component="li" />}
              <ListItemButton onClick={() => onOpen(user.id)} aria-label={t('editAccess', { name: user.name })}>
                <ListItemAvatar>
                  <Avatar sx={{ bgcolor: user.role === 'admin' ? 'primary.main' : 'grey.500' }}>{user.name.slice(0, 1).toUpperCase()}</Avatar>
                </ListItemAvatar>
                <ListItemText
                  primary={<>{user.name}{user.id === self && <Typography component="span" color="text.secondary"> ({t('you')})</Typography>}</>}
                  secondary={<>{user.email}<Box component="span" sx={{ display: 'block' }}>{accessSummary(user, t)}</Box></>} />
                <Stack direction="row" spacing={1} alignItems="center" sx={{ ml: 1 }}>
                  {user.pending_requests > 0 && <Chip size="small" color="warning" label={t('userPending', { count: user.pending_requests })} />}
                  <Chip size="small" variant={user.role === 'admin' ? 'filled' : 'outlined'} color={user.role === 'admin' ? 'primary' : 'default'}
                    label={user.role === 'admin' ? t('roleAdmin') : t('roleUser')} />
                </Stack>
              </ListItemButton>
            </Box>
          ))}
        </List>
      </Paper>
    </Stack>
  );
}

function LevelToggle({ value, inheritedFrom, onChange, label }: {
  value: Level; inheritedFrom: Level; onChange: (level: Level) => void; label: string;
}) {
  const { t, level: levelLabel } = useAccountText();
  // The device shows its effective level; levels the controller already gives are marked as inherited.
  const effective = RANK[inheritedFrom] > RANK[value] ? inheritedFrom : value;
  return (
    <ToggleButtonGroup size="small" exclusive value={effective} aria-label={label}
      onChange={(_, next: Level | null) => next && onChange(RANK[next] <= RANK[inheritedFrom] ? 'none' : next)}>
      {(['none', 'view', 'control'] as const).map(option => (
        <ToggleButton key={option} value={option} sx={{ px: 1.5, textTransform: 'none' }}
          title={option !== 'none' && RANK[option] <= RANK[inheritedFrom] ? t('inherited') : undefined}>
          {option === 'none' ? t('levelNone') : levelLabel(option)}
        </ToggleButton>
      ))}
    </ToggleButtonGroup>
  );
}

function ControllerAccess({ controller, draft, onChange }: {
  controller: CatalogController; draft: Record<string, AccessLevel>; onChange: (key: string, level: Level) => void;
}) {
  const { t, item, level: levelLabel } = useAccountText();
  const own = (draft[grantKey(controller.target, null)] ?? 'none') as Level;
  const deviceGrants = controller.devices.filter(device => draft[grantKey(controller.target, device.id)]).length;
  const [expanded, setExpanded] = useState(deviceGrants > 0);
  const name = item(controller.target, controller.name);
  return (
    <Paper variant="outlined" component="section" aria-label={name} sx={{ p: 1.5 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography fontWeight={650} noWrap>{name}</Typography>
          <Typography variant="body2" color="text.secondary">{t('wholeController')}</Typography>
        </Box>
        <LevelToggle value={own} inheritedFrom="none" label={`${name}: ${t('wholeController')}`}
          onChange={level => onChange(grantKey(controller.target, null), level)} />
      </Stack>
      {controller.devices.length > 0 && (
        <>
          <Button size="small" color="inherit" onClick={() => setExpanded(value => !value)} sx={{ mt: 1 }}
            endIcon={<ExpandMore sx={{ transform: expanded ? 'rotate(180deg)' : 'none', transition: 'transform 200ms' }} />}>
            {t('devicesToggle', { count: controller.devices.length })}
          </Button>
          <Collapse in={expanded}>
            <Stack divider={<Divider flexItem />} sx={{ mt: 1, pl: { sm: 2 } }}>
              {controller.devices.map(device => {
                const key = grantKey(controller.target, device.id);
                const value = (draft[key] ?? 'none') as Level;
                return (
                  <Stack key={device.id} sx={{ py: 1 }}>
                  <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }}>
                    <Box sx={{ flex: 1, minWidth: 0 }}>
                      <Typography noWrap>{device.name}</Typography>
                      {own !== 'none' && RANK[own] >= RANK[value] && (
                        <Typography variant="caption" color="text.secondary">{levelLabel(own)} · {t('inherited')}</Typography>
                      )}
                    </Box>
                    <LevelToggle value={value} inheritedFrom={own} label={`${name}: ${device.name}`} onChange={level => onChange(key, level)} />
                    </Stack>
                    {(device.channels ?? []).map(channel => {
                      const channelKey = grantKey(controller.target, `${device.id}#${channel.index}`);
                      const channelName = channel.name || t('channelAccess', { n: channel.index });
                      const inherited = RANK[value] >= RANK[own] ? value : own;
                      return (
                        <Stack key={channel.index} direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }} sx={{ pl: 3, py: 0.5 }}>
                          <Box sx={{ flex: 1, minWidth: 0 }}>
                            <Typography variant="body2" noWrap>{channelName}</Typography>
                          </Box>
                          <LevelToggle value={(draft[channelKey] ?? 'none') as Level} inheritedFrom={inherited}
                            label={`${name}: ${device.name}: ${channelName}`} onChange={level => onChange(channelKey, level)} />
                        </Stack>
                      );
                    })}
                  </Stack>
                );
              })}
            </Stack>
          </Collapse>
        </>
      )}
    </Paper>
  );
}

function UserEditor({ api, user, self, catalog, requests, onBack, run, onDecide, onDelete }: {
  api: CentralApi; user: AdminUser; self: boolean; catalog: CatalogController[]; requests: AccessRequest[];
  onBack: () => void; run: Run; onDecide: Decide; onDelete: () => void;
}) {
  const { t, dateTime } = useAccountText();
  const saved = useMemo(() => toDraft(user.grants), [user.grants]);
  const [draft, setDraft] = useState(saved);
  const [busy, setBusy] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const dirty = JSON.stringify(Object.entries(draft).sort()) !== JSON.stringify(Object.entries(saved).sort());
  // Every tag in use (once whatever its case), and those only a grant still remembers.
  const tags = useMemo(() => {
    const found = new Map<string, string>();
    for (const controller of catalog) for (const device of controller.devices) for (const tag of device.tags ?? []) {
      if (!found.has(tag.toLocaleLowerCase())) found.set(tag.toLocaleLowerCase(), tag);
    }
    for (const key of Object.keys(draft)) if (key.startsWith('#tag/') && !found.has(key.slice(5))) found.set(key.slice(5), key.slice(5));
    return [...found.values()].sort((a, b) => a.localeCompare(b));
  }, [catalog, draft]);

  // A save elsewhere (or an approved request) updates the saved grants; an untouched draft follows them.
  useEffect(() => { if (!dirty) setDraft(saved); }, [saved]); // eslint-disable-line react-hooks/exhaustive-deps

  const change = (key: string, level: Level) => setDraft(current => {
    const next = { ...current };
    if (level === 'none') delete next[key];
    else next[key] = level;
    // A device grant no higher than its controller's is redundant.
    const controllerKey = `${key.slice(0, key.indexOf('/'))}/`;
    const controllerLevel = next[controllerKey];
    if (controllerLevel) {
      for (const [other, otherLevel] of Object.entries(next)) {
        if (other !== controllerKey && other.startsWith(controllerKey) && RANK[otherLevel] <= RANK[controllerLevel]) delete next[other];
      }
    }
    return next;
  });

  const save = async () => {
    setBusy(true);
    await run(() => api.setUserAccess(user.id, fromDraft(draft)), t('accessSaved'));
    setBusy(false);
  };

  return (
    <Stack spacing={2.5}>
      <Stack direction="row" spacing={2} alignItems="center">
        <Avatar sx={{ width: 56, height: 56, bgcolor: user.role === 'admin' ? 'primary.main' : 'grey.500', fontSize: 24 }}>
          {user.name.slice(0, 1).toUpperCase()}
        </Avatar>
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="h5" component="h2" noWrap>{user.name}{self && ` (${t('you')})`}</Typography>
          <Typography color="text.secondary" noWrap>{user.email}</Typography>
          <Typography variant="body2" color="text.secondary">{t('memberSince', { date: dateTime(user.created_at) })}</Typography>
        </Box>
        <Box sx={{ flex: 1 }} />
        <Button onClick={() => (dirty ? setLeaving(true) : onBack())}>{t('backToUsers')}</Button>
      </Stack>
      {requests.length > 0 && (
        <Stack spacing={1.5} component="section" aria-label={t('pendingRequests')}>
          <Typography variant="h6" component="h3">{t('pendingRequests')}</Typography>
          {requests.map(request => <RequestCard key={request.id} request={request} onDecide={onDecide} />)}
        </Stack>
      )}
      <Card component="section" aria-label={t('roleSection')} sx={{ p: 2 }}>
        <Typography variant="h6" component="h3">{t('roleSection')}</Typography>
        <FormControlLabel sx={{ mt: 1 }} label={t('adminSwitch')} control={
          <Switch checked={user.role === 'admin'} disabled={self || busy}
            onChange={(_, checked) => void run(() => api.setUserRole(user.id, checked ? 'admin' : 'user'), t('roleSaved'))} />} />
        <Typography variant="body2" color="text.secondary">{self ? t('ownRoleHint') : t('adminSwitchHelp')}</Typography>
      </Card>
      <Card component="section" aria-label={t('accessSection')} sx={{ p: 2 }}>
        <Stack direction="row" alignItems="center" spacing={1} mb={0.5}>
          <Typography variant="h6" component="h3" sx={{ flex: 1 }}>{t('accessSection')}</Typography>
          <Button size="small" color="error" disabled={Object.keys(draft).length === 0} onClick={() => setDraft({})}>{t('revokeAll')}</Button>
        </Stack>
        <Typography variant="body2" color="text.secondary" mb={2}>{t('accessHelp')}</Typography>
        {user.role === 'admin' && <Alert severity="info" sx={{ mb: 2 }}>{t('adminHasAll')}</Alert>}
        <Stack spacing={1.5}>
          {catalog.map(controller => <ControllerAccess key={controller.target} controller={controller} draft={draft} onChange={change} />)}
        </Stack>
      </Card>
      <Card component="section" aria-label={t('tagsSection')} sx={{ p: 2 }}>
        <Typography variant="h6" component="h3">{t('tagsSection')}</Typography>
        <Typography variant="body2" color="text.secondary" mb={2}>{t('tagsHelp')}</Typography>
        {tags.length === 0 ? <Typography variant="body2" color="text.secondary">{t('noTags')}</Typography> : (
          <Stack divider={<Divider flexItem />}>
            {tags.map(tag => {
              const key = grantKey('#tag', tag.toLocaleLowerCase());
              return (
                <Stack key={tag} direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }} sx={{ py: 1 }}>
                  <Box sx={{ flex: 1, minWidth: 0 }}><Chip size="small" label={tag} /></Box>
                  <LevelToggle value={(draft[key] ?? 'none') as Level} inheritedFrom="none" label={`${t('tagsSection')}: ${tag}`}
                    onChange={level => change(key, level)} />
                </Stack>
              );
            })}
          </Stack>
        )}
      </Card>
      {dirty && (
        <Paper elevation={6} role="region" aria-label={t('unsaved')} sx={{
          position: 'sticky', bottom: 16, zIndex: 2, p: 1.5, pl: 2.5, borderRadius: 2,
          display: 'flex', alignItems: 'center', gap: 1, border: 1, borderColor: 'primary.main' }}>
          <Typography variant="body2" fontWeight={600} sx={{ flex: 1 }}>{t('unsaved')}</Typography>
          <Button onClick={() => setDraft(saved)} disabled={busy}>{t('discard')}</Button>
          <Button variant="contained" onClick={() => void save()} disabled={busy}>{t('saveAccess')}</Button>
        </Paper>
      )}
      {!self && api.resetTwoFactor && (
        <Card component="section" aria-label={t('twoFactorReset')} sx={{ p: 2 }}>
          <Typography variant="h6" component="h3">{t('twoFactorReset')}</Typography>
          <Typography variant="body2" color="text.secondary" mt={0.5} mb={1.5}>{t('twoFactorResetHelp')}</Typography>
          <Button variant="outlined" onClick={() => void run(() => api.resetTwoFactor!(user.id), t('twoFactorResetDone'))}>
            {t('twoFactorReset')}
          </Button>
        </Card>
      )}
      {api.forgetAssistant && (
        <Card component="section" aria-label={t('assistantForget')} sx={{ p: 2 }}>
          <Typography variant="h6" component="h3">{t('assistantForget')}</Typography>
          <Typography variant="body2" color="text.secondary" mt={0.5} mb={1.5}>{t('assistantForgetHelp')}</Typography>
          <Button variant="outlined" color="error" data-testid="assistant-forget-user"
            onClick={() => void run(() => api.forgetAssistant!({ userId: user.id }), t('assistantForgotten'))}>
            {t('assistantForget')}
          </Button>
        </Card>
      )}
      {!self && (
        <Card component="section" aria-label={t('deleteUser')} sx={{ p: 2, borderColor: 'error.light' }}>
          <Typography variant="h6" component="h3">{t('deleteUser')}</Typography>
          <Typography variant="body2" color="text.secondary" mt={0.5} mb={1.5}>{t('deleteUserHelp')}</Typography>
          <Button color="error" variant="outlined" onClick={() => setDeleting(true)}>{t('deleteUser')}</Button>
        </Card>
      )}
      <Dialog open={deleting} onClose={() => setDeleting(false)} fullWidth maxWidth="xs">
        <DialogTitle>{t('deleteUser')}</DialogTitle>
        <DialogContent><DialogContentText>{t('deleteUserConfirm', { name: user.name, email: user.email })}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleting(false)}>{t('cancel')}</Button>
          <Button color="error" variant="contained" onClick={() => { setDeleting(false); onDelete(); }}>{t('delete')}</Button>
        </DialogActions>
      </Dialog>
      <Dialog open={leaving} onClose={() => setLeaving(false)} fullWidth maxWidth="xs">
        <DialogTitle>{t('leaveTitle')}</DialogTitle>
        <DialogContent><DialogContentText>{t('leaveText')}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setLeaving(false)}>{t('stay')}</Button>
          <Button color="error" variant="contained" onClick={() => { setLeaving(false); onBack(); }}>{t('leave')}</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
