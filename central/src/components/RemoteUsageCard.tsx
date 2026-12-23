import { Alert, Box, Button, Card, Chip, Stack, Table, TableBody, TableCell, TableHead, TableRow, Tooltip, Typography } from '@mui/material';
import { useCallback, useEffect, useState } from 'react';
import { AnalyticsChart, useI18n, useMessages } from '@george-home/shared-ui';
import { clusterMessages } from '../clusterMessages';
import type { CentralApi, RemoteUsage } from '../data/api';

const UNITS = ['B', 'KB', 'MB', 'GB', 'TB'];

/** Bytes in decimal units, like a phone plan: 1 MB = 1 000 000 B. */
export function formatBytes(bytes: number, locale: string) {
  let value = bytes;
  let unit = 0;
  while (value >= 1000 && unit < UNITS.length - 1) {
    value /= 1000;
    unit++;
  }
  const digits = unit === 0 || value >= 100 ? 0 : 1;
  return `${new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(value)} ${UNITS[unit]}`;
}

function Total({ label, total, connections }: { label: string; total: { down: number; up: number; connections: number }; connections?: boolean }) {
  const t = useMessages(clusterMessages);
  const { locale } = useI18n();
  return (
    <Box sx={{ minWidth: 150 }}>
      <Typography variant="body2" color="text.secondary">{label}</Typography>
      <Typography sx={{ fontSize: 28, fontWeight: 600, lineHeight: 1.2, fontVariantNumeric: 'tabular-nums' }}>
        {formatBytes(total.down + total.up, locale)}
      </Typography>
      <Typography variant="body2" color="text.secondary">{t('usageDown', { value: formatBytes(total.down, locale) })}</Typography>
      <Typography variant="body2" color="text.secondary">{t('usageUp', { value: formatBytes(total.up, locale) })}</Typography>
      {connections && <Typography variant="body2" color="text.secondary">{t('usageConnections', { count: total.connections })}</Typography>}
    </Box>
  );
}

