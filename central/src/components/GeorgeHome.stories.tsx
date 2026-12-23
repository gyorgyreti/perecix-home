import type { Meta, StoryObj } from '@storybook/react';
import type { DashboardState } from '@george-home/shared-ui';
import type { CentralApi } from '../data/api';
import { GeorgeHome } from './GeorgeHome';

const fixture: DashboardState = {
  edges: [
    {
      id: 'edge-otthon',
      name: 'Otthon (mock)',
      fixed: true,
      created_in_ui: false,
      online: true,
      devices: [
        { id: 'd-000000000001', name: 'Olvasólámpa', kind: 'lamp', driver: 'triones', real: true, simulated: true,
          on: true, brightness: 70, color: '#ffb060', effect: null, effect_speed: 50 },
        { id: 'd-000000000002', name: 'Fali kapcsoló', kind: 'switch', driver: 'tuya', real: true, simulated: true, on: false },
        { id: 'd-000000000003', name: 'Hibás lámpa', kind: 'lamp', driver: 'triones', real: true, simulated: true,
          on: true, brightness: 70, color: '#ffffff', online: false },
        { id: 'd-000000000004', name: 'Konyha 2PM', kind: 'switch', driver: 'shelly', real: true, simulated: true, on: true,
          channels: [1, 2].map(index => ({ index, capabilities: [
            { type: 'switch', device_class: 'outlet', category: 'main', state: { on: index === 1 } },
            { type: 'power_meter', category: 'main', state: { power: index === 1 ? 42.7 : 0, voltage: 230.4, current: index === 1 ? 0.21 : 0, energy: 1.5 } },
          ] })) } as never,
      ],
    },
    {
      id: 'sim-nyaralo',
      name: 'Szimulált vezérlő',
      fixed: false,
      created_in_ui: true,
      online: false,
      devices: [{ id: 'd-000000000005', name: 'Teraszlámpa', kind: 'lamp', driver: 'triones', on: null, brightness: null }],
    },
  ],
  commands: [],
  websocket_port: 8767,
  account: { id: 'story-admin', email: 'dev@george-home.local', name: 'dev', role: 'admin', created_at: 1700000000 },
  notifications: { unread: 0, items: [] },
  requests_pending: 0,
};

const noBackend = async (): Promise<never> => { throw new Error('Storybook: no account backend'); };

function createStoryDataSource(rejectLoad = false): CentralApi {
  return {
    async login() {},
    async logout() {},
    async load() {
      if (rejectLoad) throw new Error('Nincs bejelentkezett munkamenet.');
      return fixture;
    },
    subscribe() {
      return () => undefined;
    },
    async command() { return fixture; },
    async renameController() {},
    async renameDevice() {},
    async addController() {},
    async setWidgetSize() {},
    async setPreferences() {},
    async deleteController() {},
    async deleteDevice() {},
    async getAnalytics() { throw new Error('Storybook: no analytics backend'); },
    async getDeviceSettings() { throw new Error('Storybook: no settings backend'); },
    async saveDeviceSettings() { throw new Error('Storybook: no settings backend'); },
    async runDeviceAction() { throw new Error('Storybook: no settings backend'); },
    register: noBackend,
    getAccount: noBackend,
    updateProfile: noBackend,
    changePassword: noBackend,
    setNotificationChannels: noBackend,
    subscribePush: noBackend,
    unsubscribePush: noBackend,
    sendTestNotification: noBackend,
    async getMailbox() { return []; },
    async markNotificationsRead() {},
    async getCatalog() { return []; },
    async getOwnRequests() { return []; },
    requestAccess: noBackend,
    cancelRequest: noBackend,
    async getUsers() { return []; },
    async getAllRequests() { return []; },
    decideRequest: noBackend,
    setUserAccess: noBackend,
    setUserRole: noBackend,
    deleteUser: noBackend,
    getMailSettings: noBackend,
    saveMailSettings: noBackend,
    sendTestMail: noBackend,
    holdMail: noBackend,
    runScene: noBackend,
    getAutomations: noBackend,
    saveScene: noBackend,
    deleteScene: noBackend,
    saveAutomation: noBackend,
    deleteAutomation: noBackend,
    runAutomation: noBackend,
    setAutomationLocation: noBackend,
  };
}

const meta = {
  title: 'Central/GeorgeHome',
  component: GeorgeHome,
  args: { dataSource: createStoryDataSource() },
} satisfies Meta<typeof GeorgeHome>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Dashboard: Story = {};
export const EdgeCommandPending: Story = {
  args: {
    dataSource: {
      ...createStoryDataSource(),
      async load() {
        return {
          ...fixture,
          commands: [{ id: 'local-fixture-command', edge_id: 'edge-otthon', device_id: 'lamp', on: false,
            status: 'delivered', created_at: 1700000000, expires_at: 4102444800 }],
        };
      },
    },
  },
};
export const SignIn: Story = { args: { dataSource: createStoryDataSource(true) } };
