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
  { note: 'Színes lámpa, bekapcsolva', device: lamp('d-l1', 'Nappali szalag', light(true, ['rgb'])) },
  { note: 'Színes lámpa, kikapcsolva', device: lamp('d-l2', 'Konyhapult', light(false, ['rgb'])) },
  { note: 'Csak fényerős lámpa (nincs színválasztó)', device: lamp('d-l3', 'Szobalámpa', light(true, ['brightness'])) },
  { note: 'Csak be/ki lámpa', device: lamp('d-l4', 'Lépcső', light(false, ['onoff'])) },
  { note: 'Folyamatban (a parancs úton van)', pending: true, device: lamp('d-l5', 'Előszoba', light(true, ['rgb'])) },
  { note: 'Offline: az utolsó ismert állapot', online: false, device: lamp('d-l6', 'Kert', light(true, ['rgb']), { online: false }) },
  { note: 'Védett: senki nem kapcsolhatja', device: lamp('d-l7', 'Szerverszoba', light(true, ['brightness']), { protected: true }) },
  { note: 'Csak megtekintési jog', readOnly: true, device: lamp('d-l8', 'Gyerekszoba', light(true, ['rgb']), { access: 'view' }) },
  { note: 'LED BLE szalag fehér LED-del, nagy', size: 'large', device: lamp('d-l9', 'Ágy alatti szalag', light(true, ['rgb', 'white'], { white: 40 }), { driver: 'triones' }) },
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
  { note: 'Okosaljzat mérővel', device: plug('d-s1', 'Mosógép', true, 412.5) },
  { note: 'Okosaljzat mérő nélkül', device: plug('d-s2', 'Ventilátor', false, null) },
  { note: 'Shelly 2PM: saját relénevek', device: shelly('d-s3', 'Konyha 2PM', { name: 'Konyhai lámpa', on: true, tags: ['Konyha'] },
    { name: 'Páraelszívó', on: false, tags: ['Konyha', 'Üres ház'] }) },
  { note: 'Shelly 2PM, közepes', size: 'medium', device: shelly('d-s4', 'Fürdő 2PM', { name: 'Tükörvilágítás', on: true },
    { name: 'Szellőző', on: true }) },
  { note: 'Shelly 2PM, nagy: mérések relénként', size: 'large', device: shelly('d-s5', 'Garázs 2PM', { name: 'Kapu', on: false },
    { name: 'Lámpa', on: true }) },
  { note: 'Egyik relé csak megtekinthető (jog csatornára)', device: shelly('d-s6', 'Előtér 2PM',
    { name: 'Csengő', on: false, access: 'view' }, { name: 'Lámpa', on: true, access: 'control' }) },
];

const station = (id: string, name: string, outdoor: [string, number][], indoor: [string, number][] = []) => ({
  id, name, kind: 'weather_station', driver: 'ecowitt', real: true, on: null,
  channels: [{ index: 1, label: 'outdoor', capabilities: outdoor.map(([kind, value]) => sensor(kind, value)) },
    ...(indoor.length ? [{ index: 2, label: 'indoor', capabilities: indoor.map(([kind, value]) => sensor(kind, value)) }] : [])],
}) as unknown as Device;

const FULL_STATION: [string, number][] = [['temperature', 15.9], ['humidity', 58], ['pressure', 1013.2], ['wind_speed', 12.5],
  ['wind_gust', 18.4], ['wind_direction', 238], ['rainfall', 0], ['precipitation', 1.2], ['irradiance', 143.2], ['uv_index', 1]];

