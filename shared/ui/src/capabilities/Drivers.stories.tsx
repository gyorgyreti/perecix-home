import { Box, Card, Chip, Stack, Typography } from '@mui/material';
import type { Meta, StoryObj } from '@storybook/react';
import { I18nProvider } from '../i18n';
import { DeviceCapabilityView } from './DeviceCapabilityView';
import { driverPreviews } from './driverPreview';
import type { DeviceV1 } from './model';
import { useCapabilityState } from './useCapabilityState';
import type { ViewSize } from './capabilityViews';

/** Static mode: the driver's own models, commands applied in the browser by the catalogue (no backend). */
function PreviewDevice({ initial, size, label }: { initial: DeviceV1; size: ViewSize; label: string }) {
  const { device, log, onSet, onLive, onAction } = useCapabilityState(initial);
  const width = size === 'small' ? 200 : size === 'medium' ? 280 : size === 'large' ? 420 : 520;
  return (
    <Card sx={{ p: 2, width, flex: 'none' }}>
      <Typography variant="caption" color="text.secondary">{label}</Typography>
      <Typography fontWeight={600} mb={1}>{device.name}</Typography>
      <DeviceCapabilityView device={device} size={size} onSet={onSet} onLive={onLive} onAction={onAction} />
      {size === 'full' && log.length > 0 && (
        <Box component="pre" sx={{ mt: 2, mb: 0, p: 1, fontSize: 11, bgcolor: 'action.hover', borderRadius: 1, overflow: 'auto' }}>
          {log.join('\n')}
        </Box>
      )}
    </Card>
  );
}

function DriverGallery({ driver, language }: { driver: string; language: 'hu' | 'en' }) {
  const drivers = driverPreviews().filter(item => driver === 'all' || item.manifest.id === driver);
  return (
    <I18nProvider language={language} onLanguageChange={() => undefined}>
      <Stack gap={4} p={2}>
        {drivers.map(({ manifest, models }) => (
          <Stack key={manifest.id} gap={2}>
            <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" useFlexGap>
              <Typography variant="h5">{manifest.name}</Typography>
              <Chip size="small" label={manifest.id} />
              <Chip size="small" variant="outlined" label={`quality: ${manifest.quality}`} />
              <Chip size="small" variant="outlined" label={manifest.transport} />
              {(manifest.ui?.extras ?? []).map(extra => <Chip key={extra} size="small" color="info" label={`extra: ${extra}`} />)}
            </Stack>
            {models.map(model => (
              <Stack key={model.name} gap={1}>
                <Typography variant="subtitle1" fontWeight={600}>
                  {model.name}{model.quirks.length ? ` · quirks: ${model.quirks.join(', ')}` : ''}
                </Typography>
                <Stack direction="row" gap={2} flexWrap="wrap" useFlexGap alignItems="flex-start">
                  {(['small', 'medium', 'large', 'full'] as ViewSize[]).map(size => (
                    <PreviewDevice key={size} initial={model.device} size={size} label={size} />
                  ))}
                  <PreviewDevice initial={{ ...model.device, online: false }} size="medium" label="offline" />
                  <PreviewDevice initial={{ ...model.device, channels: model.device.channels.map(channel => ({
                    ...channel, capabilities: channel.capabilities.map(item => ({ ...item, assumed: true })) })) }}
                    size="medium" label="assumed state" />
                </Stack>
              </Stack>
            ))}
          </Stack>
        ))}
      </Stack>
    </I18nProvider>
  );
}

const ids = ['all', ...driverPreviews().map(item => item.manifest.id)];

const meta: Meta<typeof DriverGallery> = {
  title: 'Drivers/Gallery',
  component: DriverGallery,
  args: { driver: 'all', language: 'hu' },
  argTypes: {
    driver: { control: 'select', options: ids },
    language: { control: 'inline-radio', options: ['hu', 'en'] },
  },
  parameters: { layout: 'fullscreen' },
};
export default meta;

type Story = StoryObj<typeof DriverGallery>;

/** Every driver folder (drivers/<id>/manifest.json + models.json), every model, every size and state. */
export const AllDrivers: Story = {};
