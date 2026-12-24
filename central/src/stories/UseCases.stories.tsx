/**
 * Use cases: the real widgets and full views of the app (the same capability-based registry), with local fixtures
 * and commands applied in the browser – no backend. The toolbar switches the theme and the language.
 */
import { Box, Card, Stack, Typography } from '@mui/material';
import type { Meta, StoryObj } from '@storybook/react';
import { useState } from 'react';
import {
  builtinBackgroundSource, ClockTile, DeviceFullView, DeviceWidget, effectiveSize, GlassTile, NoAccessTile, resolveDefinition, ScreenBoard,
  WidgetCell, widgetGridSx,
  type BuiltinBackground, type Device, type DeviceCommand, type DeviceViewProps, type ScreenTypeId, type WidgetSize,
} from '@george-home/shared-ui';
import { ClimatePicker } from '@george-home/climate';
import { SwingPicker } from '@george-home/baby-swing';
import { registry } from '../registry';
import shellyFamilies from './shellyFamilies.json';
import { TagBar } from '../components/TagBar';
import { LabelsDialog } from '../components/LabelsDialog';
import type { CentralApi } from '../data/api';

type Fixture = { device: Device; size?: WidgetSize; online?: boolean; pending?: boolean; readOnly?: boolean; note: string };

const light = (on: boolean, modes: string[], extra: Record<string, unknown> = {}) => ({
  type: 'light', category: 'main', options: { color_modes: modes },
  state: { on, color_mode: modes[0], brightness: 70, color: '#ffb060', effect: null, effect_speed: 50, ...extra },
});
const sw = (on: boolean, deviceClass = 'outlet') => ({ type: 'switch', device_class: deviceClass, category: 'main', state: { on } });
const meter = (power: number) => ({ type: 'power_meter', category: 'main', state: { power, voltage: 230.4, current: power / 230, energy: 1.5 } });
const sensor = (kind: string, value: number) => ({ type: `sensor:${kind}`, category: 'main', state: { value } });

const lamp = (id: string, name: string, item: object, extra: Partial<Device> = {}) => ({
  id, name, kind: 'lamp', driver: 'triones', real: true, on: (item as { state: { on: boolean } }).state.on,
  channels: [{ index: 1, name, capabilities: [item] }], ...extra,
}) as unknown as Device;

const LIGHTS: Fixture[] = [
  { note: 'Colour lamp, on', device: lamp('d-l1', 'Living room strip', light(true, ['rgb'])) },
  { note: 'Colour lamp, off', device: lamp('d-l2', 'Kitchen counter', light(false, ['rgb'])) },
  { note: 'Lamp with brightness only (no colour picker)', device: lamp('d-l3', 'Room lamp', light(true, ['brightness'])) },
  { note: 'On/off lamp', device: lamp('d-l4', 'Stairs', light(false, ['onoff'])) },
  { note: 'In progress (the command is on its way)', pending: true, device: lamp('d-l5', 'Hall', light(true, ['rgb'])) },
  { note: 'Offline: the last known state', online: false, device: lamp('d-l6', 'Garden', light(true, ['rgb']), { online: false }) },
  { note: 'Protected: nobody can switch it', device: lamp('d-l7', 'Server room', light(true, ['brightness']), { protected: true }) },
  { note: 'View access only', readOnly: true, device: lamp('d-l8', "Children's room", light(true, ['rgb']), { access: 'view' }) },
  { note: 'LED BLE strip with white LEDs, large', size: 'large', device: lamp('d-l9', 'Under-bed strip', light(true, ['rgb', 'white'], { white: 40 }), { driver: 'triones' }) },
];

const plug = (id: string, name: string, on: boolean, power: number | null, extra: Partial<Device> = {}) => ({
  id, name, kind: 'switch', driver: 'tuya', real: true, on,
  channels: [{ index: 1, name, capabilities: power === null ? [sw(on)] : [sw(on), meter(power)] }], ...extra,
}) as unknown as Device;

