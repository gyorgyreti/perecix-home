import { uiLocale } from '../i18n';
import { Box, Stack, Typography } from '@mui/material';
import Blinds from '@mui/icons-material/Blinds';
import BlindsClosed from '@mui/icons-material/BlindsClosed';
import CleaningServicesOutlined from '@mui/icons-material/CleaningServicesOutlined';
import DevicesOther from '@mui/icons-material/DevicesOther';
import ElectricMeter from '@mui/icons-material/ElectricMeter';
import Videocam from '@mui/icons-material/Videocam';
import VideocamOff from '@mui/icons-material/VideocamOff';
import { capabilityViews } from '../capabilities/capabilityDefinition';
import { capabilityMessages } from '../capabilities/messages';
import { capabilityLabel, hasRechargeableBattery } from '../capabilities/capabilityViews';
import { properties, property, writable } from '../capabilities/model';
import { formatValue } from '../capabilities/PropertyControl';
import { driverChannelHeading, driverLabel, driverValueLabels } from '../capabilities/driverData';
import { useI18n, useMessages } from '../i18n';
import { platformMessages } from '../messages';
import type { Device } from '../types';
import { describeDevice } from '../capabilities/legacyBridge';
import { defineDevice, type DeviceRegistry, type DeviceViewProps } from './definition';

function GenericSmall({ device, online }: DeviceViewProps) {
  const t = useMessages(platformMessages);
  return (
    <Typography variant="body2" color="text.secondary" sx={{ mt: 'auto' }}>
      {online ? t('unknownKind', { kind: device.kind }) : t('offline')}
    </Typography>
  );
}

function GenericFull({ device }: DeviceViewProps) {
  const t = useMessages(platformMessages);
  return (
    <>
      <Typography color="text.secondary" mb={2}>{t('unknownKindHelp')}</Typography>
      <Box component="pre" sx={{ m: 0, p: 2, borderRadius: 1, bgcolor: 'action.hover', overflow: 'auto', fontSize: 13 }}>
        {JSON.stringify(device, null, 2)}
      </Box>
    </>
  );
}

/** Fallback for device kinds without a package: a small widget and the raw state. */
export const genericDefinition = defineDevice<Device>({
  kindLabel: { hu: 'Ismeretlen eszköztípus', en: 'Unknown device type' },
  icon: (_device, online) => <DevicesOther color={online ? 'action' : 'disabled'} />,
  defaultSize: 'small',
  widgets: { small: GenericSmall },
  FullView: GenericFull,
});

/**
 * The view a device's capabilities call for, whatever its driver: "capability:light" (a lamp, by its colour modes),
 * "capability:media" (a TV), "capability:switches" (several switched channels, e.g. a 2-relay device),
 * "capability:switch" (one), "capability:sensors" (readings only). Undefined when none fits.
 */
/** Whether a device has anything to press or set (a smoke detector's mute and self-test among its readings). */
export function hasControls(device: Device): boolean {
  return describeDevice(device).channels.flatMap(channel => channel.capabilities)
    .some(item => item.type === 'button' || properties(item).some(spec => writable(spec)));
}

export function capabilityKey(device: Device): string | undefined {
  const channels = describeDevice(device).channels;
  const types = channels.flatMap(channel => channel.capabilities
    .filter(item => (item.category ?? 'main') === 'main').map(item => item.type.split(':')[0]));
  // Several lamps in one device (a Hue Bridge): each with its own controls; one lamp: the light's own view.
  // A camera (a doorbell too): its picture and controls, whatever its driver.
  if (types.includes('camera')) return 'capability:camera';
  const lit = channels.filter(channel => channel.capabilities.some(item => item.type === 'light')).length;
  if (lit > 1) return 'capability:lights';
  if (types.includes('light')) return 'capability:light';
  // An air conditioner (a climate device and nothing else): the room, the target, the mode and the fan. A
  // thermostat among other channels (a Wall Display's relay and sensors, a gateway's BLU TRV) is one of its channels.
  const controlled = channels.filter(channel => channel.capabilities.some(item => (item.category ?? 'main') === 'main')).length;
  if (types.includes('climate') && controlled === 1) return 'capability:climate';
  // A robot vacuum: what it does, start / pause / stop / to the dock.
  if (types.includes('vacuum')) return 'capability:vacuum';
  // A baby swing: its motion, sound and timer.
  if (types.includes('swing')) return 'capability:swing';
  // A player (a speaker, a Cast device, a group) tells what plays; a TV with a remote has keys instead.
  const media = channels.flatMap(channel => channel.capabilities).find(item => item.type === 'media');
  if (media && (device.kind === 'media_player' || 'playback' in (media.state ?? {}))) return 'capability:player';
  if (types.includes('media')) return 'capability:media';
  const switched = channels.filter(channel => channel.capabilities.some(item => item.type === 'switch')).length;
  if (switched > 1) return 'capability:switches';
  if (switched === 1) return 'capability:switch';
  // Only readings: sensors, and generic values nothing sets (a thermometer's external probe as a plain number).
  const readings = channels.flatMap(channel => channel.capabilities).filter(item => (item.category ?? 'main') === 'main')
    .every(item => item.type.startsWith('sensor') || (['binary', 'number', 'enum', 'text'].includes(item.type)
      && !properties(item).some(spec => writable(spec))));
  if (types.length > 0 && types.includes('sensor') && readings) return 'capability:sensors';
  // A cover (shutter, blind…): up / stop / down, position, slats.
  if (types.includes('cover')) return 'capability:cover';
  // An energy meter (by phase, in total) with maybe a sensor or two.
  if (types.includes('power_meter') && types.every(type => type === 'power_meter' || type === 'sensor')) return 'capability:meter';
  // Anything else that reports channels (inputs, generic values…): every capability by channel.
  if (types.length > 0) return 'capability:channels';
  return undefined;
}

