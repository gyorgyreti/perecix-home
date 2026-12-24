/// <reference types="vite/client" />
/**
 * What the UI takes from the drivers' own folders at build time: the capability options of their models (e.g. a
 * strip's animations) and their Hungarian words (strings.hu.json). One source for the driver and the UI.
 */
interface RawChannel { channel: number; capabilities: Record<string, unknown>[] }
export type DifficultyLevel = 'easy' | 'medium' | 'hard';
interface Difficulty { level: DifficultyLevel; note: string }
interface ModelsFile { templates?: Record<string, RawChannel[]>; models: { name?: string; match?: Record<string, string>;
  uses?: string; channels?: RawChannel[]; difficulty?: Difficulty; report_interval?: number }[] }
export interface StringsFile { name?: string; effects?: Record<string, string>; apps?: Record<string, string>;
  values?: Record<string, string>; errors?: Record<string, string>; channels?: Record<string, string>;
  setup?: Record<string, string>; title?: string; description?: string; models?: Record<string, string>;
  labels?: Record<string, string>; account?: string; address_hint?: string; account_help?: string }
interface ManifestFile { ui?: { extras?: string[] }; quality?: string; errors?: Record<string, string>; difficulty?: Difficulty;
  account?: string; account_login?: AccountLogin; address_hint?: string; channels?: Record<string, string>;
  account_help?: { text: string; links?: { label: string; url: string }[] } }
/** What a driver's account is given with: an e-mail address, a user name, or a key alone (no name). */
export type AccountLogin = 'email' | 'username' | 'key';

const modelFiles = import.meta.glob<ModelsFile>('../../../../drivers/*/models.json', { eager: true, import: 'default' });
const stringFiles = import.meta.glob<StringsFile>('../../../../drivers/*/strings.hu.json', { eager: true, import: 'default' });
const manifests = import.meta.glob<ManifestFile>('../../../../drivers/*/manifest.json', { eager: true, import: 'default' });

const folder = (driver: string) => `../../../../drivers/${driver}/`;

/** Strings given at run time: the contributor tool's driver in the making is not built in. */
const provided: Record<string, StringsFile> = {};

/** The strings.hu.json of a driver not built in (the contributor tool's), or null to forget it. */
export function provideDriverStrings(driver: string, strings: StringsFile | null) {
  if (strings) provided[driver] = strings;
  else delete provided[driver];
}

const stringsOf = (driver: string): StringsFile | undefined => provided[driver] ?? stringFiles[`${folder(driver)}strings.hu.json`];

/** The options of a capability type in a driver's first model (e.g. {color_modes, effects} of a light). */
export function driverOptions(driver: string | undefined, type: string): Record<string, unknown> {
  // A generic capability (a value, a choice, a button) is described by its own options only: another model's (a robot
  // vacuum's "min" on a smoke detector's density) would be wrong.
  if (['binary', 'number', 'enum', 'text', 'button'].includes(type)) return {};
  const file = driver ? modelFiles[`${folder(driver)}models.json`] : undefined;
  const model = file?.models[0];
  const layout = model?.uses ? file?.templates?.[model.uses] : model?.channels;
  for (const channel of layout ?? []) {
    for (const raw of channel.capabilities) {
      if (raw.type === type) {
        return Object.fromEntries(Object.entries(raw).filter(([key]) =>
          // A button's "confirm" is that button's own (a reset asks first): never lent to another device's buttons.
          !['type', 'instance', 'device_class', 'category', 'assumed', 'driver', 'confirm', 'label'].includes(key)));
      }
    }
  }
  return {};
}

/** A driver's Hungarian names of values (animations, apps, the values of a choice) from its strings.hu.json. */
export function driverValueLabels(driver: string | undefined, language = 'hu'): Record<string, string> {
  const strings = driver ? stringsOf(driver) : undefined;
  // The Hungarian names only in Hungarian; an app's name (a brand, e.g. "YouTube") in either.
  if (language !== 'hu') return { ...(strings?.apps ?? {}) };
  return { ...(strings?.values ?? {}), ...(strings?.effects ?? {}), ...(strings?.apps ?? {}) };
}

/** The extras a driver's manifest names for its full view (e.g. ["android-tv-remote"]). */
export function driverExtras(driver: string | undefined): string[] {
  const manifest = driver ? manifests[`${folder(driver)}manifest.json`] : undefined;
  return manifest?.ui?.extras ?? [];
}

/** A driver's text for an error code in the UI's language (Hungarian: strings.hu.json "errors"; English: its manifest's "errors"), or undefined. */
export function driverErrorText(driver: string | undefined, code: string | null | undefined, language = 'hu'): string | undefined {
  if (!driver || !code) return undefined;
  const texts = language === 'hu' ? stringsOf(driver)?.errors : manifests[`${folder(driver)}manifest.json`]?.errors;
  return texts?.[code] ?? (code === 'wrong_key' ? texts?.auth_failed : undefined);
}

/** A driver's own English text (a label, a channel's name) in the UI's language: its strings.hu.json "labels" in
 * Hungarian, exactly or by a template with {placeholders} ("Input {n}" -> "Bemenet {n}"); anything else as it is
 * (a name the user or the device gave). */
