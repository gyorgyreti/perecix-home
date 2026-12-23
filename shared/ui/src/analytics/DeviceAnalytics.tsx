import { Alert, alpha, Box, Button, Card, Stack, ToggleButton, ToggleButtonGroup, Typography, useTheme } from '@mui/material';
import AirOutlined from '@mui/icons-material/AirOutlined';
import Battery5BarOutlined from '@mui/icons-material/Battery5BarOutlined';
import DirectionsRunOutlined from '@mui/icons-material/DirectionsRunOutlined';
import ListAltOutlined from '@mui/icons-material/ListAltOutlined';
import LocalFireDepartmentOutlined from '@mui/icons-material/LocalFireDepartmentOutlined';
import SensorDoorOutlined from '@mui/icons-material/SensorDoorOutlined';
import SensorsOutlined from '@mui/icons-material/SensorsOutlined';
import ShieldOutlined from '@mui/icons-material/ShieldOutlined';
import WaterDropOutlined from '@mui/icons-material/WaterDropOutlined';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useI18n, useLocalized, useMessages } from '../i18n';
import { analyticsMessages } from '../messages';
import { ApiError, type AnalyticsData, type AnalyticsRange, type Device } from '../types';
import { capabilityLabel, capabilityValueText, hasRechargeableBattery } from '../capabilities/capabilityViews';
import { capabilityMessages } from '../capabilities/messages';
import { driverValueLabels } from '../capabilities/driverData';
import { describeDevice } from '../capabilities/legacyBridge';
import type { AnalyticsSpec } from '../widgets/definition';
import { AnalyticsChart } from './AnalyticsChart';
import { durationScale, useAnalyticsFormat } from './format';

const RANGES: AnalyticsRange[] = ['24h', '7d', '30d'];

export interface DeviceAnalyticsProps {
  spec: AnalyticsSpec;
  /** Fetches the device's analytics from its local controller (via the central). */
  load: (range: AnalyticsRange) => Promise<AnalyticsData>;
  /** The device: its log's values are named as its capabilities name them. */
  device?: Device;
}

/** Analytics section of a device's full view: range filter, stat tiles and charts. */
export function DeviceAnalytics({ spec, load, device }: DeviceAnalyticsProps) {
  const t = useMessages(analyticsMessages);
  const localized = useLocalized();
  const format = useAnalyticsFormat();
  const [range, setRange] = useState<AnalyticsRange>('24h');
  const [data, setData] = useState<AnalyticsData>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<'offline' | 'timeout' | 'failed'>();

  const fetchData = useCallback((selected: AnalyticsRange) => {
    let active = true;
    setLoading(true);
    setError(undefined);
    load(selected).then(result => {
      if (active) setData(result);
    }, reason => {
      if (!active) return;
      const status = reason instanceof ApiError ? reason.status : 0;
      setError(status === 503 ? 'offline' : status === 504 ? 'timeout' : 'failed');
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [load]);

  useEffect(() => fetchData(range), [fetchData, range]);
  // The device reported again (a sensor woke): its log and charts are asked anew, without a flash.
  const reportedAt = (device as { reported_at?: number } | undefined)?.reported_at;
  const shownReport = useRef(reportedAt);
  useEffect(() => {
    if (reportedAt === shownReport.current) return;
    shownReport.current = reportedAt;
    let active = true;
    load(range).then(result => { if (active) setData(result); }, () => undefined);
    return () => { active = false; };
  }, [reportedAt, load, range]);

  // A stat the controller does not give for this device (e.g. energy of a switch that does not measure it) is left out.
  const stats = data ? spec.stats.filter(stat => data.stats[stat.key] !== undefined
    && (stat.hideWhen === undefined || data.stats[stat.key] !== stat.hideWhen)) : [];
  const charts = data ? spec.charts.filter(chart => {
    const values = data.series[chart.key] ?? [];
    return values.some(v => v !== null) && !(chart.hideWhenAll !== undefined && values.every(v => v === null || v === chart.hideWhenAll));
  }) : [];

  return (
    <Box component="section" aria-label={t('title')} sx={{ mt: 4 }}>
      {/* Filter row above everything it scopes. */}
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} alignItems={{ sm: 'center' }} mb={1}>
        <Typography variant="h6" component="h2" sx={{ flex: 1 }}>{t('title')}</Typography>
        <ToggleButtonGroup size="small" exclusive value={range} aria-label={t('rangeLabel')}
          onChange={(_, next: AnalyticsRange | null) => next && setRange(next)}>
          {RANGES.map(option => <ToggleButton key={option} value={option}>{format.rangeLabel(option)}</ToggleButton>)}
        </ToggleButtonGroup>
      </Stack>
      <Typography variant="body2" color="text.secondary" mb={2}>
        {t('storedLocally')}
      </Typography>

      {error && (
        <Alert severity={error === 'offline' ? 'info' : 'error'} sx={{ mb: 2 }}
          action={<Button color="inherit" size="small" onClick={() => fetchData(range)}>{t('retry')}</Button>}>
          {t(error)}
        </Alert>
      )}
      {!data && loading && <Typography color="text.secondary">{t('loading')}</Typography>}

      {data && (
        // While another range loads, the previous render stays, faded: no jump, no flash.
        <Box sx={{ opacity: loading ? 0.5 : 1, transition: 'opacity 200ms' }} aria-busy={loading}>
          <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', mb: 2 }}>
            {stats.map(stat => (
              <Card key={stat.key} sx={{ p: 1.5 }}>
                <Typography variant="caption" color="text.secondary" display="block">{localized(stat.label)}</Typography>
                <Typography variant="h6" component="p" fontWeight={650}>{format.value(data.stats[stat.key], stat.unit)}</Typography>
              </Card>
            ))}
          </Box>
          <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: 'repeat(2, minmax(0, 1fr))' } }}>
            {charts.map(chart => {
              const scale = chart.unit === 'duration' ? durationScale(data.bucket_seconds) : { divisor: 1, digits: 1 };
              const shown = (v: number | null | undefined) => (v === null || v === undefined ? null : v / scale.divisor);
              const raw = data.series[chart.key];
              const band = chart.band && [data.series[chart.band[0]] ?? [], data.series[chart.band[1]] ?? []] as [(number | null)[], (number | null)[]];
              const title = localized(chart.label);
              return (
                <AnalyticsChart key={chart.key} title={title} caption={format.axisUnit(chart.unit, data.bucket_seconds)}
                  type={chart.type} color={chart.color} buckets={data.buckets}
                  values={raw.map(shown)} band={band && [band[0].map(shown), band[1].map(shown)]}
                  yMin={chart.yMin} yMax={chart.yMax}
                  tick={v => format.number(v, scale.digits)}
                  describe={index => ({
                    value: raw[index] === null ? t('noData') : format.value(raw[index], chart.unit),
                    range: band && band[0][index] !== null && band[1][index] !== null
                      ? `${t('min')} ${format.value(band[0][index], chart.unit)} · ${t('max')} ${format.value(band[1][index], chart.unit)}`
                      : undefined,
                  })}
                  bucketLabel={(start, short) => format.bucket(start, data.bucket_seconds, short)}
                  summary={t('chartSummary', { title, range: format.rangeLabel(data.range), count: data.buckets.length })} />
              );
            })}
          </Box>
          {device && !!data.log?.length && <DeviceLog device={device} log={data.log} />}
        </Box>
      )}
    </Box>
  );
}

