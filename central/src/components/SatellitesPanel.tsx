import { Alert, Autocomplete, Box, Button, Card, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material';
import SpeakerOutlined from '@mui/icons-material/SpeakerOutlined';
import { useState } from 'react';
import { ApiError, useMessages, type SatelliteInfo, type SatellitesState } from '@george-home/shared-ui';
import type { AdminUser, CentralApi, SatelliteInput } from '../data/api';
import { satelliteMessages, type SatelliteKey } from '../satelliteMessages';

const COLOR: Partial<Record<SatelliteInfo['state'], 'success' | 'info' | 'warning' | 'error' | 'secondary'>> = {
  listening: 'success', checking: 'secondary', hearing: 'secondary', answering: 'secondary', connecting: 'info', starting: 'info',
  offline: 'error', wrong_key: 'error', no_plugins: 'warning',
};

function useErrorText() {
  const t = useMessages(satelliteMessages);
  return (reason: unknown) => {
    const key = reason instanceof ApiError && reason.code ? `error_${reason.code}` as SatelliteKey : undefined;
    return key && key in satelliteMessages.hu ? t(key) : reason instanceof Error ? reason.message : String(reason);
  };
}

/** Admin → Voice satellites: the microphones in the other rooms, each with its state; a simulated one is told what to
 * hear. */
export function SatellitesPanel({ api, satellites, users, rooms, self }: {
  api: CentralApi; satellites: SatellitesState | undefined; users: AdminUser[]; rooms: string[]; self: string;
}) {
  const t = useMessages(satelliteMessages);
  const describe = useErrorText();
  const [failure, setFailure] = useState('');
  const [form, setForm] = useState<{ item?: SatelliteInfo; simulated: boolean }>();
  const [removing, setRemoving] = useState<SatelliteInfo>();
  const items = satellites?.items ?? [];
  const run = async (action: () => Promise<unknown>) => {
    try {
      await action();
      setFailure('');
    } catch (reason) {
      setFailure(describe(reason));
    }
  };
  return (
    <Stack spacing={2} data-testid="satellites-panel">
      <Typography color="text.secondary">{t('intro')}</Typography>
      <Stack direction="row" flexWrap="wrap" gap={1}>
        <Button variant="contained" onClick={() => setForm({ simulated: false })}>{t('add')}</Button>
        <Button variant="outlined" onClick={() => setForm({ simulated: true })}>{t('addSimulated')}</Button>
        {items.length > 1 && (
          <Button onClick={() => void run(() => api.setSatelliteMuted!(!satellites!.muted))}>{t(satellites!.muted ? 'unmuteAll' : 'muteAll')}</Button>
        )}
      </Stack>
      {failure && <Alert severity="error" onClose={() => setFailure('')}>{failure}</Alert>}
      {items.some(item => item.state === 'no_plugins') && <Alert severity="info">{t('noPlugins')}</Alert>}
      {!items.length && <Typography>{t('empty')}</Typography>}
      {items.map(item => (
        <Card key={item.id} variant="outlined" sx={{ p: 2 }} data-testid="satellite-card">
          <Stack direction="row" alignItems="center" flexWrap="wrap" gap={1.5}>
            <SpeakerOutlined color="action" />
            <Box sx={{ flex: '1 1 180px', minWidth: 0 }}>
              <Typography fontWeight={600} noWrap>{item.name}</Typography>
              <Typography variant="body2" color="text.secondary" noWrap>
                {[item.room, users.find(user => user.id === item.user_id)?.name, item.host].filter(Boolean).join(' · ')}
              </Typography>
            </Box>
            {item.simulated && <Chip size="small" variant="outlined" label={t('simulated')} />}
            <Chip size="small" color={COLOR[item.state] ?? 'default'} label={t(`state_${item.state}`)} data-testid="satellite-state" />
            <Button size="small" disabled={satellites!.muted} onClick={() => void run(() => api.setSatelliteMuted!(!item.muted, item.id))}>
              {t(item.muted ? 'unmute' : 'mute')}
            </Button>
            <Button size="small" onClick={() => setForm({ item, simulated: item.simulated })}>{t('edit')}</Button>
            <Button size="small" color="error" onClick={() => setRemoving(item)}>{t('remove')}</Button>
          </Stack>
          {item.simulated && <Say item={item} several={items.filter(other => other.simulated).length > 1} api={api} run={run} />}
        </Card>
      ))}
      {form && <SatelliteForm key={form.item?.id ?? 'new'} {...form} api={api} users={users} rooms={rooms} self={self} onClose={() => setForm(undefined)} />}
      <Dialog open={!!removing} onClose={() => setRemoving(undefined)}>
        <DialogTitle>{t('removeTitle')}</DialogTitle>
        <DialogContent><DialogContentText>{t('removeText', { name: removing?.name ?? '' })}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setRemoving(undefined)}>{t('cancel')}</Button>
          <Button color="error" onClick={() => { const id = removing!.id; setRemoving(undefined); void run(() => api.removeSatellite!(id)); }}>{t('remove')}</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}

/** A simulated satellite's room: what is said there, and its connection broken. */
function Say({ item, several, api, run }: {
  item: SatelliteInfo; several: boolean; api: CentralApi; run: (action: () => Promise<unknown>) => Promise<void>;
}) {
  const t = useMessages(satelliteMessages);
  const [text, setText] = useState<string>(t('sayExample'));
  const [others, setOthers] = useState(true);
  return (
    <Box component="form" sx={{ mt: 2 }} onSubmit={event => { event.preventDefault(); void run(() => api.sayToSatellite!(item.id, text, several && others)); }}>
      <Stack direction="row" flexWrap="wrap" alignItems="center" gap={1}>
        <TextField size="small" label={t('say')} value={text} onChange={event => setText(event.target.value)} sx={{ flex: '1 1 260px' }}
          slotProps={{ htmlInput: { maxLength: 300 } }} />
        <Button type="submit" variant="outlined" disabled={!text.trim() || item.state !== 'listening' && item.state !== 'hearing'}>{t('sayButton')}</Button>
        <Button color="inherit" disabled={item.state === 'offline'} onClick={() => void run(() => api.dropSatellite!(item.id))}>{t('drop')}</Button>
      </Stack>
      {several && <FormControlLabel control={<Checkbox size="small" checked={others} onChange={event => setOthers(event.target.checked)} />}
        label={<Typography variant="body2">{t('others')}</Typography>} />}
    </Box>
  );
}

function SatelliteForm({ item, simulated, api, users, rooms, self, onClose }: {
  item?: SatelliteInfo; simulated: boolean; api: CentralApi; users: AdminUser[]; rooms: string[]; self: string; onClose: () => void;
}) {
  const t = useMessages(satelliteMessages);
  const describe = useErrorText();
  const [draft, setDraft] = useState<Required<Omit<SatelliteInput, 'port' | 'simulated'>> & { port: string }>({
    name: item?.name ?? '', room: item?.room ?? '', user_id: item?.user_id ?? self, host: '', port: '6053', key: '' });
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState('');
  const [fields, setFields] = useState<Record<string, string>>({});
  const real = !item && !simulated;
  const set = (name: keyof typeof draft) => (value: string) => setDraft(current => ({ ...current, [name]: value }));
  const field = (name: keyof typeof draft, hint?: string) => ({
    label: t(name === 'user_id' ? 'user' : name), value: draft[name], error: !!fields[name],
    helperText: fields[name] && `error_${fields[name]}` in satelliteMessages.hu ? t(`error_${fields[name]}` as SatelliteKey) : hint,
    onChange: (event: { target: { value: string } }) => set(name)(event.target.value),
  });
  const save = async () => {
    setBusy(true);
    const { name, room, user_id } = draft;
    try {
      if (item) await api.updateSatellite!(item.id, { name, room, user_id });
      else await api.addSatellite!({ name, room, user_id, ...(real ? { host: draft.host, port: Number(draft.port), key: draft.key } : { simulated: true }) });
      onClose();
    } catch (reason) {
      setFields(reason instanceof ApiError ? reason.fieldErrors ?? {} : {});
      setFailure(reason instanceof ApiError && Object.keys(reason.fieldErrors ?? {}).length ? '' : describe(reason));
      setBusy(false);
    }
  };
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs">
      <Box component="form" onSubmit={event => { event.preventDefault(); void save(); }}>
        <DialogTitle>{item ? item.name : t(simulated ? 'addSimulatedTitle' : 'addTitle')}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {!item && simulated && <DialogContentText>{t('simulatedHint')}</DialogContentText>}
            {failure && <Alert severity="error">{failure}</Alert>}
            <TextField required autoFocus {...field('name')} />
            <Autocomplete freeSolo options={rooms} inputValue={draft.room} onInputChange={(_, value) => set('room')(value)}
              renderInput={params => <TextField {...params} required label={t('room')} error={!!fields.room}
                helperText={fields.room ? t('error_invalid_room') : t('roomHint')} />} />
            {real && <>
              <TextField required {...field('host', t('hostHint'))} />
              <TextField {...field('key', t('keyHint'))} autoComplete="off" />
              <TextField required type="number" {...field('port')} />
            </>}
            <TextField select {...field('user_id', t('userHint'))}>
              {users.map(user => <MenuItem key={user.id} value={user.id}>{user.name}</MenuItem>)}
            </TextField>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>{t('cancel')}</Button>
          <Button type="submit" variant="contained" loading={busy} disabled={!draft.name.trim() || !draft.room.trim() || real && !draft.host.trim()}>{t('save')}</Button>
        </DialogActions>
      </Box>
    </Dialog>
  );
}