export function driverLabel(driver: string | undefined, text: string | null | undefined, language: string): string {
  if (!text || language !== 'hu' || !driver) return text ?? '';
  const labels = stringsOf(driver)?.labels;
  if (!labels) return text;
  if (labels[text]) return labels[text];
  for (const [english, hungarian] of Object.entries(labels)) {
    if (!english.includes('{')) continue;
    const names: string[] = [];
    const pattern = english.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{(\w+)\}/g, (_, name: string) => { names.push(name); return '(.+?)'; });
    const found = new RegExp(`^${pattern}$`).exec(text);
    if (found) return hungarian.replace(/\{(\w+)\}/g, (_, name: string) => found[names.indexOf(name) + 1] ?? '');
  }
  return text;
}

/** A driver's name (its manifest's English) in the UI's language. */
export function driverTitle(driver: string | undefined, english: string, language: string): string {
  const hungarian = driver ? stringsOf(driver)?.title : undefined;
  return language === 'hu' && hungarian ? hungarian : english;
}

/** A model's name (its model table's English) in the UI's language. */
export function driverModelName(driver: string | undefined, english: string | null | undefined, language: string): string {
  if (!english) return english ?? '';
  const hungarian = driver ? stringsOf(driver)?.models?.[english] : undefined;
  return language === 'hu' && hungarian ? hungarian : driverLabel(driver, english, language);
}

/** What to do when adding a model, in the UI's language: the Hungarian from strings.hu.json "setup" (by model
 * name), else the model table's own English text. */
export function driverSetupText(driver: string | undefined, model: string | null | undefined, english: string | undefined,
  language: string): string | undefined {
  if (!english) return undefined;
  const hungarian = driver && model ? stringsOf(driver)?.setup?.[model] : undefined;
  return language === 'hu' && hungarian ? hungarian : english;
}

/** A driver's own name for its devices (strings.hu.json "name", in Hungarian), or undefined. */
export function driverName(driver: string | undefined): string | undefined {
  return driver ? stringsOf(driver)?.name : undefined;
}

/** A driver's own name for a channel by its label ("th:2" -> "Thermo-hygrometer 2"; its manifest's "channels", in
 * Hungarian its strings.hu.json "channels"). */
export function driverChannelName(driver: string | undefined, label: string | null | undefined, language: string): string | undefined {
  const english = driver ? manifests[`${folder(driver)}manifest.json`]?.channels : undefined;
  const names = driver && label ? (language === 'hu' ? stringsOf(driver)?.channels ?? english : english) : undefined;
  if (!names || !label) return undefined;
  const [kind, number] = label.split(':');
  return (names[label] ?? names[kind])?.replace('{n}', number ?? '');
}

/** A channel's heading from its label when it is one of the driver's own words (in its strings "channels" or
 * "labels", e.g. a meter's "Gas meter"), not a machine id ("switch:0"); else undefined. */
export function driverChannelHeading(driver: string | undefined, label: string | null | undefined, language: string): string | undefined {
  if (!driver || !label) return undefined;
  const own = driverChannelName(driver, label, language);
  if (own) return own;
  const labels = stringsOf(driver)?.labels;
  return labels && (label in labels || Object.values(labels).includes(label)) ? label : undefined;
}

/** The maker's account a driver's devices are bound to (its manifest's "account", e.g. "TP-Link ID"; in Hungarian
 * its strings.hu.json "account"), or undefined when its devices need none. Its e-mail address and password are asked
 * for when such a device refuses to be added without them. */
export function driverAccount(driver: string | undefined, language = 'hu'): string | undefined {
  const english = driver ? manifests[`${folder(driver)}manifest.json`]?.account : undefined;
  if (!english) return undefined;
  return language === 'hu' ? stringsOf(driver!)?.account ?? english : english;
}

/** What a driver's account is signed in with: an e-mail address (a maker's cloud account) or a user name (the
 * device's own, e.g. a camera's). */
export function driverAccountLogin(driver: string | undefined): AccountLogin {
  return (driver ? manifests[`${folder(driver)}manifest.json`]?.account_login : undefined) ?? 'email';
}

/** What to type as a device's address when it is added by its address (its manifest's "address_hint"; in
 * Hungarian its strings.hu.json "address_hint"), or undefined. */
export function driverAddressHint(driver: string | undefined, language = 'hu'): string | undefined {
  const english = driver ? manifests[`${folder(driver)}manifest.json`]?.address_hint : undefined;
  if (!english) return undefined;
  return language === 'hu' ? stringsOf(driver!)?.address_hint ?? english : english;
}

/** How to make an account, for someone with none yet (its manifest's "account_help"): the text and its links (the
 * maker's sign-up page, its app's store pages) in the UI's language, or undefined. */
