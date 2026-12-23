import { uiLocale } from '@george-home/shared-ui';
/**
 * Shelly relays and plugs (Gen2/Gen3): one device, one or more relays (channels), each with a switch and, on
 * the models that measure, a power meter. The widgets show every relay; a 2PM is two switches, not one.
 *
 * Sizes: small (1×1) – one row per relay (name, power, switch), up to two relays; medium (2×1) – the relays
 * side by side with their power; large (2×2) – each relay with all its readings; full – every capability by
 * channel (the shared capability view), with the total power on top.
 */
import { Box, Stack, Switch, Tooltip, Typography } from '@mui/material';
import ElectricalServices from '@mui/icons-material/ElectricalServices';
import ElectricalServicesOutlined from '@mui/icons-material/ElectricalServicesOutlined';
import { useEffect, useState } from 'react';
import {
  capabilityMessages, controlsEnabled, defineDevice, defineMessages, DeviceCapabilityView, describeDevice, formatValue,
  driverValueLabels, platformMessages, properties, useI18n, useMessages,
  type CapabilityV1, type ChannelV1, type Device, type DeviceCommand, type DeviceV1, type DeviceViewProps, type PropertyValue,
} from '@george-home/shared-ui';

const messages = defineMessages({
  hu: {
    kind: 'Kapcsolók', relay: '{n}. relé', onCount: '{on}/{all} bekapcsolva', total: 'Összesen {power}',
    allOff: 'Mind kikapcsolva', noRelays: 'Nincs kapcsoló a jelentésben', more: '+{n} további a teljes nézetben',
    pendingShort: 'folyamatban',
  },
  en: {
    kind: 'Switches', relay: 'Relay {n}', onCount: '{on}/{all} on', total: 'Total {power}',
    allOff: 'All off', noRelays: 'No switches reported', more: '+{n} more in the full view',
    pendingShort: 'in progress',
  },
});

/** One relay as the widgets use it: its switch, its meter and the name to show. */
interface Relay {
  index: number;
  name: string;
  on: PropertyValue | undefined;
  meter?: CapabilityV1;
  /** A switch asked for by this session, not confirmed yet. */
  asked: boolean;
  /** The user may only view this relay (access given per channel or by tag). */
  viewOnly: boolean;
}

const switchOf = (channel: ChannelV1) => channel.capabilities.find(item => item.type === 'switch');
const meterOf = (channel: ChannelV1) => channel.capabilities.find(item => item.type === 'power_meter');

/**
 * The device's channels with what this session asked for laid over them while the command runs (a capability
 * command has no optimistic state of its own on the platform), and the sender of a relay's switch.
 */
function useRelays(props: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const [asked, setAsked] = useState<Record<number, boolean>>({});
  // Once nothing of this device is pending any more, the device's own report is the truth.
  useEffect(() => { if (!props.pending) setAsked({}); }, [props.pending]);
  const described = describeDevice(props.device);
  const model: DeviceV1 = {
    ...described, online: props.online,
    channels: described.channels.map(channel => ({
      ...channel,
      capabilities: channel.capabilities.map(item => item.type === 'switch' && channel.index in asked
        ? { ...item, state: { ...item.state, on: asked[channel.index] } } : item),
    })),
  };
  const relays: Relay[] = model.channels.filter(channel => switchOf(channel)).map(channel => ({
    index: channel.index,
    name: channel.name ?? t('relay', { n: channel.index }),
    on: switchOf(channel)!.state.on,
    meter: meterOf(channel),
    asked: channel.index in asked,
    viewOnly: channel.access === 'view',
  }));
  const setRelay = (channel: number, on: boolean) => {
    setAsked(current => ({ ...current, [channel]: on }));
    props.send({ action: 'capability', params: { channel, capability: 'switch', instance: 1, set: { on } } } as unknown as DeviceCommand);
  };
  return { model, relays, setRelay, enabled: controlsEnabled(props) };
}

function powerOf(relay: Relay): number | null {
  const value = relay.meter?.state.power;
  return typeof value === 'number' ? value : null;
}

function watts(value: number) {
  return `${value.toLocaleString(uiLocale(), { maximumFractionDigits: value >= 100 ? 0 : 1 })} W`;
}

/** "1/2 bekapcsolva · 42,7 W" (or the last known state while offline). */
function Summary({ props, relays }: { props: DeviceViewProps<Device>; relays: Relay[] }) {
  const t = useMessages(messages);
  const pt = useMessages(platformMessages);
  const on = relays.filter(relay => relay.on === true).length;
  const known = relays.some(relay => relay.on === true || relay.on === false);
  const powers = relays.map(powerOf).filter((value): value is number => value !== null);
  const state = !known ? pt('noData') : relays.length === 1 ? (on ? pt('on') : pt('off'))
    : on ? t('onCount', { on, all: relays.length }) : t('allOff');
  const text = !props.online ? (known ? pt('lastState', { state }) : pt('noData'))
    : [props.pending ? pt('pendingState', { state }) : state, powers.length ? watts(powers.reduce((a, b) => a + b, 0)) : null]
      .filter(Boolean).join(' · ');
  return (
    <Typography variant="caption" color={props.pending && props.online ? 'warning.main' : 'text.secondary'} noWrap>{text}</Typography>
  );
}