const firstMain = (device: Device, type: string) => describeDevice(device).channels.flatMap(channel => channel.capabilities)
  .find(item => item.type === type && (item.category ?? 'main') === 'main');

/** A cover: its own view (round up / stop / down icons, position, slats), whoever made it. */
export const coverDefinition = defineDevice<Device>({
  kindLabel: { hu: 'Redőny', en: 'Cover' },
  icon: (device, online) => {
    const state = firstMain(device, 'cover')?.state ?? {};
    return state.position === 0 || state.state === 'closed' ? <BlindsClosed color={online ? 'action' : 'disabled'} />
      : <Blinds color={online ? 'primary' : 'disabled'} />;
  },
  isActive: device => ['opening', 'closing'].includes(String(firstMain(device, 'cover')?.state.state)),
  defaultSize: 'medium',
  ...capabilityViews<Device>(),
});

/** A robot vacuum (any make): its state and buttons on the tile, the suction and the battery in the full view. */
export const vacuumDefinition = defineDevice<Device>({
  kindLabel: { hu: 'Robotporszívó', en: 'Robot vacuum' },
  // What it is, whatever driver reaches it (a Tuya one is not a "Tuya Wi-Fi plug").
  kindLabelOf: () => ({ hu: 'Robotporszívó', en: 'Robot vacuum' }),
  icon: (device, online) => <CleaningServicesOutlined color={!online ? 'disabled'
    : ['cleaning', 'returning'].includes(String(firstMain(device, 'vacuum')?.state.activity)) ? 'primary' : 'action'} />,
  isActive: device => ['cleaning', 'returning'].includes(String(firstMain(device, 'vacuum')?.state.activity)),
  defaultSize: 'medium',
  ...capabilityViews<Device>(),
});

const watts = (value: unknown) => typeof value === 'number'
  ? `${value.toLocaleString(uiLocale(), { maximumFractionDigits: Math.abs(value) >= 100 ? 0 : 1 })} W` : '–';

