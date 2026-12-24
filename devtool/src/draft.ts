/**
 * The device a contributor is adding, as the three steps fill it in, and what is made of it: the driver's
 * manifest.json and models.json (the driver standard's layout) and the simulated device the controller view shows.
 * Every feature comes from the capability catalogue (drivers/_core/catalog.json); nothing is listed by hand.
 */
import { catalog, sampleState, uiLocale, type CapabilityV1, type Device, type Localized } from '@george-home/shared-ui';

export type Transport = 'wifi' | 'lan' | 'ble' | 'zigbee' | 'thread' | 'zwave' | 'cloud' | 'bridge' | 'serial';
export type DeviceType = 'light' | 'plug' | 'relay' | 'sensor' | 'climate' | 'cover' | 'media' | 'appliance' | 'other';
export type ColorMode = 'onoff' | 'brightness' | 'rgb' | 'color_temp';

/** A feature the catalogue keeps generic: the contributor names it and gives its range or values. */
export type CustomKind = 'binary' | 'number' | 'enum' | 'text' | 'button';
export const CUSTOM_KINDS: CustomKind[] = ['binary', 'number', 'enum', 'text', 'button'];

export interface CustomFeature {
  key: string;
  kind: CustomKind;
  label: string;
  /** The user may set it (a button is always pressed, never read). */
  writable: boolean;
  /** Form text, turned into numbers in models.json. */
  min: string;
  max: string;
  step: string;
  unit: string;
  /** Comma-separated value ids (enum). */
  values: string;
}

export function newCustom(kind: CustomKind = 'binary'): CustomFeature {
  return { key: Math.random().toString(36).slice(2), kind, label: '', writable: false, min: '', max: '', step: '', unit: '', values: '' };
}

/** What the form needs before the files can be made (the rest is checked by the Python rules). */
export function customReady(custom: CustomFeature) {
  return !!custom.label.trim() && (custom.kind !== 'enum' || valueList(custom.values).length > 0);
}

const valueList = (text: string) => text.split(',').map(value => value.trim()).filter(Boolean);

/** A value's id from its name: no accents, lower case, _ between words ("Low pressure" -> "low_pressure"). */
export function valueId(name: string) {
  return name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9.:-]+/g, '_')
    .replace(/^_+|_+$/g, '').slice(0, 64) || 'value';
}

/** The ids of a choice's values as typed (names, comma-separated), each once. */
const valueIds = (text: string) => [...new Set(valueList(text).map(valueId))];

/** The Hungarian names of the choices' values (strings.hu.json "values"), where a name is not just its id. */
export function valueNames(draft: Draft): Record<string, string> {
  return Object.fromEntries(draft.customs.filter(item => item.kind === 'enum')
    .flatMap(item => valueList(item.values).map(name => [valueId(name), name] as const))
    .filter(([id, name]) => id !== name));
}
const numberOf = (text: string) => (text.trim() === '' || !Number.isFinite(Number(text)) ? undefined : Number(text));

function customEntry(custom: CustomFeature): Record<string, unknown> {
  const entry: Record<string, unknown> = { type: custom.kind, label: custom.label.trim() };
  if (custom.kind === 'button') return entry;
  entry.access = custom.writable ? ['read', 'write'] : ['read'];
  if (custom.kind === 'number') {
    for (const key of ['min', 'max', 'step'] as const) {
      const value = numberOf(custom[key]);
      if (value !== undefined) entry[key] = value;
    }
    if (custom.unit.trim()) entry.unit = custom.unit.trim();
  }
  if (custom.kind === 'enum') entry.values = valueIds(custom.values);
  return entry;
}

export interface Draft {
  name: string;
  maker: string;
  model: string;
  transport: Transport | '';
  type: DeviceType | '';
  /** Catalogue types, e.g. "switch" or "sensor:temperature". */
  features: string[];
  colorModes: ColorMode[];
  customs: CustomFeature[];
  /** How many alike channels (the outlets of a power strip, the relays of a module): each gets the features. */
  channels: number;
  /** The device tells how many channels it has (an extendable strip, a row of modules): models.json describes one,
   * the pattern; `channels` is then only the simulated device's count. */
  dynamic: boolean;
}

