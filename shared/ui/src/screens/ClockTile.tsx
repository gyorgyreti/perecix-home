/** A Screen's clock: the time (small), with the date (medium), big with the day of the week (large). It follows the
 * app's language; it ticks by itself. */
import { Box, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { useI18n } from '../i18n';
import type { WidgetSize } from '../types';

function useNow() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    // On the minute's turn, then every minute (no needless renders every second).
    let timer = window.setTimeout(function tick() {
      setNow(new Date());
      timer = window.setTimeout(tick, 60000 - (Date.now() % 60000));
    }, 60000 - (Date.now() % 60000));
    return () => window.clearTimeout(timer);
  }, []);
  return now;
}

export function ClockTile({ size, label }: { size: WidgetSize; label?: string }) {
  const { language } = useI18n();
  const now = useNow();
  const locale = language === 'hu' ? 'hu-HU' : 'en-GB';
  const time = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(now);
  const date = new Intl.DateTimeFormat(locale, { month: 'long', day: 'numeric' }).format(now);
  const weekday = new Intl.DateTimeFormat(locale, { weekday: 'long' }).format(now);
  return (
    <Box role="timer" aria-label={label ?? `${time}, ${date}`} sx={{ height: '100%', display: 'flex', flexDirection: 'column',
      justifyContent: 'center', alignItems: size === 'small' ? 'center' : 'flex-start', px: 2.5, py: 1.5, color: 'text.primary' }}>
      {size === 'large' && (
        <Typography variant="h6" component="div" sx={{ textTransform: 'capitalize', opacity: 0.8 }}>{weekday}</Typography>
      )}
      <Typography component="div" sx={{ fontWeight: 300, lineHeight: 1, letterSpacing: '-0.02em', fontVariantNumeric: 'tabular-nums',
        fontSize: size === 'large' ? 104 : size === 'medium' ? 64 : 44 }}>{time}</Typography>
      {size !== 'small' && (
        <Typography variant={size === 'large' ? 'h5' : 'body1'} component="div" sx={{ mt: 1, opacity: 0.8 }}>
          {size === 'medium' ? `${weekday}, ${date}` : date}
        </Typography>
      )}
    </Box>
  );
}