/** A meter's tile: the total power big (the "total" channel, or the sum), each other channel on one line. */
function MeterTile({ device, size }: DeviceViewProps & { size: 'small' | 'medium' | 'large' }) {
  const t = useMessages(capabilityMessages);
  const meters = describeDevice(device).channels.map(channel => ({ channel,
    item: channel.capabilities.find(item => item.type === 'power_meter' && (item.category ?? 'main') === 'main') }))
    .filter(entry => entry.item);
  const total = meters.find(entry => entry.channel.name === 'Összesen' || entry.channel.name === 'Total') ?? (meters.length === 1 ? meters[0] : undefined);
  const sum = total ? total.item!.state.power
    : meters.reduce((all, entry) => all + (typeof entry.item!.state.power === 'number' ? entry.item!.state.power as number : 0), 0);
  const rows = meters.filter(entry => entry !== total);
  return (
    <Stack gap={0.5}>
      <Typography variant={size === 'small' ? 'h6' : 'h4'} component="p" sx={{ fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{watts(sum)}</Typography>
      {size !== 'small' && rows.map(({ channel, item }) => (
        <Stack key={channel.index} direction="row" justifyContent="space-between" gap={1}>
          <Typography variant="body2" color="text.secondary" noWrap>{channel.name ?? capabilityLabel(t, item!.type)}</Typography>
          <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums' }}>{watts(item!.state.power)}</Typography>
        </Stack>
      ))}
    </Stack>
  );
}

/** An energy meter (e.g. a 3-phase one): the total on the tile, every reading by channel in the full view. */
export const meterDefinition = defineDevice<Device>({
  kindLabel: { hu: 'Energiamérő', en: 'Energy meter' },
  icon: (_device, online) => <ElectricMeter color={online ? 'primary' : 'disabled'} />,
  defaultSize: 'large',
  widgets: { small: props => <MeterTile {...props} size="small" />, medium: props => <MeterTile {...props} size="medium" />,
    large: props => <MeterTile {...props} size="large" /> },
  FullView: capabilityViews<Device>().FullView,
});

/** Any other device's tile: one line per channel, its name and its first value (an input, a reading…). */
function ChannelRows({ device, size }: DeviceViewProps & { size: 'small' | 'medium' | 'large' }) {
  const t = useMessages(capabilityMessages);
  const { language } = useI18n();
  const labels = driverValueLabels(device.driver, language);
  const channels = describeDevice(device).channels;
  const rechargeable = hasRechargeableBattery(channels);
  const rows = channels.flatMap(channel => {
    const item = channel.capabilities.find(entry => (entry.category ?? 'main') === 'main');
    if (!item) return [];
    const name = Object.keys(item.state ?? {})[0];
    const spec = name ? property(item, name) : undefined;
    // The channel's name; else the driver's own word for it (its label, e.g. a solar system's "PV system"), as in
    // the full view's heading; else the reading's own label.
    const heading = driverChannelHeading(device.driver, channel.label, language);
    return [{ key: channel.index, name: channel.name ?? (heading ? driverLabel(device.driver, heading, language)
      : typeof item.options?.label === 'string' ? item.options.label : capabilityLabel(t, item.type, rechargeable)),
      value: spec ? (item.type === 'event' && item.state[name] === null ? t('noPress')
        : formatValue(spec, item.state[name], t, value => labels?.[value] ?? value)) : '' }];
  });
  const shown = rows.slice(0, size === 'small' ? 2 : size === 'medium' ? 3 : 8);
  return (
    <Stack gap={0.25}>
      {shown.map(row => (
        <Stack key={row.key} direction="row" justifyContent="space-between" gap={1}>
          <Typography variant="body2" color="text.secondary" noWrap>{row.name}</Typography>
          <Typography variant="body2" fontWeight={600} noWrap sx={{ fontVariantNumeric: 'tabular-nums' }}>{row.value}</Typography>
        </Stack>
      ))}
    </Stack>
  );
}

/** Any other device that reports channels: a line per channel on the tile, every capability in the full view. */
export const channelsDefinition = defineDevice<Device>({
  kindLabel: { hu: 'Eszköz', en: 'Device' },
  icon: (_device, online) => <DevicesOther color={online ? 'action' : 'disabled'} />,
  defaultSize: 'medium',
  widgets: { small: props => <ChannelRows {...props} size="small" />, medium: props => <ChannelRows {...props} size="medium" />,
    large: props => <ChannelRows {...props} size="large" /> },
  FullView: capabilityViews<Device>().FullView,
});

const cameraViews = capabilityViews<Device>();

/** A camera or a video doorbell (any make): its picture on the tile, everything in the full view. */
export const cameraDefinition = defineDevice<Device>({
  kindLabel: { hu: 'Kamera', en: 'Camera' },
  kindLabelOf: device => firstMain(device, 'camera')?.device_class === 'doorbell'
    ? { hu: 'Videós kapucsengő', en: 'Video doorbell' } : { hu: 'Kamera', en: 'Camera' },
  icon: (device, online) => firstMain(device, 'camera')?.state.privacy === true || firstMain(device, 'camera')?.state.on === false
    ? <VideocamOff color={online ? 'action' : 'disabled'} /> : <Videocam color={online ? 'primary' : 'disabled'} />,
  // Small (its picture, the name on it) or large (its picture with the pan/tilt steps): a medium one adds nothing.
  defaultSize: 'large',
  nameOnPicture: true,
  ...cameraViews,
  widgets: { small: cameraViews.widgets.small, large: cameraViews.widgets.large },
});

/** The views every installation has, whether or not a package registers them. */
const BUILT_IN: DeviceRegistry = {
  'capability:cover': coverDefinition, 'capability:meter': meterDefinition, 'capability:channels': channelsDefinition,
  'capability:vacuum': vacuumDefinition, 'capability:camera': cameraDefinition,
};

/** The device's view by its capabilities (see capabilityKey); a driver's or a kind's own package only when none
 * fits; the generic fallback last. */
export function resolveDefinition(registry: DeviceRegistry, device: Device) {
  const byCapability = capabilityKey(device);
  if (byCapability && registry[byCapability]) return registry[byCapability];
  if (byCapability && BUILT_IN[byCapability]) return BUILT_IN[byCapability];
  const driverDefinition = device.driver ? registry[`${device.kind}:${device.driver}`] : undefined;
  if (driverDefinition) return driverDefinition;
  // Colour is a device capability reported by the controller. Keep colour-capable lamps on their
  // colour UI if an older or intermediary state payload omitted the driver name.
  if (device.kind === 'lamp' && typeof device.color === 'string' && registry['lamp:triones']) {
    return registry['lamp:triones'];
  }
  return registry[device.kind] ?? genericDefinition;
}