const shelly = (id: string, name: string, first: { name: string; on: boolean; tags?: string[]; access?: string },
  second: { name: string; on: boolean; tags?: string[]; access?: string }) => ({
  id, name, kind: 'switch', driver: 'shelly', real: true, on: first.on || second.on,
  tags: [...(first.tags ?? []), ...(second.tags ?? [])],
  channels: [first, second].map((relay, position) => ({ index: position + 1, name: relay.name, tags: relay.tags ?? [],
    access: relay.access, capabilities: [sw(relay.on), meter(relay.on ? 42.7 : 0)] })),
}) as unknown as Device;

const SWITCHES: Fixture[] = [
  { note: 'Smart plug with a meter', device: plug('d-s1', 'Washing machine', true, 412.5) },
  { note: 'Smart plug without a meter', device: plug('d-s2', 'Fan', false, null) },
  { note: "Shelly 2PM: its relays' own names", device: shelly('d-s3', 'Kitchen 2PM', { name: 'Kitchen lamp', on: true, tags: ['Kitchen'] },
    { name: 'Cooker hood', on: false, tags: ['Kitchen', 'Empty house'] }) },
  { note: 'Shelly 2PM, medium', size: 'medium', device: shelly('d-s4', 'Bathroom 2PM', { name: 'Mirror light', on: true },
    { name: 'Ventilation', on: true }) },
  { note: 'Shelly 2PM, large: readings per relay', size: 'large', device: shelly('d-s5', 'Garage 2PM', { name: 'Gate', on: false },
    { name: 'Lamp', on: true }) },
  { note: 'One relay can only be viewed (access per channel)', device: shelly('d-s6', 'Entrance 2PM',
    { name: 'Doorbell', on: false, access: 'view' }, { name: 'Lamp', on: true, access: 'control' }) },
];

const station = (id: string, name: string, outdoor: [string, number][], indoor: [string, number][] = []) => ({
  id, name, kind: 'weather_station', driver: 'ecowitt', real: true, on: null,
  channels: [{ index: 1, label: 'outdoor', capabilities: outdoor.map(([kind, value]) => sensor(kind, value)) },
    ...(indoor.length ? [{ index: 2, label: 'indoor', capabilities: indoor.map(([kind, value]) => sensor(kind, value)) }] : [])],
}) as unknown as Device;

const FULL_STATION: [string, number][] = [['temperature', 15.9], ['humidity', 58], ['pressure', 1013.2], ['wind_speed', 12.5],
  ['wind_gust', 18.4], ['wind_direction', 238], ['rainfall', 0], ['precipitation', 1.2], ['irradiance', 143.2], ['uv_index', 1]];

const OTHERS: Fixture[] = [
  { note: 'Weather station, medium', device: station('d-w1', 'Weather station', FULL_STATION, [['temperature', 22.8], ['humidity', 48]]) },
  { note: 'Weather station, large', size: 'large', device: station('d-w2', 'Weather station', FULL_STATION, [['temperature', 22.8], ['humidity', 48]]) },
  { note: 'Temperature and humidity only (no wind, no rain)', size: 'small', device: station('d-w3', 'Balcony', [['temperature', 9.4], ['humidity', 71]]) },
  { note: 'TV', device: { id: 'd-t1', name: 'Living room TV', kind: 'tv', driver: 'androidtv', real: true, on: true,
    channels: [{ index: 1, capabilities: [{ type: 'media', device_class: 'tv', category: 'main',
      options: { apps: ['youtube', 'netflix'], keys: ['power', 'vol_up', 'vol_down'] },
      state: { on: true, volume: 18, muted: false, app: 'Netflix', source: null } }] }] } as unknown as Device },
];

/** A command applied to the fixture in the browser (what the controller would confirm). */
function apply(device: Device, command: DeviceCommand): Device {
  const channels = (device as { channels?: { index: number; capabilities: { type: string; state: Record<string, unknown> }[] }[] }).channels;
  if (!channels) return device;
  const params = (command as { params?: { channel?: number; capability?: string; set?: Record<string, unknown>; action?: string } }).params;
  // A player's playback actions, as the device would answer them.
  const playback: Record<string, Record<string, unknown>> = { pause: { playback: 'paused' }, play: { playback: 'playing' },
    stop: { on: false, playback: null, title: null, artist: null }, play_media: { on: true, playback: 'playing' } };
  if (command.action === 'capability' && params?.action) {
    if (!playback[params.action]) return device;
    params.set = playback[params.action];
  }
  const target = command.action === 'capability' ? params : { channel: 1, capability: undefined,
    set: command.on !== undefined ? { on: command.on } : command.brightness !== undefined ? { brightness: command.brightness } : {} };
  const next = channels.map(channel => channel.index !== target?.channel ? channel : {
    ...channel, capabilities: channel.capabilities.map(item => (!target.capability || item.type === target.capability)
      && ['switch', 'light', 'media'].includes(item.type) ? { ...item, state: { ...item.state, ...target.set } } : item) });
  const first = next[0]?.capabilities.find(item => typeof item.state.on === 'boolean');
  return { ...device, channels: next, on: first ? first.state.on : (device as { on?: unknown }).on } as unknown as Device;
}