export interface AccountHelp { text: string; links: { label: string; url: string }[] }
export function driverAccountHelp(driver: string | undefined, language = 'hu'): AccountHelp | undefined {
  const help = driver ? manifests[`${folder(driver)}manifest.json`]?.account_help : undefined;
  if (!help) return undefined;
  return {
    text: language === 'hu' ? stringsOf(driver!)?.account_help ?? help.text : help.text,
    links: (help.links ?? []).filter(link => link.url.startsWith('https://'))
      .map(link => ({ label: driverLabel(driver, link.label, language), url: link.url })),
  };
}

/** A driver's quality level from its manifest ("draft", "bronze", "silver", "gold"), or undefined. */
export function driverQuality(driver: string | undefined): string | undefined {
  return driver ? manifests[`${folder(driver)}manifest.json`]?.quality : undefined;
}

type AnyRecord = Record<string, unknown>;

/** A dashboard state with the drivers' own English words (a channel's name, a feature's label, a played sound's
 * title) in the UI's language – once, where the state comes in, so every view, package and editor shows them so.
 * Names the user or the device itself gave are not in a driver's "labels", so they stay as they are. */
export function translateDevices<T>(state: T, language: string): T {
  if (!state || language !== 'hu') return state;
  const edges = (state as AnyRecord).edges;
  if (!Array.isArray(edges)) return state;
  const device = (item: AnyRecord): AnyRecord => {
    const driver = typeof item.driver === 'string' ? item.driver : undefined;
    if (!driver || !Array.isArray(item.channels)) return item;
    return { ...item, channels: (item.channels as AnyRecord[]).map(channel => ({
      ...channel,
      ...(typeof channel.name === 'string' ? { name: driverLabel(driver, channel.name, language) } : {}),
      ...(typeof channel.label === 'string' ? { label: driverLabel(driver, channel.label, language) } : {}),
      capabilities: Array.isArray(channel.capabilities) ? (channel.capabilities as AnyRecord[]).map(capability => {
        const options = capability.options as AnyRecord | undefined;
        const capabilityState = capability.state as AnyRecord | undefined;
        return { ...capability,
          ...(options && (typeof options.label === 'string' || typeof options.note === 'string' || typeof options.group === 'string'
            || (options.titles && typeof options.titles === 'object')) ? { options: {
            ...options,
            ...(typeof options.label === 'string' ? { label: driverLabel(driver, options.label, language) } : {}),
            ...(typeof options.group === 'string' ? { group: driverLabel(driver, options.group, language) } : {}),
            ...(typeof options.note === 'string' ? { note: driverLabel(driver, options.note, language) } : {}),
            ...(options.titles && typeof options.titles === 'object' ? { titles: Object.fromEntries(Object.entries(options.titles as Record<string, unknown>)
              .map(([value, title]) => [value, typeof title === 'string' ? driverLabel(driver, title, language) : title])) } : {}),
          } } : {}),
          ...(capabilityState && typeof capabilityState.title === 'string'
            ? { state: { ...capabilityState, title: driverLabel(driver, capabilityState.title, language),
                         ...(typeof capabilityState.app === 'string' ? { app: driverLabel(driver, capabilityState.app, language) } : {}) } }
            : capabilityState && typeof capabilityState.app === 'string'
              ? { state: { ...capabilityState, app: driverLabel(driver, capabilityState.app, language) } } : {}) };
      }) : channel.capabilities,
    })) };
  };
  return { ...(state as AnyRecord), edges: (edges as AnyRecord[]).map(edge => ({
    ...edge, devices: Array.isArray(edge.devices) ? (edge.devices as AnyRecord[]).map(device) : edge.devices })) } as T;
}

/** How hard connecting a device is for a user, told before it is started: the model's own (by its name or product
 * key in the driver's model table) or the driver's; its note in the UI's language. */
export function driverDifficulty(driver: string | undefined, model?: string | null, language = 'hu'):
  { level: DifficultyLevel; note: string } | undefined {
  if (!driver) return undefined;
  const models = modelFiles[`${folder(driver)}models.json`]?.models ?? [];
  const own = model ? models.find(item => item.name === model || item.match?.product === model)?.difficulty : undefined;
  const found = own ?? manifests[`${folder(driver)}manifest.json`]?.difficulty;
  return found ? { level: found.level, note: driverLabel(driver, found.note, language) } : undefined;
}

/** A short name for a new device from a model's name: without its trailing list in brackets ("Ecowitt gateway
 * (GW1100/GW1200/GW2000/GW3000)" -> "Ecowitt gateway"); the model itself is shown under the name anyway. */
export function shortDeviceName(modelName: string): string {
  const short = modelName.replace(/\s*\([^()]*\/[^()]*\)\s*$/, '').trim();
  return short || modelName;
}

/** How often a model reports, in seconds (its model table's report_interval; without one 600, as the schema says). */
export const DEFAULT_REPORT_INTERVAL = 600;
export function driverReportInterval(driver: string | undefined, model?: string | null): number {
  if (!driver) return DEFAULT_REPORT_INTERVAL;
  const models = modelFiles[`${folder(driver)}models.json`]?.models ?? [];
  const found = model ? models.find(item => item.name === model || item.match?.product === model) : undefined;
  return found?.report_interval ?? DEFAULT_REPORT_INTERVAL;
}
