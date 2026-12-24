/**
 * Weather stations (any driver that reports `sensor:*` capabilities with kind "weather_station", e.g. Ecowitt): the
 * outdoor channel's readings on the tiles, every reading by channel in the full view, the weather history.
 *
 * Sizes: small (1×1) – outdoor temperature and humidity; medium (2×1) – temperature big, humidity, wind and rain;
 * large (2×2) – every outdoor reading and the indoor one; full – every capability by channel, with analytics.
 */
import BatteryAlert from '@mui/icons-material/BatteryAlert';
import { Box, Stack, Tooltip, Typography } from '@mui/material';
import CloudOutlined from '@mui/icons-material/CloudOutlined';
import ThermostatOutlined from '@mui/icons-material/ThermostatOutlined';
import DirectionsRunOutlined from '@mui/icons-material/DirectionsRunOutlined';
import DoorFrontOutlined from '@mui/icons-material/DoorFrontOutlined';
import LocalFireDepartmentOutlined from '@mui/icons-material/LocalFireDepartmentOutlined';
import WaterDropOutlined from '@mui/icons-material/WaterDropOutlined';
import {
  capabilityLabel, capabilityMessages, capabilityViews, defineDevice, hasControls, defineMessages, describeDevice, driverChannelName, useI18n,
  formatValue, Panel, property, StatGrid, StatTile, tint, useMessages, valueTone, type CapabilityV1, type ChannelV1, type Device,
  type DeviceViewProps,
} from '@george-home/shared-ui';

const messages = defineMessages({
  hu: { kind: 'Időjárás-állomás', outdoor: 'Kültér', indoor: 'Beltér', noData: 'Nincs mérés', readOnly: 'csak olvasható',
    lastReading: 'Utolsó mérés', leak: 'Szivárgás!', dry: 'Száraz', low: 'Gyenge', ok: 'Rendben',
    open: 'Nyitva', closed: 'Zárva', motion: 'Mozgás', still: 'Nincs mozgás', occupied: 'Van itt valaki', empty: 'Nincs itt senki', smoke: 'Füst!', gas: 'Gáz!', clear: 'Rendben',
    lowBatteries: 'Gyenge elem: {names}', channel: '{n}. érzékelő' },
  en: { kind: 'Weather station', outdoor: 'Outdoor', indoor: 'Indoor', noData: 'No reading', readOnly: 'read only',
    lastReading: 'Last reading', leak: 'Leak!', dry: 'Dry', low: 'Low', ok: 'OK',
    open: 'Open', closed: 'Closed', motion: 'Motion', still: 'No motion', occupied: 'Occupied', empty: 'Empty', smoke: 'Smoke!', gas: 'Gas!', clear: 'Clear',
    lowBatteries: 'Battery low: {names}', channel: 'Sensor {n}' },
});

type Readings = Map<string, CapabilityV1>;

/** The outdoor (first) and indoor (second) channel's sensors by type; the main reading (the temperature, or the
 * first main sensor of a door, motion, smoke or leak sensor) and the other main ones beside it. */
function channelsOf(device: Device) {
  const channels = describeDevice(device).channels;
  const byType = (channel?: ChannelV1): Readings => new Map((channel?.capabilities ?? []).map(item => [item.type, item]));
  const outdoor = channels.find(channel => channel.label === 'outdoor') ?? channels[0];
  const indoor = channels.find(channel => channel.label === 'indoor');
  const main = (outdoor?.capabilities ?? []).filter(item => (item.category ?? 'main') === 'main');
  const primary = byType(outdoor).get('sensor:temperature') ?? main[0];
  return { channels, outdoor: byType(outdoor), indoor: byType(indoor), primary,
    others: main.filter(item => item !== primary) };
}

function useText() {
  const ct = useMessages(capabilityMessages);
  const t = useMessages(messages);
  return (item: CapabilityV1 | undefined) => {
    if (!item) return '–';
    if (item.type === 'sensor:leak') return item.state.value === true ? t('leak') : item.state.value === false ? t('dry') : '–';
    if (item.type === 'sensor:battery_low') return item.state.value === true ? t('low') : item.state.value === false ? t('ok') : '–';
    // A door, a motion, a smoke or a gas sensor: what it means, not yes / no.
    const words = { 'sensor:contact': ['open', 'closed'], 'sensor:motion': ['motion', 'still'], 'sensor:occupancy': ['occupied', 'empty'], 'sensor:smoke': ['smoke', 'clear'],
      'sensor:gas': ['gas', 'clear'] } as const;
    const pair = words[item.type as keyof typeof words];
    if (pair) return item.state.value === true ? t(pair[0]) : item.state.value === false ? t(pair[1]) : '–';
    const spec = property(item, 'value');
    return spec ? formatValue(spec, item.state.value, ct) : String(item.state.value ?? '–');
  };
}