function Widget({ fixture }: { fixture: Fixture }) {
  const [device, setDevice] = useState(fixture.device);
  const definition = resolveDefinition(registry, device);
  const view: DeviceViewProps = { device, online: fixture.online ?? true, pending: !!fixture.pending,
    readOnly: fixture.readOnly || !!device.protected, send: command => setDevice(current => apply(current, command)) };
  const size = fixture.size ?? definition.defaultSize;
  return (
    <WidgetCell size={size}>
      <Box sx={{ position: 'relative', height: '100%' }}>
        <DeviceWidget definition={definition} view={view} name={device.name} size={size} onOpen={() => undefined} onSizeChange={() => undefined} />
        <Typography variant="caption" color="text.secondary" sx={{ position: 'absolute', bottom: -18, left: 4 }} noWrap>{fixture.note}</Typography>
      </Box>
    </WidgetCell>
  );
}

function Gallery({ fixtures }: { fixtures: Fixture[] }) {
  return (
    <Box sx={{ ...widgetGridSx, rowGap: 4, p: 2, maxWidth: 1000 }}>
      {fixtures.map(fixture => <Widget key={fixture.device.id + fixture.note} fixture={fixture} />)}
    </Box>
  );
}

function FullView({ device }: { device: Device }) {
  const [current, setCurrent] = useState(device);
  const definition = resolveDefinition(registry, current);
  return (
    <Box p={2} maxWidth={1100}>
      <DeviceFullView definition={definition} name={current.name} locationName="Home" onBack={() => undefined}
        view={{ device: current, online: true, pending: false, send: command => setCurrent(value => apply(value, command)) }} />
    </Box>
  );
}

const TAGGED = [...LIGHTS.slice(0, 3), ...SWITCHES.slice(0, 3)].map((fixture, index) => ({
  ...fixture, device: { ...fixture.device, tags: index % 2 ? ['Christmas'] : ['Living room', 'Empty house'] } as Device }));

function TagsUseCase() {
  const [selected, setSelected] = useState<string | null>('Christmas');
  const shown = TAGGED.filter(fixture => !selected || (fixture.device.tags ?? []).includes(selected));
  return (
    <Stack p={2} gap={1} maxWidth={1000}>
      <TagBar tags={['Christmas', 'Living room', 'Empty house']} selected={selected} count={shown.length}
        onSelect={setSelected} onSwitchAll={() => undefined} />
      <Gallery fixtures={shown} />
    </Stack>
  );
}

const noBackend = { setDeviceLabels: async () => undefined } as unknown as CentralApi;

const meta: Meta = { title: 'Use cases' };
export default meta;

const media = (deviceClass: string, state: Record<string, unknown>, supported = ['pause', 'seek', 'volume', 'mute', 'next', 'previous', 'play', 'stop']) => ({
  type: 'media', device_class: deviceClass, category: 'main', options: { supported },
  state: { on: true, volume: 35, muted: false, app: 'Media player', source: null, playback: 'playing', title: 'Evening jazz',
    artist: 'Demo radio', album: 'Tuning in', image: null, position: 61, duration: 214, ...state },
});
const speaker = (id: string, name: string, item: object, members: [string, number][] = []) => ({
  id, name, kind: 'media_player', driver: 'cast', real: true, on: (item as { state: { on: boolean } }).state.on,
  channels: [{ index: 1, name, capabilities: [item] }, ...members.map(([member, volume], index) => ({
    index: index + 2, name: member, label: `member-${index}`,
    capabilities: [{ type: 'media', device_class: 'speaker', category: 'main', state: { on: null, volume, muted: false, app: null, source: null } }] }))],
}) as unknown as Device;

