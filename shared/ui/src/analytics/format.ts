import { useCallback } from 'react';
import { useI18n, useMessages } from '../i18n';
import { analyticsMessages } from '../messages';
import type { AnalyticsRange } from '../types';
import type { AnalyticsUnit } from '../widgets/definition';

const SYMBOLS: Partial<Record<AnalyticsUnit, string>> = {
  percent: '%', wh: 'Wh', w: 'W', celsius: '°C', hpa: 'hPa', kmh: 'km/h', mm: 'mm',
};

/** How a chart shows durations: minutes for hourly buckets, hours otherwise. */
export function durationScale(bucketSeconds: number) {
  return bucketSeconds <= 3600 ? { divisor: 60, digits: 0 } : { divisor: 3600, digits: 1 };
}

/** Localized formatting of analytics values, axis ticks and bucket times. */
export function useAnalyticsFormat() {
  const { locale } = useI18n();
  const t = useMessages(analyticsMessages);

  const number = useCallback((value: number, digits = 1) =>
    value.toLocaleString(locale, { maximumFractionDigits: digits }), [locale]);

  /** A stat or tooltip value with its unit, e.g. "5 h 29 min", "1.2 kWh", "18.4 °C". */
  const value = useCallback((raw: number | null | undefined, unit: AnalyticsUnit) => {
    if (raw === null || raw === undefined) return '–';
    switch (unit) {
      case 'duration': {
        const minutes = Math.round(raw / 60);
        const hours = Math.floor(minutes / 60);
        return hours ? `${hours} ${t('hoursShort')} ${minutes % 60} ${t('minutesShort')}` : `${minutes} ${t('minutesShort')}`;
      }
      case 'wh':
        return raw >= 1000 ? `${number(raw / 1000, 2)} kWh` : `${number(raw, 1)} Wh`;
      case 'count':
        return number(raw, 0);
      case 'percent':
        return `${number(raw, 1)}%`;
      default:
        return `${number(raw, 1)} ${SYMBOLS[unit]}`;
    }
  }, [number, t]);

  /** Axis unit caption, e.g. "min / hour" for hourly on-time, "°C" for temperature. */
  const axisUnit = useCallback((unit: AnalyticsUnit, bucketSeconds: number) => {
    if (unit === 'duration') {
      const scale = durationScale(bucketSeconds);
      const shown = scale.divisor === 60 ? t('minutesShort') : t('hoursShort');
      return bucketSeconds <= 3600 ? t('perHour', { unit: shown }) : bucketSeconds <= 6 * 3600 ? t('per6h', { unit: shown }) : t('perDay', { unit: shown });
    }
    if (unit === 'count') return '';
    if (unit === 'wh' || unit === 'mm') {
      const symbol = SYMBOLS[unit]!;
      return bucketSeconds <= 3600 ? t('perHour', { unit: symbol }) : bucketSeconds <= 6 * 3600 ? t('per6h', { unit: symbol }) : t('perDay', { unit: symbol });
    }
    return SYMBOLS[unit] ?? '';
  }, [t]);

  /** Bucket label: "14:00" for hours, "11. 18. 06:00" for 6-hour buckets, "11. 18." for days. */
  const bucket = useCallback((start: number, bucketSeconds: number, short = false) => {
    const date = new Date(start * 1000);
    if (bucketSeconds <= 3600) return date.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
    const day = date.toLocaleDateString(locale, { month: '2-digit', day: '2-digit' });
    if (bucketSeconds < 86400 && !short) return `${day} ${date.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' })}`;
    return day;
  }, [locale]);

  const rangeLabel = useCallback((range: AnalyticsRange) =>
    ({ '24h': t('range24h'), '7d': t('range7d'), '30d': t('range30d') })[range], [t]);

  return { number, value, axisUnit, bucket, rangeLabel, locale };
}

/** Clean axis ticks (1, 2, 2.5, 5 × 10^k) covering [min, max]. */
export function niceTicks(min: number, max: number, count = 4) {
  if (min === max) {
    max = min + 1;
    min = min > 0 ? Math.max(0, min - 1) : min - 1;
  }
  const raw = (max - min) / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(f => f * power).find(s => s >= raw) ?? 10 * power;
  const start = Math.floor(min / step) * step;
  const end = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let v = start; v <= end + step / 2; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
  return ticks;
}