/** One reading: its name above, the value below. */
function Reading({ item, big = false }: { item: CapabilityV1 | undefined; big?: boolean }) {
  const ct = useMessages(capabilityMessages);
  const text = useText();
  if (!item) return null;
  return (
    <Box sx={{ minWidth: 0 }}>
      <Typography variant="caption" color="text.secondary" noWrap component="div">
        {typeof item.options?.label === 'string' ? item.options.label : capabilityLabel(ct, item.type)}
      </Typography>
      <Typography variant={big ? 'h4' : 'body1'} noWrap sx={{ fontVariantNumeric: 'tabular-nums', lineHeight: big ? 1.1 : 1.4 }}>
        {text(item)}
      </Typography>
    </Box>
  );
}

function Small({ device }: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const text = useText();
  const { outdoor, primary } = channelsOf(device);
  if (!primary) return <Typography variant="body2" color="text.secondary">{t('noData')}</Typography>;
  return (
    <Stack direction="row" alignItems="baseline" gap={1}>
      <Typography variant="h5" sx={{ fontVariantNumeric: 'tabular-nums' }}>{text(primary)}</Typography>
      {primary.type === 'sensor:temperature' && outdoor.get('sensor:humidity') && (
        <Typography variant="body2" color="text.secondary">{text(outdoor.get('sensor:humidity'))}</Typography>
      )}
    </Stack>
  );
}

function Medium({ device }: DeviceViewProps<Device>) {
  const { outdoor, primary, others } = channelsOf(device);
  // A weather station's usual three beside the temperature; any other sensor's other main readings.
  const beside = primary?.type === 'sensor:temperature' && (outdoor.get('sensor:wind_speed') || outdoor.get('sensor:rainfall'))
    ? ['sensor:humidity', 'sensor:wind_speed', 'sensor:rainfall'].map(type => outdoor.get(type)) : others.slice(0, 3);
  return (
    <Stack direction="row" alignItems="flex-end" gap={2}>
      <Reading item={primary} big />
      <Box sx={{ flex: 1, display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 1 }}>
        {beside.map((item, index) => <Reading key={item?.type ?? index} item={item} />)}
      </Box>
    </Stack>
  );
}

const LARGE_ORDER = ['sensor:humidity', 'sensor:pressure', 'sensor:wind_speed', 'sensor:wind_direction', 'sensor:rainfall',
  'sensor:precipitation'];

function Large({ device }: DeviceViewProps<Device>) {
  const t = useMessages(messages);
  const text = useText();
  const channelName = useChannelName(device);
  const { outdoor, indoor, channels, primary, others } = channelsOf(device);
  const low = lowBatteries(channels, channelName);
  const station = primary?.type === 'sensor:temperature' && LARGE_ORDER.some(type => type !== 'sensor:humidity' && outdoor.get(type));
  return (
    <Stack gap={1.25}>
      <Stack direction="row" justifyContent="space-between" alignItems="flex-start" gap={1}>
        <Reading item={primary} big />
        {low.length > 0 && (
          // A sensor's low battery: a sign in the corner (its names on hover), not a line of small text.
          <Tooltip title={t('lowBatteries', { names: low.join(', ') })}>
            <BatteryAlert color="warning" role="img" aria-label={t('lowBatteries', { names: low.join(', ') })} data-testid="low-battery" />
          </Tooltip>
        )}
      </Stack>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 1 }}>
        {station ? LARGE_ORDER.map(type => <Reading key={type} item={outdoor.get(type)} />)
          : others.map((item, index) => <Reading key={item.type + index} item={item} />)}
      </Box>
      {indoor.size > 0 && (
        <Typography variant="body2" color="text.secondary" noWrap>
          {t('indoor')}: <Box component="span" sx={{ color: 'text.primary', fontVariantNumeric: 'tabular-nums' }}>
            {[indoor.get('sensor:temperature'), indoor.get('sensor:humidity')].filter(Boolean).map(text).join(' · ')}
          </Box>
        </Typography>
      )}
    </Stack>
  );
}

/** A channel's name: its own, the driver's for its label ("Thermo-hygrometer 2"), or a general one. */
function useChannelName(device: Device) {
  const t = useMessages(messages);
  const { language } = useI18n();
  return (channel: ChannelV1) => channel.name ?? driverChannelName(device.driver, channel.label, language)
    ?? (channel.label === 'outdoor' ? t('outdoor') : channel.label === 'indoor' ? t('indoor') : t('channel', { n: channel.index }));
}

