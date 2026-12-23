/**
 * The extras slot: a driver's own UI that comes below the capability views (e.g. a TV's remote). A driver names
 * its extras in manifest.json ("ui": {"extras": ["android-tv-remote"]}); the package that draws one registers it
 * here under that name.
 */
import type { ComponentType } from 'react';
import type { DeviceViewProps } from '../widgets/definition';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const EXTRAS: Record<string, ComponentType<DeviceViewProps<any>>> = {};

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function registerExtra(id: string, component: ComponentType<DeviceViewProps<any>>) {
  EXTRAS[id] = component;
}

export function extraComponent(id: string) {
  return EXTRAS[id];
}