const PLAYERS: Fixture[] = [
  { note: 'Cast speaker, small', size: 'small', device: speaker('d-m1', 'Living room speaker', media('speaker', {})) },
  { note: 'Cast speaker, medium', device: speaker('d-m2', 'Living room speaker', media('speaker', {})) },
  { note: 'Paused, large', size: 'large', device: speaker('d-m3', 'Kitchen', media('speaker', { playback: 'paused' })) },
  { note: 'Live radio: no skipping', device: speaker('d-m4', 'Study', media('speaker', { title: 'Radio', artist: null, duration: null },
    ['pause', 'volume', 'mute', 'play', 'stop'])) },
  { note: 'Silence (nothing plays)', device: speaker('d-m5', 'Bedroom', media('speaker', { on: false, playback: null, title: null, artist: null, app: null })) },
  { note: "Speaker group, large: its members' volume", size: 'large', device: speaker('d-m6', 'Whole house', media('group', {}),
    [['Living room', 40], ['Kitchen', 25], ['Bedroom', 20]]) },
  { note: 'Offline', online: false, device: speaker('d-m7', 'Terasz', media('speaker', {})) },
];

/** A Screen as a wall tablet shows it: glass tiles on a background, commands applied in the browser. */
function ScreenTile({ device, size }: { device: Device; size: WidgetSize }) {
  const [current, setCurrent] = useState(device);
  const definition = resolveDefinition(registry, current);
  return (
    <GlassTile>
      <DeviceWidget definition={definition} name={current.name} size={effectiveSize(definition, size)} bare
        view={{ device: current, online: true, pending: false, send: command => setCurrent(value => apply(value, command)) }}
        onSizeChange={() => undefined} onOpen={() => undefined} />
    </GlassTile>
  );
}

function ScreenUseCase({ type, background, tiles, clear = false }: {
  type: ScreenTypeId; background: BuiltinBackground; tiles: { device?: Device | 'clock'; col: number; row: number; size: WidgetSize }[];
  clear?: boolean;
}) {
  return (
    <Box sx={{ height: '85vh', borderRadius: 3, overflow: 'hidden' }}>
      <ScreenBoard type={type} background={builtinBackgroundSource(background)} label="Screen" tileStyle={clear ? 'clear' : 'frosted'}
        items={tiles.map((tile, index) => ({ key: String(index), col: tile.col, row: tile.row, size: tile.size,
          node: tile.device === 'clock' ? <GlassTile><ClockTile size={tile.size} /></GlassTile>
            : tile.device ? <ScreenTile device={tile.device} size={tile.size} /> : <NoAccessTile text="No access" /> }))} />
    </Box>
  );
}