export const emptyDraft: Draft = { name: '', maker: '', model: '', transport: '', type: '', features: [], colorModes: ['brightness'], customs: [], channels: 1, dynamic: false };
export const MAX_CHANNELS = 64;

/** The transports of the driver standard (drivers/_core/schema.py TRANSPORTS). */
export const TRANSPORTS: { id: Transport; label: Localized }[] = [
  { id: 'wifi', label: { hu: 'Wi-Fi', en: 'Wi-Fi' } },
  { id: 'lan', label: { hu: 'Helyi hálózat (kábel)', en: 'Local network (wired)' } },
  { id: 'ble', label: { hu: 'Bluetooth', en: 'Bluetooth' } },
  { id: 'zigbee', label: { hu: 'Zigbee', en: 'Zigbee' } },
  { id: 'thread', label: { hu: 'Thread / Matter', en: 'Thread / Matter' } },
  { id: 'zwave', label: { hu: 'Z-Wave', en: 'Z-Wave' } },
  { id: 'cloud', label: { hu: 'Gyártói felhő', en: "Maker's cloud" } },
  { id: 'bridge', label: { hu: 'Híd (gateway)', en: 'Bridge (gateway)' } },
  { id: 'serial', label: { hu: 'Soros port (USB-kábel)', en: 'Serial port (USB cable)' } },
];

/** A device type only suggests features (and the device class); the contributor can pick any other. */
export const DEVICE_TYPES: { id: DeviceType; label: Localized; suggests: string[]; deviceClass?: Record<string, string> }[] = [
  { id: 'light', label: { hu: 'Lámpa, LED-szalag', en: 'Lamp, LED strip' }, suggests: ['light'] },
  { id: 'plug', label: { hu: 'Okosaljzat', en: 'Smart plug' }, suggests: ['switch', 'power_meter'], deviceClass: { switch: 'outlet' } },
  { id: 'relay', label: { hu: 'Kapcsoló, relé', en: 'Switch, relay' }, suggests: ['switch'], deviceClass: { switch: 'generic' } },
  { id: 'sensor', label: { hu: 'Érzékelő', en: 'Sensor' }, suggests: ['sensor:temperature', 'sensor:humidity', 'sensor:battery'] },
  { id: 'climate', label: { hu: 'Klíma, termosztát', en: 'Air conditioner, thermostat' }, suggests: ['climate'] },
  { id: 'cover', label: { hu: 'Redőny, kapu', en: 'Shutter, gate' }, suggests: ['cover'], deviceClass: { cover: 'shutter' } },
  { id: 'media', label: { hu: 'TV, hangszóró', en: 'TV, speaker' }, suggests: ['media'], deviceClass: { media: 'tv' } },
  { id: 'appliance', label: { hu: 'Háztartási gép', en: 'Appliance' }, suggests: ['appliance', 'power_meter'], deviceClass: { appliance: 'washer' } },
  { id: 'other', label: { hu: 'Egyéb', en: 'Other' }, suggests: [] },
];

export const COLOR_MODES: ColorMode[] = ['onoff', 'brightness', 'rgb', 'color_temp'];

/**
 * The features one can pick: every catalogue capability with its own meaning, and each sensor class on its own.
 * The generic ones (binary, number, enum, text, button) are added as custom features with a name and a range.
 */
export function availableFeatures(): string[] {
  return Object.entries(catalog.capabilities).flatMap(([type, spec]) => {
    if (spec.generic) return [];
    if (spec.classes) return Object.keys(spec.classes).map(name => `${type}:${name}`);
    return [type];
  });
}

export function suggestedFeatures(type: Draft['type']) {
  return DEVICE_TYPES.find(item => item.id === type)?.suggests ?? [];
}

