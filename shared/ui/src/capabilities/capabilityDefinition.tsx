import { uiLocale } from '../i18n';
/**
 * A device definition whose widgets and full view are the capability views (layer 3), built from a package's
 * definition: its name, icon, analytics, settings and hardware notes stay. Commands go out in today's form
 * through the bridge, so the central is unchanged.
 */
import { Alert, Button, Stack, Typography } from '@mui/material';
import { Panel } from '../components/Panel';
import type { ComponentType } from 'react';
import type { ActuatorDevice, Device, WidgetSize } from '../types';
import { usePowerStatus } from '../widgets/controls';
import { controlsEnabled, type AnyDeviceDefinition, type DeviceDefinition, type DeviceViewProps } from '../widgets/definition';
import type { ViewSize } from './capabilityViews';
import { DeviceCapabilityView } from './DeviceCapabilityView';
import { driverAccount, driverErrorText, driverExtras, driverOptions, driverValueLabels } from './driverData';
import { extraComponent } from './extras';
import { useI18n, useMessages } from '../i18n';
import { platformMessages } from '../messages';
import { describeDevice, toCommand, toLive } from './legacyBridge';


/** The problems the device's settings put right: its account or password (given or changed there). */
const SETTLED_IN_SETTINGS = ['auth_failed', 'wrong_key', 'not_paired'];

