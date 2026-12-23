import type { CameraAccess } from '../capabilities/cameraViews';
import type { ComponentType, ReactNode } from 'react';
import type { Localized } from '../i18n';
import type { Device, DeviceCommand, DeviceSettingsData, WidgetSize } from '../types';
import { driverName } from '../capabilities/driverData';

export const WIDGET_SIZES: readonly WidgetSize[] = ['small', 'medium', 'large'];

/** A value a device follows at once while it is being set (see liveControl.ts). */
export type LiveValue = { color: string } | { brightness: number } | { effect: string; speed?: number }
  /** The controls are about to be used: the controller opens the device's link ahead (nothing is set). */
  | { prepare: true };

/** What every widget and full view of a device receives from the platform. */
export interface DeviceViewProps<D extends Device = Device> {
  /** Device state, already merged with the optimistic value of a pending command. */
  device: D;
  online: boolean;
  pending: boolean;
  pendingLabel?: string;
  /** The pending command is this session's own; controls stay usable meanwhile. */
  interactivePending?: boolean;
  /** The user may only view this device: its controls are disabled. */
  readOnly?: boolean;
  /** Sends a command; queuing, confirmation and errors are handled by the platform. */
  send: (command: DeviceCommand) => void;
  /** While a colour or brightness is dragged: sent at once, no answer awaited, the newest wins on the controller.
   * The value let go is then sent with `send`. Absent where the platform cannot. */
  sendLive?: (value: LiveValue) => void;
  /** Admins: saves the device's own app list (a TV: package name or link -> name). */
  setCustomApps?: (apps: { app: string; name: string; icon?: string }[]) => Promise<void>;
  /** Admins, a simulated device: does one of its "physical" events (a button pressed on it, its power cut). */
  simulate?: (action: string) => Promise<void>;
  /** A camera's pictures (its picture now, the pictures kept at its events), bound to this device. */
  camera?: CameraAccess;
  /** Admins: may change the installer's settings (a grid protection limit; the controls ask first). Others see them
   * only, read-only (the central refuses their writes too). */
  installer?: boolean;
  /** Admins: opens the device's settings (where its account or password is given). Absent where there is no such
   * page or the user may not change them. */
  openSettings?: () => void;
}

/**
 * A device package describes its device type with this: at least one widget
 * size (the default one), and a mandatory full-screen view with every function.
 * Packages bring their own texts in every supported language.
 */
export interface DeviceDefinition<D extends Device = Device> {
  kindLabel: Localized;
  /** The kind of one device when it differs from `kindLabel` (e.g. a real smart plug, not a simulated switch). */
  kindLabelOf?: (device: D) => Localized;
  icon: (device: D, online: boolean) => ReactNode;
  /** Highlights the widget, e.g. a lamp that is on. */
  isActive?: (device: D) => boolean;
  defaultSize: WidgetSize;
  /** A small tile's name goes over its picture (a camera's), not on a line of its own above it. */
  nameOnPicture?: boolean;
  widgets: Partial<Record<WidgetSize, ComponentType<DeviceViewProps<D>>>>;
  FullView: ComponentType<DeviceViewProps<D>>;
  /** What the full view's analytics section shows; the data comes from the local controller. */
  analytics?: AnalyticsSpec;
  /** Labels and extra sections of the settings tab; the fields themselves come from the controller. */
  settings?: SettingsSpec<D>;
  /** How this device works with a real Raspberry Pi controller (shown on the settings tab). */
  hardware?: HardwareInfo;
}

/** Texts of one setting; the controller gives its type, limits and options. */
export interface SettingsFieldText {
  label: Localized;
  help?: Localized;
  /** Option labels by option id (select / multiselect). */
  options?: Record<string, Localized>;
}

/** What a package's own settings section receives. */
export interface CustomSettingsProps<D extends Device = Device> {
  device: D;
  data: DeviceSettingsData;
  online: boolean;
  /** Runs a maintenance action on the controller; progress arrives as `device.job`. */
  runAction: (action: string, params?: Record<string, unknown>) => Promise<void>;
}

