/** Step 1: the details a driver cannot do without (name, maker, connection, type); the model is optional. */
import { Box, Button, MenuItem, Stack, TextField } from '@mui/material';
import { useLocalized, useMessages } from '@george-home/shared-ui';
import { DEVICE_TYPES, suggestedFeatures, TRANSPORTS, type Draft, type DeviceType, type Transport } from '../draft';
import { devtoolMessages } from '../messages';

export function DetailsStep({ draft, onChange, onNext }: { draft: Draft; onChange: (draft: Draft) => void; onNext: () => void }) {
  const t = useMessages(devtoolMessages);
  const localized = useLocalized();
  const set = (patch: Partial<Draft>) => onChange({ ...draft, ...patch });
  const ready = !!draft.name.trim() && !!draft.transport && !!draft.type;
  return (
    <Stack component="form" gap={3} onSubmit={event => { event.preventDefault(); if (ready) onNext(); }}>
      <Box sx={{ display: 'grid', gap: 2.5, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
        <TextField label={t('name')} helperText={t('nameHint')} required autoFocus value={draft.name}
          onChange={event => set({ name: event.target.value })} />
        <TextField label={t('maker')} helperText={t('makerHint')} value={draft.maker} onChange={event => set({ maker: event.target.value })} />
        <TextField select label={t('transport')} required value={draft.transport}
          onChange={event => set({ transport: event.target.value as Transport })}>
          {TRANSPORTS.map(item => <MenuItem key={item.id} value={item.id}>{localized(item.label)}</MenuItem>)}
        </TextField>
        <TextField label={t('model')} value={draft.model} onChange={event => set({ model: event.target.value })} />
        <TextField select label={t('type')} helperText={t('typeHint')} required value={draft.type}
          // A new type replaces the suggestions; features picked by hand are kept only while the type stays.
          onChange={event => {
            const type = event.target.value as DeviceType;
            set({ type, features: type === draft.type ? draft.features : suggestedFeatures(type) });
          }}>
          {DEVICE_TYPES.map(item => <MenuItem key={item.id} value={item.id}>{localized(item.label)}</MenuItem>)}
        </TextField>
      </Box>
      <Stack direction="row" justifyContent="flex-end">
        <Button type="submit" variant="contained" disabled={!ready}>{t('next')}</Button>
      </Stack>
    </Stack>
  );
}