/** The sensors whose battery is low (a level under 20%, or "low"), by channel name. */
function lowBatteries(channels: ChannelV1[], name: (channel: ChannelV1) => string) {
  return channels.filter(channel => channel.capabilities.some(item => (item.type === 'sensor:battery_low' && item.state.value === true)
    || (item.type === 'sensor:battery' && typeof item.state.value === 'number' && item.state.value < 20))).map(name);
}

const ControlsFull = capabilityViews<Device>().FullView;

const ALARMS = ['sensor:smoke', 'sensor:gas', 'sensor:leak', 'sensor:contact', 'sensor:motion', 'sensor:occupancy'];
const SENSOR_ICONS: Record<string, typeof ThermostatOutlined> = {
  'sensor:contact': DoorFrontOutlined, 'sensor:motion': DirectionsRunOutlined, 'sensor:occupancy': DirectionsRunOutlined, 'sensor:smoke': LocalFireDepartmentOutlined,
  'sensor:gas': LocalFireDepartmentOutlined, 'sensor:leak': WaterDropOutlined, 'sensor:temperature': ThermostatOutlined,
};

/** Full view: a sensor's state large on its own panel (all well in green, an alarm in red) or a station's outdoor
 * temperature, then every reading by channel as tiles. */
function Full({ device, online }: DeviceViewProps<Device>) {
  const ct = useMessages(capabilityMessages);
  const text = useText();
  const channelName = useChannelName(device);
  const { channels, primary } = channelsOf(device);
  const alarm = primary && ALARMS.includes(primary.type) ? primary : undefined;
  const tone = alarm ? (alarm.state.value === true ? (['sensor:contact', 'sensor:motion', 'sensor:occupancy'].includes(alarm.type) ? 'warning' : 'error')
    : alarm.state.value === false ? 'success' : 'neutral') : 'neutral';
  const Icon = (primary && SENSOR_ICONS[primary.type]) ?? ThermostatOutlined;
  const tiles = (items: CapabilityV1[]) => items.map(item => {
    const spec = property(item, 'value');
    const progress = (spec?.unit ?? item.options?.unit) === '%' && item.type === 'sensor:battery' && typeof item.state.value === 'number'
      ? item.state.value : undefined;
    return (
      <StatTile key={`${item.type}#${item.instance ?? 1}`} value={text(item)}
        label={typeof item.options?.label === 'string' ? item.options.label : capabilityLabel(ct, item.type)}
        tone={online ? valueTone(item.type, item.state.value) : 'neutral'} progress={progress} />
    );
  });
  return (
    <Stack gap={2.5} sx={{ opacity: online ? 1 : 0.75 }}>
      {primary && (
        <Panel hero>
          <Stack direction="row" alignItems="center" gap={2.5}>
            <Box aria-hidden sx={theme => ({
              width: { xs: 64, sm: 76 }, height: { xs: 64, sm: 76 }, borderRadius: '22px', display: 'grid', placeItems: 'center', flexShrink: 0,
              color: tone === 'neutral' ? 'primary.main' : `${tone}.main`,
              bgcolor: tint(theme, tone === 'neutral' ? 'primary' : tone, 0.14),
              boxShadow: tone === 'error' ? `0 0 0 6px ${tint(theme, 'error', 0.12)}, 0 12px 36px -12px ${tint(theme, 'error', 0.8)}` : 'none',
              '& svg': { fontSize: { xs: 32, sm: 38 } },
            })}><Icon /></Box>
            <Box sx={{ minWidth: 0 }}>
              <Typography variant="body2" color="text.secondary">{alarm ? capabilityLabel(ct, alarm.type) : channelName(channels[0])}</Typography>
              <Typography variant="h3" component="p" sx={{ fontWeight: 700, letterSpacing: '-0.02em', fontVariantNumeric: 'tabular-nums',
                fontSize: { xs: '2.1rem', sm: '2.75rem' }, color: tone === 'neutral' ? 'text.primary' : `${tone}.main` }}>
                {text(primary)}
              </Typography>
            </Box>
          </Stack>
        </Panel>
      )}
      {/* A station's many sensors: their panels side by side where there is room. */}
      <Box sx={{ display: 'grid', gap: 2, alignItems: 'start',
        gridTemplateColumns: { xs: '1fr', lg: channels.length > 2 ? 'repeat(2, minmax(0, 1fr))' : '1fr' } }}>
        {channels.map((channel, index) => {
          const items = channel.capabilities.filter(item => !(index === 0 && item === primary));
          if (!items.length) return null;
          return (
            <Panel key={channel.index} title={channels.length > 1 ? channelName(channel) : ct('panelStatus')}
              sx={index === 0 && channels.length > 2 ? { gridColumn: { lg: '1 / -1' } } : undefined}>
              <StatGrid min={130}>{tiles(items)}</StatGrid>
            </Panel>
          );
        })}
      </Box>
    </Stack>
  );
}

