import { uiLocale } from '@george-home/shared-ui';
/**
 * The event log for admins (Admin → Event log): who did what and when – device commands and settings,
 * automations, accounts and sign-ins, the admin's changes. Filters by kind, by who, by period and failed only;
 * newest first, older ones on request. What a request carried is shown in a few words (no secret is ever kept).
 */
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import ErrorOutline from '@mui/icons-material/ErrorOutline';
import {
  Alert, Box, Button, Card, Chip, CircularProgress, Divider, FormControlLabel, MenuItem, Stack, Switch, TextField, Tooltip,
  Typography,
} from '@mui/material';
import { Fragment, useCallback, useEffect, useState } from 'react';
import { defineMessages, useMessages } from '@george-home/shared-ui';
import type { CentralApi, EventEntry, EventFilter, EventKind, EventPage } from '../data/api';

export const eventLogMessages = defineMessages({
  hu: {
    intro: 'Ki, mikor, mit kapcsolt vagy módosított: az eszközök vezérlése és beállításai, az automatizmusok, a belépések (a sikertelenek is) és az adminisztráció. 180 napig marad meg.',
    kind: 'Fajta', kindAll: 'Mind', kind_device: 'Eszköz', kind_automation: 'Automatizmus', kind_account: 'Fiók', kind_admin: 'Admin', kind_system: 'Rendszer', kind_ai: 'AI',
    action_denied: 'AI: elutasítva', action_pending: 'AI: jóváhagyásra vár', action_approved: 'AI: jóváhagyva', action_rejected: 'AI: elutasítva (te)',
    action_sent: 'AI: elküldve', action_rate_limited: 'AI: túl sok parancs', action_policy: 'AI-szint beállítása', action_stop: 'AI vészleállító be', action_resume: 'AI vészleállító ki',
    action_sign_in_allowed: 'AI-app belépése engedélyezve', action_sign_in_refused: 'AI-app belépése elutasítva', action_connected: 'AI-kapcsolat létrejött', action_chat: 'AI a chatben válaszolt', action_chat_settings: 'AI a chatben: beállítás', action_connection_ended: 'AI-kapcsolat megszüntetve (gyanús token)',
    actor: 'Ki', actorAll: 'Bárki',
    period: 'Időszak', period_1: 'Elmúlt 24 óra', period_7: 'Elmúlt 7 nap', period_30: 'Elmúlt 30 nap', period_0: 'Mind',
    failedOnly: 'Csak a sikertelenek',
    empty: 'Nincs ilyen esemény.',
    more: 'Régebbiek',
    failed: 'Sikertelen', succeeded: 'Sikeres',
    source_remote: 'távolról', source_api: 'API', source_automation: 'automatizmus', source_assistant: 'asszisztens', source_ai: 'AI',
    on: 'be', off: 'ki', brightness: 'fényerő {value}%',
    system: 'rendszer',
    reason_invalid_credentials: 'rossz jelszó', reason_too_many_attempts: 'túl sok próbálkozás',
    reason_invalid_reset_link: 'érvénytelen vagy lejárt link', reason_weak_password: 'túl rövid jelszó',
    action_2fa_enable: 'Kétlépcsős belépés be', action_2fa_disable: 'Kétlépcsős belépés ki', action_2fa_reset: 'Kétlépcsős belépés kikapcsolása (admin)',
    reason_code_required: 'jó jelszó, kód kell', reason_invalid_code: 'rossz kód', reason_backup_code: 'tartalék kóddal',
    action_password_reset_request: 'Új jelszó kérése', action_password_reset: 'Új jelszó beállítása (linkkel)',
    action_command: 'Vezérlés', action_settings: 'Eszközbeállítás', action_labels: 'Tagek és csatornák', action_add: 'Eszköz hozzáadása',
    action_add_simulated: 'Szimulált eszköz hozzáadása', action_paired: 'Eszköz párosítása', action_delete: 'Eszköz törlése',
    action_handover: 'Átadás', action_keys: 'Eszközkulcs megadása', action_controller_add: 'Vezérlő hozzáadása',
    action_controller_delete: 'Vezérlő törlése', action_rename: 'Vezérlő átnevezése', action_controller_location: 'Vezérlő helye',
    action_pairing_code: 'Párosító kód kérése', action_ha_import: 'Jelenetek és automatizmusok átvétele Home Assistantból', action_scene_save: 'Jelenet mentése', action_scene_delete: 'Jelenet törlése',
    action_scene_run: 'Jelenet indítása', action_automation_save: 'Automatizmus mentése', action_automation_delete: 'Automatizmus törlése',
    action_automation_run: 'Automatizmus kézi indítása', action_location: 'Helyszín (napkelte, napnyugta)',
    action_automation_triggered: 'Automatizmus lefutott', action_scene_triggered: 'Jelenet lefutott',
    action_register: 'Regisztráció', action_login: 'Belépés', action_logout: 'Kilépés', action_password: 'Jelszócsere',
    action_profile: 'Profil módosítása', action_notifications: 'Értesítési beállítások', action_token_create: 'API-token létrehozása',
    action_token_revoke: 'API-token visszavonása', action_access_request: 'Hozzáférés kérése', action_access_request_cancel: 'Kérés visszavonása',
    action_role: 'Szerepkör módosítása', action_access: 'Hozzáférés módosítása', action_user_delete: 'Felhasználó törlése',
    action_request_decide: 'Kérés elbírálása', action_mail_settings: 'E-mail beállítás', action_mail_hold: 'E-mail küldés szüneteltetése',
    action_mail_test: 'Teszt e-mail', action_remote: 'Távoli elérés be/ki', action_remote_rotate: 'Új távoli cím', action_home_update: 'A Perecix Home frissítése',
    action_standby: 'Tartalék vezérlő', action_controller_paired: 'Vezérlő párosítása',
    action_plugin_enabled: 'Bővítmény bekapcsolása', action_plugin_disabled: 'Bővítmény kikapcsolása', action_ai_options: 'AI-beállítás (javaslatok)', action_voice_command: 'Hangparancs (Hé, Perec)', action_voice_muted: 'Mikrofon némítva', action_voice_unmuted: 'Mikrofon visszakapcsolva', action_satellite_added: 'Hangszatellit hozzáadva', action_satellite_changed: 'Hangszatellit módosítva', action_satellite_removed: 'Hangszatellit törölve', action_satellite_muted: 'Hangszatellit némítva', action_satellite_unmuted: 'Hangszatellit visszakapcsolva', action_assistant_forgotten: 'Asszisztens-beszélgetések törölve', action_assistant_sentence_forgotten: 'Egy asszisztens-üzenet törölve',
  },
  en: {
    intro: 'Who switched or changed what and when: device control and settings, automations, sign-ins (the failed ones too) and administration. Kept for 180 days.',
    kind: 'Kind', kindAll: 'All', kind_device: 'Device', kind_automation: 'Automation', kind_account: 'Account', kind_admin: 'Admin', kind_system: 'System', kind_ai: 'AI',
    action_denied: 'AI: refused', action_pending: 'AI: waits for approval', action_approved: 'AI: approved', action_rejected: 'AI: rejected (by you)',
    action_sent: 'AI: sent', action_rate_limited: 'AI: too many commands', action_policy: 'AI level set', action_stop: 'AI emergency stop on', action_resume: 'AI emergency stop off',
    action_sign_in_allowed: 'AI app sign-in allowed', action_sign_in_refused: 'AI app sign-in refused', action_connected: 'AI connection made', action_chat: 'AI in the chat answered', action_chat_settings: 'AI in the chat: settings', action_connection_ended: 'AI connection ended (suspicious token)',
    actor: 'Who', actorAll: 'Anyone',
    period: 'Period', period_1: 'Last 24 hours', period_7: 'Last 7 days', period_30: 'Last 30 days', period_0: 'All',
    failedOnly: 'Failed only',
    empty: 'No such event.',
    more: 'Older',
    failed: 'Failed', succeeded: 'Succeeded',
    source_remote: 'remote', source_api: 'API', source_automation: 'automation', source_assistant: 'assistant', source_ai: 'AI',
    on: 'on', off: 'off', brightness: 'brightness {value}%',
    system: 'system',
    reason_invalid_credentials: 'wrong password', reason_too_many_attempts: 'too many attempts',
    reason_invalid_reset_link: 'invalid or expired link', reason_weak_password: 'password too short',
    action_2fa_enable: 'Two-step sign-in on', action_2fa_disable: 'Two-step sign-in off', action_2fa_reset: 'Two-step sign-in turned off (admin)',
    reason_code_required: 'right password, code needed', reason_invalid_code: 'wrong code', reason_backup_code: 'with a backup code',
    action_password_reset_request: 'New password asked', action_password_reset: 'New password set (by link)',
    action_command: 'Control', action_settings: 'Device settings', action_labels: 'Tags and channels', action_add: 'Device added',
    action_add_simulated: 'Simulated device added', action_paired: 'Device paired', action_delete: 'Device removed',
    action_handover: 'Handover', action_keys: 'Device key given', action_controller_add: 'Controller added',
    action_controller_delete: 'Controller removed', action_rename: 'Controller renamed', action_controller_location: 'Controller location',
    action_pairing_code: 'Pairing code asked', action_ha_import: 'Scenes and automations taken over from Home Assistant', action_scene_save: 'Scene saved', action_scene_delete: 'Scene removed',
    action_scene_run: 'Scene started', action_automation_save: 'Automation saved', action_automation_delete: 'Automation removed',
    action_automation_run: 'Automation started by hand', action_location: 'Location (sunrise, sunset)',
    action_automation_triggered: 'Automation ran', action_scene_triggered: 'Scene ran',
    action_register: 'Registration', action_login: 'Sign-in', action_logout: 'Sign-out', action_password: 'Password changed',
    action_profile: 'Profile changed', action_notifications: 'Notification settings', action_token_create: 'API token created',
    action_token_revoke: 'API token revoked', action_access_request: 'Access requested', action_access_request_cancel: 'Request withdrawn',
    action_role: 'Role changed', action_access: 'Access changed', action_user_delete: 'User removed',
    action_request_decide: 'Request decided', action_mail_settings: 'Email settings', action_mail_hold: 'Email sending paused',
    action_mail_test: 'Test email', action_remote: 'Remote access on/off', action_remote_rotate: 'New remote address', action_home_update: 'Update of Perecix Home',
    action_standby: 'Standby controller', action_controller_paired: 'Controller paired',
    action_plugin_enabled: 'Plugin turned on', action_plugin_disabled: 'Plugin turned off', action_ai_options: 'AI setting (proposals)', action_voice_command: 'Voice command (Hé, Perec)', action_voice_muted: 'Microphone muted', action_voice_unmuted: 'Microphone back on', action_satellite_added: 'Voice satellite added', action_satellite_changed: 'Voice satellite changed', action_satellite_removed: 'Voice satellite removed', action_satellite_muted: 'Voice satellite muted', action_satellite_unmuted: 'Voice satellite back on', action_assistant_forgotten: 'Assistant conversations deleted', action_assistant_sentence_forgotten: 'An assistant message deleted',
  },
});
type Key = keyof typeof eventLogMessages.hu;
type T = (key: Key, values?: Record<string, string | number>) => string;

