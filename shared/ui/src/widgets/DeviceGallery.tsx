import { Box, Stack, Typography } from '@mui/material';
import { useState } from 'react';
import { useMessages } from '../i18n';
import { platformMessages } from '../messages';
import type { Device, DeviceCommand } from '../types';
import { availableSizes, type AnyDeviceDefinition } from './definition';
import { DeviceFullView } from './DeviceFullView';
import { DeviceWidget, WidgetCell, widgetGridSx } from './DeviceWidget';

export interface DeviceGalleryProps {
  definition: AnyDeviceDefinition;
  device: Device;
  online?: boolean;
  pending?: boolean;
  pendingLabel?: string;
}

/**
 * Storybook helper: every widget size a device package defines, plus its full
 * view, with a local fake backend (commands apply immediately).
 */
export function DeviceGallery({ definition, device: initial, online = true, pending = false, pendingLabel }: DeviceGalleryProps) {
  const t = useMessages(platformMessages);
  const [device, setDevice] = useState(initial);
  const send = (command: DeviceCommand) => {
    if (command.on !== undefined || command.brightness !== undefined) setDevice(current => ({ ...current, ...command }) as Device);
  };
  const view = { device, online, pending, pendingLabel, interactivePending: true, send };
  const noop = () => undefined;
  const sizeLabel = { small: t('sizeSmall'), medium: t('sizeMedium'), large: t('sizeLarge') };
  return (
    <Stack spacing={4} sx={{ p: 2, maxWidth: 1000 }}>
      <Box>
        <Typography variant="overline" color="text.secondary">
          {t('widgets')}: {availableSizes(definition).map(size => sizeLabel[size] + (size === definition.defaultSize ? ` (${t('default')})` : '')).join(', ')}
        </Typography>
        <Box sx={widgetGridSx}>
          {availableSizes(definition).map(size => (
            <WidgetCell key={size} size={size}>
              <DeviceWidget definition={definition} view={view} name={device.name} size={size}
                onSizeChange={noop} onOpen={noop} onRename={noop} onDelete={noop} />
            </WidgetCell>
          ))}
        </Box>
      </Box>
      <Box>
        <Typography variant="overline" color="text.secondary">{t('fullView')}</Typography>
        <DeviceFullView definition={definition} view={view} name={device.name} locationName="Storybook"
          onBack={noop} onRename={noop} onDelete={noop} />
      </Box>
    </Stack>
  );
}