function view(size: ViewSize, without: string[] = []): ComponentType<DeviceViewProps<Device>> {
  function CapabilityWidget(props: DeviceViewProps<Device>) {
    const { device, send, sendLive } = props;
    const powerStatus = usePowerStatus();
    const { language } = useI18n();
    const pt = useMessages(platformMessages);
    const whole = describeDevice(device);
    // What the package draws itself is left out (an air conditioner's climate panel): the rest is shown here.
    const described = without.length ? { ...whole, channels: whole.channels.map(channel => ({ ...channel,
      capabilities: channel.capabilities.filter(item => !without.includes(item.type.split(':')[0])) }))
      .filter(channel => channel.capabilities.length > 0) } : whole;
    if (without.length && !described.channels.length) return null;
    // The options a driver's models give a capability (a strip's animations, a TV's apps and keys).
    const model = { ...described, online: props.online, channels: described.channels.map(channel => ({
      ...channel, capabilities: channel.capabilities.map(item => ({
        ...item, options: { ...driverOptions(device.driver, item.type), ...(item.options ?? {}) } })) })) };
    const problem = size === 'full' ? driverErrorText(device.driver, device.problem, language) : undefined;
    const extras = size === 'full' ? driverExtras(device.driver).map(extraComponent).filter(Boolean) : [];
    const view = (
      <DeviceCapabilityView device={model} size={size} disabled={!controlsEnabled(props)} camera={props.camera}
        installer={props.installer === true}
        valueLabels={driverValueLabels(device.driver, language)}
        // A TV that looks offline may be in deep standby: switching it on wakes it over Cast.
        wakeable={device.driver === 'androidtv' && !props.readOnly && !(props.pending && !props.interactivePending)}
        onSet={(address, values) => {
          const command = toCommand(device, values, address);
          if (command) send(command);
        }}
        onLive={sendLive ? (_address, values) => {
          const live = toLive(device, values);
          if (live) sendLive(live);
        } : undefined}
        onAction={(address, action, args) => send((Array.isArray((device as { channels?: unknown }).channels)
          // A channel-model device: the action goes to its capability (a cover's open, a button's press).
          ? { action: 'capability', params: { channel: address.channel, capability: address.capability,
              instance: address.instance ?? 1, action, args } }
          : { action, params: args as Record<string, unknown> }) as never)} />
    );
    // The state in words ("Bekapcsolva", "Folyamatban · BE", "Utolsó: KI") and a plug's power: the command's
    // confirmation shows here.
    // A plug's power: today's meter, or the channel model's power meter.
    const meterItem = described.channels.flatMap(channel => channel.capabilities).find(item => item.type === 'power_meter');
    const power = (device as ActuatorDevice).meter?.power_w ?? (typeof meterItem?.state.power === 'number' ? meterItem.state.power : undefined);
    // On/off only says something when the device has a main capability that switches (not a cover or a meter alone).
    // A camera's picture says it (off, privacy): no state line above it.
    const switches = described.channels.some(channel => channel.capabilities.some(item =>
      (item.category ?? 'main') === 'main' && 'on' in (item.state ?? {}) && item.type !== 'camera'));
    const status = 'on' in device && switches ? powerStatus(props as DeviceViewProps<ActuatorDevice>)
      + (props.online && typeof power === 'number' ? ` · ${power.toLocaleString(uiLocale(), { maximumFractionDigits: 1 })} W` : '')
      : null;
    const statusLine = status && (
      // Never squeezed by the control under it (a big switch, a colour wheel): the line keeps its full height.
      <Typography variant="caption" color={props.pending && props.online ? 'warning.main' : 'text.secondary'} noWrap
        sx={{ flexShrink: 0 }}>
        {status}
      </Typography>
    );
    // The tile's body is a flex column of a fixed height: a view that fills it (a camera's picture) can grow.
    // A small tile has room for one row under its name: the state line on the left, its control (a switch) on the
    // right; a wider control (a cover's buttons) wraps to a row of its own.
    if (size === 'small' && statusLine) {
      return (
        <Stack direction="row" alignItems="center" justifyContent="space-between" columnGap={1} flexWrap="wrap"
          sx={{ flex: 1, minHeight: 0, '& > :first-of-type': { flex: '1 1 0', minWidth: 0, whiteSpace: 'normal',
            display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' },
            '& > :last-child': { flex: '0 0 auto' } }}>
          {statusLine}{view}
        </Stack>
      );
    }
    if (size !== 'full') return <Stack gap={0.5} sx={{ flex: 1, minHeight: 0 }}>{statusLine}{view}</Stack>;
    return (
      <Stack gap={2.5}>
        {problem && <Alert severity="warning" action={props.openSettings && SETTLED_IN_SETTINGS.includes(device.problem ?? '')
          ? <Button color="inherit" size="small" data-testid="problem-open-settings" onClick={props.openSettings}>
              {pt(driverAccount(device.driver) ? 'problemGiveAccount' : 'problemOpenSettings')}</Button>
          : undefined}>{problem}</Alert>}
        {/* The page shows the state on its controls, and a waiting command in its header ("Folyamatban"): no line
            here that would come and go and push the page down and back. */}
        {view}
        {extras.map((Extra, index) => Extra && <Panel key={index}><Extra {...props} /></Panel>)}
      </Stack>
    );
  }
  CapabilityWidget.displayName = `CapabilityWidget(${size})`;
  return CapabilityWidget;
}

const VIEWS = { small: view('small'), medium: view('medium'), large: view('large'), full: view('full') };
// The full view lays itself out on panels (the device page puts no frame around it).
(VIEWS.full as { panels?: boolean }).panels = true;
const cache = new WeakMap<AnyDeviceDefinition, AnyDeviceDefinition>();

export function withCapabilityViews(base: AnyDeviceDefinition): AnyDeviceDefinition {
  let made = cache.get(base);
  if (!made) {
    made = { ...base, widgets: { small: VIEWS.small, medium: VIEWS.medium, large: VIEWS.large }, FullView: VIEWS.full };
    cache.set(base, made);
  }
  return made;
}

const rest = new Map<string, ComponentType<DeviceViewProps<Device>>>();

/** The full view of everything a device can do but the given capability types, for a package that draws those
 * itself (an air conditioner's own climate panel, then its settings, readings and buttons as everywhere else).
 * Draws nothing when nothing else is left. */
export function capabilityRest(without: string[]): ComponentType<DeviceViewProps<Device>> {
  const key = without.join(',');
  if (!rest.has(key)) rest.set(key, view('full', without));
  return rest.get(key)!;
}

/** The widgets and the full view of a device package: the capability views. A package keeps only what is its
 * own (name, icon, analytics, settings, hardware notes); the controls are the shared ones. */
export function capabilityViews<D extends Device>(sizes: WidgetSize[] = ['small', 'medium', 'large'])
  : Pick<DeviceDefinition<D>, 'widgets' | 'FullView'> {
  return {
    widgets: Object.fromEntries(sizes.map(size => [size, VIEWS[size]])),
    FullView: VIEWS.full,
  } as unknown as Pick<DeviceDefinition<D>, 'widgets' | 'FullView'>;
}
