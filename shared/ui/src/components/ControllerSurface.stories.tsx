import type { Meta, StoryObj } from '@storybook/react';
import { Chip } from '@mui/material';
import { ControllerSurface } from './ControllerSurface';

const meta = {
  title: 'Shared/ControllerSurface',
  component: ControllerSurface,
  args: {
    controller: {
      id: 'edge-home',
      name: 'Home (mock)',
      fixed: true,
      created_in_ui: false,
      online: true,
      devices: [
        { id: 'lamp', name: 'Reading lamp', kind: 'lamp', on: true },
        { id: 'switch', name: 'Wall switch', kind: 'switch', on: false },
      ],
    },
    renderDevice: device => <Chip key={device.id} label={device.kind === 'weather_station' ? device.name
      : `${device.name}: ${device.on === null ? 'ismeretlen' : device.on ? 'be' : 'ki'}`} />,
    onRename: () => undefined,
    onDelete: () => undefined,
  },
} satisfies Meta<typeof ControllerSurface>;

export default meta;
type Story = StoryObj<typeof meta>;

export const OnlineController: Story = {};
export const OfflineWithLastKnownData: Story = {
  args: {
    controller: {
      id: 'edge-holiday-home',
      name: 'Holiday home (mock)',
      fixed: true,
      created_in_ui: false,
      online: false,
      devices: [{ id: 'lamp', name: 'Garden light', kind: 'lamp', on: true }],
    },
  },
};
