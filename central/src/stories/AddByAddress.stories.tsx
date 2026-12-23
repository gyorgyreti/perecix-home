/**
 * Adding a contributed driver's device by its address (the add-device dialog's section), with a stand-in API: the
 * address 10.0.0.99 does not answer, any other is added.
 */
import { Box } from '@mui/material';
import type { Meta, StoryObj } from '@storybook/react';
import { ApiError } from '@george-home/shared-ui';
import { AddByAddress } from '../components/AddByAddress';
import type { CentralApi, ManualDriver } from '../data/api';

const drivers: ManualDriver[] = [
  { driver: 'pelda_kft_smart_plug_mini', name: 'Példa Kft. Smart Plug Mini', kind: 'switch', quality: 'draft' },
  { driver: 'acme_lamp', name: 'Acme Lamp', kind: 'lamp', quality: 'bronze' },
];

const api = {
  async addDevice(_target: string, input: { address: string }) {
    await new Promise(resolve => setTimeout(resolve, 400));
    if (input.address === '10.0.0.99') throw new ApiError('unreachable', 409, 'unreachable');
  },
} as unknown as CentralApi;

const meta: Meta<typeof AddByAddress> = {
  title: 'Eszközök/Hozzáadás cím alapján',
  component: AddByAddress,
  args: { target: 'edge-otthon', drivers, api, onAdded: () => undefined },
  decorators: [Story => <Box sx={{ maxWidth: 560, p: 2 }}><Story /></Box>],
};
export default meta;

export const Contributed: StoryObj<typeof AddByAddress> = {};