function RelaySwitch({ relay, disabled, onSet, size = 'small' }: {
  relay: Relay; disabled: boolean; onSet: (on: boolean) => void; size?: 'small' | 'medium';
}) {
  const pt = useMessages(platformMessages);
  return (
    <Switch size={size} checked={relay.on === true} disabled={disabled || relay.on === null || relay.on === undefined}
      inputProps={{ 'aria-label': pt('switchLabel', { name: relay.name }) }} onChange={(_, checked) => onSet(checked)} />
  );
}

/** Small (1×1): one row per relay – name, power, switch. A single relay: the state line and the switch. */
function Small(props: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const { relays, setRelay, enabled } = useRelays(props);
  if (!relays.length) return <Typography variant="body2" color="text.secondary">{t('noRelays')}</Typography>;
  if (relays.length === 1) {
    const [relay] = relays;
    return (
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
        <Summary props={props} relays={relays} />
        <RelaySwitch relay={relay} disabled={!enabled || relay.viewOnly} onSet={on => setRelay(relay.index, on)} />
      </Stack>
    );
  }
  const shown = relays.slice(0, 2);
  return (
    <Stack gap={0}>
      {shown.map(relay => (
        <Stack key={relay.index} direction="row" alignItems="center" gap={0.5} data-channel={relay.index}>
          <Typography variant="body2" noWrap sx={{ flex: 1, minWidth: 0 }} title={relay.name}>{relay.name}</Typography>
          {props.online && powerOf(relay) !== null && (
            <Typography variant="caption" color="text.secondary" noWrap sx={{ fontVariantNumeric: 'tabular-nums' }}>
              {watts(powerOf(relay)!)}
            </Typography>
          )}
          <RelaySwitch relay={relay} disabled={!enabled || relay.viewOnly} onSet={on => setRelay(relay.index, on)} />
        </Stack>
      ))}
      {relays.length > shown.length && (
        <Typography variant="caption" color="text.secondary" noWrap>{t('more', { n: relays.length - shown.length })}</Typography>
      )}
    </Stack>
  );
}

/** Medium (2×1): the relays side by side, each with its name, switch and power; the summary above. */
function Medium(props: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const { relays, setRelay, enabled } = useRelays(props);
  if (!relays.length) return <Typography variant="body2" color="text.secondary">{t('noRelays')}</Typography>;
  return (
    <Stack gap={1}>
      <Summary props={props} relays={relays} />
      <Box sx={{ display: 'grid', gridTemplateColumns: `repeat(${Math.min(relays.length, 2)}, minmax(0, 1fr))`, gap: 1 }}>
        {relays.map(relay => (
          <RelayCard key={relay.index} relay={relay} online={props.online} enabled={enabled}
            onSet={on => setRelay(relay.index, on)} />
        ))}
      </Box>
    </Stack>
  );
}

function RelayCard({ relay, online, enabled, onSet, readings = false }: {
  relay: Relay; online: boolean; enabled: boolean; onSet: (on: boolean) => void; readings?: boolean;
}) {
  const t = useMessages(messages);
  const ct = useMessages(capabilityMessages);
  const power = powerOf(relay);
  const lit = relay.on === true && online;
  const value = power !== null ? watts(power) : relay.on === true ? ct('on') : relay.on === false ? ct('off') : ct('unknown');
  const specs = readings && relay.meter
    ? properties(relay.meter).filter(spec => spec.name !== 'power' && relay.meter!.state[spec.name] !== undefined && relay.meter!.state[spec.name] !== null)
    : [];
  return (
    <Box data-channel={relay.index} sx={{
      px: 1, py: 0.5, borderRadius: 1.5, border: 1, borderColor: lit ? 'warning.light' : 'divider',
      bgcolor: lit ? 'action.hover' : 'transparent', minWidth: 0,
    }}>
      <Stack direction="row" alignItems="center" gap={0.75}>
        <Typography variant="body2" fontWeight={600} noWrap sx={{ flex: 1, minWidth: 0 }} title={relay.name}>{relay.name}</Typography>
        <Typography variant={readings ? 'body1' : 'body2'} fontWeight={readings ? 600 : 400} noWrap
          sx={{ fontVariantNumeric: 'tabular-nums' }}
          color={relay.asked ? 'warning.main' : online ? (readings ? 'text.primary' : 'text.secondary') : 'text.disabled'}>
          {relay.asked && !readings ? t('pendingShort') : value}
        </Typography>
        <RelaySwitch relay={relay} disabled={!enabled || relay.viewOnly} onSet={onSet} />
      </Stack>
      {specs.length > 0 && (
        <Box sx={{ display: 'grid', gridTemplateColumns: `repeat(${specs.length}, minmax(0, 1fr))`, gap: 0.5 }}>
          {specs.map(spec => (
            <Tooltip key={spec.name} title={ct(`prop.${spec.name}` as 'prop.power')}>
              <Box sx={{ minWidth: 0 }}>
                <Typography variant="caption" color="text.secondary" noWrap component="div" lineHeight={1.3}>
                  {ct(`prop.${spec.name}` as 'prop.power')}
                </Typography>
                <Typography variant="body2" noWrap sx={{ fontVariantNumeric: 'tabular-nums' }}>
                  {formatValue(spec, relay.meter!.state[spec.name], ct)}
                </Typography>
              </Box>
            </Tooltip>
          ))}
        </Box>
      )}
      {readings && relay.asked && <Typography variant="caption" color="warning.main">{t('pendingShort')}</Typography>}
    </Box>
  );
}

