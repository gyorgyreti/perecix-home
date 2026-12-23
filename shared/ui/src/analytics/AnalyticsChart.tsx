import { Box, Card, Typography } from '@mui/material';
import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { useMessages } from '../i18n';
import { analyticsMessages } from '../messages';
import type { AnalyticsColor } from '../widgets/definition';
import { niceTicks } from './format';

/** Validated series colours (light / dark surface), one per chart. */
const SERIES: Record<AnalyticsColor, [string, string]> = {
  teal: ['#0f8a6c', '#199e7e'],
  orange: ['#c96b1c', '#d27a2c'],
  blue: ['#2a78d6', '#3987e5'],
};

const HEIGHT = 180;
const MARGIN = { top: 12, right: 12, bottom: 24, left: 44 };

export interface AnalyticsChartProps {
  title: string;
  /** Unit caption under the title, e.g. "perc / óra". */
  caption: string;
  type: 'bar' | 'line';
  color: AnalyticsColor;
  buckets: number[];
  /** Values in display units (null = no data). */
  values: (number | null)[];
  /** Optional min/max band around a line, in display units. */
  band?: [(number | null)[], (number | null)[]];
  yMin?: number;
  yMax?: number;
  tick: (value: number) => string;
  /** Formatted value(s) of a bucket for the tooltip and the table. */
  describe: (index: number) => { value: string; range?: string };
  bucketLabel: (start: number, short?: boolean) => string;
  summary: string;
}

function roundedTopBar(x: number, y: number, width: number, height: number) {
  const r = Math.min(4, width / 2, height);
  return `M${x},${y + height}V${y + r}Q${x},${y} ${x + r},${y}H${x + width - r}Q${x + width},${y} ${x + width},${y + r}V${y + height}Z`;
}