export const ScreenTablet: StoryObj = {
  name: 'Screen: landscape tablet (Northern lights)',
  render: () => <ScreenUseCase type="tablet_landscape" background="aurora" tiles={[
    { device: LIGHTS[0].device, col: 0, row: 0, size: 'large' },
    { device: PLAYERS[1].device, col: 2, row: 0, size: 'large' },
    { device: OTHERS[0].device, col: 4, row: 0, size: 'large' },
    { device: SWITCHES[2].device, col: 0, row: 2, size: 'medium' },
    { device: SWITCHES[0].device, col: 2, row: 2, size: 'small' },
    { col: 3, row: 2, size: 'small' },
  ]} />,
};
export const ScreenTabletClear: StoryObj = {
  name: 'Screen: clear glass tiles (Northern lights)',
  render: () => <ScreenUseCase type="tablet_landscape" background="aurora" clear tiles={[
    { device: LIGHTS[0].device, col: 0, row: 0, size: 'large' },
    { device: PLAYERS[1].device, col: 2, row: 0, size: 'large' },
    { device: OTHERS[0].device, col: 4, row: 0, size: 'large' },
    { device: SWITCHES[2].device, col: 0, row: 2, size: 'medium' },
    { device: SWITCHES[0].device, col: 2, row: 2, size: 'small' },
    { col: 3, row: 2, size: 'small' },
  ]} />,
};
export const ScreenTvClear: StoryObj = {
  name: 'Screen: clear glass tiles on a light background (Slate)',
  render: () => <ScreenUseCase type="tv" background="slate" clear tiles={[
    { device: PLAYERS[5].device, col: 0, row: 0, size: 'large' },
    { device: OTHERS[0].device, col: 2, row: 0, size: 'large' },
    { device: LIGHTS[0].device, col: 4, row: 0, size: 'large' },
    { device: SWITCHES[2].device, col: 6, row: 0, size: 'large' },
  ]} />,
};
export const ScreenPhone: StoryObj = {
  name: 'Screen: phone (Dusk)',
  render: () => <ScreenUseCase type="phone" background="dusk" tiles={[
    { device: PLAYERS[0].device, col: 0, row: 0, size: 'large' },
    { device: LIGHTS[0].device, col: 0, row: 2, size: 'medium' },
    { device: SWITCHES[0].device, col: 0, row: 3, size: 'small' },
    { device: OTHERS[0].device, col: 1, row: 3, size: 'small' },
  ]} />,
};
export const ScreenTv: StoryObj = {
  name: 'Screen: TV (Pala)',
  render: () => <ScreenUseCase type="tv" background="slate" tiles={[
    { device: 'clock', col: 0, row: 2, size: 'large' },
    { device: 'clock', col: 2, row: 2, size: 'medium' },
    { device: 'clock', col: 4, row: 2, size: 'small' },
    { device: PLAYERS[5].device, col: 0, row: 0, size: 'large' },
    { device: OTHERS[0].device, col: 2, row: 0, size: 'large' },
    { device: LIGHTS[0].device, col: 4, row: 0, size: 'large' },
    { device: SWITCHES[2].device, col: 6, row: 0, size: 'large' },
  ]} />,
};

const hueLamp = (index: number, name: string, modes: string[], state: Record<string, unknown>) => ({
  index, name, capabilities: [{ type: 'light', category: 'main', options: { color_modes: modes }, state: { color_mode: modes[0], ...state } }],
});
const hue = (id: string, name: string) => ({
  id, name, kind: 'lamp', driver: 'hue', real: true, on: true,
  channels: [
    hueLamp(1, 'Living room ceiling', ['rgb', 'color_temp'], { on: true, brightness: 80, color: '#ff9a3c', color_temp: null }),
    hueLamp(2, 'Kitchen counter', ['rgb', 'color_temp'], { on: true, brightness: 55, color: '#3c7dff', color_temp: null }),
    hueLamp(3, 'Bedroom', ['color_temp'], { on: true, brightness: 40, color_temp: 2700 }),
    hueLamp(5, 'Corridor', ['brightness'], { on: false, brightness: 100 }),
  ],
}) as unknown as Device;

const HUE: Fixture[] = [
  { note: 'Hue Bridge, kicsi', size: 'small', device: hue('d-h1', 'Hue') },
  { note: 'Hue Bridge, medium', device: hue('d-h2', 'Hue') },
  { note: 'Hue Bridge, large: brightness per lamp', size: 'large', device: hue('d-h3', 'Hue') },
];

const gree = (id: string, name: string, state: Record<string, unknown>, extra: Record<string, unknown> = {}) => ({
  id, name, kind: 'climate', driver: 'gree', real: true, on: state.on === true, ...extra,
  channels: [{ index: 1, name, capabilities: [{ type: 'climate', category: 'main',
    options: { modes: ['off', 'auto', 'cool', 'dry', 'fan_only', 'heat'], min: 16, max: 30, step: 1,
      fan_modes: ['auto', 'low', 'medium_low', 'medium', 'medium_high', 'high'],
      swing_modes: ['default', 'full_swing', 'fixed_upper', 'fixed_upper_middle', 'fixed_middle', 'fixed_lower_middle', 'fixed_lower',
        'swing_upper', 'swing_upper_middle', 'swing_middle', 'swing_lower_middle', 'swing_lower'],
      swing_horizontal_modes: ['default', 'full_swing', 'left', 'left_center', 'center', 'right_center', 'right'],
      preset_modes: ['none', 'eco', 'away', 'boost', 'sleep'] },
    state: { on: false, mode: 'off', target_temperature: 24, current_temperature: 27, fan_mode: 'auto', swing_mode: 'default',
      swing_horizontal_mode: 'default', preset_mode: 'none', display_light: true, quiet: false, fresh_air: false, xfan: false,
      ionizer: false, ...state } }] }],
}) as unknown as Device;