/** Large (2×2): each relay with its switch and every reading (power, voltage, current, energy). */
function Large(props: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const { relays, setRelay, enabled } = useRelays(props);
  if (!relays.length) return <Typography variant="body2" color="text.secondary">{t('noRelays')}</Typography>;
  return (
    <Stack gap={1}>
      <Summary props={props} relays={relays} />
      <Stack gap={1}>
        {relays.map(relay => (
          <RelayCard key={relay.index} relay={relay} online={props.online} enabled={enabled} readings
            onSet={on => setRelay(relay.index, on)} />
        ))}
      </Stack>
    </Stack>
  );
}

/** Full view: the summary, then every capability by channel (the shared view, with the config and diagnostics). */
function Full(props: DeviceViewProps<Device>) {
  const { model, relays, setRelay, enabled } = useRelays(props);
  const { language } = useI18n();
  return (
    <Stack gap={2.5}>
      <Box sx={{ px: 0.5 }}><Summary props={props} relays={relays} /></Box>
      <DeviceCapabilityView device={model} size="full" disabled={!enabled}
        valueLabels={driverValueLabels(props.device.driver, language)}
        onSet={(address, values) => {
          if (address.capability === 'switch' && typeof values.on === 'boolean' && Object.keys(values).length === 1) {
            setRelay(address.channel, values.on);
          } else {
            props.send({ action: 'capability', params: { channel: address.channel, capability: address.capability,
              instance: address.instance ?? 1, set: values } } as unknown as DeviceCommand);
          }
        }}
        onAction={(address, action, args) => props.send({ action: 'capability', params: { channel: address.channel,
          capability: address.capability, instance: address.instance ?? 1, action, args } } as unknown as DeviceCommand)} />
    </Stack>
  );
}

// The page lays it out on panels (the capability views').
(Full as { panels?: boolean }).panels = true;

function anyOn(device: Device) {
  return describeDevice(device).channels.some(channel => switchOf(channel)?.state.on === true);
}

export const shellyDefinition = defineDevice<Device>({
  kindLabel: { hu: messages.hu.kind, en: messages.en.kind },
  icon: (device, online) => online && anyOn(device) ? <ElectricalServices color="warning" /> : <ElectricalServicesOutlined color="disabled" />,
  isActive: anyOn,
  defaultSize: 'small',
  widgets: { small: Small, medium: Medium, large: Large },
  FullView: Full,
  analytics: {
    stats: [
      { key: 'on_seconds_total', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, unit: 'duration' },
      { key: 'switch_ons', label: { hu: 'Bekapcsolások', en: 'Times switched on' }, unit: 'count' },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, unit: 'percent' },
      { key: 'outages', label: { hu: 'Kiesések', en: 'Outages' }, unit: 'count', hideWhen: 0 },
    ],
    charts: [
      { key: 'on_seconds', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, type: 'bar', unit: 'duration', color: 'orange' },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, type: 'line', unit: 'percent', color: 'teal', yMin: 0, yMax: 100, hideWhenAll: 100 },
    ],
  },
  hardware: {
    protocols: ['shelly_local'],
    title: { hu: 'Hogyan vezérli a vezérlő?', en: 'How does the controller control it?' },
    paragraphs: [{
      hu: 'A Shelly Gen2/Gen3 eszközök a helyi hálózaton, felhő nélkül vezérelhetők: a vezérlő a Shelly saját JSON-RPC felületén (HTTP) kérdezi le és kapcsolja őket. Minden relé külön csatorna, saját kapcsolóval; a mérős modellek (PM) relénként mérik a teljesítményt, a feszültséget, az áramot és a fogyasztást.',
      en: 'Shelly Gen2/Gen3 devices are controlled on the home network, with no cloud: the controller reads and switches them through the Shelly’s own JSON-RPC interface (HTTP). Each relay is its own channel with its own switch; the metering models (PM) measure power, voltage, current and energy per relay.',
    }],
  },
});
