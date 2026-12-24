/**
 * The event log (Admin → Event log) with a stand-in API: commands, settings, a failed and a good sign-in, an
 * automation that ran by itself, a command through the public API and one from far away (the relay).
 */
import { Box } from '@mui/material';
import type { Meta, StoryObj } from '@storybook/react';
import { EventLogPanel } from '../components/EventLogPanel';
import type { CentralApi, EventEntry, EventFilter } from '../data/api';

const now = Date.UTC(2026, 10, 28, 18, 30) / 1000;
const base = { ok: true, actor_id: 'u-1', actor: 'Anna', source: 'ui', ip: '192.168.0.23', target: 'edge-otthon',
  target_name: 'Home', device_id: null, device_name: null, details: {} };
const EVENTS: EventEntry[] = [
  { ...base, id: 9, at: now - 40, kind: 'device', action: 'command', device_id: 'd-1', device_name: 'Living room lamp', details: { on: true } },
  { ...base, id: 8, at: now - 300, kind: 'device', action: 'command', source: 'api', device_id: 'd-2', device_name: 'Hue Bridge',
    details: { set: { brightness: 30 }, path: '/api/v1/devices/d-2/5/light' } },
  { ...base, id: 7, at: now - 1800, kind: 'automation', action: 'automation_triggered', actor_id: null, actor: 'Evening lights',
    source: 'automation', ip: null, target: null, target_name: null },
  { ...base, id: 6, at: now - 3600, kind: 'device', action: 'settings', device_id: 'd-3', device_name: 'Kitchen', details: { name: 'Kitchen' } },
  { ...base, id: 5, at: now - 7200, kind: 'account', action: 'login', target: null, target_name: null, details: { email: 'anna@example.com' } },
  { ...base, id: 4, at: now - 7260, kind: 'account', action: 'login', ok: false, actor_id: null, actor: 'anna@example.com', target: null,
    target_name: null, details: { email: 'anna@example.com', reason: 'invalid_credentials' } },
  { ...base, id: 3, at: now - 86400, kind: 'admin', action: 'role', actor: 'Peter', source: 'remote', ip: '203.0.113.4', target: null,
    target_name: null, details: { user_id: 'u-1', role: 'admin' } },
  { ...base, id: 2, at: now - 90000, kind: 'device', action: 'command', device_id: 'd-4', device_name: 'Living room speaker',
    details: { action: 'next', args: {} } },
  { ...base, id: 1, at: now - 95000, kind: 'system', action: 'controller_paired', actor_id: null, actor: 'rendszer', ip: '192.168.0.40',
    target: null, target_name: null },
];

const api = {
  async getEvents(filter: EventFilter) {
    const events = EVENTS.filter(item => (!filter.kind || item.kind === filter.kind) && (!filter.failed || !item.ok)
      && (!filter.actor || item.actor_id === filter.actor));
    return { events, next: null, actors: [{ id: 'u-1', name: 'Anna' }, { id: null, name: 'Evening lights' }] };
  },
} as unknown as CentralApi;

const meta: Meta<typeof EventLogPanel> = {
  title: 'Admin/Event log',
  component: EventLogPanel,
  args: { api },
  decorators: [Story => <Box sx={{ maxWidth: 900, p: 2 }}><Story /></Box>],
};
export default meta;

export const Events: StoryObj<typeof EventLogPanel> = {};
