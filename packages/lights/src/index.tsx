/**
 * Several lights in one device (a Hue Bridge's lamps, any driver whose channels are lights): each lamp with its
 * switch, brightness and colour; "Mind be / Mind ki" for all of them.
 *
 * Sizes: small (1×1) – how many are on, and all on/off; medium (2×1) – up to two lamps in rows with their switch;
 * large (2×2) – every lamp with its switch and brightness slider; full – every capability by channel (the shared
 * capability view: colour wheel, colour temperature) with the summary on top.
 */
import Lightbulb from '@mui/icons-material/Lightbulb';
import LightbulbOutlined from '@mui/icons-material/LightbulbOutlined';
import { Box, Button, Slider, Stack, Switch, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import {
  controlsEnabled, defineDevice, Panel, driverValueLabels, useI18n, defineMessages, DeviceCapabilityView, describeDevice, platformMessages, useMessages,
  type CapabilityV1, type ChannelV1, type Device, type DeviceCommand, type DeviceViewProps,
} from '@george-home/shared-ui';

const messages = defineMessages({
  hu: {
    kind: 'Lámpák', lamp: '{n}. lámpa', onCount: '{on}/{all} világít', allOff: 'Mind kikapcsolva', allOn: 'Mind be',
    allOffAction: 'Mind ki', noLights: 'Nincs lámpa a jelentésben', more: '+{n} további lámpa a teljes nézetben',
    brightness: '{name}: fényerő', pendingShort: 'folyamatban',
  },
  en: {
    kind: 'Lights', lamp: 'Lamp {n}', onCount: '{on}/{all} on', allOff: 'All off', allOn: 'All on',
    allOffAction: 'All off', noLights: 'No lights reported', more: '+{n} more lights in the full view',
    brightness: '{name}: brightness', pendingShort: 'in progress',
  },
});

interface Lamp {
  index: number;
  name: string;
  light: CapabilityV1;
  viewOnly: boolean;
}

const lightOf = (channel: ChannelV1) => channel.capabilities.find(item => item.type === 'light');

function useLamps(props: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const [asked, setAsked] = useState<Record<number, Record<string, unknown>>>({});
  useEffect(() => { if (!props.pending) setAsked({}); }, [props.pending]);
  const model = describeDevice(props.device);
  const lamps: Lamp[] = model.channels.filter(channel => lightOf(channel)).map(channel => {
    const light = lightOf(channel)!;
    return { index: channel.index, name: channel.name ?? t('lamp', { n: channel.index }), viewOnly: channel.access === 'view',
      light: (channel.index in asked ? { ...light, state: { ...light.state, ...asked[channel.index] } } : light) as CapabilityV1 };
  });
  const set = (channel: number, values: Record<string, unknown>) => {
    setAsked(current => ({ ...current, [channel]: { ...(current[channel] ?? {}), ...values } }));
    props.send({ action: 'capability', params: { channel, capability: 'light', instance: 1, set: values } } as unknown as DeviceCommand);
  };
  return { model, lamps, set, enabled: controlsEnabled(props) };
}

/** The colour a lamp shines in (for its dot): its colour, a warm or cool white, or none when it is off. */
function glow(light: CapabilityV1) {
  const state = light.state;
  if (state.on !== true) return null;
  if (state.color_mode === 'rgb' && typeof state.color === 'string') return state.color;
  if (state.color_mode === 'color_temp' && typeof state.color_temp === 'number') return state.color_temp < 3500 ? '#ffc477' : '#f4f1ff';
  return '#ffd27a';
}

function Dot({ light }: { light: CapabilityV1 }) {
  const color = glow(light);
  return (
    <Box aria-hidden sx={{ width: 12, height: 12, borderRadius: '50%', flexShrink: 0, border: 1,
      borderColor: color ? 'transparent' : 'divider', bgcolor: color ?? 'transparent',
      boxShadow: color ? `0 0 8px ${color}` : 'none' }} />
  );
}

function Summary({ props, lamps }: { props: DeviceViewProps<Device>; lamps: Lamp[] }) {
  const t = useMessages(messages);
  const pt = useMessages(platformMessages);
  const on = lamps.filter(lamp => lamp.light.state.on === true).length;
  const state = on ? t('onCount', { on, all: lamps.length }) : t('allOff');
  return (
    <Typography variant="caption" color="text.secondary" noWrap>
      {props.online ? state : pt('lastState', { state })}
    </Typography>
  );
}

function AllButtons({ lamps, set, enabled }: { lamps: Lamp[]; set: (channel: number, values: Record<string, unknown>) => void; enabled: boolean }) {
  const t = useMessages(messages);
  const controllable = lamps.filter(lamp => !lamp.viewOnly);
  const all = (on: boolean) => controllable.filter(lamp => lamp.light.state.on !== on).forEach(lamp => set(lamp.index, { on }));
  return (
    <Stack direction="row" gap={0.5}>
      <Button size="small" variant="outlined" disabled={!enabled || !controllable.length} onClick={() => all(true)}>{t('allOn')}</Button>
      <Button size="small" disabled={!enabled || !controllable.length} onClick={() => all(false)}>{t('allOffAction')}</Button>
    </Stack>
  );
}

function LampRow({ lamp, set, enabled, slider = false }: {
  lamp: Lamp; set: (channel: number, values: Record<string, unknown>) => void; enabled: boolean; slider?: boolean;
}) {
  const t = useMessages(messages);
  const pt = useMessages(platformMessages);
  const brightness = typeof lamp.light.state.brightness === 'number' ? lamp.light.state.brightness : null;
  const [dragged, setDragged] = useState<number | null>(null);
  useEffect(() => setDragged(null), [brightness]);
  const disabled = !enabled || lamp.viewOnly;
  return (
    <Box data-channel={lamp.index} sx={{ minWidth: 0 }}>
      <Stack direction="row" alignItems="center" gap={1}>
        <Dot light={lamp.light} />
        <Typography variant="body2" noWrap sx={{ flex: 1, minWidth: 0 }} title={lamp.name}>{lamp.name}</Typography>
        {brightness !== null && lamp.light.state.on === true && (
          <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{dragged ?? brightness}%</Typography>
        )}
        {/* No margin above and below: a row is the switch's height, so two rows fit under the summary. */}
        <Switch size="small" checked={lamp.light.state.on === true} disabled={disabled} sx={{ my: 0 }}
          inputProps={{ 'aria-label': pt('switchLabel', { name: lamp.name }) }} onChange={(_, on) => set(lamp.index, { on })} />
      </Stack>
      {slider && brightness !== null && (
        <Slider size="small" min={1} max={100} value={dragged ?? brightness} disabled={disabled}
          aria-label={t('brightness', { name: lamp.name })} sx={{ mt: -0.75, ml: 2.5, width: 'calc(100% - 20px)' }}
          onChange={(_, value) => setDragged(value as number)}
          onChangeCommitted={(_, value) => set(lamp.index, { brightness: value as number })} />
      )}
    </Box>
  );
}

function Small(props: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const { lamps, set, enabled } = useLamps(props);
  if (!lamps.length) return <Typography variant="body2" color="text.secondary">{t('noLights')}</Typography>;
  const anyOn = lamps.some(lamp => lamp.light.state.on === true);
  return (
    <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
      <Summary props={props} lamps={lamps} />
      <Switch checked={anyOn} disabled={!enabled} inputProps={{ 'aria-label': anyOn ? t('allOffAction') : t('allOn') }}
        onChange={(_, on) => lamps.filter(lamp => !lamp.viewOnly && lamp.light.state.on !== on).forEach(lamp => set(lamp.index, { on }))} />
    </Stack>
  );
}

function Medium(props: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const { lamps, set, enabled } = useLamps(props);
  if (!lamps.length) return <Typography variant="body2" color="text.secondary">{t('noLights')}</Typography>;
  // Two rows fit under the summary; the summary ("3/4 világít") tells about the rest.
  return (
    <Stack gap={0}>
      <Summary props={props} lamps={lamps} />
      {lamps.slice(0, 2).map(lamp => <LampRow key={lamp.index} lamp={lamp} set={set} enabled={enabled} />)}
    </Stack>
  );
}

function Large(props: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const { lamps, set, enabled } = useLamps(props);
  if (!lamps.length) return <Typography variant="body2" color="text.secondary">{t('noLights')}</Typography>;
  const shown = lamps.slice(0, lamps.length > 4 ? 3 : 4);
  return (
    <Stack gap={0.5}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
        <Summary props={props} lamps={lamps} />
        <AllButtons lamps={lamps} set={set} enabled={enabled} />
      </Stack>
      {shown.map(lamp => <LampRow key={lamp.index} lamp={lamp} set={set} enabled={enabled} slider />)}
      {lamps.length > shown.length && (
        <Typography variant="caption" color="text.secondary" noWrap>{t('more', { n: lamps.length - shown.length })}</Typography>
      )}
    </Stack>
  );
}

function Full(props: DeviceViewProps<Device>) {
  const { model, lamps, set, enabled } = useLamps(props);
  const { language } = useI18n();
  return (
    <Stack gap={2.5}>
      <Panel hero>
        <Stack direction="row" alignItems="center" justifyContent="space-between" gap={2} flexWrap="wrap">
          <Summary props={props} lamps={lamps} />
          <AllButtons lamps={lamps} set={set} enabled={enabled} />
        </Stack>
      </Panel>
      <DeviceCapabilityView device={model} size="full" disabled={!enabled}
        valueLabels={driverValueLabels(props.device.driver, language)}
        onSet={(address, values) => address.capability === 'light' && (address.instance ?? 1) === 1
          ? set(address.channel, values)
          : props.send({ action: 'capability', params: { channel: address.channel, capability: address.capability,
            instance: address.instance ?? 1, set: values } } as unknown as DeviceCommand)}
        onAction={(address, action, args) => props.send({ action: 'capability', params: { channel: address.channel,
          capability: address.capability, instance: address.instance ?? 1, action, args } } as unknown as DeviceCommand)} />
    </Stack>
  );
}

// The page lays it out on panels (the summary, then the lamps' cards).
(Full as { panels?: boolean }).panels = true;

const anyLit = (device: Device) => describeDevice(device).channels.some(channel => lightOf(channel)?.state.on === true);

export const lightsDefinition = defineDevice<Device>({
  kindLabel: { hu: messages.hu.kind, en: messages.en.kind },
  icon: (device, online) => online && anyLit(device) ? <Lightbulb sx={{ color: 'warning.main' }} /> : <LightbulbOutlined color="disabled" />,
  isActive: anyLit,
  defaultSize: 'medium',
  widgets: { small: Small, medium: Medium, large: Large },
  FullView: Full,
  analytics: {
    stats: [
      { key: 'on_seconds_total', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, unit: 'duration' },
      { key: 'switch_ons', label: { hu: 'Bekapcsolások', en: 'Times switched on' }, unit: 'count' },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, unit: 'percent' },
    ],
    charts: [
      { key: 'on_seconds', label: { hu: 'Bekapcsolt idő (bármelyik lámpa)', en: 'Time on (any lamp)' }, type: 'bar', unit: 'duration', color: 'orange' },
    ],
  },
  hardware: {
    protocols: ['hue_bridge'],
    title: { hu: 'Hogyan vezérli a vezérlő?', en: 'How does the controller control it?' },
    paragraphs: [{
      hu: 'A lámpák egy hídon (pl. Philips Hue Bridge) keresztül érhetők el a helyi hálózaton, felhő nélkül. A vezérlő a híd gombjának egyszeri megnyomásával kap hozzáférést, és tartós kapcsolatot tart vele: minden változást (a gyártói alkalmazásból vagy egy fali kapcsolóról is) a híd azonnal jelez.',
      en: 'The lamps are reached through a bridge (e.g. a Philips Hue Bridge) on the home network, with no cloud. The controller gets access with one press of the bridge’s button and keeps a lasting link: the bridge tells every change at once (from the maker’s app or a wall switch too).',
    }],
  },
});
