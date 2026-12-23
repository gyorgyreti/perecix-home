/**
 * Every driver folder's manifest.json and models.json, read at build time, turned into preview devices: what a
 * model of a driver looks like in the UI, without the device. A new driver shows up here by itself.
 */
import { sampleState, type CapabilityV1, type ChannelV1, type DeviceV1 } from './model';

interface ModelEntry {
  name: string;
  match: Record<string, unknown>;
  uses?: string;
  channels?: RawChannel[];
  quirks?: { id: string; assumed?: boolean }[];
}
interface RawChannel { channel: number; label?: string; capabilities: Record<string, unknown>[] }
interface ModelsFile { templates?: Record<string, RawChannel[]>; models: ModelEntry[] }
export interface Manifest { id: string; name: string; quality: string; transport: string; pairing: string[];
  ui?: { extras?: string[] } }

const manifests = import.meta.glob<Manifest>('../../../../drivers/*/manifest.json', { eager: true, import: 'default' });
const modelFiles = import.meta.glob<ModelsFile>('../../../../drivers/*/models.json', { eager: true, import: 'default' });

const KEYS = ['type', 'instance', 'device_class', 'category', 'assumed', 'driver'];

function capabilityOf(raw: Record<string, unknown>, assumed: boolean): CapabilityV1 {
  const options = Object.fromEntries(Object.entries(raw).filter(([key]) => !KEYS.includes(key)));
  const item: CapabilityV1 = {
    type: String(raw.type), category: (raw.category as CapabilityV1['category']) ?? 'main', state: {},
    ...(raw.instance ? { instance: Number(raw.instance) } : {}),
    ...(raw.device_class ? { device_class: String(raw.device_class) } : {}),
    ...(Object.keys(options).length ? { options } : {}),
    ...(assumed || raw.assumed ? { assumed: true } : {}),
  };
  item.state = sampleState(item);
  // A driver that maps its properties (e.g. Tuya DPs) shows only those: what the device really reports.
  const mapped = (raw.driver as { dp?: Record<string, unknown> } | undefined)?.dp;
  if (mapped) item.state = Object.fromEntries(Object.entries(item.state).filter(([name]) => name in mapped));
  return item;
}

export interface DriverPreview {
  manifest: Manifest;
  models: { name: string; device: DeviceV1; quirks: string[] }[];
}

/** One preview device per model of every driver; a model with an "assumed" quirk shows that too. */
export function driverPreviews(): DriverPreview[] {
  return Object.entries(manifests).map(([path, manifest]) => {
    const file = modelFiles[path.replace('manifest.json', 'models.json')];
    const models = (file?.models ?? []).map((model, index) => {
      const layout = model.uses ? file.templates?.[model.uses] ?? [] : model.channels ?? [];
      const assumed = (model.quirks ?? []).some(quirk => quirk.assumed);
      const channels: ChannelV1[] = layout.map(channel => ({
        index: channel.channel, ...(channel.label ? { label: channel.label } : {}),
        capabilities: channel.capabilities.map(raw => capabilityOf(raw, assumed)),
      }));
      const device: DeviceV1 = { id: `preview-${manifest.id}-${index + 1}`, controller: 'preview', name: model.name,
        online: true, driver: manifest.id, channels };
      return { name: model.name, device, quirks: (model.quirks ?? []).map(quirk => quirk.id) };
    });
    return { manifest, models };
  }).sort((a, b) => a.manifest.id.localeCompare(b.manifest.id));
}