const OTHERS: Fixture[] = [
  { note: 'Időjárás-állomás, közepes', device: station('d-w1', 'Időjárás-állomás', FULL_STATION, [['temperature', 22.8], ['humidity', 48]]) },
  { note: 'Időjárás-állomás, nagy', size: 'large', device: station('d-w2', 'Időjárás-állomás', FULL_STATION, [['temperature', 22.8], ['humidity', 48]]) },
  { note: 'Csak hőmérő és pára (nincs szél, eső)', size: 'small', device: station('d-w3', 'Erkély', [['temperature', 9.4], ['humidity', 71]]) },
  { note: 'TV', device: { id: 'd-t1', name: 'Nappali TV', kind: 'tv', driver: 'androidtv', real: true, on: true,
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
      <DeviceFullView definition={definition} name={current.name} locationName="Otthon" onBack={() => undefined}
        view={{ device: current, online: true, pending: false, send: command => setCurrent(value => apply(value, command)) }} />
    </Box>
  );
}

const TAGGED = [...LIGHTS.slice(0, 3), ...SWITCHES.slice(0, 3)].map((fixture, index) => ({
  ...fixture, device: { ...fixture.device, tags: index % 2 ? ['Karácsony'] : ['Nappali', 'Üres ház'] } as Device }));

function TagsUseCase() {
  const [selected, setSelected] = useState<string | null>('Karácsony');
  const shown = TAGGED.filter(fixture => !selected || (fixture.device.tags ?? []).includes(selected));
  return (
    <Stack p={2} gap={1} maxWidth={1000}>
      <TagBar tags={['Karácsony', 'Nappali', 'Üres ház']} selected={selected} count={shown.length}
        onSelect={setSelected} onSwitchAll={() => undefined} />
      <Gallery fixtures={shown} />
    </Stack>
  );
}

const noBackend = { setDeviceLabels: async () => undefined } as unknown as CentralApi;

const meta: Meta = { title: 'Használati esetek' };
export default meta;

const media = (deviceClass: string, state: Record<string, unknown>, supported = ['pause', 'seek', 'volume', 'mute', 'next', 'previous', 'play', 'stop']) => ({
  type: 'media', device_class: deviceClass, category: 'main', options: { supported },
  state: { on: true, volume: 35, muted: false, app: 'Médialejátszó', source: null, playback: 'playing', title: 'Esti jazz',
    artist: 'Demo rádió', album: 'Hangolódás', image: null, position: 61, duration: 214, ...state },
});
const speaker = (id: string, name: string, item: object, members: [string, number][] = []) => ({
  id, name, kind: 'media_player', driver: 'cast', real: true, on: (item as { state: { on: boolean } }).state.on,
  channels: [{ index: 1, name, capabilities: [item] }, ...members.map(([member, volume], index) => ({
    index: index + 2, name: member, label: `member-${index}`,
    capabilities: [{ type: 'media', device_class: 'speaker', category: 'main', state: { on: null, volume, muted: false, app: null, source: null } }] }))],
}) as unknown as Device;

const PLAYERS: Fixture[] = [
  { note: 'Cast hangszóró, kicsi', size: 'small', device: speaker('d-m1', 'Nappali hangszóró', media('speaker', {})) },
  { note: 'Cast hangszóró, közepes', device: speaker('d-m2', 'Nappali hangszóró', media('speaker', {})) },
  { note: 'Szünetel, nagy', size: 'large', device: speaker('d-m3', 'Konyha', media('speaker', { playback: 'paused' })) },
  { note: 'Élő rádió: nincs léptetés', device: speaker('d-m4', 'Dolgozó', media('speaker', { title: 'Rádió', artist: null, duration: null },
    ['pause', 'volume', 'mute', 'play', 'stop'])) },
  { note: 'Csend (nem szól semmi)', device: speaker('d-m5', 'Háló', media('speaker', { on: false, playback: null, title: null, artist: null, app: null })) },
  { note: 'Speaker group, nagy: tagok hangereje', size: 'large', device: speaker('d-m6', 'Egész ház', media('group', {}),
    [['Nappali', 40], ['Konyha', 25], ['Hálószoba', 20]]) },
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
            : tile.device ? <ScreenTile device={tile.device} size={tile.size} /> : <NoAccessTile text="Nincs hozzáférés" /> }))} />
    </Box>
  );
}

