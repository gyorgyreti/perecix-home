/**
 * models.json as the visual editor changes it: the text is the one truth (the JSON view edits the same text), the
 * form parses it, changes a copy and writes it back. A model's channels are its own or a template's ("uses"); a
 * change to a template's channels changes every model that uses it, as it would on a controller.
 */
import type { Language } from '@george-home/shared-ui';
import modelsSchema from '../../schemas/models.schema.json';
import { schemaDescription, schemaLabel, type CapabilityWords } from './schemaTexts';

export type Capability = Record<string, unknown> & { type: string; instance?: number };
export interface Channel { channel: number; label?: string; capabilities: Capability[]; [key: string]: unknown }
export interface Model { match: Record<string, unknown>; name: string; uses?: string; channels?: Channel[]; [key: string]: unknown }
export interface ModelsDoc { models: Model[]; templates?: Record<string, Channel[]>; [key: string]: unknown }

/** Where the form stands: which model, which channel (index in the layout) and which capability on it. */
export interface Selection { model: number; channel: number; item: number | null }

export function parseModels(text: string | undefined): { doc: ModelsDoc } | { error: string } {
  if (text === undefined) return { error: 'missing' };
  try {
    const doc = JSON.parse(text) as ModelsDoc;
    if (!doc || typeof doc !== 'object' || !Array.isArray(doc.models) || !doc.models.length) return { error: 'shape' };
    return { doc };
  } catch (error) {
    return { error: (error as Error).message };
  }
}

/** The model's channels: its own, or its template's (the template's name too). */
export function layoutOf(doc: ModelsDoc, model: number): { channels: Channel[]; template?: string } {
  const entry = doc.models[model];
  if (!entry) return { channels: [] };
  if (entry.uses) return { channels: doc.templates?.[entry.uses] ?? [], template: entry.uses };
  return { channels: entry.channels ?? [] };
}

/** The models that share a template (a change there is a change for all of them). */
export const templateUsers = (doc: ModelsDoc, template: string) => doc.models.filter(entry => entry.uses === template).length;

/** A copy of doc with the model's channels replaced (in the template when it uses one). */
export function withLayout(doc: ModelsDoc, model: number, channels: Channel[]): ModelsDoc {
  const next: ModelsDoc = structuredClone(doc);
  const entry = next.models[model];
  if (entry.uses) next.templates = { ...(next.templates ?? {}), [entry.uses]: channels };
  else entry.channels = channels;
  return next;
}

export function withModel(doc: ModelsDoc, model: number, change: (entry: Model) => void): ModelsDoc {
  const next: ModelsDoc = structuredClone(doc);
  change(next.models[model]);
  return next;
}

/** The text again, in the file's own indentation and with its own last newline. */
export function stringify(doc: ModelsDoc, original: string): string {
  const indent = original.match(/\n( +|\t)"/)?.[1] ?? '  ';
  return JSON.stringify(doc, null, indent) + (original.endsWith('\n') ? '\n' : '');
}

/** The next free channel number. */
export const nextChannel = (channels: Channel[]) => Math.max(0, ...channels.map(channel => channel.channel)) + 1;

/**
 * A capability added to a channel: a second one of the same type gets the next instance (the rule is that a type
 * appears once per instance on a channel).
 */
export function withCapability(channels: Channel[], index: number, body: Capability): { channels: Channel[]; item: number } {
  const next = structuredClone(channels);
  const channel = next[index];
  const same = channel.capabilities.filter(item => item.type === body.type);
  const capability: Capability = { ...structuredClone(body) };
  if (same.length) capability.instance = Math.max(...same.map(item => item.instance ?? 1)) + 1;
  channel.capabilities.push(capability);
  return { channels: next, item: channel.capabilities.length - 1 };
}

// ---------------------------------------------------------------------------------------------------------------
// The capabilities as the schema describes them (made from the catalogue by devtool/python/schemas.py)

interface PropertySchema {
  type?: string; const?: unknown; enum?: unknown[]; oneOf?: { const: string; description?: string }[];
  items?: { enum?: string[]; type?: string }; description?: string; minimum?: number; maximum?: number;
}
interface VariantSchema {
  title: string; required?: string[]; properties: Record<string, PropertySchema>;
  defaultSnippets?: { body: Record<string, unknown> }[];
}

const VARIANTS = (modelsSchema as unknown as { definitions: { capability: { oneOf: VariantSchema[] } } }).definitions.capability.oneOf;
const GENERIC = ['binary', 'number', 'enum', 'text', 'button'];

export interface PaletteItem { type: string; label: string; group: 'features' | 'sensors' | 'generic'; body: Capability }

/** A VSCode snippet value as plain JSON: ${1|a,b|} -> "a", ${1:Name} -> "Name", "^${2:0}" -> 0. */
function resolveSnippet(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(resolveSnippet);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, resolveSnippet(item)]));
  if (typeof value !== 'string') return value;
  const raw = value.startsWith('^');
  const text = (raw ? value.slice(1) : value)
    .replace(/\$\{\d+\|([^,|}]*)[^}]*\|\}/g, '$1').replace(/\$\{\d+:([^}]*)\}/g, '$1').replace(/\$\d+/g, '');
  return raw && text.trim() !== '' && Number.isFinite(Number(text)) ? Number(text) : text;
}

/** Everything the palette offers: every capability of the catalogue, each sensor class on its own. */
export function paletteItems(words: CapabilityWords): PaletteItem[] {
  return VARIANTS.flatMap((variant): PaletteItem[] => {
    const type = variant.properties.type;
    const body = (resolveSnippet(variant.defaultSnippets?.[0]?.body ?? {}) as Capability);
    if (type.oneOf) {
      return type.oneOf.map(option => ({ type: option.const, label: schemaLabel(words, option.const, option.description ?? option.const), group: 'sensors' as const,
        body: { type: option.const } }));
    }
    const name = String(type.const);
    return [{ type: name, label: schemaLabel(words, name, variant.title), group: GENERIC.includes(name) ? 'generic' as const : 'features' as const,
      body: { ...body, type: name } }];
  });
}

export type FieldKind = 'select' | 'multi' | 'list' | 'number' | 'integer' | 'text' | 'switch';
export interface Field { key: string; kind: FieldKind; options?: string[]; description?: string; required: boolean }

/** The fields of a capability for the Inspector, from its schema; "type" and the driver's own "driver" excluded. */
export function fieldsOf(type: string, language: Language): Field[] {
  const variant = VARIANTS.find(item => item.properties.type.const === type || item.properties.type.oneOf?.some(option => option.const === type));
  if (!variant) return [];
  return Object.entries(variant.properties).filter(([key]) => key !== 'type' && key !== 'driver').map(([key, property]) => {
    const required = variant.required?.includes(key) ?? false;
    const base = { key, description: schemaDescription(language, key, property.description), required };
    if (property.enum) return { ...base, kind: 'select', options: property.enum.map(String) };
    if (property.type === 'array' && property.items?.enum) return { ...base, kind: 'multi', options: property.items.enum };
    if (property.type === 'array') return { ...base, kind: 'list' };
    if (property.type === 'boolean') return { ...base, kind: 'switch' };
    if (property.type === 'integer') return { ...base, kind: 'integer' };
    if (property.type === 'number') return { ...base, kind: 'number' };
    return { ...base, kind: 'text' };
  });
}

/** The capability's name in the palette's words (its title or its sensor class). */
export function capabilityLabel(words: CapabilityWords, type: string) {
  return paletteItems(words).find(item => item.type === type)?.label ?? type;
}