/** The full view: the capability views when it has something to press or set, else the readings. Both on panels. */
function FullView(props: DeviceViewProps<Device>) {
  return hasControls(props.device) ? <ControlsFull {...props} /> : <Full {...props} />;
}
(FullView as { panels?: boolean }).panels = true;

export const weatherStationDefinition = defineDevice<Device>({
  kindLabel: { hu: messages.hu.kind, en: messages.en.kind },
  // What it senses: a door, a motion, smoke or gas, water; else a thermometer. An alarm (open, smoke…) in warning colour.
  icon: (device, online) => {
    if (!online) return <CloudOutlined color="disabled" />;
    const { primary } = channelsOf(device);
    const color = primary?.state.value === true ? 'warning' : 'primary';
    switch (primary?.type) {
      case 'sensor:contact': return <DoorFrontOutlined color={color} />;
      case 'sensor:motion': case 'sensor:occupancy': return <DirectionsRunOutlined color={color} />;
      case 'sensor:smoke': case 'sensor:gas': return <LocalFireDepartmentOutlined color={color} />;
      case 'sensor:leak': return <WaterDropOutlined color={color} />;
      default: return <ThermostatOutlined color="primary" />;
    }
  },
  defaultSize: 'medium',
  widgets: { small: Small, medium: Medium, large: Large },
  // A sensor with something to press or set (a smoke detector's mute, its self-test): every capability by channel,
  // its controls usable; readings only: the grid of readings.
  FullView,
  analytics: {
    stats: [
      { key: 'temperature_avg', label: { hu: 'Átlaghőmérséklet', en: 'Average temperature' }, unit: 'celsius' },
      { key: 'temperature_min', label: { hu: 'Legalacsonyabb', en: 'Lowest' }, unit: 'celsius' },
      { key: 'temperature_max', label: { hu: 'Legmagasabb', en: 'Highest' }, unit: 'celsius' },
      { key: 'humidity_avg', label: { hu: 'Átlagos páratartalom', en: 'Average humidity' }, unit: 'percent' },
      { key: 'wind_max', label: { hu: 'Legerősebb szél', en: 'Strongest wind' }, unit: 'kmh' },
      { key: 'rain_total_mm', label: { hu: 'Összes csapadék', en: 'Total rainfall' }, unit: 'mm' },
    ],
    charts: [
      { key: 'temperature_avg', label: { hu: 'Hőmérséklet (átlag, min–max sáv)', en: 'Temperature (average, min–max band)' }, type: 'line', unit: 'celsius', color: 'orange', band: ['temperature_min', 'temperature_max'] },
      { key: 'rain_mm', label: { hu: 'Csapadék', en: 'Rainfall' }, type: 'bar', unit: 'mm', color: 'blue' },
      { key: 'humidity_avg', label: { hu: 'Páratartalom', en: 'Humidity' }, type: 'line', unit: 'percent', color: 'blue', yMin: 0, yMax: 100 },
      { key: 'wind_avg', label: { hu: 'Szél (átlag, max. lökés)', en: 'Wind (average, max gust)' }, type: 'line', unit: 'kmh', color: 'teal', band: ['wind_avg', 'wind_max'] },
      { key: 'pressure_avg', label: { hu: 'Légnyomás', en: 'Pressure' }, type: 'line', unit: 'hpa', color: 'teal' },
    ],
  },
  hardware: {
    protocols: ['ecowitt_local'],
    title: { hu: 'Hogyan olvassa a vezérlő?', en: 'How does the controller read it?' },
    paragraphs: [{
      hu: 'Az Ecowitt átjáró (GW1100, GW1200, GW2000, GW3000) a helyi hálózaton, HTTP-n adja a hozzá párosított érzékelők méréseit, felhő nélkül. A vezérlő néhány másodpercenként lekérdezi, és a mértékegységeket egységesen (°C, hPa, km/h, mm) mutatja, bárhogy is van beállítva az átjáró. Az előzményeket a vezérlő tárolja.',
      en: 'The Ecowitt gateway (GW1100, GW1200, GW2000, GW3000) gives its paired sensors’ readings on the home network over HTTP, with no cloud. The controller asks it every few seconds and shows the units the same way (°C, hPa, km/h, mm) whatever the gateway is set to. The history is kept by the controller.',
    }],
  },
});