export const ScreenTablet: StoryObj = {
  name: 'Screen: fekvő tablet (Sarki fény)',
  render: () => <ScreenUseCase type="tablet_landscape" background="aurora" tiles={[
    { device: LIGHTS[0].device, col: 0, row: 0, size: 'large' },
    { device: PLAYERS[1].device, col: 2, row: 0, size: 'large' },
    { device: OTHERS[0].device, col: 4, row: 0, size: 'large' },
    { device: SWITCHES[2].device, col: 0, row: 2, size: 'medium' },
    { device: SWITCHES[0].device, col: 2, row: 2, size: 'small' },
    { col: 3, row: 2, size: 'small' },
  ]} />,
};
export const ScreenTabletAtlatszo: StoryObj = {
  name: 'Screen: átlátszó üveg csempék (Sarki fény)',
  render: () => <ScreenUseCase type="tablet_landscape" background="aurora" clear tiles={[
    { device: LIGHTS[0].device, col: 0, row: 0, size: 'large' },
    { device: PLAYERS[1].device, col: 2, row: 0, size: 'large' },
    { device: OTHERS[0].device, col: 4, row: 0, size: 'large' },
    { device: SWITCHES[2].device, col: 0, row: 2, size: 'medium' },
    { device: SWITCHES[0].device, col: 2, row: 2, size: 'small' },
    { col: 3, row: 2, size: 'small' },
  ]} />,
};
export const ScreenTvAtlatszo: StoryObj = {
  name: 'Screen: átlátszó üveg csempék világos háttéren (Pala)',
  render: () => <ScreenUseCase type="tv" background="slate" clear tiles={[
    { device: PLAYERS[5].device, col: 0, row: 0, size: 'large' },
    { device: OTHERS[0].device, col: 2, row: 0, size: 'large' },
    { device: LIGHTS[0].device, col: 4, row: 0, size: 'large' },
    { device: SWITCHES[2].device, col: 6, row: 0, size: 'large' },
  ]} />,
};
export const ScreenTelefon: StoryObj = {
  name: 'Screen: telefon (Alkonyat)',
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
    hueLamp(1, 'Nappali mennyezet', ['rgb', 'color_temp'], { on: true, brightness: 80, color: '#ff9a3c', color_temp: null }),
    hueLamp(2, 'Konyhapult', ['rgb', 'color_temp'], { on: true, brightness: 55, color: '#3c7dff', color_temp: null }),
    hueLamp(3, 'Hálószoba', ['color_temp'], { on: true, brightness: 40, color_temp: 2700 }),
    hueLamp(5, 'Folyosó', ['brightness'], { on: false, brightness: 100 }),
  ],
}) as unknown as Device;

const HUE: Fixture[] = [
  { note: 'Hue Bridge, kicsi', size: 'small', device: hue('d-h1', 'Hue') },
  { note: 'Hue Bridge, közepes', device: hue('d-h2', 'Hue') },
  { note: 'Hue Bridge, nagy: fényerő lámpánként', size: 'large', device: hue('d-h3', 'Hue') },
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
  { note: 'Klíma hűt, kicsi', size: 'small', device: gree('d-g1', 'Nappali klíma', { on: true, mode: 'cool', target_temperature: 23, current_temperature: 26 }) },
  { note: 'Klíma kikapcsolva, közepes', device: gree('d-g2', 'Háló klíma', {}) },
  { note: 'Klíma fűt, nagy: üzemmód és ventilátor', size: 'large', device: gree('d-g3', 'Iroda klíma', { on: true, mode: 'heat', target_temperature: 22, current_temperature: 19, fan_mode: 'medium', swing_mode: 'swing_middle', swing_horizontal_mode: 'center', preset_mode: 'eco', quiet: true }) },
  { note: 'Klíma, nem elérhető', size: 'medium', device: gree('d-g4', 'Garázs klíma', { on: null, mode: null, target_temperature: null, current_temperature: null, fan_mode: null }, { online: false }) },
];

export const Lampak: StoryObj = { name: 'Lámpák', render: () => <Gallery fixtures={LIGHTS} /> };
const SHELLY_FAMILIES = shellyFamilies as unknown as Fixture[];
export const ShellyCsaladok: StoryObj = { name: 'Shelly-családok (redőny, dimmer, RGBW, 3EM, i4, H&T)', render: () => <Gallery fixtures={SHELLY_FAMILIES} /> };
export const TeljesNezetRedony: StoryObj = { name: 'Teljes nézet: Shelly redőny lamellával', render: () => <FullView device={SHELLY_FAMILIES[0].device} /> };
export const TeljesNezet3EM: StoryObj = { name: 'Teljes nézet: Shelly Pro 3EM', render: () => <FullView device={SHELLY_FAMILIES[3].device} /> };
export const Kapcsolok: StoryObj = { name: 'Kapcsolók és relék', render: () => <Gallery fixtures={SWITCHES} /> };
export const TvEsIdojaras: StoryObj = { name: 'TV és időjárás-állomás', render: () => <Gallery fixtures={OTHERS} /> };
export const Lejatszok: StoryObj = { name: 'Médialejátszók (Cast)', render: () => <Gallery fixtures={PLAYERS} /> };
export const TeljesNezetCsoport: StoryObj = { name: 'Teljes nézet: hangszórócsoport', render: () => <FullView device={PLAYERS[5].device} /> };
export const HueLampak: StoryObj = { name: 'Philips Hue: több lámpa egy eszközben', render: () => <Gallery fixtures={HUE} /> };
export const TeljesNezetHue: StoryObj = { name: 'Teljes nézet: Hue Bridge', render: () => <FullView device={HUE[0].device} /> };
export const Klima: StoryObj = { name: 'Klíma (Gree)', render: () => <Gallery fixtures={CLIMATE} /> };
function KlimaAutomatizalasDemo() {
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
  { note: 'Hinta készenlétben, kicsi', size: 'small', device: swing('d-s1', 'Babahinta', {}) },
  { note: 'Hinta hintázik, kicsi', size: 'small', device: swing('d-s2', 'Babahinta', { on: true, moving: true, pattern: 'motion_5', auto_off: 212 }) },
  { note: 'Hinta hintázik zenével, nagy', size: 'large', device: swing('d-s3', 'Babahinta', { on: true, moving: true, sound: true, track: 'track_4', volume: 3, speed: 3, timer: 30, auto_off: 28 }) },
  { note: 'Hinta, nem elérhető', size: 'small', device: swing('d-s4', 'Babahinta', { on: null, moving: null }, { online: false }) },
];