const CLIMATE: Fixture[] = [
  { note: 'AC cooling, small', size: 'small', device: gree('d-g1', 'Living room AC', { on: true, mode: 'cool', target_temperature: 23, current_temperature: 26 }) },
  { note: 'AC off, medium', device: gree('d-g2', 'Bedroom AC', {}) },
  { note: 'AC heating, large: mode and fan', size: 'large', device: gree('d-g3', 'Office AC', { on: true, mode: 'heat', target_temperature: 22, current_temperature: 19, fan_mode: 'medium', swing_mode: 'swing_middle', swing_horizontal_mode: 'center', preset_mode: 'eco', quiet: true }) },
  { note: 'AC, unavailable', size: 'medium', device: gree('d-g4', 'Garage AC', { on: null, mode: null, target_temperature: null, current_temperature: null, fan_mode: null }, { online: false }) },
];

export const Lamps: StoryObj = { name: 'Lamps', render: () => <Gallery fixtures={LIGHTS} /> };
const SHELLY_FAMILIES = shellyFamilies as unknown as Fixture[];
export const ShellyFamilies: StoryObj = { name: 'Shelly families (cover, dimmer, RGBW, 3EM, i4, H&T)', render: () => <Gallery fixtures={SHELLY_FAMILIES} /> };
export const FullViewCover: StoryObj = { name: 'Full view: Shelly cover with slats', render: () => <FullView device={SHELLY_FAMILIES[0].device} /> };
export const FullView3EM: StoryObj = { name: 'Full view: Shelly Pro 3EM', render: () => <FullView device={SHELLY_FAMILIES[3].device} /> };
export const Switches: StoryObj = { name: 'Switches and relays', render: () => <Gallery fixtures={SWITCHES} /> };
export const TvAndWeather: StoryObj = { name: 'TV and weather station', render: () => <Gallery fixtures={OTHERS} /> };
export const Players: StoryObj = { name: 'Media players (Cast)', render: () => <Gallery fixtures={PLAYERS} /> };
export const FullViewGroup: StoryObj = { name: 'Full view: speaker group', render: () => <FullView device={PLAYERS[5].device} /> };
export const HueLamps: StoryObj = { name: 'Philips Hue: several lamps in one device', render: () => <Gallery fixtures={HUE} /> };
export const FullViewHue: StoryObj = { name: 'Full view: Hue Bridge', render: () => <FullView device={HUE[0].device} /> };
export const AirConditioner: StoryObj = { name: 'Air conditioner (Gree)', render: () => <Gallery fixtures={CLIMATE} /> };
function AirConditionerAutomationDemo() {
  const [value, setValue] = useState<Record<string, unknown>>({ mode: 'cool', preset_mode: 'sleep', quiet: true, display_light: false });
  const climate = (CLIMATE[2].device as unknown as { channels: { capabilities: { options: Record<string, string[]> }[] }[] }).channels[0].capabilities[0].options;
  return (
    <Box sx={{ maxWidth: 720, p: 2 }}>
      <ClimatePicker choices={{ ...climate, modes: ['auto', 'cool', 'dry', 'fan_only', 'heat'], switches: ['display_light', 'quiet', 'fresh_air', 'xfan', 'ionizer'] }}
        value={value} onChange={setValue} />
      <pre>{JSON.stringify(value)}</pre>
    </Box>
  );
}
const swing = (id: string, name: string, state: Record<string, unknown>, extra: Record<string, unknown> = {}) => ({
  id, name, kind: 'baby_swing', driver: 'mamaroo', real: true, on: state.on === true, ...extra,
  channels: [{ index: 1, name, capabilities: [{ type: 'swing', category: 'main',
    options: { patterns: ['motion_1', 'motion_2', 'motion_3', 'motion_4', 'motion_5'],
      tracks: ['track_1', 'track_2', 'track_3', 'track_4', 'track_5', 'track_6'] },
    state: { on: false, moving: false, pattern: 'motion_3', speed: 2, sound: false, track: 'track_1', volume: 2, timer: 0,
      stopping: false, auto_off: 240, ...state } }] }],
}) as unknown as Device;

