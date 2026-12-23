import type { Meta, StoryObj } from '@storybook/react';
import { EdgePanel } from './EdgePanel';

const meta = {
  title: 'Edge/EdgePanel',
  component: EdgePanel,
} satisfies Meta<typeof EdgePanel>;

export default meta;
type Story = StoryObj<typeof meta>;

export const LocalReadOnlyPreview: Story = {};