export const Babahinta: StoryObj = { name: 'Babahinta (4moms mamaRoo)', render: () => <Gallery fixtures={SWING} /> };
export const TeljesNezetBabahinta: StoryObj = { name: 'Teljes nézet: babahinta', render: () => <FullView device={SWING[2].device} /> };

function BabahintaAutomatizalasDemo() {
  const [value, setValue] = useState<Record<string, unknown>>({ track: 'track_2', volume: 2 });
  return (
    <Box sx={{ maxWidth: 720, p: 2 }}>
      <SwingPicker choices={{ patterns: ['motion_1', 'motion_2', 'motion_3', 'motion_4', 'motion_5'],
        tracks: ['track_1', 'track_2', 'track_3', 'track_4', 'track_5', 'track_6'] }} value={value} onChange={setValue} />
      <pre>{JSON.stringify(value)}</pre>
    </Box>
  );
}
export const BabahintaAutomatizalas: StoryObj = { name: 'Babahinta egy automatizálásban', render: () => <BabahintaAutomatizalasDemo /> };

export const KlimaAutomatizalas: StoryObj = { name: 'Klíma egy automatizálásban', render: () => <KlimaAutomatizalasDemo /> };
export const TeljesNezetKlima: StoryObj = { name: 'Teljes nézet: klíma', render: () => <FullView device={CLIMATE[2].device} /> };
export const Tagek: StoryObj = { name: 'Tagsáv: szűrés tag szerint', render: () => <TagsUseCase /> };
export const TagekParbeszed: StoryObj = {
  name: 'Tagek és csatornák párbeszéd (2PM)',
  render: () => <LabelsDialog target="edge" device={SWITCHES[2].device} knownTags={['Karácsony', 'Konyha', 'Nappali', 'Üres ház']}
    api={noBackend} onClose={() => undefined} onSaved={() => undefined} />,
};
export const TeljesNezetLampa: StoryObj = { name: 'Teljes nézet: színes lámpa', render: () => <FullView device={LIGHTS[0].device} /> };
export const TeljesNezetLedBle: StoryObj = { name: 'Teljes nézet: LED BLE szalag fehér LED-del', render: () => <FullView device={LIGHTS[8].device} /> };
export const TeljesNezetRele: StoryObj = { name: 'Teljes nézet: 2PM', render: () => <FullView device={SWITCHES[2].device} /> };
export const TeljesNezetTv: StoryObj = { name: 'Teljes nézet: Android TV (saját alkalmazásokkal)', render: () => <FullView device={{ ...OTHERS[3].device,
  custom_apps: [{ app: 'com.disney.disneyplus', name: 'Disney+', icon: 'data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 1 1%22%3E%3Crect width=%221%22 height=%221%22 fill=%22%23113ccf%22/%3E%3C/svg%3E' }, { app: 'https://www.youtube.com/@bluey', name: 'Bluey (YouTube)' }] } as Device} /> };
export const TeljesNezetAllomas: StoryObj = { name: 'Teljes nézet: időjárás-állomás', render: () => <FullView device={OTHERS[0].device} /> };
export const Valtozatok: StoryObj = {
  name: 'Minden méretben',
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