const KINDS: EventKind[] = ['device', 'automation', 'account', 'admin', 'system', 'ai'];
const PERIODS = [1, 7, 30, 0] as const;
// What is shown of a request, in this order (ids are not: the names are shown instead).
const SHOWN = ['name', 'satellite', 'room', 'on', 'brightness', 'set', 'action', 'args', 'tag', 'state', 'role', 'decision', 'enabled', 'standby',
  'scope', 'reason', 'email'];

function value(item: unknown, t: T): string {
  if (item === true) return t('on');
  if (item === false) return t('off');
  if (item === null || item === undefined) return '–';
  if (Array.isArray(item)) return item.map(part => value(part, t)).join(', ');
  if (typeof item === 'object') {
    return Object.entries(item as Record<string, unknown>).map(([name, part]) => `${name}: ${value(part, t)}`).join(', ');
  }
  return String(item);
}

/** A request's fields in a few words: "on", "brightness 40%", "name: Counter", "wrong password". */
function empty(item: unknown) {
  return item === undefined || (Array.isArray(item) && item.length === 0)
    || (!!item && typeof item === 'object' && !Array.isArray(item) && Object.keys(item).length === 0);
}

function part(name: string, item: unknown, t: T): string {
  if (name === 'on' && typeof item === 'boolean') return t(item ? 'on' : 'off');
  if (name === 'brightness' && typeof item === 'number') return t('brightness', { value: item });
  if (name === 'reason' && typeof item === 'string' && `reason_${item}` in eventLogMessages.hu) return t(`reason_${item}` as Key);
  if (name === 'set' && item && typeof item === 'object' && !Array.isArray(item)) {
    return Object.entries(item as Record<string, unknown>).map(([inner, innerValue]) => part(inner, innerValue, t)).join(', ');
  }
  return ['name', 'satellite', 'room', 'email'].includes(name) ? String(item) : `${name}: ${value(item, t)}`;
}