type LogItem = [number, string, number, unknown];
type Tone = 'error' | 'warning' | 'success' | 'neutral';

const LOG_ICONS: Record<string, typeof SensorsOutlined> = {
  'sensor:smoke': LocalFireDepartmentOutlined, 'sensor:leak': WaterDropOutlined, 'sensor:gas': AirOutlined,
  'sensor:contact': SensorDoorOutlined, 'sensor:motion': DirectionsRunOutlined, 'sensor:occupancy': DirectionsRunOutlined, 'sensor:battery': Battery5BarOutlined,
  'sensor:battery_low': Battery5BarOutlined, binary: ShieldOutlined, enum: ListAltOutlined,
};
const ALARMS = new Set(['sensor:smoke', 'sensor:gas', 'sensor:leak', 'sensor:battery_low']);
const QUIET_CHOICES = new Set(['none', 'normal', 'ok', 'check_success', 'idle']);
const SHOWN = 12;  // events shown before "Earlier"

/** How a told value reads: an alarm (smoke, a leak), a warning (a tamper alarm, a fault), all well, or a plain
 * reading (a battery's level). */
function toneOf([, type, , value]: LogItem): Tone {
  if (ALARMS.has(type) && typeof value === 'boolean') return value ? 'error' : 'success';
  if (type === 'binary' && typeof value === 'boolean') return value ? 'warning' : 'success';
  if (type === 'enum' && typeof value === 'string') return QUIET_CHOICES.has(value) ? 'success' : 'warning';
  return 'neutral';
}
const RANK: Record<Tone, number> = { error: 3, warning: 2, success: 1, neutral: 0 };

/** A sensor's reports, newest first, as the maker's app lists them: by day on a timeline, each report with the
 * things it told (its smoke state, its tamper alarm); an alarm stands out. Its battery only when it changed (every
 * wake tells it). */
