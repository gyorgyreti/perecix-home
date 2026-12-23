/** The generic features of the catalogue (binary, number, enum, text, button), each with its own name and range. */
import { Box, Button, Checkbox, FormControlLabel, IconButton, MenuItem, Paper, Stack, TextField, Tooltip, Typography } from '@mui/material';
import Add from '@mui/icons-material/Add';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import { useMessages } from '@george-home/shared-ui';
import { CUSTOM_KINDS, newCustom, type CustomFeature, type CustomKind } from '../draft';
import { devtoolMessages } from '../messages';

export function CustomFeatures({ customs, onChange }: { customs: CustomFeature[]; onChange: (customs: CustomFeature[]) => void }) {
  const t = useMessages(devtoolMessages);
  const update = (key: string, patch: Partial<CustomFeature>) =>
    onChange(customs.map(item => item.key === key ? { ...item, ...patch } : item));
  const grid = { display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: 'repeat(4, 1fr)' } } as const;

  return (
    <Box>
      <Typography variant="subtitle1" fontWeight={650}>{t('custom')}</Typography>
      <Typography variant="body2" color="text.secondary" mb={1.5}>{t('customHint')}</Typography>
      <Stack gap={1.5}>
        {customs.map(item => (
          <Paper key={item.key} variant="outlined" sx={{ p: 2 }}>
            <Stack gap={2}>
              <Box sx={{ ...grid, alignItems: 'start' }}>
                <TextField select size="small" label={t('customKind')} value={item.kind}
                  onChange={event => update(item.key, { kind: event.target.value as CustomKind })}>
                  {CUSTOM_KINDS.map(kind => <MenuItem key={kind} value={kind}>{t(`kind.${kind}`)}</MenuItem>)}
                </TextField>
                <TextField size="small" label={t('customLabel')} helperText={t('customLabelHint')} required value={item.label}
                  sx={{ gridColumn: { sm: 'span 2' } }} onChange={event => update(item.key, { label: event.target.value })} />
                <Stack direction="row" alignItems="center" justifyContent="space-between">
                  {item.kind !== 'button' ? (
                    <FormControlLabel label={t('writable')}
                      control={<Checkbox checked={item.writable} onChange={event => update(item.key, { writable: event.target.checked })} />} />
                  ) : <span />}
                  <Tooltip title={t('removeCustom')}>
                    <IconButton aria-label={t('removeCustom')} onClick={() => onChange(customs.filter(other => other.key !== item.key))}>
                      <DeleteOutline />
                    </IconButton>
                  </Tooltip>
                </Stack>
              </Box>
              {item.kind === 'number' && (
                <Box sx={grid}>
                  {(['min', 'max', 'step'] as const).map(key => (
                    <TextField key={key} size="small" type="number" label={t(key)} value={item[key]}
                      onChange={event => update(item.key, { [key]: event.target.value })} />
                  ))}
                  <TextField size="small" label={t('unit')} value={item.unit} onChange={event => update(item.key, { unit: event.target.value })} />
                </Box>
              )}
              {item.kind === 'enum' && (
                <TextField size="small" label={t('values')} helperText={t('valuesHint')} required value={item.values}
                  onChange={event => update(item.key, { values: event.target.value })} />
              )}
            </Stack>
          </Paper>
        ))}
        <Box>
          <Button startIcon={<Add />} onClick={() => onChange([...customs, newCustom()])}>{t('addCustom')}</Button>
        </Box>
      </Stack>
    </Box>
  );
}
