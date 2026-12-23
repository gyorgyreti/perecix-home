import { Box, IconButton, Tab, Tabs, Typography } from '@mui/material';
import ArrowBack from '@mui/icons-material/ArrowBack';
import { actions, driverLabel, properties, useI18n, useMessages, writable, type DashboardState } from '@george-home/shared-ui';
import { useEffect, useMemo, useState } from 'react';
import { automationMessages } from '../automationMessages';
import { appMessages } from '../messages';
import type { AdminUser, AiApproval, CatalogController, CentralApi, SettableFeature, WatchableReading } from '../data/api';
import { AutomationsPanel, ScenesPanel } from './AutomationsPanel';
import { isProposal } from './AiApprovals';

export const SCENES_ROUTE = '#/jelenetek';
export const AUTOMATIONS_ROUTE = '#/automatizmusok';
export type AutomationView = 'scenes' | 'automations';

export function readAutomationRoute(hash: string): AutomationView | undefined {
  if (hash === SCENES_ROUTE) return 'scenes';
  if (hash === AUTOMATIONS_ROUTE) return 'automations';
  return undefined;
}

type LiveCapability = { type: string; category?: string; options?: Record<string, unknown>; state?: Record<string, unknown> };
type LiveChannel = { index: number; name?: string | null; tags?: string[]; capabilities?: LiveCapability[] };
const SWITCHES = ['display_light', 'quiet', 'fresh_air', 'xfan', 'ionizer'];
const list = (value: unknown) => (Array.isArray(value) ? value.map(String) : undefined);

/** What an automation may set on a device besides on/off (as automations.settable_features on the central): its
 * writable settings, its buttons, a light's effect. */
/** Whether this instance really has a property or action of its capability (as automations.applies on the central):
 * a light's by its colour modes and effects, a player's or vacuum's by its "supported" list, a choice by its values. */
function applies(item: LiveCapability, name: string, kind: 'property' | 'action', open = false, values?: string[]) {
  const options = item.options ?? {};
  if (item.type === 'light' && kind === 'property') {
    const modes = list(options.color_modes) ?? ['onoff'];
    if (name === 'brightness') return !(modes.length === 1 && modes[0] === 'onoff');
    if (name === 'color') return modes.some(mode => ['rgb', 'rgbw', 'rgbww'].includes(mode));
    if (name === 'color_temp') return modes.some(mode => ['color_temp', 'rgbww'].includes(mode));
    if (name === 'white') return modes.some(mode => ['rgbw', 'white'].includes(mode));
    if (name === 'effect' || name === 'effect_speed') return !!list(options.effects)?.length;
    if (name === 'background_color') return options.background === true;
  }
  const supported = list(options.supported);
  if (supported && (kind === 'action' || name === 'volume' || name === 'muted')) {
    return supported.includes(name) || (name === 'muted' && supported.includes('mute'));
  }
  return !(open && !values?.length);
}

function featuresOf(channels: LiveChannel[]): SettableFeature[] {
  const found: SettableFeature[] = [];
  for (const channel of channels) {
    for (const item of channel.capabilities ?? []) {
      const options = item.options ?? {};
      const base = { channel: channel.index, capability: item.type, instance: (item as { instance?: number }).instance ?? 1,
        label: typeof options.label === 'string' ? options.label : null, channel_name: channel.name ?? null };
      for (const spec of properties(item as never)) {
        if (!writable(spec) || !applies(item, spec.name, 'property', spec.open, spec.values)) continue;
        if (spec.type === 'bool') found.push({ ...base, property: spec.name, kind: 'bool' });
        else if (spec.type === 'number') {
          found.push({ ...base, property: spec.name, kind: 'number', min: spec.min ?? null, max: spec.max ?? null,
            step: spec.step ?? null, unit: spec.unit ?? null });
        } else if (spec.type === 'enum' && spec.values?.length) {
          found.push({ ...base, property: spec.name, kind: 'enum', values: spec.values,
            titles: (options.titles as Record<string, string> | undefined) ?? {}, steady: !!spec.nullable });
        } else if (spec.type === 'color') found.push({ ...base, property: spec.name, kind: 'color' });
        else if (spec.type === 'text') found.push({ ...base, property: spec.name, kind: 'text' });
      }
      for (const action of actions(item as never)) {
        // An argument from a list the device did not give (a key without its keys): not this device's.
        if (!applies(item, action.name, 'action') || action.args.some(arg => arg.fromDevice && !arg.values)) continue;
        if (action.args.length === 0) {
          found.push({ ...base, property: null, action: action.name, kind: 'press', confirm: !!options.confirm });
        } else {
          found.push({ ...base, property: null, action: action.name, kind: 'action', args: action.args.map(arg => ({
            name: arg.name, type: arg.type, values: arg.values ?? null,
            titles: (options.titles as Record<string, string> | undefined) ?? {},
            ...(arg.min !== undefined ? { min: arg.min } : {}), ...(arg.max !== undefined ? { max: arg.max } : {}),
            ...(arg.step !== undefined ? { step: arg.step } : {}) })) });
        }
      }
    }
  }
  return found;
}

// What a condition does not watch through a reading: a button's presses (the "button press" trigger), a button.
const UNWATCHED = ['event', 'button'];
const TEXT_READINGS = ['text', 'appliance', 'media', 'vacuum'];

/** What a condition may watch on a device (as automations.watchable_features on the central): every readable on/off,
 * number, choice and text of every channel (a strip's sockets, a sensor, a door, a cover's state…). */
