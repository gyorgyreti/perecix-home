import type { Meta, StoryObj } from '@storybook/react';
import { Chip } from '@mui/material';
import { ControllerCard } from './ControllerCard';

const meta = {
  title: 'Shared/ControllerCard',
  component: ControllerCard,
  args: {
    title: 'Otthon (mock)',
    controllerId: 'edge-otthon',
    online: true,
    children: <Chip label="Simulated device" />,
    onRename: () => undefined,
    onDelete: () => undefined,
  },
} satisfies Meta<typeof ControllerCard>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Online: Story = {};
export const Offline: Story = { args: { online: false } };
export const Editing: Story = { args: { dragHandle: <span aria-hidden>⠿</span> } };
