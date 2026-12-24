/**
 * The device model of the public API v1 (device -> channel -> capability) and the capability catalogue, on the
 * browser side. The catalogue is the very file the drivers use (drivers/_core/catalog.json): one source.
 */
import catalogJson from '../../../../drivers/_core/catalog.json';

export type Category = 'main' | 'config' | 'diagnostic';
export type Access = 'read' | 'write' | 'poll';
export type ValueType = 'bool' | 'number' | 'enum' | 'color' | 'text';
export type PropertyValue = boolean | number | string | null;

export interface CapabilityV1 {
  /** From the catalogue, e.g. "light" or "sensor:temperature". */
  type: string;
  instance?: number;
  device_class?: string;
  category: Category;
  /** The device cannot report this state back: show two buttons, not a switch. */
  assumed?: boolean;
  options?: Record<string, unknown>;
  state: Record<string, PropertyValue | undefined>;
}

export interface ChannelV1 {
  index: number;
  name?: string;
  room?: string;
  label?: string;
  /** An admin's free words on the channel ("Living room", "Christmas"). */
  tags?: string[];
  /** The signed-in user's level for this channel (the central sets it). */
  access?: 'view' | 'control' | null;
  capabilities: CapabilityV1[];
}

export interface DeviceV1 {
  id: string;
  controller: string;
  name?: string;
  online?: boolean | null;
  access?: string;
  protected?: boolean;
  real?: boolean;
  driver?: string;
  problem?: string | null;
  /** A sleeping device's writes waiting for its wake ("1/button#2": channel/capability[#instance]). */
  queued?: string[];
  channels: ChannelV1[];
}

/** A property as the controls need it: type, range, values, access, live. */
export interface PropertySpec {
  name: string;
  type: ValueType;
  access: Access[];
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  values?: string[];
  /** The value list is not given: any well-formed id is accepted. */
  open?: boolean;
  nullable?: boolean;
  live?: boolean;
  /** A text that is a time of day (HH:MM): a time field. */
  time?: boolean;
}

interface RawProperty {
  type: string;
  access: Access[] | 'from_options';
  min?: number; max?: number; step?: number; unit?: string;
  values?: string[]; values_from?: string; range_from_options?: boolean;
  nullable?: boolean; live?: boolean;
}

interface RawCapability {
  generic?: boolean;
  device_classes?: string[];
  options?: Record<string, string>;
  classes?: Record<string, { type: string; unit?: string }>;
  properties: Record<string, RawProperty>;
  actions?: Record<string, { args: Record<string, { type: string; values_from?: string; values?: string[]; min?: number; max?: number;
    step?: number }> }>;
}

export interface Catalog {
  version: number;
  capabilities: Record<string, RawCapability>;
}

export const catalog = catalogJson as unknown as Catalog;

/** "sensor:temperature" -> "sensor". */
export const baseType = (type: string) => type.split(':')[0];

function rawCapability(type: string, from: Catalog = catalog): RawCapability | undefined {
  return from.capabilities[baseType(type)];
}

/** Every property of a capability instance, resolved from the catalogue and the instance's options. */
export function properties(item: Pick<CapabilityV1, 'type' | 'options'>, from: Catalog = catalog): PropertySpec[] {
  const spec = rawCapability(item.type, from);
  if (!spec) return [];
  const options = item.options ?? {};
  return Object.entries(spec.properties).map(([name, raw]) => {
    const resolved: PropertySpec = { name, type: raw.type as ValueType, access: [] };
    if (raw.type === 'from_class') {
      const sensorClass = spec.classes?.[item.type.split(':')[1]];
      resolved.type = (sensorClass?.type ?? 'number') as ValueType;
      if (sensorClass?.unit) resolved.unit = sensorClass.unit;
    }
    for (const key of ['min', 'max', 'step', 'unit', 'values', 'nullable', 'live'] as const) {
      if (raw[key] !== undefined) (resolved as unknown as Record<string, unknown>)[key] = raw[key];
    }
    if (raw.values_from) {
      const list = options[raw.values_from];
      resolved.values = Array.isArray(list) ? list.map(String) : [];
      resolved.open = !Array.isArray(list);
    }
    if (raw.range_from_options) {
      for (const key of ['min', 'max', 'step'] as const) {
        if (typeof options[key] === 'number') resolved[key] = options[key] as number;
      }
      if (typeof options.unit === 'string') resolved.unit = options.unit;
    }
    resolved.access = raw.access === 'from_options'
      ? (Array.isArray(options.access) ? options.access as Access[] : ['read'])
      : raw.access;
    if (spec.generic && options.live === true) resolved.live = true;
    if (resolved.type === 'text' && options.time === true) resolved.time = true;
    return resolved;
  });
}

