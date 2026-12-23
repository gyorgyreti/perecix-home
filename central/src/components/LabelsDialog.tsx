import { Alert, Autocomplete, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Stack, Switch, TextField, Typography } from '@mui/material';
import { useMemo, useState } from 'react';
import { ApiError, defineMessages, describeDevice, useMessages, type Device } from '@george-home/shared-ui';
import type { CentralApi, DeviceLabels } from '../data/api';

const messages = defineMessages({
  hu: {
    title: '{name}: tagek és csatornák', tags: 'Tagek', tagsHint: 'Szabad szavak: hely (Nappali), alkalom (Karácsony), helyzet (Üres ház). Egy új taget Enterrel adhatsz hozzá.',
    channelName: 'Csatorna neve', channel: '{n}. csatorna', save: 'Mentés', cancel: 'Mégse', failed: 'Nem sikerült menteni: {error}',
    split: 'Csatornák külön csempén', splitHint: 'Minden csatorna saját csempét kap: külön helyre tehető, külön méretezhető.',
    aliases: 'Becenevek', aliasesHint: 'Más nevek, amelyeken az asszisztens felismeri (pl. tévé, TV, csillár). Enterrel adhatsz hozzá.',
  },
  en: {
    title: '{name}: tags and channels', tags: 'Tags', tagsHint: 'Free words: a place (Living room), an occasion (Christmas), a situation (Empty house). Enter adds a new one.',
    channelName: 'Channel name', channel: 'Channel {n}', save: 'Save', cancel: 'Cancel', failed: 'Could not save: {error}',
    split: 'Channels on tiles of their own', splitHint: 'Each channel gets its own tile: placed and sized on its own.',
    aliases: 'Nicknames', aliasesHint: 'Other names the assistant knows it by (e.g. telly, TV, chandelier). Enter adds one.',
  },
});

/** A channel's nicknames as the state has them (a single-channel device keeps them on the device). */
function aliasesOf(device: Device, index: number, several: boolean): string[] {
  const raw = device as { aliases?: unknown; channels?: { index?: number; aliases?: unknown }[] };
  const own = raw.channels?.find(channel => channel.index === index)?.aliases;
  const found = several ? own : own ?? raw.aliases;
  return Array.isArray(found) ? found.filter((alias): alias is string => typeof alias === 'string') : [];
}

/** Admins: a device's tags and nicknames, and for a multi-channel device each channel's name, tags and nicknames. */
export function LabelsDialog({ target, device, knownTags, api, onClose, onSaved }: {
  target: string; device: Device; knownTags: string[]; api: CentralApi; onClose: () => void; onSaved: () => void;
}) {
  const t = useMessages(messages);
  const several = ((device as { channels?: unknown[] }).channels?.length ?? 0) > 1;
  const channels = useMemo(() => (several ? describeDevice(device).channels : [{ index: 1, name: device.name, tags: device.tags }]),
    [device, several]);
  const [values, setValues] = useState<DeviceLabels[]>(() => channels.map(channel => ({
    channel: channel.index, name: several ? channel.name ?? '' : undefined, tags: channel.tags ?? [],
    aliases: aliasesOf(device, channel.index, several) })));
  const [split, setSplit] = useState(!!device.split);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const update = (index: number, change: Partial<DeviceLabels>) =>
    setValues(current => current.map((item, position) => (position === index ? { ...item, ...change } : item)));

  async function save() {
    if (!api.setDeviceLabels) return;
    setSaving(true);
    setError('');
    try {
      await api.setDeviceLabels(target, device.id, values.map(item => ({
        channel: item.channel, tags: item.tags, aliases: item.aliases ?? [],
        ...(several ? { name: item.name?.trim() ? item.name.trim() : null } : {}),
      })), several ? split : undefined);
      onSaved();
    } catch (reason) {
      setError(t('failed', { error: reason instanceof ApiError || reason instanceof Error ? reason.message : String(reason) }));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{t('title', { name: device.name })}</DialogTitle>
      <DialogContent dividers>
        <Stack gap={3}>
          {error && <Alert severity="error">{error}</Alert>}
          {several && (
            <FormControlLabel control={<Switch checked={split} onChange={event => setSplit(event.target.checked)} />}
              label={<Stack><Typography>{t('split')}</Typography>
                <Typography variant="body2" color="text.secondary">{t('splitHint')}</Typography></Stack>} />
          )}
          <Typography variant="body2" color="text.secondary">{t('tagsHint')}</Typography>
          {values.map((item, index) => (
            <Stack key={item.channel} gap={1.5}>
              {several && (
                <TextField size="small" label={t('channelName')} placeholder={t('channel', { n: item.channel })}
                  value={item.name ?? ''} inputProps={{ maxLength: 80 }} onChange={event => update(index, { name: event.target.value })} />
              )}
              <Autocomplete multiple freeSolo options={knownTags} value={item.tags} filterSelectedOptions
                onChange={(_, next) => update(index, { tags: (next as string[]).map(tag => tag.trim()).filter(Boolean) })}
                renderTags={(tags, getTagProps) => tags.map((tag, position) => {
                  const { key, ...rest } = getTagProps({ index: position });
                  return <Chip key={key} size="small" label={tag} {...rest} />;
                })}
                renderInput={params => (
                  <TextField {...params} size="small" label={several ? `${t('tags')} – ${item.name?.trim() || t('channel', { n: item.channel })}` : t('tags')}
                    inputProps={{ ...params.inputProps, maxLength: 40 }} />
                )} />
              <Autocomplete multiple freeSolo options={[] as string[]} value={item.aliases ?? []}
                onChange={(_, next) => update(index, { aliases: (next as string[]).map(alias => alias.trim()).filter(Boolean).slice(0, 10) })}
                renderTags={(aliases, getTagProps) => aliases.map((alias, position) => {
                  const { key, ...rest } = getTagProps({ index: position });
                  return <Chip key={key} size="small" variant="outlined" label={alias} {...rest} />;
                })}
                renderInput={params => (
                  <TextField {...params} size="small" helperText={index === values.length - 1 ? t('aliasesHint') : undefined}
                    label={several ? `${t('aliases')} – ${item.name?.trim() || t('channel', { n: item.channel })}` : t('aliases')}
                    inputProps={{ ...params.inputProps, maxLength: 40, 'aria-label': t('aliases') }} />
                )} />
            </Stack>
          ))}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('cancel')}</Button>
        <Button variant="contained" onClick={() => void save()} disabled={saving}>{t('save')}</Button>
      </DialogActions>
    </Dialog>
  );
}
