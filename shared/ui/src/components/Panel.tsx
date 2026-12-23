/**
 * The building blocks of a device's page: a panel (a titled card), a list of setting rows in it, and a grid of
 * reading tiles. Every full view is put together from these, so the pages look as one.
 */
import { Box, Card, Stack, Typography, type SxProps, type Theme } from '@mui/material';
import { Children, isValidElement, type ReactNode } from 'react';
import { ink, tint } from '../theme';

export type Tone = 'error' | 'warning' | 'success' | 'info' | 'neutral';

export interface PanelProps {
  title?: ReactNode;
  /** A small icon beside the title. */
  icon?: ReactNode;
  /** Something on the title's right (a button, a chip). */
  action?: ReactNode;
  children: ReactNode;
  /** The device's main control: more room, a soft accent glow. */
  hero?: boolean;
  /** The content touches the panel's edges (a camera's picture). */
  flush?: boolean;
  sx?: SxProps<Theme>;
  'data-testid'?: string;
}

export function Panel({ title, icon, action, children, hero, flush, sx, ...rest }: PanelProps) {
  return (
    <Card component="section" aria-label={typeof title === 'string' ? title : undefined} data-testid={rest['data-testid']}
      sx={[theme => ({
        p: flush ? 0 : hero ? { xs: 2.25, sm: 3 } : { xs: 2, sm: 2.5 },
        position: 'relative', overflow: 'hidden',
        ...(hero ? {
          backgroundImage: `radial-gradient(600px 220px at 0% 0%, ${tint(theme, 'primary', 0.1)}, transparent 70%)`,
        } : {}),
      }), ...(Array.isArray(sx) ? sx : sx ? [sx] : [])]}>
      {(title || action) && (
        <Stack direction="row" alignItems="center" gap={1.25} mb={2} sx={flush ? { px: { xs: 2, sm: 2.5 }, pt: { xs: 2, sm: 2.5 } } : undefined}>
          {icon && (
            <Box sx={theme => ({ width: 30, height: 30, borderRadius: '10px', display: 'grid', placeItems: 'center', flexShrink: 0,
              bgcolor: tint(theme, 'primary', 0.14), color: 'primary.main', '& svg': { fontSize: 18 } })}>
              {icon}
            </Box>
          )}
          <Typography variant="subtitle1" component="h2" sx={{ flex: 1, minWidth: 0, fontSize: '0.975rem' }} noWrap>{title}</Typography>
          {action}
        </Stack>
      )}
      {children}
    </Card>
  );
}

/** Rows of settings, one under the other with a hairline between them (each row: its name left, its control right). */
export function PanelRows({ children }: { children: ReactNode }) {
  const rows = Children.toArray(children).filter(isValidElement);
  return (
    <Stack sx={{ mx: { xs: -0.5, sm: 0 } }}>
      {rows.map((row, index) => (
        <Box key={row.key ?? index} sx={{ py: 1.5, borderTop: index ? 1 : 0, borderColor: 'divider', '&:first-of-type': { pt: 0.5 },
          '&:last-of-type': { pb: 0.25 } }}>
          {row}
        </Box>
      ))}
    </Stack>
  );
}

/** A grid of readings: each a soft tile with its name small and its value large. */
export function StatGrid({ children, min = 150 }: { children: ReactNode; min?: number }) {
  return (
    <Box sx={{ display: 'grid', gap: 1.25, gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', sm: `repeat(auto-fill, minmax(${min}px, 1fr))` } }}>
      {children}
    </Box>
  );
}

export function StatTile({ label, value, tone = 'neutral', icon, sub, progress, ...rest }: {
  label: ReactNode; value: ReactNode; tone?: Tone; icon?: ReactNode; sub?: ReactNode; 'data-address'?: string;
  /** A level in % (0–100): a thin bar under the value (amber when low). */
  progress?: number;
}) {
  const long = typeof value === 'string' && value.length > 14;
  return (
    <Box data-address={rest['data-address']} sx={theme => ({
      borderRadius: '14px', px: 1.75, py: 1.5, minWidth: 0,
      bgcolor: tone === 'neutral' ? ink(theme, 0.04) : tint(theme, tone, 0.1),
      border: '1px solid', borderColor: tone === 'neutral' ? ink(theme, 0.05) : tint(theme, tone, 0.22),
    })}>
      <Stack direction="row" alignItems="center" gap={0.75} sx={{ color: 'text.secondary', mb: 0.5, '& svg': { fontSize: 16 } }}>
        {icon}
        <Typography variant="caption" color="text.secondary" title={typeof label === 'string' ? label : undefined}
          sx={{ lineHeight: 1.3, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
          {label}
        </Typography>
      </Stack>
      <Typography sx={{ fontSize: long ? '0.95rem' : '1.125rem', fontWeight: 650, lineHeight: 1.25, fontVariantNumeric: 'tabular-nums',
        color: tone === 'neutral' ? 'text.primary' : `${tone}.main`, overflowWrap: 'anywhere' }}>
        {value}
      </Typography>
      {sub && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.25 }}>{sub}</Typography>}
      {progress !== undefined && (
        <Box sx={theme => ({ mt: 1, height: 4, borderRadius: 2, bgcolor: ink(theme, 0.08), overflow: 'hidden' })}>
          <Box sx={{ height: '100%', width: `${Math.max(0, Math.min(100, progress))}%`, borderRadius: 2,
            bgcolor: progress <= 20 ? 'warning.main' : 'primary.main', transition: 'width 400ms' }} />
        </Box>
      )}
    </Box>
  );
}

/** A heading over a group of panels (a channel of a several-channel device). */
export function PanelGroupTitle({ children }: { children: ReactNode }) {
  return (
    <Typography variant="overline" component="h2" color="text.secondary" sx={{ display: 'block', px: 0.5, mt: 1 }}>{children}</Typography>
  );
}