function readingsOf(channels: LiveChannel[]): WatchableReading[] {
  const found: WatchableReading[] = [];
  for (const channel of channels) {
    for (const item of channel.capabilities ?? []) {
      const kind = item.type.split(':')[0];
      if (UNWATCHED.includes(kind)) continue;
      const options = item.options ?? {};
      const base = { channel: channel.index, capability: item.type, instance: (item as { instance?: number }).instance ?? 1,
        label: typeof options.label === 'string' ? options.label : null, channel_name: channel.name ?? null };
      for (const spec of properties(item as never)) {
        if (!spec.access.includes('read') || !applies(item, spec.name, 'property', spec.open, spec.values)) continue;
        if (spec.type === 'bool') found.push({ ...base, property: spec.name, kind: 'bool' });
        else if (spec.type === 'number') found.push({ ...base, property: spec.name, kind: 'number', unit: spec.unit ?? null });
        else if (spec.type === 'enum' && spec.values?.length) {
          found.push({ ...base, property: spec.name, kind: 'enum', values: spec.values,
            titles: (options.titles as Record<string, string> | undefined) ?? {} });
        } else if (spec.type === 'text' && TEXT_READINGS.includes(kind) && spec.name !== 'image') {
          found.push({ ...base, property: spec.name, kind: 'text' });
        }
      }
    }
  }
  return found;
}

/** What an automation may choose on a device, from its live channels (as the central's /api/catalog gives it):
 * its channels with their button events, an air conditioner's own lists and switches, a swing's patterns and tracks. */
function choicesOf(device: { kind?: string | null; channels?: unknown; meter?: unknown; driver?: string; brightness?: unknown }, language: string) {
  const channels = Array.isArray(device.channels) ? (device.channels as LiveChannel[]) : [];
  const find = (type: string) => channels.flatMap(channel => channel.capabilities ?? []).find(item => item.type === type);
  const climate = device.kind === 'climate' ? find('climate') : undefined;
  const swing = device.kind === 'baby_swing' ? find('swing') : undefined;
  const events = (channel: LiveChannel) => list(channel.capabilities?.find(item => item.type === 'event')?.options?.events);
  const features = featuresOf(channels);
  const readings = readingsOf(channels);
  return {
    metered: !!device.meter,
    driver: device.driver ?? null,
    ...(device.kind === 'switch' && typeof device.brightness === 'number' ? { dimmable: true } : {}),
    ...(features.length ? { features } : {}),
    ...(readings.length ? { readings } : {}),
    ...(channels.length > 1 || channels.some(channel => events(channel)?.length) ? {
      channels: channels.map(channel => ({ index: channel.index, tags: channel.tags ?? [],
        name: channel.name ? driverLabel(device.driver, channel.name, language) : channel.name,
        ...(events(channel)?.length ? { events: events(channel) } : {}) })) } : {}),
    ...(climate ? { climate: {
      modes: list(climate.options?.modes)?.filter(mode => mode !== 'off'), fan_modes: list(climate.options?.fan_modes),
      swing_modes: list(climate.options?.swing_modes), swing_horizontal_modes: list(climate.options?.swing_horizontal_modes),
      preset_modes: list(climate.options?.preset_modes),
      switches: SWITCHES.filter(name => climate.state?.[name] !== null && climate.state?.[name] !== undefined) } } : {}),
    ...(swing ? { swing: { patterns: list(swing.options?.patterns), tracks: list(swing.options?.tracks) } } : {}),
  };
}

/** The controllers and devices the user can see, with their access level and choices, from the live state. */
function catalogOf(state: DashboardState | undefined, language: string): CatalogController[] {
  if (!state) return [];
  return state.edges.map(edge => ({
    target: edge.id, name: edge.name, online: edge.online,
    devices: edge.devices.map(device => ({ id: device.id, name: device.name, kind: device.kind, access: device.access, tags: device.tags,
      ...choicesOf(device as never, language) })),
  }));
}

/** Scenes and automations of the signed-in user (an admin sees everyone's), as a page of its own. */
export function AutomationPage({ api, view, state, isAdmin, refreshKey, onNavigate, onBack }: {
  api: CentralApi; view: AutomationView; state: DashboardState | undefined; isAdmin: boolean; refreshKey: string;
  onNavigate: (hash: string) => void; onBack: () => void;
}) {
  const t = useMessages(automationMessages);
  const app = useMessages(appMessages);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const { language } = useI18n();
  const catalog = useMemo(() => catalogOf(state, language), [state, language]);

  useEffect(() => {
    if (isAdmin) api.getUsers().then(setUsers, () => setUsers([]));
  }, [api, isAdmin, refreshKey]);

  // The user's AI's proposals for this page (they also show as cards on every page).
  const proposals = ((state as { ai?: { approvals?: AiApproval[] } } | undefined)?.ai?.approvals ?? []).filter(isProposal);
  const props = { api, catalog, users, isAdmin, refreshKey, proposals };
  return (
    <Box>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2 }}>
        <IconButton aria-label={app('backToOverview')} onClick={onBack} edge="start"><ArrowBack /></IconButton>
        <Typography variant="h4" component="h1">{t('pageTitle')}</Typography>
      </Box>
      <Tabs value={view} onChange={(_, next: AutomationView) => onNavigate(next === 'scenes' ? SCENES_ROUTE : AUTOMATIONS_ROUTE)}
        variant="scrollable" allowScrollButtonsMobile sx={{ mb: 3, borderBottom: 1, borderColor: 'divider' }}>
        <Tab value="scenes" label={t('tabScenes')} />
        <Tab value="automations" label={t('tabAutomations')} />
      </Tabs>
      {view === 'scenes' ? <ScenesPanel {...props} /> : <AutomationsPanel {...props} />}
    </Box>
  );
}
