import { Card, Stack, Typography } from '@mui/material';
import type { Meta, StoryObj } from '@storybook/react';
import { I18nProvider } from '../i18n';
import type { ViewSize } from './capabilityViews';
import { DeviceCapabilityView } from './DeviceCapabilityView';
import { catalog, sampleState, type CapabilityV1, type DeviceV1 } from './model';
import { useCapabilityState } from './useCapabilityState';

/** One preview instance of every catalogue capability (generic ones with a typical shape). */
function examples(): CapabilityV1[] {
  const items: CapabilityV1[] = [];
  for (const [type, spec] of Object.entries(catalog.capabilities)) {
    if (spec.classes) {
      for (const sensorClass of Object.keys(spec.classes)) items.push({ type: `sensor:${sensorClass}`, category: 'main', state: {} });
      continue;
    }
    const options: Record<string, unknown> =
      type === 'light' ? { color_modes: ['rgb'], effects: ['rainbow_fade', 'red_pulse', 'white_strobe'] }
        : type === 'media' ? { apps: ['youtube', 'netflix'], keys: ['home', 'back', 'ok'] }
          : type === 'climate' ? { modes: ['off', 'heat', 'cool', 'auto'], fan_modes: ['auto', 'low', 'high'] }
            : type === 'number' ? { access: ['read', 'write'], min: 0, max: 3600, step: 60, unit: 's', label: 'Auto-off' }
              : type === 'enum' ? { access: ['read', 'write'], values: ['eco', 'normal', 'boost'], label: 'Mode' }
                : type === 'binary' ? { access: ['read', 'write'], label: 'Child lock' } : {};
    items.push({ type, category: 'main', options, state: {} });
  }
  return items.map(item => ({ ...item, state: sampleState(item) }));
}

function One({ item, size }: { item: CapabilityV1; size: ViewSize }) {
  const initial: DeviceV1 = { id: `example-${item.type.replace(':', '-')}`, controller: 'preview', name: item.type, online: true,
    channels: [{ index: 1, capabilities: [item] }] };
  const { device, onSet, onLive, onAction } = useCapabilityState(initial);
  return (
    <Card sx={{ p: 2, width: size === 'small' ? 200 : size === 'full' ? 460 : 300, flex: 'none' }}>
      <Typography variant="caption" color="text.secondary">{item.type}</Typography>
      <DeviceCapabilityView device={device} size={size} onSet={onSet} onLive={onLive} onAction={onAction} />
    </Card>
  );
}

function Catalogue({ size, language }: { size: ViewSize; language: 'hu' | 'en' }) {
  return (
    <I18nProvider language={language} onLanguageChange={() => undefined}>
      <Stack direction="row" gap={2} flexWrap="wrap" useFlexGap alignItems="flex-start" p={2}>
        {examples().map(item => <One key={item.type} item={item} size={size} />)}
      </Stack>
    </I18nProvider>
  );
}

const meta: Meta<typeof Catalogue> = {
  title: 'Capabilities/Catalogue',
  component: Catalogue,
  args: { size: 'medium', language: 'hu' },
  argTypes: {
    size: { control: 'inline-radio', options: ['small', 'medium', 'large', 'full'] },
    language: { control: 'inline-radio', options: ['hu', 'en'] },
  },
  parameters: { layout: 'fullscreen' },
};
export default meta;

/** Every capability of drivers/_core/catalog.json with the shared controls. */
export const EveryCapability: StoryObj<typeof Catalogue> = {};