/** Admin → Remote access: the home's remote traffic as the relays counted it. */
export function RemoteUsageCard({ api }: { api: CentralApi }) {
  const t = useMessages(clusterMessages);
  const { locale } = useI18n();
  const [usage, setUsage] = useState<RemoteUsage>();
  const [error, setError] = useState('');
  const [table, setTable] = useState(false);

  const load = useCallback(async () => {
    try {
      setUsage(await api.getRemoteUsage!());
      setError('');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }, [api]);

  useEffect(() => {
    void load();
    const timer = setInterval(() => { if (!document.hidden) void load(); }, 15000);
    return () => clearInterval(timer);
  }, [load]);

  if (!api.getRemoteUsage) return null;
  const day = (date: string, long = false) => new Date(`${date}T00:00:00`).toLocaleDateString(locale,
    long ? { year: 'numeric', month: 'long', day: 'numeric' } : { month: 'short', day: 'numeric' });

  return (
    <Card sx={{ p: { xs: 2, sm: 3 } }} data-testid="remote-usage">
      <Typography variant="h6" component="h2" mb={1}>{t('usageTitle')}</Typography>
      <Typography color="text.secondary" mb={2}>{t('usageIntro')}</Typography>
      {error && <Alert severity="error">{error}</Alert>}
      {usage && !usage.registered && <Alert severity="info">{t('usageNotRegistered')}</Alert>}
      {usage?.registered && (() => {
        const largest = Math.max(1, ...usage.days.map(item => item.down + item.up));
        return (
          <>
            <Stack direction="row" spacing={4} flexWrap="wrap" useFlexGap mb={3}>
              <Total label={t('usageMonth')} total={usage.month} connections />
              <Total label={t('usageToday')} total={usage.today} />
            </Stack>
            {/* Temporary: the last hour's load, minute by minute. */}
            {usage.minutes?.length > 0 && (() => {
              const totals = usage.minutes.map(item => item.down + item.up);
              const time = (start: number) => new Date(start).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
              return (
                <Box mb={3}>
                  <AnalyticsChart title={t('usageHourTitle')} caption={t('usageHourCaption')} type="line" color="teal"
                    buckets={usage.minutes.map(item => item.start * 1000)} values={totals} yMin={0}
                    tick={value => formatBytes(value, locale)}
                    describe={index => ({
                      value: formatBytes(totals[index], locale),
                      range: t('usageHourRange', { down: formatBytes(usage.minutes[index].down, locale), up: formatBytes(usage.minutes[index].up, locale) }),
                    })}
                    bucketLabel={start => time(start)}
                    summary={t('usageHourSummary', {
                      total: formatBytes(totals.reduce((sum, value) => sum + value, 0), locale),
                      peak: formatBytes(Math.max(...totals), locale),
                    })} />
                </Box>
              );
            })()}
            <Stack direction="row" alignItems="center" mb={1}>
              <Typography variant="subtitle2" sx={{ flex: 1 }}>{t('usageChart')}</Typography>
              <Button size="small" onClick={() => setTable(!table)}>{table ? t('usageChart') : t('usageTable')}</Button>
            </Stack>
            {table ? (
              <Box sx={{ maxHeight: 320, overflow: 'auto' }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>{t('usageDate')}</TableCell>
                      <TableCell align="right">{t('usageDownShort')}</TableCell>
                      <TableCell align="right">{t('usageUpShort')}</TableCell>
                      <TableCell align="right">{t('usageTotal')}</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {[...usage.days].reverse().map(item => (
                      <TableRow key={item.date}>
                        <TableCell>{day(item.date, true)}</TableCell>
                        <TableCell align="right">{formatBytes(item.down, locale)}</TableCell>
                        <TableCell align="right">{formatBytes(item.up, locale)}</TableCell>
                        <TableCell align="right">{formatBytes(item.down + item.up, locale)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </Box>
            ) : (
              <Box role="img" aria-label={t('usageChartLabel')}>
                <Stack direction="row" alignItems="flex-end" sx={{ height: 140, gap: '2px', borderBottom: 1, borderColor: 'divider' }}>
                  {usage.days.map(item => {
                    const total = item.down + item.up;
                    return (
                      <Tooltip key={item.date} arrow placement="top" title={t('usageDayTip', {
                        date: day(item.date, true), total: formatBytes(total, locale),
                        down: formatBytes(item.down, locale), up: formatBytes(item.up, locale),
                      })}>
                        {/* The whole column is the hover target, not only the (maybe tiny) bar. */}
                        <Box sx={{ flex: 1, height: '100%', display: 'flex', alignItems: 'flex-end', cursor: 'default',
                          '&:hover > div': { opacity: 0.75 } }}>
                          <Box sx={{ width: '100%', height: total ? `max(2px, ${(total / largest) * 100}%)` : 0,
                            bgcolor: 'primary.main', borderRadius: '4px 4px 0 0' }} />
                        </Box>
                      </Tooltip>
                    );
                  })}
                </Stack>
                <Stack direction="row" justifyContent="space-between" mt={0.5}>
                  <Typography variant="caption" color="text.secondary">{day(usage.days[0].date)}</Typography>
                  <Typography variant="caption" color="text.secondary">{t('usageToday')}</Typography>
                </Stack>
              </Box>
            )}
            <Typography variant="subtitle2" mt={3} mb={1}>{t('usageByRelay')}</Typography>
            <Stack spacing={1}>
              {usage.relays.map(relay => (
                <Stack key={relay.name} direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap>
                  <Typography sx={{ fontWeight: 500, minWidth: 70 }}>{relay.name}</Typography>
                  {relay.ok
                    ? <Typography variant="body2" color="text.secondary">{formatBytes(relay.down + relay.up, locale)}</Typography>
                    : <Chip size="small" color="warning" variant="outlined" label={t('usageRelayMissing')} />}
                </Stack>
              ))}
            </Stack>
            <Typography variant="caption" color="text.secondary" display="block" mt={2}>
              {t('usageMeasured', { time: new Date(usage.measured_at * 1000).toLocaleTimeString(locale) })}
            </Typography>
          </>
        );
      })()}
    </Card>
  );
}
