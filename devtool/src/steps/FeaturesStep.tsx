/** Step 2: the features, from the capability catalogue; the device type's suggestions come first, ticked; custom
 * (generic) features last. */
import { Alert, Box, Button, Checkbox, FormControlLabel, FormGroup, Stack, TextField, Typography } from '@mui/material';
import { capabilityLabel, capabilityMessages, useMessages } from '@george-home/shared-ui';
import { useMemo } from 'react';
import { availableFeatures, COLOR_MODES, customReady, manifestOf, MAX_CHANNELS, modelsOf, suggestedFeatures, type ColorMode, type Draft } from '../draft';
import { ProblemAlert } from '../ProblemAlert';
import { usePython } from '../python';
import { CustomFeatures } from './CustomFeatures';
import { devtoolMessages } from '../messages';

export function FeaturesStep({ draft, onChange, onBack, onNext, nextLabel }: {
  draft: Draft; onChange: (draft: Draft) => void; onBack: () => void; onNext: () => void;
  /** The last step's button says what it does ("Create"). */
  nextLabel?: string;
}) {
  const t = useMessages(devtoolMessages);
  const ct = useMessages(capabilityMessages);
  const suggested = suggestedFeatures(draft.type);
  const rest = availableFeatures().filter(type => !suggested.includes(type));
  const toggle = (type: string) => onChange({ ...draft, features: draft.features.includes(type)
    ? draft.features.filter(item => item !== type) : [...draft.features, type] });
  const toggleMode = (mode: ColorMode) => onChange({ ...draft, colorModes: draft.colorModes.includes(mode)
    ? draft.colorModes.filter(item => item !== mode) : COLOR_MODES.filter(item => item === mode || draft.colorModes.includes(item)) });
  const box = (type: string) => (
    <FormControlLabel key={type} label={capabilityLabel(ct, type)}
      control={<Checkbox checked={draft.features.includes(type)} onChange={() => toggle(type)} />} />
  );
  const any = draft.features.length + draft.customs.length > 0;
  const python = usePython();
  // The integration rules (Python, as on the controllers) at every change, once Python is loaded.
  const problem = useMemo(() => python.status === 'ready' && any && draft.customs.every(customReady)
    ? python.runtime.validate(manifestOf(draft), modelsOf(draft)) : null, [python, any, draft]);
  const ready = any && draft.customs.every(customReady) && problem === null;
  const grid = { display: 'grid', gridTemplateColumns: { xs: '1fr 1fr', sm: 'repeat(4, 1fr)' }, columnGap: 2 } as const;

  return (
    <Stack gap={3}>
      <Box>
        <Typography variant="subtitle1" fontWeight={650}>{t('channelCount')}</Typography>
        <Typography variant="body2" color="text.secondary" mb={1}>{t('channelCountHint')}</Typography>
        <TextField size="small" type="number" value={draft.channels} sx={{ width: 120 }} label={t('channelCountLabel')}
          slotProps={{ htmlInput: { min: 1, max: MAX_CHANNELS, step: 1 } }}
          onChange={event => onChange({ ...draft, channels: Math.min(MAX_CHANNELS, Math.max(1, Math.round(Number(event.target.value)) || 1)) })} />
        <FormControlLabel sx={{ display: 'flex', mt: 1 }} label={t('channelsDynamic')}
          control={<Checkbox checked={draft.dynamic} onChange={event => onChange({ ...draft, dynamic: event.target.checked })} />} />
        {draft.dynamic && <Typography variant="body2" color="text.secondary">{t('channelsDynamicHint')}</Typography>}
      </Box>
      {suggested.length === 0 && <Alert severity="info">{t('noSuggestions')}</Alert>}
      {suggested.length > 0 && (
        <Box>
          <Typography variant="subtitle1" fontWeight={650}>{t('suggested')}</Typography>
          <Typography variant="body2" color="text.secondary" mb={1}>{t('suggestedHint')}</Typography>
          <FormGroup sx={grid}>{suggested.map(box)}</FormGroup>
        </Box>
      )}
      {draft.features.includes('light') && (
        <Box>
          <Typography variant="subtitle1" fontWeight={650}>{t('colorModes')}</Typography>
          <FormGroup sx={grid}>
            {COLOR_MODES.map(mode => (
              <FormControlLabel key={mode} label={t(`mode.${mode}`)}
                control={<Checkbox checked={draft.colorModes.includes(mode)} onChange={() => toggleMode(mode)} />} />
            ))}
          </FormGroup>
        </Box>
      )}
      <Box>
        <Typography variant="subtitle1" fontWeight={650}>{t('others')}</Typography>
        <FormGroup sx={grid}>{rest.filter(type => !type.startsWith('sensor:')).map(box)}</FormGroup>
        <Typography variant="body2" color="text.secondary" mt={1.5}>{t('sensors')}</Typography>
        <FormGroup sx={grid}>{rest.filter(type => type.startsWith('sensor:')).map(box)}</FormGroup>
      </Box>
      <CustomFeatures customs={draft.customs} onChange={customs => onChange({ ...draft, customs })} />
      {problem !== null && <ProblemAlert problem={problem} />}
      {!any && <Alert severity="info">{t('noFeatures')}</Alert>}
      <Stack direction="row" justifyContent="space-between">
        <Button onClick={onBack}>{t('back')}</Button>
        <Button variant="contained" disabled={!ready} onClick={onNext}>{nextLabel ?? t('next')}</Button>
      </Stack>
    </Stack>
  );
}