/** One-series chart: columns or a line (with optional min–max band), hover/keyboard tooltip and a table view. */
export function AnalyticsChart(props: AnalyticsChartProps) {
  const { title, caption, type, color, buckets, values, band, yMin, yMax, tick, describe, bucketLabel, summary } = props;
  const t = useMessages(analyticsMessages);
  const titleId = useId();
  const wrapper = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(560);
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    const element = wrapper.current;
    if (!element) return;
    const observer = new ResizeObserver(entries => setWidth(Math.max(240, entries[0].contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const n = values.length;
  const plotWidth = width - MARGIN.left - MARGIN.right;
  const plotHeight = HEIGHT - MARGIN.top - MARGIN.bottom;
  const slot = plotWidth / n;
  const all = [...values, ...(band ? [...band[0], ...band[1]] : [])].filter((v): v is number => v !== null);
  const low = yMin ?? (type === 'bar' ? 0 : Math.min(...all, Infinity));
  // Bars grow from 0, so their axis never goes negative (also when every value is 0).
  const high = yMax ?? (type === 'bar' ? Math.max(1, ...all) : Math.max(...all, -Infinity));
  const ticks = all.length ? niceTicks(Number.isFinite(low) ? low : 0, Number.isFinite(high) ? high : 1) : [0, 1];
  const [domainMin, domainMax] = [yMin ?? ticks[0], yMax ?? ticks[ticks.length - 1]];
  const y = (v: number) => MARGIN.top + plotHeight * (1 - (v - domainMin) / (domainMax - domainMin || 1));
  const x = (i: number) => MARGIN.left + slot * (i + 0.5);
  const baseline = y(Math.max(domainMin, Math.min(0, domainMax)));

  // Continuous runs of non-null values for the line, the band and the area wash.
  const runs: number[][] = [];
  values.forEach((v, i) => {
    if (v === null) return;
    const last = runs[runs.length - 1];
    if (last && last[last.length - 1] === i - 1) last.push(i);
    else runs.push([i]);
  });
  const lastIndex = runs.length ? runs[runs.length - 1][runs[runs.length - 1].length - 1] : null;
  const labelEvery = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(plotWidth / 70))));

  function pick(event: PointerEvent<SVGRectElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const index = Math.floor((event.clientX - rect.left) / (rect.width / n));
    setActive(Math.max(0, Math.min(n - 1, index)));
  }

  function onKey(event: KeyboardEvent<SVGSVGElement>) {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      setActive(current => Math.max(0, Math.min(n - 1, (current ?? lastIndex ?? n - 1) + (event.key === 'ArrowLeft' ? -1 : 1))));
    } else if (event.key === 'Escape') {
      setActive(null);
    }
  }

  const tooltip = active !== null ? describe(active) : null;

  return (
    <Card sx={theme => ({
      p: 2, '--series': SERIES[color][0],
      ...theme.applyStyles('dark', { '--series': SERIES[color][1] }),
    })}>
      <Typography id={titleId} variant="subtitle2" component="h3" fontWeight={650}>{title}</Typography>
      <Typography variant="caption" color="text.secondary">{caption}</Typography>
      <Box ref={wrapper} sx={{ position: 'relative', mt: 1 }}>
        <svg width={width} height={HEIGHT} role="img" aria-labelledby={titleId} aria-describedby={`${titleId}-summary`}
          tabIndex={0} onKeyDown={onKey} onFocus={() => setActive(current => current ?? lastIndex)} onBlur={() => setActive(null)}
          style={{ display: 'block', overflow: 'visible', outline: 'none' }}>
          <desc id={`${titleId}-summary`}>{summary}</desc>
          {/* Recessive hairline grid and y ticks. */}
          {ticks.filter(v => v >= domainMin && v <= domainMax).map(v => (
            <g key={v}>
              <line x1={MARGIN.left} x2={width - MARGIN.right} y1={y(v)} y2={y(v)} stroke="currentColor" strokeOpacity={0.12} strokeWidth={1} />
              <text x={MARGIN.left - 8} y={y(v) + 4} textAnchor="end" fontSize={11} fill="currentColor" fillOpacity={0.6}
                style={{ fontVariantNumeric: 'tabular-nums' }}>{tick(v)}</text>
            </g>
          ))}
          {buckets.map((start, i) => i % labelEvery === 0 && (
            <text key={start} x={x(i)} y={HEIGHT - 6} textAnchor="middle" fontSize={11} fill="currentColor" fillOpacity={0.6}>
              {bucketLabel(start, true)}
            </text>
          ))}
          {type === 'bar' ? values.map((v, i) => {
            if (v === null || v === 0) return null;
            const barWidth = Math.max(2, Math.min(24, slot - 2, slot * 0.7));
            const top = Math.min(y(v), baseline);
            return (
              <path key={i} d={roundedTopBar(x(i) - barWidth / 2, top, barWidth, Math.max(1, Math.abs(baseline - y(v))))}
                fill="var(--series)" opacity={active === null || active === i ? 1 : 0.45} />
            );
          }) : (
            <>
              {runs.map(run => {
                const line = run.map((i, k) => `${k ? 'L' : 'M'}${x(i)},${y(values[i]!)}`).join('');
                const lower = band ? run.map(i => band[0][i] ?? values[i]!) : run.map(() => domainMin);
                const upper = band ? run.map(i => band[1][i] ?? values[i]!) : run.map(i => values[i]!);
                const area = run.map((i, k) => `${k ? 'L' : 'M'}${x(i)},${y(upper[k])}`).join('')
                  + [...run].reverse().map((i, k) => `L${x(i)},${y(lower[run.length - 1 - k])}`).join('') + 'Z';
                return (
                  <g key={run[0]}>
                    <path d={area} fill="var(--series)" fillOpacity={band ? 0.16 : 0.1} />
                    <path d={line} fill="none" stroke="var(--series)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                    {/* A lone value has no line to draw; it gets a marker so it stays visible. */}
                    {run.length === 1 && <circle cx={x(run[0])} cy={y(values[run[0]]!)} r={3} fill="var(--series)" />}
                  </g>
                );
              })}
              {lastIndex !== null && (
                <circle cx={x(lastIndex)} cy={y(values[lastIndex]!)} r={4} fill="var(--series)" stroke="var(--mui-palette-background-paper)" strokeWidth={2} />
              )}
              {active !== null && (
                <>
                  <line x1={x(active)} x2={x(active)} y1={MARGIN.top} y2={MARGIN.top + plotHeight} stroke="currentColor" strokeOpacity={0.35} strokeWidth={1} />
                  {values[active] !== null && (
                    <circle cx={x(active)} cy={y(values[active]!)} r={4} fill="var(--series)" stroke="var(--mui-palette-background-paper)" strokeWidth={2} />
                  )}
                </>
              )}
            </>
          )}
          {/* Hit area: the whole plot, so the pointer only has to be near a bucket. */}
          <rect x={MARGIN.left} y={MARGIN.top} width={plotWidth} height={plotHeight} fill="transparent"
            onPointerMove={pick} onPointerDown={pick} onPointerLeave={() => setActive(null)} />
        </svg>
        {tooltip && active !== null && (
          <Box role="status" sx={{
            position: 'absolute', top: 0, pointerEvents: 'none', px: 1.25, py: 0.75, borderRadius: 1,
            bgcolor: 'background.paper', border: 1, borderColor: 'divider', boxShadow: 3, whiteSpace: 'nowrap',
            left: Math.min(Math.max(0, x(active) - 60), width - 150),
          }}>
            <Typography variant="body2" fontWeight={700} sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
              <Box component="span" aria-hidden sx={{ width: 12, height: 2, borderRadius: 1, bgcolor: 'var(--series)' }} />
              {tooltip.value}
            </Typography>
            {tooltip.range && <Typography variant="caption" color="text.secondary" display="block">{tooltip.range}</Typography>}
            <Typography variant="caption" color="text.secondary" display="block">{bucketLabel(buckets[active])}</Typography>
          </Box>
        )}
      </Box>
      <Box component="details" sx={{ mt: 1, '& summary': { cursor: 'pointer', color: 'text.secondary', fontSize: 13 } }}>
        <summary>{t('table')}</summary>
        <Box component="table" sx={{ mt: 1, width: '100%', borderCollapse: 'collapse', fontSize: 13, fontVariantNumeric: 'tabular-nums',
          '& th, & td': { textAlign: 'left', py: 0.25, pr: 2, borderBottom: 1, borderColor: 'divider' } }}>
          <thead><tr><th>{t('time')}</th><th>{t('value')}</th>{band && <th>{t('min')} – {t('max')}</th>}</tr></thead>
          <tbody>
            {buckets.map((start, i) => {
              const row = describe(i);
              return <tr key={start}><td>{bucketLabel(start)}</td><td>{row.value}</td>{band && <td>{row.range ?? '–'}</td>}</tr>;
            })}
          </tbody>
        </Box>
      </Box>
    </Card>
  );
}
