/**
 * A simulated device's "Szimuláció" (full view, admins): what a person could do at the real device itself – a
 * button pressed on it, a wall switch flipped, its power cut. The driver's mock does it and tells it as the real
 * device would; the driver hears or reads it, so the push, the events and the automations run as for a real one.
 */
import { Box, Button, Stack, Typography } from '@mui/material';
import { tint } from '../theme';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import { useState } from 'react';
import { defineMessages, useLocalized, useMessages, type Localized } from '../i18n';

const messages = defineMessages({
  hu: { title: 'Szimuláció', hint: 'Amit a valódi eszközön egy ember tenne: a szimulált eszköz úgy jelzi, ahogy a valódi.', failed: 'Nem sikerült: {error}' },
  en: { title: 'Simulation', hint: 'What a person would do at the real device: the simulated one tells it as the real one would.', failed: 'It did not work: {error}' },
});

export interface SimulatedEvent {
  id: string;
  label: Localized;
}

export function SimulationPanel({ events, onSimulate }: { events: SimulatedEvent[]; onSimulate: (action: string) => Promise<void> }) {
  const t = useMessages(messages);
  const localized = useLocalized();
  const [working, setWorking] = useState<string>();
  const [error, setError] = useState('');

  async function run(id: string) {
    setWorking(id);
    setError('');
    try {
      await onSimulate(id);
    } catch (reason) {
      setError(t('failed', { error: reason instanceof Error ? reason.message : String(reason) }));
    } finally {
      setWorking(undefined);
    }
  }

  return (
    <Stack gap={1.25} data-testid="simulation-panel" sx={theme => ({ borderRadius: '20px', p: { xs: 2, sm: 2.5 },
      border: '1px dashed', borderColor: tint(theme, 'secondary', 0.35), bgcolor: tint(theme, 'secondary', 0.04) })}>
      <Stack direction="row" gap={1.25} alignItems="center">
        <Box sx={theme => ({ width: 30, height: 30, borderRadius: '10px', display: 'grid', placeItems: 'center',
          bgcolor: tint(theme, 'secondary', 0.16), color: 'secondary.main', '& svg': { fontSize: 18 } })}>
          <ScienceOutlined />
        </Box>
        <Box>
          <Typography variant="subtitle1" component="h2" sx={{ fontSize: '0.975rem', lineHeight: 1.3 }}>{t('title')}</Typography>
          <Typography variant="caption" color="text.secondary">{t('hint')}</Typography>
        </Box>
      </Stack>
      <Stack direction="row" flexWrap="wrap" gap={1}>
        {events.map(item => (
          <Button key={item.id} size="small" color="secondary" disabled={working !== undefined}
            data-simulation={item.id} onClick={() => void run(item.id)}
            sx={theme => ({ bgcolor: tint(theme, 'secondary', 0.12), '&:hover': { bgcolor: tint(theme, 'secondary', 0.2) } })}>
            {localized(item.label)}
          </Button>
        ))}
      </Stack>
      {error && <Typography variant="body2" color="error">{error}</Typography>}
    </Stack>
  );
}
