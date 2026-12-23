import type { Meta, StoryObj } from '@storybook/react';
import { DeviceGallery } from '@george-home/shared-ui';
import { switchDefinition } from './index';

const device = { id: 'switch', name: 'Fali kapcsoló', kind: 'switch' as const, on: true };

const meta = {
  title: 'Devices/Kapcsoló',
  component: DeviceGallery,
  args: { definition: switchDefinition, device },
} satisfies Meta<typeof DeviceGallery>;

export default meta;
type Story = StoryObj<typeof meta>;

export const On: Story = {};
export const Off: Story = { args: { device: { ...device, on: false } } };
export const Offline: Story = { args: { online: false } };
export const PendingCommand: Story = { args: { pending: true } };