export function property(item: Pick<CapabilityV1, 'type' | 'options'>, name: string, from: Catalog = catalog) {
  return properties(item, from).find(spec => spec.name === name);
}

export const writable = (spec?: PropertySpec) => !!spec && spec.access.includes('write');

/** The actions of a capability with their argument lists (e.g. media.launch -> app from options.apps). */
export function actions(item: Pick<CapabilityV1, 'type' | 'options'>, from: Catalog = catalog) {
  const spec = rawCapability(item.type, from);
  return Object.entries(spec?.actions ?? {}).map(([name, action]) => ({
    name,
    args: Object.entries(action.args).map(([arg, raw]) => ({
      name: arg,
      type: raw.type as 'enum' | 'number' | 'text',
      /** Whether its list comes from the device (its keys, its apps). */
      fromDevice: !!raw.values_from,
      values: raw.values_from ? (Array.isArray(item.options?.[raw.values_from])
        ? (item.options?.[raw.values_from] as unknown[]).map(String) : undefined) : raw.values,
      min: raw.min, max: raw.max, step: raw.step,
    })),
  }));
}

/** Checks one value like the central and the controllers do (catalog.py); null when it is not acceptable. */
export function acceptValue(spec: PropertySpec, value: PropertyValue): PropertyValue | undefined {
  if (value === null) return spec.nullable ? null : undefined;
  switch (spec.type) {
    case 'bool': return typeof value === 'boolean' ? value : undefined;
    case 'color': return typeof value === 'string' && /^#[0-9a-fA-F]{6}$/.test(value) ? value.toLowerCase() : undefined;
    case 'text': return typeof value === 'string' && value.length <= 200 ? value : undefined;
    case 'enum':
      return typeof value === 'string' && (spec.values?.includes(value) || (spec.open && /^[A-Za-z0-9_.:-]{1,64}$/.test(value)))
        ? value : undefined;
    case 'number': {
      if (typeof value !== 'number' || !Number.isFinite(value)) return undefined;
      if ((spec.min !== undefined && value < spec.min) || (spec.max !== undefined && value > spec.max)) return undefined;
      if (spec.step !== undefined) {
        const steps = (value - (spec.min ?? 0)) / spec.step;
        if (Math.abs(steps - Math.round(steps)) > 1e-9) return undefined;
      }
      return value;
    }
  }
}

/** Typical readings by unit, for previews of values without a range (a meter, a sensor). */
const TYPICAL: Record<string, number> = {
  W: 45.2, kWh: 1.37, V: 230.4, A: 0.196, '°C': 21.5, '%': 46, hPa: 1013, lx: 320, ppm: 640, 'km/h': 12,
  '°': 225, 'mm/h': 0, dBm: -61, min: 42,
};

/** A plausible state for a capability, for previews (Storybook, the demo home) when no device gives one. */
export function sampleState(item: Pick<CapabilityV1, 'type' | 'options'>): Record<string, PropertyValue> {
  const state: Record<string, PropertyValue> = {};
  for (const spec of properties(item)) {
    if (spec.type === 'bool') state[spec.name] = spec.name === 'on' ? true : false;
    else if (spec.type === 'color') state[spec.name] = '#ff8c28';
    else if (spec.type === 'enum') state[spec.name] = spec.nullable ? null : spec.values?.[0] ?? null;
    else if (spec.type === 'text') state[spec.name] = null;
    else if (spec.type === 'number' && spec.max === undefined && spec.unit && spec.unit in TYPICAL) {
      state[spec.name] = TYPICAL[spec.unit];
    } else if (spec.type === 'number') {
      const low = spec.min ?? 0;
      const high = spec.max ?? low + 100;
      const middle = low + (high - low) * 0.6;
      state[spec.name] = spec.step ? low + Math.round((middle - low) / spec.step) * spec.step : Math.round(middle * 10) / 10;
    }
  }
  if (baseType(item.type) === 'light') {
    const modes = item.options?.color_modes;
    state.color_mode = Array.isArray(modes) && modes.length ? String(modes[0]) : 'onoff';
  }
  return state;
}
