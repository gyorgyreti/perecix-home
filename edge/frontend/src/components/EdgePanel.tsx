import { Alert, AppBar, Box, Container, Toolbar, Typography } from '@mui/material';
import { useState } from 'react';
import {
  AppLogo, ControllerSurface, DeviceFullView, DeviceWidget, resolveDefinition, WidgetCell,
  type Controller, type Device, type DeviceRegistry, type DeviceViewProps,
} from '@george-home/shared-ui';
import { switchDefinition } from '@george-home/mock-switch';
import { androidTvDefinition } from '@george-home/android-tv';
import { ledStripDefinition } from '@george-home/led-strip';
import { shellyDefinition } from '@george-home/shelly';
import { weatherStationDefinition } from '@george-home/weather-station';
import { mediaPlayerDefinition } from '@george-home/media-player';
import { lightsDefinition } from '@george-home/lights';
import { climateDefinition } from '@george-home/climate';
import { babySwingDefinition } from '@george-home/baby-swing';

const registry: DeviceRegistry = {
  // By what a device can do (capabilityKey), whatever its driver.
  'capability:light': ledStripDefinition,
  'capability:switch': switchDefinition,
  'capability:switches': shellyDefinition,
  'capability:media': androidTvDefinition,
  'capability:sensors': weatherStationDefinition,
  'capability:player': mediaPlayerDefinition,
  'capability:lights': lightsDefinition,
  'capability:climate': climateDefinition,
  'capability:swing': babySwingDefinition,
};

const previewController: Controller = {
  id: 'edge-local-preview',
  name: 'Edge local interface (preview)',
  fixed: true,
  created_in_ui: false,
  online: false,
  devices: [
    { id: 'lamp', name: 'LED-szalag', kind: 'lamp', driver: 'triones', on: null },
    { id: 'switch', name: 'Okosaljzat', kind: 'switch', driver: 'tuya', on: null },
  ],
};

function noConnection() {
  return;
}

export function EdgePanel() {
  const [open, setOpen] = useState<Device>();
  const viewFor = (device: Device): DeviceViewProps => ({
    device, online: previewController.online && device.online !== false, pending: false, send: noConnection,
  });

  return (
    <Box minHeight="100vh" bgcolor="background.default">
      <AppBar position="static" color="inherit" elevation={0} sx={{ borderBottom: 1, borderColor: 'divider' }}>
        <Toolbar><AppLogo extra="edge" /></Toolbar>
      </AppBar>
      <Container maxWidth="lg" sx={{ py: 4 }}>
        {open ? (
          <DeviceFullView definition={resolveDefinition(registry, open)} view={viewFor(open)} name={open.name}
            locationName={previewController.name} onBack={() => setOpen(undefined)}
            onRename={noConnection} onDelete={noConnection} />
        ) : (
          <>
            <Typography variant="h4" mb={2}>Local controller</Typography>
            <Alert severity="warning" sx={{ mb: 3 }}>
              A preview of the interface only. The edge's local API, its own sign-in and its LAN connection are not wired in yet; no physical device can be controlled.
            </Alert>
            <ControllerSurface controller={{ ...previewController, online: true }} onRename={noConnection} onDelete={noConnection}
              renderDevice={device => {
                const definition = resolveDefinition(registry, device);
                return (
                  <WidgetCell key={device.id} size={definition.defaultSize}>
                    <DeviceWidget definition={definition} view={viewFor(device)} name={device.name}
                      size={definition.defaultSize} onSizeChange={noConnection}
                      onOpen={() => setOpen(device)} onRename={noConnection} onDelete={noConnection} />
                  </WidgetCell>
                );
              }} />
          </>
        )}
      </Container>
    </Box>
  );
}