export interface SettingsSpec<D extends Device = Device> {
  /** Section titles by section id. */
  sections?: Record<string, Localized>;
  fields?: Record<string, SettingsFieldText>;
  /** Sections the package draws itself, after the form (e.g. teaching IR codes). */
  custom?: { id: string; title: Localized; Component: ComponentType<CustomSettingsProps<D>> }[];
}

export interface HardwareInfo {
  /** The connections the text is about; another driver's device of the same kind gets its protocol's text. */
  protocols?: string[];
  title?: Localized;
  paragraphs: Localized[];
  /** Short "what you need" list. */
  parts?: Localized[];
}

/** Value kinds the platform knows how to format (localized, with units). */
export type AnalyticsUnit = 'duration' | 'percent' | 'wh' | 'w' | 'celsius' | 'hpa' | 'kmh' | 'mm' | 'count';
export type AnalyticsColor = 'teal' | 'orange' | 'blue';

export interface AnalyticsStatSpec {
  /** Key in AnalyticsData.stats. */
  key: string;
  label: Localized;
  unit: AnalyticsUnit;
  /** Leave the tile out when the value is this (e.g. 0 outages). */
  hideWhen?: number;
}

export interface AnalyticsChartSpec {
  /** Key in AnalyticsData.series. */
  key: string;
  label: Localized;
  type: 'bar' | 'line';
  unit: AnalyticsUnit;
  color: AnalyticsColor;
  /** Optional min/max series drawn as a band around a line. */
  band?: [string, string];
  yMin?: number;
  yMax?: number;
  /** Leave the chart out when every value equals this (e.g. 100% availability). */
  hideWhenAll?: number;
}

export interface AnalyticsSpec {
  stats: AnalyticsStatSpec[];
  charts: AnalyticsChartSpec[];
}

// Definitions for different device types are stored side by side.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type AnyDeviceDefinition = DeviceDefinition<any>;
export type DeviceRegistry = Record<string, AnyDeviceDefinition>;

export function defineDevice<D extends Device>(definition: DeviceDefinition<D>): DeviceDefinition<D> {
  if (!definition.widgets[definition.defaultSize]) {
    throw new Error(`${definition.kindLabel.en}: no widget for the default size "${definition.defaultSize}"`);
  }
  return definition;
}

export function availableSizes(definition: AnyDeviceDefinition): WidgetSize[] {
  return WIDGET_SIZES.filter(size => definition.widgets[size]);
}

/** The chosen size if the device has a widget for it, otherwise its default. */
export function effectiveSize(definition: AnyDeviceDefinition, chosen?: WidgetSize | null): WidgetSize {
  return chosen && definition.widgets[chosen] ? chosen : definition.defaultSize;
}

export function layoutKey(target: string, deviceId: string) {
  return `${target}/${deviceId}`;
}

/** Controls are usable when the device is reachable and no foreign command is pending. */
export function controlsEnabled({ online, pending, interactivePending, readOnly }: DeviceViewProps<Device>) {
  return online && !readOnly && !(pending && !interactivePending);
}

/** Puts items in the saved order; items without a saved position keep their order at the end. */
export function applyOrder<T>(items: T[], order: readonly string[] | undefined, id: (item: T) => string): T[] {
  if (!order?.length) return items;
  const position = new Map(order.map((value, index) => [value, index]));
  return items
    .map((item, index) => ({ item, index, rank: position.get(id(item)) ?? order.length + index }))
    .sort((a, b) => a.rank - b.rank)
    .map(entry => entry.item);
}

/** What kind of device this one is, in words ("Smart plug (Tuya)", "Simulated switch"). */
/** What kind of device this is: the package's own word for it, else its driver's name ("Shelly relé"), else the
 * package's general label ("Lámpa"). */
export function kindLabelOf(definition: AnyDeviceDefinition, device: Device): Localized {
  const own = (definition.kindLabelOf as ((device: Device) => Localized) | undefined)?.(device);
  if (own) return own;
  const name = driverName(device.driver);  // the driver's own Hungarian word; English: the definition's
  return name ? { hu: name, en: definition.kindLabel.en } : definition.kindLabel;
}