const SWING: Fixture[] = [
  { note: 'Swing on standby, small', size: 'small', device: swing('d-s1', 'Baby swing', {}) },
  { note: 'Swing swinging, small', size: 'small', device: swing('d-s2', 'Baby swing', { on: true, moving: true, pattern: 'motion_5', auto_off: 212 }) },
  { note: 'Swing swinging with music, large', size: 'large', device: swing('d-s3', 'Baby swing', { on: true, moving: true, sound: true, track: 'track_4', volume: 3, speed: 3, timer: 30, auto_off: 28 }) },
  { note: 'Swing, unavailable', size: 'small', device: swing('d-s4', 'Baby swing', { on: null, moving: null }, { online: false }) },
];

export const BabySwing: StoryObj = { name: 'Baby swing (4moms mamaRoo)', render: () => <Gallery fixtures={SWING} /> };
export const FullViewBabySwing: StoryObj = { name: 'Full view: baby swing', render: () => <FullView device={SWING[2].device} /> };

function BabySwingAutomationDemo() {
  const [value, setValue] = useState<Record<string, unknown>>({ track: 'track_2', volume: 2 });
  return (
    <Box sx={{ maxWidth: 720, p: 2 }}>
      <SwingPicker choices={{ patterns: ['motion_1', 'motion_2', 'motion_3', 'motion_4', 'motion_5'],
        tracks: ['track_1', 'track_2', 'track_3', 'track_4', 'track_5', 'track_6'] }} value={value} onChange={setValue} />
      <pre>{JSON.stringify(value)}</pre>
    </Box>
  );
}
export const BabySwingAutomation: StoryObj = { name: 'Baby swing in an automation', render: () => <BabySwingAutomationDemo /> };

export const AirConditionerAutomation: StoryObj = { name: 'Air conditioner in an automation', render: () => <AirConditionerAutomationDemo /> };
export const FullViewAirConditioner: StoryObj = { name: 'Full view: air conditioner', render: () => <FullView device={CLIMATE[2].device} /> };
export const Tags: StoryObj = { name: 'Tag bar: filtering by tag', render: () => <TagsUseCase /> };
export const TagsDialog: StoryObj = {
  name: 'Tags and channels dialog (2PM)',
  render: () => <LabelsDialog target="edge" device={SWITCHES[2].device} knownTags={['Christmas', 'Kitchen', 'Living room', 'Empty house']}
    api={noBackend} onClose={() => undefined} onSaved={() => undefined} />,
};
export const FullViewLamp: StoryObj = { name: 'Full view: colour lamp', render: () => <FullView device={LIGHTS[0].device} /> };
export const FullViewLedBle: StoryObj = { name: 'Full view: LED BLE strip with white LEDs', render: () => <FullView device={LIGHTS[8].device} /> };
export const FullViewRelay: StoryObj = { name: 'Full view: 2PM', render: () => <FullView device={SWITCHES[2].device} /> };
export const FullViewTv: StoryObj = { name: 'Full view: Android TV (with its own apps)', render: () => <FullView device={{ ...OTHERS[3].device,
  custom_apps: [{ app: 'com.disney.disneyplus', name: 'Disney+', icon: 'data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 1 1%22%3E%3Crect width=%221%22 height=%221%22 fill=%22%23113ccf%22/%3E%3C/svg%3E' }, { app: 'https://www.youtube.com/@bluey', name: 'Bluey (YouTube)' }] } as Device} /> };
export const FullViewWeather: StoryObj = { name: 'Full view: weather station', render: () => <FullView device={OTHERS[0].device} /> };
export const Variants: StoryObj = {
  name: 'In every size',
  render: () => (
    <Stack gap={3} p={2}>
      {(['small', 'medium', 'large'] as WidgetSize[]).map(size => (
        <Card key={size} sx={{ p: 2 }}>
          <Typography variant="overline">{size}</Typography>
          <Gallery fixtures={[LIGHTS[0], LIGHTS[2], SWITCHES[0], SWITCHES[2], OTHERS[0]].map(fixture => ({ ...fixture, size }))} />
        </Card>
      ))}
    </Stack>
  ),
};