export function summary(event: EventEntry, t: T) {
  return SHOWN.filter(name => name in event.details && !empty(event.details[name]))
    .map(name => part(name, event.details[name], t)).join(' · ');
}

function actionLabel(event: EventEntry, t: T) {
  const key = `action_${event.action}`;
  return key in eventLogMessages.hu ? t(key as Key) : event.action;
}

function when(at: number) {
  return new Date(at * 1000).toLocaleString(uiLocale(), { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function EventRow({ event, t }: { event: EventEntry; t: T }) {
  const place = [event.target_name ?? event.target, event.device_name ?? event.device_id].filter(Boolean).join(' › ');
  const said = summary(event, t);
  const source = event.source !== 'ui' && `source_${event.source}` in eventLogMessages.hu ? t(`source_${event.source}` as Key) : null;
  return (
    <Stack direction="row" gap={1.5} alignItems="flex-start" sx={{ py: 1.25 }} component="li" aria-label={`${actionLabel(event, t)}, ${event.actor}`}>
      <Tooltip title={event.ok ? t('succeeded') : t('failed')}>
        {event.ok ? <CheckCircleOutline fontSize="small" color="success" sx={{ mt: 0.25 }} aria-label={t('succeeded')} />
          : <ErrorOutline fontSize="small" color="error" sx={{ mt: 0.25 }} aria-label={t('failed')} />}
      </Tooltip>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Stack direction="row" gap={1} alignItems="baseline" flexWrap="wrap">
          <Typography variant="body2" fontWeight={600}>{actionLabel(event, t)}</Typography>
          {place && <Typography variant="body2" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{place}</Typography>}
          {source && <Chip size="small" variant="outlined" label={source} />}
        </Stack>
        {said && <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{said}</Typography>}
        <Typography variant="caption" color="text.secondary">
          {when(event.at)} · {event.actor_id || event.kind !== 'system' ? event.actor : t('system')}{event.ip ? ` · ${event.ip}` : ''}
        </Typography>
      </Box>
    </Stack>
  );
}

export function EventLogPanel({ api }: { api: CentralApi }) {
  const t = useMessages(eventLogMessages) as T;
  const [kind, setKind] = useState<EventKind | ''>('');
  const [actor, setActor] = useState('');
  const [days, setDays] = useState<(typeof PERIODS)[number]>(7);
  const [failed, setFailed] = useState(false);
  const [page, setPage] = useState<EventPage | null>(null);
  const [actors, setActors] = useState<{ id: string | null; name: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const filter = useCallback((before?: number): EventFilter => ({
    kind: kind || undefined, actor: actor || undefined, failed, before,
    since: days ? Date.now() / 1000 - days * 86400 : undefined,
  }), [kind, actor, days, failed]);

  useEffect(() => {
    if (!api.getEvents) return undefined;
    let current = true;
    setBusy(true);
    api.getEvents(filter()).then(result => {
      if (!current) return;
      setPage(result);
      if (result.actors) setActors(result.actors.filter(item => item.id));
      setError('');
    }).catch(reason => current && setError(reason instanceof Error ? reason.message : String(reason)))
      .finally(() => current && setBusy(false));
    return () => { current = false; };
  }, [api, filter]);

  const more = async () => {
    if (!api.getEvents || !page?.next) return;
    setBusy(true);
    try {
      const older = await api.getEvents(filter(page.next));
      setPage({ events: [...page.events, ...older.events], next: older.next });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap={2}>
      <Typography color="text.secondary">{t('intro')}</Typography>
      <Stack direction={{ xs: 'column', sm: 'row' }} gap={1.5} alignItems={{ sm: 'center' }} flexWrap="wrap">
        <TextField select size="small" label={t('kind')} value={kind} onChange={event => setKind(event.target.value as EventKind | '')} sx={{ minWidth: 160 }}
          slotProps={{ select: { displayEmpty: true }, inputLabel: { shrink: true } }}>
          <MenuItem value="">{t('kindAll')}</MenuItem>
          {KINDS.map(item => <MenuItem key={item} value={item}>{t(`kind_${item}` as Key)}</MenuItem>)}
        </TextField>
        <TextField select size="small" label={t('actor')} value={actor} onChange={event => setActor(event.target.value)} sx={{ minWidth: 180 }}
          slotProps={{ select: { displayEmpty: true }, inputLabel: { shrink: true } }}>
          <MenuItem value="">{t('actorAll')}</MenuItem>
          {actors.map(item => <MenuItem key={item.id!} value={item.id!}>{item.name}</MenuItem>)}
        </TextField>
        <TextField select size="small" label={t('period')} value={days} onChange={event => setDays(Number(event.target.value) as (typeof PERIODS)[number])} sx={{ minWidth: 160 }}>
          {PERIODS.map(item => <MenuItem key={item} value={item}>{t(`period_${item}` as Key)}</MenuItem>)}
        </TextField>
        <FormControlLabel control={<Switch checked={failed} onChange={(_, checked) => setFailed(checked)} />} label={t('failedOnly')} />
      </Stack>
      {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
      <Card sx={{ px: 2 }}>
        {page === null ? (
          <Box sx={{ display: 'grid', placeItems: 'center', py: 4 }}><CircularProgress size={28} /></Box>
        ) : page.events.length === 0 ? (
          <Typography color="text.secondary" sx={{ py: 3 }}>{t('empty')}</Typography>
        ) : (
          <Box component="ul" sx={{ listStyle: 'none', m: 0, p: 0 }}>
            {page.events.map((event, index) => (
              <Fragment key={event.id}>
                {index > 0 && <Divider component="li" aria-hidden />}
                <EventRow event={event} t={t} />
              </Fragment>
            ))}
          </Box>
        )}
      </Card>
      {page?.next && (
        <Box><Button variant="outlined" disabled={busy} onClick={() => void more()}>{t('more')}</Button></Box>
      )}
    </Stack>
  );
}