function DeviceLog({ device, log }: { device: Device; log: NonNullable<AnalyticsData['log']> }) {
  const t = useMessages(analyticsMessages);
  const ct = useMessages(capabilityMessages);
  const { language, locale } = useI18n();
  const theme = useTheme();
  const [all, setAll] = useState(false);
  const channels = describeDevice(device).channels;
  const rechargeable = hasRechargeableBattery(channels);
  const labels = driverValueLabels(device.driver, language);
  const describe = ([channel, type, instance, value]: LogItem) => {
    const item = channels.find(each => each.index === channel)?.capabilities
      .find(each => each.type === type && (each.instance ?? 1) === instance) ?? { type, options: {} as Record<string, unknown> };
    const name = typeof item.options?.label === 'string' ? item.options.label : capabilityLabel(ct, type, rechargeable);
    return { name, value: capabilityValueText(ct, item, value as never, labels) };
  };
  // Oldest first: a battery told again unchanged is left out; a report with nothing left goes.
  const events: { ts: number; items: LogItem[] }[] = [];
  let battery: unknown;
  for (const entry of [...log].reverse()) {
    const items = entry.items.filter(item => {
      if (item[1] !== 'sensor:battery') return true;
      const changed = item[3] !== battery;
      battery = item[3];
      return changed;
    });
    if (items.length) events.push({ ts: entry.ts, items });
  }
  events.reverse();
  const shown = all ? events : events.slice(0, SHOWN);
  const dayOf = (ts: number) => new Date(ts * 1000).toDateString();
  const dayTitle = (ts: number) => {
    const day = dayOf(ts);
    const date = new Date(ts * 1000).toLocaleDateString(locale, { month: 'long', day: 'numeric' });
    if (day === new Date().toDateString()) return `${t('logToday')} · ${date}`;
    if (day === new Date(Date.now() - 86400000).toDateString()) return `${t('logYesterday')} · ${date}`;
    return new Date(ts * 1000).toLocaleDateString(locale, { weekday: 'long', month: 'long', day: 'numeric' });
  };
  const color = (tone: Tone) => tone === 'neutral' ? theme.palette.text.secondary : theme.palette[tone].main;
  return (
    <Box component="section" aria-label={t('log')} mt={4} data-testid="device-log">
      <Typography variant="h6" component="h3">{t('log')}</Typography>
      <Typography variant="body2" color="text.secondary" mb={2}>{t('logHint')}</Typography>
      <Card variant="outlined" sx={{ px: { xs: 1.5, sm: 2.5 }, py: 1.5 }}>
        {shown.map((event, index) => {
          const tone = event.items.map(toneOf).reduce((worst, each) => RANK[each] > RANK[worst] ? each : worst, 'neutral' as Tone);
          const newDay = index === 0 || dayOf(shown[index - 1].ts) !== dayOf(event.ts);
          const last = index === shown.length - 1 || dayOf(shown[index + 1].ts) !== dayOf(event.ts);
          return (
            <Box key={event.ts}>
              {newDay && (
                <Typography variant="overline" color="text.secondary" component="h4"
                  sx={{ display: 'block', mt: index ? 1.5 : 0, mb: 0.5, letterSpacing: '0.08em' }}>
                  {dayTitle(event.ts)}
                </Typography>
              )}
              <Box sx={{ display: 'grid', gridTemplateColumns: '68px 20px 1fr', columnGap: 1.5 }} data-testid="device-log-event">
                <Typography variant="body2" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums', pt: '9px' }}>
                  {new Date(event.ts * 1000).toLocaleTimeString(locale, { timeStyle: 'medium' })}
                </Typography>
                <Box sx={{ position: 'relative', display: 'flex', justifyContent: 'center' }} aria-hidden>
                  {!last && <Box sx={{ position: 'absolute', top: 22, bottom: -6, width: '2px', bgcolor: 'divider' }} />}
                  <Box sx={{ mt: '13px', width: 10, height: 10, borderRadius: '50%', bgcolor: color(tone),
                    boxShadow: tone === 'error' ? `0 0 0 4px ${alpha(theme.palette.error.main, 0.25)}` : 'none' }} />
                </Box>
                <Stack gap={0.5} sx={{ py: 0.75, pb: last ? 0.75 : 1.5 }}>
                  {event.items.map((item, at) => {
                    const { name, value } = describe(item);
                    const itemTone = toneOf(item);
                    const Icon = LOG_ICONS[item[1]] ?? SensorsOutlined;
                    return (
                      <Stack key={at} direction="row" alignItems="center" gap={1} sx={{ minHeight: 28 }}>
                        <Icon fontSize="small" sx={{ color: 'text.secondary' }} />
                        <Typography variant="body2" sx={{ flex: '0 1 auto', minWidth: 0 }}>{name}</Typography>
                        <Box component="span" sx={{
                          px: 1, py: '2px', borderRadius: 1, typography: 'caption', fontWeight: 600, whiteSpace: 'nowrap',
                          color: itemTone === 'neutral' ? 'text.primary' : color(itemTone),
                          bgcolor: alpha(itemTone === 'neutral' ? theme.palette.text.primary : color(itemTone), itemTone === 'neutral' ? 0.08 : 0.14),
                        }}>{value}</Box>
                      </Stack>
                    );
                  })}
                </Stack>
              </Box>
            </Box>
          );
        })}
        {events.length > SHOWN && (
          <Box sx={{ pt: 1, pl: { xs: 0, sm: '100px' } }}>
            <Button size="small" onClick={() => setAll(!all)}>
              {all ? t('logLess') : t('logMore', { count: events.length - SHOWN })}
            </Button>
          </Box>
        )}
      </Card>
    </Box>
  );
}