/** Lower-case letters, digits and _, from a letter: the driver id rule (schema.py DRIVER_ID). */
export function driverId(draft: Draft) {
  const words = `${draft.maker} ${draft.name}`.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').replace(/^[^a-z]+/, '');
  return (words || 'my_device').slice(0, 32).replace(/_+$/, '');
}

/** Options a capability needs to be useful (lists the catalogue asks for). */
function optionsFor(type: string, draft: Draft): Record<string, unknown> {
  if (type === 'light') return { color_modes: draft.colorModes.length ? draft.colorModes : ['onoff'] };
  if (type === 'climate') return { modes: ['off', 'heat', 'cool', 'auto'], fan_modes: ['auto', 'low', 'high'] };
  return {};
}

/** The capabilities of the device's one channel, in the models.json form. */
export function capabilityEntries(draft: Draft): Record<string, unknown>[] {
  const classes = DEVICE_TYPES.find(item => item.id === draft.type)?.deviceClass ?? {};
  const standard = draft.features.map(type => {
    const deviceClass = classes[type];
    return { type, ...(deviceClass ? { device_class: deviceClass } : {}), ...optionsFor(type, draft) };
  });
  // Two of the same generic kind on the channel: instance 1, 2, ...
  const count: Record<string, number> = {};
  const custom = draft.customs.map(item => {
    count[item.kind] = (count[item.kind] ?? 0) + 1;
    return { ...customEntry(item), ...(count[item.kind] > 1 ? { instance: count[item.kind] } : {}) };
  });
  return [...standard, ...custom];
}

export function manifestOf(draft: Draft) {
  const transport = draft.transport || 'wifi';
  return {
    id: driverId(draft),
    name: [draft.maker, draft.name].filter(Boolean).join(' ') || 'My device',
    version: 1,
    transport,
    iot_class: transport === 'cloud' ? 'cloud_polling' : 'local_polling',
    platforms: ['darwin', 'linux', 'win32'],
    requirements: [],
    discovery: [],
    pairing: ['confirm_device'],
    quality: 'draft',
  };
}

export function modelsOf(draft: Draft) {
  if (draft.dynamic) {
    return {
      description: 'The device tells how many channels it has: every further one is like the last one described here.',
      models: [{
        match: { model: draft.model || draft.name || 'unknown' },
        name: draft.name || 'My device',
        channels: [{ channel: 1, capabilities: capabilityEntries(draft) }],
      }],
    };
  }
  return {
    models: [{
      match: { model: draft.model || draft.name || 'unknown' },
      name: draft.name || 'My device',
      channels: Array.from({ length: Math.min(Math.max(1, Math.round(draft.channels) || 1), MAX_CHANNELS) },
        (_, index) => ({ channel: index + 1, capabilities: capabilityEntries(draft) })),
    }],
  };
}

/** The new device as a controller would report it: one channel, a plausible state for every capability. */
export function simulatedDevice(draft: Draft): Device {
  const name = draft.name || (uiLocale().startsWith('hu') ? 'Új eszköz' : 'New device');
  const capabilities: CapabilityV1[] = capabilityEntries(draft).map(entry => {
    const { type, device_class: deviceClass, instance, ...options } = entry as { type: string; device_class?: string; instance?: number };
    const item: CapabilityV1 = { type, category: 'main', state: {}, ...(instance ? { instance } : {}),
      ...(deviceClass ? { device_class: deviceClass } : {}), ...(Object.keys(options).length ? { options } : {}) };
    item.state = sampleState(item);
    return item;
  });
  const on = capabilities.find(item => typeof item.state.on === 'boolean')?.state.on;
  return { id: 'sim-new', name, kind: draft.type === 'light' ? 'lamp' : 'switch', driver: driverId(draft), online: true,
    ...(typeof on === 'boolean' ? { on } : {}), channels: [{ index: 1, name, capabilities }] } as unknown as Device;
}
