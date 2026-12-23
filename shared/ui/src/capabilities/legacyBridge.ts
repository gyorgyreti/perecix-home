/**
 * The bridge between today's device dicts / commands and the capability model, on the browser side (the same
 * rules as drivers/_core/legacy.py): every device is one channel; a capability command becomes today's command.
 */
import type { ActuatorDevice, Device, DeviceCommand, TvDevice } from '../types';
import type { LiveValue } from '../widgets/definition';
import type { CapabilityV1, DeviceV1, PropertyValue } from './model';

function lightOf(device: ActuatorDevice): CapabilityV1 {
  const mode = typeof device.color === 'string' ? 'rgb' : typeof device.brightness === 'number' ? 'brightness' : 'onoff';
  const state: CapabilityV1['state'] = { on: device.on, color_mode: mode };
  if (mode !== 'onoff') state.brightness = device.brightness ?? null;
  if (mode === 'rgb') {
    state.color = device.color ?? null;
    state.effect = device.effect ?? null;
    state.effect_speed = device.effect_speed ?? 50;
  }
  return { type: 'light', category: 'main', options: { color_modes: [mode] }, state };
}

/** Today's device -> the v1 model (one channel), the way the central's /api/v1 gives it. */
/** A sleeping device's writes waiting for its wake (what its controller tells). */
function queuedOf(device: Device): { queued?: string[] } {
  const queued = (device as unknown as { queued?: unknown }).queued;
  return Array.isArray(queued) && queued.every(item => typeof item === 'string') ? { queued: queued as string[] } : {};
}

export function describeDevice(device: Device): DeviceV1 {
  const own = (device as { channels?: DeviceV1['channels'] }).channels;
  if (Array.isArray(own)) {  // a device that brings its own channel model (e.g. a 2-relay Shelly)
    return { id: device.id, controller: '', name: device.name, online: device.online ?? null, driver: device.driver,
      protected: device.protected, problem: device.problem ?? null, channels: own,
      ...queuedOf(device) };
  }
  const capabilities: CapabilityV1[] = [];
  if (device.kind === 'lamp') {
    capabilities.push(lightOf(device));
  } else if (device.kind === 'switch') {
    capabilities.push({ type: 'switch', device_class: 'outlet', category: 'main', state: { on: device.on } });
    const meter = device.meter;
    if (meter && (meter.power_w !== null || meter.voltage_v !== null || meter.current_ma !== null)) {
      capabilities.push({ type: 'power_meter', category: 'main', state: {
        power: meter.power_w, voltage: meter.voltage_v,
        current: meter.current_ma === null ? null : Math.round(meter.current_ma) / 1000,
      } });
    }
  } else if (device.kind === 'tv') {
    const tv = device as TvDevice;
    capabilities.push({ type: 'media', device_class: 'tv', category: 'main', assumed: tv.state_source === 'estimated',
      state: { on: tv.on, volume: tv.volume, muted: tv.muted, app: tv.app ?? null, source: tv.input } });
  } else if (device.kind === 'weather_station') {
    const readings = device.readings;
    const pairs: [string, number | undefined][] = [['temperature', readings?.temperature_c], ['humidity', readings?.humidity_percent],
      ['pressure', readings?.pressure_hpa], ['wind_speed', readings?.wind_speed_kmh],
      ['wind_direction', readings?.wind_direction_degrees], ['rainfall', readings?.rainfall_mm_per_hour]];
    for (const [name, value] of pairs) capabilities.push({ type: `sensor:${name}`, category: 'main', state: { value: value ?? null } });
  }
  return { id: device.id, controller: '', name: device.name, online: device.online ?? null, driver: device.driver,
    protected: device.protected, problem: device.problem ?? null, channels: [{ index: 1, name: device.name, capabilities }] };
}

/** A capability's values -> today's command (one value at a time; an animation with its speed together). */
export function toCommand(device: Device, values: Record<string, PropertyValue>,
  address?: { channel: number; capability: string; instance?: number }): DeviceCommand | null {
  if (address && Array.isArray((device as { channels?: unknown }).channels)) {
    return { action: 'capability', params: { channel: address.channel, capability: address.capability,
      instance: address.instance ?? 1, set: values } } as DeviceCommand;
  }
  const keys = Object.keys(values);
  if ('on' in values && keys.length === 1 && typeof values.on === 'boolean') return { on: values.on };
  if (device.kind === 'lamp') {
    if (keys.length === 1 && typeof values.brightness === 'number') return { brightness: values.brightness };
    if (keys.length === 1 && typeof values.color === 'string') return { action: 'color', params: { rgb: values.color } };
    if ('effect' in values && keys.every(key => key === 'effect' || key === 'effect_speed')) {
      if (values.effect === null) {
        const color = (device as ActuatorDevice).color;
        return color ? { action: 'color', params: { rgb: color } } : null;  // back to the steady colour
      }
      const speed = typeof values.effect_speed === 'number' ? values.effect_speed : (device as ActuatorDevice).effect_speed ?? 50;
      return { action: 'effect', params: { effect: String(values.effect), speed } };
    }
    if (keys.length === 1 && typeof values.effect_speed === 'number' && (device as ActuatorDevice).effect) {
      return { action: 'effect', params: { effect: String((device as ActuatorDevice).effect), speed: values.effect_speed } };
    }
  }
  if (device.kind === 'tv' && keys.length === 1 && typeof values.volume === 'number') {
    return { action: 'volume', params: { level: values.volume } };
  }
  return null;
}

/** Live values -> today's live value (colour, brightness or an animation), or null. */
export function toLive(device: Device, values: Record<string, PropertyValue>): LiveValue | null {
  if (values.prepare === true) return { prepare: true };
  if (typeof values.color === 'string') return { color: values.color };
  if (typeof values.brightness === 'number') return { brightness: values.brightness };
  if (typeof values.effect === 'string') {
    const speed = typeof values.effect_speed === 'number' ? values.effect_speed : (device as ActuatorDevice).effect_speed;
    return { effect: values.effect, ...(speed ? { speed } : {}) };
  }
  if (typeof values.effect_speed === 'number' && device.kind === 'lamp' && (device as ActuatorDevice).effect) {
    return { effect: String((device as ActuatorDevice).effect), speed: values.effect_speed };
  }
  return null;
}

/**
 * A device whose channels are tiles of their own (`split`) -> one device per channel: id "<device id>#<channel>",
 * the channel's name, tags and access, `parent_id` pointing back (commands, settings and history stay the
 * device's). Every other device stays as it is.
 */
export function splitChannels(devices: Device[]): Device[] {
  return devices.flatMap(device => {
    const channels = (device as { channels?: DeviceV1['channels'] }).channels;
    if (!device.split || !Array.isArray(channels) || channels.length < 2) return [device];
    return channels.map(channel => {
      const on = channel.capabilities.find(item => typeof item.state?.on === 'boolean')?.state.on;
      return {
        ...device, id: `${device.id}#${channel.index}`, name: channel.name ?? `${device.name} ${channel.index}.`,
        channels: [channel], tags: channel.tags ?? [], access: channel.access ?? device.access,
        on: typeof on === 'boolean' ? on : (device as { on?: unknown }).on, split: false,
        parent_id: device.id, channel_index: channel.index,
      } as unknown as Device;
    });
  });
}

/** The device a tile stands for (a channel tile's own device). */
export const realDeviceId = (device: Pick<Device, 'id' | 'parent_id'>) => device.parent_id ?? device.id;
